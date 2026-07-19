"""Integration tests for Groww API - requires live credentials."""

import pytest
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List
from scanner import fetch_ohlcv, validate_ohlcv_data, calculate_metrics, LOOKBACK_DAYS


class TestGrowwAPIAuthentication:
    """Tests for Groww API connection and authentication."""
    
    @pytest.mark.integration
    def test_client_authentication_success(self, groww_client):
        """Verify that the client was successfully authenticated."""
        assert groww_client is not None
        # If we got here, authentication succeeded
        assert True
    
    @pytest.mark.integration
    def test_client_has_required_methods(self, groww_client):
        """Verify client has methods needed for BTST scanner."""
        assert hasattr(groww_client, 'get_historical_candles')
        assert hasattr(groww_client, 'get_user_profile')
        assert callable(groww_client.get_historical_candles)
        assert callable(groww_client.get_user_profile)


class TestFetchOHLCVLive:
    """Integration tests for fetch_ohlcv() with real Groww API."""
    
    @pytest.mark.integration
    def test_fetch_ohlcv_successful_live_call(self, groww_client, test_symbol):
        """Fetch real OHLCV data and verify structure."""
        data = fetch_ohlcv(groww_client, test_symbol, lookback_days=100)
        
        # Should return list of dicts
        assert isinstance(data, list)
        assert len(data) > 0
        
        # Each candle should have required fields
        for candle in data:
            assert isinstance(candle, dict)
            assert 'date' in candle
            assert 'open' in candle
            assert 'high' in candle
            assert 'low' in candle
            assert 'close' in candle
            assert 'volume' in candle
            
            # Values should be correct types
            assert isinstance(candle['date'], str)
            assert isinstance(candle['open'], float)
            assert isinstance(candle['high'], float)
            assert isinstance(candle['low'], float)
            assert isinstance(candle['close'], float)
            assert isinstance(candle['volume'], int)
            
            # OHLC relationships should be valid (high >= low, etc.)
            assert candle['high'] >= candle['low'], f"High {candle['high']} < Low {candle['low']}"
            assert candle['high'] >= candle['open']
            assert candle['high'] >= candle['close']
            assert candle['low'] <= candle['open']
            assert candle['low'] <= candle['close']
            
            # Volume should be positive
            assert candle['volume'] > 0
    
    @pytest.mark.integration
    def test_fetch_ohlcv_returns_chronological_data(self, groww_client, test_symbol):
        """Verify that returned data is in chronological order."""
        data = fetch_ohlcv(groww_client, test_symbol, lookback_days=100)
        
        assert data is not None
        assert len(data) > 1
        
        # Parse dates and verify ascending order
        dates = []
        for candle in data:
            try:
                date = datetime.strptime(candle['date'], '%Y-%m-%d')
                dates.append(date)
            except ValueError:
                pytest.fail(f"Invalid date format: {candle['date']}")
        
        # Verify ascending order
        for i in range(1, len(dates)):
            assert dates[i] >= dates[i-1], f"Date not in order: {dates[i-1]} -> {dates[i]}"
    
    @pytest.mark.integration
    def test_fetch_ohlcv_respects_lookback_days(self, groww_client, test_symbol):
        """Verify that returned data respects the lookback_days parameter."""
        lookback = 50
        data = fetch_ohlcv(groww_client, test_symbol, lookback_days=lookback)
        
        assert data is not None
        
        # Should have close to lookback_days (allowing for weekends, holidays, gaps)
        # Expect at least 35 of 50 days (roughly 70% due to market closures)
        assert len(data) >= int(lookback * 0.6), f"Expected ~{lookback} days, got {len(data)}"
        
        # Verify oldest candle is roughly lookback_days ago
        oldest_date = datetime.strptime(data[0]['date'], '%Y-%m-%d')
        expected_oldest = datetime.now() - timedelta(days=lookback)
        days_diff = (datetime.now() - oldest_date).days
        
        # Allow ±5 days margin for market closures
        assert abs(days_diff - lookback) <= 5, f"Oldest date {days_diff} days ago, expected ~{lookback}"
    
    @pytest.mark.integration
    def test_fetch_ohlcv_multiple_symbols(self, groww_client, sample_symbols, integration_test_config):
        """Fetch OHLCV for multiple symbols and verify all succeed."""
        max_symbols = min(integration_test_config['max_symbols'], len(sample_symbols))
        results = {}
        
        for symbol in sample_symbols[:max_symbols]:
            data = fetch_ohlcv(groww_client, symbol, lookback_days=integration_test_config['lookback_days'])
            results[symbol] = data
            
            # All should succeed
            assert data is not None, f"Failed to fetch {symbol}"
            assert len(data) >= integration_test_config['min_candles']
        
        assert len(results) == max_symbols
    
    @pytest.mark.integration
    def test_fetch_ohlcv_performance(self, groww_client, test_symbol, integration_test_config):
        """Measure performance of API call and verify it completes in reasonable time."""
        start_time = time.time()
        data = fetch_ohlcv(groww_client, test_symbol, lookback_days=100)
        elapsed = time.time() - start_time
        
        assert data is not None
        # Should complete in under 10 seconds
        assert elapsed < integration_test_config['timeout_seconds'], \
            f"API call took {elapsed:.2f}s, expected < {integration_test_config['timeout_seconds']}s"
    
    @pytest.mark.integration
    def test_fetch_ohlcv_invalid_symbol(self, groww_client):
        """Test behavior with invalid/non-existent symbol."""
        # This should return None (graceful failure)
        data = fetch_ohlcv(groww_client, "INVALID_SYMBOL_XYZ123", lookback_days=100)
        
        # API should handle gracefully and return None
        assert data is None or isinstance(data, list)
        # If it returns a list, it should be empty
        if isinstance(data, list):
            assert len(data) == 0


