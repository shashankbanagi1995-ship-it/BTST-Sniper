# Architecture — BTST Sniper

> Ground truth is the code. This document reflects the repository as verified during the 2026-07-19 review/fix/build session. See [PROJECT_STATUS.md](PROJECT_STATUS.md) for what's currently implemented vs. planned, and [AI_CONTEXT.md](AI_CONTEXT.md) for the rules governing changes to this architecture.

---

## 1. System overview

BTST Sniper is a single-process, script-driven Python CLI application. It has no server component, no database, no scheduler, and no persistence layer. Each run is a fresh, synchronous, top-to-bottom execution of `main.py` against the live Groww API, now spanning connection → sentiment → screening → spot validation → option confirmation → trade decision.

```mermaid
flowchart TD
    A[main.py] --> B[groww_connection.py<br/>auth + retry]
    A --> C[universe.py<br/>NSE F&O symbol list, EQ-filtered]
    A --> D[sentiment.py<br/>Nifty50 sentiment]
    A --> E[intraday_screening.py<br/>Top 5 gainers/losers]
    A --> F[spot_validation.py<br/>breakout + RSI + wick]
    A --> G[option_confirmation.py<br/>chain + strike + indicators]
    A --> H[trade_decision.py<br/>eligibility + capital + exit window]
    F --> I[indicators.py<br/>RSI, wick %]
    G --> J[hull_suite.py]
    G --> K[supertrend.py]
    F -. forwards 5-min candles .-> G
    G -. confirmed option dict .-> H

    subgraph Phase2["Phase 2 — legacy, NOT called from main.py"]
        L[scanner.py<br/>6-rule daily engine]
    end

    B -. shared client .-> D
    B -. shared client .-> E
    B -. shared client .-> F
    B -. shared client .-> G
    scanner_config[scanner.py CONFIG dict] -. imported by .-> D
    scanner_config -. imported by .-> E
    scanner_config -. imported by .-> F
    scanner_config -. imported by .-> G
    scanner_config -. imported by .-> H
```

The one piece of cross-phase coupling that remains: `scanner.py`'s module-level `CONFIG` dictionary is imported as the shared configuration object by every phase, even though `scanner.py` itself also still contains orphaned Phase 2 legacy code no longer on the active call path (see §9).

## 2. Module responsibilities

| Module | Phase | Called from `main.py`? | Responsibility |
|---|---|:---:|---|
| `groww_connection.py` | Infra | Yes | Credential loading (`.env`), TOTP/approval-key → access-token exchange, retry wrapper, F&O-segment connectivity check |
| `universe.py` | Infra | Yes | Downloads Groww's full instrument list; extracts unique NSE underlyings that have both an F&O contract **and** a real NSE CASH `'EQ'` listing (excludes indices and placeholder/test instruments) |
| `indicators.py` | Shared | Indirectly (via `spot_validation.py`) | Pure functions: RSI (Wilder smoothing), candle wick %, RSI-range validation for CALL/PUT |
| `scanner.py` | Phase 2 (legacy) + shared config | `CONFIG` dict: yes. `scan_symbols`/rule engine: **no** | Owns the single shared `CONFIG` dict used by every phase; also still contains the original 6-rule daily SMA/breakout/ATR/turnover scanner, which `main.py` no longer calls (disposition undecided, see [PROJECT_STATUS.md](PROJECT_STATUS.md)) |
| `sentiment.py` | Phase 3 | Yes | Nifty50 intraday % change → `BULLISH` / `BEARISH` / `NEUTRAL` |
| `intraday_screening.py` | Phase 3 | Yes | Ranks all F&O underlyings by intraday % change; returns top-5 gainers (CALL candidates) and top-5 losers (PUT candidates) |
| `spot_validation.py` | Phase 3 | Yes | Per-candidate check: previous-day breakout, 14-period RSI on 5-min closes, long-wick rejection; on success, forwards the spot price and 5-min closes/highs/lows onward so Phase 4 doesn't need a second live fetch |
| `hull_suite.py` | Phase 4 | Indirectly (via `option_confirmation.py`) | Canonical Hull Moving Average (HMA), batch and streaming (`HullSuiteCalculator`) |
| `supertrend.py` | Phase 4 | Indirectly (via `option_confirmation.py`) | Canonical SuperTrend (Wilder ATR + band ratchet), batch and streaming (`SuperTrendCalculator`) |
| `option_confirmation.py` | Phase 4 | **Yes** | Option-chain fetch/validation, near-ITM strike selection, spread/OI/volume gating, Hull Suite + SuperTrend directional-alignment confirmation |
| `trade_decision.py` | Phase 5 | **Yes** | Final trade eligibility: duplicate-trade prevention, fixed-amount capital allocation (with optional shared daily pool), and the approved time-based exit-window computation. Takes no client/broker argument — a pure function of its inputs plus an injected `DecisionStore`, safely reusable by a future backtesting engine |
| `main.py` | Orchestration | — | Entry point; orchestrates the full pipeline: auth → universe → sentiment → gainers/losers → manual news gate → spot validation → option confirmation → trade decision → print approved decisions |
| `conftest.py` | Test infra | — | Pytest fixtures/markers; `@pytest.mark.integration` tests skip automatically when Groww credentials are absent |

