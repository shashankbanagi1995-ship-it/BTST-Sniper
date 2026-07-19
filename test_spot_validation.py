"""Unit tests for spot_validation module (previous-day breakout, RSI, wick checks)."""

import unittest
from unittest.mock import Mock

from growwapi import GrowwAPI
from spot_validation import (
    get_previous_day_high_low,
    get_intraday_rsi_and_wicks,
    validate_spot_chart,
)


def _rsi_ready_candles(start_price=2500, step=1.0, count=20):
    """Enough 5-min candles (>=14) for RSI to compute, trending upward."""
    candles = []
    price = start_price
    for i in range(count):
        candles.append([f'2026-07-17 09:{15 + i:02d}:00', price, price + 1, price - 1, price + step, 1000])
        price += step
    return candles


class TestGetPreviousDayHighLow(unittest.TestCase):
    def test_requests_correct_symbol_and_interval(self):
        """Regression guard: must request the daily interval via the SDK constant."""
        mock_client = Mock()
        mock_client.get_historical_candles.return_value = {
            'candles': [['2026-07-17', 2490, 2510, 2480, 2500, 100000]]
        }

        get_previous_day_high_low(mock_client, "RELIANCE")

        _, kwargs = mock_client.get_historical_candles.call_args
        self.assertEqual(kwargs['groww_symbol'], 'NSE-RELIANCE')
        self.assertEqual(kwargs['candle_interval'], GrowwAPI.CANDLE_INTERVAL_DAY)

    def test_extracts_high_low(self):
        mock_client = Mock()
        mock_client.get_historical_candles.return_value = {
            'candles': [['2026-07-17', 2490, 2510, 2480, 2500, 100000]]
        }

        result = get_previous_day_high_low(mock_client, "RELIANCE")

        self.assertEqual(result, (2510.0, 2480.0))

    def test_returns_none_on_api_error(self):
        mock_client = Mock()
        mock_client.get_historical_candles.side_effect = Exception("boom")

        result = get_previous_day_high_low(mock_client, "RELIANCE")

        self.assertIsNone(result)


class TestGetIntradayRsiAndWicks(unittest.TestCase):
    def test_requests_correct_symbol_and_interval(self):
        """Regression guard: Groww rejects '5min' outright; must use CANDLE_INTERVAL_MIN_5."""
        mock_client = Mock()
        mock_client.get_historical_candles.return_value = {'candles': _rsi_ready_candles()}

        get_intraday_rsi_and_wicks(mock_client, "RELIANCE")

        _, kwargs = mock_client.get_historical_candles.call_args
        self.assertEqual(kwargs['groww_symbol'], 'NSE-RELIANCE')
        self.assertEqual(kwargs['candle_interval'], GrowwAPI.CANDLE_INTERVAL_MIN_5)

    def test_returns_none_with_too_few_candles(self):
        mock_client = Mock()
        mock_client.get_historical_candles.return_value = {'candles': _rsi_ready_candles(count=5)}

        result = get_intraday_rsi_and_wicks(mock_client, "RELIANCE")

        self.assertIsNone(result)

    def test_returns_rsi_and_price_with_enough_candles(self):
        mock_client = Mock()
        mock_client.get_historical_candles.return_value = {'candles': _rsi_ready_candles()}

        result = get_intraday_rsi_and_wicks(mock_client, "RELIANCE")

        self.assertIsNotNone(result)
        self.assertIn('rsi', result)
        self.assertIn('current_price', result)
        self.assertIn('has_long_wicks', result)


class TestValidateSpotChart(unittest.TestCase):
    def test_rejects_when_previous_day_fetch_fails(self):
        mock_client = Mock()
        mock_client.get_historical_candles.return_value = {'candles': []}

        is_valid, reason = validate_spot_chart(mock_client, "RELIANCE", "CALL", {})

        self.assertFalse(is_valid)
        self.assertIn("previous day", reason.lower())

    def test_rejects_invalid_trade_type(self):
        mock_client = Mock()

        def fake_get_historical_candles(**kwargs):
            if kwargs['candle_interval'] == GrowwAPI.CANDLE_INTERVAL_DAY:
                return {'candles': [['2026-07-17', 2490, 2510, 2480, 2500, 100000]]}
            return {'candles': _rsi_ready_candles()}

        mock_client.get_historical_candles.side_effect = fake_get_historical_candles

        is_valid, reason = validate_spot_chart(mock_client, "RELIANCE", "SHORT", {})

        self.assertFalse(is_valid)
        self.assertIn("Invalid trade_type", reason)


if __name__ == '__main__':
    unittest.main()
