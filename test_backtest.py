"""Tests for backtest.py: the Phase 6 day-by-day replay orchestrator.

Patches backtest.py's own imported references to the Phase 3/4/5 functions
(sentiment, screening, spot validation, option confirmation, trade
decision) rather than simulating live API responses through every layer --
this keeps the tests focused on backtest.py's own orchestration logic
(day iteration, per-day store isolation, P&L arithmetic, exit-window
fallback), which is exactly what a live-data-level test would obscure.
"""

from datetime import date
from unittest.mock import patch

import pytest

from trade_decision import TradeDecision
import backtest
from backtest import (
    BacktestReport,
    BacktestTrade,
    _simulate_day,
    _trading_days,
    format_backtest_report,
    run_backtest,
    write_backtest_report_csv,
    write_backtest_report_excel,
    NEWS_GATE_CAVEAT,
)


def _approved_decision(symbol="RELIANCE", trade_type="CALL", trade_date="2026-07-15", ask=20.0, qty=100, strike=1330.0):
    return TradeDecision(
        symbol=symbol, trade_type=trade_type, eligible=True, reason="APPROVED",
        trade_date=trade_date, decision_time="2026-07-15T15:20:00",
        allocated_capital=ask * qty, quantity=qty,
        option_symbol=f"{symbol}-28JUL2026-{int(strike)}CE", strike=strike, ask=ask,
        expiry="28JUL2026", exit_rule="TIME_BASED_NEXT_DAY_OPEN",
        exit_window_start="2026-07-16T09:15:00", exit_window_end="2026-07-16T09:18:00",
        exit_deadline="2026-07-16T09:20:00",
    )


def _rejected_decision(symbol="RELIANCE", trade_type="CALL", trade_date="2026-07-15"):
    return TradeDecision(
        symbol=symbol, trade_type=trade_type, eligible=False, reason="Duplicate",
        trade_date=trade_date, decision_time="2026-07-15T15:20:00",
    )


CONFIG = {"NIFTY_BULLISH_THRESHOLD": 0.30, "NIFTY_BEARISH_THRESHOLD": -0.30, "TOTAL_CAPITAL": None}


class TestTradingDays:
    def test_skips_weekends_across_a_full_week(self):
        days = _trading_days(date(2026, 7, 13), date(2026, 7, 19))  # Mon 13 .. Sun 19
        assert days == [date(2026, 7, 13), date(2026, 7, 14), date(2026, 7, 15), date(2026, 7, 16), date(2026, 7, 17)]

    def test_all_weekend_range_returns_empty(self):
        assert _trading_days(date(2026, 7, 18), date(2026, 7, 19)) == []  # Sat, Sun

    def test_single_weekday(self):
        assert _trading_days(date(2026, 7, 15), date(2026, 7, 15)) == [date(2026, 7, 15)]


