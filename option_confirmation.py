"""Phase 4 option confirmation, restricted to the BTST strategy rules."""

from datetime import datetime, timedelta
import logging
from typing import Any, Callable, Dict, List, Optional, Tuple, TypedDict

from hull_suite import calculate_hull_suite
from supertrend import calculate_supertrend


LOGGER = logging.getLogger(__name__)


class Phase4Handoff(TypedDict):
    """The complete Phase 3 -> Phase 4 contract; candles are oldest first."""

    symbol: str
    trade_type: str
    spot_price: float
    closes_5min: List[float]
    highs_5min: List[float]
    lows_5min: List[float]


def build_phase4_handoff(
    symbol: str,
    trade_type: str,
    spot_price: float,
    closes_5min: List[float],
    highs_5min: List[float],
    lows_5min: List[float],
) -> Optional[Phase4Handoff]:
    """Validate and create the real payload that main.py will later pass on."""
    if not symbol or trade_type not in {"CALL", "PUT"} or _as_positive_float(spot_price) is None:
        return None
    if not _valid_ohlc_arrays(closes_5min, highs_5min, lows_5min):
        return None
    return {
        "symbol": symbol,
        "trade_type": trade_type,
        "spot_price": float(spot_price),
        "closes_5min": closes_5min,
        "highs_5min": highs_5min,
        "lows_5min": lows_5min,
    }


def get_next_weekly_expiry(today: Optional[datetime] = None) -> str:
    """Return the active/next Thursday expiry as YYYY-MM-DD."""
    current = today or datetime.now()
    return (current + timedelta(days=(3 - current.weekday()) % 7)).strftime("%Y-%m-%d")


def _as_positive_float(value: Any) -> Optional[float]:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result > 0 else None


def _valid_ohlc_arrays(closes: List[float], highs: List[float], lows: List[float]) -> bool:
    if not closes or len(closes) != len(highs) or len(closes) != len(lows):
        return False
    try:
        return all(float(high) >= float(low) > 0 and float(close) > 0 for high, low, close in zip(highs, lows, closes))
    except (TypeError, ValueError):
        return False


def validate_option_chain(option_chain: Any) -> Tuple[bool, str]:
    """Validate the response contract required before Phase 4 processes it."""
    if not isinstance(option_chain, dict):
        return False, "Option chain response is not a dictionary"
    if _as_positive_float(option_chain.get("underlying_ltp")) is None:
        return False, "Option chain has no valid underlying_ltp"
    if not isinstance(option_chain.get("strikes"), dict) or not option_chain["strikes"]:
        return False, "Option chain has no strikes"
    return True, "Option chain valid"


def get_option_chain_for_symbol(
    client: Any, underlying: str, expiry_date: Optional[str] = None
) -> Optional[Dict]:
    """Fetch one option chain; callers handle the returned failure reason."""
    try:
        return client.get_option_chain(
            exchange="NSE", underlying=underlying, expiry_date=expiry_date or get_next_weekly_expiry()
        )
    except Exception as error:
        LOGGER.warning("Option-chain fetch failed for %s: %s", underlying, error)
        return None


def validate_spread(
    bid_price: Any, ask_price: Any, max_spread_pct: float = 2.0
) -> Tuple[bool, str]:
    """Accept only a positive, ordered bid/ask whose spread is strictly below the limit."""
    bid = _as_positive_float(bid_price)
    ask = _as_positive_float(ask_price)
    if bid is None or ask is None:
        return False, "Bid and ask must be positive numeric prices"
    if ask <= bid:
        return False, "Ask must be greater than bid"
    if max_spread_pct <= 0:
        return False, "Maximum spread must be positive"
    spread_pct = (ask - bid) / bid * 100
    if spread_pct >= max_spread_pct:
        return False, f"Spread {spread_pct:.2f}% meets or exceeds max {max_spread_pct}%"
    return True, f"Spread {spread_pct:.2f}% OK"


