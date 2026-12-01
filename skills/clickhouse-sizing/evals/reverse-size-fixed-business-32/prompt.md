---
tags: [clickhouse-sizing]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Bash]
---

we agreed with the customer that prod runs on business-32 to stay in budget, Google Cloud europe-west1. they have 2.4 TB compressed in their current clickhouse (from system.parts, one replica), 180 days retention, internal dashboards. does it fit? what do they have to move to object storage?
