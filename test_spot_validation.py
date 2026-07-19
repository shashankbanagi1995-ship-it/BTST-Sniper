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


def _call_qualifying_candles():
    """20 candles with a moderate up-bias: RSI(14) ~= 63.8, within [50, 75]
    for CALL, with small wicks and a final close of 2510 (used to test the
    full validate_spot_chart success path, since a purely monotonic uptrend
    like _rsi_ready_candles() drives RSI to 100, outside the CALL range).
    """
    closes = [2502, 2501, 2503, 2502, 2504, 2503, 2505, 2504, 2506, 2505,
              2507, 2506, 2508, 2507, 2509, 2508, 2510, 2509, 2511, 2510]
    candles = []
    prev_close = closes[0] - 1
    for i, close in enumerate(closes):
        open_price = prev_close
        high = max(open_price, close) + 0.3
        low = min(open_price, close) - 0.3
        candles.append([f'2026-07-17 09:{15 + i:02d}:00', open_price, high, low, close, 1000])
        prev_close = close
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
        self.assertIn('closes', result)
        self.assertIn('highs', result)
        self.assertIn('lows', result)


class TestValidateSpotChart(unittest.TestCase):
    def test_rejects_when_previous_day_fetch_fails(self):
        mock_client = Mock()
        mock_client.get_historical_candles.return_value = {'candles': []}

        is_valid, reason, details = validate_spot_chart(mock_client, "RELIANCE", "CALL", {})

        self.assertFalse(is_valid)
        self.assertIn("previous day", reason.lower())
        self.assertIsNone(details)

    def test_rejects_invalid_trade_type(self):
        mock_client = Mock()

        def fake_get_historical_candles(**kwargs):
            if kwargs['candle_interval'] == GrowwAPI.CANDLE_INTERVAL_DAY:
                return {'candles': [['2026-07-17', 2490, 2510, 2480, 2500, 100000]]}
            return {'candles': _rsi_ready_candles()}

        mock_client.get_historical_candles.side_effect = fake_get_historical_candles

        is_valid, reason, details = validate_spot_chart(mock_client, "RELIANCE", "SHORT", {})

        self.assertFalse(is_valid)
        self.assertIn("Invalid trade_type", reason)
        self.assertIsNone(details)

    def test_returns_details_for_phase4_handoff_on_success(self):
        """Regression guard: Phase 4 wiring in main.py relies on these exact keys."""
        mock_client = Mock()

        def fake_get_historical_candles(**kwargs):
            if kwargs['candle_interval'] == GrowwAPI.CANDLE_INTERVAL_DAY:
                # Previous day high/low well below the qualifying candle series
                return {'candles': [['2026-07-16', 2400, 2420, 2390, 2410, 100000]]}
            return {'candles': _call_qualifying_candles()}

        mock_client.get_historical_candles.side_effect = fake_get_historical_candles

        is_valid, reason, details = validate_spot_chart(mock_client, "RELIANCE", "CALL", {})

        self.assertTrue(is_valid, reason)
        self.assertIsNotNone(details)
        self.assertIn('current_price', details)
        self.assertIn('closes_5min', details)
        self.assertIn('highs_5min', details)
        self.assertIn('lows_5min', details)
        self.assertEqual(len(details['closes_5min']), 20)


if __name__ == '__main__':
    unittest.main()
