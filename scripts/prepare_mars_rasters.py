"""Verify Mars raster masters and make bounded, registered inspection inputs."""

import argparse
import json
import math
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image
import rasterio
from rasterio.enums import Resampling

from catalog_acquire import digest, verified_input, write_json
from catalog_ingest import read_json
from fetch_mars_sources import PRODUCTS
from validate_mars_frame import LANDMARKS, PDS_MEG004


MAP_RADIUS_M = 3396190
INSPECTION_WEST = -180
EXPECTED_TIFF = {"viking": (92160, 46080, "uint8", 0), "mola": (46080, 23040, "int16", -32768)}


def accepted_source(root, key):
    product = PRODUCTS[key]
    path = root / product["file"]
    receipt = read_json(path.with_suffix(".tif.source.json"))
    if (receipt["bytes"] != product["bytes"] or path.stat().st_size != product["bytes"]
            or receipt["verifiedMultipartEtag"] != product["etag"] or digest(path) != receipt["sha256"]):
        raise ValueError(f"Full retained {key} master has not passed input verification.")
    return path, receipt


def grid(src, key):
    if (src.width, src.height, src.dtypes[0], src.nodata) != EXPECTED_TIFF[key]:
        raise ValueError(f"Unexpected Mars {key} image layout.")
    if src.count != 1 or src.scales != (1,) or src.offsets != (0,) or not src.crs:
        raise ValueError(f"Unsupported {key} bands or scaling.")
    crs = src.crs.to_dict()
    transform = src.transform
    if (crs.get("proj") != "eqc" or crs.get("lat_ts", 0) != 0 or crs.get("lat_0", 0) != 0
            or transform.b or transform.d or transform.a <= 0 or transform.e >= 0
            or src.tags().get("AREA_OR_POINT", "Area") != "Area"):
        raise ValueError(f"Expected pixel-area, north-up equidistant cylindrical coordinates for {key}.")
    radius = crs.get("R", crs.get("a"))
    if radius is None or abs(radius - MAP_RADIUS_M) > 1:
        raise ValueError(f"Unexpected map sphere for {key}: {radius}.")
    x0, y0 = crs.get("x_0", 0), crs.get("y_0", 0)
    west = crs.get("lon_0", 0) + math.degrees((src.bounds.left - x0) / radius)
    east = crs.get("lon_0", 0) + math.degrees((src.bounds.right - x0) / radius)
    north = math.degrees((src.bounds.top - y0) / radius)
    south = math.degrees((src.bounds.bottom - y0) / radius)
    half_cell = 180 / src.width + 1e-7
    if max(abs(west + 180), abs(east - 180), abs(north - 90), abs(south + 90)) > half_cell:
        raise ValueError(f"Unexpected global coverage in {key}: {(west, east, north, south)}.")
    return {"width": src.width, "height": src.height, "storageType": src.dtypes[0],
            "nodata": src.nodata, "linearPixelSizeM": transform.a, "westLongitudeEast": west,
            "eastLongitudeEast": east, "northPlanetocentric": north, "southPlanetocentric": south,
            "longitudeConvention": "positive east", "registration": "pixel areas, centers offset half a pixel",
            "crsWkt": src.crs.to_wkt(), "blocks": [list(geometry) for geometry in src.block_shapes]}


