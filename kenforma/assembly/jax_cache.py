"""
kenforma.assembly.jax_cache
===========================
Turn on JAX's persistent compilation cache for one assembly solve.

The compiled executable contains the mate values as constants, so the
directory is chosen from the assembly's classification every solve, not
once per process:

* Uncontrolled assemblies use the platform user cache
  (``~/.cache/kenforma/jax`` on Linux, ``$XDG_CACHE_HOME`` when set,
  Library/Caches on macOS, LocalAppData on Windows).
* Controlled assemblies use ``controlled_cache_root() / 'jax'``. When
  that root is not configured, the cache stays off. It is never a
  fallback onto the user cache.
* ``KENFORMA_JAX_CACHE=0``, ``KENFORMA_CACHE=0``, and a CI run
  (``CI`` set) leave the cache off.

Entries live under a JAX-install directory
(``jax<ver>-jaxlib<ver>-<platform>``), then an energy-version directory
(``v<ASSEMBLY_ENERGY_VERSION>``). Pruning removes stale ``v*`` siblings
inside that install directory only, so two JAX versions that share a
root do not delete each other. The directory is capped at 2 GiB:
JAX's own limit when ``filelock`` is installed, and an oldest-first
prune otherwise. ``filelock`` is required for JAX's limit; without it
JAX warns on every compile and then silently stops caching.

The cache is enabled only for the assembly warm-up compile.
:func:`assembly_compilation_cache` is a context manager: it points JAX
at the directory, the caller compiles, and ``finally`` restores the
cache directory, the enable flag, and the size thresholds that were in
place before, including when the block raises. A later sketch solve in
the same process therefore does not write into this cache.

JAX 0.10's default ``jax_persistent_cache_enable_xla_caches`` is
``xla_gpu_per_fusion_autotune_cache_dir``. That path is stored on the
compile-options proto and hashed into the persistent-cache key (it is
not in JAX's exclude list), and XLA may write extra files next to the
energy executable. This context sets that flag to ``none`` for the
warm-up so the key is the mate-energy compile alone — the same program
in the next process — and restores the previous value afterwards. A
user who set ``JAX_PERSISTENT_CACHE_ENABLE_XLA_CACHES``, or who already
changed ``jax.config`` away from JAX's default, keeps their setting.
The same rule applies to ``JAX_COMPILATION_CACHE_INCLUDE_METADATA_IN_KEY``
and ``jax_compilation_cache_include_metadata_in_key``.

JAX 0.10 also hashes the compressor name (``zstandard`` or ``zlib``)
into the key when ``jax._src.compilation_cache`` is first loaded.
``import jax`` already loads that module (api → pxla → compiler), so
importing zstandard afterwards cannot change the name. Both processes
import jax the same way and therefore hash the same compressor.

The warm-up takes an exclusive hold of :class:`_CacheLock`. Sketch
compiles (:meth:`VariationalSystem.jax_value_and_grad` and
:meth:`VariationalSystem.gradient`) take a shared hold, so they overlap
when no warm-up is running and wait while one is. The exclusive hold
is re-entrant and preferred over new readers. A sketch compile on the
warm-up's own thread re-enters that hold instead of deadlocking.
Neither wait has a timeout. A sketch blocks for the whole warm-up.
The warm-up blocks for every sketch evaluation that already holds the
shared lock. On the shipped examples that wait is at most about 113 ms;
behind a synthetic 200-residual compile it was 56.6 s. Today the
warm-up runs on the GUI thread and the sketch compiles run on a
drawing-preview or autodim worker, so the usual waiter is a worker,
and a GUI warm-up waits only for sketch evaluations already running.

Eager-op kernels compiled by JAX on other threads can still be cached
while the warm-up holds the exclusive lock. Those entries carry shapes
only, not dimension values. The shared hold covers the two sketch
compile sites, not every JAX eager op.

A user who already set ``JAX_COMPILATION_CACHE_DIR`` keeps that
directory for uncontrolled solves, and a user-set
``jax_persistent_cache_min_compile_time_secs`` is not overwritten.
Switching directories calls ``compilation_cache.reset_cache()`` and
then updates ``jax_compilation_cache_dir`` and
``jax_enable_compilation_cache``. Any failure is logged once and the
cache is left off for that compile. Nothing here raises out of the
setup, and nothing here runs at import.
"""

from __future__ import annotations

import importlib.util
import logging
import os
import shutil
import sys
import tempfile
import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

logger = logging.getLogger(__name__)

