"""Capture and replay Mars-system frames at the reviewed historical epoch."""

import argparse
import json
import math
from pathlib import Path
import re
from urllib.parse import urlencode

from acquire_science_references import CATALOG_EPOCH, HORIZONS, horizon_url
from catalog_acquire import digest, fetch, verified_input, write_json
from catalog_ingest import read_json
from trajectory_models import DAY_SECONDS, J2000, at_sample, epoch, parse_horizons


PCK_SHA256 = "3dff7b1dbeceaa01f25467767d3fa25816051c85d162d1edf04acb310ee28bb1"
PCK_URL = "https://naif.jpl.nasa.gov/pub/naif/generic_kernels/pck/pck00011.tpc"
PDS_MEG004 = "https://pds-geosciences.wustl.edu/mgs/mgs-m-mola-5-megdr-l3-v1/mgsl_300x/meg004/"
AXES = {"x": (0, 3396.19, 0), "east-y": (90, 3396.19, 0), "north-z": (0, 0, 3376.2)}
LANDMARKS = {
    "olympus-mons": {"latitude": 18.65, "longitudeEast": 226.20, "source": "https://planetarynames.wr.usgs.gov/Feature/4453"},
    "gale": {"latitude": -5.44, "longitudeEast": 137.70, "source": "https://planetarynames.wr.usgs.gov/Feature/2071"},
}
MAX_AXIS_ERROR_KM = 0.1
MAX_PARENT_CLOSURE_KM = 0.05


def site_url(longitude, cylindrical_distance, height):
    options = {"COMMAND": "10", "CENTER": "coord@499", "COORD_TYPE": "CYLINDRICAL",
               # Horizons accepts west-positive input sites for Mars. Our raster and
               # IAU Cartesian test coordinates use east-positive longitude.
               "SITE_COORD": f"{-longitude},{cylindrical_distance},{height}", "MAKE_EPHEM": "YES",
               "OBJ_DATA": "NO", "EPHEM_TYPE": "VECTORS", "REF_SYSTEM": "ICRF", "REF_PLANE": "FRAME",
               "TIME_TYPE": "TDB", "OUT_UNITS": "KM-S", "VEC_TABLE": "2", "VEC_CORR": "NONE",
               "CSV_FORMAT": "YES", "TLIST_TYPE": "JD", "TLIST": CATALOG_EPOCH}
    return HORIZONS + "?" + urlencode({"format": "json", **{key: f"'{value}'" for key, value in options.items()}})


def frame_urls():
    return {
        "sun-from-mars": horizon_url("10", 499, [CATALOG_EPOCH]),
        "mars-from-sun": horizon_url("499", 10, [CATALOG_EPOCH]),
        **{name: site_url(*coordinates) for name, coordinates in AXES.items()},
        "phobos-relative": horizon_url("401", 499, [CATALOG_EPOCH]),
        "deimos-relative": horizon_url("402", 499, [CATALOG_EPOCH]),
        "phobos-heliocentric": horizon_url("401", 10, [CATALOG_EPOCH]),
        "deimos-heliocentric": horizon_url("402", 10, [CATALOG_EPOCH]),
    }


def acquire(root):
    for name, url in frame_urls().items():
        receipt = fetch(root, name, url, attempts=2, timeout=25, max_bytes=128 * 1024)
        raw = read_json(verified_input(root, receipt))
        if raw.get("error") or "$$SOE" not in raw.get("result", ""):
            raise ValueError(raw.get("error") or raw.get("result", "")[-900:])
        print(name, receipt["bytes"], flush=True)


def read_capture(root, name):
    receipt = read_json(root / "receipts" / f"{name}.json")
    if receipt["name"] != name:
        raise ValueError("Wrong retained input receipt.")
    return verified_input(root, receipt), receipt


