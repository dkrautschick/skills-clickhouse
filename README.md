# skills-clickhouse

This is a Claude skill that helps Aiven solutions architects size and price **Aiven for ClickHouse**
services. You describe the workload in writing, the skill asks for what is missing, computes the
footprint and proposes plans with prices and a customer-ready write-up. It also works **before**
the customer conversation: ask it what to find out on the call and it hands you the question
checklist, with the queries to request if the customer already runs ClickHouse.

Today it covers **analytics on MergeTree tables**: events, logs, metrics, dashboards,
customer-facing analytics and warehouse-style reporting. For transactional (OLTP) workloads and
for vector-search-first workloads it stops and says so instead of improvising a sizing.

**How it was built.** It is an adaptation of the Aiven for OpenSearch sizing skill
(`skills-opensearch`): same conversation, same file layout, same split between scripts that do
the arithmetic and references that carry the judgement. The sizing model is new, because
ClickHouse is sized by different things: compressed data volume, how much of it stays on local
SSD, a memory-to-storage ratio per workload profile, and query memory. The ratios come from the
ClickHouse sizing guide, the node limits from the Aiven documentation, the plans and prices from
the Aiven pricing page and API.

**What it is not yet.** The OpenSearch skill was reverse engineered from a sizing that had been
delivered to a customer and reproduces it exactly. This one has not been calibrated against a
delivered ClickHouse sizing. The worked example is synthetic and says so. The first real
engagement should replace it; see "Extend it". Two price assumptions are also open, see
"Open assumptions" below.

---

## 1. Install (two minutes)

Clone the repo anywhere, then link the skill folder into Claude Code's skills directory:

```bash
git clone <this-repo-url> skills-clickhouse
cd skills-clickhouse
ln -s "$(pwd)/skills/clickhouse-sizing" ~/.claude/skills/clickhouse-sizing
```

Needs Python 3, nothing else.

**Check it is installed.** Start a new Claude Code session, type `/skills` and look for
`clickhouse-sizing` in the list. If it is missing, check that the symlink resolves
(`ls ~/.claude/skills/clickhouse-sizing/SKILL.md`) and start a fresh session; skills are read at
startup. From then on it triggers on sizing questions by itself, or you can call it with
`/clickhouse-sizing`.

To use it in one project only, link into `<project>/.claude/skills/` instead of `~/.claude/skills/`.
`git pull` in the clone updates the skill in place because it is a symlink.

**Uninstall.** Remove the symlink, not its target (no trailing slash):

```bash
rm ~/.claude/skills/clickhouse-sizing        # or <project>/.claude/skills/clickhouse-sizing
```

---

## 2. Use it: paste what you know

Paste whatever you have: a one-liner, call notes, a forwarded customer email, `system.parts`
output. The skill extracts the inputs that are already there, asks for the gaps in one round and
sizes only after you answer or say "use your defaults". A sizing built on a guessed compression
ratio or retention is easily 2-5x off, so even a "rough estimate" gets the questions first.

**Tip:** Claude can skip skills on short messages. When the request is brief, or the output is
going to a customer, start with `/clickhouse-sizing` or say "use the clickhouse-sizing skill".

### Scenario: from a sparse request to a recommendation

**You**

> Customer wants ClickHouse for product analytics, about 60M events a day, prod on Google Cloud
> Belgium. Which plan?

**Claude** does not size yet. It reflects back what it has, what it assumes and what it still
needs, with a default for each, then waits:

> **What I have:** production (3 nodes, 3 replicas), google-europe-west1, ~60M rows a day.
> **What I assume:** MergeTree tables, data partitioned by time, no sharding unless a single shard cannot hold it.
> **What I need:**
> 1. How big is a day of data, and what does that number measure: raw JSON, the source database, or compressed size in an existing ClickHouse? *(default if unknown: 500 bytes per raw row, sized for 5x and 10x compression, both shown)*
> 2. How long is data kept, and how much of that is queried routinely? *(default: 90 days, all of it hot)*
> 3. What kind of querying: customer-facing, dashboards, ad hoc reporting? *(default: dashboards)*
> 4. How many heavy queries run at the same time at peak? *(default: not sized, flagged)*
> 5. Growth over 12-24 months? *(default: 1.5x)*
> 6. Production only, or dev / staging too? *(default: production only)*

**You**

> They run ClickHouse already: 21 GB compressed per day in system.parts, 400 days retention,
> dashboards mostly on the last 90 days, about 40 queries at once at peak, roughly 1.5 GB each.
> Growth 1.5x. Prod only.

**Claude** runs the calculator and answers with options, not a single number:

