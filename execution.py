"""Execution Engine for BTST Sniper strategy (Phase 7) -- dry-run only.

Given an approved TradeDecision from Phase 5, builds the exact order
payload that would be sent to GrowwAPI.place_order and logs it. This
version never calls place_order -- DRY_RUN=True (the default, and the only
mode exercised by this module's tests) is required. Setting
config['DRY_RUN'] = False is written through so the live code path exists,
but flipping it is a deliberate, separate decision for later -- not part of
this build, and not something this module's own tests exercise against a
real account.

Why PRODUCT_NRML, not PRODUCT_MIS: MIS is Groww's intraday-margin product
and auto-squares-off the position before market close the same day. BTST
Sniper's entire premise is holding a position overnight into the next
trading day's 09:15-09:18 exit window (trade_decision.py) -- an MIS order
would silently defeat the strategy by forcing an unwanted same-day
square-off. NRML (carry-forward) is required for any F&O position meant to
survive past today's close.

Note on trading_symbol: every order built here uses
TradeDecision.broker_trading_symbol -- Groww's real exchange trading symbol
(e.g. 'RELIANCE26JUL1330CE') -- never option_symbol, which is
option_confirmation.py's own synthesized display string
('RELIANCE-28JUL2026-1330CE') and is not a valid trading_symbol for
place_order. A decision with no broker_trading_symbol (e.g. one produced by
a backtest replay, which has no live trading_symbol to capture) cannot be
executed here; build_entry_order raises rather than guessing.

PendingExitStore persists just enough state (contract, quantity, exit
window/deadline, entry order id) to survive a process restart between the
entry day and the next morning's scheduled exit run. It is deliberately not
a full audit database -- that is a separate, later persistence phase (see
ROADMAP.md) -- it keeps only what an overnight scheduler run needs.
"""

from datetime import datetime
import json
import os
from typing import Any, Dict, List, Optional

from growwapi import GrowwAPI
from trade_decision import TradeDecision

DEFAULT_ORDER_TYPE = GrowwAPI.ORDER_TYPE_MARKET
DEFAULT_PRODUCT = GrowwAPI.PRODUCT_NRML
DEFAULT_VALIDITY = GrowwAPI.VALIDITY_DAY
DEFAULT_PENDING_EXIT_STORE_PATH = "pending_exits.json"


def build_entry_order(decision: TradeDecision, config: Dict[str, Any]) -> Dict[str, Any]:
    """Build the place_order payload for an approved TradeDecision's entry (BUY).

    Pure function -- no client, no side effects, no network call. Raises
    ValueError for a decision that is not eligible, or that has no
    broker_trading_symbol (this engine will not build or log an order under
    a fabricated symbol).
    """
    if not decision.eligible:
        raise ValueError(f"Cannot build an entry order for an ineligible decision: {decision.reason}")
    if not decision.broker_trading_symbol:
        raise ValueError(
            f"{decision.symbol} {decision.trade_type}: no broker_trading_symbol on this "
            "decision -- refusing to build an order under a fabricated symbol"
        )
    return {
        "validity": config.get("ORDER_VALIDITY", DEFAULT_VALIDITY),
        "exchange": GrowwAPI.EXCHANGE_NSE,
        "order_type": config.get("ORDER_TYPE", DEFAULT_ORDER_TYPE),
        "product": config.get("ORDER_PRODUCT", DEFAULT_PRODUCT),
        "quantity": decision.quantity,
        "segment": GrowwAPI.SEGMENT_FNO,
        "trading_symbol": decision.broker_trading_symbol,
        "transaction_type": GrowwAPI.TRANSACTION_TYPE_BUY,
    }


def build_exit_order(decision: TradeDecision, config: Dict[str, Any]) -> Dict[str, Any]:
    """Build the place_order payload for a TradeDecision's mandatory exit (SELL)."""
    order = build_entry_order(decision, config)
    order["transaction_type"] = GrowwAPI.TRANSACTION_TYPE_SELL
    return order


