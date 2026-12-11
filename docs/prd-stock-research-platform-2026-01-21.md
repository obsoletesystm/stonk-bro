# Product Requirements Document: Stock Research Platform

**Date:** 2026-01-21
**Author:** Will McNaughton
**Version:** 1.0
**Project Type:** web-app
**Project Level:** 2
**Status:** Draft

---

## Document Overview

This Product Requirements Document (PRD) defines the functional and non-functional requirements for Stock Research Platform. It serves as the source of truth for what will be built and provides traceability from requirements through implementation.

**Related Documents:**
- Product Brief: `docs/product-brief-stock-research-platform-2026-01-21.md`

---

## Executive Summary

An automated platform that scrapes social media sentiment and other sources to discover stocks with potential for significant gains, determines the likelihood of those gains occurring, and tracks user-specified stocks using sentiment analysis to predict future behavior and inform investment decisions. Built for a single user (the developer) who is a beginner investor but experienced software developer, this self-hosted platform automates the tedious work of monitoring social media so the user doesn't have to.

---

## Product Goals

### Business Objectives

- Generate at least 10% returns on TFSA portfolio
- Automate sentiment monitoring for peace of mind
- Provide a simplified interface for understanding market sentiment

### Success Metrics

- Accuracy of sentiment signals (percentage of alerts that correlate with actual price movement)
- Target: 60% of alerts lead to profitable opportunities
- Platform becomes part of daily routine

---

## Functional Requirements

Functional Requirements (FRs) define **what** the system does - specific features and behaviors.

Each requirement includes:
- **ID**: Unique identifier (FR-001, FR-002, etc.)
- **Priority**: Must Have / Should Have / Could Have (MoSCoW)
- **Description**: What the system should do
- **Acceptance Criteria**: How to verify it's complete

---

### FR-001: Reddit Scraping

**Priority:** Must Have

**Description:**
System shall scrape posts and comments from multiple stock-related subreddits including WallStreetBets, stocks, investing, and pennystocks.

**Acceptance Criteria:**
- [ ] Scrapes top posts from configured subreddits
- [ ] Captures post title, body, comments, upvotes, and timestamps
- [ ] Handles API rate limits or scraping restrictions gracefully
- [ ] Stores data with source metadata

**Dependencies:** None

---

### FR-002: Twitter/X Scraping

**Priority:** Must Have

**Description:**
System shall scrape Twitter/X content including cashtag mentions (e.g., $AAPL) and posts from configured finance accounts.

**Acceptance Criteria:**
- [ ] Monitors stock cashtags ($TICKER format)
- [ ] Monitors configured finance influencer accounts
- [ ] Captures tweet text, engagement metrics, timestamps
- [ ] Handles API restrictions or scraping blocks gracefully

**Dependencies:** None

---

### FR-003: News RSS Aggregation

**Priority:** Must Have

**Description:**
System shall aggregate financial news from RSS feeds of major financial news sites.

**Acceptance Criteria:**
- [ ] Configurable list of RSS feed URLs
- [ ] Parses article titles, summaries, publication dates
- [ ] Filters for stock-related content
- [ ] Stores with source attribution

**Dependencies:** None

---

### FR-004: Scheduled Data Collection

**Priority:** Must Have

**Description:**
System shall run data collection jobs on an hourly schedule.

**Acceptance Criteria:**
- [ ] Cron job or scheduler triggers collection hourly
- [ ] Collection completes within 30 minutes
- [ ] Failed jobs are logged and retried
- [ ] Job status visible in logs

**Dependencies:** FR-001, FR-002, FR-003

---

### FR-005: Raw Data Storage

**Priority:** Must Have

**Description:**
System shall store all scraped content with timestamps and source metadata in a persistent database.

**Acceptance Criteria:**
- [ ] Data stored in PostgreSQL with TimescaleDB
- [ ] Schema includes: source, timestamp, content, metadata
- [ ] Data retained indefinitely
- [ ] Queryable by date range and source

**Dependencies:** None

---

### FR-006: Smart Stock Identification

**Priority:** Must Have

**Description:**
System shall identify stocks mentioned in content using ticker symbols ($AAPL), company names (Apple), and context clues.

**Acceptance Criteria:**
- [ ] Recognizes cashtag format ($TICKER)
- [ ] Maps company names to tickers (Apple → AAPL)
- [ ] Handles common variations and misspellings
- [ ] Returns standardized ticker symbol