> 31.5 GB compressed per day after growth, 12.6 TB over 400 days. 90 days hot on local SSD
> (2.8 TB), 9.8 TB in tiered object storage.
>
> | Profile | RAM the hot data wants | Smallest Business plan that fits |
> |---|---|---|
> | real-time (1:30) | 94.5 GB | business-128 |
> | dashboards (1:50), recommended | 56.7 GB | business-64 |
> | ad hoc (1:100) | 28.4 GB | business-64 (query memory binds) |
>
> **Recommended: business-128** (3 x 128 GB / 32 vCPU, one shard): RAM at 44%, query memory at
> 48%, and the real-time profile still fits, so dashboards can get faster without a plan change.
> About $14,600 a month: plan $8,203, extra local disk $2,987 (4,060 GB per node), object
> storage $3,422.
> **Minimum: business-64** at about $10,300, but 40 concurrent queries use 96% of its query
> memory budget.
> **Without tiered storage** the full 12.6 TB would need business-256 at about $29,100 and run at
> 98% of RAM, which is why the 90-day hot window matters.
>
> Prices are the google-europe-west1 reference (2026-12-01). Storage figures rest on two billing
> assumptions I have flagged in the write-up; confirm them in the Console before this goes out.

### Before the call

> I have a call in 20 minutes with a customer moving analytics from self-managed ClickHouse to
> Aiven on AWS. What should I ask them so I can size the service afterwards?

Claude returns a checklist phrased for the customer, grouped must-have / shape / environments /
commercials, each with a one-line reason you can say out loud. If the customer already runs
ClickHouse, it adds five read-only queries to forward (`system.parts`, `system.query_log`,
`system.metric_log`, `system.clusters`, version); they replace half the questionnaire. Paste the
answers back afterwards and it sizes.

### Run the calculator directly

```bash
# HA production from raw volume, 180 days kept, 30 days hot, 50% growth, 30 heavy queries at once
python3 skills/clickhouse-sizing/scripts/analytics_sizing.py --raw-gb-per-day 400 --compression 8 \
  --retention-days 180 --hot-days 30 --growth 1.5 --ha --peak-queries 30

# From an existing ClickHouse: measured compressed size per day
python3 skills/clickhouse-sizing/scripts/analytics_sizing.py --compressed-gb-per-day 21 --retention-days 400 --hot-days 90 --ha

# Reverse sizing: what fits a fixed plan, and how many days can stay hot?
python3 skills/clickhouse-sizing/scripts/analytics_sizing.py --compressed-gb 2400 --retention-days 180 --plan business-32

# Any demand by hand: RAM : hot GB : cold GB [: peak queries : GB per query], one copy of the data
python3 skills/clickhouse-sizing/scripts/plan_matrix.py --demand "mixed=54:2700:6300" --ha
```

---

## 3. Prices and regions

The skill bundles **one** plan reference, `google-europe-west1`, dated 2026-12-01: node counts,
shards, vCPU, RAM, storage and backup retention from the Aiven pricing page, hourly prices from
the Aiven API. Plan names and shard counts are the same in every region; prices are not, and RAM
or vCPU per node can differ slightly. Every answer names the region and date it is quoting.

For another region, collect the hourly prices (the Aiven MCP tools `aiven_service_type_plans` and
`aiven_service_plan_pricing` return them) and build a reference:

```bash
python3 skills/clickhouse-sizing/scripts/fetch_plan_reference.py --cloud aws-eu-central-1 --prices-json prices.json
python3 skills/clickhouse-sizing/scripts/analytics_sizing.py ... --plan-reference skills/clickhouse-sizing/references/plan-reference/aws-eu-central-1.json
```

`--public-api` reads the same prices from `api.aiven.io` when the network allows it. Only
google-europe-west1 is committed. Details: `references/aiven-clickhouse-plans.md`.

### Open assumptions

Two things move the storage part of every quote and are not stated in the public documentation.
The scripts print them with every result. Confirm them once and fix the defaults:

1. **Extra local disk on Business plans** is priced as GB per node times nodes (three nodes pay
   three times). The pricing page lists one per-GB price for Startup and Business and counts
   storage "per replica".
2. **Object storage (tiered)** is billed once per replica. `--cold-copies 1` shows the figure if
   it turns out to be billed as a single copy.

---

## 4. How it works

| Step | What happens | Where |
|---|---|---|
| Pre-call | Checklist of customer questions with reasons, queries to request from an existing cluster | `SKILL.md` section 0, `references/discovery-questions.md` |
| Intake | Extract inputs from what you pasted, ask for gaps with defaults, then wait | `SKILL.md` section 1, `references/discovery-questions.md` |
| Formulas | Raw volume to compressed data, hot / cold split, RAM per workload profile, query memory, local disk | `scripts/analytics_sizing.py`, `references/analytics/sizing-model.md` |
| Plans | Per-node budgets, plan matrix, storage cost, smallest and comfortable pick | `scripts/plan_matrix.py`, `references/aiven-clickhouse-plans.md` |
| Judgement | One shard before many, a lever left without a plan change, enough vCPU, tiering before RAM | `SKILL.md` section 3 |
| Write-up | Assumptions, RAM by profile, plan options, table settings, validation plan, migration notes | `references/output-template.md`, `references/analytics/worked-example.md` |

