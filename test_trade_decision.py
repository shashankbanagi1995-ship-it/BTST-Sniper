"""Unit tests for trade_decision module (Trade Decision Engine, Phase 5)."""

import unittest
from datetime import date

from trade_decision import (
    CapitalAllocator,
    DecisionStore,
    FixedAmountAllocator,
    InMemoryDecisionStore,
    TradeDecision,
    compute_exit_window,
    format_trade_decision,
    make_trade_decision,
    next_trading_day,
)


def _confirmed_option(symbol="RELIANCE", trade_type="CALL", ask=25.0, timestamp="2026-07-17T15:20:00"):
    """Build a dict matching option_confirmation.confirm_option_trade's success shape."""
    return {
        "symbol": symbol,
        "trade_type": trade_type,
        "strike": 2500,
        "option_symbol": f"{symbol}-25JUL2026-2500{'CE' if trade_type == 'CALL' else 'PE'}",
        "bid": ask - 0.5,
        "ask": ask,
        "spread_pct": 1.0,
        "hull_suite": 2490.0,
        "supertrend_level": 2480.0,
        "spot_price": 2510.0,
        "oi": 5000,
        "volume": 200,
        "expiry": "25JUL2026",
        "timestamp": timestamp,
    }


class TestFixedAmountAllocator(unittest.TestCase):
    def test_rejects_non_positive_max_capital(self):
        with self.assertRaises(ValueError):
            FixedAmountAllocator(0)
        with self.assertRaises(ValueError):
            FixedAmountAllocator(-100)

    def test_allocates_full_amount_when_pool_unlimited(self):
        allocator = FixedAmountAllocator(20_000)
        amount, reason = allocator.allocate(_confirmed_option(), remaining_capital=None)
        self.assertEqual(amount, 20_000)
        self.assertIn("allocated", reason.lower())

    def test_allocates_full_amount_when_pool_sufficient(self):
        allocator = FixedAmountAllocator(20_000)
        amount, reason = allocator.allocate(_confirmed_option(), remaining_capital=50_000)
        self.assertEqual(amount, 20_000)

    def test_rejects_when_pool_insufficient(self):
        allocator = FixedAmountAllocator(20_000)
        amount, reason = allocator.allocate(_confirmed_option(), remaining_capital=15_000)
        self.assertEqual(amount, 0.0)
        self.assertIn("insufficient capital", reason.lower())

    def test_no_partial_fill_at_exact_boundary(self):
        """Remaining capital exactly equal to the per-trade amount is sufficient."""
        allocator = FixedAmountAllocator(20_000)
        amount, _ = allocator.allocate(_confirmed_option(), remaining_capital=20_000)
        self.assertEqual(amount, 20_000)


class TestInMemoryDecisionStore(unittest.TestCase):
    def test_unlimited_pool_by_default(self):
        store = InMemoryDecisionStore()
        self.assertIsNone(store.remaining_capital("2026-07-17"))

    def test_has_traded_false_initially(self):
        store = InMemoryDecisionStore()
        self.assertFalse(store.has_traded("RELIANCE", "CALL", "2026-07-17"))

    def test_record_marks_traded_and_commits_capital(self):
        store = InMemoryDecisionStore(total_capital=50_000)
        decision = TradeDecision(
            symbol="RELIANCE", trade_type="CALL", eligible=True, reason="APPROVED",
            trade_date="2026-07-17", decision_time="t", allocated_capital=20_000, quantity=800,
        )
        store.record(decision)

        self.assertTrue(store.has_traded("RELIANCE", "CALL", "2026-07-17"))
        self.assertEqual(store.remaining_capital("2026-07-17"), 30_000)

    def test_record_ignores_ineligible_decisions(self):
        store = InMemoryDecisionStore(total_capital=50_000)
        decision = TradeDecision(
            symbol="RELIANCE", trade_type="CALL", eligible=False, reason="rejected",
            trade_date="2026-07-17", decision_time="t",
        )
        store.record(decision)

        self.assertFalse(store.has_traded("RELIANCE", "CALL", "2026-07-17"))
        self.assertEqual(store.remaining_capital("2026-07-17"), 50_000)

    def test_capital_tracked_independently_per_trade_date(self):
        store = InMemoryDecisionStore(total_capital=20_000)
        decision = TradeDecision(
            symbol="RELIANCE", trade_type="CALL", eligible=True, reason="APPROVED",
            trade_date="2026-07-17", decision_time="t", allocated_capital=20_000, quantity=1,
        )
        store.record(decision)

        self.assertEqual(store.remaining_capital("2026-07-17"), 0)
        self.assertEqual(store.remaining_capital("2026-07-18"), 20_000)

    def test_duplicate_keyed_by_symbol_type_and_date(self):
        store = InMemoryDecisionStore()
        call_decision = TradeDecision(
            symbol="RELIANCE", trade_type="CALL", eligible=True, reason="APPROVED",
            trade_date="2026-07-17", decision_time="t", allocated_capital=20_000, quantity=1,
        )
        store.record(call_decision)

        # Same symbol, different direction, same day -> not a duplicate
        self.assertFalse(store.has_traded("RELIANCE", "PUT", "2026-07-17"))
        # Same symbol, same direction, different day -> not a duplicate
        self.assertFalse(store.has_traded("RELIANCE", "CALL", "2026-07-18"))
        # Exact same key -> duplicate
        self.assertTrue(store.has_traded("RELIANCE", "CALL", "2026-07-17"))


