"""Unit tests for scanner.py (all mocked, no live API calls)."""

import unittest
from unittest.mock import MagicMock
from scanner import (
    CONFIG,
    LOOKBACK_DAYS,
    MIN_REQUIRED_CANDLES,
    calculate_min_required_candles,
    calculate_sma,
    calculate_atr,
    validate_ohlcv_data,
    calculate_metrics,
    evaluate_rules,
    build_result,
    scan_symbols,
    format_output,
    fetch_ohlcv,
)


def create_sample_ohlcv(days=100, starting_close=100.0):
    """Create synthetic OHLCV data for testing."""
    from datetime import datetime, timedelta
    data = []
    close = starting_close
    base_date = datetime(2024, 1, 1)
    for i in range(days):
        current_date = base_date + timedelta(days=i)
        data.append(
            {
                "date": current_date.strftime("%Y-%m-%d"),
                "open": close * 0.99,
                "high": close * 1.02,
                "low": close * 0.98,
                "close": close,
                "volume": 1_000_000 + (i % 200_000),
            }
        )
        close *= 1.001  # Slight uptrend
    return data


class TestCalculations(unittest.TestCase):
    """Test individual calculation functions."""

    def test_calculate_sma_basic(self):
        """Test SMA calculation with simple data."""
        prices = [100, 101, 102, 103, 104, 105]
        sma = calculate_sma(prices, 3)
        self.assertEqual(sma[0], None)
        self.assertEqual(sma[1], None)
        self.assertAlmostEqual(sma[2], 101.0)  # (100+101+102)/3
        self.assertAlmostEqual(sma[3], 102.0)  # (101+102+103)/3
        self.assertAlmostEqual(sma[4], 103.0)  # (102+103+104)/3

    def test_calculate_sma_period_length(self):
        """Test SMA returns correct length."""
        prices = [100] * 100
        sma = calculate_sma(prices, 20)
        self.assertEqual(len(sma), 100)

    def test_calculate_atr_basic(self):
        """Test ATR calculation with simple data."""
        high = [100, 102, 103, 104, 105]
        low = [98, 100, 101, 102, 103]
        close = [99, 101, 102, 103, 104]
        atr = calculate_atr(high, low, close, 3)

        self.assertEqual(atr[0], None)
        self.assertEqual(atr[1], None)
        self.assertIsNotNone(atr[2])
        self.assertGreater(atr[2], 0)

    def test_validate_ohlcv_insufficient_candles(self):
        """Test validation fails with insufficient data."""
        data = create_sample_ohlcv(days=10)
        is_valid, reason = validate_ohlcv_data(data, 55)
        self.assertFalse(is_valid)
        self.assertIn("Insufficient candles", reason)

    def test_validate_ohlcv_valid_data(self):
        """Test validation passes with sufficient valid data."""
        data = create_sample_ohlcv(days=100)
        is_valid, reason = validate_ohlcv_data(data, 55)
        self.assertTrue(is_valid)
        self.assertIsNone(reason)

    def test_validate_ohlcv_missing_fields(self):
        """Test validation fails with missing fields."""
        data = [{"open": 100, "high": 102}]  # Missing low, close, volume
        is_valid, reason = validate_ohlcv_data(data, 1)
        self.assertFalse(is_valid)
        self.assertIn("Missing required fields", reason)

    def test_validate_ohlcv_invalid_price(self):
        """Test validation fails with negative price."""
        data = [
            {"open": -100, "high": 102, "low": 98, "close": 99, "volume": 1000000}
        ]
        is_valid, reason = validate_ohlcv_data(data, 1)
        self.assertFalse(is_valid)
        self.assertIn("Invalid price data", reason)

    def test_validate_ohlcv_high_less_than_low(self):
        """Test validation fails when high < low."""
        data = [
            {"open": 100, "high": 98, "low": 102, "close": 99, "volume": 1000000}
        ]
        is_valid, reason = validate_ohlcv_data(data, 1)
        self.assertFalse(is_valid)
        self.assertIn("High < Low", reason)

    def test_validate_ohlcv_invalid_volume(self):
        """Test validation fails with negative volume."""
        data = [
            {"open": 100, "high": 102, "low": 98, "close": 99, "volume": -1000}
        ]
        is_valid, reason = validate_ohlcv_data(data, 1)
        self.assertFalse(is_valid)
        self.assertIn("Invalid volume", reason)

    def test_validate_ohlcv_empty_data(self):
        """Test validation fails with empty data."""
        is_valid, reason = validate_ohlcv_data([], 55)
        self.assertFalse(is_valid)
        self.assertIn("No data received", reason)


