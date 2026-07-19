# Product Requirements Document — BTST Sniper

**Status:** Living document · **Owner:** Project lead · **Last verified against code:** 2026-07-19

> **Provenance note (read first):** This PRD describes the BTST Sniper strategy exactly as it is currently encoded in this repository's source (`main.py`, `scanner.py` CONFIG, `sentiment.py`, `intraday_screening.py`, `spot_validation.py`, `indicators.py`, `option_confirmation.py`, `hull_suite.py`, `supertrend.py`) and their docstrings/comments, which attribute the strategy to Dr. Gokul Chhabra's BTST Sniper methodology. No external copy of that methodology exists in this repository. Where the code is silent on a topic (e.g., exit logic, position sizing), this document says so explicitly rather than inventing a rule. If you hold an authoritative version of the original strategy, reconcile it against this document and the code, and update both together — do not edit one without the other.

---

## 1. Product Vision

Give a discretionary options trader a disciplined, mechanical pre-filter that surfaces only the small number of NSE F&O stocks whose price action, at two fixed points in the trading day, genuinely satisfies a defined BTST setup — so the trader's judgment (news check, final entry decision) is spent only on candidates that already passed an objective technical bar, not on scanning the whole market by eye.

The system is a **decision-support tool**, not an autonomous trading system. It stops at "here are the confirmed CALL/PUT candidates and their option strikes" — it does not place orders, size positions, or manage risk on its own (see §9, §10).

## 2. Objectives

1. Detect the day's broad market bias (Nifty50 sentiment) before screening individual stocks, so candidates are only sought in the direction the market itself is leaning.
2. Mechanically rank the full NSE F&O universe by intraday strength/weakness and narrow it to a manageable shortlist (top 5 gainers, top 5 losers).
3. Force a human news-verification checkpoint before any further automated validation — corporate actions and news can invalidate a purely technical setup, and no rule in this system can substitute for that check.
4. Apply objective, repeatable spot-chart confirmation rules (breakout, RSI, wick quality) to the shortlist.
5. For symbols that pass spot confirmation, mechanically select a liquid, tightly-spread, near-ITM option contract and confirm directional alignment with two independent trend indicators before calling a candidate "confirmed."
6. Never let one bad data point (a failed API call, a malformed candle, an illiquid symbol) stop the scan for everyone else.

## 3. Functional Requirements

| ID | Requirement | Status |
|---|---|---|
| FR-1 | Authenticate to Groww using API key/secret (TOTP or approval flow) and verify F&O segment access | **Implemented** |
| FR-2 | Download the current NSE F&O underlying universe | **Implemented** |
| FR-3 | Compute Nifty50 intraday % change and classify sentiment as BULLISH / BEARISH / NEUTRAL | **Implemented** |
| FR-4 | Rank all F&O underlyings by intraday % change; return top 5 gainers and top 5 losers | **Implemented** |
| FR-5 | Present a manual, blocking checkpoint for news/corporate-action verification before proceeding | **Implemented** (by design — see §6, Entry Logic, Gate 2) |
| FR-6 | For each gainer, validate CALL entry conditions on the spot chart (breakout, RSI, wick) | **Implemented** |
| FR-7 | For each loser, validate PUT entry conditions on the spot chart (breakout, RSI, wick) | **Implemented** |
| FR-8 | For each spot-qualified candidate, fetch the option chain and select a valid near-ITM strike | **Implemented, not wired into the live run** (see [PROJECT_STATUS.md](PROJECT_STATUS.md)) |
| FR-9 | Reject option strikes on spread, open interest, or volume grounds | **Implemented, not wired into the live run** |
| FR-10 | Confirm directional alignment using Hull Suite and SuperTrend on the underlying's intraday price before finalizing an option confirmation | **Implemented, not wired into the live run** |
| FR-11 | Output a final confirmed-trade record (symbol, option, strike, spread, OI, volume, indicator levels, timestamp) | **Implemented as a function (`option_confirmation.format_confirmed_option`), not reachable from the live run** |
| FR-12 | Order placement / execution | **Not implemented** |
| FR-13 | Position sizing | **Not implemented** |
| FR-14 | Stop-loss / target / exit management | **Not implemented** |
| FR-15 | Persistence of scan history / confirmed trades for audit or backtest | **Not implemented** |

