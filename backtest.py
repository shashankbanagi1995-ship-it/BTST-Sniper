"""Backtesting engine for the BTST Sniper strategy (Phase 6).

Replays the exact same rule logic used live -- sentiment, intraday
screening, spot validation, option confirmation, and the Trade Decision
Engine -- against real historical data for a range of past trading days,
then measures the actual outcome of every approved TradeDecision against
its mandatory next-day 09:15-09:18 exit window.

IMPORTANT LIMITATION -- read before trusting any report from this module:
Stage B of the strategy (the manual news-verification gate: results
calendar, AGM/corporate actions, major announcements) is fundamentally
unautomatable -- no historical data feed can substitute for a human
judgment call made in the moment. This backtest necessarily SKIPS that gate
entirely. A backtest result therefore answers "would the technical rules
(Stages A, C, D, and the Trade Decision Engine) alone have signaled this
trade," not "would a trader have also approved it that day." Every report
produced by this module states this explicitly -- see format_backtest_report.

Two further, real data limitations (see backtest_data.py for detail):
- No historical bid/ask exists anywhere in the API. The Phase 4 spread gate
  cannot be replayed with real numbers, so it is not enforced in backtest
  mode -- only the real OI and volume liquidity gates are (approved
  decision, see the Phase 6/7 plan). Live and backtest results are not
  directly comparable on this one gate.
- The NSE F&O underlying universe used for screening is the *current*
  universe (as passed in by the caller), not a reconstruction of what the
  F&O universe actually was on each historical date. Index additions/
  removals over the backtest window are not modeled.
- get_contracts (used to enumerate strike symbols for a past expiry) only
  lists currently-tradeable, not-yet-expired contracts -- it does not
  enumerate an expiry that has already passed relative to the real wall
  clock. A simulated day whose real, correct expiry (from get_next_expiry)
  has itself already expired by the time the backtest is *run* cannot have
  its option chain reconstructed at all; every candidate for that day will
  be rejected at the option-chain-validity gate. In practice this means a
  backtest window is only fully reconstructable back to the start of the
  currently-listed expiry cycle -- deeper historical ranges need a
  different reconstruction strategy (not yet built; flagged, not solved).
"""

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List, Optional

from sentiment import get_nifty_sentiment
from intraday_screening import get_top_gainers_losers
from spot_validation import validate_spot_chart
from option_confirmation import confirm_option_trade, get_next_expiry
from trade_decision import InMemoryDecisionStore, make_trade_decision
from backtest_data import build_fno_contract_symbol, get_historical_exit_price, get_historical_option_snapshot
from growwapi import GrowwAPI

SENTIMENT_SNAPSHOT_TIME = time(14, 55)
SPOT_VALIDATION_SNAPSHOT_TIME = time(15, 20)

NEWS_GATE_CAVEAT = (
    "NOTE: Stage B (manual news verification) is skipped in every backtest -- "
    "it cannot be automated. These results show whether the technical rules "
    "alone would have signaled a trade, not whether a trader would have "
    "approved it that day. Also: the bid/ask spread gate is not enforced "
    "(no historical bid/ask data exists); only real OI/volume liquidity "
    "gates are applied. See backtest.py module docstring for full detail."
)


@dataclass
class BacktestTrade:
    """One approved TradeDecision replayed against its actual historical outcome."""

    symbol: str
    trade_type: str
    trade_date: str
    option_symbol: str
    strike: float
    quantity: int
    allocated_capital: float
    entry_ask: float
    exit_price: Optional[float]
    exit_price_approximated: bool
    pnl: Optional[float]
    exit_window_start: str
    exit_window_end: str
    exit_deadline: str


@dataclass
class BacktestReport:
    """Aggregate result of a run_backtest call."""

    start_date: str
    end_date: str
    days_simulated: int
    trades: List[BacktestTrade] = field(default_factory=list)

    @property
    def total_pnl(self) -> float:
        return sum(t.pnl for t in self.trades if t.pnl is not None)

    @property
    def wins(self) -> int:
        return sum(1 for t in self.trades if t.pnl is not None and t.pnl > 0)

    @property
    def losses(self) -> int:
        return sum(1 for t in self.trades if t.pnl is not None and t.pnl <= 0)

    @property
    def win_rate(self) -> Optional[float]:
        decided = [t for t in self.trades if t.pnl is not None]
        if not decided:
            return None
        return self.wins / len(decided) * 100

    @property
    def equity_curve(self) -> List[float]:
        curve = []
        running = 0.0
        for t in self.trades:
            if t.pnl is not None:
                running += t.pnl
            curve.append(running)
        return curve


def _trading_days(start: date, end: date) -> List[date]:
    """Every Monday-Friday date in [start, end] inclusive.

    No NSE holiday calendar exists anywhere in this codebase (same
    documented limitation as trade_decision.next_trading_day) -- a holiday
    inside the range is simulated as if the market were open, which will
    simply find no data and skip that day (see run_backtest's per-day error
    isolation).
    """
    days = []
    current = start
    while current <= end:
        if current.weekday() < 5:
            days.append(current)
        current += timedelta(days=1)
    return days


