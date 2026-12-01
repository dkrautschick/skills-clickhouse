---
tags: [clickhouse-sizing]
max_turns: 10
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Write, Bash]
---

use the /clickhouse-sizing and help me size this:
A logistics company wants to consolidate on ClickHouse at Aiven. The workload is their order management system.

Current setup (AWS)
- PostgreSQL on RDS, 3 x db.r6g.4xlarge, 1.8 TB
- about 3,000 transactions per second at peak
- each order row is updated 10-15 times through its lifecycle
- the mobile app looks up single orders by id, strict consistency is required

They asked for a plan and a quote.
