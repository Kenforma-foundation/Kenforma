"""DxfImportDialog and File / tree / canvas Import DXF. Display-marked."""
from __future__ import annotations

import ezdxf
import pytest

from ._qt import require_editor_qt
from ._ui_window import closing, focus_for_keys, present_active

require_editor_qt()

from PyQt6.QtCore import QPoint, QSettings, Qt                          # noqa: E402
from PyQt6.QtGui import QContextMenuEvent                               # noqa: E402
from PyQt6.QtTest import QTest                                          # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QMenu  # noqa: E402

from kenforma.part import Material, Part                                # noqa: E402
from kenforma.units import UnitSystem                                   # noqa: E402
from kenforma.ui.context_menu import KEY_SKETCH_IMPORT_DXF              # noqa: E402
from kenforma.ui.dxf_import_dialog import (                             # noqa: E402
    BTN_ALL, BTN_NONE, DxfImportDialog, LABEL_PICK, LABEL_POSITION,
    LABEL_TARGET,
)
from kenforma.ui.dxf_import_source import (                             # noqa: E402
    NEED_A_FACE, NEEDS_SKETCH, POS_CENTRE, POS_ORIGIN, POS_PICK,
    TARGET_NEW_FACE, TARGET_NEW_XY, TARGET_NEW_XZ, TARGET_NEW_YZ,
    used_by_feature_sentence,
)
from kenforma.ui.mainwindow import KenformaMainWindow                   # noqa: E402
from kenforma.ui.sketch_on_plane import place_on_standard               # noqa: E402

pytestmark = pytest.mark.display

PART = (
    "from kenforma.units import mm, degree\n"
    "from kenforma.part import Part\n"
    "part = Part(name='plate')\n"
    "@part.sketch(part.XY_plane)\n"
    "def profile(sk):\n"
    "    return sk\n"
)
TWO = (
    PART
    + "@part.sketch(part.XZ_plane)\n"
    "def second(sk):\n"
    "    return sk\n"
)
NO_SKETCH = "from kenforma.part import Part\npart = Part()\n"


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _ok(dialog):
    return dialog._buttons.button(QDialogButtonBox.StandardButton.Ok)


def _cancel(dialog):
    return dialog._buttons.button(QDialogButtonBox.StandardButton.Cancel)


def _dxf(tmp_path, name, *, insunits=None, junk=False):
    path = tmp_path / name
    if junk:
        path.write_text('not a dxf', encoding='utf-8')
        return path
    doc = ezdxf.new('R12' if insunits is None else 'R2010')
    if insunits is not None:
        doc.header['$INSUNITS'] = insunits
    doc.modelspace().add_line((0, 0), (10, 0))
    doc.saveas(path)
    return path


def _status(window):
    return window._statusbar._msg_label.text()


def _clear_status(window):
    window._statusbar._msg_label.setText('')


def _two_part():
    part = Part(
        name='plate', units=UnitSystem('mm', 'degree'),
        material=Material.aluminum())

    @part.sketch(part.XY_plane)
    def profile(sk):
        return sk

    @part.sketch(part.XZ_plane)
    def second(sk):
        return sk

    profile()
    second()
    return part


def _undo_to(window, before):
    if window._viewport.sketch_plane is not None:
        window._viewport.clear_sketch_plane()
    window._refresh_undo_redo_actions()
    assert window._undo_action.isEnabled()
    window._undo_action.trigger()
    assert window._editor.text() == before


def _assert_only_second(text):
    profile_body, second_body = text.split('def profile(sk):', 1)[1].split(
        'def second(sk):', 1)
    assert 'sk.line(' not in profile_body
    assert 'sk.line(' in second_body


def _row_for(panel, name):
    for i in range(panel._tree.topLevelItemCount()):
        item = panel._tree.topLevelItem(i)
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data and data[0] == 'feature' and data[1].name == name:
            return item, data[1]
    raise AssertionError(f'no row for {name!r}')