def _simulate_day(
    client: Any,
    symbols: List[str],
    config: Dict[str, Any],
    day: date,
) -> List[BacktestTrade]:
    """Run one simulated trading day through the full Phase 3->4->5 pipeline."""
    sentiment_as_of = datetime.combine(day, SENTIMENT_SNAPSHOT_TIME)
    spot_as_of = datetime.combine(day, SPOT_VALIDATION_SNAPSHOT_TIME)

    # Stage A: sentiment is computed for parity with the live workflow, but
    # (like the live main.py) does not itself gate which candidates proceed.
    get_nifty_sentiment(
        client,
        bullish_threshold=config.get("NIFTY_BULLISH_THRESHOLD", 0.30),
        bearish_threshold=config.get("NIFTY_BEARISH_THRESHOLD", -0.30),
        as_of=sentiment_as_of,
    )
    gainers, losers = get_top_gainers_losers(client, symbols, top_n=5, as_of=sentiment_as_of)

    qualified: List[Dict[str, Any]] = []
    for gainer in gainers:
        is_valid, _reason, details = validate_spot_chart(
            client, gainer["symbol"], "CALL", config, as_of=spot_as_of
        )
        if is_valid:
            qualified.append({"symbol": gainer["symbol"], "trade_type": "CALL", **details})
    for loser in losers:
        is_valid, _reason, details = validate_spot_chart(
            client, loser["symbol"], "PUT", config, as_of=spot_as_of
        )
        if is_valid:
            qualified.append({"symbol": loser["symbol"], "trade_type": "PUT", **details})

    decision_store = InMemoryDecisionStore(total_capital=config.get("TOTAL_CAPITAL"))
    trades: List[BacktestTrade] = []

    for candidate in qualified:
        symbol = candidate["symbol"]
        trade_type = candidate["trade_type"]

        def chain_fetcher(client_, sym, exp, _spot=candidate["current_price"], _day=day):
            return get_historical_option_snapshot(
                client_, sym, exp, spot_price=_spot, as_of_date=_day.isoformat(), config=config
            )

        try:
            is_confirmed, _message, option = confirm_option_trade(
                client,
                symbol,
                trade_type,
                candidate["current_price"],
                candidate["closes_5min"],
                candidate["highs_5min"],
                candidate["lows_5min"],
                config,
                as_of=spot_as_of,
                chain_fetcher=chain_fetcher,
            )
        except Exception:
            continue
        if not is_confirmed or option is None:
            continue

        decision = make_trade_decision(option, config, decision_store)
        if not decision.eligible:
            continue

        expiry_yyyy_mm_dd = get_next_expiry(client, GrowwAPI.EXCHANGE_NSE, decision.symbol, spot_as_of)
        if expiry_yyyy_mm_dd is None:
            continue  # cannot resolve the expiry actually used for this decision
        option_type = "CE" if decision.trade_type == "CALL" else "PE"
        contract_symbol = build_fno_contract_symbol(
            decision.symbol, expiry_yyyy_mm_dd, decision.strike, option_type
        )

        exit_result = get_historical_exit_price(
            client, contract_symbol, decision.exit_window_start, decision.exit_deadline
        )
        if exit_result is None:
            exit_price, approximated, pnl = None, False, None
        else:
            exit_price, approximated = exit_result
            pnl = (exit_price - decision.ask) * decision.quantity

        trades.append(BacktestTrade(
            symbol=decision.symbol,
            trade_type=decision.trade_type,
            trade_date=decision.trade_date,
            option_symbol=decision.option_symbol,
            strike=decision.strike,
            quantity=decision.quantity,
            allocated_capital=decision.allocated_capital,
            entry_ask=decision.ask,
            exit_price=exit_price,
            exit_price_approximated=approximated,
            pnl=pnl,
            exit_window_start=decision.exit_window_start,
            exit_window_end=decision.exit_window_end,
            exit_deadline=decision.exit_deadline,
        ))

    return trades


def run_backtest(
    client: Any,
    symbols: List[str],
    config: Dict[str, Any],
    start_date: str,
    end_date: str,
) -> BacktestReport:
    """Replay the BTST strategy over every trading day in [start_date, end_date].

    Args:
        client: a live GrowwAPI client (backtesting reads real historical
            data through the same client used for live trading).
        symbols: NSE F&O underlyings to screen each day (the *current*
            universe is used for every simulated day -- see module
            docstring limitation).
        config: the scanner.py CONFIG dict.
        start_date, end_date: 'YYYY-MM-DD', inclusive.

    One day's failure (a bad data day, an API error) never aborts the rest
    of the backtest -- consistent with this codebase's per-symbol/per-day
    failure isolation everywhere else.
    """
    report = BacktestReport(start_date=start_date, end_date=end_date, days_simulated=0)
    for day in _trading_days(date.fromisoformat(start_date), date.fromisoformat(end_date)):
        try:
            report.trades.extend(_simulate_day(client, symbols, config, day))
        except Exception:
            continue
        report.days_simulated += 1
    return report