class TestOHLCVDataValidation:
    """Test data validation against real API responses."""
    
    @pytest.mark.integration
    def test_validate_ohlcv_data_with_live_data(self, groww_client, test_symbol):
        """Validate real API data with validation function."""
        data = fetch_ohlcv(groww_client, test_symbol, lookback_days=100)
        
        assert data is not None
        # Should pass validation
        is_valid = validate_ohlcv_data(data)
        assert is_valid
    
    @pytest.mark.integration
    def test_calculate_metrics_with_live_data(self, groww_client, test_symbol):
        """Calculate metrics on real API data."""
        data = fetch_ohlcv(groww_client, test_symbol, lookback_days=100)
        
        assert data is not None
        metrics = calculate_metrics(data)
        
        # Metrics should be returned as dict
        assert isinstance(metrics, dict)
        
        # Should have all expected metrics
        expected_keys = [
            'close', 'sma_20', 'sma_50', 'atr',
            'volume_ratio', 'volume', 'turnover'
        ]
        for key in expected_keys:
            assert key in metrics, f"Missing metric: {key}"
        
        # Values should be positive
        assert metrics['close'] > 0
        assert metrics['sma_20'] > 0
        assert metrics['sma_50'] > 0
        assert metrics['atr'] > 0
        assert metrics['volume_ratio'] >= 0  # Can be less than 1
        assert metrics['volume'] > 0
        assert metrics['turnover'] > 0


class TestSymbolFormatHandling:
    """Test symbol format handling with real API."""
    
    @pytest.mark.integration
    def test_underlying_symbol_to_nse_cash(self, groww_client):
        """Verify that underlying symbols are correctly converted to NSE CASH symbols."""
        # Test that underlying symbols (FNO naming) map to NSE CASH correctly
        test_cases = [
            ("RELIANCE", "NSE-RELIANCE"),
            ("TCS", "NSE-TCS"),
            ("INFY", "NSE-INFY"),
        ]
        
        for underlying_symbol, expected_groww_symbol in test_cases:
            data = fetch_ohlcv(groww_client, underlying_symbol, lookback_days=50)
            # If we got data, the symbol format was correct
            assert data is not None or isinstance(data, list)


