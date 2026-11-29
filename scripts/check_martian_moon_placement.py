"""Verify the approved Mars-centered snapshot, including eclipses across each entire moon."""

import argparse
import math
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import spiceypy as spice

from catalog_acquire import digest, write_json
from catalog_ingest import read_json
from validate_mars_frame import CATALOG_EPOCH, PCK_SHA256
from validate_martian_moon_sources import capture
from validate_martian_moons import MOONS, requests, state


DOCS = Path(__file__).resolve().parents[1] / "docs"


def angular_radius(radius, distance):
    return math.degrees(math.asin(radius / distance))


def angle(a, b):
    return math.degrees(math.atan2(np.linalg.norm(np.cross(a, b)), np.dot(a, b)))


def solar_visibility(mars_from_moon, sun_from_moon, moon_radius, mars_axes, sun_radius):
    """Enclose every viewpoint in a sphere. Bound both apparent sizes and center parallax."""
    d_mars, d_sun = map(np.linalg.norm, (mars_from_moon, sun_from_moon))
    if d_mars + moon_radius + max(mars_axes) >= d_sun - moon_radius - sun_radius:
        raise ValueError("Mars must be closer than the Sun for this occultation test.")
    separation = angle(mars_from_moon, sun_from_moon)
    shift = angular_radius(moon_radius, d_mars) + angular_radius(moon_radius, d_sun)
    mars_min = angular_radius(min(mars_axes), d_mars + moon_radius)
    mars_max = angular_radius(max(mars_axes), d_mars - moon_radius)
    sun_max = angular_radius(sun_radius, d_sun - moon_radius)
    total_margin = mars_min - separation - shift - sun_max
    clear_margin = separation - shift - mars_max - sun_max
    result = "uncertain-or-partial"
    if total_margin > 0:
        result = "total-eclipse"
    elif clear_margin > 0:
        result = "sunlit"
    return result, {
        "centerSeparationDeg": separation, "sunDistanceKm": d_sun,
        "boundOnViewpointShiftDeg": shift, "minMarsAngularRadiusDeg": mars_min,
        "maxMarsAngularRadiusDeg": mars_max, "maxSunAngularRadiusDeg": sun_max,
        "totalEclipseMarginDeg": total_margin, "clearOfMarsMarginDeg": clear_margin,
        "sunRayImpactParameterKm": np.linalg.norm(np.cross(mars_from_moon, sun_from_moon / d_sun)),
        "alongSunRayToNearestMarsPointKm": np.dot(mars_from_moon, sun_from_moon / d_sun),
    }


def load_vertices(folder, name, record):
    path, retained = capture(folder / "sbmt", f"{name}-shape")
    if retained["sha256"] != record["receipts"][1]["sha256"]:
        raise ValueError(f"{name} shape has changed since source review.")
    with ZipFile(path) as archive:
        with archive.open(record["geometry"]["filename"]) as obj:
            points = np.loadtxt((line[2:] for line in obj if line.startswith(b"v ")))
    if len(points) != record["geometry"]["vertices"]:
        raise ValueError(f"{name} has the wrong vertex count.")
    return points


def check_radial_profile(folder, name, code, vertices, expected):
    """Compare one SBMT vertex per approximately equal-area sector with a separate NAIF plate model."""
    path, receipt = capture(folder / "naif", expected["receipt"]["name"])
    if receipt["sha256"] != expected["receipt"]["sha256"]:
        raise ValueError(f"{name} DSK has changed since source review.")
    lengths = np.linalg.norm(vertices, axis=1)
    units = vertices / lengths[:, None]
    longitude = np.arctan2(units[:, 1], units[:, 0]) % (2 * np.pi)
    nx, ny = 24, 12
    x = np.floor(longitude * nx / (2 * np.pi)).astype(int) % nx
    y = np.clip(np.floor((units[:, 2] + 1) * ny / 2).astype(int), 0, ny - 1)
    cell = y * nx + x
    target_lons = (x + 0.5) * 2 * np.pi / nx
    target_z = (y + 0.5) * 2 / ny - 1
    xy = np.sqrt(1 - target_z ** 2)
    score = xy * (units[:, 0] * np.cos(target_lons) + units[:, 1] * np.sin(target_lons)) + units[:, 2] * target_z
    order = np.lexsort((-score, cell))
    selections = order[np.r_[True, np.diff(cell[order]) != 0]]
    if len(selections) != nx * ny:
        raise ValueError(f"{name} is missing a radial comparison sector.")
    errors = []
    ray_origin_radius = 2 * lengths.max()
    handle = spice.dasopr(str(path))
    try:
        segment = spice.dlabfs(handle)
        descriptor = spice.dskgd(handle, segment)
        if descriptor.center != code or spice.frmnam(descriptor.frmcde) != f"IAU_{name.upper()}":
            raise ValueError("Invalid fallback DSK frame or target.")
        for i in selections:
            ray = units[i]
            _, point, hit = spice.dskx02(handle, segment, ray_origin_radius * ray, -ray)
            if not hit:
                raise ValueError(f"{name} comparison ray missed the DSK.")
            errors.append(abs(lengths[i] - np.linalg.norm(point)))
    finally:
        spice.dascls(handle)
    return {"directions": len(errors), "medianAbsDifferenceKm": float(np.median(errors)),
            "p95AbsDifferenceKm": float(np.percentile(errors, 95)), "maxAbsDifferenceKm": float(max(errors)),
            "shapeSha256": receipt["sha256"]}