## 4. Non-Functional Requirements

| ID | Requirement | Status |
|---|---|---|
| NFR-1 | One symbol's data failure must never abort the scan for other symbols | **Implemented** — every per-symbol fetch catches its own errors and skips |
| NFR-2 | No credentials in source code or logs | **Implemented** — `.env`-only, gitignored |
| NFR-3 | All Groww API enum-like parameters (candle interval, exchange, segment) must use SDK constants, not hand-typed strings | **Implemented as of 2026-07-19** (previously violated — see [CHANGELOG.md](CHANGELOG.md) for the incident) |
| NFR-4 | Unit tests must not require live credentials or network access, except tests explicitly marked as integration tests | **Mostly implemented** — one known gap remains (`test_symbol_formats.py` makes an unconditional live network call; see [PROJECT_STATUS.md](PROJECT_STATUS.md)) |
| NFR-5 | Every rejection at any stage must include a human-readable reason | **Implemented** |
| NFR-6 | The system must run to completion (or a clear error) without manual intervention, except the deliberate news-verification checkpoint | **Implemented** |
| NFR-7 | Configuration (thresholds, periods, minimums) must be centralized, not scattered as magic numbers | **Partially implemented** — centralized in `scanner.py`'s `CONFIG` dict, but that file also still contains unrelated legacy logic (see [ARCHITECTURE.md](ARCHITECTURE.md)) |

## 5. Complete Strategy Rules (as implemented)

The strategy runs in two time-boxed stages plus a confirmation stage. Defaults shown are the current `CONFIG` values in `scanner.py`.

### Stage A — Market Sentiment & Screening (~2:55 PM)

1. **Nifty50 sentiment** (`sentiment.py`): intraday % change from the 09:15 open to the current 5-minute close.
   - `>= +0.30%` → **BULLISH**
   - `<= -0.30%` → **BEARISH**
   - otherwise → **NEUTRAL**
2. **Universe ranking** (`intraday_screening.py`): every NSE F&O underlying is ranked by the same intraday % change formula.
   - **Top 5 gainers** → candidates for **CALL**
   - **Top 5 losers** → candidates for **PUT**

### Stage B — Manual News Gate (mandatory checkpoint)

Before any further automated validation, the trader must manually confirm, for each shortlisted candidate:
- No quarterly results due/just released
- No AGM or corporate action pending
- No major news or announcement that would invalidate a purely technical read

This gate is enforced in code as a blocking prompt — it is **not optional and not automatable**, because news/corporate-action risk cannot be assessed from price data alone.

### Stage C — Spot Chart Validation (~3:20 PM)

Applied per candidate, per direction (`spot_validation.py`, `indicators.py`):

1. **Breakout rule**
   - CALL: current price **>** previous trading day's high
   - PUT: current price **<** previous trading day's low
2. **RSI rule** (14-period, computed on 5-minute closes, Wilder smoothing)
   - CALL: RSI in **[50, 75]**
   - PUT: RSI in **[25, 45]**
3. **Wick-rejection rule**
   - Reject the candidate if **any** 5-minute candle in the session has an upper or lower wick exceeding **30%** of that candle's close (a long wick signals indecision, not conviction).

A candidate must pass **all three** rules for its direction to be marked spot-qualified.

### Stage D — Option Confirmation (implemented, not yet wired into the live run — see [PROJECT_STATUS.md](PROJECT_STATUS.md))

Applied per spot-qualified candidate (`option_confirmation.py`):

1. Fetch the option chain for the underlying at the **next weekly (Thursday) expiry**.
2. **Near-ITM strike selection**: candidate strikes must be in-the-money and within **2.0%** of spot price (CALL: strike below spot; PUT: strike above spot). Candidates are ranked by tightest bid/ask spread.
3. **Liquidity/tradability gates**, all three required:
   - Bid/ask spread **< 2.0%**
   - Open interest **>= 100**
   - Volume **>= 50 lots**
4. **Directional alignment confirmation**, both required:
   - CALL: spot price **>** Hull Suite (length 32) **and** spot price **>** SuperTrend level (period 10, multiplier 3.0)
   - PUT: spot price **<** both
