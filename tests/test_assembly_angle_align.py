"""ANGLE at 0/180 uses a linear residual; identity start cannot snap.

Kernel follow-up to #3974: ``dot(na, nb) − cos(θ)`` is quadratic near
0/180, so dense/numpy L-BFGS-B stopped at ~2.522e-4 rad and the
identity (origin) fallback then snapped the free part onto the
grounded one. These pins kill a revert of either change.
"""

from __future__ import annotations

import contextlib
import math
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from kenforma.assembly import (
    angle_align_sense,
    angle_residual_components,
)
from kenforma.assembly.solver import (
    _GLOBAL_CACHE,
    _align_start_offsets,
    _compute_residuals,
    _grounded_names,
    _pack_pose,
    _start_candidates,
    solve_assembly,
)
from kenforma.units import degree

from .test_assembly_midplane_centres import (
    _grounded_rotated_b,
)
from .test_assembly_midplane_orient_tilt import (
    _B_Y_M,
    _B_Z_M,
    _assert_angle_pose_kept,
    _measured_tilt_from_target,
    _solve_orienting,
)


_REPO = Path(__file__).resolve().parents[1]
_PHI = 1e-3  # rad; linear residual ~ phi, quadratic residual ~ phi²/2
# hardware.yml quick's "JAX pins (CPU jax)" step sets this. Without it a
# missing jax skips the JAX pins; with it a missing jax fails them, so a
# job that is meant to run them cannot go green by skipping (#4188 N3).
_REQUIRE_JAX = 'KENFORMA_REQUIRE_JAX'


def _jax_or_skip():
    """``import jax``; skip without it, fail without it under _REQUIRE_JAX."""
    if os.environ.get(_REQUIRE_JAX) != '1':
        return pytest.importorskip('jax')
    try:
        import jax
    except ImportError as exc:
        jax = None
        why = repr(exc)
    assert jax is not None, (
        f'{_REQUIRE_JAX}=1 but jax does not import ({why}); the JAX pins '
        'would skip and guard nothing')
    return jax


@contextlib.contextmanager
def _jax_x64():
    """``jax_enable_x64`` on inside the block, the old value restored after.

    ``solve_assembly`` turns the flag on for the whole process, but
    ``_build_jax_residual_fn`` does not. When the unrolled-JAX test is the
    first JAX test in its xdist worker, nothing has turned it on yet, so
    ``jnp.array(x, dtype=jnp.float64)`` is truncated to float32 and the
    1e-15 comparison misses by ~2.3e-8. The flag has to be on before the
    first JAX array is built.
    """
    import jax
    before = bool(jax.config.jax_enable_x64)
    jax.config.update('jax_enable_x64', True)
    try:
        yield
    finally:
        jax.config.update('jax_enable_x64', before)


@pytest.fixture
def jax_x64():
    _jax_or_skip()
    with _jax_x64():
        yield


def test_angle_align_sense_at_0_180_and_general():
    assert angle_align_sense(0.0) == 1.0
    assert angle_align_sense(2.0 * math.pi) == 1.0
    assert angle_align_sense(math.pi) == -1.0
    assert angle_align_sense(-math.pi) == -1.0
    assert angle_align_sense(math.pi / 2) is None
    assert angle_align_sense(math.radians(40.0)) is None
    assert angle_align_sense(math.radians(0.1)) is None


def test_angle_zero_residual_is_linear_in_small_tilt():
    """Mutant: a cos-form revert is ~phi²/2, about 5e-7 at phi=1e-3."""
    na = np.array([1.0, 0.0, 0.0])
    nb = np.array([math.cos(_PHI), math.sin(_PHI), 0.0])
    r = angle_residual_components(na, nb, 0.0)
    assert r.shape == (3,)
    mag = float(np.linalg.norm(r))
    # |na − nb| = 2 sin(phi/2) ≈ phi.
    assert mag == pytest.approx(2.0 * math.sin(_PHI / 2.0), rel=1e-12)
    assert mag == pytest.approx(_PHI, rel=0.02)
    # Old residual would be this small:
    quadratic = abs(float(np.dot(na, nb)) - 1.0)
    assert mag > 100.0 * quadratic