#: 2 GiB. JAX's own cap when filelock is present; our prune otherwise.
CACHE_MAX_BYTES = 2 << 30


class _CacheLock:
    """Reader/writer lock for the process-global JAX cache settings.

    Sketch compiles take :meth:`shared`. The assembly warm-up takes
    :meth:`exclusive`. Exclusive is re-entrant on the owner thread, and
    a shared acquire on that same thread re-enters it too, so a sketch
    compiled inside the warm-up does not deadlock. A new reader waits
    while a writer is queued, so a warm-up blocked on current readers
    runs before readers that arrive after it.

    ``Condition.wait`` is called with no timeout. A shared acquire
    blocks until the exclusive hold ends, however long the warm-up
    takes. An exclusive acquire blocks until every shared hold already
    running ends. On the shipped examples that wait is at most about
    113 ms; behind a synthetic 200-residual compile it was 56.6 s.
    Today the warm-up runs on the GUI thread and sketch compiles run
    on a drawing-preview or autodim worker, so the usual waiter is a
    worker, and the GUI waits only when a sketch evaluation is already
    inside the shared hold.

    Two acquires that the solver never makes would deadlock if they
    waited, so they raise ``RuntimeError`` instead. A nested shared
    hold while a writer is already queued never drops the caller's
    reader count, and a shared-to-exclusive upgrade waits on a reader
    count that includes the caller. Both checks run before the caller
    joins either wait queue, so writer preference among other threads
    is unchanged. A nested shared hold with no writer queued still
    proceeds.
    """

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._readers = 0
        self._owner: int | None = None
        self._depth = 0
        self._waiting_writers = 0
        self._waiting_readers = 0
        #: Shared-hold depth per thread. Exclusive re-entry uses
        #: ``_owner`` and ``_depth`` and does not appear here.
        self._shared_depth: dict[int, int] = {}

    @property
    def waiting_writers(self) -> int:
        return self._waiting_writers

    @property
    def waiting_readers(self) -> int:
        return self._waiting_readers

    @contextmanager
    def shared(self) -> Iterator[None]:
        me = threading.get_ident()
        with self._cond:
            if self._owner == me:
                self._depth += 1
                kind = 'exclusive'
            else:
                held = self._shared_depth.get(me, 0)
                if held and self._waiting_writers:
                    raise RuntimeError(
                        'nested shared hold of the JAX cache lock while a '
                        'warm-up is queued would deadlock; refusing instead '
                        'of waiting'
                    )
                if held:
                    self._shared_depth[me] = held + 1
                    self._readers += 1
                    kind = 'shared'
                else:
                    self._waiting_readers += 1
                    while self._owner is not None or self._waiting_writers:
                        self._cond.wait()
                    self._waiting_readers -= 1
                    self._readers += 1
                    self._shared_depth[me] = 1
                    kind = 'shared'
        try:
            yield
        finally:
            with self._cond:
                if kind == 'exclusive':
                    self._depth -= 1
                    if self._depth == 0:
                        self._owner = None
                        self._cond.notify_all()
                else:
                    self._readers -= 1
                    depth = self._shared_depth.get(me, 1) - 1
                    if depth <= 0:
                        self._shared_depth.pop(me, None)
                    else:
                        self._shared_depth[me] = depth
                    if self._readers == 0:
                        self._cond.notify_all()

    @contextmanager
    def exclusive(self) -> Iterator[None]:
        me = threading.get_ident()
        with self._cond:
            if self._shared_depth.get(me, 0):
                raise RuntimeError(
                    'upgrading a shared JAX cache hold to exclusive on the '
                    'same thread would deadlock; refusing instead of waiting'
                )
            if self._owner == me:
                self._depth += 1
            else:
                self._waiting_writers += 1
                while self._readers or self._owner is not None:
                    self._cond.wait()
                # Owner is published before the writer leaves the queue,
                # so a reader woken by a racing notify cannot slip in.
                self._owner = me
                self._depth = 1
                self._waiting_writers -= 1
        try:
            yield
        finally:
            with self._cond:
                self._depth -= 1
                if self._depth == 0:
                    self._owner = None
                    self._cond.notify_all()


_cache_lock = _CacheLock()
_warned = False
_UNSET = object()
#: ``None`` means the cache was turned off. A path string is the dir we
#: last pointed JAX at. ``_UNSET`` means this process has not chosen yet.
_active: str | None | object = _UNSET
_user_known = False
_user_dir: str | None = None
_user_min_time = False
_user_min_size = False
_user_xla_caches = False
_user_include_metadata = False


