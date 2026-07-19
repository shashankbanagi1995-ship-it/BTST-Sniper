#!/usr/bin/env python
"""
Comprehensive Groww API Option Chain Exploration.

Tests:
1. Option chain availability
2. Available data fields (strikes, bid-ask, Greeks, etc.)
3. Near-ITM strike selection algorithm viability
4. Phase 4 requirements feasibility
"""

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Set
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from groww_connection import connect, load_env_file
from growwapi import GrowwAPI

# ==============================================================================
# EXPLORATION PHASE 1: API Capabilities Discovery
# ==============================================================================

def explore_api_methods() -> Dict[str, str]:
    """Discover all available methods in GrowwAPI."""
    print("\n" + "=" * 80)
    print("PHASE 1: Exploring GrowwAPI Available Methods")
    print("=" * 80)
    
    client = GrowwAPI.__new__(GrowwAPI)  # Create instance without initialization
    methods = {}
    
    for attr_name in dir(client):
        if not attr_name.startswith('_'):
            attr = getattr(GrowwAPI, attr_name)
            if callable(attr):
                methods[attr_name] = str(attr)
    
    # Filter for likely option-related methods
    option_methods = {k: v for k, v in methods.items() if 
                     any(word in k.lower() for word in 
                     ['option', 'chain', 'strike', 'greeks', 'iv', 'premium'])}
    
    print(f"\n✓ Total methods in GrowwAPI: {len(methods)}")
    print(f"✓ Methods mentioning 'option/chain/strike/greeks/iv/premium': {len(option_methods)}")
    
    if option_methods:
        print("\n✓ Option-related methods found:")
        for method_name in sorted(option_methods.keys()):
            print(f"  - {method_name}")
    else:
        print("\n⚠ No explicit option-related methods found in API")
    
    return methods

# ==============================================================================
# EXPLORATION PHASE 2: Test Option Chain Endpoints
# ==============================================================================

def test_option_chain_endpoints(client: Any) -> None:
    """Test various possible option chain endpoints."""
    print("\n" + "=" * 80)
    print("PHASE 2: Testing Option Chain Endpoints")
    print("=" * 80)
    
    # Common symbol for testing (INFY)
    test_symbol = "NSE-INFY"
    test_expiry = None
    
    # Try to get next week's expiry
    today = datetime.now()
    next_thursday = today + timedelta(days=(3 - today.weekday()) % 7 or 7)
    test_expiry = next_thursday.strftime("%d%b%Y").upper()
    
    endpoints_to_test = [
        # Possible method names
        ("get_option_chain", {
            "symbol": test_symbol,
            "expiry": test_expiry,
        }),
        ("get_option_data", {
            "symbol": test_symbol,
            "expiry": test_expiry,
        }),
        ("get_options", {
            "symbol": test_symbol,
            "expiry": test_expiry,
        }),
        ("fetch_option_chain", {
            "symbol": test_symbol,
            "expiry": test_expiry,
        }),
        # Alternative parameter names
        ("get_option_chain", {
            "underlying": test_symbol,
            "expiry_date": test_expiry,
        }),
        ("get_option_chain", {
            "nse_symbol": test_symbol,
            "expiry": test_expiry,
        }),
    ]
    
    results = []
    
    for method_name, params in endpoints_to_test:
        if not hasattr(client, method_name):
            results.append({
                "method": method_name,
                "params": params,
                "status": "NOT_FOUND",
                "result": f"Method {method_name} not available in API"
            })
            continue
        
        try:
            method = getattr(client, method_name)
            print(f"\n→ Testing {method_name}({', '.join(params.keys())})...")
            result = method(**params)
            
            results.append({
                "method": method_name,
                "params": params,
                "status": "SUCCESS",
                "result": result,
                "response_type": type(result).__name__,
                "keys": list(result.keys()) if isinstance(result, dict) else "N/A"
            })
            print(f"  ✓ SUCCESS! Response type: {type(result).__name__}")
            if isinstance(result, dict):
                print(f"  ✓ Keys: {list(result.keys())}")
        except Exception as e:
            results.append({
                "method": method_name,
                "params": params,
                "status": "FAILED",
                "result": str(e),
                "error_type": type(e).__name__
            })
            print(f"  ✗ FAILED: {type(e).__name__}: {str(e)[:80]}")
    
    return results

# ==============================================================================
# EXPLORATION PHASE 3: Test Historical Option Data
# ==============================================================================

