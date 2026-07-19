# Changelog — BTST Sniper

All notable changes to this project are recorded here. Format loosely follows [Keep a Changelog](https://keepachangelog.com/); dates are commit dates from `git log`. Entries above the `Unreleased` line reflect work done in the current session that has **not yet been committed** as of this writing — see [PROJECT_STATUS.md](PROJECT_STATUS.md) for the live working-tree state.

---

## [Unreleased] — Lot-size-aware position sizing (Phase 5 revision)

Raised by the user after inspecting the first real backtest's output: a RELIANCE trade showed quantity 609 against a real exchange lot size of 500 -- not a multiple of the lot size, and not an order any exchange could actually execute.

### Fixed
- **Position sizing was equities-shaped, not options-shaped.** `trade_decision.make_trade_decision` sized every trade as `quantity = floor(allocated_capital / ask)` -- the correct formula for buying shares, where any integer quantity is valid, but wrong for exchange-traded options, which only execute in multiples of a fixed, exchange-defined lot size. This was a known, explicitly documented gap (PRD.md §8 originally said lot-size-aware sizing was "out of scope" for Phase 5, deferred to a future execution layer) that fell through the seam when Phase 7 (Execution Engine) was built and wired in without ever actually closing it -- `execution.py` passes `decision.quantity` straight into the order payload with no lot-size awareness of its own either.
  - **Fix**: `option_confirmation.get_lot_size` looks up the real exchange lot size live via `client.get_instrument_by_groww_symbol` (verified live 2026-07-19: this returns a `lot_size` field, e.g. `'500'` for RELIANCE, keyed by the same `groww_symbol` format `get_contracts` already uses -- so one lookup mechanism serves both the live and backtest-replay paths). `confirm_option_trade` now attaches this as `lot_size` on its returned dict.
  - `trade_decision.make_trade_decision` now sizes every trade as `quantity = lot_size * CONFIG['LOTS_PER_TRADE']` (new config key, default `1`). `CONFIG['MAX_CAPITAL_PER_TRADE']` is now a ceiling, not a spend target: if the configured lot count would cost more than the ceiling, or no valid lot size could be resolved, the candidate is rejected outright -- never partially filled, never silently downsized to fewer lots. `allocated_capital` now records the real spend (`ask * lot_size * lots`), not the full ceiling.
  - `build_fno_contract_symbol` moved from `backtest_data.py` to `option_confirmation.py` (re-exported from its old location for compatibility) so both the live and backtest code paths can build the `groww_symbol` needed for the lot-size lookup without a circular import.
  - `TradeDecision` gained two additive fields: `lot_size` and `lots`.
  - Added `TestGetLotSize` (5 tests), `TestBuildFnoContractSymbol` (2 tests, in `test_option_confirmation.py`), and `TestLotSizeAwareSizing` (8 tests, in `test_trade_decision.py`) -- including a direct regression test reproducing the reported RELIANCE scenario.

## [0.3.2] — Excel export for backtest reports — 2026-07-19
**Commit:** `f14f020`

### Added
- `backtest.write_backtest_report_excel` -- a Summary + Trades two-sheet `.xlsx` export mirroring the existing CSV writer, for opening a backtest report directly in Excel. Added `openpyxl` to `pyproject.toml` dependencies.
- Saved the first real backtest run (2026-07-06 to 2026-07-17, 37 symbols) into `backtest_results/` as both CSV and `.xlsx`, since it previously only existed in an ephemeral scratch directory.

## [0.3.1] — Two critical bugs found and fixed via a real backtest run — 2026-07-19
**Commit:** `4605703`

Both of these were found by actually running `backtest.py` against real historical data and refusing to accept "zero trades" at face value -- see [PROJECT_STATUS.md](PROJECT_STATUS.md) for the narrative.

### Fixed
- **Bug 1 -- wrong expiry, live-path-affecting**: `option_confirmation.get_next_weekly_expiry()` computed a date that matched no real expiry at all, for any individual-stock option, ever. It hardcoded "next Thursday" via weekday arithmetic. Verified live that RELIANCE's real 2026 expiries fall monthly, on the **last Tuesday** (e.g. `2026-07-28`), never on a Thursday. `get_next_weekly_expiry('2026-07-06')` returned `2026-07-09` — not a real expiry for any stock. **This bug was not backtest-only — it affects the already-live, already-wired-into-`main.py` Phase 4 path**: any live run would have requested an option chain for a nonexistent expiry date for essentially every individual-stock candidate, meaning Phase 4 has likely never been able to confirm a real stock option on an actual trading day since it was wired in.
  - **Fix**: replaced the hardcoded date-arithmetic function with `get_next_expiry(client, exchange, underlying, as_of)`, which looks up the underlying's real listed expiries live via `client.get_expiries` (which, unlike `get_contracts`, returns a full year's expiries including ones already past relative to the real wall clock) and picks the earliest one on or after `as_of`. Also fixed `get_option_chain_for_symbol`'s own no-expiry-given fallback, which had the same bug. Added `TestGetNextExpiry` (5 tests).
