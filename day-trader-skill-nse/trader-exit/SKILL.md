---
name: trader-exit
description: >-
  Exit planner: sets stop and target on the NSE tick grid before entry, and a 15:10 flat-by time. Use for 'where is my stop', 'set a target'.
---

# trader-exit

Market: NSE, 09:15-15:30 IST, rupees. Run commands from your project folder; files live in `trader/`.
Use the tool's output as the source of the numbers; do not invent prices. Free data can be late or
missing, so say when it is. This is not investment advice, and nothing is bought or sold without the user's yes.

```bash
python trader-exit/exit.py plan --stop or-mid --target 2R --write
python trader-exit/exit.py plan --symbol TCS --entry 3200 --setup level --stop pct:1
python trader-exit/exit.py show
```
Flat by 15:10, ahead of the broker's intraday (MIS) auto square-off. A stop is a plan, not a guarantee;
a stock at a circuit limit may not trade at all. Next: /trader-timemachine.
