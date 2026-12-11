# Sprint Plan: Stock Research Platform

**Date:** 2026-01-21
**Scrum Master:** Will McNaughton
**Version:** 1.0
**Project Level:** 2
**Sprint Duration:** 1 week

---

## Plan Overview

This sprint plan defines the implementation roadmap for Stock Research Platform. It breaks down epics into user stories, estimates effort, and allocates work across sprints to achieve the 1-2 month delivery target.

**Related Documents:**
- PRD: `docs/prd-stock-research-platform-2026-01-21.md`
- Architecture: `docs/architecture-stock-research-platform-2026-01-21.md`
- Product Brief: `docs/product-brief-stock-research-platform-2026-01-21.md`

---

## Team Capacity

| Role | Allocation | Weekly Hours |
|------|------------|--------------|
| Developer (Will) | Solo | 15-20 hrs/week (side project) |

**Velocity Assumption:** 15-20 story points per sprint (1 week = 15-20 dev hours)

**Point Scale:**
- 1 point = ~1-2 hours
- 2 points = ~2-4 hours
- 3 points = ~4-6 hours
- 5 points = ~6-10 hours
- 8 points = ~10-15 hours (should be broken down if possible)

---

## User Stories by Epic

### EPIC-001: Data Collection Pipeline

**Goal:** Build the foundation for data acquisition from Reddit, Twitter/X, and RSS feeds with scheduled collection and persistent storage.

| ID | Story | Points | Priority | Acceptance Criteria |
|----|-------|--------|----------|---------------------|
| S-001 | Set up PostgreSQL + TimescaleDB with Docker | 3 | Must Have | Container running; schema applied; can connect from app |
| S-002 | Create database schema for raw content | 3 | Must Have | Tables: raw_content, stocks, scraped_sources; indexes created |
| S-003 | Implement Reddit scraper with PRAW | 5 | Must Have | Scrapes WSB, stocks, investing, pennystocks; stores to DB; handles rate limits |
| S-004 | Implement Twitter scraper via Nitter | 5 | Must Have | Scrapes cashtags and finance accounts; stores to DB; handles failures gracefully |
| S-005 | Implement RSS news aggregator | 3 | Must Have | Parses configurable RSS feeds; filters stock content; stores with source |
| S-006 | Create Celery worker with Redis broker | 3 | Must Have | Worker container running; can execute tasks; task retry logic |
| S-007 | Implement hourly collection scheduler | 2 | Must Have | Host cron triggers collection; all scrapers run; logs completion |

**Epic Total:** 24 points (7 stories)

---

### EPIC-002: Stock Discovery Engine

**Goal:** Identify stocks in content, establish baselines, and detect volume/sentiment signals.

| ID | Story | Points | Priority | Acceptance Criteria |
|----|-------|--------|----------|---------------------|
| S-008 | Implement ticker symbol extraction ($TICKER) | 2 | Must Have | Regex extracts cashtags; validates against known tickers; returns standardized symbol |
| S-009 | Implement company name to ticker mapping | 3 | Must Have | Uses yfinance lookup; handles common variations; caches results |
| S-010 | Create stocks table and association | 2 | Must Have | Schema for identified stocks; FK to raw_content; timestamps |
| S-011 | Calculate mention volume baseline | 3 | Must Have | Rolling 7-day average per stock; updates hourly; handles new stocks |
| S-012 | Implement volume spike detection | 3 | Must Have | Configurable threshold (default 2x); creates events; avoids duplicate alerts |
| S-013 | Integrate FinBERT for sentiment scoring | 5 | Must Have | Model loads on GPU; scores content batches; returns -1 to +1 score |
| S-014 | Implement sentiment shift detection | 3 | Must Have | Tracks score over time; detects positive shifts; configurable sensitivity |
| S-015 | Create discovery alert logic | 3 | Must Have | Requires both signals; creates discovery record; triggers notification |

**Epic Total:** 24 points (8 stories)

---

### EPIC-003: Watchlist Management

**Goal:** User's personal tracking system with smart automation and manual control.

| ID | Story | Points | Priority | Acceptance Criteria |
|----|-------|--------|----------|---------------------|
| S-016 | Create watchlist database schema | 2 | Must Have | Watchlist table; stock FK; date added; source (auto/manual) |
| S-017 | Implement manual add/remove API | 2 | Must Have | POST /watchlist, DELETE /watchlist/:id; validation; persists |
| S-018 | Auto-add discovered stocks to watchlist | 2 | Should Have | Discovery triggers add; prevents duplicates; configurable toggle |
| S-019 | Auto-remove inactive stocks | 3 | Should Have | 30-day inactivity check; daily job; logs removals; configurable |