def execute_entry(client: Any, decision: TradeDecision, config: Dict[str, Any]) -> Dict[str, Any]:
    """Place (or, in dry-run, log) the entry order for an approved decision.

    config['DRY_RUN'] defaults to True. When True, the built order is
    printed and returned without ever calling client.place_order.
    """
    order = build_entry_order(decision, config)
    if config.get("DRY_RUN", True):
        print(f"[DRY RUN] Would place ENTRY order: {order}")
        return {"dry_run": True, "order": order}
    response = client.place_order(**order)
    print(f"[LIVE] Placed ENTRY order: {order} -> {response}")
    return {"dry_run": False, "order": order, "response": response}


def execute_exit(client: Any, decision: TradeDecision, config: Dict[str, Any]) -> Dict[str, Any]:
    """Place (or, in dry-run, log) the mandatory exit order for a decision."""
    order = build_exit_order(decision, config)
    if config.get("DRY_RUN", True):
        print(f"[DRY RUN] Would place EXIT order: {order}")
        return {"dry_run": True, "order": order}
    response = client.place_order(**order)
    print(f"[LIVE] Placed EXIT order: {order} -> {response}")
    return {"dry_run": False, "order": order, "response": response}


class PendingExitStore:
    """JSON-file-backed record of entries awaiting their exit-window trigger.

    See module docstring for why this exists and what it deliberately does
    not do (it is not a full audit trail).
    """

    def __init__(self, path: str = DEFAULT_PENDING_EXIT_STORE_PATH):
        self._path = path

    def _read_all(self) -> List[Dict[str, Any]]:
        if not os.path.exists(self._path):
            return []
        with open(self._path, "r", encoding="utf-8") as handle:
            try:
                return json.load(handle)
            except json.JSONDecodeError:
                return []

    def _write_all(self, records: List[Dict[str, Any]]) -> None:
        with open(self._path, "w", encoding="utf-8") as handle:
            json.dump(records, handle, indent=2)

    def add(self, decision: TradeDecision, entry_order_id: Optional[str] = None) -> None:
        """Record a pending exit for a just-entered decision."""
        records = self._read_all()
        records.append({
            "symbol": decision.symbol,
            "trade_type": decision.trade_type,
            "broker_trading_symbol": decision.broker_trading_symbol,
            "quantity": decision.quantity,
            "exit_window_start": decision.exit_window_start,
            "exit_window_end": decision.exit_window_end,
            "exit_deadline": decision.exit_deadline,
            "entry_order_id": entry_order_id,
        })
        self._write_all(records)

    def pending(self) -> List[Dict[str, Any]]:
        """All recorded entries still awaiting an exit."""
        return self._read_all()

    def remove(self, broker_trading_symbol: str) -> None:
        """Drop a record once its exit has been executed."""
        records = [r for r in self._read_all() if r.get("broker_trading_symbol") != broker_trading_symbol]
        self._write_all(records)


def run_pending_exits(
    client: Any,
    config: Dict[str, Any],
    store: Optional[PendingExitStore] = None,
    now: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    """Execute (or, in dry-run, log) every pending exit whose window has arrived.

    Meant to be invoked by an external scheduler (cron/scheduled task) each
    trading-day morning. An entry whose exit_window_start hasn't arrived yet
    is left untouched for a later run. An entry whose exit_deadline has
    already passed (e.g. the scheduler didn't run on time) is still
    executed -- "late is better than never," consistent with the strategy's
    own no-hope-trading rule -- but logged with a lateness warning.
    """
    active_store = store or PendingExitStore(config.get("PENDING_EXIT_STORE_PATH", DEFAULT_PENDING_EXIT_STORE_PATH))
    current_time = now or datetime.now()
    results = []
    for record in active_store.pending():
        window_start = datetime.fromisoformat(record["exit_window_start"])
        deadline = datetime.fromisoformat(record["exit_deadline"])
        if current_time < window_start:
            continue  # not due yet -- left for a later run

        decision = TradeDecision(
            symbol=record["symbol"],
            trade_type=record["trade_type"],
            eligible=True,
            reason="PENDING_EXIT",
            trade_date="",
            decision_time=current_time.isoformat(),
            quantity=record["quantity"],
            broker_trading_symbol=record["broker_trading_symbol"],
        )
        if current_time > deadline:
            print(
                f"[WARNING] Exiting {decision.symbol} {decision.trade_type} past its "
                f"{record['exit_deadline']} deadline (now {current_time.isoformat()})"
            )
        results.append(execute_exit(client, decision, config))
        active_store.remove(record["broker_trading_symbol"])
    return results
