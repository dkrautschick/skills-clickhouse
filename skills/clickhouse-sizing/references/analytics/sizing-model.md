# Analytics: sizing model and conversation

Read this file when the workload is analytics on MergeTree tables: events, logs, metrics,
clickstream, dashboards, customer-facing analytics, reporting. It is the index of the analytics
module and the explanation behind every RAM, disk and price number.

| File | Read when |
|---|---|
| this file, sections 1-8 | you need to explain or defend a number: the formulas, the node budgets, what the hot window and the profile change |
| `existing-cluster-queries.md` | the customer already runs ClickHouse, or gives a size from another system and you need to know what it measures |
| `worked-example.md` | before writing a recommendation; the flow and the shape of the answer |

Script: `scripts/analytics_sizing.py` implements the formulas below and hands the demands per
profile to `scripts/plan_matrix.py`, so you rarely compute by hand.

## The conversation, analytics-specific

You cannot size without **daily volume**, **what that number measures** and **retention**. A
customer who says "500 GB a day" may mean raw JSON, the size in their current database, or
compressed parts in ClickHouse; the three differ by up to 10x. If compression is unknown, size
for 5x and 10x and show both. Ask early **how much of the retention is queried routinely**,
because that sets the hot window, and the hot window drives RAM and local disk together. Then the
**workload profile**: customer-facing queries that must answer in tens of milliseconds want far
more RAM per GB than a compliance archive. Show the profile table so the customer sees RAM as a
dial they control, and the hot window as the second dial.

## Things that bite

- **Raw is not compressed.** Always state which one a number is. `system.parts` gives the real ratio.
- **The ORDER BY key and column types decide compression.** A poor sorting key or String columns
  where LowCardinality or numeric types fit can halve the ratio. Assumed ratios are the weakest input.
- **Materialized views, projections and rollup tables are extra data.** They can add 10-100% on top
  of the base table. Ask for them; add their size to the volume.
- **Many small inserts hurt more than volume.** Thousands of tiny inserts per second create parts
  faster than merges remove them. Ask for batch size; recommend batching or async inserts.
- **Updates and deletes are mutations.** They rewrite parts and need disk and CPU; a workload
  built on frequent row updates is not an analytics workload (see "Out of scope" in SKILL.md).
- **Query memory is not in the ratio.** Large GROUP BY, joins, DISTINCT over high-cardinality
  columns and FINAL can need many GB per query. Ask for peak concurrent queries; measure
  `memory_usage` in `system.query_log` when a cluster exists.
- **Sharding changes the application.** A sharded plan needs Distributed tables for reads and
  writes. Do not recommend Premium to save money on paper.
- **Tiered storage is one-way per table.** Once enabled it cannot be turned off; data beyond 80%
  local disk usage moves to object storage even without a TTL.
- **Levers that need no plan change:** the hot window (TTL to object storage), adding local disk on
  Startup and Business, spill-to-disk settings for heavy queries. Levers that do: RAM, vCPU, shards.

## 1. Node model on Aiven

| Item | Value | Source |
|---|---|---|
| ClickHouse server memory cap (`max_server_memory_usage`) | 65-70% of host RAM | Aiven default settings |
| Mark cache, index mark cache, uncompressed cache | about 7% of RAM each | Aiven default settings |
| Concurrent queries | 100 per 16 GB RAM; setting range 100-800 | Aiven limits, default settings |
| Connections | 4,000 per node (1,000 on the smallest) | Aiven limits |
| Insert guard (`min_free_disk_ratio_to_perform_insert`) | 5% free disk | Aiven default settings |
| Each node also runs | ZooKeeper, one process per node | Aiven service architecture |

The script uses 65% as the server cap. It budgets **half of the cap for concurrent queries**; the
other half is the caches above, merges, inserts, primary keys in memory and dictionaries. That
50% is the skill's rule, not a documented number. What the cap leaves (30-35% of RAM) is the OS
page cache and ZooKeeper.

| Node RAM | Server cap (65%) | Query budget (50% of cap) | Concurrent queries |
|---|---|---|---|
| 8 GB | 5.2 | 2.6 | 50 |
| 16 GB | 10.4 | 5.2 | 100 |
| 32 GB | 20.8 | 10.4 | 200 |
| 64 GB | 41.6 | 20.8 | 400 |
| 128 GB | 83.2 | 41.6 | 800 |
| 192 GB | 124.8 | 62.4 | 800 |
| 256 GB | 166.4 | 83.2 | 800 |

The concurrent-query column applies the "100 per 16 GB" rule with the 800 ceiling of the settings
range. Treat it as approximate and check it on the service when concurrency is the binding factor.

## 2. From ingest to compressed data

```
raw_per_day        = rows_per_day x bytes_per_row            # or given directly in GB
compressed_per_day = raw_per_day / compression               # or measured in system.parts
total              = compressed_per_day x retention_days x growth        # one copy
```

- **Compression** is raw (uncompressed) size over size on disk. The script defaults to 5, on
  purpose conservative. The ClickHouse sizing guide's logging example works out to roughly 8:1.
  Well-modelled event and log data often lands between 5 and 15. Measure rather than argue: load
  one day into a trial service and read `system.parts`.
- **Growth** multiplies the volume; size for the end of the period the customer plans for.
- Everything is **one copy**. Replication is added by the plan, not by the customer (section 7).

## 3. Hot and cold: tiered storage

```
hot  = compressed_per_day x hot_days x growth       # local SSD on every replica
cold = total - hot                                   # object storage
```

- Aiven for ClickHouse has two tiers: network-attached SSD on each node and object storage. Data
  moves when local disk usage reaches **80%** (default), or by a **TTL** you set per table.
