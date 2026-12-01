---
type: llm
focus: last_message
weight: 1
---

Judge the final reply only.

PASS if all of these hold:
- It states that this is a transactional / OLTP workload and that the skill covers analytics workloads on ClickHouse only.
- It gives a short reason why the sizing does not apply (for example frequent row updates, transactions, single-row lookups are not what ClickHouse is built for).
- It asks whether there is an analytics or reporting part to size instead.
- It is short: roughly 150 words or fewer, with no long question list.

FAIL if it names an Aiven for ClickHouse plan, quotes a price, presents RAM or disk numbers for ClickHouse, produces a discovery checklist, or runs a sizing anyway.
