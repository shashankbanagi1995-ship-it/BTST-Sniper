"""Intraday screening for Top 5 F&O Gainers and Losers."""

from typing import Any, Dict, List, Optional, Tuple
from datetime import datetime

from growwapi import GrowwAPI


def calculate_symbol_pct_change(
    client: Any,
    symbol: str,
    start_time: str,
    end_time: str,
) -> Optional[Tuple[str, float, float, float]]:
    """
    Calculate intraday % change for a single F&O underlying.
    
    Formula:
        % Change = (Current Price - Opening Price) / Opening Price * 100
    
    Where:
        Opening Price = First 5-minute candle's OPEN (09:15 AM)
        Current Price = Latest 5-minute candle's CLOSE (current time)
    
    Args:
        client: GrowwAPI client instance
        symbol: NSE F&O underlying symbol (e.g., 'RELIANCE', 'INFY')
        start_time: Session start time (e.g., '2026-07-19 09:15:00')
        end_time: Current time (e.g., '2026-07-19 14:55:00')
    
    Returns:
        Tuple: (symbol, pct_change, opening_price, current_price)
        or None if fetch fails
    
    Note:
        - Returns None on API error; caller must skip symbol and continue
        - Converts underlying symbol to NSE CASH format (e.g., 'RELIANCE' → 'NSE-RELIANCE')
    """
    try:
        groww_symbol = f'NSE-{symbol}'
        
        # Fetch 5-minute candles for today
        response = client.get_historical_candles(
            exchange=GrowwAPI.EXCHANGE_NSE,
            segment=GrowwAPI.SEGMENT_CASH,
            groww_symbol=groww_symbol,
            start_time=start_time,
            end_time=end_time,
            candle_interval=GrowwAPI.CANDLE_INTERVAL_MIN_5
        )
        
        # Validate response
        if not isinstance(response, dict):
            return None
        
        candles = response.get('candles')
        if not isinstance(candles, list) or len(candles) == 0:
            return None
        
        # Extract first candle (opening price)
        first_candle = candles[0]
        if not isinstance(first_candle, (list, tuple)) or len(first_candle) < 2:
            return None
        
        opening_price = float(first_candle[1])  # [timestamp, open, ...]
        
        # Extract last candle (current price)
        last_candle = candles[-1]
        if not isinstance(last_candle, (list, tuple)) or len(last_candle) < 5:
            return None
        
        current_price = float(last_candle[4])  # [timestamp, open, high, low, close, ...]
        
        # Validate prices
        if opening_price <= 0 or current_price <= 0:
            return None
        
        # Calculate % change
        pct_change = ((current_price - opening_price) / opening_price) * 100
        
        return (symbol, pct_change, opening_price, current_price)
    
    except Exception:
        # Gracefully skip this symbol; let caller continue with next symbol
        return None


def get_top_gainers_losers(
    client: Any,
    symbols: List[str],
    top_n: int = 5,
    retry_attempts: int = 2,
    as_of: Optional[datetime] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Rank NSE F&O underlyings by intraday % change and return top gainers/losers.

    BTST Strategy (2:55 PM):
        1. Fetch 5-minute candles for all 225 NSE F&O underlyings
        2. Calculate % change from 09:15 AM open to current price
        3. Select Top 5 Gainers (highest % change) → for CALL trades
        4. Select Top 5 Losers (lowest % change) → for PUT trades

    Args:
        client: GrowwAPI client instance
        symbols: List of NSE F&O underlying symbols (e.g., ['RELIANCE', 'INFY', ...])
        top_n: Number of top gainers/losers to return (default 5)
        retry_attempts: Number of retries for failed symbols (default 2)
        as_of: simulate "now" as this datetime instead of the wall clock --
            used by the backtesting engine to replay a past trading day.
            Defaults to datetime.now() for live use.

    Returns:
        Tuple of two lists:
          - gainers: List of dicts with keys: symbol, pct_change, open, current
          - losers: List of dicts with keys: symbol, pct_change, open, current
        Sorted by % change (gainers: descending, losers: ascending)

    Note:
        - Gracefully handles API failures; skips symbols with errors
        - Continues processing even if some symbols fail
        - Returns whatever gainers/losers were successfully fetched

    Performance:
        - 225 symbols × ~10 req/sec = ~22.5 seconds total
        - Acceptable for 2:55 PM - 3:20 PM window
    """
    results = []
    now = as_of or datetime.now()
    today_open_time = now.replace(hour=9, minute=15, second=0, microsecond=0)
    current_time = now.strftime('%Y-%m-%d %H:%M:%S')
    start_time = today_open_time.strftime('%Y-%m-%d %H:%M:%S')
    
    # Fetch % change for each symbol
    for symbol in symbols:
        result = calculate_symbol_pct_change(
            client, symbol, start_time, current_time
        )
        if result:
            symbol, pct_change, opening_price, current_price = result
            results.append({
                'symbol': symbol,
                'pct_change': pct_change,
                'open': opening_price,
                'current': current_price,
            })
    
    # Sort by % change
    results.sort(key=lambda x: x['pct_change'], reverse=True)
    
    # Extract top gainers and losers
    gainers = results[:top_n]
    losers = results[-top_n:] if len(results) >= top_n else results
    losers.reverse()  # Reverse to show worst losers first
    
    return gainers, losers


def format_gainers_losers_output(
    gainers: List[Dict[str, Any]],
    losers: List[Dict[str, Any]]
) -> str:
    """
    Format gainers and losers for console display.
    
    Args:
        gainers: List of gainer dicts
        losers: List of loser dicts
    
    Returns:
        Formatted string for console display
    
    Example:
        ```
        TOP 5 F&O GAINERS (for CALL trades)
        -----------------------------------
        1. RELIANCE     +2.35%  (₹2500.50)
        2. INFY         +1.85%  (₹1850.75)
        
        TOP 5 F&O LOSERS (for PUT trades)
        ----------------------------------
        1. SBIN         -1.50%  (₹450.25)
        2. HDFC         -1.20%  (₹2100.50)
        ```
    """
    output = []
    
    # Gainers section
    output.append("\n📈 TOP 5 F&O GAINERS (for CALL trades)")
    output.append("-" * 50)
    if gainers:
        for i, g in enumerate(gainers, 1):
            output.append(
                f"{i}. {g['symbol']:<10} {g['pct_change']:>7.2f}%  "
                f"(₹{g['current']:>10.2f})"
            )
    else:
        output.append("No gainers found")
    
    # Losers section
    output.append("\n📉 TOP 5 F&O LOSERS (for PUT trades)")
    output.append("-" * 50)
    if losers:
        for i, l in enumerate(losers, 1):
            output.append(
                f"{i}. {l['symbol']:<10} {l['pct_change']:>7.2f}%  "
                f"(₹{l['current']:>10.2f})"
            )
    else:
        output.append("No losers found")
    
    return "\n".join(output)
