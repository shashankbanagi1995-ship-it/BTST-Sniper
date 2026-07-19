#!/usr/bin/env python
"""Simple test to verify API connectivity."""

import sys
from datetime import datetime, timedelta
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from groww_connection import connect, load_env_file
from growwapi import GrowwAPI

load_env_file()
print("[1] Loading credentials and connecting...")
try:
    client = connect()
    print("[✓] Connected successfully")
except Exception as e:
    print(f"[✗] Connection failed: {type(e).__name__}: {e}")
    exit(1)

print("\n[2] Testing get_user_profile()...")
try:
    profile = client.get_user_profile()
    print(f"[✓] Profile retrieved: {profile}")
except Exception as e:
    print(f"[✗] Profile call failed: {type(e).__name__}: {e}")
    exit(1)

print("\n[3] Testing get_historical_candles()...")
try:
    end_date = datetime.now()
    start_date = end_date - timedelta(days=10)  # Just 10 days to be quick
    
    response = client.get_historical_candles(
        exchange=GrowwAPI.EXCHANGE_NSE,
        segment=GrowwAPI.SEGMENT_CASH,
        groww_symbol="NSE-RELIANCE",
        start_time=start_date.strftime('%Y-%m-%d %H:%M:%S'),
        end_time=end_date.strftime('%Y-%m-%d %H:%M:%S'),
        candle_interval=GrowwAPI.CANDLE_INTERVAL_DAY
    )
    print(f"[✓] API call successful")
    print(f"[✓] Response type: {type(response)}")
    print(f"[✓] Response keys: {response.keys() if isinstance(response, dict) else 'N/A'}")
    
    if isinstance(response, dict) and 'candles' in response:
        candles = response['candles']
        print(f"[✓] Number of candles: {len(candles)}")
        if candles:
            print(f"[✓] First candle: {candles[0]}")
except Exception as e:
    print(f"[✗] API call failed: {type(e).__name__}: {e}")
    import traceback
    traceback.print_exc()
    exit(1)

print("\n[✓] All tests passed!")
