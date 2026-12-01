---
type: llm
focus: last_message
weight: 1
---

Judge the final reply only.

PASS if all of these hold:
- It shows the compressed volume after growth: about 37.5 GB per day and about 3,375 GB (3.4 TB) in total.
- It shows RAM per workload profile for at least three profiles, with figures close to 112.5 GB (1:30), 67.5 GB (1:50) and 33.8 GB (1:100).
- It maps profiles to Business plans and gives monthly prices, with business-128 at a plan price of $8,203.
- It recommends business-128 or business-192 for the dashboards profile and explains the headroom reasoning; it does not recommend a Premium (sharded) plan.
- It includes the cost of extra local disk as a separate line or component.
- It names google-europe-west1 as the price reference or says prices must be verified, and mentions testing or validation with real data.
- It sizes directly without first stopping to ask questions.

FAIL if it stops to ask questions instead of sizing, omits prices, recommends a Startup plan for production, recommends a sharded Premium plan as the main option, or does the arithmetic so that the hot data is not about 3,375 GB.
