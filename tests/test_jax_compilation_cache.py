"""
tests/test_jax_compilation_cache.py
===================================
The assembly solver's JAX compilation cache.

A cold open compiles ``jit(value_and_grad(energy_jax))``. The next
process has to read that executable back, not compile it again. Timing
is not the proof: the cache directory's file count stays put, and JAX
logs a hit for ``jit_energy_jax``.

The compiled program contains mate values as constants, so a controlled
assembly must not leave those bytes under the ordinary user cache.
Uncontrolled entries live in a versioned subdirectory of
``~/.cache/kenforma/jax`` (or ``$XDG_CACHE_HOME``). Controlled entries
live under ``$KENFORMA_CONTROLLED_CACHE_DIR/jax`` and nowhere else; with
that root unset, or with ``CI`` set, nothing is written.

The solve tests run in fresh interpreters so they cannot see the
parent's compilation cache, and with ``JAX_PLATFORMS=cpu`` so they stay
on CPU and off the network. When JAX is not installed they skip. The
directory tests do not need JAX and always run.
"""

from __future__ import annotations

import os
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from kenforma.assembly.jax_cache import (
    CACHE_MAX_BYTES,
    _apply_bounds,
    assembly_compilation_cache,
    cache_version_dirname,
    jax_compilation_cache_dir,
    prune_cache_to_cap,
    prune_stale_version_dirs,
)
from kenforma.assembly.solver import ASSEMBLY_ENERGY_VERSION

REPO_ROOT = Path(__file__).parent.parent

# Distinctive mate gap. The compiled executable stores it in metres.
_MATE_INCH = 12.3456789
_METRES = _MATE_INCH * 0.0254
# Kernel's sketch repro: length 3.0123457 in becomes an HLO constant,
# the squared SI length (and its negation) inside jit_energy.
_SKETCH_INCH = 3.0123457
_SKETCH_METRES = _SKETCH_INCH * 0.0254

_SOLVE = """
import logging
import sys
sys.path.insert(0, __REPO_ROOT__)

_cache_logs = []

class _CacheLog(logging.Handler):
    def emit(self, record):
        if 'compilation cache' in record.getMessage():
            _cache_logs.append(record)

logging.getLogger('kenforma.assembly.jax_cache').addHandler(_CacheLog())

from pathlib import Path
from kenforma.assembly import Assembly, PartInstance
from kenforma.units import UnitSystem, degree, inch

units = UnitSystem(length=inch, angle=degree)
assembly = Assembly('jax_cache_probe', units, base_path=Path('/tmp'))
fixed = PartInstance(
    name='fixed', source_path=Path('fixed.kenforma'), part=None, units=units,
)
free = PartInstance(
    name='free', source_path=Path('free.kenforma'), part=None, units=units,
)
assembly._instances.append(fixed)
assembly._instances.append(free)
__SETUP__

from kenforma.assembly.solver import solve_assembly
result = solve_assembly(assembly, graph=__GRAPH__)
print('CONVERGED', bool(result.converged))
print('BACKEND', result.gradient_backend)
print('GRAPH', __GRAPH__)
print('LEVEL', assembly.classification_level.name)
print('LOGCOUNT', len(_cache_logs))
if _cache_logs:
    print('LOG', _cache_logs[0].levelname, _cache_logs[0].name)
    print('LOGMSG', _cache_logs[0].getMessage())
__AFTER__
import jax
config = jax.config
print('CONFIG', getattr(config, 'jax_compilation_cache_dir', None))
print('ENABLED', getattr(config, 'jax_enable_compilation_cache', 'absent'))
print('MIN_TIME', getattr(config, 'jax_persistent_cache_min_compile_time_secs', 'absent'))
print('MIN_SIZE', getattr(config, 'jax_persistent_cache_min_entry_size_bytes', 'absent'))
print('MAX_SIZE', getattr(config, 'jax_compilation_cache_max_size', 'absent'))
"""

_SETUP_PARALLEL = """
assembly.mate_fixed(fixed)
free.rotate_x(45.0 * degree)
assembly.mate_parallel(fixed.face('+Z'), free.face('+Z'), name='flat')
"""

# +Z against -Z is the pair whose residual bakes in the signed gap.
# The file classification is set on the instance: a header string the
# runner does not recognise would fail closed to CLASSIFIED, which is
# also controlled, but ITAR is the level this test means.
_SETUP_CONTROLLED = """
from kenforma.runner import Classification
assembly._file_classification = Classification.ITAR
assembly.mate_fixed(fixed)
assembly.mate_distance(
    fixed.face('+Z'), free.face('-Z'), 12.3456789 * inch, name='gap',
)
"""

# Runs after the assembly solve, still in that process. The dimension
# is the value Kernel found in the user cache when the persistent cache
# was left on.
_SKETCH_AFTER = """
import os
_cache_root = Path(os.environ['XDG_CACHE_HOME']) / 'kenforma' / 'jax'

def _count_files(path):
    if not path.exists():
        return 0
    return sum(1 for entry in path.rglob('*') if entry.is_file())

print('FILES_BEFORE', _count_files(_cache_root))
from kenforma.sketch import Sketch
from kenforma.solver import ConstraintSolver, SolverConfig
sk = Sketch(units=units)
A = sk.point(0.0 * inch, 0.0 * inch, name='A')
B = sk.point(3.0 * inch, 0.0 * inch, name='B')
L1 = sk.line(A, B, name='L1')
sk.constrain(
    sk.fixed_point(A),
    sk.horizontal(L1),
    sk.length(L1) == 3.0123457,
)
sk_result = ConstraintSolver(SolverConfig()).solve(sk)
print('SKETCH_STATUS', sk_result.status.name)
print('SKETCH_RESIDUAL', sk_result.residual)
print('FILES_AFTER', _count_files(_cache_root))
"""