## 3. Data flow (current live path)

```mermaid
sequenceDiagram
    participant U as User (runs main.py)
    participant M as main.py
    participant GC as groww_connection
    participant UN as universe
    participant SE as sentiment
    participant IS as intraday_screening
    participant SV as spot_validation
    participant OC as option_confirmation
    participant TD as trade_decision
    participant G as Groww API

    U->>M: python main.py
    M->>GC: connect() + check_connection(client)
    GC->>G: auth + get_user_profile()
    M->>UN: download_nse_fno_universe(client)
    UN->>G: get_all_instruments()
    UN-->>M: NSE F&O underlyings with a real CASH 'EQ' listing

    M->>SE: get_nifty_sentiment(client, thresholds)
    SE->>G: get_historical_candles(NSE-NIFTY, 5minute, today)
    SE-->>M: BULLISH / BEARISH / NEUTRAL

    M->>IS: get_top_gainers_losers(client, symbols, top_n=5)
    loop each F&O underlying
        IS->>G: get_historical_candles(NSE-{symbol}, 5minute, today)
    end
    IS-->>M: top-5 gainers, top-5 losers

    Note over M,U: Manual gate — user presses ENTER after<br/>verifying quarterly results / AGM / news

    loop each gainer (CALL) / loser (PUT)
        M->>SV: validate_spot_chart(client, symbol, trade_type, CONFIG)
        SV->>G: daily candle (prev high/low) + 5-min candles (RSI/wicks)
        SV-->>M: (is_valid, reason, details) -- details carries spot price + 5-min closes/highs/lows
    end

    loop each spot-qualified candidate
        M->>OC: confirm_option_trade(client, symbol, trade_type, spot_price, closes, highs, lows, CONFIG)
        OC->>G: get_option_chain(exchange, underlying, expiry)
        OC-->>M: (is_confirmed, message, confirmed_option | None)
    end

    loop each confirmed option
        M->>TD: make_trade_decision(confirmed_option, CONFIG, decision_store)
        TD-->>M: TradeDecision (eligible, capital, quantity, exit window)
    end

    M-->>U: printed approved trade decisions, no orders placed
```

**Note:** the flow ends here today. Approved `TradeDecision` objects (each carrying its exit deadline) are printed and the process exits — nothing executes an order or triggers the exit. See §9.

## 4. Folder structure

