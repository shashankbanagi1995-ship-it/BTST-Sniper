# Roadmap — BTST Sniper

**Baseline:** version `0.1.0` (`pyproject.toml`) · Last updated 2026-07-19

> This roadmap sequences work already visible in the codebase (see [PROJECT_STATUS.md](PROJECT_STATUS.md) for the detailed current-state audit) plus the gaps called out in [PRD.md](PRD.md) and [ARCHITECTURE.md](ARCHITECTURE.md). It does not commit to dates — this is a solo/small-team project without a fixed release cadence; ordering reflects dependency, not calendar time.

---

## Version history so far

| Version | Git commit(s) | What shipped |
|---|---|---|
| 0.1.0 (current) | `1bfe60c` → latest | Everything through Phase 5 (see below), plus a repository-hygiene pass. No formal tag has been cut. |

Full commit-level detail is in [CHANGELOG.md](CHANGELOG.md).

## Completed Phases

### Phase 1 — Foundation
Groww authentication (TOTP + approval flow), retry-on-failure, F&O segment verification, NSE F&O universe download. **Status:** Done, live-verified. Universe extraction was hardened this session to require a real NSE CASH `'EQ'` listing, filtering out index underlyings and placeholder/test instruments.

### Phase 2 — Daily 6-Rule Scanner (legacy)
SMA(20/50), 20-day breakout, ATR%, volume ratio, turnover screen on daily candles. **Status:** Done, but **superseded and orphaned** — `main.py` no longer calls it. Disposition (keep as an alternate mode vs. remove) is still an open decision, not yet made.

### Phase 3 — Spot Qualification Engine
Nifty50 sentiment detection, top-5 gainer/loser intraday ranking, manual news-verification gate, spot chart validation (breakout, RSI, wick rejection). **Status:** Done, live-verified (including a live API bug fix to the candle-interval/symbol values used).

### Phase 4 — Option Confirmation Engine
Hull Suite, SuperTrend, option-chain fetch, near-ITM strike selection, spread/OI/volume gating, directional-alignment confirmation. **Status:** Done and **wired into `main.py`** as Step 4 — every spot-qualified candidate is run through option confirmation live.

### Phase 5 — Trade Decision Engine
Sits between Phase 4 and the future Execution Engine. Applies final trade eligibility (duplicate-trade prevention), fixed-amount capital allocation (₹20,000/trade, optional shared daily pool), and produces a standardized `TradeDecision` — including the approved, fully-specified **time-based exit rule** (09:15–09:18, deadline 09:20, next trading day, unconditional on P&L, no price-based stop-loss or target). **Status:** Done and **wired into `main.py`** as Step 5. Designed with no client/broker dependency specifically so it's reusable, unmodified, by a future backtesting engine.

## Current Phase

**Post-Phase-5 hardening and repository hygiene** (this session):
- Fixed the last 2 cosmetic test failures — the suite is now fully green (221/221).
- Closed a real hygiene bug: two leftover exploration scripts with zero real test items, and one making an unconditional live network call, were being silently collected/executed by pytest. All three are renamed and relocated to `scripts/`.
- Found and sanitized a real Groww credential that had been hardcoded into a local, never-committed setup script.
- Reorganized the repository root: debug/exploration scripts into `scripts/`, superseded status docs into `docs/archive/`.
- Full documentation set (this file included) synced to reflect Phase 4/5 wiring.

**Remaining before this phase closes:** a full live end-to-end run on an actual trading day (all verification to date is either live-but-partial or full-pipeline-but-mocked, since 2026-07-19 was a Sunday), and the credential-rotation recommendation from the hygiene pass.

## Future Phases

### Phase 6 — Execution Engine
**Depends on:** a live trading-day run confirming Phase 3→4→5 end-to-end.

- [ ] Design order-placement integration with Groww's trading API (distinct from the market-data API used today)
- [ ] Position tracking
- [ ] A mechanism to actually trigger the exit at each `TradeDecision`'s computed deadline (09:15–09:20 next trading day) — today the deadline is only computed, nothing acts on it
- [ ] Specify portfolio-level exposure limits, if wanted, beyond the per-trade/daily-pool capital caps already implemented in Phase 5

**Milestone:** a `TradeDecision` can be executed, tracked, and exited automatically at its computed deadline.

### Phase 7 — Persistence & Backtesting
**Depends on:** Phase 6 existing to have real executed trades worth persisting, though the backtesting half only depends on Phase 5 (by design — see `trade_decision.py`'s no-client-dependency requirement).

- [ ] Persist scan results, trade decisions, and executed trades (audit trail)
- [ ] Build the backtesting engine `trade_decision.make_trade_decision` was explicitly designed to support: replay historical Phase 4-equivalent confirmed-option data through the same decision engine, using a fresh `DecisionStore` per simulated day
- [ ] Scheduler for the time-boxed steps that don't require human judgment (sentiment + screening at 2:55 PM, spot validation at 3:20 PM) — the news-verification gate itself should very likely remain a manual checkpoint per strategy design (see [PRD.md](PRD.md) §6)

## Ongoing (not phase-numbered)

- **Legacy Phase 2 scanner disposition** — still undecided (keep as an explicit alternate mode, or remove). Not blocking anything; flagged repeatedly because it's a product decision, not an engineering one.
- **Repository hygiene** — largely addressed this session; revisit if new one-off scripts or status docs accumulate outside `scripts/`/`docs/archive/`.

## Dependency summary

```mermaid
flowchart LR
    P1[Phase 1<br/>Foundation] --> P2[Phase 2<br/>Legacy scanner]
    P1 --> P3[Phase 3<br/>Spot Qualification]
    P3 --> P4[Phase 4<br/>Option Confirmation]
    P4 --> P5[Phase 5<br/>Trade Decision Engine]
    P5 --> P6[Phase 6<br/>Execution Engine]
    P6 --> P7[Phase 7<br/>Persistence & Backtesting]
    P5 -.backtesting half only.-> P7
```

Phase 2 (legacy) has no forward dependents — it's a dead branch pending a disposition decision, not a blocker for anything downstream.

## Milestones

| Milestone | Definition of done | Status |
|---|---|---|
| **M1 — Data pipeline trustworthy** | Live Groww connectivity, universe download, and OHLCV fetch all verified against the real API | ✅ Done |
| **M2 — Spot qualification live-correct** | Full Phase 3 run completes on an actual trading day, producing correct gainer/loser and spot-validation results | 🔶 Live-verified through connectivity/sentiment; full trading-day run pending |
| **M3 — End-to-end confirmed trade** | A single `main.py` run goes from connection to a printed *confirmed option trade* record, with no manual code intervention beyond the intended news gate | ✅ Done (mocked dry run verified end-to-end; live trading-day run pending) |
| **M4 — Strategy spec complete** | Exit logic and capital-allocation risk rules are fully specified and approved in `PRD.md` | ✅ Done |
| **M5 — Trade decision automated** | Every confirmed option automatically produces a standardized, eligibility-checked `TradeDecision` with an exit deadline, with no orders placed | ✅ Done |
| **M6 — Closed loop** | A confirmed `TradeDecision` can be executed, tracked, and exited automatically at its deadline | 🔷 Not started (Phase 6) |

---
*Cross-references: [PROJECT_STATUS.md](PROJECT_STATUS.md) (detailed current state) · [PRD.md](PRD.md) (what each phase must satisfy) · [ARCHITECTURE.md](ARCHITECTURE.md) (how) · [CHANGELOG.md](CHANGELOG.md) (what already happened).*
