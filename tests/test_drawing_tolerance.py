"""
tests/test_drawing_tolerance.py
================================
Tests for ``kenforma.drawing.annotation.tolerance`` (Phase D2 Commit 1).

Three tolerance types, three concerns each:
1. Rendered suffix string is Y14.5-shaped.
2. Bounds arithmetic (upper/lower/width) is correct.
3. Construction rejects nonsensical input (negative magnitudes,
   conflicting unilateral arguments, etc.).
"""

from __future__ import annotations

import pytest

from kenforma.drawing.annotation import (
    Tolerance,
    LimitTol,
    BilateralTol,
    UnilateralTol,
    DEFAULT_TOLERANCE,
)


# ── LimitTol ──────────────────────────────────────────────────────────────────

class TestLimitTol:
    def test_render_symmetric(self):
        t = LimitTol(plus=0.005, minus=0.005)
        assert t.render_suffix(6.250) == '+0.005 / -0.005'

    def test_render_asymmetric(self):
        t = LimitTol(plus=0.010, minus=0.003)
        assert t.render_suffix(6.250) == '+0.010 / -0.003'

    def test_render_precision_setting(self):
        t = LimitTol(plus=0.0001, minus=0.0001)
        assert t.render_suffix(6.0, precision=4) == '+0.0001 / -0.0001'
        # Same tolerance at lower precision rounds to zero — by design.
        assert t.render_suffix(6.0, precision=2) == '+0.00 / -0.00'

    def test_upper_and_lower_bounds(self):
        t = LimitTol(plus=0.005, minus=0.003)
        assert t.upper_bound(6.250) == pytest.approx(6.255)
        assert t.lower_bound(6.250) == pytest.approx(6.247)

    def test_width_is_band_total(self):
        t = LimitTol(plus=0.005, minus=0.003)
        assert t.width() == pytest.approx(0.008)

    def test_zero_tolerance_is_legal(self):
        # An exact-value dimension — legal but unusual. Manufacturing
        # impossibility is a downstream concern, not the data model's.
        t = LimitTol(plus=0, minus=0)
        assert t.upper_bound(5) == 5
        assert t.lower_bound(5) == 5
        assert t.width() == 0

    def test_rejects_negative_plus(self):
        with pytest.raises(ValueError, match='plus must be'):
            LimitTol(plus=-0.005, minus=0.005)

    def test_rejects_negative_minus_with_helpful_message(self):
        # The error explicitly mentions magnitude convention — this is
        # the footgun documented in the module docstring.
        with pytest.raises(ValueError, match='magnitude'):
            LimitTol(plus=0.005, minus=-0.005)

    def test_is_a_tolerance(self):
        assert isinstance(LimitTol(plus=0, minus=0), Tolerance)

    def test_is_frozen(self):
        t = LimitTol(plus=0.005, minus=0.005)
        with pytest.raises(Exception):
            t.plus = 999


# ── BilateralTol ──────────────────────────────────────────────────────────────

class TestBilateralTol:
    def test_render_uses_plus_minus_glyph(self):
        t = BilateralTol(0.005)
        assert t.render_suffix(6.250) == '±0.005'

    def test_render_precision_setting(self):
        t = BilateralTol(0.0001)
        assert t.render_suffix(6.0, precision=4) == '±0.0001'

    def test_bounds(self):
        t = BilateralTol(0.005)
        assert t.upper_bound(6.250) == pytest.approx(6.255)
        assert t.lower_bound(6.250) == pytest.approx(6.245)
        assert t.width() == pytest.approx(0.010)

    def test_zero_is_legal(self):
        t = BilateralTol(0)
        assert t.width() == 0

    def test_rejects_negative_value(self):
        with pytest.raises(ValueError, match='magnitude'):
            BilateralTol(-0.005)

    def test_is_a_tolerance(self):
        assert isinstance(BilateralTol(0), Tolerance)


# ── UnilateralTol ─────────────────────────────────────────────────────────────

class TestUnilateralTol:
    def test_render_plus_only(self):
        t = UnilateralTol(plus_only=0.010)
        # Y14.5: the zero side renders as a literal -0.000, not blank.
        assert t.render_suffix(6.250) == '+0.010 / -0.000'

    def test_render_minus_only(self):
        t = UnilateralTol(minus_only=0.005)
        assert t.render_suffix(6.250) == '+0.000 / -0.005'

    def test_bounds_plus_only(self):
        t = UnilateralTol(plus_only=0.010)
        assert t.upper_bound(6.250) == pytest.approx(6.260)
        # Lower bound is the nominal — no negative slack allowed.
        assert t.lower_bound(6.250) == pytest.approx(6.250)
        assert t.width() == pytest.approx(0.010)

    def test_bounds_minus_only(self):
        t = UnilateralTol(minus_only=0.005)
        # Upper bound is the nominal — no positive slack allowed.
        assert t.upper_bound(6.250) == pytest.approx(6.250)
        assert t.lower_bound(6.250) == pytest.approx(6.245)
        assert t.width() == pytest.approx(0.005)

    def test_rejects_both_provided(self):
        with pytest.raises(ValueError, match='exactly one'):
            UnilateralTol(plus_only=0.010, minus_only=0.005)

    def test_rejects_neither_provided(self):
        with pytest.raises(ValueError, match='exactly one'):
            UnilateralTol()

    def test_rejects_negative_magnitude_plus(self):
        with pytest.raises(ValueError, match='magnitude'):
            UnilateralTol(plus_only=-0.010)

    def test_rejects_negative_magnitude_minus(self):
        with pytest.raises(ValueError, match='magnitude'):
            UnilateralTol(minus_only=-0.005)

    def test_is_a_tolerance(self):
        assert isinstance(UnilateralTol(plus_only=0.01), Tolerance)


# ── DEFAULT_TOLERANCE ─────────────────────────────────────────────────────────

class TestDefaultTolerance:
    def test_default_is_a_limit_tol_at_005(self):
        # The spec value from the design doc.
        assert isinstance(DEFAULT_TOLERANCE, LimitTol)
        assert DEFAULT_TOLERANCE.plus == pytest.approx(0.005)
        assert DEFAULT_TOLERANCE.minus == pytest.approx(0.005)

    def test_default_render(self):
        assert DEFAULT_TOLERANCE.render_suffix(6.250) == '+0.005 / -0.005'

    def test_default_is_frozen(self):
        # Shared module-level singleton — must be frozen so a user
        # tweaking it can't leak state across drawings.
        with pytest.raises(Exception):
            DEFAULT_TOLERANCE.plus = 999


# ── Cross-cutting: every Tolerance subclass implements the contract ──────────

class TestToleranceContract:
    """Every concrete Tolerance must implement render_suffix, upper_bound,
    lower_bound. The ABC enforces it; this test surfaces any subclass
    that accidentally drops a method."""

    @pytest.mark.parametrize('t', [
        LimitTol(plus=0.005, minus=0.003),
        BilateralTol(0.004),
        UnilateralTol(plus_only=0.010),
        UnilateralTol(minus_only=0.005),
    ])
    def test_full_contract(self, t):
        suffix = t.render_suffix(1.0)
        assert isinstance(suffix, str) and len(suffix) > 0
        upper = t.upper_bound(1.0)
        lower = t.lower_bound(1.0)
        assert upper >= lower
        assert t.width() == pytest.approx(upper - lower)
