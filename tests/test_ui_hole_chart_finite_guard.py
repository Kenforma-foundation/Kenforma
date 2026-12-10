"""Pin the Hole Wizard chart-inch → display-unit finite-result guard.

``kenforma.ui.hole_place._chart_inches_to_display`` converts a chart
length in inches through SI. Unknown units return ``None``. A
non-finite product — NaN, ±infinity, or a finite input that overflows
``float`` after scaling — also returns ``None``. That second refusal
had no committed test: deleting only the ``math.isfinite`` check left
the display-unit suite green.

These cases name the helper and drive ``slot_bore_diameter`` through a
monkeypatched ``kenforma.hole.hole_spec``. They do not import
``HoleDialog``, the schematic, or ``_head_diameter``.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import kenforma.hole
from kenforma.ui.hole_place import _chart_inches_to_display, slot_bore_diameter


DISPLAY_UNITS = ('mm', 'cm', 'm', 'inch', 'in', 'ft')
NONFINITE = (float('nan'), float('inf'), float('-inf'))
OVERFLOW_INCHES = 1.7976931348623157e308
REL = 1e-12


@pytest.mark.parametrize('unit', DISPLAY_UNITS)
@pytest.mark.parametrize('inches', NONFINITE, ids=('nan', 'inf', '-inf'))
def test_chart_inches_to_display_refuses_nonfinite_input(inches, unit):
    assert _chart_inches_to_display(inches, unit) is None


def test_chart_inches_to_display_overflow_product_is_none():
    assert _chart_inches_to_display(OVERFLOW_INCHES, 'mm') is None
    assert _chart_inches_to_display(OVERFLOW_INCHES, 'cm') is None


def test_chart_inches_to_display_overflow_input_stays_when_product_is_finite():
    assert _chart_inches_to_display(OVERFLOW_INCHES, 'm') == pytest.approx(
        4.5661405625502816e306, rel=REL)
    assert _chart_inches_to_display(OVERFLOW_INCHES, 'ft') == pytest.approx(
        1.498077612385263e307, rel=REL)
    assert _chart_inches_to_display(OVERFLOW_INCHES, 'inch') == pytest.approx(
        1.7976931348623157e308, rel=REL)


def test_chart_inches_to_display_ordinary_values():
    assert _chart_inches_to_display(1.0, 'mm') == pytest.approx(25.4, rel=REL)
    assert _chart_inches_to_display(1.0, 'cm') == pytest.approx(2.54, rel=REL)
    assert _chart_inches_to_display(1.0, 'inch') == pytest.approx(1.0, rel=REL)
    assert _chart_inches_to_display(12.0, 'ft') == pytest.approx(1.0, rel=REL)
    assert _chart_inches_to_display(1.0, 'parsec') is None


@pytest.mark.parametrize('bore_dia', (
    float('nan'), float('inf'), OVERFLOW_INCHES,
), ids=('nan', 'inf', 'overflow'))
def test_slot_bore_diameter_refuses_invalid_chart_bore(monkeypatch, bore_dia):
    monkeypatch.setattr(
        kenforma.hole, 'hole_spec',
        lambda *a, **k: SimpleNamespace(bore_dia=bore_dia),
    )
    assert slot_bore_diameter(
        'slot', 'M8', unit='mm', fit='medium') is None


def test_slot_bore_diameter_converts_finite_chart_bore(monkeypatch):
    monkeypatch.setattr(
        kenforma.hole, 'hole_spec',
        lambda *a, **k: SimpleNamespace(bore_dia=1.0),
    )
    assert slot_bore_diameter(
        'slot', 'M8', unit='mm', fit='medium') == pytest.approx(25.4, rel=REL)
