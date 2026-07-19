# Architecture — BTST Sniper

> Ground truth is the code. This document reflects the repository as verified during the 2026-07-19 review/fix/build session. See [PROJECT_STATUS.md](PROJECT_STATUS.md) for what's currently implemented vs. planned, and [AI_CONTEXT.md](AI_CONTEXT.md) for the rules governing changes to this architecture.

---

## 1. System overview

BTST Sniper is a single-process, script-driven Python CLI application. It has no server component, no database, and no scheduler. `main.py`'s live run has no persistence layer; a separate, offline `backtest.py` run does write a CSV report (see §3.1). Each `main.py` run is a fresh, synchronous, top-to-bottom execution against the live Groww API, spanning connection → sentiment → screening → spot validation → option confirmation → trade decision. Two further modules exist but are **not called from `main.py`**: `backtest.py`/`backtest_data.py` (an offline historical replay tool, invoked separately) and `execution.py` (a dry-run-only order builder/logger, also not yet wired into the live run — see §9).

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
| `trade_decision.py` | Phase 5 | **Yes** | Final trade eligibility: duplicate-trade prevention, fixed-amount capital allocation (with optional shared daily pool), and the approved time-based exit-window computation. Takes no client/broker argument — a pure function of its inputs plus an injected `DecisionStore`, safely reusable by the backtesting engine |
| `backtest_data.py` | Phase 6 | No (offline tool) | Chunked historical-candle fetch (works around the API's 30/90/180-day per-request duration caps) and historical option-chain/exit-price reconstruction via `get_contracts` + FNO-segment historical candles, since `get_option_chain` has no historical mode |
| `backtest.py` | Phase 6 | No (offline tool) | Day-by-day replay orchestrator: re-runs Stages A/C/D and the Trade Decision Engine against real historical data with `as_of` set to each simulated day, computes each approved decision's actual P&L at its exit window, and produces a report (console text + CSV) |
| `execution.py` | Phase 7 | No (not yet wired) | Builds the exact `place_order` payload an approved `TradeDecision` requires (`PRODUCT_NRML`, real `broker_trading_symbol`) and logs it; dry-run only (`config['DRY_RUN']`, default `True`) — no code path here calls `place_order` unless that flag is explicitly flipped. `PendingExitStore` (JSON-file-backed) tracks entries awaiting their next-day exit window across a process restart |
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

**Note:** the flow ends here today. Approved `TradeDecision` objects (each carrying its exit deadline) are printed and the process exits — nothing executes an order or triggers the exit. `execution.py` exists (§9) but is not called from this flow yet.

### 3.1 Backtesting flow (offline, separate from `main.py`)

`backtest.run_backtest(client, symbols, config, start_date, end_date)` replays the same Stage A/C/D + Trade Decision Engine logic once per historical trading day, with every function's `as_of` parameter set to that simulated day instead of the wall clock:

```mermaid
sequenceDiagram
    participant U as User (runs backtest.py)
    participant BT as backtest
    participant BD as backtest_data
    participant SE as sentiment / intraday_screening / spot_validation
    participant OC as option_confirmation
    participant TD as trade_decision
    participant G as Groww API

    U->>BT: run_backtest(client, symbols, config, start, end)
    loop each trading day D (weekends skipped)
        BT->>SE: get_nifty_sentiment / get_top_gainers_losers / validate_spot_chart(..., as_of=D)
        SE->>G: get_historical_candles (CASH, as-of D's session)
        BT->>OC: confirm_option_trade(..., as_of=D, chain_fetcher=historical)
        OC->>BD: get_historical_option_snapshot(client, symbol, expiry, spot, D, config)
        BD->>G: get_contracts + get_historical_candles (FNO, chunked)
        BT->>TD: make_trade_decision(option, config, fresh InMemoryDecisionStore for D)
        BT->>BD: get_historical_exit_price(client, contract, exit_window, deadline)
        BD->>G: get_historical_candles (FNO, next trading day's exit window)
    end
    BT-->>U: BacktestReport (per-trade P&L, win rate, equity curve) + CSV
```

A fresh `InMemoryDecisionStore` is created for every simulated day (not shared across days), which is what makes duplicate-trade prevention and capital-pool exhaustion behave identically to a live run without any cross-day leakage. See [PRD.md](PRD.md) §12 for the three documented limitations (news-gate skipped, spread gate not enforced, current-day universe used throughout).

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
├── backtest_data.py               # Phase 6: chunked historical fetch + chain reconstruction
├── backtest.py                    # Phase 6: day-by-day replay orchestrator + report
├── execution.py                   # Phase 7: dry-run order builder + PendingExitStore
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
| `client.get_historical_candles(exchange, segment, groww_symbol, start_time, end_time, candle_interval)` | `scanner.fetch_ohlcv`, `sentiment.get_nifty_sentiment`, `intraday_screening.calculate_symbol_pct_change`, `spot_validation.get_previous_day_high_low`, `spot_validation.get_intraday_rsi_and_wicks`, `backtest_data.fetch_historical_candles_chunked` | OHLCV candles, daily and 5-minute. Confirmed live (2026-07-19) this also returns real historical OHLCV **and open interest** for FNO option contracts (segment `FNO`, `groww_symbol` from `get_contracts`), back to 2020, subject to per-request duration caps: 30 days at 1-5min, 90 at 10-30min, 180 at hourly+ — `backtest_data.py` chunks around these |
| `client.get_option_chain(exchange, underlying, expiry_date)` | `option_confirmation.get_option_chain_for_symbol` | Strike/bid-ask/OI/volume/`trading_symbol` data. **Live snapshot only** — no historical-by-date mode exists; `backtest_data.get_historical_option_snapshot` reconstructs an equivalent for a past date instead |
| `client.get_contracts(exchange, underlying_symbol, expiry_date)` | `backtest_data.get_historical_option_snapshot` | Enumerates an expiry's option contract symbols in `get_contracts`-format (e.g. `NSE-RELIANCE-28Jul26-1330-CE`) — used as the `groww_symbol` for historical FNO candle fetches. Distinct from the exchange `trading_symbol` format (e.g. `RELIANCE26JUL1330CE`) returned inside a live option-chain quote |
| `client.place_order(validity, exchange, order_type, product, quantity, segment, trading_symbol, transaction_type, ...)` | `execution.execute_entry` / `execute_exit` | Order placement. **Only called when `config['DRY_RUN']` is explicitly `False`** — the default and only mode exercised by this codebase's tests logs the built order instead |

**Hard rule:** `candle_interval` and other enum-like parameters must be passed via `GrowwAPI.CANDLE_INTERVAL_*` constants, never hand-typed strings — a hand-typed `'5min'` shipped in three call sites and was rejected outright by the live API. Fixed 2026-07-19; see [CHANGELOG.md](CHANGELOG.md).

### 5.2 Internal module contracts

- **OHLCV candle dict** (post-parsing, used across Phase 2/3): `{'date': str, 'open': float, 'high': float, 'low': float, 'close': float, 'volume': int}`, oldest-first.
- **Gainer/loser dict** (`intraday_screening.py`): `{'symbol': str, 'pct_change': float, 'open': float, 'current': float}`.
- **`validate_spot_chart` return** (`spot_validation.py`): `(is_valid: bool, reason: Optional[str], details: Optional[dict])`. On success, `details` is `{'current_price', 'closes_5min', 'highs_5min', 'lows_5min'}` — this is what `main.py` forwards into Phase 4, avoiding a second live fetch for the same candles.
- **Confirmed-option dict** (`option_confirmation.confirm_option_trade`, on success): `{symbol, trade_type, strike, option_symbol, broker_trading_symbol, bid, ask, spread_pct, hull_suite, supertrend_level, spot_price, oi, volume, expiry, lot_size, timestamp}`. This is also the exact input shape `trade_decision.make_trade_decision` expects. `broker_trading_symbol` is Groww's real exchange trading symbol (from the option-chain quote's own `trading_symbol` field); `option_symbol` is a synthesized display string only — `execution.py` uses exclusively the former. `lot_size` is the exchange-defined lot size looked up via `get_lot_size`/`client.get_instrument_by_groww_symbol` (e.g. 500 for RELIANCE), or `None` if that lookup failed.
- **`TradeDecision`** (`trade_decision.py`, frozen dataclass): `{symbol, trade_type, eligible, reason, trade_date, decision_time, allocated_capital, quantity, option_symbol, strike, ask, expiry, exit_rule, exit_window_start, exit_window_end, exit_deadline, broker_trading_symbol, lot_size, lots}`. Exit-window fields are only populated when `eligible=True`. `trade_date` is derived from the confirmed option's own `timestamp`, never from `datetime.now()`, so the function is safely replayable for backtesting. `quantity` is always `lot_size * lots` (added 2026-07-19) — never a raw share-style count.
- **`DecisionStore`** (`trade_decision.py`, ABC): pluggable duplicate-trade and capital-pool tracking (`has_traded`, `remaining_capital`, `record`). `InMemoryDecisionStore` is the default, process-local implementation; `backtest.py` constructs a fresh one per simulated day. A persistence-backed store could implement the same interface without touching `make_trade_decision`.
- **`CapitalAllocator`** (`trade_decision.py`, ABC): pluggable capital-sizing strategy (`allocate`). `FixedAmountAllocator` implements the approved rule — it returns a capital *ceiling*; `make_trade_decision` then sizes the actual whole-lot quantity against that ceiling (see §6, `LOTS_PER_TRADE`).
- **`BacktestTrade` / `BacktestReport`** (`backtest.py`, dataclasses): one approved `TradeDecision` replayed against its actual historical outcome (`entry_ask`, `exit_price`, `exit_price_approximated`, `pnl`), aggregated into a report with `total_pnl`/`win_rate`/`equity_curve` properties, `format_backtest_report` (console text, always including the news-gate caveat) and `write_backtest_report_csv`.
- **Order-payload dict** (`execution.build_entry_order`/`build_exit_order`): exactly `place_order`'s kwarg shape (`validity, exchange, order_type, product, quantity, segment, trading_symbol, transaction_type`), built from a `TradeDecision`. Raises `ValueError` for an ineligible decision or one missing `broker_trading_symbol`, rather than guessing.