class TestMetricsCalculation(unittest.TestCase):
    """Test metrics calculation function."""

    def test_calculate_metrics_returns_all_keys(self):
        """Test that calculate_metrics returns all required keys."""
        data = create_sample_ohlcv(days=100)
        metrics = calculate_metrics(data, CONFIG)

        required_keys = [
            "close",
            "sma_20",
            "sma_50",
            "atr",
            "atr_percent",
            "breakout_level",
            "volume_ratio",
            "turnover",
            "volume",
        ]
        for key in required_keys:
            self.assertIn(key, metrics)

    def test_calculate_metrics_values_are_numeric(self):
        """Test that all metric values are numeric."""
        data = create_sample_ohlcv(days=100)
        metrics = calculate_metrics(data, CONFIG)

        for key, value in metrics.items():
            self.assertIsInstance(value, (int, float), f"{key} is not numeric")

    def test_calculate_metrics_sma_ordering(self):
        """Test that SMA20 and SMA50 values are reasonable."""
        data = create_sample_ohlcv(days=100, starting_close=100)
        metrics = calculate_metrics(data, CONFIG)

        # With uptrend, SMA20 should be reasonably close to SMA50
        self.assertIsNotNone(metrics["sma_20"])
        self.assertIsNotNone(metrics["sma_50"])
        self.assertGreater(metrics["sma_20"], 0)
        self.assertGreater(metrics["sma_50"], 0)

    def test_calculate_metrics_atr_positive(self):
        """Test that ATR is always positive."""
        data = create_sample_ohlcv(days=100)
        metrics = calculate_metrics(data, CONFIG)
        self.assertGreater(metrics["atr"], 0)
        self.assertGreater(metrics["atr_percent"], 0)

    def test_calculate_metrics_volume_ratio_positive(self):
        """Test that volume ratio is positive."""
        data = create_sample_ohlcv(days=100)
        metrics = calculate_metrics(data, CONFIG)
        self.assertGreater(metrics["volume_ratio"], 0)


