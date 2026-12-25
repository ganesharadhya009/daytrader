---
name: trader-budget
description: >-
  Sizes an NSE intraday position to the budget and maximum loss in rupees, including brokerage and taxes. Use for 'how many shares should I buy'.
---

# trader-budget

Market: NSE, 09:15-15:30 IST, rupees. Run commands from your project folder; files live in `trader/`.
Use the tool's output as the source of the numbers; do not invent prices. Free data can be late or
missing, so say when it is. This is not investment advice, and nothing is bought or sold without the user's yes.

```bash
python trader-budget/size.py --write               # trader/plan.json + trader/config.json -> orders.json
python trader-budget/size.py --weights RELIANCE=30,TCS=25,HDFCBANK=25,INFY=20
```
Copy `config.example.json` to `trader/config.json` and set your own amounts. The maximum loss per trade
includes Zerodha intraday charges (rates in trader-common/nse.py, read 2026-12-25; verify on zerodha.com/charges).
No intraday leverage is assumed. Next: /trader-risk.
