"""Summarize pinned Solar System modeling evidence without inventing coverage."""

import argparse
from collections import Counter
import json
from pathlib import Path

from catalog_acquire import write_json
from catalog_ingest import read_json
from catalog_workbench import Workbench


REPO = Path(__file__).resolve().parents[1]
BATCH = REPO / "catalog" / "data-readiness-first-modeling-batch.json"
APPROVED = {"sol", "solar:earth", "solar:moon"}
PLUTO_SYSTEM = {"solar:pluto", "solar:charon", "solar:nix", "solar:hydra", "solar:kerberos", "solar:styx"}
FAMILY_PHASE = {
    "planets": 7, "planetary-moons": 7, "beyond-earth-spacecraft-pilot": 7,
    "asteroid-neos": 8, "comet-neos": 8, "earth-satellites": 9, "earth-stations-feed": 9,
    "earth-debris": 10, "main-belt": 11, "small-body-companions": None,
    "tno": 12, "centaurs": 12, "dwarf-planets": 12, "long-period": 13, "open-orbit-comets": 13,
}


def disposition(key, products):
    if key in APPROVED:
        return "approved-inspection", "Existing Sun, Earth or Moon inspection"
    if key == "solar:mars":
        return "proposed-visual-pilot", "Mars first, after product and frame checks"
    if key in {"moon:mars:i", "moon:mars:ii"}:
        return "proposed-catalog-only", "Retain the dossier while visual and placement evidence are reviewed"
    if key in PLUTO_SYSTEM:
        return "planned-phase-12", "Pluto system, including the five cataloged moons"
    if products:
        return "source-review", "Check product scope, rights, payload and placement before modeling"
    return "catalog-first", "Retain searchable data and identify a verified source or document unknown appearance"