**Epic Total:** 9 points (4 stories)

---

### EPIC-004: Sentiment & Legitimacy Analysis

**Goal:** Score sentiment, generate explanations, filter noise, and assess legitimacy.

| ID | Story | Points | Priority | Acceptance Criteria |
|----|-------|--------|----------|---------------------|
| S-020 | Aggregate sentiment scores per stock | 3 | Must Have | Weights by source/engagement; 1-10 scale; updates hourly |
| S-021 | Generate plain-language sentiment summary | 3 | Must Have | 1-3 sentences; explains key drivers; accessible language |
| S-022 | Implement source quality filtering | 3 | Must Have | Filters low-karma Reddit; filters bot-like Twitter; configurable rules |
| S-023 | Implement cross-source consistency check | 3 | Must Have | Compares per-source sentiment; flags inconsistencies; factor in legitimacy |
| S-024 | Calculate legitimacy score | 3 | Must Have | Combines quality, consistency factors; 1-10 scale; explanation |
| S-025 | Extract key quotes from sources | 2 | Should Have | 3-5 representative quotes; source attribution; updates with data |
| S-026 | Store source links for traceability | 2 | Should Have | Original URLs; opens in new tab; Reddit/Twitter/News links |
| S-027 | Track historical accuracy | 5 | Should Have | Records signals vs price movements; calculates accuracy rate |

**Epic Total:** 24 points (8 stories)

---

### EPIC-005: Dashboard & Visualization

**Goal:** User interface for exploring discoveries, monitoring watchlist, and analyzing stocks.

| ID | Story | Points | Priority | Acceptance Criteria |
|----|-------|--------|----------|---------------------|
| S-028 | Set up React frontend with Vite + Tailwind | 3 | Must Have | Project scaffolded; build works; Docker container serves |
| S-029 | Create combined dashboard layout | 3 | Must Have | Split view: discoveries left, watchlist right; responsive; sortable |
| S-030 | Implement stock card component | 2 | Must Have | Shows ticker, sentiment, legitimacy; color-coded; clickable |
| S-031 | Create sentiment trend chart | 5 | Must Have | Line chart with Lightweight Charts; 7d/30d/90d; hoverable |
| S-032 | Implement stock detail page | 5 | Must Have | Full sentiment data; quotes; links; charts; back navigation |
| S-033 | Add mention volume heatmap | 3 | Should Have | Source x time heatmap; color intensity = volume |
| S-034 | Overlay price on sentiment chart | 3 | Should Have | yfinance price data; synced axis; toggle show/hide |

**Epic Total:** 24 points (7 stories)

---

### EPIC-006: Discord Notifications

**Goal:** Alert system for discoveries and watchlist changes via Discord.

| ID | Story | Points | Priority | Acceptance Criteria |
|----|-------|--------|----------|---------------------|
| S-035 | Implement Discord webhook sender | 2 | Must Have | Configurable URL; sends messages; handles errors; retry logic |
| S-036 | Create minimal alert format | 2 | Must Have | "AAPL: Sentiment 8.5/10 ↑"; dashboard link; emoji |
| S-037 | Send alerts on discoveries | 2 | Must Have | Discovery triggers Discord; includes sentiment/legitimacy |
| S-038 | Implement alert configuration API | 3 | Must Have | Toggle discovery alerts; toggle watchlist alerts; persists |
| S-039 | Add threshold configuration | 2 | Should Have | Min sentiment, min legitimacy, min spike; persists |

**Epic Total:** 11 points (5 stories)

---

## Story Point Summary

| Epic | Stories | Points | Priority |
|------|---------|--------|----------|
| EPIC-001: Data Collection | 7 | 24 | Must Have |
| EPIC-002: Stock Discovery | 8 | 24 | Must Have |
| EPIC-003: Watchlist | 4 | 9 | Should Have |
| EPIC-004: Sentiment & Legitimacy | 8 | 24 | Must Have |
| EPIC-005: Dashboard | 7 | 24 | Must Have |
| EPIC-006: Discord Notifications | 5 | 11 | Must Have |

**Total:** 39 stories, 116 points

**Must Have:** 31 stories, 95 points
**Should Have:** 8 stories, 21 points

---

## Sprint Allocation

Based on 15-20 points/week velocity, targeting ~6-8 sprints (6-8 weeks).

### Sprint 1: Foundation & Data Infrastructure
**Goal:** Database and collection infrastructure running, Reddit scraper collecting data

