# Project Status — BTST Sniper

**Last verified:** 2026-07-19 · **Verified by:** direct code review + live Groww API testing + full test suite run

> This document is a snapshot, not a guarantee. Re-verify any load-bearing claim before relying on it — see [AI_CONTEXT.md](AI_CONTEXT.md) §4 for why this project specifically requires that discipline.

---

## Current Version

**0.1.0** (per `pyproject.toml`). No formal releases/tags exist yet — see [ROADMAP.md](ROADMAP.md) for the proposed versioning scheme going forward.

## Current Phase

**Phase 7 (Execution Engine, dry-run only) — built, not yet wired into `main.py`.** Phase 3 (Spot Qualification), Phase 4 (Option Confirmation), and Phase 5 (Trade Decision Engine) remain implemented and connected end-to-end in `main.py`. Phase 6 (Backtesting Engine) and Phase 7 (Execution Engine, dry-run only) are both implemented and unit-tested this session, but neither is called from `main.py` yet — they are invoked separately (`backtest.run_backtest(...)`, `execution.execute_entry(...)`/`run_pending_exits(...)`).

## Overall Completion %

| Layer | Completion | Note |
|---|---:|---|
| Connectivity & data access (auth, universe, OHLCV) | 100% | Live-verified; universe extraction excludes non-equity/placeholder underlyings |
| Phase 3 — Spot Qualification Engine | 100% implemented, live-verified through Step 1 | Full trading-day run still unverified end-to-end (see Blockers) |
| Phase 4 — Option Confirmation Engine | 100% implemented **and wired into `main.py`** | Live-verified via mocked dry run; not yet exercised on a real trading day |
| Phase 5 — Trade Decision Engine | 100% implemented **and wired into `main.py`** | Capital allocation and exit-window rules approved and specified in `PRD.md` |
| Phase 6 — Backtesting Engine | 100% implemented, unit-tested | Not yet run against a real multi-week historical range |
| Phase 7 — Execution Engine (dry-run) | 100% implemented, unit-tested | Dry-run only; not yet wired into `main.py`; live order placement (`DRY_RUN=False`) is a deliberate separate future decision |
| Risk management beyond capital allocation (stop-loss/target — N/A by design, portfolio exposure) | 0% (portfolio exposure only; SL/target is intentionally absent, not missing — see `PRD.md` §7) | Not designed, not specified |
| Persistence / audit trail | ~15% | Backtest runs write a CSV report; `execution.PendingExitStore` persists minimal restart-survival state only — no queryable audit trail exists |
| **Approximate overall (spot-to-order-log pipeline)** | **~90%** | The full decision + dry-run order-logging pipeline exists end-to-end; what remains is wiring Phase 6/7 into `main.py`, a real trading-day validation, and (separately, later) flipping live order placement on |

## Completed Features

- Groww authentication: TOTP and approval-key flows, retry-on-transient-failure, cached-token server-side validation probe (`groww_connection.py`)
- NSE F&O underlying universe download (`universe.py`) — filtered to symbols with a real NSE CASH 'EQ' listing, excluding index underlyings and placeholder/test instruments
- Daily OHLCV fetch + validation (`scanner.py: fetch_ohlcv`, `validate_ohlcv_data`)
- Legacy Phase 2 6-rule daily scanner (SMA/breakout/ATR/turnover) — functionally complete but orphaned, not called from `main.py` (disposition undecided, see Outstanding TODOs)
- Nifty50 sentiment detection (`sentiment.py`) — live-verified; now also accepts an `as_of` override for backtest replay
- Top-5 gainer/loser intraday screening (`intraday_screening.py`) — live-verified; also accepts `as_of`
- Spot chart validation: previous-day breakout, RSI(14), wick rejection (`spot_validation.py`, `indicators.py`) — forwards its already-fetched 5-min candle series onward for Phase 4 reuse; also accepts `as_of`
- Manual news-verification gate in `main.py` (intentional human checkpoint) — deliberately **not** replicated in backtesting (see Phase 6 below)
- Hull Suite MA (`hull_suite.py`) and SuperTrend (`supertrend.py`) — canonical implementations, unit-tested
- Option confirmation engine (`option_confirmation.py`) — option chain fetch, near-ITM strike selection, spread/OI/volume gating, indicator-alignment confirmation — **wired into `main.py`**; now also accepts `as_of` and an injectable `chain_fetcher`, and captures the real broker `trading_symbol` (`broker_trading_symbol`) alongside its own synthesized display string
- **Trade Decision Engine (`trade_decision.py`)** — duplicate-trade prevention, fixed-amount capital allocation (₹20,000/trade, optional shared daily pool), and the approved time-based exit rule (09:15–09:18, deadline 09:20, next trading day, unconditional on P&L, no price-based SL/target) — **wired into `main.py`**
- **Backtesting Engine (`backtest.py`, `backtest_data.py`)** — replays Stages A/C/D + the Trade Decision Engine against real historical Groww data (confirmed live: historical FNO option OHLCV + open interest exists back to 2020, chunked around per-request duration caps), producing a per-trade P&L report; explicitly skips the manual news gate and does not enforce the bid/ask spread gate (no real historical bid/ask data exists) — both documented prominently in every report
- **Execution Engine (`execution.py`), dry-run only** — builds the exact `place_order` payload (`PRODUCT_NRML`, real `broker_trading_symbol`) an approved `TradeDecision` requires and logs it; never calls `place_order` unless `DRY_RUN` is explicitly `False`; `PendingExitStore` persists just enough state to survive a restart between entry and next-morning exit

