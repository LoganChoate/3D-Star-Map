"""Check the license crosswalk for the two Caloris camera products and the V02 DEM."""
import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
import re
from xml.etree import ElementTree

from bs4 import BeautifulSoup


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def review(cache, products, review_date):
    retrieval = json.loads((cache / "retrieval.json").read_bytes())
    for name, meta in retrieval.items():
        if sha(cache / name) != meta["sha256"]:
            raise ValueError(f"Source snapshot changed: {name}")

    report = {"reviewDate": review_date.isoformat(), "scope": "Scientific data and source-derived crops for this Caloris checkpoint.",
              "nasaMissionPolicy": retrieval["nasa-science-license.html"],
              "policyInterpretation": "NASA gives unmarked NASA-led mission data a CC0 default. The dataset-specific records below also identify these collections as U.S. public domain.",
              "datasets": {}}
    for kind, archive_id in {"bdr": "MESS-H-MDIS-5-RDR-BDR-V1.0", "loi": "MESS-H-MDIS-5-RDR-LOI-V1.0",
                             "dem": "MESS-H-MDIS-5-DEM-ELEVATION-V1.0"}.items():
        name = f"nasa-{kind}.json"
        catalog = json.loads((cache / name).read_bytes())["result"]["results"]
        records = {}
        for record in catalog:
            extras = {field["key"]: field["value"] for field in record["extras"]}
            if f"data_set.{archive_id.lower()}" not in extras.get("identifier", ""):
                continue
            records[record["license_id"]] = {
                "url": "https://data.nasa.gov/dataset/" + record["name"],
                "sourceLicenseUrl": extras.get("license"), "pdsIdentifier": extras["identifier"],
            }
        if "us-pd" not in records or records["us-pd"]["sourceLicenseUrl"] != "http://www.usa.gov/publicdomain/label/1.0/":
            raise ValueError(f"{archive_id} no longer has the verified U.S. public-domain record")
        page = f"usgs-{kind}.html"
        labels = list(BeautifulSoup((cache / page).read_bytes(), "html.parser").stripped_strings)
        fields = {key: labels[labels.index(key) + 1] for key in (
            "Primary Authors", "Originators", "Edition Name", "Edition", "Use Constraints", "Access Constraints")}
        if fields["Use Constraints"] != "Please cite authors" or fields["Access Constraints"] != "None":
            raise ValueError(f"USGS use conditions changed for {kind}")
        if kind == "dem":
            if fields["Edition Name"] != "MSGR_DEM_USG_SC_I_V02":
                raise ValueError("Unexpected USGS elevation edition")
            candidates = [products / "dem/MSGR_DEM_USG_SC_I_V02.LBL"]
        else:
            if fields["Edition Name"] != archive_id:
                raise ValueError("USGS source collection differs from PDS")
            candidates = [products / "imagery" / f"MDIS_{kind.upper()}_256PPD_H04{quad}2.{ext}"
                          for quad in ["NE", "SE"] for ext in ["LBL", "XML"]]
        checked = []
        for candidate in candidates:
            raw = candidate.read_bytes()
            if re.search(rb"copyright|licen[cs]e|redistribut|all rights reserved|permission", raw, re.I):
                raise ValueError(f"Read terms in {candidate.name} before proceeding")
            if candidate.suffix == ".XML":
                label = ElementTree.fromstring(raw)
                identifier = label.findtext(".//{*}logical_identifier")
                version = label.findtext(".//{*}version_id")
                if not identifier or not identifier.endswith(":" + candidate.stem.lower()) or not version:
                    raise ValueError("Unexpected science product label")
                identity = identifier + "::" + version
            else:
                for key, value in {"DATA_SET_ID": archive_id, "PRODUCT_ID": candidate.stem}.items():
                    if not re.search(rf'^\s*{key}\s*=\s*"{re.escape(value)}"', raw.decode(), re.M):
                        raise ValueError(f"Mismatched {key} in {candidate.name}")
                identity = candidate.stem
            checked.append({"file":candidate.name, "identity":identity, "sha256":sha(candidate)})
        report["datasets"][kind] = {"archiveDatasetId": archive_id, "catalogSnapshot": retrieval[name],
            "catalogRecords": records, "usgsRecord": retrieval[page], "usgsMetadata": fields,
            "scienceLabelsReviewed": checked}
    report["disposition"] = "Redistribution of the sampled science data and derived maps is supported. Carry the producer, mission, source IDs, and processing credit with each derivative. Rights to logos, site design, articles or unrelated artwork were outside this review."
    report["editionNote"] = "The two USGS display-mosaic entries describe 2016 edition 1. The image arrays tested here come from PDS product version 2 within the same NASA collections. The USGS V02 entry matches the elevation product directly."
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rights_cache", type=Path)
    parser.add_argument("source_products", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--review-date", type=date.fromisoformat, default=date.today(), help="Review date in YYYY-MM-DD format")
    args = parser.parse_args()
    result = review(args.rights_cache, args.source_products, args.review_date)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print("Verified the NASA dataset records, USGS terms, and nine original imagery/elevation labels.")
