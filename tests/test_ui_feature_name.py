"""
tests/test_ui_feature_name.py
=============================
Interactive feature rename and create. Display tier, offscreen.

A duplicate is refused in the tree editor and in a place dialog.
The Part, the editor buffer, and both undo stacks stay as they
were. Renaming a feature to its own name does nothing. A unique
name is written. A part that already contains two features with
one name still loads, and each of those rows can be given its
own name.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QEvent, Qt  # noqa: E402
from PyQt6.QtGui import QFocusEvent, QKeyEvent  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.part import Part  # noqa: E402
from kenforma.ui.chamfer_dialog import ChamferDialog  # noqa: E402
from kenforma.ui.draft_dialog import DraftDialog  # noqa: E402
from kenforma.ui.feature_tree import FeatureTreePanel  # noqa: E402
from kenforma.ui.fillet_dialog import FilletDialog  # noqa: E402
from kenforma.ui.hole_dialog import HoleDialog  # noqa: E402
from kenforma.ui.hole_place import HolePlacement  # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from kenforma.ui.shell_dialog import ShellDialog  # noqa: E402
from kenforma.units import UnitSystem, degree, inch  # noqa: E402
from ._ui_window import closing  # noqa: E402

pytestmark = pytest.mark.display


SQUARE = [(0, 0), (1, 0), (1, 1), (0, 1)]

SOURCE = (
    "from kenforma.units import mm\n"
    "from kenforma.part import Part\n"
    "\n"
    "part = Part(name='plate')\n"
    "part.extrude(profile, depth=8.0 * mm, name='Rib1')\n"
    "part.extrude(profile, depth=4.0 * mm, name='Boss1')\n"
)


def _focus_out(widget, reason=Qt.FocusReason.MouseFocusReason) -> None:
    """Deliver the focus-out the editor commits or cancels on.

    Offscreen ``clearFocus`` does not always deliver it.
    """
    QApplication.sendEvent(
        widget, QFocusEvent(QEvent.Type.FocusOut, reason))


def _key_press(widget, key, *, autorepeat: bool = False) -> None:
    QApplication.sendEvent(
        widget,
        QKeyEvent(
            QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier,
            '', autorepeat, 1))


def _part(*solids):
    part = Part(units=UnitSystem(length=inch, angle=degree), name='plate')

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        sk.polyline([(x * inch, y * inch) for x, y in SQUARE])
        return sk

    sketch = profile()
    for name in solids:
        part.extrude(sketch, depth=0.5 * inch, name=name)
    return part


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    widget = FeatureTreePanel()
    widget.show()
    yield widget
    widget.deleteLater()


@pytest.fixture
def window(qapp):
    win = KenformaMainWindow()
    yield win
    closing(win, destroy=True)


class TestRenameInTheTree:

    def test_a_duplicate_stays_in_the_editor_and_the_model(self, panel):
        part = _part('Rib1', 'Boss1')
        names = [f.name for f in part.features]
        undo = len(part._undo_stack)
        panel.load_part(part)
        emitted = []
        panel.feature_rename_requested.connect(lambda *args: emitted.append(args))

        assert panel.begin_rename('Rib1')
        assert panel._rename_edit.selectedText() == 'Rib1'
        panel._rename_edit.setText('Boss1')
        assert panel.commit_rename() is False

        assert panel.rename_editor_open()
        assert panel.rename_message() == (
            "A feature named 'Boss1' already exists in this part.")
        assert panel._rename_edit.selectedText() == 'Boss1'
        assert emitted == []
        assert [f.name for f in part.features] == names
        assert len(part._undo_stack) == undo
        assert panel.chrome_undo.can_undo is False

    def test_the_current_name_is_a_no_op(self, panel):
        part = _part('Rib1', 'Boss1')
        panel.load_part(part)
        emitted = []
        panel.feature_rename_requested.connect(lambda *args: emitted.append(args))
        panel.begin_rename('Rib1')
        panel._rename_edit.setText('Rib1')
        assert panel.commit_rename() is True
        assert panel.rename_editor_open() is False
        assert emitted == []
        assert panel.rename_message() == ''

    def test_a_blank_name_stays_open(self, panel):
        part = _part('Rib1', 'Boss1')
        panel.load_part(part)
        panel.begin_rename('Rib1')
        panel._rename_edit.setText('   ')
        assert panel.commit_rename() is False
        assert panel.rename_editor_open()
        assert panel.rename_message() == 'A feature name cannot be empty.'

    def test_a_unique_name_is_offered_to_the_window(self, panel):
        part = _part('Rib1', 'Boss1')
        names = [f.name for f in part.features]
        undo = len(part._undo_stack)
        panel.load_part(part)
        emitted = []
        panel.feature_rename_requested.connect(lambda *args: emitted.append(args))
        panel.begin_rename('Boss1')
        panel._rename_edit.setText('Slot1')
        assert panel.commit_rename() is True
        assert emitted == [('Boss1', 'Slot1', 0)]
        assert [f.name for f in part.features] == names
        assert len(part._undo_stack) == undo
        assert panel.chrome_undo.can_undo is False

    def test_a_different_case_is_a_different_name(self, panel):
        part = _part('Rib1', 'Boss1')
        panel.load_part(part)
        emitted = []
        panel.feature_rename_requested.connect(lambda *args: emitted.append(args))
        panel.begin_rename('Rib1')
        panel._rename_edit.setText('rib1')
        assert panel.commit_rename() is True
        assert emitted == [('Rib1', 'rib1', 0)]

    def test_the_context_menu_offers_rename_under_edit(self, panel):
        part = _part('Rib1', 'Boss1')
        panel.load_part(part)
        _item, feature = next(
            (item, found) for item, found in panel._feature_rows()
            if found.name == 'Boss1')
        keys = [key for key, _label in panel._context_actions(feature)]
        assert keys[0] == 'edit'
        assert keys[1] == 'suppress'
        assert keys[2] == 'rename'
        assert 'Boss1' in dict(panel._context_actions(feature))['rename']

    @pytest.mark.xdist_group('real_display_focus')
    def test_return_emits_one_rename(self, panel):
        part = _part('Rib1', 'Boss1')
        panel.load_part(part)
        emitted = []
        panel.feature_rename_requested.connect(lambda *args: emitted.append(args))
        panel.begin_rename('Rib1')
        panel._rename_edit.setText('Slot1')
        QTest.keyClick(panel._rename_edit, Qt.Key.Key_Return)
        assert emitted == [('Rib1', 'Slot1', 0)]
        assert panel.rename_editor_open() is False

    def test_focus_out_commits_a_unique_name(self, panel):
        part = _part('Rib1', 'Boss1')
        panel.load_part(part)
        emitted = []
        panel.feature_rename_requested.connect(lambda *args: emitted.append(args))
        panel.begin_rename('Boss1')
        panel._rename_edit.setText('Slot1')
        _focus_out(panel._rename_edit)
        assert emitted == [('Boss1', 'Slot1', 0)]
        assert panel.rename_editor_open() is False

    def test_focus_out_cancels_a_duplicate(self, panel):
        part = _part('Rib1', 'Boss1')
        names = [f.name for f in part.features]
        panel.load_part(part)
        emitted = []
        panel.feature_rename_requested.connect(lambda *args: emitted.append(args))
        panel.begin_rename('Rib1')
        panel._rename_edit.setText('Boss1')
        _focus_out(panel._rename_edit)
        assert emitted == []
        assert panel.rename_editor_open() is False
        assert [f.name for f in part.features] == names

    def test_auto_repeat_backspace_deletes_and_return_renames_once(self, panel):
        part = _part('Rib1', 'Boss1')
        panel.load_part(part)
        emitted = []
        panel.feature_rename_requested.connect(lambda *args: emitted.append(args))
        panel.begin_rename('Rib1')
        edit = panel._rename_edit
        edit.setText('SlotName')
        edit.deselect()
        edit.setCursorPosition(len(edit.text()))
        for _ in range(4):
            _key_press(edit, Qt.Key.Key_Backspace, autorepeat=True)
        assert edit.text() == 'Slot'
        for _ in range(3):
            _key_press(edit, Qt.Key.Key_Return, autorepeat=True)
        assert emitted == []
        assert panel.rename_editor_open()
        _key_press(edit, Qt.Key.Key_Return, autorepeat=False)
        assert emitted == [('Rib1', 'Slot', 0)]
        assert panel.rename_editor_open() is False

    def test_a_popup_does_not_end_the_rename(self, panel):
        part = _part('Rib1', 'Boss1')
        panel.load_part(part)
        emitted = []
        panel.feature_rename_requested.connect(lambda *args: emitted.append(args))
        panel.begin_rename('Rib1')
        panel._rename_edit.setText('Slot1')
        _focus_out(panel._rename_edit, Qt.FocusReason.PopupFocusReason)
        assert emitted == []
        assert panel.rename_editor_open()
        assert panel._rename_edit.text() == 'Slot1'


class TestAFileWithDuplicatesStillOpens:

    def test_both_rows_load_and_each_can_be_renamed(self, panel):
        part = _part('Rib1', 'Rib1')
        panel.load_part(part)
        ribs = [f for f in part.features if f.name == 'Rib1']
        assert len(ribs) == 2
        assert panel.rename_message() == ''
        assert panel.rename_editor_open() is False

        emitted = []
        panel.feature_rename_requested.connect(lambda *args: emitted.append(args))

        assert panel.begin_rename('Rib1', feature=ribs[0])
        panel._rename_edit.setText('Left')
        assert panel.commit_rename() is True

        assert panel.begin_rename('Rib1', feature=ribs[1])
        panel._rename_edit.setText('Right')
        assert panel.commit_rename() is True

        assert emitted == [('Rib1', 'Left', 0), ('Rib1', 'Right', 1)]
        assert [f.name for f in ribs] == ['Rib1', 'Rib1']


class TestTheCreateDialog:

    def test_a_duplicate_keeps_the_dialog_open(self, qapp):
        dialog = HoleDialog(None, face='Slab.top', taken_names=('Rib1', 'Boss1'))
        dialog.show()
        dialog._name_field.edit.setText('Rib1')
        assert dialog._name_field._ok.isEnabled() is False
        dialog.accept()
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert dialog._name_field.note.text() == (
            "A feature named 'Rib1' already exists in this part.")
        assert dialog._name_field.edit.selectedText() == 'Rib1'
        dialog.deleteLater()

    def test_a_blank_name_is_the_kernel_auto_name(self, qapp):
        dialog = HoleDialog(None, face='Slab.top', taken_names=('Rib1',))
        dialog.accept()
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.placement().name == ''
        dialog.deleteLater()

    def test_whitespace_is_refused(self, qapp):
        dialog = HoleDialog(None, face='Slab.top', taken_names=('Rib1',))
        dialog.show()
        dialog._name_field.edit.setText('   ')
        dialog.accept()
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert dialog._name_field.note.text() == (
            'A feature name cannot be empty.')
        assert dialog._name_field.edit.selectedText() == '   '
        dialog.deleteLater()

    def test_a_unique_name_is_accepted(self, qapp):
        dialog = HoleDialog(None, face='Slab.top', taken_names=('Rib1',))
        dialog._name_field.edit.setText('Slot1')
        assert dialog._name_field._ok.isEnabled() is True
        dialog.accept()
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.placement().name == 'Slot1'
        dialog.deleteLater()

    def test_edit_dialogs_do_not_grow_a_name_field(self, qapp):
        dialog = HoleDialog(None, face='Slab.top', title='Edit Rib1')
        assert dialog._name_field is None
        dialog.deleteLater()

    def test_the_other_place_dialogs_refuse_the_same_way(self, qapp):
        dialogs = [
            FilletDialog(None, unit='mm', radius=2.0, taken_names=('Rib1',)),
            ChamferDialog(None, unit='mm', distance=1.0, taken_names=('Rib1',)),
            DraftDialog(None, unit='degree', angle=2.0, taken_names=('Rib1',)),
            ShellDialog(None, unit='mm', thickness=2.0, taken_names=('Rib1',)),
        ]
        for dialog in dialogs:
            dialog.show()
            dialog._name_field.edit.setText('Rib1')
            assert dialog._name_field._ok.isEnabled() is False
            assert dialog._name_field.note.text() == (
                "A feature named 'Rib1' already exists in this part.")
            dialog.deleteLater()


def _arm(window, part):
    window._editor.setText(SOURCE)
    window._last_part = part
    window._mate_result = SimpleNamespace(assembly=None)
    window._face_is_sectionable = lambda _ident: True
    window._run_now = lambda: setattr(window, '_reran', True)
    window._reran = False


class TestTheWindowDoesNotWriteARefusal:

    def test_rename_to_a_duplicate_leaves_the_buffer(self, window):
        part = _part('Rib1', 'Boss1')
        names = [f.name for f in part.features]
        undo = len(part._undo_stack)
        _arm(window, part)
        assert window._rename_feature('Rib1', 'Boss1', 0) is False
        assert window._editor.text() == SOURCE
        assert window._reran is False
        assert "A feature named 'Boss1' already exists in this part." in (
            window._statusbar._msg_label.text())
        assert [f.name for f in part.features] == names
        assert len(part._undo_stack) == undo

    def test_rename_to_the_same_name_does_not_run(self, window):
        part = _part('Rib1', 'Boss1')
        _arm(window, part)
        assert window._rename_feature('Rib1', 'Rib1', 0) is False
        assert window._editor.text() == SOURCE
        assert window._reran is False

    def test_rename_to_a_unique_name_rewrites_the_buffer(self, window):
        part = _part('Rib1', 'Boss1')
        names = [f.name for f in part.features]
        undo = len(part._undo_stack)
        _arm(window, part)
        assert window._rename_feature('Rib1', 'Slot1', 0) is True
        text = window._editor.text()
        assert "name='Slot1'" in text
        assert "name='Rib1'" not in text
        assert window._reran is True
        assert window._selected_feature_name == 'Slot1'
        assert [f.name for f in part.features] == names
        assert len(part._undo_stack) == undo

    def test_create_refuses_a_duplicate_name(self, window):
        part = _part('Rib1', 'Boss1')
        names = [f.name for f in part.features]
        undo = len(part._undo_stack)
        _arm(window, part)
        window._ask_hole_placement = lambda ident: HolePlacement(
            face=ident, name='Rib1')
        window._place_hole_on_face('Slab.top')
        assert window._editor.text() == SOURCE
        assert window._reran is False
        assert "A feature named 'Rib1' already exists in this part." in (
            window._statusbar._msg_label.text())
        assert [f.name for f in part.features] == names
        assert len(part._undo_stack) == undo

    def test_create_with_a_blank_name_still_writes(self, window):
        part = _part('Rib1', 'Boss1')
        _arm(window, part)
        window._ask_hole_placement = lambda ident: HolePlacement(
            face=ident, name='')
        window._place_hole_on_face('Slab.top')
        assert 'part.hole(' in window._editor.text()
        assert 'name=' not in window._editor.text().split('part.hole(')[1]
        assert window._reran is True

    def test_rename_is_on_the_features_menu(self, window):
        labels = []
        for action in window.menuBar().actions():
            if action.text().replace('&', '') == 'Features':
                labels = [a.text().replace('&', '') for a in action.menu().actions()]
        assert 'Rename Feature…' in labels
        assert labels.index('Edit Feature…') < labels.index('Rename Feature…')
