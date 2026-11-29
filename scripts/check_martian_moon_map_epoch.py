"""Replay both Mars moons' heliocentric J2000 map positions from retained Horizons text."""

import argparse
import csv
from decimal import Decimal
import json
from pathlib import Path
import re

from catalog_acquire import digest, write_json
from trajectory_models import AU_KM, DAY_SECONDS, J2000


ROOT = Path(__file__).resolve().parents[1]
TARGETS = {"moon:mars:i": ("phobos", 401), "moon:mars:ii": ("deimos", 402)}
MAX_POSITION_KM = Decimal("0.0001")
MAX_VELOCITY_KM_S = Decimal("1e-9")
KM_PER_AU = Decimal(str(AU_KM))


def capture(path, expected_hash, target, center):
    if digest(path) != expected_hash:
        raise ValueError(f"{path.name}: source bytes differ from the runtime catalog hash")
    text = path.read_text(encoding="utf-8")
    fields = dict((key.strip(), value.strip()) for key, value in
                  re.findall(r"^([A-Za-z][A-Za-z -]*?)\s*:\s*([^\n]+)$", text, re.MULTILINE))
    required = {"API SOURCE": "NASA/JPL Horizons API", "Center-site name": "BODY CENTER",
                "Output units": "AU-D", "Output type": "GEOMETRIC cartesian states",
                "Output format": "2 (position and velocity)", "Reference frame": "Ecliptic of J2000.0"}
    if any(fields.get(key) != value for key, value in required.items()):
        raise ValueError(f"{path.name}: incorrect Horizons source, center, units, frame or output type")
    for key, identifier in [("Target body name", target), ("Center body name", center)]:
        if not re.search(rf"\({identifier}\)\s*(?:\{{|$)", fields[key]):
            raise ValueError(f"{path.name}: incorrect {key}")
    if not re.search(r"^\s*X-axis\s*:\s*ICRF\s*$", text, re.MULTILINE):
        raise ValueError(f"{path.name}: missing ICRF X-axis declaration")
    tables = re.findall(r"^\$\$SOE\n(.*?)^\$\$EOE$", text, re.DOTALL | re.MULTILINE)
    headings = [row for row in csv.reader(text.splitlines(), skipinitialspace=True)
                if row and row[0].strip() == "JDTDB"]
    if len(tables) != 1 or headings != [["JDTDB", "Calendar Date (TDB)", "X", "Y", "Z", "VX", "VY", "VZ", ""]]:
        raise ValueError(f"{path.name}: unexpected Horizons table or headings")
    row, = csv.reader(tables[0].strip().splitlines(), skipinitialspace=True)
    if len(row) != 9 or row[-1].strip() or Decimal(row[0]) != J2000:
        raise ValueError(f"{path.name}: expected one J2000 sample")
    state = tuple(Decimal(s) for s in row[2:8])
    if not all(v.is_finite() for v in state):
        raise ValueError(f"{path.name}: nonfinite state")
    return state


def norm(values):
    return sum(v * v for v in values).sqrt()


def replay():
    solar = json.loads((ROOT / "data/exploration-catalog.json").read_bytes())["solar"]
    companion = json.loads((ROOT / "data/martian-moons.json").read_bytes())
    review_frames = json.loads((ROOT / "docs/phase7-martian-moon-geometry.json").read_bytes())
    if any(companion[k] != solar[k] for k in ("epochJD", "timeScale", "frame", "units")):
        raise ValueError("Mars and its moons must share the map's epoch, time scale, frame and units")
    if companion["epochJD"] != J2000 or companion["timeScale"] != "TDB" or companion["units"] != "AU":
        raise ValueError("Expected the frozen heliocentric J2000 TDB map in AU")
    mars, = [obj for obj in solar["objects"] if obj["id"] == "solar:mars"]
    parent = capture(ROOT / mars["rawFile"], mars["rawSha256"], 499, 10)
    if mars["position"] != list(map(float, parent[:3])):
        raise ValueError("Runtime Mars position differs from its retained Sun-centered sample")
    if sorted(row["id"] for row in companion["objects"]) != sorted(TARGETS):
        raise ValueError("Expected exactly one record for each Martian moon")

    checks = {}
    for moon in companion["objects"]:
        name, code = TARGETS[moon["id"]]
        if moon["parentId"] != mars["id"] or str(moon["horizonsTarget"]) != str(code):
            raise ValueError(f"{name}: incorrect parent identity or Horizons target")
        direct = capture(ROOT / moon["rawFile"], moon["rawSha256"], code, 10)
        relative = capture(ROOT / moon["parentRawFile"], moon["parentRawSha256"], code, 499)
        if moon["position"] != list(map(float, direct[:3])):
            raise ValueError(f"{name}: runtime position differs from the direct J2000 vector")
        review = moon["review"]
        separate_epoch = Decimal(review_frames["julianDateTdb"])
        archived = review_frames["moons"][name]
        if (separate_epoch == J2000 or Decimal(str(review["julianDateTdb"])) != separate_epoch
                or review["positionFrame"] != "Mars-centered ICRF"
                or review["marsRelativePositionKm"] != archived["marsRelativeIcrfStateKmAndKmPerS"][:3]):
            raise ValueError(f"{name}: the close-up must use its separate review epoch and Mars-relative ICRF state")
        # Preserve Horizons' published decimal digits before subtracting heliocentric coordinates.
        delta = [sun - mars_value - offset for sun, mars_value, offset in zip(direct, parent, relative)]
        pos_error = norm(delta[:3]) * KM_PER_AU
        vel_error = norm(delta[3:]) * KM_PER_AU / DAY_SECONDS
        if pos_error > MAX_POSITION_KM or vel_error > MAX_VELOCITY_KM_S:
            raise ValueError(f"{name}: direct and composed ephemeris vectors disagree")
        checks[name] = {"catalogId": moon["id"], "targetNaifId": code,
                        "marsCenterDistanceKm": float(norm(relative[:3]) * KM_PER_AU),
                        "positionClosureKm": float(pos_error), "velocityClosureKmPerS": float(vel_error),
                        "directSourceSha256": moon["rawSha256"], "relativeSourceSha256": moon["parentRawSha256"]}
    return {"status": "passed", "epochJdTdb": str(J2000), "frame": solar["frame"],
            "reviewEpochJdTdb": review_frames["julianDateTdb"], "reviewPositionFrame": "Mars-centered ICRF",
            "sourceUnits": "AU-D", "marsSourceSha256": mars["rawSha256"], "moons": checks,
            "positionLimitKm": float(MAX_POSITION_KM), "velocityLimitKmPerS": float(MAX_VELOCITY_KM_S),
            "scope": "J2000 map positions and state-vector consistency at one instant. "
                     "Closure is a numerical consistency diagnostic. The local lighting proof uses a separate epoch."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    output = parser.parse_args().output
    result = replay()
    write_json(output, result)
    print(json.dumps(result, indent=2))
