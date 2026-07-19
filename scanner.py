"""BTST Sniper - NSE F&O scanner module."""

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from growwapi import GrowwAPI

# Configuration
CONFIG = {
    # Phase 2: Daily Screening (deprecated in Phase 3)
    'SMA_FAST': 20,
    'SMA_SLOW': 50,
    'BREAKOUT_LOOKBACK': 20,
    'ATR_PERIOD': 14,
    'MIN_VOLUME_RATIO': 1.5,
    'MAX_ATR_PERCENT': 0.015,  # 1.5%
    'MIN_TURNOVER': 50_000_000,  # 50M INR
    'VOLUME_LOOKBACK_DAYS': 20,  # Lookback for average volume calculation
    
    # Phase 3: Spot Qualification Engine (BTST Sniper)
    'NIFTY_BULLISH_THRESHOLD': 0.30,      # Nifty >= +0.30% → BULLISH
    'NIFTY_BEARISH_THRESHOLD': -0.30,     # Nifty <= -0.30% → BEARISH
    'RSI_PERIOD': 14,                     # RSI calculation period (standard)
    'RSI_CALL_MIN': 50,                   # CALL entry: RSI >= 50 (overbought)
    'RSI_CALL_MAX': 75,                   # CALL entry: RSI <= 75
    'RSI_PUT_MIN': 25,                    # PUT entry: RSI >= 25
    'RSI_PUT_MAX': 45,                    # PUT entry: RSI <= 45 (oversold)
    'MAX_WICK_PERCENT': 30,               # Reject candles with wicks > 30%

    # Phase 4: Option Confirmation Engine (Technical Indicators)
    'HULL_SUITE_LENGTH': 32,              # Hull Suite MA length (WMA-based)
    'SUPERTREND_PERIOD': 10,              # SuperTrend ATR period
    'SUPERTREND_MULTIPLIER': 3.0,         # SuperTrend band multiplier
    'MAX_SPREAD_PERCENT': 2.0,            # Max bid-ask spread % for entry
    'NEAR_ITM_DISTANCE_PCT': 2.0,         # Max distance from spot for near-ITM (%)
    'MIN_OPEN_INTEREST': 100,             # Minimum OI for option
    'MIN_VOLUME_LOTS': 50,                # Minimum volume in lots

    # Phase 5: Trade Decision Engine (Capital Allocation) - approved 2026-07-19,
    # revised 2026-07-19 for lot-size-aware sizing
    'MAX_CAPITAL_PER_TRADE': 20_000,      # Ceiling per trade (INR); actual spend is ask*lot_size*LOTS_PER_TRADE
    'TOTAL_CAPITAL': None,                # Optional shared daily pool; None = unlimited
    'LOTS_PER_TRADE': 1,                  # Whole exchange lots per trade; never a fractional/raw share count

    # Phase 7: Execution Engine (dry-run only) - added 2026-07-19
    'DRY_RUN': True,                      # Must stay True until a separate, explicit decision to go live
    'ORDER_TYPE': GrowwAPI.ORDER_TYPE_MARKET,
    'ORDER_PRODUCT': GrowwAPI.PRODUCT_NRML,  # NRML, never MIS -- MIS would auto-square-off same day
    'ORDER_VALIDITY': GrowwAPI.VALIDITY_DAY,
    'PENDING_EXIT_STORE_PATH': 'pending_exits.json',
}

LOOKBACK_DAYS = 1  # Phase 3: Only today's data for intraday screening
DEBUG = False


def calculate_min_required_candles(config: Dict[str, int]) -> int:
    """Calculate minimum candles needed based on indicator lookback periods."""
    return max(config['SMA_SLOW'], config['BREAKOUT_LOOKBACK']) + 5


MIN_REQUIRED_CANDLES = calculate_min_required_candles(CONFIG)


def debug_print(message: str) -> None:
    """Print debug message if DEBUG flag is enabled."""
    if DEBUG:
        print(f"[DEBUG] {message}")