def test_angle_180_residual_is_linear_and_sense_unique():
    na = np.array([1.0, 0.0, 0.0])
    nb_anti = np.array([-math.cos(_PHI), -math.sin(_PHI), 0.0])
    r180 = angle_residual_components(na, nb_anti, math.pi)
    assert r180.shape == (3,)
    assert float(np.linalg.norm(r180)) == pytest.approx(_PHI, rel=0.02)
    # Parallel is not a root of ANGLE(180).
    r_parallel = angle_residual_components(na, na, math.pi)
    assert float(np.linalg.norm(r_parallel)) == pytest.approx(2.0, abs=1e-12)


def test_angle_40_deg_keeps_one_cos_residual():
    na = np.array([1.0, 0.0, 0.0])
    theta = math.radians(40.0)
    nb = np.array([math.cos(theta), math.sin(theta), 0.0])
    r = angle_residual_components(na, nb, theta)
    assert r.shape == (1,)
    assert float(r[0]) == pytest.approx(0.0, abs=1e-15)
    r0 = angle_residual_components(na, np.array([1.0, 0.0, 0.0]), theta)
    assert r0.shape == (1,)
    assert float(r0[0]) == pytest.approx(1.0 - math.cos(theta), abs=1e-15)


def test_start_candidates_never_include_identity_origin():
    """Mutant: re-inserting x_identity = 0 into the candidate list."""
    x_cold = np.array([0.015, 0.007, 0.080, 0.0, 0.0, 0.6981317008])
    zeros = np.zeros_like(x_cold)
    x_flip = x_cold.copy()
    x_flip[3] += math.pi
    for cached in (None, x_cold + 0.001):
        cands = _start_candidates(x_cold, cached, flip=x_flip)
        labels = [lab for lab, _ in cands]
        assert 'identity' not in labels
        assert 'cold' in labels
        assert 'nudged' in labels
        assert 'flip' in labels
        if cached is not None:
            assert 'warm' in labels
        for lab, x in cands:
            assert not np.array_equal(x, zeros), lab
            if lab != 'warm':
                np.testing.assert_array_equal(x[:3], x_cold[:3])


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_identity_fallback_does_not_snap_when_cold_cannot_step(backend):
    """Mutant: re-enable the origin start; max_iter=0 accepts it.

    Identity already satisfies ANGLE(0)+MIDPLANE (both boxes at the
    origin, aligned), so a zero-iteration identity attempt reports
    converged and writes b onto a. Cold cannot step, so the only way
    this fixture moves is that snap.
    """
    asm, a, b = _grounded_rotated_b(f'snap_{backend}')
    asm.mate_angle(a.face('+X'), b.face('+X'), 0 * degree, name='ang')
    asm.mate_midplane(a.face('+X'), b.face('+X'), name='mid')
    start_b = b.transform.copy()
    assert abs(float(start_b[1, 3]) - _B_Y_M) < 1e-15
    assert abs(float(start_b[2, 3]) - _B_Z_M) < 1e-15
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend, max_iter=0)
    assert result.converged is False, result.summary()
    # Never the origin snap (identity would converge at t=0, R=I).
    # A better-than-start milliradian attempt may rotate slightly;
    # translation Y/Z of the authored offset must stay.
    t = np.asarray(b.transform[:3, 3], dtype=float)
    assert abs(float(t[1]) - _B_Y_M) <= 1e-8, t
    assert abs(float(t[2]) - _B_Z_M) <= 1e-8, t
    assert np.linalg.norm(t) > 0.05
    assert not np.allclose(b.transform[:3, :3], np.eye(3), atol=1e-3)


