"""Unit tests for indicators module (RSI, wick calculations)."""

import unittest
from indicators import (
    calculate_rsi,
    calculate_wick_percentages,
    is_wick_too_long,
    validate_rsi_for_trade,
)


class TestRSICalculation(unittest.TestCase):
    """Tests for RSI calculation."""
    
    def test_rsi_insufficient_data(self):
        """RSI should return None if insufficient data (< period + 1)."""
        closes = [100, 101, 102, 103]  # Only 4 values, need 15 for period=14
        rsi = calculate_rsi(closes, period=14)
        self.assertIsNone(rsi)
    
    def test_rsi_with_sufficient_data(self):
        """RSI should return value between 0-100 with sufficient data."""
        # Generate 20 closes (enough for period=14)
        closes = [100 + i for i in range(20)]  # Simple uptrend: 100, 101, 102, ..., 119
        rsi = calculate_rsi(closes, period=14)
        self.assertIsNotNone(rsi)
        self.assertGreaterEqual(rsi, 0)
        self.assertLessEqual(rsi, 100)
    
    def test_rsi_uptrend_high_value(self):
        """RSI should be high (>70) in strong uptrend."""
        # Strong uptrend: all gains, no losses
        closes = [100 + i for i in range(30)]
        rsi = calculate_rsi(closes, period=14)
        self.assertGreater(rsi, 70)  # Overbought territory
    
    def test_rsi_downtrend_low_value(self):
        """RSI should be low (<30) in strong downtrend."""
        # Strong downtrend: all losses, no gains
        closes = [100 - i for i in range(30)]
        rsi = calculate_rsi(closes, period=14)
        self.assertLess(rsi, 30)  # Oversold territory
    
    def test_rsi_neutral_range(self):
        """RSI should be around 50 in sideways market."""
        # Sideways: gains and losses balanced
        closes = [100, 101, 100, 101, 100, 101, 100, 101, 100, 101, 100, 101, 100, 101, 100]
        rsi = calculate_rsi(closes, period=14)
        self.assertIsNotNone(rsi)
        self.assertGreater(rsi, 30)  # Not oversold
        self.assertLess(rsi, 70)   # Not overbought
    
    def test_rsi_custom_period(self):
        """RSI should accept custom period."""
        closes = [100 + i for i in range(10)]  # Only 10 values
        rsi = calculate_rsi(closes, period=5)  # Period=5 needs only 6 values
        self.assertIsNotNone(rsi)
    
    def test_rsi_no_loss(self):
        """RSI should be 100 if only gains (no losses)."""
        closes = [100, 101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114]
        rsi = calculate_rsi(closes, period=14)
        self.assertEqual(rsi, 100.0)
    
    def test_rsi_no_gain(self):
        """RSI should be 0 if only losses (no gains)."""
        closes = [114, 113, 112, 111, 110, 109, 108, 107, 106, 105, 104, 103, 102, 101, 100]
        rsi = calculate_rsi(closes, period=14)
        self.assertEqual(rsi, 0.0)


class TestWickPercentages(unittest.TestCase):
    """Tests for wick percentage calculations."""
    
    def test_wick_no_wicks(self):
        """Candle with no wicks (body = high to low)."""
        upper_wick, lower_wick = calculate_wick_percentages(100, 110, 90, 105)
        # Upper wick: (110 - max(100, 105)) / 105 = (110-105)/105 = 4.76%
        self.assertAlmostEqual(upper_wick, (110 - 105) / 105 * 100, places=2)
        # Lower wick: (min(100, 105) - 90) / 105 = (100-90)/105 = 9.52%
        self.assertAlmostEqual(lower_wick, (100 - 90) / 105 * 100, places=2)
    
    def test_wick_upper_only(self):
        """Candle with only upper wick (close at open)."""
        upper_wick, lower_wick = calculate_wick_percentages(100, 120, 100, 100)
        self.assertGreater(upper_wick, 0)
        self.assertEqual(lower_wick, 0)
    
    def test_wick_lower_only(self):
        """Candle with only lower wick (close at open)."""
        upper_wick, lower_wick = calculate_wick_percentages(100, 100, 80, 100)
        self.assertEqual(upper_wick, 0)
        self.assertGreater(lower_wick, 0)
    
    def test_wick_zero_close(self):
        """Edge case: zero close price."""
        upper_wick, lower_wick = calculate_wick_percentages(100, 110, 90, 0)
        self.assertEqual(upper_wick, 0)
        self.assertEqual(lower_wick, 0)


