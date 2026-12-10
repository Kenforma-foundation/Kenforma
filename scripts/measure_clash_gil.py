"""Measure the parent's event-loop gap while clash work runs in a spawn pool.

pythonocc 7.9 does not release the GIL inside ``BRepExtrema``,
``BRepClass3d``, or ``BRepAlgoAPI``. A thread running ``Perform``
stalls Qt for the whole call. The product checker is
``SpawnClashPool``: OCC is imported once per worker, each shape is
written once per check inside that worker, and the GUI thread only
polls.

This script reports, per worker, spawn time (process start until the
worker says it is ready, which includes the OCC import) and the import
itself. It also times ``breptools.Write``. The product path does that
write in the worker. The in-process number is what the GUI thread
would have paid; if that gap is over 100 ms the script says so, and
the worker number is the one the product pays.

``micro_turbojet.kenforma`` is timed when it is on disk. It is not in
this tree until #2548 merges.

::

    QT_QPA_PLATFORM=offscreen python scripts/measure_clash_gil.py

Prints ``gil_record`` lines. Exit 2 when OCC is not importable, which
is this cloud image. The numbers Lead asked for are a laptop run.
"""

from __future__ import annotations

import argparse
import os
import platform
import sys
import time
from pathlib import Path


def emit(record: dict) -> dict:
    parts = []
    for key, value in record.items():
        if isinstance(value, float):
            parts.append(f'{key}={value:.4f}')
        else:
            parts.append(f'{key}={value}')
    print('gil_record ' + ' '.join(parts), flush=True)
    return record


def _gap(seconds: float, pump) -> float:
    """Worst pause between 10 ms timer slots while ``pump`` runs."""
    from PyQt6.QtCore import QEventLoop, QTimer

    ticks = []
    timer = QTimer()
    timer.setInterval(10)
    timer.timeout.connect(lambda: ticks.append(time.perf_counter()))
    timer.start()
    loop = QEventLoop()
    cap = QTimer()
    cap.setSingleShot(True)
    cap.timeout.connect(loop.quit)
    cap.start(max(1, int(seconds * 1000)))
    beater = QTimer()
    beater.setInterval(5)
    beater.timeout.connect(pump)
    beater.start()
    t0 = time.perf_counter()
    loop.exec()
    t1 = time.perf_counter()
    timer.stop()
    beater.stop()
    points = [t0, *[stamp for stamp in ticks if t0 <= stamp <= t1], t1]
    gaps = [b - a for a, b in zip(points, points[1:])]
    return max(gaps) if gaps else (t1 - t0)


def _micro_turbojet() -> Path | None:
    root = Path(__file__).resolve().parents[1] / 'examples'
    found = sorted(root.glob('*turbojet*'))
    return found[0] if found else None


