---
name: trader-entry
description: >-
  Entry timer: says when an NSE opening-range breakout or level break has triggered, on closed 5-minute bars. Use for 'is it time to buy', 'watch this stock'.
---

# trader-entry

Market: NSE, 09:15-15:30 IST, rupees. Run commands from your project folder; files live in `trader/`.
Use the tool's output as the source of the numbers; do not invent prices. Free data can be late or
missing, so say when it is. This is not investment advice, and nothing is bought or sold without the user's yes.

```bash
python trader-entry/entry.py check RELIANCE
python trader-entry/entry.py watch RELIANCE --every 30
python trader-entry/entry.py check RELIANCE --setup level --level 1250
python trader-entry/entry.py watchlist
```
Range 09:15-09:30. Entries between 09:30 and 14:45. Long only. `--write` saves trader/entry.json.
A trigger long past is a different trade; say so. Next: /trader-exit.
