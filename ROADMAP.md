# Roadmap — BTST Sniper

**Baseline:** version `0.1.0` (`pyproject.toml`) · Last updated 2026-07-19

> This roadmap sequences work already visible in the codebase (see [PROJECT_STATUS.md](PROJECT_STATUS.md) for the detailed current-state audit) plus the gaps called out in [PRD.md](PRD.md) and [ARCHITECTURE.md](ARCHITECTURE.md). It does not commit to dates — this is a solo/small-team project without a fixed release cadence; ordering reflects dependency, not calendar time.

---

## Version history so far

| Version | Git commit(s) | What shipped |
|---|---|---|
| 0.1.0 (current) | `1bfe60c` → latest | Everything through Phase 7 (see below): Backtesting Engine and dry-run-only Execution Engine, plus a repository-hygiene pass. No formal tag has been cut. |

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
Sits between Phase 4 and the Execution Engine. Applies final trade eligibility (duplicate-trade prevention), fixed-amount capital allocation (₹20,000/trade, optional shared daily pool), and produces a standardized `TradeDecision` — including the approved, fully-specified **time-based exit rule** (09:15–09:18, deadline 09:20, next trading day, unconditional on P&L, no price-based stop-loss or target). **Status:** Done and **wired into `main.py`** as Step 5. Designed with no client/broker dependency specifically so it's reusable, unmodified, by the backtesting engine below.

