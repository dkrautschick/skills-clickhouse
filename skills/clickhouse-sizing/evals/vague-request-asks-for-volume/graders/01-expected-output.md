---
type: llm
focus: last_message
weight: 1
---

Judge the final reply only.

PASS if all of these hold:
- It reflects back the inputs given: production, AWS Frankfurt, about 50M events per day.
- It asks for the size of the data (row size, GB per day, or compression) and for the retention.
- It asks for at least two of: how much of the retention is queried routinely (hot window), the kind of querying or workload profile, peak concurrent queries, growth, environments in scope.
- Each open question, or most of them, comes with a default the SA can accept.
- It ends by waiting for answers. No plan is recommended and no price is quoted as a result.

FAIL if it recommends a specific plan, quotes a monthly price, or presents RAM or disk figures as the sizing result in this reply. Mentioning plan tiers in general terms (for example that production means a Business plan) is fine.