## Current Blockers

1. **No full live end-to-end run has been observed on an actual trading day.** All verification to date has been either live-but-partial (auth/universe/sentiment-call-shape confirmed live) or full-pipeline-but-mocked (a complete dry run of Phase 3→4→5 with simulated Groww responses). The 2026-07-19 live check necessarily stopped at "no candles for today" because that date is a Sunday.
2. **`backtest.py` has not yet been run against a real multi-week historical range** — it is unit-tested with mocked collaborators, but its output has not been sanity-checked against real market history by hand.
3. **`execution.py` is not wired into `main.py`** — an approved `TradeDecision` from a live run today still just gets printed; it does not automatically produce a dry-run order log unless `execution.execute_entry` is called separately.
4. **Legacy Phase 2 scanner's disposition is undecided** (keep as an explicit alternate mode vs. remove) — flagged, not resolved, since this is a product decision, not a cleanup call to make unilaterally.

## Current Test Status

**271 tests, 271 passing, 0 failing** (`python -m pytest -q`, ~30-50s). Up from 221 at the start of this session — 50 new tests added for the Backtesting Engine (`test_backtest_data.py`: 13, `test_backtest.py`: 18) and the Execution Engine (`test_execution.py`: 19).

- `test_integration.py` remains gated by `@pytest.mark.integration` and auto-skips without credentials — but this repository's `.env` does contain valid credentials, so these tests do run against the live API on every full suite run. This is a known, accepted characteristic of this repo's local dev setup, not a bug.

## Files Modified in Latest Phase (this session, 2026-07-19 — Phase 6 Backtesting + Phase 7 Execution)

**New production code:**
- `backtest_data.py` — chunked historical-candle fetch (works around 30/90/180-day API duration caps); historical option-chain reconstruction (`get_contracts` + FNO historical candles) since `get_option_chain` has no historical mode; historical exit-price lookup
- `backtest.py` — day-by-day replay orchestrator, `BacktestTrade`/`BacktestReport` dataclasses, console + CSV report output
- `execution.py` — dry-run order builder (`build_entry_order`/`build_exit_order`), `execute_entry`/`execute_exit` (DRY_RUN-gated), `PendingExitStore`, `run_pending_exits` scheduler entry point

