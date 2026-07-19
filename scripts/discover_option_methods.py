#!/usr/bin/env python
"""
Test correct get_option_chain() signature.
"""

import inspect
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from groww_connection import connect, load_env_file
from growwapi import GrowwAPI

load_env_file()
client = connect()

print("=" * 80)
print("DISCOVERING get_option_chain() SIGNATURE")
print("=" * 80)

# Inspect the method
method = client.get_option_chain
sig = inspect.signature(method)

print(f"\nMethod: get_option_chain")
print(f"Signature: {sig}")
print(f"\nParameters:")
for param_name, param in sig.parameters.items():
    print(f"  {param_name}: {param.annotation if param.annotation != inspect.Parameter.empty else 'Any'}")
    if param.default != inspect.Parameter.empty:
        print(f"    (default: {param.default})")

print("\n" + "=" * 80)
print("DISCOVERING get_greeks() SIGNATURE")
print("=" * 80)

method_greeks = client.get_greeks
sig_greeks = inspect.signature(method_greeks)

print(f"\nMethod: get_greeks")
print(f"Signature: {sig_greeks}")
print(f"\nParameters:")
for param_name, param in sig_greeks.parameters.items():
    print(f"  {param_name}: {param.annotation if param.annotation != inspect.Parameter.empty else 'Any'}")
    if param.default != inspect.Parameter.empty:
        print(f"    (default: {param.default})")

# Try calling with correct parameters
print("\n" + "=" * 80)
print("TESTING get_option_chain() WITH CORRECT PARAMETERS")
print("=" * 80)

try:
    # Get option chain for INFY
    result = client.get_option_chain(
        exchange=GrowwAPI.EXCHANGE_NSE,
        segment=GrowwAPI.SEGMENT_FNO,
        groww_symbol="NSE-INFY",
    )
    
    print(f"\n✓ SUCCESS!")
    print(f"Response type: {type(result)}")
    if isinstance(result, dict):
        print(f"Keys: {list(result.keys())}")
        print(f"\nFull response (pretty-printed):")
        import json
        print(json.dumps(result, indent=2)[:1000])  # First 1000 chars
    else:
        print(f"Response: {str(result)[:500]}")
        
except Exception as e:
    print(f"\n✗ FAILED: {type(e).__name__}")
    print(f"Error: {e}")
    import traceback
    traceback.print_exc()
