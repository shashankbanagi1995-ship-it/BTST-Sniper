"""Technical indicators for BTST Sniper strategy."""

from typing import List, Optional, Tuple


def calculate_rsi(closes: List[float], period: int = 14) -> Optional[float]:
    """
    Calculate Relative Strength Index (RSI) for a series of closing prices.
    
    RSI formula (Wilder's Smoothing):
      1. Calculate price changes: delta = close[i] - close[i-1]
      2. Separate into gains and losses
      3. Calculate smoothed average gain and smoothed average loss
      4. RS = avg_gain / avg_loss
      5. RSI = 100 - (100 / (1 + RS))
    
    Args:
        closes: List of closing prices (in chronological order)
        period: RSI period (default 14)
    
    Returns:
        RSI value (0-100) or None if insufficient data
    
    Example:
        >>> closes = [100, 101, 99, 102, 101, 103, 102, 104, 103, 105]
        >>> rsi = calculate_rsi(closes, period=14)
        # Returns RSI value if we have enough data points
    """
    if len(closes) < period + 1:
        return None
    
    # Calculate price changes
    deltas = []
    for i in range(1, len(closes)):
        deltas.append(closes[i] - closes[i - 1])
    
    # Separate gains and losses
    gains = [max(0, d) for d in deltas]
    losses = [max(0, -d) for d in deltas]
    
    # Initial average gain/loss (first period)
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    
    # Wilder's smoothing for subsequent values
    for i in range(period, len(deltas)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
    
    # Avoid division by zero
    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0
    
    # Calculate RS and RSI
    rs = avg_gain / avg_loss
    rsi = 100 - (100 / (1 + rs))
    
    return rsi


def calculate_wick_percentages(
    open_price: float,
    high_price: float,
    low_price: float,
    close_price: float
) -> Tuple[float, float]:
    """
    Calculate upper and lower wick percentages for a candle.
    
    Upper wick: (high - max(open, close)) / close * 100
    Lower wick: (min(open, close) - low) / close * 100
    
    Args:
        open_price: Opening price
        high_price: High price
        low_price: Low price
        close_price: Closing price
    
    Returns:
        (upper_wick_percent, lower_wick_percent)
    
    Example:
        >>> o, h, l, c = 100, 110, 95, 105
        >>> upper_wick%, lower_wick% = calculate_wick_percentages(o, h, l, c)
        >>> upper_wick%  # (110 - 105) / 105 * 100 ≈ 4.76%
        >>> lower_wick%  # (100 - 95) / 105 * 100 ≈ 4.76%
    """
    if close_price <= 0:
        return 0.0, 0.0
    
    # Upper wick: from max(open, close) to high
    upper_body = max(open_price, close_price)
    upper_wick = ((high_price - upper_body) / close_price) * 100
    
    # Lower wick: from low to min(open, close)
    lower_body = min(open_price, close_price)
    lower_wick = ((lower_body - low_price) / close_price) * 100
    
    return upper_wick, lower_wick


def is_wick_too_long(
    open_price: float,
    high_price: float,
    low_price: float,
    close_price: float,
    max_wick_percent: float = 30.0
) -> bool:
    """
    Check if candle has wicks exceeding threshold.
    
    BTST Strategy: Reject candles with long upper/lower wicks
    (indicates indecision, not strong momentum)
    
    Args:
        open_price: Opening price
        high_price: High price
        low_price: Low price
        close_price: Closing price
        max_wick_percent: Maximum allowed wick % (default 30%)
    
    Returns:
        True if either wick exceeds threshold (candle should be rejected)
        False if both wicks within threshold (candle is valid)
    
    Example:
        >>> # Strong candle (minimal wicks)
        >>> is_wick_too_long(100, 102, 99, 101, max_wick_percent=30)
        False
        
        >>> # Weak candle with long upper wick
        >>> is_wick_too_long(100, 115, 99, 101, max_wick_percent=30)
        True  # Upper wick = (115-101)/101*100 ≈ 13.9%, within threshold
    """
    upper_wick, lower_wick = calculate_wick_percentages(
        open_price, high_price, low_price, close_price
    )
    
    # Reject if either wick exceeds threshold
    return upper_wick > max_wick_percent or lower_wick > max_wick_percent


def validate_rsi_for_trade(
    rsi: float,
    trade_type: str,
    rsi_call_min: float = 50,
    rsi_call_max: float = 75,
    rsi_put_min: float = 25,
    rsi_put_max: float = 45
) -> bool:
    """
    Validate RSI against BTST strategy rules for entry.
    
    BTST Rules:
      - CALL entry: RSI in [50, 75] (overbought, momentum up)
      - PUT entry: RSI in [25, 45] (oversold, momentum down)
    
    Args:
        rsi: Calculated RSI value (0-100)
        trade_type: "CALL" or "PUT"
        rsi_call_min: Minimum RSI for CALL (default 50)
        rsi_call_max: Maximum RSI for CALL (default 75)
        rsi_put_min: Minimum RSI for PUT (default 25)
        rsi_put_max: Maximum RSI for PUT (default 45)
    
    Returns:
        True if RSI is within valid range for trade type
        False otherwise
    
    Example:
        >>> validate_rsi_for_trade(60, "CALL")  # ✓ 60 in [50,75]
        True
        >>> validate_rsi_for_trade(35, "PUT")   # ✓ 35 in [25,45]
        True
        >>> validate_rsi_for_trade(60, "PUT")   # ✗ 60 not in [25,45]
        False
    """
    if trade_type == "CALL":
        return rsi_call_min <= rsi <= rsi_call_max
    elif trade_type == "PUT":
        return rsi_put_min <= rsi <= rsi_put_max
    else:
        return False
