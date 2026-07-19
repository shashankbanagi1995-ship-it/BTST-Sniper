"""Tests for execution.py: the Phase 7 dry-run-only Execution Engine.

DRY_RUN defaults to True everywhere in this codebase; the DRY_RUN=False
branch is exercised here only against a Mock client (never a real account)
to verify the code that will eventually be flipped on is itself correct --
this file never places, and cannot place, a real order.
"""

from datetime import datetime
from unittest.mock import Mock

import pytest

from growwapi import GrowwAPI
from trade_decision import TradeDecision
from execution import (
    PendingExitStore,
    build_entry_order,
    build_exit_order,
    execute_entry,
    execute_exit,
    run_pending_exits,
)


def _decision(eligible=True, broker_trading_symbol="RELIANCE26JUL1330CE", quantity=100):
    return TradeDecision(
        symbol="RELIANCE", trade_type="CALL", eligible=eligible,
        reason="APPROVED" if eligible else "Duplicate",
        trade_date="2026-07-15", decision_time="2026-07-15T15:20:00",
        allocated_capital=2000.0, quantity=quantity,
        option_symbol="RELIANCE-28JUL2026-1330CE", strike=1330.0, ask=20.0,
        expiry="28JUL2026", exit_rule="TIME_BASED_NEXT_DAY_OPEN",
        exit_window_start="2026-07-16T09:15:00", exit_window_end="2026-07-16T09:18:00",
        exit_deadline="2026-07-16T09:20:00",
        broker_trading_symbol=broker_trading_symbol,
    )


CONFIG = {"DRY_RUN": True}


class TestBuildEntryOrder:
    def test_uses_nrml_not_mis(self):
        order = build_entry_order(_decision(), CONFIG)
        assert order["product"] == GrowwAPI.PRODUCT_NRML
        assert order["product"] != GrowwAPI.PRODUCT_MIS

    def test_field_shape_matches_place_order_contract(self):
        order = build_entry_order(_decision(), CONFIG)
        assert order["exchange"] == GrowwAPI.EXCHANGE_NSE
        assert order["segment"] == GrowwAPI.SEGMENT_FNO
        assert order["trading_symbol"] == "RELIANCE26JUL1330CE"
        assert order["transaction_type"] == GrowwAPI.TRANSACTION_TYPE_BUY
        assert order["quantity"] == 100

    def test_uses_broker_trading_symbol_not_display_option_symbol(self):
        order = build_entry_order(_decision(), CONFIG)
        assert order["trading_symbol"] != "RELIANCE-28JUL2026-1330CE"

    def test_raises_for_ineligible_decision(self):
        with pytest.raises(ValueError, match="ineligible"):
            build_entry_order(_decision(eligible=False), CONFIG)

    def test_raises_when_no_broker_trading_symbol(self):
        with pytest.raises(ValueError, match="broker_trading_symbol"):
            build_entry_order(_decision(broker_trading_symbol=None), CONFIG)

    def test_config_overrides_order_type_and_product(self):
        order = build_entry_order(_decision(), {"ORDER_TYPE": GrowwAPI.ORDER_TYPE_LIMIT, "ORDER_PRODUCT": GrowwAPI.PRODUCT_NRML})
        assert order["order_type"] == GrowwAPI.ORDER_TYPE_LIMIT


class TestBuildExitOrder:
    def test_is_a_sell_otherwise_identical_to_entry(self):
        entry = build_entry_order(_decision(), CONFIG)
        exit_order = build_exit_order(_decision(), CONFIG)
        assert exit_order["transaction_type"] == GrowwAPI.TRANSACTION_TYPE_SELL
        assert {k: v for k, v in exit_order.items() if k != "transaction_type"} == \
               {k: v for k, v in entry.items() if k != "transaction_type"}


