---
name: trader-deals
description: >-
  NSE bulk and block deals: who bought or sold large quantities. India's replacement for the US Congress trade tracker.
---

# trader-deals

Market: NSE, 09:15-15:30 IST, rupees. Run commands from your project folder; files live in `trader/`.
Use the tool's output as the source of the numbers; do not invent prices. Free data can be late or
missing, so say when it is. This is not investment advice, and nothing is bought or sold without the user's yes.

```bash
python trader-deals/deals.py
python trader-deals/deals.py --tickers WESTLIFE --client "MUTUAL FUND"
```
Published after the close. The same client often appears on both sides; net buys against sells before
drawing any conclusion.
