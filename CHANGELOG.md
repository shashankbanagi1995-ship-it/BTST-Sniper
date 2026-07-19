# Changelog — BTST Sniper

All notable changes to this project are recorded here. Format loosely follows [Keep a Changelog](https://keepachangelog.com/); dates are commit dates from `git log`. Entries above the `Unreleased` line reflect work done in the current session that has **not yet been committed** as of this writing — see [PROJECT_STATUS.md](PROJECT_STATUS.md) for the live working-tree state.

---

## [Unreleased] — 2026-07-19

### Fixed
- **Live API data-collection bug (critical):** `sentiment.py`, `intraday_screening.py`, and `spot_validation.py` all called `client.get_historical_candles(..., candle_interval='5min')`. Groww's live API rejects this value outright (`GrowwAPIException: Not able to recognize candle_interval, having value 5min`). Confirmed by direct live-API testing, then fixed by switching all three call sites to `GrowwAPI.CANDLE_INTERVAL_MIN_5`. Before the fix, running `main.py` crashed immediately on Step 1 (sentiment detection) on every invocation, regardless of market hours.
- **Wrong Nifty50 index symbol:** `sentiment.py` requested `groww_symbol='NSE-NIFTY50'`, which does not resolve to any real Groww instrument (confirmed by a live query returning zero candles over a valid multi-week window). Corrected to `'NSE-NIFTY'` after cross-referencing Groww's live instrument list (`trading_symbol='NIFTY'`, `instrument_type='IDX'`). Verified the fix returns real intraday data (76 five-minute candles, sane index price levels).
- **Standardized** the remaining daily-candle call in `spot_validation.py` from the hand-typed string `'1day'` to `GrowwAPI.CANDLE_INTERVAL_DAY` for consistency — this one happened to already be correct, but the change removes the last hand-typed interval string from the active pipeline.
- **SuperTrend test-fixture bug:** `test_option_confirmation.py::TestSuperTrend::test_supertrend_uptrend` used only 15 candles (5 past the ATR warm-up period) with bands wide enough that price could never cross them within the window — the assertion was effectively testing the recursion's arbitrary seed value, not real trend detection. Extended the fixture to 20 candles, at which point the result is provably seed-independent (verified numerically both ways). **No production code (`supertrend.py`) was changed** — its band-ratchet/flip logic was independently verified correct against the canonical SuperTrend formula.

### Added
- Regression-guard test in `test_sentiment.py` asserting the exact `groww_symbol` and `candle_interval` passed to the Groww client (the previous mock-based tests validated behavior on *any* input, which is how the interval/symbol bug shipped unnoticed).
- `test_intraday_screening.py` (new, 8 tests) — this module had zero prior test coverage.
- `test_spot_validation.py` (new, 8 tests) — this module had zero prior test coverage.
- Full AI-context documentation set: `AI_CONTEXT.md`, `PROJECT_STATUS.md`, `PRD.md`, `ARCHITECTURE.md`, `ROADMAP.md`, `CHANGELOG.md` (this file), `CONTRIBUTING_AI.md`.

### Verified (no code change)
- Live Groww authentication (TOTP flow), F&O segment access, and NSE F&O universe download (233 underlyings) all confirmed working against the live API.
- Live daily OHLCV fetch for RELIANCE confirmed correct: 67 candles over a 100-day window, correctly chronological, passing `validate_ohlcv_data`.
- Confirmed `fetch_ohlcv` gracefully returns `None` (rather than erroring) for both placeholder universe entries (e.g., `011NSETEST`) and index underlyings that lack CASH-segment equity data (e.g., `NIFTY`).
- Full test suite: 178 tests collected, 176 passing, 2 failing (both pre-existing, cosmetic message-string assertions in `test_option_confirmation.py`, unrelated to the fixes above).

### Known issues (not fixed this session — see [PROJECT_STATUS.md](PROJECT_STATUS.md) for full list)
- Phase 4 (`option_confirmation.py`, `hull_suite.py`, `supertrend.py`) is fully implemented and unit-tested but not called from `main.py`.
- `test_symbol_formats.py` makes an unconditional live network call, unlike the properly-gated `test_integration.py`.
- `test_option_chain_correct.py` / `test_option_chain_final.py` are leftover exploration scripts that execute live API calls as a pytest-collection side effect.
- Two cosmetic message-string test failures remain in `test_option_confirmation.py`.
- `README.md` still documents the legacy Phase 2 workflow as primary, not the current Phase 3 workflow.

---

## [0.1.0] — Phase 3: Spot Qualification Engine — 2026-07-19
**Commit:** `6c19e96` — *Phase 3: Spot Qualification Engine - BTST Sniper Strategy Implementation*

- Added `sentiment.py` (Nifty50 BULLISH/BEARISH/NEUTRAL detection)
- Added `intraday_screening.py` (top-5 gainer/loser ranking)
- Added `spot_validation.py` (previous-day breakout, RSI, wick rejection)
- Added `indicators.py` (RSI, wick % primitives shared across modules)
- Rewrote `main.py` to orchestrate the new Phase 3 workflow (superseding the Phase 2 call path)
- Added `test_sentiment.py`

## Phase 3: Complete authentication system and V2 candle format integration — 2026-07-19
**Commit:** `469ebb1`

- `groww_connection.py`: added TOTP-based access-token exchange, cached-token server-side validation probe, dual API-key/access-token fallback strategy
- Adapted OHLCV parsing to Groww's V2 candle format (list-of-lists, `open`/`open_interest` nullable)

## Phase 3: Historical Market Data Integration — Real Groww API Implementation — 2026-07-18
**Commit:** `1ce3fe1`

- Replaced placeholder/mock OHLCV fetching with real `client.get_historical_candles` integration in `scanner.py`
- Added defensive response validation (`isinstance` checks, per-candle error skipping) to `fetch_ohlcv`

## Phase 2: Implement BTST Scanner with 6-Rule Evaluation Engine — 2026-07-18
**Commit:** `05c0655`

- Added `scanner.py`: `CONFIG` dict, SMA/ATR calculation, 6-rule evaluation engine (`evaluate_rules`), result building and console table formatting (`format_output`)
- Added `universe.py`: NSE F&O underlying universe extraction
- Added `test_scanner.py`, `test_groww_connection.py`

## Initial BTST Sniper project — 2026-07-18
**Commit:** `1bfe60c`

- Initial repository scaffold: `groww_connection.py`, `pyproject.toml`, `.env.example`, `README.md`

---
*Cross-references: [PROJECT_STATUS.md](PROJECT_STATUS.md) (current state) · [ROADMAP.md](ROADMAP.md) (what's next) · [ARCHITECTURE.md](ARCHITECTURE.md) (what exists now).*