def verify(mars, moon_root):
    geo_path = DOCS / "phase7-martian-moon-geometry.json"
    source_path = DOCS / "phase7-martian-moon-sources.json"
    frame_path = mars / "mars-frame-verification.json"
    geo, sources, mars_frame = map(read_json, (geo_path, source_path, frame_path))
    if (any(record["status"] != "passed" for record in (geo, sources, mars_frame)) or
        any(record["julianDateTdb"] != CATALOG_EPOCH for record in (geo, mars_frame))):
        raise ValueError("Inputs must be the approved fixed-epoch source and orientation records.")
    pck = mars / "pck00011.tpc"
    if digest(pck) != PCK_SHA256:
        raise ValueError("Wrong NAIF orientation/shape constants.")
    spice.furnsh(str(pck))
    try:
        mars_axes = spice.bodvrd("MARS", "RADII", 3)[1]
        sun_radius = max(spice.bodvrd("SUN", "RADII", 3)[1])
    finally:
        spice.unload(str(pck))
    icrf_to_mars = np.array(mars_frame["bodyFixedToJ2000"]).T
    result = {}
    urls = requests()
    for name, (code, catalog_id) in MOONS.items():
        row = geo["moons"][name]
        sbmt = sources["sbmt"][name]
        xyz = load_vertices(moon_root, name, sbmt)
        moon_bound = float(np.linalg.norm(xyz, axis=1).max())
        center, _, center_receipt = state(mars / "horizons", f"{name}-relative", 499, code)
        sunlight, _, sun_receipt = state(moon_root / "horizons", f"{name}-center", code, 10, urls[f"{name}-center"])
        relative = icrf_to_mars @ center[:3]
        sun_dir = icrf_to_mars @ (sunlight[:3] / np.linalg.norm(sunlight[:3]))
        moon_to_mars = icrf_to_mars @ np.array(row["bodyFixedToIcrf"])
        sun_error = np.linalg.norm(sun_dir - moon_to_mars @ row["sunUnitVectorInMoonFrame"])
        center_error = np.linalg.norm(relative - row["marsRelativeIauMarsPositionKm"])
        if sun_error > 1e-12 or center_error > 1e-5 or abs(np.linalg.det(moon_to_mars) - 1) > 1e-12:
            raise ValueError(f"{name} has a frame or position mismatch.")
        visibility, details = solar_visibility(-center[:3], sunlight[:3], moon_bound, mars_axes, sun_radius)
        expected = {"phobos": "total-eclipse", "deimos": "sunlit"}[name]
        if visibility != expected:
            raise ValueError(f"{name} expected {expected} but the full-disk and whole-moon check gave {visibility}.")
        profile = check_radial_profile(moon_root, name, code, xyz, sources["fallbackDsk"][name])
        result[name] = {"catalogId": catalog_id, "solarVisibility": visibility, "solarGeometry": details,
                        "marsFixedCenterKm": relative.tolist(), "sunDirectionMarsFixed": sun_dir.tolist(),
                        "moonFrameToMarsFrame": moon_to_mars.tolist(), "centerDistanceKm": np.linalg.norm(relative),
                        "marsEquatorialRadiiFromCenter": np.linalg.norm(relative) / mars_axes[0],
                        "wholeMeshEnclosingRadiusKm": moon_bound, "modelAxisSpansKm": sbmt["geometry"]["axisExtentsKm"],
                        "radialProfileAgainstIndependentDsk": profile, "sunDirectionVectorDifference": sun_error,
                        "centerPositionDifferenceKm": center_error,
                        "inputsSha256": [center_receipt["sha256"], sun_receipt["sha256"], sbmt["receipts"][1]["sha256"]]}
    return {"status": "passed", "julianDateTdb": CATALOG_EPOCH,
            "referenceFrame": "IAU_MARS", "marsReferenceEllipsoidSemiaxesKm": mars_axes.tolist(),
            "sunRadiusKm": sun_radius, "pckSha256": PCK_SHA256,
            "geometryReceiptSha256": digest(geo_path), "modelReceiptSha256": digest(source_path),
            "marsFrameReceiptSha256": digest(frame_path), "moons": result,
            "scope": "Geometric direct sunlight at one epoch. Whole-moon bounds use the outermost mesh vertex, "
                     "Mars reference ellipsoid and finite solar disk. Local terrain shadows, atmospheric scattering "
                     "and reflected light are outside this check."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("mars", "moons", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    data = verify(args.mars, args.moons)
    write_json(args.output, data)
    for body, row in data["moons"].items():
        print(body, row["solarVisibility"], row["solarGeometry"], row["radialProfileAgainstIndependentDsk"])
