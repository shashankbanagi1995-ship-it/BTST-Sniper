"""Tests for backtest_data.py: chunked historical fetch and historical
option-chain/exit-price reconstruction for the Phase 6 backtesting engine.
"""

from unittest.mock import Mock

import pytest

from growwapi import GrowwAPI
from backtest_data import (
    build_fno_contract_symbol,
    fetch_historical_candles_chunked,
    get_historical_exit_price,
    get_historical_option_snapshot,
)


class TestFetchHistoricalCandlesChunked:
    def test_single_chunk_when_within_cap(self):
        client = Mock()
        client.get_historical_candles = Mock(return_value={"candles": [["2026-07-01T09:15:00", 1, 2, 0.5, 1.5, 100, 10]]})

        result = fetch_historical_candles_chunked(
            client, "NSE", "FNO", "NSE-RELIANCE-28Jul26-1330-CE",
            "2026-07-01 09:15:00", "2026-07-10 15:30:00", GrowwAPI.CANDLE_INTERVAL_MIN_5,
        )

        assert client.get_historical_candles.call_count == 1
        assert len(result["candles"]) == 1

    def test_splits_into_multiple_chunks_when_exceeding_cap(self):
        # 65-day range at 5-min resolution (30-day cap) -> 3 chunks: 30+30+5
        calls = []

        def side_effect(**kwargs):
            calls.append((kwargs["start_time"], kwargs["end_time"]))
            return {"candles": [[f"{kwargs['start_time'][:10]}T09:15:00", 1, 2, 0.5, 1.5, 100, 10]]}

        client = Mock()
        client.get_historical_candles = Mock(side_effect=side_effect)

        result = fetch_historical_candles_chunked(
            client, "NSE", "FNO", "NSE-RELIANCE-28Jul26-1330-CE",
            "2026-01-01 09:15:00", "2026-03-07 15:30:00", GrowwAPI.CANDLE_INTERVAL_MIN_5,
        )

        assert len(calls) == 3
        assert len(result["candles"]) == 3  # one distinct candle per chunk

    def test_deduplicates_boundary_candles(self):
        # Two chunks both return a candle with the same timestamp.
        client = Mock()
        client.get_historical_candles = Mock(
            return_value={"candles": [["2026-01-31T09:15:00", 1, 2, 0.5, 1.5, 100, 10]]}
        )

        result = fetch_historical_candles_chunked(
            client, "NSE", "FNO", "NSE-RELIANCE-28Jul26-1330-CE",
            "2026-01-01 09:15:00", "2026-03-07 15:30:00", GrowwAPI.CANDLE_INTERVAL_MIN_5,
        )

        assert len(result["candles"]) == 1

    def test_skips_failed_chunk_and_continues(self):
        calls = {"n": 0}

        def side_effect(**kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("transient API error")
            return {"candles": [[f"{kwargs['start_time'][:10]}T09:15:00", 1, 2, 0.5, 1.5, 100, 10]]}

        client = Mock()
        client.get_historical_candles = Mock(side_effect=side_effect)

        result = fetch_historical_candles_chunked(
            client, "NSE", "FNO", "NSE-RELIANCE-28Jul26-1330-CE",
            "2026-01-01 09:15:00", "2026-03-07 15:30:00", GrowwAPI.CANDLE_INTERVAL_MIN_5,
        )

        assert calls["n"] == 3  # all 3 chunks attempted
        assert len(result["candles"]) == 2  # only the 2 successful chunks' candles


class TestBuildFnoContractSymbol:
    def test_integer_strike(self):
        assert build_fno_contract_symbol("RELIANCE", "2026-07-28", 1330.0, "CE") == "NSE-RELIANCE-28Jul26-1330-CE"

    def test_fractional_strike(self):
        assert build_fno_contract_symbol("RELIANCE", "2026-07-28", 1330.5, "PE") == "NSE-RELIANCE-28Jul26-1330.5-PE"


class TestGetHistoricalOptionSnapshot:
    CONFIG = {"NEAR_ITM_DISTANCE_PCT": 2.0}

    def _client_with_contracts(self, contracts, candles_by_symbol):
        client = Mock()
        client.get_contracts = Mock(return_value={"contracts": contracts})

        def historical_side_effect(**kwargs):
            symbol = kwargs["groww_symbol"]
            return {"candles": candles_by_symbol.get(symbol, [])}

        client.get_historical_candles = Mock(side_effect=historical_side_effect)
        return client

    def test_builds_chain_from_contracts_and_candles(self):
        contracts = [
            "NSE-RELIANCE-28Jul26-1330-CE",   # within distance
            "NSE-RELIANCE-28Jul26-1330-PE",   # within distance
            "NSE-RELIANCE-28Jul26-1800-CE",   # far outside distance, should be skipped
            "NSE-RELIANCE-28Jul26-FUT",       # not an option, should be skipped
        ]
        candles_by_symbol = {
            "NSE-RELIANCE-28Jul26-1330-CE": [["2026-07-15T15:15:00", 20, 21, 19, 20.5, 5000, 12000]],
            "NSE-RELIANCE-28Jul26-1330-PE": [["2026-07-15T15:15:00", 18, 19, 17, 18.5, 4000, 11000]],
        }
        client = self._client_with_contracts(contracts, candles_by_symbol)

        result = get_historical_option_snapshot(
            client, "RELIANCE", "2026-07-28", spot_price=1330.0, as_of_date="2026-07-15", config=self.CONFIG
        )

        assert result is not None
        assert result["underlying_ltp"] == 1330.0
        assert "1330" in result["strikes"]
        assert result["strikes"]["1330"]["CE"]["bidPrice"] == pytest.approx(20.5)
        assert result["strikes"]["1330"]["CE"]["askPrice"] == pytest.approx(20.5, rel=0.001)
        assert result["strikes"]["1330"]["CE"]["askPrice"] > result["strikes"]["1330"]["CE"]["bidPrice"]
        assert result["strikes"]["1330"]["CE"]["openInterest"] == pytest.approx(12000)
        assert result["strikes"]["1330"]["PE"]["lastPrice"] == pytest.approx(18.5)
        assert "1800" not in result["strikes"]

    def test_ask_is_strictly_greater_than_bid_so_validate_spread_never_rejects_it(self):
        """Regression test: a literal bid==ask pair fails
        option_confirmation.validate_spread's strict 'ask must be greater
        than bid' precondition before the spread percentage is even
        considered -- this silently zeroed every backtest trade regardless
        of real OI/volume until this negligible epsilon was added.
        """
        from option_confirmation import validate_spread

        contracts = ["NSE-RELIANCE-28Jul26-1330-CE"]
        candles_by_symbol = {
            "NSE-RELIANCE-28Jul26-1330-CE": [["2026-07-15T15:15:00", 20, 21, 19, 20.5, 5000, 12000]],
        }
        client = self._client_with_contracts(contracts, candles_by_symbol)
        result = get_historical_option_snapshot(
            client, "RELIANCE", "2026-07-28", spot_price=1330.0, as_of_date="2026-07-15", config=self.CONFIG
        )
        quote = result["strikes"]["1330"]["CE"]
        is_valid, _ = validate_spread(quote["bidPrice"], quote["askPrice"], max_spread_pct=2.0)
        assert is_valid

    def test_returns_none_when_no_contracts(self):
        client = Mock()
        client.get_contracts = Mock(return_value={"contracts": []})
        result = get_historical_option_snapshot(
            client, "RELIANCE", "2026-07-28", spot_price=1330.0, as_of_date="2026-07-15", config=self.CONFIG
        )
        assert result is None

    def test_returns_none_when_get_contracts_raises(self):
        client = Mock()
        client.get_contracts = Mock(side_effect=RuntimeError("boom"))
        result = get_historical_option_snapshot(
            client, "RELIANCE", "2026-07-28", spot_price=1330.0, as_of_date="2026-07-15", config=self.CONFIG
        )
        assert result is None

    def test_skips_contract_with_no_candle_data(self):
        contracts = ["NSE-RELIANCE-28Jul26-1330-CE"]
        client = self._client_with_contracts(contracts, candles_by_symbol={})
        result = get_historical_option_snapshot(
            client, "RELIANCE", "2026-07-28", spot_price=1330.0, as_of_date="2026-07-15", config=self.CONFIG
        )
        assert result is None  # the only candidate strike had no data -> nothing to return


class TestGetHistoricalExitPrice:
    def test_returns_close_within_strict_window_not_approximated(self):
        client = Mock()
        client.get_historical_candles = Mock(return_value={"candles": [
            ["2026-07-20T09:15:00", 10, 11, 9, 10.5, 100, 500],
            ["2026-07-20T09:17:00", 10.5, 11, 10, 10.8, 100, 500],
        ]})

        result = get_historical_exit_price(
            client, "NSE-RELIANCE-28Jul26-1330-CE",
            "2026-07-20T09:15:00", "2026-07-20T09:20:00",
        )

        assert result == (pytest.approx(10.8), False)

    def test_falls_back_to_nearest_before_deadline_when_no_candle_in_strict_window(self):
        client = Mock()
        # Only candle available is at 09:19, outside the strict 09:15-09:18 window
        # but inside the 09:20 deadline.
        client.get_historical_candles = Mock(return_value={"candles": [
            ["2026-07-20T09:19:00", 10, 11, 9, 11.2, 100, 500],
        ]})

        result = get_historical_exit_price(
            client, "NSE-RELIANCE-28Jul26-1330-CE",
            "2026-07-20T09:15:00", "2026-07-20T09:20:00",
        )

        assert result == (pytest.approx(11.2), True)

    def test_returns_none_when_no_candles_at_all(self):
        client = Mock()
        client.get_historical_candles = Mock(return_value={"candles": []})

        result = get_historical_exit_price(
            client, "NSE-RELIANCE-28Jul26-1330-CE",
            "2026-07-20T09:15:00", "2026-07-20T09:20:00",
        )

        assert result is None


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
