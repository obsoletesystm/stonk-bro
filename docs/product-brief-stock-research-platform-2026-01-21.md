# Product Brief: Stock Research Platform

**Date:** 2026-01-21
**Author:** Will McNaughton
**Version:** 1.0
**Project Type:** web-app
**Project Level:** 2

---

## Executive Summary

An automated platform that scrapes social media sentiment and other sources to discover stocks with potential for significant gains, determines the likelihood of those gains occurring, and tracks user-specified stocks using sentiment analysis to predict future behavior and inform investment decisions. Built for a single user (the developer) who is a beginner investor but experienced software developer, this self-hosted platform automates the tedious work of monitoring social media so the user doesn't have to.

---

## Problem Statement

### The Problem

Retail investors miss out on trending stocks because sentiment-driven price movements happen faster than manual analysis allows. The GameStop (GME) short squeeze of 2021 exemplifies this - Reddit's WallStreetBets community drove massive price action, and by the time mainstream investors noticed, the opportunity had either passed or the risk profile had changed dramatically.

### Why Now?

Social media sentiment now has an outsized impact on stock prices, but the sheer volume of data across multiple platforms (Reddit, Twitter/X, Discord, StockTwits, news sites, etc.) makes manual tracking impossible. The signal is there - it's just buried in noise across too many sources for any human to monitor effectively.

### Impact if Unsolved

Continued missed opportunities to invest in stocks poised for significant gains. Without automated monitoring, potential high-return investments will be discovered too late or not at all.

---

## Target Audience

### Primary Users

Single user (Will McNaughton) - beginner investor with no current investments, but senior software developer with extensive full-stack and DevOps/Kubernetes experience. Tech-savvy and capable of self-hosting complex infrastructure on dedicated bare-metal server.

### Secondary Users

None - this is a personal platform only. No multi-user support planned for v1.

### User Needs

1. **Automated alerts** when a stock gains unusual social momentum
2. **Plain-language explanations** of sentiment (not raw data dumps)
3. **Legitimacy assessment** to distinguish real opportunities from unfounded hype

---

## Solution Overview

### Proposed Solution

A self-hosted web platform that continuously monitors social media and news sources, analyzes sentiment using ML/NLP techniques (specific approach TBD during technical design), and surfaces actionable stock opportunities via a dashboard with Discord alert notifications.

### Key Features

- Social media sentiment aggregation (Reddit, Twitter/X, news sites)
- Stock discovery engine (find stocks gaining unusual traction)
- Watchlist management for tracking specific stocks
- Sentiment scoring with plain-language explanations
- Hype legitimacy assessment (is this real or just noise?)
- Dashboard UI for visualization and exploration
- Discord notifications for time-sensitive alerts
- Self-hosted Docker Compose deployment

### Value Proposition

Automation - the platform monitors social media 24/7 so you don't have to. Surface only the opportunities worth your attention, explained in terms you can act on.

---

## Business Objectives

### Goals

- Generate at least 10% returns on TFSA portfolio
- Automate sentiment monitoring for peace of mind
- Provide a simplified interface for understanding market sentiment

### Success Metrics

- Accuracy of sentiment signals (percentage of alerts that correlate with actual price movement)
- Target: 60% of alerts lead to profitable opportunities

### Business Value

- Financial returns through better-informed investment decisions
- Peace of mind from automated 24/7 monitoring
- Simplified, digestible sentiment insights (no manual social media trawling required)

---

## Scope

### In Scope

- Reddit sentiment scraping (may require web scraping due to API restrictions)
- Twitter/X sentiment scraping (may require web scraping due to API restrictions)
- News site aggregation
- Stock discovery engine (find trending stocks)
- Watchlist management
- Sentiment analysis with ML/NLP
- Legitimacy/hype assessment
- Dashboard UI
- Discord notifications
- Self-hosted Docker Compose deployment on existing hardware

### Out of Scope

- Automated trading (buy/sell execution)
- Mobile app
- Multi-user support
- Broker integration
- Portfolio management (beyond basic watchlist)

### Future Considerations

- Broker integration (Questrade API for Canadian TFSA)
- Portfolio tracking and performance analytics
- Mobile-responsive PWA
- Additional data sources (Discord servers, Telegram, etc.)
- Automated trading

---

## Key Stakeholders

- **Will McNaughton (Developer/User)** - High influence. Building and using the platform for investment decisions. Primary decision-maker on all technical and product choices.

- **Wife** - Medium influence. Shares finances and has interest in investment outcomes and risk management. Key stakeholder for decisions involving real money.

---

## Constraints and Assumptions

### Constraints

- **Zero cost to start** - Free-tier APIs and self-hosted infrastructure only
- **Hardware:** Intel Xeon E3-1240 v5 (4C/8T), 32GB RAM, NVIDIA M2000 GPU, 500GB storage, Ubuntu 24.04
- **API restrictions:** Reddit and Twitter/X APIs have become restrictive; may require web scraping as fallback
- **Time:** Building this as a side project alongside regular work

### Assumptions

- Sentiment signals are predictive of price movements (core hypothesis to validate)
- Current server hardware is sufficient for ML training (may upgrade if platform proves successful)
- Free data sources will provide enough signal for initial validation
- Will invest in paid services if platform demonstrates positive ROI

---

## Success Criteria

- Platform is usable and becomes part of daily routine
- At least 60% of alerts lead to profitable opportunities
- Feel confident making investment decisions based on platform insights
- Core hypothesis validated: sentiment does predict price movement

---

## Timeline and Milestones

### Target Launch

1-2 months for working v1

### Key Milestones

1. **Data collection pipeline** - Get sentiment scraping working and start storing data ASAP (validates feasibility)
2. **Correlation tracking** - Track stock price movements against collected sentiment (validates hypothesis)
3. **Analysis layer** - Build ML/NLP sentiment scoring and legitimacy assessment
4. **Dashboard** - Visualize sentiment data and stock discovery
5. **Alerts** - Discord notifications when signals trigger

---

## Risks and Mitigation

- **Risk:** Twitter/X and Reddit block scraping attempts
  - **Likelihood:** High
  - **Mitigation:** Use multiple fallback sources, rotate IPs/user agents, respect rate limits, consider alternative data sources (StockTwits, news RSS, financial forums)

- **Risk:** Sentiment doesn't actually predict price movements
  - **Likelihood:** Medium
  - **Mitigation:** Validate with historical data before investing real money; track correlation metrics rigorously; be prepared to pivot if hypothesis disproven

- **Risk:** Free APIs don't provide enough data quality/volume
  - **Likelihood:** Medium
  - **Mitigation:** Prioritize high-value sources; upgrade to paid services if ROI proven

- **Risk:** ML model produces too many false positives
  - **Likelihood:** Medium
  - **Mitigation:** Start with conservative thresholds; tune over time based on tracked accuracy; prioritize precision over recall initially

- **Risk:** Scope creep / over-engineering
  - **Likelihood:** Medium
  - **Mitigation:** Stick to defined v1 scope; resist adding features until core is validated; ship fast, iterate

---

## Next Steps

1. Create Product Requirements Document (PRD) - `/prd`
2. Create system architecture - `/architecture`
3. Begin implementation with data collection pipeline

---

**This document was created using BMAD Method v6 - Phase 1 (Analysis)**

*To continue: Run `/workflow-status` to see your progress and next recommended workflow.*
