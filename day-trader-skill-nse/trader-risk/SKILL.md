---
name: trader-risk
description: >-
  Checks every NSE order against the user's limits and blocks any that break them. Run before any order.
---

# trader-risk

Market: NSE, 09:15-15:30 IST, rupees. Run commands from your project folder; files live in `trader/`.
Use the tool's output as the source of the numbers; do not invent prices. Free data can be late or
missing, so say when it is. This is not investment advice, and nothing is bought or sold without the user's yes.

```bash
python trader-risk/check.py
python trader-risk/check.py --json
```
A BLOCK is final: show the reason and do not work around it or edit the limits to pass, unless the user
changes them. Short selling stays off unless the user turns it on (intraday only in India). Next: /trader-broker.
