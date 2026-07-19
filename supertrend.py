"""Canonical SuperTrend implementation for Phase 4."""

from typing import List, Optional, Tuple


def calculate_true_range(high: float, low: float, close_prev: float) -> float:
    """Return the True Range for one candle."""
    return max(high - low, abs(high - close_prev), abs(low - close_prev))


def _atr_series(
    highs: List[float], lows: List[float], closes: List[float], period: int
) -> List[Optional[float]]:
    """Return Wilder ATR values aligned to the input candle sequence."""
    atrs: List[Optional[float]] = [None] * len(closes)
    if period <= 0 or len(closes) < period:
        return atrs

    true_ranges = [highs[0] - lows[0]]
    for index in range(1, len(closes)):
        true_ranges.append(calculate_true_range(highs[index], lows[index], closes[index - 1]))

    atr = sum(true_ranges[:period]) / period
    atrs[period - 1] = atr
    for index in range(period, len(closes)):
        atr = ((atr * (period - 1)) + true_ranges[index]) / period
        atrs[index] = atr
    return atrs


def calculate_atr(
    highs: List[float], lows: List[float], closes: List[float], period: int = 10
) -> Optional[float]:
    """Return the latest canonical Wilder ATR."""
    if len(highs) != len(lows) or len(lows) != len(closes):
        return None
    atrs = _atr_series(highs, lows, closes, period)
    return atrs[-1] if atrs else None


def calculate_supertrend(
    highs: List[float],
    lows: List[float],
    closes: List[float],
    period: int = 10,
    multiplier: float = 3.0,
) -> Tuple[Optional[float], Optional[float]]:
    """Return the latest canonical SuperTrend value and its active band.

    The calculation uses per-candle HL2, Wilder ATR, carried forward final
    upper/lower bands, and prior SuperTrend state to determine direction.
    """
    if (
        period <= 0
        or multiplier <= 0
        or len(highs) != len(lows)
        or len(lows) != len(closes)
        or len(closes) < period
    ):
        return None, None

    atrs = _atr_series(highs, lows, closes, period)
    start = period - 1
    atr = atrs[start]
    if atr is None:
        return None, None

    hl2 = (highs[start] + lows[start]) / 2
    final_upper = hl2 + multiplier * atr
    final_lower = hl2 - multiplier * atr
    supertrend = final_upper

    for index in range(start + 1, len(closes)):
        atr = atrs[index]
        if atr is None:
            return None, None
        hl2 = (highs[index] + lows[index]) / 2
        basic_upper = hl2 + multiplier * atr
        basic_lower = hl2 - multiplier * atr
        previous_upper, previous_lower, previous_st = final_upper, final_lower, supertrend

        final_upper = (
            basic_upper
            if basic_upper < previous_upper or closes[index - 1] > previous_upper
            else previous_upper
        )
        final_lower = (
            basic_lower
            if basic_lower > previous_lower or closes[index - 1] < previous_lower
            else previous_lower
        )
        if previous_st == previous_upper:
            supertrend = final_upper if closes[index] <= final_upper else final_lower
        else:
            supertrend = final_lower if closes[index] >= final_lower else final_upper

    return supertrend, supertrend


class SuperTrendCalculator:
    """Streaming wrapper that uses the same canonical batch calculation."""

    def __init__(self, period: int = 10, multiplier: float = 3.0):
        self.period = period
        self.multiplier = multiplier
        self.highs_history: List[float] = []
        self.lows_history: List[float] = []
        self.closes_history: List[float] = []
        self.current_trend: Optional[str] = None

    def update(self, high: float, low: float, close: float) -> Tuple[Optional[float], Optional[float]]:
        self.highs_history.append(high)
        self.lows_history.append(low)
        self.closes_history.append(close)
        supertrend, level = calculate_supertrend(
            self.highs_history, self.lows_history, self.closes_history, self.period, self.multiplier
        )
        if supertrend is not None:
            self.current_trend = "UP" if close > supertrend else "DOWN"
        return supertrend, level

    def get_trend(self) -> Optional[str]:
        return self.current_trend

    def reset(self) -> None:
        self.highs_history.clear()
        self.lows_history.clear()
        self.closes_history.clear()
        self.current_trend = None