**Dependencies:** FR-005

---

### FR-007: Mention Volume Baseline

**Priority:** Must Have

**Description:**
System shall calculate baseline mention volume for each identified stock to enable spike detection.

**Acceptance Criteria:**
- [ ] Calculates rolling average mentions per stock
- [ ] Baseline updated with each collection cycle
- [ ] Historical baseline accessible for analysis
- [ ] Handles new stocks with no history

**Dependencies:** FR-005, FR-006

---

### FR-008: Volume Spike Detection

**Priority:** Must Have

**Description:**
System shall detect when a stock's mention volume significantly exceeds its baseline.

**Acceptance Criteria:**
- [ ] Configurable spike threshold (e.g., 2x baseline)
- [ ] Generates event when threshold exceeded
- [ ] Records spike magnitude and timestamp
- [ ] Avoids duplicate alerts for sustained spikes

**Dependencies:** FR-007

---

### FR-009: Sentiment Shift Detection

**Priority:** Must Have

**Description:**
System shall detect when sentiment for a stock shifts significantly (e.g., neutral→positive, negative→positive).

**Acceptance Criteria:**
- [ ] Tracks sentiment score over time per stock
- [ ] Detects significant positive shifts
- [ ] Configurable sensitivity threshold
- [ ] Records shift direction and magnitude

**Dependencies:** FR-014

---

### FR-010: Discovery Alert Generation

**Priority:** Must Have

**Description:**
System shall generate discovery alerts when both volume spike AND sentiment shift signals trigger for a stock.

**Acceptance Criteria:**
- [ ] Requires both signals to trigger alert
- [ ] Creates discovery record with stock, signals, timestamp
- [ ] Discovery visible in dashboard
- [ ] Triggers notification pipeline

**Dependencies:** FR-008, FR-009

---

### FR-011: Auto-Add to Watchlist

**Priority:** Should Have

**Description:**
System shall automatically add discovered stocks to the user's watchlist.

**Acceptance Criteria:**
- [ ] Discovered stocks added automatically
- [ ] Prevents duplicates
- [ ] Records date added and discovery source
- [ ] User can disable auto-add if desired

**Dependencies:** FR-010

---

### FR-012: Auto-Remove Inactive Stocks

**Priority:** Should Have

**Description:**
System shall automatically remove stocks from watchlist after a configurable period of inactivity.

**Acceptance Criteria:**
- [ ] Configurable inactivity period (default: 30 days)
- [ ] Inactivity = no significant mentions or sentiment changes
- [ ] Removal logged for reference
- [ ] User can disable auto-remove

**Dependencies:** FR-011

---

### FR-013: Manual Watchlist Management

**Priority:** Must Have

**Description:**
User shall be able to manually add and remove stocks from their watchlist.

**Acceptance Criteria:**
- [ ] Add stock by ticker symbol
- [ ] Remove stock from watchlist
- [ ] View all watchlist stocks
- [ ] Persists across sessions

**Dependencies:** None

---

### FR-014: Sentiment Score Calculation

**Priority:** Must Have

**Description:**
System shall calculate a sentiment score for each stock based on aggregated content analysis.

**Acceptance Criteria:**
- [ ] Score on consistent scale (e.g., 1-10 or -1 to +1)
- [ ] Aggregates sentiment across all sources
- [ ] Weights by source reliability/engagement
- [ ] Updated with each collection cycle

**Dependencies:** FR-005, FR-006

---

### FR-015: Plain-Language Sentiment Summary

**Priority:** Must Have

**Description:**
System shall generate plain-language summaries explaining the sentiment score.

**Acceptance Criteria:**
- [ ] Human-readable explanation (1-3 sentences)
- [ ] Explains key drivers of sentiment
- [ ] Uses accessible language (not technical jargon)
- [ ] Updated when sentiment changes significantly

**Dependencies:** FR-014

---

### FR-016: Key Quote Extraction

**Priority:** Should Have

**Description:**
System shall extract and display key quotes from source content that drive sentiment.

**Acceptance Criteria:**
- [ ] Selects 3-5 representative quotes per stock
- [ ] Quotes reflect overall sentiment
- [ ] Includes source attribution
- [ ] Updates with new collection data

**Dependencies:** FR-014

---

### FR-017: Source Links

**Priority:** Should Have

**Description:**
System shall provide links to source content for sentiment data.

