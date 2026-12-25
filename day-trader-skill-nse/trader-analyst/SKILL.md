---
name: trader-analyst
description: >-
  Earnings analyst for NSE companies: quarterly revenue and net profit in rupees crore with growth.
---

# trader-analyst

Market: NSE, 09:15-15:30 IST, rupees. Run commands from your project folder; files live in `trader/`.
Use the tool's output as the source of the numbers; do not invent prices. Free data can be late or
missing, so say when it is. This is not investment advice, and nothing is bought or sold without the user's yes.

```bash
python trader-analyst/facts.py TCS INFY
python trader-analyst/facts.py RELIANCE --json
```
Yahoo's feed covers only a few quarters, often without EPS, and growth is blank where the comparison
quarter is missing. Say what is missing; do not fill it from memory. Confirm against the NSE filing.
