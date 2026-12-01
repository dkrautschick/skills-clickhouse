# Reading an existing system: queries to forward and what a size number means

Use this when the customer already runs ClickHouse (self-managed, ClickHouse Cloud, another
provider) or quotes a size from a different system. The first half replaces half the
questionnaire; the second half stops you from sizing on the wrong kind of gigabyte.

## If the customer already runs ClickHouse

Five read-only queries against system tables. They read metadata and query statistics, no table
data. Ready to forward:

> Could you run these in clickhouse-client or your SQL console and send us the output? They read
> system tables only, no table contents. If a table or column is missing in your version, skip
> that query.
>
> ```sql
> -- 1. Size per table: rows, compressed and uncompressed size, compression ratio, parts
> SELECT database, table,
>        sum(rows) AS rows,
>        formatReadableSize(sum(data_compressed_bytes)) AS compressed,
>        formatReadableSize(sum(data_uncompressed_bytes)) AS uncompressed,
>        round(sum(data_uncompressed_bytes) / sum(data_compressed_bytes), 1) AS ratio,
>        count() AS parts
> FROM system.parts WHERE active
> GROUP BY database, table ORDER BY sum(data_compressed_bytes) DESC LIMIT 30;
>
> -- 2. Size per partition of the biggest table (shows volume per day or month)
> SELECT partition, sum(rows) AS rows, formatReadableSize(sum(data_compressed_bytes)) AS compressed
> FROM system.parts WHERE active AND database = '<db>' AND table = '<table>'
> GROUP BY partition ORDER BY partition DESC LIMIT 40;
>
> -- 3. Query load by hour, last 7 days: count, memory and duration
> SELECT toStartOfHour(event_time) AS hour, count() AS queries,
>        formatReadableSize(quantile(0.95)(memory_usage)) AS p95_memory,
>        formatReadableSize(max(memory_usage)) AS max_memory,
>        quantile(0.95)(query_duration_ms) AS p95_ms
> FROM system.query_log
> WHERE type = 'QueryFinish' AND query_kind = 'Select' AND event_time > now() - INTERVAL 7 DAY
> GROUP BY hour ORDER BY queries DESC LIMIT 24;
>
> -- 4. Peak concurrent queries, last 7 days
> SELECT toStartOfMinute(event_time) AS minute, max(CurrentMetric_Query) AS concurrent_queries
> FROM system.metric_log WHERE event_time > now() - INTERVAL 7 DAY
> GROUP BY minute ORDER BY concurrent_queries DESC LIMIT 10;
>
> -- 5. Cluster shape, disks and version
> SELECT cluster, shard_num, replica_num, host_name FROM system.clusters;
> SELECT name, formatReadableSize(total_space) AS total, formatReadableSize(free_space) AS free FROM system.disks;
> SELECT version();
> ```
>
> Please add the RAM and CPU count of one node; that is quicker to tell than to query.

What each one tells us:

- **Query 1** is the sizing input. `compressed` summed over the tables in scope is the data for
  one replica (run on one node). `ratio` is the real compression, replacing any assumption. Many
  parts per table (thousands) point to small inserts or over-partitioning.
- **Query 2** gives compressed GB per day or month directly: this is `--compressed-gb-per-day`.
  It also shows the retention actually in the table and whether volume is growing.
- **Query 3** gives the busiest hours, the p95 memory of a query (`--query-mem-gb`) and whether
  queries take milliseconds or minutes, which points at the workload profile.
- **Query 4** gives `--peak-queries`. `system.metric_log` is optional in ClickHouse; if it is
  missing, ask for the peak in words.
- **Query 5** gives shards and replicas today, disk headroom and the version. A sharded source
  moving to a single-shard Business plan simplifies the application; say so.

Run query 1 on a single node. On a sharded cluster the totals are per shard: multiply by the
shard count, or query through `clusterAllReplicas` and divide by the replica count.

How to feed the result into the calculator:

```
python3 scripts/analytics_sizing.py --compressed-gb-per-day <query 2> --retention-days <target> --hot-days <routinely queried> \
    --peak-queries <query 4> --query-mem-gb <query 3 p95> --growth <x> --ha
```

## If the size comes from another system

State in the write-up which of these the number was and how it was converted. Every conversion
below is an assumption until a day of data has been loaded into ClickHouse and measured.

| The customer gives | What it measures | Treat as | Note |
|---|---|---|---|
| JSON, CSV or NDJSON volume per day | uncompressed text | raw; `--raw-gb-per-day`, compression 5 and 10 | field names repeat in JSON, so ratios are often at the high end |
| Rows per day | a count | raw via `--rows-per-day` and `--row-bytes` | ask for a sample row; 500 bytes is a placeholder for a 20-30 field event |
| Kafka bytes in per day | producer payload, often already compressed | ask for the uncompressed size or the codec | do not apply a compression ratio to compressed bytes |
| PostgreSQL / MySQL table size | row store incl. indexes and bloat | raw | subtract indexes if listed separately |
| Elasticsearch / OpenSearch `store.size` | inverted index plus source, per copy | raw, primaries only | divide by (1 + replicas) first |
| Snowflake / BigQuery / Redshift storage | already columnar and compressed | compressed; `--compressed-gb` | compression is of the same order as ClickHouse; flag as approximate |
| Parquet / ORC files in object storage | columnar, compressed | compressed; `--compressed-gb` | closest to what ClickHouse will store |
| An existing ClickHouse | compressed parts | compressed, measured | best input there is |

Two questions belong with any of these: how long is the data kept **in the new service** (often
longer than today, because it gets cheaper), and does the number include copies or replicas.