**Acceptance Criteria:**
- [ ] Links to original Reddit posts/comments
- [ ] Links to original tweets
- [ ] Links to news articles
- [ ] Links open in new tab

**Dependencies:** FR-005

---

### FR-018: Source Quality Filtering

**Priority:** Must Have

**Description:**
System shall filter out low-quality sources including bots, new accounts, and spam.

**Acceptance Criteria:**
- [ ] Filters Reddit accounts with low karma
- [ ] Filters Twitter accounts with bot-like patterns
- [ ] Excludes known spam patterns
- [ ] Quality filters are configurable

**Dependencies:** FR-001, FR-002

---

### FR-019: Cross-Source Consistency Check

**Priority:** Must Have

**Description:**
System shall check if sentiment is consistent across Reddit, Twitter, and news sources.

**Acceptance Criteria:**
- [ ] Compares sentiment per source type
- [ ] Flags inconsistencies (e.g., Reddit bullish, news bearish)
- [ ] Consistency factor included in legitimacy score
- [ ] Visible in stock detail view

**Dependencies:** FR-014

---

### FR-020: Historical Accuracy Tracking

**Priority:** Should Have

**Description:**
System shall track historical accuracy of sentiment patterns to improve legitimacy assessment.

**Acceptance Criteria:**
- [ ] Records sentiment signals and subsequent price movements
- [ ] Calculates accuracy rate for similar patterns
- [ ] Factors historical accuracy into legitimacy score
- [ ] Accuracy data visible in dashboard

**Dependencies:** FR-010, FR-014

---

### FR-021: Legitimacy Score Display

**Priority:** Must Have

**Description:**
System shall display a legitimacy score with explanation for each stock's sentiment signal.

**Acceptance Criteria:**
- [ ] Score on consistent scale (e.g., 1-10)
- [ ] Explanation of contributing factors
- [ ] Visible in discovery list and stock detail
- [ ] Color-coded for quick assessment (green/yellow/red)

**Dependencies:** FR-018, FR-019

---

### FR-022: Combined Dashboard View

**Priority:** Must Have

**Description:**
Dashboard shall display both new discoveries and watchlist stocks in a combined view.

**Acceptance Criteria:**
- [ ] Split view: discoveries on one side, watchlist on other
- [ ] Both sections visible without scrolling (above fold)
- [ ] Sortable and filterable
- [ ] Responsive layout

**Dependencies:** FR-010, FR-013

---

### FR-023: Sentiment Trend Chart

**Priority:** Must Have

**Description:**
Dashboard shall display sentiment trend chart over time for each stock.

**Acceptance Criteria:**
- [ ] Line chart showing sentiment score over time
- [ ] Configurable time range (7d, 30d, 90d, 1y)
- [ ] Hoverable data points with values
- [ ] Visible on stock detail page

**Dependencies:** FR-014

---

### FR-024: Mention Volume Heatmap

**Priority:** Should Have

**Description:**
Dashboard shall display mention volume heatmap across sources.

**Acceptance Criteria:**
- [ ] Visual heatmap showing volume by source and time
- [ ] Sources: Reddit, Twitter, News
- [ ] Time granularity: hourly or daily
- [ ] Color intensity indicates volume

**Dependencies:** FR-007

---

### FR-025: Price Overlay

**Priority:** Should Have

**Description:**
Dashboard shall overlay stock price on sentiment charts for correlation analysis.

**Acceptance Criteria:**
- [ ] Stock price data fetched (yfinance)
- [ ] Price line overlaid on sentiment chart
- [ ] Synchronized time axis
- [ ] Toggle to show/hide price

**Dependencies:** FR-023

---

### FR-026: Stock Detail Page

**Priority:** Must Have

**Description:**
User shall be able to drill down to individual stock detail page from dashboard.

**Acceptance Criteria:**
- [ ] Accessible by clicking stock in discovery or watchlist
- [ ] Shows all sentiment data, legitimacy, charts
- [ ] Shows source quotes and links
- [ ] Back navigation to dashboard

**Dependencies:** FR-022

---

### FR-027: Discord Webhook Integration

**Priority:** Must Have

**Description:**
System shall send notifications via Discord webhook.

**Acceptance Criteria:**
- [ ] Configurable webhook URL
- [ ] Successful message delivery
- [ ] Error handling for failed sends
- [ ] Retry logic for transient failures

**Dependencies:** None

---

### FR-028: Configurable Alert Triggers

**Priority:** Must Have

