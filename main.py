"""BTST Sniper entry point - Phase 3 (Spot Qualification) + Phase 4 (Option
Confirmation) + Phase 5 (Trade Decision Engine) + Phase 7 (Execution Engine,
dry-run only)."""

from datetime import datetime

from groww_connection import GrowwConnectionError, check_connection, connect
from universe import download_nse_fno_universe
from scanner import CONFIG
from sentiment import get_nifty_sentiment, format_sentiment_message
from intraday_screening import get_top_gainers_losers, format_gainers_losers_output
from spot_validation import validate_spot_chart, format_spot_validation_result
from option_confirmation import confirm_option_trade, format_confirmed_option
from trade_decision import InMemoryDecisionStore, format_trade_decision, make_trade_decision
from execution import PendingExitStore, execute_entry


def _confirm_candidate(client, candidate: dict, trade_type: str, config: dict) -> list:
    """Run Phase 4 confirmation for one spot-qualified candidate.

    Returns a one-item list with the confirmed option dict on success, or an
    empty list on rejection/error -- so a single candidate's failure (bad
    option-chain data, an unexpected exception) never stops the rest of the
    scan, matching the defensive pattern used throughout Phase 3.
    """
    symbol = candidate["symbol"]
    try:
        is_confirmed, message, option = confirm_option_trade(
            client,
            symbol,
            trade_type,
            candidate["current_price"],
            candidate["closes_5min"],
            candidate["highs_5min"],
            candidate["lows_5min"],
            config,
        )
    except Exception as error:
        print(f"  ✗ {symbol:<10} {trade_type:>4} option confirmation error - {error}")
        return []

    if is_confirmed:
        print(f"  ✓ {symbol:<10} {trade_type:>4} option CONFIRMED")
        return [option]

    print(f"  ✗ {symbol:<10} {trade_type:>4} option not confirmed - {message}")
    return []


def main() -> int:
    """
    Phase 3 (Spot Qualification) + Phase 4 (Option Confirmation) + Phase 5
    (Trade Decision Engine)

    Workflow:
    1. 2:55 PM: Determine market sentiment (Nifty % change)
    2. 2:55 PM: Rank NSE F&O underlyings by intraday % change
    3. 2:55 PM: Select Top 5 Gainers (for CALLS) and Top 5 Losers (for PUTS)
    4. 3:20 PM: Validate spot chart for qualified candidates
    5. 3:20 PM: Confirm option trade (chain, strike, spread/OI/volume, Hull
       Suite + SuperTrend alignment) for each spot-qualified candidate
    6. Apply final trade eligibility: duplicate-trade prevention and
       capital allocation, producing a standardized TradeDecision (with its
       mandatory next-day 09:15-09:20 time-based exit window) for every
       confirmed option
    7. Execution (dry-run only): build and log the exact broker order each
       approved TradeDecision requires, and record it in PendingExitStore so
       a scheduled run of execution.run_pending_exits() can find it at its
       exit window the next trading day. No real order is placed unless
       CONFIG['DRY_RUN'] is explicitly set to False -- a deliberate,
       separate decision, not made by this function.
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
            is_valid, reason, details = validate_spot_chart(client, symbol, "CALL", CONFIG)

            if is_valid:
                qualified_calls.append({"symbol": symbol, **details})
                print(f"  ✓ {symbol:<10} QUALIFIED for CALL")
            else:
                print(f"  ✗ {symbol:<10} REJECTED - {reason}")

        print()

        # Validate losers for PUT trades
        print("Validating TOP 5 LOSERS for PUT entry rules...")
        for loser in losers:
            symbol = loser['symbol']
            is_valid, reason, details = validate_spot_chart(client, symbol, "PUT", CONFIG)

            if is_valid:
                qualified_puts.append({"symbol": symbol, **details})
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
            for candidate in qualified_calls:
                print(f"   • {candidate['symbol']}")
        else:
            print("📈 CALL CANDIDATES: None qualified")

        print()

        if qualified_puts:
            print(f"📉 PUT CANDIDATES ({len(qualified_puts)}):")
            for candidate in qualified_puts:
                print(f"   • {candidate['symbol']}")
        else:
            print("📉 PUT CANDIDATES: None qualified")

        print()
        print(f"Total qualified candidates: {len(qualified_calls) + len(qualified_puts)}")
        print()

        # Phase 4: Option Confirmation Engine
        print("=" * 60)
        print("STEP 4: OPTION CONFIRMATION (Phase 4)")
        print("=" * 60)
        print()

        confirmed_trades = []

        for candidate in qualified_calls:
            confirmed_trades.extend(
                _confirm_candidate(client, candidate, "CALL", CONFIG)
            )

        for candidate in qualified_puts:
            confirmed_trades.extend(
                _confirm_candidate(client, candidate, "PUT", CONFIG)
            )

        print()
        print("=" * 60)
        print(f"CONFIRMED OPTION TRADES: {len(confirmed_trades)}")
        print("=" * 60)
        for option in confirmed_trades:
            print(format_confirmed_option(option))

        # Phase 5: Trade Decision Engine
        print("=" * 60)
        print("STEP 5: TRADE DECISION ENGINE (Phase 5)")
        print("=" * 60)
        print()

        decision_store = InMemoryDecisionStore(total_capital=CONFIG.get('TOTAL_CAPITAL'))
        trade_decisions = []

        for option in confirmed_trades:
            decision = make_trade_decision(option, CONFIG, decision_store)
            trade_decisions.append(decision)
            print(format_trade_decision(decision))

        approved = [d for d in trade_decisions if d.eligible]

        print()
        print("=" * 60)
        print(f"APPROVED TRADE DECISIONS: {len(approved)}")
        print("=" * 60)

        # Phase 7: Execution Engine (dry-run only)
        dry_run = CONFIG.get('DRY_RUN', True)
        print()
        print("=" * 60)
        print(f"STEP 6: EXECUTION ENGINE (Phase 7, {'DRY RUN' if dry_run else 'LIVE'})")
        print("=" * 60)
        print()

        if dry_run:
            print("DRY_RUN is True -- no real order will be placed. Every line below")
            print("is a log of the order that *would* be sent to Groww.")
            print()

        pending_store = PendingExitStore(CONFIG.get('PENDING_EXIT_STORE_PATH', 'pending_exits.json'))
        entries_logged = 0

        for decision in approved:
            try:
                execute_entry(client, decision, CONFIG)
                pending_store.add(decision)
                entries_logged += 1
            except ValueError as error:
                print(f"  ✗ {decision.symbol:<10} {decision.trade_type:>4} entry order not built - {error}")

        print()
        print(f"Entries logged: {entries_logged}")
        if dry_run:
            print("Run execution.run_pending_exits(client, CONFIG) the next trading")
            print("morning to log each entry's mandatory 09:15-09:20 exit.")

        return 0
    
    except Exception as e:
        print(f"✗ Error during screening: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
