"""Historical data helpers for the BTST Sniper backtesting engine.

Two problems the live pipeline never had to solve:

1. GrowwAPI.get_historical_candles enforces a duration cap per request that
   tightens at finer candle intervals (30 days at 1-5min, 90 days at
   10-30min, 180 days at hourly and above -- see
   https://groww.in/trade-api/docs/python-sdk/backtesting). A backtest over
   weeks/months needs to request in chunks and stitch the results together.
2. GrowwAPI.get_option_chain only returns a *live* current snapshot -- there
   is no historical-by-date option chain endpoint anywhere in the API
   (confirmed live, 2026-07-19). Reconstructing what a chain looked like on a
   past date instead uses get_contracts (to enumerate that expiry's strike
   symbols) plus get_historical_candles against each option contract's own
   FNO-segment symbol, which *does* have real historical OHLCV + open
   interest (also confirmed live).

Real historical bid/ask quotes do not exist anywhere in the API -- only
OHLC, volume, and open interest. get_historical_option_snapshot sets both
bidPrice and askPrice to (a negligible epsilon around) the same historical
close price rather than fabricating a real spread; per the approved
backtest design, the live spread gate is not meaningfully enforceable in
backtest mode and callers should not rely on it (see backtest.py). The tiny
ask-over-bid epsilon exists only so option_confirmation.validate_spread's
own strict "ask must be greater than bid" precondition doesn't reject every
reconstructed strike outright -- a real bug found via a first backtest run
that silently produced zero trades regardless of OI/volume.
"""

from datetime import datetime, timedelta
import re
from typing import Any, Dict, List, Optional, Tuple

from growwapi import GrowwAPI

from trade_decision import EXIT_WINDOW_END_TIME

# Per-request duration caps enforced by the Groww historical-candle API.
_MAX_DAYS_PER_REQUEST = {
    GrowwAPI.CANDLE_INTERVAL_MIN_1: 30,
    GrowwAPI.CANDLE_INTERVAL_MIN_2: 30,
    GrowwAPI.CANDLE_INTERVAL_MIN_3: 30,
    GrowwAPI.CANDLE_INTERVAL_MIN_5: 30,
    GrowwAPI.CANDLE_INTERVAL_MIN_10: 90,
    GrowwAPI.CANDLE_INTERVAL_MIN_15: 90,
    GrowwAPI.CANDLE_INTERVAL_MIN_30: 90,
    GrowwAPI.CANDLE_INTERVAL_HOUR_1: 180,
    GrowwAPI.CANDLE_INTERVAL_HOUR_4: 180,
    GrowwAPI.CANDLE_INTERVAL_DAY: 180,
    GrowwAPI.CANDLE_INTERVAL_WEEK: 180,
    GrowwAPI.CANDLE_INTERVAL_MONTH: 180,
}
_DEFAULT_MAX_DAYS = 30  # Safest fallback for an unrecognized interval.

_DATETIME_FORMAT = "%Y-%m-%d %H:%M:%S"

# EXCHANGE-UNDERLYING-DDMonYY-STRIKE-CE/PE, e.g. "NSE-RELIANCE-28Jul26-1330-CE".
# Deliberately excludes "...-FUT" (futures contracts, no strike/option type).
_CONTRACT_STRIKE_RE = re.compile(
    r"^NSE-[A-Z0-9&]+-\d{1,2}[A-Za-z]{3}\d{2}-(\d+(?:\.\d+)?)-(CE|PE)$"
)


