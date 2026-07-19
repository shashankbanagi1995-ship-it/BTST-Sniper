#!/usr/bin/env python
"""
Inspect full option chain response structure.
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

# Get next expiry date
today = datetime.now()
next_thursday = today + timedelta(days=(3 - today.weekday()) % 7 or 7)
expiry_date = next_thursday.strftime("%Y-%m-%d")

print(f"Fetching option chain for INFY with expiry {expiry_date}...\n")

result = client.get_option_chain(
    exchange=GrowwAPI.EXCHANGE_NSE,
    underlying="INFY",
    expiry_date=expiry_date,
)

print("=" * 80)
print("FULL OPTION CHAIN RESPONSE STRUCTURE")
print("=" * 80)

print(json.dumps(result, indent=2, default=str))
