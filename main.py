"""BTST Sniper entry point."""

from groww_connection import GrowwConnectionError, check_connection, connect
from universe import download_nse_fno_universe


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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
