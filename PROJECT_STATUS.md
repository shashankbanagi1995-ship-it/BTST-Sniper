# Project Status — BTST Sniper

**Last verified:** 2026-07-19 · **Verified by:** direct code review + live Groww API testing + full test suite run

> This document is a snapshot, not a guarantee. Re-verify any load-bearing claim before relying on it — see [AI_CONTEXT.md](AI_CONTEXT.md) §4 for why this project specifically requires that discipline.

---

## Current Version

**0.1.0** (per `pyproject.toml`). No formal releases/tags exist yet — see [ROADMAP.md](ROADMAP.md) for the proposed versioning scheme going forward.

## Current Phase

**Phase 7 (Execution Engine, dry-run only) — built and wired into `main.py`.** Phase 3 (Spot Qualification), Phase 4 (Option Confirmation), Phase 5 (Trade Decision Engine), and Phase 7 (Execution Engine, dry-run only, as Step 6) are all implemented and connected end-to-end in `main.py`. Phase 6 (Backtesting Engine) is implemented and has now been **run for real** against live historical data (see Verification below) — it is invoked separately (`backtest.run_backtest(...)`), not from `main.py`, since replaying history isn't part of a live day's run.

## Verification: Real Backtest Runs

`backtest.py` was run twice against real Groww historical data over the same window: 37 liquid NSE F&O symbols, 2026-07-06 to 2026-07-17 (10 trading days).

**Run 1 (pre lot-size fix)**: surfaced and led to fixing two real bugs (wrong expiry, spread-gate epsilon — see Critical Bugs below) before producing 15 trades, 42.9% win rate, total P&L −₹7,876.26. Every quantity matched the ₹20,000 cap arithmetically but was itself wrong — a raw `floor(capital / ask)` share-style count with no lot awareness (e.g. RELIANCE quantity 609, not a multiple of the real 500 lot size).

**Run 2 (post lot-size fix, current)**: same window and symbol list, re-run after fixing Bug 3 (see Critical Bugs below).
- **12 trades taken, 4 wins / 7 losses (1 unresolved — no exit data available), 36.4% win rate, total P&L −₹5,593.98.**
- Every quantity is now a clean multiple of its contract's real exchange lot size (e.g. RELIANCE 500, MARUTI 50, ITC 1725) — verified by hand against each row in `backtest_results/backtest_2026-07-06_to_2026-07-17.csv`.
- **Trade count dropped from 15 to 12**: ADANIENT PUT, AXISBANK CALL, and JSWSTEEL CALL — all approved in Run 1 — are now correctly rejected, because one real lot of those contracts costs more than the ₹20,000 ceiling. Run 1's floor-based sizing was silently hiding this by fitting *some* (non-lot) quantity under the cap regardless of the real lot economics.

**Both runs are pipeline-correctness verifications, not strategy performance verdicts** — 10 days and 37 (out of ~210) symbols is far too small a sample to conclude anything about the strategy's real edge, and the P&L/win-rate changed materially between runs purely from a sizing-correctness fix, not a strategy change. A larger, longer, full-universe run is still needed before drawing any conclusion about profitability.

Full report: `backtest_results/backtest_2026-07-06_to_2026-07-17.csv`/`.xlsx` (written by `write_backtest_report_csv`/`write_backtest_report_excel`, reflects Run 2) and the console report from `format_backtest_report`.

## Overall Completion %

| Layer | Completion | Note |
|---|---:|---|
| Connectivity & data access (auth, universe, OHLCV) | 100% | Live-verified; universe extraction excludes non-equity/placeholder underlyings |
| Phase 3 — Spot Qualification Engine | 100% implemented, live-verified through Step 1 | Full trading-day run still unverified end-to-end (see Blockers) |
| Phase 4 — Option Confirmation Engine | 100% implemented **and wired into `main.py`** | Live-verified via mocked dry run; not yet exercised on a real trading day |
| Phase 5 — Trade Decision Engine | 100% implemented **and wired into `main.py`** | Capital allocation and exit-window rules approved and specified in `PRD.md` |
| Phase 6 — Backtesting Engine | 100% implemented, unit-tested, **run for real** (see Verification above) | Only reconstructs back to the start of the currently-listed expiry cycle (a real `get_contracts` limitation, see Blockers) |
| Phase 7 — Execution Engine (dry-run) | 100% implemented, unit-tested, **wired into `main.py`** | Dry-run only; live order placement (`DRY_RUN=False`) is a deliberate separate future decision |
| Risk management beyond capital allocation (stop-loss/target — N/A by design, portfolio exposure) | 0% (portfolio exposure only; SL/target is intentionally absent, not missing — see `PRD.md` §7) | Not designed, not specified |
| Persistence / audit trail | ~15% | Backtest runs write a CSV report; `execution.PendingExitStore` persists minimal restart-survival state only — no queryable audit trail exists |
| **Approximate overall (spot-to-order-log pipeline)** | **~92%** | The full decision + dry-run order-logging pipeline exists end-to-end and has produced a real, verified backtest result; what remains is a real live trading-day validation and (separately, later) flipping live order placement on |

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
- **Trade Decision Engine (`trade_decision.py`)** — duplicate-trade prevention, lot-size-aware capital allocation (whole `CONFIG['LOTS_PER_TRADE']` lots, default 1, against a ₹20,000/trade ceiling, optional shared daily pool), and the approved time-based exit rule (09:15–09:18, deadline 09:20, next trading day, unconditional on P&L, no price-based SL/target) — **wired into `main.py`**
- **Backtesting Engine (`backtest.py`, `backtest_data.py`)** — replays Stages A/C/D + the Trade Decision Engine against real historical Groww data (confirmed live: historical FNO option OHLCV + open interest exists back to 2020, chunked around per-request duration caps), producing a per-trade P&L report; explicitly skips the manual news gate and does not enforce the bid/ask spread gate (no real historical bid/ask data exists) — both documented prominently in every report
- **Execution Engine (`execution.py`), dry-run only** — builds the exact `place_order` payload (`PRODUCT_NRML`, real `broker_trading_symbol`) an approved `TradeDecision` requires and logs it; never calls `place_order` unless `DRY_RUN` is explicitly `False`; `PendingExitStore` persists just enough state to survive a restart between entry and next-morning exit

