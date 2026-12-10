"""Read-only per-instance freedom. Plain tier. No solve."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from kenforma.assembly import Assembly, PartInstance
from kenforma.assembly.dof import instance_dof
from kenforma.assembly.solver import _GLOBAL_CACHE, _mate_value_fingerprint
from kenforma.units import UnitSystem

_UNITS = UnitSystem('mm', 'degree')


def _instance(name: str) -> PartInstance:
    return PartInstance(
        name=name, source_path=Path(f'{name}.kenforma'),
        part=None, units=_UNITS)


def _assembly(name: str, *instances) -> Assembly:
    assembly = Assembly(name, _UNITS, base_path=Path('/tmp'))
    assembly._instances.extend(instances)
    return assembly


def _parallel(vectors, axis) -> bool:
    direction = np.asarray(axis, dtype=float)
    direction = direction / np.linalg.norm(direction)
    return any(
        abs(float(np.dot(vector, direction))) > 1.0 - 1e-6
        for vector in vectors)


def test_a_free_instance_has_six_axes():
    assembly = _assembly('dof-free', _instance('solo'))
    dof = instance_dof(assembly, assembly.instances[0])
    assert dof.n_free == 6
    assert len(dof.free_translations) == 3
    assert len(dof.free_rotations) == 3
    assert _parallel(dof.free_translations, (1, 0, 0))
    assert _parallel(dof.free_translations, (0, 1, 0))
    assert _parallel(dof.free_translations, (0, 0, 1))
    assert _parallel(dof.free_rotations, (1, 0, 0))
    assert _parallel(dof.free_rotations, (0, 0, 1))


def test_coincident_planes_leave_two_slides_and_a_spin():
    """A flush of two planes.

    ``MateType.COINCIDENT`` is only the signed gap. The parallel
    residual keeps the normals aligned. Together the Jacobian nullity
    is the in-plane slides and the spin about the normal.
    """
    base, free = _instance('base'), _instance('free')
    assembly = _assembly('dof-flush', base, free)
    assembly.mate_fixed(base)
    assembly.mate_coincident(base.face('+Z'), free.face('-Z'))
    assembly.mate_parallel(base.face('+Z'), free.face('-Z'))
    dof = instance_dof(assembly, free)
    assert dof.n_free == 3
    assert len(dof.free_translations) == 2
    assert len(dof.free_rotations) == 1
    assert all(abs(vector[2]) < 1e-6 for vector in dof.free_translations)
    cross = np.cross(dof.free_translations[0], dof.free_translations[1])
    assert abs(float(np.linalg.norm(cross))) > 0.5
    assert _parallel(dof.free_rotations, (0, 0, 1))


def test_concentric_leaves_the_axis():
    base, free = _instance('base'), _instance('free')
    assembly = _assembly('dof-bore', base, free)
    assembly.mate_fixed(base)
    assembly.mate_concentric(base.axis('Z'), free.axis('Z'))
    dof = instance_dof(assembly, free)
    assert dof.n_free == 2
    assert len(dof.free_translations) == 1
    assert len(dof.free_rotations) == 1
    assert _parallel(dof.free_translations, (0, 0, 1))
    assert _parallel(dof.free_rotations, (0, 0, 1))


def test_a_grounded_or_fixed_instance_has_no_freedom():
    anchored = _instance('anchored')
    assembly = _assembly('dof-fixed', anchored)
    assembly.mate_fixed(anchored)
    assert instance_dof(assembly, anchored).n_free == 0
    assert instance_dof(assembly, anchored).free_translations == ()
    assert instance_dof(assembly, anchored).free_rotations == ()

    stayed, moved = _instance('stayed'), _instance('moved')
    moved.transform = np.eye(4)
    moved.transform[:3, 3] = (0.01, 0.0, 0.0)
    inferred = _assembly('dof-ground', stayed, moved)
    grounded = instance_dof(inferred, stayed)
    assert grounded.n_free == 0
    assert instance_dof(inferred, moved).n_free == 6
    assert not hasattr(inferred, '_inferred_fixed_names')


def _pair():
    base, free = _instance('base'), _instance('free')
    assembly = _assembly('dof-pair', base, free)
    assembly.mate_fixed(base)
    return assembly, base, free


def _point(offset):
    return np.asarray(offset, dtype=float)


def _set_euler(instance, angles):
    from scipy.spatial.transform import Rotation
    transform = np.eye(4)
    transform[:3, :3] = Rotation.from_euler('XYZ', angles).as_matrix()
    instance.transform = transform


def _expect(dof, n_free, n_translations, n_rotations):
    assert dof.n_free == n_free
    assert len(dof.free_translations) == n_translations
    assert len(dof.free_rotations) == n_rotations
    assert len(dof.free_translations) + len(dof.free_rotations) == dof.n_free
    assert len(dof.free_twists) == dof.n_free
    if dof.free_twists:
        twists = np.stack(
            [np.asarray(twist, dtype=float) for twist in dof.free_twists],
            axis=1)
        assert np.allclose(twists.T @ twists, np.eye(dof.n_free), atol=1e-8)
    _orthonormal(dof.free_translations)
    _orthonormal(dof.free_rotations)


def _orthonormal(vectors):
    if not vectors:
        return
    matrix = np.stack([np.asarray(vector, dtype=float) for vector in vectors], axis=1)
    gram = matrix.T @ matrix
    assert np.allclose(gram, np.eye(len(vectors)), atol=1e-8)


def test_coincident_only_leaves_two_slides_and_one_spin():
    assembly, base, free = _pair()
    assembly.mate_coincident(base.face('+Z'), free.face('-Z'))
    dof = instance_dof(assembly, free)
    _expect(dof, 3, 2, 1)
    assert all(abs(vector[2]) < 1e-6 for vector in dof.free_translations)
    assert _parallel(dof.free_rotations, (0.0, 0.0, 1.0))


def test_a_revolute_is_one_rotation_on_and_off_the_origin():
    for offset in ((0.0, 0.0, 0.0), (0.1, 0.05, 0.0)):
        assembly, base, free = _pair()
        point = _point(offset)
        assembly.mate_concentric(
            base.axis('Z', point=point), free.axis('Z', point=point))
        assembly.mate_coincident(base.face('+Z'), free.face('-Z'))
        dof = instance_dof(assembly, free)
        _expect(dof, 1, 0, 1)
        assert dof.free_translations == ()
        assert _parallel(dof.free_rotations, (0.0, 0.0, 1.0))


def test_an_off_axis_bolt_keeps_a_slide_and_a_spin():
    assembly, base, free = _pair()
    point = _point((0.1, 0.05, 0.0))
    assembly.mate_concentric(
        base.axis('Z', point=point), free.axis('Z', point=point))
    dof = instance_dof(assembly, free)
    _expect(dof, 2, 1, 1)
    assert _parallel(dof.free_translations, (0.0, 0.0, 1.0))
    assert _parallel(dof.free_rotations, (0.0, 0.0, 1.0))


def test_a_far_revolute_stays_one_spin_about_z():
    for distance in (1e3, 1e4):
        assembly, base, free = _pair()
        point = _point((distance, 0.0, 0.0))
        assembly.mate_concentric(
            base.axis('Z', point=point), free.axis('Z', point=point))
        assembly.mate_coincident(base.face('+Z'), free.face('-Z'))
        dof = instance_dof(assembly, free)
        _expect(dof, 1, 0, 1)
        assert dof.free_translations == ()
        assert _parallel(dof.free_rotations, (0.0, 0.0, 1.0))


def test_a_locked_instance_stays_locked_at_ry_90():
    def locked(angles):
        assembly, base, free = _pair()
        assembly.mate_concentric(base.axis('Z'), free.axis('Z'))
        assembly.mate_coincident(base.face('+Z'), free.face('-Z'))
        pin = _point((0.02, 0.01, 0.0))
        assembly.mate_concentric(
            base.axis('Z', point=pin), free.axis('Z', point=pin))
        if angles is not None:
            _set_euler(free, angles)
        return instance_dof(assembly, free)

    _expect(locked(None), 0, 0, 0)
    _expect(locked((0.3, np.pi / 2.0, 0.2)), 0, 0, 0)


def test_axes_stay_orthonormal_away_from_the_identity():
    assembly, base, free = _pair()
    assembly.mate_coincident(base.face('+Z'), free.face('-Z'))
    angles = (0.5, 0.7, 0.2)
    _set_euler(base, angles)
    _set_euler(free, angles)
    dof = instance_dof(assembly, free)
    _expect(dof, 3, 2, 1)

    bystander = _instance('bystander')
    _set_euler(bystander, (1.0, -0.4, 2.0))
    loose = _assembly('dof-bystander', bystander)
    _expect(instance_dof(loose, bystander), 6, 3, 3)


def test_the_pose_and_the_warm_start_cache_stay_put():
    base, free = _instance('base'), _instance('free')
    free.transform = np.eye(4)
    free.transform[:3, 3] = (0.002, -0.001, 0.004)
    assembly = _assembly('dof-readonly', base, free)
    assembly.mate_fixed(base)
    assembly.mate_concentric(base.axis('Z'), free.axis('Z'))
    poses = {
        item.name: np.array(item.transform, dtype=float, copy=True)
        for item in assembly.instances
    }
    sentinel = np.arange(6, dtype=float)
    values = _mate_value_fingerprint(assembly)
    key = _GLOBAL_CACHE.key(assembly)
    cache = _GLOBAL_CACHE._cache
    previous = cache.get(key)
    cache[key] = (sentinel.copy(), values)
    snapshot_keys = set(cache)
    snapshot_ids = {item: id(cache[item]) for item in cache}
    try:
        instance_dof(assembly, free)
        instance_dof(assembly, base)
        for item in assembly.instances:
            assert np.array_equal(item.transform, poses[item.name])
        assert not hasattr(assembly, '_inferred_fixed_names')
        assert set(cache) == snapshot_keys
        for item in snapshot_keys:
            assert id(cache[item]) == snapshot_ids[item]
        stored = cache[key]
        assert isinstance(stored, tuple) and len(stored) == 2
        assert np.array_equal(stored[0], sentinel)
        assert stored[1] == values
    finally:
        if previous is None:
            cache.pop(key, None)
        else:
            cache[key] = previous
