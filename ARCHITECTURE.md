# Architecture — BTST Sniper

> Ground truth is the code. This document reflects the repository as verified during the 2026-07-19 review/fix session. See [PROJECT_STATUS.md](PROJECT_STATUS.md) for what's currently implemented vs. planned, and [AI_CONTEXT.md](AI_CONTEXT.md) for the rules governing changes to this architecture.

---

## 1. System overview

BTST Sniper is a single-process, script-driven Python CLI application. It has no server component, no database, no scheduler, and no persistence layer. Each run is a fresh, synchronous, top-to-bottom execution of `main.py` against the live Groww API.

```mermaid
flowchart TD
    A[main.py] --> B[groww_connection.py<br/>auth + retry]
    A --> C[universe.py<br/>NSE F&O symbol list]
    A --> D[sentiment.py<br/>Nifty50 sentiment]
    A --> E[intraday_screening.py<br/>Top 5 gainers/losers]
    A --> F[spot_validation.py<br/>breakout + RSI + wick]
    F --> G[indicators.py<br/>RSI, wick %]

    subgraph Phase4["Phase 4 — built, NOT wired into main.py"]
        H[option_confirmation.py]
        I[hull_suite.py]
        J[supertrend.py]
        H --> I
        H --> J
    end

    subgraph Phase2["Phase 2 — legacy, NOT called from main.py"]
        K[scanner.py<br/>6-rule daily engine]
    end

    B -. shared client .-> D
    B -. shared client .-> E
    B -. shared client .-> F
    scanner_config[scanner.py CONFIG dict] -. imported by .-> D
    scanner_config -. imported by .-> E
    scanner_config -. imported by .-> F
    scanner_config -. imported by .-> H
```

The dotted edges show the one piece of genuine cross-phase coupling: `scanner.py`'s module-level `CONFIG` dictionary is imported as the shared configuration object by every other phase, even though `scanner.py` itself is Phase 2 legacy code no longer on the active call path.

## 2. Module responsibilities

| Module | Phase | Called from `main.py`? | Responsibility |
|---|---|:---:|---|
| `groww_connection.py` | Infra | Yes | Credential loading (`.env`), TOTP/approval-key → access-token exchange, retry wrapper, F&O-segment connectivity check |
| `universe.py` | Infra | Yes | Downloads Groww's full instrument list; extracts unique NSE underlyings that have an F&O contract |
| `indicators.py` | Shared | Indirectly (via `spot_validation.py`) | Pure functions: RSI (Wilder smoothing), candle wick %, RSI-range validation for CALL/PUT |
| `scanner.py` | Phase 2 (legacy) + shared config | `CONFIG` dict: yes. `scan_symbols`/rule engine: **no** | Owns the single shared `CONFIG` dict used by all phases; also still contains the original 6-rule daily SMA/breakout/ATR/turnover scanner (`fetch_ohlcv`, `calculate_metrics`, `evaluate_rules`, `scan_symbols`, `format_output`) which `main.py` no longer calls |
| `sentiment.py` | Phase 3 | Yes | Nifty50 intraday % change → `BULLISH` / `BEARISH` / `NEUTRAL` |
| `intraday_screening.py` | Phase 3 | Yes | Ranks all F&O underlyings by intraday % change; returns top-5 gainers (CALL candidates) and top-5 losers (PUT candidates) |
| `spot_validation.py` | Phase 3 | Yes | Per-candidate check: previous-day breakout, 14-period RSI on 5-min closes, long-wick rejection |
| `hull_suite.py` | Phase 4 | **No** | Canonical Hull Moving Average (HMA), batch and streaming (`HullSuiteCalculator`) |
| `supertrend.py` | Phase 4 | **No** | Canonical SuperTrend (Wilder ATR + band ratchet), batch and streaming (`SuperTrendCalculator`) |
| `option_confirmation.py` | Phase 4 | **No** | Option-chain fetch/validation, near-ITM strike selection, spread/OI/volume gating, Hull Suite + SuperTrend directional-alignment confirmation |
| `main.py` | Orchestration | — | Entry point; currently orchestrates Phase 3 only (auth → universe → sentiment → gainers/losers → manual news gate → spot validation → print qualified candidates) |
| `conftest.py` | Test infra | — | Pytest fixtures/markers; `@pytest.mark.integration` tests skip automatically when Groww credentials are absent |

## 3. Data flow (current live path — Phase 3)

