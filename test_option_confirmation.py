"""
Phase 4 Option Confirmation Tests.

Comprehensive unit and integration tests for Hull Suite, SuperTrend,
strike selection, spread validation, and option confirmation.

Test coverage: 25+ tests
"""

from datetime import datetime, timedelta

import pytest
from typing import List
from unittest.mock import Mock, patch

from hull_suite import calculate_hull_suite, calculate_wma, HullSuiteCalculator
from supertrend import calculate_supertrend, calculate_atr, SuperTrendCalculator
from option_confirmation import (
    build_fno_contract_symbol,
    build_phase4_handoff,
    format_confirmed_option,
    get_lot_size,
    get_next_expiry,
    select_near_itm_strikes,
    validate_option_chain,
    validate_spread,
    validate_option_with_indicators,
    confirm_option_trade,
)
from scanner import CONFIG


# ==============================================================================
# TEST SUITE 1: HULL SUITE TESTS (6 tests)
# ==============================================================================

class TestHullSuite:
    """Test Hull Suite moving average calculations."""
    
    def test_hull_suite_insufficient_data(self):
        """Test that insufficient data returns None."""
        closes = [100, 101, 102]  # Only 3 values, need 38
        hull = calculate_hull_suite(closes, length=32)
        assert hull is None, "Should return None with insufficient data"
    
    def test_hull_suite_uptrend(self):
        """Test Hull Suite in uptrend scenario."""
        # Generate uptrend: prices rising
        closes = [100 + i * 0.5 for i in range(50)]
        hull = calculate_hull_suite(closes, length=32)
        assert hull is not None, "Hull Suite should calculate with 50 candles"
        # Hull Suite is smoothed MA, should be reasonable value in price range
        assert 100 < hull < 130, f"Hull Suite {hull} should be in price range"
    
    def test_hull_suite_downtrend(self):
        """Test Hull Suite in downtrend scenario."""
        # Generate downtrend: prices falling
        closes = [100 - i * 0.5 for i in range(50)]
        hull = calculate_hull_suite(closes, length=32)
        assert hull is not None
        # Hull Suite is smoothed MA, should be in price range
        assert 70 < hull < 100, f"Hull Suite {hull} should be in price range"
    
    def test_hull_suite_sideways(self):
        """Test Hull Suite in sideways/ranging market."""
        # Generate ranging: oscillating prices
        closes = [100 + (10 * (i % 3 - 1)) for i in range(50)]
        hull = calculate_hull_suite(closes, length=32)
        assert hull is not None
        # In ranging, Hull Suite should be near average
        assert 95 < hull < 105, "Hull Suite should stay near average in ranging"
    
    def test_wma_calculation(self):
        """Test weighted moving average calculation."""
        values = [100, 101, 102, 103, 104]
        wma = calculate_wma(values, period=3)
        # WMA of last 3 values [102, 103, 104] with weights [1, 2, 3]
        # WMA = (102*1 + 103*2 + 104*3) / (1+2+3) = 620/6 = 103.33
        assert wma is not None
        assert abs(wma - 103.33) < 0.1, f"WMA calculation incorrect: {wma}"

    def test_hull_suite_reference_value(self):
        """Canonical HMA(4) reference: WMA(raw=[4.333..., 5.333..., 6.333...], 2) = 6."""
        assert calculate_hull_suite([1, 2, 3, 4, 5, 6], length=4) == pytest.approx(6.0)
    
    def test_hull_suite_streaming(self):
        """Test streaming Hull Suite calculator."""
        calculator = HullSuiteCalculator(length=32)
        closes = [100 + i * 0.5 for i in range(50)]
        
        hull_values = []
        for close in closes:
            hull = calculator.update(close)
            if hull is not None:
                hull_values.append(hull)
        
        assert len(hull_values) > 0, "Streaming calculator should produce values"
        # Should have fewer hull values than candles (waiting for data)
        assert len(hull_values) < len(closes), "Need time to accumulate history"
        assert hull_values[-1] == pytest.approx(calculate_hull_suite(closes, length=32))


# ==============================================================================
# TEST SUITE 2: SUPERTREND TESTS (6 tests)
# ==============================================================================