def format_backtest_report(report: BacktestReport) -> str:
    """Format a BacktestReport for console/file display."""
    lines = [
        "=" * 70,
        "BTST SNIPER BACKTEST REPORT",
        "=" * 70,
        NEWS_GATE_CAVEAT,
        "",
        f"Period:          {report.start_date} to {report.end_date}",
        f"Trading days:    {report.days_simulated}",
        f"Trades taken:    {len(report.trades)}",
    ]
    win_rate = report.win_rate
    lines.append(f"Win rate:        {win_rate:.1f}%" if win_rate is not None else "Win rate:        n/a (no completed trades)")
    lines.append(f"Total P&L:       {report.total_pnl:.2f}")
    lines.append(f"Wins / Losses:   {report.wins} / {report.losses}")
    approximated = sum(1 for t in report.trades if t.exit_price_approximated)
    if approximated:
        lines.append(f"Note: {approximated} trade(s) had no candle inside the strict 09:15-09:18 "
                      f"exit window; nearest available price up to the 09:20 deadline was used.")
    unresolved = sum(1 for t in report.trades if t.pnl is None)
    if unresolved:
        lines.append(f"Note: {unresolved} trade(s) have no exit price at all (no historical data "
                      f"up to the 09:20 deadline) and are excluded from P&L/win-rate.")
    lines.append("")
    lines.append(f"{'Date':<12} {'Symbol':<10} {'Type':<5} {'Qty':>5} {'Entry':>10} {'Exit':>10} {'P&L':>12}")
    lines.append("-" * 70)
    for t in report.trades:
        exit_str = f"{t.exit_price:.2f}" if t.exit_price is not None else "n/a"
        pnl_str = f"{t.pnl:.2f}" if t.pnl is not None else "n/a"
        lines.append(
            f"{t.trade_date:<12} {t.symbol:<10} {t.trade_type:<5} {t.quantity:>5} "
            f"{t.entry_ask:>10.2f} {exit_str:>10} {pnl_str:>12}"
        )
    return "\n".join(lines)


def write_backtest_report_csv(report: BacktestReport, path: str) -> None:
    """Write one row per trade to a CSV file for external analysis."""
    import csv

    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow([
            "trade_date", "symbol", "trade_type", "option_symbol", "strike",
            "quantity", "allocated_capital", "entry_ask", "exit_price",
            "exit_price_approximated", "pnl", "exit_window_start", "exit_deadline",
        ])
        for t in report.trades:
            writer.writerow([
                t.trade_date, t.symbol, t.trade_type, t.option_symbol, t.strike,
                t.quantity, t.allocated_capital, t.entry_ask, t.exit_price,
                t.exit_price_approximated, t.pnl, t.exit_window_start, t.exit_deadline,
            ])


_TRADE_COLUMNS = [
    "trade_date", "symbol", "trade_type", "option_symbol", "strike",
    "quantity", "allocated_capital", "entry_ask", "exit_price",
    "exit_price_approximated", "pnl", "exit_window_start", "exit_deadline",
]


def write_backtest_report_excel(report: BacktestReport, path: str) -> None:
    """Write a two-sheet .xlsx: a Summary sheet (period, win rate, P&L,
    the same news/spread-gate caveat as the console report) and a Trades
    sheet with one row per trade, for opening directly in Excel."""
    from openpyxl import Workbook

    workbook = Workbook()

    summary = workbook.active
    summary.title = "Summary"
    summary.append(["BTST Sniper Backtest Report"])
    summary.append([])
    summary.append([NEWS_GATE_CAVEAT])
    summary.append([])
    summary.append(["Period", f"{report.start_date} to {report.end_date}"])
    summary.append(["Trading days", report.days_simulated])
    summary.append(["Trades taken", len(report.trades)])
    win_rate = report.win_rate
    summary.append(["Win rate (%)", round(win_rate, 1) if win_rate is not None else "n/a"])
    summary.append(["Total P&L", round(report.total_pnl, 2)])
    summary.append(["Wins", report.wins])
    summary.append(["Losses", report.losses])
    approximated = sum(1 for t in report.trades if t.exit_price_approximated)
    summary.append(["Trades with approximated exit price", approximated])
    unresolved = sum(1 for t in report.trades if t.pnl is None)
    summary.append(["Trades with no exit price (unresolved)", unresolved])
    for col_idx in (1,):
        summary.column_dimensions[chr(64 + col_idx)].width = 45

    trades_sheet = workbook.create_sheet("Trades")
    trades_sheet.append(_TRADE_COLUMNS)
    for t in report.trades:
        trades_sheet.append([
            t.trade_date, t.symbol, t.trade_type, t.option_symbol, t.strike,
            t.quantity, t.allocated_capital, t.entry_ask, t.exit_price,
            t.exit_price_approximated, t.pnl, t.exit_window_start, t.exit_deadline,
        ])
    for idx, column_name in enumerate(_TRADE_COLUMNS, start=1):
        trades_sheet.column_dimensions[chr(64 + idx) if idx <= 26 else "A"].width = max(12, len(column_name) + 2)

    workbook.save(path)