## 6. Configuration

All tunable parameters live in one place: the `CONFIG` dict at the top of `scanner.py`, imported by every phase. It is a plain `dict`, not validated by any schema.

| Key | Default | Used by | Phase |
|---|---|---|---|
| `SMA_FAST`, `SMA_SLOW`, `BREAKOUT_LOOKBACK`, `ATR_PERIOD`, `MIN_VOLUME_RATIO`, `MAX_ATR_PERCENT`, `MIN_TURNOVER`, `VOLUME_LOOKBACK_DAYS` | various | `scanner.py` rule engine | 2 (legacy, unused by `main.py`) |
| `NIFTY_BULLISH_THRESHOLD` / `NIFTY_BEARISH_THRESHOLD` | +0.30% / −0.30% | `sentiment.py` | 3 |
| `RSI_PERIOD`, `RSI_CALL_MIN/MAX`, `RSI_PUT_MIN/MAX`, `MAX_WICK_PERCENT` | 14, [50,75], [25,45], 30% | `spot_validation.py`, `indicators.py` | 3 |
| `HULL_SUITE_LENGTH`, `SUPERTREND_PERIOD`, `SUPERTREND_MULTIPLIER` | 32, 10, 3.0 | `option_confirmation.py` | 4 |
| `MAX_SPREAD_PERCENT`, `NEAR_ITM_DISTANCE_PCT`, `MIN_OPEN_INTEREST`, `MIN_VOLUME_LOTS` | 2.0%, 2.0%, 100, 50 | `option_confirmation.py` | 4 |
| `MAX_CAPITAL_PER_TRADE` | ₹20,000 | `trade_decision.py` (`FixedAmountAllocator`) — a ceiling, not a spend target | 5 |
| `LOTS_PER_TRADE` | `1` | `trade_decision.py` (`make_trade_decision`) — whole exchange lots per trade; quantity is always `lot_size * LOTS_PER_TRADE` | 5 |
| `TOTAL_CAPITAL` | `None` (unlimited) | `trade_decision.py` (`InMemoryDecisionStore`) | 5 |
| `DRY_RUN` | `True` | `execution.py` — must stay `True` until an explicit, separate decision to go live | 7 |
| `ORDER_TYPE`, `ORDER_PRODUCT`, `ORDER_VALIDITY` | `MARKET`, `NRML`, `DAY` | `execution.py` order builder | 7 |
| `PENDING_EXIT_STORE_PATH` | `pending_exits.json` | `execution.PendingExitStore` | 7 |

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
| `test_backtest_data.py` | Chunked historical fetch (splitting, dedup, per-chunk failure isolation), historical option-chain/exit-price reconstruction | Mocked |
| `test_backtest.py` | Day-by-day replay orchestration (fresh store per day, per-day failure isolation), P&L/win-rate/equity-curve arithmetic, report formatting/CSV output | Mocked (patches `backtest.py`'s own collaborator references) |
| `test_execution.py` | Order-payload construction (`NRML` not `MIS`, `broker_trading_symbol` not `option_symbol`), dry-run never calls `place_order`, `PendingExitStore` round-trip, exit-window-arrived/late scheduling | Mocked |
| `test_integration.py` | Live OHLCV fetch, live auth | **Live** — gated by `@pytest.mark.integration`, runs when `.env` credentials are present (they are, in this repo's local setup) |

As of the last full run: **271 tests collected, 271 passing, 0 failing** — the suite is fully green.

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
| Backtesting Engine (replay Stages A/C/D + Trade Decision Engine against real history, P&L report) | **Implemented** (`backtest.py`, `backtest_data.py`) — not yet run against a real multi-week range |
| Order execution / broker order placement | **Implemented as dry-run only** (`execution.py`) — builds and logs the exact order; `place_order` is never called unless `DRY_RUN` is explicitly set to `False`. Not yet wired into `main.py` |
| Actually triggering the exit at the computed deadline | **Implemented as a scheduler entry point** (`execution.run_pending_exits`), dry-run only — must be invoked by an external cron/scheduled task; nothing inside this codebase calls it automatically yet |
| Position sizing beyond fixed-amount capital allocation | **Not implemented, not specified** (portfolio-level exposure) |
| Persistence of scan results / trade decisions (DB, file log, etc.) | **Partially implemented** — a backtest run writes a CSV report; `execution.PendingExitStore` persists only the minimal state needed to survive a restart between entry and exit, not a full audit trail; live scan console output is otherwise not saved anywhere |
| Scheduling (auto-running at 2:55 PM / 3:20 PM) | **Not implemented** — manual invocation + manual `input()` gate |

## 9. Planned future modules

These are inferred from the existing code's own structure and comments, not newly invented here — see [ROADMAP.md](ROADMAP.md) for sequencing:

- **Wiring `execution.py` into `main.py`** — the dry-run order builder exists and is unit-tested but is not yet called as a step in the live workflow; today it must be invoked separately.
- **Live order placement (Phase 8)** — flipping `DRY_RUN` to `False` is a deliberate, separate future decision, not an incidental config change; requires reviewing dry-run output across real trading days first.
- **A live-triggered scheduler** for `execution.run_pending_exits` — today it must be invoked manually or via an external cron/scheduled task at the right morning wall-clock time.
- **Full persistence layer (Phase 9)** — a queryable audit trail for live scan results, trade decisions, and executed trades; today only backtest CSV reports and the minimal `PendingExitStore` exist.
- **Scheduler** for the time-boxed steps that don't require human judgment (the news-verification step itself should very likely remain manual per strategy design — see [PRD.md](PRD.md)).
- **Legacy Phase 2 disposition** — an explicit decision (keep as an alternate mode with its own entry point, or remove) is still pending; it remains dead code with a latent bug (`LOOKBACK_DAYS = 1` incompatible with its own 55-candle minimum) in the meantime.

---
*Cross-references: [AI_CONTEXT.md](AI_CONTEXT.md) (rules) · [PRD.md](PRD.md) (strategy rules this architecture implements) · [PROJECT_STATUS.md](PROJECT_STATUS.md) (current state, blockers, test results) · [ROADMAP.md](ROADMAP.md) (sequencing) · [CHANGELOG.md](CHANGELOG.md) (history).*
