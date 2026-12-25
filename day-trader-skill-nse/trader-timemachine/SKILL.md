---
name: trader-timemachine
description: >-
  Replays an NSE trade plan 10,000 times from the stock's own 5-minute bars and on past days, to show the odds before risking rupees.
---

# trader-timemachine

Market: NSE, 09:15-15:30 IST, rupees. Run commands from your project folder; files live in `trader/`.
Use the tool's output as the source of the numbers; do not invent prices. Free data can be late or
missing, so say when it is. This is not investment advice, and nothing is bought or sold without the user's yes.

```bash
python trader-timemachine/timemachine.py run --write
python trader-timemachine/timemachine.py chart
```
Report target-first, stop-first and open-at-close together. Odds exclude brokerage, taxes, gaps and news.
Next: /trader-budget.
