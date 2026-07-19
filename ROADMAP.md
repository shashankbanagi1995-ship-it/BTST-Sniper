# Roadmap — BTST Sniper

**Baseline:** version `0.1.0` (`pyproject.toml`) · Last updated 2026-07-19

> This roadmap sequences work already visible in the codebase (see [PROJECT_STATUS.md](PROJECT_STATUS.md) for the detailed current-state audit) plus the gaps called out in [PRD.md](PRD.md) and [ARCHITECTURE.md](ARCHITECTURE.md). It does not commit to dates — this is a solo/small-team project without a fixed release cadence; ordering reflects dependency, not calendar time.

---

## Version history so far

| Version | Git commit(s) | What shipped |
|---|---|---|
| 0.1.0 (current) | `1bfe60c` → `6c19e96` (5 commits) | Everything through Phase 3 (see below). No formal tag has been cut. |

Full commit-level detail is in [CHANGELOG.md](CHANGELOG.md).

## Completed Phases

### Phase 1 — Foundation
- Groww authentication (TOTP + approval flow), retry-on-failure, F&O segment verification
- NSE F&O universe download
- **Status:** Done, live-verified.

### Phase 2 — Daily 6-Rule Scanner (legacy)
- SMA(20/50), 20-day breakout, ATR%, volume ratio, turnover screen on daily candles
- **Status:** Done, but **superseded and orphaned** — `main.py` no longer calls it. Its disposition (keep as an alternate mode vs. remove) is an open decision — see Outstanding Decisions below.

### Phase 3 — Spot Qualification Engine
- Nifty50 sentiment detection
- Top-5 gainer/loser intraday ranking
- Manual news-verification gate
- Spot chart validation (breakout, RSI, wick rejection)
- **Status:** Done, live-verified as of 2026-07-19 (after fixing a live API-breaking bug found and fixed the same day — see [CHANGELOG.md](CHANGELOG.md)).

## Current Phase

### Phase 3 Hardening (in progress / just completed)
- Fixed wrong candle-interval and Nifty-symbol values that broke live data collection
- Closed test-coverage gaps for `intraday_screening.py` and `spot_validation.py`
- Fixed a SuperTrend test-fixture bug
- Established this AI-context documentation set
- **Remaining in this phase:** a full live end-to-end run on an actual trading day (the 2026-07-19 verification necessarily stopped at "no data — market closed," since that date is a Sunday)

## Future Phases

### Phase 4 — Option Confirmation Engine (wiring)
**Depends on:** Phase 3 Hardening being complete and live-verified on a trading day.

- [ ] Forward Phase 3's already-fetched 5-minute candle series into a `Phase4Handoff` instead of discarding them
- [ ] Call `option_confirmation.confirm_option_trade` from `main.py` for each spot-qualified candidate
- [ ] Print confirmed option trades via the existing `format_confirmed_option`
- [ ] Live-verify option-chain fetch, strike selection, and indicator alignment end-to-end on a trading day
- [ ] Fix the two known cosmetic test failures (`"Bullish"`/`"Bearish"` message-string assertions)

**Milestone:** `main.py` run start-to-finish produces zero, one, or more *confirmed option trade* records — not just qualified underlying symbols.

### Phase 5 — Repository Hygiene
**Can happen in parallel with Phase 4; no code dependency.**

