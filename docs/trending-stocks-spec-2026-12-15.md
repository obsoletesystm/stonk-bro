# Trending stocks with digests: spec

Status: proposal. Nothing is built.

## Goal

A "Trending" list that shows which stocks the news is talking about more than usual, whether the
mood is turning up or down, and a short written digest of why. The reader should be able to scan
five rows and know what changed, then follow links to the articles.

Not in scope: price moves, buy or sell advice, predictions, alerts or notifications.

## What the data allows today

These facts shape the design. They were measured on the live database on 2026-12-15.

- **Only followed stocks get tagged.** A news item is linked to a stock when its title or opening
  names a held or alerted symbol, or an approved company alias. 16 symbols carry tags in the last
  30 days, about 200 tagged articles in total. The list can only rank stocks the matcher knows.
- **The matcher grows by itself.** Ollama proposes company names and Yahoo's search auto-approves the
  confident ones. About 55 aliases are approved and about 900 wait for review. Widening the
  universe is mostly a question of approving more aliases, not of new code.
- **Volume is thin.** In a typical week one stock has dozens of articles and most have one or two.
  Any threshold must work with single-digit counts.
- **Coverage changes look like trends.** One stock went from 0 articles to 26 within two days
  because it was newly matched, not because news changed. A trending score must ignore stocks whose
  matching is new.
- **Sentiment is per article, not per stock.** An article about two companies carries one score.
  The title-or-opening tagging rule limits this but does not remove it.
- **The model is small and shared.** `llama3.2:3b` on a 4 GB card writes about 10 tokens a second:
  a 150-word digest takes 20 to 30 seconds. It also scores incoming news, and Ollama serves one
  request at a time.

## Definition of "trending"

For each stock with tagged articles, over a recent window (default 48 hours) compared with a
baseline (the 14 days before it):

- `recent` = distinct articles in the window. Count distinct titles, not rows: the same wire story
  often arrives from several feeds.
- `baseline_per_window` = distinct articles in the baseline, scaled to one window's length.
- `ratio` = `recent / max(baseline_per_window, 1)`.
- `avg_sentiment` = mean score of scored articles in the window, and `sentiment_change` = that minus
  the baseline mean (null when the baseline has fewer than 3 scored articles).

A stock is trending when `recent >= 3` and `ratio >= 2`, and it has a tagged article at least 7
days old. (The first version used the date a holding, alert or alias was added. Those dates were
all recent after an import and a retag, so it excluded every stock. The age of the stock's own news
is the more reliable history.) Rank by `recent * min(ratio, 5)`,
break ties by absolute `sentiment_change`. Show at most 10.

Label from the sentiment: "Turning positive" (change >= +0.3), "Turning negative" (<= -0.3),
otherwise "Mixed" or "Steady". The label is a hint, not a signal to trade on.

The numbers (3, 2, 7 days, 0.3) are starting points. Phase 1 exists to tune them against real data.

## Digest

A digest is 2 to 3 short sentences saying why the stock is in the news, written by the same local
model from the window's articles.

- **Input:** up to 12 distinct articles from the window, newest first: date, sentiment score,
  title and the first 300 characters of the summary. This reuses the prompt builder of the
  question box (`stock_chat.build_prompt`) with a different instruction: "In at most three short
  sentences, say what the news is about. Name each event once. Do not give advice or predict prices."
- **Limits:** `num_predict` of 180 tokens, `keep_alive: -1`, the default context size. Another model
  or context size makes Ollama reload the model and brings back the memory leak.
- **When:** never on a page request. A Celery task on the `slow` queue builds digests after each
  processing run, for the top 10 only, and only when the set of article ids changed since the last
  digest.
- **Storage:** a Redis key per symbol holding the digest, the article ids it used and the time. The
  digest is cheap to rebuild, so it needs no table in version 1.
- **Honesty:** every digest is labelled as written by a small local model, with the article links
  directly under it. If no digest exists yet, the row shows the counts and links without one.

## API

`GET /api/v1/news/trending?window_hours=48&limit=10`

```json
[{
  "symbol": "XYZ",
  "name": "Company name or null",
  "recent": 6,
  "baseline_per_window": 1.4,
  "ratio": 4.3,
  "avg_sentiment": 0.42,
  "sentiment_change": 0.55,
  "label": "Turning positive",
  "digest": "text or null",
  "digest_at": "2026-12-15T14:05:00Z",
  "articles": [{"title": "", "url": "", "source": "", "published_at": ""}]
}]
```

The ranking is plain SQL over `news_articles` and runs on every request. Only the digest comes from
the cache.

## Screens

- **Dashboard:** a "Trending" card with the top 5: symbol, article count, sentiment label, and the
  digest's first sentence. A row links to the stock page.
- **News page:** the full list with the whole digest and the article links, and the "Updated" time
  used on the price pages.
- **Stock page:** when the stock is trending, a banner with its digest.

## Build in phases

1. **Ranking only.** Query, endpoint, Dashboard card with counts and links. No model. Use it for a
   week and tune the thresholds against what you think is actually trending.
2. **Digests.** The Celery task, the cache, the digest text in the API and the screens.
3. **Wider universe.** Review and approve more aliases, and add market-wide feeds if the list stays
   empty. Optional: a Discord message when a stock starts trending, which stays off until the
   Discord webhook is set.

## Risks and open points

- **Empty or stale list.** With few followed stocks and quiet weeks the list may often be empty.
  That is correct behavior, but it may disappoint. Phase 3 is the fix.
- **Duplicate stories.** Counting distinct titles helps, but a rewritten wire story still counts
  twice. Check against real data in phase 1.
- **Quality of digests.** A 3B model can mis-summarize or blur two companies. Keeping the input to
  the window's articles, showing the links and labelling the text limits the harm. A digest that
  contradicts its articles is a known failure, not a bug to chase.
- **Queue contention.** Digests share the GPU with news scoring. Ten digests at 30 seconds each is
  5 minutes a run in the worst case, and only changed stocks are rebuilt.
- **Time zones.** Windows use UTC like the rest of the news tables.

## Tests

- Ranking: a fixture of articles gives the expected order, excludes stocks below the minimum, and
  ignores a stock whose first tagged article is under 7 days old.
- Duplicate titles count once.
- Digest task: skipped when the article ids are unchanged, rebuilt when they change, and a model
  failure leaves the old digest in place.
- Endpoint: returns the shape above, with `digest: null` when none is cached.

## Effort

Phase 1 is about one session of work, phase 2 about two. Phase 3 is mostly reviewing aliases.

## Questions for the owner

1. Is "trending among stocks the app already follows" enough, or should it surface other companies
   (which means approving many more aliases)?
2. Is 48 hours the right window for how often you look at the site?
3. Should phase 1 ship before any digest work, so the thresholds can be tuned first?