- **Bug 2 -- backtest-only, self-inflicted**: after fixing Bug 1, the backtest *still* produced zero trades with no visible rejection reason (Phase 4's later gates log at `INFO`, invisible at the default `WARNING` log level). A targeted single-day diagnostic traced it to `backtest_data.get_historical_option_snapshot` setting `bidPrice == askPrice` (both the historical close) for every reconstructed strike — but `option_confirmation.validate_spread` requires `ask > bid` **strictly**, so every reconstructed strike failed that precondition before its spread *percentage*, OI, or volume was ever considered. This silently zeroed every possible backtest trade regardless of the real strategy's edge.
  - **Fix**: `get_historical_option_snapshot` now sets `askPrice` to a negligible 0.01% above `bidPrice` (both still the historical close) — enough to satisfy the strict inequality without fabricating a real spread number. Verified via the same single-day diagnostic: a previously-blocked `ULTRACEMCO CALL` on 2026-07-15 now confirms for real, while a genuinely-misaligned `LT PUT` on the same day correctly still gets rejected on a real strategy rule (indicator alignment), not a bug.
- **A separate, real (not a bug) limitation also surfaced during this investigation**: `get_contracts` only enumerates currently-tradeable, not-yet-expired contracts. A backtest whose *correct* expiry (from the fixed `get_next_expiry`) has itself already passed relative to the real wall clock still cannot have its option chain reconstructed. This means `backtest.py` can currently only fully reconstruct trades back to the start of the *currently-listed* expiry cycle; deeper historical ranges need a different reconstruction strategy. Documented in `backtest.py`'s module docstring; not yet solved.
- `PRD.md` §5 and §10 updated to remove the "weekly Thursday expiry" claim and describe the corrected, live-verified lookup.

## [0.3.0] — Phase 6: Backtesting Engine + Phase 7: Execution Engine, dry-run only — 2026-07-19
**Commits:** `4c22dd0`, `5c2d44e`

### Added
- **Phase 6 — Backtesting Engine** (`backtest.py`, `backtest_data.py`): replays the exact same Phase 3/4/5 rule logic (sentiment, screening, spot validation, option confirmation, Trade Decision Engine) against real historical Groww data for a range of past trading days, then measures each approved `TradeDecision`'s actual outcome at its computed exit window.
  - Confirmed live (2026-07-19) that `get_historical_candles` returns real historical OHLCV **and open interest** for FNO option contracts (not just equities), back to 2020, with documented per-request duration caps (30/90/180 days by interval) — `fetch_historical_candles_chunked` auto-chunks around these.
  - `get_historical_option_snapshot` reconstructs an option-chain-shaped snapshot for a past date via `get_contracts` + per-contract historical FNO candles, since `get_option_chain` itself has no historical mode. Real historical bid/ask does not exist anywhere in the API — both `bidPrice`/`askPrice` are set to the historical close, and **the live spread gate is not enforced in backtest mode** (approved decision); only the real OI/volume liquidity gates are.
  - **Every backtest report states prominently that Stage B (manual news verification) is skipped** — it cannot be automated. Results show whether the technical rules alone would have signaled a trade, not whether a trader would also have approved it.
  - `sentiment.get_nifty_sentiment`, `intraday_screening.get_top_gainers_losers`, `spot_validation.get_previous_day_high_low`/`get_intraday_rsi_and_wicks`/`validate_spot_chart`, and `option_confirmation.confirm_option_trade` all gained an optional `as_of` parameter (backward-compatible, defaults to `datetime.now()`) so they can replay a past date. `confirm_option_trade` also gained an optional `chain_fetcher` injection point (same dependency-injection pattern as Phase 5's `CapitalAllocator`/`DecisionStore`) so backtesting can supply a historical chain reconstruction instead of the live option-chain fetch.
  - Added `test_backtest_data.py` (13 tests) and `test_backtest.py` (18 tests).
- **Phase 7 — Execution Engine, dry-run only** (`execution.py`): builds the exact `place_order` payload an approved `TradeDecision` would require and logs it — **no version of this code calls `place_order` unless `config['DRY_RUN']` is explicitly set to `False`**, which is a deliberate, separate future decision, not part of this build.
  - Uses `PRODUCT_NRML`, never `PRODUCT_MIS` — MIS auto-squares-off intraday, which would silently defeat BTST's entire overnight-hold premise.
  - Found and fixed a real gap while building this: the confirmed-option pipeline never captured Groww's actual exchange `trading_symbol` (e.g. `RELIANCE26JUL1330CE`), only a synthesized display string (`RELIANCE-28JUL2026-1330CE`) that `place_order` would not recognize. `option_confirmation.select_near_itm_strikes`/`confirm_option_trade` now capture the real field as `broker_trading_symbol`, threaded through as a new (additive, default-`None`) field on `trade_decision.TradeDecision`. `execution.py` refuses to build an order for a decision missing this field, rather than guessing.
  - `PendingExitStore` (JSON-file-backed) persists just enough state per entry (contract, quantity, exit window/deadline) to survive a process restart between the entry day and next morning's scheduled exit; `run_pending_exits` is the scheduler entry point.
  - Added `test_execution.py` (19 tests).
- `scanner.py` `CONFIG` gained Phase 7 keys: `DRY_RUN` (default `True`), `ORDER_TYPE`, `ORDER_PRODUCT`, `ORDER_VALIDITY`, `PENDING_EXIT_STORE_PATH`.
- Wired `execution.py` into `main.py` as Step 6: every approved `TradeDecision` now goes through `execute_entry` (dry-run logged) and is recorded in `PendingExitStore`.

### Fixed
- Corrected this file's own record-keeping: the "Repository hygiene" entry below was still labeled `[Unreleased]` after it had actually been committed as `a99bcb6`/`bc575f4` on 2026-07-19 — relabeled with the real commit hashes.

## [0.2.0] — Repository hygiene: universe filter fix, secret leak fix, cleanup — 2026-07-19
**Commits:** `a99bcb6`, `bc575f4`

### Fixed
- **Universe quality**: `universe.py`'s F&O extraction now cross-references the NSE CASH segment for a real `'EQ'` listing, excluding index underlyings (NIFTY, BANKNIFTY, FINNIFTY, ...) and placeholder/test instruments (e.g. `011NSETEST`) that could never produce valid equity OHLCV. Verified live: filtered universe went from 233 to 210 symbols, with all known junk confirmed excluded and real stocks (e.g. RELIANCE) confirmed retained.
- **Last 2 cosmetic test failures**, fixed: `test_option_confirmation.py::test_call_confirmation_bullish`/`test_put_confirmation_bearish` expected `"Bullish"`/`"Bearish"` substrings; updated to assert the actual, correct message text (`"CALL/PUT alignment confirmed"`). The suite is fully green for the first time (221/221).
- **Silent live-API-call bug in the test suite**: `test_option_chain_correct.py` and `test_option_chain_final.py` (leftover exploration scripts, zero real test items) and `test_symbol_formats.py` (an unmocked, unconditional live network call) were all being collected by pytest's default glob. Renamed and moved to `scripts/` (`explore_option_chain_correct.py`, `explore_option_chain_final.py`, `explore_symbol_formats.py`) — none of them are collected or executed by `pytest` anymore.
- **Regression from the universe filter change**: `test_groww_connection.py::test_extracts_unique_nse_fno_underlyings` used a fixture with no matching CASH `'EQ'` record; updated the fixture to match the new, correct filter behavior.

### Security
- **Found and fixed a real credential leak**: `setup_integration_tests.bat` had a live Groww access token and API secret hardcoded directly into its `set /p` prompt strings (apparently pasted in by mistake instead of example placeholder text). Verified via git history that this file was **never committed or pushed** — it sat untracked in the working directory all session. Sanitized to generic prompts before being added to git. **Recommend rotating this credential as a precaution** regardless, since its exposure outside this repository isn't fully known.

### Changed (repository hygiene)
- Moved 10 debug/exploration scripts into `scripts/` (`debug_fetch_ohlcv.py`, `discover_option_methods.py`, `explore_option_chain.py`, `find_available_options.py`, `inspect_option_response.py`, `inspect_instruments.py`, `simple_api_test.py`, plus the 3 renamed files above), fixing each script's `sys.path` setup for its new location; added `scripts/README.md`.
- Moved 13 historical status docs into `docs/archive/` (`FINAL_VERIFICATION.md`, `PHASE3_IMPLEMENTATION_COMPLETE.md`, `SYMBOL_INVESTIGATION_RESULTS.md`, `GROWW_AUTH_INVESTIGATION.md`, `INTEGRATION_TESTING.md`, `PHASE3_PHASE4_HANDOFF_INTERFACE.md`, `PHASE3_PHASE4_INTEGRATION_COMPLETE.md`, `PHASE4_API_EXPLORATION_RESULTS.md`, `PHASE4_CORE_MODULES_COMPLETE.md`, `PHASE4_IMPLEMENTATION_CHECKLIST.md`, `PHASE4_INTEGRATION_TESTING_COMPLETE.md`, `PHASE4_STATUS_REPORT.md`, `QUICK_INTEGRATION_TEST_RESULTS.md`); added `docs/archive/README.md` explaining these are superseded and their completion claims aren't verified.
- Added `.coverage` to `.gitignore`; removed the stray tracked-in-working-tree file.
- Rewrote `README.md` to describe the actual current (Phase 3→4→5) workflow instead of the legacy Phase 2 one.
- Synced `ARCHITECTURE.md`, `PROJECT_STATUS.md`, and `ROADMAP.md` to reflect Phase 4/5 being wired and live, and reconciled the phase numbering across all docs (Phase 5 = Trade Decision Engine, consistently).

### Added
- `test_universe.py` (new, 11 tests) — `universe.py` had zero prior test coverage.

## [0.1.0] — Phase 5: Trade Decision Engine — 2026-07-19
**Commit:** `f79845b`

- Added `trade_decision.py`: `TradeDecision` (standardized frozen dataclass), `CapitalAllocator`/`FixedAmountAllocator` (approved fixed-₹20,000-per-trade rule with optional shared daily pool), `DecisionStore`/`InMemoryDecisionStore` (duplicate-trade prevention + pool tracking), `make_trade_decision()` (pure function, no client/broker dependency, reusable for future backtesting).
- Added the approved time-based exit rule (`PRD.md` §7, the strategy's Step 5 "The Exit Plan"): every eligible decision carries a 09:15–09:18 exit window with a 09:20 deadline for the next trading day, computed via `next_trading_day()` (weekends skipped; NSE holidays not modeled, a documented limitation).
- Wired into `main.py` as Step 5, immediately after Option Confirmation.
- `PRD.md` §7 and §8 updated from "not implemented, not specified" to approved, specified rules. `scanner.py` CONFIG gained `MAX_CAPITAL_PER_TRADE` and `TOTAL_CAPITAL`.
- Added `test_trade_decision.py` (32 tests).

## [0.1.0] — Wire Phase 4 (Option Confirmation Engine) into main.py — 2026-07-19
**Commit:** `68fab7a`

- Added `hull_suite.py`, `supertrend.py`, `option_confirmation.py` to the repository (previously untracked, isolated).
- `main.py` gained Step 4: Option Confirmation — every spot-qualified candidate is now run through `confirm_option_trade`.
- `spot_validation.validate_spot_chart` extended to return the spot price and 5-min closes/highs/lows it already fetched, so Phase 4 reuses that data instead of a second live fetch.
- Added `test_option_confirmation.py`, `test_phase3_to_phase4_handoff.py`.

## [0.1.0] — Fix live Groww API rejections in Phase 3 data collection — 2026-07-19
**Commit:** `f5044d0`

- Fixed `candle_interval='5min'` (rejected outright by the live API) → `GrowwAPI.CANDLE_INTERVAL_MIN_5`, across `sentiment.py`, `intraday_screening.py`, `spot_validation.py`.
- Fixed `sentiment.py`'s Nifty50 symbol: `'NSE-NIFTY50'` (does not resolve) → `'NSE-NIFTY'` (verified against the live instrument list).
- Added regression-guard tests asserting exact API call arguments; added `test_intraday_screening.py`, `test_spot_validation.py` (previously zero coverage for either module).

## [0.1.0] — Add permanent AI context documentation set — 2026-07-19
**Commit:** `f63baa4`

- Added `AI_CONTEXT.md`, `PROJECT_STATUS.md`, `PRD.md`, `ARCHITECTURE.md`, `ROADMAP.md`, `CHANGELOG.md` (this file), `CONTRIBUTING_AI.md`.

## [0.1.0] — Phase 3: Spot Qualification Engine — 2026-07-19
**Commit:** `6c19e96`

- Added `sentiment.py` (Nifty50 BULLISH/BEARISH/NEUTRAL detection), `intraday_screening.py` (top-5 gainer/loser ranking), `spot_validation.py` (previous-day breakout, RSI, wick rejection), `indicators.py` (RSI, wick % primitives).
- Rewrote `main.py` to orchestrate the new Phase 3 workflow (superseding the Phase 2 call path).
- Added `test_sentiment.py`.

## Phase 3: Complete authentication system and V2 candle format integration — 2026-07-19
**Commit:** `469ebb1`

- `groww_connection.py`: added TOTP-based access-token exchange, cached-token server-side validation probe, dual API-key/access-token fallback strategy.
- Adapted OHLCV parsing to Groww's V2 candle format (list-of-lists, `open`/`open_interest` nullable).

## Phase 3: Historical Market Data Integration — Real Groww API Implementation — 2026-07-18
**Commit:** `1ce3fe1`

- Replaced placeholder/mock OHLCV fetching with real `client.get_historical_candles` integration in `scanner.py`.
- Added defensive response validation (`isinstance` checks, per-candle error skipping) to `fetch_ohlcv`.

## Phase 2: Implement BTST Scanner with 6-Rule Evaluation Engine — 2026-07-18
**Commit:** `05c0655`

- Added `scanner.py`: `CONFIG` dict, SMA/ATR calculation, 6-rule evaluation engine (`evaluate_rules`), result building and console table formatting (`format_output`).
- Added `universe.py`: NSE F&O underlying universe extraction.
- Added `test_scanner.py`, `test_groww_connection.py`.

## Initial BTST Sniper project — 2026-07-18
**Commit:** `1bfe60c`

- Initial repository scaffold: `groww_connection.py`, `pyproject.toml`, `.env.example`, `README.md`.

---
*Cross-references: [PROJECT_STATUS.md](PROJECT_STATUS.md) (current state) · [ROADMAP.md](ROADMAP.md) (what's next) · [ARCHITECTURE.md](ARCHITECTURE.md) (what exists now).*
