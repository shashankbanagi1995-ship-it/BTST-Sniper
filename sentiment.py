"""Market sentiment detection for BTST Sniper strategy."""

from typing import Any, Dict, Optional
from datetime import datetime, timedelta

from growwapi import GrowwAPI


def get_nifty_sentiment(
    client: Any,
    bullish_threshold: float = 0.30,
    bearish_threshold: float = -0.30,
    as_of: Optional[datetime] = None,
) -> str:
    """
    Determine market sentiment based on Nifty50 intraday % change.

    BTST Strategy (2:55 PM):
      - Nifty % change >= +0.30% → BULLISH
      - Nifty % change <= -0.30% → BEARISH
      - Otherwise → NEUTRAL

    Args:
        client: GrowwAPI client instance
        bullish_threshold: % change threshold for bullish (default +0.30%)
        bearish_threshold: % change threshold for bearish (default -0.30%)
        as_of: simulate "now" as this datetime instead of the wall clock --
            used by the backtesting engine to replay a past trading day.
            Defaults to datetime.now() for live use.

    Returns:
        "BULLISH", "BEARISH", or "NEUTRAL"

    Raises:
        Exception: If Groww API call fails or data is malformed

    Process:
        1. Fetch today's Nifty50 5-minute candles (09:15 AM to current)
        2. Extract opening price from first candle
        3. Extract current price from last candle
        4. Calculate % change = (current - open) / open * 100
        5. Compare against thresholds
    """
    try:
        # Get today's date range
        now = as_of or datetime.now()
        today_open_time = now.replace(hour=9, minute=15, second=0, microsecond=0)
        current_time = now.strftime('%Y-%m-%d %H:%M:%S')
        start_time = today_open_time.strftime('%Y-%m-%d %H:%M:%S')
        
        # Fetch Nifty50 5-minute candles for today
        # Groww lists the index as trading_symbol 'NIFTY' (instrument_type
        # 'IDX'), not 'NIFTY50' -- verified against the live instrument list.
        response = client.get_historical_candles(
            exchange=GrowwAPI.EXCHANGE_NSE,
            segment=GrowwAPI.SEGMENT_CASH,
            groww_symbol='NSE-NIFTY',
            start_time=start_time,
            end_time=current_time,
            candle_interval=GrowwAPI.CANDLE_INTERVAL_MIN_5
        )
        
        # Parse response
        if not isinstance(response, dict):
            raise ValueError(f"Invalid response type: {type(response)}")
        
        candles = response.get('candles')
        if not isinstance(candles, list) or len(candles) == 0:
            raise ValueError("No candles returned for Nifty50")
        
        # Extract opening price (first candle's open)
        first_candle = candles[0]
        if not isinstance(first_candle, (list, tuple)) or len(first_candle) < 2:
            raise ValueError(f"Invalid first candle format: {first_candle}")
        
        opening_price = float(first_candle[1])  # [timestamp, open, ...]
        
        # Extract current price (last candle's close)
        last_candle = candles[-1]
        if not isinstance(last_candle, (list, tuple)) or len(last_candle) < 5:
            raise ValueError(f"Invalid last candle format: {last_candle}")
        
        current_price = float(last_candle[4])  # [timestamp, open, high, low, close, ...]
        
        # Calculate % change
        if opening_price <= 0:
            raise ValueError(f"Invalid opening price: {opening_price}")
        
        pct_change = ((current_price - opening_price) / opening_price) * 100
        
        # Determine sentiment
        if pct_change >= bullish_threshold:
            return "BULLISH"
        elif pct_change <= bearish_threshold:
            return "BEARISH"
        else:
            return "NEUTRAL"
    
    except Exception as e:
        raise Exception(f"Failed to determine market sentiment: {str(e)}") from e


def format_sentiment_message(
    sentiment: str,
    nifty_pct_change: Optional[float] = None
) -> str:
    """
    Format sentiment result for display.
    
    Args:
        sentiment: "BULLISH", "BEARISH", or "NEUTRAL"
        nifty_pct_change: Optional Nifty % change value to include in message
    
    Returns:
        Formatted message for console display
    
    Example:
        >>> format_sentiment_message("BULLISH", 0.45)
        "📈 BULLISH (Nifty: +0.45%)"
    """
    emoji_map = {
        "BULLISH": "📈",
        "BEARISH": "📉",
        "NEUTRAL": "➡️"
    }
    
    emoji = emoji_map.get(sentiment, "❓")
    
    if nifty_pct_change is not None:
        sign = "+" if nifty_pct_change >= 0 else ""
        return f"{emoji} {sentiment} (Nifty: {sign}{nifty_pct_change:.2f}%)"
    else:
        return f"{emoji} {sentiment}"
