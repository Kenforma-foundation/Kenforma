"""
tests/test_ui_insert_part_display.py
====================================
Display-tier Insert new part… panel and the in-context write.
Listed in QUICK_XVFB_EXTRA so hardware quick's xvfb step collects it.

The panel paints (non-modal). OK writes ``insert(..., context=)``
and a blank child file. Esc writes nothing.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.insert_part import (  # noqa: E402
    HostSlot, NEW_PART_TITLE, NewPartPlan,
)
from kenforma.ui.insert_part_dialog import InsertNewPartPanel  # noqa: E402

pytestmark = pytest.mark.display


ASSEMBLY = """\
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem

units = UnitSystem('mm', 'degree')
assy = Assembly(name='stack', units=units)
housing_1 = assy.insert('housing.kenforma', name='housing_1')
"""


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_new_part_panel_paints_and_esc_writes_nothing(qapp, tmp_path):
    asm = tmp_path / 'stack.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    dest = tmp_path / 'cover.kenforma'
    panel = InsertNewPartPanel(
        None, assembly_path=str(asm),
        default_name='cover', default_path=str(dest))
    panel.show()
    QApplication.processEvents()
    assert panel.isVisible()
    assert panel.windowTitle() == NEW_PART_TITLE
    assert panel.windowModality() == Qt.WindowModality.NonModal
    panel.reject()
    assert panel.plan() is None
    assert not dest.exists()
    panel.close()


def test_window_ok_writes_context_insert(qapp, tmp_path):
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import closing

    asm = tmp_path / 'stack.kenforma'
    dest = tmp_path / 'cover.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    win = KenformaMainWindow()
    try:
        win._file_path = asm
        win._editor.setText(ASSEMBLY)
        win._last_run_source = ASSEMBLY
        slot = HostSlot('housing_1', 'Boss1.top', 'face')
        win._ask_new_part_plan = lambda: NewPartPlan(
            name='cover', path=str(dest), slot=slot)
        win._run_now = lambda: None
        # Stub open-child so the assembly buffer keeps its undo stack.
        # The real commit saves and setText-loads the child; that wipe
        # is test_commit_saves_then_opens_child.
        win._load_file = lambda path: None
        win.save_document = lambda modal=False: None
        # Auto off: same-window switch prompts. Cancel keeps the buffer.
        win._confirm_discard = lambda: False
        win._insert_new_part()
        text = win._editor.text()
        assert "context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')}" in text
        assert dest.is_file()
        assert "name     = 'cover'" in dest.read_text(encoding='utf-8')
        win._editor.undo()
        assert win._editor.text() == ASSEMBLY
        assert dest.is_file()
    finally:
        closing(win, destroy=True)


def test_commit_saves_then_opens_child(qapp, tmp_path):
    """Once the child opens, the insert is on disk and undo is gone."""
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import closing

    asm = tmp_path / 'stack.kenforma'
    dest = tmp_path / 'cover.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    win = KenformaMainWindow()
    try:
        win._file_path = asm
        win._editor.setText(ASSEMBLY)
        win._last_run_source = ASSEMBLY
        win._ask_new_part_plan = lambda: NewPartPlan(
            name='cover', path=str(dest))
        win._auto_run_cb.setChecked(True)
        win._run_now = lambda: None

        def fake_save(modal=False):
            asm.write_text(win._editor.text(), encoding='utf-8')
            return None

        def fake_load(path):
            win._editor.setText(Path(path).read_text(encoding='utf-8'))

        win.save_document = fake_save
        win._load_file = fake_load
        win._insert_new_part()
        assert 'part = Part(' in win._editor.text()
        assert "cover_1 = assy.insert('cover.kenforma'" in asm.read_text(
            encoding='utf-8')
        win._editor.setText(asm.read_text(encoding='utf-8'))
        win._editor.undo()
        assert "cover_1 = assy.insert('cover.kenforma'" in win._editor.text()
        assert dest.is_file()
    finally:
        closing(win, destroy=True)


def test_new_part_datum_routes_through_real_panel(qapp, tmp_path):
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import closing

    asm = tmp_path / 'stack.kenforma'
    dest = tmp_path / 'cover.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    win = KenformaMainWindow()
    try:
        win._file_path = asm
        win._editor.setText(ASSEMBLY)
        win._last_run_source = ASSEMBLY
        win._selected_instance_name = 'housing_1'
        panel = InsertNewPartPanel(
            win, assembly_path=str(asm),
            default_name='cover', default_path=str(dest))
        win._new_part_panel = panel
        win._new_part_picking = True
        win._on_sketch_datum_picked('XY')
        slot = panel.slot()
        assert slot is not None
        assert slot.kind == 'plane'
        assert slot.stable_id == 'XY_plane'
        assert slot.instance == 'housing_1'
        assert win._new_part_picking is False
        panel.close()
    finally:
        closing(win, destroy=True)


def test_new_part_picking_resets_on_pick_ok_and_esc(qapp, tmp_path):
    from PyQt6.QtCore import QEvent
    from PyQt6.QtGui import QKeyEvent

    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import closing

    asm = tmp_path / 'stack.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    win = KenformaMainWindow()
    try:
        win._file_path = asm
        win._editor.setText(ASSEMBLY)
        win._last_run_source = ASSEMBLY
        win._selected_instance_name = 'housing_1'
        win._run_now = lambda: None
        win._load_file = lambda path: None
        win.save_document = lambda modal=False: None
        # Auto off: panel.accept() commits and would prompt. Cancel
        # keeps the assembly so the pick/Esc assertions stay on it.
        win._confirm_discard = lambda: False
        win._insert_new_part()
        panel = win._new_part_panel
        assert isinstance(panel, InsertNewPartPanel)

        win._begin_new_part_pick()
        assert win._new_part_picking is True
        win._on_sketch_datum_picked('XY')
        assert win._new_part_picking is False
        assert panel.slot() is not None
        assert panel.slot().stable_id == 'XY_plane'

        win._begin_new_part_pick()
        assert win._new_part_picking is True
        win.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier))
        assert win._new_part_picking is False

        win._begin_new_part_pick()
        assert win._new_part_picking is True
        panel.accept()
        assert win._new_part_picking is False
        panel.close()
    finally:
        closing(win, destroy=True)


def test_new_part_panel_cancel_and_esc_reset_picking(qapp, tmp_path):
    """Cancel and Esc on the real panel clear an armed pick."""
    from PyQt6.QtCore import QEvent
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtWidgets import QDialogButtonBox

    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import closing

    asm = tmp_path / 'stack.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    win = KenformaMainWindow()
    try:
        win._file_path = asm
        win._editor.setText(ASSEMBLY)
        win._last_run_source = ASSEMBLY
        win._run_now = lambda: None
        win._load_file = lambda path: None
        win.save_document = lambda modal=False: None

        win._insert_new_part()
        panel = win._new_part_panel
        assert isinstance(panel, InsertNewPartPanel)
        win._begin_new_part_pick()
        assert win._new_part_picking is True
        cancel = panel._buttons.button(QDialogButtonBox.StandardButton.Cancel)
        assert cancel is not None
        cancel.click()
        assert win._new_part_picking is False

        win._insert_new_part()
        panel = win._new_part_panel
        assert isinstance(panel, InsertNewPartPanel)
        win._begin_new_part_pick()
        assert win._new_part_picking is True
        panel.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier))
        QApplication.processEvents()
        assert win._new_part_picking is False
    finally:
        closing(win, destroy=True)


def test_window_insert_first_origin_snap_writes_coincident(qapp, tmp_path):
    """Snap on → Insert new part → first origin snap through the window.

    Adds the drive-through #2988 asked for next to the source-level
    ``test_insert_first_origin_snap_writes_coincident``. The coincident
    is kept and the status bar is not an error.
    """
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.settings import app_settings
    from kenforma.ui.sketch_constraint import OverlayLine, overlay_entities
    from kenforma.ui.sketch_draw import SketchStroke
    from kenforma.ui.sketch_entity_feedback import DEFAULT_PX_PER_M
    from kenforma.ui.sketch_on_plane import SketchOnPlane
    from kenforma.ui.sketch_snap import (
        KIND_ENDPOINT, KIND_ORIGIN, KIND_POINT, SKETCH_SNAP_SETTING,
        SnapTarget, snap_target_at,
    )
    from ._ui_window import closing

    asm = tmp_path / 'stack.kenforma'
    dest = tmp_path / 'cover.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    app_settings().setValue(SKETCH_SNAP_SETTING, True)
    win = KenformaMainWindow()
    try:
        win._file_path = asm
        win._editor.setText(ASSEMBLY)
        win._last_run_source = ASSEMBLY
        slot = HostSlot('housing_1', 'Boss1.top', 'face')
        win._ask_new_part_plan = lambda: NewPartPlan(
            name='cover', path=str(dest), slot=slot, instance='cover_1')
        win._auto_run_cb.setChecked(True)
        win._run_now = lambda: None
        win._viewport.note_dof_stroke = lambda: None
        win._viewport.note_dof_constraint = lambda: None

        def fake_save(modal=False):
            asm.write_text(win._editor.text(), encoding='utf-8')
            return None

        def fake_load(path):
            win._file_path = Path(path)
            win._editor.setText(Path(path).read_text(encoding='utf-8'))

        win.save_document = fake_save
        win._load_file = fake_load
        win._insert_new_part()
        assert dest.is_file()
        assert 'part = Part(' in win._editor.text()

        win._new_part_slot_frame = sketch_plane_frame('XY')
        win._place_new_part_sketch('cover_1', slot)
        placed = win._viewport.sketch_plane
        assert isinstance(placed, SketchOnPlane)
        assert placed.context_slot == 'sketch_plane'
        assert placed.kind == 'face'
        win._toggle_sketch_snap(True)
        assert win._viewport.sketch_snap is True
        parent_after_insert = asm.read_text(encoding='utf-8')
        statuses = []
        label = win._statusbar._msg_label
        real_set_text = label.setText

        def capture_status(text):
            statuses.append(text)
            return real_set_text(text)

        label.setText = capture_status

        origin = SnapTarget(kind=KIND_ORIGIN, uv=(0.0, 0.0))
        viewport = win._viewport
        viewport._snap_skip_start = False
        viewport._snap_skip_end = False
        viewport._snap_start_target = origin
        viewport._snap_end_target = None
        viewport.sketchDrawn.emit(
            SketchStroke('line', (0.0, 0.0), (0.03, 0.02)))
        QApplication.processEvents()
        text = win._editor.text()
        status = win._statusbar._msg_label.text()
        assert 'sk.constrain(sk.coincident(' in text
        assert 'sk.origin)' in text
        assert (
            "part.plane_from_face(context['sketch_plane'], "
            "name='sketch_plane')"
        ) in text
        assert "name 'context' is not defined" not in status
        assert not status.startswith('✗')
        assert 'def sketch_2' not in text

        entities = overlay_entities(text, placed)
        assert not hasattr(entities, 'message'), entities
        line = next(
            item for item in entities if isinstance(item, OverlayLine))
        target = snap_target_at(
            line.end_uv, entities, px_per_m=DEFAULT_PX_PER_M)
        assert target is not None
        assert target.kind in (KIND_ENDPOINT, KIND_POINT)
        viewport.set_overlay_lines(entities)
        viewport._snap_start_target = target
        viewport._snap_end_target = None
        viewport.sketchDrawn.emit(
            SketchStroke('line', line.end_uv, (0.05, 0.03)))
        QApplication.processEvents()
        second = win._editor.text()
        second_status = win._statusbar._msg_label.text()
        assert 'def sketch_2' not in second
        assert second.count('def sketch(') == 1
        assert f'sk.line({line.end_name}, ' in second
        assert "name 'context' is not defined" not in second_status
        assert not second_status.startswith('✗')
        assert not any(
            (seen or '').startswith('✗')
            or "name 'context' is not defined" in (seen or '')
            for seen in statuses)
        assert asm.read_text(encoding='utf-8') == parent_after_insert
    finally:
        closing(win, destroy=True)


def test_standalone_refusal_appears_once_in_error_panel(qapp):
    from kenforma.ui.error_panel import ErrorPanel

    sentence = (
        'This part was authored in an assembly. '
        'Open the assembly to rebuild it.'
    )

    class Result:
        success = False
        warnings = ()
        errors = [sentence]
        exception = None

    panel = ErrorPanel()
    panel.show_result(Result())
    title = panel._title.text()
    body = panel._body.toPlainText()
    assert title == 'Error'
    assert body == sentence
    assert title.count(sentence) == 0
    assert body.count(sentence) == 1
    panel.close()