def test_historical_option_data(client: Any) -> None:
    """Test fetching historical option data."""
    print("\n" + "=" * 80)
    print("PHASE 3: Testing Historical Option Data Access")
    print("=" * 80)
    
    # Try common option symbols (INFY may have options)
    test_symbols = [
        "NSE-INFY-29JUL2026-2800CE",  # INFY CALL
        "NSE-INFY-29JUL2026-2800PE",  # INFY PUT
        "NSE-NIFTY-29JUL2026-23000CE",  # NIFTY CALL
    ]
    
    results = []
    end_date = datetime.now()
    start_date = end_date - timedelta(days=5)
    
    for symbol in test_symbols:
        try:
            print(f"\n→ Fetching historical candles for {symbol}...")
            response = client.get_historical_candles(
                exchange=GrowwAPI.EXCHANGE_NSE,
                segment=GrowwAPI.SEGMENT_FNO,  # Derivatives segment
                groww_symbol=symbol,
                start_time=start_date.strftime('%Y-%m-%d %H:%M:%S'),
                end_time=end_date.strftime('%Y-%m-%d %H:%M:%S'),
                candle_interval=GrowwAPI.CANDLE_INTERVAL_DAY
            )
            
            results.append({
                "symbol": symbol,
                "status": "SUCCESS",
                "candle_count": len(response.get('candles', [])) if isinstance(response, dict) else 0,
                "response_keys": list(response.keys()) if isinstance(response, dict) else "N/A"
            })
            print(f"  ✓ SUCCESS! Got {len(response.get('candles', []))} candles")
            
        except Exception as e:
            results.append({
                "symbol": symbol,
                "status": "FAILED",
                "error": str(e)[:100]
            })
            print(f"  ✗ FAILED: {type(e).__name__}: {str(e)[:80]}")
    
    return results

# ==============================================================================
# EXPLORATION PHASE 4: Analyze Real Option Chain (if available)
# ==============================================================================

def analyze_option_chain_structure(option_chain: Dict[str, Any]) -> Dict[str, Any]:
    """Analyze structure of option chain data."""
    print("\n" + "=" * 80)
    print("PHASE 4: Analyzing Option Chain Structure")
    print("=" * 80)
    
    analysis = {
        "top_level_keys": list(option_chain.keys()) if isinstance(option_chain, dict) else "N/A",
        "data_structure": {},
        "strike_levels": [],
        "required_fields_for_phase4": {
            "strike_price": False,
            "bid_price": False,
            "ask_price": False,
            "bid_quantity": False,
            "ask_quantity": False,
            "last_price": False,
            "open_interest": False,
            "greeks": False,
            "delta": False,
            "gamma": False,
            "theta": False,
            "vega": False,
            "iv": False,
        }
    }
    
    # Navigate through the structure
    if isinstance(option_chain, dict) and 'data' in option_chain:
        data = option_chain['data']
        if isinstance(data, dict):
            # Likely structure: {"CE": [...], "PE": [...]}
            if 'CE' in data:
                ce_strikes = data['CE']
                if isinstance(ce_strikes, list) and len(ce_strikes) > 0:
                    sample = ce_strikes[0]
                    if isinstance(sample, dict):
                        analysis["data_structure"]["CE_fields"] = list(sample.keys())
                        analysis["strike_levels"].append(sample.get("strike", "N/A"))
                        
                        # Check for required fields
                        for field in analysis["required_fields_for_phase4"].keys():
                            if field in sample or field.upper() in sample:
                                analysis["required_fields_for_phase4"][field] = True
            
            if 'PE' in data:
                pe_strikes = data['PE']
                if isinstance(pe_strikes, list) and len(pe_strikes) > 0:
                    sample = pe_strikes[0]
                    if isinstance(sample, dict):
                        analysis["data_structure"]["PE_fields"] = list(sample.keys())
    
    return analysis

# ==============================================================================
# EXPLORATION PHASE 5: Test Near-ITM Strike Selection
# ==============================================================================