def resample(src, metadata, width):
    shape = (width // 2, width)
    west, east = metadata["westLongitudeEast"], metadata["eastLongitudeEast"]
    north, south = metadata["northPlanetocentric"], metadata["southPlanetocentric"]
    # The MOLA GeoTIFF slightly overscans the published angular extent.
    # Use a fractional pixel window rather than relabeling its outer edges.
    left = max((INSPECTION_WEST - west) * src.width / (east - west), 0)
    right = min((180 - west) * src.width / (east - west), src.width)
    top = max((north - 90) * src.height / (north - south), 0)
    bottom = min((north + 90) * src.height / (north - south), src.height)
    canonical = rasterio.windows.Window(left, top, right - left, bottom - top)
    # GDAL computes area averages, excluding the declared nodata values.
    return src.read(1, window=canonical, out_shape=shape, resampling=Resampling.average, masked=True, out_dtype="float32")


def sample(grid, east, latitude, west=INSPECTION_WEST):
    h, w = grid.shape
    column = (np.asarray(east) - west) % 360 / 360 * w - .5
    row = np.clip((90 - np.asarray(latitude)) / 180 * h - .5, 0, h - 1)
    left, top = np.floor(column).astype(int), np.floor(row).astype(int)
    u, v = column - left, row - top
    right, bottom = (left + 1) % w, np.minimum(top + 1, h - 1)
    left %= w
    return ((grid[top, left] * (1 - u) + grid[top, right] * u) * (1 - v)
            + (grid[bottom, left] * (1 - u) + grid[bottom, right] * u) * v)


def read_areoid(root):
    keep = root / "areoid"
    provenance = {}
    files = []
    for suffix in ("lbl", "img"):
        name = f"mega90n000cb.{suffix}"
        receipt = read_json(keep / "receipts" / (name + ".json"))
        if receipt["url"] != PDS_MEG004 + name:
            raise ValueError("The areoid source differs from the archived PDS record.")
        files.append(verified_input(keep, receipt))
        provenance[suffix] = receipt
    label, tile = files
    metadata = label.read_text(encoding="ascii")
    fields = {}
    for name in ("LINES", "LINE_SAMPLES", "SAMPLE_TYPE", "SAMPLE_BITS", "UNIT", "OFFSET", "SCALING_FACTOR",
                 "COORDINATE_SYSTEM_NAME", "POSITIVE_LONGITUDE_DIRECTION", "WESTERNMOST_LONGITUDE", "EASTERNMOST_LONGITUDE"):
        value = re.search(rf"^\s*{name}\s*=\s*([^\r\n]+)", metadata, re.M)
        if not value:
            raise ValueError(f"Missing PDS areoid field: {name}.")
        fields[name] = value[1].split("<")[0].strip().strip('"')
    if (int(fields["LINES"]) != 720 or int(fields["LINE_SAMPLES"]) != 1440
            or fields["SAMPLE_TYPE"] != "MSB_INTEGER" or int(fields["SAMPLE_BITS"]) != 16
            or fields["UNIT"] != "METER" or float(fields["OFFSET"]) != 3396000 or float(fields["SCALING_FACTOR"]) != 1
            or fields["COORDINATE_SYSTEM_NAME"] != "PLANETOCENTRIC" or fields["POSITIVE_LONGITUDE_DIRECTION"] != "EAST"
            or float(fields["WESTERNMOST_LONGITUDE"]) != 0 or float(fields["EASTERNMOST_LONGITUDE"]) != 360):
        raise ValueError(f"Unexpected PDS areoid layout: {fields}.")
    original = np.fromfile(tile, dtype=">i2").reshape(720, 1440)
    radiant_m = original.astype(np.float64) + float(fields["OFFSET"])
    if not (3360000 < radiant_m.min() < 3385000 and 3390000 < radiant_m.max() < 3410000):
        raise ValueError("Unphysical Mars areoid radii.")
    return radiant_m, {"labelFields": fields, "sources": provenance,
                       "radiusMinM": float(radiant_m.min()), "radiusMaxM": float(radiant_m.max())}


def full_source_region(src, metadata, lon, lat, half_degrees):
    west, east = metadata["westLongitudeEast"], metadata["eastLongitudeEast"]
    north, south = metadata["northPlanetocentric"], metadata["southPlanetocentric"]
    row = round((north - lat) * src.height / (north - south) - .5)
    col = round(((lon - west) % 360) * src.width / (east - west) - .5)
    half = round(half_degrees * src.width / 360)
    window = rasterio.windows.Window(col - half, row - half, half * 2 + 1, half * 2 + 1)
    cells = src.read(1, window=window, masked=True)
    if cells.count() == 0:
        raise ValueError("Landmark has no valid elevation samples.")
    return {"centerSourcePixel": [col, row], "windowRadiusDegrees": half_degrees,
            "minM": int(cells.min()), "maxM": int(cells.max()), "centerM": int(cells[half, half])}


def landmarks(dem, metadata):
    results = {}
    for key, item in LANDMARKS.items():
        lat, lon = item["latitude"], item["longitudeEast"]
        region = full_source_region(dem, metadata, lon, lat, .55)
        mirror = full_source_region(dem, metadata, (-lon) % 360, lat, .55)
        results[key] = {**item, **region, "oppositeLongitudeControl": mirror}
    olympus, gale = results["olympus-mons"], results["gale"]
    if not (olympus["maxM"] > 19000 and olympus["maxM"] - olympus["oppositeLongitudeControl"]["maxM"] > 12000
            and gale["minM"] < -3000):
        raise ValueError(f"Mars landmark checks failed: {results}.")
    return results


def prepare(root, target, frame):
    audited = read_json(frame)
    if audited["status"] != "passed":
        raise ValueError("Retain the source and frame evidence before building the inspection derivative.")
    viking, viking_source = accepted_source(root, "viking")
    mola, mola_source = accepted_source(root, "mola")
    areoid, areoid_receipt = read_areoid(root)
    target.mkdir(parents=True, exist_ok=False)
    with rasterio.Env(GDAL_CACHEMAX=192 * 1024**2), rasterio.open(viking) as rgb, rasterio.open(mola) as dem:
        viking_meta, mola_meta = grid(rgb, "viking"), grid(dem, "mola")
        witnesses = landmarks(dem, mola_meta)
        color = resample(rgb, viking_meta, 8192)
        elevation = resample(dem, mola_meta, 4096)
    missing_color = float(np.ma.getmaskarray(color).mean())
    missing_elevation = float(np.ma.getmaskarray(elevation).mean())
    if missing_elevation > .001:
        raise ValueError("Too much of the MOLA terrain grid lacks coverage for a global proof.")
    topography = elevation.filled(0).astype(np.float32)
    if not (-10000 < topography.min() < -4000 and 19000 < topography.max() < 25000):
        raise ValueError("Unexpected MOLA units or terrain range.")
    height, width = topography.shape
    lons = (np.arange(width)[None, :] + .5) / width * 360 + INSPECTION_WEST
    lats = 90 - (np.arange(height)[:, None] + .5) / height * 180
    globe = (sample(areoid, lons, lats, west=0) + topography).astype(np.float32)
    scale = (float(topography.min()), float(topography.max()))
    color_alpha = np.stack([color.filled(0).round().astype(np.uint8),
                            np.where(np.ma.getmaskarray(color), 0, 255).astype(np.uint8)], axis=-1)
    Image.fromarray(color_alpha).save(target / "viking-8192.png")
    heights16 = np.rint((topography.astype(np.float64) - scale[0]) / (scale[1] - scale[0]) * 65535).astype(np.uint16)
    Image.fromarray(heights16).save(target / "mola-relief-4096.png")
    np.save(target / "mars-radius-m.npy", globe, allow_pickle=False)
    inputs = {"viking": viking_source, "mola": mola_source, "molaAreoid": areoid_receipt}
    outputs = {file.name: {"bytes": file.stat().st_size, "sha256": digest(file)} for file in sorted(target.iterdir())}
    result = {"status": "passed", "assetId": "solar:mars", "inputs": inputs, "files": outputs,
              "registration": {"westLongitudeEast": INSPECTION_WEST, "longitude": "east positive",
                               "northToSouthRows": True, "axes": "IAU Mars +X prime meridian, +Y east, +Z north",
                               "radiusUnitsPerBlenderUnitM": MAP_RADIUS_M},
              "sourceRaster": {"viking": viking_meta, "mola": mola_meta}, "landmarks": witnesses,
              "geometry": {"radialSurface": "MOLA areoid radii plus MOLA areoid-relative elevation",
                           "areoidResolutionPixelsPerDegree": 4, "elevationMinM": scale[0], "elevationMaxM": scale[1],
                           "radiusMinM": float(globe.min()), "radiusMaxM": float(globe.max()),
                           "missingVikingFraction": missing_color, "missingElevationFraction": missing_elevation,
                           "invalidHeightTreatment": "Only areoid shape in masked DEM regions, if any."},
              "frameReceiptSha256": digest(frame), "tools": {"rasterio": rasterio.__version__, "numpy": np.__version__}}
    write_json(target / "manifest.json", result)
    print(json.dumps({"status": result["status"], "elevationM": scale, "landmarks": witnesses, "files": outputs}), flush=True)


def build(root, target, frame):
    if target.exists():
        raise FileExistsError(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent, prefix=".mars-raster-prep-") as temporary:
        stage = Path(temporary) / "derivatives"
        prepare(root, stage, frame)
        stage.rename(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("root", "target", "frame"):
        parser.add_argument(key, type=Path)
    build(**vars(parser.parse_args()))
