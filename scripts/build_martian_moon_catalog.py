"""Project the verified Martian moon records onto the J2000 map and 2026 close-up dossier."""

import json
import math

from build_exploration_catalog import ROOT, digest, parse_vector, query


def read(name):
    return json.loads((ROOT / name).read_bytes())


def build():
    solar = read("data/exploration-catalog.json")["solar"]
    mars = next(body for body in solar["objects"] if body["id"] == "solar:mars")
    physical = read("docs/phase7-mars-source-checkpoint.json")["moonDossiers"]
    geometry = read("docs/phase7-martian-moon-geometry.json")
    placement = read("docs/phase7-martian-moon-placement.json")
    source = read("docs/phase7-martian-moon-sources.json")
    assert geometry["status"] == placement["status"] == source["status"] == "passed"
    assert geometry["julianDateTdb"] == placement["julianDateTdb"]
    result = {key: solar[key] for key in ("epochJD", "frame", "timeScale", "units")}
    result["objects"] = []
    for slug, title in [("phobos", "Phobos"), ("deimos", "Deimos")]:
        facts = physical[slug]["physical"]
        shape = source["sbmt"][slug]
        state = geometry["moons"][slug]
        code = int(facts["bodyCode"])
        sun_file = f"data/horizons/martian-moons/{slug}-10.txt"
        mars_file = f"data/horizons/martian-moons/{slug}-499.txt"
        sun_raw, mars_raw = ((ROOT / name).read_bytes() for name in (sun_file, mars_file))
        position = parse_vector(sun_raw.decode(), code)
        relative = parse_vector(mars_raw.decode(), code, "Mars (499)")
        composed = [parent + child for parent, child in zip(mars["position"], relative)]
        if math.dist(composed, position) * 149597870.7 > 0.001:
            raise ValueError(f"{title} Mars-relative J2000 check failed")
        result["objects"].append({
            "id": state["catalogId"], "name": title, "kind": "natural satellite", "parentId": "solar:mars",
            "position": position, "horizonsTarget": str(code),
            "rawFile": sun_file, "rawSha256": digest(sun_raw),
            "parentRawFile": mars_file, "parentRawSha256": digest(mars_raw),
            "radiusKm": float(facts["meanRadiusKm"]), "radiusDefinition": "Mean radius",
            "radiusUncertaintyKm": float(facts["radiusUncertainty"]),
            "densityGPerCm3": float(facts["meanDensityGPerCm3"]), "densityUncertaintyGPerCm3": float(facts["densityUncertainty"]),
            "gmKm3PerS2": float(facts["gmKm3PerS2"]), "gmUncertaintyKm3PerS2": float(facts["gmUncertainty"]),
            "description": f"{title} is the {'inner' if slug == 'phobos' else 'outer'} natural moon of Mars.",
            "sources": [
                {"label": "JPL Horizons · map position from the Sun", "url": query(code)},
                {"label": "JPL Horizons · map position from Mars", "url": query(code, 499)},
                {"label": "JPL satellite physical parameters", "url": "https://ssd.jpl.nasa.gov/sats/phys_par/"},
                {"label": "Ernst et al. · shape and relative albedo", "url": "https://doi.org/10.1186/s40623-023-01814-7"},
                {"label": "SBMT model releases", "url": "https://sbmt.jhuapl.edu/shared-files/"},
            ],
            "review": {
                "julianDateTdb": float(geometry["julianDateTdb"]), "epochLabel": "November 26, 2026 at 00:00 TDB",
                "positionFrame": "Mars-centered ICRF", "marsRelativePositionKm": state["marsRelativeIcrfStateKmAndKmPerS"][:3],
                "marsCenterDistanceKm": state["centerDistanceKm"], "solarVisibility": placement["moons"][slug]["solarVisibility"],
                "bodyFrame": state["frame"], "axisExtentsKm": shape["geometry"]["axisExtentsKm"],
                "reportedAlbedoAreaFraction": shape["coloring"]["finiteAlbedoSurfaceFraction"],
                "shapeProduct": shape["geometry"]["filename"],
            },
        })
    output = ROOT / "data/martian-moons.json"
    output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    build()
