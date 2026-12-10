"""
tests/test_ui_autoconstrain_display.py
=====================================
Add Relations Automatically dialog and mainwindow command.

Display-marked and listed in QUICK_XVFB_EXTRA. Stub GL only.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ._qt import require_editor_qt
from ._ui_window import closing, remember_built_gl_widget

require_editor_qt()

from PyQt6.QtCore import QSettings, Qt                       # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget            # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from kenforma.ui.sketch_on_plane import place_on_standard    # noqa: E402
from kenforma.ui.sketch_relation_panel import (              # noqa: E402
    AddRelationsAutomaticallyDialog,
)
from kenforma.ui.sketch_relations import (                   # noqa: E402
    ADD_RELATIONS_AUTOMATICALLY_LABEL, APPLY_AUTO_RELATIONS_LABEL,
    AUTO_RELATIONS_HINT_TOOLTIP, AUTO_RELATIONS_PREVIEW_HINT,
    CANCEL_AUTO_RELATIONS_LABEL, EMPTY_AUTO_RELATIONS,
    SELECT_ALL_AUTO_RELATIONS_LABEL, SELECT_NONE_AUTO_RELATIONS_LABEL,
    TIP_ADD_RELATIONS_AUTOMATICALLY, AutoRelationProposal,
)
from tests.test_ui_autoconstrain import FIXED, RECT, _sketch  # noqa: E402

pytestmark = pytest.mark.display


class StubOverlay:
    def set_sketch_frame(self, frame, label='', feature=None):
        return None

    def clear_sketch_frame(self):
        return None

    def set_selected_names(self, names):
        return None

    def set_dynamic_mirror_axis(self, axis):
        return None


class StubGL(QWidget):
    def __init__(self):
        super().__init__()
        self._overlay = StubOverlay()


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    del qapp
    ini = tmp_path / 'kenforma.ini'

    def _settings(self):
        return QSettings(str(ini), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    w = KenformaMainWindow()
    remember_built_gl_widget(w)
    w._run_now = lambda: None
    w._run_now_after_sketch_edit = lambda: None
    w._viewport._gl_widget = StubGL()
    yield w
    closing(w, destroy=True)


def test_dialog_lists_proposals_and_untick_drops_apply(qapp):
    proposals = (
        AutoRelationProposal(kind='coincident', names=('P0', 'P7')),
        AutoRelationProposal(kind='horizontal', names=('bottom',)),
    )
    dialog = AddRelationsAutomaticallyDialog(proposals)
    assert dialog.windowTitle() == 'Add Relations Automatically'
    preview = dialog._preview
    assert preview._hint.text() == (
        'Untick a relation to leave it out. Apply writes one undoable edit. '
        'Endpoints farther than 1 µm (or 1e-6 of the sketch size) stay free.')
    assert preview._hint.text() == AUTO_RELATIONS_PREVIEW_HINT
    assert preview._empty.text() == 'No relations to add.'
    assert preview._empty.text() == EMPTY_AUTO_RELATIONS
    assert preview._list.count() == 2
    assert preview._apply.text() == 'Apply'
    assert preview._apply.text() == APPLY_AUTO_RELATIONS_LABEL
    assert preview._cancel.text() == 'Cancel'
    assert preview._cancel.text() == CANCEL_AUTO_RELATIONS_LABEL
    assert preview._select_all.text() == 'Select all'
    assert preview._select_all.text() == SELECT_ALL_AUTO_RELATIONS_LABEL
    assert preview._select_none.text() == 'Select none'
    assert preview._select_none.text() == SELECT_NONE_AUTO_RELATIONS_LABEL
    assert preview._hint.toolTip() == (
        'Relates geometry that already matches: points within the larger of '
        '1 µm or 1e-6 × the sketch diagonal, and lines within 1° of '
        'horizontal, vertical or parallel. It does not close gaps.')
    assert preview._hint.toolTip() == AUTO_RELATIONS_HINT_TOOLTIP
    assert preview._select_all.autoDefault() is False
    assert preview._select_none.autoDefault() is False
    assert preview._list.item(0).text() == 'Coincident: P0, P7'
    assert preview._list.item(1).text() == 'Horizontal: bottom'
    assert dialog.checked_proposals() == proposals
    assert preview._apply.isEnabled() is True
    preview._list.item(1).setCheckState(Qt.CheckState.Unchecked)
    kept = dialog.checked_proposals()
    assert len(kept) == 1
    assert kept[0].kind == 'coincident'
    preview._list.item(0).setCheckState(Qt.CheckState.Unchecked)
    assert dialog.checked_proposals() == ()
    assert preview._apply.isEnabled() is False
    dialog.close()


def test_command_infers_from_editor_not_last_run(window):
    written = []
    held = []
    window._editor.setText(RECT)
    window._viewport.set_sketch_plane(place_on_standard('xy'))
    window._last_part = SimpleNamespace(features=())
    window._sitting_live_sketch = lambda: _sketch(FIXED)
    window._write_sketch_source_edit = (
        lambda edit, label='': written.append((edit, label)) or True)
    window._hold_deleted_status = lambda summary: held.append(summary)
    window._refresh_overlay_lines = lambda: None
    window._request_sitting_findings = lambda: None
    window._refresh_relations_panel = lambda **_k: None
    window._refresh_sketch_on_plane_actions = lambda: None
    window._apply_current_sketch_status = lambda: None
    window._update_title = lambda: None

    action = window._add_relations_automatically_action
    assert action is not None
    assert action.text() == 'Add Relations Automatically'
    assert action.text() == ADD_RELATIONS_AUTOMATICALLY_LABEL
    assert action.toolTip() == (
        'Infer relations on the open sketch, then apply the ones you keep.')
    assert action.toolTip() == TIP_ADD_RELATIONS_AUTOMATICALLY
    window._add_relations_automatically(preview=False)

    assert written
    edit, label = written[0]
    assert 'sk.constrain' in edit.text
    assert label == edit.summary
    assert label == (
        f'Added 8 relations. Ctrl+Z to undo. '
        f'⚠ { _sketch(edit.text).degrees_of_freedom() } degree(s) of '
        f'freedom remaining — sketch is underconstrained'
        if isinstance(_sketch(edit.text).degrees_of_freedom(), int)
        and _sketch(edit.text).degrees_of_freedom() > 0
        else 'Added 8 relations. Ctrl+Z to undo.')
    assert held
    assert held[0] == label


def _preview_dialog(proposals):
    return AddRelationsAutomaticallyDialog(proposals)


def test_preview_select_none_disables_apply(qapp):
    proposals = (
        AutoRelationProposal(kind='coincident', names=('P0', 'P7')),
        AutoRelationProposal(kind='horizontal', names=('bottom',)),
    )
    dialog = _preview_dialog(proposals)
    preview = dialog._preview
    assert preview._apply.isEnabled() is True
    preview._select_none.click()
    assert dialog.checked_proposals() == ()
    assert preview._apply.isEnabled() is False
    dialog.close()


def test_preview_select_all_reticks(qapp):
    proposals = (
        AutoRelationProposal(kind='coincident', names=('P0', 'P7')),
        AutoRelationProposal(kind='horizontal', names=('bottom',)),
    )
    dialog = _preview_dialog(proposals)
    preview = dialog._preview
    preview._select_none.click()
    assert dialog.checked_proposals() == ()
    assert preview._apply.isEnabled() is False
    preview._select_all.click()
    assert dialog.checked_proposals() == proposals
    assert preview._apply.isEnabled() is True
    dialog.close()


def test_preview_hint_tooltip_text(qapp):
    from kenforma.sketch._autoconstrain import _ANG_TOL_DEG

    dialog = _preview_dialog(())
    assert dialog._preview._hint.toolTip() == (
        'Relates geometry that already matches: points within the larger of '
        '1 µm or 1e-6 × the sketch diagonal, and lines within 1° of '
        'horizontal, vertical or parallel. It does not close gaps.')
    assert f'{int(_ANG_TOL_DEG)}°' in dialog._preview._hint.toolTip()
    dialog.close()


def test_preview_unnamed_row_shows_line_label(qapp):
    from kenforma.ui.sketch_relations import _proposal_identity

    class _Line:
        name = ''
        lineno = 12
        start = object()
        end = object()

    names, labels = _proposal_identity((_Line(),))
    prop = AutoRelationProposal(
        kind='horizontal', names=names, _entities=(_Line(),), _labels=labels)
    dialog = _preview_dialog((prop,))
    assert dialog._preview._list.item(0).text() == 'Horizontal: Line (line 12)'
    assert 'line@12' not in dialog._preview._list.item(0).text()
    dialog.close()