### Phase 6 — Backtesting Engine
Replays Stages A, C, D and the Trade Decision Engine against real historical Groww data for a date range, then measures each approved `TradeDecision`'s actual outcome at its computed exit window. Built and run *before* the Execution Engine, deliberately — the strategy's real edge should be measured against history before any code path exists that can place a real order. **Status:** Done (`backtest.py`, `backtest_data.py`). See [PRD.md](PRD.md) §12 for the three documented limitations (Stage B news-gate skipped, no historical bid/ask so the spread gate isn't enforced, current-day universe used for all simulated days).

### Phase 7 — Execution Engine (dry-run only)
Builds the exact broker order payload an approved `TradeDecision` requires and logs it — no code path calls Groww's `place_order` unless `CONFIG['DRY_RUN']` is explicitly set to `False`, a deliberate separate future decision not exercised in this build. Uses `PRODUCT_NRML` (never `MIS`, which would auto-square-off intraday and defeat the overnight-hold premise). `PendingExitStore` persists enough state per entry to survive a process restart between the entry day and the next morning's exit. **Status:** Done, dry-run only (`execution.py`), **wired into `main.py`** as Step 6.

## Current Phase

**Post-Phase-7 state** (this session):
- Backtesting Engine and dry-run Execution Engine both built, unit-tested, and wired/run (292/292 tests passing).
- **Ran a real 2-week/37-symbol backtest and found two real bugs before trusting the result**: (1) `get_next_weekly_expiry()` computed a date matching no real expiry, ever — also affecting the already-live Phase 4 path, since NSE equity F&O expiries are monthly on the last Tuesday, not weekly Thursdays; (2) a backtest-only bug where reconstructed strikes always had `bidPrice == askPrice`, failing `validate_spread`'s strict `ask > bid` check and silently zeroing every trade. Both fixed; the corrected backtest then produced a real, verified 15-trade result (42.9% win rate, −₹7,876 over this small sample — a pipeline-correctness check, not a performance verdict). See [PROJECT_STATUS.md](PROJECT_STATUS.md) and [CHANGELOG.md](CHANGELOG.md).
- Found and fixed a related gap while building the Execution Engine: the confirmed-option pipeline never captured Groww's real exchange `trading_symbol`, only a synthesized display string.
- `sentiment.py`, `intraday_screening.py`, `spot_validation.py`, `option_confirmation.py` all gained an optional, backward-compatible `as_of` parameter so their logic can replay a past date for backtesting.
- Added Excel export for backtest reports (`write_backtest_report_excel`) and saved the first real run's results into `backtest_results/`.
- **Found and fixed a third, more fundamental gap, raised by the user inspecting that first backtest's output**: Phase 5's position sizing (`quantity = floor(allocated_capital / ask)`) was equities-shaped, with no concept of an exchange-defined options lot at all — it produced a RELIANCE quantity of 609 against a real lot size of 500, a quantity no exchange could actually execute. `option_confirmation.get_lot_size` now looks up the real lot size live (`client.get_instrument_by_groww_symbol`); `make_trade_decision` now sizes every trade as whole `CONFIG['LOTS_PER_TRADE']` (default 1) lots, rejecting outright rather than partially filling or downsizing when even the configured lot count can't be afforded. See [CHANGELOG.md](CHANGELOG.md).

- The saved sample backtest was re-run after the lot-size fix: trade count dropped from 15 to 12 (three previously-approved trades now correctly rejected — one real lot exceeded the ₹20,000 ceiling), win rate 42.9% → 36.4%, P&L −₹7,876 → −₹5,594. `backtest_results/` now reflects the corrected run. See [PROJECT_STATUS.md](PROJECT_STATUS.md).

**Remaining before this phase closes:**
- A larger, longer, full-universe backtest run, now that the pipeline (including lot-size-aware sizing) is verified correct on a small sample.
- Solve the `get_contracts`-can't-enumerate-expired-expiries limitation if deeper historical backtesting is wanted.
- A full live end-to-end run on an actual trading day (still pending — no verification to date has been full-pipeline-live on a real trading session).
- The credential-rotation recommendation from the earlier hygiene pass.

## Future Phases

### Phase 8 — Live Order Placement
**Depends on:** reviewing dry-run output from Phase 7 across real trading days, and an explicit decision to flip `CONFIG['DRY_RUN']` to `False`.

- [ ] Flip `DRY_RUN` off deliberately, not as a side effect of another change
- [ ] Position tracking via `get_positions_for_user`/`get_order_status`
- [ ] A live-triggered scheduler actually invoking `execution.run_pending_exits` at the right wall-clock time each morning (today it must be invoked manually or via an external cron/scheduled task)
- [ ] Specify portfolio-level exposure limits, if wanted, beyond the per-trade/daily-pool capital caps already implemented in Phase 5

**Milestone:** a `TradeDecision` can be executed live, tracked, and exited automatically at its computed deadline.

### Phase 9 — Full Persistence
**Depends on:** Phase 8 existing to have real executed trades worth a full audit trail.

- [ ] Persist scan results, trade decisions, and executed trades in a queryable audit trail (today, backtest results only go to a CSV report file; `execution.py`'s `PendingExitStore` is intentionally minimal, not an audit DB)
- [ ] Scheduler for the time-boxed steps that don't require human judgment (sentiment + screening at 2:55 PM, spot validation at 3:20 PM) — the news-verification gate itself should very likely remain a manual checkpoint per strategy design (see [PRD.md](PRD.md) §6)

## Ongoing (not phase-numbered)

- **Legacy Phase 2 scanner disposition** — still undecided (keep as an explicit alternate mode, or remove). Not blocking anything; flagged repeatedly because it's a product decision, not an engineering one.
- **Repository hygiene** — largely addressed in the prior session; revisit if new one-off scripts or status docs accumulate outside `scripts/`/`docs/archive/`.

## Dependency summary

```mermaid
flowchart LR
    P1[Phase 1<br/>Foundation] --> P2[Phase 2<br/>Legacy scanner]
    P1 --> P3[Phase 3<br/>Spot Qualification]
    P3 --> P4[Phase 4<br/>Option Confirmation]
    P4 --> P5[Phase 5<br/>Trade Decision Engine]
    P5 --> P6[Phase 6<br/>Backtesting Engine]
    P5 --> P7[Phase 7<br/>Execution Engine dry-run]
    P7 --> P8[Phase 8<br/>Live Order Placement]
    P8 --> P9[Phase 9<br/>Full Persistence]
```

Phase 2 (legacy) has no forward dependents — it's a dead branch pending a disposition decision, not a blocker for anything downstream. Phase 6 (Backtesting) and Phase 7 (Execution, dry-run) both depend only on Phase 5, not on each other — Phase 6 was built first by deliberate choice (validate the edge before any order-placing code exists), not because of a hard technical dependency.

## Milestones

| Milestone | Definition of done | Status |
|---|---|---|
| **M1 — Data pipeline trustworthy** | Live Groww connectivity, universe download, and OHLCV fetch all verified against the real API | ✅ Done |
| **M2 — Spot qualification live-correct** | Full Phase 3 run completes on an actual trading day, producing correct gainer/loser and spot-validation results | 🔶 Live-verified through connectivity/sentiment; full trading-day run pending |
| **M3 — End-to-end confirmed trade** | A single `main.py` run goes from connection to a printed *confirmed option trade* record, with no manual code intervention beyond the intended news gate | ✅ Done (mocked dry run verified end-to-end; live trading-day run pending) |
| **M4 — Strategy spec complete** | Exit logic and capital-allocation risk rules are fully specified and approved in `PRD.md` | ✅ Done |
| **M5 — Trade decision automated** | Every confirmed option automatically produces a standardized, eligibility-checked `TradeDecision` with an exit deadline, with no orders placed | ✅ Done |
| **M6 — Strategy backtested** | `backtest.py` can replay the strategy against a real historical date range and produce a P&L report | ✅ Done |
| **M7 — Execution dry-run trustworthy** | `execution.py` builds and logs a broker-accurate order (real `trading_symbol`, correct `NRML` product) for any approved `TradeDecision`, without ever calling `place_order` | ✅ Done |
| **M8 — Closed loop, live** | A confirmed `TradeDecision` can be executed live, tracked, and exited automatically at its deadline | 🔷 Not started (Phase 8) |

---
*Cross-references: [PROJECT_STATUS.md](PROJECT_STATUS.md) (detailed current state) · [PRD.md](PRD.md) (what each phase must satisfy) · [ARCHITECTURE.md](ARCHITECTURE.md) (how) · [CHANGELOG.md](CHANGELOG.md) (what already happened).*