class TestSuperTrend:
    """Test SuperTrend indicator calculations."""
    
    def test_supertrend_insufficient_data(self):
        """Test that insufficient data returns None."""
        highs = [100]
        lows = [99]
        closes = [99.5]
        st, level = calculate_supertrend(highs, lows, closes, period=10)
        assert st is None and level is None
    
    def test_supertrend_uptrend(self):
        """Test SuperTrend in uptrend."""
        # Uptrend: highs and lows rising. 20 candles (not 15) so the trend has
        # enough bars to break the initial band regardless of the recursion's
        # arbitrary seed state at the first ATR-valid candle -- with only 15
        # candles this assertion was seed-dependent, not a real trend check.
        highs = [100 + i * 0.5 for i in range(20)]
        lows = [99 + i * 0.5 for i in range(20)]
        closes = [99.5 + i * 0.5 for i in range(20)]

        st, level = calculate_supertrend(highs, lows, closes, period=10, multiplier=3.0)
        assert st is not None and level is not None
        # In uptrend, price should be above support level
        assert closes[-1] > level
    
    def test_supertrend_downtrend(self):
        """Test SuperTrend in downtrend."""
        # Downtrend: highs and lows falling
        highs = [100 - i * 0.5 for i in range(15)]
        lows = [99 - i * 0.5 for i in range(15)]
        closes = [99.5 - i * 0.5 for i in range(15)]
        
        st, level = calculate_supertrend(highs, lows, closes, period=10, multiplier=3.0)
        assert st is not None and level is not None
        # In downtrend, price should be below resistance level
        assert closes[-1] < level
    
    def test_supertrend_high_volatility(self):
        """Test SuperTrend with high volatility."""
        # High volatility: large wicks
        highs = [100 + (i % 5) * 2 for i in range(15)]
        lows = [95 + (i % 5) * 2 for i in range(15)]
        closes = [97.5 + (i % 5) * 2 for i in range(15)]
        
        st, level = calculate_supertrend(highs, lows, closes, period=10, multiplier=3.0)
        assert st is not None and level is not None
        # High volatility should produce wider bands (larger level difference from price)
    
    def test_supertrend_low_volatility(self):
        """Test SuperTrend with low volatility (flat market)."""
        # Low volatility: prices stable
        highs = [100.1 for _ in range(15)]
        lows = [99.9 for _ in range(15)]
        closes = [100.0 for _ in range(15)]
        
        st, level = calculate_supertrend(highs, lows, closes, period=10, multiplier=3.0)
        assert st is not None and level is not None
        # Low volatility should produce narrow bands
    
    def test_supertrend_streaming(self):
        """Test streaming SuperTrend calculator."""
        calculator = SuperTrendCalculator(period=10, multiplier=3.0)
        
        highs = [100 + i * 0.5 for i in range(20)]
        lows = [99 + i * 0.5 for i in range(20)]
        closes = [99.5 + i * 0.5 for i in range(20)]
        
        st_values = []
        for h, l, c in zip(highs, lows, closes):
            st, level = calculator.update(h, l, c)
            if st is not None:
                st_values.append((st, level))
        
        assert len(st_values) > 0
        assert calculator.get_trend() in ["UP", "DOWN"]
        assert st_values[-1] == calculate_supertrend(highs, lows, closes, period=10, multiplier=3.0)

    def test_supertrend_reference_value(self):
        """Reference series with period=3 and multiplier=2 has final ST upper band of 13."""
        highs = [10, 11, 12, 13, 14, 13, 12, 11, 10]
        lows = [8, 9, 10, 11, 12, 11, 10, 9, 8]
        closes = [9, 10, 11, 12, 13, 12, 11, 10, 9]
        st, level = calculate_supertrend(highs, lows, closes, period=3, multiplier=2.0)
        assert st == pytest.approx(13.0)
        assert level == pytest.approx(13.0)


# ==============================================================================
# TEST SUITE 3: STRIKE SELECTION TESTS (4 tests)
# ==============================================================================