def fetch_ohlcv(
    client: Any, symbol: str, lookback_days: int = LOOKBACK_DAYS
) -> Optional[List[Dict[str, Any]]]:
    """
    Fetch OHLCV data for a symbol from Groww API.
    
    Defensive implementation that:
    - Validates input parameters
    - Handles malformed API responses gracefully
    - Returns None on any error instead of raising exceptions
    - Keeps all Groww-specific logic isolated here
    
    Args:
        client: GrowwAPI client instance
        symbol: Stock symbol (underlying_symbol from FNO, e.g., 'RELIANCE')
        lookback_days: Number of historical days to fetch
    
    Returns:
        List of dicts with keys: date, open, high, low, close, volume
        or None if API call fails or response is malformed
    """
    try:
        # Validate input symbol
        if not isinstance(symbol, str) or not symbol.strip():
            debug_print(f"Invalid symbol: {repr(symbol)}")
            return None
        
        symbol = symbol.strip()
        debug_print(f"Fetching OHLCV for {symbol}")
        
        # Calculate date range (oldest first, newest last)
        end_date = datetime.now()
        start_date = end_date - timedelta(days=lookback_days)
        start_time = start_date.strftime('%Y-%m-%d %H:%M:%S')
        end_time = end_date.strftime('%Y-%m-%d %H:%M:%S')
        
        # Construct Groww symbol format from underlying symbol
        # e.g., 'RELIANCE' -> 'NSE-RELIANCE'
        groww_symbol = f'NSE-{symbol}'
        debug_print(f"Groww symbol: {groww_symbol}")
        
        # Call Groww API to fetch historical candles
        # Note: Use SEGMENT_CASH (not FNO) to get underlying stock prices
        response = client.get_historical_candles(
            exchange=GrowwAPI.EXCHANGE_NSE,
            segment=GrowwAPI.SEGMENT_CASH,
            groww_symbol=groww_symbol,
            start_time=start_time,
            end_time=end_time,
            candle_interval=GrowwAPI.CANDLE_INTERVAL_DAY
        )
        
        # Validate response structure
        if not isinstance(response, dict):
            debug_print(f"Invalid response type for {symbol}: {type(response).__name__}")
            return None
        
        # Extract candles from response
        candles = response.get('candles')
        if not isinstance(candles, list):
            debug_print(f"No valid candles list in response for {symbol}")
            return None
        
        if len(candles) == 0:
            debug_print(f"Empty candles list for {symbol}")
            return None
        
        # Parse each candle.
        # V2 format (get_historical_candles): list of lists
        #   [timestamp_str, open, high, low, close, volume, open_interest]
        # open/open_interest may be None for equity daily candles.
        ohlcv_data = []
        for i, candle in enumerate(candles):
            try:
                if not isinstance(candle, (list, tuple)) or len(candle) < 6:
                    debug_print(f"Candle {i} for {symbol} has unexpected format: {type(candle).__name__}")
                    continue

                date_val   = candle[0]
                open_val   = candle[1]
                high_val   = candle[2]
                low_val    = candle[3]
                close_val  = candle[4]
                volume_val = candle[5]

                # Skip candles missing core price or volume data
                if any(v is None for v in [date_val, high_val, low_val, close_val, volume_val]):
                    debug_print(f"Candle {i} for {symbol} has None in core fields, skipping")
                    continue

                # open can be None for daily CASH candles; close is always
                # within [low, high] so it is a valid same-bar substitute.
                if open_val is None:
                    open_val = close_val

                # Parse OHLCV values as proper types.
                # Normalise timestamp: the V2 API returns 'YYYY-MM-DDTHH:MM:SS';
                # keep only the date portion so downstream code uses '%Y-%m-%d'.
                date_str = str(date_val).split('T')[0]
                ohlcv_data.append({
                    'date': date_str,
                    'open': float(open_val),
                    'high': float(high_val),
                    'low': float(low_val),
                    'close': float(close_val),
                    'volume': int(volume_val),
                })
            except (ValueError, TypeError, IndexError) as e:
                # Skip malformed candle and continue with next
                debug_print(f"Failed to parse candle {i} for {symbol}: {type(e).__name__}: {e}")
                continue
        
        # Ensure we got at least some valid candles
        if len(ohlcv_data) == 0:
            debug_print(f"No valid candles parsed for {symbol}")
            return None
        
        debug_print(f"Successfully fetched {len(ohlcv_data)} candles for {symbol}")
        return ohlcv_data
    
    except Exception as e:
        # Catch any unexpected exceptions and return None
        # This ensures one failed symbol never stops the entire scan
        error_type = type(e).__name__
        error_msg = str(e)
        debug_print(f"Error fetching {symbol}: {error_type}: {error_msg}")
        return None


