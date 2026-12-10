"""
tests/test_fasteners_plain_hole.py
=================================
``insert_fastener`` seats on a plain ISO 273 clearance hole and a
countersink: ``hole_entry_face`` falls back to the cut's start plane.

Pose checks use named-face / datum frames (SI metres) after ``solve``;
they do not need OpenCASCADE. ValueError text is exact.

Run with:
    pytest tests/test_fasteners_plain_hole.py -q -m "not display"
"""

from __future__ import annotations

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

_HOLE_FROM_TOP = """
top = part.offset_plane(part.XY_plane, offset=10 * mm)
part.hole(
    plane=top, center=(20 * mm, 20 * mm),
    kind=%r, size='M3', through=True, name='H1',
)
"""

_HOLE_FROM_BOTTOM = """
part.hole(
    face='Slab.bottom', center=(5 * mm, 5 * mm),
    kind=%r, size='M3', through=True, direction='+Z', name='H1',
)
"""

# ISO 4762 / hole-chart M3 socket-head counterbore depth.
_M3_CBORE_DEPTH_MM = 3.4
_LENGTH_MM = 10.0
_HOLE_XY_M = (0.020, 0.020)
_TOP_Z_M = 10.0 * 1e-3
_TIP_Z_M = (10.0 - _LENGTH_MM) * 1e-3
_FLOOR_Z_M = (10.0 - _M3_CBORE_DEPTH_MM) * 1e-3
_PLUS_Z = np.array([0.0, 0.0, 1.0])
_MINUS_Z = np.array([0.0, 0.0, -1.0])


def _plate_assembly(tmp_path, *, kind='simple', from_bottom=False):
    block = _HOLE_FROM_BOTTOM if from_bottom else _HOLE_FROM_TOP
    src = tmp_path / 'plate.kenforma'
    src.write_text(_PLATE_HEAD + (block % kind), encoding='utf-8')
    asm = Assembly(
        name='plain_hole_jig',
        units=UnitSystem('mm', 'degree'),
        base_path=tmp_path,
    )
    plate = asm.insert('plate.kenforma', name='plate')
    plate.fixed()
    asm.mate_fixed(plate)
    return asm, plate


def _axis_distance_mm(axis_a, axis_b) -> float:
    pa = np.asarray(axis_a.point_world, float)
    da = np.asarray(axis_a.direction_world, float)
    mag = float(np.linalg.norm(da))
    assert mag > 0.0
    da = da / mag
    pb = np.asarray(axis_b.point_world, float)
    return float(np.linalg.norm(np.cross(pb - pa, da))) * 1000.0


def test_insert_fastener_on_plain_hole(tmp_path):
    # M3 ISO 7380 on an ISO 273 (kind='simple') clearance hole in a
    # 10 mm plate: under_head on the top face, axis on the hole axis,
    # tip at z = 10 − L.
    asm, plate = _plate_assembly(tmp_path, kind='simple')
    entry = plate.hole_entry_face('H1')
    assert entry.name == 'H1.entry'
    assert float(entry.point_local[2]) == pytest.approx(_TOP_Z_M, abs=1e-9)
    np.testing.assert_allclose(entry.normal_local, _PLUS_Z, atol=1e-9)

    screw = asm.insert_fastener(
        'ISO7380', size='M3', length=10, hole=(plate, 'H1'), name='screw')
    result = asm.solve(backend='sparse')
    assert result.converged, result.message

    dist = _axis_distance_mm(screw.axis('axis'), plate.hole_axis('H1'))
    assert dist == pytest.approx(0.0, abs=1e-6)
    assert float(screw.face('under_head').point_world[2]) == pytest.approx(
        _TOP_Z_M, abs=1e-9)
    assert float(screw.face('tip').point_world[2]) == pytest.approx(
        _TIP_Z_M, abs=1e-9)
    axis_xy = screw.axis('axis').point_world[:2]
    assert axis_xy == pytest.approx(_HOLE_XY_M, abs=1e-9)


def test_washer_on_plain_hole_sits_on_top(tmp_path):
    asm, plate = _plate_assembly(tmp_path, kind='simple')
    washer = asm.insert_fastener(
        'ISO7089', size='M3', hole=(plate, 'H1'), name='washer')
    result = asm.solve(backend='sparse')
    assert result.converged, result.message
    assert float(washer.face('bottom').point_world[2]) == pytest.approx(
        _TOP_Z_M, abs=1e-9)


def test_countersink_hole_same_entry_plane(tmp_path):
    _asm, plate = _plate_assembly(tmp_path, kind='countersink')
    entry = plate.hole_entry_face('H1')
    assert entry.name == 'H1.entry'
    assert float(entry.point_local[2]) == pytest.approx(_TOP_Z_M, abs=1e-9)
    np.testing.assert_allclose(entry.normal_local, _PLUS_Z, atol=1e-9)


def test_counterbore_floor_unchanged(tmp_path):
    _asm, plate = _plate_assembly(tmp_path, kind='counterbore')
    entry = plate.hole_entry_face('H1')
    assert entry.name != 'H1.entry'
    assert float(entry.point_local[2]) == pytest.approx(_FLOOR_Z_M, abs=1e-9)


def test_missing_name_raises_with_entry_in_tried_list(tmp_path):
    _asm, plate = _plate_assembly(tmp_path, kind='simple')
    with pytest.raises(ValueError) as caught:
        plate.hole_entry_face('NOPE')
    assert str(caught.value) == (
        "PartInstance.hole_entry_face('NOPE'): no hole entry face. "
        "Tried NOPE_counterbore.counterbore_floor, NOPE_counterbore.bottom, "
        "NOPE.counterbore_floor, NOPE.bottom, NOPE.entry."
    )


def test_bottom_face_entry_normal_is_minus_z(tmp_path):
    _asm, plate = _plate_assembly(
        tmp_path, kind='simple', from_bottom=True)
    entry = plate.hole_entry_face('H1')
    assert entry.name == 'H1.entry'
    np.testing.assert_allclose(entry.normal_local, _MINUS_Z, atol=1e-9)
    assert float(entry.point_local[2]) == pytest.approx(0.0, abs=1e-9)
    # Face-plane UV is centroid-relative with v flipped on Slab.bottom:
    # (5, 5) mm lands at world (25, 15) mm, where hole_axis puts it.
    assert entry.point_local[:2] == pytest.approx((0.025, 0.015), abs=1e-9)
    axis = plate.hole_axis('H1')
    assert axis.point_world[:2] == pytest.approx((0.025, 0.015), abs=1e-9)
    np.testing.assert_allclose(axis.direction_world, _PLUS_Z, atol=1e-9)


def test_plus_z_cut_from_xy_plane_entry_normal_is_minus_z(tmp_path):
    # Sketch normal +Z, cut '+Z' into the slab from z = 0: out of the
    # material is -Z, not the sketch normal.
    src = tmp_path / 'plate.kenforma'
    src.write_text(_PLATE_HEAD + (
        "part.hole(plane=part.XY_plane, center=(20 * mm, 20 * mm),\n"
        "          kind='simple', size='M3', through=True,\n"
        "          direction='+Z', name='H1')\n"), encoding='utf-8')
    asm = Assembly(name='plus_z_jig', units=UnitSystem('mm', 'degree'),
                   base_path=tmp_path)
    plate = asm.insert('plate.kenforma', name='plate')
    entry = plate.hole_entry_face('H1')
    np.testing.assert_allclose(entry.normal_local, _MINUS_Z, atol=1e-9)
    assert float(entry.point_local[2]) == pytest.approx(0.0, abs=1e-9)