def _keep_translation_drop_rotation(inst, extra_rz_deg=0.0):
    """S1 offset with identity R, so ANGLE has to actually rotate.

    ``rotate_z`` left-multiplies R, which would swing the translation
    if we rotated after placing the offset. Restore t afterwards.
    """
    t = np.array(inst.transform[:3, 3], copy=True)
    inst.transform = np.eye(4)
    if extra_rz_deg:
        inst.rotate_z(extra_rz_deg * degree)
    inst.transform[:3, 3] = t


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
@pytest.mark.parametrize('angle_deg', [0, 180])
def test_angle_align_measured_tilt_from_solve(backend, angle_deg):
    """QA2 N1: measured leftover vs 1e-8 on dense/numpy/sparse at 0 and 180.

    A constant-vs-constant pin (``_ANGLE_TILT_TOL_RAD == 1e-8``) does
    not see a 1e-2 rad leftover or the quadratic cos-form stall
    (~2.5e-4 rad). This compares the solved pose to the target.
    """
    asm, a, b = _grounded_rotated_b(f'meas_{angle_deg}_{backend}')
    if angle_deg == 0:
        asm.mate_angle(a.face('+X'), b.face('+X'), 0 * degree, name='ang')
        asm.mate_midplane(a.face('+X'), b.face('+X'), name='mid')
    else:
        _keep_translation_drop_rotation(b, extra_rz_deg=10.0)
        asm.mate_angle(a.face('+X'), b.face('+X'), 180 * degree, name='ang')
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend)
    assert result.converged, result.summary()
    na = a.face('+X').normal_world
    nb = b.face('+X').normal_world
    tilt = _measured_tilt_from_target(na, nb, math.radians(angle_deg))
    assert tilt <= 1e-8, f'{backend} ANGLE({angle_deg}) measured tilt {tilt}'
    if angle_deg == 0:
        _assert_angle_pose_kept(b, result)
    else:
        assert float(np.dot(na, nb)) == pytest.approx(-1.0, abs=1e-8)
        assert abs(float(b.transform[1, 3]) - 0.007) <= 1e-8
        assert abs(float(b.transform[2, 3]) - 0.080) <= 1e-8


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_angle_180_reaches_antiparallel(backend):
    asm, a, b = _grounded_rotated_b(f'ang180_{backend}')
    _keep_translation_drop_rotation(b, extra_rz_deg=10.0)
    asm.mate_angle(a.face('+X'), b.face('+X'), 180 * degree, name='ang')
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend)
    assert result.converged, result.summary()
    na = a.face('+X').normal_world
    nb = b.face('+X').normal_world
    assert float(np.dot(na, nb)) == pytest.approx(-1.0, abs=1e-8)
    tilt = _measured_tilt_from_target(na, nb, math.pi)
    assert tilt <= 1e-8, f'{backend} ANGLE(180) measured tilt {tilt}'
    assert abs(float(b.transform[1, 3]) - 0.007) <= 1e-8
    assert abs(float(b.transform[2, 3]) - 0.080) <= 1e-8


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_angle_40_deg_general_form(backend):
    asm, a, b = _grounded_rotated_b(f'ang40_{backend}')
    _keep_translation_drop_rotation(b)
    asm.mate_angle(a.face('+X'), b.face('+X'), 40 * degree, name='ang')
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend)
    assert result.converged, result.summary()
    na = a.face('+X').normal_world
    nb = b.face('+X').normal_world
    got = math.degrees(math.acos(float(np.clip(np.dot(na, nb), -1.0, 1.0))))
    assert got == pytest.approx(40.0, abs=0.05)
    assert abs(float(b.transform[1, 3]) - 0.007) <= 1e-8
    assert abs(float(b.transform[2, 3]) - 0.080) <= 1e-8
    # Still one residual row on the general-angle path.
    free = [i for i in asm.instances if i.name not in _grounded_names(asm)]
    all_T = {i.name: i.transform.copy() for i in asm.instances}
    x = np.concatenate([_pack_pose(i) for i in free])
    r = _compute_residuals(x, free, all_T, asm.mates)
    assert r.shape == (1,)


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_angle_zero_plus_midplane_has_four_residual_rows(backend):
    """ANGLE(0) contributes 3, MIDPLANE 1. A cos-form revert is 2 rows."""
    a, b, _axis, result = _solve_orienting(
        backend, 'angle', f'nrows_{backend}')
    assert result.n_constraints == 4
    _assert_angle_pose_kept(b, result)