| ID | Story | Points |
|----|-------|--------|
| S-001 | Set up PostgreSQL + TimescaleDB with Docker | 3 |
| S-002 | Create database schema for raw content | 3 |
| S-006 | Create Celery worker with Redis broker | 3 |
| S-003 | Implement Reddit scraper with PRAW | 5 |
| S-010 | Create stocks table and association | 2 |

**Sprint Total:** 16 points

**Sprint Goal:** "Data infrastructure operational, Reddit data flowing into database"

---

### Sprint 2: Complete Data Collection
**Goal:** All three data sources (Reddit, Twitter, RSS) collecting on schedule

| ID | Story | Points |
|----|-------|--------|
| S-004 | Implement Twitter scraper via Nitter | 5 |
| S-005 | Implement RSS news aggregator | 3 |
| S-007 | Implement hourly collection scheduler | 2 |
| S-008 | Implement ticker symbol extraction | 2 |
| S-009 | Implement company name to ticker mapping | 3 |

**Sprint Total:** 15 points

**Sprint Goal:** "All data sources collecting hourly, stocks identified from content"

---

### Sprint 3: Sentiment Analysis Core
**Goal:** FinBERT running, sentiment scores calculated, baselines established

| ID | Story | Points |
|----|-------|--------|
| S-013 | Integrate FinBERT for sentiment scoring | 5 |
| S-011 | Calculate mention volume baseline | 3 |
| S-020 | Aggregate sentiment scores per stock | 3 |
| S-022 | Implement source quality filtering | 3 |

**Sprint Total:** 14 points

**Sprint Goal:** "ML sentiment analysis operational, quality filtering in place"

---

### Sprint 4: Discovery Engine
**Goal:** Volume spike and sentiment shift detection generating discoveries

| ID | Story | Points |
|----|-------|--------|
| S-012 | Implement volume spike detection | 3 |
| S-014 | Implement sentiment shift detection | 3 |
| S-015 | Create discovery alert logic | 3 |
| S-023 | Implement cross-source consistency check | 3 |
| S-024 | Calculate legitimacy score | 3 |

**Sprint Total:** 15 points

**Sprint Goal:** "Discovery engine live, generating legitimate opportunity signals"

---

### Sprint 5: Frontend Foundation
**Goal:** Dashboard showing discoveries and watchlist

| ID | Story | Points |
|----|-------|--------|
| S-028 | Set up React frontend with Vite + Tailwind | 3 |
| S-029 | Create combined dashboard layout | 3 |
| S-030 | Implement stock card component | 2 |
| S-016 | Create watchlist database schema | 2 |
| S-017 | Implement manual add/remove API | 2 |
| S-021 | Generate plain-language sentiment summary | 3 |

**Sprint Total:** 15 points

**Sprint Goal:** "Dashboard visible with discoveries and manual watchlist"

---

### Sprint 6: Stock Detail & Notifications
**Goal:** Drill-down to stock details, Discord alerts working

| ID | Story | Points |
|----|-------|--------|
| S-031 | Create sentiment trend chart | 5 |
| S-032 | Implement stock detail page | 5 |
| S-035 | Implement Discord webhook sender | 2 |
| S-036 | Create minimal alert format | 2 |
| S-037 | Send alerts on discoveries | 2 |

**Sprint Total:** 16 points

**Sprint Goal:** "Full stock analysis view, Discord notifications live"

---

### Sprint 7: Polish & Should-Haves
**Goal:** Watchlist automation, alert configuration, enhanced visualizations

| ID | Story | Points |
|----|-------|--------|
| S-018 | Auto-add discovered stocks to watchlist | 2 |
| S-019 | Auto-remove inactive stocks | 3 |
| S-038 | Implement alert configuration API | 3 |
| S-039 | Add threshold configuration | 2 |
| S-025 | Extract key quotes from sources | 2 |
| S-026 | Store source links for traceability | 2 |

**Sprint Total:** 14 points

**Sprint Goal:** "Watchlist automation live, alerts configurable"

---

### Sprint 8: Advanced Features & Hardening
**Goal:** Price overlay, heatmap, historical accuracy, final polish

| ID | Story | Points |
|----|-------|--------|
| S-033 | Add mention volume heatmap | 3 |
| S-034 | Overlay price on sentiment chart | 3 |
| S-027 | Track historical accuracy | 5 |

**Sprint Total:** 11 points (buffer for bug fixes and polish)

**Sprint Goal:** "Advanced analytics, accuracy tracking, production ready"

---

## Sprint Summary

