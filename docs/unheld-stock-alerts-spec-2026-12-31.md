# News alerts for stocks you do not hold: spec

Status: built.

## Goal

Be told, without setting anything up, when a stock you do not own is suddenly in the news. Each notice
says why in one line and links to the stock. It is a prompt to read, not a suggestion to buy.

## What already works

An alert can be created for any symbol today, held or not, from the stock page or the Alerts page,
including sentiment and news spike alerts. News is collected for alerted stocks. What is missing is
hearing about a stock you have not thought to follow.

## What to build on

The trending list (`services/trending.py`) already finds stocks with at least 3 articles in 48 hours
and at least twice their usual rate, and labels whether the tone is turning. A notice is a new entry
on that list.

Limit: only stocks the news matcher knows can trend (held and alerted symbols and approved company
aliases). Approving more aliases widens it. Nothing here searches the whole market.

## Rules

A notice is raised when a stock is on the trending list and:

- you do not hold it;
- it has no active news spike alert (that alert already reports it);
- it has not raised a notice in the last 7 days;
- you have not muted it.

At most 3 notices a day, strongest first. They are checked by the existing news alert task every
30 minutes, so no job is added.

## Notice

"XYZ is in the news: 6 articles in 2 days, usually 1. Turning negative."

The stored digest is shown under it when there is one and the notice is less than 2 days old.

## Data and API

- New table `news_notices` (`id`, `symbol`, `message`, `created_at`, `read_at`). Notifications today
  are alert history rows, which need an alert, so these cannot go there.
- `GET /api/v1/notifications` returns both kinds, newest first, each with a `kind`.
  `POST /api/v1/notifications/read` takes the newest id of each kind shown.
- `POST /api/v1/notifications/mute` with a symbol. It reuses `dismissed_recommendations` with the condition `NEWS_NOTICE`, and lasts 90 days.
  `DELETE /api/v1/notifications/mute/{symbol}` undoes it.

## UI

Notices appear in the "Recent" list on the Alerts page and count in the menu badge. A notice has
"Mute" next to it. Its link opens the stock page, where "Create Alert" already exists.

## Tests

- A trending stock you do not hold raises one notice, and no second one within 7 days.
- Held, muted and already-alerted stocks raise none.
- The daily limit holds.
- Unread count and mark read cover both kinds.

## Not in scope

- **Penny stock watch candidates.** The watch spec excludes alerts, and the watch scorecard has so far
  not shown that those picks go up. This can be added later as a separate, off-by-default source.
- Price or volume triggers for stocks you do not follow, which would need a market-wide scan.
- A followed-stocks list with suggested alerts. A possible next step.

## Open questions

1. Every new trending stock, or only those whose tone is turning positive or negative?
2. Are 3 a day and once a week per stock right?
3. Should watch candidates be included after all?