```
BTST-Snipper/
├── main.py                        # Entry point — full Phase 3→4→5 orchestration
├── groww_connection.py            # Auth, retry, connection check
├── universe.py                    # F&O underlying universe download (EQ-filtered)
├── indicators.py                  # RSI / wick % primitives
├── scanner.py                     # Shared CONFIG + legacy Phase 2 6-rule engine
├── sentiment.py                   # Phase 3: Nifty sentiment
├── intraday_screening.py          # Phase 3: top gainers/losers
├── spot_validation.py             # Phase 3: breakout/RSI/wick validation
├── hull_suite.py                  # Phase 4: Hull Suite MA
├── supertrend.py                  # Phase 4: SuperTrend
├── option_confirmation.py         # Phase 4: option chain + confirmation
├── trade_decision.py              # Phase 5: eligibility, capital, exit window
├── conftest.py                    # Pytest fixtures/markers
├── test_*.py                      # Mocked unit tests, one per production module
├── .env / .env.example            # Groww credentials (gitignored)
├── .gitignore                     # includes .coverage, .venv, __pycache__, etc.
├── pyproject.toml                 # Deps: growwapi, pyotp; Python >=3.9
├── README.md                      # User-facing setup/usage (current workflow)
│
├── AI_CONTEXT.md                  # AI entry point (this doc set)
├── PROJECT_STATUS.md
├── PRD.md
├── ARCHITECTURE.md                # (this file)
├── ROADMAP.md
├── CHANGELOG.md
├── CONTRIBUTING_AI.md
│
├── scripts/                       # Ad-hoc debug/exploration scripts -- NOT
│   │                               #   production code, NOT run by pytest
│   ├── README.md
│   ├── debug_fetch_ohlcv.py, discover_option_methods.py,
│   │   explore_option_chain.py, explore_option_chain_correct.py,
│   │   explore_option_chain_final.py, explore_symbol_formats.py,
│   │   find_available_options.py, inspect_instruments.py,
│   │   inspect_option_response.py, simple_api_test.py,
│   │   setup_integration_tests.bat
│
└── docs/archive/                  # Superseded historical work-session docs
    ├── README.md                  #   (completion claims here are NOT verified
    └── FINAL_VERIFICATION.md, PHASE3_IMPLEMENTATION_COMPLETE.md,          #   -- see the root doc set instead)
        SYMBOL_INVESTIGATION_RESULTS.md, GROWW_AUTH_INVESTIGATION.md,
        INTEGRATION_TESTING.md, PHASE3_PHASE4_HANDOFF_INTERFACE.md,
        PHASE3_PHASE4_INTEGRATION_COMPLETE.md, PHASE4_API_EXPLORATION_RESULTS.md,
        PHASE4_CORE_MODULES_COMPLETE.md, PHASE4_IMPLEMENTATION_CHECKLIST.md,
        PHASE4_INTEGRATION_TESTING_COMPLETE.md, PHASE4_STATUS_REPORT.md,
        QUICK_INTEGRATION_TEST_RESULTS.md
```

There is no `src/` layout — all production modules are flat in the repository root. There is no package (`pyproject.toml` sets `[tool.uv] package = false`).

## 5. Interfaces

### 5.1 Groww API surface actually used

| SDK call | Used by | Purpose |
|---|---|---|
| `GrowwAPI.get_access_token(api_key, totp=...)` / `(api_key, secret=...)` | `groww_connection.connect()` | TOTP or approval-key → access token |
| `client.get_user_profile()` | `groww_connection.check_connection()` | Verify auth + F&O segment enabled |
| `client.get_all_instruments()` | `universe.download_nse_fno_universe()` | Full instrument list (pandas DataFrame → dict records); both CASH and FNO segment records are read from this one call |
| `client.get_historical_candles(exchange, segment, groww_symbol, start_time, end_time, candle_interval)` | `scanner.fetch_ohlcv`, `sentiment.get_nifty_sentiment`, `intraday_screening.calculate_symbol_pct_change`, `spot_validation.get_previous_day_high_low`, `spot_validation.get_intraday_rsi_and_wicks` | OHLCV candles, daily and 5-minute |
| `client.get_option_chain(exchange, underlying, expiry_date)` | `option_confirmation.get_option_chain_for_symbol` | Strike/bid-ask/OI/volume data |

**Hard rule:** `candle_interval` and other enum-like parameters must be passed via `GrowwAPI.CANDLE_INTERVAL_*` constants, never hand-typed strings — a hand-typed `'5min'` shipped in three call sites and was rejected outright by the live API. Fixed 2026-07-19; see [CHANGELOG.md](CHANGELOG.md).

### 5.2 Internal module contracts