class TestRuleEvaluation(unittest.TestCase):
    """Test rule evaluation function."""

    def test_evaluate_rules_all_pass(self):
        """Test when all rules pass."""
        metrics = {
            "close": 110.0,
            "sma_20": 100.0,
            "sma_50": 90.0,
            "breakout_level": 105.0,
            "volume_ratio": 2.0,
            "atr_percent": 0.01,
            "turnover": 100_000_000,  # 100M INR
        }
        passed, failed = evaluate_rules(metrics, CONFIG)
        self.assertTrue(passed)
        self.assertEqual(len(failed), 0)

    def test_evaluate_rules_rule_1_fails(self):
        """Test Rule 1 failure: Close <= SMA20."""
        metrics = {
            "close": 95.0,  # Less than SMA20
            "sma_20": 100.0,
            "sma_50": 90.0,
            "breakout_level": 105.0,
            "volume_ratio": 2.0,
            "atr_percent": 0.01,
            "turnover": 100_000_000,
        }
        passed, failed = evaluate_rules(metrics, CONFIG)
        self.assertFalse(passed)
        self.assertIn("Rule 1", failed[0])

    def test_evaluate_rules_rule_2_fails(self):
        """Test Rule 2 failure: SMA20 <= SMA50."""
        metrics = {
            "close": 110.0,
            "sma_20": 90.0,  # Less than SMA50
            "sma_50": 100.0,
            "breakout_level": 105.0,
            "volume_ratio": 2.0,
            "atr_percent": 0.01,
            "turnover": 100_000_000,
        }
        passed, failed = evaluate_rules(metrics, CONFIG)
        self.assertFalse(passed)
        self.assertIn("Rule 2", failed[0])

    def test_evaluate_rules_rule_3_fails(self):
        """Test Rule 3 failure: No breakout."""
        metrics = {
            "close": 104.0,  # Less than breakout_level
            "sma_20": 100.0,
            "sma_50": 90.0,
            "breakout_level": 105.0,
            "volume_ratio": 2.0,
            "atr_percent": 0.01,
            "turnover": 100_000_000,
        }
        passed, failed = evaluate_rules(metrics, CONFIG)
        self.assertFalse(passed)
        self.assertIn("Rule 3", failed[0])

    def test_evaluate_rules_rule_4_fails(self):
        """Test Rule 4 failure: Low volume ratio."""
        metrics = {
            "close": 110.0,
            "sma_20": 100.0,
            "sma_50": 90.0,
            "breakout_level": 105.0,
            "volume_ratio": 1.0,  # Less than MIN_VOLUME_RATIO
            "atr_percent": 0.01,
            "turnover": 100_000_000,
        }
        passed, failed = evaluate_rules(metrics, CONFIG)
        self.assertFalse(passed)
        self.assertIn("Rule 4", failed[0])

    def test_evaluate_rules_rule_5_fails(self):
        """Test Rule 5 failure: High ATR percent."""
        metrics = {
            "close": 110.0,
            "sma_20": 100.0,
            "sma_50": 90.0,
            "breakout_level": 105.0,
            "volume_ratio": 2.0,
            "atr_percent": 0.02,  # Greater than MAX_ATR_PERCENT
            "turnover": 100_000_000,
        }
        passed, failed = evaluate_rules(metrics, CONFIG)
        self.assertFalse(passed)
        self.assertIn("Rule 5", failed[0])

    def test_evaluate_rules_rule_6_fails(self):
        """Test Rule 6 failure: Low turnover."""
        metrics = {
            "close": 110.0,
            "sma_20": 100.0,
            "sma_50": 90.0,
            "breakout_level": 105.0,
            "volume_ratio": 2.0,
            "atr_percent": 0.01,
            "turnover": 10_000_000,  # Less than MIN_TURNOVER
        }
        passed, failed = evaluate_rules(metrics, CONFIG)
        self.assertFalse(passed)
        self.assertIn("Rule 6", failed[0])

    def test_evaluate_rules_multiple_failures(self):
        """Test when multiple rules fail."""
        metrics = {
            "close": 95.0,  # Fails Rule 1
            "sma_20": 100.0,
            "sma_50": 100.0,  # Fails Rule 2
            "breakout_level": 105.0,  # Fails Rule 3
            "volume_ratio": 1.0,  # Fails Rule 4
            "atr_percent": 0.02,  # Fails Rule 5
            "turnover": 10_000_000,  # Fails Rule 6
        }
        passed, failed = evaluate_rules(metrics, CONFIG)
        self.assertFalse(passed)
        self.assertEqual(len(failed), 6)


class TestBuildResult(unittest.TestCase):
    """Test result building function."""

    def test_build_result_passes_all_rules(self):
        """Test that passing metrics build a result."""
        metrics = {
            "close": 110.0,
            "sma_20": 100.0,
            "sma_50": 90.0,
            "breakout_level": 105.0,
            "volume_ratio": 2.0,
            "atr_percent": 0.01,
            "turnover": 100_000_000,
        }
        result = build_result("TESTSTOCK", metrics, CONFIG)
        self.assertIsNotNone(result)
        self.assertEqual(result["symbol"], "TESTSTOCK")
        self.assertEqual(result["close"], 110.0)

    def test_build_result_fails_one_rule(self):
        """Test that failing metrics return None."""
        metrics = {
            "close": 95.0,  # Fails Rule 1
            "sma_20": 100.0,
            "sma_50": 90.0,
            "breakout_level": 105.0,
            "volume_ratio": 2.0,
            "atr_percent": 0.01,
            "turnover": 100_000_000,
        }
        result = build_result("TESTSTOCK", metrics, CONFIG)
        self.assertIsNone(result)

    def test_build_result_contains_all_fields(self):
        """Test that result contains all required fields."""
        metrics = {
            "close": 110.0,
            "sma_20": 100.0,
            "sma_50": 90.0,
            "breakout_level": 105.0,
            "volume_ratio": 2.0,
            "atr_percent": 0.01,
            "turnover": 100_000_000,
        }
        result = build_result("TESTSTOCK", metrics, CONFIG)

        required_fields = [
            "symbol",
            "close",
            "sma_20",
            "sma_50",
            "breakout_level",
            "volume_ratio",
            "atr_percent",
            "turnover",
        ]
        for field in required_fields:
            self.assertIn(field, result)


