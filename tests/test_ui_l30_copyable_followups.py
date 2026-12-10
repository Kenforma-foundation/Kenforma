"""
tests/test_ui_l30_copyable_followups.py
======================================
#3995 N1-N3: one Qt-free copyable_text helper, Delete Mate… window
status bar gets the copyable sentence, refusal-then-empty clears
last_error. Painted notes keep their wrap points.
"""

from __future__ import annotations

import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

from kenforma.ui._copyable_text import COPY_STRIP_CHARS, copyable_text
from kenforma.ui.picking import Refusal
from kenforma.ui.product_delete_mate import (
    MATE_OVERRIDDEN,
    apply_delete_mate_to_window,
)

from .test_ui_l20_delete_mate import DeleteHost, _run, _write_stack
from .test_ui_l29_clear_note_copyable import MATE_OVERRIDDEN_COPYABLE


def _require_qt():
    from ._qt import require_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_qt(allow_module_level=False)


@pytest.fixture
def qapp():
    _require_qt()
    from PyQt6.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])


def _combo_probe(host):
    from kenforma.ui.product_clear_dialog_base import ComboClearDialog, ComboField

    def rows(_so_far):
        return (('Alpha', 'a'),)

    fields = (ComboField('Letter', 'Letter', rows),)
    return ComboClearDialog(
        window=host, object_name='comboClearProbe', title='Clear Probe…',
        fields=fields, note_fn=lambda sel: '', apply_fn=lambda *_a: None,
        ok_tooltip='Apply',
    )


class TestLiterals:
    def test_copy_strip_chars_and_copyable_text(self):
        assert COPY_STRIP_CHARS == (
            '\u200b', '\u200c', '\u200d', '\u2060', '\ufeff', '\u00ad')
        assert copyable_text(
            'a\u200bb\u200cc\u200dd\u2060e\ufefff\u00adg…\'') == "abcdefg…'"
        assert copyable_text(None) == ''
        want = MATE_OVERRIDDEN_COPYABLE.format(config='Light', name='gap')
        shown = MATE_OVERRIDDEN.format(config='Light', name='gap')
        assert copyable_text(shown) == want
        assert '\u200b' in shown
        assert '\u200b' not in want

    def test_copyable_and_adapter_import_leaves_dialog_qt_out(self):
        script = (
            'import sys\n'
            'import kenforma.ui._copyable_text, kenforma.ui.product_delete_mate\n'
            'assert "PyQt6.QtWidgets" not in sys.modules\n'
            'assert "kenforma.ui.product_clear_dialog_base" not in sys.modules\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', script],
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, proc.stderr


def test_overridden_window_status_is_copyable(tmp_path):
    dest, source = _write_stack(tmp_path, override=True)
    assembly = _run(source, str(dest))
    host = DeleteHost(source, assembly, file_path=dest)
    before = host._source.encode()
    refused = apply_delete_mate_to_window(host, ('gap',))
    want = MATE_OVERRIDDEN.format(config='Light', name='gap')
    copyable = MATE_OVERRIDDEN_COPYABLE.format(config='Light', name='gap')
    assert isinstance(refused, Refusal)
    assert str(refused) == want
    assert '\u200b' in str(refused)
    assert host._statusbar.errors == [copyable]
    assert host._source.encode() == before
    assert host.writes == []


@pytest.mark.xdist_group('app_chrome')
def test_set_status_copy_surfaces_and_empty_clears_last_error(qapp):
    from PyQt6.QtGui import QFont, QPalette
    from kenforma.ui.product_clear_dialog_base import ClearDialogBase
    from kenforma.ui.theme import current_theme
    from ._ui_window import teardown_dialog

    app = qapp
    sheet, palette, font = app.styleSheet(), QPalette(app.palette()), QFont(app.font())
    theme = current_theme()
    host = SimpleNamespace(_statusbar=SimpleNamespace(show_error=lambda *_a: None))
    dialog = _combo_probe(host)
    try:
        assert isinstance(dialog, ClearDialogBase)
        dialog.set_status('x\u200by\u2060z')
        assert dialog.last_error == 'xyz'
        assert dialog._note.toolTip() == 'xyz'
        assert dialog._note.accessibleDescription() == 'xyz'
        assert dialog._note.text() == 'x\u200by\u2060z'
        refusal = MATE_OVERRIDDEN.format(config='Light', name='gap')
        dialog.set_status(refusal)
        assert dialog.last_error == MATE_OVERRIDDEN_COPYABLE.format(
            config='Light', name='gap')
        dialog.set_status('')
        assert dialog.last_error == ''
        assert dialog._note.toolTip() == ''
        assert dialog._note.accessibleDescription() == ''
    finally:
        teardown_dialog(dialog)
        assert app.styleSheet() == sheet
        assert app.palette() == palette
        assert app.font() == font
        assert current_theme() is theme
