#!/usr/bin/env python3
"""
Standalone script to inspect the Groww instruments DataFrame structure.
Identifies all symbol-related fields without modifying any project files.
"""

import os
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from groww_connection import get_credentials, retry
from growwapi import GrowwAPI


def inspect_instruments():
    """Load instruments and print all fields and sample data."""
    
    print("=" * 80)
    print("GROWW INSTRUMENTS INSPECTION")
    print("=" * 80)
    
    try:
        # Authenticate
        api_key, api_secret = get_credentials()
        print(f"\n✓ Credentials loaded")
        
        # Create client
        client = GrowwAPI(api_key, api_secret)
        print(f"✓ GrowwAPI client created")
        
        # Get all instruments
        instruments_df = retry(client.get_all_instruments)
        print(f"✓ Instruments loaded: {len(instruments_df)} total")
        
        # Print all column names
        print(f"\nALL COLUMNS IN INSTRUMENTS DATAFRAME ({len(instruments_df.columns)} total):")
        print("-" * 80)
        for i, col in enumerate(instruments_df.columns, 1):
            print(f"  {i:2d}. {col}")
        
        # Filter for NSE FNO
        nse_fno = instruments_df[
            (instruments_df['exchange'] == 'NSE') & 
            (instruments_df['segment'] == 'FNO')
        ]
        print(f"\n✓ NSE FNO instruments: {len(nse_fno)} records")
        
        # Identify symbol-related columns
        symbol_cols = [col for col in instruments_df.columns if 'symbol' in col.lower()]
        token_cols = [col for col in instruments_df.columns if 'token' in col.lower()]
        id_cols = [col for col in instruments_df.columns if 'id' in col.lower()]
        all_identifier_cols = symbol_cols + token_cols + id_cols
        
        print(f"\nIDENTIFIER-RELATED COLUMNS:")
        print("-" * 80)
        print(f"Symbol columns: {symbol_cols}")
        print(f"Token columns: {token_cols}")
        print(f"ID columns: {id_cols}")
        
        # Show sample row from NSE FNO with all fields
        if len(nse_fno) > 0:
            print(f"\nSAMPLE NSE FNO INSTRUMENT (First record):")
            print("-" * 80)
            sample = nse_fno.iloc[0]
            
            print(f"\nAll fields:")
            for col in sorted(instruments_df.columns):
                value = sample[col]
                print(f"  {col:<40} = {repr(value)}")
            
            # Focus on identifier fields
            print(f"\nIdentifier fields specifically:")
            for col in all_identifier_cols:
                if col in sample.index:
                    value = sample[col]
                    print(f"  {col:<40} = {repr(value)}")
        
        # Show a few examples of NSE FNO symbols to understand patterns
        print(f"\nFIRST 10 NSE FNO INSTRUMENTS WITH SYMBOL FIELDS:")
        print("-" * 80)
        if len(symbol_cols) > 0:
            display_cols = ['exchange', 'segment'] + symbol_cols
            available_cols = [col for col in display_cols if col in instruments_df.columns]
            print(nse_fno[available_cols].head(10).to_string())
        
        # Check for unique underlying_symbol values (to find candidates)
        if 'underlying_symbol' in instruments_df.columns:
            unique_underlyings = nse_fno['underlying_symbol'].unique()
            print(f"\nUnique underlying symbols in NSE FNO: {len(unique_underlyings)}")
            print(f"First 10: {list(unique_underlyings[:10])}")
        
        # Look for 'groww_symbol' or similar field
        groww_symbol_fields = [col for col in instruments_df.columns if 'groww' in col.lower()]
        print(f"\nFields containing 'groww': {groww_symbol_fields}")
        
        return instruments_df, nse_fno, symbol_cols, token_cols, id_cols
        
    except Exception as e:
        print(f"\n✗ Error: {e}")
        import traceback
        traceback.print_exc()
        return None, None, None, None, None


if __name__ == '__main__':
    instruments_df, nse_fno, symbol_cols, token_cols, id_cols = inspect_instruments()
    
    if instruments_df is not None:
        print("\n" + "=" * 80)
        print("INSPECTION COMPLETE")
        print("=" * 80)
