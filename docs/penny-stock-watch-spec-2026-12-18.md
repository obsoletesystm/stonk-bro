# Penny stock watch list: spec

Status: proposal. Nothing is built.

## Goal

A "Watch" list of low-priced stocks where recent news may be moving the price, so the owner can
read the news and decide whether a stock deserves research. It answers: which cheap stocks have
news today that they do not usually have, what kind of news is it, and how risky is the stock?

It is a research queue, not a prediction. Nothing in the app can forecast a large gain, and the
list must never say or imply one. Not in scope: buy or sell advice, price targets, alerts,
automatic trading.

## Why penny stocks need their own list

The trending list (`docs/trending-stocks-spec-2026-12-15.md`) ranks stocks the news matcher already
knows. Penny stocks fall outside that in three ways:

- **They are not matched.** The matcher knows holdings, alerts and about 55 approved company names.
  Few penny stocks are among them, and the general feeds rarely write about them.
- **The app cannot find them.** There is no way to ask for "stocks under $5 with unusual volume".
- **News moves them differently.** A press release about financing or a drill result can move a tiny
  stock 50% in a day. The same sentiment score means little: much of the news is the company's own
  promotion, and a financing is often bad for existing holders even when it reads as positive.

## What the data allows

Measured on 2026-12-18 from the cluster, with yfinance 1.8.0:

- **Yahoo's screener works.** `yf.screen` takes a query on price, average volume and exchange. Under
  $5 with an average daily volume over 200,000 gave 618 US and over-the-counter stocks. Under $5 with
  over 100,000 gave 640 Canadian stocks on TSX, TSX Venture and the Canadian Securities Exchange. It
  returns 25 rows a call and pages with `offset`. Each row has the price, market cap, today's volume,
  3-month average volume, the one-day change, the 52-week range, exchange and company name. It has
  no 5-day change, so that figure needs a price-history call per candidate (see the scan). The
  screener sorts by price, day volume, average volume, percent change and market cap, but not by
  relative volume.
- **Yahoo's per-symbol news feed has items for penny stocks.** The six highest-volume Canadian
  stocks of a scan (several are mid-size companies, not micro caps) had 2 to 18 items each, including company press releases and exchange trading halt and resume notices.
  The app already fetches this feed for held stocks. The items are only loosely about the symbol: the
  first item for one candidate was about a different company. So matching must still use the
  company name, as the trending list does.
- **The screener is an unofficial Yahoo endpoint.** It can change or be blocked without notice. The
  scan must fail quietly and the page must say how old its data is.
- **Reddit is not available.** r/pennystocks is the best source of chatter, and it stays blocked until
  the access request in #163 is filed. Phase 1 does not depend on it.
- **The model is small and shared.** The GPU already scores all incoming news. More candidates mean
  more articles to score, so the number of candidates must be capped.

## How the list is built

A nightly scan, then a news pass, then a rank. All of it runs in the background.