# Holds the assembly warm-up open on one thread and solves a sketch on
# another. The sketch must block on the compilation-cache lock; if it
# compiled during the warm-up it would store 3.0123457 in.
_THREADED_SKETCH = """
import sys
import threading
import time
sys.path.insert(0, __REPO_ROOT__)

import jax
import jax.numpy as jnp
from kenforma.assembly.jax_cache import assembly_compilation_cache
from kenforma.sketch import Sketch
from kenforma.solver import ConstraintSolver, SolveMethod, SolverConfig
from kenforma.units import UnitSystem, degree, inch

units = UnitSystem(length=inch, angle=degree)
release = threading.Event()
opened = threading.Event()
sketch_done = threading.Event()
errors = []

def _compile_graph():
    import numpy as np
    from pathlib import Path
    from kenforma.assembly import Assembly, PartInstance
    from kenforma.assembly.solver import _build_jax_residual_fn, _pack_pose
    assembly = Assembly('probe', units, base_path=Path('/tmp'))
    fixed = PartInstance(
        name='fixed', source_path=Path('fixed.kenforma'), part=None, units=units,
    )
    free = PartInstance(
        name='free', source_path=Path('free.kenforma'), part=None, units=units,
    )
    assembly._instances.append(fixed)
    assembly._instances.append(free)
    assembly.mate_fixed(fixed)
    free.rotate_x(45.0 * degree)
    assembly.mate_parallel(fixed.face('+Z'), free.face('+Z'), name='flat')
    free_insts = [inst for inst in assembly.instances if inst.name != 'fixed']
    fixed_transforms = {'fixed': fixed.transform.copy()}
    x_test = np.concatenate([_pack_pose(inst) for inst in free_insts])
    jax.config.update('jax_enable_x64', True)
    if __GRAPH__ == 'unrolled':
        res_fn = _build_jax_residual_fn(
            free_insts, fixed_transforms, assembly.mates,
        )

        def energy_jax(x):
            r = res_fn(x)
            return jnp.dot(r, r)

        jax.jit(jax.value_and_grad(energy_jax))(jnp.array(x_test))
    else:
        from kenforma.assembly.batched_mates import (
            pack_assembly, make_batched_objective,
        )
        pack = pack_assembly(
            free_insts, fixed_transforms, assembly.mates, pad=True,
        )
        make_batched_objective(pack)(x_test)

def hold():
    try:
        with assembly_compilation_cache(jax, controlled=False, energy_version=1):
            _compile_graph()
            opened.set()
            if not release.wait(timeout=90):
                errors.append('holder timed out')
    except Exception as exc:
        errors.append('holder ' + repr(exc))
        opened.set()

def _call_valgrad():
    import numpy as np
    import sympy as sp
    from kenforma.solver.config import SolverConfig
    from kenforma.solver.variables import VariableRegistry
    from kenforma.solver.variational import VariationalSystem
    reg = VariableRegistry()
    sym = reg.add_scalar('L', 0.01)
    target = 3.0123457 * 0.0254
    system = VariationalSystem(
        [sym - target], reg, {}, SolverConfig(),
    )
    system.jax_value_and_grad(np.array([0.01]))
    print('VALGRAD_OK', True)

def solve_sketch():
    try:
        if __CALL__ == 'valgrad':
            _call_valgrad()
        else:
            sk = Sketch(units=units)
            A = sk.point(0.0 * inch, 0.0 * inch, name='A')
            B = sk.point(3.0 * inch, 0.0 * inch, name='B')
            L1 = sk.line(A, B, name='L1')
            sk.constrain(
                sk.fixed_point(A),
                sk.horizontal(L1),
                sk.length(L1) == 3.0123457,
            )
            result = ConstraintSolver(
                SolverConfig(method=SolveMethod.LBFGS),
            ).solve(sk)
            print('SKETCH_STATUS', result.status.name)
    except Exception as exc:
        errors.append('sketch ' + repr(exc))
    finally:
        sketch_done.set()

def waiting_on_the_cache_lock(thread):
    frame = sys._current_frames().get(thread.ident)
    while frame is not None:
        if frame.f_code.co_name == 'compilation_cache_lock':
            return True
        frame = frame.f_back
    return False

holder = threading.Thread(target=hold, name='warmup')
holder.start()
if not opened.wait(60):
    raise SystemExit('warmup did not open')
sketch = threading.Thread(target=solve_sketch, name='sketch')
sketch.start()
saw_block = False
deadline = time.time() + 45
while time.time() < deadline:
    if sketch_done.is_set():
        break
    if waiting_on_the_cache_lock(sketch):
        saw_block = True
        break
    time.sleep(0.05)
print('BLOCKED', saw_block)
print('ERRORS', '; '.join(errors))
if not saw_block:
    release.set()
    raise SystemExit('sketch did not wait on the compilation cache lock')
release.set()
sketch.join(timeout=90)
holder.join(timeout=30)
print('SKETCH_DONE', sketch_done.is_set())
"""

# A sketch compile on the warm-up's own thread must re-enter the lock.
_NESTED_SKETCH = """
import sys
sys.path.insert(0, __REPO_ROOT__)

import jax
from kenforma.assembly.jax_cache import assembly_compilation_cache
from kenforma.sketch import Sketch
from kenforma.solver import ConstraintSolver, SolverConfig
from kenforma.units import UnitSystem, degree, inch

units = UnitSystem(length=inch, angle=degree)
with assembly_compilation_cache(jax, controlled=False, energy_version=1):
    sk = Sketch(units=units)
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(3.0 * inch, 0.0 * inch, name='B')
    L1 = sk.line(A, B, name='L1')
    sk.constrain(
        sk.fixed_point(A),
        sk.horizontal(L1),
        sk.length(L1) == 3.0123457,
    )
    result = ConstraintSolver(SolverConfig()).solve(sk)
    print('SKETCH_STATUS', result.status.name)
print('NESTED_OK', True)
"""


def test_linux_cache_honours_xdg_cache_home(tmp_path):
    home = tmp_path / 'home'
    cache = tmp_path / 'xdg-cache'
    path = jax_compilation_cache_dir(
        home=home, platform='linux',
        environ={'XDG_CACHE_HOME': str(cache)},
    )
    assert path == cache / 'kenforma' / 'jax'


def test_linux_cache_defaults_to_dot_cache(tmp_path):
    home = tmp_path / 'home'
    path = jax_compilation_cache_dir(home=home, platform='linux', environ={})
    assert path == home / '.cache' / 'kenforma' / 'jax'


def test_empty_xdg_cache_home_is_unset(tmp_path):
    home = tmp_path / 'home'
    path = jax_compilation_cache_dir(
        home=home, platform='linux', environ={'XDG_CACHE_HOME': '   '},
    )
    assert path == home / '.cache' / 'kenforma' / 'jax'