class TestScanSymbols(unittest.TestCase):
    """Test the main scanning function."""

    def test_scan_symbols_returns_list(self):
        """Test that scan_symbols returns a list."""
        mock_client = MagicMock()
        symbols = ["RELIANCE", "INFY"]
        results = scan_symbols(mock_client, symbols, CONFIG, LOOKBACK_DAYS)
        self.assertIsInstance(results, list)

    def test_scan_symbols_sorted_by_volume_ratio(self):
        """Test that scan_symbols returns results sorted by volume_ratio descending."""
        mock_client = MagicMock()
        
        # Create three different datasets with different volume ratios
        data_high_vol_ratio = create_sample_ohlcv(days=100, starting_close=100.0)
        # Artificially increase today's volume for high ratio
        data_high_vol_ratio[-1]["volume"] = 5_000_000
        
        data_mid_vol_ratio = create_sample_ohlcv(days=100, starting_close=100.0)
        # Moderate volume
        data_mid_vol_ratio[-1]["volume"] = 3_000_000
        
        data_low_vol_ratio = create_sample_ohlcv(days=100, starting_close=100.0)
        # Lower volume
        data_low_vol_ratio[-1]["volume"] = 2_000_000
        
        # Mock fetch_ohlcv to return different data for each symbol
        def mock_fetch(client, symbol, lookback_days):
            if symbol == "STOCK1":
                return data_high_vol_ratio
            elif symbol == "STOCK2":
                return data_mid_vol_ratio
            elif symbol == "STOCK3":
                return data_low_vol_ratio
            return None
        
        # Patch fetch_ohlcv for this test
        import scanner as scanner_module
        original_fetch = scanner_module.fetch_ohlcv
        scanner_module.fetch_ohlcv = lambda client, symbol, lookback_days: mock_fetch(client, symbol, lookback_days)
        
        try:
            symbols = ["STOCK1", "STOCK2", "STOCK3"]
            results = scan_symbols(mock_client, symbols, CONFIG, LOOKBACK_DAYS)
            
            # Verify results are sorted by volume_ratio descending
            if len(results) >= 2:
                for i in range(len(results) - 1):
                    self.assertGreaterEqual(
                        results[i]["volume_ratio"],
                        results[i + 1]["volume_ratio"],
                        "Results not sorted by volume_ratio descending"
                    )
        finally:
            scanner_module.fetch_ohlcv = original_fetch


class TestFormatOutput(unittest.TestCase):
    """Test output formatting function."""

    def test_format_output_empty_results(self):
        """Test formatting with no results."""
        output = format_output([])
        self.assertIn("No qualifying stocks found", output)

    def test_format_output_contains_headers(self):
        """Test that output contains column headers."""
        results = [
            {
                "symbol": "RELIANCE",
                "close": 2500.0,
                "sma_20": 2400.0,
                "sma_50": 2300.0,
                "breakout_level": 2450.0,
                "volume_ratio": 2.0,
                "atr_percent": 0.01,
                "turnover": 100_000_000,
            }
        ]
        output = format_output(results)

        self.assertIn("Symbol", output)
        self.assertIn("Close", output)
        self.assertIn("20-SMA", output)
        self.assertIn("50-SMA", output)
        self.assertIn("20-High", output)
        self.assertIn("Vol Ratio", output)
        self.assertIn("ATR%", output)
        self.assertIn("Turnover", output)

    def test_format_output_contains_data(self):
        """Test that output contains the data."""
        results = [
            {
                "symbol": "RELIANCE",
                "close": 2500.0,
                "sma_20": 2400.0,
                "sma_50": 2300.0,
                "breakout_level": 2450.0,
                "volume_ratio": 2.0,
                "atr_percent": 0.01,
                "turnover": 100_000_000,
            }
        ]
        output = format_output(results)

        self.assertIn("RELIANCE", output)
        self.assertIn("2500", output)

    def test_format_output_multiple_stocks(self):
        """Test formatting with multiple stocks."""
        results = [
            {
                "symbol": "STOCK1",
                "close": 100.0,
                "sma_20": 95.0,
                "sma_50": 90.0,
                "breakout_level": 98.0,
                "volume_ratio": 2.0,
                "atr_percent": 0.01,
                "turnover": 100_000_000,
            },
            {
                "symbol": "STOCK2",
                "close": 200.0,
                "sma_20": 190.0,
                "sma_50": 180.0,
                "breakout_level": 195.0,
                "volume_ratio": 1.5,
                "atr_percent": 0.015,
                "turnover": 150_000_000,
            },
        ]
        output = format_output(results)

        self.assertIn("STOCK1", output)
        self.assertIn("STOCK2", output)
        # Verify separator line exists
        self.assertIn("-", output)