| Sprint | Points | Duration | Cumulative |
|--------|--------|----------|------------|
| Sprint 1 | 16 | Week 1 | 16 |
| Sprint 2 | 15 | Week 2 | 31 |
| Sprint 3 | 14 | Week 3 | 45 |
| Sprint 4 | 15 | Week 4 | 60 |
| Sprint 5 | 15 | Week 5 | 75 |
| Sprint 6 | 16 | Week 6 | 91 |
| Sprint 7 | 14 | Week 7 | 105 |
| Sprint 8 | 11 | Week 8 | 116 |

**Total:** 8 weeks (within 1-2 month target)

---

## Dependencies

### Critical Path

```
S-001 (DB) → S-002 (Schema) → S-003/S-004/S-005 (Scrapers) → S-013 (FinBERT)
                                                                    ↓
                                                           S-020 (Aggregate)
                                                                    ↓
S-011 (Baseline) → S-012 (Spike) ──────────────────────────→ S-015 (Discovery)
                                                                    ↓
S-013 → S-014 (Shift) ─────────────────────────────────────→ S-015 (Discovery)
                                                                    ↓
                                                           S-028 (Frontend)
                                                                    ↓
                                                           S-035 (Discord)
```

### Blocking Dependencies

| Story | Blocked By | Reason |
|-------|------------|--------|
| S-003, S-004, S-005 | S-001, S-002 | Need DB to store scraped data |
| S-013 | S-003 | Need content to analyze |
| S-011, S-012 | S-008, S-009 | Need stock identification |
| S-015 | S-012, S-014 | Need both signals to trigger |
| S-028+ | S-001, S-002 | Need API/DB for frontend |
| S-035 | S-015 | Need discoveries to alert on |

---

## Risks and Mitigation

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| Twitter/Nitter blocks scraping | High | High | Fallback to RSS feeds, prioritize Reddit |
| Reddit API rate limits | Medium | Medium | Use PRAW with rate limiting, cache aggressively |
| FinBERT GPU memory issues | Low | Medium | Batch processing, CPU fallback |
| Scope creep | Medium | Medium | Stick to Must Have first, Should Have in later sprints |
| ML accuracy disappointing | Medium | High | Track accuracy from Sprint 8, tune thresholds |

---

## Traceability Matrix

| Story | FRs Covered | NFRs Addressed |
|-------|-------------|----------------|
| S-001, S-002 | FR-005 | NFR-008, NFR-009, NFR-010 |
| S-003 | FR-001 | NFR-002, NFR-004 |
| S-004 | FR-002 | NFR-002, NFR-004 |
| S-005 | FR-003 | NFR-002 |
| S-006, S-007 | FR-004 | NFR-002, NFR-003 |
| S-008, S-009, S-010 | FR-006 | - |
| S-011 | FR-007 | - |
| S-012 | FR-008 | - |
| S-013, S-020 | FR-014 | - |
| S-014 | FR-009 | - |
| S-015 | FR-010 | - |
| S-016, S-017 | FR-013 | - |
| S-018 | FR-011 | - |
| S-019 | FR-012 | - |
| S-021 | FR-015 | - |
| S-022 | FR-018 | - |
| S-023 | FR-019 | - |
| S-024 | FR-021 | - |
| S-025 | FR-016 | - |
| S-026 | FR-017 | - |
| S-027 | FR-020 | - |
| S-028, S-029, S-030 | FR-022 | NFR-001, NFR-012 |
| S-031 | FR-023 | NFR-001 |
| S-032 | FR-026 | NFR-001 |
| S-033 | FR-024 | - |
| S-034 | FR-025 | - |
| S-035, S-036, S-037 | FR-027, FR-030 | - |
| S-038 | FR-028 | - |
| S-039 | FR-029 | - |

---

## Definition of Done

A story is complete when:

- [ ] Code is written and committed
- [ ] Unit tests pass (where applicable)
- [ ] Feature works in Docker Compose environment
- [ ] Acceptance criteria verified
- [ ] No blocking bugs

---

## Notes

- **Solo developer:** No handoffs, ceremonies simplified to weekly self-review
- **Side project:** 15-20 hrs/week, flexibility in sprint timing
- **Early data collection:** Start Sprint 1 immediately to begin accumulating sentiment data for ML training
- **Discord alerts early:** Prioritize Discord in Sprint 6 for real-world validation without constantly checking dashboard

---

**This document was created using BMAD Method v6 - Phase 4 (Implementation Planning)**

*To continue: Run `/dev-story` to create detailed story specifications for Sprint 1.*
