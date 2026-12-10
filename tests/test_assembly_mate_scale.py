"""
Warm-start + sparse path selection for large-assembly mate solves.

G13 / #2615. ``solve_assembly`` keeps the public signature except the
Lead-ruled default ``backend='auto'``. That name is dense below
``_SPARSE_AUTO_MIN_MATES``, and sparse at or above it when every mate
kind is one the sparse Jacobian implements. An explicit ``dense``
stays dense at every size. Small assemblies stay on the dense path
so current mate tests keep their recorded poses.

The fast tests pin that pick, K1 threshold agreement against
``backend='numpy'``, K2 failure modes, mixed-kind dense stay, and
auto fallback on a sparse build error. The scale test is the #2615
10k-mate case; it is opt-in (``scale``) because the open is over the
default PR budget.

OSQP is not selected and is not imported.

Run with:
    pytest tests/test_assembly_mate_scale.py -v
    pytest tests/test_assembly_mate_scale.py -v -m scale --run-scale
"""

from __future__ import annotations

import re
import sys
import warnings
from pathlib import Path

import numpy as np
import pytest
import scipy.sparse.linalg as spla

from kenforma.assembly import Assembly, PartInstance
from kenforma.assembly.solver import (
    _GLOBAL_CACHE,
    _SPARSE_AUTO_KIND_NAMES,
    _SPARSE_AUTO_MIN_MATES,
    _WARM_CACHE_MAX,
    _assembly_is_floppy,
    _compute_residuals,
    _mate_value_fingerprint,
    _pack_pose,
    _reset_auto_fallback_warned,
    _select_backend,
    last_solve_split,
    solve_assembly,
)
from kenforma.units import UnitSystem, meter


_UNITS = UnitSystem('inch', 'degree')
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / 'scripts') not in sys.path:
    sys.path.insert(0, str(ROOT / 'scripts'))

# Existing backend-agreement pose bound (tests/test_assembly_solve_backend.py).
# Do not loosen.
_AGREE_ATOL = 1e-6

# #2615 case: grouped synthetic with ≥10k mates. Same generator as
# scripts/run_benchmark.py. Recorded 2026-09-29 on this box, no JAX.
#
# Before (main 0d922479, backend='dense', 45 s SIGALRM): timed out.
#   n_instances=4763  n_mates=10001  n_iter=—  residual=—  wall>45 s
# After (this PR, default name auto-selects sparse-lm):
#   n_iter=3  residual=1.168e-12  solve_time_ms=787  warm re-solve
#   n_iter=0  residual=1.168e-12  solve_time_ms=637  warm_start=True
# Distinct 10k open ladder (the file-backed #2615 case, 19999 mates):
#   open_to_interactive=63.926 s  part_build=52.563 s  solve=1.675 s
#   n_iter=3  residual=6.893e-16  backend=sparse-lm  (budget 600 s)
ISSUE_2615_N_INSTANCES = 4763
ISSUE_2615_N_MATES = 10001
ISSUE_2615_BEFORE = {
    'n_iter': None,
    'residual': None,
    'wall_s': 45.0,
    'timed_out': True,
    'budget_s': 45,
    'gradient_backend': 'dense',
}
ISSUE_2615_AFTER = {
    'n_iter': 3,
    'residual': 1.1680165513180997e-12,
    'solve_time_ms': 786.5413929999931,
    'warm_n_iter': 0,
    'warm_solve_time_ms': 637.0213580000268,
    'gradient_backend': 'sparse-lm',
}


def _instance(name: str) -> PartInstance:
    return PartInstance(
        name=name, source_path=Path(f'{name}.kenforma'),
        part=None, units=_UNITS,
    )


def _two_plate(name: str) -> Assembly:
    """Three mates. Well under the auto-sparse threshold."""
    asm = Assembly(name, _UNITS, base_path=Path('/tmp'))
    a, b = _instance('a'), _instance('b')
    asm._instances.extend((a, b))
    asm.mate_fixed(a, name='anchor')
    b.transform = np.eye(4)
    b.transform[:3, 3] = [0.003, -0.002, 0.004]
    asm.mate_coincident(
        a.face('+Z', point=np.array([0.0, 0.0, 0.005])),
        b.face('-Z', point=np.array([0.0, 0.0, -0.005])),
        name='flush',
    )
    asm.mate_concentric(a.axis('Z'), b.axis('Z'), name='bore')
    return asm


def _bolted_chain(n: int, name: str, *, register: bool = False) -> Assembly:
    """FIXED plus concentric and coincident per joint.

    ``1 + 2*(n-1)`` mates, or ``1 + 3*(n-1)`` with ``register=True``.
    The unregistered chain leaves spin about Z free — assert residuals
    or poses modulo that spin, not raw poses.

    ``register=True`` is a fixture defect, not a solver branch. The
    extra ±X coincident wants a +0.01 face gap while the concentric
    axes sit at x=0.02 (a 0 x shift). Those fight; a 180° leftover
    spin remains and numpy can stall. Do not use it as a unique-pose
    clock. ``_registered_chain_padded`` clocks with ALIGNED on X.
    """
    asm = Assembly(name, _UNITS, base_path=Path('/tmp'))
    insts = [_instance(f'p{i}') for i in range(n)]
    asm._instances.extend(insts)
    asm.mate_fixed(insts[0], name='anchor')
    for i in range(1, n):
        T = np.eye(4)
        T[0, 3] = 0.002 * np.sin(i * 0.7)
        T[1, 3] = 0.002 * np.cos(i * 1.3)
        T[2, 3] = i * 0.012
        insts[i].transform = T
        asm.mate_concentric(
            insts[i - 1].axis('Z', point=np.array([0.02, 0.0, 0.0])),
            insts[i].axis('Z', point=np.array([0.02, 0.0, 0.0])),
            name=f'bolt{i}',
        )
        asm.mate_coincident(
            insts[i - 1].face('+Z', point=np.array([0.0, 0.0, 0.005])),
            insts[i].face('-Z', point=np.array([0.0, 0.0, -0.005])),
            name=f'flush{i}',
        )
        if register:
            asm.mate_coincident(
                insts[i - 1].face('+X', point=np.array([0.005, 0.0, 0.0])),
                insts[i].face('-X', point=np.array([-0.005, 0.0, 0.0])),
                name=f'reg{i}',
            )
    return asm


def _threshold_family(
    n_mates: int, name: str, *, register: bool = False,
) -> Assembly:
    """Two-plate family padded with FIXED mates to exactly ``n_mates``.

    One free instance. Extra FIXED mates sit on the ground so they add
    no residual rows; they only move ``len(mates)`` across the auto
    threshold. Without ``register`` the bolt spin about Z stays free —
    assert residuals, not raw poses. The 255-mate default is dense
    L-BFGS-B; a 128-instance chain on that path is finite-diff without
    JAX and is not a default-tier test.
    """
    asm = Assembly(name, _UNITS, base_path=Path('/tmp'))
    a, b = _instance('a'), _instance('b')
    asm._instances.extend((a, b))
    asm.mate_fixed(a, name='anchor')
    b.transform = np.eye(4)
    b.transform[:3, 3] = [0.003, -0.002, 0.004]
    asm.mate_coincident(
        a.face('+Z', point=np.array([0.0, 0.0, 0.005])),
        b.face('-Z', point=np.array([0.0, 0.0, -0.005])),
        name='flush',
    )
    asm.mate_concentric(a.axis('Z'), b.axis('Z'), name='bore')
    if register:
        # Concentric + flush leave spin about Z free. ALIGNED on X
        # clocks the free instance so the well-constrained K1 case
        # has a unique pose to compare with numpy.
        asm.mate_aligned(a.axis('X'), b.axis('X'), name='clock')
    pad = 0
    while asm.n_mates < n_mates:
        pad += 1
        asm.mate_fixed(a, name=f'pad_fixed{pad}')
    assert asm.n_mates == n_mates
    return asm


def _copy_start_poses(src: Assembly, dst: Assembly) -> None:
    for a, b in zip(src.instances, dst.instances):
        b.transform = a.transform.copy()


