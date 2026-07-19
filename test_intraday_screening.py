"""Unit tests for intraday_screening module (Top 5 gainers/losers)."""

import unittest
from unittest.mock import Mock

from growwapi import GrowwAPI
from intraday_screening import (
    calculate_symbol_pct_change,
    get_top_gainers_losers,
    format_gainers_losers_output,
)


def _make_candles(opening_price, closing_price):
    return [
        ['2026-07-17 09:15:00', opening_price, opening_price + 10, opening_price - 5, opening_price, 1000],
        ['2026-07-17 14:55:00', closing_price - 1, closing_price + 2, closing_price - 2, closing_price, 1000],
    ]


class TestCalculateSymbolPctChange(unittest.TestCase):
    def test_requests_correct_symbol_and_interval(self):
        """Regression guard: Groww rejects '5min' outright; must use CANDLE_INTERVAL_MIN_5."""
        mock_client = Mock()
        mock_client.get_historical_candles.return_value = {
            'candles': _make_candles(2500, 2550)
        }

        calculate_symbol_pct_change(mock_client, "RELIANCE", "2026-07-17 09:15:00", "2026-07-17 14:55:00")

        _, kwargs = mock_client.get_historical_candles.call_args
        self.assertEqual(kwargs['groww_symbol'], 'NSE-RELIANCE')
        self.assertEqual(kwargs['candle_interval'], GrowwAPI.CANDLE_INTERVAL_MIN_5)

    def test_calculates_pct_change(self):
        mock_client = Mock()
        mock_client.get_historical_candles.return_value = {
            'candles': _make_candles(2500, 2550)  # +2.00%
        }

        result = calculate_symbol_pct_change(mock_client, "RELIANCE", "start", "end")

        self.assertIsNotNone(result)
        symbol, pct_change, opening, current = result
        self.assertEqual(symbol, "RELIANCE")
        self.assertAlmostEqual(pct_change, 2.0)

    def test_returns_none_on_api_error(self):
        mock_client = Mock()
        mock_client.get_historical_candles.side_effect = Exception("boom")

        result = calculate_symbol_pct_change(mock_client, "RELIANCE", "start", "end")

        self.assertIsNone(result)

    def test_returns_none_on_empty_candles(self):
        mock_client = Mock()
        mock_client.get_historical_candles.return_value = {'candles': []}

        result = calculate_symbol_pct_change(mock_client, "RELIANCE", "start", "end")

        self.assertIsNone(result)


class TestGetTopGainersLosers(unittest.TestCase):
    def test_ranks_gainers_and_losers(self):
        mock_client = Mock()
        pct_changes = {
            "A": (100, 105),   # +5%
            "B": (100, 110),   # +10%
            "C": (100, 90),    # -10%
            "D": (100, 95),    # -5%
            "E": (100, 100.5), # +0.5%
        }

        def fake_get_historical_candles(**kwargs):
            symbol = kwargs['groww_symbol'].replace('NSE-', '')
            open_p, close_p = pct_changes[symbol]
            return {'candles': _make_candles(open_p, close_p)}

        mock_client.get_historical_candles.side_effect = fake_get_historical_candles

        gainers, losers = get_top_gainers_losers(mock_client, list(pct_changes.keys()), top_n=2)

        self.assertEqual([g['symbol'] for g in gainers], ["B", "A"])
        self.assertEqual([l['symbol'] for l in losers], ["C", "D"])

    def test_skips_failed_symbols(self):
        mock_client = Mock()

        def fake_get_historical_candles(**kwargs):
            if kwargs['groww_symbol'] == 'NSE-BAD':
                raise Exception("no data")
            return {'candles': _make_candles(100, 105)}

        mock_client.get_historical_candles.side_effect = fake_get_historical_candles

        gainers, losers = get_top_gainers_losers(mock_client, ["GOOD", "BAD"], top_n=5)

        symbols = {g['symbol'] for g in gainers} | {l['symbol'] for l in losers}
        self.assertIn("GOOD", symbols)
        self.assertNotIn("BAD", symbols)


class TestFormatGainersLosersOutput(unittest.TestCase):
    def test_formats_non_empty_lists(self):
        gainers = [{'symbol': 'A', 'pct_change': 2.5, 'open': 100, 'current': 102.5}]
        losers = [{'symbol': 'B', 'pct_change': -1.5, 'open': 100, 'current': 98.5}]

        output = format_gainers_losers_output(gainers, losers)

        self.assertIn("A", output)
        self.assertIn("B", output)

    def test_formats_empty_lists(self):
        output = format_gainers_losers_output([], [])

        self.assertIn("No gainers found", output)
        self.assertIn("No losers found", output)


if __name__ == '__main__':
    unittest.main()
