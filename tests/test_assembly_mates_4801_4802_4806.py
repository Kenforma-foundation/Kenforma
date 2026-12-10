"""Regression tests for #4801, #4802, and #4806 (Assembly mate solver & mate_frame)."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from kenforma.assembly import Assembly, FrameRef, MateType, PartInstance
from kenforma.assembly.dof import instance_dof
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm


_UNITS = UnitSystem('mm', 'degree')


def _make_part(name: str) -> Part:
    return Part(
        name=name,
        units=_UNITS,
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )


def _add_part(asm: Assembly, part: Part, name: str) -> PartInstance:
    inst = PartInstance(
        name=name,
        source_path=Path(f'{name}.kenforma'),
        part=part,
        units=_UNITS,
    )
    asm._instances.append(inst)
    return inst


def _rot_xyz(rx_deg: float, ry_deg: float, rz_deg: float) -> np.ndarray:
    rx, ry, rz = math.radians(rx_deg), math.radians(ry_deg), math.radians(rz_deg)
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]], dtype=float)
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=float)
    Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]], dtype=float)
    return Rx @ Ry @ Rz


# ---------------------------------------------------------------------------
# #4806: mate_coincident with explicit plane refs enforces BOTH point & normal
# ---------------------------------------------------------------------------


@pytest.mark.parametrize('backend', ['sparse', 'dense', 'se3'])
def test_4806_coincident_explicit_planes_restores_rotation_and_translation(backend: str) -> None:
    """Exact #4806 repro: 3 datum-plane coincident mates restore (1 deg, 0, -2 deg) + shift."""
    asm = Assembly('repro-4806')
    base = _add_part(asm, _make_part('base'), 'base')
    part = _add_part(asm, _make_part('part'), 'part')
    asm.mate_fixed(base)

    origin = np.zeros(3)
    mates = []
    for tag, axis in (('X', [1.0, 0.0, 0.0]), ('Y', [0.0, 1.0, 0.0]), ('Z', [0.0, 0.0, 1.0])):
        n = np.array(axis, dtype=float)
        mates.append(
            asm.mate_coincident(
                base.face(f'datum_{tag}', normal=n, point=origin),
                part.face(f'datum_{tag}', normal=n, point=origin),
            )
        )

    # Perturb by rotation (1 deg, 0, -2 deg) + translation
    T = np.eye(4, dtype=float)
    T[:3, :3] = _rot_xyz(1.0, 0.0, -2.0)
    T[:3, 3] = [0.05, -0.03, 0.02]
    part.transform = T

    # Pure rotation perturbation must produce non-zero residual
    assert max(abs(m.residual()) for m in mates) > 1e-2

    res = asm.solve(backend=backend)
    assert res.converged is True
    assert np.allclose(part.transform[:3, 3], np.zeros(3), atol=1e-6)
    assert np.allclose(part.transform[:3, :3], np.eye(3), atol=1e-6)
    assert max(abs(m.residual()) for m in mates) < 1e-6


# ---------------------------------------------------------------------------
# #4801: mate_aligned co-directed default + sense/flip on coincident/aligned/concentric
# ---------------------------------------------------------------------------


@pytest.mark.parametrize('backend', ['sparse', 'dense', 'se3'])
def test_4801_mate_aligned_enforces_codirected_not_antiparallel(backend: str) -> None:
    """mate_aligned rejects antiparallel 180-deg pose and converges to da · db == +1."""
    asm = Assembly('repro-4801-aligned')
    base = _add_part(asm, _make_part('base'), 'base')
    part = _add_part(asm, _make_part('part'), 'part')
    asm.mate_fixed(base)
    mc = asm.mate_aligned(base.axis('Z'), part.axis('Z'))

    # Start rotated 180 deg around X (antiparallel Z)
    T = np.eye(4, dtype=float)
    T[:3, :3] = _rot_xyz(180.0, 0.0, 0.0)
    part.transform = T

    # Antiparallel pose MUST NOT have zero residual
    assert mc.residual() == pytest.approx(2.0, abs=1e-9)

    res = asm.solve(backend=backend)
    assert res.converged is True
    da = base.axis('Z').direction_world
    db = part.axis('Z').direction_world
    assert float(np.dot(da, db)) == pytest.approx(1.0, abs=1e-5)
    assert mc.residual() < 1e-5