**Description:**
User shall be able to configure what events trigger Discord alerts.

**Acceptance Criteria:**
- [ ] Toggle: new discoveries
- [ ] Toggle: watchlist sentiment changes
- [ ] Configuration persists
- [ ] Changes take effect immediately

**Dependencies:** FR-027

---

### FR-029: Alert Threshold Configuration

**Priority:** Should Have

**Description:**
User shall be able to configure alert thresholds (e.g., minimum sentiment score to alert).

**Acceptance Criteria:**
- [ ] Configurable minimum sentiment score
- [ ] Configurable minimum legitimacy score
- [ ] Configurable volume spike magnitude
- [ ] Settings persisted in config

**Dependencies:** FR-028

---

### FR-030: Minimal Alert Format

**Priority:** Must Have

**Description:**
Discord alerts shall use minimal format: stock ticker, sentiment score, direction indicator.

**Acceptance Criteria:**
- [ ] Format: "AAPL: Sentiment 8.5/10 ↑"
- [ ] Includes link to dashboard
- [ ] Clear and scannable
- [ ] Emoji for visual distinction

**Dependencies:** FR-027

---

## Non-Functional Requirements

Non-Functional Requirements (NFRs) define **how** the system performs - quality attributes and constraints.

---

### NFR-001: Dashboard Load Time

**Priority:** Should Have

**Description:**
Dashboard pages shall load in under 5 seconds.

**Acceptance Criteria:**
- [ ] Main dashboard loads in < 5 seconds
- [ ] Stock detail page loads in < 5 seconds
- [ ] Measured at p95 (95th percentile)

**Rationale:**
Acceptable performance for personal use without over-engineering.

---

### NFR-002: Data Collection Duration

**Priority:** Must Have

**Description:**
Hourly data collection jobs shall complete within 30 minutes.

**Acceptance Criteria:**
- [ ] All scrapers complete within 30 minutes
- [ ] Allows 30-minute buffer before next cycle
- [ ] Timeout handling for hung scrapers

**Rationale:**
Ensures hourly schedule doesn't overlap.

---

### NFR-003: Best-Effort Availability

**Priority:** Must Have

**Description:**
System shall be available on best-effort basis with manual restart capability.

**Acceptance Criteria:**
- [ ] Services auto-restart on failure (Docker restart policy)
- [ ] Manual intervention acceptable for edge cases
- [ ] No formal SLA required

**Rationale:**
Single-user personal project doesn't require enterprise uptime.

---

### NFR-004: Graceful Error Handling

**Priority:** Must Have

**Description:**
Failed scrapes or processing errors shall not crash the system.

**Acceptance Criteria:**
- [ ] Errors logged with context
- [ ] Failed jobs don't block other jobs
- [ ] System continues operating after errors
- [ ] Error state visible in logs

**Rationale:**
Resilience more important than perfection.

---

### NFR-005: Local Network Access

**Priority:** Must Have

**Description:**
System shall be accessible only from local network.

**Acceptance Criteria:**
- [ ] Not exposed to public internet
- [ ] Accessible from devices on home network
- [ ] No port forwarding required

**Rationale:**
Security through isolation; no need for public access.

---

### NFR-006: No Authentication Required

**Priority:** Must Have

**Description:**
System shall not require authentication (trusted network assumption).

**Acceptance Criteria:**
- [ ] No login screen
- [ ] No user accounts
- [ ] Direct access to all features

**Rationale:**
Single user on trusted network; simplicity over complexity.

---

### NFR-007: Indefinite Data Retention

**Priority:** Must Have

**Description:**
All sentiment data shall be retained indefinitely for ML training and historical analysis.

**Acceptance Criteria:**
- [ ] No automatic data deletion
- [ ] Storage capacity planned for multi-year retention
- [ ] Data can be archived/compressed if needed

**Rationale:**
Historical data valuable for ML training and pattern analysis.

---

### NFR-008: TimescaleDB Storage

**Priority:** Must Have

**Description:**
Time-series data shall be stored in PostgreSQL with TimescaleDB extension.

**Acceptance Criteria:**
- [ ] TimescaleDB hypertables for time-series data
- [ ] Appropriate indexing for query performance
- [ ] Compression enabled for older data

**Rationale:**
Optimized for time-series queries and storage efficiency.

---

### NFR-009: Docker Compose Deployment

**Priority:** Must Have