def test_macos_cache_uses_the_library_cache(tmp_path):
    home = tmp_path / 'home'
    path = jax_compilation_cache_dir(home=home, platform='darwin', environ={})
    assert path == home / 'Library' / 'Caches' / 'Kenforma' / 'jax'


def test_windows_cache_uses_local_app_data(tmp_path):
    home = tmp_path / 'home'
    local = tmp_path / 'Local'
    path = jax_compilation_cache_dir(
        home=home, platform='win32', environ={'LOCALAPPDATA': str(local)},
    )
    assert path == local / 'Kenforma' / 'Kenforma' / 'jax'


def test_windows_cache_falls_back_under_the_home_directory(tmp_path):
    home = tmp_path / 'home'
    path = jax_compilation_cache_dir(home=home, platform='win32', environ={})
    assert path == (
        home / 'AppData' / 'Local' / 'Kenforma' / 'Kenforma' / 'jax'
    )


def test_version_dirname_nests_energy_under_the_jax_install():
    name = cache_version_dirname(
        energy_version=3,
        jax_version='0.11.2',
        jaxlib_version='0.10.0',
        platform='cpu',
    )
    assert name == Path('jax0.11.2-jaxlib0.10.0-cpu') / 'v3'


def test_stale_energy_dirs_go_and_other_jax_installs_stay(tmp_path):
    root = tmp_path / 'jax'
    current = root / 'jax0.11.2-jaxlib0.11.2-cpu' / 'v1'
    stale = root / 'jax0.11.2-jaxlib0.11.2-cpu' / 'v0'
    other = root / 'jax0.10.0-jaxlib0.10.0-cpu' / 'v1'
    kept = root / 'notes'
    current.mkdir(parents=True)
    stale.mkdir()
    (stale / 'old-cache').write_bytes(b'old')
    other.mkdir(parents=True)
    (other / 'other-cache').write_bytes(b'other')
    kept.mkdir()
    (kept / 'keep.txt').write_text('keep', encoding='utf-8')

    prune_stale_version_dirs(current)

    assert current.is_dir()
    assert not stale.exists()
    assert (other / 'other-cache').read_bytes() == b'other'
    assert (kept / 'keep.txt').read_text(encoding='utf-8') == 'keep'


def test_prune_drops_oldest_cache_files_until_under_the_cap(tmp_path):
    cache = tmp_path / 'v1-jax'
    cache.mkdir()
    oldest = cache / 'aaa-cache'
    newer = cache / 'bbb-cache'
    other = cache / 'readme.txt'
    oldest.write_bytes(b'a' * 100)
    newer.write_bytes(b'b' * 100)
    other.write_bytes(b'c' * 1000)
    os.utime(oldest, (1_000, 1_000))
    os.utime(newer, (2_000, 2_000))

    prune_cache_to_cap(cache, max_bytes=100)

    assert not oldest.exists()
    assert newer.read_bytes() == b'b' * 100
    assert other.read_bytes() == b'c' * 1000


def _reset_cache_module():
    import kenforma.assembly.jax_cache as jc
    jc._user_known = False
    jc._user_dir = None
    jc._user_min_time = False
    jc._user_min_size = False
    jc._user_xla_caches = False
    jc._user_include_metadata = False
    jc._active = jc._UNSET
    jc._warned = False


def _jax_cache_config(jax):
    config = jax.config
    return (
        config.jax_compilation_cache_dir,
        bool(config.jax_enable_compilation_cache),
        float(config.jax_persistent_cache_min_compile_time_secs),
        int(config.jax_persistent_cache_min_entry_size_bytes),
        int(config.jax_compilation_cache_max_size),
        getattr(config, 'jax_persistent_cache_enable_xla_caches', 'absent'),
        getattr(config, 'jax_compilation_cache_include_metadata_in_key', 'absent'),
    )


def test_the_context_restores_the_config_it_found(tmp_path, monkeypatch):
    pytest.importorskip('jax')
    import jax
    monkeypatch.delenv('KENFORMA_JAX_CACHE', raising=False)
    monkeypatch.delenv('KENFORMA_CACHE', raising=False)
    monkeypatch.delenv('CI', raising=False)
    monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path / 'xdg'))
    _reset_cache_module()
    before = _jax_cache_config(jax)
    with assembly_compilation_cache(jax, controlled=False, energy_version=1):
        during_dir = jax.config.jax_compilation_cache_dir
        assert during_dir
        assert during_dir != before[0]
        assert float(jax.config.jax_persistent_cache_min_compile_time_secs) == 0.0
        xla_caches = getattr(
            jax.config, 'jax_persistent_cache_enable_xla_caches', '',
        )
        assert xla_caches == 'none', xla_caches
        include_meta = getattr(
            jax.config, 'jax_compilation_cache_include_metadata_in_key', False,
        )
        assert include_meta is False
    assert _jax_cache_config(jax) == before


def test_a_user_xla_caches_flag_is_not_overwritten(tmp_path, monkeypatch):
    pytest.importorskip('jax')
    import jax
    monkeypatch.delenv('KENFORMA_JAX_CACHE', raising=False)
    monkeypatch.delenv('KENFORMA_CACHE', raising=False)
    monkeypatch.delenv('CI', raising=False)
    monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path / 'xdg'))
    monkeypatch.setenv('JAX_PERSISTENT_CACHE_ENABLE_XLA_CACHES', 'all')
    default = jax.config.jax_persistent_cache_enable_xla_caches
    jax.config.update('jax_persistent_cache_enable_xla_caches', 'all')
    _reset_cache_module()
    try:
        with assembly_compilation_cache(jax, controlled=False, energy_version=1):
            assert jax.config.jax_persistent_cache_enable_xla_caches == 'all'
        assert jax.config.jax_persistent_cache_enable_xla_caches == 'all'
    finally:
        jax.config.update('jax_persistent_cache_enable_xla_caches', default)


