"""Single-part whole-instance select tint (#3546).

QA1's HiDPI smoke on 90dd1be6 at DPR 2.0: ``set_selected_instance(0)``
registers but the frame changes by 0 px (Castle twice, filleted_block
instance 0). Face select passed (89.6 %).

Root cause, already there before #3529, is the part-run arm of
``onSelected`` in ``kenforma/ui/gl/shaders.py``: a part run uploads
``uNumInstances = 0`` and ``set_selected_instance`` clears
``_highlight_face``, so ``uHighlightKind`` is 0 and the old conjunct
``uSelectedInstance == 0 && uHighlightKind != 0`` never held.

Lead ruling (option a): ``uSelectedInstance == 0`` tints the whole
part through the whole-instance branch, using ``uSelPartColor``.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from ._qt import release_current_gl_context_after_test  # noqa: F401

from kenforma.ui.gl.shaders import _FRAG_TEMPLATE


REPO = Path(__file__).resolve().parents[1]
FILLETED_BLOCK = REPO / 'examples' / 'filleted_block.kenforma'


def _on_selected_gate() -> str:
    return _FRAG_TEMPLATE.split('bool onSelected')[1].split(';')[0]


def test_part_run_on_selected_is_instance_zero_without_a_face():
    """The part-run arm must not require a resolved face.

    On the base this fails: the gate still reads
    ``uSelectedInstance == 0 && uHighlightKind != 0``.
    """
    gate = _on_selected_gate()
    assert 'uNumInstances > 0' in gate
    assert 'id1 == uSelectedInstance' in gate
    assert 'uSelectedInstance == 0' in gate
    assert 'uHighlightKind' not in gate


def test_whole_instance_branch_uses_sel_part_color():
    """Assembly and part-run whole-select share ``uSelPartColor``."""
    block = _FRAG_TEMPLATE.split('} else if (onSelected)')[1]
    no_face = block.split('if (uHighlightKind == 0)')[1].split('} else {')[0]
    assert 'uSelPartColor' in no_face


def test_face_highlight_arm_is_unchanged():
    """``uHighlightKind != 0`` still takes the face-on-part path."""
    block = _FRAG_TEMPLATE.split('} else if (onSelected)')[1]
    face_arm = block.split('} else {')[1]
    assert 'onHighlightedFace(p1)' in face_arm
    assert 'uSelFaceColor' in face_arm
    assert 'uSelPartColor' in face_arm


def test_transparent_back_layer_mirrors_the_part_run_gate():
    """UXC MEDIUM 3: ``id_back`` stays -1 in a part run.

    The old index-only test left a see-through single part untinted.
    """
    idx = _FRAG_TEMPLATE.find('id_back == uSelectedInstance')
    assert idx > 0
    window = _FRAG_TEMPLATE[idx - 180:idx + 80]
    assert 'uNumInstances > 0' in window
    assert 'uSelectedInstance == 0' in window


def test_transparent_back_multi_arm_admits_a_part_run():
    """Round-3 B: ``id_back`` stays -1; the multi arm must not require a list hit.

    ``instanceOnMultiList(id_back)`` is false in a part run, so the
    admission is ``uNumInstances == 0 && uSelectedInstance == 0``.
    """
    idx = _FRAG_TEMPLATE.find('instanceOnMultiList(id_back)')
    assert idx > 0
    window = _FRAG_TEMPLATE[idx:idx + 160]
    assert 'uNumInstances == 0 && uSelectedInstance == 0' in window


def test_part_run_multi_select_paints_multi_part_color():
    """UXC MEDIUM 2: a part-run multi-select uses ``uMultiPartColor``.

    ``(uNumInstances == 0 && onSelected)`` is the part-run admission
    on the multi arm; with no face that arm tints the whole body.
    """
    assert 'uNumInstances == 0 && onSelected' in _FRAG_TEMPLATE
    arm = _FRAG_TEMPLATE.split('uNumInstances == 0 && onSelected')[1]
    arm = arm.split('} else if (onSelected)')[0]
    assert 'uMultiPartColor' in arm
    assert 'uHighlightKind == 0' in arm


def _selection_stub(*, part_name='filleted_block', instances=(),
                    selected=-1, face=None):
    """KenformaGLViewport selection methods on a plain object."""
    from kenforma.ui.gl.viewport import KenformaGLViewport

    emitted = []

    class _Sig:
        @staticmethod
        def emit(name):
            emitted.append(name)

    class _Stub:
        set_selected_instance = KenformaGLViewport.set_selected_instance
        clear_highlight_face = KenformaGLViewport.clear_highlight_face
        set_selected_list = KenformaGLViewport.set_selected_list
        set_multi_emphasis = KenformaGLViewport.set_multi_emphasis
        _selected_instance = selected
        _selected_instance_count = 0 if selected < 0 else 1
        _selected_list = []
        _multi_emphasis = False
        _highlight_face = face
        _assembly_instances = list(instances)
        _part_ref = (
            type('Part', (), {'name': part_name})() if part_name else None)
        partSelected = _Sig()
        updates = 0

        def update(self):
            self.updates += 1

    stub = _Stub()
    stub.emitted = emitted
    return stub


def test_part_run_set_selected_instance_emits_the_part_name():
    """UXC HIGH 3: idx 0 in a part run is the loaded body, not None."""
    stub = _selection_stub(part_name='filleted_block')
    stub.set_selected_instance(0)
    assert stub._selected_instance == 0
    assert stub.emitted == ['filleted_block']


def test_part_run_clear_emits_none_and_assembly_still_uses_the_instance_name():
    stub = _selection_stub(part_name='filleted_block', selected=0)
    stub.set_selected_instance(-1)
    assert stub.emitted == [None]

    inst = type('Inst', (), {'name': 'bracket_vert'})()
    asm = _selection_stub(part_name=None, instances=[inst])
    asm.set_selected_instance(0)
    assert asm.emitted == ['bracket_vert']


def test_part_run_clear_highlight_face_deselects_the_part():
    """UXC MEDIUM 1: clearing a face must not leave the whole-part tint."""
    face = object()
    stub = _selection_stub(selected=0, face=face)
    stub.clear_highlight_face()
    assert stub._selected_instance == -1
    assert stub._highlight_face is None
    assert stub.emitted == [None]


def test_part_run_clear_highlight_face_with_nothing_selected_clears_the_face():
    """Re-run path: ``load_part`` resets the selection but keeps the face.

    ``set_selected_instance(-1)`` returns early when the index is already
    -1, so a bare deselect would leave the face. Clear it and repaint;
    do not emit ``partSelected``.
    """
    face = object()
    stub = _selection_stub(selected=-1, face=face)
    stub.clear_highlight_face()
    assert stub._selected_instance == -1
    assert stub._highlight_face is None
    assert stub.emitted == []
    assert stub.updates == 1


def test_assembly_clear_highlight_face_keeps_the_instance():
    inst = type('Inst', (), {'name': 'plate_bottom'})()
    face = object()
    stub = _selection_stub(part_name=None, instances=[inst],
                           selected=0, face=face)
    stub.clear_highlight_face()
    assert stub._selected_instance == 0
    assert stub._highlight_face is None


def _display_available() -> bool:
    plat = (os.environ.get('QT_QPA_PLATFORM') or '').strip().lower()
    if plat in ('offscreen', 'minimal', 'vnc', 'linuxfb'):
        return False
    return bool(os.environ.get('DISPLAY'))


def _on_hardware_xvfb() -> bool:
    """hardware.yml xvfb: KF_RUNNER_KIND set, xcb, a real DISPLAY."""
    plat = (os.environ.get('QT_QPA_PLATFORM') or '').strip().lower()
    return bool(
        os.environ.get('KF_RUNNER_KIND', '').strip()
        and plat == 'xcb'
        and os.environ.get('DISPLAY'))


def _skip_without_gl():
    if not _display_available():
        pytest.skip('no OpenGL display')
    pytest.importorskip('OpenGL.GL')
    pytest.importorskip('PyQt6.QtWidgets')
    from PyQt6.QtWidgets import QApplication

    from kenforma.ui.gl import (
        configure_opengl_for_application,
        platform_supports_opengl_widget,
    )

    app = QApplication.instance()
    if app is None:
        configure_opengl_for_application()
        app = QApplication([])
    if not platform_supports_opengl_widget():
        msg = (
            'no offscreen GL widget context on this Qt platform '
            f'({app.platformName()!r}); QOpenGLWidget would abort')
        if _on_hardware_xvfb():
            raise AssertionError(
                'hardware xvfb must host the tint readback: ' + msg)
        pytest.skip(msg)
    return app


def _framebuffer(view) -> np.ndarray:
    image = view.grabFramebuffer()
    width, height = image.width(), image.height()
    ptr = image.bits()
    ptr.setsize(width * height * 4)
    arr = np.frombuffer(ptr, np.uint8).reshape(height, width, 4)
    return np.array(arr)


def _repaint(view, app, n=3) -> None:
    for _ in range(n):
        app.processEvents()
        view.repaint()


def _changed_px(a, b, threshold=8) -> int:
    delta = np.abs(a.astype(np.int16) - b.astype(np.int16))
    return int(np.any(delta > threshold, axis=2).sum())


def _filleted_block():
    from kenforma.runner import KenformaRunner

    result = KenformaRunner().run(str(FILLETED_BLOCK))
    assert result.success and result.part is not None, (
        getattr(result, 'errors', None) or 'filleted_block did not build')
    return result.part


def _env_dpr() -> float:
    try:
        return float(os.environ.get('QT_SCALE_FACTOR') or '1')
    except (TypeError, ValueError):
        return 1.0


def _run_at_dpr(dpr: float, nodeid: str) -> None:
    """Re-enter this node under ``QT_SCALE_FACTOR`` so HiDPI is real.

    ``QApplication`` is a process singleton and
    ``QWindow.setDevicePixelRatio`` is ignored on a live X screen
    whose DPR is already 1. QA's smoke used ``QT_SCALE_FACTOR=2``.
    """
    env = os.environ.copy()
    env['QT_SCALE_FACTOR'] = f'{dpr:g}'
    env['QT_ENABLE_HIGHDPI_SCALING'] = '1'
    env['KF_TINT_DPR'] = f'{dpr:g}'
    node = nodeid if '::' in nodeid else (
        f'{Path(__file__).resolve()}::{nodeid}'
    )
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', node, '-q', '--tb=short',
         '-p', 'no:cacheprovider'],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    if proc.returncode != 0:
        raise AssertionError(
            f'DPR {dpr} child failed (rc={proc.returncode})\n'
            f'{proc.stdout}\n{proc.stderr}')
    if 'passed' in proc.stdout:
        return
    if 'skipped' in proc.stdout:
        if _on_hardware_xvfb():
            raise AssertionError(
                f'DPR {dpr} child skipped on hardware xvfb:\n'
                f'{proc.stdout}\n{proc.stderr}')
        pytest.skip(f'DPR {dpr} child skipped:\n{proc.stdout}')
    raise AssertionError(
        f'DPR {dpr} child produced no pass\n{proc.stdout}\n{proc.stderr}')


def _view(app, part, *, dpr: float):
    from kenforma.ui.gl.viewport import KenformaGLViewport

    view = KenformaGLViewport()
    view.resize(320, 240)
    window = view.window()
    if window is not None and hasattr(window, 'setDevicePixelRatio'):
        window.setDevicePixelRatio(float(dpr))
    view.show()
    app.processEvents()
    ctx = view.context()
    if ctx is None or not ctx.isValid():
        try:
            view.doneCurrent()
        except Exception:
            pass
        view.hide()
        view.deleteLater()
        msg = 'QOpenGLWidget has no valid GL context'
        if _on_hardware_xvfb():
            raise AssertionError(
                'hardware xvfb must host the tint readback: ' + msg)
        pytest.skip(msg)
    got = float(view.devicePixelRatioF())
    if abs(got - float(dpr)) > 0.05:
        try:
            view.doneCurrent()
        except Exception:
            pass
        view.hide()
        view.deleteLater()
        msg = (
            f'tint readback needs DPR {dpr}, got {got} '
            f'(QT_SCALE_FACTOR={os.environ.get("QT_SCALE_FACTOR")!r})')
        if _on_hardware_xvfb():
            raise AssertionError(
                'hardware xvfb must host the tint readback: ' + msg)
        pytest.skip(msg)
    fb_w, fb_h = view.framebuffer_size()
    assert fb_w == pytest.approx(view.width() * dpr, abs=1)
    assert fb_h == pytest.approx(view.height() * dpr, abs=1)
    view.load_part(part)
    _repaint(view, app)
    assert view._error is None, view._error
    return view


def _close(view, app) -> None:
    try:
        view.doneCurrent()
    except Exception:
        pass
    view.hide()
    view.deleteLater()
    app.processEvents()


@pytest.mark.display
@pytest.mark.parametrize('dpr', [1.0, 2.0])
def test_set_selected_instance_zero_tints_a_single_part(dpr, request):
    """Read back filleted_block before and after ``set_selected_instance(0)``.

    On the base this fails: the frame changes by 0 px at both DPRs.
    ``uSelectedInstance == -1`` must restore the baseline. A face
    highlight must still differ from the whole-part tint.
    """
    if abs(_env_dpr() - float(dpr)) > 0.05:
        _run_at_dpr(float(dpr), request.node.nodeid)
        return
    app = _skip_without_gl()
    part = _filleted_block()
    view = _view(app, part, dpr=dpr)
    try:
        assert view._selected_instance == -1
        baseline = _framebuffer(view)
        from kenforma.ui.theme import current_theme
        background = np.array(
            current_theme().rgb8('gradient_bottom'), dtype=np.int16)
        drawn = np.abs(
            baseline[:, :, :3].astype(np.int16) - background).sum(axis=2) > 30
        assert drawn.mean() > 0.01, 'the camera drew no geometry'

        view.set_selected_instance(0)
        assert view._selected_instance == 0
        assert view._highlight_face is None
        _repaint(view, app)
        whole = _framebuffer(view)
        assert _changed_px(baseline, whole) > 0

        view.set_selected_instance(-1)
        assert view._selected_instance == -1
        _repaint(view, app)
        cleared = _framebuffer(view)
        assert _changed_px(baseline, cleared) == 0

        view.set_selected_instance(0)
        _repaint(view, app)
        whole = _framebuffer(view)
        assert view.set_highlight_face(None, 'Block.side_0') is True
        _repaint(view, app)
        face = _framebuffer(view)
        assert _changed_px(whole, face) > 0
        assert _changed_px(baseline, face) > 0
    finally:
        _close(view, app)
