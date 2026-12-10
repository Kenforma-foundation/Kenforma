"""A toleranced inch nominal carries its tolerance's places (#4489 Drawings LOW-1).

ASME Y14.5 §1.6 (inch): a toleranced value and its tolerance show the
same number of decimal places. When a converted tolerance is so small it
needs a fifth place to stay nonzero, the nominal gets the fifth place too.
"""
import pytest

from kenforma.drawing.annotation.tolerance import (
    BilateralTol, LimitTol, UnilateralTol,
)
from kenforma.drawing.annotation.units import DimUnits, format_length

INCH = DimUnits(primary='inch')
DUAL = DimUnits(primary='inch', secondary='mm')
MM = DimUnits(primary='mm')
IN3 = DimUnits(primary='inch', primary_precision=3)


@pytest.mark.parametrize('tol, golden', [
    (BilateralTol(0.002), '.39370 ±.00007'),
    (LimitTol(plus=0.002, minus=0.05), '.39370 +.00007 / -.00196'),
    (UnilateralTol(plus_only=0.001), '.39370 +.00003 / -.00000'),
])
def test_a_bumped_inch_tolerance_bumps_the_nominal(tol, golden):
    assert format_length(10.0, tol, INCH) == golden


def test_dual_bumps_only_the_inch_side():
    assert format_length(15.85, BilateralTol(0.002), DUAL) == (
        '.62402 ±.00007 [15.850 ±0.002]')


@pytest.mark.parametrize('tol, golden', [
    (BilateralTol(0.013), '.3937 ±.0005'),
    (None, '.3937'),
])
def test_an_unbumped_inch_value_keeps_four_places(tol, golden):
    assert format_length(10.0, tol, INCH) == golden


def test_millimetres_are_unchanged():
    assert format_length(10.0, BilateralTol(0.002), MM) == '10.000 ±0.002'


@pytest.mark.parametrize('tol, golden', [
    # #4505 LOW-1: an explicit 3 places with a 4-place tolerance prints
    # a 4-place nominal (Y14.5 §1.6; base printed .394 ±.0005).
    (BilateralTol(0.013), '.3937 ±.0005'),
    # #4505 LOW-2: untoleranced keeps the caller's precision.
    (None, '.394'),
])
def test_an_explicit_inch_precision(tol, golden):
    assert format_length(10.0, tol, IN3) == golden
