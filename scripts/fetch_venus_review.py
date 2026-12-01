"""Cache the primary Venus products and their product-level reuse records."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import file_digest
import json
from pathlib import Path
import re
import time

import requests

USGS = "https://asc-pds-services.s3.us-west-2.amazonaws.com/mosaic/"
JAXA = "https://data.darts.isas.jaxa.jp/pub/pds3/extras/vco_uvi_l3_v1.1/vcouvi_7008/"
PDS_PORTAL = "https://data.nasa.gov/dataset/"
OBSERVATIONS = {"20161031_153215":"r0031","20161031_173216":"r0031",
                "20160616_091729":"r0018","20190704_170449":"r0120"}
C3 = "Venus_Magellan_C3-MDIR_Global_Mosaic_2025m.tif"
GTDR = "Venus_Magellan_Topography_Global_4641m_v02.tif"
FMAP = "Venus_Magellan_LeftLook_mosaic_global_75m.tif"
SMALL = {
    "uvi-license.html": "https://darts.isas.jaxa.jp/doi/vco/vco-00016.html",
    "gtdr.html": "https://astrogeology.usgs.gov/search/map/venus_magellan_global_topography_4641m",
    "c3.html": "https://astrogeology.usgs.gov/search/map/venus_magellan_global_c3_mdir_mosaic_2025m",
    "fmap.html": "https://astrogeology.usgs.gov/search/map/venus_magellan_sar_fmap_left_look_global_mosaic_75m",
    "gtdr-nasa.html": PDS_PORTAL + "mgn-v-rdrs-5-global-data-record-topographic-v1-0",
    "c3-nasa.html": PDS_PORTAL + "mgn-v-radar-system-derived-midr-compressed-thrice-v1-0",
    "fmap-nasa.html": PDS_PORTAL + "mgn-v-rdrs-derived-digital-image-map-data-record-v1-0",
    "c3.lbl": "https://astrogeology.usgs.gov/ckan/dataset/bf10c4f9-7587-4357-b0d9-81d5b6e6637c/resource/8bfa6f51-41e4-4e1c-813b-7428dfc2f60f/download/venus_magellan_c3-mdir_global_mosaic_2025m_pds3.lbl",
    "gtdr.lbl": "https://astrogeology.usgs.gov/ckan/dataset/7f4037e5-6b34-4e12-b0f5-866beda55dc1/resource/0b8dd6f8-e923-438b-8824-869afecc0345/download/venus_magellan_topography_global_4641m_v02_pds3.lbl",
    "gtdr-gapfilled.lbl": "https://astrogeology.usgs.gov/ckan/dataset/7f4037e5-6b34-4e12-b0f5-866beda55dc1/resource/49dd2f2c-3042-4664-83fe-639227eb2315/download/venus_magellan_topography_global_4641m_gapfilled_v02_pds3.lbl",
    "fmap.lbl": "https://astrogeology.usgs.gov/ckan/dataset/dbef2da4-5ed3-4d99-b7bb-5391ee8d5f10/resource/10b6a77d-eecd-4aee-b04c-684fdcbc14e8/download/venus_magellan_leftlook_mosaic_global_75m_pds3.lbl",
    "mead.html": "https://planetarynames.wr.usgs.gov/Feature/3787",
    "isabella.html": "https://planetarynames.wr.usgs.gov/Feature/2723",
    "klenova.html": "https://planetarynames.wr.usgs.gov/Feature/3063",
}
for observation, orbit in OBSERVATIONS.items():
    for level in ("l3b","l3bx"):
        name = f"uvi_{observation}_365_{level}_v21"
        SMALL[name+".nc"] = JAXA + f"data/{level}/netcdf/{orbit}/{name}.nc"
        SMALL[name+"_header.txt"] = JAXA + f"browse/{level}/netcdf/{orbit}/{name}_header.txt"


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream,"sha256").hexdigest()


def write_json(path, data):
    stage = path.with_suffix(".tmp")
    stage.write_text(json.dumps(data,indent=2)+"\n",encoding="utf-8",newline="\n")
    for attempt in range(8):
        try:
            stage.replace(path)
            return
        except PermissionError:
            if attempt==7:
                raise
            time.sleep(.15*(attempt+1))


def fetch(directory, name, url, known=None):
    target = directory/name
    if known and target.is_file() and target.stat().st_size==known["bytes"] and sha(target)==known["sha256"]:
        return known
    temp = target.with_suffix(target.suffix+".part")
    identity = temp.with_suffix(temp.suffix+".json")
    for attempt in range(7):
        try:
            offset = temp.stat().st_size if temp.exists() and identity.exists() else 0
            prior = json.loads(identity.read_bytes()) if offset else {}
            if prior.get("source")!=url or not prior.get("etag"):
                offset = 0
            headers = {"Accept-Encoding":"identity"}
            if offset:
                headers.update({"Range":f"bytes={offset}-","If-Range":prior["etag"]})
            with requests.get(url,headers=headers,stream=True,timeout=(14,45)) as response:
                response.raise_for_status()
                etag = response.headers.get("ETag")
                content_range = response.headers.get("Content-Range")
                if response.status_code==206:
                    match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)",content_range or "")
                    if not offset or not match or int(match[1])!=offset or etag!=prior["etag"]:
                        raise ValueError("Unexpected response for resume")
                    total = int(match[3])
                else:
                    offset = 0
                    total = int(response.headers.get("Content-Length",0))
                write_json(identity,{"source":url,"etag":etag})
                with temp.open("ab" if offset else "wb") as stream:
                    for data in response.iter_content(256*1024):
                        stream.write(data)
                if total and temp.stat().st_size!=total:
                    raise ValueError("Partial response")
                with temp.open("rb") as stream:
                    header = stream.read(8)
                if name.endswith(".tif") and header[:4] not in (b"II*\0",b"II+\0"):
                    raise ValueError("Expected a little-endian TIFF")
                if name.endswith(".nc") and header[:3]!=b"CDF" and header!=b"\x89HDF\r\n\x1a\n":
                    raise ValueError("Expected NetCDF bytes")
                temp.replace(target)
                print(f"Fetched {name}: {target.stat().st_size:,} bytes",flush=True)
                return {"source":url,"resolved":response.url,"etag":etag,"bytes":target.stat().st_size,"sha256":sha(target)}
        except (requests.RequestException,OSError,ValueError) as error:
            if attempt==6:
                raise
            print(f"Retry {name}: {str(error)[:200]}",flush=True)
            time.sleep(min(2**attempt,20))


def acquire(directory):
    directory.mkdir(parents=True,exist_ok=True)
    path = directory/"retrieval.json"
    existing = json.loads(path.read_bytes()) if path.exists() else {}
    objects = {**SMALL,C3:USGS+C3,GTDR:USGS+GTDR}
    from concurrent.futures import as_completed
    with ThreadPoolExecutor(6) as pool:
        jobs = {pool.submit(fetch,directory,name,url,existing.get(name)):name for name,url in objects.items()}
        for job in as_completed(jobs):
            existing[jobs[job]] = job.result()
            write_json(path,existing)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_cache",type=Path)
    acquire(parser.parse_args().source_cache)
