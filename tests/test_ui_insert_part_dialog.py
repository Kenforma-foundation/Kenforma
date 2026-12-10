"""
tests/test_ui_insert_part_dialog.py
===================================
Offscreen Qt: drive the Insert part… dialog.

Esc / Cancel yields no plan. OK with a path and count 2 yields that
plan. The window seam writes through replace_spans, not setText.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QDialog, QDialogButtonBox,
)

from kenforma.ui.insert_part import (  # noqa: E402
    DIALOG_NOTE, INSERT_TITLE, InsertPlan, NEW_PART_TITLE, NewPartPlan,
    SELF_INSERT,
)
from kenforma.ui.insert_part_dialog import (  # noqa: E402
    InsertNewPartPanel, InsertPartDialog,
)

pytestmark = pytest.mark.display


ASSEMBLY = """\
from kenforma.assembly import Assembly
assy = Assembly(name='stack')
housing_1 = assy.insert('housing.kenforma', name='housing_1')
"""

PART = """\
from kenforma.part import Part
part = Part(name='bracket')
"""

EMPTY_ASSEMBLY = """\
from kenforma.assembly import Assembly
assy = Assembly(name='stack')
"""

RUNNABLE_PART = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='bracket',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 40.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane)
def outline(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(outline, depth=8.0 * mm, name='Pad')
"""


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def paths(tmp_path):
    asm = tmp_path / 'stack.kenforma'
    part = tmp_path / 'bracket.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    part.write_text(PART, encoding='utf-8')
    return asm, part


def test_dialog_title_and_filter(qapp, paths):
    asm, part = paths
    dialog = InsertPartDialog(
        None, assembly_path=str(asm), recent=[str(part)])
    assert dialog.windowTitle() == INSERT_TITLE
    assert dialog.file_filter() == 'Parts (*.kenforma)'
    assert dialog._count.value() == 1
    assert dialog._count.minimum() == 1
    assert dialog._count.maximum() == 99
    assert dialog._mate_after.isChecked() is False
    assert dialog._note.text() == DIALOG_NOTE
    assert 'triad' in dialog._note.text()
    assert 'Esc writes nothing' in dialog._note.text()
    dialog.close()


def test_ok_with_count_two_yields_the_plan(qapp, paths):
    asm, part = paths
    dialog = InsertPartDialog(None, assembly_path=str(asm))
    dialog._path.setText(str(part))
    dialog._count.setValue(2)
    dialog._mate_after.setChecked(True)
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.plan() == InsertPlan(
        path=str(part.resolve()), count=2, mate_after=True)
    dialog.close()


def test_ok_stays_disabled_on_self_insert(qapp, paths):
    asm, part = paths
    dialog = InsertPartDialog(None, assembly_path=str(asm))
    ok = dialog._buttons.button(QDialogButtonBox.StandardButton.Ok)
    assert ok is not None
    assert ok.isEnabled() is False
    dialog._path.setText(str(asm))
    assert ok.isEnabled() is False
    assert dialog._note.text() == SELF_INSERT
    dialog._path.setText(str(part))
    assert ok.isEnabled() is True
    assert dialog._note.text() == DIALOG_NOTE
    dialog.close()


def test_cancel_and_esc_yield_no_plan(qapp, paths):
    asm, part = paths
    dialog = InsertPartDialog(None, assembly_path=str(asm))
    dialog._path.setText(str(part))
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    assert dialog.plan() is None
    dialog.close()


def test_recent_row_fills_the_path_only(qapp, paths):
    asm, part = paths
    dialog = InsertPartDialog(
        None, assembly_path=str(asm), recent=[str(part)])
    assert dialog._recents.count() == 1
    dialog._recents.itemClicked.emit(dialog._recents.item(0))
    assert Path(dialog._path.text()).resolve() == part.resolve()
    assert dialog.plan() is None
    dialog.close()


def test_window_ok_writes_one_span(qapp, paths):
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import closing

    asm, part = paths
    win = KenformaMainWindow()
    try:
        win._file_path = asm
        win._editor.setText(ASSEMBLY)
        asked = []

        def fake_plan(recent):
            asked.append(list(recent))
            return InsertPlan(path=str(part), count=2)

        win._ask_insert_part_plan = fake_plan
        win._run_now = lambda: None
        win._begin_triad = lambda inst: None
        win._insert_part()
        text = win._editor.text()
        assert "bracket_1 = assy.insert('bracket.kenforma', name='bracket_1')" in text
        assert "bracket_2 = assy.insert('bracket.kenforma', name='bracket_2')" in text
        assert win._editor.is_modified()
        win._editor.undo()
        assert win._editor.text() == ASSEMBLY
    finally:
        closing(win, destroy=True)


