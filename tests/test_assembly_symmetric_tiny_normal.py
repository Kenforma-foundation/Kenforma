"""SYMMETRIC mate: a raw plane normal is unitized, and huge normals do
not overflow (#4214 Kernel review N1, N3, N4).

N1: the SYMMETRIC residual dots the offset with the stored plane normal,
so a raw ``FaceRef`` plane normal of length 1e-9 scaled a 20 mm miss
under the solver tolerance and reported CONVERGED with the part
unmoved. ``mate_symmetric`` now stores a unit plane normal.
N3: ``np.linalg.norm`` of a normal like [1e200, 1e200, 0] overflowed to
inf, so ``face()`` stored a zero normal. The norm is now scaled first.
N4: the floor (exactly 1e-12 is accepted), NaN in a non-x component,
and a refused ``mate_symmetric`` records nothing.
"""

from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pytest

import kenforma.assembly as kasm
from kenforma.assembly import Assembly, FaceRef, PartInstance
from kenforma.assembly.solver import _GLOBAL_CACHE, solve_assembly
from kenforma.units import UnitSystem, mm

_UNITS = UnitSystem('mm', 'degree')
_MIRROR_TOL_M = 1e-8
_A_X_M = 0.010
_B_START = (0.030, 0.004, 0.005)


def _instance(name):
    return PartInstance(name=name, source_path=Path(f'{name}.kenforma'),
                        part=None, units=_UNITS)


def _raw(inst, name, normal, point=(0.0, 0.0, 0.0)):
    """A FaceRef that does not go through PartInstance.face()."""
    return FaceRef(instance=inst, name=name,
                   normal_local=np.asarray(normal, dtype=float),
                   point_local=np.asarray(point, dtype=float))


def _three(name):
    asm = Assembly(name, _UNITS, base_path=Path('/tmp'))
    plane, a, b = _instance('plane'), _instance('left'), _instance('right')
    asm._instances.extend((plane, a, b))
    asm.mate_fixed(plane, name='ground_plane')
    asm.mate_fixed(a, name='ground_left')
    a.translate(_A_X_M * 1000.0 * mm, 0.0 * mm, 0.0 * mm)
    b.translate(_B_START[0] * 1000.0 * mm, _B_START[1] * 1000.0 * mm,
                _B_START[2] * 1000.0 * mm)
    return asm, plane, a, b


def _world_x(inst):
    return float((inst.transform @ np.array([0.0, 0.0, 0.0, 1.0]))[0])


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
@pytest.mark.parametrize('length', [1e-11, 1e-9, 1e-6, 1e-5])
def test_tiny_raw_plane_normal_still_mirrors(backend, length):
    asm, plane, a, b = _three(f'tiny_{backend}_{length:g}')
    mc = asm.mate_symmetric(_raw(a, '+X', [1.0, 0.0, 0.0]),
                            _raw(b, '+X', [1.0, 0.0, 0.0]),
                            _raw(plane, 'plane', [length, 0.0, 0.0]),
                            name='sym')
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend)
    assert result.converged, result.summary()
    # B must land at the mirror of A (x = -10 mm), not stay at 30 mm.
    assert abs(_world_x(b) - (-_A_X_M)) <= _MIRROR_TOL_M, _world_x(b)
    np.testing.assert_allclose(mc.entity_plane.normal_local, [1.0, 0.0, 0.0],
                               atol=1e-15)


def test_tiny_raw_plane_residual_is_metres():
    asm, plane, a, b = _three('tiny_residual')
    mc = asm.mate_symmetric(_raw(a, '+X', [1.0, 0.0, 0.0]),
                            _raw(b, '+X', [1.0, 0.0, 0.0]),
                            _raw(plane, 'plane', [1e-9, 0.0, 0.0]),
                            name='sym')
    # mid x = (10 + 30) / 2 = 20 mm off the plane.
    assert mc.residual() == pytest.approx(0.020, abs=1e-12)


def test_unit_raw_plane_is_stored_as_given():
    """Guard: a plane that is already unit keeps its FaceRef object."""
    asm, plane, a, b = _three('unit_identity')
    fp = _raw(plane, 'plane', [0.6, 0.8, 0.0])
    mc = asm.mate_symmetric(_raw(a, '+X', [1.0, 0.0, 0.0]),
                            _raw(b, '+X', [1.0, 0.0, 0.0]), fp, name='sym')
    assert mc.entity_plane is fp


def test_non_unit_raw_plane_leaves_the_callers_face_ref_alone():
    asm, plane, a, b = _three('caller_untouched')
    fp = _raw(plane, 'plane', [3.0, 0.0, 0.0])
    mc = asm.mate_symmetric(_raw(a, '+X', [1.0, 0.0, 0.0]),
                            _raw(b, '+X', [1.0, 0.0, 0.0]), fp, name='sym')
    np.testing.assert_array_equal(fp.normal_local, [3.0, 0.0, 0.0])
    np.testing.assert_allclose(mc.entity_plane.normal_local, [1.0, 0.0, 0.0],
                               atol=1e-15)
    assert mc.entity_plane.instance is plane
    assert mc.entity_plane.name == 'plane'
    np.testing.assert_array_equal(mc.entity_plane.point_local, fp.point_local)