def fetch_historical_candles_chunked(
    client: Any,
    exchange: str,
    segment: str,
    groww_symbol: str,
    start_time: str,
    end_time: str,
    candle_interval: str,
) -> Dict[str, Any]:
    """Fetch historical candles across an arbitrarily long date range.

    Splits [start_time, end_time] ('%Y-%m-%d %H:%M:%S') into consecutive
    chunks that each respect the API's duration cap for candle_interval,
    calls get_historical_candles once per chunk, and concatenates the
    resulting candles in chronological order. Duplicate candles that can
    occur at chunk boundaries (same timestamp returned by two adjacent
    requests) are de-duplicated by timestamp.

    A chunk whose request raises is skipped (its candles are simply absent)
    -- consistent with this codebase's per-symbol failure isolation; a data
    gap for one contract must never abort the rest of a backtest run.

    Returns:
        {'candles': [...]} in the same shape as a single get_historical_candles
        response.
    """
    max_days = _MAX_DAYS_PER_REQUEST.get(candle_interval, _DEFAULT_MAX_DAYS)
    start_dt = datetime.strptime(start_time, _DATETIME_FORMAT)
    end_dt = datetime.strptime(end_time, _DATETIME_FORMAT)

    seen: Dict[Any, Any] = {}
    chunk_start = start_dt
    while chunk_start < end_dt:
        chunk_end = min(chunk_start + timedelta(days=max_days), end_dt)
        try:
            response = client.get_historical_candles(
                exchange=exchange,
                segment=segment,
                groww_symbol=groww_symbol,
                start_time=chunk_start.strftime(_DATETIME_FORMAT),
                end_time=chunk_end.strftime(_DATETIME_FORMAT),
                candle_interval=candle_interval,
            )
            candles = response.get("candles") if isinstance(response, dict) else None
            if isinstance(candles, list):
                for candle in candles:
                    key = candle[0] if isinstance(candle, (list, tuple)) and candle else id(candle)
                    seen[key] = candle
        except Exception:
            pass
        chunk_start = chunk_end

    return {"candles": list(seen.values())}


def _parse_contract_symbol(contract_symbol: str) -> Optional[Tuple[float, str]]:
    """Extract (strike, 'CE'/'PE') from a get_contracts symbol, or None."""
    match = _CONTRACT_STRIKE_RE.match(contract_symbol)
    if not match:
        return None
    strike_str, option_type = match.groups()
    try:
        return float(strike_str), option_type
    except ValueError:
        return None


def build_fno_contract_symbol(underlying: str, expiry: str, strike: float, option_type: str) -> str:
    """Build the get_contracts-style groww_symbol for a specific contract.

    Args:
        underlying: NSE F&O underlying symbol (e.g. 'RELIANCE').
        expiry: expiry date 'YYYY-MM-DD' (the same value get_next_expiry
            returns, not option_confirmation's separate 'DDMMMYYYY' display
            string).
        strike: strike price.
        option_type: 'CE' or 'PE'.

    Returns:
        e.g. 'NSE-RELIANCE-28Jul26-1330-CE', matching the exact format
        get_contracts returns (verified live, 2026-07-19).
    """
    expiry_str = datetime.strptime(expiry, "%Y-%m-%d").strftime("%d%b%y")
    strike_str = str(int(strike)) if float(strike).is_integer() else str(strike)
    return f"NSE-{underlying}-{expiry_str}-{strike_str}-{option_type}"