def validate_ohlcv_data(
    ohlcv_data: List[Dict[str, Any]], min_required_candles: int = MIN_REQUIRED_CANDLES
) -> Tuple[bool, Optional[str]]:
    """
    Validate OHLCV data integrity.
    
    Returns: (is_valid: bool, reason: str or None)
    """
    if not ohlcv_data:
        return False, "No data received"

    if len(ohlcv_data) < min_required_candles:
        return (
            False,
            f"Insufficient candles: need {min_required_candles}, got {len(ohlcv_data)}",
        )

    # Check for valid prices and volume
    for i, candle in enumerate(ohlcv_data):
        # Check required fields exist
        required_fields = ["open", "high", "low", "close", "volume"]
        if not all(field in candle for field in required_fields):
            return False, f"Missing required fields in candle {i}"

        # Check prices are positive
        prices = [candle["open"], candle["high"], candle["low"], candle["close"]]
        if not all(p > 0 for p in prices):
            return False, f"Invalid price data in candle {i}"

        # Check high >= low
        if candle["high"] < candle["low"]:
            return False, f"High < Low in candle {i}"

        # Check volume is non-negative
        if candle["volume"] < 0:
            return False, f"Invalid volume in candle {i}"

    # Check chronological order if dates present
    for i in range(1, len(ohlcv_data)):
        if "date" in ohlcv_data[i - 1] and "date" in ohlcv_data[i]:
            if ohlcv_data[i - 1]["date"] >= ohlcv_data[i]["date"]:
                return False, "Data not in chronological order"

    return True, None


def calculate_sma(prices: List[float], period: int) -> List[Optional[float]]:
    """Calculate Simple Moving Average for a price series."""
    sma = []
    for i in range(len(prices)):
        if i < period - 1:
            sma.append(None)
        else:
            sma.append(sum(prices[i - period + 1 : i + 1]) / period)
    return sma


def calculate_atr(
    high: List[float], low: List[float], close: List[float], period: int
) -> List[Optional[float]]:
    """Calculate Average True Range for volatility measurement."""
    tr = []
    for i in range(len(high)):
        if i == 0:
            tr.append(high[i] - low[i])
        else:
            tr.append(
                max(
                    high[i] - low[i],
                    abs(high[i] - close[i - 1]),
                    abs(low[i] - close[i - 1]),
                )
            )

    atr = []
    for i in range(len(tr)):
        if i < period - 1:
            atr.append(None)
        else:
            atr.append(sum(tr[i - period + 1 : i + 1]) / period)
    return atr


def calculate_metrics(
    ohlcv_data: List[Dict[str, Any]], config: Dict[str, Any] = CONFIG
) -> Dict[str, Any]:
    """
    Calculate all technical metrics from OHLCV data.
    
    Returns dict with all calculated metrics for today's candle.
    """
    debug_print(f"Calculating metrics for {len(ohlcv_data)} candles")

    closes = [c["close"] for c in ohlcv_data]
    highs = [c["high"] for c in ohlcv_data]
    lows = [c["low"] for c in ohlcv_data]
    volumes = [c["volume"] for c in ohlcv_data]

    # Calculate SMAs
    sma_20 = calculate_sma(closes, config["SMA_FAST"])
    sma_50 = calculate_sma(closes, config["SMA_SLOW"])

    # Calculate ATR
    atr = calculate_atr(highs, lows, closes, config["ATR_PERIOD"])

    # Get today's values (last candle)
    today = ohlcv_data[-1]
    today_close = today["close"]
    today_volume = today["volume"]

    # ATR percent
    atr_today = atr[-1]
    atr_percent = (atr_today / today_close) if today_close > 0 else float("inf")

    # 20-day high (exclude today)
    breakout_lookback = config["BREAKOUT_LOOKBACK"]
    if len(highs) > breakout_lookback:
        prev_20day_high = max(highs[-breakout_lookback - 1 : -1])
    else:
        prev_20day_high = max(highs[:-1]) if len(highs) > 1 else highs[0]

    # Volume ratio (average of previous N sessions, excluding today)
    prev_volumes = volumes[:-1]  # Exclude today's candle
    volume_window = min(config["VOLUME_LOOKBACK_DAYS"], len(prev_volumes))
    if volume_window > 0:
        avg_volume_20 = sum(prev_volumes[-volume_window:]) / volume_window
        volume_ratio = today_volume / avg_volume_20 if avg_volume_20 > 0 else 0
    else:
        volume_ratio = 0

    # Turnover (close × volume)
    turnover = today_close * today_volume

    return {
        "close": today_close,
        "sma_20": sma_20[-1],
        "sma_50": sma_50[-1],
        "atr": atr_today,
        "atr_percent": atr_percent,
        "breakout_level": prev_20day_high,
        "volume_ratio": volume_ratio,
        "turnover": turnover,
        "volume": today_volume,
    }