**Description:**
System shall be deployed using Docker Compose on existing bare-metal server.

**Acceptance Criteria:**
- [ ] All services defined in docker-compose.yml
- [ ] Single command to start/stop
- [ ] Works on Ubuntu 24.04

**Rationale:**
Matches existing infrastructure and simplicity goals.

---

### NFR-010: Persistent Volumes

**Priority:** Must Have

**Description:**
Database and ML model data shall be stored in persistent Docker volumes.

**Acceptance Criteria:**
- [ ] Named volumes for PostgreSQL data
- [ ] Named volumes for ML model artifacts
- [ ] Data survives container restarts

**Rationale:**
Data persistence critical; cannot lose collected sentiment data.

---

### NFR-011: Accessible Logs

**Priority:** Should Have

**Description:**
System logs shall be accessible for debugging.

**Acceptance Criteria:**
- [ ] Docker logs accessible via docker-compose logs
- [ ] Logs include timestamps and severity
- [ ] Error logs clearly identifiable

**Rationale:**
Debugging capability essential for self-maintained system.

---

### NFR-012: Modern Browser Support

**Priority:** Should Have

**Description:**
Dashboard shall work in modern browsers (Chrome, Firefox, Safari).

**Acceptance Criteria:**
- [ ] Works in Chrome (latest 2 versions)
- [ ] Works in Firefox (latest 2 versions)
- [ ] Works in Safari (latest 2 versions)
- [ ] No IE support required

**Rationale:**
Personal use; only need to support browsers user actually uses.

---

## Epics

Epics are logical groupings of related functionality that will be broken down into user stories during sprint planning (Phase 4).

Each epic maps to multiple functional requirements and will generate 2-10 stories.

---

### EPIC-001: Data Collection Pipeline

**Description:**
Build the foundation for data acquisition - scrapers for Reddit, Twitter/X, and RSS news feeds, with scheduled collection and persistent storage.

**Functional Requirements:**
- FR-001: Reddit Scraping
- FR-002: Twitter/X Scraping
- FR-003: News RSS Aggregation
- FR-004: Scheduled Data Collection
- FR-005: Raw Data Storage

**Story Count Estimate:** 5-7

**Priority:** Must Have

**Business Value:**
Foundation for everything else. Without data collection, no other features work.

---

### EPIC-002: Stock Discovery Engine

**Description:**
Core intelligence for identifying stocks in content, establishing baselines, and detecting volume/sentiment signals that indicate emerging opportunities.

**Functional Requirements:**
- FR-006: Smart Stock Identification
- FR-007: Mention Volume Baseline
- FR-008: Volume Spike Detection
- FR-009: Sentiment Shift Detection
- FR-010: Discovery Alert Generation

**Story Count Estimate:** 5-8

**Priority:** Must Have

**Business Value:**
The core value proposition - automatically finding trending stocks before they blow up.

---

### EPIC-003: Watchlist Management

**Description:**
User's personal tracking system with smart auto-management and manual control.

**Functional Requirements:**
- FR-011: Auto-Add to Watchlist
- FR-012: Auto-Remove Inactive Stocks
- FR-013: Manual Watchlist Management

**Story Count Estimate:** 3-4

**Priority:** Should Have

**Business Value:**
Personalization layer that lets user focus on stocks they care about.

---

### EPIC-004: Sentiment & Legitimacy Analysis

**Description:**
Intelligence layer that scores sentiment, generates explanations, filters noise, and assesses legitimacy of signals.

**Functional Requirements:**
- FR-014: Sentiment Score Calculation
- FR-015: Plain-Language Sentiment Summary
- FR-016: Key Quote Extraction
- FR-017: Source Links
- FR-018: Source Quality Filtering
- FR-019: Cross-Source Consistency Check
- FR-020: Historical Accuracy Tracking
- FR-021: Legitimacy Score Display

**Story Count Estimate:** 6-8

**Priority:** Must Have

**Business Value:**
Transforms raw data into actionable insights. Distinguishes signal from noise.

---

### EPIC-005: Dashboard & Visualization

**Description:**
User interface for exploring discoveries, monitoring watchlist, and analyzing individual stocks with charts and data.

**Functional Requirements:**
- FR-022: Combined Dashboard View
- FR-023: Sentiment Trend Chart
- FR-024: Mention Volume Heatmap
- FR-025: Price Overlay
- FR-026: Stock Detail Page

**Story Count Estimate:** 5-7

