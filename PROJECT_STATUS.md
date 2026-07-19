# Project Status — BTST Sniper

**Last verified:** 2026-07-19 · **Verified by:** direct code review + live Groww API testing + full test suite run

> This document is a snapshot, not a guarantee. Re-verify any load-bearing claim before relying on it — see [AI_CONTEXT.md](AI_CONTEXT.md) §4 for why this project specifically requires that discipline.

---

## Current Version

**0.1.0** (per `pyproject.toml`). No formal releases/tags exist yet — see [ROADMAP.md](ROADMAP.md) for the proposed versioning scheme going forward.

## Current Phase

**Phase 5 (Trade Decision Engine) — complete and wired into the live run.** All of Phase 3 (Spot Qualification), Phase 4 (Option Confirmation), and Phase 5 (Trade Decision Engine, including the approved capital-allocation and time-based exit rules) are implemented and connected end-to-end in `main.py`. The pipeline now runs connection → sentiment → screening → spot validation → option confirmation → trade decision, ending in an `APPROVED TRADE DECISIONS` count with no orders placed.

## Overall Completion %

| Layer | Completion | Note |
|---|---:|---|
| Connectivity & data access (auth, universe, OHLCV) | 100% | Live-verified; universe extraction now also excludes non-equity/placeholder underlyings (see Recently Completed Work) |
| Phase 3 — Spot Qualification Engine | 100% implemented, live-verified through Step 1 | Full trading-day run still unverified end-to-end (see Blockers) |
| Phase 4 — Option Confirmation Engine | 100% implemented **and wired into `main.py`** | Live-verified via mocked dry run; not yet exercised on a real trading day |
| Phase 5 — Trade Decision Engine | 100% implemented **and wired into `main.py`** | Capital allocation and exit-window rules approved and specified in `PRD.md` |
| Execution / order placement | 0% | Not designed |
| Risk management beyond capital allocation (stop-loss/target — N/A by design, portfolio exposure) | 0% (portfolio exposure only; SL/target is intentionally absent, not missing — see `PRD.md` §7) | Not designed, not specified |
| Persistence / audit trail | 0% | Not designed |
| **Approximate overall (spot-to-trade-decision pipeline)** | **~80%** | The full decision pipeline is live end-to-end; what remains is execution, not decision logic |

## Completed Features

- Groww authentication: TOTP and approval-key flows, retry-on-transient-failure, cached-token server-side validation probe (`groww_connection.py`)
- NSE F&O underlying universe download (`universe.py`) — now filtered to symbols with a real NSE CASH 'EQ' listing, excluding index underlyings (NIFTY, BANKNIFTY, FINNIFTY, ...) and placeholder/test instruments (e.g. `011NSETEST`) that could never produce valid equity OHLCV
- Daily OHLCV fetch + validation (`scanner.py: fetch_ohlcv`, `validate_ohlcv_data`)
- Legacy Phase 2 6-rule daily scanner (SMA/breakout/ATR/turnover) — functionally complete but orphaned, not called from `main.py` (disposition undecided, see Outstanding TODOs)
- Nifty50 sentiment detection (`sentiment.py`) — live-verified
- Top-5 gainer/loser intraday screening (`intraday_screening.py`) — live-verified
- Spot chart validation: previous-day breakout, RSI(14), wick rejection (`spot_validation.py`, `indicators.py`) — now also forwards its already-fetched 5-min candle series onward for Phase 4 reuse
- Manual news-verification gate in `main.py` (intentional human checkpoint)
- Hull Suite MA (`hull_suite.py`) and SuperTrend (`supertrend.py`) — canonical implementations, unit-tested
- Option confirmation engine (`option_confirmation.py`) — option chain fetch, near-ITM strike selection, spread/OI/volume gating, indicator-alignment confirmation — **wired into `main.py`**
- **Trade Decision Engine (`trade_decision.py`)** — duplicate-trade prevention, fixed-amount capital allocation (₹20,000/trade, optional shared daily pool), and the approved time-based exit rule (09:15–09:18, deadline 09:20, next trading day, unconditional on P&L, no price-based SL/target) — **wired into `main.py`**

## Current Blockers

1. **No full live end-to-end run has been observed on an actual trading day.** All verification to date (including Phase 4/5 wiring) has been either live-but-partial (auth/universe/sentiment-call-shape confirmed live) or full-pipeline-but-mocked (a complete dry run of Phase 3→4→5 with simulated Groww responses). The 2026-07-19 live check necessarily stopped at "no candles for today" because that date is a Sunday.
2. **No execution or risk-management layer exists beyond capital allocation**, so a fully-wired Phase 5 stops at "approved trade decision with exit deadline" — there is currently no path from there to an actual trade or its actual exit.
3. **Legacy Phase 2 scanner's disposition is undecided** (keep as an explicit alternate mode vs. remove) — flagged, not resolved, since this is a product decision, not a cleanup call to make unilaterally.

## Current Test Status

**221 tests, 221 passing, 0 failing** (`python -m pytest -q`, ~19s). The 2 pre-existing cosmetic failures in `test_option_confirmation.py` (message-string assertions) were fixed this session — the suite is fully green for the first time.

Test-suite hygiene fixed this session:
- `test_option_chain_correct.py` / `test_option_chain_final.py` (leftover exploration scripts with 0 real test items that executed live API calls as a pytest-collection side effect) were renamed and moved to `scripts/` — no longer collected by pytest at all.
- `test_symbol_formats.py` (an unmocked, unconditional live network call, unlike the properly-gated `test_integration.py`) was renamed to `scripts/explore_symbol_formats.py` for the same reason — its one test function no longer runs as part of the suite.
- `test_integration.py` remains gated by `@pytest.mark.integration` and auto-skips without credentials — but this repository's `.env` does contain valid credentials, so these tests do run against the live API on every full suite run. This is a known, accepted characteristic of this repo's local dev setup, not a bug.

