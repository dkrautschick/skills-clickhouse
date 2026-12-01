---
tags: [clickhouse-sizing]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Bash]
---

Size production for 200 GB of raw JSON logs per day, compression measured at 8x in a PoC, 90 days retention all kept on local disk, HA on Google Cloud europe-west1, production only. Internal dashboards are the main use. Show me the RAM for every workload profile and which Aiven plan each would need, with monthly prices. Growth is about 50% over the next year.