- **OHLCV candle dict** (post-parsing, used across Phase 2/3): `{'date': str, 'open': float, 'high': float, 'low': float, 'close': float, 'volume': int}`, oldest-first.
- **Gainer/loser dict** (`intraday_screening.py`): `{'symbol': str, 'pct_change': float, 'open': float, 'current': float}`.
- **`validate_spot_chart` return** (`spot_validation.py`): `(is_valid: bool, reason: Optional[str], details: Optional[dict])`. On success, `details` is `{'current_price', 'closes_5min', 'highs_5min', 'lows_5min'}` — this is what `main.py` forwards into Phase 4, avoiding a second live fetch for the same candles.
- **Confirmed-option dict** (`option_confirmation.confirm_option_trade`, on success): `{symbol, trade_type, strike, option_symbol, bid, ask, spread_pct, hull_suite, supertrend_level, spot_price, oi, volume, expiry, timestamp}`. This is also the exact input shape `trade_decision.make_trade_decision` expects.
- **`TradeDecision`** (`trade_decision.py`, frozen dataclass): `{symbol, trade_type, eligible, reason, trade_date, decision_time, allocated_capital, quantity, option_symbol, strike, ask, expiry, exit_rule, exit_window_start, exit_window_end, exit_deadline}`. Exit-window fields are only populated when `eligible=True`. `trade_date` is derived from the confirmed option's own `timestamp`, never from `datetime.now()`, so the function is safely replayable for a future backtest.
- **`DecisionStore`** (`trade_decision.py`, ABC): pluggable duplicate-trade and capital-pool tracking (`has_traded`, `remaining_capital`, `record`). `InMemoryDecisionStore` is the default, process-local implementation; a persistence-backed or backtest-scoped store can implement the same interface without touching `make_trade_decision`.
- **`CapitalAllocator`** (`trade_decision.py`, ABC): pluggable capital-sizing strategy (`allocate`). `FixedAmountAllocator` implements the approved rule.

## 6. Configuration

All tunable parameters live in one place: the `CONFIG` dict at the top of `scanner.py`, imported by every phase. It is a plain `dict`, not validated by any schema.

| Key | Default | Used by | Phase |
|---|---|---|---|
| `SMA_FAST`, `SMA_SLOW`, `BREAKOUT_LOOKBACK`, `ATR_PERIOD`, `MIN_VOLUME_RATIO`, `MAX_ATR_PERCENT`, `MIN_TURNOVER`, `VOLUME_LOOKBACK_DAYS` | various | `scanner.py` rule engine | 2 (legacy, unused by `main.py`) |
| `NIFTY_BULLISH_THRESHOLD` / `NIFTY_BEARISH_THRESHOLD` | +0.30% / −0.30% | `sentiment.py` | 3 |
| `RSI_PERIOD`, `RSI_CALL_MIN/MAX`, `RSI_PUT_MIN/MAX`, `MAX_WICK_PERCENT` | 14, [50,75], [25,45], 30% | `spot_validation.py`, `indicators.py` | 3 |
| `HULL_SUITE_LENGTH`, `SUPERTREND_PERIOD`, `SUPERTREND_MULTIPLIER` | 32, 10, 3.0 | `option_confirmation.py` | 4 |
| `MAX_SPREAD_PERCENT`, `NEAR_ITM_DISTANCE_PCT`, `MIN_OPEN_INTEREST`, `MIN_VOLUME_LOTS` | 2.0%, 2.0%, 100, 50 | `option_confirmation.py` | 4 |
| `MAX_CAPITAL_PER_TRADE` | ₹20,000 | `trade_decision.py` (`FixedAmountAllocator`) | 5 |
| `TOTAL_CAPITAL` | `None` (unlimited) | `trade_decision.py` (`InMemoryDecisionStore`) | 5 |