def _poses(asm: Assembly) -> dict[str, np.ndarray]:
    return {i.name: i.transform.copy() for i in asm.instances}


def _restore_poses(asm: Assembly, poses: dict[str, np.ndarray]) -> None:
    for inst in asm.instances:
        inst.transform = poses[inst.name].copy()


def _residual_parity(left, right) -> None:
    """Same contract as the shipped dense/sparse residual check."""
    assert left.residual < 1e-6
    assert right.residual < 1e-6


# ── Path selection (no solve of a large dense system) ────────────────────────


def test_select_backend_auto_stays_dense_below_threshold():
    assert _select_backend('auto', _SPARSE_AUTO_MIN_MATES - 1) == 'dense'
    assert _select_backend('auto', 3) == 'dense'
    assert _select_backend('dense', _SPARSE_AUTO_MIN_MATES - 1) == 'dense'
    assert _select_backend('dense', 3) == 'dense'


def test_select_backend_auto_switches_at_the_threshold():
    supported = list(_SPARSE_AUTO_KIND_NAMES)
    assert _select_backend('auto', _SPARSE_AUTO_MIN_MATES, supported) == 'sparse'
    assert _select_backend('auto', ISSUE_2615_N_MATES, supported) == 'sparse'
    # Vacuous kinds: every (absent) kind is supported.
    assert _select_backend('auto', _SPARSE_AUTO_MIN_MATES) == 'sparse'


def test_select_backend_explicit_dense_stays_dense():
    n = ISSUE_2615_N_MATES
    assert _select_backend('dense', _SPARSE_AUTO_MIN_MATES) == 'dense'
    assert _select_backend('dense', n) == 'dense'


def test_select_backend_does_not_override_explicit_names():
    n = ISSUE_2615_N_MATES
    assert _select_backend('sparse', n) == 'sparse'
    assert _select_backend('numpy', n) == 'numpy'
    # OSQP stays opt-in. Auto-select must not pick it.
    assert _select_backend('osqp', n) == 'osqp'
    assert _select_backend('auto', n) != 'osqp'
    assert _select_backend('dense', n) != 'osqp'


def test_select_backend_auto_switches_on_landed_kinds():
    n = _SPARSE_AUTO_MIN_MATES
    assert _select_backend('auto', n, ['FIXED', 'HINGE']) == 'sparse'
    assert _select_backend('auto', n, ['HINGE', 'MIDPLANE']) == 'sparse'
    assert _select_backend('auto', n, ['TANGENT']) == 'sparse'
    assert _select_backend('auto', n, ['COINCIDENT', 'TANGENT']) == 'sparse'


def test_select_backend_auto_stays_dense_on_unsupported_kinds():
    n = _SPARSE_AUTO_MIN_MATES
    assert _select_backend('auto', n, ['FUTUREKIND']) == 'dense'
    assert _select_backend('auto', n + 1, ['HINGE', 'FUTUREKIND']) == 'dense'
    assert _select_backend('auto', n, ['COINCIDENT', 'FUTUREKIND']) == 'dense'


def _current_mate_fixture_counts() -> dict[str, int]:
    """n_mates for assemblies today's default-tier mate tests treat as fixtures."""
    root = Path(__file__).resolve().parents[1]
    counts = {
        'two_plate': _two_plate('scan_two_plate').n_mates,
    }
    mate_call = re.compile(
        r'\.mate_(?:fixed|coincident|aligned|concentric|distance|offset|'
        r'angle|parallel|perpendicular|tangent|hinge|midplane)\s*\('
    )
    for path in sorted((root / 'examples').rglob('*.kenforma')):
        text = path.read_text(encoding='utf-8')
        if 'Assembly(' not in text:
            continue
        # Loop-built assemblies are counted via their owner tests below.
        if re.search(r'^\s*for .+ in .+:', text, re.M) and 'assembly.mate_' in text:
            continue
        n = len(mate_call.findall(text))
        if n:
            counts[path.name] = n
    tj = (root / 'tests' / 'test_micro_turbojet.py').read_text(encoding='utf-8')
    turbo = re.search(r'^N_MATES = (\d+)', tj, re.M)
    assert turbo, 'micro_turbojet N_MATES pin moved'
    counts['micro_turbojet'] = int(turbo.group(1))
    star = (root / 'tests' / 'test_starfighter.py').read_text(encoding='utf-8')
    pinned = re.search(
        r'assert assembly\.n_mates == (\d+)\s+# 3 per wing', star)
    assert pinned, 'starfighter n_mates pin moved'
    counts['starfighter'] = int(pinned.group(1))
    return counts


def test_threshold_is_above_every_current_mate_fixture():
    """256 stays above every current mate fixture, scanned not hardcoded."""
    counts = _current_mate_fixture_counts()
    assert counts
    over = {name: n for name, n in counts.items() if n >= _SPARSE_AUTO_MIN_MATES}
    assert not over, f'fixtures at or above the auto-sparse threshold: {over}'
    assert max(counts.values()) < _SPARSE_AUTO_MIN_MATES
    assert _SPARSE_AUTO_MIN_MATES == 256


def test_warm_cache_key_includes_mate_kinds():
    same = 'cache_kinds'
    a = _two_plate(same)
    b = Assembly(same, _UNITS, base_path=Path('/tmp'))
    insts = [_instance('a'), _instance('b')]
    b._instances.extend(insts)
    b.mate_fixed(insts[0], name='anchor')
    b.mate_hinge(
        insts[0].face('+Z', point=np.array([0.0, 0.0, 0.005])),
        insts[1].face('-Z', point=np.array([0.0, 0.0, -0.005])),
        name='nest',
    )
    b.mate_midplane(insts[0].face('+Y'), insts[1].face('+Y'), name='center')
    ka, kb = _GLOBAL_CACHE.key(a), _GLOBAL_CACHE.key(b)
    # Distinct documents (two Assembly objects) never share a key,
    # even when the assembly name and instance names match.
    assert ka[0] != kb[0]
    assert ka[1] == kb[1] == same
    assert ka[2] == kb[2]
    assert ka[3] != kb[3]
    kinds_b = tuple(item[2] for item in kb[3])
    assert 'HINGE' in kinds_b
    assert 'MIDPLANE' in kinds_b


def test_f5_rebuild_of_the_same_document_stays_warm():
    """Two Assembly objects, one host token: simulated F5 stays warm."""
    token = 'doc-' + 'f5-same'
    first = _two_plate('f5_rebuild')
    first._warm_document_id = token
    _GLOBAL_CACHE.clear(first)
    cold = solve_assembly(first, backend='numpy')
    assert cold.converged, cold.summary()
    assert cold.warm_start is False
    rebuilt = _two_plate('f5_rebuild')
    rebuilt._warm_document_id = 'doc-f5-same'
    assert rebuilt._warm_document_id == token
    assert _GLOBAL_CACHE.key(first) == _GLOBAL_CACHE.key(rebuilt)
    assert _GLOBAL_CACHE.key(first)[0] == token
    assert _GLOBAL_CACHE.get(rebuilt) is not None
    warm = solve_assembly(rebuilt, backend='numpy')
    assert warm.converged, warm.summary()
    assert warm.warm_start is True


def test_same_name_different_document_tokens_do_not_share_seeds():
    """Equal assembly names, different host tokens: never share a seed."""
    a = _two_plate('shared_doc_name')
    b = _two_plate('shared_doc_name')
    a._warm_document_id = 'token-A'
    b._warm_document_id = 'token-B'
    assert _GLOBAL_CACHE.key(a) != _GLOBAL_CACHE.key(b)
    assert _GLOBAL_CACHE.key(a)[1] == _GLOBAL_CACHE.key(b)[1] == 'shared_doc_name'
    assert _GLOBAL_CACHE.key(a)[0] == 'token-A'
    assert _GLOBAL_CACHE.key(b)[0] == 'token-B'
    a.instances[1].transform[:3, 3] = [0.010, 0.020, 0.030]
    b.instances[1].transform[:3, 3] = [-0.040, 0.050, -0.060]
    _GLOBAL_CACHE.clear(a)
    _GLOBAL_CACHE.clear(b)
    first_a = solve_assembly(a, backend='numpy')
    assert first_a.converged, first_a.summary()
    assert _GLOBAL_CACHE.get(b) is None
    first_b = solve_assembly(b, backend='numpy')
    assert first_b.converged, first_b.summary()
    assert first_b.warm_start is False


