"""Finish the approved Mars transfers and build the local review when gates pass."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

from catalog_acquire import digest
from catalog_ingest import read_json
from fetch_mars_sources import PRODUCTS, retrieve


def finish_source(root, key):
    # A previously launched transfer owns this byte stream until it exits.
    until = time.monotonic() + 8 * 3600
    waiting = False
    while True:
        try:
            return retrieve(root, key)
        except sqlite3.OperationalError as error:
            if "locked" not in str(error).lower() or time.monotonic() >= until:
                raise
            if not waiting:
                print(f"{key}: waiting for the existing transfer writer", flush=True)
                waiting = True
            time.sleep(25)


def run(source, project, proof, blender):
    frame = source / "mars-frame-verification.json"
    if read_json(frame)["status"] != "passed":
        raise ValueError("An accepted Mars frame receipt is required.")
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda key: finish_source(source, key), PRODUCTS))
    sys.path.insert(0, str(source / "deps"))
    from prepare_mars_rasters import build as prepare

    derivatives = project / "derivatives-v1"
    manifest = derivatives / "manifest.json"
    if not derivatives.exists():
        prepare(source, derivatives, frame)
    else:
        retained = read_json(manifest)
        if retained["status"] != "passed" or retained["frameReceiptSha256"] != digest(frame):
            raise ValueError("The existing derivatives need review before reuse.")
    output = project / "mars-v1-review.blend"
    if output.exists():
        saved = read_json(proof / "mars-blender-review.json")
        if saved["sha256"] != digest(output) or saved["inputManifestSha256"] != digest(manifest):
            raise ValueError("The saved Blender project needs review before reuse.")
        print(f"Existing verified local review project: {output}", flush=True)
        return
    script = Path(__file__).with_name("build_mars_review.py")
    subprocess.run([str(blender), "--background", "--factory-startup", "--python-exit-code", "1",
                    "--python", str(script), "--", str(derivatives), str(frame), str(output), str(proof)],
                   check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "project", "proof", "blender"):
        parser.add_argument(name, type=lambda value: Path(value).resolve())
    run(**vars(parser.parse_args()))
