"""Out-of-process Edit Sketch DOF diagnosis.

Spawn-safe: the entry point is this module's :func:`main`, the job
payload is pickleable, and the child imports Kenforma itself. The
UI talks to one persistent child via length-prefixed pickle frames
on stdin/stdout. A frozen exe is ``<exe> --kenforma-dof-worker``.
Stderr is logs only — stdout is the wire.
"""

from __future__ import annotations

import os
import pickle
import struct
import sys
import threading
import time

_HEADER = struct.Struct('>I')

WORKER_FLAG = '--kenforma-dof-worker'


def pack_frame(payload: bytes) -> bytes:
    return _HEADER.pack(len(payload)) + payload


def worker_command(*, executable=None, frozen=None):
    """Program + argv for the persistent DOF child."""
    exe = sys.executable if executable is None else executable
    is_frozen = getattr(sys, 'frozen', False) if frozen is None else bool(frozen)
    if is_frozen:
        return exe, [WORKER_FLAG]
    return exe, ['-m', 'kenforma.ui.dof_process']


def maybe_run_worker(argv=None) -> None:
    """Dispatch a frozen ``--kenforma-dof-worker`` invocation. Does not return."""
    args = sys.argv if argv is None else argv
    if WORKER_FLAG in args:
        raise SystemExit(main(args))


def console_main() -> None:
    """setuptools ``kenforma-dof-worker`` entry. Does not shadow ``kenforma``."""
    raise SystemExit(main())


def report_to_wire(report):
    """``EntityDofReport.by_id`` is a mappingproxy and will not pickle."""
    if report is None:
        return None
    return {
        'by_id': dict(report.by_id),
        'total_dof': report.total_dof,
        'status': report.status,
        'findings': tuple(report.findings),
        'provisional': report.provisional,
        'complete': report.complete,
        'constraints_processed': report.constraints_processed,
    }


def report_from_wire(wire):
    if wire is None:
        return None
    from kenforma.solver.config import EntityDofReport
    return EntityDofReport(
        by_id=dict(wire['by_id']),
        total_dof=wire['total_dof'],
        status=wire['status'],
        findings=tuple(wire.get('findings') or ()),
        provisional=bool(wire.get('provisional', False)),
        complete=bool(wire.get('complete', True)),
        constraints_processed=int(wire.get('constraints_processed') or 0),
    )


def _ok_report(sketch):
    from kenforma.solver import ConstraintSystemStatus
    from kenforma.solver.config import EntityDof, EntityDofReport
    well = ConstraintSystemStatus.WELL_CONSTRAINED
    return EntityDofReport(
        by_id={entity.id: EntityDof(0, well) for entity in sketch.entities},
        total_dof=0,
        status=well,
        complete=True,
    )


_TEST_JOB_ACTIONS = frozenset({'sleep', 'hang', 'raise', 'crash'})


def run_job(job: dict) -> dict:
    """Run one pickled job. Importable so spawn and ``-m`` share it."""
    generation = int(job.get('generation') or 0)
    action = job.get('action') or 'diagnose'
    if action in _TEST_JOB_ACTIONS and not os.environ.get('KENFORMA_DOF_TEST_ACTIONS'):
        action = 'diagnose'
    sketch = job.get('sketch')
    try:
        if action == 'sleep':
            time.sleep(float(job.get('sleep_s') or 0.0))
            report = _ok_report(sketch)
        elif action == 'hang':
            time.sleep(float(job.get('sleep_s') or 30.0))
            report = _ok_report(sketch)
        elif action == 'raise':
            raise RuntimeError(job.get('message') or 'DOF worker boom')
        elif action == 'crash':
            os._exit(int(job.get('exit_code') or 1))
        else:
            from kenforma.ui.sketch_dof import _entity_dof
            report = _entity_dof(sketch, should_stop=None)
        return {
            'generation': generation,
            'report': report_to_wire(report),
            'error': None,
        }
    except Exception as exc:
        return {
            'generation': generation,
            'report': None,
            'error': f'{type(exc).__name__}: {exc}',
        }


def _read_exact(stream, n: int) -> bytes:
    chunks = []
    remaining = n
    while remaining:
        chunk = stream.read(remaining)
        if not chunk:
            return b''
        chunks.append(chunk)
        remaining -= len(chunk)
    return b''.join(chunks)


def _install_parent_watch() -> None:
    """Exit promptly if the UI parent dies (stdin EOF is the other path)."""
    parent = int(os.environ.get('KENFORMA_DOF_PARENT_PID') or os.getppid())
    if sys.platform.startswith('linux'):
        try:
            import ctypes
            import signal
            libc = ctypes.CDLL('libc.so.6', use_errno=True)
            libc.prctl(1, signal.SIGKILL)
        except (OSError, AttributeError):
            pass
        if os.getppid() != parent:
            os._exit(0)

    def watch():
        while True:
            time.sleep(0.15)
            try:
                if os.getppid() != parent:
                    os._exit(0)
            except Exception:
                os._exit(0)

    threading.Thread(target=watch, daemon=True).start()


def main(argv=None) -> int:
    del argv
    started = time.perf_counter()
    try:
        from kenforma.runner import configure_stdio
        configure_stdio()
    except Exception:
        pass
    _install_parent_watch()
    delay = float(os.environ.get('KENFORMA_DOF_START_SLEEP_S') or 0)
    if delay > 0:
        time.sleep(delay)
    from kenforma.ui.sketch_dof import _entity_dof  # noqa: F401
    from kenforma.color import ColorRegistry
    from kenforma.sketch import Sketch, SketchPlane
    from kenforma.units import UnitSystem, mm
    _warm = Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
    )
    pickle.loads(pickle.dumps(_warm, protocol=pickle.HIGHEST_PROTOCOL))
    import_s = time.perf_counter() - started
    sys.stderr.write(f'kenforma.ui.dof_process ready in {import_s:.3f}s\n')
    sys.stderr.flush()
    stdin = sys.stdin.buffer
    stdout = sys.stdout.buffer
    stdout.write(pack_frame(pickle.dumps({
        'ready': True, 'import_s': import_s,
    }, protocol=pickle.HIGHEST_PROTOCOL)))
    stdout.flush()
    while True:
        header = _read_exact(stdin, _HEADER.size)
        if len(header) < _HEADER.size:
            return 0
        size = _HEADER.unpack(header)[0]
        blob = _read_exact(stdin, size)
        if len(blob) < size:
            return 0
        try:
            job = pickle.loads(blob)
            result = run_job(job)
            payload = pickle.dumps(result, protocol=pickle.HIGHEST_PROTOCOL)
        except Exception as exc:
            payload = pickle.dumps({
                'generation': 0,
                'report': None,
                'error': f'{type(exc).__name__}: {exc}',
            }, protocol=pickle.HIGHEST_PROTOCOL)
        stdout.write(pack_frame(payload))
        stdout.flush()


if __name__ == '__main__':
    raise SystemExit(main())
