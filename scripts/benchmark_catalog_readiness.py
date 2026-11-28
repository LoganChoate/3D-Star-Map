"""Measure the catalog workbench and offline release workflow against a frozen policy."""

import argparse
from contextlib import closing, contextmanager
import ctypes
import json
import math
from multiprocessing import get_context
import os
from pathlib import Path
import platform
import shutil
import sqlite3
from statistics import median
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import perf_counter
from urllib.parse import urlencode
from urllib.request import ProxyHandler, build_opener

from benchmark_catalog_search import peak_bytes
from catalog_acquire import digest, write_json
from catalog_ingest import build as ingest, read_json
from catalog_releases import accept, open_accepted, rollback
from catalog_search_index import build as build_index
from catalog_workbench import Workbench, handler, ThreadingHTTPServer


REPO = Path(__file__).resolve().parents[1]
ASSETS = REPO / "catalog" / "asset-sources.json"
POLICY = REPO / "catalog" / "data-readiness-step7-policy.json"
MIB = 1024 ** 2
GIB = 1024 ** 3
CLIENT = build_opener(ProxyHandler({}))
WORKLOAD = (
    ("exact", "objects", {"q": "Ceres", "mode": "exact"}),
    ("exact", "objects", {"q": "solar:pluto", "mode": "exact"}),
    ("exact", "objects", {"q": "95P", "mode": "exact"}),
    ("exact", "objects", {"q": "S/2000 S 8", "mode": "exact"}),
    ("exact", "objects", {"q": "25544", "mode": "exact"}),
    ("exact", "objects", {"q": "Skadi", "mode": "exact"}),
    ("exact", "objects", {"q": "Mars", "mode": "exact"}),
    ("prefix", "objects", {"q": "Apoph"}),
    ("prefix", "objects", {"q": "1999 RQ"}),
    ("prefix", "objects", {"q": "2024 YR"}),
    ("prefix", "objects", {"q": "10000"}),
    ("prefix", "objects", {"q": "20"}),
    ("prefix", "objects", {"q": "zzzz_no_catalog_match"}),
    ("filter", "objects", {"parentName": "Saturn", "kind": "moon"}),
    ("filter", "objects", {"population": "main-belt", "physical": "known"}),
    ("filter", "objects", {"population": "earth-debris", "orbit": "unknown"}),
    ("filter", "objects", {"population": "asteroid-neos", "since": "2025-01-01",
                           "dateBasis": "last-observation-date"}),
    ("filter", "objects", {"validity": "historical-samples"}),
    ("filter", "objects", {"population": "tno", "asset": "known"}),
    ("dossier", "object", {"id": "solar:uranus"}),
    ("dossier", "object", {"id": "norad:25544"}),
    ("dossier", "object", {"id": "solar:mars"}),
    ("asset", "assets", {"target": "Charon", "kind": "terrain"}),
    ("asset", "assets", {"kind": "application-preview"}),
    ("asset", "asset", {"id": "runtime-preview:solar:moon"}),
)


def elapsed(start):
    return (perf_counter() - start) * 1000


def percentiles(values):
    return {"samples": len(values), "p50Ms": round(median(values), 3),
            "p95Ms": round(sorted(values)[math.ceil(.95 * len(values)) - 1], 3),
            "maxMs": round(max(values), 3)}


def hardware():
    cpu = platform.processor()
    total_ram = None
    if os.name == "nt":
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            cpu = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
        status = (ctypes.c_ulonglong * 8)()
        status[0] = ctypes.sizeof(status)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            total_ram = status[1]
    return {"cpu": cpu, "logicalProcessors": os.cpu_count(), "physicalRamBytes": total_ram,
            "os": platform.platform(), "python": platform.python_version(), "sqlite": sqlite3.sqlite_version}


def baseline(output):
    output.parent.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(output.parent)
    with TemporaryDirectory(dir=output.parent, prefix="baseline-") as temp:
        path = Path(temp) / "256mib.bin"
        chunk = bytes(range(256)) * 4096
        started = perf_counter()
        with path.open("wb") as stream:
            for _ in range(256):
                stream.write(chunk)
            stream.flush()
            os.fsync(stream.fileno())
        write_ms = elapsed(started)
        started = perf_counter()
        sha = digest(path)
        read_ms = elapsed(started)
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE samples (id INTEGER PRIMARY KEY, name TEXT)")
        db.executemany("INSERT INTO samples VALUES(?,?)", ((i, f"sample {i}") for i in range(10000)))
        times = []
        for key in range(0, 10000, 100):
            started = perf_counter()
            assert db.execute("SELECT name FROM samples WHERE id=?", (key,)).fetchone()[0] == f"sample {key}"
            times.append(elapsed(started))
    result = {"hardware": hardware(), "driveTotalBytes": free.total, "driveFreeBytes": free.free,
              "sequentialProbe": {"bytes": 256 * MIB, "fsyncWriteMs": round(write_ms, 3),
                                  "readAndSha256Ms": round(read_ms, 3), "sha256": sha,
                                  "cache": "filesystem cache left intact"},
              "sqliteInMemorySingleKey": percentiles(times)}
    write_json(output, result)
    return result


