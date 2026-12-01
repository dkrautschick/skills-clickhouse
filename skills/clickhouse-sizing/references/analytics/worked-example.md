# Worked example: product analytics moving from self-managed ClickHouse

**This example is synthetic.** It was written to show the flow and the shape of the answer, with
numbers produced by the scripts in this repo. It is not a delivered customer sizing and has not
been checked against one. Replace it with an anonymised real engagement as soon as there is one
(see "Extend it" in the README), and do not quote it to a customer as precedent.

## What the customer brought

- Self-managed ClickHouse, one shard, three replicas, moving to managed. Google Cloud europe-west1.
- From `system.parts`: about **21 GB compressed per day** across the event tables including one
  rollup materialized view. Measured compression about 9x.
- Retention 400 days. Dashboards look at the last 90 days; finance runs a few year-over-year
  reports each month.
- Peak about 40 concurrent queries, p95 memory 1.5 GB (from `system.query_log` and `system.metric_log`).
- Growth expected 1.5x over two years.
- Environments: production with HA, a staging that mirrors production settings, a dev on the
  smallest sensible plan.

Reflect-back, in short: measured volume and compression, so no compression assumption; dashboards
profile (1:50) because nothing is customer-facing; 90-day hot window because that is what is
queried routinely; year-over-year reports can read from object storage.

## Production

```
python3 scripts/analytics_sizing.py --compressed-gb-per-day 21 --retention-days 400 --hot-days 90 \
    --growth 1.5 --ha --peak-queries 40 --query-mem-gb 1.5
```

Volume after growth: 31.5 GB a day, **12,600 GB** in total, **2,835 GB hot**, 9,765 GB cold.

| Profile | RAM the hot data wants | business-64 | business-128 | business-192 |
|---|---|---|---|---|
| real-time 1:30 | 94.5 GB | no | 73.8% | 49.2% |
| dashboards 1:50 | 56.7 GB | 96.2% | 48.1% | 32.1% |
| ad hoc 1:100 | 28.4 GB | 96.2% | 48.1% | 32.1% |

(Percent of the binding per-node budget. On business-64 the binding budget is query memory:
40 queries over 3 replicas at 1.5 GB is 20 GB against a 20.8 GB budget.)

| Option | Plan | Why | Price / month |
|---|---|---|---|
| Recommended | business-128, 3 x 128 GB / 32 vCPU | RAM 44%, query memory 48%; the real-time profile still fits, so dashboards can be made faster without a plan change | $14,612 = plan $8,203 + extra disk $2,987 + object storage $3,422 |
| Higher performance | business-192, 3 x 192 GB / 48 vCPU | for a customer-facing roll-out or doubling concurrency | $18,106 |
| Minimum that fits | business-64, 3 x 64 GB / 16 vCPU | fits on data, but query memory at 96% leaves nothing for a busy day | $10,308 |

Local disk is 4,060 GB per node (2,835 GB at 70% fill). No sharding: one shard holds this
comfortably, and the customer's application keeps working without Distributed tables.

**What the hot window is worth.** The same data kept entirely on local disk needs business-256,
runs at 98% of the RAM budget and costs about $29,100 a month. That comparison belongs in the
proposal; it is the reason for the tiering recommendation.

**Billing assumptions shown to the SA.** Extra disk counted on all three nodes; object storage
counted once per replica. With `--cold-copies 1` the recommended option is $12,331. Confirm which
applies before the number goes out.

## Staging: mirrors production settings, single node

```
python3 scripts/analytics_sizing.py --compressed-gb-per-day 21 --retention-days 400 --hot-days 90 --plan startup-64
```

Today's volume, no growth. startup-64: RAM at 59% for the dashboards profile, every profile fits,
2,700 GB local disk, about $2,454 a month (plan $1,040, extra disk $654, object storage $760).
Same hot window and table TTLs as production, so query latency measured here means something.

## Dev: reverse sizing on startup-16

```
python3 scripts/analytics_sizing.py --compressed-gb-per-day 21 --retention-days 30 --plan startup-16
```

| Profile | Fits 30 days? | Most days that stay hot |
|---|---|---|
| real-time 1:30 | no | 22.9 |
| dashboards 1:50 | yes, RAM 78.8% | 38.1 |
| ad hoc 1:100 | yes | 76.2 |

Outcome: dev holds the most recent 30 days on startup-16 with 910 GB of local disk, about $480 a
month. A full copy of production does not belong on this plan.

## Final matrix presented

| Environment | Plan | Topology | Data | Price / month (google-europe-west1) |
|---|---|---|---|---|
| Production | business-128 | 3 nodes, 1 shard | 400 days, 90 hot, sized for 1.5x growth | $14,612 |
| Staging | startup-64 | 1 node | 400 days, 90 hot, today's volume | $2,454 |
| Dev | startup-16 | 1 node | last 30 days | $480 |
| Total 24x7 | | | | about $17,550 |

Table settings that went with it: partition by month; `SETTINGS storage_policy = 'tiered'` with
`TTL event_date + INTERVAL 90 DAY TO VOLUME 'remote'` on the event tables; a 400-day delete TTL;
the rollup materialized view kept local.

## Validation plan and ops notes in the same document

- Load one week of production data into staging; compare compressed size per day with the 21 GB
  assumption and the dashboard p95 with today's.
- Replay the peak hour; watch memory per query and the number of concurrent queries against the
  node limits.
- Run two of the year-over-year reports against tiered data and agree whether their run time is
  acceptable; if not, widen the hot window before go-live rather than after.
- Backups are daily with 14 days retention on Business; no point-in-time recovery.
- Dev and staging can be powered off outside working hours; billing stops while off.