def run(root, step5, pck, output):
    import numpy as np
    import spiceypy as spice

    if digest(pck) != PCK_SHA256:
        raise ValueError("The NAIF orientation kernel does not match the retained file.")
    receipts = {}

    def vector(name, center, target, source=root):
        path, receipt = read_capture(source, name)
        receipts[name] = receipt
        if source == root and receipt["url"] != frame_urls()[name]:
            raise ValueError(f"Horizons request no longer matches the frozen geometry: {name}")
        raw = read_json(path)
        metadata, rows = parse_horizons(raw, center, target=target)
        if name in AXES:
            site = re.search(r"^Center-site name\s*:\s*(.*)$", raw["result"], re.M)
            if not site or "user" not in site[1].casefold():
                raise ValueError(f"Horizons did not use a user-defined site: {name}")
            metadata["Center-site name"] = site[1].strip()
        return np.array(at_sample(rows, CATALOG_EPOCH).values), metadata

    lsk, receipts["naif-lsk"] = read_capture(step5, "naif-lsk")
    spice.kclear()
    spice.furnsh(str(lsk))
    spice.furnsh(str(pck))
    try:
        timestamp = float((epoch(CATALOG_EPOCH) - J2000) * DAY_SECONDS)
        body_to_inertial = spice.pxform("IAU_MARS", "J2000", timestamp)
        inverse = spice.pxform("J2000", "IAU_MARS", timestamp)
        norms = {
            "orthonormalityMax": float(np.max(np.abs(body_to_inertial.T @ body_to_inertial - np.eye(3)))),
            "determinant": float(np.linalg.det(body_to_inertial)),
            "invertedMatrixMax": float(np.max(np.abs(inverse - body_to_inertial.T))),
        }
        if np.max([norms["orthonormalityMax"], abs(norms["determinant"] - 1), norms["invertedMatrixMax"]]) > 1e-12:
            raise ValueError(f"Invalid Mars PCK rotation: {norms}")
        center, center_meta = vector("sun-from-mars", 499, 10)
        mars, mars_meta = vector("mars-from-sun", 10, 499)
        archived, _ = vector("major-mars", 10, 499, step5)
        matches = {"sunCenterReciprocityKm": float(np.linalg.norm(center[:3] + mars[:3])),
                   "retainedStep5MarsPositionDifferenceKm": float(np.linalg.norm(archived[:3] - mars[:3]))}
        axes = {}
        for key, (longitude, radial, height) in AXES.items():
            fixed = np.array([radial * math.cos(math.radians(longitude)), radial * math.sin(math.radians(longitude)), height])
            sight, meta = vector(key, 499, 10)
            want = center[:3] - sight[:3]
            actual = body_to_inertial @ fixed
            error_km = float(np.linalg.norm(want - actual))
            axes[key] = {"errorKm": error_km, "maximumKm": MAX_AXIS_ERROR_KM, "passed": error_km <= MAX_AXIS_ERROR_KM,
                         "horizonsSiteKm": want.tolist(), "spiceSiteKm": actual.tolist(), "header": meta}
        moons = {}
        for name, code in (("phobos", 401), ("deimos", 402)):
            relative, rel_meta = vector(f"{name}-relative", 499, code)
            helio, helio_meta = vector(f"{name}-heliocentric", 10, code)
            discrepancy = float(np.linalg.norm(mars[:3] + relative[:3] - helio[:3]))
            moons[name] = {"catalogId": "moon:mars:i" if code == 401 else "moon:mars:ii",
                           "marsRelativeStateKmAndKmPerS": relative.tolist(),
                           "parentClosureKm": discrepancy, "maximumKm": MAX_PARENT_CLOSURE_KM,
                           "positionCheckPassed": discrepancy <= MAX_PARENT_CLOSURE_KM,
                           "inertialFrame": "ICRF", "placement": "catalog dossier pending surface and orientation review",
                           "relativeHeader": rel_meta, "sunCenteredHeader": helio_meta}
        fixed_sun = inverse @ (-archived[:3] / np.linalg.norm(archived[:3]))
        result = {"status": "passed" if all(row["passed"] for row in axes.values())
                  and max(matches.values()) <= MAX_AXIS_ERROR_KM else "withheld",
                  "julianDateTdb": CATALOG_EPOCH, "utcApproximation": spice.et2utc(timestamp, "ISOC", 3),
                  "bodyFixedFrame": "IAU_MARS", "inertialFrame": "ICRF/J2000 aligned axes",
                  "bodyFixedToJ2000": body_to_inertial.tolist(), "sunDirectionBodyFixed": fixed_sun.tolist(),
                  "subsolarEastDegrees": float(np.degrees(math.atan2(fixed_sun[1], fixed_sun[0])) % 360),
                  "subsolarPlanetocentricLatitudeDegrees": float(np.degrees(math.asin(fixed_sun[2]))),
                  "pck": {"file": pck.name, "sha256": PCK_SHA256, "url": PCK_URL, "toolkit": spice.tkvrsn("TOOLKIT")},
                  "rotationChecks": norms, "originChecks": matches, "axisChecks": axes, "moonChecks": moons,
                  "landmarks": LANDMARKS, "sunHeader": center_meta, "marsHeader": mars_meta,
                  "inputs": receipts, "scope": "One exact historical TDB sample. The view uses a fixed Mars body frame."}
        write_json(output, result)
        print(json.dumps({"status": result["status"], "axisErrorsKm": {k: v["errorKm"] for k, v in axes.items()},
                          **matches, "moonParentClosureKm": {k: v["parentClosureKm"] for k, v in moons.items()}}), flush=True)
        return result
    finally:
        spice.kclear()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_subparsers(dest="mode", required=True)
    mode.add_parser("acquire").add_argument("root", type=Path)
    replay = mode.add_parser("replay")
    for arg in ("root", "step5", "pck", "output"):
        replay.add_argument(arg, type=Path)
    args = vars(parser.parse_args())
    if args.pop("mode") == "acquire":
        acquire(**args)
    else:
        raise SystemExit(run(**args)["status"] != "passed")