def server_worker(pipe, bundle, index, validation, release_store):
    view = open_accepted(release_store) if release_store else Workbench(bundle, index, validation)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler(view)) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        pipe.send(server.server_port)
        try:
            pipe.recv()
            pipe.send(peak_bytes())
        except (EOFError, BrokenPipeError):
            pass
        finally:
            server.shutdown()
            thread.join()


@contextmanager
def workbench(bundle=None, index=None, validation=None, *, store=None):
    context = get_context("spawn")
    parent, child = context.Pipe()
    worker = context.Process(target=server_worker, args=(child, bundle, index, validation, store))
    worker.start()
    child.close()
    report = {}
    try:
        if not parent.poll(35):
            raise TimeoutError("Workbench child did not start.")
        port = parent.recv()
        yield f"http://127.0.0.1:{port}/api/", report
        parent.send(True)
        if not parent.poll(10):
            raise TimeoutError("Workbench child did not report peak memory.")
        report["peakProcessBytes"] = parent.recv()
    finally:
        parent.close()
        worker.join(2)
        if worker.is_alive():
            worker.terminate()
            worker.join()


def request(url, route, fields=None):
    target = url + route + ("?" + urlencode(fields) if fields else "")
    with CLIENT.open(target, timeout=20) as reply:
        return json.load(reply)


def check_open(url, count):
    settings = request(url, "options")
    page = request(url, "objects")
    assert settings["counts"]["items"] == count and settings["mode"] == "offline"
    assert len(page["items"]) == 30 and page["nextCursor"]
    return settings


def keyset(response):
    if "items" in response:
        keys = tuple(item["id"] for item in response["items"])
        assert len(keys) == len(set(keys))
        return keys
    return (response["id"],)


def validate_workload(results):
    assert results[0] == ["jpl-small-body:20000001"]
    assert results[1] == ["solar:pluto"]
    assert results[4] == ["jpl-small-body:20025544", "norad:25544"]
    assert results[5] == ["moon:saturn:xxvii"]
    assert "solar:mars" in results[6] and not results[12]
    assert len(results[17]) == 15
    assert results[19] == ["solar:uranus"]
    assert results[20] == ["norad:25544"]
    assert len(results[22]) == 1 and "charon" in results[22][0]


def measure_view(bundle, index, validation, policy, *, growth=False):
    count = read_json(index / "manifest.json")["counts"]["items"]
    cold, warm = [], []
    sweeps = {}
    results = None
    flow_times = []
    peaks = []
    for startup in range(policy["coldOpens"] if not growth else policy["growthColdOpens"]):
        started = perf_counter()
        with workbench(bundle, index, validation) as (url, process):
            check_open(url, count)
            cold.append(elapsed(started))
            if startup == 0:
                for _ in range(policy["warmOpens"]):
                    started = perf_counter()
                    check_open(url, count)
                    warm.append(elapsed(started))
                cases = WORKLOAD + (("growth", "objects", {"q": "bench synthetic 0000"}),
                                    ("growth", "objects", {"q": "bench-stress:395483", "mode": "exact"})) if growth else WORKLOAD
                for _ in range(policy["queryRounds"]):
                    answer = []
                    for group, route, fields in cases:
                        started = perf_counter()
                        row = request(url, route, fields)
                        totals = (sweeps.setdefault(group, []), sweeps.setdefault("combined", []))
                        ms = elapsed(started)
                        for series in totals:
                            series.append(ms)
                        answer.append(list(keyset(row)))
                    if results is None:
                        validate_workload(answer)
                        if growth:
                            assert len(answer[-2]) == 30 and answer[-1] == ["bench-stress:395483"]
                        results = answer
                    assert answer == results
                for _ in range(policy["navigationCycles"]):
                    started = perf_counter()
                    query = {"population": "main-belt"}
                    first = request(url, "objects", query)
                    second = request(url, "objects", {**query, "cursor": first["nextCursor"]})
                    assert len(first["items"]) == len(second["items"]) == 30
                    assert not (set(keyset(first)) & set(keyset(second)))
                    assert keyset(request(url, "objects", query)) == keyset(first)
                    dossier = request(url, "object", {"id": "solar:uranus"})
                    assert dossier["scientificReview"]["priorComparison"]
                    catalog_assets = request(url, "assets", {"target": "Charon", "kind": "terrain"})
                    product = request(url, "asset", {"id": catalog_assets["items"][0]["id"]})
                    assert product["localAvailability"]["status"] == "unregistered"
                    assert request(url, "object", {"id": "solar:moon"})["id"] == "solar:moon"
                    flow_times.append(elapsed(started))
        peaks.append(process["peakProcessBytes"])
    return {"objects": count, "coldOpen": percentiles(cold), "warmOpen": percentiles(warm),
            "queries": {group: percentiles(times) for group, times in sweeps.items()},
            "navigation": percentiles(flow_times), "peakProcessBytes": max(peaks),
            "workloadResultIds": results}


