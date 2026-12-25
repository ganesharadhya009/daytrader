---
name: trader-news
description: >-
  News monitor for NSE shares: Google News India headlines, NSE corporate announcements and today's move. Use for 'any news on RELIANCE', 'what is moving my stocks'.
---

# trader-news

Market: NSE, 09:15-15:30 IST, rupees. Run commands from your project folder; files live in `trader/`.
Use the tool's output as the source of the numbers; do not invent prices. Free data can be late or
missing, so say when it is. This is not investment advice, and nothing is bought or sold without the user's yes.

```bash
python trader-news/news.py                        # watchlist + plan + portfolio
python trader-news/news.py --tickers TCS INFY --hours 72
```
Headlines are leads: open the story before relying on it. NSE and Google sometimes refuse automated
requests (timeout or HTTP 429); tell the user which source is missing and retry later. Flag results,
board meetings and corporate actions. Next: /trader-entry.
