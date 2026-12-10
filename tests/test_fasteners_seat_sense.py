"""
tests/test_fasteners_seat_sense.py
==================================
``insert_fastener`` points the shank into the material on a hole
entered from below, and a button head on a countersink seats on the
cone rather than floating on the entry plane (#4508 Kernel HIGH-F,
LOW-1).

Pose checks use named faces / axes (SI metres) after ``solve``; they
do not need OpenCASCADE.

Run with:
    pytest tests/test_fasteners_seat_sense.py -q -m "not display"
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from kenforma.assembly import Assembly
from kenforma.units import UnitSystem


_PLATE_HEAD = """
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='plate',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def plate_profile(sk):
    sk.polyline([
        (0 * mm, 0 * mm),
        (40 * mm, 0 * mm),
        (40 * mm, 40 * mm),
        (0 * mm, 40 * mm),
    ], name='outline')
    return sk

part.extrude(plate_profile, depth=10 * mm, name='Slab')
"""

_FROM_TOP = """
top = part.offset_plane(part.XY_plane, offset=10 * mm)
part.hole(
    plane=top, center=(20 * mm, 20 * mm),
    kind=%r, size='M3', through=True, name='H1',
)
"""

# Slab.bottom face-plane UV is centroid-relative: (0, 0) is world
# (20, 20) mm. The default '-Z' cut from this face leaves the slab;
# '+Z' is the cut that enters it.
_FROM_BOTTOM = """
part.hole(
    face='Slab.bottom', center=(0 * mm, 0 * mm),
    kind=%r, size='M3', through=True, direction='+Z', name='H1',
)
"""

_PLATE_MM = 10.0
_HOLE_XY_M = (0.020, 0.020)
_PLUS_Z = np.array([0.0, 0.0, 1.0])
_MINUS_Z = np.array([0.0, 0.0, -1.0])
# ISO 7380-1 M3 dk 5.7 mm; M3 countersink 6.0 mm at 90 degrees.
_CSK_DROP_MM = (6.0 - 5.7) / 2.0 / math.tan(math.radians(45.0))


def _plate(tmp_path, block, kind):
    src = tmp_path / 'plate.kenforma'
    src.write_text(_PLATE_HEAD + (block % kind), encoding='utf-8')
    asm = Assembly(
        name='seat_sense_jig',
        units=UnitSystem('mm', 'degree'),
        base_path=tmp_path,
    )
    plate = asm.insert('plate.kenforma', name='plate')
    plate.fixed()
    asm.mate_fixed(plate)
    return asm, plate


def _z_mm(ref) -> float:
    return float(ref.point_world[2]) * 1000.0


def test_screw_into_bottom_entry_hole_points_shank_up(tmp_path):
    asm, plate = _plate(tmp_path, _FROM_BOTTOM, 'simple')
    screw = asm.insert_fastener(
        'ISO7380', size='M3', length=10, hole=(plate, 'H1'), name='screw')
    result = asm.solve(backend='sparse')
    assert result.converged, result.message
    assert _z_mm(screw.face('under_head')) == pytest.approx(0.0, abs=1e-6)
    assert _z_mm(screw.face('tip')) == pytest.approx(10.0, abs=1e-6)
    np.testing.assert_allclose(
        screw.axis('axis').direction_world, _MINUS_Z, atol=1e-9)
    assert screw.axis('axis').point_world[:2] == pytest.approx(
        _HOLE_XY_M, abs=1e-9)


def test_screw_into_top_entry_hole_unchanged(tmp_path):
    asm, plate = _plate(tmp_path, _FROM_TOP, 'simple')
    screw = asm.insert_fastener(
        'ISO7380', size='M3', length=10, hole=(plate, 'H1'), name='screw')
    result = asm.solve(backend='sparse')
    assert result.converged, result.message
    assert _z_mm(screw.face('under_head')) == pytest.approx(10.0, abs=1e-6)
    assert _z_mm(screw.face('tip')) == pytest.approx(0.0, abs=1e-6)
    np.testing.assert_allclose(
        screw.axis('axis').direction_world, _PLUS_Z, atol=1e-9)


def test_washer_then_screw_stack_from_below(tmp_path):
    asm, plate = _plate(tmp_path, _FROM_BOTTOM, 'simple')
    washer = asm.insert_fastener(
        'ISO7089', size='M3', hole=(plate, 'H1'), name='washer')
    screw = asm.insert_fastener(
        'ISO7380', size='M3', length=12, hole=(plate, 'H1'), name='screw')
    result = asm.solve(backend='sparse')
    assert result.converged, result.message
    assert _z_mm(washer.face('bottom')) == pytest.approx(0.0, abs=1e-6)
    assert _z_mm(washer.face('top')) == pytest.approx(-0.5, abs=1e-6)
    assert _z_mm(screw.face('under_head')) == pytest.approx(-0.5, abs=1e-6)
    assert _z_mm(screw.face('tip')) == pytest.approx(11.5, abs=1e-6)


def test_counterbore_from_below_seats_on_floor_shank_up(tmp_path):
    asm, plate = _plate(tmp_path, _FROM_BOTTOM, 'counterbore')
    screw = asm.insert_fastener(
        'ISO7380', size='M3', length=10, hole=(plate, 'H1'), name='screw')
    result = asm.solve(backend='sparse')
    assert result.converged, result.message
    assert _z_mm(screw.face('under_head')) == pytest.approx(3.4, abs=1e-6)
    assert _z_mm(screw.face('tip')) == pytest.approx(13.4, abs=1e-6)


@pytest.mark.parametrize('block, entry_mm, sign', [
    (_FROM_TOP, 10.0, -1.0),
    (_FROM_BOTTOM, 0.0, +1.0),
], ids=['top', 'bottom'])
def test_button_head_on_countersink_seats_on_cone(tmp_path, block,
                                                  entry_mm, sign):
    asm, plate = _plate(tmp_path, block, 'countersink')
    screw = asm.insert_fastener(
        'ISO7380', size='M3', length=10, hole=(plate, 'H1'), name='screw')
    result = asm.solve(backend='sparse')
    assert result.converged, result.message
    assert _z_mm(screw.face('under_head')) == pytest.approx(
        entry_mm + sign * _CSK_DROP_MM, abs=1e-6)


def test_washer_on_countersink_stays_on_entry_plane(tmp_path):
    # ISO 7089 M3 d2 7.0 mm is wider than the 6.0 mm countersink.
    asm, plate = _plate(tmp_path, _FROM_TOP, 'countersink')
    washer = asm.insert_fastener(
        'ISO7089', size='M3', hole=(plate, 'H1'), name='washer')
    result = asm.solve(backend='sparse')
    assert result.converged, result.message
    assert _z_mm(washer.face('bottom')) == pytest.approx(10.0, abs=1e-6)


def test_screw_on_washer_over_countersink_takes_no_cone_drop(tmp_path):
    asm, plate = _plate(tmp_path, _FROM_TOP, 'countersink')
    asm.insert_fastener(
        'ISO7089', size='M3', hole=(plate, 'H1'), name='washer')
    screw = asm.insert_fastener(
        'ISO7380', size='M3', length=12, hole=(plate, 'H1'), name='screw')
    result = asm.solve(backend='sparse')
    assert result.converged, result.message
    assert _z_mm(screw.face('under_head')) == pytest.approx(10.5, abs=1e-6)
