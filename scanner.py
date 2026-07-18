"""BTST Sniper - NSE F&O scanner module."""

from typing import Any, Dict, List, Optional, Tuple

# Configuration
CONFIG = {
    'SMA_FAST': 20,
    'SMA_SLOW': 50,
    'BREAKOUT_LOOKBACK': 20,
    'ATR_PERIOD': 14,
    'MIN_VOLUME_RATIO': 1.5,
    'MAX_ATR_PERCENT': 0.015,  # 1.5%
    'MIN_TURNOVER': 50_000_000,  # 50M INR
    'VOLUME_LOOKBACK_DAYS': 20,  # Lookback for average volume calculation
}

LOOKBACK_DAYS = 100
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
    Fetch OHLCV data for a symbol over the lookback period.
    
    Returns list of dicts with keys: date, open, high, low, close, volume.
    Data should be sorted by date (oldest first).
    """
    try:
        debug_print(f"Fetching OHLCV for {symbol}")
        # TODO: Call Groww API to fetch historical data
        # instruments = client.get_all_instruments()
        # Get time series data for symbol
        return []
    except Exception as e:
        debug_print(f"Error fetching {symbol}: {str(e)}")
        return None


def validate_ohlcv_data(
    ohlcv_data: List[Dict[str, Any]], min_required_candles: int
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
    ohlcv_data: List[Dict[str, Any]], config: Dict[str, Any]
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