- [ ] Update `README.md` to describe the actual current (Phase 3 + Phase 4) workflow, not the legacy Phase 2 one
- [ ] Resolve the legacy Phase 2 scanner's disposition (keep as an explicit alternate mode with its own entry point, or remove — currently it's neither, just dead code with a latent bug)
- [ ] Remove or relocate debug/exploration scripts (`debug_fetch_ohlcv.py`, `discover_option_methods.py`, `explore_option_chain.py`, `find_available_options.py`, `inspect_option_response.py`, `inspect_instruments.py`, `simple_api_test.py`, `setup_integration_tests.bat`) out of the path pytest collects from
- [ ] Rename/fix `test_option_chain_correct.py` and `test_option_chain_final.py` so they no longer execute live API calls as a collection side effect
- [ ] Gate or mock `test_symbol_formats.py`'s live network call
- [ ] Consolidate or archive the overlapping historical `PHASE*_*.md` / `*_INVESTIGATION.md` / `*_RESULTS.md` documents (superseded by this documentation set)
- [ ] Fix or remove the universe filter's inclusion of placeholder (`*NSETEST`) and index (`NIFTY`, `BANKNIFTY`, etc.) symbols

### Phase 6 — Risk & Exit Design (specification before implementation)
**Depends on:** an explicit strategy decision — currently, exit and risk rules are entirely unspecified (see [PRD.md](PRD.md) §7–8), not merely unimplemented.

- [ ] Specify exit logic (stop-loss, target, time-based exit, or discretionary) and get it approved into [PRD.md](PRD.md)
- [ ] Specify risk management (position sizing, max loss per trade, portfolio exposure) and get it approved into [PRD.md](PRD.md)
- [ ] Implement per the approved spec — not before

### Phase 7 — Execution Layer
**Depends on:** Phase 4 (confirmed trades exist) and Phase 6 (risk rules exist to size/limit them).

- [ ] Design order-placement integration with Groww's trading API (distinct from the market-data API used today)
- [ ] Position tracking
- [ ] Exit execution per Phase 6 rules

### Phase 8 — Persistence & Automation
**Depends on:** Phases 4–7 existing to have something worth persisting/scheduling.

- [ ] Persist scan results and confirmed/executed trades (for audit and backtesting)
- [ ] Scheduler for the time-boxed steps that don't require human judgment (sentiment + screening at 2:55 PM, spot validation at 3:20 PM) — the news-verification gate itself should very likely remain a manual checkpoint per strategy design (see [PRD.md](PRD.md) §6)

## Dependency summary

```mermaid
flowchart LR
    P1[Phase 1<br/>Foundation] --> P2[Phase 2<br/>Legacy scanner]
    P1 --> P3[Phase 3<br/>Spot Qualification]
    P3 --> P3H[Phase 3 Hardening<br/>current]
    P3H --> P4[Phase 4<br/>Option Confirmation wiring]
    P4 --> P7[Phase 7<br/>Execution]
    P6[Phase 6<br/>Risk & Exit design] --> P7
    P4 --> P8[Phase 8<br/>Persistence & Automation]
    P7 --> P8
    P5[Phase 5<br/>Repo hygiene] -.-> P4
    P5 -.-> P6
```

Phase 5 (hygiene) has no hard code dependency on anything and can be done at any time; it's shown as parallelizable.

## Milestones

| Milestone | Definition of done | Depends on |
|---|---|---|
| **M1 — Data pipeline trustworthy** | Live Groww connectivity, universe download, and OHLCV fetch all verified against the real API | Done (2026-07-19) |
| **M2 — Spot qualification live-correct** | Full Phase 3 run completes on an actual trading day, producing correct gainer/loser and spot-validation results | Phase 3 Hardening |
| **M3 — End-to-end confirmed trade** | A single `main.py` run goes from connection to a printed *confirmed option trade* record, with no manual code intervention beyond the intended news gate | Phase 4 |
| **M4 — Strategy spec complete** | Exit logic and risk management are fully specified and approved in [PRD.md](PRD.md) | Phase 6 |
| **M5 — Closed loop** | A confirmed trade can be executed, tracked, and exited automatically per approved rules | Phase 7 |

---
*Cross-references: [PROJECT_STATUS.md](PROJECT_STATUS.md) (detailed current state) · [PRD.md](PRD.md) (what each phase must satisfy) · [ARCHITECTURE.md](ARCHITECTURE.md) (how) · [CHANGELOG.md](CHANGELOG.md) (what already happened).*