def select_near_itm_strikes(
    option_chain: Dict, spot_price: float, trade_type: str, max_distance_pct: float = 2.0
) -> List[Dict]:
    """Return valid near-ITM strikes, sorted by tightest valid bid/ask spread."""
    if trade_type not in {"CALL", "PUT"} or spot_price <= 0 or max_distance_pct <= 0:
        return []
    if not isinstance(option_chain, dict) or not isinstance(option_chain.get("strikes"), dict):
        return []

    option_type = "CE" if trade_type == "CALL" else "PE"
    candidates: List[Dict] = []
    for strike_key, strike_data in option_chain["strikes"].items():
        try:
            strike = float(strike_key)
        except (TypeError, ValueError):
            continue
        is_itm = strike < spot_price if trade_type == "CALL" else strike > spot_price
        distance = abs(strike - spot_price) / spot_price * 100
        if not is_itm or distance > max_distance_pct or not isinstance(strike_data, dict):
            continue
        quote = strike_data.get(option_type)
        if not isinstance(quote, dict):
            continue
        bid = _as_positive_float(quote.get("bidPrice"))
        ask = _as_positive_float(quote.get("askPrice"))
        valid_spread, _ = validate_spread(bid, ask, max_spread_pct=float("inf"))
        if not valid_spread:
            continue
        assert bid is not None and ask is not None
        candidates.append({
            "strike": strike,
            "type": option_type,
            "bid": bid,
            "ask": ask,
            "bid_qty": _as_positive_float(quote.get("bidQuantity")) or 0.0,
            "ask_qty": _as_positive_float(quote.get("askQuantity")) or 0.0,
            "oi": _as_positive_float(quote.get("openInterest")) or 0.0,
            "volume": _as_positive_float(quote.get("volume")) or 0.0,
            "ltp": _as_positive_float(quote.get("lastPrice")) or 0.0,
            "spread_pct": (ask - bid) / bid * 100,
            "distance_pct": distance,
            # Groww's real exchange trading symbol (e.g. 'RELIANCE26JUL1330CE'),
            # distinct from this module's own synthesized display string below
            # (option_symbol, e.g. 'RELIANCE-28JUL2026-1330CE'). Only this field
            # is valid to pass as place_order's trading_symbol -- see
            # execution.py, which never uses option_symbol for that purpose.
            "trading_symbol": quote.get("trading_symbol"),
        })
    return sorted(candidates, key=lambda candidate: candidate["spread_pct"])


def validate_option_with_indicators(
    spot_price: float, hull_suite: float, supertrend_level: float, trade_type: str
) -> Tuple[bool, str]:
    """Apply the BTST Phase 4 directional alignment rule, without extra signals."""
    if trade_type == "CALL":
        valid = spot_price > hull_suite and spot_price > supertrend_level
        return valid, "CALL alignment confirmed" if valid else "CALL indicator alignment failed"
    if trade_type == "PUT":
        valid = spot_price < hull_suite and spot_price < supertrend_level
        return valid, "PUT alignment confirmed" if valid else "PUT indicator alignment failed"
    return False, f"Unknown trade type: {trade_type}"


