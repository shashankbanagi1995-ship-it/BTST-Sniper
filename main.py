"""BTST Sniper entry point."""

from groww_connection import GrowwConnectionError, check_connection, connect
from universe import download_nse_fno_universe
from scanner import CONFIG, LOOKBACK_DAYS, scan_symbols, format_output


def main() -> int:
    try:
        client = connect()
        profile = check_connection(client)
        symbols = download_nse_fno_universe(client)
    except GrowwConnectionError as error:
        print(f"Groww connection failed: {error}")
        return 1

    print("Groww connection successful. NSE F&O access is enabled.")
    print(f"Active segments: {', '.join(profile['active_segments'])}")
    print(f"NSE F&O underlyings downloaded: {len(symbols)}")

    # Phase 2: Scan for BTST opportunities
    print("\nScanning for BTST opportunities...")
    results = scan_symbols(client, symbols, CONFIG, LOOKBACK_DAYS)

    if results:
        print("\n" + format_output(results))
        print(f"\nQualifying stocks: {len(results)}")
    else:
        print("No qualifying stocks found.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