class TestStrikeSelection:
    """Test near-ITM strike selection logic."""
    
    def test_select_call_near_itm(self):
        """Test CALL near-ITM strike selection."""
        option_chain = {
            "underlying_ltp": 2500.00,
            "strikes": {
                "2400": {
                    "CE": {"bidPrice": 100, "askPrice": 101, "bidQuantity": 100,
                           "askQuantity": 100, "openInterest": 10000, "volume": 100}
                },
                "2450": {
                    "CE": {"bidPrice": 50, "askPrice": 51, "bidQuantity": 1000,
                           "askQuantity": 1000, "openInterest": 50000, "volume": 1000}
                },
                "2500": {
                    "CE": {"bidPrice": 25, "askPrice": 26, "bidQuantity": 2000,
                           "askQuantity": 2000, "openInterest": 100000, "volume": 5000}
                },
                "2550": {
                    "CE": {"bidPrice": 10, "askPrice": 11, "bidQuantity": 500,
                           "askQuantity": 500, "openInterest": 5000, "volume": 500}
                },
            }
        }
        
        strikes = select_near_itm_strikes(option_chain, 2500.00, "CALL", max_distance_pct=2.0)
        
        assert len(strikes) > 0
        # CALL near-ITM: strike < spot, within 2%
        # At spot=2500, 2% = 50, so 2450 <= 2500 is near-ITM
        assert all(s["strike"] < 2500 for s in strikes)
        # 2400 is 4% away, shouldn't be included
        assert not any(s["strike"] == 2400 for s in strikes)
    
    def test_select_put_near_itm(self):
        """Test PUT near-ITM strike selection."""
        option_chain = {
            "underlying_ltp": 2500.00,
            "strikes": {
                "2450": {
                    "PE": {"bidPrice": 50, "askPrice": 51, "bidQuantity": 1000,
                           "askQuantity": 1000, "openInterest": 50000, "volume": 1000}
                },
                "2500": {
                    "PE": {"bidPrice": 100, "askPrice": 101, "bidQuantity": 2000,
                           "askQuantity": 2000, "openInterest": 100000, "volume": 5000}
                },
                "2550": {
                    "PE": {"bidPrice": 150, "askPrice": 151, "bidQuantity": 500,
                           "askQuantity": 500, "openInterest": 50000, "volume": 500}
                },
                "2600": {
                    "PE": {"bidPrice": 200, "askPrice": 201, "bidQuantity": 100,
                           "askQuantity": 100, "openInterest": 10000, "volume": 100}
                },
            }
        }
        
        strikes = select_near_itm_strikes(option_chain, 2500.00, "PUT", max_distance_pct=2.0)
        
        assert len(strikes) > 0
        # PUT near-ITM: strike > spot, within 2%
        assert all(s["strike"] > 2500 for s in strikes)
        # 2550 is within 2%, 2600 is 4% away and shouldn't be included
        assert not any(s["strike"] == 2600 for s in strikes)
    
    def test_select_no_valid_strikes(self):
        """Test when no valid near-ITM strikes exist."""
        option_chain = {
            "underlying_ltp": 2500.00,
            "strikes": {
                "2000": {"CE": {"bidPrice": 500, "askPrice": 501}},
                "2100": {"CE": {"bidPrice": 400, "askPrice": 401}},
                "3000": {"CE": {"bidPrice": 10, "askPrice": 11}},
                "3100": {"CE": {"bidPrice": 5, "askPrice": 6}},
            }
        }
        
        strikes = select_near_itm_strikes(option_chain, 2500.00, "CALL", max_distance_pct=2.0)
        assert len(strikes) == 0, "No strikes within 2% of spot"
    
    def test_strikes_sorted_by_spread(self):
        """Test that strikes are sorted by spread."""
        option_chain = {
            "underlying_ltp": 2500.00,
            "strikes": {
                "2450": {
                    "CE": {"bidPrice": 50, "askPrice": 53, "bidQuantity": 1000,
                           "askQuantity": 1000, "openInterest": 50000}  # 6% spread
                },
                "2475": {
                    "CE": {"bidPrice": 35, "askPrice": 35.7, "bidQuantity": 1000,
                           "askQuantity": 1000, "openInterest": 50000}  # 2% spread
                },
            }
        }
        
        strikes = select_near_itm_strikes(option_chain, 2500.00, "CALL", max_distance_pct=2.5)
        # Should be sorted by spread (tightest first)
        assert strikes[0]["spread_pct"] < strikes[1]["spread_pct"]