def jax_compilation_cache_dir(
    *,
    home: Path | None = None,
    platform: str | None = None,
    environ: Mapping[str, str] | None = None,
) -> Path:
    """Platform user-cache directory for uncontrolled JAX compiles.

    An empty ``XDG_CACHE_HOME`` or ``LOCALAPPDATA`` is treated as unset.
    The versioned subdirectory is appended by
    :func:`cache_version_dirname`.
    """
    home = Path.home() if home is None else Path(home)
    platform = sys.platform if platform is None else platform
    environ = os.environ if environ is None else environ
    if platform == 'darwin':
        return home / 'Library' / 'Caches' / 'Kenforma' / 'jax'
    if platform == 'win32':
        local = _nonempty(environ.get('LOCALAPPDATA'))
        base = Path(local) if local else home / 'AppData' / 'Local'
        return base / 'Kenforma' / 'Kenforma' / 'jax'
    xdg = _nonempty(environ.get('XDG_CACHE_HOME'))
    base = Path(xdg) if xdg else home / '.cache'
    return base / 'kenforma' / 'jax'


def jax_install_dirname(
    *,
    jax_version: str,
    jaxlib_version: str,
    platform: str,
) -> str:
    """Directory for one JAX install. Other installs are siblings of this."""
    return (
        f"jax{_path_token(jax_version)}-jaxlib{_path_token(jaxlib_version)}"
        f"-{_path_token(platform)}"
    )


def cache_version_dirname(
    *,
    energy_version: int,
    jax_version: str,
    jaxlib_version: str,
    platform: str,
) -> Path:
    """Path under the cache root: JAX install, then energy version.

    The energy directory is the only level :func:`prune_stale_version_dirs`
    cleans. A different JAX version is a different install directory, so
    it is not a stale sibling of this one.
    """
    return Path(jax_install_dirname(
        jax_version=jax_version,
        jaxlib_version=jaxlib_version,
        platform=platform,
    )) / f"v{energy_version}"


def prune_stale_version_dirs(version_dir: Path) -> None:
    """Remove sibling ``v*`` energy directories, not other JAX installs.

    ``version_dir`` is ``<install>/v<energy>``. Only that install's other
    ``v*`` children are removed. A neighbouring ``jax…-jaxlib…-…``
    directory belongs to another install and is left alone.
    """
    parent = version_dir.parent
    if not parent.is_dir():
        return
    for child in parent.iterdir():
        if not child.is_dir() or child.name == version_dir.name:
            continue
        if not child.name.startswith('v'):
            continue
        try:
            shutil.rmtree(child)
        except OSError as exc:
            _warn_once(
                "JAX persistent compilation cache: could not remove stale "
                f"directory {child} ({exc})."
            )


def prune_cache_to_cap(cache_dir: Path, max_bytes: int = CACHE_MAX_BYTES) -> None:
    """Delete oldest ``*-cache`` files until the directory is within the cap."""
    if not cache_dir.is_dir():
        return
    files = [path for path in cache_dir.rglob('*-cache') if path.is_file()]
    sized = []
    total = 0
    for path in files:
        try:
            stat = path.stat()
        except OSError:
            continue
        sized.append((stat.st_mtime, path.name, path, stat.st_size))
        total += stat.st_size
    sized.sort()
    for _mtime, _name, path, size in sized:
        if total <= max_bytes:
            return
        try:
            path.unlink()
        except OSError as exc:
            _warn_once(
                "JAX persistent compilation cache: could not prune "
                f"{path} ({exc})."
            )
            continue
        total -= size


