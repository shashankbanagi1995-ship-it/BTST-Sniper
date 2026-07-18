"""Download the NSE F&O underlying-symbol universe from Groww."""

from typing import Any, Dict, Iterable, List

from groww_connection import GrowwConnectionError, retry


def extract_nse_fno_symbols(instruments: Iterable[Dict[str, Any]]) -> List[str]:
    """Return unique NSE symbols that have at least one F&O contract."""
    symbols = set()
    for instrument in instruments:
        if instrument.get("exchange") != "NSE":
            continue
        if instrument.get("segment") != "FNO":
            continue

        symbol = instrument.get("underlying_symbol")
        if isinstance(symbol, str) and symbol.strip():
            symbols.add(symbol.strip())

    return sorted(symbols)


def download_nse_fno_universe(client: Any) -> List[str]:
    """Fetch Groww's instruments and return the current NSE F&O underlyings."""
    try:
        instruments = retry(client.get_all_instruments)
        records = instruments.to_dict("records")
    except GrowwConnectionError:
        raise
    except Exception as error:
        raise GrowwConnectionError(
            "Could not download the Groww instrument universe. Check your Groww API "
            "subscription and try again."
        ) from error

    symbols = extract_nse_fno_symbols(records)
    if not symbols:
        raise GrowwConnectionError(
            "Groww returned no NSE F&O underlyings. Try again later; if this continues, "
            "verify that your Groww account has F&O market-data access."
        )
    return symbols