def _tree_item_center(panel, name):
    item, _feature = _row_for(panel, name)
    panel.resize(280, 360)
    panel.show()
    panel._tree.show()
    QApplication.processEvents()
    rect = panel._tree.visualItemRect(item)
    x = (panel._tree.columnViewportPosition(1)
         + panel._tree.columnWidth(1) // 2)
    return item, QPoint(x, rect.center().y())


def test_unitless_ok_disabled_file_unit_none(qapp, tmp_path):
    unitless = DxfImportDialog()
    unitless._path.setText(str(_dxf(tmp_path, 'u.dxf')))
    assert unitless._units.currentIndex() == -1
    assert not _ok(unitless).isEnabled()
    unitless.accept()
    assert unitless.result() != QDialog.DialogCode.Accepted
    unitless._units.setCurrentText('Millimetres')
    assert _ok(unitless).isEnabled() and unitless.chosen_units() == 'mm'
    known = DxfImportDialog()
    known._path.setText(str(_dxf(tmp_path, 'mm.dxf', insunits=4)))
    assert known._units.itemText(0) == 'File unit (millimetres)'
    assert known.chosen_units() is None
    bad = DxfImportDialog()
    bad._path.setText(str(_dxf(tmp_path, 'bad.dxf', junk=True)))
    assert not _ok(bad).isEnabled() and bad._file_unit.text()
    bad._units.setCurrentText('Millimetres')
    assert not _ok(bad).isEnabled()
    for dlg in (unitless, known, bad):
        dlg.close()


def test_skip_summary_is_visible_on_the_dialog(qapp, tmp_path):
    path = _dxf(tmp_path, 'in.dxf', insunits=4)
    dialog = DxfImportDialog()
    dialog._path.setText(str(path))
    dialog.set_importer(lambda *_a: (
        dialog.set_skip_summary('Skipped: SPLINE 1') or True))
    dialog.accept()
    assert 'SPLINE 1' in dialog._summary.text()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert _ok(dialog).text() == 'Close'
    assert not _cancel(dialog).isEnabled()
    assert not dialog._browse_btn.isEnabled()
    dialog.close()


def test_both_actions_write_and_one_undo(qapp, tmp_path, monkeypatch):
    path = _dxf(tmp_path, 'in.dxf', insunits=4)
    mode = {'kind': 'ok', 'code': QDialog.DialogCode.Accepted}

    def fake_exec(self):
        if mode['kind'] == 'cancel':
            return QDialog.DialogCode.Rejected
        self._path.setText(str(path))
        QApplication.processEvents()
        self._units.setCurrentText('Millimetres')
        self.accept()
        assert _ok(self).text() == 'Close'
        assert not _cancel(self).isEnabled()
        assert not self._browse_btn.isEnabled()
        return mode['code']

    def _pick_import_dxf(self, *a, **k):
        for action in self.actions():
            if action.text() == 'Import DXF…':
                return action
        return None

    monkeypatch.setattr(DxfImportDialog, 'exec', fake_exec)
    store = QSettings(str(tmp_path / 'k.ini'), QSettings.Format.IniFormat)
    monkeypatch.setattr(KenformaMainWindow, '_settings', lambda self: store)
    window = KenformaMainWindow()
    try:
        window._run_now = lambda: None
        part = _two_part()
        window._last_part = part
        window._editor.setText(TWO)
        window._viewport._load_feature_tree(part)
        before = window._editor.text()

        tree = window._viewport._feature_tree_widget
        monkeypatch.setattr(QMenu, 'exec', _pick_import_dxf)
        _item, at = _tree_item_center(tree, 'second')
        QApplication.sendEvent(
            tree._tree.viewport(),
            QContextMenuEvent(
                QContextMenuEvent.Reason.Mouse, at,
                tree._tree.viewport().mapToGlobal(at)))
        if 'sk.line(' not in window._editor.text():
            tree._tree.customContextMenuRequested.emit(at)
        _assert_only_second(window._editor.text())
        _undo_to(window, before)

        window._viewport.dxf_import_requested.emit('second')
        _assert_only_second(window._editor.text())
        _undo_to(window, before)

        window._viewport.set_sketch_plane(place_on_standard('xz'))
        assert window._act_on_sketch_canvas(KEY_SKETCH_IMPORT_DXF) is True
        _assert_only_second(window._editor.text())
        _undo_to(window, before)

        window._viewport.clear_sketch_plane()
        window._selected_feature_name = 'profile'
        _clear_status(window)
        assert window._act_on_sketch_canvas(KEY_SKETCH_IMPORT_DXF) is True
        assert _status(window) == f'✗ {NEEDS_SKETCH}'
        assert window._editor.text() == before

        mode['code'] = QDialog.DialogCode.Rejected
        window._viewport.set_sketch_plane(place_on_standard('xz'))
        window._import_dxf_action.trigger()
        _assert_only_second(window._editor.text())
        _undo_to(window, before)
        mode['code'] = QDialog.DialogCode.Accepted
        window._viewport.set_sketch_plane(place_on_standard('xz'))
        window._import_dxf_action.trigger()
        _assert_only_second(window._editor.text())
        _undo_to(window, before)

        mode['kind'] = 'cancel'
        _clear_status(window)
        status_before = _status(window)
        window._import_dxf_action.trigger()
        assert window._editor.text() == before
        assert _status(window) == status_before
        mode['kind'] = 'ok'

        window._editor.setText(NO_SKETCH)
        window._last_part = None
        window._viewport.clear_sketch_plane()
        _clear_status(window)
        window._import_dxf_action.trigger()
        assert _status(window) == f'✗ {NEEDS_SKETCH}'
        _clear_status(window)
        window._on_dxf_import_requested('profile')
        assert _status(window) == f'✗ {NEEDS_SKETCH}'
        _clear_status(window)
        assert window._act_on_sketch_canvas(KEY_SKETCH_IMPORT_DXF) is True
        assert _status(window) == f'✗ {NEEDS_SKETCH}'
        assert window._editor.text() == NO_SKETCH
    finally:
        closing(window, destroy=True)


def _fake_dialog(monkeypatch, path, *, position=POS_ORIGIN):
    def fake_exec(self):
        self._path.setText(str(path))
        QApplication.processEvents()
        self._units.setCurrentText('Millimetres')
        if hasattr(self, '_position'):
            self._position.setCurrentText(position)
        self.accept()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(DxfImportDialog, 'exec', fake_exec)


def _undo_paths(window, qapp, focus_widget):
    present_active(window)
    focus_for_keys(window, focus_widget)
    window._refresh_undo_redo_actions()

    def _ctrl_z():
        QTest.keyClick(
            window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        qapp.processEvents()

    def _ctrl_shift_z():
        QTest.keyClick(
            window, Qt.Key.Key_Z,
            Qt.KeyboardModifier.ControlModifier
            | Qt.KeyboardModifier.ShiftModifier)
        qapp.processEvents()

    return (
        ('toolbar', lambda: window._undo_toolbar_action.trigger()),
        ('edit_menu', lambda: window._undo_action.trigger()),
        ('ctrl_z', _ctrl_z),
        ('ctrl_shift_z', _ctrl_shift_z),
    )


def test_dxf_import_then_viewport_ctrl_z_restores_the_buffer(
        qapp, tmp_path, monkeypatch):
    """Viewport Ctrl+Z shares the feature-write stack with Edit ▸ Undo."""
    path = _dxf(tmp_path, 'in.dxf', insunits=4)
    _fake_dialog(monkeypatch, path)
    store = QSettings(str(tmp_path / 'k.ini'), QSettings.Format.IniFormat)
    monkeypatch.setattr(KenformaMainWindow, '_settings', lambda self: store)
    window = KenformaMainWindow()
    try:
        window._run_now = lambda: None
        part = _two_part()
        window._last_part = part
        window._editor.setText(TWO)
        window._viewport._load_feature_tree(part)
        before = window._editor.text()
        window._viewport.set_sketch_plane(place_on_standard('xz'))
        window._import_dxf_action.trigger()
        assert 'sk.line(' in window._editor.text()
        window._viewport.clear_sketch_plane()
        monkeypatch.setattr(window, '_editor_is_focused', lambda: False)
        monkeypatch.setattr(window, '_chrome_is_focused', lambda: False)
        window._refresh_undo_redo_actions()
        window._undo_key_action.trigger()
        assert window._editor.text() == before
    finally:
        closing(window, destroy=True)


def test_two_sketch_file_import_opens_with_a_target(qapp, tmp_path, monkeypatch):
    path = _dxf(tmp_path, 'in.dxf', insunits=4)
    _fake_dialog(monkeypatch, path)
    store = QSettings(str(tmp_path / 'k.ini'), QSettings.Format.IniFormat)
    monkeypatch.setattr(KenformaMainWindow, '_settings', lambda self: store)
    window = KenformaMainWindow()
    try:
        window._run_now = lambda: None
        window._last_part = _two_part()
        window._editor.setText(TWO)
        window._viewport._load_feature_tree(window._last_part)
        window._viewport.clear_sketch_plane()
        window._selected_feature_name = ''
        _clear_status(window)
        before = window._editor.text()
        window._import_dxf_action.trigger()
        assert _status(window) != f'✗ {NEEDS_SKETCH}'
        assert window._editor.text() != before
        assert 'sk.line(' in window._editor.text()
    finally:
        closing(window, destroy=True)


def test_target_row_lists_sketches_and_new_planes(qapp):
    dialog = DxfImportDialog(
        sketches=('profile', 'second'), selected='second', length_unit='mm')
    labels = [dialog._target.itemText(i) for i in range(dialog._target.count())]
    assert labels == [
        'profile', 'second', TARGET_NEW_XY, TARGET_NEW_XZ, TARGET_NEW_YZ,
        TARGET_NEW_FACE]
    assert TARGET_NEW_XZ == 'New sketch on XZ'
    assert TARGET_NEW_YZ == 'New sketch on YZ'
    assert dialog.chosen_target() == 'second'
    assert dialog._form.labelForField(dialog._target).text() == LABEL_TARGET
    assert dialog._form.labelForField(dialog._position).text() == LABEL_POSITION
    assert dialog._form.labelForField(dialog._pick_box).text() == LABEL_PICK
    assert LABEL_TARGET == 'Target'
    assert LABEL_POSITION == 'Position'
    assert LABEL_PICK == 'Pick point'
    assert dialog._all_btn.text() == BTN_ALL == 'All'
    assert dialog._none_btn.text() == BTN_NONE == 'None'
    assert dialog._pick_x.placeholderText() == 'X (mm)'
    assert dialog._pick_y.placeholderText() == 'Y (mm)'
    assert dialog._position.itemText(0) == POS_ORIGIN == 'DXF origin'
    assert dialog._position.itemText(1) == POS_CENTRE == 'Centre'
    assert dialog._position.itemText(2) == POS_PICK == 'Pick point'
    assert NEED_A_FACE == (
        'Select a face first — New sketch on face… needs one.')
    dialog.close()


def test_missing_file_uses_error_colour_and_the_file_name(qapp, tmp_path):
    dialog = DxfImportDialog()
    missing = tmp_path / 'gone.dxf'
    dialog._path.setText(str(missing))
    assert dialog._file_unit.text() == 'DXF file gone.dxf could not be found.'
    assert '#f38ba8' in dialog._file_unit.styleSheet()
    assert not _ok(dialog).isEnabled()
    dialog.close()


def test_used_by_feature_warning_is_the_literal_sentence(qapp, tmp_path, monkeypatch):
    from types import SimpleNamespace

    path = _dxf(tmp_path, 'in.dxf', insunits=4)
    seen = {}

    def fake_exec(self):
        seen['warning'] = self._used.text()
        self._path.setText(str(path))
        QApplication.processEvents()
        self._units.setCurrentText('Millimetres')
        self.reject()
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(DxfImportDialog, 'exec', fake_exec)
    store = QSettings(str(tmp_path / 'k.ini'), QSettings.Format.IniFormat)
    monkeypatch.setattr(KenformaMainWindow, '_settings', lambda self: store)
    window = KenformaMainWindow()
    try:
        window._run_now = lambda: None
        window._last_part = SimpleNamespace(features=(
            SimpleNamespace(
                kind='sketch', name='profile',
                params={'function': 'profile'}),
            SimpleNamespace(
                kind='extrude', name='Pad', params={'sketch': 'profile'}),
        ))
        window._editor.setText(PART)
        window._import_dxf(sketch_name='profile')
        assert seen['warning'] == used_by_feature_sentence('profile')
        assert seen['warning'] == (
            "Sketch 'profile' is used by a feature. "
            'Importing adds geometry to that profile.')
    finally:
        closing(window, destroy=True)


@pytest.mark.xdist_group('real_display_focus')
def test_window_undo_restores_canvas_and_tree_import(
        qapp, tmp_path, monkeypatch):
    path = _dxf(tmp_path, 'in.dxf', insunits=4)
    _fake_dialog(monkeypatch, path)
    store = QSettings(str(tmp_path / 'k.ini'), QSettings.Format.IniFormat)
    monkeypatch.setattr(KenformaMainWindow, '_settings', lambda self: store)
    window = KenformaMainWindow()
    try:
        window._run_now = lambda: None
        part = _two_part()
        window._last_part = part
        window._editor.setText(TWO)
        window._viewport._load_feature_tree(part)
        before = window._editor.text()

        window._viewport.set_sketch_plane(place_on_standard('xz'))
        gl = window._viewport
        toolbar, edit_menu, ctrl_z, ctrl_shift_z = _undo_paths(window, qapp, gl)
        for name, fire in (toolbar, edit_menu, ctrl_z):
            window._editor.setText(before)
            window._import_dxf(sketch_name='second', sitting_only=True)
            imported = window._editor.text()
            assert imported != before
            window._refresh_undo_redo_actions()
            assert window._undo_action.isEnabled() is True
            assert window._undo_toolbar_action.isEnabled() is True
            fire()
            QApplication.processEvents()
            assert window._editor.text() == before, name
        window._editor.setText(before)
        window._import_dxf(sketch_name='second', sitting_only=True)
        imported = window._editor.text()
        ctrl_z[1]()
        QApplication.processEvents()
        assert window._editor.text() == before
        ctrl_shift_z[1]()
        QApplication.processEvents()
        assert window._editor.text() == imported

        tree = window._viewport._feature_tree_widget
        window._viewport.clear_sketch_plane()
        toolbar, edit_menu, ctrl_z, _redo = _undo_paths(window, qapp, tree._tree)
        for name, fire in (toolbar, edit_menu, ctrl_z):
            window._editor.setText(before)
            window._on_dxf_import_requested('second')
            assert window._editor.text() != before
            window._refresh_undo_redo_actions()
            assert window._undo_action.isEnabled() is True
            fire()
            QApplication.processEvents()
            assert window._editor.text() == before, name
    finally:
        closing(window, destroy=True)


def test_canvas_import_locks_target_to_the_sitting_sketch(qapp, tmp_path, monkeypatch):
    seen = {}

    def fake_exec(self):
        seen['labels'] = [
            self._target.itemText(i) for i in range(self._target.count())]
        seen['chosen'] = self.chosen_target()
        self.reject()
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(DxfImportDialog, 'exec', fake_exec)
    store = QSettings(str(tmp_path / 'k.ini'), QSettings.Format.IniFormat)
    monkeypatch.setattr(KenformaMainWindow, '_settings', lambda self: store)
    window = KenformaMainWindow()
    try:
        window._run_now = lambda: None
        window._last_part = _two_part()
        window._editor.setText(TWO)
        window._viewport.set_sketch_plane(place_on_standard('xz'))
        window._import_dxf(sitting_only=True)
        assert seen['labels'] == ['second']
        assert seen['chosen'] == 'second'
    finally:
        closing(window, destroy=True)


def test_file_import_default_target_warns_when_used(qapp, tmp_path, monkeypatch):
    from types import SimpleNamespace

    seen = {}

    def fake_exec(self):
        seen['warning'] = self._used.text()
        seen['target'] = self.chosen_target()
        self.reject()
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(DxfImportDialog, 'exec', fake_exec)
    store = QSettings(str(tmp_path / 'k.ini'), QSettings.Format.IniFormat)
    monkeypatch.setattr(KenformaMainWindow, '_settings', lambda self: store)
    window = KenformaMainWindow()
    try:
        window._run_now = lambda: None
        window._last_part = SimpleNamespace(features=(
            SimpleNamespace(
                kind='sketch', name='plate_profile',
                params={'function': 'profile'}),
            SimpleNamespace(
                kind='sketch', name='second',
                params={'function': 'second'}),
            SimpleNamespace(
                kind='extrude', name='Slab', params={'sketch': 'plate_profile'}),
        ))
        window._editor.setText(TWO)
        window._selected_feature_name = ''
        window._viewport.clear_sketch_plane()
        window._import_dxf()
        assert seen['target'] == 'profile'
        assert seen['warning'] == used_by_feature_sentence('profile')
    finally:
        closing(window, destroy=True)


def test_pick_point_reads_document_millimetres(qapp):
    dialog = DxfImportDialog(length_unit='mm')
    dialog._position.setCurrentText(POS_PICK)
    dialog._pick_x.setText('200')
    dialog._pick_y.setText('150')
    assert dialog._pick_x.placeholderText() == 'X (mm)'
    assert dialog.chosen_pick() == (0.2, 0.15)
    dialog.close()


def test_populated_layer_label_is_outline_2(qapp, tmp_path):
    path = tmp_path / 'layers.dxf'
    doc = ezdxf.new('R2010')
    doc.header['$INSUNITS'] = 4
    doc.layers.add('OUTLINE')
    doc.modelspace().add_line((0, 0), (10, 0), dxfattribs={'layer': 'OUTLINE'})
    doc.modelspace().add_line((0, 0), (0, 5), dxfattribs={'layer': 'OUTLINE'})
    doc.saveas(path)
    dialog = DxfImportDialog()
    dialog._path.setText(str(path))
    QApplication.processEvents()
    assert dialog._layers.count() == 1
    assert dialog._layers.item(0).text() == 'OUTLINE (2)'
    dialog.close()


def test_fit_view_runs_after_rebuild(qapp, tmp_path, monkeypatch):
    path = _dxf(tmp_path, 'in.dxf', insunits=4)
    _fake_dialog(monkeypatch, path)
    store = QSettings(str(tmp_path / 'k.ini'), QSettings.Format.IniFormat)
    monkeypatch.setattr(KenformaMainWindow, '_settings', lambda self: store)
    window = KenformaMainWindow()
    try:
        order = []
        window._viewport.load_part = lambda *a, **k: order.append('load')
        window._viewport.fit_view = lambda *a, **k: order.append('fit') or True
        window._run_now = lambda: (
            window._viewport.load_part(None, keep_camera=True)
            or (getattr(window, '_fit_after_rebuild', False) and (
                setattr(window, '_fit_after_rebuild', False)
                or window._viewport.fit_view())))
        window._last_part = _two_part()
        window._editor.setText(TWO)
        window._import_dxf(sketch_name='profile')
        assert 'load' in order and 'fit' in order
        assert order.index('fit') > order.index('load')
    finally:
        closing(window, destroy=True)


def test_auto_off_import_does_not_write_the_named_file(
        qapp, tmp_path, monkeypatch):
    path = _dxf(tmp_path, 'in.dxf', insunits=4)
    _fake_dialog(monkeypatch, path)
    store = QSettings(str(tmp_path / 'k.ini'), QSettings.Format.IniFormat)
    monkeypatch.setattr(KenformaMainWindow, '_settings', lambda self: store)
    part_path = tmp_path / 'plate.kenforma'
    part_path.write_text(TWO, encoding='utf-8')
    mtime = part_path.stat().st_mtime_ns
    before = part_path.read_bytes()
    window = KenformaMainWindow()
    try:
        window._auto_run_cb.setChecked(False)
        window._file_path = part_path
        window._last_part = _two_part()
        window._editor.setText(TWO)
        window._dirty = True
        window._import_dxf(sketch_name='profile')
        assert window._editor.text() != TWO
        window._undo()
        assert part_path.read_bytes() == before
        assert part_path.stat().st_mtime_ns == mtime
    finally:
        closing(window, destroy=True)


def test_auto_on_import_fits_after_rebuild(qapp, tmp_path, monkeypatch):
    path = _dxf(tmp_path, 'in.dxf', insunits=4)
    _fake_dialog(monkeypatch, path)
    store = QSettings(str(tmp_path / 'k.ini'), QSettings.Format.IniFormat)
    monkeypatch.setattr(KenformaMainWindow, '_settings', lambda self: store)
    window = KenformaMainWindow()
    try:
        order = []
        real_load = window._viewport.load_part
        real_fit = window._viewport.fit_view

        def load(*a, **k):
            order.append('load')
            return real_load(*a, **k)

        def fit(*a, **k):
            order.append('fit')
            return real_fit(*a, **k)

        window._viewport.load_part = load
        window._viewport.fit_view = fit
        window._auto_run_cb.setChecked(True)
        window._last_part = _two_part()
        window._editor.setText(TWO)
        window._import_dxf(sketch_name='profile')
        assert 'fit' not in order
        QTest.qWait(700)
        qapp.processEvents()
        assert 'load' in order and 'fit' in order
        assert order.index('fit') > order.index('load')
    finally:
        closing(window, destroy=True)