def get_historical_option_snapshot(
    client: Any,
    underlying: str,
    expiry: str,
    spot_price: float,
    as_of_date: str,
    config: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """Reconstruct an option-chain-shaped snapshot for a past date.

    Args:
        underlying: NSE F&O underlying symbol (e.g. 'RELIANCE').
        expiry: expiry date 'YYYY-MM-DD', as returned by get_next_expiry.
        spot_price: the underlying's historical spot price on as_of_date
            (from the same spot-validation replay that already fetched it --
            never re-derived here).
        as_of_date: 'YYYY-MM-DD' for the simulated trading day.
        config: CONFIG dict; reads NEAR_ITM_DISTANCE_PCT.

    Returns:
        A dict shaped like get_option_chain's live response
        ({'underlying_ltp', 'strikes': {strike: {'CE': {...}, 'PE': {...}}}}),
        built from get_contracts + per-contract historical FNO candles, or
        None if contracts/candles couldn't be resolved at all. 'bidPrice'
        and 'askPrice' are both the same historical close, offset by a
        negligible epsilon -- see module docstring for why a real spread
        can't be reconstructed and why the epsilon exists at all.
    """
    try:
        contracts = client.get_contracts(
            exchange=GrowwAPI.EXCHANGE_NSE, underlying_symbol=underlying, expiry_date=expiry
        )
    except Exception:
        return None
    contract_symbols = contracts.get("contracts") if isinstance(contracts, dict) else None
    if not isinstance(contract_symbols, list) or not contract_symbols:
        return None

    max_distance_pct = config.get("NEAR_ITM_DISTANCE_PCT", 2.0)
    session_start = f"{as_of_date} 09:15:00"
    session_end = f"{as_of_date} 15:20:00"

    strikes: Dict[str, Dict[str, Any]] = {}
    for contract_symbol in contract_symbols:
        parsed = _parse_contract_symbol(contract_symbol)
        if parsed is None:
            continue
        strike, option_type = parsed
        if spot_price <= 0:
            continue
        distance_pct = abs(strike - spot_price) / spot_price * 100
        if distance_pct > max_distance_pct:
            continue

        candle_data = fetch_historical_candles_chunked(
            client,
            exchange=GrowwAPI.EXCHANGE_NSE,
            segment=GrowwAPI.SEGMENT_FNO,
            groww_symbol=contract_symbol,
            start_time=session_start,
            end_time=session_end,
            candle_interval=GrowwAPI.CANDLE_INTERVAL_MIN_5,
        )
        candles = candle_data.get("candles") or []
        if not candles:
            continue
        last_candle = candles[-1]
        if not isinstance(last_candle, (list, tuple)) or len(last_candle) < 6:
            continue
        close, volume = last_candle[4], last_candle[5]
        open_interest = last_candle[6] if len(last_candle) > 6 else None
        if close is None:
            continue

        strike_key = str(int(strike)) if float(strike).is_integer() else str(strike)
        strikes.setdefault(strike_key, {})[option_type] = {
            "strike": strike,
            # validate_spread requires ask > bid strictly (a real live quote
            # never has bid == ask); a literal close/close pair would fail
            # that check before the spread *percentage* is ever considered,
            # silently zeroing every backtest trade regardless of OI/volume.
            # A negligible 0.01% synthetic gap keeps the spread gate a
            # practical no-op (well under any real MAX_SPREAD_PERCENT)
            # without fabricating a real spread number.
            "bidPrice": float(close),
            "askPrice": float(close) * 1.0001,
            "bidQuantity": 0,
            "askQuantity": 0,
            "openInterest": float(open_interest) if open_interest is not None else 0.0,
            "volume": float(volume) if volume is not None else 0.0,
            "lastPrice": float(close),
        }

    if not strikes:
        return None
    return {"underlying_ltp": spot_price, "strikes": strikes}


def get_historical_exit_price(
    client: Any,
    option_symbol_contract: str,
    exit_window_start: str,
    exit_deadline: str,
) -> Optional[Tuple[float, bool]]:
    """Fetch the exit-window close price for a confirmed option contract.

    Args:
        option_symbol_contract: the get_contracts-style groww_symbol for the
            traded contract (e.g. 'NSE-RELIANCE-28Jul26-1330-CE').
        exit_window_start: ISO timestamp, decision.exit_window_start (09:15).
        exit_deadline: ISO timestamp, decision.exit_deadline (09:20) -- the
            outer bound searched if no candle falls inside the 09:15-09:18
            window itself.

    Returns:
        (exit_price, approximated) where approximated is True if no candle
        existed inside the strict 09:15-09:18 window and the nearest candle
        up to the 09:20 deadline was used instead. None if no candle exists
        at all up to the deadline (e.g. contract stopped trading, data gap).
    """
    start_dt = datetime.fromisoformat(exit_window_start)
    deadline_dt = datetime.fromisoformat(exit_deadline)
    candle_data = fetch_historical_candles_chunked(
        client,
        exchange=GrowwAPI.EXCHANGE_NSE,
        segment=GrowwAPI.SEGMENT_FNO,
        groww_symbol=option_symbol_contract,
        start_time=start_dt.strftime(_DATETIME_FORMAT),
        end_time=deadline_dt.strftime(_DATETIME_FORMAT),
        candle_interval=GrowwAPI.CANDLE_INTERVAL_MIN_5,
    )
    candles: List[Any] = candle_data.get("candles") or []
    if not candles:
        return None

    strict_end = datetime.combine(start_dt.date(), EXIT_WINDOW_END_TIME)
    in_window = [
        c for c in candles
        if isinstance(c, (list, tuple)) and len(c) >= 5
        and start_dt <= datetime.fromisoformat(str(c[0])) <= strict_end
    ]
    if in_window:
        return float(in_window[-1][4]), False

    # Nothing landed inside the strict window; fall back to the nearest
    # available candle up to the hard deadline, flagged as approximated.
    valid = [c for c in candles if isinstance(c, (list, tuple)) and len(c) >= 5]
    if not valid:
        return None
    return float(valid[-1][4]), True