def build(bundle, index, validation):
    view = Workbench(bundle, index, validation)
    if view.index_manifest.get("benchmarkOnly") or view.index_manifest["counts"]["items"] != view.source_manifest["coverage"]["objects"]:
        raise ValueError("The readiness ledger requires the accepted catalog and search index.")
    instances = []
    family_science = {}
    with view.connection() as db:
        ids = {row["id"]: row["rid"] for row in db.execute(
            "SELECT id,rid FROM items WHERE id IN (" + ",".join("?" for _ in view.science) + ")", tuple(view.science))}
        for key, rid in ids.items():
            for row in db.execute("SELECT population FROM memberships WHERE rid=?", (rid,)):
                family_science.setdefault(row["population"], Counter())[view.science[key]["status"]] += 1
        for s in db.execute("""
            SELECT m.population, count(*) AS identities, count(o.rid) AS orbit_links, count(p.rid) AS physical_links,
                   count(a.rid) AS asset_links
            FROM memberships m LEFT JOIN orbit o USING(rid)
            LEFT JOIN physical p USING(rid) LEFT JOIN asset_targets a USING(rid)
            GROUP BY m.population ORDER BY m.population
        """):
            family = s["population"]
            instances.append({"id": family, "plannedPhase": FAMILY_PHASE[family], "catalogCount": s["identities"],
                         "trajectoryLinks": s["orbit_links"], "physicalSourceLinks": s["physical_links"],
                         "assetSourceLinks": s["asset_links"], "scientificReview": dict(family_science.get(family, {})),
                         "modeling": "Review by system or population after the readiness gate"
                         if FAMILY_PHASE[family] else "Review with the host population"})
        identifiers = [row[0] for row in db.execute("""
            SELECT id FROM items WHERE id='sol' OR rid IN
              (SELECT rid FROM memberships WHERE population IN ('planets','planetary-moons','dwarf-planets'))
            ORDER BY id
        """)]
    bodies, product_states = [], {}
    for key in identifiers:
        row = view.object(key)
        products = []
        for pointer in row["assets"]:
            asset = pointer["id"]
            if asset not in product_states:
                item = view.asset(asset)
                product_states[asset] = {"id": asset, "title": item["title"], "rights": item["rights"],
                                        "sourceState": item["readiness"], "availability": item["localAvailability"]["status"]}
            products.append(product_states[asset])
        verified = sum(item["availability"] == "verified-local" for item in products)
        state, reason = disposition(key, products)
        if state == "approved-inspection" and not verified:
            state, reason = "runtime-verification-required", "Existing inspection assets need a verified local copy"
        proof = row["scientificReview"] or {}
        bodies.append({"id": key, "name": row["name"], "kind": row["kind"], "catalog": "retained",
                       "populations": row["populations"], "parents": row["parents"],
                       "trajectory": {"indexOrbit": row["orbit"],
                                      "reference": proof.get("method") or (row["orbit"] if row["orbit"] != "unknown" else None),
                                      "review": row["validity"],
                                      "sourceDate": row["evidence_date"], "dateBasis": row["date_basis"],
                                      "exactEpochsJdTdb": proof.get("exactEpochsJd", []),
                                      "historicalCaveat": proof.get("priorComparison")},
                       "orientation": ("planned-NAIF-PCK-review" if key in {"solar:mars", "moon:mars:i", "moon:mars:ii"}
                                       else "requires-per-body-review"),
                       "physicalData": {"state": "source-linked" if row["physical"] else "unknown",
                                        "source": row["physical"]},
                       "assetSource": {"state": "source-linked" if products else "unlocated",
                                       "products": [item["id"] for item in products]},
                       "localAsset": {"state": "verified-runtime" if verified else "no-verified-local-payload",
                                      "verifiedProductCount": verified},
                       "modeling": {"status": state, "reason": reason}})
    by_id = {row["id"]: row for row in bodies}
    batch = read_json(BATCH)
    assert len(bodies) == 471 and sum("planetary-moons" in row["populations"] for row in bodies) == 461
    assert PLUTO_SYSTEM <= by_id.keys()
    assert {row["id"] for row in bodies if row["localAsset"]["verifiedProductCount"]} == APPROVED
    verified_by_family = Counter(population for row in bodies if row["localAsset"]["verifiedProductCount"]
                                 for population in row["populations"])
    for row in instances:
        row["localAsset"] = {"verifiedRuntimeBodyCount": verified_by_family[row["id"]],
                             "scope": "Indexed runtime inspection payloads checked locally"}
    for row in batch["bodies"]:
        row["evidence"] = by_id[row["id"]]
    assert by_id["solar:mars"]["trajectory"]["exactEpochsJdTdb"]
    assert all(by_id[key]["trajectory"]["review"] == "unchecked" for key in ("moon:mars:i", "moon:mars:ii"))
    extra = [
        {"id": "planetary-ring-systems", "plannedPhase": 7, "catalog": "no-dedicated-ring-structure-inventory",
         "trajectory": "System and reference frame needed per ring model", "physicalData": "System-specific source review",
         "assetSource": "Cassini and Voyager system collections indexed", "localAsset": "no-verified-ring-payload",
         "modeling": "Scope a ring inventory separately from moon identity counts"},
        {"id": "inferred-oort-cloud", "plannedPhase": 13, "catalog": "no-observed-resident-inventory",
         "trajectory": "Observed comets have their own catalog entries", "physicalData": "Inferred population",
         "assetSource": "Research reference only", "localAsset": "none", "modeling": "Labeled statistical representation",
         "source": "https://science.nasa.gov/solar-system/oort-cloud/facts/"},
    ]
    return {"schema": 1, "catalogSha256": view.source_manifest["catalogSha256"],
            "indexSha256": view.index_manifest["indexSha256"], "indexedObjectCount": view.index_manifest["counts"]["items"],
            "individualBodyCount": len(bodies), "indexedAssetCount": view.index_manifest["counts"]["asset"],
            "families": instances, "coverageGaps": extra, "bodies": bodies, "assetProducts": product_states,
            "modelingStatusCounts": dict(Counter(body["modeling"]["status"] for body in bodies)),
            "firstBatch": batch}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("bundle", "index", "validation", "output"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    ledger = build(args.bundle, args.index, args.validation)
    write_json(args.output, ledger)
    print(json.dumps({"bodies": ledger["individualBodyCount"], "families": len(ledger["families"]),
                      "counts": ledger["modelingStatusCounts"], "firstBatch": [b["id"] for b in ledger["firstBatch"]["bodies"]]}))
