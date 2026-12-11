from decimal import Decimal

import pytest

from payday.money import bps, div, from_base_units, mul, to_base_units, to_decimal, usd


def test_floats_are_rejected() -> None:
    with pytest.raises(TypeError):
        to_decimal(0.1)  # type: ignore[arg-type]


def test_non_finite_rejected() -> None:
    with pytest.raises(ValueError):
        to_decimal("NaN")


def test_base_unit_round_trip_is_exact() -> None:
    raw = 210150608912257987
    ui = from_base_units(raw, 9)
    assert ui == Decimal("210150608.912257987")
    assert to_base_units(ui, 9) == raw


def test_to_base_units_rounds_down_never_overstates() -> None:
    assert to_base_units("1.0000009", 6) == 1_000_000
    assert to_base_units("0.0000001", 6) == 0


def test_division_by_zero_is_explicit() -> None:
    with pytest.raises(ZeroDivisionError):
        div(1, 0)


def test_usd_uses_bankers_rounding() -> None:
    assert usd("2.345") == Decimal("2.34")
    assert usd("2.355") == Decimal("2.36")


def test_deterministic_arithmetic() -> None:
    assert mul("0.1", "3") == Decimal("0.3")
    assert bps("2827.801435757", "3102.565276948").quantize(Decimal("0.01")) == Decimal("9114.40")
