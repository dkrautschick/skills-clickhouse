# Aiven for ClickHouse plan ladder (reference region: google-europe-west1)

The skill's single built-in plan reference (`references/plan-reference/google-europe-west1.json`,
dated 2026-12-01). Nodes, shards, vCPU, RAM, storage and backup retention are from the Aiven
pricing page; hourly prices are from the Aiven API; monthly is hourly x 730. **Plan names and
shard counts are the same in every region; prices are not, and RAM or vCPU per node can differ
slightly** (the pricing page shows 7 GB instead of 8 GB for the smallest plan in some regions).
For a customer in another region, build that region's reference instead of adjusting by hand.

## Startup and Business

One shard. Startup is 1 node; Business is 3 nodes that each hold all the data. API names carry
`-v2-` (`startup-v2-16`, `business-v2-16`); the scripts accept both spellings.

| Size | vCPU / node | RAM / node | Local disk / node | Startup $/hour | Startup $/month | Business $/hour | Business $/month |
|---|---|---|---|---|---|---|---|
| 8 | 2 | 8 GB | 100 GB, up to 102,400 | $0.204 | $149 | $0.767 | $560 |
| 16 | 4 | 16 GB | 100 GB, up to 102,400 | $0.379 | $276 | $1.420 | $1,037 |
| 32 | 8 | 32 GB | 100 GB, up to 102,400 | $0.727 | $531 | $2.727 | $1,991 |
| 64 | 16 | 64 GB | 100 GB, up to 102,400 | $1.424 | $1,040 | $5.341 | $3,899 |
| 128 | 32 | 128 GB | 100 GB, up to 102,400 | $2.997 | $2,187 | $11.237 | $8,203 |
| 192 | 48 | 192 GB | 100 GB, up to 102,400 | $4.273 | $3,119 | $16.024 | $11,697 |
| 256 | 64 | 256 GB | 100 GB, up to 102,400 | $5.697 | $4,159 | $21.365 | $15,596 |

Storage on these plans is bought separately with dynamic disk sizing:

- extra local disk **$0.2514 per GB-month** ($0.000344 per GB-hour);
- tiered object storage **$0.1168 per GB-month** ($0.00016 per GB-hour).

Backups: one a day; Startup keeps 2 days, Business 14.

## Premium

Sharded: 2 to 10 shards of 3 nodes each. Node sizes 16 / 32 / 64 GB with 2 / 4 / 8 vCPU and fixed
local disk of 1,150 / 2,300 / 4,600 GB per node. No dynamic disk sizing; tiered object storage at
the same $0.1168 per GB-month. Backups kept 30 days. "Usable local" below is one copy of the
data across all shards, before the 70% fill rule.

| Shards (nodes) | 16 GB nodes: usable local, $/month | 32 GB nodes: usable local, $/month | 64 GB nodes: usable local, $/month |
|---|---|---|---|
| 2 (6x) | 2,300 GB, $4,000 | 4,600 GB, $8,000 | 9,200 GB, $15,950 |
| 3 (9x) | 3,450 GB, $6,000 | 6,900 GB, $12,000 | 13,800 GB, $23,900 |
| 4 (12x) | 4,600 GB, $8,000 | 9,200 GB, $16,000 | 18,400 GB, $31,900 |
| 5 (15x) | 5,750 GB, $10,050 | 11,500 GB, $19,950 | 23,000 GB, $39,850 |
| 6 (18x) | 6,900 GB, $12,050 | 13,800 GB, $23,950 | 27,600 GB, $47,800 |
| 7 (21x) | 8,050 GB, $14,050 | 16,100 GB, $27,950 | 32,200 GB, $55,800 |
| 8 (24x) | 9,200 GB, $16,050 | 18,400 GB, $31,950 | 36,800 GB, $63,750 |
| 9 (27x) | 10,350 GB, $18,050 | 20,700 GB, $35,950 | 41,400 GB, $71,750 |
| 10 (30x) | 11,500 GB, $20,050 | 23,000 GB, $39,950 | 46,000 GB, $79,700 |

Plan names are `premium-<nodes>x-<RAM>`, for example `premium-6x-32`.

