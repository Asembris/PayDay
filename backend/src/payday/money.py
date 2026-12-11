"""Deterministic financial arithmetic.

All amounts are ``decimal.Decimal`` evaluated in a fixed, local context; floats are rejected.
On-chain amounts are integers in base units; conversion is exact.
"""

from __future__ import annotations

from decimal import ROUND_DOWN, ROUND_HALF_EVEN, Context, Decimal, localcontext

PRECISION = 38
USD_QUANT = Decimal("0.01")


def money_context() -> Context:
    return Context(prec=PRECISION, rounding=ROUND_HALF_EVEN)


def to_decimal(value: Decimal | int | str) -> Decimal:
    if isinstance(value, float):
        raise TypeError("floats are not allowed in financial calculations; pass str or Decimal")
    if isinstance(value, bool):
        raise TypeError("bool is not a number")
    d = Decimal(value)
    if not d.is_finite():
        raise ValueError(f"non-finite amount: {value!r}")
    return d


def from_base_units(raw: int, decimals: int) -> Decimal:
    if decimals < 0:
        raise ValueError("decimals must be >= 0")
    with localcontext(money_context()):
        return Decimal(raw).scaleb(-decimals)


def to_base_units(amount: Decimal | int | str, decimals: int) -> int:
    """Convert UI units to base units, rounding *down* so we never overstate a balance."""
    d = to_decimal(amount)
    with localcontext(money_context()):
        scaled = d.scaleb(decimals).quantize(Decimal(1), rounding=ROUND_DOWN)
    return int(scaled)


def mul(a: Decimal | int | str, b: Decimal | int | str) -> Decimal:
    with localcontext(money_context()):
        return to_decimal(a) * to_decimal(b)


def div(a: Decimal | int | str, b: Decimal | int | str) -> Decimal:
    divisor = to_decimal(b)
    if divisor == 0:
        raise ZeroDivisionError("division by zero in financial calculation")
    with localcontext(money_context()):
        return to_decimal(a) / divisor


def usd(amount: Decimal | int | str) -> Decimal:
    """Round to cents (banker's rounding) for presentation only."""
    with localcontext(money_context()):
        return to_decimal(amount).quantize(USD_QUANT, rounding=ROUND_HALF_EVEN)


def bps(numerator: Decimal | int | str, denominator: Decimal | int | str) -> Decimal:
    return mul(div(numerator, denominator), 10_000)
