"""
tests/test_fasteners_insert.py
=============================
``Assembly.insert_fastener`` seats a catalogue screw in an M3
counterbore and a washer-then-screw stack on the same hole.

Pose checks use the named-face / datum frames (SI metres) after
``solve``; they do not need OpenCASCADE. ValueError text is exact.

Run with:
    pytest tests/test_fasteners_insert.py -q -m "not display"
"""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.assembly import Assembly
from kenforma.geometry.face_frame import named_face_frame
from kenforma.hole_data import ISO_CBORE_MM
from kenforma.units import UnitSystem, mm


_PLATE = """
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
top = part.offset_plane(part.XY_plane, offset=10 * mm)
part.hole(
    plane=top, center=(20 * mm, 20 * mm),
    kind='counterbore', size='M3', through=True, name='H1',
)
"""

# ISO 4762 socket-head counterbore depth / diameter for M3 (kenforma.hole_data).
_M3_CBORE_DEPTH_MM = 3.4
_M3_CBORE_DIA_MM = 6.5
# ISO 7092:2000 Table 1 M3 — small-series washer, fits the M3 counterbore.
_M3_ISO7092_H_MM = 0.5
_HOLE_XY_M = (0.020, 0.020)
_FLOOR_Z_M = (10.0 - _M3_CBORE_DEPTH_MM) * 1e-3


