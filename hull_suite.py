"""Canonical Hull Moving Average implementation for Phase 4."""

from math import sqrt
from typing import List, Optional


def calculate_wma(values: List[float], period: int) -> Optional[float]:
    """Return the weighted moving average of the final ``period`` values."""
    if period <= 0 or len(values) < period:
        return None
    recent = values[-period:]
    weights = range(1, period + 1)
    return sum(value * weight for value, weight in zip(recent, weights)) / sum(weights)


def _sqrt_period(length: int) -> int:
    """Use the conventional nearest integer period for sqrt(length)."""
    return max(1, round(sqrt(length)))


def calculate_hull_suite(closes: List[float], length: int = 32) -> Optional[float]:
    """Return the canonical HMA(length) for ordered close prices.

    HMA(n) = WMA(2 * WMA(n / 2) - WMA(n), sqrt(n)).  The final WMA needs a
    sequence of raw Hull values, so a 32-period HMA requires 37 candles when
    sqrt(32) is rounded to 6.
    """
    if length < 2:
        return None
    half_period = length // 2
    sqrt_period = _sqrt_period(length)
    if len(closes) < length + sqrt_period - 1:
        return None

    raw_hull_values: List[float] = []
    for end in range(length, len(closes) + 1):
        window = closes[:end]
        fast = calculate_wma(window, half_period)
        slow = calculate_wma(window, length)
        if fast is None or slow is None:  # Defensive; lengths were checked above.
            return None
        raw_hull_values.append(2 * fast - slow)

    return calculate_wma(raw_hull_values, sqrt_period)


def calculate_hull_suite_from_history(
    closes: List[float], length: int = 32, keep_history: bool = False
) -> Optional[float]:
    """Backward-compatible alias for the canonical batch calculation.

    ``keep_history`` is retained only for callers of the former API; history is
    already represented by ``closes`` and requires no separate mode.
    """
    del keep_history
    return calculate_hull_suite(closes, length)


class HullSuiteCalculator:
    """Streaming canonical HMA calculator."""

    def __init__(self, length: int = 32):
        self.length = length
        self.closes_history: List[float] = []

    def update(self, close_price: float) -> Optional[float]:
        self.closes_history.append(close_price)
        return calculate_hull_suite(self.closes_history, self.length)

    def reset(self) -> None:
        self.closes_history.clear()
