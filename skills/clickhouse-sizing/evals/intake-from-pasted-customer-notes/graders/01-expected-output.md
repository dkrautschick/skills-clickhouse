---
type: llm
focus: last_message
weight: 1
---

Judge the final reply only.

PASS if all of these hold:
- It reflects back the extracted inputs, including the daily volume (800M rows per day at about 250 bytes, or the derived figure of about 200 GB raw per day), 12 months retention, the 14-day dashboard window, HA for production, GCP europe-west1 and the single-node dev.
- It asks about compression (or states that it is unmeasured and proposes sizing for two ratios).
- It asks about at least one of: peak concurrent queries, growth.
- It does not ask again for the daily volume, the retention, the region or whether production needs HA.
- It ends by waiting for answers or for a go-ahead on its defaults.

FAIL if it presents a final plan recommendation with a price in this reply, or if it re-asks information that is already in the notes.
