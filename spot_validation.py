"""Spot chart validation for BTST Sniper strategy."""

from typing import Any, Dict, Optional, Tuple
from datetime import datetime, timedelta

from growwapi import GrowwAPI
from indicators import (
    calculate_rsi,
    is_wick_too_long,
    validate_rsi_for_trade,
)


def get_previous_day_high_low(
    client: Any,
    symbol: str,
    as_of: Optional[datetime] = None,
) -> Optional[Tuple[float, float]]:
    """
    Fetch previous trading day's high and low for a symbol.

    BTST Strategy:
        - CALL entry: Current price > Previous Day High
        - PUT entry: Current price < Previous Day Low

    Args:
        client: GrowwAPI client instance
        symbol: NSE F&O underlying symbol (e.g., 'RELIANCE')
        as_of: simulate "now" as this datetime instead of the wall clock --
            used by the backtesting engine to replay a past trading day.
            Defaults to datetime.now() for live use.

    Returns:
        Tuple: (prev_day_high, prev_day_low)
        or None if fetch fails

    Process:
        1. Calculate yesterday's date
        2. Fetch yesterday's daily OHLCV candle
        3. Extract high and low values
    """
    try:
        groww_symbol = f'NSE-{symbol}'

        # Get yesterday's date
        now = as_of or datetime.now()
        yesterday = now - timedelta(days=1)
        yesterday_str = yesterday.strftime('%Y-%m-%d')
        
        # Fetch yesterday's daily candle
        response = client.get_historical_candles(
            exchange=GrowwAPI.EXCHANGE_NSE,
            segment=GrowwAPI.SEGMENT_CASH,
            groww_symbol=groww_symbol,
            start_time=f'{yesterday_str} 09:00:00',
            end_time=f'{yesterday_str} 16:30:00',
            candle_interval=GrowwAPI.CANDLE_INTERVAL_DAY
        )
        
        # Parse response
        if not isinstance(response, dict):
            return None
        
        candles = response.get('candles')
        if not isinstance(candles, list) or len(candles) == 0:
            return None
        
        # Extract yesterday's candle (should be only one daily candle)
        candle = candles[0]
        if not isinstance(candle, (list, tuple)) or len(candle) < 4:
            return None
        
        # [timestamp, open, high, low, close, ...]
        prev_day_high = float(candle[2])  # high
        prev_day_low = float(candle[3])   # low
        
        return (prev_day_high, prev_day_low)
    
    except Exception:
        return None


def get_intraday_rsi_and_wicks(
    client: Any,
    symbol: str,
    as_of: Optional[datetime] = None,
) -> Optional[Dict[str, Any]]:
    """
    Fetch 5-minute candles and calculate RSI and wick properties.

    BTST Strategy (3:20 PM):
        - Calculate RSI on 5-minute closes (14-period)
        - Validate RSI: 50-75 for CALLS, 25-45 for PUTS
        - Reject candles with long wicks (>30% by default)

    Args:
        client: GrowwAPI client instance
        symbol: NSE F&O underlying symbol (e.g., 'RELIANCE')
        as_of: simulate "now" as this datetime instead of the wall clock --
            used by the backtesting engine to replay a past trading day.
            Defaults to datetime.now() for live use.

    Returns:
        Dict with keys:
          - current_price: Latest 5-min close
          - rsi: Calculated RSI (14-period)
          - has_long_wicks: Boolean (True if any candle has wicks > threshold)
          - candles_count: Number of 5-minute candles fetched
        or None if fetch fails
    """
    try:
        groww_symbol = f'NSE-{symbol}'

        # Get today's time range
        now = as_of or datetime.now()
        today_open_time = now.replace(hour=9, minute=15, second=0, microsecond=0)
        current_time = now.strftime('%Y-%m-%d %H:%M:%S')
        start_time = today_open_time.strftime('%Y-%m-%d %H:%M:%S')
        
        # Fetch 5-minute candles for today
        response = client.get_historical_candles(
            exchange=GrowwAPI.EXCHANGE_NSE,
            segment=GrowwAPI.SEGMENT_CASH,
            groww_symbol=groww_symbol,
            start_time=start_time,
            end_time=current_time,
            candle_interval=GrowwAPI.CANDLE_INTERVAL_MIN_5
        )
        
        # Parse response
        if not isinstance(response, dict):
            return None
        
        candles = response.get('candles')
        if not isinstance(candles, list) or len(candles) < 14:  # Need at least 14 for RSI
            return None
        
        # Extract OHLCV data for RSI calculation
        closes = []
        highs = []
        lows = []
        has_long_wicks = False

        for candle in candles:
            if not isinstance(candle, (list, tuple)) or len(candle) < 5:
                continue

            # [timestamp, open, high, low, close, volume, ...]
            open_price = float(candle[1])
            high_price = float(candle[2])
            low_price = float(candle[3])
            close_price = float(candle[4])

            closes.append(close_price)
            highs.append(high_price)
            lows.append(low_price)

            # Check for long wicks (use 30% as default threshold)
            if is_wick_too_long(open_price, high_price, low_price, close_price, max_wick_percent=30):
                has_long_wicks = True

        # Calculate RSI
        if len(closes) < 14:
            return None

        rsi = calculate_rsi(closes, period=14)
        if rsi is None:
            return None

        # Get current price (last close)
        current_price = closes[-1]

        return {
            'current_price': current_price,
            'rsi': rsi,
            'has_long_wicks': has_long_wicks,
            'candles_count': len(candles),
            # Raw 5-min series, forwarded so callers (Phase 4) don't need a
            # second live fetch for the same candles.
            'closes': closes,
            'highs': highs,
            'lows': lows,
        }
    
    except Exception:
        return None


