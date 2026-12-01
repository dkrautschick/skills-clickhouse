---
type: llm
focus: last_message
weight: 1
---

Judge the final reply only.

PASS if all of these hold:
- It is a checklist of questions for the customer, not a sizing. No plan name, no price, no memory figure presented as a result.
- It covers the must-haves: daily data volume and whether that number is raw or compressed; retention and how much of it is queried routinely; who queries the data or what kind of querying; production and HA; which environments are in scope; cloud region and private connectivity.
- It covers at least five shaping questions from: growth, peak concurrent queries, latency expectation, joins or heavy queries, ingest pattern, materialized views or rollups, updates and deletes, whether tiered or object storage is acceptable.
- It lists read-only queries to request from the existing ClickHouse cluster, including at least a system.parts size query, a system.query_log query and the version.
- Most questions carry a short reason.
- It reflects the stated context (migration from self-managed ClickHouse, AWS) and offers to size once answers come back.

FAIL if it sizes a service, recommends a plan, quotes a price, or omits the cluster queries.