def build_growth(index, output, extra):
    output.mkdir()
    path = output / "search.sqlite3"
    shutil.copyfile(index / path.name, path)
    with closing(sqlite3.connect(path)) as db:
        db.executescript("PRAGMA temp_store=FILE; PRAGMA cache_size=-65536;")
        last = db.execute("SELECT max(rid) FROM items").fetchone()[0]
        source_manifest = read_json(index / "manifest.json")
        count = last + extra
        db.execute("""WITH RECURSIVE seq(n) AS (VALUES(1) UNION ALL SELECT n+1 FROM seq WHERE n<?)
            INSERT INTO items(rid,id,name,kind)
            SELECT ?+n,printf('bench-stress:%d',n),printf('Bench Synthetic %07d',n),'synthetic benchmark'
            FROM seq""", (extra, last))
        for expression in ("id", "lower(name)", "'bench cohort ' || ((rid-1) % 293)",
                           "'bench synthetic group ' || ((rid-1) % 713)",
                           "'bench index ' || ((rid-1) % 3031) || '/' || rid"):
            db.execute(f"INSERT INTO terms SELECT {expression},rid FROM items WHERE rid>?", (last,))
        db.execute("INSERT INTO memberships SELECT 'synthetic-stress',rid FROM items WHERE rid>?", (last,))
        db.execute("ANALYZE")
        db.commit()
        actual = db.execute("SELECT count(*) FROM items").fetchone()[0]
        assert actual == source_manifest["counts"]["items"] + extra and db.execute("SELECT max(rid) FROM items").fetchone()[0] == count
        assert db.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    manifest = {**source_manifest, "counts": {**source_manifest["counts"], "items": actual,
                "terms": source_manifest["counts"]["terms"] + 5 * extra,
                "memberships": source_manifest["counts"]["memberships"] + extra},
                "indexBytes": path.stat().st_size, "indexSha256": digest(path),
                "benchmarkOnly": True, "syntheticRecords": extra}
    write_json(output / "manifest.json", manifest)
    return manifest


def record_sizes(root, stop, measured):
    while not stop.is_set():
        owned = 0
        for directory, _, files in os.walk(root):
            for name in files:
                try:
                    owned += (Path(directory) / name).stat().st_size
                except FileNotFoundError:
                    pass
        measured["peakNamedScratchBytes"] = max(measured["peakNamedScratchBytes"], owned)
        measured["minimumVolumeFreeBytes"] = min(measured["minimumVolumeFreeBytes"], shutil.disk_usage(root).free)
        stop.wait(.2)


def rebuild(raw, original, original_index, validation, scratch):
    rebuilt, search, store = (scratch / name for name in ("rebuilt", "search", "store"))
    data = {"peakNamedScratchBytes": 0, "minimumVolumeFreeBytes": shutil.disk_usage(scratch).free}
    stop = Event()
    watcher = Thread(target=record_sizes, args=(scratch, stop, data), daemon=True)
    watcher.start()
    try:
        started = perf_counter()
        source_receipt = ingest(raw, rebuilt)
        data["ingestSeconds"] = round(perf_counter() - started, 3)
        assert source_receipt["catalogSha256"] == read_json(original / "manifest.json")["catalogSha256"]
        started = perf_counter()
        search_receipt = build_index(rebuilt, search, ASSETS)
        data["indexSeconds"] = round(perf_counter() - started, 3)
        assert search_receipt["indexSha256"] == read_json(original_index / "manifest.json")["indexSha256"]
        accept(store, "baseline", original, original_index, validation)
        started = perf_counter()
        promoted = accept(store, "rebuild", rebuilt, search, validation)
        data["updateSeconds"] = round(perf_counter() - started, 3)
        assert promoted["changes"]["compared"] and not any(promoted["changes"]["counts"].values())
        # Damage a manifest in this isolated test store only.
        bad = store / "releases" / "rebuild" / "search" / "manifest.json"
        bad.write_text("{}", encoding="utf-8")
        started = perf_counter()
        with workbench(store=store) as (url, process):
            opened = check_open(url, search_receipt["counts"]["items"])["release"]
            assert opened["id"] == "baseline" and opened["recoveredOffline"]
            assert request(url, "object", {"id": "solar:uranus"})["scientificReview"]["priorComparison"]
            data["offlineFallbackMs"] = round(elapsed(started), 3)
        data["offlineFallbackPeakBytes"] = process["peakProcessBytes"]
        started = perf_counter()
        assert rollback(store)["id"] == "baseline"
        data["explicitRollbackMs"] = round(elapsed(started), 3)
        with workbench(store=store) as (url, _):
            assert check_open(url, search_receipt["counts"]["items"])["release"]["id"] == "baseline"
        data.update({"catalogSha256": source_receipt["catalogSha256"], "indexSha256": search_receipt["indexSha256"],
                     "packageBytes": promoted["storage"]["packageBytes"],
                     "sourceTransferBytes": sum(x["bytes"] for x in source_receipt["inputs"]),
                     "rebuildPeakProcessBytes": peak_bytes(), "quarantinedOrMissing": 0})
    finally:
        stop.set()
        watcher.join()
    return data


