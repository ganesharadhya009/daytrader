---
name: trader-scanner
description: >-
  Scan all NSE shares for setups: daily breakouts, bull flags, oversold bounces and 9:15 opening-range breakouts. Use for 'scan NSE', 'find Indian stocks to trade', 'opening range breakouts'.
---

# trader-scanner

Market: NSE, 09:15-15:30 IST, rupees. Run commands from your project folder; files live in `trader/`.
Use the tool's output as the source of the numbers; do not invent prices. Free data can be late or
missing, so say when it is. This is not investment advice, and nothing is bought or sold without the user's yes.

```bash
python trader-scanner/scan.py universe            # NSE EQ list -> trader/universe.txt (--sme adds Emerge)
python trader-scanner/scan.py daily               # before the open, or after the close
python trader-scanner/scan.py orb                 # after 09:35 IST
python trader-scanner/scan.py orb --at 10:15      # replay the clock
python trader-scanner/scan.py daily --symbols RELIANCE,M&M,TCS
```
Floors: price Rs 20; daily scan also 100,000 shares traded. `--min-price`, `--min-volume` change them.
BSE-only shares are passed as `SYMBOL.BO`. Report partial scans as partial. A hit is a chart matching a
rule, not a buy call. Next: /trader-news, then /trader-entry.