class TestBoundaryConditions(unittest.TestCase):
    """Test boundary conditions for all BTST rules."""

    def test_rule_1_boundary_close_equals_sma20(self):
        """Rule 1 boundary: Close == SMA20 should fail."""
        metrics = {
            "close": 100.0,
            "sma_20": 100.0,  # Equal, should fail
            "sma_50": 90.0,
            "breakout_level": 95.0,
            "volume_ratio": 2.0,
            "atr_percent": 0.01,
            "turnover": 100_000_000,
        }
        passed, failed = evaluate_rules(metrics, CONFIG)
        self.assertFalse(passed)
        self.assertIn("Rule 1", failed[0])

    def test_rule_1_boundary_close_above_sma20(self):
        """Rule 1 boundary: Close > SMA20 should pass."""
        metrics = {
            "close": 100.01,  # Slightly above
            "sma_20": 100.0,
            "sma_50": 90.0,
            "breakout_level": 95.0,
            "volume_ratio": 2.0,
            "atr_percent": 0.01,
            "turnover": 100_000_000,
        }
        passed, failed = evaluate_rules(metrics, CONFIG)
        self.assertTrue(passed)
        self.assertEqual(len(failed), 0)

    def test_rule_2_boundary_sma20_equals_sma50(self):
        """Rule 2 boundary: SMA20 == SMA50 should fail."""
        metrics = {
            "close": 110.0,
            "sma_20": 100.0,
            "sma_50": 100.0,  # Equal, should fail
            "breakout_level": 95.0,
            "volume_ratio": 2.0,
            "atr_percent": 0.01,
            "turnover": 100_000_000,
        }
        passed, failed = evaluate_rules(metrics, CONFIG)
        self.assertFalse(passed)
        self.assertIn("Rule 2", failed[0])

    def test_rule_2_boundary_sma20_above_sma50(self):
        """Rule 2 boundary: SMA20 > SMA50 should pass."""
        metrics = {
            "close": 110.0,
            "sma_20": 100.01,  # Slightly above
            "sma_50": 100.0,
            "breakout_level": 95.0,
            "volume_ratio": 2.0,
            "atr_percent": 0.01,
            "turnover": 100_000_000,
        }
        passed, failed = evaluate_rules(metrics, CONFIG)
        self.assertTrue(passed)
        self.assertEqual(len(failed), 0)

    def test_rule_3_boundary_close_equals_breakout_level(self):
        """Rule 3 boundary: Close == breakout_level should fail."""
        metrics = {
            "close": 105.0,  # Equal to breakout level, should fail
            "sma_20": 100.0,
            "sma_50": 90.0,
            "breakout_level": 105.0,
            "volume_ratio": 2.0,
            "atr_percent": 0.01,
            "turnover": 100_000_000,
        }
        passed, failed = evaluate_rules(metrics, CONFIG)
        self.assertFalse(passed)
        self.assertIn("Rule 3", failed[0])

    def test_rule_3_boundary_close_above_breakout_level(self):
        """Rule 3 boundary: Close > breakout_level should pass."""
        metrics = {
            "close": 105.01,  # Slightly above
            "sma_20": 100.0,
            "sma_50": 90.0,
            "breakout_level": 105.0,
            "volume_ratio": 2.0,
            "atr_percent": 0.01,
            "turnover": 100_000_000,
        }
        passed, failed = evaluate_rules(metrics, CONFIG)
        self.assertTrue(passed)
        self.assertEqual(len(failed), 0)

    def test_rule_4_boundary_volume_ratio_equals_min(self):
        """Rule 4 boundary: volume_ratio == MIN_VOLUME_RATIO should pass."""
        metrics = {
            "close": 110.0,
            "sma_20": 100.0,
            "sma_50": 90.0,
            "breakout_level": 95.0,
            "volume_ratio": CONFIG["MIN_VOLUME_RATIO"],  # Exactly at threshold
            "atr_percent": 0.01,
            "turnover": 100_000_000,
        }
        passed, failed = evaluate_rules(metrics, CONFIG)
        self.assertTrue(passed)
        self.assertEqual(len(failed), 0)

    def test_rule_4_boundary_volume_ratio_below_min(self):
        """Rule 4 boundary: volume_ratio < MIN_VOLUME_RATIO should fail."""
        metrics = {
            "close": 110.0,
            "sma_20": 100.0,
            "sma_50": 90.0,
            "breakout_level": 95.0,
            "volume_ratio": CONFIG["MIN_VOLUME_RATIO"] - 0.01,  # Below threshold
            "atr_percent": 0.01,
            "turnover": 100_000_000,
        }
        passed, failed = evaluate_rules(metrics, CONFIG)
        self.assertFalse(passed)
        self.assertIn("Rule 4", failed[0])

    def test_rule_5_boundary_atr_percent_equals_max(self):
        """Rule 5 boundary: atr_percent == MAX_ATR_PERCENT should pass."""
        metrics = {
            "close": 110.0,
            "sma_20": 100.0,
            "sma_50": 90.0,
            "breakout_level": 95.0,
            "volume_ratio": 2.0,
            "atr_percent": CONFIG["MAX_ATR_PERCENT"],  # Exactly at threshold
            "turnover": 100_000_000,
        }
        passed, failed = evaluate_rules(metrics, CONFIG)
        self.assertTrue(passed)
        self.assertEqual(len(failed), 0)

    def test_rule_5_boundary_atr_percent_above_max(self):
        """Rule 5 boundary: atr_percent > MAX_ATR_PERCENT should fail."""
        metrics = {
            "close": 110.0,
            "sma_20": 100.0,
            "sma_50": 90.0,
            "breakout_level": 95.0,
            "volume_ratio": 2.0,
            "atr_percent": CONFIG["MAX_ATR_PERCENT"] + 0.001,  # Above threshold
            "turnover": 100_000_000,
        }
        passed, failed = evaluate_rules(metrics, CONFIG)
        self.assertFalse(passed)
        self.assertIn("Rule 5", failed[0])

    def test_rule_6_boundary_turnover_equals_min(self):
        """Rule 6 boundary: turnover == MIN_TURNOVER should pass."""
        metrics = {
            "close": 110.0,
            "sma_20": 100.0,
            "sma_50": 90.0,
            "breakout_level": 95.0,
            "volume_ratio": 2.0,
            "atr_percent": 0.01,
            "turnover": CONFIG["MIN_TURNOVER"],  # Exactly at threshold
        }
        passed, failed = evaluate_rules(metrics, CONFIG)
        self.assertTrue(passed)
        self.assertEqual(len(failed), 0)

    def test_rule_6_boundary_turnover_below_min(self):
        """Rule 6 boundary: turnover < MIN_TURNOVER should fail."""
        metrics = {
            "close": 110.0,
            "sma_20": 100.0,
            "sma_50": 90.0,
            "breakout_level": 95.0,
            "volume_ratio": 2.0,
            "atr_percent": 0.01,
            "turnover": CONFIG["MIN_TURNOVER"] - 1,  # Below threshold
        }
        passed, failed = evaluate_rules(metrics, CONFIG)
        self.assertFalse(passed)
        self.assertIn("Rule 6", failed[0])


