"""Verify both moon centers and their IAU frames at the Mars review epoch."""

import argparse
import math
from pathlib import Path
import re
from urllib.parse import urlencode

import numpy as np
import spiceypy as spice

from acquire_science_references import CATALOG_EPOCH, HORIZONS, horizon_url
from catalog_acquire import digest, fetch, verified_input, write_json
from catalog_ingest import read_json
from trajectory_models import DAY_SECONDS, J2000, at_sample, epoch, parse_horizons
from validate_mars_frame import PCK_SHA256, read_capture


MOONS = {"phobos": (401, "moon:mars:i"), "deimos": (402, "moon:mars:ii")}
# Unit offsets in km. Cylindrical input avoids assumptions about the body ellipsoid.
SITES = {"x": ((0, 1, 0), [1, 0, 0]), "y": ((-90, 1, 0), [0, 1, 0]),
         "z": ((0, 0, 1), [0, 0, 1])}
MAX_SITE_ERROR_KM = 0.01
MAX_CENTER_ERROR_KM = 0.0001


def site_url(body, site):
    options = {
        "COMMAND": "10", "CENTER": f"coord@{body}", "COORD_TYPE": "CYLINDRICAL",
        "SITE_COORD": ",".join(map(str, site)), "MAKE_EPHEM": "YES", "OBJ_DATA": "NO",
        "EPHEM_TYPE": "VECTORS", "REF_SYSTEM": "ICRF", "REF_PLANE": "FRAME",
        "TIME_TYPE": "TDB", "OUT_UNITS": "KM-S", "VEC_TABLE": "2", "VEC_CORR": "NONE",
        "CSV_FORMAT": "YES", "TLIST_TYPE": "JD", "TLIST": CATALOG_EPOCH
    }
    return HORIZONS + "?" + urlencode({"format": "json", **{key: f"'{value}'" for key, value in options.items()}})


def requests():
    result = {}
    for name, (code, _) in MOONS.items():
        result[f"{name}-center"] = horizon_url("10", code, [CATALOG_EPOCH])
        for axis, (site, _) in SITES.items():
            result[f"{name}-site-{axis}"] = site_url(code, site)
    return result


def acquire(directory):
    for name, url in requests().items():
        receipt = fetch(directory, name, url, attempts=3, timeout=18, max_bytes=128 * 1024)
        raw = read_json(verified_input(directory, receipt))
        if raw.get("error") or "$$SOE" not in raw.get("result", ""):
            raise ValueError(f"{name}: {raw.get('error') or raw.get('result', '')[-900:]}")
        print(f"{name}: {receipt['bytes']} bytes", flush=True)


def state(directory, name, center, target, url=None):
    path, receipt = read_capture(directory, name)
    if url is not None and receipt["url"] != url:
        raise ValueError(f"Unexpected query for {name}")
    raw = read_json(path)
    metadata, rows = parse_horizons(raw, center, target=target)
    header = re.search(r"^Center-site name\s*:\s*(.*)$", raw["result"], re.M)
    metadata["Center-site name"] = header[1].strip() if header else ""
    return np.asarray(at_sample(rows, CATALOG_EPOCH).values), metadata, receipt


def angle(vector, direction):
    cosine = (vector @ direction) / np.linalg.norm(vector) / np.linalg.norm(direction)
    return math.degrees(math.acos(float(np.clip(cosine, -1, 1))))