class TestWickTooLong(unittest.TestCase):
    """Tests for long wick rejection logic."""
    
    def test_short_wicks_acceptable(self):
        """Candle with short wicks should pass."""
        is_too_long = is_wick_too_long(100, 102, 99, 101, max_wick_percent=30)
        self.assertFalse(is_too_long)
    
    def test_long_upper_wick_rejected(self):
        """Candle with long upper wick should be rejected."""
        # Upper wick = (130 - 101) / 101 * 100 = 28.7% (below 30% threshold, still acceptable)
        is_too_long = is_wick_too_long(100, 130, 99, 101, max_wick_percent=30)
        self.assertFalse(is_too_long)
        
        # Upper wick = (135 - 101) / 101 * 100 = 33.7% (above 30% threshold, rejected)
        is_too_long = is_wick_too_long(100, 135, 99, 101, max_wick_percent=30)
        self.assertTrue(is_too_long)
    
    def test_long_lower_wick_rejected(self):
        """Candle with long lower wick should be rejected."""
        # Lower wick = (100 - 70) / 101 * 100 = 29.7% (below 30%, acceptable)
        is_too_long = is_wick_too_long(100, 102, 70, 101, max_wick_percent=30)
        self.assertFalse(is_too_long)
        
        # Lower wick = (100 - 65) / 101 * 100 = 34.7% (above 30%, rejected)
        is_too_long = is_wick_too_long(100, 102, 65, 101, max_wick_percent=30)
        self.assertTrue(is_too_long)
    
    def test_custom_wick_threshold(self):
        """Should respect custom wick threshold."""
        # 15% upper wick with 10% threshold → rejected
        is_too_long = is_wick_too_long(100, 115, 99, 101, max_wick_percent=10)
        self.assertTrue(is_too_long)
        
        # 15% upper wick with 20% threshold → acceptable
        is_too_long = is_wick_too_long(100, 115, 99, 101, max_wick_percent=20)
        self.assertFalse(is_too_long)


class TestRSIValidation(unittest.TestCase):
    """Tests for BTST RSI validation rules."""
    
    def test_call_entry_valid_rsi(self):
        """CALL entry: RSI 50-75 should pass."""
        self.assertTrue(validate_rsi_for_trade(60, "CALL"))
        self.assertTrue(validate_rsi_for_trade(50, "CALL"))  # Boundary
        self.assertTrue(validate_rsi_for_trade(75, "CALL"))  # Boundary
    
    def test_call_entry_invalid_rsi_too_low(self):
        """CALL entry: RSI < 50 should fail."""
        self.assertFalse(validate_rsi_for_trade(49, "CALL"))
        self.assertFalse(validate_rsi_for_trade(30, "CALL"))
    
    def test_call_entry_invalid_rsi_too_high(self):
        """CALL entry: RSI > 75 should fail."""
        self.assertFalse(validate_rsi_for_trade(76, "CALL"))
        self.assertFalse(validate_rsi_for_trade(90, "CALL"))
    
    def test_put_entry_valid_rsi(self):
        """PUT entry: RSI 25-45 should pass."""
        self.assertTrue(validate_rsi_for_trade(35, "PUT"))
        self.assertTrue(validate_rsi_for_trade(25, "PUT"))  # Boundary
        self.assertTrue(validate_rsi_for_trade(45, "PUT"))  # Boundary
    
    def test_put_entry_invalid_rsi_too_low(self):
        """PUT entry: RSI < 25 should fail."""
        self.assertFalse(validate_rsi_for_trade(24, "PUT"))
        self.assertFalse(validate_rsi_for_trade(10, "PUT"))
    
    def test_put_entry_invalid_rsi_too_high(self):
        """PUT entry: RSI > 45 should fail."""
        self.assertFalse(validate_rsi_for_trade(46, "PUT"))
        self.assertFalse(validate_rsi_for_trade(60, "PUT"))
    
    def test_invalid_trade_type(self):
        """Invalid trade_type should return False."""
        self.assertFalse(validate_rsi_for_trade(50, "INVALID"))
        self.assertFalse(validate_rsi_for_trade(50, "call"))  # Case sensitive
    
    def test_custom_rsi_thresholds(self):
        """Should respect custom RSI thresholds."""
        # Custom CALL range: 55-70
        self.assertTrue(validate_rsi_for_trade(60, "CALL", rsi_call_min=55, rsi_call_max=70))
        self.assertFalse(validate_rsi_for_trade(50, "CALL", rsi_call_min=55, rsi_call_max=70))


if __name__ == '__main__':
    unittest.main()
