# Discovery questions for ClickHouse analytics sizing

Ask in this order; stop as soon as you can compute. Each question says *why* it matters so you can
explain it to the customer rather than interrogate them. Offer defaults in brackets so the
conversation moves even when they do not know.

## Must-have (cannot size without)

1. **How much data arrives per day, and what does that number measure?**
   Rows per day with an average row size, or GB per day. Raw JSON / CSV, the size in the current
   database, and compressed size in ClickHouse differ by up to 10x. See
   `analytics/existing-cluster-queries.md` for what each source means.
   [If only rows are known: 500 bytes per raw row. If compression is unknown: size for 5x and 10x
   and show both]
2. **How long is data kept, and how much of that is queried routinely?**
   Retention sets total storage. The routinely queried part is the hot window: it sets RAM and
   local disk; the rest can sit in object storage at less than half the price per GB.
   [90 days retention, all of it hot]
3. **What kind of querying?** Customer-facing analytics, dashboards, ad hoc reporting or archive.
   It picks the memory-to-storage ratio, a 4x spread in RAM. [dashboards, 1:50]
4. **Production, or dev / test?**
   Decides Business (3 nodes, 3 replicas) versus Startup (single node). [prod = Business]

## Environments (do not assume dev / staging / prod)

The number of environments and how they run often moves the quote more than any sizing detail.
Ask, do not inherit a three-environment pattern.

1. **Which environments are in scope for this quote?** Production only; prod plus one non-prod;
   or dev, staging and prod. [production only, with a note that non-prod can be added]
2. **For each non-prod environment, what data does it hold?** A full copy, a fixed subset, or
   "whatever fits on plan X". The last one is reverse sizing: fix the plan and report how much
   data and how many days stay hot per profile. [a recent subset: 30 days]
3. **Which environments need HA?** Usually only production. Startup plans are a single node with
   2 days of backups; recovery is a restore from the last daily backup. [prod only]
4. **Running hours.** 24x7, or powered off outside working hours. Billing is hourly and stops when
   a service is powered off; a backup is taken before power-off and the service is rebuilt from it
   at power-on, which takes longer the more data there is. Suits dev, not prod. [24x7]
5. **Does staging mirror production configuration?** If staging is where query latency gets
   tested, keep the same hot window and table settings even on a smaller plan. [yes]

## Shape the recommendation

5. **Growth over the next 12-24 months?** [1.5x for a new product, 1.2x for a stable source]
6. **Peak concurrent queries and how heavy they are.** Concurrency times memory per query is a
   budget of its own, separate from the data. [not sized; flag it. With a number but no memory
   figure: 2 GB per heavy query]
7. **Latency expectation.** Tens of milliseconds for end users pushes to the real-time profile and
   more vCPU; "a report that takes a few seconds" is the dashboard or ad hoc profile.
8. **Query shape.** Aggregations over a time range are the easy case. Large joins, DISTINCT over
   high-cardinality columns, FINAL and big dictionaries need memory the ratio does not see.
9. **Ingest pattern.** Batches or single rows, how many inserts per second, from where (Kafka,
   PostgreSQL, S3, application). Many small inserts are a problem regardless of plan size.
10. **Materialized views, projections, rollup tables.** Each is extra stored data. [none]
11. **Updates and deletes.** Occasional corrections are fine; frequent row updates are not an
    analytics workload.
12. **Is tiered storage acceptable?** Older data slower to query, in exchange for a much lower
    price. Aiven's own cloud accounts only, not BYOC; cannot be switched off per table once on. [yes]
13. **Tables and tenants.** One wide table or hundreds? Per-tenant databases hit the 400-database
    limit; a tenant column in the sorting key is the usual answer.

## Environment and commercials

14. **Cloud and region.** Prices differ per region. AWS, Google Cloud and Azure are supported.
    Private networking (VPC peering, PrivateLink) needed? Priced separately.
15. **Existing system?** If ClickHouse: the five queries in `analytics/existing-cluster-queries.md`.
    If Snowflake, BigQuery, Redshift, Elasticsearch, PostgreSQL: which size they are quoting.
16. **Backups / recovery expectations.** Aiven takes one backup a day, no point-in-time recovery;
    retention 2 / 14 / 30 days on Startup / Business / Premium. Backups stay in the service region.
17. **Integrations.** Kafka (via Aiven integration, not the Kafka table engine in SQL),
    PostgreSQL, object storage. They decide where ingest CPU is spent.

## What you still should say even if they answer everything

- Numbers are estimates from documented ratios, not a benchmark; latency and compression must be
  validated with their data and their queries before go-live.
- The hot window and the profile can be changed without a plan change if the plan is sized for
  it; that is why the recommendation is not simply the smallest plan that fits.

## Before the call: the checklist to hand the SA

When the SA asks "what should I find out?", give them this, phrased for the customer and trimmed
to what applies. Each line carries the reason so the SA can explain it on the call.

**Must-have (we cannot size without these)**
1. How much data arrives per day: rows and a typical row size, or GB? Is that raw data, the size
   in your current system, or compressed? *The same data differs by up to 10x between those.*
2. How long do you need to keep it, and how far back do your regular queries and dashboards
   look? *Recent data stays on fast disk and drives memory; older data can go to cheaper storage.*
3. Who queries it and how: end users in your product, internal dashboards, analysts running ad
   hoc reports? *Decides how much memory each terabyte needs, a 4x spread.*
4. Is this production, and does it need high availability? *Three nodes with three copies of the
   data versus a single node.*
5. Which environments do you want priced: production only, or dev and staging too? For each
   non-production one: full data or a subset, 24x7 or powered off out of hours? *Often the biggest
   swing on the monthly number.*