class TestMakeTradeDecision(unittest.TestCase):
    def test_approves_eligible_candidate(self):
        store = InMemoryDecisionStore()
        config = {"MAX_CAPITAL_PER_TRADE": 20_000}

        decision = make_trade_decision(_confirmed_option(ask=25.0), config, store)

        self.assertTrue(decision.eligible)
        self.assertEqual(decision.reason, "APPROVED")
        self.assertEqual(decision.allocated_capital, 20_000)
        self.assertEqual(decision.quantity, 800)  # floor(20000 / 25)
        self.assertEqual(decision.option_symbol, "RELIANCE-25JUL2026-2500CE")
        self.assertEqual(decision.trade_date, "2026-07-17")
        # entry is a Friday -> exit window must be the following Monday
        self.assertTrue(decision.exit_window_start.startswith("2026-07-20T09:15"))
        self.assertTrue(decision.exit_window_end.startswith("2026-07-20T09:18"))
        self.assertTrue(decision.exit_deadline.startswith("2026-07-20T09:20"))
        self.assertIn("no price-based", decision.exit_rule.lower())

    def test_rejected_decision_has_no_exit_window(self):
        store = InMemoryDecisionStore()
        config = {"MAX_CAPITAL_PER_TRADE": 20_000}

        make_trade_decision(_confirmed_option(), config, store)  # first, approved
        duplicate = make_trade_decision(_confirmed_option(), config, store)  # rejected

        self.assertFalse(duplicate.eligible)
        self.assertIsNone(duplicate.exit_window_start)
        self.assertIsNone(duplicate.exit_deadline)

    def test_derives_trade_date_from_confirmed_option_timestamp_not_wall_clock(self):
        """Must not depend on datetime.now() for trade_date -- required for backtest replay safety."""
        store = InMemoryDecisionStore()
        config = {"MAX_CAPITAL_PER_TRADE": 20_000}

        decision = make_trade_decision(
            _confirmed_option(timestamp="2020-01-15T15:20:00"), config, store
        )

        self.assertEqual(decision.trade_date, "2020-01-15")

    def test_rejects_second_decision_for_same_symbol_direction_and_day(self):
        store = InMemoryDecisionStore()
        config = {"MAX_CAPITAL_PER_TRADE": 20_000}

        first = make_trade_decision(_confirmed_option(), config, store)
        second = make_trade_decision(_confirmed_option(), config, store)

        self.assertTrue(first.eligible)
        self.assertFalse(second.eligible)
        self.assertIn("Duplicate", second.reason)

    def test_allows_call_and_put_same_symbol_same_day(self):
        store = InMemoryDecisionStore()
        config = {"MAX_CAPITAL_PER_TRADE": 20_000}

        call_decision = make_trade_decision(_confirmed_option(trade_type="CALL"), config, store)
        put_decision = make_trade_decision(_confirmed_option(trade_type="PUT"), config, store)

        self.assertTrue(call_decision.eligible)
        self.assertTrue(put_decision.eligible)

    def test_rejects_when_premium_exceeds_allocated_capital(self):
        store = InMemoryDecisionStore()
        config = {"MAX_CAPITAL_PER_TRADE": 20_000}

        decision = make_trade_decision(_confirmed_option(ask=25_000), config, store)

        self.assertFalse(decision.eligible)
        self.assertIn("0 quantity", decision.reason)
        self.assertEqual(decision.quantity, 0)

    def test_rejects_when_shared_pool_insufficient(self):
        store = InMemoryDecisionStore(total_capital=15_000)
        config = {"MAX_CAPITAL_PER_TRADE": 20_000}

        decision = make_trade_decision(_confirmed_option(symbol="AAA"), config, store)

        self.assertFalse(decision.eligible)
        self.assertIn("Insufficient capital", decision.reason)

    def test_shared_pool_rejects_third_candidate_but_not_first_two(self):
        """20,000 total pool, 20,000/trade -> exactly one trade fits; others rejected,
        and one candidate's rejection does not stop evaluation of the rest."""
        store = InMemoryDecisionStore(total_capital=20_000)
        config = {"MAX_CAPITAL_PER_TRADE": 20_000}

        first = make_trade_decision(_confirmed_option(symbol="AAA"), config, store)
        second = make_trade_decision(_confirmed_option(symbol="BBB"), config, store)
        third = make_trade_decision(_confirmed_option(symbol="CCC"), config, store)

        self.assertTrue(first.eligible)
        self.assertFalse(second.eligible)
        self.assertFalse(third.eligible)
        self.assertIn("Insufficient capital", second.reason)

    def test_fresh_store_has_no_duplicate_carryover_across_runs(self):
        """A new DecisionStore per run/backtest-day means no stale state leaks in --
        this is what makes the engine safely reusable for backtesting."""
        config = {"MAX_CAPITAL_PER_TRADE": 20_000}

        run_one_store = InMemoryDecisionStore()
        make_trade_decision(_confirmed_option(), config, run_one_store)

        run_two_store = InMemoryDecisionStore()
        second_run_decision = make_trade_decision(_confirmed_option(), config, run_two_store)

        self.assertTrue(second_run_decision.eligible)

    def test_uses_default_max_capital_when_not_in_config(self):
        store = InMemoryDecisionStore()
        decision = make_trade_decision(_confirmed_option(ask=25.0), config={}, decision_store=store)

        self.assertTrue(decision.eligible)
        self.assertEqual(decision.allocated_capital, 20_000)  # module default

    def test_accepts_custom_allocator(self):
        class AlwaysRejectAllocator(CapitalAllocator):
            def allocate(self, confirmed_option, remaining_capital):
                return 0.0, "custom rejection"

        store = InMemoryDecisionStore()
        decision = make_trade_decision(
            _confirmed_option(), config={}, decision_store=store, allocator=AlwaysRejectAllocator()
        )

        self.assertFalse(decision.eligible)
        self.assertEqual(decision.reason, "custom rejection")

    def test_no_client_or_broker_dependency(self):
        """The engine must be callable with only plain data + a store -- no live API client."""
        import inspect

        params = inspect.signature(make_trade_decision).parameters
        self.assertNotIn("client", params)


