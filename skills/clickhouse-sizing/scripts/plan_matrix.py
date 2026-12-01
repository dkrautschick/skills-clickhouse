#!/usr/bin/env python3
"""
Shared plan sizing for Aiven for ClickHouse: per-node budgets, plan ladder, per-plan utilisation
matrix, storage cost and recommendation. Workload scripts (analytics_sizing.py today) compute
*demands* and hand them here; this module maps them onto plans.

A demand is one sizing scenario for the whole service, counted as ONE copy of the data. The plan
decides the copies: every shard has 1 replica on Startup and 3 on Business / Premium.
    {"key": "interactive", "label": "dashboards (1:50)", "ram_gb": 54.0, "hot_gb": 2700.0, "cold_gb": 6300.0,
     "peak_queries": 30, "query_mem_gb": 2.0}
  ram_gb        : RAM the dataset wants per replica set (hot data / memory-to-storage ratio)
  hot_gb        : compressed data kept on local SSD, one copy
  cold_gb       : compressed data moved to object storage (tiered storage), one copy
  peak_queries  : heavy queries running at the same time, service-wide (optional)
  query_mem_gb  : working memory of one such query (optional)

Per node, a plan gets: ram_gb / shards, hot_gb / shards and peak_queries / replicas.

Node model (Aiven): the ClickHouse server may use 65% of host RAM (max_server_memory_usage is
65-70%); half of that is budgeted for concurrent queries, the rest is caches, merges, inserts and
primary keys. Local disk is planned at 70% full. Startup and Business grow local disk per node with
dynamic disk sizing (priced per GB); Premium disk is fixed.

Standalone use:
  python3 plan_matrix.py --demand "mixed=54:2700:6300" --ha
  python3 plan_matrix.py --demand "today=20:1000:0:40:2" --demand "next-year=40:2000:0:40:2" --tier business
Programmatic use: see analytics_sizing.py.
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib
import sys

HOURS_PER_MONTH = 730
DEFAULT_REFERENCE = pathlib.Path(__file__).resolve().parent.parent / "references" / "plan-reference" / "google-europe-west1.json"

DEFAULTS = {
    "server_mem_fraction": 0.65,   # Aiven: max_server_memory_usage is 65-70% of host RAM
    "query_usable": 0.50,          # share of the server cap budgeted for concurrent queries (skill rule)
    "disk_fill": 0.70,             # planned fill level of local disk (skill rule; tiering starts at 80%)
    "comfortable_pct": 75.0,       # "comfortable" pick keeps the target scenario at or below this
}


# --- plan ladder -------------------------------------------------------------------------------

def load_plan_reference(path: str | None = None):
    """Return (plans, meta). meta carries the region, the date and the per-GB storage prices."""
    ref = pathlib.Path(path) if path else DEFAULT_REFERENCE
    if not ref.exists():
        sys.exit(f"plan reference not found: {ref}. See references/aiven-clickhouse-plans.md, section 'Another region'.")
    doc = json.loads(ref.read_text())
    meta = {k: doc.get(k) for k in ("cloud", "source", "fetched_at", "specs_from", "notes")}
    meta["path"] = str(ref)
    meta["extra_disk_usd_per_gb_month"] = (doc.get("extra_disk_usd_per_gb_hour") or 0) * HOURS_PER_MONTH
    meta["object_storage_usd_per_gb_month"] = (doc.get("object_storage_usd_per_gb_hour") or 0) * HOURS_PER_MONTH
    return doc["plans"], meta


def find_plan(plans, name):
    """Accept the API name (business-v2-32) or the display name (business-32, Business-32)."""
    want = name.lower().replace("-v2-", "-")
    return next((p for p in plans if p["plan"].replace("-v2-", "-") == want), None)


# --- node model ----------------------------------------------------------------------------------

def node_budget(ram_gb: float, server_mem_fraction=DEFAULTS["server_mem_fraction"], query_usable=DEFAULTS["query_usable"]) -> dict:
    cap = ram_gb * server_mem_fraction
    return {"ram_gb": ram_gb, "server_cap_gb": round(cap, 2), "query_budget_gb": round(cap * query_usable, 2),
            # Aiven limit: 100 concurrent queries per 16 GB RAM, settings page gives 100..800 for the service sizes
            "max_concurrent_queries": int(min(800, 100 * ram_gb / 16))}


def evaluate(plan: dict, demand: dict, budget: dict, meta: dict, disk_fill=DEFAULTS["disk_fill"], cold_copies=None) -> dict:
    shards, nodes = plan["shards"], plan["nodes"]
    replicas = nodes // shards
    ram_need = demand.get("ram_gb", 0) / shards
    ram_pct = 100 * ram_need / plan["ram_gb"]
    q_node = demand.get("peak_queries", 0) / replicas          # every query touches every shard; replicas share the load
    qmem_pct = 100 * q_node * demand.get("query_mem_gb", 0) / budget["query_budget_gb"]
    conc_pct = 100 * q_node / budget["max_concurrent_queries"]

    hot_node = demand.get("hot_gb", 0) / shards
    disk_need = hot_node / disk_fill
    if plan.get("dynamic_disk"):
        provisioned = max(plan["disk_gb_per_node"], math.ceil(disk_need / 10) * 10)
        disk_pct = 100 * disk_need / plan["disk_max_gb_per_node"]        # binding only against the dynamic-disk ceiling
    else:
        provisioned = plan["disk_gb_per_node"]
        disk_pct = 100 * disk_need / provisioned
    extra_node = max(0, provisioned - plan["disk_gb_per_node"])
    copies = cold_copies if cold_copies is not None else replicas
    extra_cost = extra_node * nodes * meta["extra_disk_usd_per_gb_month"]
    cold_cost = demand.get("cold_gb", 0) * copies * meta["object_storage_usd_per_gb_month"]
    binding = max(ram_pct, qmem_pct, conc_pct, disk_pct)
    return {"ram_pct": round(ram_pct, 1), "query_mem_pct": round(qmem_pct, 1), "concurrency_pct": round(conc_pct, 1),
            "disk_pct": round(disk_pct, 1), "binding_pct": round(binding, 1), "fits": binding <= 100,
            "binding": max((("ram", ram_pct), ("query memory", qmem_pct), ("concurrency", conc_pct), ("disk", disk_pct)), key=lambda x: x[1])[0],
            "disk_gb_per_node": provisioned, "extra_disk_gb_per_node": extra_node, "local_fill_pct": round(100 * hot_node / provisioned, 1),
            "extra_disk_usd_month": round(extra_cost), "cold_copies": copies, "cold_usd_month": round(cold_cost),
            "storage_usd_month": round(extra_cost + cold_cost),
            "total_usd_month": round(plan["price_usd_month"] + extra_cost + cold_cost)}


def plan_matrix(plans, demands, meta, tier=None, min_nodes=1, disk_fill=DEFAULTS["disk_fill"], cold_copies=None,
                server_mem_fraction=DEFAULTS["server_mem_fraction"], query_usable=DEFAULTS["query_usable"]):
    rows = []
    for p in plans:
        if tier and p["tier"] != tier or p["nodes"] < min_nodes:
            continue
        b = node_budget(p["ram_gb"], server_mem_fraction, query_usable)
        rows.append({**{k: p[k] for k in ("plan", "tier", "nodes", "shards", "vcpu", "ram_gb", "dynamic_disk", "backup_days", "price_usd_month")},
                     "budget": b, "by_demand": {d["key"]: evaluate(p, d, b, meta, disk_fill, cold_copies) for d in demands}})
    return rows


def recommend(matrix, target_key, relaxed_key=None, comfortable_pct=DEFAULTS["comfortable_pct"], min_vcpu=0):
    """smallest: cheapest plan (plan + storage) where the target scenario fits.
       comfortable: target at or below comfortable_pct of every budget, at least min_vcpu per node, and the
       next more demanding scenario still fits (a lever without a plan change).
       Single-shard plans win over sharded ones whatever the price: scale up before out, because a sharded
       service needs Distributed tables and re-sharding later is costly. If no single-shard plan offers the
       lever, the comfortable pick drops the lever before it reaches for shards and says so in 'lever'."""
    ranked = sorted(matrix, key=lambda r: (r["shards"] > 1, r["by_demand"][target_key]["total_usd_month"], r["nodes"]))
    smallest = next((r for r in ranked if r["by_demand"][target_key]["fits"]), None)

    def roomy(r):
        return r["by_demand"][target_key]["binding_pct"] <= comfortable_pct and r["vcpu"] >= min_vcpu

    def lever(r):
        return relaxed_key is None or r["by_demand"][relaxed_key]["fits"]

    single = [r for r in ranked if r["shards"] == 1]
    comfortable = (next((r for r in single if roomy(r) and lever(r)), None) or next((r for r in single if roomy(r)), None)
                   or next((r for r in ranked if roomy(r) and lever(r)), None) or next((r for r in ranked if roomy(r)), None))
    return {"smallest_fitting": smallest, "comfortable": comfortable,
            "lever": bool(comfortable and relaxed_key and lever(comfortable)), "relaxed_key": relaxed_key}


# --- printing ----------------------------------------------------------------------------------

def print_reference_banner(meta):
    print(f"\nPlan reference: {meta['cloud']}, dated {meta['fetched_at']}. Source: {meta['source']}.")
    if meta.get("specs_from"):
        print(f"  Node specs copied from {meta['specs_from']}; only prices are for {meta['cloud']}. RAM and vCPU can differ slightly per region.")
    print(f"  Extra local disk ${meta['extra_disk_usd_per_gb_month']:.4f} and object storage ${meta['object_storage_usd_per_gb_month']:.4f} per GB-month.")
    print("  Other region? See references/aiven-clickhouse-plans.md, section 'Another region', then --plan-reference <json>.")


def print_matrix(matrix, demands, target_key, column_label, title_note="", only_fitting_tail=True):
    """One column per demand: % of the binding per-node budget (RAM, query memory, concurrency or disk)."""
    print(f"\nPlan matrix - % of the binding per-node budget per {column_label} ('no' = does not fit){title_note}.")
    print("  $ storage = extra local disk + object storage; $ total = plan + storage.")
    hdr = (f"{'plan':<17}{'nodes':>6}{'shards':>7}{'RAM':>5}{'vCPU':>5}" + "".join(f"{d.get('short', d['key'])[:9]:>10}" for d in demands)
           + f"{'disk/node':>11}{'$ plan':>9}{'$ storage':>11}{'$ total':>9}")
    print(hdr)
    print("-" * len(hdr))
    sharded_shown = 0
    for row in sorted(matrix, key=lambda r: (r["nodes"] > 1, r["shards"] > 1, r["by_demand"][target_key]["total_usd_month"])):
        t = row["by_demand"][target_key]
        if only_fitting_tail and row["shards"] > 1:
            # 27 Premium plans: show only the three cheapest that fit the target (--all-plans prints every row)
            if not t["fits"] or sharded_shown >= 3:
                continue
            sharded_shown += 1
        cells = "".join(f"{(str(row['by_demand'][d['key']]['binding_pct']) if row['by_demand'][d['key']]['fits'] else 'no'):>10}" for d in demands)
        print(f"{row['plan']:<17}{row['nodes']:>6}{row['shards']:>7}{row['ram_gb']:>5}{row['vcpu']:>5}{cells}"
              f"{t['disk_gb_per_node']:>11,}{row['price_usd_month']:>9,}{t['storage_usd_month']:>11,}{t['total_usd_month']:>9,}")


def print_recommendation(recs, demands, target_key, comfortable_pct=DEFAULTS["comfortable_pct"], min_vcpu=0):
    label = next(d["label"] for d in demands if d["key"] == target_key)
    print(f"\nRecommendation built around {label}:")
    texts = (("smallest_fitting", "smallest plan that fits"),
             ("comfortable", f"comfortable (<={comfortable_pct:.0f}% of the binding budget"
                             + (f", >={min_vcpu} vCPU per node" if min_vcpu else "") + ")"))
    for k, text in texts:
        r = recs[k]
        if not r:
            print(f"  {text}: none in the ladder - tier more data to object storage, relax the profile, or ask about custom plans")
            continue
        u = r["by_demand"][target_key]
        print(f"  {text}: {r['plan']} ({r['nodes']} x {r['ram_gb']} GB / {r['vcpu']} vCPU, {r['shards']} shard(s)) - RAM {u['ram_pct']}%, "
              f"query memory {u['query_mem_pct']}%, concurrency {u['concurrency_pct']}%, local disk {u['disk_gb_per_node']:,} GB per node at "
              f"{u['local_fill_pct']}% full - ~${u['total_usd_month']:,}/mo (plan ${r['price_usd_month']:,} + extra disk ${u['extra_disk_usd_month']:,} "
              f"+ object storage ${u['cold_usd_month']:,})")
        if k == "comfortable" and recs.get("relaxed_key"):
            more = next(d["label"] for d in demands if d["key"] == recs["relaxed_key"])
            print(f"    lever: {more} " + ("still fits on this plan, no plan change needed to serve the data faster" if recs["lever"]
                                         else "does NOT fit on any single-shard plan this size; the lever is keeping fewer days hot"))


def print_billing_note(meta):
    print("\nStorage price assumptions to confirm in the Aiven Console before quoting: extra local disk is billed per GB on every node"
          "\n(3 nodes = 3x), and object storage is billed once per replica unless --cold-copies says otherwise.")


# --- standalone CLI ------------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--demand", action="append", required=True,
                    help='"name=ram_gb:hot_gb:cold_gb[:peak_queries:query_mem_gb]" for one copy of the data; repeatable, '
                         "first is the target, second the more demanding scenario that should still fit")
    ap.add_argument("--tier", choices=["startup", "business", "premium"])
    ap.add_argument("--ha", action="store_true", help="only plans with 3 replicas per shard (Business, Premium)")
    ap.add_argument("--min-vcpu", type=int, default=0, help="vCPU floor per node for the comfortable pick")
    ap.add_argument("--disk-fill", type=float, default=DEFAULTS["disk_fill"])
    ap.add_argument("--cold-copies", type=int, help="object-storage copies billed (default: replicas of the plan)")
    ap.add_argument("--plan-reference")
    ap.add_argument("--all-plans", action="store_true", help="print every Premium row")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    demands = []
    for spec in a.demand:
        name, vals = spec.split("=")
        v = [float(x) for x in vals.split(":")] + [0.0, 0.0]
        demands.append({"key": name, "label": name, "ram_gb": v[0], "hot_gb": v[1], "cold_gb": v[2], "peak_queries": v[3], "query_mem_gb": v[4]})
    plans, meta = load_plan_reference(a.plan_reference)
    matrix = plan_matrix(plans, demands, meta, a.tier, 3 if a.ha else 1, a.disk_fill, a.cold_copies)
    recs = recommend(matrix, demands[0]["key"], demands[1]["key"] if len(demands) > 1 else None, min_vcpu=a.min_vcpu)
    if a.json:
        print(json.dumps({"plan_reference": meta, "demands": demands, "matrix": matrix, "recommendation": recs}, indent=2))
        return
    print_reference_banner(meta)
    print_matrix(matrix, demands, demands[0]["key"], "scenario", only_fitting_tail=not a.all_plans)
    print_recommendation(recs, demands, demands[0]["key"], min_vcpu=a.min_vcpu)
    print_billing_note(meta)
    print()


if __name__ == "__main__":
    main()