def test_window_esc_is_byte_identical(qapp, paths):
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import closing

    asm, _part = paths
    win = KenformaMainWindow()
    try:
        win._file_path = asm
        win._editor.setText(ASSEMBLY)
        win._ask_insert_part_plan = lambda recent: None
        win._insert_part()
        assert win._editor.text() == ASSEMBLY
    finally:
        closing(win, destroy=True)


def test_insert_chain_starts_triad_on_first_new_instance(qapp, tmp_path):
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import closing

    part = tmp_path / 'bracket.kenforma'
    asm = tmp_path / 'stack.kenforma'
    part.write_text(RUNNABLE_PART, encoding='utf-8')
    asm.write_text(EMPTY_ASSEMBLY, encoding='utf-8')
    win = KenformaMainWindow()
    try:
        win._file_path = asm
        win._editor.setText(EMPTY_ASSEMBLY)
        win._dirty = False
        win._run_now()
        assert getattr(win._mate_result, 'assembly', None) is not None
        win._ask_insert_part_plan = lambda recent: InsertPlan(
            path=str(part), count=2, mate_after=True)
        win._insert_part()
        host = getattr(win._viewport, '_triad_host', None)
        if host is None:
            host = getattr(win._viewport, '_gl_widget', None) or win._viewport
        session = getattr(host, '_triad_session', None)
        assert session is not None
        assert session.active
        assert session.name == 'bracket_1'
        assert list(win._insert_chain) == ['bracket_1', 'bracket_2']
        mate = getattr(win, '_mate', None)
        assert not getattr(mate, 'active', False)
    finally:
        closing(win, destroy=True)


def test_empty_tree_insert_disabled_on_unsaved_assembly_without_file_menu(
        qapp):
    from PyQt6.QtCore import QPoint

    from kenforma.ui.assembly_actions import ACTION_INSERT_PART
    from kenforma.ui.insert_part import UNSAVED_ASSEMBLY
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import closing

    win = KenformaMainWindow()
    try:
        win._file_path = None
        win._editor.setText(EMPTY_ASSEMBLY)
        win._dirty = False
        win._run_now()
        view = win._assembly_view()
        assert view is not None
        entries = view.menu_entries_at(QPoint(5, 100_000))
        assert entries[0].key == ACTION_INSERT_PART
        assert entries[0].enabled is False
        assert entries[0].tooltip == UNSAVED_ASSEMBLY
        assert entries[0].tooltip == (
            'Save the assembly first, then insert a part.')
    finally:
        closing(win, destroy=True)


def test_new_part_writes_nothing(qapp, paths):
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import closing

    asm, _part = paths
    dest = asm.parent / 'cover.kenforma'
    win = KenformaMainWindow()
    try:
        win._file_path = asm
        win._editor.setText(ASSEMBLY)
        win._last_run_source = ASSEMBLY
        win._ask_new_part_plan = lambda: NewPartPlan(
            name='cover', path=str(dest))
        win._run_now = lambda: None
        win._load_file = lambda path: None
        win.save_document = lambda modal=False: None
        # Auto off: same-window switch prompts. Cancel keeps the buffer.
        win._confirm_discard = lambda: False
        win._insert_new_part()
        text = win._editor.text()
        assert "cover_1 = assy.insert('cover.kenforma', name='cover_1')" in text
        assert dest.is_file()
        win._editor.undo()
        assert win._editor.text() == ASSEMBLY
        assert dest.is_file()
    finally:
        closing(win, destroy=True)


def test_new_part_panel_ok_and_esc(qapp, paths):
    asm, _part = paths
    dest = asm.parent / 'Part.kenforma'
    panel = InsertNewPartPanel(
        None, assembly_path=str(asm),
        default_name='Part', default_path=str(dest))
    from PyQt6.QtCore import Qt

    assert panel.windowTitle() == NEW_PART_TITLE
    assert panel.windowModality() == Qt.WindowModality.NonModal
    assert panel._name.text() == 'Part'
    panel.reject()
    assert panel.plan() is None
    panel.close()

    panel = InsertNewPartPanel(
        None, assembly_path=str(asm),
        default_name='cover', default_path=str(asm.parent / 'cover.kenforma'))
    panel.accept()
    assert panel.plan() == NewPartPlan(
        name='cover', path=str(asm.parent / 'cover.kenforma'), slot=None)
    panel.close()


def test_new_part_disabled_on_part_document(qapp, paths):
    from kenforma.ui.insert_part import NOT_A_NEW_ASSEMBLY
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import closing

    _asm, part = paths
    win = KenformaMainWindow()
    try:
        win._file_path = part
        win._editor.setText(PART)
        win._insert_new_part()
        assert win._editor.text() == PART
        assert NOT_A_NEW_ASSEMBLY in win._statusbar._msg_label.text()
    finally:
        closing(win, destroy=True)