@pytest.mark.parametrize('normal, unit', [
    ([1e200, 1e200, 0.0], [2 ** -0.5, 2 ** -0.5, 0.0]),
    ([1e300, 0.0, 0.0], [1.0, 0.0, 0.0]),
    ([0.0, -1.7e308, 1.7e308], [0.0, -(2 ** -0.5), 2 ** -0.5]),
])
def test_face_unitizes_a_huge_normal(normal, unit):
    face = _instance('p').face('plane', normal=np.array(normal),
                               point=np.array([0.0, 0.0, 0.0]))
    np.testing.assert_allclose(face.normal_local, unit, atol=1e-15)


def test_mate_symmetric_unitizes_a_huge_raw_plane_normal():
    asm, plane, a, b = _three('huge_raw')
    mc = asm.mate_symmetric(_raw(a, '+X', [1.0, 0.0, 0.0]),
                            _raw(b, '+X', [1.0, 0.0, 0.0]),
                            _raw(plane, 'plane', [1e300, 0.0, 0.0]),
                            name='sym')
    np.testing.assert_allclose(mc.entity_plane.normal_local, [1.0, 0.0, 0.0],
                               atol=1e-15)


@pytest.mark.parametrize('normal', [
    [1e200, 1e200, 0.0],
    [1e300, 0.0, 0.0],
    [0.0, -1.7e308, 1.7e308],
])
def test_huge_normal_raises_no_overflow_warning(normal):
    # #4243 Kernel N1: the floor check scales by the largest component,
    # so a huge finite normal never overflows in np.linalg.norm and
    # numpy emits no RuntimeWarning on the face() or mate_symmetric path.
    asm, plane, a, b = _three('huge_no_warning')
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        face = _instance('p').face('plane', normal=np.array(normal),
                                   point=np.zeros(3))
        mc = asm.mate_symmetric(_raw(a, '+X', [1.0, 0.0, 0.0]),
                                _raw(b, '+X', [1.0, 0.0, 0.0]),
                                _raw(plane, 'plane', normal), name='sym')
    np.testing.assert_allclose(np.linalg.norm(face.normal_local), 1.0,
                               atol=1e-15)
    np.testing.assert_allclose(np.linalg.norm(mc.entity_plane.normal_local),
                               1.0, atol=1e-15)


@pytest.mark.parametrize('length', [1e-12, 1e-11])
def test_face_accepts_a_normal_at_the_floor(length):
    face = _instance('p').face('plane', normal=np.array([length, 0.0, 0.0]),
                               point=np.array([0.0, 0.0, 0.0]))
    np.testing.assert_allclose(face.normal_local, [1.0, 0.0, 0.0], atol=1e-15)


def test_face_accepts_a_diagonal_over_the_floor_with_small_components():
    # Each component is under 1e-12, but the length (1.13e-12) is not.
    face = _instance('p').face('plane', normal=np.array([0.8e-12, 0.8e-12, 0.0]),
                               point=np.zeros(3))
    np.testing.assert_allclose(face.normal_local, [2 ** -0.5, 2 ** -0.5, 0.0],
                               atol=1e-15)


def test_face_refuses_just_under_the_floor_on_a_diagonal():
    v = np.full(3, 0.99e-12 / np.sqrt(3.0))
    with pytest.raises(ValueError) as exc:
        _instance('p').face('plane', normal=v, point=np.zeros(3))
    assert str(exc.value) == kasm.FACE_DEGENERATE_NORMAL


@pytest.mark.parametrize('normal', [[0.0, 0.0, np.nan], [1.0, np.inf, 0.0]])
def test_face_refuses_non_finite_in_any_component(normal):
    with pytest.raises(ValueError) as exc:
        _instance('p').face('plane', normal=np.array(normal), point=np.zeros(3))
    assert str(exc.value) == kasm.FACE_DEGENERATE_NORMAL


def test_refused_mate_symmetric_records_nothing():
    asm, plane, a, b = _three('refused')
    before = list(asm.mates)
    with pytest.raises(ValueError) as exc:
        asm.mate_symmetric(_raw(a, '+X', [1.0, 0.0, 0.0]),
                           _raw(b, '+X', [1.0, 0.0, 0.0]),
                           _raw(plane, 'plane', [0.0, 0.0, 1e-16]),
                           name='sym')
    assert str(exc.value) == kasm.SYMMETRIC_DEGENERATE_NORMAL
    assert list(asm.mates) == before
