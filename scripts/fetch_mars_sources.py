"""Retain the approved Mars masters with resumable, version-bound byte ranges."""

import argparse
from contextlib import closing
import hashlib
import http.client
import json
from pathlib import Path
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from catalog_ingest import read_json
from catalog_releases import DEFAULT_RESERVE, durable_json, require_disk, writer_lock


MIB = 1024 ** 2
ARCHIVE = "https://asc-pds-services.s3.us-west-2.amazonaws.com/mosaic"
PRODUCTS = {
    "viking": {
        "file": "Mars_Viking_MDIM21_Mosaic_global_232m.tif", "bytes": 4247470869,
        "etag": '"240d78787b434f0dfba602faa5763d8d-507"',
        "productPage": "https://astrogeology.usgs.gov/search/map/viking_mdim2_1_grayscale_global_mosaic_232m",
    },
    "mola": {
        "file": "Mars_MGS_MOLA_DEM_mosaic_global_463m.tif", "bytes": 2125771142,
        "etag": '"cccf7001294ee9f503b13318eab83086-254"',
        "productPage": "https://astrogeology.usgs.gov/search/map/mars_mgs_mola_dem_463m",
    },
}


def hashes(path):
    sha = hashlib.sha256()
    md5_parts = hashlib.md5(usedforsecurity=False)
    count = 0
    with path.open("rb") as stream:
        while block := stream.read(8 * MIB):
            sha.update(block)
            md5_parts.update(hashlib.md5(block, usedforsecurity=False).digest())
            count += 1
    return sha.hexdigest(), f'"{md5_parts.hexdigest()}-{count}"'


def retrieve(root, name):
    plan = PRODUCTS[name]
    final = root / plan["file"]
    part = final.with_suffix(".tif.part")
    receipt = final.with_suffix(".tif.source.json")
    state = final.with_suffix(".tif.transfer.json")
    etag, total = plan["etag"], plan["bytes"]
    url = f"{ARCHIVE}/{final.name}"
    identity = {**plan, "url": url}
    with writer_lock(root / f".{name}-writer"):
        if state.exists() and read_json(state) != identity:
            raise ValueError(f"Version change for {name}. Preserve the previous transfer in a separate folder.")
        if part.exists() and not state.exists():
            raise ValueError(f"The partial {name} transfer has no version receipt.")
        require_disk(root, 0 if final.exists() else max(0, total - (part.stat().st_size if part.exists() else 0)),
                     DEFAULT_RESERVE)
        if not final.exists():
            durable_json(state, identity)
            attempts = 0
            while (offset := part.stat().st_size if part.exists() else 0) < total:
                end = min(offset + 128 * MIB, total) - 1
                request = Request(url, headers={"Range": f"bytes={offset}-{end}", "If-Match": etag,
                                                "Accept-Encoding": "identity", "User-Agent": "GalaxyMap-Mars/1.0"})
                remaining = end + 1 - offset
                try:
                    with closing(urlopen(request, timeout=50)) as response:
                        if (response.status != 206 or response.headers.get("ETag") != etag
                                or response.headers.get("Content-Range") != f"bytes {offset}-{end}/{total}"
                                or int(response.headers.get("Content-Length", 0)) != remaining
                                or response.headers.get("Content-Encoding", "identity").lower() != "identity"):
                            raise ValueError(f"The archive did not return the pinned byte range for {name}.")
                        with part.open("ab") as stream:
                            while remaining:
                                block = response.read1(min(MIB, remaining))
                                if not block:
                                    raise ConnectionError("Transfer ended before its advertised endpoint.")
                                stream.write(block)
                                remaining -= len(block)
                    attempts = 0
                    print(f"{name}: {end + 1:,}/{total:,} ({100 * (end + 1) / total:.1f}%)", flush=True)
                except (URLError, ConnectionError, TimeoutError, http.client.HTTPException) as error:
                    attempts += 1
                    if attempts == 4 or isinstance(error, HTTPError) and error.code not in {408, 429, 500, 502, 503, 504}:
                        raise
                    retry_after = error.headers.get("Retry-After") if isinstance(error, HTTPError) else None
                    if retry_after and (not retry_after.isdecimal() or int(retry_after) > 60):
                        raise
                    print(f"{name}: attempt interrupted ({type(error).__name__}); rechecking retained bytes", flush=True)
                    time.sleep(max(2 ** attempts, int(retry_after or 0)))
        path = final if final.exists() else part
        if path.stat().st_size != total:
            raise ValueError(f"Unexpected {name} file size: {path.stat().st_size}.")
        sha, multipart = hashes(path)
        if multipart != etag:
            raise ValueError(f"{name} does not match the archive's pinned multipart ETag.")
        result = {**identity, "sha256": sha, "verifiedMultipartEtag": multipart, "multipartChunkBytes": 8 * MIB}
        if receipt.exists() and read_json(receipt) != result:
            raise ValueError(f"The {name} source receipt does not match the retained bytes.")
        if path != final:
            part.rename(final)
        durable_json(receipt, result)
        print(json.dumps({"source": name, "bytes": total, "sha256": sha, "etag": multipart}), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("source", choices=tuple(PRODUCTS))
    args = parser.parse_args()
    retrieve(args.root, args.source)