def replay(directory, mars, output):
    kernel = mars / "pck00011.tpc"
    if digest(kernel) != PCK_SHA256:
        raise ValueError("The retained NAIF PCK failed integrity verification.")
    historical = mars / "horizons"
    mars_state, _, mars_source = state(historical, "mars-from-sun", 10, 499)
    time = float((epoch(CATALOG_EPOCH) - J2000) * DAY_SECONDS)
    urls = requests()
    records = {}
    spice.kclear()
    spice.furnsh(str(kernel))
    try:
        mars_to_fixed = spice.pxform("J2000", "IAU_MARS", time)
        for name, (code, catalog_id) in MOONS.items():
            key = f"{name}-center"
            sun, _, sun_receipt = state(directory, key, code, 10, urls[key])
            offset, meta, relative_receipt = state(historical, f"{name}-relative", 499, code)
            heliocentric, _, helio_receipt = state(historical, f"{name}-heliocentric", 10, code)
            center_error = max(np.linalg.norm(mars_state[:3] + offset[:3] - heliocentric[:3]),
                               np.linalg.norm(sun[:3] + heliocentric[:3]))
            frame = f"IAU_{name.upper()}"
            to_inertial = spice.pxform(frame, "J2000", time)
            to_body = spice.pxform("J2000", frame, time)
            rotation_error = max(np.max(np.abs(to_body - to_inertial.T)),
                                 np.max(np.abs(to_inertial.T @ to_inertial - np.eye(3))),
                                 abs(np.linalg.det(to_inertial) - 1))
            axes = {}
            for axis, (_, direction) in SITES.items():
                key = f"{name}-site-{axis}"
                site, site_meta, capture = state(directory, key, code, 10, urls[key])
                if "user" not in site_meta["Center-site name"].lower():
                    raise ValueError(f"Horizons did not use the requested site for {key}.")
                displacement = sun[:3] - site[:3]
                predicted = to_inertial @ direction
                axes[axis] = {"errorKm": float(np.linalg.norm(displacement - predicted)),
                              "horizonsIcrfKm": displacement.tolist(),
                              "spiceIcrfKm": predicted.tolist(), "source": capture}
            parent_direction = to_body @ -offset[:3]
            sun_direction = to_body @ (sun[:3] / np.linalg.norm(sun[:3]))
            max_axis_error = max(axis["errorKm"] for axis in axes.values())
            records[name] = {
                "catalogId": catalog_id, "naifId": code, "frame": frame,
                "status": "passed" if center_error <= MAX_CENTER_ERROR_KM and rotation_error <= 1e-12
                and max_axis_error <= MAX_SITE_ERROR_KM else "withheld",
                "centerDistanceKm": float(np.linalg.norm(offset[:3])),
                "marsRelativeIcrfStateKmAndKmPerS": offset.tolist(),
                "marsRelativeIauMarsPositionKm": (mars_to_fixed @ offset[:3]).tolist(),
                "bodyFixedToIcrf": to_inertial.tolist(), "bodiesFrameDeterminantErrorBound": float(rotation_error),
                "centerClosureErrorKm": float(center_error), "maximumAxesErrorKm": max_axis_error, "axes": axes,
                "degreesFromPrimeMeridianToMars": angle(parent_direction, [1, 0, 0]),
                "sunUnitVectorInMoonFrame": sun_direction.tolist(),
                "positionHeader": meta, "sources": [mars_source, relative_receipt, helio_receipt, sun_receipt]
            }
    finally:
        spice.kclear()
    result = {"status": "passed" if all(r["status"] == "passed" for r in records.values()) else "withheld",
              "julianDateTdb": CATALOG_EPOCH, "pckSha256": PCK_SHA256,
              "limits": {"siteErrorKm": MAX_SITE_ERROR_KM, "centerErrorKm": MAX_CENTER_ERROR_KM},
              "scope": "Geometric centers and modeled IAU axes at one fixed TDB epoch. Mesh and imagery registration are independent.",
              "moons": records}
    write_json(output, result)
    for name, data in records.items():
        print(name, data["status"], round(data["centerDistanceKm"], 3), data["maximumAxesErrorKm"])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    sub.add_parser("acquire").add_argument("directory", type=Path)
    offline = sub.add_parser("replay")
    for argument in ("directory", "mars", "output"):
        offline.add_argument(argument, type=Path)
    args = vars(parser.parse_args())
    if args.pop("mode") == "acquire":
        acquire(**args)
    else:
        raise SystemExit(replay(**args)["status"] != "passed")