**Priority:** Must Have

**Business Value:**
The primary way user interacts with the platform. Usability is key.

---

### EPIC-006: Discord Notifications

**Description:**
Alert system that notifies user of discoveries and watchlist changes via Discord.

**Functional Requirements:**
- FR-027: Discord Webhook Integration
- FR-028: Configurable Alert Triggers
- FR-029: Alert Threshold Configuration
- FR-030: Minimal Alert Format

**Story Count Estimate:** 3-4

**Priority:** Must Have

**Business Value:**
Enables passive monitoring - user doesn't need to constantly check dashboard.

---

## User Stories (High-Level)

User stories follow the format: "As a [user type], I want [goal] so that [benefit]."

These are preliminary stories. Detailed stories will be created in Phase 4 (Implementation).

---

### EPIC-001: Data Collection Pipeline

- As a user, I want the system to automatically scrape Reddit stock communities hourly so that I don't miss emerging trends.
- As a user, I want Twitter/X finance content collected automatically so that I get signals from multiple platforms.
- As a user, I want all scraped data stored with timestamps and source info so that I can trace where signals came from.

### EPIC-002: Stock Discovery Engine

- As a user, I want stocks automatically identified from social media content so that I don't have to manually search.
- As a user, I want to be alerted when a stock's mention volume spikes so that I catch early momentum.
- As a user, I want to see when sentiment shifts positive so that I can identify potential opportunities.

### EPIC-003: Watchlist Management

- As a user, I want discovered stocks auto-added to my watchlist so that I can track them over time.
- As a user, I want inactive stocks auto-removed so that my watchlist stays relevant.
- As a user, I want to manually add/remove stocks so that I have control over what I track.

### EPIC-004: Sentiment & Legitimacy Analysis

- As a user, I want a sentiment score for each stock so that I can quickly assess market mood.
- As a user, I want plain-language explanations of sentiment so that I understand why the score is what it is.
- As a user, I want bot/spam filtered out so that I only see legitimate signals.
- As a user, I want a legitimacy score so that I can distinguish real opportunities from hype.

### EPIC-005: Dashboard & Visualization

- As a user, I want a combined view of discoveries and watchlist so that I see everything in one place.
- As a user, I want sentiment trend charts so that I can see how sentiment evolves over time.
- As a user, I want stock price overlaid on sentiment so that I can correlate sentiment with price action.

### EPIC-006: Discord Notifications

- As a user, I want Discord alerts for new discoveries so that I'm notified without checking the dashboard.
- As a user, I want to configure alert thresholds so that I only get notified for significant signals.
- As a user, I want minimal alert format so that I can quickly glance and decide if action is needed.

---

## User Personas

### Primary Persona: Will (Developer/Investor)

**Demographics:**
- Senior software developer
- Beginner investor with no current investments
- Tech-savvy, comfortable with self-hosting

**Goals:**
- Find stock opportunities driven by social sentiment
- Make informed investment decisions for TFSA
- Spend minimal time on manual research

**Pain Points:**
- Too many sources to monitor manually
- Moves too fast - opportunities missed
- Hard to distinguish signal from noise

**Behaviors:**
- Checks phone/computer multiple times daily
- Comfortable with technical interfaces
- Values automation over manual work

---

## User Flows

### Flow 1: Discovery → Investment Decision

1. System scrapes social media sources (hourly)
2. System identifies stock with volume spike + positive sentiment shift
3. System generates discovery alert
4. Discord notification sent to user
5. User opens dashboard from notification link
6. User reviews sentiment breakdown, legitimacy score, charts
7. User reviews source quotes and links
8. User decides to add to watchlist or research further
9. User makes investment decision

### Flow 2: Watchlist Monitoring

1. User has stocks in watchlist
2. System monitors sentiment for watchlist stocks
3. System detects significant sentiment change
4. Discord notification sent if threshold exceeded
5. User reviews change on dashboard
6. User decides to hold, buy more, or sell

### Flow 3: Manual Research

1. User opens dashboard
2. User browses recent discoveries
3. User clicks on interesting stock
4. Stock detail page shows full analysis
5. User reviews sentiment trend, volume, legitimacy
6. User reads key quotes, clicks source links
7. User makes decision based on comprehensive view

---

## Dependencies

### Internal Dependencies

- Existing bare-metal server (Intel Xeon E3-1240 v5, 32GB RAM, NVIDIA M2000, 500GB storage)
- Ubuntu 24.04 operating system
- Docker and Docker Compose installed
- Local network access