def test_sparse_angle_zero_residual_matches_dense():
    pytest.importorskip('scipy.sparse', reason='the sparse backend')
    from kenforma.gpu.sparse_mate_solver import SparseMateProblem

    asm, a, b = _grounded_rotated_b('sparse_parity_0')
    asm.mate_angle(a.face('+X'), b.face('+X'), 0 * degree, name='ang')
    free = [i for i in asm.instances if i.name not in _grounded_names(asm)]
    all_T = {i.name: i.transform.copy() for i in asm.instances}
    x = np.concatenate([_pack_pose(i) for i in free])
    ref = _compute_residuals(x, free, all_T, asm.mates)
    prob = SparseMateProblem(free, all_T, asm.mates)
    assert prob.n_residuals == 3
    assert len(ref) == 3
    np.testing.assert_allclose(prob.residuals(x), ref, atol=1e-15)


def test_midplane_angle_tilt_under_haswell_openblas():
    """OPENBLAS_CORETYPE=Haswell before numpy loads. Cold start, n_iter>0."""
    script = r'''
import os
os.environ["OPENBLAS_CORETYPE"] = "Haswell"
import ctypes
from pathlib import Path
import numpy as np
from kenforma.assembly.solver import solve_assembly, _GLOBAL_CACHE
from kenforma.units import degree
from tests.test_assembly_midplane_centres import (
    _grounded_rotated_b, _relative_tilt,
)

def _corenames():
    names = []
    maps = Path("/proc/self/maps")
    paths = set()
    if maps.is_file():
        for line in maps.read_text(errors="ignore").splitlines():
            bits = line.split()
            if len(bits) >= 6 and "blas" in bits[-1].lower():
                paths.add(bits[-1])
    site = Path(np.__file__).resolve().parent.parent
    paths.update(str(p) for p in site.rglob("libscipy_openblas*.so"))
    paths.update(str(p) for p in site.rglob("*openblas*.so"))
    for path in sorted(paths):
        try:
            lib = ctypes.CDLL(path)
        except OSError:
            continue
        for fn in (
            "openblas_get_corename",
            "scipy_openblas_get_corename",
            "scipy_openblas_get_corename64_",
        ):
            if not hasattr(lib, fn):
                continue
            func = getattr(lib, fn)
            func.restype = ctypes.c_char_p
            raw = func()
            if raw:
                names.append(raw.decode() if isinstance(raw, bytes) else str(raw))
            break
    return names

asm, a, b = _grounded_rotated_b("haswell_angle")
asm.mate_angle(a.face("+X"), b.face("+X"), 0 * degree, name="ang")
asm.mate_midplane(a.face("+X"), b.face("+X"), name="mid")
_GLOBAL_CACHE.clear(asm)
result = solve_assembly(asm, backend="numpy")
tilt = _relative_tilt(a.face("+X").normal_world, b.face("+X").normal_world)
print("CONV", int(bool(result.converged)))
print("WARM", int(bool(result.warm_start)))
print("START", result.start)
print("NITER", int(result.n_iter))
print("TILT", repr(float(tilt)))
print("Y", repr(float(b.transform[1, 3])))
print("Z", repr(float(b.transform[2, 3])))
print("BACKEND", result.gradient_backend)
print("CORES", ",".join(_corenames()) if _corenames() else "")
'''
    env = os.environ.copy()
    env['PYTHONPATH'] = os.pathsep.join(
        [_REPO.as_posix(), env.get('PYTHONPATH', '')])
    # Parent must not leak a core type; the child sets it before numpy.
    env.pop('OPENBLAS_CORETYPE', None)
    proc = subprocess.run(
        [sys.executable, '-c', script],
        cwd=_REPO,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + '\n' + proc.stderr
    got = dict(line.split(' ', 1) for line in proc.stdout.strip().splitlines()
               if line)
    cores = [c for c in got.get('CORES', '').split(',') if c]
    if not cores:
        pytest.skip('no OpenBLAS corename symbol on this host')
    if any(c != 'Haswell' for c in cores):
        pytest.skip(
            'OPENBLAS_CORETYPE ignored '
            f'(cores={cores})')
    assert cores, proc.stdout
    assert all(c == 'Haswell' for c in cores), proc.stdout
    assert got['CONV'] == '1', proc.stdout
    assert got['WARM'] == '0', proc.stdout
    assert got['START'] == 'cold', proc.stdout
    assert int(got['NITER']) > 0, proc.stdout
    assert float(got['TILT']) <= 1e-8, proc.stdout
    assert abs(float(got['Y']) - 0.007) <= 1e-8, proc.stdout
    assert abs(float(got['Z']) - 0.080) <= 1e-8, proc.stdout


def test_mateconstraint_residual_angle_0_is_linear_not_cos():
    """K7: MateConstraint.residual reverted to the signed cos form."""
    asm, a, b = _grounded_rotated_b('k7_residual')
    _keep_translation_drop_rotation(b, extra_rz_deg=math.degrees(_PHI))
    asm.mate_angle(a.face('+X'), b.face('+X'), 0 * degree, name='ang')
    mc = next(m for m in asm.mates if m.name == 'ang')
    r = float(mc.residual())
    mag = 2.0 * math.sin(_PHI / 2.0)
    assert r == pytest.approx(mag, rel=1e-6)
    na = a.face('+X').normal_world
    nb = b.face('+X').normal_world
    quadratic = abs(float(np.dot(na, nb)) - 1.0)
    assert r > 100.0 * quadratic
    # Signed cos-form is negative near 0°; the linear residual is ≥ 0.
    assert r > 0.0


def test_unrolled_jax_angle_align_is_linear(jax_x64):
    """K8: unrolled JAX ANGLE 0/180 path reverted to the quadratic cos-form."""
    jax = _jax_or_skip()
    import jax.numpy as jnp
    # x64 must already be on before the first JAX array (the jax_x64
    # fixture). A later solve_assembly cannot fix a float32 array.
    assert jax.config.jax_enable_x64 is True, (
        'jax_enable_x64 is off at the start of the unrolled test; '
        'request the jax_x64 fixture')
    from kenforma.assembly.solver import _build_jax_residual_fn

    asm, a, b = _grounded_rotated_b('k8_unrolled')
    _keep_translation_drop_rotation(b, extra_rz_deg=math.degrees(_PHI))
    asm.mate_angle(a.face('+X'), b.face('+X'), 0 * degree, name='ang')
    free = [i for i in asm.instances if i.name not in _grounded_names(asm)]
    fixed = {i.name: i.transform.copy()
             for i in asm.instances if i.name not in {f.name for f in free}}
    all_T = {i.name: i.transform.copy() for i in asm.instances}
    x = np.concatenate([_pack_pose(i) for i in free])
    ref = _compute_residuals(x, free, all_T, asm.mates)
    assert ref.shape == (3,)
    res_fn = _build_jax_residual_fn(free, fixed, asm.mates)
    got = np.asarray(res_fn(jnp.array(x, dtype=jnp.float64)))
    np.testing.assert_allclose(got, ref, atol=1e-15)
    mag = float(np.linalg.norm(got))
    assert mag == pytest.approx(_PHI, rel=0.02)
    quadratic = abs(float(np.dot(a.face('+X').normal_world,
                                 b.face('+X').normal_world)) - 1.0)
    assert mag > 100.0 * quadratic

    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend='dense', graph='unrolled')
    assert result.converged, result.summary()
    tilt = _measured_tilt_from_target(
        a.face('+X').normal_world, b.face('+X').normal_world, 0.0)
    assert tilt <= 1e-8, tilt