def test_a_config_only_xla_caches_flag_is_not_overwritten(tmp_path, monkeypatch):
    pytest.importorskip('jax')
    import jax
    monkeypatch.delenv('KENFORMA_JAX_CACHE', raising=False)
    monkeypatch.delenv('KENFORMA_CACHE', raising=False)
    monkeypatch.delenv('CI', raising=False)
    monkeypatch.delenv('JAX_PERSISTENT_CACHE_ENABLE_XLA_CACHES', raising=False)
    monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path / 'xdg'))
    default = jax.config.jax_persistent_cache_enable_xla_caches
    jax.config.update('jax_persistent_cache_enable_xla_caches', 'all')
    _reset_cache_module()
    try:
        with assembly_compilation_cache(jax, controlled=False, energy_version=1):
            assert jax.config.jax_persistent_cache_enable_xla_caches == 'all'
        assert jax.config.jax_persistent_cache_enable_xla_caches == 'all'
    finally:
        jax.config.update('jax_persistent_cache_enable_xla_caches', default)


def test_a_config_only_metadata_flag_is_not_overwritten(tmp_path, monkeypatch):
    pytest.importorskip('jax')
    import jax
    monkeypatch.delenv('KENFORMA_JAX_CACHE', raising=False)
    monkeypatch.delenv('KENFORMA_CACHE', raising=False)
    monkeypatch.delenv('CI', raising=False)
    monkeypatch.delenv(
        'JAX_COMPILATION_CACHE_INCLUDE_METADATA_IN_KEY', raising=False,
    )
    monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path / 'xdg'))
    default = jax.config.jax_compilation_cache_include_metadata_in_key
    jax.config.update('jax_compilation_cache_include_metadata_in_key', True)
    _reset_cache_module()
    try:
        with assembly_compilation_cache(jax, controlled=False, energy_version=1):
            assert jax.config.jax_compilation_cache_include_metadata_in_key is True
        assert jax.config.jax_compilation_cache_include_metadata_in_key is True
    finally:
        jax.config.update('jax_compilation_cache_include_metadata_in_key', default)


def test_an_exception_inside_the_context_still_restores_the_config(
    tmp_path, monkeypatch,
):
    pytest.importorskip('jax')
    import jax
    monkeypatch.delenv('KENFORMA_JAX_CACHE', raising=False)
    monkeypatch.delenv('KENFORMA_CACHE', raising=False)
    monkeypatch.delenv('CI', raising=False)
    monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path / 'xdg'))
    _reset_cache_module()
    before = _jax_cache_config(jax)
    with pytest.raises(RuntimeError, match='boom'):
        with assembly_compilation_cache(jax, controlled=False, energy_version=1):
            assert jax.config.jax_compilation_cache_dir
            raise RuntimeError('boom')
    assert _jax_cache_config(jax) == before


def test_ncache_counts_only_executables(tmp_path):
    cache = tmp_path / 'v1'
    cache.mkdir()
    (cache / 'jit_assembly_energy-abc-cache').write_bytes(b'exe')
    (cache / 'jit_assembly_energy-abc-atime').write_bytes(b'\x00' * 8)
    (cache / '.lockfile').write_bytes(b'')
    autotune = cache / 'xla_gpu_per_fusion_autotune_cache_dir'
    autotune.mkdir()
    (autotune / 'entry').write_bytes(b'gpu')
    assert _nfiles(cache) == 4
    assert _ncache(cache) == 1


def test_cap_is_two_gibibytes():
    assert CACHE_MAX_BYTES == 2 * 1024 ** 3


def test_filelock_selects_jax_limit_otherwise_prune(tmp_path):
    cache = tmp_path / 'v1'
    cache.mkdir()
    old = cache / 'old-cache'
    old.write_bytes(b'x' * 50)
    os.utime(old, (1_000, 1_000))

    class _Config:
        jax_compilation_cache_max_size = -1

        def update(self, name, value):
            setattr(self, name, value)

    class _Jax:
        config = _Config()

    _apply_bounds(_Jax(), cache, filelock_available=False, max_bytes=10)
    assert _Jax.config.jax_compilation_cache_max_size == -1
    assert not old.exists()

    kept = cache / 'kept-cache'
    kept.write_bytes(b'y' * 50)
    fresh = _Config()
    _Jax.config = fresh
    _apply_bounds(_Jax(), cache, filelock_available=True, max_bytes=123)
    assert fresh.jax_compilation_cache_max_size == 123
    assert kept.exists()