```mermaid
sequenceDiagram
    participant U as User (runs main.py)
    participant M as main.py
    participant GC as groww_connection
    participant UN as universe
    participant SE as sentiment
    participant IS as intraday_screening
    participant SV as spot_validation
    participant G as Groww API

    U->>M: python main.py
    M->>GC: connect()
    GC->>G: exchange API key/secret (or TOTP) for access token
    G-->>GC: access token
    GC-->>M: authenticated client
    M->>GC: check_connection(client)
    GC->>G: get_user_profile()
    G-->>GC: profile (active_segments)
    M->>UN: download_nse_fno_universe(client)
    UN->>G: get_all_instruments()
    G-->>UN: instrument list
    UN-->>M: unique NSE F&O underlying symbols

    M->>SE: get_nifty_sentiment(client, thresholds)
    SE->>G: get_historical_candles(NSE-NIFTY, 5minute, today)
    G-->>SE: 5-min candles
    SE-->>M: BULLISH / BEARISH / NEUTRAL

    M->>IS: get_top_gainers_losers(client, symbols, top_n=5)
    loop each F&O underlying
        IS->>G: get_historical_candles(NSE-{symbol}, 5minute, today)
        G-->>IS: 5-min candles (or error, skipped)
    end
    IS-->>M: top-5 gainers, top-5 losers

    Note over M,U: Manual gate — user presses ENTER after<br/>verifying quarterly results / AGM / news

    loop each gainer (CALL) / loser (PUT)
        M->>SV: validate_spot_chart(client, symbol, trade_type, CONFIG)
        SV->>G: get_historical_candles(daily, yesterday) — prev high/low
        SV->>G: get_historical_candles(5minute, today) — RSI + wicks
        G-->>SV: candles
        SV-->>M: (is_valid, reason)
    end

    M-->>U: printed list of qualified CALL / PUT symbols
```

**Note:** the flow stops here today. The qualified symbol lists are printed and the process exits — there is no automatic hand-off into `option_confirmation.py`. See §7.

## 4. Folder structure

```
BTST-Snipper/
├── main.py                        # Entry point — Phase 3 orchestration only
├── groww_connection.py            # Auth, retry, connection check
├── universe.py                    # F&O underlying universe download
├── indicators.py                  # RSI / wick % primitives
├── scanner.py                     # Shared CONFIG + legacy Phase 2 6-rule engine
├── sentiment.py                   # Phase 3: Nifty sentiment
├── intraday_screening.py          # Phase 3: top gainers/losers
├── spot_validation.py             # Phase 3: breakout/RSI/wick validation
├── hull_suite.py                  # Phase 4: Hull Suite MA (unwired)
├── supertrend.py                  # Phase 4: SuperTrend (unwired)
├── option_confirmation.py         # Phase 4: option chain + confirmation (unwired)
├── conftest.py                    # Pytest fixtures/markers
├── test_*.py                      # Mocked unit tests (see §6)
├── .env / .env.example            # Groww credentials (gitignored)
├── pyproject.toml                 # Deps: growwapi, pyotp; Python >=3.9
├── README.md                      # User-facing setup/usage (currently describes
│                                   #   Phase 2 as the primary workflow — stale,
│                                   #   see PROJECT_STATUS.md)
│
├── AI_CONTEXT.md                  # AI entry point (this doc set)
├── PROJECT_STATUS.md
├── PRD.md
├── ARCHITECTURE.md                # (this file)
├── ROADMAP.md
├── CHANGELOG.md
├── CONTRIBUTING_AI.md
│
└── (debug/exploration scripts — not production code, see §8)
    debug_fetch_ohlcv.py, discover_option_methods.py, explore_option_chain.py,
    find_available_options.py, inspect_option_response.py, inspect_instruments.py,
    simple_api_test.py, setup_integration_tests.bat
```

There is no `src/` layout — all production modules are flat in the repository root. There is no package (`pyproject.toml` sets `[tool.uv] package = false`).

## 5. Interfaces

### 5.1 Groww API surface actually used

| SDK call | Used by | Purpose |
|---|---|---|
| `GrowwAPI.get_access_token(api_key, totp=...)` / `(api_key, secret=...)` | `groww_connection.connect()` | TOTP or approval-key → access token |
| `client.get_user_profile()` | `groww_connection.check_connection()` | Verify auth + F&O segment enabled |
| `client.get_all_instruments()` | `universe.download_nse_fno_universe()` | Full instrument list (pandas DataFrame → dict records) |
| `client.get_historical_candles(exchange, segment, groww_symbol, start_time, end_time, candle_interval)` | `scanner.fetch_ohlcv`, `sentiment.get_nifty_sentiment`, `intraday_screening.calculate_symbol_pct_change`, `spot_validation.get_previous_day_high_low`, `spot_validation.get_intraday_rsi_and_wicks` | OHLCV candles, daily and 5-minute |
| `client.get_option_chain(exchange, underlying, expiry_date)` | `option_confirmation.get_option_chain_for_symbol` (Phase 4, unwired) | Strike/bid-ask/OI/volume data |

