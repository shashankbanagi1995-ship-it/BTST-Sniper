#!/usr/bin/env python
"""Debug script to test fetch_ohlcv."""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from groww_connection import connect, load_env_file
from scanner import fetch_ohlcv

load_env_file()
client = connect()

print("[Test] Fetching OHLCV for RELIANCE...")
data = fetch_ohlcv(client, "RELIANCE", lookback_days=100)
print(f"[Test] Result type: {type(data)}")
print(f"[Test] Result: {data}")

if data is None:
    print("\n[DEBUG] fetch_ohlcv returned None - checking API directly...")
    from datetime import datetime, timedelta
    from growwapi import GrowwAPI
    
    end_date = datetime.now()
    start_date = end_date - timedelta(days=100)
    
    print(f"[DEBUG] Calling API with:")
    print(f"  - exchange: NSE")
    print(f"  - segment: CASH")
    print(f"  - groww_symbol: NSE-RELIANCE")
    print(f"  - start_time: {start_date.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  - end_time: {end_date.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  - candle_interval: 1day")
    
    try:
        response = client.get_historical_candles(
            exchange=GrowwAPI.EXCHANGE_NSE,
            segment=GrowwAPI.SEGMENT_CASH,
            groww_symbol="NSE-RELIANCE",
            start_time=start_date.strftime('%Y-%m-%d %H:%M:%S'),
            end_time=end_date.strftime('%Y-%m-%d %H:%M:%S'),
            candle_interval=GrowwAPI.CANDLE_INTERVAL_DAY
        )
        print(f"\n[DEBUG] API Response type: {type(response)}")
        print(f"[DEBUG] API Response keys: {response.keys() if isinstance(response, dict) else 'N/A'}")
        if isinstance(response, dict):
            candles = response.get('candles', [])
            print(f"[DEBUG] Number of candles: {len(candles)}")
            if candles:
                print(f"[DEBUG] First candle: {candles[0]}")
    except Exception as e:
        print(f"\n[ERROR] API call failed: {type(e).__name__}: {e}")