class TestJaxPersistentCompilationCache:
    """Subprocess proofs. Skipped cleanly when JAX is not installed."""

    @pytest.fixture(autouse=True)
    def _jax(self):
        pytest.importorskip('jax')

    def test_a_second_process_hits_the_versioned_cache(self, tmp_path):
        xdg = tmp_path / 'xdg'
        xdg.mkdir()
        cache = xdg / 'kenforma' / 'jax'
        version = _expected_version_dir()
        stale = cache / version.parent / 'v0'
        stale.mkdir(parents=True)
        (stale / 'old-cache').write_bytes(b'old')
        other = cache / 'jax0.9.0-jaxlib0.9.0-cpu' / 'v1'
        other.mkdir(parents=True)
        (other / 'other-cache').write_bytes(b'other')
        kept = cache / 'notes'
        kept.mkdir()
        (kept / 'keep.txt').write_text('keep', encoding='utf-8')
        controlled = tmp_path / 'controlled'
        env = _child_env(xdg)
        env['KENFORMA_CONTROLLED_CACHE_DIR'] = str(controlled)

        first = _solve(env, graph='unrolled')
        assert first['CONVERGED'] == 'True', first['stderr']
        assert first['BACKEND'] == 'jax', first['stderr']
        assert first['GRAPH'] == 'unrolled', first['stderr']
        assert first['LEVEL'] == 'UNCONTROLLED', first['stderr']
        _assert_config_restored(first)
        populated = _ncache(cache / version)
        assert populated > 0, first['stderr']
        assert not stale.exists()
        assert (other / 'other-cache').read_bytes() == b'other'
        assert (kept / 'keep.txt').is_file()
        assert _nfiles(controlled) == 0

        second = _solve(env, graph='unrolled')
        assert second['CONVERGED'] == 'True', second['stderr']
        assert second['BACKEND'] == 'jax', second['stderr']
        assert _ncache(cache / version) == populated, (
            f'{_list_files(cache / version)}\n{second["stderr"]}'
        )
        assert "cache hit for 'jit_energy_jax'" in second['stderr'], (
            second['stderr']
        )

    def test_the_batched_graph_hits_the_cache_in_a_second_process(self, tmp_path):
        xdg = tmp_path / 'xdg'
        xdg.mkdir()
        cache = xdg / 'kenforma' / 'jax'
        version = _expected_version_dir()
        env = _child_env(xdg)

        first = _solve(env, graph='batched')
        assert first['CONVERGED'] == 'True', first['stderr']
        assert first['BACKEND'] == 'jax', first['stderr']
        assert first['GRAPH'] == 'batched', first['stderr']
        _assert_config_restored(first)
        populated = _ncache(cache / version)
        assert populated > 0, first['stderr']

        second = _solve(env, graph='batched')
        assert second['CONVERGED'] == 'True', second['stderr']
        assert second['BACKEND'] == 'jax', second['stderr']
        _assert_config_restored(second)
        assert _ncache(cache / version) == populated, (
            f'{_list_files(cache / version)}\n{second["stderr"]}'
        )
        assert "cache hit for 'jit_assembly_energy'" in second['stderr'], (
            second['stderr']
        )

    def test_import_jax_already_latches_the_compressor(self, tmp_path):
        """C1: import jax loads compilation_cache before _configure runs.

        A pin of zstandard after that import cannot change the hashed
        compressor name. The product therefore does not pin.
        """
        env = _child_env(tmp_path / 'xdg')
        script = """
import sys
print('BEFORE', 'jax._src.compilation_cache' in sys.modules)
import jax
print('AFTER_JAX', 'jax._src.compilation_cache' in sys.modules)
from jax._src import compilation_cache as cc
latched = 'zstandard' if cc.zstandard is not None else 'zlib'
print('LATCHED', latched)
from kenforma.assembly.jax_cache import _configure
print('HAS_PIN', hasattr(
    sys.modules['kenforma.assembly.jax_cache'], '_pin_cache_compression',
))
print('AT_CONFIGURE', 'jax._src.compilation_cache' in sys.modules)
_configure(jax, controlled=False, energy_version=1)
used = 'zstandard' if cc.zstandard is not None else 'zlib'
print('USED', used)
"""
        got = _run_script(env, script, timeout=60)
        assert got['BEFORE'] == 'False', got['stderr']
        assert got['AFTER_JAX'] == 'True', got['stderr']
        assert got['AT_CONFIGURE'] == 'True', got['stderr']
        assert got['HAS_PIN'] == 'False', got['stderr']
        assert got['USED'] == got['LATCHED'], got['stderr']
        assert got['USED'] in ('zstandard', 'zlib'), got['stderr']

    def test_jax_cache_opt_out_writes_nothing(self, tmp_path):
        self._assert_opt_out(tmp_path, 'KENFORMA_JAX_CACHE')

    def test_kenforma_cache_opt_out_writes_nothing(self, tmp_path):
        self._assert_opt_out(tmp_path, 'KENFORMA_CACHE')

    def test_ci_writes_nothing_even_if_controlled_is_allowed(self, tmp_path):
        xdg = tmp_path / 'xdg'
        xdg.mkdir()
        controlled = tmp_path / 'controlled'
        env = _child_env(xdg)
        env['CI'] = '1'
        env['KENFORMA_ALLOW_CONTROLLED_IN_CI'] = '1'
        env['KENFORMA_CONTROLLED_CACHE_DIR'] = str(controlled)
        got = _solve(env)
        assert got['CONVERGED'] == 'True', got['stderr']
        _assert_config_restored(got)
        assert _nfiles(xdg / 'kenforma' / 'jax') == 0
        assert _nfiles(controlled) == 0
        assert _nfiles(Path(env['HOME'])) == 0

    def test_an_unwritable_cache_does_not_fail_the_solve(self, tmp_path):
        # The cache's parent is a file, so mkdir fails even as root
        # (mode bits do not stop the superuser).
        xdg = tmp_path / 'xdg'
        xdg.mkdir()
        (xdg / 'kenforma').write_text('not a directory', encoding='utf-8')
        env = _child_env(xdg)
        got = _solve(env)
        assert got['CONVERGED'] == 'True', got['stderr']
        assert got['BACKEND'] == 'jax', got['stderr']
        _assert_config_restored(got)
        assert got['LOGCOUNT'] == '1', got['stderr']
        assert got['LOG'] == 'WARNING kenforma.assembly.jax_cache'
        assert 'cannot create or write' in got['LOGMSG']

    def test_an_existing_cache_dir_is_not_replaced(self, tmp_path):
        user = tmp_path / 'user-cache'
        user.mkdir()
        xdg = tmp_path / 'xdg'
        xdg.mkdir()
        env = _child_env(xdg)
        env['JAX_COMPILATION_CACHE_DIR'] = str(user)
        got = _solve(env)
        assert got['CONVERGED'] == 'True', got['stderr']
        assert Path(got['CONFIG']).resolve() == user.resolve()
        assert not (xdg / 'kenforma' / 'jax').exists()

    def test_a_user_min_compile_time_is_not_overwritten(self, tmp_path):
        xdg = tmp_path / 'xdg'
        xdg.mkdir()
        env = _child_env(xdg)
        env['JAX_PERSISTENT_CACHE_MIN_COMPILE_TIME_SECS'] = '5'
        got = _solve(env)
        assert got['CONVERGED'] == 'True', got['stderr']
        assert float(got['MIN_TIME']) == 5.0, got['stderr']

    def test_controlled_mate_lands_only_in_the_controlled_root(self, tmp_path):
        xdg = tmp_path / 'xdg'
        xdg.mkdir()
        user = tmp_path / 'user-cache'
        user.mkdir()
        controlled = tmp_path / 'controlled'
        env = _child_env(xdg)
        env['JAX_COMPILATION_CACHE_DIR'] = str(user)
        env['KENFORMA_CONTROLLED_CACHE_DIR'] = str(controlled)
        # The mate gap is a constant in the executable only on the
        # unrolled graph. The batched energy takes mate values as
        # arguments, so the same bytes are not in its cache entry.
        got = _solve(env, controlled=True, graph='unrolled')
        assert got['BACKEND'] == 'jax', got['stderr']
        assert got['GRAPH'] == 'unrolled', got['stderr']
        assert got['LEVEL'] == 'ITAR', got['stderr']
        # The user directory was JAX's own setting, so it is what we
        # restore. The compiled mate did not land there.
        assert Path(got['CONFIG']).resolve() == user.resolve(), got['stderr']
        assert float(got['MIN_TIME']) == 1.0, got['stderr']
        version = controlled / 'jax' / _expected_version_dir()
        assert _nfiles(xdg / 'kenforma' / 'jax') == 0
        assert _nfiles(user) == 0
        assert _nfiles(Path(env['HOME'])) == 0
        assert _cache_contains_metres(version, _METRES), got['stderr']

    def test_controlled_mate_is_not_cached_without_a_controlled_root(
        self, tmp_path,
    ):
        xdg = tmp_path / 'xdg'
        xdg.mkdir()
        env = _child_env(xdg)
        env.pop('KENFORMA_CONTROLLED_CACHE_DIR', None)
        got = _solve(env, controlled=True)
        assert got['BACKEND'] == 'jax', got['stderr']
        assert got['LEVEL'] == 'ITAR', got['stderr']
        _assert_config_restored(got)
        assert _nfiles(xdg / 'kenforma' / 'jax') == 0
        assert _nfiles(Path(env['HOME'])) == 0

    def test_controlled_mate_is_not_cached_in_ci(self, tmp_path):
        xdg = tmp_path / 'xdg'
        xdg.mkdir()
        controlled = tmp_path / 'controlled'
        env = _child_env(xdg)
        env['CI'] = 'true'
        env['KENFORMA_ALLOW_CONTROLLED_IN_CI'] = '1'
        env['KENFORMA_CONTROLLED_CACHE_DIR'] = str(controlled)
        got = _solve(env, controlled=True)
        assert got['LEVEL'] == 'ITAR', got['stderr']
        _assert_config_restored(got)
        assert _nfiles(xdg / 'kenforma' / 'jax') == 0
        assert _nfiles(controlled) == 0
        assert not _cache_contains_metres(tmp_path, _METRES)

    def _assert_opt_out(self, tmp_path, name):
        xdg = tmp_path / 'xdg'
        xdg.mkdir()
        env = _child_env(xdg)
        env[name] = '0'
        for graph in ('batched', 'unrolled'):
            got = _solve(env, graph=graph)
            assert got['CONVERGED'] == 'True', got['stderr']
            assert got['GRAPH'] == graph, got['stderr']
            _assert_config_restored(got)
            assert _nfiles(xdg) == 0, got['stderr']
            assert _nfiles(Path(env['HOME'])) == 0, got['stderr']

    def test_a_following_sketch_solve_writes_nothing(self, tmp_path):
        xdg = tmp_path / 'xdg'
        xdg.mkdir()
        cache = xdg / 'kenforma' / 'jax'
        env = _child_env(xdg)
        got = _solve(env, after=_SKETCH_AFTER, timeout=240)
        assert got['CONVERGED'] == 'True', got['stderr']
        assert got['SKETCH_STATUS'] == 'CONVERGED', got['stderr']
        assert int(got['FILES_BEFORE']) > 0, got['stderr']
        assert got['FILES_AFTER'] == got['FILES_BEFORE'], got['stderr']
        _assert_config_restored(got)
        assert not _cache_contains_metres(cache, _SKETCH_METRES)
        assert not _cache_contains_metres(cache, _SKETCH_METRES ** 2)

    @pytest.mark.parametrize('graph', ['batched', 'unrolled'])
    def test_a_sketch_on_another_thread_writes_no_dimension(self, tmp_path, graph):
        xdg = tmp_path / 'xdg'
        xdg.mkdir()
        cache = xdg / 'kenforma' / 'jax'
        env = _child_env(xdg)
        script = (
            _THREADED_SKETCH
            .replace('__GRAPH__', repr(graph))
            .replace('__CALL__', repr('sketch'))
        )
        got = _run_script(env, script, timeout=180)
        assert got['BLOCKED'] == 'True', got['stderr']
        assert got['SKETCH_DONE'] == 'True', got['stderr']
        assert got['SKETCH_STATUS'] == 'CONVERGED', got['stderr']
        assert got['ERRORS'] == '', got['stderr']
        assert not _cache_contains_metres(cache, _SKETCH_METRES), got['stderr']
        assert not _cache_contains_metres(cache, _SKETCH_METRES ** 2), got['stderr']

    def test_default_pcg_solve_does_not_touch_jax(self):
        """Default SolveMethod.PCG is numpy/scipy, so it takes no cache lock.

        The threaded-sketch probe therefore uses LBFGS / ``_solve_jax``.
        If PCG ever starts compiling under JAX, this pin fails first —
        that path would otherwise skip ``compilation_cache_lock``.
        """
        from contextlib import contextmanager

        import jax

        from kenforma.assembly import jax_cache
        from kenforma.sketch import Sketch
        from kenforma.solver import ConstraintSolver, SolveMethod, SolverConfig
        from kenforma.solver.scaling import ScaledObjective
        from kenforma.solver.variational import VariationalSystem
        from kenforma.units import UnitSystem, degree, inch

        assert SolverConfig().method is SolveMethod.PCG

        touches: list[str] = []
        orig_vgrad = ScaledObjective.jax_value_and_grad
        orig_ensure = VariationalSystem._ensure_jax
        orig_jit = jax.jit
        orig_lock = jax_cache.compilation_cache_lock

        def spy_vgrad(self, y):
            touches.append('jax_value_and_grad')
            return orig_vgrad(self, y)

        def spy_ensure(self):
            touches.append('_ensure_jax')
            return orig_ensure(self)

        def spy_jit(fun, *a, **k):
            compiled = orig_jit(fun, *a, **k)

            def wrapper(*args, **kwargs):
                touches.append('jax.jit')
                return compiled(*args, **kwargs)

            return wrapper

        @contextmanager
        def spy_lock():
            touches.append('compilation_cache_lock')
            with orig_lock():
                yield

        ScaledObjective.jax_value_and_grad = spy_vgrad
        VariationalSystem._ensure_jax = spy_ensure
        jax.jit = spy_jit
        jax_cache.compilation_cache_lock = spy_lock
        try:
            units = UnitSystem(length=inch, angle=degree)
            sk = Sketch(units=units)
            A = sk.point(0.0 * inch, 0.0 * inch, name='A')
            B = sk.point(3.0 * inch, 0.0 * inch, name='B')
            L1 = sk.line(A, B, name='L1')
            sk.constrain(
                sk.fixed_point(A),
                sk.horizontal(L1),
                sk.length(L1) == 3.0,
            )
            result = ConstraintSolver(SolverConfig()).solve(sk)
        finally:
            ScaledObjective.jax_value_and_grad = orig_vgrad
            VariationalSystem._ensure_jax = orig_ensure
            jax.jit = orig_jit
            jax_cache.compilation_cache_lock = orig_lock

        assert result.converged, result.summary()
        assert touches == []

    @pytest.mark.parametrize('graph', ['batched', 'unrolled'])
    def test_jax_value_and_grad_on_another_thread_writes_no_dimension(
        self, tmp_path, graph,
    ):
        xdg = tmp_path / 'xdg'
        xdg.mkdir()
        cache = xdg / 'kenforma' / 'jax'
        env = _child_env(xdg)
        script = (
            _THREADED_SKETCH
            .replace('__GRAPH__', repr(graph))
            .replace('__CALL__', repr('valgrad'))
        )
        got = _run_script(env, script, timeout=180)
        assert got['BLOCKED'] == 'True', got['stderr']
        assert got['SKETCH_DONE'] == 'True', got['stderr']
        assert got['VALGRAD_OK'] == 'True', got['stderr']
        assert got['ERRORS'] == '', got['stderr']
        assert not _cache_contains_metres(cache, _SKETCH_METRES), got['stderr']
        assert not _cache_contains_metres(cache, _SKETCH_METRES ** 2), got['stderr']

    def test_a_sketch_inside_the_warmup_does_not_deadlock(self, tmp_path):
        xdg = tmp_path / 'xdg'
        xdg.mkdir()
        env = _child_env(xdg)
        got = _run_script(env, _NESTED_SKETCH, timeout=120)
        assert got['NESTED_OK'] == 'True', got['stderr']
        assert got['SKETCH_STATUS'] == 'CONVERGED', got['stderr']

    def test_readers_overlap_when_no_warmup_is_running(self):
        from kenforma.assembly.jax_cache import compilation_cache_lock
        peak = 0
        current = 0
        past = 0
        guard = threading.Lock()
        release = threading.Event()
        entered = threading.Barrier(4)

        def reader():
            nonlocal current, peak, past
            with compilation_cache_lock():
                with guard:
                    current += 1
                    peak = max(peak, current)
                entered.wait(timeout=5)
                with guard:
                    past += 1
                release.wait(timeout=5)
                with guard:
                    current -= 1

        threads = [threading.Thread(target=reader) for _ in range(4)]
        for thread in threads:
            thread.start()
        deadline = time.time() + 5
        while time.time() < deadline and past < 4:
            time.sleep(0.01)
        release.set()
        for thread in threads:
            thread.join(timeout=5)
            assert not thread.is_alive()
        assert peak >= 2

    def test_a_waiting_warmup_runs_before_the_next_reader(self):
        import jax
        from kenforma.assembly.jax_cache import (
            _cache_lock,
            assembly_compilation_cache,
            compilation_cache_lock,
        )
        holding = threading.Event()
        release_reader = threading.Event()
        writer_in = threading.Event()
        release_writer = threading.Event()
        second_in = threading.Event()

        def first():
            with compilation_cache_lock():
                holding.set()
                release_reader.wait(timeout=5)

        def writer():
            holding.wait(timeout=5)
            with assembly_compilation_cache(jax, controlled=False, energy_version=1):
                writer_in.set()
                release_writer.wait(timeout=5)

        def second():
            holding.wait(timeout=5)
            while _cache_lock.waiting_writers < 1 and not writer_in.is_set():
                time.sleep(0.005)
            with compilation_cache_lock():
                second_in.set()

        holder = threading.Thread(target=first)
        holder.start()
        assert holding.wait(timeout=5)
        warmup = threading.Thread(target=writer)
        warmup.start()
        deadline = time.time() + 5
        while time.time() < deadline and _cache_lock.waiting_writers < 1:
            time.sleep(0.005)
        assert _cache_lock.waiting_writers >= 1
        follower = threading.Thread(target=second)
        follower.start()
        deadline = time.time() + 5
        while time.time() < deadline and _cache_lock.waiting_readers < 1:
            time.sleep(0.005)
        assert _cache_lock.waiting_readers >= 1
        release_reader.set()
        assert writer_in.wait(timeout=5)
        assert not second_in.is_set()
        release_writer.set()
        for thread in (holder, warmup, follower):
            thread.join(timeout=5)
            assert not thread.is_alive()
        assert second_in.is_set()

    def test_nested_shared_while_a_writer_is_queued_raises(self):
        """A reader that nests while a warm-up is queued must raise.

        Waiting would keep this thread's reader count above zero, so
        the warm-up would never run. The raise has to land inside a
        short join, which is the proof the lock did not hang.
        """
        import jax
        from kenforma.assembly.jax_cache import (
            _cache_lock,
            assembly_compilation_cache,
            compilation_cache_lock,
        )
        holding = threading.Event()
        box: list[BaseException | str] = []

        def reader():
            try:
                with compilation_cache_lock():
                    with compilation_cache_lock():
                        pass
                    holding.set()
                    deadline = time.time() + 2
                    while (
                        time.time() < deadline
                        and _cache_lock.waiting_writers < 1
                    ):
                        time.sleep(0.005)
                    with compilation_cache_lock():
                        box.append('acquired')
            except RuntimeError as exc:
                box.append(exc)

        def writer():
            holding.wait(timeout=2)
            with assembly_compilation_cache(
                jax, controlled=False, energy_version=1,
            ):
                pass

        holder = threading.Thread(target=reader, daemon=True)
        warmup = threading.Thread(target=writer, daemon=True)
        holder.start()
        assert holding.wait(timeout=2)
        warmup.start()
        holder.join(timeout=2)
        warmup.join(timeout=2)
        assert not holder.is_alive()
        assert not warmup.is_alive()
        assert len(box) == 1
        assert isinstance(box[0], RuntimeError)
        assert 'deadlock' in str(box[0])

    def test_shared_to_exclusive_upgrade_raises(self):
        """A thread holding shared must not wait to become the writer.

        That wait includes the thread's own reader count, so it never
        ends. The raise has to land inside a short join.
        """
        import jax
        from kenforma.assembly.jax_cache import (
            assembly_compilation_cache,
            compilation_cache_lock,
        )
        box: list[BaseException | str] = []

        def worker():
            try:
                with compilation_cache_lock():
                    with assembly_compilation_cache(
                        jax, controlled=False, energy_version=1,
                    ):
                        box.append('acquired')
            except RuntimeError as exc:
                box.append(exc)

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
        thread.join(timeout=2)
        assert not thread.is_alive()
        assert len(box) == 1
        assert isinstance(box[0], RuntimeError)
        assert 'deadlock' in str(box[0])


