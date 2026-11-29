"""Make local-only visual comparisons of the authored shape sources with Viking mosaics."""

import argparse
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
import rasterio
from rasterio.enums import Resampling
from rasterio.windows import Window

from check_martian_moon_placement import DOCS, load_vertices
from catalog_ingest import read_json
from draw_martian_moon_placement import BG, INK, MUTED, font
from validate_martian_moon_sources import capture, one_archive_member


def shaded_window(root, body, record, bounds, size):
    """Project the actual OBJ faces to east-positive, north-up planetocentric coordinates."""
    xmin, xmax, ymin, ymax = bounds
    w, h = size
    v = load_vertices(root, body, record)
    product, _ = capture(root / "sbmt", body + "-shape")
    with ZipFile(product) as z:
        with z.open(record["geometry"]["filename"]) as obj:
            f = np.loadtxt((line[2:] for line in obj if line.startswith(b"f ")), dtype=int) - 1
    lon = np.degrees(np.arctan2(v[:, 1], v[:, 0]))
    lat = np.degrees(np.arctan2(v[:, 2], np.hypot(v[:, 0], v[:, 1])))
    active = (xmin-3 <= lon) & (lon <= xmax+3) & (ymin-3 <= lat) & (lat <= ymax+3)
    f = f[active[f].any(axis=1)]
    a, b, c = v[f].transpose(1, 0, 2)
    n = np.cross(b-a, c-a)
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    # Oblique local illustration light; direction is not known for every mosaic pixel.
    azimuth = np.radians((xmin + xmax) / 2 + 52)
    elevation = np.radians(25)
    lamp = [np.cos(azimuth)*np.cos(elevation), np.sin(azimuth)*np.cos(elevation), np.sin(elevation)]
    values = 25 + np.clip(n @ lamp, 0, 1) * 210
    plane = np.column_stack(((lon-xmin)*w/(xmax-xmin), (ymax-lat)*h/(ymax-ymin)))
    tile = Image.new("L", size)
    draw = ImageDraw.Draw(tile)
    for tri, value in zip(plane[f], values):
        draw.polygon(tri.ravel().tolist(), fill=int(value))
    return tile


def deimos_reference(root):
    source, _ = capture(root / "pds", "thomas-pds4-shapes")
    with ZipFile(source) as z:
        raw = z.read(one_archive_member(z, "/m2deimosm.fit"))
    return Image.frombytes("L", (1440, 720), raw[2880:])


def image_reference(body, root, bounds, size):
    xmin, xmax, ymin, ymax = bounds
    if body == "phobos":
        source, _ = capture(root / "usgs", "phobos-viking-mosaic")
        with rasterio.open(source) as ds:
            if ds.width != 14400 or ds.height != 7200:
                raise ValueError("Unexpected USGS mosaic dimensions.")
            window = Window((xmin+180)*40, (90-ymax)*40, (xmax-xmin)*40, (ymax-ymin)*40)
            return Image.fromarray(ds.read(1, window=window, out_shape=size[::-1], resampling=Resampling.average))
    # The PDS label specifies display row order, without identifying north.
    # Check geographic orientation against the XYZ model before presenting the mosaic.
    image = deimos_reference(root)
    return image.crop(((xmin+180)*4, (90-ymax)*4, (xmax+180)*4, (90-ymin)*4)).resize(size, Image.Resampling.BICUBIC)


def edge_contrast(image):
    smoothed = np.asarray(image.filter(ImageFilter.GaussianBlur(1.2)), dtype=float)
    dy, dx = np.gradient(smoothed)
    edge = np.hypot(dx, dy)
    coarse = Image.fromarray(np.uint8(np.minimum(edge * 6, 255))).filter(ImageFilter.GaussianBlur(4))
    return edge - np.asarray(coarse) / 6


def deimos_orientation_trial(root, data):
    # Sampling at 0.5 degrees/pixel. Compare the same central area for every flip and shift.
    size = (132, 82)
    shape = shaded_window(root, "deimos", data["sbmt"]["deimos"], (-33, 33, -5, 36), size)
    target = edge_contrast(shape)[12:-12, 16:-16].ravel()
    raw = deimos_reference(root)
    trials = {}
    for name, op in [("as-stored", None), ("flip-rows", Image.Transpose.FLIP_TOP_BOTTOM),
                     ("flip-columns", Image.Transpose.FLIP_LEFT_RIGHT), ("flip-both", Image.Transpose.ROTATE_180)]:
        im = raw if op is None else raw.transpose(op)
        values = edge_contrast(im.crop((588, 216, 852, 380)).resize(size, Image.Resampling.LANCZOS))
        peaks = ((float(np.corrcoef(target, values[12+j:70+j, 16+i:116+i].ravel())[0, 1]), i, j)
                 for j in range(-10, 11) for i in range(-12, 13))
        trials[name] = max(peaks)
    if max(trials, key=lambda key: trials[key][0]) != "as-stored":
        raise ValueError("The native Deimos raster orientation no longer matches the reviewed terrain patch.")
    return trials


def render(root, output):
    data = read_json(DOCS / "phase7-martian-moon-sources.json")
    print("Deimos Viking orientation trials (edge correlation, x and y shift in pixels)", deimos_orientation_trial(root, data))
    img = Image.new("RGB", (1240, 1115), BG)
    d = ImageDraw.Draw(img)
    def txt(x, y, text, sz=19, bold=False, color=INK):
        d.text((x, y), text, fill=color, font=font(sz, bold))
    txt(40, 20, "Surface landmarks", 37, True)
    txt(40, 77, "Viking image mosaics", 22, True)
    txt(642, 77, "SBMT shape under an illustrative light", 22, True)
    for body, bounds, top, caption in [
        ("phobos", (-90, -10, -22, 28), 125, "Phobos    /    Stickney basin and surrounding terrain"),
        ("deimos", (-33, 33, -5, 36), 590, "Deimos    /    Northern terrain near the prime meridian")]:
        size = (555, 345)
        img.paste(image_reference(body, root, bounds, size), (40, top))
        relief = shaded_window(root, body, data["sbmt"][body], bounds, size)
        if body == "deimos":
            # The Thomas mosaic is high-pass filtered. Reduce broad illumination in
            # its comparison panel so the small relief features remain legible.
            base = np.asarray(relief, dtype=float)
            low = np.asarray(relief.filter(ImageFilter.GaussianBlur(18)), dtype=float)
            relief = Image.fromarray(np.uint8(np.clip(128 + 2.5 * (base - low), 0, 255)))
        img.paste(relief, (642, top))
        txt(40, top+354, caption, 21, True)
        note = ("The basin rim, the smaller crater within it and surrounding grooves agree in orientation."
                if body == "phobos" else "Both Deimos panels have local contrast enhancement. A latitude offset remains between the crater groups.")
        txt(40, top+391, note, 18, color=MUTED)
    txt(40, 1030, "The panels share nominal bounds. Exact named centers on Deimos remain unregistered.", 18)
    txt(40, 1071, "Image references   Phil Stooke / USGS and P. C. Thomas / NASA PDS     ·     Shape   Ernst et al. / SBMT", 17, color=MUTED)
    output.parent.mkdir(exist_ok=True, parents=True)
    img.save(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    render(args.source, args.output)