# ==============================================================================
# TEST SUITE 4: SPREAD VALIDATION TESTS (2 tests)
# ==============================================================================

class TestSpreadValidation:
    """Test bid-ask spread validation."""
    
    def test_valid_spread(self):
        """Test that tight spread is accepted."""
        is_valid, msg = validate_spread(50.00, 50.99, max_spread_pct=2.0)
        # Spread is strictly below 2%.
        assert is_valid
        assert "OK" in msg
    
    def test_invalid_spread_too_wide(self):
        """Test that wide spread is rejected."""
        is_valid, msg = validate_spread(50.00, 52.00, max_spread_pct=2.0)
        # Spread = (52-50)/50 * 100 = 4% > 2%
        assert not is_valid
        assert "exceeds" in msg

    @pytest.mark.parametrize("bid,ask", [(50, 51), (0, 1), (-1, 1), (50, 50), (50, 49), (None, 51)])
    def test_invalid_or_boundary_spread_rejected(self, bid, ask):
        is_valid, _ = validate_spread(bid, ask, max_spread_pct=2.0)
        assert not is_valid


# ==============================================================================
# TEST SUITE 5: INDICATOR CONFIRMATION TESTS (4 tests)
# ==============================================================================

class TestIndicatorConfirmation:
    """Test option confirmation with indicators."""
    
    def test_call_confirmation_bullish(self):
        """Test CALL confirmation in bullish setup."""
        # Spot > Hull > SuperTrend: BULLISH
        is_valid, msg = validate_option_with_indicators(
            spot_price=2500,
            hull_suite=2490,
            supertrend_level=2480,
            trade_type="CALL"
        )
        assert is_valid, f"Should confirm CALL in bullish: {msg}"
        assert "CALL alignment confirmed" == msg
    
    def test_call_confirmation_invalid(self):
        """Test CALL rejection in bearish setup."""
        # Spot < Hull: Not bullish enough
        is_valid, msg = validate_option_with_indicators(
            spot_price=2480,
            hull_suite=2490,
            supertrend_level=2470,
            trade_type="CALL"
        )
        assert not is_valid
    
    def test_put_confirmation_bearish(self):
        """Test PUT confirmation in bearish setup."""
        # Spot < Hull < SuperTrend: BEARISH
        is_valid, msg = validate_option_with_indicators(
            spot_price=2480,
            hull_suite=2490,
            supertrend_level=2500,
            trade_type="PUT"
        )
        assert is_valid, f"Should confirm PUT in bearish: {msg}"
        assert "PUT alignment confirmed" == msg
    
    def test_put_confirmation_invalid(self):
        """Test PUT rejection in bullish setup."""
        is_valid, msg = validate_option_with_indicators(
            spot_price=2510,
            hull_suite=2490,
            supertrend_level=2480,
            trade_type="PUT"
        )
        assert not is_valid


# ==============================================================================
# TEST SUITE 6: INTEGRATION TESTS (3+ tests)
# ==============================================================================

