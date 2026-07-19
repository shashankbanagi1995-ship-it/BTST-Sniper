# Project Status — BTST Sniper

**Last verified:** 2026-07-19 · **Verified by:** direct code review + live Groww API testing + full test suite run

> This document is a snapshot, not a guarantee. Re-verify any load-bearing claim before relying on it — see [AI_CONTEXT.md](AI_CONTEXT.md) §4 for why this project specifically requires that discipline.

---

## Current Version

**0.1.0** (per `pyproject.toml`). No formal releases/tags exist yet — see [ROADMAP.md](ROADMAP.md) for the proposed versioning scheme going forward.

## Current Phase

**Phase 3 (Spot Qualification Engine) — live and verified.**
**Phase 4 (Option Confirmation Engine) — code complete in isolation, not wired into the live run.**

## Overall Completion %

There is no single honest percentage for "is BTST Sniper done" — completion depends heavily on which end-state you mean (a spot-qualification tool vs. a full auto-trading system). The breakdown below is more useful than one number:

| Layer | Completion | Note |
|---|---:|---|
| Connectivity & data access (auth, universe, OHLCV) | 100% | Live-verified 2026-07-19 |
| Phase 3 — Spot Qualification Engine | 100% implemented, live-verified through Step 1 | Bug-fixed this session; full trading-day run still unverified (see Blockers) |
| Phase 4 — Option Confirmation Engine | 100% implemented in isolation, **0% wired into `main.py`** | See Outstanding TODOs |
| Execution / order placement | 0% | Not designed |
| Risk management (sizing, stop-loss, target) | 0% | Not designed, not specified — see [PRD.md](PRD.md) §7–8 |
| Persistence / audit trail | 0% | Not designed |
| **Approximate overall (spot-to-confirmed-option pipeline only)** | **~60%** | Weighted toward the fact that Phase 4 exists but isn't reachable from a live run |

## Completed Features

- Groww authentication: TOTP and approval-key flows, retry-on-transient-failure, cached-token server-side validation probe (`groww_connection.py`)
- NSE F&O underlying universe download (`universe.py`) — 233 underlyings as of last live check
- Daily OHLCV fetch + validation (`scanner.py: fetch_ohlcv`, `validate_ohlcv_data`) — live-verified, 67 candles for RELIANCE over a 100-day window, correctly chronological
- Legacy Phase 2 6-rule daily scanner (SMA/breakout/ATR/turnover) — functionally complete but orphaned, not called from `main.py`
- Nifty50 sentiment detection (`sentiment.py`) — **live-verified 2026-07-19 after bug fix** (see Recently Completed Work)
- Top-5 gainer/loser intraday screening (`intraday_screening.py`) — bug-fixed 2026-07-19
- Spot chart validation: previous-day breakout, RSI(14), wick rejection (`spot_validation.py`, `indicators.py`) — bug-fixed 2026-07-19
- Manual news-verification gate in `main.py` (intentional human checkpoint)
- Hull Suite MA (`hull_suite.py`) — canonical HMA, batch + streaming, unit-tested
- SuperTrend (`supertrend.py`) — canonical implementation, unit-tested (one test-fixture bug fixed 2026-07-19; see below)
- Option confirmation engine (`option_confirmation.py`) — option chain fetch, near-ITM strike selection, spread/OI/volume gating, indicator-alignment confirmation — unit-tested, **not reachable from `main.py`**

## Current Blockers

1. **Phase 3 → Phase 4 is not wired.** `main.py` prints qualified CALL/PUT symbols and exits; it never constructs a `Phase4Handoff` or calls `option_confirmation.confirm_option_trade`. This is the single largest gap between "what's built" and "what runs." See [ARCHITECTURE.md](ARCHITECTURE.md) §9 and [ROADMAP.md](ROADMAP.md).
2. **No full live end-to-end run has been observed on an actual trading day.** The 2026-07-19 live verification confirmed connectivity, universe download, and that Step 1 (sentiment) now succeeds past the point where it previously crashed — but it necessarily stopped at "no candles for today" because 2026-07-19 is a Sunday. The gainer/loser screening, spot validation, and Phase 4 path (once wired) still need a live trading-day run to confirm end-to-end.
3. **No execution or risk-management layer exists**, so even a fully-wired Phase 4 stops at "confirmed candidate" — there is currently no path from there to an actual trade.

## Current Test Status

**178 tests collected, 176 passing, 2 failing**, ~1 minute runtime (`python -m pytest -q`).