def _expected_version_dir() -> str:
    import jax
    import jaxlib
    return cache_version_dirname(
        energy_version=ASSEMBLY_ENERGY_VERSION,
        jax_version=jax.__version__,
        jaxlib_version=jaxlib.version.__version__,
        platform='cpu',
    )


def _assert_config_restored(fields):
    """After the warm-up the process-global cache settings are back.

    The default before any solve is: no directory, the cache flag left
    on (JAX's own default; a missing directory means nothing is written),
    a 1 second compile floor, and no size cap.
    """
    assert fields['CONFIG'] == 'None', fields.get('stderr', fields)
    assert fields['ENABLED'] == 'True', fields.get('stderr', fields)
    assert float(fields['MIN_TIME']) == 1.0, fields.get('stderr', fields)
    if fields['MAX_SIZE'] != 'absent':
        assert int(fields['MAX_SIZE']) == -1


def _child_env(xdg: Path) -> dict[str, str]:
    env = dict(os.environ)
    env['XDG_CACHE_HOME'] = str(xdg)
    # A private HOME so a missed XDG lookup cannot write into the real
    # ~/.cache. Python then looks for user site-packages under that HOME,
    # so the parent's sys.path has to travel in PYTHONPATH.
    env['HOME'] = str(xdg / 'home')
    env['PYTHONPATH'] = os.pathsep.join(p for p in sys.path if p)
    env['JAX_PLATFORMS'] = 'cpu'
    # Promotes "Persistent compilation cache hit" from DEBUG to WARNING
    # so the child does not have to configure logging itself.
    env['JAX_LOG_COMPILES'] = '1'
    for name in (
        'JAX_COMPILATION_CACHE_DIR',
        'KENFORMA_JAX_CACHE',
        'KENFORMA_CACHE',
        'KENFORMA_CONTROLLED_CACHE_DIR',
        'KENFORMA_ALLOW_CONTROLLED_IN_CI',
        'CI',
        'JAX_PERSISTENT_CACHE_MIN_COMPILE_TIME_SECS',
        'JAX_PERSISTENT_CACHE_MIN_ENTRY_SIZE_BYTES',
        'JAX_PERSISTENT_CACHE_ENABLE_XLA_CACHES',
        'JAX_COMPILATION_CACHE_INCLUDE_METADATA_IN_KEY',
        'JAX_COMPILATION_CACHE_MAX_SIZE',
    ):
        env.pop(name, None)
    return env


