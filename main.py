"""BTST Sniper entry point - Phase 3: Spot Qualification Engine."""

from datetime import datetime

from groww_connection import GrowwConnectionError, check_connection, connect
from universe import download_nse_fno_universe
from scanner import CONFIG
from sentiment import get_nifty_sentiment, format_sentiment_message
from intraday_screening import get_top_gainers_losers, format_gainers_losers_output
from spot_validation import validate_spot_chart, format_spot_validation_result


def main() -> int:
    """
    Phase 3: Spot Qualification Engine
    
    Workflow:
    1. 2:55 PM: Determine market sentiment (Nifty % change)
    2. 2:55 PM: Rank NSE F&O underlyings by intraday % change
    3. 2:55 PM: Select Top 5 Gainers (for CALLS) and Top 5 Losers (for PUTS)
    4. 3:20 PM: Validate spot chart for qualified candidates
    5. Output: Qualified CALL and PUT candidates ready for Phase 4 (Option Confirmation)
    """
    try:
        # Phase 3.1: Connect to Groww
        print("=" * 60)
        print("BTST SNIPER - SPOT QUALIFICATION ENGINE (Phase 3)")
        print("=" * 60)
        print()
        
        client = connect()
        profile = check_connection(client)
        symbols = download_nse_fno_universe(client)
        
        print("✓ Groww connection successful. NSE F&O access is enabled.")
        print(f"✓ Active segments: {', '.join(profile['active_segments'])}")
        print(f"✓ NSE F&O underlyings downloaded: {len(symbols)}")
        print()
        
    except GrowwConnectionError as error:
        print(f"✗ Groww connection failed: {error}")
        return 1
    
    try:
        # Phase 3.2: Market Sentiment (2:55 PM)
        print("=" * 60)
        print("STEP 1: MARKET SENTIMENT DETECTION (2:55 PM)")
        print("=" * 60)
        print()
        
        print("Calculating Nifty50 intraday % change...")
        sentiment = get_nifty_sentiment(
            client,
            bullish_threshold=CONFIG.get('NIFTY_BULLISH_THRESHOLD', 0.30),
            bearish_threshold=CONFIG.get('NIFTY_BEARISH_THRESHOLD', -0.30),
        )
        
        print(f"Market Sentiment: {format_sentiment_message(sentiment)}")
        print()
        
        # Phase 3.3: Top 5 Gainers/Losers (2:55 PM)
        print("=" * 60)
        print("STEP 2: INTRADAY SCREENING - TOP 5 GAINERS/LOSERS (2:55 PM)")
        print("=" * 60)
        print()
        
        print("Fetching 5-minute candles for all symbols...")
        gainers, losers = get_top_gainers_losers(client, symbols, top_n=5)
        
        print(format_gainers_losers_output(gainers, losers))
        print()
        
        # Phase 3.4: News Verification Reminder
        print("=" * 60)
        print("⚠️  MANUAL NEWS VERIFICATION REQUIRED")
        print("=" * 60)
        print()
        print("Before proceeding to spot chart validation, please verify:")
        print("  □ Quarterly Results")
        print("  □ AGM / Corporate Actions")
        print("  □ Major News or Announcements")
        print()
        print("Press ENTER to continue to spot chart validation (3:20 PM)...")
        input()
        print()
        
        # Phase 3.5: Spot Chart Validation (3:20 PM)
        print("=" * 60)
        print("STEP 3: SPOT CHART VALIDATION (3:20 PM)")
        print("=" * 60)
        print()
        
        qualified_calls = []
        qualified_puts = []
        
        # Validate gainers for CALL trades
        print("Validating TOP 5 GAINERS for CALL entry rules...")
        for gainer in gainers:
            symbol = gainer['symbol']
            is_valid, reason = validate_spot_chart(client, symbol, "CALL", CONFIG)
            
            if is_valid:
                qualified_calls.append(symbol)
                print(f"  ✓ {symbol:<10} QUALIFIED for CALL")
            else:
                print(f"  ✗ {symbol:<10} REJECTED - {reason}")
        
        print()
        
        # Validate losers for PUT trades
        print("Validating TOP 5 LOSERS for PUT entry rules...")
        for loser in losers:
            symbol = loser['symbol']
            is_valid, reason = validate_spot_chart(client, symbol, "PUT", CONFIG)
            
            if is_valid:
                qualified_puts.append(symbol)
                print(f"  ✓ {symbol:<10} QUALIFIED for PUT")
            else:
                print(f"  ✗ {symbol:<10} REJECTED - {reason}")
        
        print()
        
        # Phase 3.6: Summary and Output
        print("=" * 60)
        print("QUALIFIED CANDIDATES - READY FOR OPTION CONFIRMATION (Phase 4)")
        print("=" * 60)
        print()
        
        if qualified_calls:
            print(f"📈 CALL CANDIDATES ({len(qualified_calls)}):")
            for symbol in qualified_calls:
                print(f"   • {symbol}")
        else:
            print("📈 CALL CANDIDATES: None qualified")
        
        print()
        
        if qualified_puts:
            print(f"📉 PUT CANDIDATES ({len(qualified_puts)}):")
            for symbol in qualified_puts:
                print(f"   • {symbol}")
        else:
            print("📉 PUT CANDIDATES: None qualified")
        
        print()
        print(f"Total qualified candidates: {len(qualified_calls) + len(qualified_puts)}")
        print()
        print("Next step: Phase 4 (Option Confirmation Engine)")
        print("=" * 60)
        
        return 0
    
    except Exception as e:
        print(f"✗ Error during screening: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