Failing (both pre-existing, cosmetic, unrelated to this session's fixes):
- `test_option_confirmation.py::TestIndicatorConfirmation::test_call_confirmation_bullish` — asserts `"Bullish"` appears in the result message; actual message is `"CALL alignment confirmed"`. Message-string mismatch, not a logic error.
- `test_option_confirmation.py::TestIndicatorConfirmation::test_put_confirmation_bearish` — same issue for PUT/`"Bearish"`.

Known test-suite caveats (not failures, but worth knowing):
- `test_integration.py` is gated by `@pytest.mark.integration` and auto-skips without credentials — but this repository's `.env` **does** contain valid credentials, so these tests **do** run against the live API on every full suite run.
- `test_symbol_formats.py` makes an unconditional, unmocked live HTTP call to Groww's public instruments CSV endpoint — it is not gated by the integration marker, unlike `test_integration.py`. A genuine gap, not yet fixed.
- `test_option_chain_correct.py` and `test_option_chain_final.py` are leftover exploration scripts, not real tests (0 test items each) — but because their filenames match pytest's default `test_*.py` glob, importing them during collection executes live, credentialed Groww API calls as a side effect.

## Files Modified in Latest Phase (this session, 2026-07-19)

**Production code:**
- `sentiment.py` — fixed wrong Nifty index symbol (`'NSE-NIFTY50'` → `'NSE-NIFTY'`) and wrong candle interval (`'5min'` → `GrowwAPI.CANDLE_INTERVAL_MIN_5`)
- `intraday_screening.py` — fixed wrong candle interval
- `spot_validation.py` — fixed wrong candle interval (5-min call) and standardized the daily-candle call to use the SDK constant

**Tests:**
- `test_sentiment.py` — added a regression-guard test asserting the exact symbol/interval passed to the Groww client
- `test_option_confirmation.py` — fixed an under-provisioned test fixture in `test_supertrend_uptrend` (extended from 15 to 20 candles so the assertion tests genuine trend convergence rather than an arbitrary recursion seed value); no production code changed as a result
- `test_intraday_screening.py` — **new file**, 8 tests (previously zero coverage for this module)
- `test_spot_validation.py` — **new file**, 8 tests (previously zero coverage for this module)

**Documentation (this pass):**
- `AI_CONTEXT.md`, `PROJECT_STATUS.md`, `PRD.md`, `ARCHITECTURE.md`, `ROADMAP.md`, `CHANGELOG.md`, `CONTRIBUTING_AI.md` — all new

No other production files were touched this session. `scanner.py` shows as modified in `git status` from a prior, earlier session (the Phase 4 `CONFIG` keys were added but never committed) — not touched in this session.

## Next Planned Phase

**Phase 4 integration into `main.py`**, specifically:
1. Forward the 5-minute candle series `spot_validation.py` already fetches (currently discarded) into a `Phase4Handoff`.
2. Call `option_confirmation.confirm_option_trade` for each spot-qualified candidate.
3. Print/return confirmed option trades using the existing `format_confirmed_option`.
4. Live-verify the full pipeline end-to-end on an actual trading day.

See [ROADMAP.md](ROADMAP.md) for full sequencing.

## Outstanding TODOs

- Wire Phase 4 into `main.py` (see Next Planned Phase)
- Fix the two cosmetic message-string test failures in `test_option_confirmation.py`
- Gate `test_symbol_formats.py`'s live network call behind the same mechanism `test_integration.py` uses (or mock it)
- Rename or remove `test_option_chain_correct.py` / `test_option_chain_final.py` so they stop executing live API calls as a pytest-collection side effect
- Update `README.md` — it still documents the legacy Phase 2 workflow as the primary usage path
- Decide the fate of the legacy Phase 2 scanner in `scanner.py` (keep as an alternate mode, or remove) — currently orphaned and contains a latent bug if ever re-invoked (`LOOKBACK_DAYS = 1` is incompatible with Phase 2's own 55-candle minimum)
- Clean up committed debug/exploration scripts (`debug_fetch_ohlcv.py`, `discover_option_methods.py`, `explore_option_chain.py`, `find_available_options.py`, `inspect_option_response.py`, `inspect_instruments.py`, `simple_api_test.py`, `setup_integration_tests.bat`) and the overlapping historical `PHASE*_*.md` / `*_INVESTIGATION.md` / `*_RESULTS.md` status docs, several of which contain completion claims that didn't match verified repository state
- Investigate universe-quality issue: `universe.py`'s F&O extraction includes placeholder/test instruments (e.g., `011NSETEST`) and index underlyings (`NIFTY`, `BANKNIFTY`, `FINNIFTY`, `MIDCPNIFTY`, `NIFTYNXT50`) that can never resolve to real equity OHLCV — currently fail gracefully but waste API calls every scan
- Design and specify (before implementing) exit logic and risk management — both currently absent from the strategy implementation entirely, see [PRD.md](PRD.md) §7–8
- Add a persistence/audit layer for scan results and confirmed trades

## Recently Completed Work (this session)

1. **Diagnosed and fixed a live API-breaking bug** in the Phase 3 pipeline: wrong candle-interval string (`'5min'` vs. the SDK's required `'5minute'`) and a wrong Nifty index symbol (`'NSE-NIFTY50'` vs. the real `'NSE-NIFTY'`), both confirmed by direct live API calls, not guesswork.
2. **Live-verified the fix**: ran `main.py` against the real Groww API before and after — before, it crashed instantly on Step 1; after, it runs cleanly through auth, universe download, and into Step 1, stopping only on the (correct, expected) "no data for a Sunday" condition.
3. **Closed the test-coverage gap** that let the bug ship unnoticed: added call-argument regression guards and two new test files (16 new tests) for modules that previously had none.
4. **Fixed a SuperTrend test-fixture bug** (not a production-code bug — the recursive SuperTrend algorithm was independently verified correct against its canonical formula; the test simply didn't provide enough bars for the trend to genuinely resolve).
5. **Established this AI-context documentation set** (this pass).

## Current Implementation Status (at a glance)

| | Implemented | In Progress | Planned |
|---|:---:|:---:|:---:|
| Auth / connectivity | ✅ | | |
| F&O universe | ✅ | | |
| Phase 2 (legacy scanner) | ✅ (orphaned) | | |
| Phase 3 (spot qualification) | ✅ | | |
| Phase 4 (option confirmation logic) | ✅ (unwired) | | |
| Phase 4 → `main.py` wiring | | 🔶 | |
| Execution / order placement | | | 🔷 |
| Risk management | | | 🔷 |
| Persistence / audit | | | 🔷 |
| Scheduler | | | 🔷 |

---
*Cross-references: [AI_CONTEXT.md](AI_CONTEXT.md) · [ARCHITECTURE.md](ARCHITECTURE.md) · [PRD.md](PRD.md) · [ROADMAP.md](ROADMAP.md) · [CHANGELOG.md](CHANGELOG.md).*