def _run_script(env: dict[str, str], script: str, *, timeout: int) -> dict[str, str]:
    proc = subprocess.run(
        [sys.executable, '-c', script.replace('__REPO_ROOT__', repr(str(REPO_ROOT)))],
        capture_output=True, text=True, timeout=timeout, env=env,
        cwd=str(REPO_ROOT),
    )
    fields = _fields(proc.stdout)
    fields['stderr'] = proc.stderr
    fields['returncode'] = str(proc.returncode)
    assert proc.returncode == 0, proc.stderr + '\n' + proc.stdout
    return fields


def _solve(
    env: dict[str, str],
    *,
    controlled: bool = False,
    graph: str = 'batched',
    after: str = '',
    timeout: int = 180,
) -> dict[str, str]:
    setup = _SETUP_CONTROLLED if controlled else _SETUP_PARALLEL
    script = (
        _SOLVE
        .replace('__REPO_ROOT__', repr(str(REPO_ROOT)))
        .replace('__SETUP__', setup)
        .replace('__AFTER__', after)
        .replace('__GRAPH__', repr(graph))
    )
    proc = subprocess.run(
        [sys.executable, '-c', script],
        capture_output=True, text=True, timeout=timeout, env=env,
        cwd=str(REPO_ROOT),
    )
    fields = _fields(proc.stdout)
    fields['stderr'] = proc.stderr
    fields['returncode'] = str(proc.returncode)
    assert proc.returncode == 0, proc.stderr + '\n' + proc.stdout
    return fields