Module-level constant `LOOKBACK_DAYS` in `scanner.py` is currently `1` (set for Phase 3's intraday-only needs). This is **incompatible** with the still-present Phase 2 `scan_symbols`, whose `MIN_REQUIRED_CANDLES` requires 55+ daily candles — a latent landmine if Phase 2 code is ever re-invoked without an explicit `lookback_days` override. See [PROJECT_STATUS.md](PROJECT_STATUS.md) → Outstanding TODOs.

Credentials (`GROWW_API_KEY`, `GROWW_API_SECRET`, optional `GROWW_ACCESS_TOKEN`) live only in `.env`, loaded by `groww_connection.load_env_file()`. **Never hardcode credentials anywhere else** — a real access token and API secret were found hardcoded into `scripts/setup_integration_tests.bat`'s prompt strings during this session's cleanup and had to be sanitized; see [CHANGELOG.md](CHANGELOG.md).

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
| `test_universe.py` | F&O universe extraction, including the CASH-EQ filter | Mocked |
| `test_sentiment.py` | Nifty sentiment thresholds + regression guard on exact symbol/interval passed to the API call | Mocked |
| `test_intraday_screening.py` | Gainer/loser ranking, error skipping + regression guard on symbol/interval | Mocked |
| `test_spot_validation.py` | Breakout/RSI/wick validation, Phase 4 handoff details + regression guard on symbol/interval | Mocked |
| `test_option_confirmation.py` | Hull Suite, SuperTrend, strike selection, spread/OI/volume gating | Mocked |
| `test_phase3_to_phase4_handoff.py` | `Phase4Handoff` construction/validation | Mocked |
| `test_trade_decision.py` | Capital allocation, duplicate prevention, exit-window computation (including weekend rollover and the documented NSE-holiday limitation) | Mocked, no client dependency |
| `test_integration.py` | Live OHLCV fetch, live auth | **Live** — gated by `@pytest.mark.integration`, runs when `.env` credentials are present (they are, in this repo's local setup) |

As of the last full run: **221 tests collected, 221 passing, 0 failing** — the suite is fully green.

`scripts/` no longer contains anything pytest collects: `explore_option_chain_correct.py`, `explore_option_chain_final.py`, and `explore_symbol_formats.py` (renamed from their former `test_*.py` names, which were being accidentally collected and, in two cases, executed live API calls with zero real test items).

## 8. Current implementation map

| Capability | Status |
|---|---|
| Groww auth (TOTP + approval flow) | **Implemented**, live-verified |
| F&O universe download, EQ-filtered | **Implemented**, live-verified |
| Daily OHLCV fetch + Phase 2 rule engine | **Implemented**, but orphaned — not called from `main.py` |
| Nifty sentiment detection | **Implemented**, live-verified |
| Top-5 gainer/loser screening | **Implemented**, live-verified |
| Spot breakout/RSI/wick validation | **Implemented**; forwards 5-min candles onward |
| Manual news-verification gate | **Implemented** (deliberately manual) |
| Hull Suite / SuperTrend | **Implemented**, unit-tested, **wired into `main.py`** (via `option_confirmation.py`) |
| Option chain fetch + near-ITM strike selection + spread/OI/volume gating | **Implemented**, unit-tested, **wired into `main.py`** |
| Trade Decision Engine: duplicate prevention, capital allocation, exit window | **Implemented**, unit-tested, **wired into `main.py`** |
| Phase 3 → Phase 4 → Phase 5 hand-off | **Implemented** end-to-end (mocked dry run verified) |
| Order execution / broker order placement | **Not implemented, not designed** |
| Actually triggering the exit at the computed deadline | **Not implemented** — the deadline is computed, nothing acts on it |
| Position sizing beyond fixed-amount capital allocation | **Not implemented, not specified** (portfolio-level exposure) |
| Persistence of scan results / trade decisions (DB, file log, etc.) | **Not implemented** — console output only |
| Scheduling (auto-running at 2:55 PM / 3:20 PM) | **Not implemented** — manual invocation + manual `input()` gate |

## 9. Planned future modules

These are inferred from the existing code's own structure and comments, not newly invented here — see [ROADMAP.md](ROADMAP.md) for sequencing:

- **Execution Engine** — not yet designed. Needs order placement, position tracking, and a mechanism to actually trigger the exit at each `TradeDecision`'s computed deadline.
- **Persistence layer** — for audit/backtesting, scan results and trade decisions are currently not saved anywhere.
- **Scheduler** — to remove the manual invocation for the parts of the workflow that don't require human judgment (the news-verification step itself should very likely remain manual per strategy design — see [PRD.md](PRD.md)).
- **Legacy Phase 2 disposition** — an explicit decision (keep as an alternate mode with its own entry point, or remove) is still pending; it remains dead code with a latent bug (`LOOKBACK_DAYS = 1` incompatible with its own 55-candle minimum) in the meantime.

---
*Cross-references: [AI_CONTEXT.md](AI_CONTEXT.md) (rules) · [PRD.md](PRD.md) (strategy rules this architecture implements) · [PROJECT_STATUS.md](PROJECT_STATUS.md) (current state, blockers, test results) · [ROADMAP.md](ROADMAP.md) (sequencing) · [CHANGELOG.md](CHANGELOG.md) (history).*