def evaluate_rules(
    metrics: Dict[str, Any], config: Dict[str, Any]
) -> Tuple[bool, List[str]]:
    """
    Evaluate all 6 BTST rules.
    
    Returns: (all_passed: bool, failed_rules: list[str])
    """
    failed_rules = []

    # Rule 1: Price > 20 SMA
    if metrics["close"] <= metrics["sma_20"]:
        failed_rules.append("Rule 1: Close <= SMA20")

    # Rule 2: 20 SMA > 50 SMA
    if metrics["sma_20"] <= metrics["sma_50"]:
        failed_rules.append("Rule 2: SMA20 <= SMA50")

    # Rule 3: Today's close breaks above previous 20-day high
    if metrics["close"] <= metrics["breakout_level"]:
        failed_rules.append("Rule 3: No breakout above 20-day high")

    # Rule 4: Today's volume >= MIN_VOLUME_RATIO x average
    if metrics["volume_ratio"] < config["MIN_VOLUME_RATIO"]:
        failed_rules.append("Rule 4: Volume ratio < threshold")

    # Rule 5: ATR % < threshold
    if metrics["atr_percent"] > config["MAX_ATR_PERCENT"]:
        failed_rules.append("Rule 5: ATR % > threshold")

    # Rule 6: Turnover >= minimum
    if metrics["turnover"] < config["MIN_TURNOVER"]:
        failed_rules.append("Rule 6: Turnover < minimum")

    return len(failed_rules) == 0, failed_rules


def build_result(
    symbol: str, metrics: Dict[str, Any], config: Dict[str, Any]
) -> Optional[Dict[str, Any]]:
    """
    Build result dict if all rules pass, else None.
    """
    all_passed, failed_rules = evaluate_rules(metrics, config)

    if not all_passed:
        debug_print(f"{symbol} failed: {failed_rules}")
        return None

    return {
        "symbol": symbol,
        "close": metrics["close"],
        "sma_20": metrics["sma_20"],
        "sma_50": metrics["sma_50"],
        "breakout_level": metrics["breakout_level"],
        "volume_ratio": metrics["volume_ratio"],
        "atr_percent": metrics["atr_percent"],
        "turnover": metrics["turnover"],
    }


def scan_symbols(
    client: Any,
    symbols: List[str],
    config: Dict[str, Any],
    lookback_days: int = LOOKBACK_DAYS,
) -> List[Dict[str, Any]]:
    """
    Scan all symbols and return qualifying stocks sorted by volume_ratio descending.
    """
    results = []
    min_candles = calculate_min_required_candles(config)

    for symbol in symbols:
        debug_print(f"Scanning {symbol}")

        # Fetch OHLCV
        ohlcv_data = fetch_ohlcv(client, symbol, lookback_days)
        if ohlcv_data is None:
            debug_print(f"Skipping {symbol}: fetch failed")
            continue

        # Validate data
        is_valid, reason = validate_ohlcv_data(ohlcv_data, min_candles)
        if not is_valid:
            debug_print(f"Skipping {symbol}: {reason}")
            continue

        # Calculate metrics
        try:
            metrics = calculate_metrics(ohlcv_data, config)
        except Exception as e:
            debug_print(f"Skipping {symbol}: metrics calculation failed - {str(e)}")
            continue

        # Build result
        result = build_result(symbol, metrics, config)
        if result:
            results.append(result)

    # Sort by volume_ratio descending
    results.sort(key=lambda x: x["volume_ratio"], reverse=True)
    return results


def format_output(results: List[Dict[str, Any]]) -> str:
    """Format results as a clean table for console output."""
    if not results:
        return "No qualifying stocks found."

    header = (
        f"{'Symbol':<8} {'Close':<10} {'20-SMA':<10} {'50-SMA':<10} "
        f"{'20-High':<10} {'Vol Ratio':<12} {'ATR%':<8} {'Turnover':<15}"
    )
    separator = "-" * len(header)
    lines = [header, separator]

    for result in results:
        line = (
            f"{result['symbol']:<8} "
            f"{result['close']:<10.2f} "
            f"{result['sma_20']:<10.2f} "
            f"{result['sma_50']:<10.2f} "
            f"{result['breakout_level']:<10.2f} "
            f"{result['volume_ratio']:<12.2f} "
            f"{result['atr_percent']*100:<8.2f} "
            f"{result['turnover']:<15.0f}"
        )
        lines.append(line)

    return "\n".join(lines)