## Current Blockers

1. **No full live end-to-end run has been observed on an actual trading day.** All verification to date has been either live-but-partial (auth/universe/sentiment-call-shape confirmed live) or full-pipeline-but-mocked (a complete dry run of Phase 3→4→5 with simulated Groww responses). The 2026-07-19 live check necessarily stopped at "no candles for today" because that date is a Sunday.
2. **`get_contracts` cannot enumerate an expiry that has already expired relative to the real wall clock** (verified live, 2026-07-19) — only `get_option_chain`'s live snapshot and `get_expiries`'s date list work for past-relative dates; contract enumeration does not. This means `backtest.py` can currently only fully reconstruct trades back to the start of the *currently-listed* expiry cycle; deeper historical ranges need a different reconstruction strategy (not yet built).
3. **Legacy Phase 2 scanner's disposition is undecided** (keep as an explicit alternate mode vs. remove) — flagged, not resolved, since this is a product decision, not a cleanup call to make unilaterally.

## Critical Bugs Found and Fixed This Session

1 and 2 were found the same way: running `backtest.py` for real and refusing to accept a "zero trades" result without understanding why. Bug 3 was found by the user inspecting the backtest's real output and questioning a quantity that didn't match a known real-world constraint.

1. **Wrong expiry, live-path-affecting**: `option_confirmation.get_next_weekly_expiry()` computed a date that matched no real expiry, ever, for any individual-stock option — it hardcoded "next Thursday" via weekday arithmetic. Verified live: RELIANCE's real 2026 expiries fall monthly on the last **Tuesday** (e.g. `2026-07-28`), never a Thursday. **This bug was not backtest-only — it affects the already-live, already-wired-into-`main.py` Phase 4 path**, meaning Phase 4 has likely never been able to confirm a real individual-stock option on an actual trading day. Fixed by replacing the hardcoded date math with `get_next_expiry(client, exchange, underlying, as_of)`, a live lookup via `client.get_expiries`.
2. **Self-inflicted backtest-only bug**: after fixing #1, the backtest still produced zero trades with no visible reason (Phase 4's later-stage rejections log at `INFO`, invisible at the default logging level). A targeted single-symbol/single-day diagnostic found it: `get_historical_option_snapshot` set `bidPrice == askPrice`, but `validate_spread` requires `ask > bid` strictly — every reconstructed strike failed that check before OI/volume/spread-percentage was ever considered, guaranteeing zero trades regardless of any real edge. Fixed with a negligible 0.01% synthetic ask-over-bid epsilon. Verified fixed: a previously-blocked `ULTRACEMCO CALL` (2026-07-15) now confirms for real, while a genuinely-misaligned `LT PUT` the same day still correctly rejects on indicator alignment — a real rule, not a bug.
3. **Equities-shaped position sizing, live-path-affecting (found 2026-07-19)**: `trade_decision.make_trade_decision` sized every trade as `quantity = floor(allocated_capital / ask)` — correct for buying shares, but options only execute in multiples of a fixed exchange lot size. This produced a RELIANCE quantity of 609 (real lot size 500) in the first backtest run — a quantity no exchange could actually accept. This was a known, documented gap (PRD.md §8 explicitly deferred lot-size-aware sizing to a "future execution layer") that fell through the seam when Phase 7 was built without ever actually closing it. **Fixed**: `option_confirmation.get_lot_size` looks up the real lot size live via `client.get_instrument_by_groww_symbol` (same `groww_symbol` keying as `get_contracts`, so it works for both the live and backtest paths); `make_trade_decision` now sizes every trade as whole `CONFIG['LOTS_PER_TRADE']` lots (default 1), rejecting outright — never partially filling or downsizing — when even the configured lot count can't be afforded under `MAX_CAPITAL_PER_TRADE`.