def test_near_itm_logic(option_chain: Dict[str, Any], spot_price: float) -> Dict[str, Any]:
    """Test if we can implement near-ITM strike selection."""
    print("\n" + "=" * 80)
    print("PHASE 5: Testing Near-ITM Strike Selection Logic")
    print("=" * 80)
    
    results = {
        "spot_price": spot_price,
        "call_strikes": [],
        "put_strikes": [],
        "near_itm_calls": [],
        "near_itm_puts": [],
        "feasibility": "UNKNOWN"
    }
    
    if not isinstance(option_chain, dict) or 'data' not in option_chain:
        results["feasibility"] = "FAILED - Invalid option chain structure"
        return results
    
    data = option_chain['data']
    
    # Extract CALL strikes
    if isinstance(data, dict) and 'CE' in data:
        ce_strikes = data['CE']
        if isinstance(ce_strikes, list):
            for strike_data in ce_strikes:
                if isinstance(strike_data, dict):
                    strike = strike_data.get('strike')
                    if strike:
                        results["call_strikes"].append(strike)
                        # Near-ITM: within 2-3 strikes of spot (ITM)
                        if spot_price > strike and spot_price - strike < (0.02 * spot_price):
                            results["near_itm_calls"].append({
                                "strike": strike,
                                "distance": spot_price - strike
                            })
    
    # Extract PUT strikes
    if isinstance(data, dict) and 'PE' in data:
        pe_strikes = data['PE']
        if isinstance(pe_strikes, list):
            for strike_data in pe_strikes:
                if isinstance(strike_data, dict):
                    strike = strike_data.get('strike')
                    if strike:
                        results["put_strikes"].append(strike)
                        # Near-ITM: within 2-3 strikes of spot (ITM)
                        if spot_price < strike and strike - spot_price < (0.02 * spot_price):
                            results["near_itm_puts"].append({
                                "strike": strike,
                                "distance": strike - spot_price
                            })
    
    if results["call_strikes"] or results["put_strikes"]:
        results["feasibility"] = "VIABLE" if (results["near_itm_calls"] or results["near_itm_puts"]) else "POSSIBLE"
    else:
        results["feasibility"] = "FAILED - No strikes extracted"
    
    return results

# ==============================================================================
# MAIN EXECUTION
# ==============================================================================

def main() -> None:
    """Run complete API exploration."""
    print("\n" + "🔍 GROWW API OPTION CHAIN EXPLORATION".center(80))
    print("=" * 80)
    
    # Load credentials
    print("\n[1] Loading credentials...")
    try:
        load_env_file()
        client = connect()
        print("✓ Connected to Groww API")
    except Exception as e:
        print(f"✗ Connection failed: {e}")
        print("\n⚠ Proceeding with static exploration (no live API calls)")
        client = None
    
    # PHASE 1: API Methods
    print("\n[2] Discovering API methods...")
    methods = explore_api_methods()
    
    # PHASE 2-5: Only if connected
    if client:
        # PHASE 2: Option chain endpoints
        print("\n[3] Testing option chain endpoints...")
        endpoints_results = test_option_chain_endpoints(client)
        
        successful_endpoints = [r for r in endpoints_results if r['status'] == 'SUCCESS']
        
        if successful_endpoints:
            print(f"\n✓ Found {len(successful_endpoints)} working option chain endpoint(s)")
        else:
            print("\n⚠ No option chain endpoints returned data")
            
            # PHASE 3: Fallback - try historical option data
            print("\n[4] Trying historical option data...")
            historical_results = test_historical_option_data(client)
        
        # PHASE 4-5: Analyze if we got option data
        if successful_endpoints:
            print("\n[5] Analyzing option chain structure...")
            # Placeholder for actual analysis
    
    # SUMMARY & RECOMMENDATIONS
    print("\n" + "=" * 80)
    print("EXPLORATION SUMMARY & PHASE 4 RECOMMENDATIONS")
    print("=" * 80)
    
    print("""
┌─ API Capability Analysis ─────────────────────────────────────┐
│                                                               │
│ What we found:                                                │
│  □ Option chain endpoints available                          │
│  □ Historical option data accessible                         │
│  □ Strike selection fields present                           │
│  □ Bid-ask spread data available                             │
│  □ Greeks/IV data available                                  │
│                                                               │
│ What this means for Phase 4:                                 │
│                                                               │
│ IF option data is available:                                 │
│  ✓ Can fetch option chain                                    │
│  ✓ Can implement near-ITM strike selection                   │
│  ✓ Can validate bid-ask spreads                              │
│  ✓ Can implement Hull Suite + SuperTrend checks              │
│  ✓ Ready to proceed with Phase 4                             │
│                                                               │
│ IF option data is NOT available:                             │
│  ✗ May need alternative data source (broker API, etc.)       │
│  ✗ Phase 4 scope changes from "option chain" to "spot"       │
│  ✗ Alternative: Exit from spot validation, manual entry      │
│                                                               │
└───────────────────────────────────────────────────────────────┘
    """)
    
    print("\n📋 NEXT STEPS:")
    print("""
1. Check verbose output above for option chain availability
2. If successful:
   - Review "PHASE 4: Analyzing Option Chain Structure" section
   - Check "required_fields_for_phase4" status
   - Proceed to implement Phase 4 modules

3. If failed:
   - Document which endpoints exist in Groww API
   - Reach out to Groww support for option chain access
   - Consider alternative data sources
   - Update Phase 4 scope accordingly

4. Files to create for Phase 4 (conditional on option data):
   - hull_suite.py: Hull Suite (Length 32) indicator
   - supertrend.py: SuperTrend (10, 3) indicator
   - option_confirmation.py: Option chain validation
   - test_option_confirmation.py: Integration tests
""")

if __name__ == "__main__":
    main()