def test_recycled_id_does_not_inherit_a_stale_seed():
    """Drop doc A; a later object must not read A's seed (#2844 class)."""
    import gc

    a = _two_plate('recycle')
    _GLOBAL_CACHE.clear(a)
    first = solve_assembly(a, backend='numpy')
    assert first.converged, first.summary()
    key_a = _GLOBAL_CACHE.key(a)
    doc_a = key_a[0]
    assert doc_a != id(a)
    assert isinstance(doc_a, tuple) and doc_a[0] == 'fallback'
    seed = _GLOBAL_CACHE.get(a)
    assert seed is not None
    del a
    gc.collect()
    len(_GLOBAL_CACHE)
    with _GLOBAL_CACHE._lock:
        leftover = [k for k in _GLOBAL_CACHE._cache if k and k[0] == doc_a]
    assert leftover == []

    b = _two_plate('recycle')
    real_key = _GLOBAL_CACHE.key(b)
    assert real_key[0] != id(b)
    assert real_key[0] != doc_a
    stale = seed.copy()
    stale[:] = 999.0
    id_key = (id(b),) + real_key[1:]
    with _GLOBAL_CACHE._lock:
        _GLOBAL_CACHE._cache[id_key] = (stale, _mate_value_fingerprint(b))
    try:
        assert _GLOBAL_CACHE.get(b) is None
        assert _GLOBAL_CACHE.key(b)[0] != id(b)
    finally:
        with _GLOBAL_CACHE._lock:
            _GLOBAL_CACHE._cache.pop(id_key, None)


def test_two_documents_do_not_share_a_warm_seed():
    """Same assembly name and instance names, two open documents."""
    a = _two_plate('shared_doc_name')
    b = _two_plate('shared_doc_name')
    assert _GLOBAL_CACHE.key(a) != _GLOBAL_CACHE.key(b)
    assert _GLOBAL_CACHE.key(a)[1] == _GLOBAL_CACHE.key(b)[1] == 'shared_doc_name'
    a.instances[1].transform[:3, 3] = [0.010, 0.020, 0.030]
    b.instances[1].transform[:3, 3] = [-0.040, 0.050, -0.060]
    _GLOBAL_CACHE.clear(a)
    _GLOBAL_CACHE.clear(b)
    first_a = solve_assembly(a, backend='numpy')
    assert first_a.converged, first_a.summary()
    assert first_a.warm_start is False
    assert _GLOBAL_CACHE.get(b) is None
    first_b = solve_assembly(b, backend='numpy')
    assert first_b.converged, first_b.summary()
    assert first_b.warm_start is False
    second_a = solve_assembly(a, backend='numpy')
    assert second_a.warm_start is True
    second_b = solve_assembly(b, backend='numpy')
    assert second_b.warm_start is True


def test_repointed_mate_invalidates_the_warm_seed():
    """Re-binding a mate to another face must not reuse the old seed."""
    asm = _two_plate('repoint')
    flush = next(m for m in asm.mates if m.name == 'flush')
    b = asm.instances[1]
    _GLOBAL_CACHE.clear(asm)
    first = solve_assembly(asm, backend='numpy')
    assert first.converged, first.summary()
    assert first.warm_start is False
    flush.entity_b = b.face('+X', point=np.array([0.005, 0.0, 0.0]))
    assert _GLOBAL_CACHE.get(asm) is None
    second = solve_assembly(asm, backend='numpy')
    assert second.warm_start is False


def test_same_name_geometry_change_misses_the_seed():
    """Same face name, moved local point: the fingerprint must miss."""
    token = 'geom-doc'
    a = _two_plate('geom_fp')
    b = _two_plate('geom_fp')
    a._warm_document_id = token
    b._warm_document_id = token
    flush = next(m for m in b.mates if m.name == 'flush')
    flush.entity_a = b.instances[0].face(
        '+Z', point=np.array([0.001, 0.0, 0.005]),
    )
    assert _GLOBAL_CACHE.key(a)[0] == _GLOBAL_CACHE.key(b)[0] == token
    assert _GLOBAL_CACHE.key(a) != _GLOBAL_CACHE.key(b)
    _GLOBAL_CACHE.clear(a)
    first = solve_assembly(a, backend='numpy')
    assert first.converged, first.summary()
    assert _GLOBAL_CACHE.get(b) is None


def _floppy_offset(name: str):
    """FIXED + one OFFSET. Spin and in-plane slide stay free."""
    asm = Assembly(name, _UNITS, base_path=Path('/tmp'))
    a, b = _instance('a'), _instance('b')
    asm._instances.extend((a, b))
    asm.mate_fixed(a, name='anchor')
    b.transform = np.eye(4)
    b.transform[:3, 3] = [0.012, -0.008, 0.004]
    gap = asm.mate_distance(
        a.face('+Z', point=np.array([0.0, 0.0, 0.005])),
        b.face('-Z', point=np.array([0.0, 0.0, -0.005])),
        distance=0.0 * meter, name='gap',
    )
    return asm, gap


def test_floppy_value_edit_lands_where_cold_lands():
    """Under-constrained OFFSET: a value edit must not keep the old branch."""
    asm, gap = _floppy_offset('floppy_offset')
    start = _poses(asm)
    _GLOBAL_CACHE.clear(asm)
    first = solve_assembly(asm, backend='numpy')
    assert first.converged, first.summary()
    gap.offset_si = 0.003
    _restore_poses(asm, start)
    warm = solve_assembly(asm, backend='numpy')
    assert warm.converged, warm.summary()
    assert warm.warm_start is False
    warm_T = _poses(asm)
    _restore_poses(asm, start)
    _GLOBAL_CACHE.clear(asm)
    cold = solve_assembly(asm, backend='numpy')
    assert cold.converged, cold.summary()
    assert cold.warm_start is False
    cold_T = _poses(asm)
    assert set(warm_T) == set(cold_T)
    for inst_name in warm_T:
        np.testing.assert_allclose(
            warm_T[inst_name], cold_T[inst_name], rtol=0, atol=_AGREE_ATOL,
            err_msg=f'floppy warm vs cold pose {inst_name}',
        )


def _floating_pair(name: str):
    """Two free plates, locked to each other, neither grounded.

    Both sit off identity so the solver does not infer a ground.
    """
    asm = Assembly(name, _UNITS, base_path=Path('/tmp'))
    a, b = _instance('a'), _instance('b')
    asm._instances.extend((a, b))
    a.transform = np.eye(4)
    a.transform[:3, 3] = [0.004, 0.001, -0.002]
    b.transform = np.eye(4)
    b.transform[:3, 3] = [0.007, -0.003, 0.005]
    gap = asm.mate_distance(
        a.face('+Z', point=np.array([0.0, 0.0, 0.005])),
        b.face('-Z', point=np.array([0.0, 0.0, -0.005])),
        distance=0.0 * meter, name='gap',
    )
    asm.mate_concentric(a.axis('Z'), b.axis('Z'), name='bore')
    asm.mate_aligned(a.axis('X'), b.axis('X'), name='clock')
    return asm, gap


def test_floating_pair_value_edit_drops_the_seed():
    """Whole-assembly nullity sees a floating rigid pair; instance_dof does not."""
    from kenforma.assembly.dof import instance_dof

    asm, gap = _floating_pair('float_pair')
    assert instance_dof(asm, asm.instances[0]).n_free == 0
    assert instance_dof(asm, asm.instances[1]).n_free == 0
    assert _assembly_is_floppy(asm) is True
    start = _poses(asm)
    _GLOBAL_CACHE.clear(asm)
    first = solve_assembly(asm, backend='numpy')
    assert first.converged, first.summary()
    gap.offset_si = 0.003
    _restore_poses(asm, start)
    assert _GLOBAL_CACHE.get(asm) is None
    second = solve_assembly(asm, backend='numpy')
    assert second.converged, second.summary()
    assert second.warm_start is False