class TestOptionConfirmationIntegration:
    """Integration tests for complete Phase 4 workflow."""
    
    @pytest.fixture
    def mock_client(self):
        """Create mock Groww API client."""
        client = Mock()
        future_expiry = (datetime.now() + timedelta(days=14)).strftime("%Y-%m-%d")
        client.get_expiries = Mock(return_value={"expiries": [future_expiry]})
        client.get_instrument_by_groww_symbol = Mock(return_value={"lot_size": "500"})
        client.get_option_chain = Mock(return_value={
            "underlying_ltp": 2500.00,
            "strikes": {
                "2450": {
                    "CE": {"bidPrice": 50, "askPrice": 50.5, "bidQuantity": 1000,
                           "askQuantity": 800, "openInterest": 50000, "volume": 500,
                           "lastPrice": 50.5}
                },
                "2500": {
                    "CE": {"bidPrice": 25, "askPrice": 25.4, "bidQuantity": 2000,
                           "askQuantity": 2000, "openInterest": 100000, "volume": 5000,
                           "lastPrice": 25.5}
                },
            }
        })
        return client
    
    def test_confirm_call_integration(self, mock_client):
        """Test complete CALL confirmation flow."""
        closes = [2490 + i * 0.1 for i in range(50)]
        highs = [2491 + i * 0.1 for i in range(50)]
        lows = [2489 + i * 0.1 for i in range(50)]
        
        is_confirmed, msg, option = confirm_option_trade(
            mock_client,
            "RELIANCE",
            "CALL",
            2500.00,
            closes,
            highs,
            lows,
            CONFIG
        )
        
        assert is_confirmed
        assert option is not None
        assert option["symbol"] == "RELIANCE"
        assert option["trade_type"] == "CALL"
        assert option["strike"] in [2450, 2500]
        assert option["lot_size"] == 500
    
    def test_confirm_put_integration(self, mock_client):
        """Test complete PUT confirmation flow."""
        closes = [2510 - i * 0.1 for i in range(50)]
        highs = [2511 - i * 0.1 for i in range(50)]
        lows = [2509 - i * 0.1 for i in range(50)]
        
        # Mock PUT strikes
        mock_client.get_option_chain = Mock(return_value={
            "underlying_ltp": 2500.00,
            "strikes": {
                "2550": {
                    "PE": {"bidPrice": 50, "askPrice": 50.5, "bidQuantity": 1000,
                           "askQuantity": 800, "openInterest": 50000, "volume": 500}
                },
            }
        })
        
        is_confirmed, msg, option = confirm_option_trade(
            mock_client,
            "INFY",
            "PUT",
            2500.00,
            closes,
            highs,
            lows,
            CONFIG
        )
        
        # May or may not confirm depending on indicator alignment
        # Just verify it returns proper format
        assert isinstance(is_confirmed, bool)
        if is_confirmed:
            assert option["trade_type"] == "PUT"
    
    def test_insufficient_data_error_handling(self, mock_client):
        """Test error handling with insufficient data."""
        closes = [2500]  # Only 1 candle
        highs = [2501]
        lows = [2499]
        
        is_confirmed, msg, option = confirm_option_trade(
            mock_client,
            "TCS",
            "CALL",
            2500.00,
            closes,
            highs,
            lows,
            CONFIG
        )
        
        assert not is_confirmed
        assert "Insufficient data" in msg
        assert option is None


class TestGetNextExpiry:
    """Regression coverage for the fixed expiry-lookup bug: NSE equity F&O
    expiries are NOT a fixed weekly Thursday cycle (verified live,
    2026-07-19 -- RELIANCE's real expiries fall monthly, on the last
    Tuesday). get_next_expiry must look this up live via get_expiries and
    never guess a date from weekday arithmetic.
    """

    def test_picks_earliest_expiry_on_or_after_as_of(self):
        client = Mock()
        client.get_expiries = Mock(return_value={"expiries": ["2026-06-30", "2026-07-28", "2026-08-25"]})
        result = get_next_expiry(client, "NSE", "RELIANCE", as_of=datetime(2026, 7, 6))
        assert result == "2026-07-28"

    def test_discards_expiries_already_in_the_past(self):
        """The core regression: a list mixing past and future dates must
        never return one before as_of, even if it sorts first in the raw list.
        """
        client = Mock()
        client.get_expiries = Mock(return_value={"expiries": ["2026-08-25", "2026-01-27", "2026-07-28"]})
        result = get_next_expiry(client, "NSE", "RELIANCE", as_of=datetime(2026, 7, 15))
        assert result == "2026-07-28"

    def test_returns_none_when_nothing_matches(self):
        client = Mock()
        client.get_expiries = Mock(return_value={"expiries": ["2026-01-27"]})
        result = get_next_expiry(client, "NSE", "RELIANCE", as_of=datetime(2026, 7, 15))
        assert result is None

    def test_returns_none_when_get_expiries_raises(self):
        client = Mock()
        client.get_expiries = Mock(side_effect=RuntimeError("boom"))
        assert get_next_expiry(client, "NSE", "RELIANCE", as_of=datetime(2026, 7, 15)) is None

    def test_rolls_over_into_next_year_when_needed(self):
        client = Mock()

        def side_effect(exchange, underlying_symbol, year):
            if year == 2026:
                return {"expiries": ["2026-11-24", "2026-12-29"]}
            if year == 2027:
                return {"expiries": ["2027-01-26"]}
            return {"expiries": []}

        client.get_expiries = Mock(side_effect=side_effect)
        result = get_next_expiry(client, "NSE", "RELIANCE", as_of=datetime(2026, 12, 30))
        assert result == "2027-01-26"