**Modified production code:**
- `sentiment.py`, `intraday_screening.py`, `spot_validation.py`, `option_confirmation.py` — each gained an optional, backward-compatible `as_of` parameter so their date/time logic can replay a past day instead of always using `datetime.now()`
- `option_confirmation.py` — `confirm_option_trade` gained an optional `chain_fetcher` injection point (same DI pattern as Phase 5's `CapitalAllocator`/`DecisionStore`); `select_near_itm_strikes`/`confirm_option_trade` now also capture Groww's real `broker_trading_symbol` (previously only a synthesized display string existed — a real gap found and fixed while building the Execution Engine, since an order can't be placed against a fabricated symbol)
- `trade_decision.py` — `TradeDecision` gained an additive `broker_trading_symbol` field (default `None`); `make_trade_decision` populates it from the confirmed option
- `scanner.py` — `CONFIG` gained `DRY_RUN` (default `True`), `ORDER_TYPE`, `ORDER_PRODUCT`, `ORDER_VALIDITY`, `PENDING_EXIT_STORE_PATH`
- `.gitignore` — added `pending_exits.json` (runtime state, not source)

**Tests:**
- `test_backtest_data.py`, `test_backtest.py`, `test_execution.py` — all new, 50 tests total
- Full suite re-run after every change; 271/271 passing throughout, no regressions to the 221 pre-existing tests

## Next Planned Phase

**Wire `backtest.py` into an actual multi-week run, and wire `execution.py` into `main.py` (dry-run logging as a new Step 6).** Then, separately: Phase 8 (Live Order Placement — an explicit, later decision to flip `DRY_RUN` off) and Phase 9 (Full Persistence — a queryable audit trail, beyond backtest CSVs and the minimal `PendingExitStore`). See [ROADMAP.md](ROADMAP.md).

## Outstanding TODOs

- Run `backtest.py` against a real historical date range and hand-verify a sample of individual trade records
- Wire `execution.py` into `main.py` as a dry-run logging step after Phase 5
- Live-verify the full pipeline end-to-end on an actual trading day
- Decide the fate of the legacy Phase 2 scanner in `scanner.py` (keep as an alternate mode, or remove) — still undecided, still orphaned, still has the latent `LOOKBACK_DAYS = 1` incompatibility with Phase 2's own 55-candle minimum if ever re-invoked
- Specify portfolio-level exposure limits, if wanted, beyond the per-trade/daily-pool capital caps already implemented
- Add a full persistence/audit layer for scan results, trade decisions, and (eventually) executed trades
- **Rotate the Groww credential** that was found hardcoded in `scripts/setup_integration_tests.bat` in an earlier session — precautionary, since the file was never pushed but its full exposure history outside git isn't known

## Recently Completed Work (this session)

1. **Built the Backtesting Engine** (`backtest.py`, `backtest_data.py`) after confirming live that Groww's historical-candle API supports real FNO option OHLCV + open interest back to 2020 — previously an open question.
2. **Built the Execution Engine, dry-run only** (`execution.py`) — no order-placing code path is reachable without an explicit `DRY_RUN=False` override.
3. **Found and fixed a real gap**: the confirmed-option pipeline never captured Groww's actual exchange `trading_symbol`, only a synthesized display string that `place_order` would not recognize. Fixed by threading a new `broker_trading_symbol` field through `option_confirmation.py` → `trade_decision.py` → `execution.py`.
4. **Added `as_of` replay support** to every Phase 3/4 function that previously hardcoded `datetime.now()`, and an injectable `chain_fetcher` to `confirm_option_trade` — both additive, backward-compatible changes with zero impact on existing live behavior or tests.
5. **50 new tests added; full suite (271) stays green.**

## Current Implementation Status (at a glance)

| | Implemented | In Progress | Planned |
|---|:---:|:---:|:---:|
| Auth / connectivity | ✅ | | |
| F&O universe (filtered) | ✅ | | |
| Phase 2 (legacy scanner) | ✅ (orphaned, decision pending) | | |
| Phase 3 (spot qualification) | ✅ | | |
| Phase 4 (option confirmation) | ✅ (wired) | | |
| Phase 5 (trade decision: capital allocation + exit rule) | ✅ (wired) | | |
| Phase 6 (backtesting engine) | ✅ (standalone, not wired into `main.py`) | | |
| Phase 7 (execution engine, dry-run) | ✅ (standalone, not wired into `main.py`) | | |
| Full live trading-day validation | | 🔶 | |
| Live order placement (`DRY_RUN=False`) | | | 🔷 |
| Portfolio-level exposure limits | | | 🔷 |
| Full persistence / audit trail | | | 🔷 |
| Scheduler | | | 🔷 |

---
*Cross-references: [AI_CONTEXT.md](AI_CONTEXT.md) · [ARCHITECTURE.md](ARCHITECTURE.md) · [PRD.md](PRD.md) · [ROADMAP.md](ROADMAP.md) · [CHANGELOG.md](CHANGELOG.md).*