5. If all gates and the alignment check pass: emit a confirmed-trade record (symbol, option contract, strike, bid/ask, spread %, OI, volume, Hull Suite value, SuperTrend level, expiry, timestamp).

### Legacy Stage (Phase 2 — no longer part of the live workflow)

An earlier, end-of-day 6-rule screen still exists in `scanner.py` (`Close > SMA20`, `SMA20 > SMA50`, breakout above the prior 20-day high, volume ≥ 1.5× 20-day average, `ATR% < 1.5%`, turnover ≥ ₹50M). It predates the sentiment-driven intraday approach above and is not called from `main.py`. It is documented here for completeness only — see [ARCHITECTURE.md](ARCHITECTURE.md) and [ROADMAP.md](ROADMAP.md) for its disposition.

## 6. Entry Logic

Entry eligibility = Stage A shortlist membership **AND** Stage B human sign-off **AND** all Stage C rules passed **AND** (when wired in) all Stage D gates and alignment checks passed. There is no partial-credit entry — every applicable rule must pass.

The system determines **eligibility to enter**, not the entry order itself. No code path places an order.

## 7. Exit Logic

**Not implemented in this codebase, and not specified anywhere in the current code or comments.** No stop-loss, target, trailing-stop, time-based exit, or reversal-exit rule exists in any module. This is a genuine gap, not an oversight this document should paper over: any exit rule must be defined and approved before it is implemented, matching §11 below.

## 8. Risk Management

**Not implemented.** No position-sizing formula, capital-allocation rule, max-loss-per-trade rule, or portfolio-level exposure rule exists in the code. If/when this is designed, it should be specified here first, then implemented — not the reverse.

## 9. Option Confirmation

Covered in full under Stage D (§5). To restate the acceptance bar precisely: a confirmed option trade requires a valid option chain response, a near-ITM strike within the configured distance, a spread below the configured maximum, OI and volume both above their configured minimums, and directional alignment against **both** Hull Suite and SuperTrend simultaneously. Failing any single gate rejects the candidate with a stated reason (`option_confirmation.confirm_option_trade` returns `(False, reason, None)`).

## 10. Assumptions

- The user holds a Groww trading account with F&O market-data access and a valid, dashboard-approved API key (approval is required daily per Groww's own policy).
- "Today" for all intraday calculations is a live NSE trading day; the system has not been exercised end-to-end against a live market session as of this document's last verification (2026-07-19 was a Sunday).
- The trader performing the Stage B news check has access to information sources outside this system (results calendars, exchange announcement feeds, news wires) — the system does not fetch or display news itself.
- "Confirmed" (Stage D) means *eligible to consider for entry*, not *guaranteed profitable* — this is a technical/liquidity filter, not a return forecast.
- Weekly option expiry (Thursday) is assumed current for the underlying's exchange; this is not validated against an actual exchange calendar (holidays, expiry-day changes) anywhere in the code.

## 11. Change Control — No Additional Indicators Without Approval

**This strategy uses exactly the indicators and thresholds listed in §5: SMA(20/50) [legacy], ATR [legacy + SuperTrend], RSI(14), candle wick %, Nifty % change, Hull Suite MA(32), and SuperTrend(10, 3.0).**

No additional technical indicator, filter, or scoring signal (MACD, Bollinger Bands, volume-weighted signals, sentiment/news scoring, machine-learning scoring, or any other) may be added to the strategy's decision logic without **explicit, documented approval from the product owner**, recorded as an update to this PRD before implementation. This applies to AI agents and human contributors equally — see [AI_CONTEXT.md](AI_CONTEXT.md) §6 and [CONTRIBUTING_AI.md](CONTRIBUTING_AI.md).

Threshold *tuning* (e.g., changing 30% wick tolerance to 25%) is likewise a strategy decision requiring the same approval, not a routine code change.

---
*Cross-references: [ARCHITECTURE.md](ARCHITECTURE.md) (how these rules are implemented) · [PROJECT_STATUS.md](PROJECT_STATUS.md) (what's live vs. built-but-unwired) · [ROADMAP.md](ROADMAP.md) (sequencing of remaining work) · [AI_CONTEXT.md](AI_CONTEXT.md) (rules for changing this document).*
