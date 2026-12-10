"""
tests/test_through_overshoot.py
==============================
``through=True`` must not add a half inch.

``thread_hole(through=True)`` and ``Part.hole(through=True)`` used to
push the cutter a fixed **0.5 inch (12.7 mm)** past the depth they
were given. On an inch-scale block that is a harmless break-through.
On a millimetre-scale boss it is the hole: a 4.8 mm intake boss
asked for ``through=True`` and the tool travelled 17.5 mm, out the
far side and into the shroud (#1281, #1366, #1496).

The measured-through path (``hole(through=True)`` with no ``depth=``)
already overshot by 1 mm. Both paths now share that clearance
(``THROUGH_CLEARANCE_SI``). The functional depth stays what the
caller named, or the measured slab thickness; only the modelled cut
grows, and only by 1 mm.

Pure Python: reads ``depth_si`` on the ``cut_extrude``. No OpenCASCADE.

Run with:
    pytest tests/test_through_overshoot.py -v
"""

from __future__ import annotations

import pytest

from kenforma.color import ColorRegistry
from kenforma.constants import INCH_TO_METER, THROUGH_CLEARANCE_SI
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch, mm


#: The bug: a fixed half-inch overshoot on every through cut.
HALF_INCH_M = 0.5 * INCH_TO_METER
#: The replacement: one shared millimetre, both through paths.
CLEARANCE_M = THROUGH_CLEARANCE_SI
THICK_MM = 4.0