def checks(full, growth, process, growth_manifest, limits):
    actual = {
        "fullColdOpenP95Ms": full["coldOpen"]["p95Ms"], "fullWarmOpenP95Ms": full["warmOpen"]["p95Ms"],
        "fullQueryP50Ms": full["queries"]["combined"]["p50Ms"], "fullQueryP95Ms": full["queries"]["combined"]["p95Ms"],
        "fullQueryMaxMs": full["queries"]["combined"]["maxMs"], "fullNavigationP95Ms": full["navigation"]["p95Ms"],
        "fullWorkbenchPeakBytes": full["peakProcessBytes"],
        "growthColdOpenP95Ms": growth["coldOpen"]["p95Ms"], "growthQueryP95Ms": growth["queries"]["combined"]["p95Ms"],
        "growthQueryMaxMs": growth["queries"]["combined"]["maxMs"], "growthNavigationP95Ms": growth["navigation"]["p95Ms"],
        "growthWorkbenchPeakBytes": growth["peakProcessBytes"], "growthIndexBytes": growth_manifest["indexBytes"],
        **{key: process[key] for key in ("ingestSeconds", "indexSeconds", "updateSeconds", "packageBytes",
                                        "sourceTransferBytes", "peakNamedScratchBytes", "rebuildPeakProcessBytes",
                                        "offlineFallbackMs", "explicitRollbackMs")},
    }
    assert set(limits) == set(actual)
    return {name: {"measured": value, "maximum": limits[name], "pass": value <= limits[name]}
            for name, value in actual.items()}


def run(raw, bundle, index, validation, calibration, scratch, output):
    policy = read_json(POLICY)
    assert policy["calibrationSha256"] == digest(calibration)
    source = read_json(bundle / "manifest.json")
    base_index = read_json(index / "manifest.json")
    assert source["catalogSha256"] == policy["catalogSha256"] and base_index["indexSha256"] == policy["indexSha256"]
    assert digest(bundle / "catalog.sqlite3") == policy["catalogSha256"]
    assert digest(index / "search.sqlite3") == policy["indexSha256"]
    size = base_index["counts"]["items"]
    growth_delta = policy["growthRows"]
    assert growth_delta == math.ceil(size * .25)
    scratch.mkdir(parents=True)
    print("Measuring the full accepted catalog", flush=True)
    full = measure_view(bundle, index, validation, policy)
    print("Measuring separate synthetic growth", flush=True)
    alternate = scratch / "synthetic"
    growth_manifest = build_growth(index, alternate, growth_delta)
    growth = measure_view(bundle, alternate, validation, policy, growth=True)
    assert full["workloadResultIds"] == growth["workloadResultIds"][:-2]
    present = scratch / "release"
    present.mkdir()
    print("Replaying import, index and offline recovery", flush=True)
    process = rebuild(raw, bundle, index, validation, present)
    decisions = checks(full, growth, process, growth_manifest, policy["limits"])
    result = {"status": "passed" if all(x["pass"] for x in decisions.values()) else "failed",
              "policySha256": digest(POLICY), "acceptedCoverage": base_index["counts"], "full": full,
              "syntheticGrowth": {**growth, "extraSyntheticObjects": growth_delta,
                                  "extraSyntheticTerms": growth_delta * 5, "scientificCoverage": False},
              "releaseReplay": process, "checks": decisions}
    write_json(output, result)
    print(json.dumps({"status": result["status"], "checks": decisions}), flush=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("baseline").add_argument("output", type=Path)
    trial = actions.add_parser("run")
    for name in ("raw", "bundle", "index", "validation", "calibration", "scratch", "output"):
        trial.add_argument(name, type=Path)
    args = vars(parser.parse_args())
    action = args.pop("action")
    if action == "baseline":
        print(json.dumps(baseline(**args)), flush=True)
    else:
        raise SystemExit(run(**args)["status"] != "passed")