@contextmanager
def assembly_compilation_cache(
    jax_module=None,
    *,
    controlled: bool = False,
    energy_version: int = 1,
) -> Iterator[None]:
    """Enable the persistent cache for one assembly warm-up, then restore.

    The exclusive hold covers the whole block: choosing the directory,
    the caller's compile, and writing the previous config back. JAX
    keeps one cache directory and one set of thresholds per process.
    Without it, a second thread could compile a controlled assembly
    while this thread had pointed that directory at the user cache.
    The hold has no timeout. Sketch compiles on other threads take the
    shared hold and wait out the warm-up. The warm-up itself waits for
    sketch evaluations that already hold the shared lock: at most about
    113 ms on the shipped examples, and 56.6 s behind a synthetic
    200-residual compile. Today the warm-up runs on the GUI thread, so
    that is how long a GUI warm-up can wait.

    ``finally`` restores the cache directory, the enable flag, and the
    thresholds captured on entry, including when the block raises. Setup
    failures are logged once and the cache stays off for the compile;
    they do not propagate. Nothing the caller compiled stays pointed at
    this directory after the block.
    """
    if jax_module is None:
        import jax
        jax_module = jax
    with _cache_lock.exclusive():
        prior = _capture_config(jax_module)
        try:
            try:
                _configure(
                    jax_module,
                    controlled=controlled,
                    energy_version=energy_version,
                )
            except Exception as exc:  # noqa: BLE001
                _warn_once(
                    "JAX persistent compilation cache is off: "
                    f"{type(exc).__name__}: {exc}. Assembly opens will recompile."
                )
                _disable(jax_module)
            yield
        finally:
            try:
                _restore_config(jax_module, prior)
            except Exception as exc:  # noqa: BLE001
                _warn_once(
                    "JAX persistent compilation cache: could not restore "
                    f"the previous settings ({type(exc).__name__}: {exc})."
                )


@contextmanager
def compilation_cache_lock() -> Iterator[None]:
    """Shared hold around one sketch compile.

    Readers overlap. They wait, with no timeout, only while an assembly
    warm-up owns the exclusive hold or is queued for it. The usual
    waiter is a drawing-preview or autodim worker. A warm-up on the GUI
    thread waits for sketch evaluations already inside this hold: at
    most about 113 ms on the shipped examples, and 56.6 s behind a
    synthetic 200-residual compile. On the warm-up's own thread this
    re-enters the exclusive hold instead of deadlocking.

    A nested shared hold while a warm-up is already queued raises
    ``RuntimeError``. So does taking the exclusive hold on a thread
    that already holds this shared hold. The solver does not reach
    either path; both would deadlock if they waited.
    """
    with _cache_lock.shared():
        yield


def _configure(jax_module, *, controlled: bool, energy_version: int) -> str:
    if jax_module is None:
        import jax
        jax_module = jax
    jax = jax_module
    _snapshot_user(jax)

    if _opted_out() or _in_ci():
        _disable(jax)
        return 'disabled'

    if _user_dir and not controlled:
        if not _point_jax(jax, _user_dir):
            _warn_once(
                "JAX persistent compilation cache is off: this JAX has no "
                "compilation-cache setting. Assembly opens will recompile."
            )
            return 'unsupported'
        return 'user'

    if controlled:
        root = _controlled_root()
        if root is None:
            _disable(jax)
            return 'disabled'
        base = Path(root) / 'jax'
    else:
        base = jax_compilation_cache_dir()

    directory = base / cache_version_dirname(
        energy_version=energy_version,
        jax_version=getattr(jax, '__version__', 'unknown'),
        jaxlib_version=_jaxlib_version(),
        platform=_jax_platform(jax),
    )
    prune_stale_version_dirs(directory)
    try:
        _ensure_writable(directory)
    except OSError as exc:
        _warn_once(
            "JAX persistent compilation cache is off: cannot create or "
            f"write {directory} ({exc}). Assembly opens will recompile."
        )
        _disable(jax)
        return 'unwritable'

    _apply_bounds(jax, directory)
    if not _point_jax(jax, str(directory)):
        _warn_once(
            "JAX persistent compilation cache is off: this JAX has no "
            "compilation-cache setting. Assembly opens will recompile."
        )
        _disable(jax)
        return 'unsupported'
    _apply_thresholds(jax)
    return 'enabled'


def _capture_config(jax) -> dict:
    """The cache settings to write back after the warm-up compile."""
    return {
        'dir': _read_config(jax, 'jax_compilation_cache_dir'),
        'enable': _read_config(jax, 'jax_enable_compilation_cache'),
        'min_time': _read_config(
            jax, 'jax_persistent_cache_min_compile_time_secs',
        ),
        'min_size': _read_config(
            jax, 'jax_persistent_cache_min_entry_size_bytes',
        ),
        'max_size': _read_config(jax, 'jax_compilation_cache_max_size'),
        'xla_caches': _read_config(
            jax, 'jax_persistent_cache_enable_xla_caches',
        ),
        'include_metadata': _read_config(
            jax, 'jax_compilation_cache_include_metadata_in_key',
        ),
    }