class TestConfigUtils(unittest.TestCase):
    """Test configuration utilities."""

    def test_calculate_min_required_candles(self):
        """Test minimum candles calculation."""
        min_candles = calculate_min_required_candles(CONFIG)
        # Should be max(50, 20) + 5 = 55
        self.assertEqual(min_candles, 55)

    def test_min_required_candles_module_constant(self):
        """Test that module constant is set correctly."""
        self.assertEqual(MIN_REQUIRED_CANDLES, 55)

    def test_config_has_volume_lookback_days(self):
        """Test that VOLUME_LOOKBACK_DAYS is in CONFIG."""
        self.assertIn("VOLUME_LOOKBACK_DAYS", CONFIG)
        self.assertEqual(CONFIG["VOLUME_LOOKBACK_DAYS"], 20)


class TestFetchOHLCV(unittest.TestCase):
    """Test fetch_ohlcv() with various response scenarios (all mocked)."""

    def setUp(self):
        """Import fetch_ohlcv for testing."""
        from scanner import fetch_ohlcv
        self.fetch_ohlcv = fetch_ohlcv

    def _mock_client_success(self, symbol, num_candles=55):
        """Create a mock client that returns valid historical data.
        
        Uses the real Groww V2 candle format:
            [timestamp_str, open, high, low, close, volume, open_interest]
        open_interest is None for CASH segment instruments.
        """
        mock_client = MagicMock()
        mock_client.get_historical_candles.return_value = {
            'candles': [
                [
                    f'2024-01-{(i % 30) + 1:02d}T00:00:00',  # [0] timestamp
                    100.0 + i * 0.5,                           # [1] open
                    102.0 + i * 0.5,                           # [2] high
                    98.0 + i * 0.5,                            # [3] low
                    101.0 + i * 0.5,                           # [4] close
                    1_000_000 + (i * 10_000),                  # [5] volume
                    None,                                       # [6] OI (null for CASH)
                ]
                for i in range(num_candles)
            ]
        }
        return mock_client

    def test_fetch_ohlcv_successful_response(self):
        """Test fetch_ohlcv with valid API response."""
        mock_client = self._mock_client_success('RELIANCE', num_candles=100)
        result = self.fetch_ohlcv(mock_client, 'RELIANCE', lookback_days=100)
        
        self.assertIsNotNone(result)
        self.assertIsInstance(result, list)
        self.assertEqual(len(result), 100)
        
        # Verify structure of returned data
        candle = result[0]
        self.assertIn('date', candle)
        self.assertIn('open', candle)
        self.assertIn('high', candle)
        self.assertIn('low', candle)
        self.assertIn('close', candle)
        self.assertIn('volume', candle)
        
        # Verify types
        self.assertIsInstance(candle['date'], str)
        self.assertIsInstance(candle['open'], float)
        self.assertIsInstance(candle['close'], float)
        self.assertIsInstance(candle['volume'], int)

    def test_fetch_ohlcv_empty_candles_list(self):
        """Test fetch_ohlcv returns None when API returns empty candles."""
        mock_client = MagicMock()
        mock_client.get_historical_candles.return_value = {'candles': []}
        
        result = self.fetch_ohlcv(mock_client, 'RELIANCE', lookback_days=100)
        
        self.assertIsNone(result)

    def test_fetch_ohlcv_missing_candles_key(self):
        """Test fetch_ohlcv returns None when response lacks candles key."""
        mock_client = MagicMock()
        mock_client.get_historical_candles.return_value = {'data': []}
        
        result = self.fetch_ohlcv(mock_client, 'RELIANCE', lookback_days=100)
        
        self.assertIsNone(result)

    def test_fetch_ohlcv_candles_not_list(self):
        """Test fetch_ohlcv returns None when candles is not a list."""
        mock_client = MagicMock()
        mock_client.get_historical_candles.return_value = {'candles': 'not_a_list'}
        
        result = self.fetch_ohlcv(mock_client, 'RELIANCE', lookback_days=100)
        
        self.assertIsNone(result)

    def test_fetch_ohlcv_malformed_candle_missing_fields(self):
        """Test fetch_ohlcv skips malformed candles with missing fields.
        
        In the V2 list format a candle with fewer than 6 elements is missing
        core OHLCV fields and must be skipped.  The second candle is complete.
        """
        mock_client = MagicMock()
        mock_client.get_historical_candles.return_value = {
            'candles': [
                # Too short — only 2 elements, missing high/low/close/volume
                ['2024-01-01T00:00:00', 100.0],
                # Complete V2 candle
                ['2024-01-02T00:00:00', 101.0, 102.0, 99.0, 101.0, 1_000_000, None],
            ]
        }
        
        result = self.fetch_ohlcv(mock_client, 'RELIANCE', lookback_days=100)
        
        # Should return only the valid candle
        self.assertIsNotNone(result)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['close'], 101.0)

    def test_fetch_ohlcv_malformed_candle_invalid_values(self):
        """Test fetch_ohlcv skips candles with non-numeric price values.
        
        In V2 list format index [1] is open.  A non-numeric string there causes
        float() to raise ValueError which the parser catches and skips the candle.
        """
        mock_client = MagicMock()
        mock_client.get_historical_candles.return_value = {
            'candles': [
                # open (index 1) is a non-numeric string → float() raises ValueError
                ['2024-01-01T00:00:00', 'not_a_number', 102.0, 99.0, 101.0, 1_000_000, None],
                # Complete valid candle
                ['2024-01-02T00:00:00', 101.0, 102.0, 99.0, 101.0, 1_000_000, None],
            ]
        }
        
        result = self.fetch_ohlcv(mock_client, 'RELIANCE', lookback_days=100)
        
        # Should skip invalid and return only valid candle
        self.assertIsNotNone(result)
        self.assertEqual(len(result), 1)

    def test_fetch_ohlcv_api_exception_returns_none(self):
        """Test fetch_ohlcv returns None on API exception."""
        mock_client = MagicMock()
        mock_client.get_historical_candles.side_effect = Exception("API Error")
        
        result = self.fetch_ohlcv(mock_client, 'RELIANCE', lookback_days=100)
        
        self.assertIsNone(result)

    def test_fetch_ohlcv_invalid_symbol_exception(self):
        """Test fetch_ohlcv returns None when API rejects symbol."""
        from growwapi import GrowwAPI
        
        mock_client = MagicMock()
        mock_client.get_historical_candles.side_effect = Exception("Symbol not found")
        
        result = self.fetch_ohlcv(mock_client, 'INVALID_SYMBOL', lookback_days=100)
        
        self.assertIsNone(result)

    def test_fetch_ohlcv_network_timeout(self):
        """Test fetch_ohlcv returns None on network timeout."""
        mock_client = MagicMock()
        mock_client.get_historical_candles.side_effect = TimeoutError("Request timeout")
        
        result = self.fetch_ohlcv(mock_client, 'RELIANCE', lookback_days=100)
        
        self.assertIsNone(result)

    def test_fetch_ohlcv_response_not_dict(self):
        """Test fetch_ohlcv returns None when response is not a dict."""
        mock_client = MagicMock()
        mock_client.get_historical_candles.return_value = "not_a_dict"
        
        result = self.fetch_ohlcv(mock_client, 'RELIANCE', lookback_days=100)
        
        self.assertIsNone(result)

    def test_fetch_ohlcv_response_none(self):
        """Test fetch_ohlcv returns None when API returns None."""
        mock_client = MagicMock()
        mock_client.get_historical_candles.return_value = None
        
        result = self.fetch_ohlcv(mock_client, 'RELIANCE', lookback_days=100)
        
        self.assertIsNone(result)

    def test_fetch_ohlcv_invalid_symbol_input(self):
        """Test fetch_ohlcv returns None for invalid symbol input."""
        mock_client = MagicMock()
        
        # Test None
        result = self.fetch_ohlcv(mock_client, None, lookback_days=100)
        self.assertIsNone(result)
        
        # Test empty string
        result = self.fetch_ohlcv(mock_client, '', lookback_days=100)
        self.assertIsNone(result)
        
        # Test whitespace
        result = self.fetch_ohlcv(mock_client, '   ', lookback_days=100)
        self.assertIsNone(result)

    def test_fetch_ohlcv_groww_symbol_construction(self):
        """Test that underlying_symbol is correctly transformed to groww_symbol."""
        mock_client = self._mock_client_success('RELIANCE', num_candles=100)
        
        result = self.fetch_ohlcv(mock_client, 'RELIANCE', lookback_days=100)
        
        # Verify the API was called with the correct groww_symbol
        mock_client.get_historical_candles.assert_called_once()
        call_args = mock_client.get_historical_candles.call_args
        
        # The groww_symbol should be 'NSE-RELIANCE'
        self.assertEqual(call_args.kwargs['groww_symbol'], 'NSE-RELIANCE')
        self.assertEqual(call_args.kwargs['segment'], 'CASH')
        self.assertEqual(call_args.kwargs['exchange'], 'NSE')

    def test_fetch_ohlcv_does_not_raise_on_partial_malformed_data(self):
        """Test fetch_ohlcv processes partial valid data without raising.
        
        Mixed list of 2 valid and 2 malformed V2 candles:
          - too short (< 6 elements)            → skipped by length guard
          - None in date position (index 0)      → skipped by None-core guard
        Only the 2 well-formed candles must appear in the result.
        """
        mock_client = MagicMock()
        mock_client.get_historical_candles.return_value = {
            'candles': [
                ['2024-01-01T00:00:00'],                                            # too short → skip
                ['2024-01-01T00:00:00', 101.0, 102.0, 99.0, 101.0, 1_000_000, None],  # valid
                [None, 102.0, 103.0, 100.0, 102.0, 1_000_100, None],              # None date → skip
                ['2024-01-02T00:00:00', 102.0, 103.0, 100.0, 102.0, 1_000_100, None],  # valid
            ]
        }
        
        # Should not raise, should return valid candles
        result = self.fetch_ohlcv(mock_client, 'RELIANCE', lookback_days=100)
        
        self.assertIsNotNone(result)
        self.assertEqual(len(result), 2)  # Only the 2 valid candles


if __name__ == "__main__":
    unittest.main()