**Hard rule:** `candle_interval` and other enum-like parameters must be passed via `GrowwAPI.CANDLE_INTERVAL_*` constants, never hand-typed strings. A hand-typed `'5min'` shipped in three call sites and was rejected outright by the live API (`GrowwAPIException: Not able to recognize candle_interval, having value 5min`) — fixed 2026-07-19, see [CHANGELOG.md](CHANGELOG.md) and [PROJECT_STATUS.md](PROJECT_STATUS.md).

### 5.2 Internal module contracts

- **OHLCV candle dict** (post-parsing, used across Phase 2/3): `{'date': str, 'open': float, 'high': float, 'low': float, 'close': float, 'volume': int}`, oldest-first.
- **Gainer/loser dict** (`intraday_screening.py`): `{'symbol': str, 'pct_change': float, 'open': float, 'current': float}`.
- **Phase 3 → Phase 4 handoff** (`option_confirmation.Phase4Handoff`, a `TypedDict`): `{'symbol': str, 'trade_type': "CALL"|"PUT", 'spot_price': float, 'closes_5min': List[float], 'highs_5min': List[float], 'lows_5min': List[float]}`. **This is defined and unit-tested (`test_phase3_to_phase4_handoff.py`) but nothing in `main.py` currently constructs and passes it** — Phase 3's `spot_validation.py` fetches its own 5-min candles internally and discards them rather than forwarding them onward.
- **Confirmed-option dict** (`option_confirmation.confirm_option_trade`, on success): `{symbol, trade_type, strike, option_symbol, bid, ask, spread_pct, hull_suite, supertrend_level, spot_price, oi, volume, expiry, timestamp}`.

## 6. Configuration

All tunable parameters live in one place: the `CONFIG` dict at the top of `scanner.py`, imported by every phase. It is a plain `dict`, not validated by any schema.

| Key | Default | Used by | Phase |
|---|---|---|---|
| `SMA_FAST`, `SMA_SLOW`, `BREAKOUT_LOOKBACK`, `ATR_PERIOD`, `MIN_VOLUME_RATIO`, `MAX_ATR_PERCENT`, `MIN_TURNOVER`, `VOLUME_LOOKBACK_DAYS` | various | `scanner.py` rule engine | 2 (legacy, unused by `main.py`) |
| `NIFTY_BULLISH_THRESHOLD` / `NIFTY_BEARISH_THRESHOLD` | +0.30% / −0.30% | `sentiment.py` | 3 |
| `RSI_PERIOD`, `RSI_CALL_MIN/MAX`, `RSI_PUT_MIN/MAX`, `MAX_WICK_PERCENT` | 14, [50,75], [25,45], 30% | `spot_validation.py`, `indicators.py` | 3 |
| `HULL_SUITE_LENGTH`, `SUPERTREND_PERIOD`, `SUPERTREND_MULTIPLIER` | 32, 10, 3.0 | `option_confirmation.py` | 4 (unwired) |
| `MAX_SPREAD_PERCENT`, `NEAR_ITM_DISTANCE_PCT`, `MIN_OPEN_INTEREST`, `MIN_VOLUME_LOTS` | 2.0%, 2.0%, 100, 50 | `option_confirmation.py` | 4 (unwired) |