class TestSimulateDay:
    """Patches every collaborator confirm_option_trade et al. within backtest.py's namespace."""

    def _run(self, gainers=None, losers=None, spot_valid=True, confirmed=True, decision=None,
              exit_result=(25.0, False)):
        gainers = gainers if gainers is not None else [{"symbol": "RELIANCE"}]
        losers = losers if losers is not None else []
        details = {"current_price": 1330.0, "closes_5min": [1, 2, 3], "highs_5min": [1, 2, 3], "lows_5min": [1, 2, 3]}
        confirmed_option = {
            "symbol": "RELIANCE", "trade_type": "CALL", "strike": 1330.0,
            "option_symbol": "RELIANCE-28JUL2026-1330CE", "ask": 20.0, "bid": 19.5,
            "timestamp": "2026-07-15T15:20:00",
        }
        decision = decision if decision is not None else _approved_decision()

        with patch("backtest.get_nifty_sentiment", return_value="BULLISH"), \
             patch("backtest.get_top_gainers_losers", return_value=(gainers, losers)), \
             patch("backtest.validate_spot_chart", return_value=(spot_valid, None if spot_valid else "rejected", details if spot_valid else None)), \
             patch("backtest.confirm_option_trade", return_value=(confirmed, "CONFIRMED" if confirmed else "rejected", confirmed_option if confirmed else None)), \
             patch("backtest.make_trade_decision", return_value=decision), \
             patch("backtest.get_next_expiry", return_value="2026-07-28"), \
             patch("backtest.build_fno_contract_symbol", return_value="NSE-RELIANCE-28Jul26-1330-CE"), \
             patch("backtest.get_historical_exit_price", return_value=exit_result):
            return _simulate_day(client=object(), symbols=["RELIANCE"], config=CONFIG, day=date(2026, 7, 15))

    def test_produces_trade_for_qualified_confirmed_approved_candidate(self):
        trades = self._run()
        assert len(trades) == 1
        trade = trades[0]
        assert trade.symbol == "RELIANCE"
        assert trade.entry_ask == pytest.approx(20.0)
        assert trade.exit_price == pytest.approx(25.0)
        assert trade.pnl == pytest.approx((25.0 - 20.0) * 100)
        assert trade.exit_price_approximated is False

    def test_skips_when_spot_validation_rejects(self):
        trades = self._run(spot_valid=False)
        assert trades == []

    def test_skips_when_option_not_confirmed(self):
        trades = self._run(confirmed=False)
        assert trades == []

    def test_skips_when_decision_ineligible(self):
        trades = self._run(decision=_rejected_decision())
        assert trades == []

    def test_exit_price_approximated_is_flagged(self):
        trades = self._run(exit_result=(22.0, True))
        assert trades[0].exit_price_approximated is True
        assert trades[0].pnl == pytest.approx((22.0 - 20.0) * 100)

    def test_no_exit_data_leaves_pnl_and_price_none(self):
        trades = self._run(exit_result=None)
        assert trades[0].exit_price is None
        assert trades[0].pnl is None

    def test_confirm_option_trade_exception_is_isolated(self):
        details = {"current_price": 1330.0, "closes_5min": [1], "highs_5min": [1], "lows_5min": [1]}
        with patch("backtest.get_nifty_sentiment", return_value="BULLISH"), \
             patch("backtest.get_top_gainers_losers", return_value=([{"symbol": "RELIANCE"}], [])), \
             patch("backtest.validate_spot_chart", return_value=(True, None, details)), \
             patch("backtest.confirm_option_trade", side_effect=RuntimeError("boom")):
            trades = _simulate_day(client=object(), symbols=["RELIANCE"], config=CONFIG, day=date(2026, 7, 15))
        assert trades == []

    def test_fresh_decision_store_created_per_call(self):
        """make_trade_decision must be called with a store scoped to this day only."""
        seen_stores = []

        def capture(option, config, store, allocator=None):
            seen_stores.append(store)
            return _approved_decision()

        details = {"current_price": 1330.0, "closes_5min": [1], "highs_5min": [1], "lows_5min": [1]}
        confirmed_option = {"symbol": "RELIANCE", "trade_type": "CALL", "strike": 1330.0, "ask": 20.0, "timestamp": "2026-07-15T15:20:00"}
        with patch("backtest.get_nifty_sentiment", return_value="BULLISH"), \
             patch("backtest.get_top_gainers_losers", return_value=([{"symbol": "RELIANCE"}], [])), \
             patch("backtest.validate_spot_chart", return_value=(True, None, details)), \
             patch("backtest.confirm_option_trade", return_value=(True, "CONFIRMED", confirmed_option)), \
             patch("backtest.make_trade_decision", side_effect=capture), \
             patch("backtest.get_next_expiry", return_value="2026-07-28"), \
             patch("backtest.build_fno_contract_symbol", return_value="NSE-RELIANCE-28Jul26-1330-CE"), \
             patch("backtest.get_historical_exit_price", return_value=(25.0, False)):
            _simulate_day(client=object(), symbols=["RELIANCE"], config=CONFIG, day=date(2026, 7, 15))
            _simulate_day(client=object(), symbols=["RELIANCE"], config=CONFIG, day=date(2026, 7, 16))

        assert len(seen_stores) == 2
        assert seen_stores[0] is not seen_stores[1]