6. Which cloud and region, and do you need private connectivity? *Prices differ by region;
   private networking is priced separately.*

**Shape the recommendation**
7. Expected growth over 12-24 months? *We size for the end of the period.*
8. How many queries run at the same time at peak, and are they light lookups or heavy
   aggregations? *Concurrent heavy queries need memory of their own.*
9. What response time do users expect? *Sub-second for end users needs more memory and CPU than
   reports that may take seconds.*
10. Do your queries join large tables, or deduplicate / count distinct over very large sets?
    *Those need extra memory beyond what the data volume suggests.*
11. How does data arrive: batches or row by row, from Kafka, a database, files? *Many small
    inserts need a different setup, not a bigger plan.*
12. Do you maintain rollups or materialized views? *They are additional stored data.*
13. Are rows updated or deleted after they are written? *Frequent updates change whether
    ClickHouse is the right tool for that part.*
14. Would keeping older data on object storage be acceptable, with slower queries on it? *It is
    the main cost lever.*

**If ClickHouse already exists**
The customer can run five read-only queries and send the output; it answers questions 1, 2, 8 and
partly 3 with measured numbers. Forward the block from `analytics/existing-cluster-queries.md`
(sizes per table and partition from `system.parts`, query load from `system.query_log`, peak
concurrency from `system.metric_log`, cluster shape, version) and ask for the RAM and CPU of one
node. Paste the whole reply into the skill as-is; it extracts the inputs from the tables.

**If the data lives in another system** (Snowflake, BigQuery, Redshift, Elasticsearch,
PostgreSQL): ask for table sizes and row counts of the tables in scope, and which kind of size it
is. The conversion table is in the same reference file.

**Commercials and operations**
15. Backup expectations beyond one backup a day (kept 14 days on Business)? No point-in-time recovery.
16. Is powering non-production off out of hours acceptable?
17. Timeline for migration and cut-over; who owns the application-side switch?

## What SA input looks like, and how much to infer from it

The SA rarely answers a questionnaire. They paste what they have. Extract everything that is
already there, state your assumptions, and ask only for the gaps. Three typical shapes:

### Sparse: a one-liner after a first call

> Customer wants ClickHouse for clickstream analytics, about 50M events a day, prod on AWS
> Frankfurt. Which plan?

Extract: production (Business, 3 replicas), aws-eu-central-1 (not the bundled price region), 50M
rows a day.
Ask, then wait: row size or what a day weighs and what that measures; retention and hot window;
who queries it (profile); peak concurrent queries; growth; environments. Offer defaults with each
so "go with your defaults" is a valid one-line answer, and size only after that answer arrives.

### Medium: discovery-call notes

> - adtech, currently Snowflake, cost is the driver, want to move reporting to Aiven, GCP europe-west1
> - impression and click events, ~1.2B rows/day, about 300 bytes per row as JSON
> - keep 13 months, dashboards look at last 30 days, finance runs monthly reports over the full year
> - need HA
> - ~25 dashboard users at peak, a handful of analysts
> - growth 30% a year
> - staging too, can be small

Extract: raw 360 GB a day (1.2B x 300 B), 395 days retention, hot window 30 days, dashboards
profile with occasional full-range reports (cold data in object storage is acceptable for
monthly reports), HA, google-europe-west1 (matches the bundled reference, so prices are exact for
that date), growth 1.3.
Ask: compression (no measurement, so 5x and 10x unless they can load a sample); peak concurrent
queries (25 users is not 25 queries); what staging holds and whether it runs 24x7.

### Rich: forwarded customer email with cluster stats

> We run ClickHouse 24.8 self-managed on 3 x r6i.4xlarge (16 vCPU, 128 GB) in eu-west-1, one
> shard, three replicas. Private networking is a must.
>
> ```
> database  table          rows          compressed  uncompressed  ratio  parts
> events    page_views     412000000000  6.21 TiB    58.4 TiB      9.4    1840
> events    sessions_mv    9800000000    410.5 GiB   2.9 TiB       7.2    312
> ```
>
> Partitions are monthly, about 520 GiB a month for page_views. Retention is 12 months today, we
> would like 24. Peak is around 35 concurrent queries, p95 memory 1.8 GiB. We want dev on the
> smallest plan that makes sense. What happens to cost if we keep only 3 months on fast disk?

Extract: measured compressed volume (page_views 520 GiB a month, about 18.6 GB a day, plus the
materialized view at about 7% on top), real compression 9.4, target retention 730 days, current
node shape as a sanity check, peak queries 35 at 1.8 GB, region aws-eu-west-1 (not the bundled
price region: say so, offer the plan-reference refresh), private connectivity, reverse sizing for
dev, and an explicit hot-window question (run 90 hot days and all-local and show both).
Ask: growth; whether dashboards are internal or customer-facing. Both have defaults, so you can
size immediately and confirm afterwards.

### The reflect-back pattern

Whatever the shape, answer first with a short three-part list before any numbers:

- **What I have**: the inputs extracted, each with its source ("9.4x compression from system.parts").
- **What I assume**: the defaults you are applying and why ("dashboards profile, nothing says customer-facing").
- **What I need**: the gaps, each with a default so the SA can wave them through.

Then **stop and wait**. Ask all gaps in one round and do not run the calculator on defaults in
the same turn, even for a "rough estimate"; a guessed compression ratio or retention is easily
2-5x off and rough numbers get forwarded. Size once the SA answers or explicitly says "use your
defaults". This keeps the SA in control of the assumptions and makes the final write-up traceable.