def _identity_grounded(name: str) -> Assembly:
    """No FIXED; a sits at identity; b is fully mated to a."""
    asm = Assembly(name, _UNITS, base_path=Path('/tmp'))
    a, b = _instance('a'), _instance('b')
    asm._instances.extend((a, b))
    b.transform = np.eye(4)
    b.transform[:3, 3] = [0.003, -0.002, 0.004]
    asm.mate_coincident(
        a.face('+Z', point=np.array([0.0, 0.0, 0.005])),
        b.face('-Z', point=np.array([0.0, 0.0, -0.005])),
        name='flush',
    )
    asm.mate_concentric(a.axis('Z'), b.axis('Z'), name='bore')
    asm.mate_aligned(a.axis('X'), b.axis('X'), name='clock')
    return asm


def test_identity_ground_is_not_floppy_and_f5_stays_warm():
    """Solver grounds the identity body; an F5 rebuild stays warm."""
    token = 'id-ground-doc'
    first = _identity_grounded('id_ground')
    first._warm_document_id = token
    assert _assembly_is_floppy(first) is False
    _GLOBAL_CACHE.clear(first)
    cold = solve_assembly(first, backend='numpy')
    assert cold.converged, cold.summary()
    rebuilt = _identity_grounded('id_ground')
    rebuilt._warm_document_id = token
    assert _assembly_is_floppy(rebuilt) is False
    warm = solve_assembly(rebuilt, backend='numpy')
    assert warm.warm_start is True


def test_floppy_check_skips_jacobian_above_the_cap(monkeypatch):
    """Above _FLOPPY_MAX_VARS the Jacobian is never built; get() is cold."""
    import kenforma.assembly.solver as s

    builds = []
    monkeypatch.setattr(
        s, '_assembly_jacobian',
        lambda *a, **k: builds.append(1) or np.zeros((1, 6)),
    )
    n_free = s._FLOPPY_MAX_VARS // 6 + 1
    monkeypatch.setattr(
        s, '_free_instances_for_floppy',
        lambda asm: [_instance(f'f{i}') for i in range(n_free)],
    )
    asm = _two_plate('floppy_cap')
    assert s._assembly_is_floppy(asm) is True
    assert builds == []
    _GLOBAL_CACHE.set(asm, np.zeros(6))
    next(m for m in asm.mates if m.name == 'flush').offset_si = 0.002
    assert _GLOBAL_CACHE.get(asm) is None
    assert builds == []


def test_finalizer_callback_is_lock_free():
    """Finalize only queues; holding the cache lock must not deadlock."""
    import threading
    from kenforma.assembly.solver import _evict_document_key

    asm = _two_plate('fin_lock')
    _GLOBAL_CACHE.set(asm, np.arange(6, dtype=float))
    doc = _GLOBAL_CACHE.key(asm)[0]
    assert _GLOBAL_CACHE.get(asm) is not None
    finished = []

    def run():
        with _GLOBAL_CACHE._lock:
            _evict_document_key(doc)
            finished.append(True)

    worker = threading.Thread(target=run)
    worker.start()
    worker.join(2.0)
    assert not worker.is_alive()
    assert finished == [True]
    assert _GLOBAL_CACHE.get(asm) is None


def test_non_str_warm_token_uses_fallback():
    """A non-str token is not stringified (that can embed an address)."""
    a = _two_plate('tok_type')
    b = _two_plate('tok_type')
    a._warm_document_id = ['not-a-str']
    b._warm_document_id = ['not-a-str']
    ka, kb = _GLOBAL_CACHE.key(a)[0], _GLOBAL_CACHE.key(b)[0]
    assert isinstance(ka, tuple) and ka[0] == 'fallback'
    assert isinstance(kb, tuple) and kb[0] == 'fallback'
    assert ka != kb


def test_runner_stamps_private_warm_document_id():
    """KenformaRunner / run_editor_buffer carry the private host token."""
    from kenforma.runner import KenformaRunner
    from kenforma.ui.runner import run_editor_buffer

    src = (
        'from kenforma.assembly import Assembly\n'
        'from kenforma.units import UnitSystem\n'
        "assembly = Assembly('tok', UnitSystem('mm', 'degree'))\n"
    )
    first = KenformaRunner(_warm_document_id='uuid-same').run_source(src)
    assert first.success, first.errors
    assert first.assembly is not None
    assert first.assembly._warm_document_id == 'uuid-same'
    rebuilt = run_editor_buffer(src, _warm_document_id='uuid-same')
    assert rebuilt.assembly is not None
    assert rebuilt.assembly._warm_document_id == 'uuid-same'
    assert _GLOBAL_CACHE.key(first.assembly) == _GLOBAL_CACHE.key(rebuilt.assembly)


def test_warm_cache_is_bounded():
    """KR-A N1 follow-up: the seed store is an LRU, not an unbounded dict."""
    dummy = np.arange(6, dtype=float)
    assemblies = [
        _two_plate(f'warm_bound_{i}') for i in range(_WARM_CACHE_MAX + 1)
    ]
    with _GLOBAL_CACHE._lock:
        saved = list(_GLOBAL_CACHE._cache.items())
        _GLOBAL_CACHE._cache.clear()
    try:
        for asm in assemblies:
            _GLOBAL_CACHE.set(asm, dummy)
        assert len(_GLOBAL_CACHE) == _WARM_CACHE_MAX
        assert _GLOBAL_CACHE.get(assemblies[0]) is None
        got = _GLOBAL_CACHE.get(assemblies[-1])
        assert got is not None
        np.testing.assert_array_equal(got, dummy)
    finally:
        with _GLOBAL_CACHE._lock:
            _GLOBAL_CACHE._cache.clear()
            for key, value in saved:
                _GLOBAL_CACHE._cache[key] = value


def test_warm_cache_threads_isolate_same_named_documents():
    """N threads, one name: each document keeps its own seed."""
    import threading

    n = 8
    n_iters = 80
    errors: list[tuple[int, BaseException]] = []
    results: list[tuple[object, np.ndarray]] = []
    lock = threading.Lock()
    start = threading.Barrier(n)

    def worker(i: int) -> None:
        try:
            asm, gap = _floppy_offset('thread_shared_name')
            asm._warm_document_id = f'thread-doc-{i}'
            gap.offset_si = 0.001 * (i + 1)
            # Distinct start XY so a leaked seed would move the free body.
            asm.instances[1].transform[:3, 3] = [
                0.010 * (i + 1), -0.008 * (i + 1), 0.004,
            ]
            start.wait()
            first = solve_assembly(asm, backend='numpy')
            assert first.converged, first.summary()
            for _ in range(n_iters):
                cached = _GLOBAL_CACHE.get(asm)
                assert cached is not None
                _GLOBAL_CACHE.set(asm, cached)
            free = [inst for inst in asm.instances if inst.name != 'a']
            x_applied = np.concatenate([_pack_pose(inst) for inst in free])
            with lock:
                results.append((asm, x_applied))
        except BaseException as exc:
            with lock:
                errors.append((i, exc))

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert len(results) == n
    keys = [_GLOBAL_CACHE.key(asm) for asm, _ in results]
    assert len(set(keys)) == n
    for asm, x_applied in results:
        cached = _GLOBAL_CACHE.get(asm)
        assert cached is not None
        np.testing.assert_allclose(cached, x_applied, rtol=0, atol=1e-12)


# ── Fast: default solve on a small model stays dense ─────────────────────────


def test_small_default_solve_stays_on_dense():
    asm = _two_plate('scale_small_dense')
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm)
    assert asm.n_mates < _SPARSE_AUTO_MIN_MATES
    assert result.gradient_backend in ('jax', 'scipy')
    assert result.converged


# ── Fast: just-over-threshold default uses sparse + warm-start ───────────────


