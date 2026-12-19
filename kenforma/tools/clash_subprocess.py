"""Warm spawn pool for assembly clash checks.

The GUI thread must not call ``BRepExtrema``, ``BRepClass3d``, or
``BRepAlgoAPI``. pythonocc 7.9 does not release the GIL in those
calls, so a thread running ``Perform`` freezes the event loop for
the whole call. Each worker is its own interpreter. OCC is imported
once per worker and the worker is reused for later checks in the
session.

What this is not
----------------
The #2566 prototype spawned ``sys.executable -m`` once per pair,
left stdout and stderr on ``PIPE`` (a child that fills an undrained
pipe never exits), and cancelled with ``SIGKILL`` and
``start_new_session`` only. Those bugs are not in this module.

* Workers are ``multiprocessing`` spawn, not ``fork`` and not one
  interpreter per pair. ``set_executable`` is how a frozen build
  finds its interpreter; see :func:`enable_frozen_workers`.
* Each shape is written once per check, mode ``0600``, in a directory
  created mode ``0700``. Pair jobs carry the path. Bytes go through
  that directory or through the worker pipe, never through a
  world-readable location and never through the default temporary
  directory.
* A controlled document's directory is under
  ``KENFORMA_CONTROLLED_CACHE_DIR``. If that root is unset the check
  refuses instead of writing.
* Cancel, kill, and reap use ``Process.kill`` / ``Process.join``,
  which is ``SIGKILL`` on POSIX and ``TerminateProcess`` on Windows.
  There is no ``os.killpg``. A parent-death guard, ``atexit``, and
  the window's ``aboutToQuit`` path all shut the pool down.
* stdout and stderr are a private log file, not a pipe.

Frozen builds
-------------
``python -m kenforma.ui`` calls :func:`enable_frozen_workers` before
the window exists. A PyInstaller or cx_Freeze build sets
``sys.frozen``. Spawn would otherwise look for a system Python that
is not installed. ``freeze_support`` handles the worker re-entering
the frozen binary, and ``set_executable(sys.executable)`` is the
program spawn starts. An unfrozen run sets the same executable,
which is this Python.
"""

from __future__ import annotations

# Spawn workers are a fresh interpreter. Set the same XLA policy the
# app and the runner set, before this module imports anything that can
# load JAX. ``setdefault`` keeps a value the parent already put in the
# environment.
from kenforma._jax_env import disable_xla_preallocate

disable_xla_preallocate()

import atexit
import logging
import multiprocessing
import multiprocessing.connection
import os
import shutil
import stat
import sys
import time
import uuid
from pathlib import Path


_LOG = logging.getLogger('kenforma.tools.clash_subprocess')

# One hung pair. Wall clock from the moment the job is handed to a
# ready worker until it returns. Queue wait and the OCC import are
# not included, and the budget is not shared across pairs. Kill and
# recycle: Perform holds the GIL and ignores SIGTERM, so the worker
# cannot be reused. A timeout is unchecked, never a clear.
# ``KENFORMA_CLASH_PAIR_TIMEOUT_S`` overrides it. Prepare does not
# use this budget.
PAIR_TIMEOUT_S = 60.0

# Prepare is the whole document: the GUI's run, every solid, and one
# BRep write each. The floor is 300 s. When the window timed its own
# run, the limit is max(300, 4 × that). ``KENFORMA_CLASH_PREPARE_TIMEOUT_S``
# overrides both. A timed-out prepare ends the check unavailable.
PREPARE_TIMEOUT_FLOOR_S = 300.0

# No worker has reported ready. Deaths before ready stop at twice the
# pool size. A hang stops at this deadline. Either ends the check
# unavailable and stops the respawn loop on the GUI thread.
READY_DEADLINE_S = 120.0

# POSIX group/world bits are not meaningful on NTFS: a writable
# directory reads back as 0o777. ``_mkdir_private`` therefore skips
# the mode check on Windows so the pool can start. A real
# PermissionError (unwritable parent, Linux world-accessible dir)
# still ends the check with this sentence and does not spawn.
PLATFORM_UNAVAILABLE = 'clash check unavailable on this platform'

# After this many document evaluates the worker is retired the next
# time it is idle. The process is the cache; a new one starts clean.
# ``KENFORMA_CLASH_WORKER_MAX_PREPARES`` overrides it.
MAX_PREPARES_PER_WORKER = 20

_SESSION = None


class ControlledRootError(RuntimeError):
    """A controlled document has nowhere private to put B-rep bytes."""


def default_pool_size(cpu_count=None) -> int:
    """``min(4, cpu_count - 2)``, and at least 1.

    Two cores stay with the GUI and the rest of the session. A
    one-core machine still gets one worker.
    """
    n = os.cpu_count() if cpu_count is None else cpu_count
    try:
        n = int(n)
    except (TypeError, ValueError):
        n = 1
    if n < 1:
        n = 1
    return max(1, min(4, n - 2))


def enable_frozen_workers() -> None:
    """Teach spawn which program a worker is, including a frozen build.

    See the module docstring. Safe to call more than once, and safe
    when the build is an ordinary interpreter.
    """
    multiprocessing.freeze_support()
    multiprocessing.get_context('spawn').set_executable(sys.executable)


def _spawn_context():
    ctx = multiprocessing.get_context('spawn')
    ctx.set_executable(sys.executable)
    return ctx


def _as_classification(value):
    from kenforma.runner import Classification

    if isinstance(value, Classification):
        return value
    text = str(value or '').upper()
    if 'CLASSIFIED' in text and 'UNCONTROLLED' not in text:
        return Classification.CLASSIFIED
    if 'ITAR' in text:
        return Classification.ITAR
    if text in ('', 'UNCONTROLLED', 'NONE'):
        return Classification.UNCONTROLLED
    # A level this process does not recognise is controlled.
    return Classification.CLASSIFIED


def _env_float(name: str):
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == '':
        return None
    return float(raw)


def resolve_prepare_timeout(build_s) -> float:
    """Prepare budget. Env override, else ``max(300 s, 4 × the GUI build)``."""
    override = _env_float('KENFORMA_CLASH_PREPARE_TIMEOUT_S')
    if override is not None:
        return override
    if build_s is None:
        return PREPARE_TIMEOUT_FLOOR_S
    try:
        build = float(build_s)
    except (TypeError, ValueError):
        return PREPARE_TIMEOUT_FLOOR_S
    if build < 0:
        build = 0.0
    return max(PREPARE_TIMEOUT_FLOOR_S, 4.0 * build)


def _resolve_precheck(requested: bool) -> bool:
    """Read ``KENFORMA_CLASH_PRECHECK`` in the parent.

    A warm worker keeps the environment it inherited at spawn. The
    message's ``precheck`` field is what the worker trusts.
    """
    if os.environ.get('KENFORMA_CLASH_PRECHECK') == '0':
        return False
    return bool(requested)


def _is_controlled_level(classification) -> bool:
    from kenforma.collab._cache import is_controlled

    return is_controlled(_as_classification(classification))


def _log_tail(path, n: int = 20) -> str:
    try:
        text = Path(path).read_text(encoding='utf-8', errors='replace')
    except OSError:
        return ''
    lines = [line for line in text.splitlines() if line.strip()]
    return '\n'.join(lines[-n:])


