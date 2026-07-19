"""Unit tests for universe module (NSE F&O underlying extraction)."""

import unittest
from unittest.mock import Mock

from groww_connection import GrowwConnectionError
from universe import download_nse_fno_universe, extract_nse_fno_symbols


def _instrument(exchange="NSE", segment="FNO", underlying_symbol=None,
                 trading_symbol=None, instrument_type=None):
    return {
        "exchange": exchange,
        "segment": segment,
        "underlying_symbol": underlying_symbol,
        "trading_symbol": trading_symbol,
        "instrument_type": instrument_type,
    }


class TestExtractNseFnoSymbols(unittest.TestCase):
    def test_includes_stock_with_matching_cash_eq_listing(self):
        instruments = [
            _instrument(segment="CASH", trading_symbol="RELIANCE", instrument_type="EQ"),
            _instrument(segment="FNO", underlying_symbol="RELIANCE", instrument_type="FUT"),
        ]

        self.assertEqual(extract_nse_fno_symbols(instruments), ["RELIANCE"])

    def test_excludes_index_underlying_without_cash_eq_listing(self):
        """NIFTY has an 'IDX' CASH listing, not 'EQ' -- must be excluded."""
        instruments = [
            _instrument(segment="CASH", trading_symbol="NIFTY", instrument_type="IDX"),
            _instrument(segment="FNO", underlying_symbol="NIFTY", instrument_type="FUT"),
            _instrument(segment="CASH", trading_symbol="RELIANCE", instrument_type="EQ"),
            _instrument(segment="FNO", underlying_symbol="RELIANCE", instrument_type="FUT"),
        ]

        self.assertEqual(extract_nse_fno_symbols(instruments), ["RELIANCE"])

    def test_excludes_underlying_with_no_cash_listing_at_all(self):
        """e.g. '011NSETEST'-style placeholder instruments with an FNO
        contract but no CASH listing whatsoever."""
        instruments = [
            _instrument(segment="FNO", underlying_symbol="011NSETEST", instrument_type="FUT"),
            _instrument(segment="CASH", trading_symbol="RELIANCE", instrument_type="EQ"),
            _instrument(segment="FNO", underlying_symbol="RELIANCE", instrument_type="FUT"),
        ]

        self.assertEqual(extract_nse_fno_symbols(instruments), ["RELIANCE"])

    def test_ignores_non_nse_exchange(self):
        instruments = [
            _instrument(exchange="BSE", segment="CASH", trading_symbol="RELIANCE", instrument_type="EQ"),
            _instrument(exchange="BSE", segment="FNO", underlying_symbol="RELIANCE", instrument_type="FUT"),
        ]

        self.assertEqual(extract_nse_fno_symbols(instruments), [])

    def test_ignores_non_fno_segment(self):
        instruments = [
            _instrument(segment="CASH", trading_symbol="RELIANCE", instrument_type="EQ"),
            _instrument(segment="COMMODITY", underlying_symbol="RELIANCE", instrument_type="FUT"),
        ]

        self.assertEqual(extract_nse_fno_symbols(instruments), [])

    def test_deduplicates_and_sorts(self):
        instruments = [
            _instrument(segment="CASH", trading_symbol="TCS", instrument_type="EQ"),
            _instrument(segment="CASH", trading_symbol="RELIANCE", instrument_type="EQ"),
            _instrument(segment="FNO", underlying_symbol="TCS", instrument_type="CE"),
            _instrument(segment="FNO", underlying_symbol="TCS", instrument_type="PE"),
            _instrument(segment="FNO", underlying_symbol="RELIANCE", instrument_type="FUT"),
        ]

        self.assertEqual(extract_nse_fno_symbols(instruments), ["RELIANCE", "TCS"])

    def test_handles_missing_or_blank_underlying_symbol(self):
        instruments = [
            _instrument(segment="CASH", trading_symbol="RELIANCE", instrument_type="EQ"),
            _instrument(segment="FNO", underlying_symbol=None, instrument_type="FUT"),
            _instrument(segment="FNO", underlying_symbol="  ", instrument_type="FUT"),
            _instrument(segment="FNO", underlying_symbol="RELIANCE", instrument_type="FUT"),
        ]

        self.assertEqual(extract_nse_fno_symbols(instruments), ["RELIANCE"])

    def test_empty_input_returns_empty_list(self):
        self.assertEqual(extract_nse_fno_symbols([]), [])


class TestDownloadNseFnoUniverse(unittest.TestCase):
    def test_returns_symbols_from_client(self):
        mock_client = Mock()
        mock_df = Mock()
        mock_df.to_dict.return_value = [
            _instrument(segment="CASH", trading_symbol="RELIANCE", instrument_type="EQ"),
            _instrument(segment="FNO", underlying_symbol="RELIANCE", instrument_type="FUT"),
        ]
        mock_client.get_all_instruments.return_value = mock_df

        symbols = download_nse_fno_universe(mock_client)

        self.assertEqual(symbols, ["RELIANCE"])

    def test_raises_clear_error_when_no_symbols_found(self):
        mock_client = Mock()
        mock_df = Mock()
        mock_df.to_dict.return_value = []
        mock_client.get_all_instruments.return_value = mock_df

        with self.assertRaises(GrowwConnectionError):
            download_nse_fno_universe(mock_client)

    def test_wraps_api_exception_as_groww_connection_error(self):
        mock_client = Mock()
        mock_client.get_all_instruments.side_effect = Exception("boom")

        with self.assertRaises(GrowwConnectionError):
            download_nse_fno_universe(mock_client)


if __name__ == "__main__":
    unittest.main()