def test_large_default_solve_uses_sparse_and_warm_starts(monkeypatch):
    """Pins path selection and warm-start. 129 instances → 257 mates."""
    n = 1 + (_SPARSE_AUTO_MIN_MATES // 2)
    # 1 + 2*(n-1) >= 256 → n >= 129
    assert 1 + 2 * (n - 1) >= _SPARSE_AUTO_MIN_MATES
    asm = _bolted_chain(n, 'scale_auto_sparse')
    assert asm.n_mates >= _SPARSE_AUTO_MIN_MATES

    splu_calls = []
    orig = spla.splu

    def counted(*args, **kwargs):
        splu_calls.append(1)
        return orig(*args, **kwargs)

    import kenforma.gpu.sparse_mate_solver as sparse_mod
    monkeypatch.setattr(sparse_mod.spla, 'splu', counted)

    _GLOBAL_CACHE.clear(asm)
    first = solve_assembly(asm)
    assert first.converged, first.summary()
    assert first.gradient_backend == 'sparse-lm'
    assert first.warm_start is False
    assert splu_calls, 'scipy.sparse.linalg.splu never ran'
    split = last_solve_split()
    assert split is not None
    assert split['backend'] == 'sparse'
    assert split['graph'] == 'sparse'

    second = solve_assembly(asm)
    assert second.converged, second.summary()
    assert second.gradient_backend == 'sparse-lm'
    assert second.warm_start is True
    assert second.n_iter <= first.n_iter


# ── K1: 255 / 256 / 257 vs the numpy reference ───────────────────────────────


@pytest.mark.parametrize('n_mates', [255, 256, 257])
def test_k1_underconstrained_agrees_with_numpy(n_mates):
    """Padded two-plate family: spin about Z is free. Residual and converged only."""
    auto_asm = _threshold_family(n_mates, f'k1_u_{n_mates}')
    ref_asm = _threshold_family(n_mates, f'k1_u_{n_mates}_np')
    _copy_start_poses(auto_asm, ref_asm)
    _GLOBAL_CACHE.clear(auto_asm)
    _GLOBAL_CACHE.clear(ref_asm)
    auto = solve_assembly(auto_asm)
    ref = solve_assembly(ref_asm, backend='numpy')
    assert auto.converged is ref.converged is True, (auto.summary(), ref.summary())
    _residual_parity(auto, ref)
    if n_mates < _SPARSE_AUTO_MIN_MATES:
        assert auto.gradient_backend in ('jax', 'scipy')
    else:
        assert auto.gradient_backend == 'sparse-lm'
    assert ref.gradient_backend == 'numpy-analytic'


@pytest.mark.parametrize('n_mates', [255, 256, 257])
def test_k1_wellconstrained_agrees_with_numpy(n_mates):
    """Registered chain: poses and residuals must match numpy."""
    auto_asm = _threshold_family(n_mates, f'k1_w_{n_mates}', register=True)
    ref_asm = _threshold_family(n_mates, f'k1_w_{n_mates}_np', register=True)
    _copy_start_poses(auto_asm, ref_asm)
    _GLOBAL_CACHE.clear(auto_asm)
    _GLOBAL_CACHE.clear(ref_asm)
    auto = solve_assembly(auto_asm)
    ref = solve_assembly(ref_asm, backend='numpy')
    assert auto.converged is ref.converged is True, (auto.summary(), ref.summary())
    _residual_parity(auto, ref)
    auto_T, ref_T = _poses(auto_asm), _poses(ref_asm)
    assert set(auto_T) == set(ref_T)
    for name in auto_T:
        np.testing.assert_allclose(
            auto_T[name], ref_T[name], rtol=0, atol=_AGREE_ATOL,
            err_msg=f'{n_mates} mates: instance {name} moved vs numpy',
        )
    if n_mates < _SPARSE_AUTO_MIN_MATES:
        assert auto.gradient_backend in ('jax', 'scipy')
    else:
        assert auto.gradient_backend == 'sparse-lm'


# ── K2: conflict, cancel, warm vs cold on the auto path ──────────────────────


def _conflicting_257(name: str) -> Assembly:
    """255 bolted mates plus two OFFSET mates that cannot both be zero."""
    asm = _bolted_chain(128, name)
    assert asm.n_mates == 255
    a, b = asm.instances[-2], asm.instances[-1]
    asm.mate_distance(
        a.face('+X'), b.face('-X'), distance=0.010 * meter, name='gap_lo',
    )
    asm.mate_distance(
        a.face('+X'), b.face('-X'), distance=0.080 * meter, name='gap_hi',
    )
    assert asm.n_mates == 257
    return asm


def test_k2_conflict_matches_numpy_shape():
    auto_asm = _conflicting_257('k2_conflict')
    ref_asm = _conflicting_257('k2_conflict_np')
    _copy_start_poses(auto_asm, ref_asm)
    _GLOBAL_CACHE.clear(auto_asm)
    _GLOBAL_CACHE.clear(ref_asm)
    auto = solve_assembly(auto_asm)
    ref = solve_assembly(ref_asm, backend='numpy')
    assert auto.converged is False
    assert ref.converged is False
    assert auto.cancelled is ref.cancelled is False
    assert set(auto.residuals) == set(ref.residuals)
    assert type(auto) is type(ref)
    assert auto.gradient_backend == 'sparse-lm'
    assert type(auto.message) is str
    assert type(ref.message) is str
    assert auto.message
    assert ref.message
    assert type(auto.message) is type(ref.message)


def test_k2_cancel_applies_best_so_far():
    asm = _bolted_chain(129, 'k2_cancel')
    assert asm.n_mates == 257
    start = _poses(asm)
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, should_cancel=lambda: True)
    assert result.cancelled is True
    assert 'cancelled' in result.message
    assert result.gradient_backend == 'sparse-lm'
    applied = _poses(asm)
    assert set(applied) == set(start)
    for name, T in applied.items():
        assert T.shape == (4, 4)
        assert np.isfinite(T).all()


def test_k2_warm_after_value_edit_matches_cold():
    """Well-constrained 257-mate auto path: unique poses, so warm == cold.

    Z gap is an OFFSET mate so a value edit stays consistent with
    concentric + aligned (no new conflict). The cache key includes
    kinds, not values, so the second solve is a warm start from the
    pre-edit pose.
    """
    asm = Assembly('k2_warm_edit', _UNITS, base_path=Path('/tmp'))
    a, b = _instance('a'), _instance('b')
    asm._instances.extend((a, b))
    asm.mate_fixed(a, name='anchor')
    b.transform = np.eye(4)
    b.transform[:3, 3] = [0.003, -0.002, 0.004]
    gap = asm.mate_distance(
        a.face('+Z', point=np.array([0.0, 0.0, 0.005])),
        b.face('-Z', point=np.array([0.0, 0.0, -0.005])),
        distance=0.0 * meter, name='gap',
    )
    asm.mate_concentric(a.axis('Z'), b.axis('Z'), name='bore')
    asm.mate_aligned(a.axis('X'), b.axis('X'), name='clock')
    pad = 0
    while asm.n_mates < 257:
        pad += 1
        asm.mate_fixed(a, name=f'pad_fixed{pad}')
    assert asm.n_mates == 257
    start = _poses(asm)
    _GLOBAL_CACHE.clear(asm)
    first = solve_assembly(asm)
    assert first.converged, first.summary()
    assert first.gradient_backend == 'sparse-lm'

    gap.offset_si = 0.002
    warm = solve_assembly(asm)
    assert warm.converged, warm.summary()
    assert warm.warm_start is True
    warm_T = _poses(asm)
    warm_residual = warm.residual

    _restore_poses(asm, start)
    _GLOBAL_CACHE.clear(asm)
    cold = solve_assembly(asm)
    assert cold.converged, cold.summary()
    assert cold.warm_start is False
    cold_T = _poses(asm)
    assert set(warm_T) == set(cold_T)
    for name in warm_T:
        np.testing.assert_allclose(
            warm_T[name], cold_T[name], rtol=0, atol=_AGREE_ATOL,
            err_msg=f'warm vs cold pose {name}',
        )
    bound = max(warm_residual * 10, cold.residual * 10, 1e-9)
    assert warm_residual <= bound
    assert cold.residual <= bound


