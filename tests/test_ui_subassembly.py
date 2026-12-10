"""Offscreen Flexible row and a missing-file refusal.

Display-marked and listed in QUICK_XVFB_EXTRA so hardware quick's
xvfb step collects these five slot tests.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt, require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QMenu  # noqa: E402

from kenforma.ui.feature_tree import FeatureTreePanel  # noqa: E402
from kenforma.ui.subassembly_emit import MISSING_FILE  # noqa: E402

pytestmark = pytest.mark.display

PARENT = (
    "from kenforma.assembly import Assembly\n"
    "assy = Assembly(name='stack')\n"
)
CHILD = (
    "from kenforma.assembly import Assembly\n"
    "assembly = Assembly(name='child')\n"
)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


class _Sub:
    name = 'child_1'
    flexible = False

    def set_flexible(self, value):
        self.flexible = bool(value)
        return self


def _flex_action(panel, sub):
    menu = QMenu(panel)
    actions = panel._fill_tree_menu(
        menu, panel._subassembly_context_sections(sub), sub)
    return next(act for key, act in actions if key == 'flexible')


def test_toggle_checks_row_and_writes_flexible(qapp, tmp_path):
    require_editor_qt(allow_module_level=False)
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import closing

    source = PARENT + (
        "child_1 = assy.insert_assembly('child.kenforma', name='child_1')\n")
    parent = tmp_path / 'stack.kenforma'
    parent.write_text(source, encoding='utf-8')
    win = KenformaMainWindow()
    panel = FeatureTreePanel()
    try:
        win._file_path = parent
        win._editor.setText(source)
        win._run_now = lambda: None
        win._run_now_after_edit = lambda: None
        sub = _Sub()
        panel.set_subassemblies([sub])
        action = _flex_action(panel, sub)
        assert action.isCheckable() and not action.isChecked()
        panel.subassembly_flexible_requested.connect(
            win._toggle_subassembly_flexible)
        panel.trigger_subassembly_flexible('child_1')
        assert ", flexible=True)" in win._editor.text()
        sub.flexible = True
        assert _flex_action(panel, sub).isChecked()
    finally:
        panel.deleteLater()
        closing(win, destroy=True)


def test_missing_file_refuses_and_leaves_buffer(qapp, tmp_path):
    require_editor_qt(allow_module_level=False)
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import closing

    parent = tmp_path / 'stack.kenforma'
    parent.write_text(PARENT, encoding='utf-8')
    win = KenformaMainWindow()
    try:
        win._file_path = parent
        win._editor.setText(PARENT)
        win._run_now = lambda: None
        win._ask_insert_assembly_path = lambda: str(tmp_path / 'gone.kenforma')
        win._insert_assembly()
        assert win._editor.text() == PARENT
        assert MISSING_FILE in win._statusbar._msg_label.text()
    finally:
        closing(win, destroy=True)


def test_syntax_error_child_refuses_and_leaves_buffer(qapp, tmp_path):
    require_editor_qt(allow_module_level=False)
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import closing

    parent = tmp_path / 'stack.kenforma'
    broken = tmp_path / 'broken.kenforma'
    parent.write_text(PARENT, encoding='utf-8')
    broken.write_text('this is not python {\n', encoding='utf-8')
    win = KenformaMainWindow()
    try:
        win._file_path = parent
        win._editor.setText(PARENT)
        win._run_now = lambda: None
        win._run_now_after_edit = lambda: None
        win._ask_insert_assembly_path = lambda: str(broken)
        win._insert_assembly()
        assert win._editor.text() == PARENT
        assert (
            'That assembly file is not valid Python. Nothing was written.'
        ) in win._statusbar._msg_label.text()
    finally:
        closing(win, destroy=True)


def test_oserror_child_refuses_and_leaves_buffer(qapp, tmp_path, monkeypatch):
    require_editor_qt(allow_module_level=False)
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import closing

    parent = tmp_path / 'stack.kenforma'
    child = tmp_path / 'child.kenforma'
    parent.write_text(PARENT, encoding='utf-8')
    child.write_text(CHILD, encoding='utf-8')

    def boom(self, path):
        raise OSError(13, 'Permission denied', path)

    monkeypatch.setattr('kenforma.runner.KenformaRunner.run', boom)
    win = KenformaMainWindow()
    try:
        win._file_path = parent
        win._editor.setText(PARENT)
        win._run_now = lambda: None
        win._run_now_after_edit = lambda: None
        win._ask_insert_assembly_path = lambda: str(child)
        win._insert_assembly()
        assert win._editor.text() == PARENT
        assert (
            'That assembly file could not be read. Nothing was written.'
        ) in win._statusbar._msg_label.text()
    finally:
        closing(win, destroy=True)


def test_toggle_reads_flexible_from_source(qapp, tmp_path):
    require_editor_qt(allow_module_level=False)
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import closing

    source = PARENT + (
        "child_1 = assy.insert_assembly('child.kenforma', "
        "name='child_1', flexible=True)\n")
    parent = tmp_path / 'stack.kenforma'
    parent.write_text(source, encoding='utf-8')

    class Live:
        name = 'child_1'
        flexible = False

        def set_flexible(self, value):
            self.flexible = bool(value)
            return self

    class Asm:
        subassemblies = [Live()]

    win = KenformaMainWindow()
    try:
        win._file_path = parent
        win._editor.setText(source)
        win._run_now = lambda: None
        win._run_now_after_edit = lambda: None
        win._mate_result = type('R', (), {'assembly': Asm()})()
        win._toggle_subassembly_flexible('child_1')
        assert 'flexible=True' not in win._editor.text()
        assert (
            "insert_assembly('child.kenforma', name='child_1')"
        ) in win._editor.text()
        win._toggle_subassembly_flexible('')
        assert (
            'Select a subassembly in the tree first.'
        ) in win._statusbar._msg_label.text()
    finally:
        closing(win, destroy=True)