def _rss_mb() -> float:
    try:
        with open('/proc/self/status', encoding='utf-8') as handle:
            for line in handle:
                if line.startswith('VmRSS:'):
                    return int(line.split()[1]) / 1024.0
    except (OSError, ValueError, IndexError):
        return 0.0
    return 0.0


_LIVE_WORKER_LOGS: set[str] = set()


def _remember_worker_log(path: Path) -> None:
    _LIVE_WORKER_LOGS.add(str(path))


def _forget_worker_log(path: Path) -> None:
    _LIVE_WORKER_LOGS.discard(str(path))


def _sweep_orphan_logs(directory: Path) -> None:
    """Remove ``worker-*.log`` files no live pool still owns.

    ``_reap`` drops a finished worker before shutdown, and a crashed
    GUI never runs shutdown. The next pool start removes those files.
    A log another pool in this process still has open stays.
    """
    if not directory.is_dir():
        return
    for path in directory.glob('worker-*.log'):
        if str(path) in _LIVE_WORKER_LOGS:
            continue
        try:
            path.unlink()
        except OSError:
            pass


def log_root() -> Path:
    """Where an uncontrolled worker's own stderr goes.

    Not a pipe, and not the default temp dir. A controlled document
    does not write here: its stdio is a file in that check's run
    directory, under ``KENFORMA_CONTROLLED_CACHE_DIR``, and that
    directory is removed with the job. These session logs are removed
    on pool shutdown. ``KENFORMA_CLASH_WORK_ROOT`` keeps a test's
    logs next to that root.
    """
    override = os.environ.get('KENFORMA_CLASH_WORK_ROOT')
    if override:
        return Path(override).expanduser() / 'logs'
    return Path.home() / '.kenforma' / 'clash-jobs' / 'logs'


def work_base(classification) -> Path:
    """Where a check may write. Never the default temporary directory.

    Controlled documents use ``KENFORMA_CONTROLLED_CACHE_DIR`` only.
    Anything else uses ``KENFORMA_CLASH_WORK_ROOT`` when that is set
    (tests) and ``~/.kenforma/clash-jobs`` otherwise.
    """
    from kenforma.collab._cache import controlled_cache_root, is_controlled

    level = _as_classification(classification)
    if is_controlled(level):
        root = controlled_cache_root()
        if root is None:
            raise ControlledRootError(
                'A controlled document has no '
                'KENFORMA_CONTROLLED_CACHE_DIR. B-rep bytes are not '
                'written to a default temporary directory.'
            )
        return Path(root).expanduser() / 'clash-jobs'
    override = os.environ.get('KENFORMA_CLASH_WORK_ROOT')
    if override:
        return Path(override).expanduser()
    return Path.home() / '.kenforma' / 'clash-jobs'


def _mkdir_private(path: Path) -> None:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path, 0o700)
    cursor = path.parent
    while cursor.name in {'.kenforma', 'clash-jobs', 'logs'}:
        try:
            os.chmod(cursor, 0o700)
        except OSError:
            break
        cursor = cursor.parent
    # NTFS reports a writable directory as 0o777. The POSIX
    # group/world check is not meaningful there; skipping it is
    # what lets the clash pool start on Windows. Linux still
    # refuses a world-accessible directory.
    if sys.platform == 'win32':
        return
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode & 0o077:
        raise PermissionError(f'{path} is group- or world-accessible ({oct(mode)})')


def _sweep_dead_runs(base: Path) -> None:
    """Delete run directories whose owner process is gone.

    A crash skips ``atexit``. The next pool start removes those
    directories, and only those: a live owner's files stay.
    """
    if not base.is_dir():
        return
    for run in base.iterdir():
        if not run.is_dir():
            continue
        pid_path = run / 'owner.pid'
        if not pid_path.is_file():
            continue
        try:
            pid = int(pid_path.read_text(encoding='utf-8').strip())
        except (OSError, ValueError):
            continue
        if pid == os.getpid() or _pid_alive(pid):
            continue
        shutil.rmtree(run, ignore_errors=True)


def make_run_dir(classification) -> Path:
    """A private directory for one check. Mode ``0700``.

    The caller deletes it on finish, cancel, and shutdown. A dead
    owner's directory is removed by :func:`_sweep_dead_runs`.
    """
    base = work_base(classification)
    _sweep_dead_runs(base)
    _mkdir_private(base)
    # The uncontrolled default also chmods ``~/.kenforma`` when we
    # created it. The controlled cache root itself is left alone.
    parent = base.parent
    if parent.name == '.kenforma':
        os.chmod(parent, 0o700)
    run = base / uuid.uuid4().hex
    _mkdir_private(run)
    (run / 'owner.pid').write_text(str(os.getpid()), encoding='utf-8')
    os.chmod(run / 'owner.pid', 0o600)
    return run