def _time_write(shape, path: Path) -> float:
    from OCC.Core.BRepTools import breptools

    started = time.perf_counter()
    ok = breptools.Write(shape, str(path))
    elapsed = time.perf_counter() - started
    if not ok:
        raise RuntimeError(f'breptools.Write failed: {path}')
    return elapsed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workers', type=int, default=0)
    args = parser.parse_args(argv)

    try:
        import OCC
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.gp import gp_Pnt
    except ImportError as exc:
        emit({
            'mode': 'unavailable',
            'status': 'no-occ',
            'error': f'{type(exc).__name__}: {exc}',
            'system': platform.system(),
            'python': platform.python_version(),
        })
        print(
            'OCC is not importable here. Spawn, import, and '
            'breptools.Write times are a laptop run of this script.',
            file=sys.stderr,
        )
        return 2

    from PyQt6.QtWidgets import QApplication

    from kenforma.tools.clash_subprocess import (
        SpawnClashPool, default_pool_size,
    )

    app = QApplication.instance() or QApplication(sys.argv[:1])
    print(
        f'gil_host system={platform.system()} machine={platform.machine()} '
        f'cpus={os.cpu_count()} python={platform.python_version()} '
        f'occ={getattr(OCC, "VERSION", None)} '
        f'qt_platform={app.platformName()}',
        flush=True,
    )

    n = args.workers or default_pool_size()
    pool = SpawnClashPool(workers=n)
    plate_path = None
    try:
        pool.ensure_started()
        deadline = time.perf_counter() + 120
        while pool.ready_workers < n and time.perf_counter() < deadline:
            pool.poll(0.05)
            app.processEvents()
        for index, (spawn_s, import_s) in enumerate(
            zip(pool.spawn_seconds, pool.import_seconds)
        ):
            emit({
                'mode': 'worker_spawn',
                'worker': index,
                'spawn_s': spawn_s,
                'occ_import_s': import_s,
                'occ': True,
            })
        if pool.ready_workers < n:
            emit({
                'mode': 'worker_spawn',
                'status': 'timeout',
                'ready': pool.ready_workers,
                'wanted': n,
            })

        work = Path(os.environ.get('KENFORMA_CLASH_WORK_ROOT', '')) if os.environ.get(
            'KENFORMA_CLASH_WORK_ROOT') else Path.home() / '.kenforma' / 'clash-jobs'
        work.mkdir(mode=0o700, parents=True, exist_ok=True)
        shape = BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), gp_Pnt(30, 20, 10)).Shape()
        path = work / 'measure-plate.brep'

        plate_path = path
        # One timer slot does the write on this thread. The gap is
        # the stall the GUI would see. The product writes in the worker.
        state = {'done': False, 'seconds': None}

        def write_once():
            if state['done']:
                return
            state['done'] = True
            state['seconds'] = _time_write(shape, path)

        gap = _gap(1.0, write_once)
        write_s = state['seconds'] if state['seconds'] is not None else -1.0
        emit({
            'mode': 'breptools_write_in_process',
            'write_s': write_s,
            'parent_gap_s': gap,
            'shape': 'plate',
            'product_serializes_in_worker': True,
            'over_100_ms': write_s > 0.100,
        })

        example = _micro_turbojet()
        if example is None:
            emit({
                'mode': 'micro_turbojet_write',
                'status': 'skipped',
                'reason': 'example-not-in-tree',
                'expected_hits': 0,
            })
        else:
            from kenforma.export.step import FeatureEvaluator
            from kenforma.runner import KenformaRunner

            loaded = KenformaRunner(verbose=False).run(str(example))
            part = loaded.part
            assembly = loaded.assembly
            target = None
            if part is not None:
                _compound, shapes = FeatureEvaluator(part).evaluate()
                target = shapes[0] if shapes else None
            elif assembly is not None:
                for inst in assembly.instances:
                    if inst.part is None:
                        continue
                    _compound, shapes = FeatureEvaluator(inst.part).evaluate()
                    if shapes:
                        target = shapes[0]
                        break
            if target is None:
                emit({
                    'mode': 'micro_turbojet_write',
                    'status': 'skipped',
                    'reason': 'no-solid',
                    'file': example.name,
                })
            else:
                turbo_path = work / 'micro_turbojet.brep'
                turbo_s = _time_write(target, turbo_path)
                emit({
                    'mode': 'micro_turbojet_write',
                    'write_s': turbo_s,
                    'file': example.name,
                    'over_100_ms': turbo_s > 0.100,
                    'product_serializes_in_worker': True,
                })

        pool.enqueue([
            {'op': 'sleep', 'seconds': 0.5, 'revision': 1, 'label': 'gap'},
        ])
        busy_gap = _gap(0.4, lambda: pool.poll(0))
        emit({
            'mode': 'parent_gap_during_worker',
            'max_gap_s': busy_gap,
            'under_100_ms': busy_gap < 0.100,
        })
    finally:
        pool.shutdown()
        if plate_path is not None:
            try:
                plate_path.unlink()
            except OSError:
                pass
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