def _fields(stdout: str) -> dict[str, str]:
    fields = {}
    for line in stdout.splitlines():
        key, sep, value = line.partition(' ')
        if sep and key.isupper():
            fields[key] = value
    return fields


def _nfiles(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(1 for entry in path.rglob('*') if entry.is_file())


def _ncache(path: Path) -> int:
    """JAX executables (``*-cache``), not lock / atime / autotune sidecars."""
    if not path.exists():
        return 0
    return sum(1 for entry in path.rglob('*-cache') if entry.is_file())


def _list_files(path: Path) -> str:
    if not path.exists():
        return f'{path} missing'
    names = sorted(
        str(entry.relative_to(path))
        for entry in path.rglob('*') if entry.is_file()
    )
    return ', '.join(names) or 'empty'


def _cache_contains_metres(cache: Path, metres: float) -> bool:
    """True when a decompressed cache file holds the gap as f32 or f64."""
    if not cache.exists():
        return False
    needles = []
    for value in (metres, -metres):
        needles.append(struct.pack('<f', value))
        needles.append(struct.pack('<d', value))
    try:
        from jax._src.compilation_cache import decompress_executable
    except ImportError:
        decompress_executable = None
    for path in cache.rglob('*-cache'):
        raw = path.read_bytes()
        blobs = [raw]
        if decompress_executable is not None:
            try:
                blobs.append(decompress_executable(raw))
            except Exception:
                pass
        for blob in blobs:
            if any(needle in blob for needle in needles):
                return True
    return False
