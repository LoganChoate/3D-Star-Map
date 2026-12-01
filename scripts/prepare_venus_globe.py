"""Prepare packed-preview inputs from the checksum-verified Venus archives."""
import argparse
import json
from pathlib import Path

from netCDF4 import Dataset
import numpy as np
from PIL import Image
import rasterio
from rasterio.transform import from_bounds
from rasterio.warp import reproject, Resampling

from fetch_venus_review import C3, GTDR, sha
from verify_venus_review import METERS_PER_DEGREE, fraction, valid_array


LANDERS = (
    {"number": 13, "date": "1982-03-01", "east": 303.69, "north": -7.55,
     "file": "v13_vg261_262.tiff", "archive": "v13_vg261_262", "scan": "Color panorama scan"},
    {"number": 14, "date": "1982-03-05", "east": 310, "north": -13,
     "file": "v14_yg06848.tiff", "archive": "v14_yg06848", "scan": "Two black-and-white panorama scans"},
)


def sample(path, width, height, nodata):
    """Map product cell centers to the preview's exact −180° to +180° frame."""
    dst = np.empty((height, width), dtype=np.uint8 if nodata == 0 else np.int16)
    unit = METERS_PER_DEGREE
    transform = from_bounds(-180*unit, -90*unit, 180*unit, 90*unit, width, height)
    with rasterio.open(path) as src:
        if src.nodata != nodata:
            raise ValueError(f"Unexpected NoData in {path.name}")
        reproject(rasterio.band(src, 1), dst, dst_crs=src.crs, dst_transform=transform,
                  src_nodata=nodata, dst_nodata=nodata, resampling=Resampling.nearest)
    return dst


def save_image(data, directory, name):
    Image.fromarray(data).save(directory / name)


def build(cache, landers, source_report, output):
    output.mkdir(parents=True, exist_ok=True)
    source = json.loads(source_report.read_bytes())
    cloud = next(frame for frame in source["cloud"]["frames"] if
                 frame["observationUtc"].startswith("2016-06-16") and frame["passesReviewCheck"])
    files = (C3, GTDR, cloud["file"], cloud["geometry"])
    for name in files:
        if sha(cache / name) != source["archiveFiles"][name]["sha256"]:
            raise ValueError(f"Verified source archive changed: {name}")

    radar = sample(cache/C3, 8192, 4096, 0)
    # Retain source radar grayscale and put data classes in a separate RGB map.
    save_image(radar, output, "magellan-radar.png")
    elevation = sample(cache/GTDR, 8192, 4096, -32768)
    masks = np.stack((radar == 0, elevation == -32768,
                      (radar == 0) & (elevation == -32768)), axis=-1)
    save_image(masks.astype(np.uint8)*255, output, "magellan-gaps.png")
    lat = 90 - (np.arange(4096)+.5)*180/4096
    shared = fraction(~masks[:, :, :2].any(axis=2), lat)
    if abs(shared - source["terrain"]["sharedValidArea"]["approxAreaFraction"]) > .001:
        raise ValueError("Surface coverage shifted during export")

    # Source GTDR is on the same 8K grid. Average each 4×4 block using valid values only.
    blocks = elevation.reshape(1024, 4, 2048, 4)
    valid = blocks != -32768
    counts = valid.sum(axis=(1, 3))
    sums = np.sum(blocks, where=valid, axis=(1, 3))
    heights = np.divide(sums, counts, out=np.full(counts.shape, np.nan), where=counts != 0)
    np.save(output/"elevation-meters.npy", heights.astype(np.float32), allow_pickle=False)

    with Dataset(cache/cloud["file"]) as dataset:
        lat = np.asarray(dataset["latitude"][:])
        radiance, incidence, emission = (valid_array(dataset, name) for name in
                                         ("radiance", "inangle", "emangle"))
    use = np.isfinite(radiance) & (radiance > 0) & (incidence <= 85) & (emission <= 70)
    coverage = fraction(use, lat)
    if abs(coverage - cloud["screenedFootprintAreaFraction"]) > 1e-8:
        raise ValueError("Cloud screening changed")
    low, high = np.percentile(radiance[use], [1, 99])
    levels = np.clip((np.where(use, radiance, low)-low)/(high-low), 0, 1)
    cloud_uv = np.roll(np.stack(((levels*255).round().astype(np.uint8),
                                  use.astype(np.uint8)*255), axis=-1)[::-1], 1440, axis=1)
    # Use PNG RGB for explicit independent channels (no alpha conversion by a renderer).
    save_image(np.dstack((cloud_uv, np.zeros(use.shape, np.uint8))), output, "akatsuki-uv.png")

    lander_records = []
    for record in LANDERS:
        original = landers/record["file"]
        with Image.open(original) as im:
            size = im.size
            asset = f'venera-{record["number"]}.png'
            im.convert("RGB").save(output/asset)
        lander_records.append({**record, "asset": asset, "dimensions": list(size),
                               "sha256": sha(original), "localReviewOnly": True,
                               "archiveUrl": "https://nssdc.gsfc.nasa.gov/imgcat/html/object_page/"
                                             +record["archive"]+".html"})

    names = ("magellan-radar.png", "magellan-gaps.png", "elevation-meters.npy", "akatsuki-uv.png")
    names += tuple(record["asset"] for record in lander_records)
    result = {"sources": {name: sha(cache/name) for name in files},
              "surfaceSharedAreaFraction": shared, "cloudAreaFraction": coverage,
              "cloud": cloud, "radarTextureSize": [8192, 4096],
              "cloudStretchRadiance": [float(low), float(high)],
              "landers": lander_records, "derivatives": {name: sha(output/name) for name in names}}
    (output/"preview-inputs.json").write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("cache", "landers", "source_report", "output"):
        parser.add_argument(field, type=Path)
    build(**vars(parser.parse_args()))
