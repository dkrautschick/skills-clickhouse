---
tags: [clickhouse-sizing]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Bash]
---

here are my notes from the discovery call, can you size this for me?

- gaming company, telemetry currently in BigQuery, cost is the driver, moving to Aiven on GCP europe-west1
- gameplay events, ~800M rows/day, they measured ~250 bytes per row uncompressed
- keep 12 months, live-ops dashboards look at the last 14 days, analysts go back further a few times a month
- prod needs HA
- separate dev wanted, single node is fine, should hold the last 2 weeks if possible
- they asked what it costs to run dev 24x7 vs powering it off at night