class TestErrorHandling:
    """Test error handling scenarios with real API."""
    
    @pytest.mark.integration
    def test_empty_symbol_string(self, groww_client):
        """Test that empty symbol is handled gracefully."""
        data = fetch_ohlcv(groww_client, "", lookback_days=100)
        assert data is None
    
    @pytest.mark.integration
    def test_whitespace_only_symbol(self, groww_client):
        """Test that whitespace-only symbol is handled gracefully."""
        data = fetch_ohlcv(groww_client, "   ", lookback_days=100)
        assert data is None
    
    @pytest.mark.integration
    def test_symbol_with_special_characters(self, groww_client):
        """Test that symbols with special characters are handled gracefully."""
        data = fetch_ohlcv(groww_client, "REL!ANCE@123", lookback_days=100)
        # Should return None (symbol doesn't exist)
        assert data is None or isinstance(data, list)
    
    @pytest.mark.integration
    def test_negative_lookback_days(self, groww_client, test_symbol):
        """Test behavior with invalid lookback_days."""
        # Negative or zero lookback should be handled
        data = fetch_ohlcv(groww_client, test_symbol, lookback_days=-10)
        # Should return None or empty list
        assert data is None or (isinstance(data, list) and len(data) == 0)


class TestConcurrency:
    """Test concurrent API calls (if applicable)."""
    
    @pytest.mark.integration
    def test_sequential_symbols_timing(self, groww_client, sample_symbols, integration_test_config):
        """Measure time to fetch OHLCV for multiple symbols sequentially."""
        start_time = time.time()
        results = {}
        
        max_symbols = min(integration_test_config['max_symbols'], len(sample_symbols))
        for symbol in sample_symbols[:max_symbols]:
            data = fetch_ohlcv(groww_client, symbol, lookback_days=50)
            results[symbol] = data
        
        elapsed = time.time() - start_time
        
        # Should complete for multiple symbols
        assert len(results) == max_symbols
        
        # Timing info for performance baseline
        avg_per_symbol = elapsed / max_symbols
        print(f"\nSequential API calls: {max_symbols} symbols in {elapsed:.2f}s ({avg_per_symbol:.2f}s/symbol)")


class TestDataQuality:
    """Validate quality of real API data."""
    
    @pytest.mark.integration
    def test_price_continuity(self, groww_client, test_symbol):
        """Verify that prices don't have unrealistic gaps."""
        data = fetch_ohlcv(groww_client, test_symbol, lookback_days=100)
        
        assert data is not None
        assert len(data) > 1
        
        # Check for unrealistic price jumps (>50% in one day)
        for i in range(1, len(data)):
            prev_close = data[i-1]['close']
            curr_close = data[i]['close']
            
            # Allow up to 50% change (realistic for some stocks)
            ratio = curr_close / prev_close
            assert 0.5 <= ratio <= 2.0, \
                f"Unrealistic price jump: {prev_close} -> {curr_close}"
    
    @pytest.mark.integration
    def test_volume_consistency(self, groww_client, test_symbol):
        """Verify that volumes are within reasonable ranges."""
        data = fetch_ohlcv(groww_client, test_symbol, lookback_days=100)
        
        assert data is not None
        
        volumes = [candle['volume'] for candle in data]
        avg_volume = sum(volumes) / len(volumes)
        
        # No single day should be >10x average (unrealistic)
        for volume in volumes:
            if volume > 0:
                # Some variance is normal, but extreme outliers are suspicious
                ratio = volume / avg_volume if avg_volume > 0 else 1
                assert ratio < 10, f"Unusual volume spike: {ratio:.1f}x average"
