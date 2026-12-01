#!/usr/bin/env python3
"""
Build a per-region plan reference (JSON) for Aiven for ClickHouse, for `analytics_sizing.py --plan-reference`.

The skill bundles one reference (google-europe-west1). Plan names, node counts and shards are the
same everywhere; prices are not, and RAM / vCPU per node can differ slightly per region. This script
keeps the node specs of the bundled reference and swaps in the prices of another region:

  A. from a small JSON of hourly prices, e.g. collected with the Aiven MCP tools
     (aiven_service_type_plans with a cloud filter, aiven_service_plan_pricing for the per-GB prices):
       python3 fetch_plan_reference.py --cloud aws-eu-central-1 --prices-json prices.json
     prices.json: {"plans": {"startup-v2-16": 0.50137, "business-v2-16": 1.67123, ...},
                   "extra_disk_usd_per_gb_hour": 0.00034, "object_storage_usd_per_gb_hour": 0.00016}

  B. from the public Aiven API (no token, needs network access to api.aiven.io):
       python3 fetch_plan_reference.py --cloud aws-eu-central-1 --public-api

Output: references/plan-reference/<cloud>.json (override with --out), marked with "specs_from" so every
quote says the node specs come from the reference region. Check RAM and vCPU for the plans you quote
on the pricing page or in the Console; edit the JSON if they differ.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import sys
import urllib.request

BASE = pathlib.Path(__file__).resolve().parent.parent / "references" / "plan-reference"
PUBLIC_API = "https://api.aiven.io/v1/service_types"
DISK_KEYS = ("extra_disk_price_per_gb_usd", "disk_space_gb_price_usd", "extra_disk_usd_per_gb_hour")
OBJECT_KEYS = ("object_storage_gb_price_usd", "object_storage_usd_per_gb_hour")


def from_public_api(cloud: str, payload: dict | None = None) -> dict:
    """Hourly prices for one cloud from the public service-type catalogue."""
    if payload is None:
        with urllib.request.urlopen(PUBLIC_API, timeout=60) as r:
            payload = json.load(r)
    out = {"plans": {}}
    for p in payload["service_types"]["clickhouse"]["service_plans"]:
        spec = p.get("regions", {}).get(cloud)
        if not spec:
            continue
        out["plans"][p["service_plan"]] = float(spec["price_usd"])
        for keys, name in ((DISK_KEYS, "extra_disk_usd_per_gb_hour"), (OBJECT_KEYS, "object_storage_usd_per_gb_hour")):
            hit = next((spec[k] for k in keys if spec.get(k) is not None), None)
            if hit is not None and name not in out:
                out[name] = float(hit)
    return out


def build(cloud: str, prices: dict, base_doc: dict, source: str) -> dict:
    plans, missing = [], []
    for p in base_doc["plans"]:
        hourly = prices["plans"].get(p["plan"])
        if hourly is None:
            missing.append(p["plan"])
            continue
        plans.append({**p, "price_usd_hour": float(hourly), "price_usd_month": round(float(hourly) * 730)})
    copied = [k for k in ("extra_disk_usd_per_gb_hour", "object_storage_usd_per_gb_hour") if prices.get(k) is None]
    notes = list(base_doc.get("notes", []))
    if copied:
        notes.append(f"Per-GB storage prices not found for {cloud}; {', '.join(copied)} copied from {base_doc['cloud']}. Check them before quoting storage.")
    return {"cloud": cloud, "service_type": "clickhouse", "source": source, "fetched_at": dt.date.today().isoformat(),
            "specs_from": f"{base_doc['cloud']} ({base_doc['fetched_at']})",
            "extra_disk_usd_per_gb_hour": prices.get("extra_disk_usd_per_gb_hour") or base_doc["extra_disk_usd_per_gb_hour"],
            "object_storage_usd_per_gb_hour": prices.get("object_storage_usd_per_gb_hour") or base_doc["object_storage_usd_per_gb_hour"],
            "notes": notes, "plans": plans, "unavailable": missing}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cloud", required=True, help="Aiven cloud name, e.g. aws-eu-central-1")
    ap.add_argument("--prices-json", help="JSON file with hourly prices per plan (see module docstring)")
    ap.add_argument("--public-api", action="store_true", help=f"read prices from {PUBLIC_API}")
    ap.add_argument("--base", default=str(BASE / "google-europe-west1.json"), help="reference whose node specs are kept")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    if not (a.prices_json or a.public_api):
        sys.exit("Give --prices-json <file> or --public-api. Without either, size against the bundled google-europe-west1 reference and say so.")

    base_doc = json.loads(pathlib.Path(a.base).read_text())
    if a.prices_json:
        prices = json.loads(pathlib.Path(a.prices_json).read_text())
        source = f"hourly prices from {pathlib.Path(a.prices_json).name} (Aiven API plan pricing)"
    else:
        try:
            prices = from_public_api(a.cloud)
        except Exception as e:  # network policy, DNS, changed payload
            sys.exit(f"could not read {PUBLIC_API}: {e}. Use --prices-json instead.")
        source = "hourly prices from the public Aiven API"
    if not prices.get("plans"):
        sys.exit(f"no ClickHouse plan prices found for {a.cloud}; check the cloud name")

    doc = build(a.cloud, prices, base_doc, source + f"; node specs from the {base_doc['cloud']} reference")
    for p in doc["plans"]:
        print(f"  {p['plan']:<17} {p['nodes']:>2} x {p['ram_gb']:>3} GB / {p['vcpu']:>2} vCPU  ${p['price_usd_month']:,}/mo", file=sys.stderr)
    if doc["unavailable"]:
        print(f"  no price in {a.cloud}: {', '.join(doc['unavailable'])}", file=sys.stderr)
    out = pathlib.Path(a.out) if a.out else BASE / f"{a.cloud}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=2) + "\n")
    print(f"wrote {out} ({len(doc['plans'])} plans)")


if __name__ == "__main__":
    main()
