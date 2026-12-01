#!/usr/bin/env python3
"""
Analytics demand calculator for Aiven for ClickHouse (MergeTree tables: events, logs, metrics,
dashboards, customer-facing analytics, warehouse-style reporting).

Turns "X GB per day kept for N days" into compressed data on disk, splits it into hot (local SSD)
and cold (object storage), derives RAM per workload profile from the ClickHouse memory-to-storage
ratios, then hands the demands to the shared plan_matrix module to map onto Aiven plans and prices.

Examples
  python3 analytics_sizing.py --raw-gb-per-day 400 --compression 8 --retention-days 180 --hot-days 30 --ha --growth 1.5
  python3 analytics_sizing.py --rows-per-day 2e9 --row-bytes 250 --retention-days 90 --ha --peak-queries 40 --query-mem-gb 2
  python3 analytics_sizing.py --compressed-gb 3200 --retention-days 365 --plan business-64      # what fits a fixed plan
  python3 analytics_sizing.py --compressed-gb-per-day 12 --retention-days 400 --hot-days 60 --json

Formulas (references/analytics/sizing-model.md)
  compressed/day = raw/day / compression            raw/day = rows/day x bytes/row when given as rows
  total          = compressed/day x retention x growth              (one copy)
  hot            = compressed/day x hot_days x growth, cold = total - hot
  RAM per shard  = hot per shard / ratio            ratio: real-time 30, dashboards 50, ad hoc 100, archive 130
  local disk     = hot per shard / 0.70 per node    query memory = peak queries / replicas x GB per query
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))  # shared module lives next to this script
import plan_matrix as pm  # noqa: E402

PROFILES = [  # key, label, short, GB of hot data per GB of RAM, note - most demanding first
    ("realtime", "real-time / customer-facing (1:30)", "1:30", 30, "frequent access, low latency, upper end of the ClickHouse range"),
    ("interactive", "dashboards / frequent access (1:50)", "1:50", 50, "frequent access, lower end of the ClickHouse range"),
    ("warehouse", "ad hoc / long retention (1:100)", "1:100", 100, "high volume or long retention, queried now and then"),
    ("archive", "rarely queried (1:130)", "1:130", 130, "compliance-style retention kept on local disk"),
]


def data_volumes(a) -> dict:
    """Compressed GB for one copy of the data, after growth."""
    raw_day = a.raw_gb_per_day if a.raw_gb_per_day is not None else (a.rows_per_day * a.row_bytes / 1e9 if a.rows_per_day else None)
    if a.compressed_gb is not None:
        total = a.compressed_gb * a.growth
        per_day = total / a.retention_days if a.retention_days else None
        basis = "measured compressed size"
    else:
        if a.compressed_gb_per_day is not None:
            per_day, basis = a.compressed_gb_per_day * a.growth, "measured compressed GB per day"
        elif raw_day is not None:
            per_day, basis = raw_day / a.compression * a.growth, f"raw volume / {a.compression:g} compression"
        else:
            sys.exit("give --raw-gb-per-day, --rows-per-day with --row-bytes, --compressed-gb-per-day or --compressed-gb")
        if not a.retention_days:
            sys.exit("--retention-days is required unless --compressed-gb gives the total")
        total = per_day * a.retention_days
    if a.hot_days is not None:
        if per_day is None:
            sys.exit("--hot-days needs a daily volume: add --retention-days to --compressed-gb")
        hot = min(total, per_day * a.hot_days)
    else:
        hot = total
    return {"raw_gb_per_day": raw_day, "compressed_gb_per_day": per_day, "total_gb": total, "hot_gb": hot, "cold_gb": total - hot,
            "basis": basis, "rows_per_second_avg": a.rows_per_day / 86400 if a.rows_per_day else None}


def build_demands(vol: dict, peak_queries: float, query_mem_gb: float):
    return [{"key": key, "label": label, "short": short, "ratio": ratio, "note": note,
             "ram_gb": vol["hot_gb"] / ratio, "hot_gb": vol["hot_gb"], "cold_gb": vol["cold_gb"],
             "peak_queries": peak_queries, "query_mem_gb": query_mem_gb} for key, label, short, ratio, note in PROFILES]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_argument_group("data volume (one of)")
    g.add_argument("--raw-gb-per-day", type=float, help="uncompressed ingest per day in GB (JSON / CSV / source-system size)")
    g.add_argument("--rows-per-day", type=float, help="rows per day; needs --row-bytes")
    g.add_argument("--row-bytes", type=float, default=None, help="average uncompressed bytes per row")
    g.add_argument("--compressed-gb-per-day", type=float, help="measured on an existing ClickHouse: compressed GB written per day, one copy")
    g.add_argument("--compressed-gb", type=float, help="measured on an existing ClickHouse: total compressed GB, one copy")
    ap.add_argument("--compression", type=float, default=5.0, help="raw : on-disk ratio (default 5, conservative; measure it when you can)")
    ap.add_argument("--retention-days", type=float, help="days of data kept in the service")
    ap.add_argument("--hot-days", type=float, help="days kept on local SSD; older data goes to object storage (default: everything local)")
    ap.add_argument("--growth", type=float, default=1.0, help="multiply the volume, e.g. 1.5 for 50%% growth")
    ap.add_argument("--peak-queries", type=float, default=0, help="heavy queries running at the same time at peak, service-wide")
    ap.add_argument("--query-mem-gb", type=float, default=2.0, help="working memory per heavy query in GB (default 2; measure p95 memory_usage)")
    ap.add_argument("--profile", default="interactive", choices=[p[0] for p in PROFILES], help="workload profile to recommend for")
    ap.add_argument("--plan", help="fixed plan for reverse sizing, e.g. business-32")
    ap.add_argument("--tier", choices=["startup", "business", "premium"])
    ap.add_argument("--ha", action="store_true", help="production: only plans with 3 replicas per shard")
    ap.add_argument("--min-vcpu", type=int, help="vCPU floor per node for the comfortable pick (default 4 with --ha, else 2)")
    ap.add_argument("--disk-fill", type=float, default=pm.DEFAULTS["disk_fill"], help="planned fill level of local disk (default 0.70)")
    ap.add_argument("--cold-copies", type=int, help="object-storage copies billed (default: replicas of the plan)")
    ap.add_argument("--plan-reference", help="region plan JSON (default: bundled google-europe-west1)")
    ap.add_argument("--all-plans", action="store_true", help="print every Premium row in the matrix")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.rows_per_day and not a.row_bytes:
        sys.exit("--rows-per-day needs --row-bytes (average uncompressed bytes per row)")

    plans, meta = pm.load_plan_reference(a.plan_reference)
    fixed = pm.find_plan(plans, a.plan) if a.plan else None
    if a.plan and not fixed:
        sys.exit(f"unknown plan {a.plan}; known: {', '.join(p['plan'] for p in plans)}")
    min_vcpu = a.min_vcpu if a.min_vcpu is not None else (4 if a.ha else 2)

    vol = data_volumes(a)
    demands = build_demands(vol, a.peak_queries, a.query_mem_gb)
    matrix = pm.plan_matrix(plans, demands, meta, a.tier, 3 if a.ha else 1, a.disk_fill, a.cold_copies)
    keys = [p[0] for p in PROFILES]
    relaxed = keys[keys.index(a.profile) - 1] if keys.index(a.profile) > 0 else None
    recs = pm.recommend(matrix, a.profile, relaxed, min_vcpu=min_vcpu)

    fixed_eval = None
    if fixed:
        budget = pm.node_budget(fixed["ram_gb"])
        replicas = fixed["nodes"] // fixed["shards"]
        fixed_eval = {"plan": fixed, "budget": budget, "replicas": replicas, "profiles": []}
        for d in demands:
            e = pm.evaluate(fixed, d, budget, meta, a.disk_fill, a.cold_copies)
            max_hot = fixed["ram_gb"] * d["ratio"] * fixed["shards"]
            if not fixed.get("dynamic_disk"):
                max_hot = min(max_hot, fixed["disk_gb_per_node"] * a.disk_fill * fixed["shards"])
            fixed_eval["profiles"].append({"key": d["key"], "label": d["label"], **e, "max_hot_gb": round(max_hot),
                                           "max_hot_days": round(max_hot / vol["compressed_gb_per_day"], 1) if vol["compressed_gb_per_day"] else None})

    out = {"inputs": {k: getattr(a, k) for k in ("raw_gb_per_day", "rows_per_day", "row_bytes", "compressed_gb_per_day", "compressed_gb",
                                                 "compression", "retention_days", "hot_days", "growth", "peak_queries", "query_mem_gb",
                                                 "profile", "plan", "disk_fill")},
           "plan_reference": meta, "volumes_gb": {k: (round(v, 2) if isinstance(v, float) else v) for k, v in vol.items()},
           "profiles": [{k: (round(v, 2) if isinstance(v, float) else v) for k, v in d.items()} for d in demands],
           "fixed_plan": fixed_eval, "plan_matrix": matrix, "recommendation": recs}
    if a.json:
        print(json.dumps(out, indent=2))
        return

    pm.print_reference_banner(meta)
    print(f"\nData ({vol['basis']}" + (f", x {a.growth:g} growth" if a.growth != 1 else "") + "), one copy, compressed:")
    if vol["raw_gb_per_day"] is not None and a.compressed_gb is None and a.compressed_gb_per_day is None:
        print(f"  raw per day        {vol['raw_gb_per_day']:>12,.1f} GB" + (f"   ({vol['rows_per_second_avg']:,.0f} rows/s on average)" if vol["rows_per_second_avg"] else ""))
    if vol["compressed_gb_per_day"] is not None:
        print(f"  compressed per day {vol['compressed_gb_per_day']:>12,.1f} GB")
    print(f"  total              {vol['total_gb']:>12,.1f} GB" + (f"   ({a.retention_days:g} days)" if a.retention_days else ""))
    print(f"  hot, local SSD     {vol['hot_gb']:>12,.1f} GB" + (f"   ({a.hot_days:g} days)" if a.hot_days is not None else "   (everything, no tiering)"))
    print(f"  cold, object store {vol['cold_gb']:>12,.1f} GB")
    if a.peak_queries:
        print(f"  peak load          {a.peak_queries:g} heavy queries at once x {a.query_mem_gb:g} GB each")

    if fixed:
        b = fixed_eval["budget"]
        print(f"\nFixed plan {fixed['plan']}: {fixed['nodes']} x {fixed['ram_gb']} GB / {fixed['vcpu']} vCPU, {fixed['shards']} shard(s), {fixed_eval['replicas']} replica(s) per shard. "
              f"Server cap {b['server_cap_gb']} GB, query budget {b['query_budget_gb']} GB, {b['max_concurrent_queries']} concurrent queries per node.")
    print(f"\n{'Profile':<38}{'RAM wanted GB':>14}" + (f"{'per node GB':>13}{'RAM %':>8}{'fits?':>7}{'max hot GB':>12}{'max hot days':>14}" if fixed else ""))
    print("-" * (52 + (54 if fixed else 0)))
    for i, d in enumerate(demands):
        line = f"{d['label']:<38}{d['ram_gb']:>14,.1f}"
        if fixed:
            p = fixed_eval["profiles"][i]
            days = f"{p['max_hot_days']:,}" if p["max_hot_days"] is not None else "-"
            line += f"{d['ram_gb'] / fixed['shards']:>13,.1f}{p['ram_pct']:>8}{('yes' if p['fits'] else 'NO'):>7}{p['max_hot_gb']:>12,}{days:>14}"
        print(line)

    if fixed and not a.all_plans:
        t = next(p for p in fixed_eval["profiles"] if p["key"] == a.profile)
        fitting = [p for p in fixed_eval["profiles"] if p["fits"]]
        print(f"\nVerdict for fixed plan {fixed['plan']}:")
        if fitting:
            print(f"  fits for: {', '.join(p['label'] for p in fitting)}; most demanding profile that fits: {fitting[0]['label']}")
        else:
            print("  the hot data does not fit any profile; keep fewer days hot (--hot-days) or choose a bigger plan")
        print(f"  for {t['label']}: RAM {t['ram_pct']}%, query memory {t['query_mem_pct']}%, concurrency {t['concurrency_pct']}%, binding: {t['binding']}")
        print(f"  local disk: {t['disk_gb_per_node']:,} GB per node at {t['local_fill_pct']}% full"
              + (f" ({t['extra_disk_gb_per_node']:,} GB added per node with dynamic disk sizing)" if t["extra_disk_gb_per_node"] else "")
              + ("" if t["disk_pct"] <= 100 else " - does NOT fit"))
        print(f"  price: ~${t['total_usd_month']:,}/mo (plan ${fixed['price_usd_month']:,} + extra disk ${t['extra_disk_usd_month']:,} + object storage ${t['cold_usd_month']:,})")
    else:
        pm.print_matrix(matrix, demands, a.profile, "profile", (f"; tier={a.tier}" if a.tier else "") + ("; HA only" if a.ha else ""),
                        only_fitting_tail=not a.all_plans)
        pm.print_recommendation(recs, demands, a.profile, min_vcpu=min_vcpu)

    pm.print_billing_note(meta)
    print("Estimates from documented ratios, not a benchmark; validate with the customer's data and queries. Verify prices in the Aiven Console.\n")


if __name__ == "__main__":
    main()
