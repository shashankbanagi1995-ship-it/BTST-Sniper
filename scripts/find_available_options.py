#!/usr/bin/env python
"""
Try different underlyings and find available expiries.
"""

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from groww_connection import connect, load_env_file
from growwapi import GrowwAPI

load_env_file()
client = connect()

print("=" * 80)
print("SEARCHING FOR AVAILABLE OPTION DATA")
print("=" * 80)

# Try today and next few days
test_underlyings = ["INFY", "RELIANCE", "NIFTY50", "BANKNIFTY"]
test_expiries = []

# Today and next 7 days
for days_ahead in range(8):
    test_date = datetime.now() + timedelta(days=days_ahead)
    test_expiries.append(test_date.strftime("%Y-%m-%d"))

print(f"\nTesting underlyings: {test_underlyings}")
print(f"Testing expiries: {test_expiries[:3]}...\n")

results = {}

for underlying in test_underlyings:
    print(f"\n{'─' * 80}")
    print(f"Testing: {underlying}")
    print(f"{'─' * 80}")
    
    for expiry in test_expiries[:3]:  # Only first 3 expiries
        try:
            result = client.get_option_chain(
                exchange=GrowwAPI.EXCHANGE_NSE,
                underlying=underlying,
                expiry_date=expiry,
            )
            
            strikes_count = 0
            if 'strikes' in result and isinstance(result['strikes'], dict):
                strikes_count = len(result['strikes'])
            
            print(f"  {expiry}: ", end="")
            
            if strikes_count > 0:
                print(f"✓ {strikes_count} strikes found!")
                results[f"{underlying}_{expiry}"] = result
            else:
                print(f"✗ No strikes")
        
        except Exception as e:
            print(f"  {expiry}: ✗ {type(e).__name__}: {str(e)[:50]}")

# Show first successful response in detail
print(f"\n" + "=" * 80)
print("ANALYZING FIRST SUCCESSFUL RESPONSE")
print("=" * 80)

if results:
    key = list(results.keys())[0]
    print(f"\n✓ Found data for: {key}")
    result = results[key]
    
    print(f"\nResponse structure:")
    print(f"  underlying_ltp: {result.get('underlying_ltp')}")
    print(f"  strikes type: {type(result.get('strikes'))}")
    
    strikes = result.get('strikes', {})
    if isinstance(strikes, dict) and len(strikes) > 0:
        print(f"  strikes keys: {list(strikes.keys())[:10]}")  # First 10 strike prices
        
        # Get first strike
        first_strike_price = list(strikes.keys())[0]
        first_strike_data = strikes[first_strike_price]
        
        print(f"\n  Sample strike ({first_strike_price}):")
        print(f"    Type: {type(first_strike_data)}")
        if isinstance(first_strike_data, dict):
            print(f"    Keys: {list(first_strike_data.keys())}")
            
            for option_type in first_strike_data:
                option_data = first_strike_data[option_type]
                if isinstance(option_data, dict):
                    print(f"\n    {option_type} (option type):")
                    for field in list(option_data.keys())[:12]:  # First 12 fields
                        print(f"      {field}: {option_data[field]}")
else:
    print("\n✗ No option chain data found")
    print("\nPossible reasons:")
    print("  - Options not available for tested underlyings")
    print("  - Expiry dates are too far in future")
    print("  - Market may be closed")
    print("  - API requires different format")