def _plate_assembly(tmp_path):
    src = tmp_path / 'plate.kenforma'
    src.write_text(_PLATE, encoding='utf-8')
    asm = Assembly(
        name='fastener_jig',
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


def _plane_gap_mm(face_a, face_b) -> float:
    na = np.asarray(face_a.normal_world, float)
    mag = float(np.linalg.norm(na))
    assert mag > 0.0
    na = na / mag
    pa = np.asarray(face_a.point_world, float)
    pb = np.asarray(face_b.point_world, float)
    return abs(float(np.dot(pb - pa, na))) * 1000.0


class TestInsertFastenerSeatsTheScrew:

    def test_m3_counterbore_axis_and_under_head(self, tmp_path):
        asm, plate = _plate_assembly(tmp_path)
        screw = asm.insert_fastener(
            'ISO4762', size='M3', length=10, hole=(plate, 'H1'),
            name='screw',
        )
        result = asm.solve(backend='sparse')
        assert result.converged, result.message

        dist = _axis_distance_mm(screw.axis('axis'), plate.hole_axis('H1'))
        assert dist == pytest.approx(0.0, abs=1e-6)

        gap = _plane_gap_mm(
            screw.face('under_head'), plate.hole_entry_face('H1'))
        assert gap == pytest.approx(0.0, abs=1e-6)

        under_z = float(screw.face('under_head').point_world[2])
        assert under_z == pytest.approx(_FLOOR_Z_M, abs=1e-9)
        axis_xy = screw.axis('axis').point_world[:2]
        assert axis_xy == pytest.approx(_HOLE_XY_M, abs=1e-9)

    def test_washer_then_screw_stack(self, tmp_path):
        # ISO 7092 M3 (d2 6.0) fits the M3 counterbore (6.5). ISO 7089
        # M3 (d2 7.0) does not — see test_iso7089_m3_washer_refused.
        asm, plate = _plate_assembly(tmp_path)
        washer = asm.insert_fastener(
            'ISO7092', size='M3', hole=(plate, 'H1'), name='washer')
        screw = asm.insert_fastener(
            'ISO4762', size='M3', length=10, hole=(plate, 'H1'),
            name='screw')
        result = asm.solve(backend='sparse')
        assert result.converged, result.message

        hole_axis = plate.hole_axis('H1')
        assert _axis_distance_mm(washer.axis('axis'), hole_axis) == (
            pytest.approx(0.0, abs=1e-6))
        assert _axis_distance_mm(screw.axis('axis'), hole_axis) == (
            pytest.approx(0.0, abs=1e-6))
        entry = plate.hole_entry_face('H1')
        washer_bottom = washer.face('bottom')
        washer_top = washer.face('top')
        under_head = screw.face('under_head')
        assert _plane_gap_mm(washer_bottom, entry) == (
            pytest.approx(0.0, abs=1e-6))
        assert _plane_gap_mm(under_head, washer_top) == (
            pytest.approx(0.0, abs=1e-6))
        assert _plane_gap_mm(under_head, entry) == (
            pytest.approx(_M3_ISO7092_H_MM, abs=1e-6))
        assert _plane_gap_mm(washer_bottom, under_head) == (
            pytest.approx(_M3_ISO7092_H_MM, abs=1e-6))
        assert float(washer_bottom.point_world[2]) == pytest.approx(
            _FLOOR_Z_M, abs=1e-9)
        washer_top_z = _FLOOR_Z_M + _M3_ISO7092_H_MM * 1e-3
        assert float(washer_top.point_world[2]) == pytest.approx(
            washer_top_z, abs=1e-9)
        assert float(under_head.point_world[2]) == pytest.approx(
            washer_top_z, abs=1e-9)


class TestInsertFastenerValueErrorText:

    def test_unknown_standard(self):
        asm = Assembly(name='t', units=UnitSystem('mm', 'degree'))
        with pytest.raises(ValueError) as caught:
            asm.insert_fastener(
                'NOPE', size='M3', length=10, hole=(None, 'H1'))
        assert str(caught.value) == (
            "Unknown fastener standard 'NOPE'. "
            "Valid values: ISO4762, ISO7380, ISO7089, ISO7092."
        )

    def test_unknown_size(self):
        asm = Assembly(name='t', units=UnitSystem('mm', 'degree'))
        with pytest.raises(ValueError) as caught:
            asm.insert_fastener(
                'ISO4762', size='M7', length=10, hole=(None, 'H1'))
        assert str(caught.value) == (
            "Unknown size 'M7' for ISO4762. "
            "Valid values: M2, M2.5, M3, M4, M5, M6, M8, M10, M12."
        )

    def test_unknown_length(self):
        asm = Assembly(name='t', units=UnitSystem('mm', 'degree'))
        with pytest.raises(ValueError) as caught:
            asm.insert_fastener(
                'ISO4762', size='M3', length=7, hole=(None, 'H1'))
        assert str(caught.value) == (
            "Unknown length 7 for ISO4762 M3. "
            "Valid values: 5, 6, 8, 10, 12, 16, 20, 25, 30."
        )

    def test_washer_rejects_length(self):
        asm = Assembly(name='t', units=UnitSystem('mm', 'degree'))
        with pytest.raises(ValueError) as caught:
            asm.insert_fastener(
                'ISO7089', size='M3', length=10, hole=(None, 'H1'))
        assert str(caught.value) == (
            "Unknown length 10 for ISO7089 M3. Valid values: (none)."
        )

    def test_screw_requires_length(self):
        asm = Assembly(name='t', units=UnitSystem('mm', 'degree'))
        with pytest.raises(ValueError) as caught:
            asm.insert_fastener(
                'ISO4762', size='M3', hole=(None, 'H1'))
        assert str(caught.value) == (
            "Unknown length None for ISO4762 M3. "
            "Valid values: 5, 6, 8, 10, 12, 16, 20, 25, 30."
        )

    def test_iso7089_m3_washer_refused(self, tmp_path):
        # ISO 7089 M3 d2=7.0 mm; M3 socket-head counterbore is 6.5 mm.
        asm, plate = _plate_assembly(tmp_path)
        with pytest.raises(ValueError) as caught:
            asm.insert_fastener(
                'ISO7089', size='M3', hole=(plate, 'H1'), name='washer')
        assert str(caught.value) == (
            "ISO7089 M3 washer outer diameter 7 mm exceeds "
            "H1 counterbore diameter 6.5 mm."
        )
        # The test constant matches the hole table the part is built from.
        assert ISO_CBORE_MM[3.0][0] == _M3_CBORE_DIA_MM


_PLANE_AND_DATUM = """
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def outline(sk):
    sk.polyline([
        (0 * mm, 0 * mm),
        (20 * mm, 0 * mm),
        (20 * mm, 20 * mm),
        (0 * mm, 20 * mm),
    ], name='outline')
    return sk

part.extrude(outline, depth=8 * mm, name='Pad')
part.rename_face('Pad.top', 'shared')
part.reference_axis(
    points=((0.0 * mm, 0.0 * mm, 0.0 * mm),
            (0.0 * mm, 0.0 * mm, 1.0 * mm)),
    name='shared',
)
"""

_CYLINDER_AND_DATUM = """
from kenforma.color import ColorRegistry
from kenforma.geometry.face_frame import named_face_frame
from kenforma.hole_data import ISO_CBORE_MM
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='pin',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XZ_plane)
def profile(sk):
    sk.polyline([
        (0 * mm, 0 * mm),
        (5 * mm, 0 * mm),
        (5 * mm, 10 * mm),
        (0 * mm, 10 * mm),
    ], name='outline')
    return sk

part.revolve(profile, axis=part.axis.Z, name='Pin')
_cyl = None
for _face in part.named_faces():
    _frame = named_face_frame(part, _face.identifier)
    if _frame is not None and _frame.kind == 'cylinder':
        _cyl = _face.identifier
        break
assert _cyl is not None
part.rename_face(_cyl, 'shared')
part.reference_axis(
    points=((0.0 * mm, 0.0 * mm, 0.0 * mm),
            (1.0 * mm, 0.0 * mm, 0.0 * mm)),
    name='shared',
)
"""


def _insert_source(tmp_path, source, name):
    path = tmp_path / f'{name}.kenforma'
    path.write_text(source, encoding='utf-8')
    asm = Assembly(
        name='axis_pin',
        units=UnitSystem('mm', 'degree'),
        base_path=tmp_path,
    )
    inst = asm.insert(f'{name}.kenforma', name=name)
    inst.fixed()
    asm.mate_fixed(inst)
    return inst


class TestPartInstanceAxisDatumFallback:

    def test_non_cylinder_face_falls_back_to_reference_axis(self, tmp_path):
        # Name is a planar face *and* a reference_axis. The new
        # fallback returns the datum; removing it raises "names a plane".
        inst = _insert_source(tmp_path, _PLANE_AND_DATUM, 'block')
        frame = named_face_frame(inst.part, 'shared')
        assert frame is not None
        assert frame.kind == 'plane'
        got = inst.axis('shared')
        np.testing.assert_allclose(got.direction_local, [0.0, 0.0, 1.0],
                                   atol=1e-12)

    def test_cylinder_face_wins_over_same_name_reference_axis(self, tmp_path):
        # Name is a cylinder along Z *and* a reference_axis along X.
        # Pre-PR (and still): the face axis wins.
        inst = _insert_source(tmp_path, _CYLINDER_AND_DATUM, 'pin')
        frame = named_face_frame(inst.part, 'shared')
        assert frame is not None
        assert frame.kind == 'cylinder'
        got = np.asarray(inst.axis('shared').direction_local, float)
        expected = np.asarray(frame.axis, float)
        mag = float(np.linalg.norm(expected))
        assert mag > 0.0
        expected = expected / mag
        assert abs(abs(float(np.dot(got, expected))) - 1.0) < 1e-9
        assert abs(float(np.dot(got, [1.0, 0.0, 0.0]))) < 1e-6