def _restore_config(jax, prior: Mapping) -> None:
    """Put back the settings captured before this compile.

    ``reset_cache`` drops the file-cache object JAX latched onto our
    directory. Clearing the config alone would leave that object in
    place, and the next compile in the process would still write there.
    """
    global _active
    _reset(jax)
    config = getattr(jax, 'config', None)
    update = getattr(config, 'update', None) if config is not None else None
    if update is None:
        _active = prior.get('dir')
        return
    _restore_one(config, update, 'jax_compilation_cache_dir', prior.get('dir'))
    _restore_one(
        config, update, 'jax_enable_compilation_cache', prior.get('enable'),
    )
    _restore_one(
        config, update,
        'jax_persistent_cache_min_compile_time_secs', prior.get('min_time'),
    )
    _restore_one(
        config, update,
        'jax_persistent_cache_min_entry_size_bytes', prior.get('min_size'),
    )
    _restore_one(
        config, update, 'jax_compilation_cache_max_size', prior.get('max_size'),
    )
    _restore_one(
        config, update,
        'jax_persistent_cache_enable_xla_caches', prior.get('xla_caches'),
    )
    _restore_one(
        config, update,
        'jax_compilation_cache_include_metadata_in_key',
        prior.get('include_metadata'),
    )
    _active = prior.get('dir')


def _restore_one(config, update, name: str, value) -> None:
    if not hasattr(config, name):
        return
    try:
        update(name, value)
    except (AttributeError, ValueError, TypeError):
        return


def _snapshot_user(jax) -> None:
    """Remember a cache directory and thresholds set before we touch JAX."""
    global _user_known, _user_dir, _user_min_time, _user_min_size
    global _user_xla_caches, _user_include_metadata
    if _user_known:
        return
    _user_known = True
    _user_dir = _nonempty(os.environ.get('JAX_COMPILATION_CACHE_DIR'))
    if _user_dir is None:
        _user_dir = _read_config(jax, 'jax_compilation_cache_dir')
    _user_min_time = (
        _nonempty(os.environ.get('JAX_PERSISTENT_CACHE_MIN_COMPILE_TIME_SECS'))
        is not None
        or _config_differs(jax, 'jax_persistent_cache_min_compile_time_secs', 1.0)
    )
    _user_min_size = (
        _nonempty(os.environ.get('JAX_PERSISTENT_CACHE_MIN_ENTRY_SIZE_BYTES'))
        is not None
    )
    _user_xla_caches = _user_overrode(
        jax,
        'JAX_PERSISTENT_CACHE_ENABLE_XLA_CACHES',
        'jax_persistent_cache_enable_xla_caches',
        'xla_gpu_per_fusion_autotune_cache_dir',
    )
    _user_include_metadata = _user_overrode(
        jax,
        'JAX_COMPILATION_CACHE_INCLUDE_METADATA_IN_KEY',
        'jax_compilation_cache_include_metadata_in_key',
        False,
    )


def _opted_out() -> bool:
    for name in ('KENFORMA_JAX_CACHE', 'KENFORMA_CACHE'):
        if os.environ.get(name, '').strip() == '0':
            return True
    return False


def _in_ci() -> bool:
    from kenforma.collab._cache import running_in_ci
    return running_in_ci()


def _controlled_root():
    from kenforma.collab._cache import controlled_cache_root
    return controlled_cache_root()


def _user_overrode(jax, env_name: str, config_name: str, default) -> bool:
    """True when the user set the env var or changed JAX's default.

    The XLA-caches flag and the include-metadata flag use this same
    check. Env wins; otherwise a ``jax.config`` value that is not
    JAX's default is treated as the user's.
    """
    if _nonempty(os.environ.get(env_name)) is not None:
        return True
    value = _read_config(jax, config_name)
    if value is None:
        return False
    return value != default


def _apply_thresholds(jax) -> None:
    config = getattr(jax, 'config', None)
    if config is None:
        return
    if not _user_min_time:
        _update_if_present(
            config, 'jax_persistent_cache_min_compile_time_secs', 0,
        )
    if not _user_min_size:
        _update_if_present(
            config, 'jax_persistent_cache_min_entry_size_bytes', 0,
        )
    if not _user_xla_caches:
        # 'none', not None or '': JAX 0.10 treats None as "use the
        # default" (the GPU autotune directory hashed into the key).
        # 'none' is the documented off value.
        _update_if_present(
            config, 'jax_persistent_cache_enable_xla_caches', 'none',
        )
    if not _user_include_metadata:
        _update_if_present(
            config, 'jax_compilation_cache_include_metadata_in_key', False,
        )


