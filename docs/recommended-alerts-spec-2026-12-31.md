# Recommended alerts and notification center: spec

Status: built.

## Goal

1. Suggest alerts worth setting for the stocks you hold, each with a one-line reason, added with one click.
2. Show triggered alerts inside the app, so they are seen without opening the Alerts page.

A suggestion is a prompt to watch something. It is not buy or sell advice and predicts nothing.

## Where things stand

- Alerts support price above and below, daily percent change, volume above, sentiment above, below and
  change, and news volume spike. Prices are checked every 15 minutes in market hours and news every
  30 minutes.
- An alert fires once, becomes `triggered`, and writes a row to `alert_history`.
- The only notification is a Discord webhook, which is optional. Without one, a triggered alert shows
  only on the Alerts page.
- Held stocks already have years of daily prices in `stock_quotes`.

So the notification center comes first: a suggested alert is of little use if nobody sees it fire.

## Part 1: notification center

A notification is a triggered alert. `alert_history` already records those, so no new table is needed.

- **Data:** add `read_at` (nullable timestamp) to `alert_history`. The migration marks existing rows as
  read, so the badge does not start with a backlog.
- **API:**
  - `GET /api/v1/notifications?limit=20`: newest history rows with symbol, condition, threshold, the
    value at trigger, time and `read_at`, plus `unread_count`.
  - `POST /api/v1/notifications/read` with `up_to`, the newest id shown: mark those and older as read,
    so one that arrived after the page loaded stays unread.
- **UI:**
  - An unread count on the Alerts item in the menu, and a dot on the menu button on phones.
  - A "Recent" list at the top of the Alerts page. Each row reads as a sentence ("ABC went above
    $10.00, now $10.12") and links to the stock. Opening the page marks the rows as read.
  - The count is fetched again every 60 seconds.

Deleting an alert also deletes its history, so its notifications go too. That is accepted.

## Part 2: recommended alerts

### Which stocks

Held stocks only. Watch and trending stocks are left out: the penny watch spec excludes alerts, and
those lists change daily.

### Rules

Every suggestion uses an alert type that already exists, so the checking code does not change.
"Latest close" is the newest row in `stock_quotes`.

| Rule | Alert | Threshold | Offered when | Reason shown |
|---|---|---|---|---|
| Below your cost | price below | 10% under your average cost | latest close is above it | "10% under what you paid" |
| 52-week low | price below | lowest close of the past year | latest close is above it | "Lowest price in a year" |
| 52-week high | price above | highest close of the past year | latest close is below it | "Highest price in a year" |
| Unusual move | daily change % | 2.5 times the typical deviation of the last 60 daily changes (median absolute deviation, scaled), at least 3% | 60 days of prices | "Bigger than this stock's usual day" |
| Unusual volume | volume above | 3 times the median volume of the last 60 days | 60 days of prices, median above 0 | "Three times the usual trading" |
| News spike | news volume spike | 3 times usual | at least 3 days of news history before the alert window, averaging an article a day or more | "Much more news than usual" |
| News turns bad | sentiment below | -0.3 | 5 or more articles in 7 days, and the recent tone is not already below -0.3 | "The news has turned negative" |

Prices are rounded to cents, or three decimals under $1. The numbers are constants in one module and
are a first guess, to be tuned after some weeks of use.

A rule with too little data makes no suggestion. The year rules need 200 trading days, and no price
rule is used when the newest price is more than 7 days old.

### What is hidden

One suggestion at most per stock and alert type. When two rules give the same type (both "price below"
rules), the one nearer the latest close wins.

A suggestion is hidden when:

- an active or disabled alert of that type exists for the stock, or one triggered in the last 14 days;
- it was dismissed in the last 90 days.

### Data and API

- Suggestions are computed on request from `portfolios`, `stock_quotes`, news and sentiment history.
  Nothing is stored, no job is added and no outside service is called.
- New table `dismissed_recommendations` (`symbol`, `condition`, `dismissed_at`), unique on symbol and
  condition.
- `GET /api/v1/alerts/recommendations`: symbol, condition, threshold, reason.
- `POST /api/v1/alerts/recommendations/dismiss`: symbol and condition.
- Accepting uses the existing `POST /api/v1/alerts/`, with the reason as the alert's message.

The route must be declared before `/{alert_id}` in `alerts.py`.

### UI

A "Suggested" card on the Alerts page, under "Recent". Each row has the stock, the alert in words, the
reason, "Add" and "Dismiss". It shows five rows with "Show all", and is hidden when there are none.

## Build order

1. Notification center (migration, two endpoints, badge, list).
2. Recommendations (migration, rules service, two endpoints, card).

Each can ship alone. Back up the database before each migration. Both need new api and frontend images.

## Tests

- One test per rule: it suggests with enough data, and stays quiet with too little or when the
  condition is already true.
- Hiding: existing alert, recently triggered alert, recent dismissal, two rules of the same type.
- Notifications: unread count, and marking read up to the newest id shown.

## Not in scope

- Email, browser push or new Discord messages.
- Repeating alerts. A suggestion comes back 14 days after its alert fires, which covers most of the need.
- Suggestions from the price prediction models. They are shown only when they beat a no-change guess,
  and should not drive alerts.
- Ex-dividend reminders. They are a date, not an alert condition, and would need their own
  notification table. A good next step after this.

## Open questions

1. Is held stocks only enough, or should stocks you choose to follow be included?
2. Are 10% under cost and the 3% daily-change floor about right?
3. Should the notification list be its own page instead of the top of the Alerts page?