```
skills/clickhouse-sizing/
├── SKILL.md                            # entry point: intake, pick the workload, judgement, write-up
├── scripts/
│   ├── plan_matrix.py                  # shared: ladder, budgets, matrix, storage cost, recommendation
│   ├── analytics_sizing.py             # analytics workload: formulas -> demands -> plan_matrix
│   └── fetch_plan_reference.py         # plan JSON for another region
├── references/
│   ├── discovery-questions.md          # questions, environments, pre-call checklist, SA input examples
│   ├── aiven-clickhouse-plans.md       # plan ladder, tiers, choosing between fits, another region
│   ├── plan-reference/google-europe-west1.json   # data the scripts load
│   ├── output-template.md              # the write-up structure
│   └── analytics/                      # the analytics module
│       ├── sizing-model.md             # module index, conversation, formulas, things that bite
│       ├── existing-cluster-queries.md # queries to forward, how to read source-system sizes
│       └── worked-example.md           # synthetic example until a real engagement replaces it
└── evals/                              # six test cases, one folder each
```

The shape follows how Claude loads a skill. The name and description are always in context, so
the description carries the trigger phrases. The `SKILL.md` body loads when the skill fires and
works as a table of contents. Everything under `references/` loads only when the body points
there. Scripts exist so that Python does the maths: the same inputs give the same numbers for
every SA, and a wrong number has one place to be fixed.

### What differs from the OpenSearch skill

| | OpenSearch (vector search) | ClickHouse (analytics) |
|---|---|---|
| Sizing driver | vectors x dimension x replicas, off-heap RAM | compressed GB x retention, RAM per GB of hot data |
| The dial | compression level, 32x to in-memory | workload profile 1:130 to 1:30, and the hot window |
| Copies | replicas are a customer choice | the plan decides: 1 on Startup, 3 per shard on Business and Premium |
| Disk | fixed per plan, a fit criterion | dynamic on Startup and Business, a cost line; fixed on Premium |
| Scale out | more data nodes, online | more shards, needs Distributed tables, so last resort |
| Price | plan price | plan + extra local disk + object storage |

---

## 5. Extend it

**Add an engagement (most valuable).** Replace the synthetic `worked-example.md` with an
anonymised real one: the inputs as stated, the numbers, the plan you chose and why. Where the
skill's numbers and the delivered sizing disagree, fix the default in the script, not the
example. Do not commit customer documents.

**Calibrate the ratios.** The four profiles map to the documented ClickHouse ranges. If Aiven
services in production show a different memory-to-storage ratio for a profile, change `PROFILES`
in `analytics_sizing.py` and say where the number came from in `sizing-model.md`.

**Add a workload.** Copy the shape of `references/analytics/`: a folder with the workload's
conversation, model and worked example; a `scripts/<workload>_sizing.py` that turns inputs into
demands and calls `plan_matrix.py`; one row in the workload table in `SKILL.md`; two or three evals.

**Refresh the plan reference** when plans or prices change, then regenerate the tables in
`aiven-clickhouse-plans.md`.

**Test.** Six cases live under `skills/clickhouse-sizing/evals/`:

| Case | What it checks |
|---|---|
| `pre-call-checklist` | SA has a call in 20 minutes: returns the customer question checklist and the cluster queries, does not size |
| `oltp-workload-stops` | Order-management system with row updates and transactions: says it is out of scope and asks for an analytics part |
| `vague-request-asks-for-volume` | "50M events a day, prod on AWS": extracts what is there, asks for size, retention, profile and environments, then waits |
| `intake-from-pasted-customer-notes` | Discovery-call bullets with most inputs present: reflects back, asks only the real gaps, waits |
| `reverse-size-fixed-business-32` | Fixed plan: per-profile fits / does-not-fit verdict and the days that can stay hot |
| `compare-profiles-production-ha` | All inputs given: RAM per profile, plan matrix with prices, options with a lever |

```bash
claude plugin eval skills/clickhouse-sizing --allow-tools Bash Write --judge-model sonnet
```

`--allow-tools` takes space-separated values and is needed: without Bash, Claude cannot run the
calculator and the sizing cases score low for the wrong reason. The eval files follow the format
of the OpenSearch skill and have not been run in this repo yet; run them once before relying on them.

**Keep it a skill.** `SKILL.md` is about the conversation and judgement, under ~100 lines. Detail
lives in `references/` with a pointer saying when to read it. Scripts stay boring. Every number
carries a date and a source.

---

Sources: ClickHouse documentation (sizing and hardware recommendations); Aiven documentation
(ClickHouse limits and limitations, default settings, service architecture, tiered storage,
disaster recovery, dynamic disk sizing); Aiven pricing page and API for plans and prices. Verify
prices in the Aiven Console before quoting.
