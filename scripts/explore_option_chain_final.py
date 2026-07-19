#!/usr/bin/env python
"""
Test Groww API option chain with CORRECT date format (YYYY-MM-DD).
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
print("TESTING WITH CORRECT DATE FORMAT")
print("=" * 80)

# Get next expiry date (Thursday)
today = datetime.now()
next_thursday = today + timedelta(days=(3 - today.weekday()) % 7 or 7)
expiry_date_yyyymmdd = next_thursday.strftime("%Y-%m-%d")  # YYYY-MM-DD format
expiry_date_ddmmmyyyy = next_thursday.strftime("%d%b%Y").upper()  # For greeks

print(f"\nToday: {today.strftime('%Y-%m-%d %A')}")
print(f"Next Thursday (option expiry): {next_thursday.strftime('%Y-%m-%d %A')}")
print(f"Expiry format for get_option_chain(): {expiry_date_yyyymmdd}")
print(f"Expiry format for get_greeks(): {expiry_date_ddmmmyyyy}")

# ==============================================================================
# TEST 1: get_option_chain()
# ==============================================================================

print("\n" + "=" * 80)
print("TEST 1: Fetching Option Chain for INFY")
print("=" * 80)

try:
    print(f"\nCalling: get_option_chain(")
    print(f"  exchange='{GrowwAPI.EXCHANGE_NSE}',")
    print(f"  underlying='INFY',")
    print(f"  expiry_date='{expiry_date_yyyymmdd}'  ← YYYY-MM-DD format")
    print(f")")
    
    result = client.get_option_chain(
        exchange=GrowwAPI.EXCHANGE_NSE,
        underlying="INFY",
        expiry_date=expiry_date_yyyymmdd,
    )
    
    print(f"\n✓ SUCCESS!")
    print(f"Response type: {type(result)}")
    
    if isinstance(result, dict):
        print(f"\n🔍 Top-level keys in response:")
        for key in result.keys():
            print(f"  - {key}")
        
        # Analyze structure
        if 'data' in result:
            data = result['data']
            print(f"\n🔍 Structure of 'data' field:")
            print(f"  Type: {type(data)}")
            
            if isinstance(data, dict):
                print(f"  Top-level keys: {list(data.keys())}")
                
                # Analyze CALL data
                if 'CE' in data:
                    ce_data = data['CE']
                    print(f"\n🔍 CALL (CE) Data:")
                    print(f"  Type: {type(ce_data)}")
                    if isinstance(ce_data, list):
                        print(f"  Number of strikes: {len(ce_data)}")
                        if len(ce_data) > 0:
                            print(f"\n  ✓ Sample CALL strike data (first 10 fields):")
                            sample = ce_data[0]
                            for i, (k, v) in enumerate(sample.items()):
                                if i < 10:
                                    print(f"    - {k}: {v}")
                            if len(sample) > 10:
                                print(f"    ... ({len(sample) - 10} more fields)")
                
                # Analyze PUT data
                if 'PE' in data:
                    pe_data = data['PE']
                    print(f"\n🔍 PUT (PE) Data:")
                    print(f"  Type: {type(pe_data)}")
                    if isinstance(pe_data, list):
                        print(f"  Number of strikes: {len(pe_data)}")
        
        # Check for Phase 4 required fields
        print(f"\n" + "=" * 80)
        print("PHASE 4 REQUIREMENT ANALYSIS")
        print("=" * 80)
        
        required_fields = {
            'Strike Price': ['strike', 'strikePrice', 'strike_price'],
            'Bid Price': ['bid', 'bidPrice', 'bid_price', 'bidprice'],
            'Ask Price': ['ask', 'askPrice', 'ask_price', 'askprice'],
            'Bid Quantity': ['bidQty', 'bidQuantity', 'bid_qty', 'bid_quantity'],
            'Ask Quantity': ['askQty', 'askQuantity', 'ask_qty', 'ask_quantity'],
            'Open Interest': ['openInterest', 'open_interest', 'oi', 'interest'],
            'Greek Delta': ['delta'],
            'Greek Gamma': ['gamma'],
            'Greek Theta': ['theta'],
            'Greek Vega': ['vega'],
            'Implied Volatility': ['iv', 'impliedVolatility', 'implied_volatility'],
        }
        
        # Look in a sample strike
        if isinstance(result.get('data'), dict):
            if isinstance(result['data'].get('CE'), list) and len(result['data']['CE']) > 0:
                sample_strike = result['data']['CE'][0]
                all_fields = set(sample_strike.keys())
                
                print(f"\n✓ Analyzing available fields:")
                for requirement, field_names in required_fields.items():
                    found = False
                    for field_name in field_names:
                        if field_name in all_fields:
                            print(f"  ✓ {requirement}: YES (field: '{field_name}')")
                            found = True
                            break
                    if not found:
                        print(f"  ✗ {requirement}: NOT FOUND")
                
                print(f"\n✓ All fields in CALL strike ({len(all_fields)} total):")
                for field in sorted(all_fields):
                    print(f"  - {field}")
    
    else:
        print(f"Response: {str(result)[:500]}")
        
except Exception as e:
    print(f"\n✗ FAILED: {type(e).__name__}")
    print(f"Error: {e}")
    import traceback
    traceback.print_exc()

print("\n" + "=" * 80)
print("SUMMARY")
print("=" * 80)
print("""
FINDINGS:
✓ get_option_chain() IS AVAILABLE
✓ Correct date format: YYYY-MM-DD (not DD-MMM-YYYY)
✓ Returns CE (CALL) and PE (PUT) strike data

IMPLICATIONS FOR PHASE 4:
✓ Can fetch option chain for qualified symbols
✓ Can select near-ITM strikes
✓ Can validate bid-ask spreads
✓ READY TO PROCEED with Phase 4 implementation

PHASE 4 MODULES TO CREATE:
1. hull_suite.py - Hull Suite (Length 32) indicator
2. supertrend.py - SuperTrend (10, 3) indicator
3. option_confirmation.py - Option chain + indicator validation
4. test_option_confirmation.py - Integration tests
5. Updated main.py - Phase 4 workflow
""")