See [CHANGELOG.md](CHANGELOG.md) for full detail on all three.

## Current Test Status

**292 tests, 292 passing, 0 failing** (`python -m pytest -q`, ~30-50s). Up from 221 at the start of this session — 50 new tests for the Backtesting Engine (`test_backtest_data.py`: 14, `test_backtest.py`: 18) and the Execution Engine (`test_execution.py`: 19), plus regression tests from the three bug fixes above (`TestGetNextExpiry`: 5, spread-epsilon: 1, lot-size sizing: `TestGetLotSize` 5 + `TestBuildFnoContractSymbol` 2 + `TestLotSizeAwareSizing` 8), plus 1 for the Excel export round-trip.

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
- `test_backtest_data.py`, `test_backtest.py`, `test_execution.py` — all new, 51 tests total (including the spread-epsilon regression test)
- `TestGetNextExpiry` (5 tests) added to `test_option_confirmation.py` for the expiry-lookup fix
- Full suite re-run after every change; 277/277 passing throughout, no regressions to the 221 pre-existing tests

## Next Planned Phase

**A larger, longer, full-universe backtest run**, now that the pipeline is verified correct on a small sample, followed by Phase 8 (Live Order Placement — an explicit, later decision to flip `DRY_RUN` off) and Phase 9 (Full Persistence — a queryable audit trail, beyond backtest CSVs and the minimal `PendingExitStore`). See [ROADMAP.md](ROADMAP.md).

## Outstanding TODOs

- Run `backtest.py` against a longer date range and/or the full ~210-symbol universe for a statistically meaningful edge assessment (the 10-day/37-symbol run was a correctness check, not a performance verdict)
- Solve the `get_contracts`-can't-enumerate-expired-expiries limitation if backtesting further back than the current expiry cycle is wanted
- Live-verify the full pipeline end-to-end on an actual trading day
- Decide the fate of the legacy Phase 2 scanner in `scanner.py` (keep as an alternate mode, or remove) — still undecided, still orphaned, still has the latent `LOOKBACK_DAYS = 1` incompatibility with Phase 2's own 55-candle minimum if ever re-invoked
- Specify portfolio-level exposure limits, if wanted, beyond the per-trade/daily-pool capital caps already implemented
- Add a full persistence/audit layer for scan results, trade decisions, and (eventually) executed trades
- **Rotate the Groww credential** that was found hardcoded in `scripts/setup_integration_tests.bat` in an earlier session — precautionary, since the file was never pushed but its full exposure history outside git isn't known

## Recently Completed Work (this session)

1. **Built the Backtesting Engine** (`backtest.py`, `backtest_data.py`) after confirming live that Groww's historical-candle API supports real FNO option OHLCV + open interest back to 2020 — previously an open question.
2. **Built the Execution Engine, dry-run only** (`execution.py`) — no order-placing code path is reachable without an explicit `DRY_RUN=False` override — and wired it into `main.py` as Step 6.
3. **Found and fixed a real gap**: the confirmed-option pipeline never captured Groww's actual exchange `trading_symbol`, only a synthesized display string that `place_order` would not recognize. Fixed by threading a new `broker_trading_symbol` field through `option_confirmation.py` → `trade_decision.py` → `execution.py`.
4. **Added `as_of` replay support** to every Phase 3/4 function that previously hardcoded `datetime.now()`, and an injectable `chain_fetcher` to `confirm_option_trade` — both additive, backward-compatible changes with zero impact on existing live behavior or tests.
5. **Ran a real backtest and found two more real bugs before trusting the result**: the wrong-expiry bug (also affecting the live path) and the bid==ask spread-gate bug (backtest-only) — see Critical Bugs above. Fixed both, then got a genuine, verified 15-trade result.
6. **56 new tests added; full suite (277) stays green.**

## Current Implementation Status (at a glance)

| | Implemented | In Progress | Planned |
|---|:---:|:---:|:---:|
| Auth / connectivity | ✅ | | |
| F&O universe (filtered) | ✅ | | |
| Phase 2 (legacy scanner) | ✅ (orphaned, decision pending) | | |
| Phase 3 (spot qualification) | ✅ | | |
| Phase 4 (option confirmation) | ✅ (wired) | | |
| Phase 5 (trade decision: capital allocation + exit rule) | ✅ (wired) | | |
| Phase 6 (backtesting engine) | ✅ (run for real, standalone) | | |
| Phase 7 (execution engine, dry-run) | ✅ (wired into `main.py`) | | |
| Full live trading-day validation | | 🔶 | |
| Live order placement (`DRY_RUN=False`) | | | 🔷 |
| Portfolio-level exposure limits | | | 🔷 |
| Full persistence / audit trail | | | 🔷 |
| Scheduler | | | 🔷 |

---
*Cross-references: [AI_CONTEXT.md](AI_CONTEXT.md) · [ARCHITECTURE.md](ARCHITECTURE.md) · [PRD.md](PRD.md) · [ROADMAP.md](ROADMAP.md) · [CHANGELOG.md](CHANGELOG.md).*