@pytest.mark.parametrize('start', [False, True])
def test_jax_x64_helper_turns_x64_on_and_restores_it(start):
    """The helper is on inside its block and puts back what it found."""
    jax = _jax_or_skip()
    import jax.numpy as jnp
    outer = bool(jax.config.jax_enable_x64)
    try:
        jax.config.update('jax_enable_x64', start)
        with _jax_x64():
            assert jax.config.jax_enable_x64 is True
            assert jnp.array(0.5, dtype=jnp.float64).dtype == jnp.float64
        assert bool(jax.config.jax_enable_x64) is start
    finally:
        jax.config.update('jax_enable_x64', outer)


def _isolated_env():
    env = os.environ.copy()
    env['PYTHONPATH'] = os.pathsep.join(
        [_REPO.as_posix(), env.get('PYTHONPATH', '')])
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    # A fresh process with JAX's default (x64 off) and no xdist state.
    for key in list(env):
        if key in ('JAX_ENABLE_X64', _REQUIRE_JAX) or key.startswith('PYTEST_'):
            env.pop(key)
    return env


_THIS = 'tests/test_assembly_angle_align.py'
_SEEN_X64 = r'''
import json
import sys

import pytest


OFF = sys.argv[1] == '--x64-off-at-call'
ARGS = sys.argv[2:] if OFF else sys.argv[1:]


class _Seen:
    def __init__(self):
        self.x64 = {}

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_call(self, item):
        import jax
        if OFF:
            jax.config.update('jax_enable_x64', False)
        self.x64[item.name] = bool(jax.config.jax_enable_x64)
        yield


seen = _Seen()
rc = pytest.main(['-q', '-p', 'no:cacheprovider', '-p', 'no:randomly',
                  '-p', 'no:xdist', *ARGS], plugins=[seen])
print('SEEN ' + json.dumps(seen.x64))
print('RC %d' % int(rc))
'''