# ── Mixed kinds and auto fallback ────────────────────────────────────────────


def test_mixed_hinge_midplane_257_uses_sparse():
    asm = _threshold_family(255, 'mixed_kinds')
    a, b = asm.instances[0], asm.instances[1]
    asm.mate_hinge(
        a.face('+X', point=np.array([0.005, 0.0, 0.0])),
        b.face('-X', point=np.array([-0.005, 0.0, 0.0])),
        name='nest',
    )
    asm.mate_midplane(a.face('+Y'), b.face('+Y'), name='center')
    assert asm.n_mates == 257
    kinds = {m.kind.name for m in asm.mates}
    assert 'HINGE' in kinds and 'MIDPLANE' in kinds
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm)
    assert result.converged, result.summary()
    assert result.gradient_backend == 'sparse-lm'
    split = last_solve_split()
    assert split is not None
    assert split['backend'] == 'sparse'


def test_auto_falls_back_to_dense_on_sparse_build_error(monkeypatch):
    import kenforma.assembly.solver as solver_mod
    import kenforma.gpu.sparse_mate_solver as sparse_mod

    asm = _threshold_family(257, 'auto_fallback')
    assert asm.n_mates == 257

    def boom(*args, **kwargs):
        raise RuntimeError('simulated sparse build failure')

    monkeypatch.setattr(sparse_mod, 'SparseMateProblem', boom)
    _reset_auto_fallback_warned()
    _GLOBAL_CACHE.clear(asm)
    with pytest.warns(UserWarning, match='falling back to dense'):
        result = solve_assembly(asm)
    assert result.converged, result.summary()
    assert result.gradient_backend in ('jax', 'scipy')
    assert 'falling back to dense' in result.message
    assert 'simulated sparse build failure' in result.message
    split = last_solve_split()
    assert split is not None
    assert split['backend'] == 'dense'

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        again = solve_assembly(asm)
    fallback_warns = [
        w for w in caught if 'falling back to dense' in str(w.message)]
    assert fallback_warns == []
    assert 'falling back to dense' in again.message

    rebuilt = _threshold_family(257, 'auto_fallback')
    rebuilt._warm_document_id = 'warn-doc'
    asm._warm_document_id = 'warn-doc'
    _reset_auto_fallback_warned()
    with pytest.warns(UserWarning, match='falling back to dense'):
        solve_assembly(asm)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        solve_assembly(rebuilt)
    assert [
        w for w in caught if 'falling back to dense' in str(w.message)
    ] == []


def test_auto_fallback_warned_is_bounded_and_resettable():
    """KR-A N1 / KR-B S1: the once-set is an LRU, not an unbounded set."""
    from kenforma.assembly.solver import (
        _AUTO_FALLBACK_WARNED,
        _AUTO_FALLBACK_WARNED_MAX,
    )

    _reset_auto_fallback_warned()
    try:
        assert len(_AUTO_FALLBACK_WARNED) == 0
        first = ('bound', (f'i{0}',), ('HINGE',))
        assert _AUTO_FALLBACK_WARNED.add(first) is True
        assert _AUTO_FALLBACK_WARNED.add(first) is False
        for i in range(_AUTO_FALLBACK_WARNED_MAX):
            _AUTO_FALLBACK_WARNED.add(('bound', (f'i{i + 1}',), ('HINGE',)))
        assert first not in _AUTO_FALLBACK_WARNED
        assert len(_AUTO_FALLBACK_WARNED) == _AUTO_FALLBACK_WARNED_MAX
        assert _AUTO_FALLBACK_WARNED.add(first) is True
        _reset_auto_fallback_warned()
        assert len(_AUTO_FALLBACK_WARNED) == 0
        assert _AUTO_FALLBACK_WARNED.add(first) is True
    finally:
        _reset_auto_fallback_warned()