class TestNextTradingDay(unittest.TestCase):
    def test_monday_to_tuesday(self):
        self.assertEqual(next_trading_day(date(2026, 7, 20)), date(2026, 7, 21))  # Mon -> Tue

    def test_friday_skips_to_monday(self):
        self.assertEqual(next_trading_day(date(2026, 7, 17)), date(2026, 7, 20))  # Fri -> Mon

    def test_saturday_skips_to_monday(self):
        self.assertEqual(next_trading_day(date(2026, 7, 18)), date(2026, 7, 20))  # Sat -> Mon

    def test_sunday_skips_to_monday(self):
        self.assertEqual(next_trading_day(date(2026, 7, 19)), date(2026, 7, 20))  # Sun -> Mon


class TestComputeExitWindow(unittest.TestCase):
    def test_returns_correct_times_for_a_weekday_entry(self):
        start, end, deadline = compute_exit_window("2026-07-20")  # Monday entry -> Tuesday exit

        self.assertEqual(start, "2026-07-21T09:15:00")
        self.assertEqual(end, "2026-07-21T09:18:00")
        self.assertEqual(deadline, "2026-07-21T09:20:00")

    def test_friday_entry_exits_the_following_monday(self):
        start, _, deadline = compute_exit_window("2026-07-17")

        self.assertTrue(start.startswith("2026-07-20"))
        self.assertTrue(deadline.startswith("2026-07-20"))

    def test_does_not_model_nse_holidays(self):
        """Documented limitation: only weekends are skipped, not exchange holidays."""
        # 2026-01-26 is Republic Day (an NSE holiday) but a Monday -- this
        # function has no holiday awareness, so it is NOT skipped here.
        start, _, _ = compute_exit_window("2026-01-25")  # Sunday entry -> "next trading day"
        self.assertTrue(start.startswith("2026-01-26"))


class TestFormatTradeDecision(unittest.TestCase):
    def test_formats_approved_decision(self):
        decision = TradeDecision(
            symbol="RELIANCE", trade_type="CALL", eligible=True, reason="APPROVED",
            trade_date="2026-07-17", decision_time="t", allocated_capital=20_000,
            quantity=800, option_symbol="RELIANCE-25JUL2026-2500CE",
            exit_rule="TIME_BASED_NEXT_DAY_OPEN: exit unconditionally, no price-based SL/target",
            exit_window_start="2026-07-20T09:15:00", exit_window_end="2026-07-20T09:18:00",
            exit_deadline="2026-07-20T09:20:00",
        )
        output = format_trade_decision(decision)
        self.assertIn("RELIANCE", output)
        self.assertIn("APPROVED", output)
        self.assertIn("800", output)
        self.assertIn("09:15", output)
        self.assertIn("09:20", output)

    def test_formats_rejected_decision(self):
        decision = TradeDecision(
            symbol="RELIANCE", trade_type="CALL", eligible=False,
            reason="Duplicate: already traded", trade_date="2026-07-17", decision_time="t",
        )
        output = format_trade_decision(decision)
        self.assertIn("REJECTED", output)
        self.assertIn("Duplicate", output)


if __name__ == "__main__":
    unittest.main()
