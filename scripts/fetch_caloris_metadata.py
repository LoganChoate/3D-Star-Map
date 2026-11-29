"""Retain product metadata used in the Mercury distribution review."""
import argparse
import concurrent.futures
import hashlib
import json
from pathlib import Path
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

astro = "https://astrogeology.usgs.gov/search/map/"
search = "https://data.nasa.gov/api/3/action/package_search"
sources = {
    "usgs-bdr.html": (astro + "mercury_messenger_mdis_global_basemap_bdr_166m", {}),
    "usgs-loi.html": (astro + "mercury_messenger_mdis_basemap_loi_global_mosaic_166m", {}),
    "usgs-dem.html": (astro + "mercury_messenger_global_dem_665m", {}),
    "nasa-bdr.json": (search, {"q": 'title:"MESSENGER MDIS MAP PROJECTED BASEMAP RDR"', "rows": 20}),
    "nasa-loi.json": (search, {"q": 'title:"MESS MDIS MAP PROJ LOW-INCIDENCE ANGLE BASEMAP RDR"', "rows": 20}),
    "nasa-dem.json": (search, {"q": 'title:"MESSENGER MERCURY MDIS LEVEL 5 DEM"', "rows": 20}),
    "nasa-science-license.html": ("https://science.data.nasa.gov/about/license", {}),
    "usgs-copyrights.html": ("https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits", {}),
    "caloris-montes.html": ("https://planetarynames.wr.usgs.gov/Feature/978", {}),
    "caloris-planitia.html": ("https://planetarynames.wr.usgs.gov/Feature/979", {}),
}

def retrieve(root, item):
    name, (url, params) = item
    with requests.Session() as session:
        session.headers["User-Agent"] = "GalaxyMap-SourceReview/1.0"
        session.mount("https://", HTTPAdapter(max_retries=Retry(total=2, backoff_factor=2,
            status_forcelist=(429, 502, 503, 504))))
        response = session.get(url, params=params, timeout=(10, 30))
        response.raise_for_status()
        if name.endswith(".json"):
            if not response.json()["success"] or not response.json()["result"]["results"]:
                raise ValueError("No records in " + name)
        elif len(response.content) < 5000:
            raise ValueError("Missing record in " + name)
        (root / name).write_bytes(response.content)
        return name, {"url": response.url, "bytes": len(response.content), "sha256": hashlib.sha256(response.content).hexdigest()}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path, help="New directory for dated source snapshots")
    root = parser.parse_args().cache
    root.mkdir(parents=True, exist_ok=True)
    if any(root.iterdir()):
        parser.error("Choose an empty destination to preserve earlier source snapshots.")
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        metadata = dict(pool.map(lambda item: retrieve(root, item), sources.items()))
    (root / "retrieval.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    print("Retrieved", len(metadata), "source records.")