Also in the catalogue but not for sizing: `Developer` (DigitalOcean only, one shared node, 4 GB,
25 GB fixed, about $43 a month, no HA, no storage expansion) and `custom-*` plans. Custom plans
start at about $5,000 a month and are quoted by sales; dynamic disk sizing is not available on them.

## What the ladder tells you

- **Business reaches further than Premium on a single shard.** business-256 carries 256 GB RAM
  per replica for $15,596; the same RAM per replica set on Premium is four shards of 64 GB
  (premium-12x-64) for $31,900, with half the vCPU and a Distributed-table requirement.
  Premium is for hot data that needs more than 256 GB of RAM per copy, up to 640 GB at ten shards.
- **Storage is cheap to add on Business, impossible to add on Premium.** A Premium plan that fits
  today by disk has no headroom except tiering or a bigger plan.
- **Three nodes pay for local disk three times.** 1 TB of hot data at 70% fill is about 1,430 GB
  per node: about $335 a month on Startup, about $1,005 on Business (see the billing assumption
  in `analytics/sizing-model.md` section 6).

## Tier semantics

- **Startup**: 1 node, 1 copy. No HA; a node failure means a rebuild from the last daily backup
  and loss of data written since. Dev, test and workloads that can reload.
- **Business**: 3 nodes, 1 shard, 3 copies across availability zones. The default for
  production. Any node serves reads and writes; no application change compared with a single node.
- **Premium**: 2-10 shards, each 3 nodes. Use only when one shard cannot hold the hot data.
  Reads and writes go through Distributed tables.
- Limits that apply everywhere: 400 databases per service; Kafka only through the Aiven
  integration; MergeTree tables become ReplicatedMergeTree automatically; some table engines are
  not supported (see Aiven's supported table engines page).

## Choosing between plans that both "fit"

1. Recommended profile at **<= 75%** of the binding budget (RAM ratio, query memory, concurrency,
   or disk on Premium); nearer 60% for customer-facing workloads.
2. The next more demanding profile still fits, so the customer can serve the hot data faster
   without a plan change. If no single-shard plan offers that, say that the lever is the hot window.
3. Single shard before sharding, whatever the price difference.
4. vCPU: 4 per node as a production floor; for high concurrency go one plan up rather than down.
5. Compare with what the customer runs today (nodes, RAM, vCPU from the cluster queries). A
   recommendation far from a setup that works needs a stated reason.

## Another region: one reference bundled, others on demand

Only google-europe-west1 is committed, so the skill does not accumulate stale price tables. Always
name the reference region and its date when quoting. When the customer's region matters for the quote:

1. **Aiven MCP tools** (when connected). `aiven_service_type_plans` with `service_type:
   clickhouse` and a `cloud` filter returns the hourly price of every plan in that cloud;
   `aiven_service_plan_pricing` for one Startup or Business plan returns the per-GB prices for
   extra disk and object storage. Write them into a small JSON and run:
   `python3 scripts/fetch_plan_reference.py --cloud <aiven-cloud> --prices-json prices.json`
   (format in the script's docstring).
2. **Public API.** `python3 scripts/fetch_plan_reference.py --cloud <aiven-cloud> --public-api`
   reads the plan prices from `api.aiven.io` without a token, where the network allows it.
3. **Neither available.** Say: "I can size against the google-europe-west1 reference and flag
   that prices are for that region, or you can send me the plan prices for your region and I will
   redo the numbers." Then proceed with the reference.

Then re-run with `--plan-reference references/plan-reference/<cloud>.json`. The generated file
keeps the node specs of the bundled region and says so in every banner; check RAM and vCPU of the
plans you quote on the pricing page.

For reference, the same plan across three regions (Aiven API, 2026-12-01): business-16 is $1,037
a month in google-europe-west1, $1,220 in aws-eu-central-1 and $1,987 in azure-germany-westcentral,
a 1.9x spread.

Prices include VMs, network, backups and basic support; Aiven does not bill network traffic
separately. Private networking and higher support tiers are extra.

## Plan changes, power on/off

- Plan changes between Startup and Business sizes use the normal plan-change process without
  service disruption; DNS names stay the same.
- Added local disk is available immediately and can be removed again as long as the data fits;
  removing it causes a rolling restart.
- Powering a service off stops billing; a backup is taken first. Power-on restores from that
  backup. Good for dev and staging cost control, not for production.
