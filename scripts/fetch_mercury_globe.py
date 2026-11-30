"""Resume and verify the two USGS Mercury globe GeoTIFF downloads."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import file_digest, sha256
import json
from pathlib import Path
import time

import requests

BASE = "https://asc-pds-services.s3.us-west-2.amazonaws.com/mosaic/"
SOURCES = {
    "loi": ("Mercury_MESSENGER_MDIS_Basemap_LOI_Mosaic_Global_166m.tif", 4247471083,
            '"7156f92a0e45a617ea2929573405cf55-507"'),
    "dem": ("Mercury_Messenger_USGS_DEM_Global_665m_v2.tif", 530934581,
            '"310bf08bf1388369d2e31b1379739bf4-64"'),
}
CHUNK = 8 * 1024**2


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def save_json(path, result):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    temp.replace(path)


def fetch_block(task):
    key, filename, size, etag, offset, cache = task
    limit = min(offset + CHUNK, size) - 1
    path = cache / f"{key}-{offset:010}.bin"
    receipt = path.with_suffix(".sha256")
    if (receipt.exists() and path.exists() and path.stat().st_size == limit-offset+1
            and digest(path) == receipt.read_text().strip()):
        return path
    for attempt in range(9):
        try:
            headers = {"Range": f"bytes={offset}-{limit}", "If-Match": etag, "Accept-Encoding": "identity"}
            with requests.get(BASE + filename, headers=headers, stream=True, timeout=(10, 45)) as response:
                if (response.status_code != 206 or response.headers.get("ETag") != etag
                        or response.headers.get("Content-Range") != f"bytes {offset}-{limit}/{size}"):
                    raise RuntimeError(f"Unexpected HTTP response {response.status_code} for {key} at {offset}")
                temp = path.with_suffix(".part")
                block_hash = sha256()
                with temp.open("wb") as output:
                    for chunk in response.iter_content(256 * 1024):
                        block_hash.update(chunk)
                        output.write(chunk)
                if temp.stat().st_size != limit-offset+1:
                    raise RuntimeError(f"Truncated range for {key} at {offset}")
                temp.replace(path)
                receipt.write_text(block_hash.hexdigest(), encoding="ascii")
                return path
        except (requests.RequestException, RuntimeError, OSError) as error:
            if attempt == 8:
                raise
            print(f"Retry {key} {offset}: {str(error)[:240]}", flush=True)
            time.sleep(min(2**attempt, 20))


def acquire(directory, workers):
    from concurrent.futures import as_completed
    directory.mkdir(parents=True, exist_ok=True)
    cache = directory / "ranges"
    cache.mkdir(exist_ok=True)
    tasks = [(key, filename, size, etag, offset, cache)
             for key,(filename,size,etag) in SOURCES.items() for offset in range(0,size,CHUNK)]
    # Alternate between products so terrain can progress while the large mosaic transfers.
    tasks.sort(key=lambda task: (task[4], task[0]))
    total = sum(entry[1] for entry in SOURCES.values())
    received = 0
    thresholds = iter((50, 75, 100))
    threshold = next(thresholds)
    paths = {key: [] for key in SOURCES}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(fetch_block, task): task[0] for task in tasks}
        for future in as_completed(futures):
            path = future.result()
            paths[futures[future]].append(path)
            received += path.stat().st_size
            if threshold and received * 100 >= total * threshold:
                print(f"MILESTONE {threshold}: {received:,}/{total:,} bytes", flush=True)
                threshold = next(thresholds, None)
            if len(paths[futures[future]]) % 8 == 0:
                save_json(directory / "progress.json", {"verifiedRangeBytes": received, "totalBytes": total})
    report = {}
    for key, (filename, size, etag) in SOURCES.items():
        target = directory / filename
        temp = target.with_suffix(".assembling")
        expected = sha256()
        with temp.open("wb") as output:
            for part in sorted(paths[key]):
                with part.open("rb") as source:
                    while data := source.read(1024**2):
                        expected.update(data)
                        output.write(data)
        if temp.stat().st_size != size or digest(temp) != expected.hexdigest():
            raise ValueError(f"Assembled bytes failed verification for {key}")
        # The USGS S3 ETags are multipart MD5 using the same 8 MiB boundaries.
        import hashlib
        with temp.open("rb") as stream:
            part_md5 = [hashlib.md5(data, usedforsecurity=False).digest()
                        for data in iter(lambda: stream.read(CHUNK), b"")]
        multipart_etag = f'"{hashlib.md5(b"".join(part_md5), usedforsecurity=False).hexdigest()}-{len(part_md5)}"'
        if multipart_etag != etag:
            raise ValueError(f"Full archive multipart checksum differs for {key}: {multipart_etag}")
        temp.replace(target)
        report[key] = {"url": BASE+filename, "file": filename, "bytes": size, "sha256": expected.hexdigest(),
                       "verifiedMultipartETag": multipart_etag}
    save_json(directory / "mercury-globe-download.json", report)
    save_json(directory / "progress.json", {"verifiedRangeBytes": total, "totalBytes": total})
    print("VERIFIED both full archive files", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--workers", type=int, default=8)
    options = parser.parse_args()
    acquire(options.directory, options.workers)