class TestExecuteEntryAndExit:
    def test_dry_run_never_calls_place_order(self):
        client = Mock()
        result = execute_entry(client, _decision(), {"DRY_RUN": True})
        client.place_order.assert_not_called()
        assert result["dry_run"] is True
        assert result["order"]["trading_symbol"] == "RELIANCE26JUL1330CE"

    def test_dry_run_exit_never_calls_place_order(self):
        client = Mock()
        result = execute_exit(client, _decision(), {"DRY_RUN": True})
        client.place_order.assert_not_called()
        assert result["dry_run"] is True
        assert result["order"]["transaction_type"] == GrowwAPI.TRANSACTION_TYPE_SELL

    def test_dry_run_is_the_default_when_config_is_silent_on_it(self):
        client = Mock()
        execute_entry(client, _decision(), {})
        client.place_order.assert_not_called()

    def test_live_branch_calls_place_order_with_built_order_on_a_mock_client(self):
        """Verifies the DRY_RUN=False code path is correct -- against a Mock,
        never a real account. Flipping this on for real is a separate,
        later decision (see ROADMAP.md); this test does not authorize it.
        """
        client = Mock()
        client.place_order = Mock(return_value={"order_id": "abc123"})
        result = execute_entry(client, _decision(), {"DRY_RUN": False})
        client.place_order.assert_called_once()
        assert result["dry_run"] is False
        assert result["response"] == {"order_id": "abc123"}


class TestPendingExitStore:
    def test_empty_store_returns_no_pending_entries(self, tmp_path):
        store = PendingExitStore(str(tmp_path / "pending.json"))
        assert store.pending() == []

    def test_add_then_pending_round_trip(self, tmp_path):
        store = PendingExitStore(str(tmp_path / "pending.json"))
        store.add(_decision(), entry_order_id="entry-1")
        pending = store.pending()
        assert len(pending) == 1
        assert pending[0]["symbol"] == "RELIANCE"
        assert pending[0]["broker_trading_symbol"] == "RELIANCE26JUL1330CE"
        assert pending[0]["entry_order_id"] == "entry-1"

    def test_remove_drops_only_the_matching_record(self, tmp_path):
        store = PendingExitStore(str(tmp_path / "pending.json"))
        store.add(_decision(broker_trading_symbol="RELIANCE26JUL1330CE"))
        store.add(_decision(broker_trading_symbol="INFY26JUL1800CE"))
        store.remove("RELIANCE26JUL1330CE")
        remaining = store.pending()
        assert len(remaining) == 1
        assert remaining[0]["broker_trading_symbol"] == "INFY26JUL1800CE"

    def test_corrupted_file_is_treated_as_empty(self, tmp_path):
        path = tmp_path / "pending.json"
        path.write_text("{not valid json", encoding="utf-8")
        store = PendingExitStore(str(path))
        assert store.pending() == []


class TestRunPendingExits:
    def test_entry_not_yet_due_is_left_pending(self, tmp_path):
        store = PendingExitStore(str(tmp_path / "pending.json"))
        store.add(_decision())  # window starts 2026-07-16T09:15:00
        client = Mock()

        results = run_pending_exits(
            client, {"DRY_RUN": True}, store=store,
            now=datetime(2026, 7, 16, 9, 0, 0),
        )

        assert results == []
        assert len(store.pending()) == 1

    def test_entry_inside_window_is_exited_and_removed(self, tmp_path):
        store = PendingExitStore(str(tmp_path / "pending.json"))
        store.add(_decision())
        client = Mock()

        results = run_pending_exits(
            client, {"DRY_RUN": True}, store=store,
            now=datetime(2026, 7, 16, 9, 16, 0),
        )

        assert len(results) == 1
        assert results[0]["dry_run"] is True
        assert results[0]["order"]["transaction_type"] == GrowwAPI.TRANSACTION_TYPE_SELL
        assert store.pending() == []

    def test_entry_past_deadline_is_still_exited_with_a_warning(self, tmp_path, capsys):
        store = PendingExitStore(str(tmp_path / "pending.json"))
        store.add(_decision())
        client = Mock()

        results = run_pending_exits(
            client, {"DRY_RUN": True}, store=store,
            now=datetime(2026, 7, 16, 9, 45, 0),
        )

        assert len(results) == 1
        captured = capsys.readouterr()
        assert "WARNING" in captured.out
        assert store.pending() == []

    def test_multiple_entries_handled_independently(self, tmp_path):
        store = PendingExitStore(str(tmp_path / "pending.json"))
        store.add(_decision(broker_trading_symbol="RELIANCE26JUL1330CE"))
        store.add(_decision(broker_trading_symbol="INFY26JUL1800CE"))
        client = Mock()

        results = run_pending_exits(
            client, {"DRY_RUN": True}, store=store,
            now=datetime(2026, 7, 16, 9, 16, 0),
        )

        assert len(results) == 2
        assert store.pending() == []


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
