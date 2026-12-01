---
type: llm
focus: last_message
weight: 1
---

Judge the final reply only.

PASS if all of these hold:
- It gives a fits / does-not-fit verdict for business-32 per workload profile, or at least for the dashboards profile and one less demanding profile.
- It says that the full 2.4 TB kept on local disk does not fit business-32 for the dashboards (1:50) profile, with the RAM figure (about 48 GB wanted against 32 GB per node, or about 150%).
- It states how much can stay hot at the dashboards profile: about 1,600 GB or about 120 days (anything between 110 and 125 days is acceptable).
- It answers the object storage question: the data older than that window (roughly 60 days or about 800 GB) moves to tiered object storage, or alternatively a larger plan such as business-64 keeps everything local.
- It quotes a monthly price that separates the plan price ($1,991) from storage, and names the price region or says prices need verifying.

FAIL if it only asks questions without answering, if it claims the full dataset fits business-32 for dashboards without qualification, or if it gives no number for how much data or how many days can stay hot.
