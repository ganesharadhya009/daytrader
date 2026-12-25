---
name: trader-broker
description: >-
  Turns a risk-approved order into a plain ticket and, only after the user's yes, records it (paper) or places it through Zerodha's Kite MCP server.
---

# trader-broker

Market: NSE, 09:15-15:30 IST, rupees. Run commands from your project folder; files live in `trader/`.
Use the tool's output as the source of the numbers; do not invent prices. Free data can be late or
missing, so say when it is. This is not investment advice, and nothing is bought or sold without the user's yes.

```bash
python trader-broker/ticket.py show
python trader-broker/ticket.py approve --index 1 --reply "yes"
python trader-broker/ticket.py result --index 1 --status placed --filled-qty 8 --filled-price 1250
python trader-broker/ticket.py fill --symbol RELIANCE --side sell --qty 8 --price 1262
python trader-broker/ticket.py flatten --symbol RELIANCE --qty 8
```
## Paper (default)
`"paper": true`. Zerodha has no paper account: send nothing to any broker; only record the fill.

## Live
Needs `"paper": false`, set by the user. Connect Zerodha's Kite MCP (`claude_desktop_config.example.json`;
in Claude Code: `claude mcp add --transport http kite https://mcp.kite.trade/mcp`) and keep its tools on
"needs approval". The tool is `orders` with `mode: "place"`. Check `tools/list` first: the hosted server may
not offer order placement, and then the user places the order in Kite from the ticket. Check the tool's
schema for anything it now requires (for example market protection), and tell the user before adding it.
SEBI's rules for API and algorithmic orders may also apply to the account.

## Order of steps
1. Show the ticket. Ask for yes to that exact order.
2. Send the entry. Confirm it filled.
3. Only then send the stop-loss (SL-M) and target (LIMIT).
4. **They do not cancel each other.** When one fills, cancel the other immediately, or it can open a short.
5. Flat by 15:10: cancel both, then flatten.

Never place an order without a yes, never retry a failed order without asking, never ask for passwords,
API secrets or TOTP in chat.
