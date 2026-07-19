"""Production-module tests for the defined Phase 3 -> Phase 4 boundary."""

from datetime import datetime, timedelta
from unittest.mock import Mock

from option_confirmation import build_phase4_handoff, confirm_option_trade
from scanner import CONFIG


def _uptrend_handoff():
    closes = [2490 + index * 0.1 for index in range(50)]
    return build_phase4_handoff(
        "RELIANCE", "CALL", closes[-1], closes,
        [close + 1 for close in closes], [close - 1 for close in closes],
    )


def test_phase3_handoff_contract_carries_the_data_phase4_requires():
    handoff = _uptrend_handoff()
    assert handoff is not None
    assert handoff["symbol"] == "RELIANCE"
    assert handoff["trade_type"] == "CALL"
    assert len(handoff["closes_5min"]) == len(handoff["highs_5min"]) == len(handoff["lows_5min"])


def test_production_phase4_confirms_a_valid_handoff():
    handoff = _uptrend_handoff()
    assert handoff is not None
    client = Mock()
    client.get_expiries.return_value = {"expiries": [(datetime.now() + timedelta(days=14)).strftime("%Y-%m-%d")]}
    client.get_instrument_by_groww_symbol.return_value = {"lot_size": "500"}
    client.get_option_chain.return_value = {
        "underlying_ltp": 2500,
        "strikes": {
            "2450": {
                "CE": {
                    "bidPrice": 50, "askPrice": 50.5, "bidQuantity": 100,
                    "askQuantity": 100, "openInterest": 1000, "volume": 100,
                    "lastPrice": 50.25,
                }
            }
        },
    }
    confirmed, message, option = confirm_option_trade(client, config=CONFIG, **handoff)
    assert confirmed, message
    assert option is not None
    assert option["strike"] == 2450
    assert option["lot_size"] == 500


def test_production_phase4_rejects_handoff_with_invalid_candles():
    assert build_phase4_handoff("RELIANCE", "CALL", 2500, [2500], [2499], [2501]) is None
