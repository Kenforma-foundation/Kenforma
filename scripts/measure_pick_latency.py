"""Local pick-read latency. Unscored. No budget.

Prints the median of 10 reads after one warm-up:

* ``examples/starfighter.kenforma`` — 1×1 click, then a full-viewport box,
  then a full-viewport Edges gesture
* ``examples/transparency_demo.kenforma`` — full-viewport box, which
  takes the transparent second pass
* a full-viewport lasso mask at device pixel ratio 1 and 2, plus the
  live lasso read on the open view

A machine with no GL context prints ``not measurable`` and exits 0.
Do not treat a sandbox figure as a Lead MEASURED card.
"""

from __future__ import annotations

import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]


def _not_measurable(reason: str) -> int:
    print(f'not measurable: {reason}')
    return 0


def _load_starfighter():
    from kenforma.runner import KenformaRunner

    src = (_REPO / 'examples' / 'starfighter.kenforma').read_text(encoding='utf-8')
    cut = src.find('# ── Solve')
    if cut == -1:
        raise RuntimeError('starfighter.kenforma: solve section not found')
    tmp = Path(tempfile.mkdtemp(prefix='pick-latency-'))
    for stem in ('starfighter_fuselage', 'starfighter_wing',
                 'starfighter_engine', 'starfighter_cannon'):
        (tmp / f'{stem}.kenforma').write_text(
            (_REPO / 'examples' / f'{stem}.kenforma').read_text(encoding='utf-8'), encoding='utf-8')
    path = tmp / 'starfighter.kenforma'
    path.write_text(src[:cut], encoding='utf-8')
    result = KenformaRunner(solve_assembly=False).run(str(path))
    if result.errors or result.assembly is None:
        raise RuntimeError('\n'.join(result.errors or ['no assembly']))
    return result.assembly


def _load_example(name: str):
    from kenforma.runner import KenformaRunner

    path = _REPO / 'examples' / name
    result = KenformaRunner(solve_assembly=False).run(str(path))
    if result.errors or result.assembly is None:
        raise RuntimeError('\n'.join(result.errors or ['no assembly']))
    return result.assembly


def _median_ms(samples) -> float:
    return statistics.median(samples) * 1000.0


def _time_reads(view, reader, repeats: int = 10) -> float:
    reader()  # warm-up
    samples = []
    for _ in range(repeats):
        t0 = time.perf_counter()
        reader()
        samples.append(time.perf_counter() - t0)
    return _median_ms(samples)


def _open_view(assembly, width: int, height: int):
    # QOpenGLWidget has no framebuffer on the offscreen plugin, so a
    # forced offscreen platform makes every read a GL error. Use the
    # platform the process already has.
    from PyQt6.QtWidgets import QApplication
    from kenforma.ui.gl.viewport import KenformaGLViewport

    app = QApplication.instance() or QApplication([])
    view = KenformaGLViewport()
    view.resize(width, height)
    view.show()
    app.processEvents()
    view.load_assembly(assembly)
    app.processEvents()
    if getattr(view, '_error', None) or not view.isValid():
        raise RuntimeError(view._error or 'no GL context')
    return app, view


def main() -> int:
    os.environ.setdefault('LIBGL_ALWAYS_SOFTWARE', '1')
    os.environ.setdefault('GALLIUM_DRIVER', 'llvmpipe')
    try:
        assembly = _load_starfighter()
        app, view = _open_view(assembly, 1280, 720)
    except Exception as exc:
        return _not_measurable(f'starfighter: {exc}')

    w, h = view.width(), view.height()

    def click():
        view._read_pick_pixel(w // 2, h // 2)

    def full():
        view._read_pick_rect(0, 0, max(w - 1, 0), max(h - 1, 0))

    try:
        click_ms = _time_reads(view, click)
        print(f'starfighter 1x1 median_ms={click_ms:.2f}', flush=True)
        full_ms = _time_reads(view, full)
        print(f'starfighter full-viewport median_ms={full_ms:.2f}', flush=True)
        view.set_box_filter('edges')

        def edges_full():
            view._pick_visible_for_box(0, 0, max(w - 1, 0), max(h - 1, 0), [])

        edges_ms = _time_reads(view, edges_full)
        print(f'starfighter edges full-viewport median_ms={edges_ms:.2f}',
              flush=True)
    except Exception as exc:
        return _not_measurable(f'starfighter read: {exc}')

    try:
        housing = _load_example('transparency_demo.kenforma')
        _app2, view2 = _open_view(housing, 1280, 720)
        view2._select_through = False
        w2, h2 = view2.width(), view2.height()

        def housing_box():
            # The release path: first pass, then the transparent second
            # pass when the scene has a transparent body.
            view2._pick_visible_for_box(0, 0, w2 - 1, h2 - 1, [])

        housing_ms = _time_reads(view2, housing_box)
        print(f'transparency_demo full-viewport median_ms={housing_ms:.2f}')
    except Exception as exc:
        print(f'transparency_demo not measurable: {exc}')

    try:
        from kenforma.ui.box_select import lasso_device_mask

        def _mask_at(dpr: float) -> float:
            fb_w = int(round(1280 * dpr))
            fb_h = int(round(720 * dpr))
            poly = [(0.0, 0.0), (1279.0, 0.0), (1279.0, 719.0), (0.0, 719.0)]

            def run():
                lasso_device_mask(poly, 720.0, dpr, fb_w, fb_h)

            return _time_reads(view, run)

        print(f'lasso full-viewport dpr 1 median_ms={_mask_at(1.0):.2f}')
        print(f'lasso full-viewport dpr 2 median_ms={_mask_at(2.0):.2f}')

        def live_lasso():
            view._pick_visible_for_lasso(
                [(0, 0), (w - 1, 0), (w - 1, h - 1), (0, h - 1)], [])

        live_ms = _time_reads(view, live_lasso)
        print(f'lasso full-viewport read median_ms={live_ms:.2f}')
    except Exception as exc:
        print(f'lasso not measurable: {exc}')
    app.processEvents()
    return 0


if __name__ == '__main__':
    sys.exit(main())