1. **Scan** (CronJob after the Toronto close, Monday to Friday only: `30 16 * * 1-5` in time zone
   America/Toronto, queues one Celery task. On a weekend the screener returns Friday's data again.
   A market holiday does the same and costs one repeat run, which the scorecard ignores because it
   keeps one row per symbol per session date). Run the screener
   for each region and keep stocks that pass:
   - price at most the scan cap (default $5),
   - average daily volume at least 100,000 shares, so the stock can be traded at all,
   - on a listed exchange, not a pink-sheet or grey-market one (exact list is an open question).

   Yahoo cannot sort by relative volume, so page through every survivor (about 25 calls for each
   region, once a night), compute relative volume (today's volume divided by the 3-month average)
   here, and keep the top 60. Then fetch about a week of daily prices for those 60 with the
   existing `DataFetcher` and compute the 5-day change from the first and last close of that one
   fetch (yfinance adjusts a whole history for splits, so two closes from one fetch are comparable;
   a reverse split in the window would otherwise read as a huge gain). Store the rows in Redis with a 5-day
   expiry (a 3-day one would run out at the start of Monday's scan, and a failed Monday run would
   have no previous scan to keep; 5 days covers a weekend, a Monday holiday and one failed night): symbol, name, exchange, currency, price, market cap, average volume, relative volume,
   5-day price change, scan time. A failed history call leaves that stock's 5-day change empty and
   skips its "Already ran" flag; it does not drop the stock.
2. **News pass, in two parts.**

   *Fetch.* For the 60 candidates, fetch Yahoo's per-symbol feed in its own call,
   `parse_multiple_feeds(feeds=<the candidate feeds>)`, not in the call for the held stocks. The
   usual stock-word filter keeps an item only when it has a finance word or names a followed stock
   or an approved alias, so it would drop a candidate's press release such as a year in review.
   Turning it off for the whole call would be worse: Yahoo's per-symbol feeds are loosely about the
   symbol (one first item was about another company, another was a blog about two other stocks),
   and every loose item would cost two model calls and never link to anyone. So for these feeds
   `parse_feed` takes the candidate's name and keeps an item only when its title or first 300
   characters name that company, which is the same test as the link step. Kept items go into
   `raw_content` as all news does. A `news_articles` row, and its id, exists only after the content
   processor has scored the item, so nothing can be linked at fetch time.

   *Link.* A separate task, queued after each content-processing run, tests each candidate's name
   against the news rows of the last 48 hours. A row is linked to a candidate only when its title or
   first 300 characters name the company. The name comes from the screener with the legal suffix
   removed ("Inc", "Corp", "Ltd"). This is the matching rule of `link_text`, with the candidate's
   name standing in for an approved alias. About 60 names against a few hundred rows is cheap.

   The links are stored apart from the stock tags: a Redis set per candidate (`watch:articles:<symbol>`)
   holds the ids of its linked articles, with the same 5-day expiry as the scan, rebuilt by each link
   run. This step writes nothing to `news_articles.symbols` or `content_stock_mentions`, so the
   Trending card and the News page filter are unchanged by it. The Watch page reads its articles by
   those ids. See the risks for one way a candidate can still reach the Trending card.
3. **Score and classify.** Articles that matched a candidate go through the normal sentiment scoring.
   A small keyword pass adds a catalyst tag from the headline: `financing`, `drill or assay results`,
   `contract or partnership`, `acquisition`, `regulatory or approval`, `earnings`, `halt or resume`,
   or `other`. The tags are plain keyword lists, not a model, so they are cheap and predictable.
4. **Rank.** A stock is on the list when it has at least 2 distinct articles in the last 48 hours
   (distinct titles, as in the trending list) and either relative volume of at least 2 or a trending
   ratio of at least 2. The ratio needs a baseline, so it applies only to a candidate that has
   been in the scan for at least 7 days; before that only relative volume qualifies it. Order by
   relative volume times the article count, so a news burst with no
   trading interest ranks low. A volume spike with no news is not on the list at all (phase 1,
   which has no news step, shows it).

   A stock whose price has already risen a lot is not removed. It gets an "Already up 60% in 5 days"
   flag, because chasing a finished move is the usual way to lose money on these.

## Risk flags

Every row shows the flags that apply, in plain words. They matter more than the ranking.

| Flag | When |
|---|---|
| Thin trading | average volume under 250,000 shares, or under $25,000 of stock a day |
| Micro cap | market cap under $50 million |
| Sub-penny | price under $0.10 |
| Already ran | price up more than 50% in 5 days |
| Financing news | a `financing` tag in the window: a placement can dilute holders |
| Halt news | a `halt or resume` tag in the window (a halt and a resume notice both carry it, so it is not called "Trading halt") |
| Over-the-counter | the exchange is OTC |

The page opens with a fixed notice: most spikes in penny stocks fade, the news is often written by
the company, and a score here is not a forecast.

## TFSA note

The owner's account is a TFSA. Whether a stock is a qualified investment depends on its exchange
(listing on a designated exchange, or not). The app shows the exchange on every row and a line saying
to confirm eligibility with CRA before buying. It does not decide eligibility itself, since that is a
rule the app must not guess.

## Screens

- **Watch page (`/watch`):** the full list. One row per stock: symbol, name, exchange, price in its
  currency, relative volume, 5-day change, article count, catalyst tags, risk flags, and the two
  newest article links. A row opens the stock page. The price cap and the minimum volume are fields
  at the top, saved in the browser as the trending window is. They only narrow what the scan kept:
  the scan runs on the server and cannot read browser preferences, so its own cap and minimum
  volume are settings in the config map (`WATCH_MAX_PRICE`, `WATCH_MIN_VOLUME`), which pods read only
  when they start, so after editing it restart the worker deployment. A field set above
  the scan's value shows nothing more. Changing the scan's values means changing the config map.
- **Dashboard:** a small "Watch" card with the top 3 and a link to the page. The Trending card is
  unchanged.
- **Stock page:** for a stock on the list, a banner with its flags and the catalyst tags.

## API

`GET /api/v1/watch?max_price=5&min_volume=100000&limit=25`

```json
[{
  "symbol": "XYZ.V",
  "name": "Company name",
  "exchange": "TSXV",
  "currency": "CAD",
  "price": 0.42,
  "market_cap": 18000000,
  "avg_volume": 480000,
  "rel_volume": 3.4,
  "change_5d": 0.12,
  "articles": 4,
  "catalysts": ["drill or assay results"],
  "flags": ["Micro cap"],
  "scanned_at": "2026-12-18T21:40:00Z",
  "latest": [{"title": "", "url": "", "source": "", "published_at": ""}]
}]
```

The scan rows and the article ids come from Redis, and the articles from `news_articles` by id, on
every request. The response says when the scan ran, and the page shows that time.

## Build in phases

1. **Scan and list.** The nightly scan, Redis storage, the endpoint without news, and the Watch page
   with price, volume and the flags that need no news: thin trading, micro cap, sub-penny,
   over-the-counter and already ran. It is a screener view by itself and shows whether the cap and
   volume filters give a useful list.
2. **News.** The candidate feeds, the name match, the catalyst tags, the ranking, and the flags
   that need news: financing news and trading halt. Run it for
   two weeks and read the list by hand before trusting the thresholds.

   *As built (2026-12-18).* Three differences from the text above. The article links are one Redis key,
   `watch:articles` (symbol to raw_content ids), not a set per candidate, and they point at `raw_content`
   rows: an item with no stock tag never gets a `news_articles` row, so there is no id to link. Items are
   not scored, because the page shows headlines and not sentiment. The trending ratio is left out of the
   ranking: a stock is on the news with at least 2 distinct headlines and a relative volume of at least 2.
   Candidate feeds are fetched by the nightly scan task, and the link step runs after it and after each
   batch of processed content. A dry run on 2026-12-18 found items naming the company for 59 of the 60
   candidates (509 of 719 feed items), which is about 500 new items a night for the content processor.
3. **Scorecard.** Each scan, save the list (symbol, price, rank) in a table, one row per symbol per
   session date. After 1, 5 and 20 trading days, counted from the price history and not from nights,
   record the price change. Each change comes from a single history fetch (the first and last close
   of the same adjusted series, from the list date to the check date). The price saved with the list
   is for display only: a reverse split, which penny stocks do often, would make a stored price and
   a later history different units and read as a gain of several hundred percent. A stock with no price at the check date (delisted, halted, merged away,
   which is common for penny stocks) is recorded as "no quote", counted in its own row and shown
   next to the results. It is never dropped, and an average counts it as a -100% move; dropping
   it would count only survivors and flatter the list. The page shows the share of listed stocks
   that were up, the average move, the worst moves, and the "no quote" count. This is the only way to learn whether the list is any
   good, and it keeps the page honest if it is not. It needs a table and a migration, so back up first.
   *Split by news (2026-12-31).* Each pick also keeps the headline count and tags the list showed when it was
   saved (`articles`, `catalysts`), written by the nightly task after the link step and only the first time for
   a session. The scorecard then shows every horizon three ways: all picks, picks on the news (at least 2
   headlines and twice the usual volume, the list's own rule) and the rest. Picks saved before this have no
   news data and are in neither group. This is what tells whether the news pass is worth anything.
4. **Chatter.** After #163: r/pennystocks mentions as a second signal, with the same name match.

## Risks and open points

- **Promotion looks like news.** A wire release about a "transformational" deal is positive by
  any score. The catalyst tag and the financing flag reduce this but do not remove it. The app
  cannot tell a company's own release from independent news: `news_articles.source` holds only `rss`
  or `newsapi`, and Yahoo's feed items link to Yahoo, not to the wire that published them. The
  fixed notice on the page says so.
- **Name matches.** Penny stock names are often common words ("Global", "Alpha"). The full-name match
  and the 300-character rule help, and a candidate whose name is one common word should be skipped.
- **Load on the model.** 60 candidates can add a few hundred articles a day. Each news row costs two model calls: one to score it
  and one to propose the company names in it. The cap limits this. If scoring falls behind, the
  Dashboard processing row shows it.
- **Alias proposals grow.** Penny stock news names many small companies, and the second call turns
  each name into a pending alias proposal, on top of the roughly 900 already waiting. When Yahoo's
  search confirms a name, it is approved automatically. A candidate can therefore become an approved
  alias, get tagged like any followed stock, and appear in the Trending card through the normal
  path. That is acceptable: it needs no code here and Trending's one-week history rule still
  applies. If the proposals become noise, skip the name call for rows linked only to a candidate.
- **Screener changes.** If Yahoo changes the endpoint the scan fails and the list shows its age. There
  is no second source in this spec.
- **Request burst.** A night is about 170 calls to unofficial Yahoo endpoints: about 50 screener
  pages, 60 price histories and 60 feeds. The app today calls Yahoo for a few held stocks. The scan
  pauses between calls (about half a second). On a throttle response (HTTP 429) it stops, keeps the
  previous scan and logs it. A partial history result is allowed: the 5-day change stays empty for
  those stocks. A half-finished screener scan is never stored, because the top 60 would be wrong.
- **Currency.** Canadian prices are in CAD and US prices in USD. Rows are never summed.
- **The scorecard may show nothing.** That is a useful answer.

## Tests

- Scan: the filters keep the right stocks from a fixture, the top 60 are kept by relative volume,
  a failed or throttled screener leaves the old scan in place, and a failed history call keeps the stock with an
  empty 5-day change.
- Name match: legal suffixes are stripped, a one-word common name is skipped, and an article about
  another company is not linked to a candidate.
- Ranking: news with no volume ranks below news with volume, "Already ran" does not remove a row,
  and a candidate under 7 days old qualifies on relative volume only.
- Links: a candidate's articles are found through its Redis set and no stock tag is written.
- Fetch: an item that names the candidate is kept without a finance word, and a loose item about
  another company is dropped.
- Settings: the scan reads its cap and minimum volume from the config, and a page field above them
  returns no extra rows.
- Flags: each flag appears at its threshold and not below it.
- Catalyst tags: a headline gets every tag whose keyword it contains ("closes acquisition financing"
  gets `acquisition` and `financing`), and one with none gets `other`.
- Scorecard: a 10-for-1 reverse split between the list date and the check date gives a change of
  about 0%, not +900%.
- Scorecard: a stock with no later price is counted as "no quote" and as -100% in the average; the
  weekend and holiday repeats of a list make one row per session date.
- Endpoint: the shape above, the filters, and the scan age.

## Effort

Phase 1 is one session, phase 2 about two, phase 3 about one plus a migration, phase 4 is waiting
on Reddit.

## Questions for the owner

1. Which exchanges should the scan include: only Toronto, TSX Venture and the Canadian Securities
   Exchange, or US-listed stocks too? Over-the-counter stocks add the most risk and the least news.
2. Is $5 the right cap, and 100,000 shares a day the right minimum volume?
3. Should candidates also appear in the Trending card? This spec's link step keeps them on the Watch
   page only. A candidate can still reach Trending when its name is auto-approved as an alias (see
   the risks). Forcing them into Trending would mean writing tags in the link step.
4. Do you want phase 3 (the scorecard) before phase 2, so the list is measured from the first day?
