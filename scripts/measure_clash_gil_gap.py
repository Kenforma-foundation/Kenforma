"""Measure the Qt event-loop gap while a clash-shaped call holds the GIL.

pythonocc 7.9 does not wrap ``BRepExtrema_DistShapeShape.Perform`` in
``Py_BEGIN_ALLOW_THREADS``, so a worker thread inside that call keeps
the GUI thread from running a timer slot or a paint until ``Perform``
returns. A pure Python loop returns to the eval-loop check. A child
process has its own GIL. This script times those. The pool it drives
is the product ``kenforma.tools.clash_subprocess.SpawnClashPool``.
Pair work is enqueued as ``op=pair`` with two B-rep paths. The worker
ack carries ``seconds`` and ``clash.distance_si`` in metres. It does
not carry ``distance_mm`` or a process ``returncode``, and ``cancel``
returns None.

The plates are built before the timed window. The gap is only the
work itself, with the main thread inside ``QEventLoop.exec``.

A pure Python loop returns to the eval loop, which drops the GIL
every ``sys.getswitchinterval()`` (5 ms by default), so Qt timers
keep firing. The same loop with that interval raised above the work
holds the GIL the whole time. ``DistShapeShape.Perform`` never
returns to the check and the extension does not call
``PyEval_SaveThread``, so the gap equals the call.

::

    QT_QPA_PLATFORM=offscreen python scripts/measure_clash_gil_gap.py

On the laptop, leave the desktop GL platform set. Offscreen still
runs the timers; it may not deliver ``paintEvent``. ``fps`` here is
16 ms timer slots per second during the work window (the event loop),
not the viewport readout ``1000 / gpu_median_ms``.

Prints one ``gil_record`` line per mode.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import sys
import threading
import time
from pathlib import Path


_TICK_MS = 10
_FRAME_MS = 16
# A DistShapeShape under this is too small to see a gap against the
# timer. The next plate size is built until the call clears it, or
# the size list runs out.
_MIN_CALL_S = 1.0
_PLATE_SIZES = (6, 8, 10, 12)


def _fmt(value) -> str:
    if isinstance(value, float):
        return f'{value:.4f}'
    if value is None:
        return 'none'
    return str(value)


def emit(record: dict) -> dict:
    parts = [f'{key}={_fmt(value)}' for key, value in record.items()]
    print('gil_record ' + ' '.join(parts), flush=True)
    return record


class PaintCounter:
    """Count real paints. Offscreen often never calls this."""

    def __init__(self):
        from PyQt6.QtWidgets import QWidget

        class _Widget(QWidget):
            def __init__(self):
                super().__init__()
                self.times: list[float] = []

            def paintEvent(self, _event):
                self.times.append(time.perf_counter())

        self.widget = _Widget()
        self.widget.resize(80, 60)
        self.widget.show()

    @property
    def times(self) -> list[float]:
        return self.widget.times


class GapProbe:
    """10 ms ticks and 16 ms frame slots while the main thread is in Qt."""

    def __init__(self):
        from PyQt6.QtCore import QTimer

        self.ticks: list[float] = []
        self.frames: list[float] = []
        self.paint = PaintCounter()
        self._tick = QTimer()
        self._tick.setInterval(_TICK_MS)
        self._tick.timeout.connect(self._on_tick)
        self._frame = QTimer()
        self._frame.setInterval(_FRAME_MS)
        self._frame.timeout.connect(self._on_frame)
        self._tick.start()
        self._frame.start()

    def _on_tick(self) -> None:
        self.ticks.append(time.perf_counter())

    def _on_frame(self) -> None:
        self.frames.append(time.perf_counter())
        self.paint.widget.update()

    def stats(self, t0: float, t1: float) -> dict:
        ticks, tick_gap = _span(self.ticks, t0, t1)
        frames, frame_gap = _span(self.frames, t0, t1)
        paints, _paint_gap = _span(self.paint.times, t0, t1)
        elapsed = max(t1 - t0, 1e-9)
        return {
            'call_s': elapsed,
            'ticks': ticks,
            'frames': frames,
            'paints': paints,
            'max_gap_s': max(tick_gap, frame_gap),
            'fps': frames / elapsed,
        }


def _span(times: list[float], t0: float, t1: float) -> tuple[int, float]:
    inside = [stamp for stamp in times if t0 <= stamp <= t1]
    points = [t0, *inside, t1]
    gaps = [b - a for a, b in zip(points, points[1:])]
    return len(inside), (max(gaps) if gaps else t1 - t0)


def _exec_until(done: threading.Event, timeout_s: float) -> None:
    from PyQt6.QtCore import QEventLoop, QTimer

    loop = QEventLoop()
    timer = QTimer()
    timer.setInterval(5)

    def check():
        if done.is_set():
            loop.quit()

    timer.timeout.connect(check)
    timer.start()
    cap = QTimer()
    cap.setSingleShot(True)
    cap.timeout.connect(loop.quit)
    cap.start(max(1, int(timeout_s * 1000)))
    loop.exec()
    timer.stop()
    cap.stop()


def _measure_thread(fn, timeout_s: float):
    done = threading.Event()
    box: dict = {}

    def run():
        started = time.perf_counter()
        try:
            box['value'] = fn()
            box['error'] = None
        except Exception as exc:  # noqa: BLE001 — record it, do not kill the probe
            box['value'] = None
            box['error'] = f'{type(exc).__name__}: {exc}'
        box['work_s'] = time.perf_counter() - started
        done.set()

    thread = threading.Thread(target=run, name='gil-measure', daemon=True)
    window0 = time.perf_counter()
    thread.start()
    _exec_until(done, timeout_s)
    window1 = time.perf_counter()
    thread.join(timeout=2.0)
    return box, window0, window1


def _warm(seconds: float) -> None:
    done = threading.Event()

    def later():
        time.sleep(seconds)
        done.set()

    threading.Thread(target=later, daemon=True).start()
    _exec_until(done, seconds + 1.0)


def _save_thread_flags() -> list[dict]:
    rows = []
    modules = (
        'OCC.Core.BRepExtrema',
        'OCC.Core.BRepClass3d',
        'OCC.Core.BRepAlgoAPI',
    )
    for name in modules:
        module = __import__(name, fromlist=['__file__'])
        path = getattr(module, '__file__', '') or ''
        data = Path(path).read_bytes() if path and Path(path).is_file() else b''
        rows.append({
            'module': name,
            'file': path,
            'PyEval_SaveThread': b'PyEval_SaveThread' in data,
            'Py_BEGIN_ALLOW_THREADS': b'Py_BEGIN_ALLOW_THREADS' in data,
        })
        print(
            f'gil_release module={name} '
            f'PyEval_SaveThread={b"PyEval_SaveThread" in data} '
            f'bytes={len(data)}',
            flush=True,
        )
    return rows


def _make_plate(nx: int, ny: int, pitch: float = 3.0,
                radius: float = 0.7, thick: float = 2.0):
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import (
        BRepPrimAPI_MakeBox,
        BRepPrimAPI_MakeCylinder,
    )
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    shape = BRepPrimAPI_MakeBox(nx * pitch, ny * pitch, thick).Shape()
    for i in range(nx):
        for j in range(ny):
            origin = gp_Pnt((i + 0.5) * pitch, (j + 0.5) * pitch, -0.2)
            axis = gp_Ax2(origin, gp_Dir(0.0, 0.0, 1.0))
            tool = BRepPrimAPI_MakeCylinder(axis, radius, thick + 0.4).Shape()
            cut = BRepAlgoAPI_Cut(shape, tool)
            if not cut.IsDone():
                raise RuntimeError(f'cut failed at {i},{j}')
            shape = cut.Shape()
    return shape


def _transform(shape, dx: float, dy: float, dz: float, degrees: float):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec

    rotated = gp_Trsf()
    rotated.SetRotation(
        gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
        math.radians(degrees),
    )
    moved = gp_Trsf()
    moved.SetTranslation(gp_Vec(dx, dy, dz))
    moved.Multiply(rotated)
    return BRepBuilderAPI_Transform(shape, moved, True).Shape()


def _distance_mm(solid_a, solid_b) -> float:
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape

    extrema = BRepExtrema_DistShapeShape(solid_a, solid_b)
    extrema.Perform()
    if not extrema.IsDone() or extrema.NbSolution() == 0:
        return float('inf')
    return max(0.0, float(extrema.Value()))


def _write_brep(shape, path: Path) -> None:
    from OCC.Core.BRepTools import breptools

    ok = breptools.Write(shape, str(path))
    if not ok:
        raise RuntimeError(f'BRep write failed: {path}')


def _build_plates(directory: Path):
    """Grow the hole grid until DistShapeShape is long enough to see."""
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape  # noqa: F401

    chosen = None
    for n in _PLATE_SIZES:
        started = time.perf_counter()
        plate = _make_plate(n, n)
        other = _transform(
            plate, dx=1.5, dy=1.1, dz=2.2, degrees=7.0)
        build_s = time.perf_counter() - started
        dist_started = time.perf_counter()
        distance = _distance_mm(plate, other)
        dist_s = time.perf_counter() - dist_started
        print(
            f'plate n={n} build_s={build_s:.3f} dist_s={dist_s:.3f} '
            f'distance_mm={distance:.4f}',
            flush=True,
        )
        chosen = (plate, other, n, build_s, dist_s, distance)
        if dist_s >= _MIN_CALL_S:
            break
    plate, other, n, _build_s, _dist_s, _distance = chosen
    path_a = directory / 'plate_a.brep'
    path_b = directory / 'plate_b.brep'
    _write_brep(plate, path_a)
    _write_brep(other, path_b)
    print(
        f'brep bytes a={path_a.stat().st_size} b={path_b.stat().st_size}',
        flush=True,
    )
    return plate, other, path_a, path_b, n


def _record_thread(mode: str, probe: GapProbe, fn, timeout_s: float,
                   extra: dict | None = None) -> dict:
    box, t0, t1 = _measure_thread(fn, timeout_s)
    stats = probe.stats(t0, t1)
    record = {'mode': mode, **stats, 'work_s': box.get('work_s')}
    if box.get('error'):
        record['error'] = box['error']
    if extra:
        record.update(extra)
    return emit(record)


def _brep_pair(label: str, path_a, path_b, revision: int) -> dict:
    """One product-pool pair job for two B-rep files already on disk."""
    return {
        'op': 'pair',
        'revision': int(revision),
        'label': label,
        'path_a': str(path_a),
        'path_b': str(path_b),
        'name_a': f'{label}_a',
        'name_b': f'{label}_b',
        'precheck': False,
    }


def _ack_distance_mm(row: dict | None):
    """Millimetres from a product ack, or from an older ``distance_mm`` row."""
    if not row:
        return None
    if row.get('distance_mm') is not None:
        return row.get('distance_mm')
    clash = row.get('clash')
    if isinstance(clash, dict) and clash.get('distance_si') is not None:
        return float(clash['distance_si']) * 1000.0
    return None


def _drive_pool(probe: GapProbe, pool, cancel_after_ok: bool,
                timeout_s: float):
    from PyQt6.QtCore import QEventLoop, QTimer

    results: list[dict] = []
    state = {'kill_t0': None, 'cancelled': False}
    loop = QEventLoop()
    timer = QTimer()
    timer.setInterval(5)

    def tick():
        results.extend(pool.poll())
        if (cancel_after_ok and not state['cancelled']
                and any(row.get('ok') for row in results)):
            state['kill_t0'] = time.perf_counter()
            pool.cancel()
            state['cancelled'] = True
        if pool.finished():
            loop.quit()

    timer.timeout.connect(tick)
    timer.start()
    cap = QTimer()
    cap.setSingleShot(True)
    cap.timeout.connect(loop.quit)
    cap.start(max(1, int(timeout_s * 1000)))
    t0 = time.perf_counter()
    QTimer.singleShot(0, tick)
    loop.exec()
    t1 = time.perf_counter()
    timer.stop()
    kill_s = None
    if state['kill_t0'] is not None:
        kill_s = t1 - state['kill_t0']
    if not pool.finished():
        pool.cancel()
        deadline = time.perf_counter() + 2.0
        while not pool.finished() and time.perf_counter() < deadline:
            results.extend(pool.poll())
            time.sleep(0.01)
    return results, t0, t1, kill_s


def _classify(solid_a, solid_b) -> bool:
    # ``kenforma.assembly.clash`` is the pair function. The module
    # that owns ``_volume_overlap`` has to be loaded by name.
    import importlib
    clash = importlib.import_module('kenforma.assembly.clash')

    box_a = clash._bnd(solid_a)
    box_b = clash._bnd(solid_b)
    overlap = (
        min(box_a[0], box_b[0]),
        min(box_a[1], box_b[1]),
        min(box_a[2], box_b[2]),
        max(box_a[3], box_b[3]),
        max(box_a[4], box_b[4]),
        max(box_a[5], box_b[5]),
    )
    return clash._volume_overlap(solid_a, solid_b, overlap)


def _maybe_evaluate(probe: GapProbe, part_path: str | None) -> dict | None:
    candidates = []
    if part_path:
        candidates.append(Path(part_path))
    env = os.environ.get('KENFORMA_CLASH_PART')
    if env:
        candidates.append(Path(env))
    candidates.append(Path(
        '/tmp/kenforma-profile/examples/micro_turbojet_fuel_manifold.kenforma'
    ))
    path = next((item for item in candidates if item.is_file()), None)
    if path is None:
        return emit({
            'mode': 'thread_evaluate',
            'status': 'skipped',
            'reason': 'no part file',
        })
    from kenforma.runner import KenformaRunner
    loaded = KenformaRunner().run(str(path))
    part = loaded.part
    if part is None:
        return emit({
            'mode': 'thread_evaluate',
            'status': 'skipped',
            'reason': 'runner returned no part',
        })

    def work():
        from kenforma.export.step import FeatureEvaluator
        _compound, solids = FeatureEvaluator(part).evaluate()
        return len(solids or [])

    return _record_thread('thread_evaluate', probe, work, 180.0, {
        'part': path.name,
    })


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--out', default='',
        help='optional JSON path for the gil_record rows',
    )
    parser.add_argument(
        '--part', default='',
        help='optional .kenforma part to evaluate on a thread',
    )
    parser.add_argument(
        '--workdir', default='',
        help='where the plate BRep files are written',
    )
    args = parser.parse_args(argv)

    try:
        import OCC
        from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape  # noqa: F401
    except ImportError as exc:
        print(f'OCC is required for this measurement: {exc}', file=sys.stderr)
        return 2

    workdir = Path(args.workdir) if args.workdir else Path(
        '/tmp/kenforma-profile/clash-gil')
    workdir.mkdir(parents=True, exist_ok=True)

    occ_version = getattr(OCC, 'VERSION', None)
    print(
        f'gil_host system={platform.system()} machine={platform.machine()} '
        f'cpus={os.cpu_count()} python={platform.python_version()} '
        f'occ={occ_version} switch_s={sys.getswitchinterval():.4f}',
        flush=True,
    )
    release = _save_thread_flags()
    plate, other, path_a, path_b, n = _build_plates(workdir)

    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])
    print(f'gil_host qt_platform={app.platformName()}', flush=True)
    probe = GapProbe()
    _warm(0.20)

    records = []
    records.append(_record_thread(
        'thread_dist', probe,
        lambda: _distance_mm(plate, other),
        180.0,
        {'plate_n': n},
    ))
    work_s = records[-1].get('work_s') or records[-1]['call_s']
    records.append(_record_thread(
        'thread_python', probe,
        lambda: _hold_python(work_s),
        work_s + 30.0,
        {'switch_s': sys.getswitchinterval()},
    ))
    records.append(_record_thread(
        'thread_python_noswitch', probe,
        lambda: _hold_python_noswitch(work_s),
        work_s + 30.0,
        {'switch_s': max(work_s * 2.0, 30.0)},
    ))
    records.append(_record_thread(
        'thread_classifier', probe,
        lambda: _classify(plate, other),
        180.0,
    ))

    from kenforma.tools.clash_subprocess import SpawnClashPool
    one = SpawnClashPool(workers=1)
    try:
        one.enqueue([_brep_pair('pair', path_a, path_b, 1)])
        one_rows, t0, t1, _kill = _drive_pool(probe, one, False, 180.0)
    finally:
        one.shutdown()
    one_stats = probe.stats(t0, t1)
    one_ok = next((row for row in one_rows if row.get('ok')), None)
    records.append(emit({
        'mode': 'subprocess_dist',
        **one_stats,
        'child_s': None if one_ok is None else one_ok.get('seconds'),
        'distance_mm': _ack_distance_mm(one_ok),
        'returncode': None if not one_rows else one_rows[-1].get('returncode'),
        'error': None if one_ok is not None or not one_rows else one_rows[-1].get('error'),
    }))

    jobs = [_brep_pair(f'pair{i}', path_a, path_b, 1) for i in range(4)]
    pool = SpawnClashPool(workers=2)
    try:
        pool.enqueue(jobs)
        pool_rows, t0, t1, kill_s = _drive_pool(probe, pool, True, 180.0)
    finally:
        pool.shutdown()
    pool_stats = probe.stats(t0, t1)
    streamed = sum(1 for row in pool_rows if row.get('ok'))
    cancelled = sum(1 for row in pool_rows if row.get('cancelled'))
    records.append(emit({
        'mode': 'pool',
        **pool_stats,
        'streamed': streamed,
        'cancelled': cancelled,
        'kill_s': kill_s if kill_s is not None else -1.0,
        'workers': 2,
        'jobs': 4,
    }))

    evaluated = _maybe_evaluate(probe, args.part or None)
    if evaluated is not None:
        records.append(evaluated)

    payload = {
        'host': {
            'system': platform.system(),
            'machine': platform.machine(),
            'cpus': os.cpu_count(),
            'python': platform.python_version(),
            'occ': occ_version,
            'qt_platform': app.platformName(),
        },
        'gil_release': release,
        'plate_n': n,
        'records': records,
    }
    if args.out:
        Path(args.out).write_text(json.dumps(payload, indent=2), encoding='utf-8')
        print(f'wrote {args.out}', flush=True)
    return 0


def _hold_python(seconds: float) -> int:
    """Run bytecode for ``seconds``. The eval loop can still switch."""
    end = time.perf_counter() + max(0.0, seconds)
    value = 0
    while time.perf_counter() < end:
        value = (value * 1664525 + 1013904223) & 0xFFFFFFFF
    return value


def _hold_python_noswitch(seconds: float) -> int:
    """Same loop with the switch interval longer than the work.

    Restores the previous interval before returning, so the next
    measurement is back on the default 5 ms check.
    """
    previous = sys.getswitchinterval()
    sys.setswitchinterval(max(seconds * 2.0, 30.0))
    try:
        return _hold_python(seconds)
    finally:
        sys.setswitchinterval(previous)


if __name__ == '__main__':
    raise SystemExit(main())