class TestBuildFnoContractSymbol:
    def test_integer_strike(self):
        assert build_fno_contract_symbol("RELIANCE", "2026-07-28", 1330.0, "CE") == "NSE-RELIANCE-28Jul26-1330-CE"

    def test_fractional_strike(self):
        assert build_fno_contract_symbol("RELIANCE", "2026-07-28", 1330.5, "PE") == "NSE-RELIANCE-28Jul26-1330.5-PE"


class TestGetLotSize:
    """Regression coverage for the lot-size sizing bug: quantity was being
    computed as floor(capital / premium) with no concept of an exchange lot
    at all, producing quantities like 609 for RELIANCE (real lot size 500,
    verified live 2026-07-19 via get_instrument_by_groww_symbol).
    """

    def test_returns_int_lot_size_from_string_field(self):
        client = Mock()
        client.get_instrument_by_groww_symbol = Mock(return_value={"lot_size": "500"})
        assert get_lot_size(client, "NSE-RELIANCE-28Jul26-1330-CE") == 500

    def test_returns_none_when_field_missing(self):
        client = Mock()
        client.get_instrument_by_groww_symbol = Mock(return_value={"tick_size": "0.05"})
        assert get_lot_size(client, "NSE-RELIANCE-28Jul26-1330-CE") is None

    def test_returns_none_when_lot_size_non_positive(self):
        client = Mock()
        client.get_instrument_by_groww_symbol = Mock(return_value={"lot_size": "0"})
        assert get_lot_size(client, "NSE-RELIANCE-28Jul26-1330-CE") is None

    def test_returns_none_when_response_not_a_dict(self):
        client = Mock()
        client.get_instrument_by_groww_symbol = Mock(return_value=None)
        assert get_lot_size(client, "NSE-RELIANCE-28Jul26-1330-CE") is None

    def test_returns_none_when_lookup_raises(self):
        client = Mock()
        client.get_instrument_by_groww_symbol = Mock(side_effect=RuntimeError("boom"))
        assert get_lot_size(client, "NSE-RELIANCE-28Jul26-1330-CE") is None


class TestPhase4ProductionBoundaries:
    def test_handoff_payload_requires_real_ohlc_data(self):
        payload = build_phase4_handoff("RELIANCE", "CALL", 2500, [2499, 2500], [2501, 2501], [2498, 2499])
        assert payload is not None
        assert payload["spot_price"] == 2500.0
        assert build_phase4_handoff("RELIANCE", "CALL", 2500, [1], [0], [1]) is None

    def test_option_chain_contract_rejects_malformed_data(self):
        assert not validate_option_chain(None)[0]
        assert not validate_option_chain({"underlying_ltp": 2500, "strikes": {}})[0]
        assert validate_option_chain({"underlying_ltp": "2500", "strikes": {"2450": {}}})[0]

    def test_put_formatting_uses_full_report(self):
        report = format_confirmed_option({
            "symbol": "INFY", "trade_type": "PUT", "option_symbol": "INFY-EXP-2500PE",
            "strike": 2500, "spot_price": 2490, "bid": 50, "ask": 50.5, "spread_pct": 1,
            "oi": 1000, "volume": 100, "hull_suite": 2500, "supertrend_level": 2510,
            "expiry": "EXP", "timestamp": "now",
        })
        assert "CONFIRMED OPTION TRADE" in report
        assert "BEARISH (Price < Both)" in report


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