def _pid_alive(pid: int) -> bool:
    if pid is None or int(pid) <= 0:
        return False
    pid = int(pid)
    if sys.platform == 'win32':
        return _windows_pid_alive(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _kill_pid(pid: int) -> None:
    """Stop ``pid`` even if it is inside an OCC call.

    POSIX ``SIGTERM`` sits pending until ``Perform`` returns, because
    that call holds the GIL and does not poll signals. ``SIGKILL``
    does not wait. Windows uses ``TerminateProcess``, which is the
    same kind of stop. ``Process.kill`` is the path the pool itself
    uses; this helper is the parent-death guard, which only has a pid.
    """
    if pid is None or int(pid) <= 0:
        return
    pid = int(pid)
    if sys.platform == 'win32':
        _windows_terminate(pid)
        return
    import signal
    try:
        os.kill(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def _signal_kill(proc) -> None:
    """Stop ``proc`` without waiting for it to exit.

    ``Process.kill`` is ``SIGKILL`` on POSIX and ``TerminateProcess``
    on Windows. The GUI thread must not ``join`` here: a worker inside
    OCC is already dead to us, and reaping it is a later poll.

    ``is_alive`` can report a live child as gone when a previous
    ``poll`` lost the race, so a pid that the OS still has is killed
    by number as well.
    """
    if proc is None:
        return
    pid = getattr(proc, 'pid', None)
    try:
        alive = proc.is_alive()
    except ValueError:
        alive = False
    try:
        proc.kill()
    except (ProcessLookupError, ValueError, AttributeError):
        pass
    if pid and (alive or _pid_alive(pid)):
        _kill_pid(pid)


def _join_proc(proc, timeout: float) -> bool:
    """True when ``proc`` is gone. Never waits longer than ``timeout``."""
    if proc is None:
        return True
    try:
        proc.join(timeout=timeout)
        return not proc.is_alive()
    except (AssertionError, ValueError):
        return True


def _prctl_pdeath() -> None:
    """Ask Linux to kill this process when its parent dies.

    The call is a no-op on every other platform. The guard process
    covers those. ``SIGKILL`` is required because a worker blocked in
    OCC will not run a Python signal handler.
    """
    if not sys.platform.startswith('linux'):
        return
    import ctypes
    import signal
    try:
        libc = ctypes.CDLL('libc.so.6', use_errno=True)
    except OSError:
        return
    PR_SET_PDEATHSIG = 1
    if libc.prctl(PR_SET_PDEATHSIG, signal.SIGKILL) != 0:
        return


def _install_parent_death(parent_pid: int) -> None:
    _prctl_pdeath()
    if os.getppid() != int(parent_pid):
        os._exit(0)


def _guard_main(read_conn, worker_pid: int, parent_pid: int) -> None:
    """Exit the worker if the pool process dies.

    The pool holds the write end of ``read_conn``. That end closes
    when the pool exits, including ``SIGKILL``, and ``recv`` raises.
    The worker is then stopped. This process has no OCC import and
    does not share the worker's GIL, so it still runs while
    ``Perform`` is in progress.
    """
    try:
        read_conn.recv()
    except Exception:
        pass
    parent_gone = os.getppid() != int(parent_pid) or not _pid_alive(parent_pid)
    if parent_gone:
        _kill_pid(worker_pid)
    os._exit(0)


_JOB = None


def _windows_job_assign(pid: int) -> None:
    """Put ``pid`` in a job that dies when this process's handle closes.

    Windows has no ``PR_SET_PDEATHSIG``. ``KILL_ON_JOB_CLOSE`` is the
    kernel equivalent: the job handle lives on this process, and the
    kernel stops every member when the handle closes.
    """
    if sys.platform != 'win32':
        return
    import ctypes
    from ctypes import wintypes

    global _JOB
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
    JobObjectExtendedLimitInformation = 9

    class _Basic(ctypes.Structure):
        _fields_ = [
            ('PerProcessUserTimeLimit', ctypes.c_int64),
            ('PerJobUserTimeLimit', ctypes.c_int64),
            ('LimitFlags', wintypes.DWORD),
            ('MinimumWorkingSetSize', ctypes.c_size_t),
            ('MaximumWorkingSetSize', ctypes.c_size_t),
            ('ActiveProcessLimit', wintypes.DWORD),
            ('Affinity', ctypes.c_size_t),
            ('PriorityClass', wintypes.DWORD),
            ('SchedulingClass', wintypes.DWORD),
        ]

    class _IO(ctypes.Structure):
        _fields_ = [('n', ctypes.c_ulonglong)] * 6

    class _Ext(ctypes.Structure):
        _fields_ = [
            ('Basic', _Basic),
            ('IoInfo', _IO),
            ('ProcessMemoryLimit', ctypes.c_size_t),
            ('JobMemoryLimit', ctypes.c_size_t),
            ('PeakProcessMemoryUsed', ctypes.c_size_t),
            ('PeakJobMemoryUsed', ctypes.c_size_t),
        ]

    if _JOB is None:
        _JOB = kernel32.CreateJobObjectW(None, None)
        if not _JOB:
            return
        info = _Ext()
        info.Basic.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        kernel32.SetInformationJobObject(
            _JOB, JobObjectExtendedLimitInformation,
            ctypes.byref(info), ctypes.sizeof(info),
        )
    # PROCESS_TERMINATE | PROCESS_SET_QUOTA, the access Assign needs.
    handle = kernel32.OpenProcess(0x0100 | 0x0001, False, int(pid))
    if handle:
        kernel32.AssignProcessToJobObject(_JOB, handle)
        kernel32.CloseHandle(handle)


def _windows_terminate(pid: int) -> None:
    import ctypes
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    handle = kernel32.OpenProcess(0x0001, False, int(pid))
    if not handle:
        return
    kernel32.TerminateProcess(handle, 1)
    kernel32.CloseHandle(handle)


def _windows_pid_alive(pid: int) -> bool:
    import ctypes
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        return False
    code = ctypes.c_ulong()
    ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
    kernel32.CloseHandle(handle)
    STILL_ACTIVE = 259
    return bool(ok) and code.value == STILL_ACTIVE


def _redirect_stdio(log_path: str) -> None:
    """Send both standard streams at a file, not a pipe.

    A pipe nobody reads fills at 64 KiB and the child blocks forever
    inside ``write``. The log is private to this user.
    """
    path = Path(log_path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    os.chmod(path, 0o600)
    os.dup2(fd, 1)
    os.dup2(fd, 2)
    if fd > 2:
        os.close(fd)


def _worker_main(conn, log_path: str, parent_pid: int) -> None:
    _install_parent_death(parent_pid)
    _redirect_stdio(log_path)
    started = time.perf_counter()
    occ = False
    try:
        import OCC.Core.BRepTools  # noqa: F401
        occ = True
    except ImportError:
        occ = False
    import_s = time.perf_counter() - started
    try:
        conn.send({
            'op': 'ready',
            'pid': os.getpid(),
            'import_s': import_s,
            'occ': occ,
        })
        while True:
            try:
                msg = conn.recv()
            except EOFError:
                break
            if not isinstance(msg, dict) or msg.get('op') in (None, 'shutdown'):
                break
            try:
                reply = _dispatch(msg)
            except SystemExit:
                raise
            except Exception as exc:  # noqa: BLE001 — the parent must see a record
                reply = {
                    'op': msg.get('op') or 'error',
                    'revision': msg.get('revision'),
                    'label': msg.get('label'),
                    'ok': False,
                    'error': f'{type(exc).__name__}: {exc}',
                    'cancelled': False,
                }
            try:
                conn.send(reply)
            except (EOFError, BrokenPipeError, OSError):
                break
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _dispatch(msg: dict) -> dict:
    # Per job, so a controlled document's prints and tracebacks land
    # in that check's run directory and not in the session log.
    stdio = msg.get('stdio_path')
    if stdio:
        _redirect_stdio(str(stdio))
    op = msg.get('op')
    if op == 'sleep':
        time.sleep(max(0.0, float(msg.get('seconds') or 0.0)))
        reply = _ack(msg, 'sleep', ok=True)
    elif op == 'flood':
        reply = _flood(msg)
    elif op == 'crash':
        os._exit(int(msg.get('code') or 7))
    elif op == 'prepare':
        reply = _prepare(msg)
    elif op == 'pair':
        reply = _pair(msg)
    elif op == 'ping':
        reply = _ack(msg, 'pong', ok=True)
    else:
        reply = _ack(msg, 'error', ok=False, error=f'unknown op {op!r}')
    reply['rss_mb'] = _rss_mb()
    return reply


def _ack(msg, op, *, ok, error=None, **extra) -> dict:
    record = {
        'op': op,
        'revision': msg.get('revision'),
        'label': msg.get('label'),
        'ok': bool(ok),
        'error': error,
        'cancelled': False,
    }
    if msg.get('name_a') is not None:
        record['name_a'] = msg.get('name_a')
    if msg.get('name_b') is not None:
        record['name_b'] = msg.get('name_b')
    record.update(extra)
    return record


def _flood(msg) -> dict:
    n = int(msg.get('nbytes') or 0)
    chunk = b'x' * 4096
    written = 0
    while written < n:
        take = min(4096, n - written)
        sys.stderr.buffer.write(chunk[:take])
        written += take
    sys.stderr.buffer.flush()
    return _ack(msg, 'flooded', ok=True, wrote=written)


def _prepare(msg) -> dict:
    """Evaluate the document once and write each placed solid once."""
    workdir = Path(msg['workdir'])
    t0 = time.perf_counter()
    try:
        shapes, kind = _write_placed_shapes(
            msg.get('source') or '', workdir, msg.get('file_path'),
        )
    except Exception as exc:  # noqa: BLE001
        return _ack(
            msg, 'prepared', ok=False,
            error=f'{type(exc).__name__}: {exc}',
            shapes=[], kind=None, seconds=time.perf_counter() - t0,
        )
    return _ack(
        msg, 'prepared', ok=True, shapes=shapes, kind=kind,
        seconds=time.perf_counter() - t0,
    )


def _write_placed_shapes(source: str, workdir: Path, file_path: str | None = None):
    """Build the document the way the GUI does, then write each solid.

    A saved assembly resolves ``insert('block.kenforma')`` against the
    document path (``base_path=__file__``). ``run_source`` with no path
    sets that base to the working directory, so a sibling part is
    missed. ``run(file_path, source=...)`` is the GUI call.

    The worker re-runs ``source``. Rollback and suppression chrome
    applied later in ``load_part`` / ``load_assembly`` is not in that
    text, so this check does not see it. The old in-process query ran
    before that load as well. Files are named by index: a display
    name is not a safe filename (``wing 0`` and ``wing_0``, or ``Nut``
    and ``nut`` on a case-insensitive volume, would share one B-rep).
    """
    from kenforma.assembly.clash import _placed_solid
    from kenforma.runner import KenformaRunner

    runner = KenformaRunner(verbose=False)
    path = str(file_path) if file_path else ''
    if path and path != '<unsaved>':
        result = runner.run(path, source=source)
    else:
        result = runner.run_source(source or '')
    errors = [str(item) for item in (getattr(result, 'errors', None) or [])]
    # A raised run has no assembly. Treating that as an empty shape
    # list is the false clear: the panel would say "no volume overlap".
    if not getattr(result, 'success', False):
        detail = '; '.join(errors) or 'the document did not run'
        raise RuntimeError(detail)
    assembly = getattr(result, 'assembly', None)
    if assembly is None:
        detail = '; '.join(errors) or 'no assembly'
        raise RuntimeError(detail)
    from kenforma.assembly.subassembly import iter_world_leaves

    all_leaves = [
        inst for inst in iter_world_leaves(assembly, include_suppressed=False)
        if not bool(getattr(inst, 'suppressed', False))
    ]
    partless = [
        str(getattr(inst, 'name', '?'))
        for inst in all_leaves
        if getattr(inst, 'part', None) is None
    ]
    if partless:
        # A relative insert that missed its file still leaves an instance.
        # Checking that assembly would report the wrong geometry.
        detail = '; '.join(errors) or (
            'no solid for ' + ', '.join(partless)
        )
        raise RuntimeError(detail)
    instances = [
        inst for inst in all_leaves
        if getattr(inst, 'part', None) is not None
    ]
    names = [str(getattr(inst, 'name', '?')) for inst in instances]
    shapes = []
    local: dict = {}
    try:
        for index, inst in enumerate(instances):
            solid = _placed_solid(inst, local)
            # No active solid (rollback bar on a sketch, or every solid
            # feature suppressed) is not a pair. #2574.
            if solid is None:
                continue
            out = workdir / f'{index:04d}.brep'
            _write_brep(solid, out)
            os.chmod(out, 0o600)
            shapes.append({'name': inst.name, 'path': str(out)})
    except Exception as exc:
        listed = ', '.join(names) if names else '(none)'
        raise RuntimeError(
            f'{type(exc).__name__}: {exc} (instances: {listed})'
        ) from exc
    # Nothing written is not a clear. ``_on_prepared`` refuses an empty
    # list as well; raising here keeps the runner's errors on the record.
    if not shapes:
        detail = '; '.join(errors) or 'no solids were prepared'
        raise RuntimeError(detail)
    return shapes, 'assembly'


_SHAPE_CACHE: dict = {}
_SHAPE_ROOT: str | None = None
_PRECHECK = None
_PRECHECK_KEY = None
_SHAPE_CACHE_MAX = 256


def _shape_cache_limit() -> int:
    """How many parsed solids one worker keeps.

    ``KENFORMA_CLASH_SHAPE_CACHE_MAX`` is for tests. The worker is a
    spawned process, so a parent monkeypatch does not reach it.
    """
    raw = os.environ.get('KENFORMA_CLASH_SHAPE_CACHE_MAX')
    if raw is None or str(raw).strip() == '':
        return _SHAPE_CACHE_MAX
    try:
        return max(1, int(raw))
    except ValueError:
        return _SHAPE_CACHE_MAX


def _forget_parsed_shapes() -> None:
    """Drop parsed solids and the pre-check entries that named them.

    The pre-check cache used to survive this clear. A new wrapper can
    reuse a freed ``id()`` and read another solid's face boxes.
    """
    global _SHAPE_CACHE, _PRECHECK, _PRECHECK_KEY
    _SHAPE_CACHE = {}
    _PRECHECK = None
    _PRECHECK_KEY = None
    from kenforma.assembly.clash import clear_precheck_bindings
    clear_precheck_bindings()


def _cached_shape(path: str):
    """One parse per B-rep path, dropped when the run directory changes."""
    global _SHAPE_ROOT
    root = str(Path(path).parent)
    if root != _SHAPE_ROOT:
        _forget_parsed_shapes()
        _SHAPE_ROOT = root
    shape = _SHAPE_CACHE.get(path)
    if shape is None:
        if len(_SHAPE_CACHE) >= _shape_cache_limit():
            _forget_parsed_shapes()
        shape = _read_shape(path)
        _SHAPE_CACHE[path] = shape
    return shape


def _revision_precheck(revision, root: str, enabled: bool):
    """One pre-check cache per revision, as ``find_clashes`` does."""
    global _PRECHECK, _PRECHECK_KEY
    if not enabled:
        return None
    key = (revision, root)
    if _PRECHECK is None or _PRECHECK_KEY != key:
        from kenforma.assembly.clash import _PrecheckCache
        _PRECHECK = _PrecheckCache()
        _PRECHECK_KEY = key
    return _PRECHECK


def _pair(msg) -> dict:
    import logging

    from kenforma.assembly.clash import bind_precheck_key, clash_placed_solids

    logs: list[str] = []

    class _Grab(logging.Handler):
        def emit(self, record):
            logs.append(record.getMessage())

    log = logging.getLogger('kenforma.assembly.clash')
    log.setLevel(logging.INFO)
    handler = _Grab()
    log.addHandler(handler)
    t0 = time.perf_counter()
    try:
        solid_a = _cached_shape(msg['path_a'])
        solid_b = _cached_shape(msg['path_b'])
        root = str(Path(msg['path_a']).parent)
        precheck = bool(msg.get('precheck', True))
        cache = _revision_precheck(msg.get('revision'), root, precheck)
        if cache is not None:
            # Path, not id(). The shape cache may already have dropped
            # an earlier wrapper that lived at this address.
            bind_precheck_key(solid_a, msg['path_a'])
            bind_precheck_key(solid_b, msg['path_b'])
        hit = clash_placed_solids(
            solid_a, solid_b, msg['name_a'], msg['name_b'],
            precheck=precheck,
            cache=cache,
            honor_env=False,
            thin=True,
        )
    except Exception as exc:  # noqa: BLE001
        return _ack(
            msg, 'pair', ok=False,
            error=f'{type(exc).__name__}: {exc}',
            clash=None, shell_log=logs,
            seconds=time.perf_counter() - t0,
        )
    finally:
        log.removeHandler(handler)
    payload = None
    if hit is not None:
        payload = {'a': hit.a, 'b': hit.b, 'distance_si': hit.distance_si}
    for line in logs:
        _LOG.info('%s', line)
    return _ack(
        msg, 'pair', ok=True, clash=payload, shell_log=logs,
        seconds=time.perf_counter() - t0,
    )


def _write_brep(shape, path: Path) -> None:
    from OCC.Core.BRepTools import breptools

    ok = breptools.Write(shape, str(path))
    if not ok:
        raise RuntimeError(f'BRep write failed: {path}')


def _read_shape(path: str):
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepTools import breptools
    from OCC.Core.TopoDS import TopoDS_Shape

    shape = TopoDS_Shape()
    ok = breptools.Read(shape, str(path), BRep_Builder())
    if not ok or shape.IsNull():
        raise RuntimeError(f'BRep read failed: {path}')
    return shape


def _pair_messages(shapes, revision, precheck) -> list[dict]:
    msgs = []
    for i, left in enumerate(shapes):
        for right in shapes[i + 1:]:
            msgs.append({
                'op': 'pair',
                'revision': revision,
                'label': f"{left['name']} x {right['name']}",
                'path_a': left['path'],
                'path_b': right['path'],
                'name_a': left['name'],
                'name_b': right['name'],
                'precheck': bool(precheck),
            })
    return msgs


class _Slot:
    def __init__(self, proc, conn, log_path, started, guard, hold):
        self.proc = proc
        self.conn = conn
        self.log_path = log_path
        self.started = started
        self.guard = guard
        self.hold = hold
        self.ready = False
        self.busy = None
        self.busy_since = None
        self.import_s = None
        self.prepares = 0
        self.rss_mb = 0.0


class SpawnClashPool:
    """Session pool of clash workers.

    ``start_check`` evaluates one document in a worker, writes each
    placed solid once, then streams pair results. ``poll`` does not
    block when ``wait_s`` is 0, so a Qt timer can call it. ``cancel``
    drops the queue and kills workers that are inside OCC. Idle
    workers stay up for the next check. ``shutdown`` stops all of
    them and is safe to call twice.
    """

    def __init__(self, workers: int | None = None):
        n = default_pool_size() if workers is None else int(workers)
        if n < 1:
            raise ValueError('workers must be at least 1')
        self._workers_n = n
        self._ctx = _spawn_context()
        self._slots: list[_Slot] = []
        self._pending: list[dict] = []
        self._phase = 'idle'
        self._revision = None
        self._precheck = True
        self._cancelled = False
        self._closed = False
        self._workdir: Path | None = None
        self._expected = None
        self._got = 0
        self._import_s: list[float] = []
        self._spawn_s: list[float] = []
        self._log_dir = log_root()
        _sweep_orphan_logs(self._log_dir)
        pair_env = _env_float('KENFORMA_CLASH_PAIR_TIMEOUT_S')
        self._pair_timeout_s = PAIR_TIMEOUT_S if pair_env is None else pair_env
        self._prepare_timeout_s = resolve_prepare_timeout(None)
        self._ready_deadline_s = READY_DEADLINE_S
        max_env = _env_float('KENFORMA_CLASH_WORKER_MAX_PREPARES')
        self._max_prepares = (
            MAX_PREPARES_PER_WORKER if max_env is None else int(max_env)
        )
        rss_env = _env_float('KENFORMA_CLASH_WORKER_RSS_MB')
        self._rss_cap_mb = 0.0 if rss_env is None else float(rss_env)
        self._corpses: list[_Slot] = []
        self._classification = None
        self._pre_ready_deaths = 0
        self._saw_ready = False
        self._check_started = None
        self._unready_since = None
        self._platform_blocked = False
        self._platform_error: str | None = None
        self._worker_logs: list[Path] = []
        self.spawn_count = 0
        # Wall time of the last Process.start burst and the last
        # Process.kill burst. Both run on the caller, which is the
        # GUI thread. Reaping is not included.
        self.gui_spawn_s = 0.0
        self.gui_kill_s = 0.0
        atexit.register(self.shutdown)

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def worker_pids(self) -> list[int]:
        pids = []
        for slot in self._slots:
            if slot.proc is not None and slot.proc.is_alive():
                pids.append(int(slot.proc.pid))
            if slot.guard is not None and slot.guard.is_alive():
                pids.append(int(slot.guard.pid))
        return pids

    @property
    def live_workers(self) -> int:
        return sum(
            1 for slot in self._slots
            if slot.proc is not None and slot.proc.is_alive()
        )

    @property
    def ready_workers(self) -> int:
        return sum(1 for slot in self._slots if slot.ready and slot.proc.is_alive())

    @property
    def busy_count(self) -> int:
        return sum(1 for slot in self._slots if slot.busy is not None)

    @property
    def spawn_seconds(self) -> list[float]:
        return list(self._spawn_s)

    @property
    def import_seconds(self) -> list[float]:
        return list(self._import_s)

    @property
    def log_paths(self) -> list[str]:
        return [str(slot.log_path) for slot in self._slots]

    @property
    def workdir(self) -> Path | None:
        return self._workdir

    @property
    def pair_timeout_s(self) -> float:
        return self._pair_timeout_s

    @pair_timeout_s.setter
    def pair_timeout_s(self, value: float) -> None:
        self._pair_timeout_s = float(value)

    @property
    def prepare_timeout_s(self) -> float:
        return self._prepare_timeout_s

    @prepare_timeout_s.setter
    def prepare_timeout_s(self, value: float) -> None:
        self._prepare_timeout_s = float(value)

    @property
    def ready_deadline_s(self) -> float:
        return self._ready_deadline_s

    @ready_deadline_s.setter
    def ready_deadline_s(self, value: float) -> None:
        self._ready_deadline_s = float(value)

    def ensure_started(self) -> None:
        """Spawn until the pool is full. Does not wait for OCC import.

        A check that has no ready worker stops spawning once pre-ready
        deaths reach twice the pool size. The next ``poll`` ends it.
        """
        if self._closed or self._platform_blocked:
            return
        for slot in list(self._slots):
            if slot.proc is None or not slot.proc.is_alive():
                # Count a process that never reported ready, including
                # one spawned by cancel before the check is armed.
                # Otherwise a missing interpreter is replaced on every
                # cancel and again when the check starts.
                self._count_pre_ready_death(slot)
                self._retire(slot, kill=False)
                if self._startup_blocked():
                    return
        if self._startup_blocked():
            return
        spawning = len(self._slots) < self._workers_n
        if spawning:
            self.gui_spawn_s = 0.0
        while len(self._slots) < self._workers_n:
            if self._startup_blocked() or self._platform_blocked:
                return
            before = len(self._slots)
            self._spawn_one()
            if self._platform_blocked or len(self._slots) == before:
                return

    def start_check(self, *, source: str, revision: int, classification,
                    precheck: bool = True, file_path: str | None = None,
                    build_s: float | None = None) -> None:
        """Begin one document. Pair results arrive from :meth:`poll`.

        ``file_path`` is the saved document. The worker calls
        ``KenformaRunner.run(file_path, source=...)``, the same call
        the GUI uses, so a relative ``insert`` finds sibling parts.
        ``build_s`` is how long that GUI run took. Prepare's budget
        is recomputed for this check: the env override, else
        ``max(300 s, 4 × build_s)``, else the 300 s floor. A shorter
        budget for a test is assigned to ``prepare_timeout_s`` after
        this returns.
        """
        if self._closed:
            raise RuntimeError('pool is shut down')
        # A new check may try again. Reset before cancel so the
        # deaths from this call still count toward the cap. A private
        # directory that failed last time is tried again too.
        self._pre_ready_deaths = 0
        self._saw_ready = False
        self._unready_since = None
        self._platform_blocked = False
        self._platform_error = None
        self.cancel()
        self._cancelled = False
        if self.ready_workers:
            # A warm worker will not send ``ready`` again. Forgetting
            # that it is up makes a later pair timeout look like the
            # pool never started.
            self._saw_ready = True
        else:
            self._unready_since = time.perf_counter()
        self._revision = int(revision)
        self._precheck = _resolve_precheck(precheck)
        self._classification = classification
        self._check_started = time.perf_counter()
        self._prepare_timeout_s = resolve_prepare_timeout(build_s)
        if self._platform_blocked:
            self._arm_platform_refusal()
            return
        try:
            self._workdir = make_run_dir(classification)
        except PermissionError as exc:
            self._note_platform_block(exc)
            self._arm_platform_refusal()
            return
        self._phase = 'prepare'
        self._expected = None
        self._got = 0
        self._pending = [{
            'op': 'prepare',
            'revision': self._revision,
            'source': source,
            'file_path': file_path,
            'workdir': str(self._workdir),
            'precheck': bool(self._precheck),
            'label': 'prepare',
        }]
        self.ensure_started()
        self._fill()

    def enqueue(self, messages: list[dict]) -> None:
        """Queue raw worker ops. Tests use this for sleep, flood, and crash."""
        if self._closed:
            raise RuntimeError('pool is shut down')
        self.cancel()
        self._cancelled = False
        self._phase = 'pairs'
        self._pending = [dict(msg) for msg in messages]
        self._expected = len(self._pending)
        self._got = 0
        self._revision = self._pending[0].get('revision') if self._pending else None
        self.ensure_started()
        self._fill()

    def finished(self) -> bool:
        return self._phase == 'idle' and self.busy_count == 0

    def poll(self, wait_s: float = 0.0) -> list[dict]:
        """Read whatever the workers have finished. ``wait_s`` 0 does not block.

        Pipes are drained before a timeout is applied, so a result that
        arrived on the deadline is kept. A worker that dies or hangs
        before ``ready`` does not respawn forever: twice the pool size
        in pre-ready deaths, or :data:`READY_DEADLINE_S` with no ready
        worker, ends the check unavailable. A private-directory
        ``PermissionError`` (Linux world-accessible, not Windows
        NTFS ``0o777`` readback) ends it with
        :data:`PLATFORM_UNAVAILABLE` and does not spawn.
        """
        if self._closed:
            return []
        refused = self._platform_stop()
        if refused:
            return refused
        self._reap(budget_s=0.0)
        self._fill()
        results: list[dict] = []
        conns = [slot.conn for slot in self._slots if slot.conn is not None]
        ready_ids: set[int] = set()
        if wait_s > 0 and conns:
            try:
                ready = multiprocessing.connection.wait(conns, wait_s)
            except (OSError, ValueError):
                ready = []
            ready_ids = {id(conn) for conn in ready}
        elif conns:
            ready_ids = {
                id(slot.conn) for slot in self._slots
                if slot.conn is not None and slot.conn.poll()
            }
        dead: list[_Slot] = []
        for slot in list(self._slots):
            alive = slot.proc is not None and slot.proc.is_alive()
            if not alive:
                self._count_pre_ready_death(slot)
                if slot.busy is not None or not slot.ready:
                    results.extend(self._on_crash(slot))
                dead.append(slot)
                continue
            if slot.conn is None or id(slot.conn) not in ready_ids:
                continue
            try:
                while slot.conn.poll():
                    msg = slot.conn.recv()
                    results.extend(self._accept(slot, msg))
            except (EOFError, OSError):
                self._count_pre_ready_death(slot)
                results.extend(self._on_crash(slot))
                dead.append(slot)
        for slot in dead:
            self._retire(slot, kill=False)
        results.extend(self._expire_busy())
        if self.ready_workers:
            self._unready_since = None
        if self._phase != 'idle' and self.ready_workers == 0:
            results.extend(self._startup_failed())
        if self._phase != 'idle':
            self.ensure_started()
            refused = self._platform_stop()
            if refused:
                results.extend(refused)
                return results
            self._fill()
        results.extend(self._maybe_done())
        self._recycle_idle()
        return results

    def cancel(self) -> None:
        """Drop queued work and kill workers that are inside a job.

        Idle workers stay, including one that is still importing OCC:
        that import is the warm pool, and killing it throws the warm-up
        away. A killed worker is signalled and reaped on a later poll,
        not joined here. Replacements are spawned immediately so the
        next check does not pay the spawn again. The run directory is
        removed here, so a cancelled check leaves no B-rep behind.
        """
        self._pending.clear()
        self._phase = 'idle'
        self._cancelled = True
        self._expected = None
        kill_started = time.perf_counter()
        for slot in list(self._slots):
            alive = slot.proc is not None and slot.proc.is_alive()
            if not alive:
                # cancel used to drop this slot and spawn a replacement
                # without counting. A worker that never became ready
                # then respawned on every cancel and every poll.
                # A sibling that is already ready does not exempt it.
                self._count_pre_ready_death(slot)
                self._retire(slot, kill=False)
            elif slot.busy is not None:
                self._retire(slot, kill=True)
        self.gui_kill_s = time.perf_counter() - kill_started
        self._reap(budget_s=0.0)
        self._delete_workdir()
        if not self._closed:
            self.ensure_started()

    def shutdown(self) -> None:
        """Stop every worker and guard. Safe when already shut down.

        Closed before cancel so cancel does not spawn replacements
        that this call would immediately kill. The reap budget is
        short: ``Process.kill`` has already been asked.
        """
        if self._closed:
            return
        self._closed = True
        self.cancel()
        for slot in list(self._slots):
            self._retire(slot, kill=True)
        self._reap(budget_s=0.05)
        # kill has been asked. Join what is left so a worker cannot
        # stay <defunct> after the 0.05 s budget runs out.
        self._reap_killed()
        self._delete_workdir()
        self._delete_worker_logs()

    def _spawn_one(self) -> None:
        try:
            _mkdir_private(self._log_dir)
        except PermissionError as exc:
            # The private log directory cannot be created (Linux
            # world-accessible, or a real unwritable parent). Stop.
            # Do not start a process. The next start_check tries
            # again; this one names the directory. Windows 0o777
            # readback no longer reaches here.
            self._note_platform_block(exc)
            return
        log_path = self._log_dir / f'worker-{uuid.uuid4().hex}.log'
        self._worker_logs.append(log_path)
        _remember_worker_log(log_path)
        parent_conn, child_conn = self._ctx.Pipe(duplex=True)
        proc = self._ctx.Process(
            target=_worker_main,
            args=(child_conn, str(log_path), os.getpid()),
            name='clash-worker',
        )
        started = time.perf_counter()
        proc.start()
        self.spawn_count += 1
        self.gui_spawn_s += time.perf_counter() - started
        child_conn.close()
        guard_read, guard_write = self._ctx.Pipe(duplex=False)
        # The guard must not inherit the write end. If it did, the
        # parent's death would not close the pipe and the guard would
        # never notice.
        try:
            os.set_inheritable(guard_write.fileno(), False)
        except OSError:
            pass
        guard = self._ctx.Process(
            target=_guard_main,
            args=(guard_read, proc.pid, os.getpid()),
            name='clash-guard',
        )
        guard.start()
        guard_read.close()
        _windows_job_assign(proc.pid)
        if guard.pid:
            _windows_job_assign(guard.pid)
        self._slots.append(_Slot(
            proc, parent_conn, log_path, started, guard, guard_write,
        ))

    def _fill(self) -> None:
        if self._cancelled or self._closed or self._phase == 'idle':
            return
        for slot in self._slots:
            if not self._pending:
                return
            if not slot.ready or slot.busy is not None:
                continue
            if slot.proc is None or not slot.proc.is_alive():
                continue
            job = dict(self._pending.pop(0))
            job['stdio_path'] = self._job_stdio(slot)
            try:
                slot.conn.send(job)
            except (EOFError, OSError):
                self._pending.insert(0, job)
                continue
            slot.busy = job
            slot.busy_since = time.perf_counter()

    def _accept(self, slot: _Slot, msg: dict) -> list[dict]:
        op = msg.get('op')
        if msg.get('rss_mb') is not None:
            try:
                slot.rss_mb = float(msg['rss_mb'])
            except (TypeError, ValueError):
                pass
        if op == 'ready':
            slot.ready = True
            slot.busy = None
            slot.busy_since = None
            slot.import_s = msg.get('import_s')
            self._saw_ready = True
            self._pre_ready_deaths = 0
            if slot.import_s is not None:
                self._import_s.append(float(slot.import_s))
            self._spawn_s.append(time.perf_counter() - slot.started)
            return []
        slot.busy = None
        slot.busy_since = None
        if op == 'prepared':
            slot.prepares += 1
        if self._cancelled or (
            msg.get('revision') is not None
            and self._revision is not None
            and msg.get('revision') != self._revision
        ):
            msg = dict(msg)
            msg['cancelled'] = True
            return [msg]
        if op == 'prepared':
            return self._on_prepared(msg)
        self._got += 1
        return [msg]

    def _on_prepared(self, msg: dict) -> list[dict]:
        if not msg.get('ok'):
            error = msg.get('error') or 'prepare failed'
            self._finish_job()
            return [{
                'op': 'done',
                'revision': self._revision,
                'error': error,
                'cancelled': False,
                'shell_log': msg.get('shell_log') or [],
            }]
        shapes = list(msg.get('shapes') or [])
        if not shapes:
            # ok with nothing written is still not a clear. Only a
            # prepare that produced solids may finish with no error.
            self._finish_job()
            return [{
                'op': 'done',
                'revision': self._revision,
                'error': 'no solids were prepared',
                'cancelled': False,
            }]
        pairs = _pair_messages(
            shapes, self._revision, self._precheck,
        )
        self._phase = 'pairs'
        self._pending = pairs
        self._expected = len(pairs)
        self._got = 0
        status = {
            'op': 'status',
            'phase': 'prepared',
            'n_pairs': len(pairs),
            'n_shapes': len(msg.get('shapes') or []),
            'revision': self._revision,
            'cancelled': False,
            'seconds': msg.get('seconds'),
        }
        if not pairs:
            self._finish_job()
            return [status, {
                'op': 'done', 'revision': self._revision, 'cancelled': False,
            }]
        return [status]

    def _on_crash(self, slot: _Slot) -> list[dict]:
        job = slot.busy
        slot.busy = None
        slot.busy_since = None
        if job is None or self._cancelled or self._phase == 'idle':
            return []
        record = {
            'op': 'crashed',
            'revision': job.get('revision', self._revision),
            'label': job.get('label'),
            'name_a': job.get('name_a'),
            'name_b': job.get('name_b'),
            'ok': False,
            'error': 'worker exited',
            'cancelled': False,
        }
        if job.get('op') == 'prepare':
            self._finish_job()
            return [record, {
                'op': 'done',
                'revision': record['revision'],
                'error': 'worker exited',
                'cancelled': False,
            }]
        self._got += 1
        return [record]

    def _maybe_done(self) -> list[dict]:
        if self._phase != 'pairs' or self._cancelled:
            return []
        if self._pending or self.busy_count:
            return []
        if self._expected is None or self._got < self._expected:
            return []
        revision = self._revision
        self._finish_job()
        return [{
            'op': 'done',
            'revision': revision,
            'cancelled': False,
        }]

    def _finish_job(self) -> None:
        self._phase = 'idle'
        self._pending.clear()
        self._expected = None
        self._delete_workdir()

    def _delete_workdir(self) -> None:
        path = self._workdir
        self._workdir = None
        if path is not None:
            shutil.rmtree(path, ignore_errors=True)

    def _job_limit(self, op: str) -> float | None:
        """Wall-clock budget for one dispatched job. ``None`` means none."""
        if op == 'prepare':
            return self._prepare_timeout_s
        if op in ('pair', 'sleep'):
            return self._pair_timeout_s
        return None

    def _expire_busy(self) -> list[dict]:
        """Recycle a worker stuck in one job past that job's budget.

        Pair and sleep use :data:`PAIR_TIMEOUT_S`. Prepare uses
        :data:`PREPARE_TIMEOUT_FLOOR_S` scaled by the GUI build.
        The clock starts at dispatch in :meth:`_fill`, not at queue time.
        """
        if self._phase == 'idle' or self._cancelled:
            return []
        now = time.perf_counter()
        out: list[dict] = []
        for slot in list(self._slots):
            job = slot.busy
            if job is None or slot.busy_since is None:
                continue
            op = job.get('op')
            limit = self._job_limit(op)
            if limit is None or limit < 0:
                continue
            if now - slot.busy_since < limit:
                continue
            self._retire(slot, kill=True)
            if op == 'prepare':
                self._finish_job()
                out.append({
                    'op': 'done',
                    'revision': self._revision,
                    'error': f'prepare timed out after {limit:g} s',
                    'cancelled': False,
                })
                if not self._closed:
                    self.ensure_started()
                return out
            self._got += 1
            out.append({
                'op': 'unchecked',
                'revision': job.get('revision', self._revision),
                'name_a': job.get('name_a') or '?',
                'name_b': job.get('name_b') or '?',
                'label': job.get('label'),
                'ok': False,
                'error': f'timed out after {limit:g} s',
                'cancelled': False,
            })
        if out and not self._closed:
            self.ensure_started()
            self._fill()
        return out

    def _note_platform_block(self, exc: BaseException) -> None:
        """Record which directory refused a private mkdir.

        The sentence still starts with :data:`PLATFORM_UNAVAILABLE`.
        The directory is appended so a Linux share that reports
        ``0o777`` is not described as "this platform".
        """
        self._platform_blocked = True
        detail = str(exc).strip()
        if detail:
            self._platform_error = f'{PLATFORM_UNAVAILABLE}: {detail}'
        else:
            self._platform_error = PLATFORM_UNAVAILABLE

    def _arm_platform_refusal(self) -> None:
        """A check started, but this platform cannot host the pool.

        ``poll`` emits one unavailable result. Nothing is spawned.
        The next :meth:`start_check` clears the flag and tries again.
        """
        self._platform_blocked = True
        if not self._platform_error:
            self._platform_error = PLATFORM_UNAVAILABLE
        self._phase = 'prepare'
        self._pending.clear()
        self._expected = None
        self._got = 0
        self._cancelled = False

    def _platform_stop(self) -> list[dict]:
        """Finish a check that cannot create a private directory.

        Idle polls stay quiet. A live check ends once, with no
        replacement worker.
        """
        if not self._platform_blocked or self._phase == 'idle':
            return []
        return self._abandon_startup(
            self._platform_error or PLATFORM_UNAVAILABLE
        )

    def _count_pre_ready_death(self, slot: _Slot) -> None:
        """Count a process that never reported ready.

        A sibling that is already ready does not exempt it. Otherwise
        one slot that dies during import is respawned on the GUI
        thread for the rest of the check.
        """
        if not slot.ready:
            self._pre_ready_deaths += 1

    def _startup_blocked(self) -> bool:
        """Stop spawning once pre-ready deaths hit the cap.

        The cap counts while another worker is ready. Past it, the
        check runs on the workers that did start. ``start_check``
        clears the counter first, so the next document gets a fresh
        budget. A poll in between does not.
        """
        return self._pre_ready_deaths >= 2 * self._workers_n

    def _startup_failed(self) -> list[dict]:
        """End the check when workers never become ready. Do not respawn.

        The ready deadline starts when this check has no ready worker,
        not when the check started. A warm worker that later times out
        one pair is down only as of that moment.
        """
        if self._phase == 'idle' or self.ready_workers:
            return []
        cap = 2 * self._workers_n
        if self._pre_ready_deaths >= cap:
            tail = self._startup_log_tail() or '(no worker log)'
            return self._abandon_startup(
                f'clash workers failed to start: {tail}'
            )
        if self._ready_deadline_s < 0:
            return []
        if self._unready_since is None:
            self._unready_since = time.perf_counter()
        if time.perf_counter() - self._unready_since >= self._ready_deadline_s:
            return self._abandon_startup(
                'clash workers did not become ready within '
                f'{self._ready_deadline_s:g} s'
            )
        return []

    def _startup_log_tail(self) -> str:
        chunks = []
        for slot in list(self._slots) + list(self._corpses):
            text = _log_tail(getattr(slot, 'log_path', None))
            if text:
                chunks.append(text)
        return '\n'.join(chunks)[-2000:]

    def _abandon_startup(self, error: str) -> list[dict]:
        for slot in list(self._slots):
            self._retire(slot, kill=True)
        self._finish_job()
        return [{
            'op': 'done',
            'revision': self._revision,
            'error': error,
            'cancelled': False,
        }]

    def _job_stdio(self, slot: _Slot) -> str:
        """Where this job's stdout and stderr go.

        A controlled document writes inside its run directory. An
        uncontrolled one keeps the session log, which shutdown deletes.
        """
        if (
            self._workdir is not None
            and _is_controlled_level(self._classification)
        ):
            return str(self._workdir / 'worker-stdio.log')
        return str(slot.log_path)

    def _recycle_idle(self) -> None:
        """Retire an idle worker that has evaluated too many documents."""
        if self._closed:
            return
        retired = False
        for slot in list(self._slots):
            if slot.busy is not None:
                continue
            over_prepares = (
                self._max_prepares > 0 and slot.prepares >= self._max_prepares
            )
            over_rss = (
                self._rss_cap_mb > 0 and slot.rss_mb > self._rss_cap_mb
            )
            if over_prepares or over_rss:
                self._retire(slot, kill=True)
                retired = True
        if retired and not self._closed:
            self.ensure_started()

    def _delete_worker_logs(self) -> None:
        paths: list[Path] = list(self._worker_logs)
        for slot in list(self._slots) + list(self._corpses):
            path = getattr(slot, 'log_path', None)
            if path is not None:
                paths.append(Path(path))
        seen: set[str] = set()
        for path in paths:
            key = str(path)
            if key in seen:
                continue
            seen.add(key)
            _forget_worker_log(path)
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        _sweep_orphan_logs(self._log_dir)

    def _retire(self, slot: _Slot, *, kill: bool) -> None:
        """Drop ``slot`` from the live pool. Do not join the process."""
        slot.busy = None
        slot.busy_since = None
        if kill:
            _signal_kill(slot.proc)
        _signal_kill(slot.guard)
        try:
            if slot.hold is not None:
                slot.hold.close()
        except Exception:
            pass
        slot.hold = None
        if slot in self._slots:
            self._slots.remove(slot)
        self._corpses.append(slot)

    def _reap_killed(self) -> None:
        """waitpid every child shutdown has already killed.

        A short reap leaves a zombie: the process is dead, and the
        parent has not collected it. Joining a killed process is the
        wait. One more signal covers a child that was still exiting.
        """
        if not self._corpses:
            return
        self._reap(budget_s=5.0)
        for slot in list(self._corpses):
            _signal_kill(slot.proc)
            _signal_kill(slot.guard)
        self._reap(budget_s=2.0)

    def _reap(self, *, budget_s: float) -> None:
        """Join workers that have already exited. ``budget_s`` is the total."""
        if not self._corpses:
            return
        deadline = time.perf_counter() + max(0.0, budget_s)
        still: list[_Slot] = []
        for slot in self._corpses:
            wait = max(0.0, deadline - time.perf_counter()) if budget_s else 0.0
            gone = _join_proc(slot.proc, wait)
            # The guard is a child too. Joining it with no wait leaves
            # it <defunct> when shutdown has just killed it.
            guard_wait = (
                max(0.0, deadline - time.perf_counter()) if budget_s else 0.0
            )
            guard_gone = _join_proc(slot.guard, guard_wait)
            if not gone or not guard_gone:
                still.append(slot)
                continue
            try:
                if slot.conn is not None:
                    slot.conn.close()
            except Exception:
                pass
            slot.conn = None
            slot.proc = None
            slot.guard = None
        self._corpses = still


def session_pool() -> SpawnClashPool:
    """The process-wide pool. Created on first use, reused after that."""
    global _SESSION
    if _SESSION is None or _SESSION.closed:
        _SESSION = SpawnClashPool()
    return _SESSION


def shutdown_session_pool() -> None:
    """Stop the session pool. The next check builds a new one."""
    global _SESSION
    pool = _SESSION
    _SESSION = None
    if pool is not None:
        pool.shutdown()


def main(argv: list[str] | None = None) -> int:
    """Frozen-build re-entry, and a usage line if someone runs the module."""
    argv = list(sys.argv[1:] if argv is None else argv)
    enable_frozen_workers()
    if argv[:1] == ['--worker']:
        print(
            'workers are spawn processes, not `python -m ... --worker`',
            file=sys.stderr,
        )
        return 2
    print(
        'usage: the clash pool is started by kenforma.ui, not this module',
        file=sys.stderr,
    )
    return 2


if __name__ == '__main__':
    multiprocessing.freeze_support()
    raise SystemExit(main())
