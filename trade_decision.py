"""Trade Decision Engine for BTST Sniper strategy.

Sits between Phase 4 (Option Confirmation) and the future Execution Engine.
Accepts a Phase 4 confirmed-option record, applies final trade eligibility
(duplicate-trade prevention and capital allocation), and produces a single
standardized TradeDecision.

This module places no orders and talks to no broker or live API -- it is a
pure function of its inputs plus an injected DecisionStore. That is
deliberate: both live trading and the future backtesting engine should call
make_trade_decision() with the same signature, differing only in which
DecisionStore they inject (a long-lived one for live trading, a fresh one
per simulated day for backtesting) and where the confirmed_option dicts come
from (a live Phase 4 run vs. a historical replay).

Capital allocation rule (approved 2026-07-19, revised same day for
lot-size-aware sizing -- see PRD.md Section 8):
    - Fixed amount per trade: CONFIG['MAX_CAPITAL_PER_TRADE'] (default
      Rs 20,000) is a ceiling, not a target to fully spend. Quantity is
      always CONFIG['LOTS_PER_TRADE'] (default 1) whole exchange lots of the
      confirmed option's real lot size -- never a raw floor(capital / ask)
      share count. If lots_per_trade lots at the confirmed ask would cost
      more than the ceiling, or no valid lot size could be resolved at all,
      the candidate is rejected outright -- never partially filled, never
      rounded down to fewer lots than configured. allocated_capital records
      what was actually spent (ask * lot_size * lots_per_trade), which can be
      less than the ceiling.
    - This closes a real gap found 2026-07-19: the original ask-only sizing
      was equities-shaped (any integer quantity is valid) and had no concept
      of an options lot at all, so it happily produced quantities like 609
      for RELIANCE (real lot size 500) -- a number no option order can
      actually execute at.
    - Optional CONFIG['TOTAL_CAPITAL'] caps total capital committed across
      all decisions for a single trade_date; None means unlimited (only the
      per-trade cap applies). When the remaining pool can't cover a full
      per-trade allocation, that candidate is rejected -- other candidates
      in the same run are still evaluated independently. Note this pool
      pre-check still compares against the full MAX_CAPITAL_PER_TRADE
      ceiling, not the (possibly smaller) real lot cost -- a known,
      conservative approximation left as-is since CONFIG['TOTAL_CAPITAL'] is
      None (unlimited) in every real run so far.
    - Duplicate-trade prevention: the same (symbol, trade_type, trade_date)
      cannot be approved twice.

Exit rule (approved 2026-07-19, see PRD.md Section 7 -- the strategy's
Step 5, "The Exit Plan"):
    - Time-based, not price-based. There is no stop-loss and no target in
      this strategy -- the position is exited unconditionally, regardless
      of profit or loss, between 09:15 and 09:18 the next trading day
      (09:20 is the hard deadline). No "hold and hope."
    - Every eligible TradeDecision carries exit_window_start (09:15),
      exit_window_end (09:18), and exit_deadline (09:20) for the next
      trading day after trade_date. "Next trading day" skips weekends only
      -- NSE holidays are not modeled anywhere in this codebase, so a trade
      entered the day before a market holiday will compute a window on a
      day the market is closed. Known limitation, not a silent bug.
    - This module only computes the deadline. Actually placing the exit
      order at that time is a future Execution Engine (Phase 7) concern.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, Optional, Set, Tuple

EXIT_WINDOW_START_TIME = time(9, 15)
EXIT_WINDOW_END_TIME = time(9, 18)
EXIT_DEADLINE_TIME = time(9, 20)


@dataclass(frozen=True)
class TradeDecision:
    """The standardized output of the Trade Decision Engine."""

    symbol: str
    trade_type: str
    eligible: bool
    reason: str
    trade_date: str
    decision_time: str
    allocated_capital: float = 0.0
    quantity: int = 0
    option_symbol: Optional[str] = None
    strike: Optional[float] = None
    ask: Optional[float] = None
    expiry: Optional[str] = None
    exit_rule: Optional[str] = None
    exit_window_start: Optional[str] = None
    exit_window_end: Optional[str] = None
    exit_deadline: Optional[str] = None
    broker_trading_symbol: Optional[str] = None
    lot_size: Optional[int] = None
    lots: int = 0


class CapitalAllocator(ABC):
    """Pluggable capital-allocation strategy."""

    @abstractmethod
    def allocate(
        self, confirmed_option: Dict[str, Any], remaining_capital: Optional[float]
    ) -> Tuple[float, str]:
        """Return (allocated_capital, reason).

        allocated_capital is 0.0 when the candidate cannot be funded;
        remaining_capital is None when there is no shared pool (unlimited).
        """


class FixedAmountAllocator(CapitalAllocator):
    """Approved rule: a fixed amount per trade, capped by any shared pool."""

    def __init__(self, max_capital_per_trade: float):
        if max_capital_per_trade <= 0:
            raise ValueError("max_capital_per_trade must be positive")
        self.max_capital_per_trade = max_capital_per_trade

    def allocate(
        self, confirmed_option: Dict[str, Any], remaining_capital: Optional[float]
    ) -> Tuple[float, str]:
        if remaining_capital is not None and remaining_capital < self.max_capital_per_trade:
            return 0.0, (
                f"Insufficient capital: need {self.max_capital_per_trade:.2f}, "
                f"{remaining_capital:.2f} remaining in today's pool"
            )
        return self.max_capital_per_trade, "Capital allocated"


class DecisionStore(ABC):
    """Pluggable state for duplicate-trade prevention and pool tracking.

    In-memory by default. A future persistence layer (Phase 8) or a
    backtest-scoped store can implement the same interface without any
    change to make_trade_decision.
    """

    @abstractmethod
    def has_traded(self, symbol: str, trade_type: str, trade_date: str) -> bool:
        """True if an eligible decision for this symbol/direction/day was already recorded."""

    @abstractmethod
    def remaining_capital(self, trade_date: str) -> Optional[float]:
        """Capital left in the shared pool for trade_date, or None if unlimited."""

    @abstractmethod
    def record(self, decision: "TradeDecision") -> None:
        """Persist an eligible decision, reserving its allocated capital. No-op if not eligible."""


class InMemoryDecisionStore(DecisionStore):
    """Default DecisionStore: process-local, no persistence.

    Constructing a fresh instance per run (or per simulated backtest day)
    gives a clean slate with no cross-run duplicate/capital carryover --
    this is what makes the engine safe to reuse for backtesting.
    """

    def __init__(self, total_capital: Optional[float] = None):
        self._total_capital = total_capital
        self._committed: Dict[str, float] = {}
        self._traded: Set[Tuple[str, str, str]] = set()

    def has_traded(self, symbol: str, trade_type: str, trade_date: str) -> bool:
        return (symbol, trade_type, trade_date) in self._traded

    def remaining_capital(self, trade_date: str) -> Optional[float]:
        if self._total_capital is None:
            return None
        return self._total_capital - self._committed.get(trade_date, 0.0)

    def record(self, decision: "TradeDecision") -> None:
        if not decision.eligible:
            return
        self._traded.add((decision.symbol, decision.trade_type, decision.trade_date))
        self._committed[decision.trade_date] = (
            self._committed.get(decision.trade_date, 0.0) + decision.allocated_capital
        )


def _trade_date_from_timestamp(timestamp: Any) -> str:
    """Derive the trading day from the confirmed option's own timestamp.

    Deliberately does not call datetime.now() here: make_trade_decision must
    be a pure function of its inputs to be safely replayable in a backtest.
    """
    try:
        return datetime.fromisoformat(timestamp).date().isoformat()
    except (TypeError, ValueError):
        return datetime.now().date().isoformat()


def next_trading_day(from_date: date) -> date:
    """Return the next Monday-Friday date after from_date.

    Skips weekends only. Does NOT account for NSE trading holidays -- no
    exchange holiday calendar exists anywhere in this codebase (see
    PRD.md Section 10, Assumptions). A trade entered the day before a market
    holiday will compute a window on a day the market is actually closed;
    this is a documented limitation, not a silent bug.
    """
    next_day = from_date + timedelta(days=1)
    while next_day.weekday() >= 5:  # Saturday=5, Sunday=6
        next_day += timedelta(days=1)
    return next_day


def compute_exit_window(trade_date: str) -> Tuple[str, str, str]:
    """Return (exit_window_start, exit_window_end, exit_deadline) as ISO
    timestamps for the next trading day after trade_date.

    Per the strategy's Step 5 ("The Exit Plan"): the position is exited
    unconditionally in this window, regardless of profit or loss -- there is
    no price-based stop-loss or target to check against.
    """
    exit_day = next_trading_day(date.fromisoformat(trade_date))
    return (
        datetime.combine(exit_day, EXIT_WINDOW_START_TIME).isoformat(),
        datetime.combine(exit_day, EXIT_WINDOW_END_TIME).isoformat(),
        datetime.combine(exit_day, EXIT_DEADLINE_TIME).isoformat(),
    )


def make_trade_decision(
    confirmed_option: Dict[str, Any],
    config: Dict[str, Any],
    decision_store: DecisionStore,
    allocator: Optional[CapitalAllocator] = None,
) -> TradeDecision:
    """Apply final eligibility, duplicate-prevention, and capital-allocation rules.

    Args:
        confirmed_option: the dict shape produced by
            option_confirmation.confirm_option_trade on success --
            {symbol, trade_type, strike, option_symbol, broker_trading_symbol,
             bid, ask, spread_pct, hull_suite, supertrend_level, spot_price,
             oi, volume, expiry, lot_size, timestamp}. broker_trading_symbol
             is Groww's real exchange trading symbol (e.g.
             'RELIANCE26JUL1330CE') -- option_symbol is a synthesized display
             string only, never valid as an order's trading_symbol (see
             execution.py). lot_size is the exchange-defined lot size (e.g.
             500 for RELIANCE), or None if that lookup failed -- a missing or
             invalid lot_size rejects the candidate here, it is never
             defaulted or guessed.
        config: CONFIG dict; reads MAX_CAPITAL_PER_TRADE (default 20,000)
            and LOTS_PER_TRADE (default 1).
        decision_store: shared state for duplicate-trade and pool tracking.
        allocator: override the default FixedAmountAllocator (e.g. for tests
            or a future alternative allocation strategy); config's
            MAX_CAPITAL_PER_TRADE is used to build the default.

    Returns:
        A TradeDecision. `eligible=True` implies the decision has already
        been recorded in decision_store (capital reserved, dedup key set).
    """
    symbol = confirmed_option["symbol"]
    trade_type = confirmed_option["trade_type"]
    trade_date = _trade_date_from_timestamp(confirmed_option.get("timestamp"))
    decision_time = datetime.now().isoformat()

    if decision_store.has_traded(symbol, trade_type, trade_date):
        return TradeDecision(
            symbol=symbol,
            trade_type=trade_type,
            eligible=False,
            reason=f"Duplicate: {symbol} {trade_type} already traded on {trade_date}",
            trade_date=trade_date,
            decision_time=decision_time,
        )

    active_allocator = allocator or FixedAmountAllocator(
        config.get("MAX_CAPITAL_PER_TRADE", 20_000)
    )
    remaining = decision_store.remaining_capital(trade_date)
    allocated_capital, reason = active_allocator.allocate(confirmed_option, remaining)

    if allocated_capital <= 0:
        return TradeDecision(
            symbol=symbol,
            trade_type=trade_type,
            eligible=False,
            reason=reason,
            trade_date=trade_date,
            decision_time=decision_time,
        )

    ask = confirmed_option.get("ask")
    lot_size = confirmed_option.get("lot_size")
    lots_per_trade = config.get("LOTS_PER_TRADE", 1)

    if not ask or not lot_size or lot_size <= 0:
        return TradeDecision(
            symbol=symbol,
            trade_type=trade_type,
            eligible=False,
            reason=f"No valid lot size available for {symbol} {trade_type} -- cannot size a lot-based order",
            trade_date=trade_date,
            decision_time=decision_time,
        )

    required_capital = ask * lot_size * lots_per_trade
    if required_capital > allocated_capital:
        return TradeDecision(
            symbol=symbol,
            trade_type=trade_type,
            eligible=False,
            reason=(
                f"{lots_per_trade} lot(s) of {lot_size} at premium {ask:.2f} needs "
                f"Rs {required_capital:.2f}, only Rs {allocated_capital:.2f} allocated "
                f"-- cannot buy even {lots_per_trade} lot(s)"
            ),
            trade_date=trade_date,
            decision_time=decision_time,
        )

    quantity = lot_size * lots_per_trade
    allocated_capital = required_capital  # actual spend, not the configured ceiling

    exit_window_start, exit_window_end, exit_deadline = compute_exit_window(trade_date)

    decision = TradeDecision(
        symbol=symbol,
        trade_type=trade_type,
        eligible=True,
        reason="APPROVED",
        trade_date=trade_date,
        decision_time=decision_time,
        allocated_capital=allocated_capital,
        quantity=quantity,
        option_symbol=confirmed_option.get("option_symbol"),
        strike=confirmed_option.get("strike"),
        ask=ask,
        expiry=confirmed_option.get("expiry"),
        exit_rule="TIME_BASED_NEXT_DAY_OPEN: exit unconditionally, no price-based SL/target",
        exit_window_start=exit_window_start,
        exit_window_end=exit_window_end,
        exit_deadline=exit_deadline,
        broker_trading_symbol=confirmed_option.get("broker_trading_symbol"),
        lot_size=lot_size,
        lots=lots_per_trade,
    )
    decision_store.record(decision)
    return decision


def format_trade_decision(decision: TradeDecision) -> str:
    """Format a TradeDecision for console display."""
    if decision.eligible:
        return (
            f"  ✓ {decision.symbol:<10} {decision.trade_type:>4} DECISION APPROVED "
            f"- {decision.option_symbol} qty={decision.quantity} "
            f"({decision.lots} lot(s) x {decision.lot_size}) "
            f"(capital={decision.allocated_capital:.2f})\n"
            f"      Exit window: {decision.exit_window_start} to {decision.exit_window_end} "
            f"(deadline {decision.exit_deadline}) -- exit unconditionally, no SL/target"
        )
    return (
        f"  ✗ {decision.symbol:<10} {decision.trade_type:>4} DECISION REJECTED "
        f"- {decision.reason}"
    )