def _plate(thickness_mm: float = THICK_MM, *, unit: str = 'mm') -> Part:
    """A thin disc. 4 mm is thinner than the old 12.7 mm overshoot."""
    units = UnitSystem(unit, 'degree')
    if unit == 'mm':
        zero, radius, thick = 0 * mm, 20 * mm, thickness_mm * mm
    else:
        zero = 0 * inch
        radius = (20 / 25.4) * inch
        thick = (thickness_mm / 25.4) * inch
    part = Part(name='thin', units=units,
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        centre = sk.point(zero, zero, name='o')
        sk.circle(centre, radius, name='c')
        return sk

    part.extrude(disc, depth=thick, name='Slab')
    return part


def _top(part: Part, thickness_mm: float = THICK_MM):
    u = part._units.length
    if str(u) == 'inch':
        return part.offset_plane(
            part.XY_plane, offset=(thickness_mm / 25.4) * inch)
    return part.offset_plane(part.XY_plane, offset=thickness_mm * mm)


def _depth(thickness_mm: float, part: Part):
    if str(part._units.length) == 'inch':
        return (thickness_mm / 25.4) * inch
    return thickness_mm * mm


def _cut_m(node) -> float:
    return float(node.params['depth_si'])


class TestTheSharedClearanceIsOneMillimetre:

    def test_the_constant_is_one_millimetre(self):
        """Pinned so a future edit cannot quietly restore 12.7 mm
        by retuning the constant without renaming the test."""
        assert THROUGH_CLEARANCE_SI == pytest.approx(1e-3)
        assert THROUGH_CLEARANCE_SI < HALF_INCH_M / 10.0


class TestThreadHoleThroughDoesNotAddAHalfInch:

    def test_explicit_depth_on_a_thin_plate(self):
        part = _plate()
        node = part.thread_hole(
            plane=_top(part), center=(0 * mm, 0 * mm),
            spec='M6', depth=_depth(THICK_MM, part), through=True,
            name='Tap',
        )
        # 4 mm travel + 1 mm clearance, not 4 + 12.7.
        assert _cut_m(node) == pytest.approx(THICK_MM / 1000.0 + CLEARANCE_M)
        assert abs(_cut_m(node) - (THICK_MM / 1000.0 + HALF_INCH_M)) > 1e-4
        assert _cut_m(node) < THICK_MM / 1000.0 + HALF_INCH_M / 2.0

    def test_functional_depth_stays_what_was_named(self):
        part = _plate()
        node = part.thread_hole(
            plane=_top(part), center=(0 * mm, 0 * mm),
            spec='M6', depth=_depth(THICK_MM, part), through=True,
            name='Tap',
        )
        assert node.params['thread_depth_si'] == pytest.approx(
            THICK_MM / 1000.0)
        assert node.params['thread_through'] is True
        assert node.params['thread_blind'] is False

    def test_an_inch_file_also_gets_one_millimetre(self):
        """The old overshoot was ``_amb(0.5)`` — half an inch in the
        file's unit. An inch-unit file must not keep that conversion."""
        part = _plate(unit='inch')
        node = part.thread_hole(
            plane=_top(part), center=(0 * inch, 0 * inch),
            spec='M6', depth=_depth(THICK_MM, part), through=True,
            name='Tap',
        )
        assert _cut_m(node) == pytest.approx(THICK_MM / 1000.0 + CLEARANCE_M)
        assert _cut_m(node) != pytest.approx(THICK_MM / 1000.0 + HALF_INCH_M)

    def test_blind_still_uses_the_tap_allowance(self):
        """A regression here would mean the through fix leaked into
        the ASME blind-relief path."""
        part = _plate(40.0)
        node = part.thread_hole(
            plane=_top(part, 40.0), center=(0 * mm, 0 * mm),
            spec='M6', depth=6 * mm, blind=True, name='Tap',
        )
        expected = 0.006 + 1.5 * 0.006
        assert _cut_m(node) == pytest.approx(expected)
        assert node.params['thread_depth_si'] == pytest.approx(0.006)


class TestPartHoleThroughDoesNotAddAHalfInch:

    def test_explicit_depth_on_a_thin_plate(self):
        part = _plate()
        node = part.hole(
            plane=_top(part), center=(0 * mm, 0 * mm),
            kind='simple', size='M6', through=True,
            depth=_depth(THICK_MM, part), name='Bore',
        )
        assert _cut_m(node) == pytest.approx(THICK_MM / 1000.0 + CLEARANCE_M)
        assert _cut_m(node) < THICK_MM / 1000.0 + HALF_INCH_M / 2.0
        assert node.params['hole_depth_si'] == pytest.approx(THICK_MM / 1000.0)
        assert node.params['hole_through'] is True

    def test_measured_through_uses_the_same_millimetre(self):
        """``depth=None`` used to add 1 mm while the explicit path
        added 12.7 mm. Both must now clear by the shared constant."""
        part = _plate()
        node = part.hole(
            plane=_top(part), center=(0 * mm, 0 * mm),
            kind='simple', size='M6', through=True, name='Bore',
        )
        assert node.params['hole_depth_si'] == pytest.approx(THICK_MM / 1000.0)
        assert _cut_m(node) == pytest.approx(THICK_MM / 1000.0 + CLEARANCE_M)
        assert _cut_m(node) < THICK_MM / 1000.0 + HALF_INCH_M / 2.0

    def test_measured_and_explicit_agree(self):
        part = _plate()
        measured = part.hole(
            plane=_top(part), center=(0 * mm, 0 * mm),
            kind='simple', size='M6', through=True, name='Measured',
        )
        explicit = part.hole(
            plane=_top(part), center=(8 * mm, 0 * mm),
            kind='simple', size='M6', through=True,
            depth=_depth(THICK_MM, part), name='Explicit',
        )
        assert _cut_m(measured) == pytest.approx(_cut_m(explicit))
        assert measured.params['hole_depth_si'] == pytest.approx(
            explicit.params['hole_depth_si'])

    def test_tapped_explicit_does_not_stack_two_overshoots(self):
        """``hole(kind='tapped')`` composes ``thread_hole``. The
        clearance is added once, by the tap helper, not again on
        the way in."""
        part = _plate()
        node = part.hole(
            plane=_top(part), center=(0 * mm, 0 * mm),
            kind='tapped', size='M6', through=True,
            depth=_depth(THICK_MM, part), name='Tap',
        )
        assert _cut_m(node) == pytest.approx(THICK_MM / 1000.0 + CLEARANCE_M)
        assert node.params['hole_depth_si'] == pytest.approx(THICK_MM / 1000.0)
        assert node.params['thread_depth_si'] == pytest.approx(
            THICK_MM / 1000.0)

    def test_tapped_measured_is_the_same_clearance(self):
        part = _plate()
        node = part.hole(
            plane=_top(part), center=(0 * mm, 0 * mm),
            kind='tapped', size='M6', through=True, name='Tap',
        )
        assert _cut_m(node) == pytest.approx(THICK_MM / 1000.0 + CLEARANCE_M)
        assert node.params['hole_depth_si'] == pytest.approx(THICK_MM / 1000.0)


class TestABlindHoleIsUnchanged:

    def test_simple_blind_does_not_grow(self):
        part = _plate(20.0)
        node = part.hole(
            plane=_top(part, 20.0), kind='simple', size='M6',
            through=False, depth=6 * mm, name='Blind',
        )
        assert _cut_m(node) == pytest.approx(0.006)
        assert node.params['hole_depth_si'] == pytest.approx(0.006)
        assert node.params['hole_blind'] is True
