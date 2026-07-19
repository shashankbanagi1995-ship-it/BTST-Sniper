#!/usr/bin/env python3
"""
Test script to determine the correct symbol format for get_historical_candles().

Does NOT modify project files. Tests with mock data and actual API calls if credentials available.
"""

import os
import sys
import pandas as pd
import requests
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from growwapi import GrowwAPI

# Try to load real credentials if available
try:
    from groww_connection import get_credentials
    api_key, api_secret = get_credentials()
    HAS_CREDENTIALS = True
except:
    HAS_CREDENTIALS = False
    api_key = api_secret = None


def get_nse_cash_symbols():
    """Download instruments CSV and extract NSE CASH symbols."""
    print("Downloading Groww instruments CSV...")
    url = 'https://growwapi-assets.groww.in/instruments/instrument.csv'
    response = requests.get(url)
    df = pd.read_csv(pd.io.common.StringIO(response.text))
    
    # Get NSE CASH records (actual stocks)
    nse_cash = df[(df['exchange'] == 'NSE') & (df['segment'] == 'CASH')]
    return nse_cash


def test_symbol_formats():
    """Test different symbol formats with the API."""
    
    print("=" * 90)
    print("TESTING SYMBOL FORMATS FOR get_historical_candles()")
    print("=" * 90)
    
    if not HAS_CREDENTIALS:
        print("\n⚠ No credentials found. Running analysis without live API calls.")
        print("  To enable live testing, set GROWW_API_KEY and GROWW_API_SECRET in .env\n")
    
    # Get some test symbols
    nse_cash = get_nse_cash_symbols()
    print(f"✓ Loaded {len(nse_cash)} NSE CASH instruments")
    
    # Pick a well-known stock (RELIANCE)
    reliance = nse_cash[nse_cash['trading_symbol'] == 'RELIANCE']
    
    if len(reliance) == 0:
        print("✗ RELIANCE not found in instruments CSV!")
        return
    
    reliance_record = reliance.iloc[0]
    print(f"\n✓ Found RELIANCE record:")
    print(f"  trading_symbol: {reliance_record['trading_symbol']}")
    print(f"  groww_symbol: {reliance_record['groww_symbol']}")
    print(f"  exchange_token: {reliance_record['exchange_token']}")
    
    # Define candidate symbol formats to test
    candidates = {
        'trading_symbol': reliance_record['trading_symbol'],  # 'RELIANCE'
        'groww_symbol': reliance_record['groww_symbol'],      # 'NSE-RELIANCE'
        'underlying_symbol': reliance_record['trading_symbol'],  # Same as trading_symbol for CASH
        'constructed_groww': f"NSE-{reliance_record['trading_symbol']}",  # 'NSE-RELIANCE'
    }
    
    print(f"\nCandidate symbol formats to test:")
    print("-" * 90)
    for label, symbol in candidates.items():
        print(f"  {label:<25} = '{symbol}'")
    
    # Only test with live API if credentials available
    if HAS_CREDENTIALS:
        print(f"\n✓ Credentials available. Testing with live API...")
        print("-" * 90)
        
        # GrowwAPI.__init__(token) takes exactly one argument — the access token.
        # Passing raw api_key + api_secret was never valid in SDK v1.5.0.
        # connect() handles the TOTP/approval exchange and returns a ready client.
        from groww_connection import connect
        client = connect()
        
        # Prepare date range (last 5 days for quick test)
        end_date = datetime.now()
        start_date = end_date - timedelta(days=5)
        start_time = start_date.strftime('%Y-%m-%d %H:%M:%S')
        end_time = end_date.strftime('%Y-%m-%d %H:%M:%S')
        
        print(f"\nFetching data for: {start_time} to {end_time}")
        print()
        
        for label, symbol in candidates.items():
            try:
                print(f"Testing '{label}': '{symbol}'...", end=" ")
                
                response = client.get_historical_candles(
                    exchange=GrowwAPI.EXCHANGE_NSE,
                    segment=GrowwAPI.SEGMENT_CASH,
                    groww_symbol=symbol,
                    start_time=start_time,
                    end_time=end_time,
                    candle_interval=GrowwAPI.CANDLE_INTERVAL_DAY
                )
                
                # Check response structure
                if isinstance(response, dict):
                    candles = response.get('candles', [])
                    if isinstance(candles, list) and len(candles) > 0:
                        print(f"✓ SUCCESS! Got {len(candles)} candles")
                        print(f"    Sample candle: {candles[0]}")
                    else:
                        print(f"⚠ Got response but no candles in expected format")
                else:
                    print(f"⚠ Unexpected response type: {type(response)}")
                    
            except Exception as e:
                error_msg = str(e)
                if 'symbol' in error_msg.lower() or 'not found' in error_msg.lower():
                    print(f"✗ FAILED: Symbol not found or invalid")
                else:
                    print(f"✗ ERROR: {error_msg[:60]}")
    else:
        print(f"\n⚠ Skipping live API tests (no credentials)")
        print("\nTo test with live API, create .env file with:")
        print("  GROWW_API_KEY=your_key")
        print("  GROWW_API_SECRET=your_secret")
    
    # Print analysis
    print("\n" + "=" * 90)
    print("ANALYSIS")
    print("=" * 90)
    print(f"""
Based on instruments CSV inspection:

1. RELIANCE record in NSE CASH segment has:
   - trading_symbol: {reliance_record['trading_symbol']}
   - groww_symbol: {reliance_record['groww_symbol']}

2. For get_historical_candles(), the parameter is named 'groww_symbol'

3. The most likely correct format is: '{reliance_record['groww_symbol']}'

4. This is the format: 'NSE-{{stock_symbol}}'

5. For our BTST scanner, we need to:
   - Take underlying_symbol from FNO contracts (e.g., 'RELIANCE')
   - Convert to format: 'NSE-' + underlying_symbol
   - Pass to get_historical_candles() with SEGMENT_CASH
   
   OR look up the NSE CASH record's groww_symbol directly.
""")


if __name__ == '__main__':
    test_symbol_formats()