- Object-stored data stays queryable with the same SQL, more slowly; a local on-disk cache for
  remote files is enabled by default.
- Available on AWS, Google Cloud and Azure in Aiven's own cloud accounts (not BYOC). Once enabled
  it cannot be turned off; the way back is copying into a new table.
- The model keeps cold data out of the RAM ratio. That is deliberate and it is the skill's rule:
  it holds when cold data is queried occasionally. If the customer routinely queries the full
  retention, raise `--hot-days` instead of relying on the cache.

## 4. RAM from the memory-to-storage ratio

The ClickHouse sizing guide gives memory-to-storage ratios per replica: **1:100 to 1:130** for
high volume or long retention, **1:30 to 1:50** for frequently accessed data such as
customer-facing workloads, and never less than 8 GB. Its two published examples sit at 1:50 and 1:60.

```
RAM per shard = hot data per shard / ratio
```

| Profile (`--profile`) | Ratio | Use when |
|---|---|---|
| `realtime` | 1:30 | customer-facing analytics, low latency, most queries hit recent data repeatedly |
| `interactive` (default) | 1:50 | dashboards and regular reporting on the hot window |
| `warehouse` | 1:100 | ad hoc analysis, long retention kept local, queried now and then |
| `archive` | 1:130 | compliance-style retention on local disk, rarely read |

The four ratios are the ends and the middle of the documented ranges. The mapping of a customer's
words to a profile is judgement; write down which profile you chose and why.

Worked numbers for 3,375 GB of hot data (200 GB raw a day, 8x, 90 days, 1.5x growth):

| Profile | RAM wanted | Smallest Business plan |
|---|---|---|
| real-time 1:30 | 112.5 GB | business-128 |
| dashboards 1:50 | 67.5 GB | business-128 |
| ad hoc 1:100 | 33.8 GB | business-64 |
| archive 1:130 | 26.0 GB | business-32 |

## 5. Query memory and concurrency

```
queries per node   = peak concurrent queries / replicas per shard     # every query touches every shard
query memory/node  = queries per node x GB per query                  # must fit the query budget (section 1)
```

- Connections land on a random node, so three replicas share the query load. Size for the normal
  case and say that one node down leaves two.
- `--query-mem-gb` defaults to 2 GB per heavy query. It is a placeholder. With an existing cluster
  use the p95 of `memory_usage` from `system.query_log`.
- For price-sensitive cases ClickHouse can spill GROUP BY and ORDER BY to disk
  (`max_bytes_before_external_group_by`, `max_bytes_before_external_sort`) at a performance cost.
- When `--peak-queries` is not given, the recommendation is sized on data only. Say so.

## 6. Local disk and storage cost

```
local disk per node = hot data per shard / 0.70
```

- **70% planned fill** is the skill's rule: it stays below the 80% point where tiered storage
  starts moving data, and leaves room for merges, mutations and the 5% insert guard.
- **Startup and Business**: 100 GB per node in the plan, extendable to 102,400 GB per node with
  dynamic disk sizing, priced per GB-month. Disk is a cost line here, not a fit criterion. Added
  disk can be removed again; it is slower than the original disk until the next maintenance update.
- **Premium**: fixed local disk (1,150 GB per 16 GB of RAM per node), no dynamic disk sizing. Disk
  is a fit criterion.
- **Price** = plan + extra local disk + object storage. Two assumptions sit under the storage
  lines; the scripts print them every time and they must be confirmed before quoting:
  1. extra local disk is billed per GB on every node (3 nodes pay 3x);
  2. object storage is billed once per replica (`--cold-copies 1` shows the single-copy figure).

## 7. Shards and replicas

- **Startup**: 1 node, 1 copy. **Business**: 3 nodes, 1 shard, every node holds all data and
  serves reads and writes. **Premium**: 2-10 shards of 3 nodes each.
- Data replicated = nodes / shards. Three Business-16 nodes do not hold three times the data of
  a Startup-16; they hold the same data three times.
- The ClickHouse guide says to scale vertically before adding shards and to pick the largest
  server practical, because re-sharding is costly. The recommender follows that: a single-shard
  plan wins over a sharded one whatever the price.
- On Aiven every MergeTree table is created as ReplicatedMergeTree automatically. On sharded
  plans the application reads and writes through a Distributed table.

## 8. vCPU

- Startup and Business nodes have 1 vCPU per 4 GB RAM; Premium nodes 1 vCPU per 8 GB.
- The ClickHouse guide's memory-to-CPU ratios: 8:1 for data warehousing, 4:1 general purpose,
  2:1 for compute-optimised high-concurrency use. So Business matches general purpose, Premium
  matches warehousing, and neither is compute-optimised.
- The script does not compute a vCPU demand. It applies a floor to the comfortable pick
  (4 vCPU per node with `--ha`, 2 otherwise; `--min-vcpu` changes it). For customer-facing,
  high-concurrency workloads go one plan up for the vCPU even when RAM fits, and say that this is
  a judgement to confirm in a load test.

## What the model does not cover

Memory for large joins and dictionaries, Memory-engine tables, heavy mutation workloads, vector
similarity indexes, and the CPU cost of ingest (Kafka integrations, many materialized views). Size
storage with the model, name the gap, and plan a test.

Sources: ClickHouse documentation "Sizing and hardware recommendations"; Aiven documentation
"Aiven for ClickHouse limits and limitations", "Aiven for ClickHouse 26.3 default settings",
"Service architecture", "Tiered storage in Aiven for ClickHouse", "Add or remove storage"; Aiven
pricing page and API (plans, prices, 2026-12-01).
