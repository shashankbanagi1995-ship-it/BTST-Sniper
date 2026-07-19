"""Download the NSE F&O underlying-symbol universe from Groww."""

from typing import Any, Dict, Iterable, List

from groww_connection import GrowwConnectionError, retry


def extract_nse_fno_symbols(instruments: Iterable[Dict[str, Any]]) -> List[str]:
    """Return unique NSE symbols that have both an equity CASH listing and an F&O contract.

    Groww's F&O segment also lists derivatives on indices (NIFTY, BANKNIFTY,
    ...) and placeholder/test instruments (e.g. '011NSETEST') under
    underlying_symbol. This strategy screens individual stocks, which
    requires fetching real CASH-segment OHLCV for the underlying (see
    scanner.fetch_ohlcv) -- something indices and test instruments never
    have, so every downstream fetch for one silently returns None. Requiring
    a matching NSE CASH 'EQ' listing filters these out at the source instead
    of relying on each fetch to fail gracefully.
    """
    instruments = list(instruments)  # consumed twice below

    equity_symbols = {
        instrument.get("trading_symbol")
        for instrument in instruments
        if instrument.get("exchange") == "NSE"
        and instrument.get("segment") == "CASH"
        and instrument.get("instrument_type") == "EQ"
    }

    symbols = set()
    for instrument in instruments:
        if instrument.get("exchange") != "NSE":
            continue
        if instrument.get("segment") != "FNO":
            continue

        symbol = instrument.get("underlying_symbol")
        if isinstance(symbol, str) and symbol.strip() and symbol.strip() in equity_symbols:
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
