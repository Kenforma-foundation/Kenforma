"""
Measure the transparent second layer the way GPU unit T1 asks Lead to.

Run on the laptop, from a logged-in session with a real GL context.
``QT_QPA_PLATFORM=offscreen`` has no context and will refuse.

    python scripts/measure_transparent_layer.py

Defaults are the #2583 baseline: ``examples/micro_turbojet.kenforma``
(30 instances), 1280x720, ``run_sustained(240, warmup_s=2.0)``, swap
interval 0 requested before the context exists. Masks, in order: all,
transparent-off, shadow-off, AO-off, all-off.

After the timed masks, one leaf-pass capture (debug mode 3) and one
transparent-pixel capture (debug mode 4). Those compiles are not
inside the timed window.

This sandbox has no GPU. The numbers below are whatever the machine
that runs the script just measured. Do not paste a sandbox run into
the table.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path


MASKS = (
    ('all', dict(shadow=True, ao=True, transparent=True)),
    ('transparent-off', dict(shadow=True, ao=True, transparent=False)),
    ('shadow-off', dict(shadow=False, ao=True, transparent=True)),
    ('AO-off', dict(shadow=True, ao=False, transparent=True)),
    ('all-off', dict(shadow=False, ao=False, transparent=False)),
)

# Lead's #2583 sustained-clock baseline, for the gate lines only.
_BASELINE_ALL_MS = 78.5
_BASELINE_TRANSPARENT_OFF_MS = 56.1


def _finite(values):
    out = []
    for value in values:
        if value is None:
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(number):
            out.append(number)
    return out


def _median(values):
    xs = sorted(_finite(values))
    if not xs:
        return None
    mid = len(xs) // 2
    if len(xs) % 2:
        return xs[mid]
    return 0.5 * (xs[mid - 1] + xs[mid])


def _p90(values):
    """Nearest-rank 90th percentile. None when nothing was finite."""
    xs = sorted(_finite(values))
    if not xs:
        return None
    index = max(0, math.ceil(0.90 * len(xs)) - 1)
    return xs[index]


def _fmt(value):
    if value is None:
        return '—'
    return f'{value:.1f}'


def _measure_mask(view, name, flags, frames, warmup_s):
    view.set_shade_mask(**flags)
    # Leaf-pass and fraction debug rebuild the shader. A timed mask
    # is the shipping compile.
    if view.leaf_pass_debug():
        view.set_leaf_pass_debug(False)
    if view.transparent_fraction_debug():
        view.set_transparent_fraction_debug(False)
    rows = view.run_sustained(frames, warmup_s=warmup_s)
    accounting = view.gpu_query_accounting()
    paint = _median(row.get('paint_ms') for row in rows)
    return {
        'mask': name,
        'n': len(rows),
        'median_paint_ms': paint,
        'p90_paint_ms': _p90(row.get('paint_ms') for row in rows),
        'wall_ms_per_frame': rows.wall_ms_per_frame,
        'throttle_median_ms': _median(row.get('throttle_ms') for row in rows),
        'cpu_median_ms': _median(row.get('cpu_ms') for row in rows),
        'dropped': accounting.get('dropped'),
        'late': accounting.get('late'),
        'timing_environment': view.timing_environment(),
        'gpu_timing_method': view.gpu_timing_method(),
    }


def _gates(row):
    """Notes for Lead. Not a number this sandbox invented."""
    notes = []
    dropped = row.get('dropped')
    if dropped == 0:
        notes.append('dropped == 0')
    else:
        notes.append(f'dropped {dropped} (want 0)')
    paint = row.get('median_paint_ms')
    wall = row.get('wall_ms_per_frame')
    if paint and wall and paint > 0:
        gap = abs(wall - paint) / paint
        notes.append(
            f'wall/paint {gap * 100:.1f}%'
            + (' (within 5%)' if gap <= 0.05 else ' (outside 5%)'))
    if row['mask'] == 'transparent-off' and paint:
        gap = abs(paint - _BASELINE_TRANSPARENT_OFF_MS) / _BASELINE_TRANSPARENT_OFF_MS
        notes.append(
            f'vs 56.1 ms {gap * 100:.1f}%'
            + (' (within 2%)' if gap <= 0.02 else ' (outside 2%)'))
    if row['mask'] == 'all' and paint:
        notes.append(f'vs 78.5 ms baseline ({paint:.1f})')
    return '; '.join(notes)


def _print_table(rows):
    headers = (
        'mask', 'median paint', 'p90', 'wall/frame',
        'throttle median', 'cpu median', 'dropped', 'notes')
    print('| ' + ' | '.join(headers) + ' |')
    print('|' + '|'.join(['---'] * len(headers)) + '|')
    for row in rows:
        cells = [
            row['mask'],
            _fmt(row['median_paint_ms']),
            _fmt(row['p90_paint_ms']),
            _fmt(row['wall_ms_per_frame']),
            _fmt(row['throttle_median_ms']),
            _fmt(row['cpu_median_ms']),
            str(row['dropped']),
            _gates(row),
        ]
        print('| ' + ' | '.join(cells) + ' |')
    print()
    print('pstate / gr / mem: Lead to fill (not read here).')
    print(f'all-on baseline to report against: {_BASELINE_ALL_MS} ms.')
    print(
        'transparent-off should stay within +/-2% of '
        f'{_BASELINE_TRANSPARENT_OFF_MS} ms.')


def _load(path: Path):
    from kenforma.runner import KenformaRunner
    if not path.is_file():
        raise SystemExit(f'no such assembly: {path}')
    result = KenformaRunner().run(str(path))
    assembly = getattr(result, 'assembly', None)
    if assembly is None:
        raise SystemExit(
            f'{path.name} builds no Assembly (errors: {result.errors})')
    return assembly


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--assembly',
        default='examples/micro_turbojet.kenforma',
        help='assembly file (default: examples/micro_turbojet.kenforma)')
    parser.add_argument('--width', type=int, default=1280)
    parser.add_argument('--height', type=int, default=720)
    parser.add_argument('--frames', type=int, default=240)
    parser.add_argument('--warmup', type=float, default=2.0)
    parser.add_argument(
        '--json', dest='json_path', default='',
        help='write the summary JSON here')
    args = parser.parse_args(argv)

    from kenforma.ui.gl import (
        _GL_AVAILABLE, configure_opengl_for_application)
    if not _GL_AVAILABLE:
        raise SystemExit(
            'PyOpenGL is not importable. Install with: pip install '
            "'kenforma[ui]'")
    try:
        from PyQt6.QtWidgets import QApplication
    except ImportError as exc:
        raise SystemExit(f'PyQt6 is not importable: {exc}')

    # Interval 0 before the widget exists, so the constructor's format
    # already asks for it. configure_opengl must run before
    # QApplication; it does not itself set the interval.
    from kenforma.ui.gl.viewport import KenformaGLViewport
    KenformaGLViewport._measurement_swap_interval = 0
    configure_opengl_for_application()
    app = QApplication.instance() or QApplication(sys.argv[:1])

    assembly = _load(Path(args.assembly))
    n_inst = len(getattr(assembly, 'instances', ()) or ())
    print(f'{args.assembly}: {n_inst} instances')
    if n_inst != 30:
        print(
            f'warning: the T1 baseline is micro_turbojet x30, '
            f'this file has {n_inst}',
            file=sys.stderr)

    view = KenformaGLViewport()
    # Before show(): the context does not exist yet. This is the call
    # the measurement recipe requires.
    assert view.request_measurement_swap_interval() == 0
    view.enable_gpu_timing('timer_query')
    view.resize(args.width, args.height)
    view.show()
    app.processEvents()
    view.load_assembly(assembly)
    app.processEvents()
    if view._program is None:
        raise SystemExit(
            f'{args.assembly}: no GL program. '
            f'{view._error or "QT_QPA_PLATFORM=offscreen has no context."}')

    rows = []
    for name, flags in MASKS:
        print(f'measuring {name}...', flush=True)
        rows.append(_measure_mask(
            view, name, flags, args.frames, args.warmup))
    _print_table(rows)

    print('leaf passes (debug mode 3, shipping mask all-on):')
    view.set_shade_mask(shadow=True, ao=True, transparent=True)
    totals = view.capture_leaf_pass_totals()
    if totals is None:
        print('  no framebuffer (no usable context)')
    else:
        for name, total in totals.items():
            print(f'  {name}: {total}')
        transparent = totals.get('transparent')
        second = totals.get('second_shade')
        everything = totals.get('all') or 0
        print(
            f'  transparent exit walk: {transparent}; '
            f'second shade: {second}; all passes: {everything}')

    print('transparent-pixel fraction (debug mode 4):')
    fraction = view.capture_transparent_pixel_fraction()
    fraction_row = None
    if fraction is None:
        print('  no framebuffer (no usable context)')
    else:
        fraction_row = {
            'pixels': fraction.pixels,
            'transparent': fraction.transparent,
            'fraction': fraction.fraction,
        }
        print(
            f'  {fraction.transparent} / {fraction.pixels} '
            f'= {fraction.fraction:.4f}')

    if args.json_path:
        payload = {
            'assembly': args.assembly,
            'instances': n_inst,
            'width': args.width,
            'height': args.height,
            'frames': args.frames,
            'warmup_s': args.warmup,
            'masks': rows,
            'leaf_passes': totals,
            'transparent_pixels': fraction_row,
            'pstate_gr_mem': 'Lead to fill',
        }
        Path(args.json_path).write_text(json.dumps(payload, indent=2) + '\n', encoding='utf-8')
        print(f'wrote {args.json_path}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