## Files Modified in Latest Phase (this session, 2026-07-19 — "do all the left-out steps" cleanup pass)

**Production code:**
- `universe.py` — filter now cross-references the NSE CASH segment for a real 'EQ' listing, excluding indices and placeholder/test instruments
- `scanner.py`, `main.py`, `spot_validation.py`, `trade_decision.py` — Phase 5 (capital allocation + exit rule) implemented and wired (see previous session's changelog entry for the bulk of this; this session added the exit-window computation)

**Tests:**
- `test_option_confirmation.py` — fixed the 2 remaining cosmetic message-string assertions
- `test_groww_connection.py` — fixed a fixture broken by the stricter `universe.py` filter
- `test_universe.py` — **new file**, 11 tests (previously zero coverage for `universe.py`)
- `test_trade_decision.py` — extended with exit-window tests (weekend rollover, documented NSE-holiday limitation)

**Repository hygiene:**
- Moved 10 debug/exploration scripts into `scripts/` (`debug_fetch_ohlcv.py`, `discover_option_methods.py`, `explore_option_chain.py`, `find_available_options.py`, `inspect_option_response.py`, `inspect_instruments.py`, `simple_api_test.py`, `explore_option_chain_correct.py` (renamed from `test_option_chain_correct.py`), `explore_option_chain_final.py` (renamed from `test_option_chain_final.py`), `explore_symbol_formats.py` (renamed from `test_symbol_formats.py`)), fixing each script's import path for its new location
- **Found and fixed a real credential leak**: `setup_integration_tests.bat` had a live Groww access token and API secret hardcoded into its prompt strings. Verified via git history that this file was never committed or pushed (it sat untracked all session) — sanitized to generic prompts before being added to git. **Recommend rotating this credential as a precaution regardless**, since its provenance/exposure outside this repo isn't fully known.
- Moved 13 historical status docs into `docs/archive/` (with an index note explaining they're superseded and their completion claims shouldn't be trusted at face value)
- Added `.coverage` to `.gitignore` and removed the stray tracked-in-working-tree file
- Rewrote `README.md` to describe the actual current (Phase 3→4→5) workflow instead of the legacy Phase 2 one

## Next Planned Phase

**Execution Engine (Phase 7 per `ROADMAP.md`)** — the Trade Decision Engine produces approved decisions with exit deadlines but nothing acts on them yet. Before that:
- **Phase 6 (Risk & Exit Design)** is now mostly satisfied — the exit rule is fully specified (time-based, no SL/target) and capital allocation is specified and implemented. What remains unspecified: portfolio-level exposure limits beyond the per-trade/daily-pool capital caps already implemented.
- A full live end-to-end run on an actual trading day is still needed to validate Phase 3→4→5 against real market data.

## Outstanding TODOs

- Live-verify the full pipeline end-to-end on an actual trading day
- Decide the fate of the legacy Phase 2 scanner in `scanner.py` (keep as an alternate mode, or remove) — still undecided, still orphaned, still has the latent `LOOKBACK_DAYS = 1` incompatibility with Phase 2's own 55-candle minimum if ever re-invoked
- Specify portfolio-level exposure limits, if wanted, beyond the per-trade/daily-pool capital caps already implemented
- Design the Execution Engine (order placement, position tracking, and actually triggering the exit at the computed deadline)
- Add a persistence/audit layer for scan results and trade decisions
- **Rotate the Groww credential** that was found hardcoded in `setup_integration_tests.bat` (see Repository Hygiene above) — precautionary, since the file was never pushed but its full exposure history outside git isn't known

## Recently Completed Work (this session)

1. **Universe quality fix**: `universe.py` now cross-references the NSE CASH segment to require a real 'EQ' equity listing, eliminating index underlyings and placeholder/test instruments from the F&O universe at the source (previously these failed gracefully downstream but wasted API calls every scan).
2. **Fixed all remaining test failures**: the 2 cosmetic message-string assertions in `test_option_confirmation.py` are resolved; the suite is fully green.
3. **Closed the "silent live API call" hygiene bug**: three exploration scripts that were being accidentally collected/executed by pytest (two with zero real test items, one making an unconditional live network call) are renamed and relocated so pytest no longer touches them at all.
4. **Found, verified, and fixed a real credential leak** in an untracked local script before it could ever reach git history.
5. **Reorganized the repository root**: debug/exploration scripts into `scripts/`, superseded status docs into `docs/archive/`, `.coverage` gitignored.
6. **Rewrote `README.md`** to reflect the actual current workflow.

## Current Implementation Status (at a glance)

| | Implemented | In Progress | Planned |
|---|:---:|:---:|:---:|
| Auth / connectivity | ✅ | | |
| F&O universe (filtered) | ✅ | | |
| Phase 2 (legacy scanner) | ✅ (orphaned, decision pending) | | |
| Phase 3 (spot qualification) | ✅ | | |
| Phase 4 (option confirmation) | ✅ (wired) | | |
| Phase 5 (trade decision: capital allocation + exit rule) | ✅ (wired) | | |
| Full live trading-day validation | | 🔶 | |
| Portfolio-level exposure limits | | | 🔷 |
| Execution Engine (order placement, exit triggering) | | | 🔷 |
| Persistence / audit | | | 🔷 |
| Scheduler | | | 🔷 |

---
*Cross-references: [AI_CONTEXT.md](AI_CONTEXT.md) · [ARCHITECTURE.md](ARCHITECTURE.md) · [PRD.md](PRD.md) · [ROADMAP.md](ROADMAP.md) · [CHANGELOG.md](CHANGELOG.md).*
