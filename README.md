# BTST Sniper

A rule-based BTST (Buy Today, Sell Tomorrow) options scanner for NSE F&O stocks, built on the Groww Trading API. It screens the market at fixed points in the trading day, confirms candidates against a defined set of technical rules, and produces a shortlist of trade decisions for a human to act on. **It does not place orders or manage risk on its own** — see [PRD.md](PRD.md) for exactly what is and isn't implemented.

For the full picture (architecture, strategy rules, current implementation status, roadmap), start with [AI_CONTEXT.md](AI_CONTEXT.md) — it links to everything else.

## What it does

Running `main.py` walks through five steps, in order:

1. **Market sentiment** — Nifty50 intraday % change, classified BULLISH / BEARISH / NEUTRAL.
2. **Intraday screening** — ranks all NSE F&O underlyings by intraday % change; takes the top 5 gainers (CALL candidates) and top 5 losers (PUT candidates).
3. **Spot chart validation** — for each candidate: must have broken the previous day's high (CALL) or low (PUT), have RSI(14) in the qualifying range, and show no long-wick indecision candles. A **manual news-verification checkpoint** sits before this step by design — the script pauses for you to check quarterly results, AGM/corporate actions, and news before continuing.
4. **Option confirmation** — for each spot-qualified candidate: fetches the option chain, selects a valid near-ITM strike (spread/OI/volume gates), and confirms directional alignment against Hull Suite and SuperTrend.
5. **Trade decision** — applies final eligibility (duplicate-trade prevention, fixed capital allocation per trade) and produces a standardized decision, including the mandatory **time-based exit window** (09:15–09:18, hard deadline 09:20, the next trading day) — this strategy has no price-based stop-loss or target; the exit is unconditional on P&L.

The full, exact rule set is in [PRD.md](PRD.md) §5–8. Nothing beyond this pipeline exists yet — no order placement, no broker integration, no automated exit execution. Current implementation status (what's live-verified vs. built-but-not-wired) is tracked in [PROJECT_STATUS.md](PROJECT_STATUS.md).

## Setup

1. Install Python 3.9+ and [uv](https://docs.astral.sh/uv/).
2. Clone this repository, then run `uv sync`.
3. Copy `.env.example` to `.env` and add your Groww API key/secret:
   ```env
   GROWW_API_KEY=your_api_key
   GROWW_API_SECRET=your_api_secret
   ```
   `.env` is gitignored — never commit it, and never paste real credentials into any other file (including scratch/setup scripts).
4. Groww API-key approval is required each trading day — see Groww's dashboard.
5. Run `uv run python main.py`.

## Configuration

All tunable parameters live in the `CONFIG` dict in [scanner.py](scanner.py), grouped by which phase uses them (sentiment thresholds, RSI/wick ranges, Hull Suite/SuperTrend periods, option liquidity gates, capital allocation). See [ARCHITECTURE.md](ARCHITECTURE.md) §6 for the full reference table. Changing a threshold is a strategy decision, not a routine config tweak — see [PRD.md](PRD.md) §13 before doing so.

## Running

```bash
uv run python main.py
```

The manual news-verification prompt (step 3 above) will pause the run with `Press ENTER to continue...` — this is intentional, not a hang.

## Tests

```bash
uv run python -m pytest -q
```

Most tests are fully mocked and require no credentials or network access. A subset does require live Groww credentials:
- `test_integration.py` is marked `@pytest.mark.integration` and auto-skips if `.env` has no credentials (see `conftest.py`).
- Scripts under [scripts/](scripts/) make live calls when run directly, but are not part of the automated test suite.

## Project layout

Production modules are flat in the repository root (`groww_connection.py`, `universe.py`, `sentiment.py`, `intraday_screening.py`, `spot_validation.py`, `option_confirmation.py`, `hull_suite.py`, `supertrend.py`, `trade_decision.py`, `main.py`), each paired with a `test_*.py`. One-off debug/exploration scripts used during development live in [scripts/](scripts/) and are not part of the pipeline. Superseded historical status docs are archived under [docs/archive/](docs/archive/). Full structure, module responsibilities, and data flow: [ARCHITECTURE.md](ARCHITECTURE.md).

**Note on `scanner.py`:** it holds the shared `CONFIG` used by every phase, plus an earlier 6-rule daily scanner (`scan_symbols` and related functions) that predates the current sentiment-driven workflow above and is no longer called from `main.py`. Its disposition (keep as an explicit alternate mode, or retire) hasn't been decided yet — see [PROJECT_STATUS.md](PROJECT_STATUS.md).

## Documentation

| Doc | Purpose |
|---|---|
| [AI_CONTEXT.md](AI_CONTEXT.md) | Start here — project orientation for any contributor (human or AI) |
| [PRD.md](PRD.md) | The complete, approved strategy specification |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Modules, data flow, configuration, test architecture |
| [PROJECT_STATUS.md](PROJECT_STATUS.md) | Current implementation status, blockers, test results |
| [ROADMAP.md](ROADMAP.md) | What's built, what's next |
| [CHANGELOG.md](CHANGELOG.md) | History of changes |
| [CONTRIBUTING_AI.md](CONTRIBUTING_AI.md) | Rules for AI agents contributing to this repo |
