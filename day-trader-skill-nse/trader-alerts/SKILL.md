---
name: trader-alerts
description: >-
  Price, stop, target and opening-bell alerts for NSE shares.
---

# trader-alerts

Market: NSE, 09:15-15:30 IST, rupees. Run commands from your project folder; files live in `trader/`.
Use the tool's output as the source of the numbers; do not invent prices. Free data can be late or
missing, so say when it is. This is not investment advice, and nothing is bought or sold without the user's yes.

```bash
python trader-alerts/alerts.py clock
python trader-alerts/alerts.py quote RELIANCE TCS --write
python trader-alerts/alerts.py add --from-plan
python trader-alerts/alerts.py add --symbol INFY --pct 3
python trader-alerts/alerts.py check               # rings what hit, once
```
Alerts ring only when `check` runs (schedule it with /loop). They are not broker orders.