@pytest.mark.parametrize('backend', ['sparse', 'dense', 'se3'])
def test_4801_flanged_coincident_concentric_sense_prevents_flipped_pose(backend: str) -> None:
    """Flanged parts with sense='anti_aligned' + concentric sense='aligned' never flip."""
    asm = Assembly('repro-4801-flange')
    flange_a = _add_part(asm, _make_part('flange_a'), 'flange_a')
    flange_b = _add_part(asm, _make_part('flange_b'), 'flange_b')
    asm.mate_fixed(flange_a)

    # Flange A top face at z = +0.010 m (normal +Z); Flange B mating face at z = 0 (normal -Z)
    face_a = flange_a.face('mating_a', normal=[0.0, 0.0, 1.0], point=[0.0, 0.0, 0.010])
    face_b = flange_b.face('mating_b', normal=[0.0, 0.0, -1.0], point=[0.0, 0.0, 0.0])
    axis_a = flange_a.axis('Z')
    axis_b = flange_b.axis('Z')

    mc_face = asm.mate_coincident(face_a, face_b, sense='anti_aligned')
    mc_axis = asm.mate_concentric(axis_a, axis_b, sense='aligned')

    # Start in the flipped interpenetrating pose (rotated 180 deg around X, shifted)
    T = np.eye(4, dtype=float)
    T[:3, :3] = _rot_xyz(180.0, 0.0, 0.0)
    T[:3, 3] = [0.005, -0.005, 0.010]
    flange_b.transform = T

    # Flipped pose must have non-zero residual
    assert mc_face.residual() > 1.0
    assert mc_axis.residual() > 1.0

    res = asm.solve(backend=backend)
    assert res.converged is True
    # Normals must be anti-aligned (facing each other: dot == -1)
    assert float(np.dot(face_a.normal_world, face_b.normal_world)) == pytest.approx(-1.0, abs=1e-5)
    # Axes must be co-directed (dot == +1)
    assert float(np.dot(axis_a.direction_world, axis_b.direction_world)) == pytest.approx(1.0, abs=1e-5)
    # Part B origin sits on z = +0.010 m, x = y = 0 (not interpenetrating below z = 0.010)
    assert np.allclose(flange_b.transform[:3, 3], [0.0, 0.0, 0.010], atol=1e-5)


def test_4801_flip_and_invalid_sense_validation() -> None:
    """flip=True negates sense; invalid sense strings raise ValueError."""
    asm = Assembly('sense-validation')
    a = _add_part(asm, _make_part('a'), 'a')
    b = _add_part(asm, _make_part('b'), 'b')
    assert asm.mate_aligned(a.axis('Z'), b.axis('Z')).sense == 1
    assert asm.mate_aligned(a.axis('Z'), b.axis('Z'), flip=True).sense == -1
    assert asm.mate_aligned(a.axis('Z'), b.axis('Z'), sense='any').sense is None
    assert asm.mate_coincident(a.face('+Z'), b.face('-Z'), flip=True).sense == -1
    assert asm.mate_concentric(a.axis('Z'), b.axis('Z'), sense='opposite').sense == -1

    with pytest.raises(ValueError, match='sense'):
        asm.mate_coincident(a.face('+Z'), b.face('-Z'), sense='sideways')
    with pytest.raises(ValueError, match='sense'):
        asm.mate_aligned(a.axis('Z'), b.axis('Z'), sense=2)


# ---------------------------------------------------------------------------
# #4802: Direct CoordinateSystem frame mating (inst.frame + asm.mate_frame)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize('backend', ['sparse', 'dense', 'se3'])
def test_4802_mate_frame_with_part_coordinate_systems_fixes_all_6_dof(backend: str) -> None:
    """mate_frame(inst_a.frame('MOUNT_A'), inst_b.frame('MOUNT_B')) locks all 6 DOF."""
    part_a = _make_part('part_a')
    part_a.coordinate_system(
        origin=(30.0 * mm, 10.0 * mm, 20.0 * mm),
        x_axis=(0.0, 1.0, 0.0),
        y_axis=(-1.0, 0.0, 0.0),
        name='MOUNT_A',
    )
    part_b = _make_part('part_b')
    part_b.coordinate_system(
        origin=(5.0 * mm, -15.0 * mm, 0.0 * mm),
        x_axis=(1.0, 0.0, 0.0),
        y_axis=(0.0, 0.0, 1.0),
        name='MOUNT_B',
    )

    asm = Assembly('repro-4802')
    inst_a = _add_part(asm, part_a, 'inst_a')
    inst_b = _add_part(asm, part_b, 'inst_b')
    asm.mate_fixed(inst_a)

    fa = inst_a.frame('MOUNT_A')
    fb = inst_b.frame('MOUNT_B')
    assert isinstance(fa, FrameRef)
    assert isinstance(fb, FrameRef)
    mc = asm.mate_frame(fa, fb, name='mount_joint')
    assert mc.kind == MateType.FRAME

    # Perturb inst_b with both translation and 180-deg flip
    T = np.eye(4, dtype=float)
    T[:3, :3] = _rot_xyz(175.0, -30.0, 40.0)
    T[:3, 3] = [-0.2, 0.15, -0.1]
    inst_b.transform = T

    res = asm.solve(backend=backend)
    assert res.converged is True
    assert mc.residual() < 1e-6
    assert np.allclose(fa.transform_world, fb.transform_world, atol=1e-5)
    assert instance_dof(asm, inst_b).n_free == 0


def test_4802_frame_lookup_errors_and_origin_frame() -> None:
    """inst.frame supports ORIGIN, CoordinateSystem objects, explicit vectors, and errors."""
    part = _make_part('p')
    csys = part.coordinate_system(
        origin=(10.0 * mm, 0.0 * mm, 0.0 * mm),
        x_axis=part.axis.X,
        name='CS1',
    )
    asm = Assembly('frame-errors')
    inst = _add_part(asm, part, 'inst')

    f_orig = inst.frame('ORIGIN')
    assert np.allclose(f_orig.transform_local, np.eye(4))

    f_obj = inst.frame(csys)
    assert f_obj.name == 'CS1'
    assert np.allclose(f_obj.origin_local, [0.01, 0.0, 0.0])

    with pytest.raises(ValueError, match='not found'):
        inst.frame('DOES_NOT_EXIST')

    with pytest.raises(TypeError, match='FrameRef'):
        asm.mate_frame(inst.face('+Z'), inst.frame('ORIGIN'))  # type: ignore[arg-type]
