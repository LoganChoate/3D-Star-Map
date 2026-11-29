"""Render a north-pole placement diagram from the fixed-epoch verification receipt."""

import argparse
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from catalog_ingest import read_json


INK, MUTED, GRID = "#ecf4f5", "#b2c2ca", "#50616a"
ACCENT, GOLD, BG = "#8bd4da", "#f2c88f", "#101d27"
KM_PER_PIXEL = 27.5


def font(size, bold=False):
    for name in (("segoeuib.ttf", "DejaVuSans-Bold.ttf") if bold else ("segoeui.ttf", "DejaVuSans.ttf")):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def xy(point):
    # +Y is right and -X is up, so the view looks down from Mars's north pole.
    return np.array([395 + point[1] / KM_PER_PIXEL, 350 + point[0] / KM_PER_PIXEL])


def draw_map(receipt, target):
    m = receipt["moons"]
    img = Image.new("RGB", (1500, 790), BG)
    d = ImageDraw.Draw(img)

    def label(pos, message, size=20, color=INK, bold=False):
        d.text(pos, message, fill=color, font=font(size, bold))

    label((55, 30), "Mars and its moons", 43, bold=True)
    label((57, 96), "26 November 2026     00:00 TDB     /     View from above Mars’s north pole", 22, MUTED)
    d.line((55, 149, 1445, 149), fill=GRID)
    label((57, 165), "Mars-centered positions at one instant", 21, bold=True)
    label((936, 167), "Mars-fixed axes     +Y right     +X down", 19, MUTED)

    # Shade the projected reference ellipsoid, without topography or photographic texture.
    equator, _, pole = receipt["marsReferenceEllipsoidSemiaxesKm"]
    radius = equator / KM_PER_PIXEL
    c = xy([0, 0])
    half = math.ceil(radius)
    yy, xx = np.mgrid[-half:half+1, -half:half+1]
    qx, qy = yy / radius, xx / radius
    qz = np.sqrt(np.maximum(0, 1 - qx**2 - qy**2))
    # Ellipsoid normal is proportional to (x/a², y/a², z/c²).
    normals = np.stack((qx, qy, qz * equator / pole), axis=-1)
    normals /= np.linalg.norm(normals, axis=-1, keepdims=True)
    phobos = m["phobos"]
    sun = (np.asarray(phobos["sunDirectionMarsFixed"]) * phobos["solarGeometry"]["sunDistanceKm"]
           + phobos["marsFixedCenterKm"])
    sun /= np.linalg.norm(sun)
    shade = np.maximum(normals @ sun, 0)
    lights = np.array([175, 94, 62]) * shade[:, :, None] + np.array([65, 45, 42])
    tile = Image.fromarray(np.uint8(lights))
    alpha = Image.fromarray(np.uint8(qx**2 + qy**2 <= 1) * 255)
    img.paste(tile, (int(c[0]) - half, int(c[1]) - half), alpha)
    label((c[0]-28, c[1]-17), "Mars", 23, bold=True)

    for name, offset in (("phobos", (32, -17)), ("deimos", (-183, -93))):
        moon = m[name]
        x, y = xy(moon["marsFixedCenterKm"])
        box = x - 8, y - 8, x + 8, y + 8
        d.ellipse(box, outline=ACCENT, width=2)
        # Locator marks the center. Both moons' maximal diameters project below 1.1 px.
        d.point((round(x), round(y)), fill=INK)
        lx, ly = x + offset[0], y + offset[1]
        if name == "deimos":
            d.line((x, y-11, x-24, y-32, lx+116, y-32), fill=GRID, width=2)
        label((lx, ly), name.title(), 23, bold=True)
        label((lx, ly + 33), f'{moon["centerDistanceKm"]:,.0f} km from center', 18, MUTED)
    bar_x, bar_y = 1090, 496
    span = 5000 / KM_PER_PIXEL
    d.line((bar_x, bar_y, bar_x + span, bar_y), fill=MUTED, width=2)
    for x in (bar_x, bar_x + span):
        d.line((x, bar_y-5, x, bar_y + 5), fill=MUTED, width=2)
    label((bar_x+46, bar_y+10), "5,000 km", 18, MUTED)
    label((58, 550), "Rings locate the moons’ centers. At this scale, their full widths are about one pixel or less.", 19, MUTED)
    d.line((55, 598, 1445, 598), fill=GRID)
    label((57, 619), "Phobos in total eclipse", 25, GOLD, True)
    label((57, 664), "Mars hides the whole solar disk across the entire moon.", 19)
    label((57, 698), f'Minimum angular margin   {m["phobos"]["solarGeometry"]["totalEclipseMarginDeg"]:.2f}°', 18, MUTED)
    label((798, 619), "Deimos in sunlight", 25, ACCENT, True)
    label((798, 664), "The sunward side can receive direct sunlight.", 19)
    label((798, 698), f'Minimum separation between disk edges   {m["deimos"]["solarGeometry"]["clearOfMarsMarginDeg"]:.2f}°', 18, MUTED)
    label((57, 753), "JPL Horizons geometric vectors   ·   NAIF PCK00011 ellipsoid and solar radius   ·   SBMT moon sizes", 17, MUTED)
    target.parent.mkdir(parents=True, exist_ok=True)
    img.save(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    draw_map(read_json(args.receipt), args.output)
