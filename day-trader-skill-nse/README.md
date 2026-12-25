# Day Trader skills, India (NSE)

Eleven Claude skills for intraday trading in NSE shares, converted from the MIT-licensed US
[day-trader-skill](https://github.com/Jakeschincariol/day-trader-skill) by Jake Schincariol (see LICENSE).

## Install
Copy every `trader-*` folder, **including `trader-common`**, into `~/.claude/skills/`.
Python 3.8+, nothing to pip install.

## Order of use
scanner -> news -> entry -> exit -> timemachine -> budget -> risk -> broker; then alerts.
analyst and deals are research on the side.

## What changed from the US version
| | US | India |
|---|---|---|
| Session | 9:30-16:00 ET | 09:15-15:30 IST, NSE holidays |
| Universe | Nasdaq Trader lists | NSE EQ series, optional Emerge SME; BSE-only as SYMBOL.BO |
| Money and ticks | dollars, 1 cent | rupees, NSE tick bands, brokerage and taxes in sizing |
| Entries / flat-by | 9:45-15:30 / 15:55 | 09:30-14:45 / 15:10 |
| News filings | SEC 8-K | NSE corporate announcements + Google News India |
| Earnings | SEC XBRL | Yahoo INR quarterly figures |
| Pelosi tracker | Congress disclosures | trader-deals: NSE bulk and block deals |
| Broker | Alpaca, paper account | paper records by default; Zerodha Kite MCP for live |

## Limits
- Holidays cover 2026 only. Add 2027 to `trader-common/nse.py` when NSE publishes it.
- Yahoo, NSE and Google endpoints are free and unofficial: they can lag, refuse or change.
- Live order placement through Kite MCP has not been tested. Stop and target orders do not cancel each other.
- The Diwali muhurat session is not handled.
- Most intraday traders lose money. Nothing here is investment advice.

- The US version's 315 tests were pinned to US data and were removed; `tests/test_india.py` covers far less.
- Yahoo often drops one of the last NSE candles; the Time Machine fills up to 3 per day as flat candles.

## Tests
`python -m unittest discover -s tests`
