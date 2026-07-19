"""Unit tests for sentiment module (Nifty50 sentiment detection)."""

import unittest
from unittest.mock import Mock, patch
from growwapi import GrowwAPI
from sentiment import get_nifty_sentiment, format_sentiment_message


class TestNiftySentiment(unittest.TestCase):
    """Tests for Nifty50 sentiment detection."""
    
    def _create_mock_candles(self, opening_price, closing_price):
        """Helper: Create mock 5-minute candles."""
        return [
            ['2026-07-19 09:15:00', opening_price, opening_price + 10, opening_price - 5, opening_price, 1000],  # First candle
            ['2026-07-19 09:20:00', opening_price + 1, opening_price + 5, opening_price, opening_price + 2, 1000],
            ['2026-07-19 14:55:00', closing_price - 1, closing_price + 2, closing_price - 2, closing_price, 1000],  # Last candle
        ]
    
    def test_bullish_sentiment(self):
        """Nifty % change >= +0.30% should return BULLISH."""
        mock_client = Mock()
        candles = self._create_mock_candles(50000, 50150)  # +0.30% change
        mock_client.get_historical_candles.return_value = {'candles': candles}

        sentiment = get_nifty_sentiment(mock_client, bullish_threshold=0.30)
        self.assertEqual(sentiment, "BULLISH")

    def test_requests_correct_symbol_and_interval(self):
        """Regression guard: Groww rejects 'NSE-NIFTY50' and '5min' outright.

        A mock always returns canned candles regardless of what was asked
        for, so this must assert on the actual call arguments -- otherwise a
        wrong symbol/interval string passes every other test here while
        failing against the live API.
        """
        mock_client = Mock()
        candles = self._create_mock_candles(50000, 50150)
        mock_client.get_historical_candles.return_value = {'candles': candles}

        get_nifty_sentiment(mock_client)

        _, kwargs = mock_client.get_historical_candles.call_args
        self.assertEqual(kwargs['groww_symbol'], 'NSE-NIFTY')
        self.assertEqual(kwargs['candle_interval'], GrowwAPI.CANDLE_INTERVAL_MIN_5)
    
    def test_bearish_sentiment(self):
        """Nifty % change <= -0.30% should return BEARISH."""
        mock_client = Mock()
        candles = self._create_mock_candles(50000, 49850)  # -0.30% change
        mock_client.get_historical_candles.return_value = {'candles': candles}
        
        sentiment = get_nifty_sentiment(mock_client, bearish_threshold=-0.30)
        self.assertEqual(sentiment, "BEARISH")
    
    def test_neutral_sentiment(self):
        """Nifty % change between -0.30% and +0.30% should return NEUTRAL."""
        mock_client = Mock()
        candles = self._create_mock_candles(50000, 50010)  # +0.02% change (between -0.30 and +0.30)
        mock_client.get_historical_candles.return_value = {'candles': candles}
        
        sentiment = get_nifty_sentiment(mock_client, bullish_threshold=0.30, bearish_threshold=-0.30)
        self.assertEqual(sentiment, "NEUTRAL")
    
    def test_custom_thresholds(self):
        """Should respect custom sentiment thresholds."""
        mock_client = Mock()
        candles = self._create_mock_candles(50000, 50050)  # +0.10% change
        mock_client.get_historical_candles.return_value = {'candles': candles}
        
        # With default thresholds: 0.30%, this is NEUTRAL
        sentiment = get_nifty_sentiment(mock_client, bullish_threshold=0.30)
        self.assertEqual(sentiment, "NEUTRAL")
        
        # With lower threshold: 0.05%, this is BULLISH
        mock_client.reset_mock()
        mock_client.get_historical_candles.return_value = {'candles': candles}
        sentiment = get_nifty_sentiment(mock_client, bullish_threshold=0.05)
        self.assertEqual(sentiment, "BULLISH")
    
    def test_missing_candles(self):
        """Should raise exception if no candles returned."""
        mock_client = Mock()
        mock_client.get_historical_candles.return_value = {'candles': []}
        
        with self.assertRaises(Exception):
            get_nifty_sentiment(mock_client)
    
    def test_invalid_response_type(self):
        """Should raise exception if response is not a dict."""
        mock_client = Mock()
        mock_client.get_historical_candles.return_value = "not a dict"
        
        with self.assertRaises(Exception):
            get_nifty_sentiment(mock_client)
    
    def test_invalid_first_candle_format(self):
        """Should raise exception if first candle is malformed."""
        mock_client = Mock()
        mock_client.get_historical_candles.return_value = {
            'candles': [
                ['2026-07-19 09:15:00'],  # Too short (no open price)
            ]
        }
        
        with self.assertRaises(Exception):
            get_nifty_sentiment(mock_client)
    
    def test_zero_opening_price(self):
        """Should raise exception if opening price is zero."""
        mock_client = Mock()
        mock_client.get_historical_candles.return_value = {
            'candles': [
                ['2026-07-19 09:15:00', 0, 10, -5, 0, 1000],  # Opening price = 0
            ]
        }
        
        with self.assertRaises(Exception):
            get_nifty_sentiment(mock_client)


class TestSentimentMessage(unittest.TestCase):
    """Tests for sentiment message formatting."""
    
    def test_bullish_message(self):
        """Format bullish sentiment."""
        msg = format_sentiment_message("BULLISH")
        self.assertIn("BULLISH", msg)
        self.assertIn("📈", msg)
    
    def test_bearish_message(self):
        """Format bearish sentiment."""
        msg = format_sentiment_message("BEARISH")
        self.assertIn("BEARISH", msg)
        self.assertIn("📉", msg)
    
    def test_neutral_message(self):
        """Format neutral sentiment."""
        msg = format_sentiment_message("NEUTRAL")
        self.assertIn("NEUTRAL", msg)
        self.assertIn("➡️", msg)
    
    def test_message_with_pct_change(self):
        """Format sentiment with % change."""
        msg = format_sentiment_message("BULLISH", 0.45)
        self.assertIn("BULLISH", msg)
        self.assertIn("0.45", msg)
        self.assertIn("+", msg)  # Positive sign
    
    def test_message_with_negative_pct_change(self):
        """Format sentiment with negative % change."""
        msg = format_sentiment_message("BEARISH", -0.35)
        self.assertIn("BEARISH", msg)
        self.assertIn("0.35", msg)


if __name__ == '__main__':
    unittest.main()
