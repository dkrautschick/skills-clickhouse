# Output template for a sizing recommendation

Use this structure whenever the user wants something they can send to a customer or paste into a
proposal. Keep every number traceable to an input or a formula. Replace `<...>`.

---

# <Customer> - Aiven for ClickHouse sizing for <workload>

**Cloud / region:** <cloud-region> · **ClickHouse version:** <26.x> · **Date:** <YYYY-MM-DD>

## 1. Inputs and assumptions

| Item | Value | Source |
|---|---|---|
| Daily volume | <rows / GB per day>, <raw / compressed> | customer / measured in `system.parts` |
| Compression | <ratio> | measured / assumed (shown for 5x and 10x) |
| Retention | <N days> | customer |
| Hot window (local SSD) | <H days> | what is queried routinely |
| Growth | x <g> | customer / assumed |
| Workload profile | <dashboards, 1:50> | customer description |
| Peak load | <Q concurrent queries x M GB> | measured / assumed / not sized |
| Extra stored data | <materialized views, projections> | customer |
| Node model | server memory cap 65% of RAM, half of it for queries; local disk planned at 70% | Aiven defaults + skill rules |

## 2. Data volume

| | GB (one copy, compressed) |
|---|---|
| Per day, after growth | |
| Total over retention | |
| Hot, on local SSD | |
| Cold, in object storage | |

## 3. RAM by workload profile

| Profile | Ratio | RAM the hot data wants | Smallest plan that fits |
|---|---|---|---|
| real-time / customer-facing | 1:30 | | |
| dashboards (recommended) | 1:50 | | |
| ad hoc / long retention | 1:100 | | |
| rarely queried | 1:130 | | |

One paragraph: what the profile means (how much memory backs each GB of hot data), that the
ratios are ClickHouse's published ranges, and what the hot window changes (RAM and local disk
down, queries on older data slower). See `analytics/sizing-model.md` sections 3 and 4.

## 4. Plan options

| Option | Plan | Nodes x RAM / vCPU | Shards | Binding budget used | Local disk / node | Plan | Extra disk | Object storage | Total / month |
|---|---|---|---|---|---|---|---|---|---|
| Recommended | | | 1 | | | | | | |
| Higher performance | | | | | | | | | |
| Minimum that fits | | | | | | | | | |

Explain why "Recommended" is not "Minimum": growth, concurrency, the next profile still fitting,
vCPU. If tiering is part of the recommendation, add one line with the all-local price for
comparison. State the two storage-billing assumptions the calculator printed and whether they
have been confirmed.

## 5. Per environment (one row per environment in scope; omit the section for production-only)

| Environment | Dataset | Plan | Topology | Hours | Est. price / month |
|---|---|---|---|---|---|
| <Production> | full, <H> days hot | | 3 nodes, 1 shard | 24x7 | |
| <Staging, if in scope> | <full / subset> | | 1 node | <24x7 / office hours> | |
| <Dev, if in scope> | <subset / what fits plan X> | | 1 node | <24x7 / powered off nights> | |
| **Total** | | | | | |

If any environment is powered off part of the time, show both the 24x7 and the scheduled figure.

## 6. Table configuration

```sql
CREATE TABLE <db>.<table> ( ... )
ENGINE = MergeTree                       -- becomes ReplicatedMergeTree on Aiven
PARTITION BY toYYYYMM(<date column>)
ORDER BY (<low-cardinality filter columns>, <time column>)
TTL <date column> + INTERVAL <H> DAY TO VOLUME 'remote',     -- hot window, then object storage
    <date column> + INTERVAL <N> DAY DELETE                  -- retention
SETTINGS storage_policy = 'tiered';
```

Leave out the `TO VOLUME` line and the `storage_policy` setting when tiered storage is not used.
On a sharded (Premium) plan add the Distributed table the application reads and writes through.

## 7. Validation plan and levers

- Load a representative day (better: a week); compare compressed GB per day with section 2.
- Replay real queries at peak concurrency; record p95 latency, memory per query, concurrent queries.
- Query cold data the way it will really be queried; agree whether the latency is acceptable.
- Levers that need no plan change: hot window (TTL), extra local disk on Startup and Business,
  spilling heavy GROUP BY / ORDER BY to disk. Levers that do: plan size, sharding.

## 8. Migration and operations (if relevant)

How the data gets there (from an existing ClickHouse, from object storage, through Kafka or
PostgreSQL integrations), who switches the application, daily backups with the plan's retention
and no point-in-time recovery, power on/off for non-production. Check the current Aiven
documentation for the migration path before promising one.

---

Close with the caveat that numbers are estimates from documented ratios and that compression and
latency are to be confirmed with the customer's own data and queries.