def test_auto_fallback_warned_is_thread_safe():
    """Two threads racing the same new key emit one first-sighting."""
    import threading

    from kenforma.assembly.solver import _AUTO_FALLBACK_WARNED

    _reset_auto_fallback_warned()
    key = ('thread', ('a',), ('HINGE',))
    hits: list[bool] = []

    def worker():
        hits.append(_AUTO_FALLBACK_WARNED.add(key))

    threads = [threading.Thread(target=worker) for _ in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    try:
        assert hits.count(True) == 1
        assert hits.count(False) == 15
        assert len(_AUTO_FALLBACK_WARNED) == 1
    finally:
        _reset_auto_fallback_warned()


# ── K1: 256+ assemblies that contain HINGE / MIDPLANE / TANGENT ──────────────


def _padded_with_kind(kind: str, n_mates: int, name: str) -> Assembly:
    """Registered two-plate plus one landed kind, padded with FIXED."""
    asm = Assembly(name, _UNITS, base_path=Path('/tmp'))
    a, b = _instance('a'), _instance('b')
    asm._instances.extend((a, b))
    asm.mate_fixed(a, name='anchor')
    b.transform = np.eye(4)
    if kind == 'HINGE':
        # Registered two-plate (unique pose) plus a HINGE that is
        # already inside after flush, so it is present but one-sided
        # and does not leave Z free.
        b.transform[:3, 3] = [0.003, -0.002, 0.004]
        asm.mate_coincident(
            a.face('+Z', point=np.array([0.0, 0.0, 0.005])),
            b.face('-Z', point=np.array([0.0, 0.0, -0.005])),
            name='flush',
        )
        asm.mate_concentric(a.axis('Z'), b.axis('Z'), name='bore')
        asm.mate_aligned(a.axis('X'), b.axis('X'), name='clock')
        asm.mate_hinge(
            a.face('+X', point=np.array([0.005, 0.0, 0.0])),
            b.face('-X', point=np.array([-0.005, 0.0, 0.0])),
            name='nest',
        )
    elif kind == 'MIDPLANE':
        b.transform[:3, 3] = [0.003, 0.008, 0.004]
        asm.mate_coincident(
            a.face('+Z', point=np.array([0.0, 0.0, 0.005])),
            b.face('-Z', point=np.array([0.0, 0.0, -0.005])),
            name='flush',
        )
        asm.mate_concentric(a.axis('Z'), b.axis('Z'), name='bore')
        asm.mate_aligned(a.axis('X'), b.axis('X'), name='clock')
        asm.mate_midplane(a.face('+Y'), b.face('+Y'), name='center')
    elif kind == 'TANGENT':
        b.transform[:3, 3] = [0.003, -0.002, 0.020]
        asm.mate_tangent(
            a.face('+Z'), b.axis('X'), 0.008 * meter, name='rest')
        asm.mate_concentric(a.axis('Z'), b.axis('Z'), name='bore')
        asm.mate_aligned(a.axis('X'), b.axis('X'), name='clock')
    else:
        raise ValueError(kind)
    pad = 0
    while asm.n_mates < n_mates:
        pad += 1
        asm.mate_fixed(a, name=f'pad_fixed{pad}')
    assert asm.n_mates == n_mates
    return asm


def _start_residuals(asm: Assembly) -> np.ndarray:
    fixed = {m.entity_a.instance.name for m in asm.mates
             if m.kind.name == 'FIXED' and m.entity_a is not None}
    free = [i for i in asm.instances if i.name not in fixed]
    allT = {i.name: i.transform.copy() for i in asm.instances}
    x = np.concatenate([_pack_pose(i) for i in free]) if free else np.zeros(0)
    return _compute_residuals(x, free, allT, asm.mates)


def _padded_active_hinge(n_mates: int, name: str) -> Assembly:
    """HINGE on +Z/−Z starts with δ>0.

    Concentric + aligned pin the other DOF. The coincident on the same
    faces is a two-sided pin so the solved pose is unique: HINGE is a
    half-space, and an apart start is pulled back to the touching
    boundary. The hinge stays the start-of-solve gap check (δ>0); at
    the solution both residuals are 0 on the boundary, so the
    redundancy is harmless. Unlike ``_padded_with_kind('HINGE')`` this
    nest is active at the start pose.
    """
    asm = Assembly(name, _UNITS, base_path=Path('/tmp'))
    a, b = _instance('a'), _instance('b')
    asm._instances.extend((a, b))
    asm.mate_fixed(a, name='anchor')
    b.transform = np.eye(4)
    b.transform[:3, 3] = [0.003, -0.002, 0.040]
    asm.mate_hinge(
        a.face('+Z', point=np.array([0.0, 0.0, 0.005])),
        b.face('-Z', point=np.array([0.0, 0.0, -0.005])),
        name='nest',
    )
    # Two-sided pin on the same faces so the pose is unique: HINGE
    # is a half-space, and an apart start is pulled back to the
    # touching boundary. The hinge stays active at the start (δ>0)
    # and both residuals finish at 0 (the boundary).
    asm.mate_coincident(
        a.face('+Z', point=np.array([0.0, 0.0, 0.005])),
        b.face('-Z', point=np.array([0.0, 0.0, -0.005])),
        name='flush',
    )
    asm.mate_concentric(a.axis('Z'), b.axis('Z'), name='bore')
    asm.mate_aligned(a.axis('X'), b.axis('X'), name='clock')
    pad = 0
    while asm.n_mates < n_mates:
        pad += 1
        asm.mate_fixed(a, name=f'pad_fixed{pad}')
    assert asm.n_mates == n_mates
    return asm


def _mixed_kinds_two_free(n_mates: int, name: str) -> Assembly:
    """Grounded a, free b and c, all three new kinds on the free pair."""
    asm = Assembly(name, _UNITS, base_path=Path('/tmp'))
    a, b, c = _instance('a'), _instance('b'), _instance('c')
    asm._instances.extend((a, b, c))
    asm.mate_fixed(a, name='anchor')
    b.transform = np.eye(4)
    b.transform[:3, 3] = [0.003, -0.002, 0.004]
    c.transform = np.eye(4)
    # X offset for TANGENT radius, Y offset for MIDPLANE, Z gap for HINGE.
    c.transform[:3, 3] = [0.020, 0.018, 0.050]
    asm.mate_coincident(
        a.face('+Z', point=np.array([0.0, 0.0, 0.005])),
        b.face('-Z', point=np.array([0.0, 0.0, -0.005])),
        name='flush_ab',
    )
    asm.mate_concentric(a.axis('Z'), b.axis('Z'), name='bore_ab')
    asm.mate_aligned(a.axis('X'), b.axis('X'), name='clock_ab')
    asm.mate_hinge(
        b.face('+Z', point=np.array([0.0, 0.0, 0.005])),
        c.face('-Z', point=np.array([0.0, 0.0, -0.005])),
        name='nest_bc',
    )
    # Two-sided pin on the same faces: unique pose vs numpy. The hinge
    # is still the start-of-solve gap (δ>0); both finish at 0.
    asm.mate_coincident(
        b.face('+Z', point=np.array([0.0, 0.0, 0.005])),
        c.face('-Z', point=np.array([0.0, 0.0, -0.005])),
        name='flush_bc',
    )
    asm.mate_midplane(b.face('+Y'), c.face('+Y'), name='center_bc')
    asm.mate_tangent(
        b.face('+X'), c.axis('Z'), 0.008 * meter, name='rest_bc')
    asm.mate_aligned(b.axis('X'), c.axis('X'), name='clock_bc')
    asm.mate_aligned(b.axis('Z'), c.axis('Z'), name='up_bc')
    pad = 0
    while asm.n_mates < n_mates:
        pad += 1
        asm.mate_fixed(a, name=f'pad_fixed{pad}')
    assert asm.n_mates == n_mates
    return asm


@pytest.mark.timeout(60)
def test_k1_active_hinge_256_agrees_with_numpy():
    """KR-A S3: a 256-mate HINGE that is active at the start pose."""
    n = _SPARSE_AUTO_MIN_MATES
    auto_asm = _padded_active_hinge(n, f'k1_active_hinge_{n}')
    ref_asm = _padded_active_hinge(n, f'k1_active_hinge_{n}_np')
    _copy_start_poses(auto_asm, ref_asm)
    start = _start_residuals(auto_asm)
    # First residual is the HINGE (FIXED mates contribute no rows).
    assert start[0] > 0.0
    _GLOBAL_CACHE.clear(auto_asm)
    _GLOBAL_CACHE.clear(ref_asm)
    auto = solve_assembly(auto_asm)
    ref = solve_assembly(ref_asm, backend='numpy')
    assert auto.converged is ref.converged is True, (auto.summary(), ref.summary())
    _residual_parity(auto, ref)
    auto_T, ref_T = _poses(auto_asm), _poses(ref_asm)
    assert set(auto_T) == set(ref_T)
    for inst_name in auto_T:
        np.testing.assert_allclose(
            auto_T[inst_name], ref_T[inst_name], rtol=0, atol=_AGREE_ATOL,
            err_msg=f'active HINGE: instance {inst_name} moved vs numpy',
        )
    assert auto.gradient_backend == 'sparse-lm'
    assert ref.gradient_backend == 'numpy-analytic'
    # Finished on the boundary: the hinge term is no longer pushing.
    assert auto.residuals['nest'] < 1e-6


def test_k1_mixed_kinds_two_free_256_agrees_with_numpy():
    """KR-A S2/S3 / KR-B S2: HINGE+MIDPLANE+TANGENT, two free bodies."""
    n = _SPARSE_AUTO_MIN_MATES
    auto_asm = _mixed_kinds_two_free(n, f'k1_mixed_free_{n}')
    ref_asm = _mixed_kinds_two_free(n, f'k1_mixed_free_{n}_np')
    _copy_start_poses(auto_asm, ref_asm)
    kinds = {m.kind.name for m in auto_asm.mates}
    assert {'HINGE', 'MIDPLANE', 'TANGENT'}.issubset(kinds)
    free_names = {i.name for i in auto_asm.instances} - {'a'}
    assert free_names == {'b', 'c'}
    nest = next(m for m in auto_asm.mates if m.name == 'nest_bc')
    assert nest.entity_a.instance.name == 'b'
    assert nest.entity_b.instance.name == 'c'
    start = _start_residuals(auto_asm)
    # Residual pack: coincident(4), concentric(6), aligned(3), hinge, ...
    # HINGE is the first row after those 13.
    assert start[13] > 0.0
    _GLOBAL_CACHE.clear(auto_asm)
    _GLOBAL_CACHE.clear(ref_asm)
    auto = solve_assembly(auto_asm)
    ref = solve_assembly(ref_asm, backend='numpy')
    assert auto.converged is ref.converged is True, (auto.summary(), ref.summary())
    _residual_parity(auto, ref)
    auto_T, ref_T = _poses(auto_asm), _poses(ref_asm)
    assert set(auto_T) == set(ref_T)
    for inst_name in auto_T:
        np.testing.assert_allclose(
            auto_T[inst_name], ref_T[inst_name], rtol=0, atol=_AGREE_ATOL,
            err_msg=f'mixed two-free: instance {inst_name} moved vs numpy',
        )
    assert auto.gradient_backend == 'sparse-lm'
    assert ref.gradient_backend == 'numpy-analytic'


@pytest.mark.parametrize('kind', ['HINGE', 'MIDPLANE', 'TANGENT'])
def test_k1_landed_kind_256_agrees_with_numpy(kind):
    """A 256-mate auto solve that contains this kind matches numpy poses."""
    n = _SPARSE_AUTO_MIN_MATES
    auto_asm = _padded_with_kind(kind, n, f'k1_{kind}_{n}')
    ref_asm = _padded_with_kind(kind, n, f'k1_{kind}_{n}_np')
    _copy_start_poses(auto_asm, ref_asm)
    assert any(m.kind.name == kind for m in auto_asm.mates)
    _GLOBAL_CACHE.clear(auto_asm)
    _GLOBAL_CACHE.clear(ref_asm)
    auto = solve_assembly(auto_asm)
    ref = solve_assembly(ref_asm, backend='numpy')
    assert auto.converged is ref.converged is True, (auto.summary(), ref.summary())
    _residual_parity(auto, ref)
    auto_T, ref_T = _poses(auto_asm), _poses(ref_asm)
    assert set(auto_T) == set(ref_T)
    for inst_name in auto_T:
        np.testing.assert_allclose(
            auto_T[inst_name], ref_T[inst_name], rtol=0, atol=_AGREE_ATOL,
            err_msg=f'{kind}: instance {inst_name} moved vs numpy',
        )
    assert auto.gradient_backend == 'sparse-lm'
    assert ref.gradient_backend == 'numpy-analytic'


# ── Scale: coupled-chain K1 (registered bolted chain vs numpy) ───────────────


def _registered_chain_padded(n_mates: int, name: str) -> Assembly:
    """Coupled bolted chain, uniquely clocked, padded to ``n_mates``.

    ``_bolted_chain(..., register=True)`` adds a ±X coincident that
    still leaves a 180° spin flip (sparse and numpy pick opposite
    branches at 256, and the ±X gap fights the concentric offset at
    x=0.02). This helper uses the same chain and clocks each joint
    with ALIGNED on X — the unique-pose register
    ``_threshold_family(register=True)`` already uses. Eight
    instances (7 free) stay inside ``_AGREE_ATOL`` from the authored
    start. Extra FIXED mates sit on the ground so they add no
    residual rows.
    """
    n = 8
    asm = _bolted_chain(n, name, register=False)
    insts = list(asm.instances)
    for i in range(1, n):
        asm.mate_aligned(
            insts[i - 1].axis('X'), insts[i].axis('X'), name=f'clock{i}',
        )
    pad = 0
    while asm.n_mates < n_mates:
        pad += 1
        asm.mate_fixed(asm.instances[0], name=f'pad_fixed{pad}')
    assert asm.n_mates == n_mates
    assert len(asm.instances) == n
    assert sum(1 for m in asm.mates if m.name.startswith('clock')) == n - 1
    return asm


@pytest.mark.scale
@pytest.mark.parametrize('n_mates', [255, 256, 257])
def test_k1_registered_bolted_chain_agrees_with_numpy(n_mates):
    """#2906 item 5: coupled-chain pose agreement at the auto threshold."""
    auto_asm = _registered_chain_padded(n_mates, f'k1_chain_{n_mates}')
    ref_asm = _registered_chain_padded(n_mates, f'k1_chain_{n_mates}_np')
    _copy_start_poses(auto_asm, ref_asm)
    _GLOBAL_CACHE.clear(auto_asm)
    _GLOBAL_CACHE.clear(ref_asm)
    auto = solve_assembly(auto_asm)
    ref = solve_assembly(ref_asm, backend='numpy')
    assert auto.converged is ref.converged is True, (auto.summary(), ref.summary())
    _residual_parity(auto, ref)
    auto_T, ref_T = _poses(auto_asm), _poses(ref_asm)
    assert set(auto_T) == set(ref_T)
    for inst_name in auto_T:
        np.testing.assert_allclose(
            auto_T[inst_name], ref_T[inst_name], rtol=0, atol=_AGREE_ATOL,
            err_msg=f'bolted chain {n_mates}: instance {inst_name} moved vs numpy',
        )
    if n_mates < _SPARSE_AUTO_MIN_MATES:
        assert auto.gradient_backend in ('jax', 'scipy')
    else:
        assert auto.gradient_backend == 'sparse-lm'
    assert ref.gradient_backend == 'numpy-analytic'


def _free_spin_chain_padded(n_mates: int, name: str) -> Assembly:
    """Unregistered bolted chain padded to ``n_mates``. Spin about Z is free."""
    n = 8
    asm = _bolted_chain(n, name, register=False)
    pad = 0
    while asm.n_mates < n_mates:
        pad += 1
        asm.mate_fixed(asm.instances[0], name=f'pad_fixed{pad}')
    assert asm.n_mates == n_mates
    return asm


def _z_spin_invariants(T: np.ndarray):
    """Bolt-axis point and signed Z direction. Spin about that axis is free."""
    R = T[:3, :3]
    t = T[:3, 3]
    axis_pt = R @ np.array([0.02, 0.0, 0.0]) + t
    z_dir = R @ np.array([0.0, 0.0, 1.0])
    return axis_pt, z_dir


@pytest.mark.parametrize('n_mates', [255, 256, 257])
def test_k1_free_spin_bolted_chain_agrees_mod_z_spin(n_mates):
    """Free-spin chain: sparse vs numpy poses modulo the leftover Z-spin."""
    from kenforma.assembly.dof import instance_dof

    auto_asm = _free_spin_chain_padded(n_mates, f'k1_spin_{n_mates}')
    ref_asm = _free_spin_chain_padded(n_mates, f'k1_spin_{n_mates}_np')
    _copy_start_poses(auto_asm, ref_asm)
    _GLOBAL_CACHE.clear(auto_asm)
    _GLOBAL_CACHE.clear(ref_asm)
    auto = solve_assembly(auto_asm)
    ref = solve_assembly(ref_asm, backend='numpy')
    assert auto.converged is ref.converged is True, (auto.summary(), ref.summary())
    _residual_parity(auto, ref)
    auto_T, ref_T = _poses(auto_asm), _poses(ref_asm)
    assert set(auto_T) == set(ref_T)
    for inst_name in auto_T:
        pt_a, z_a = _z_spin_invariants(auto_T[inst_name])
        pt_r, z_r = _z_spin_invariants(ref_T[inst_name])
        np.testing.assert_allclose(
            pt_a, pt_r, rtol=0, atol=_AGREE_ATOL,
            err_msg=f'free-spin {n_mates}: axis point {inst_name}',
        )
        np.testing.assert_allclose(
            z_a, z_r, rtol=0, atol=_AGREE_ATOL,
            err_msg=f'free-spin {n_mates}: signed Z dir {inst_name}',
        )
    for inst_a, inst_r in zip(auto_asm.instances, ref_asm.instances):
        assert instance_dof(auto_asm, inst_a).n_free == instance_dof(
            ref_asm, inst_r,
        ).n_free
    if n_mates < _SPARSE_AUTO_MIN_MATES:
        assert auto.gradient_backend in ('jax', 'scipy')
    else:
        assert auto.gradient_backend == 'sparse-lm'
    assert ref.gradient_backend == 'numpy-analytic'


# ── Scale: the #2615 10k-mate case ───────────────────────────────────────────


@pytest.mark.scale
@pytest.mark.timing
def test_10k_mate_solve_records_after_numbers():
    """#2615 grouped synthetic, ≥10k mates.

    Before (main ``0d922479``, dense, 45 s): timed out. After: this
    assertion. Distinct 10k through the open ladder is the same solve
    class with part-build cost on top; this test isolates the solve.
    """
    from run_benchmark import build_synthetic_assembly

    asm = build_synthetic_assembly(
        ISSUE_2615_N_INSTANCES, topology='grouped')
    assert asm.n_mates == ISSUE_2615_N_MATES
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm)
    assert result.converged, result.summary()
    assert result.gradient_backend == ISSUE_2615_AFTER['gradient_backend']
    assert result.warm_start is False
    assert result.residual < 1e-10
    # Distinct 10k open budget is 600 s. Recorded after is 0.79 s.
    assert result.solve_time_ms < 30_000
    assert result.n_iter <= 20
    assert result.n_iter >= 1
    # The before row is the timeout. After cannot look like it.
    assert ISSUE_2615_BEFORE['timed_out'] is True
    assert result.n_iter != ISSUE_2615_BEFORE['n_iter']
    assert result.residual < ISSUE_2615_AFTER['residual'] * 100
    warm = solve_assembly(asm)
    assert warm.warm_start is True
    assert warm.converged
    assert warm.n_iter <= ISSUE_2615_AFTER['warm_n_iter'] + 2