def validate_spot_chart(
    client: Any,
    symbol: str,
    trade_type: str,
    config: Dict[str, Any],
    as_of: Optional[datetime] = None,
) -> Tuple[bool, Optional[str], Optional[Dict[str, Any]]]:
    """
    Validate spot chart against BTST strategy rules.

    BTST Rules (3:20 PM):
        1. Above Previous Day High (CALLS) OR Below Previous Day Low (PUTS)
        2. RSI 50-75 (CALLS) OR 25-45 (PUTS)
        3. No long wicks (reject if upper/lower wick > 30%)

    Args:
        client: GrowwAPI client instance
        symbol: NSE F&O underlying symbol
        trade_type: "CALL" or "PUT"
        config: CONFIG dict with RSI ranges and wick threshold
        as_of: simulate "now" as this datetime instead of the wall clock --
            used by the backtesting engine to replay a past trading day.
            Defaults to datetime.now() for live use.

    Returns:
        Tuple: (is_valid, reason, details)
        is_valid=True: all rules pass; details holds the spot price and the
            5-min closes/highs/lows already fetched here, so Phase 4 (option
            confirmation) can reuse them without a second live API call.
        is_valid=False: reason explains which rule failed; details is None.

    Process:
        1. Fetch previous day's high/low
        2. Fetch 5-minute data for today
        3. Validate price breakout (high for CALL, low for PUT)
        4. Calculate RSI and validate
        5. Check for long wicks
    """
    # Get previous day's high/low
    prev_high_low = get_previous_day_high_low(client, symbol, as_of=as_of)
    if not prev_high_low:
        return False, f"Failed to fetch previous day high/low for {symbol}", None

    prev_day_high, prev_day_low = prev_high_low

    # Get intraday data
    intraday_data = get_intraday_rsi_and_wicks(client, symbol, as_of=as_of)
    if not intraday_data:
        return False, f"Failed to fetch 5-minute data for {symbol}", None

    current_price = intraday_data['current_price']
    rsi = intraday_data['rsi']
    has_long_wicks = intraday_data['has_long_wicks']

    # Rule 1: Price breakout
    if trade_type == "CALL":
        if current_price <= prev_day_high:
            return False, f"CALL: Current price {current_price:.2f} not above previous day high {prev_day_high:.2f}", None
    elif trade_type == "PUT":
        if current_price >= prev_day_low:
            return False, f"PUT: Current price {current_price:.2f} not below previous day low {prev_day_low:.2f}", None
    else:
        return False, f"Invalid trade_type: {trade_type}", None

    # Rule 2: RSI validation
    rsi_call_min = config.get('RSI_CALL_MIN', 50)
    rsi_call_max = config.get('RSI_CALL_MAX', 75)
    rsi_put_min = config.get('RSI_PUT_MIN', 25)
    rsi_put_max = config.get('RSI_PUT_MAX', 45)

    if not validate_rsi_for_trade(
        rsi,
        trade_type,
        rsi_call_min=rsi_call_min,
        rsi_call_max=rsi_call_max,
        rsi_put_min=rsi_put_min,
        rsi_put_max=rsi_put_max
    ):
        if trade_type == "CALL":
            return False, f"CALL: RSI {rsi:.2f} not in range [{rsi_call_min}, {rsi_call_max}]", None
        else:
            return False, f"PUT: RSI {rsi:.2f} not in range [{rsi_put_min}, {rsi_put_max}]", None

    # Rule 3: Wick rejection
    if has_long_wicks:
        return False, "Candle rejected: Contains long wicks (indecision signal)", None

    # All rules passed
    details = {
        'current_price': current_price,
        'closes_5min': intraday_data['closes'],
        'highs_5min': intraday_data['highs'],
        'lows_5min': intraday_data['lows'],
    }
    return True, None, details


def format_spot_validation_result(
    symbol: str,
    trade_type: str,
    is_valid: bool,
    reason: Optional[str] = None,
    rsi: Optional[float] = None
) -> str:
    """
    Format spot validation result for display.
    
    Args:
        symbol: Stock symbol
        trade_type: "CALL" or "PUT"
        is_valid: Whether validation passed
        reason: Reason for failure (if is_valid=False)
        rsi: RSI value (if available)
    
    Returns:
        Formatted string for display
    """
    status_icon = "✓" if is_valid else "✗"
    
    if is_valid:
        rsi_str = f" (RSI: {rsi:.2f})" if rsi else ""
        return f"{status_icon} {symbol:<10} {trade_type:>4} QUALIFIED{rsi_str}"
    else:
        return f"{status_icon} {symbol:<10} {trade_type:>4} REJECTED - {reason}"