### External Dependencies

- **Reddit:** API or web scraping access to subreddits
- **Twitter/X:** API or web scraping access to tweets
- **News RSS Feeds:** Public RSS feeds from financial news sites
- **Stock Price Data:** yfinance library (free, unlimited)
- **Discord:** Webhook API for notifications
- **Stock Ticker Database:** Source for company name → ticker mapping

---

## Assumptions

- Sentiment signals are predictive of price movements (core hypothesis to validate)
- Current server hardware is sufficient for ML training (may upgrade if platform proves successful)
- Free data sources will provide enough signal for initial validation
- Will invest in paid services if platform demonstrates positive ROI
- Reddit and Twitter content can be accessed (via API or scraping)
- Single user, local network access is sufficient security

---

## Out of Scope

The following are explicitly **not** included in this version:

- Automated trading (buy/sell execution)
- Mobile app (native iOS/Android)
- Multi-user support
- Broker integration (Questrade, etc.)
- Portfolio management (beyond basic watchlist)
- Crypto/NFT tracking
- Real-time streaming (polling is sufficient)

---

## Open Questions

1. **ML/NLP Approach:** Which sentiment analysis method to use?
   - Pre-trained financial models (FinBERT, etc.)
   - Custom training on collected data
   - Simpler lexicon-based approach
   - *To be resolved during Architecture phase*

2. **Scraping Strategy:** Exact approach for Reddit/Twitter given API restrictions?
   - Official APIs (may be limited/costly)
   - Headless browser automation
   - Third-party services
   - *To be resolved during Architecture phase*

3. **Stock Ticker Database:** Which source for mapping company names to tickers?
   - yfinance lookup
   - SEC/EDGAR data
   - Custom maintained list
   - *To be resolved during Architecture phase*

---

## Approval & Sign-off

### Stakeholders

- **Will McNaughton (Developer/User)** - High influence. Building and using the platform for investment decisions.
- **Wife** - Medium influence. Shares finances; interested in investment outcomes.

### Approval Status

- [x] Product Owner (Will)
- [ ] Architecture Review (pending /architecture)

---

## Revision History

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-01-21 | Will McNaughton | Initial PRD |

---

## Next Steps

### Phase 3: Architecture

Run `/architecture` to create system architecture based on these requirements.

The architecture will address:
- All functional requirements (FRs)
- All non-functional requirements (NFRs)
- Technical stack decisions
- Data models and APIs
- System components

### Phase 4: Sprint Planning

After architecture is complete, run `/sprint-planning` to:
- Break epics into detailed user stories
- Estimate story complexity
- Plan sprint iterations
- Begin implementation

---

**This document was created using BMAD Method v6 - Phase 2 (Planning)**

*To continue: Run `/workflow-status` to see your progress and next recommended workflow.*

---

## Appendix A: Requirements Traceability Matrix

| Epic ID | Epic Name | Functional Requirements | Story Count (Est.) |
|---------|-----------|-------------------------|-------------------|
| EPIC-001 | Data Collection Pipeline | FR-001, FR-002, FR-003, FR-004, FR-005 | 5-7 |
| EPIC-002 | Stock Discovery Engine | FR-006, FR-007, FR-008, FR-009, FR-010 | 5-8 |
| EPIC-003 | Watchlist Management | FR-011, FR-012, FR-013 | 3-4 |
| EPIC-004 | Sentiment & Legitimacy | FR-014, FR-015, FR-016, FR-017, FR-018, FR-019, FR-020, FR-021 | 6-8 |
| EPIC-005 | Dashboard & Visualization | FR-022, FR-023, FR-024, FR-025, FR-026 | 5-7 |
| EPIC-006 | Discord Notifications | FR-027, FR-028, FR-029, FR-030 | 3-4 |

**Total Estimated Stories:** 27-38

---

## Appendix B: Prioritization Summary

### Functional Requirements

| Priority | Count | Percentage |
|----------|-------|------------|
| Must Have | 22 | 73% |
| Should Have | 8 | 27% |
| Could Have | 0 | 0% |

### Non-Functional Requirements

| Priority | Count | Percentage |
|----------|-------|------------|
| Must Have | 10 | 83% |
| Should Have | 2 | 17% |

### Epics

| Priority | Count |
|----------|-------|
| Must Have | 5 |
| Should Have | 1 |
