# BTST Sniper

A lightweight, rule-based scanner for NSE F&O BTST opportunities. It verifies Groww access, downloads the NSE F&O underlying-symbol universe, then scans for intraday trading setups based on technical criteria.

## Phase 2: Scanner Engine

The scanner evaluates each NSE F&O underlying against 6 technical rules to identify qualifying stocks. Results are sorted by volume ratio and printed in a clean table format.

### BTST Rules

A stock qualifies only if **all 6 rules pass**:

1. **Rule 1**: Close > 20-period SMA
2. **Rule 2**: 20 SMA > 50 SMA
3. **Rule 3**: Today's close breaks above the previous 20-day high (excluding today's candle)
4. **Rule 4**: Today's volume ≥ 1.5× average volume of the previous 20 sessions
5. **Rule 5**: ATR(14) / Close < configurable threshold (default: 1.5%)
6. **Rule 6**: Daily turnover (close × volume) ≥ configurable minimum (default: 50M INR)

### Example Output

```
Groww connection successful. NSE F&O access is enabled.
Active segments: CASH, FNO
NSE F&O underlyings downloaded: 225

Scanning for BTST opportunities...

Symbol   Close      20-SMA     50-SMA     20-High    Vol Ratio  ATR%     Turnover       
------------------------------------------------------------------------------------------------------
RELIANCE 2500.50    2450.25    2400.00    2480.00    2.10       1.20     375000000.00   
INFY     1850.75    1820.50    1800.00    1840.00    1.85       1.10     185000000.00   

Qualifying stocks: 2
```

## Setup

1. Install Python 3.9 or later and [uv](https://docs.astral.sh/uv/).
2. Clone this repository, then run `uv sync`.
3. Copy `.env.example` to `.env`.
4. Create a Groww Trading API key and secret, then place them in `.env`.
5. Run `uv run python main.py`.

Groww API-key approval is required each trading day. This project uses the API key and secret flow; no credentials are stored in source code.

## Configuration

All credentials and scanner thresholds live in `.env` and `scanner.py`:

### `.env` (Credentials)

```env
GROWW_API_KEY=your_api_key
GROWW_API_SECRET=your_api_secret
```

`.env` is ignored by Git. Do not commit it.

### `scanner.py` (Scanner Configuration)

Edit the `CONFIG` dictionary in [scanner.py](scanner.py) to customize scanning criteria:

```python
CONFIG = {
    'SMA_FAST': 20,                  # Fast SMA period (Rule 1, 2)
    'SMA_SLOW': 50,                  # Slow SMA period (Rule 2)
    'BREAKOUT_LOOKBACK': 20,         # Lookback for breakout level (Rule 3)
    'ATR_PERIOD': 14,                # ATR period (Rule 5)
    'MIN_VOLUME_RATIO': 1.5,         # Min volume multiplier (Rule 4)
    'MAX_ATR_PERCENT': 0.015,        # Max ATR % threshold (Rule 5) — 1.5%
    'MIN_TURNOVER': 50_000_000,      # Min daily turnover in INR (Rule 6) — 50M
}

LOOKBACK_DAYS = 100                  # Historical data window
DEBUG = False                         # Set True to enable debug output
```

## Running the Scanner

```bash
uv run python main.py
```

The scanner will:
1. Verify Groww credentials and F&O access
2. Download the current NSE F&O universe
3. Fetch historical OHLCV data for each underlying
4. Evaluate each stock against all 6 rules
5. Print qualifying stocks sorted by volume ratio (highest first)

## Error Handling

The connection test retries temporary API failures three times. The scanner gracefully skips symbols with insufficient data and continues processing. It prints actionable messages for missing credentials, unapproved API keys, network failures, missing F&O access, or data validation issues. No stack traces are printed during normal use.

## Tests

Run `uv run python -m unittest`.

All unit tests are mocked—they do not call the live Groww API. Tests validate:
- Technical indicator calculations (SMA, ATR)
- Data validation logic
- Rule evaluation (all 6 rules, all combinations)
- Result building and filtering
- Output formatting