def confirm_option_trade(
    client: Any,
    symbol: str,
    trade_type: str,
    spot_price: float,
    closes_5min: List[float],
    highs_5min: List[float],
    lows_5min: List[float],
    config: Dict,
    as_of: Optional[datetime] = None,
    chain_fetcher: Optional[Callable[[Any, str, str], Optional[Dict]]] = None,
) -> Tuple[bool, str, Optional[Dict]]:
    """Execute only the Phase 4 BTST confirmation rules for one handoff payload.

    Args:
        as_of: simulate "now" as this datetime instead of the wall clock --
            used by the backtesting engine to replay a past trading day, so
            the weekly-expiry calculation and the result's timestamp reflect
            the simulated day rather than the real one.
        chain_fetcher: override for how the option chain is obtained, called
            as chain_fetcher(client, symbol, expiry_date). Defaults to the
            live get_option_chain_for_symbol. The backtesting engine injects
            a historical reconstruction (backtest_data.get_historical_option_snapshot)
            here instead -- this is the only seam needed to replay this
            function against a past date, since get_option_chain itself has
            no historical mode.
    """
    handoff = build_phase4_handoff(symbol, trade_type, spot_price, closes_5min, highs_5min, lows_5min)
    if handoff is None:
        return False, "Invalid Phase 3 to Phase 4 handoff payload", None

    hull = calculate_hull_suite(handoff["closes_5min"], config.get("HULL_SUITE_LENGTH", 32))
    if hull is None:
        return False, "Insufficient data for Hull Suite calculation", None
    supertrend, level = calculate_supertrend(
        handoff["highs_5min"], handoff["lows_5min"], handoff["closes_5min"],
        config.get("SUPERTREND_PERIOD", 10), config.get("SUPERTREND_MULTIPLIER", 3.0),
    )
    if supertrend is None or level is None:
        return False, "Insufficient data for SuperTrend calculation", None

    expiry = get_next_weekly_expiry(as_of)
    fetch_chain = chain_fetcher or get_option_chain_for_symbol
    chain = fetch_chain(client, symbol, expiry)
    valid_chain, chain_message = validate_option_chain(chain)
    if not valid_chain:
        LOGGER.warning("Phase 4 rejected %s %s: %s", symbol, trade_type, chain_message)
        return False, chain_message, None
    assert chain is not None
    chain_spot = float(chain["underlying_ltp"])
    strikes = select_near_itm_strikes(chain, chain_spot, trade_type, config.get("NEAR_ITM_DISTANCE_PCT", 2.0))
    for strike in strikes:
        spread_valid, _ = validate_spread(strike["bid"], strike["ask"], config.get("MAX_SPREAD_PERCENT", 2.0))
        if not spread_valid:
            continue
        if strike["oi"] < config.get("MIN_OPEN_INTEREST", 100):
            continue
        if strike["volume"] < config.get("MIN_VOLUME_LOTS", 50):
            continue
        indicator_valid, message = validate_option_with_indicators(chain_spot, hull, level, trade_type)
        if not indicator_valid:
            LOGGER.info("Phase 4 rejected %s %s: %s", symbol, trade_type, message)
            return False, message, None
        expiry_display = datetime.strptime(expiry, "%Y-%m-%d").strftime("%d%b%Y").upper()
        return True, "CONFIRMED", {
            "symbol": symbol, "trade_type": trade_type, "strike": strike["strike"],
            "option_symbol": f"{symbol}-{expiry_display}-{int(strike['strike'])}{strike['type']}",
            "broker_trading_symbol": strike.get("trading_symbol"),
            "bid": strike["bid"], "ask": strike["ask"], "spread_pct": strike["spread_pct"],
            "hull_suite": hull, "supertrend_level": level, "spot_price": chain_spot,
            "oi": strike["oi"], "volume": strike["volume"], "expiry": expiry_display,
            "timestamp": (as_of or datetime.now()).isoformat(),
        }
    message = f"No {trade_type} strikes pass spread, OI, and volume validation"
    LOGGER.info("Phase 4 rejected %s %s: %s", symbol, trade_type, message)
    return False, message, None


def format_confirmed_option(option: Dict) -> str:
    """Format either a confirmed CALL or PUT consistently."""
    alignment = "BULLISH (Price > Both)" if option["trade_type"] == "CALL" else "BEARISH (Price < Both)"
    return (
        f"\n{'=' * 70}\nCONFIRMED OPTION TRADE\n{'=' * 70}\n"
        f"Symbol:         {option['symbol']} ({option['trade_type']})\n"
        f"Option:         {option['option_symbol']}\nStrike:         {option['strike']:.0f}\n"
        f"Current Price:  {option['spot_price']:.2f}\nBid/Ask:        {option['bid']:.2f} / {option['ask']:.2f}\n"
        f"Spread:         {option['spread_pct']:.2f}%\nOpen Interest:  {option['oi']:.0f}\n"
        f"Volume:         {option['volume']:.0f}\n\nTechnical Indicators:\n"
        f"  Hull Suite (32):        {option['hull_suite']:.2f}\n"
        f"  SuperTrend Level:       {option['supertrend_level']:.2f}\n"
        f"  Alignment:              {alignment}\n\nExpiry:         {option['expiry']}\n"
        f"Timestamp:      {option['timestamp']}\n{'=' * 70}\n"
    )