Module-level constant `LOOKBACK_DAYS` in `scanner.py` is currently `1` (set for Phase 3's intraday-only needs). This is **incompatible** with the still-present Phase 2 `scan_symbols`, whose `MIN_REQUIRED_CANDLES` requires 55+ daily candles — a latent landmine if Phase 2 code is ever re-invoked without an explicit `lookback_days` override. See [PROJECT_STATUS.md](PROJECT_STATUS.md) → Technical Debt.

Credentials (`GROWW_API_KEY`, `GROWW_API_SECRET`, optional `GROWW_ACCESS_TOKEN`) live only in `.env`, loaded by `groww_connection.load_env_file()`.

## 7. Test architecture

```
conftest.py
 ├─ pytest_configure           registers `integration` / `slow` markers
 ├─ pytest_collection_modifyitems   auto-skips @pytest.mark.integration tests
 │                                   when no Groww credentials are found in .env
 └─ fixtures: groww_client (session-scoped, real auth), sample_symbols, test_symbol,
              integration_test_config
```

| Test file | Covers | Style |
|---|---|---|
| `test_groww_connection.py` | Auth, retry, error messages | Mocked |
| `test_indicators.py` | RSI, wick %, RSI-range validation | Pure unit |
| `test_scanner.py` | Phase 2 rule engine, OHLCV parsing/validation | Mocked |
| `test_sentiment.py` | Nifty sentiment thresholds + **regression guard on exact symbol/interval passed to the API call** | Mocked |
| `test_intraday_screening.py` | Gainer/loser ranking, error skipping + **regression guard on symbol/interval** | Mocked |
| `test_spot_validation.py` | Breakout/RSI/wick validation + **regression guard on symbol/interval** | Mocked |
| `test_option_confirmation.py` | Hull Suite, SuperTrend, strike selection, spread/OI/volume gating | Mocked |
| `test_phase3_to_phase4_handoff.py` | `Phase4Handoff` construction/validation | Mocked |
| `test_integration.py` | Live OHLCV fetch, live auth | **Live** — gated by `@pytest.mark.integration`, runs only when `.env` credentials are present |
| `test_symbol_formats.py` | Symbol-format discovery | **Live network** (unconditional `requests.get` to Groww's public instruments CSV) — **not gated**, a known gap (see [PROJECT_STATUS.md](PROJECT_STATUS.md)) |

As of the last full run: **178 tests collected, 176 passing, 2 failing** (both cosmetic message-string assertions in `test_option_confirmation.py`, not logic bugs — see [PROJECT_STATUS.md](PROJECT_STATUS.md)).

Two files matching pytest's default `test_*.py` glob — `test_option_chain_correct.py` and `test_option_chain_final.py` — are exploration scripts, not real test suites (0 test items each); importing them executes live, credentialed API calls as a side effect of collection. See §8.

## 8. Current implementation map

| Capability | Status |
|---|---|
| Groww auth (TOTP + approval flow) | **Implemented**, live-verified |
| F&O universe download | **Implemented**, live-verified (233 underlyings as of last check, including some non-equity/placeholder entries — see [PROJECT_STATUS.md](PROJECT_STATUS.md)) |
| Daily OHLCV fetch + Phase 2 rule engine | **Implemented**, but orphaned — not called from `main.py` |
| Nifty sentiment detection | **Implemented**, live-verified, bug-fixed 2026-07-19 |
| Top-5 gainer/loser screening | **Implemented**, live-verified, bug-fixed 2026-07-19 |
| Spot breakout/RSI/wick validation | **Implemented**, bug-fixed 2026-07-19 (interval only; not yet re-verified live end-to-end on a trading day) |
| Manual news-verification gate | **Implemented** (deliberately manual — an `input()` prompt in `main.py`) |
| Hull Suite / SuperTrend | **Implemented** in isolation, unit-tested, **not wired into `main.py`** |
| Option chain fetch + near-ITM strike selection + spread/OI/volume gating | **Implemented** in isolation, unit-tested, **not wired into `main.py`** |
| Phase 3 → Phase 4 hand-off (passing qualified candidates + their 5-min candles into `option_confirmation.py`) | **Not implemented** — no code in `main.py` constructs or forwards `Phase4Handoff` |
| Order execution / broker order placement | **Not implemented, not designed** |
| Position sizing / stop-loss / target management | **Not implemented, not designed** |
| Persistence of scan results (DB, file log, etc.) | **Not implemented** — console output only |
| Scheduling (auto-running at 2:55 PM / 3:20 PM) | **Not implemented** — manual invocation + manual `input()` gate |

## 9. Planned future modules

These are inferred from the existing code's own structure and comments, not newly invented here — see [ROADMAP.md](ROADMAP.md) for sequencing:

- **`main.py` Phase 4 integration** — construct `Phase4Handoff` from Phase 3's qualified candidates (forwarding the 5-min candles `spot_validation.py` already fetches, instead of discarding them) and call `option_confirmation.confirm_option_trade`.
- **Execution layer** — not yet designed. Would need order placement, position tracking, and a stop-loss/target mechanism, none of which exist today.
- **Persistence layer** — for audit/backtesting, scan results and confirmed trades are currently not saved anywhere.
- **Scheduler** — to remove the manual invocation + `input()` gate for the parts of the workflow that don't require human judgment (the news-verification step itself should very likely remain manual per strategy design — see [PRD.md](PRD.md)).

---
*Cross-references: [AI_CONTEXT.md](AI_CONTEXT.md) (rules) · [PRD.md](PRD.md) (strategy rules this architecture implements) · [PROJECT_STATUS.md](PROJECT_STATUS.md) (current state, blockers, test results) · [ROADMAP.md](ROADMAP.md) (sequencing) · [CHANGELOG.md](CHANGELOG.md) (history).*