def test_unrolled_jax_test_sees_x64_and_leaves_it_as_found():
    """#4171 K3 / K4 / N4: x64 is on when the unrolled test body starts
    and off again for the next test, in a fresh process (no earlier
    solve_assembly turned it on), whatever the worker order."""
    _jax_or_skip()
    first = _THIS + '::test_angle_align_sense_at_0_180_and_general'
    unrolled = _THIS + '::test_unrolled_jax_angle_align_is_linear'
    after = _THIS + '::test_mateconstraint_residual_angle_0_is_linear_not_cos'
    proc = subprocess.run(
        [sys.executable, '-c', _SEEN_X64, first, unrolled, after],
        cwd=_REPO, env=_isolated_env(), capture_output=True, text=True,
        timeout=600, check=False)
    out = proc.stdout + '\n' + proc.stderr
    lines = dict(line.split(' ', 1) for line in proc.stdout.splitlines()
                 if line.startswith(('SEEN ', 'RC ')))
    assert 'SEEN' in lines, out[-4000:]
    import json
    seen = json.loads(lines['SEEN'])
    assert seen == {
        'test_angle_align_sense_at_0_180_and_general': False,
        'test_unrolled_jax_angle_align_is_linear': True,
        'test_mateconstraint_residual_angle_0_is_linear_not_cos': False,
    }, (seen, out[-4000:])
    assert lines['RC'] == '0', out[-4000:]


def test_unrolled_jax_test_says_x64_is_off_before_any_array():
    """#4171 FU: with x64 forced off as the body starts, the unrolled test
    fails on its start assertion (not on a float32 1e-15 miss)."""
    _jax_or_skip()
    proc = subprocess.run(
        [sys.executable, '-c', _SEEN_X64, '--x64-off-at-call',
         _THIS + '::test_unrolled_jax_angle_align_is_linear'],
        cwd=_REPO, env=_isolated_env(), capture_output=True, text=True,
        timeout=600, check=False)
    out = proc.stdout + '\n' + proc.stderr
    assert 'RC 1' in proc.stdout, out[-4000:]
    assert ('jax_enable_x64 is off at the start of the unrolled test'
            in out), out[-4000:]


_NO_JAX = r'''
import sys

sys.modules['jax'] = None  # import jax -> ImportError, as without JAX

import pytest

sys.exit(pytest.main(['-q', '-rA', '-p', 'no:cacheprovider',
                      '-p', 'no:randomly', '-p', 'no:xdist',
                      *sys.argv[1:]]))
'''


def test_non_jax_tests_still_run_without_jax():
    """#4171 K4: the x64 fixture never skips a test that does not use JAX."""
    proc = subprocess.run(
        [sys.executable, '-c', _NO_JAX,
         _THIS + '::test_angle_align_sense_at_0_180_and_general',
         _THIS + '::test_unrolled_jax_angle_align_is_linear'],
        cwd=_REPO, env=_isolated_env(), capture_output=True, text=True,
        timeout=600, check=False)
    out = proc.stdout + '\n' + proc.stderr
    assert proc.returncode == 0, out[-4000:]
    assert ('PASSED ' + _THIS
            + '::test_angle_align_sense_at_0_180_and_general') in out, (
        out[-4000:])
    assert ('SKIPPED' in out) and ('1 passed, 1 skipped' in out), out[-4000:]