class TestRunBacktest:
    def test_isolates_one_days_failure_from_the_rest(self):
        call_days = []

        def fake_simulate(client, symbols, config, day):
            call_days.append(day)
            if day == date(2026, 7, 15):
                raise RuntimeError("bad data day")
            return []

        with patch("backtest._simulate_day", side_effect=fake_simulate):
            report = run_backtest(object(), ["RELIANCE"], CONFIG, "2026-07-13", "2026-07-17")

        # Mon-Fri = 5 trading days attempted; the failing day doesn't stop the rest.
        assert len(call_days) == 5
        assert report.days_simulated == 4  # the failing day is not counted as simulated

    def test_aggregates_trades_across_days(self):
        def fake_simulate(client, symbols, config, day):
            return [_approved_decision(trade_date=day.isoformat())]

        with patch("backtest._simulate_day", side_effect=fake_simulate):
            report = run_backtest(object(), ["RELIANCE"], CONFIG, "2026-07-13", "2026-07-14")

        assert report.days_simulated == 2
        assert len(report.trades) == 2


class TestBacktestReportArithmetic:
    def _report_with_trades(self, pnls):
        report = BacktestReport(start_date="2026-07-01", end_date="2026-07-31", days_simulated=len(pnls))
        for i, pnl in enumerate(pnls):
            report.trades.append(BacktestTrade(
                symbol="RELIANCE", trade_type="CALL", trade_date=f"2026-07-{i+1:02d}",
                option_symbol="RELIANCE-28JUL2026-1330CE", strike=1330.0, quantity=100,
                allocated_capital=2000.0, entry_ask=20.0,
                exit_price=(20.0 + pnl / 100) if pnl is not None else None,
                exit_price_approximated=False, pnl=pnl,
                exit_window_start="x", exit_window_end="y", exit_deadline="z",
            ))
        return report

    def test_total_pnl_wins_losses_win_rate(self):
        report = self._report_with_trades([500.0, -200.0, 300.0, None])
        assert report.total_pnl == pytest.approx(600.0)
        assert report.wins == 2
        assert report.losses == 1
        assert report.win_rate == pytest.approx(2 / 3 * 100)

    def test_win_rate_none_when_no_completed_trades(self):
        report = self._report_with_trades([None, None])
        assert report.win_rate is None

    def test_equity_curve_is_cumulative_and_skips_none(self):
        report = self._report_with_trades([100.0, -50.0, None, 25.0])
        assert report.equity_curve == [100.0, 50.0, 50.0, 75.0]

    def test_format_report_includes_news_gate_caveat(self):
        report = self._report_with_trades([100.0])
        text = format_backtest_report(report)
        assert NEWS_GATE_CAVEAT in text
        assert "RELIANCE" in text

    def test_write_report_csv_round_trip(self, tmp_path):
        import csv

        report = self._report_with_trades([100.0, -50.0])
        path = tmp_path / "report.csv"
        write_backtest_report_csv(report, str(path))

        with open(path, newline="", encoding="utf-8") as handle:
            rows = list(csv.reader(handle))

        assert rows[0][0] == "trade_date"
        assert len(rows) == 3  # header + 2 trades

    def test_write_report_excel_round_trip(self, tmp_path):
        from openpyxl import load_workbook

        report = self._report_with_trades([100.0, -50.0])
        path = tmp_path / "report.xlsx"
        write_backtest_report_excel(report, str(path))

        workbook = load_workbook(str(path))
        assert workbook.sheetnames == ["Summary", "Trades"]

        summary = workbook["Summary"]
        summary_text = "\n".join(str(cell.value) for row in summary.iter_rows() for cell in row if cell.value is not None)
        assert NEWS_GATE_CAVEAT in summary_text
        assert "Total P&L" in summary_text

        trades = workbook["Trades"]
        rows = list(trades.iter_rows(values_only=True))
        assert rows[0][0] == "trade_date"
        assert len(rows) == 3  # header + 2 trades
        assert rows[1][1] == "RELIANCE"


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