def _apply_bounds(jax, cache_dir: Path, *, filelock_available: bool | None = None,
                  max_bytes: int = CACHE_MAX_BYTES) -> None:
    if filelock_available is None:
        filelock_available = importlib.util.find_spec('filelock') is not None
    if filelock_available:
        config = getattr(jax, 'config', None)
        if config is not None:
            _update_if_present(
                config, 'jax_compilation_cache_max_size', int(max_bytes),
            )
        return
    prune_cache_to_cap(cache_dir, max_bytes)


def _point_jax(jax, directory: str | None) -> bool:
    """Switch the persistent cache to ``directory``, or off when it is None."""
    global _active
    if _active == directory:
        return True
    _reset(jax)
    config = getattr(jax, 'config', None)
    update = getattr(config, 'update', None) if config is not None else None
    has_dir = config is not None and hasattr(config, 'jax_compilation_cache_dir')
    if update is None or not has_dir:
        if directory is None:
            _active = None
            return True
        if _experimental_set_dir(directory):
            _active = directory
            return True
        return False
    if directory is None:
        if hasattr(config, 'jax_enable_compilation_cache'):
            try:
                update('jax_enable_compilation_cache', False)
            except (AttributeError, ValueError, TypeError):
                pass
        _active = None
        return True
    if hasattr(config, 'jax_enable_compilation_cache'):
        try:
            update('jax_enable_compilation_cache', True)
        except (AttributeError, ValueError, TypeError):
            pass
    try:
        update('jax_compilation_cache_dir', directory)
    except (AttributeError, ValueError, TypeError):
        return False
    _active = directory
    return True


def _disable(jax) -> None:
    _point_jax(jax, None)


def _reset(jax) -> None:
    del jax  # the experimental module finds the live config itself
    try:
        from jax.experimental.compilation_cache import (
            compilation_cache as cc,
        )
    except ImportError:
        return
    reset = getattr(cc, 'reset_cache', None)
    if reset is None:
        return
    try:
        reset()
    except Exception as exc:  # noqa: BLE001
        _warn_once(
            "JAX persistent compilation cache: reset_cache failed "
            f"({type(exc).__name__}: {exc})."
        )


def _experimental_set_dir(directory: str) -> bool:
    try:
        from jax.experimental.compilation_cache import (
            compilation_cache as cc,
        )
    except ImportError:
        return False
    setter = getattr(cc, 'set_cache_dir', None)
    if setter is None:
        return False
    try:
        setter(directory)
    except Exception:  # noqa: BLE001
        return False
    return True


def _jax_platform(jax) -> str:
    try:
        devices = jax.devices()
    except Exception:  # noqa: BLE001
        return 'unknown'
    if not devices:
        return 'unknown'
    platform = getattr(devices[0], 'platform', None) or 'unknown'
    return ''.join(ch if ch.isalnum() else '_' for ch in str(platform)) or 'unknown'


def _jaxlib_version() -> str:
    try:
        import jaxlib
    except ImportError:
        return 'none'
    version_mod = getattr(jaxlib, 'version', None)
    text = getattr(version_mod, '__version__', None) or getattr(
        jaxlib, '__version__', None,
    )
    return str(text or 'unknown')


def _read_config(jax, name: str):
    config = getattr(jax, 'config', None)
    if config is None or not hasattr(config, name):
        return None
    value = getattr(config, name)
    if hasattr(value, 'value') and not isinstance(value, (str, bytes, int, float)):
        try:
            value = value.value
        except Exception:  # noqa: BLE001
            return None
    if value is None:
        return None
    if isinstance(value, str):
        return _nonempty(value)
    return value


def _config_differs(jax, name: str, default) -> bool:
    value = _read_config(jax, name)
    if value is None:
        return False
    try:
        return float(value) != float(default)
    except (TypeError, ValueError):
        return True


def _update_if_present(config, name: str, value) -> None:
    if not hasattr(config, name):
        return
    try:
        config.update(name, value)
    except (AttributeError, ValueError, TypeError):
        return


def _ensure_writable(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    if not path.is_dir():
        raise OSError(f'{path} is not a directory')
    fd, name = tempfile.mkstemp(prefix='.kenforma-jax-probe-', dir=path)
    try:
        os.write(fd, b'ok')
    finally:
        os.close(fd)
        try:
            os.unlink(name)
        except OSError:
            pass


def _warn_once(message: str) -> None:
    global _warned
    if _warned:
        return
    _warned = True
    logger.warning('%s', message)


def _path_token(text: str) -> str:
    cleaned = ''.join(
        ch if ch.isalnum() or ch in '._-' else '_' for ch in str(text)
    )
    return cleaned or 'unknown'


def _nonempty(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    return text or None