def test_required_jax_fails_rather_than_skips_the_jax_pins():
    """#4188 N3: under KENFORMA_REQUIRE_JAX=1 a missing jax is a failure.

    No pull-request job had jax, so every JAX pin here skipped and
    guarded nothing. hardware.yml quick now installs CPU jax for them
    and sets the flag; this pin proves the flag turns "no jax" red
    instead of a vacuous green, wherever this file runs.
    """
    env = _isolated_env()
    env[_REQUIRE_JAX] = '1'
    proc = subprocess.run(
        [sys.executable, '-c', _NO_JAX,
         _THIS + '::test_angle_align_sense_at_0_180_and_general',
         _THIS + '::test_unrolled_jax_angle_align_is_linear',
         _THIS + '::test_jax_x64_helper_turns_x64_on_and_restores_it'],
        cwd=_REPO, env=env, capture_output=True, text=True,
        timeout=600, check=False)
    out = proc.stdout + '\n' + proc.stderr
    assert proc.returncode == 1, out[-4000:]
    assert 'KENFORMA_REQUIRE_JAX=1 but jax does not import' in out, (
        out[-4000:])
    assert 'SKIPPED' not in out, out[-4000:]
    assert ('PASSED ' + _THIS
            + '::test_angle_align_sense_at_0_180_and_general') in out, (
        out[-4000:])
    # The fixture fails at setup (ERROR); the two helper cases fail.
    assert '2 failed, 1 passed, 1 error' in out, out[-4000:]


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_angle_0_from_antiparallel_converges(backend):
    """S2: ANGLE(0) starting exactly antiparallel. π-flip start."""
    asm, a, b = _grounded_rotated_b(f'anti0_{backend}')
    _keep_translation_drop_rotation(b, extra_rz_deg=180.0)
    assert float(np.dot(a.face('+X').normal_world,
                        b.face('+X').normal_world)) == pytest.approx(-1.0)
    asm.mate_angle(a.face('+X'), b.face('+X'), 0 * degree, name='ang')
    free = [i for i in asm.instances if i.name not in _grounded_names(asm)]
    all_T = {i.name: i.transform.copy() for i in asm.instances}
    x = np.concatenate([_pack_pose(i) for i in free])
    flip = _align_start_offsets(x, free, all_T, asm.mates)
    assert flip is not None
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend)
    assert result.converged, result.summary()
    na = a.face('+X').normal_world
    nb = b.face('+X').normal_world
    assert float(np.dot(na, nb)) == pytest.approx(1.0, abs=1e-8)
    tilt = _measured_tilt_from_target(na, nb, 0.0)
    assert tilt <= 1e-8, f'{backend} antiparallel ANGLE(0) tilt {tilt}'
    assert abs(float(b.transform[1, 3]) - 0.007) <= 1e-8
    assert abs(float(b.transform[2, 3]) - 0.080) <= 1e-8


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_angle_180_from_parallel_converges(backend):
    """S2: ANGLE(180) starting exactly parallel. π-flip start."""
    asm, a, b = _grounded_rotated_b(f'par180_{backend}')
    _keep_translation_drop_rotation(b)
    assert float(np.dot(a.face('+X').normal_world,
                        b.face('+X').normal_world)) == pytest.approx(1.0)
    asm.mate_angle(a.face('+X'), b.face('+X'), 180 * degree, name='ang')
    free = [i for i in asm.instances if i.name not in _grounded_names(asm)]
    all_T = {i.name: i.transform.copy() for i in asm.instances}
    x = np.concatenate([_pack_pose(i) for i in free])
    flip = _align_start_offsets(x, free, all_T, asm.mates)
    assert flip is not None
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend)
    assert result.converged, result.summary()
    na = a.face('+X').normal_world
    nb = b.face('+X').normal_world
    assert float(np.dot(na, nb)) == pytest.approx(-1.0, abs=1e-8)
    tilt = _measured_tilt_from_target(na, nb, math.pi)
    assert tilt <= 1e-8, f'{backend} parallel ANGLE(180) tilt {tilt}'
    assert abs(float(b.transform[1, 3]) - 0.007) <= 1e-8
    assert abs(float(b.transform[2, 3]) - 0.080) <= 1e-8


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_unconverged_angle_90_from_parallel_applies_best_attempt(backend):
    """S3: ANGLE(90) from a parallel start. Best attempt, not fully solved."""
    asm, a, b = _grounded_rotated_b(f'a90_{backend}')
    _keep_translation_drop_rotation(b)
    start_b = b.transform.copy()
    asm.mate_angle(a.face('+X'), b.face('+X'), 90 * degree, name='ang')
    free = [i for i in asm.instances if i.name not in _grounded_names(asm)]
    all_T = {i.name: i.transform.copy() for i in asm.instances}
    x = np.concatenate([_pack_pose(i) for i in free])
    r0 = _compute_residuals(x, free, all_T, asm.mates)
    rms_in = math.sqrt(float(np.dot(r0, r0)) / max(len(r0), 1))
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend)
    assert result.residual < rms_in, result.summary()
    # Applied pose is the attempt, not the parallel start and not origin.
    np.testing.assert_allclose(b.transform[:3, 3], start_b[:3, 3], atol=1e-8)
    assert not np.allclose(b.transform[:3, :3], np.eye(3), atol=1e-3)
    na = a.face('+X').normal_world
    nb = b.face('+X').normal_world
    ang = math.degrees(math.acos(float(np.clip(np.dot(na, nb), -1.0, 1.0))))
    assert ang == pytest.approx(90.0, abs=0.01)
    # dense/numpy L-BFGS-B stop at ~2.25e-6, just above tol*100; sparse
    # LM can finish. The pin is: the near-solution is applied, and a
    # backend that does not meet the threshold stays converged=False.
    if backend != 'sparse':
        assert result.converged is False, result.summary()
        assert result.start in ('nudged', 'cold', 'flip')
    # Applied unconverged pose is cached for the next warm start.
    assert _GLOBAL_CACHE.get(asm) is not None


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_worse_than_start_leaves_input_poses(backend, monkeypatch):
    """S3: a worse-than-start attempt leaves the input poses unmoved."""
    import kenforma.assembly.solver as solver_mod

    asm, a, b = _grounded_rotated_b(f'worse_{backend}')
    asm.mate_angle(a.face('+X'), b.face('+X'), 0 * degree, name='ang')
    start_b = b.transform.copy()
    free = [i for i in asm.instances if i.name not in _grounded_names(asm)]
    x_cold = np.concatenate([_pack_pose(i) for i in free])
    x_worse = x_cold.copy()
    x_worse[0] += 1.0
    x_worse[3] += 1.0

    def _only_worse(x_c, cached, **kwargs):
        return [('worse', x_worse)]

    class _Frozen:
        def __init__(self, x):
            self.x = np.asarray(x, dtype=np.float64)
            self.nit = 0
            self.message = 'frozen'
            self.cancelled = False

    def _freeze_min(*args, **kwargs):
        x0 = kwargs.get('x0')
        if x0 is None:
            for arg in args:
                if isinstance(arg, np.ndarray):
                    x0 = arg
                    break
        return _Frozen(x0)

    monkeypatch.setattr(solver_mod, '_start_candidates', _only_worse)
    monkeypatch.setattr(solver_mod, 'minimize', _freeze_min)
    monkeypatch.setattr(
        'kenforma.gpu.sparse_mate_solver.minimize_sparse',
        lambda *a, **k: _freeze_min(*a, **k),
    )
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend, max_iter=0)
    assert result.converged is False, result.summary()
    np.testing.assert_array_equal(b.transform, start_b)
    assert result.start == 'cold'
    # Discarded attempt is not cached: a later solve is not a warm start.
    monkeypatch.undo()
    again = solve_assembly(asm, backend=backend, max_iter=0)
    assert again.warm_start is False
