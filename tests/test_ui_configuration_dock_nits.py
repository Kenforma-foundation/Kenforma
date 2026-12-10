"""
tests/test_ui_configuration_dock_nits.py
========================================
Configuration dock NITs (#3598, #3599), offscreen, no display mark.

* #3598: double-clicking (or Activating) the row that is already
  active says ``'<name> is already active.'`` on the status bar and
  writes nothing (no undo step, source byte-identical).
* #3599: the inline Add…/Rename name field carries explicit ✓ and ✕
  buttons. ✓ is Enter (same commit path, same refusals); ✕ is Esc
  (source byte-identical). Focus-out commits a valid name; see
  tests/test_ui_configuration_name_blur_commit.py.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.part import Material, Part                     # noqa: E402
from kenforma.part.configuration import (                    # noqa: E402
    CONFIGURATION_EMPTY_NAME,
    DEFAULT_CONFIGURATION_NAME,
)
from kenforma.ui.configuration_panel import (                # noqa: E402
    EMPTY_NAME_REMEDY,
    NAME_CANCEL_LABEL,
    NAME_CANCEL_TIP,
    NAME_OK_LABEL,
    NAME_OK_TIP,
    STATUS_ADD,
    STATUS_ALREADY_ACTIVE,
    STATUS_SWITCH,
    ConfigurationPanel,
)
from kenforma.units import UnitSystem, degree, mm            # noqa: E402


_SOURCE = """\
from kenforma.part import Part
part = Part(name='block')
part.add_configuration('Thin')
part.activate_configuration('Default')
"""


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    p = ConfigurationPanel()
    p.resize(420, 360)
    p.show()
    qapp.processEvents()
    yield p
    p.hide()
    p.deleteLater()
    qapp.processEvents()


def _part():
    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name='dock_block',
        material=Material.aluminum(),
    )
    part.add_configuration('Thin')
    stack = getattr(part, '_undo_stack', None)
    if stack is not None:
        stack.clear()
    return part


def _undo_len(part) -> int:
    return len(getattr(part, '_undo_stack', ()) or ())


def _row(panel, name):
    item = panel.row_item(name)
    assert item is not None, name
    return item


def _double_click(panel, name):
    panel._tree.itemDoubleClicked.emit(_row(panel, name), 0)


def test_literals():
    assert STATUS_ALREADY_ACTIVE == '{name} is already active.'
    assert NAME_OK_LABEL == '✓'
    assert NAME_CANCEL_LABEL == '✕'
    assert NAME_OK_TIP == 'Apply the name (Enter)'
    assert NAME_CANCEL_TIP == 'Cancel (Esc)'


# ── #3598 already active ─────────────────────────────────────────────


def test_double_click_active_row_says_why_in_memory(panel):
    part = _part()
    panel.load(part)
    seen = []
    panel.status_message.connect(seen.append)
    before = _undo_len(part)
    _double_click(panel, DEFAULT_CONFIGURATION_NAME)
    assert seen == [
        STATUS_ALREADY_ACTIVE.format(name=DEFAULT_CONFIGURATION_NAME)]
    assert part.active_configuration == DEFAULT_CONFIGURATION_NAME
    assert _undo_len(part) == before


def test_activate_active_row_writes_nothing_source(panel):
    part = _part()
    held = {'text': _SOURCE}
    applied = []
    panel.bind_source(lambda: held['text'])
    panel.bind_apply(lambda edit: applied.append(edit) or True)
    panel.load(part)
    seen = []
    panel.status_message.connect(seen.append)
    assert panel.activate(DEFAULT_CONFIGURATION_NAME) is False
    assert applied == []
    assert held['text'] == _SOURCE
    assert seen == ['Default is already active.']


def test_other_row_still_switches(panel):
    part = _part()
    panel.load(part)
    seen = []
    panel.status_message.connect(seen.append)
    _double_click(panel, 'Thin')
    assert part.active_configuration == 'Thin'
    assert STATUS_SWITCH.format(name='Thin') in seen
    assert not any('already active' in m for m in seen)


def test_unknown_and_stale_stay_silent(panel):
    part = _part()
    panel.load(part)
    seen = []
    panel.status_message.connect(seen.append)
    assert panel.activate('Nope') is False
    panel.mark_last_good()
    assert panel.activate(DEFAULT_CONFIGURATION_NAME) is False
    assert seen == []


# ── #3599 ✓ / ✕ beside the name field ────────────────────────────────


def test_buttons_only_while_naming(panel, qapp):
    panel.load(_part())
    ok, cancel = panel._name_ok_btn, panel._name_cancel_btn
    assert ok.isHidden() and cancel.isHidden()
    panel.begin_add()
    qapp.processEvents()
    assert ok.isVisible() and cancel.isVisible()
    assert ok.text() == NAME_OK_LABEL and cancel.text() == NAME_CANCEL_LABEL
    assert ok.toolTip() == NAME_OK_TIP and cancel.toolTip() == NAME_CANCEL_TIP
    edit = panel._name_edit.geometry()
    assert edit.right() < ok.geometry().left()
    assert ok.geometry().right() < cancel.geometry().left()
    assert ok.geometry().top() == cancel.geometry().top()
    assert cancel.geometry().right() <= panel._action_bar.width()
    panel.cancel_add()
    qapp.processEvents()
    assert ok.isHidden() and cancel.isHidden()
    assert not panel._add_btn.isHidden()


def test_buttons_hidden_in_compact_idle(panel, qapp):
    panel.load(_part())
    panel.resize(120, 360)
    qapp.processEvents()
    panel._sync_action_layout(force=True)
    assert panel._name_ok_btn.isHidden()
    assert panel._name_cancel_btn.isHidden()


def test_tab_order_field_ok_cancel(panel, qapp):
    panel.load(_part())
    panel.begin_add()
    qapp.processEvents()
    assert panel._name_edit.nextInFocusChain() is panel._name_ok_btn
    assert panel._name_ok_btn.nextInFocusChain() is panel._name_cancel_btn


def test_ok_commits_add_one_undo(panel, qapp):
    part = _part()
    panel.load(part)
    seen = []
    panel.status_message.connect(seen.append)
    panel.begin_add()
    panel._name_edit.setText('Wide')
    before = _undo_len(part)
    panel._name_ok_btn.click()
    qapp.processEvents()
    assert 'Wide' in part.configurations
    assert seen[-1] == STATUS_ADD.format(name='Wide')
    assert _undo_len(part) == before + 1
    assert panel._name_edit.isHidden()
    assert panel._name_ok_btn.isHidden()


def test_ok_empty_keeps_field_and_refusal(panel, qapp):
    part = _part()
    panel.load(part)
    panel.begin_add()
    panel._name_edit.setText('   ')
    panel._name_ok_btn.click()
    qapp.processEvents()
    assert panel._caption.text() == CONFIGURATION_EMPTY_NAME
    assert panel._guidance.text() == EMPTY_NAME_REMEDY
    assert panel._name_edit.isVisible()
    assert panel._name_ok_btn.isVisible()
    assert part.configurations == (DEFAULT_CONFIGURATION_NAME, 'Thin')


def test_cancel_leaves_source_byte_identical(panel, qapp):
    part = _part()
    held = {'text': _SOURCE}
    applied = []
    panel.bind_source(lambda: held['text'])
    panel.bind_apply(lambda edit: applied.append(edit) or True)
    panel.load(part)
    panel.begin_add()
    panel._name_edit.setText('Wide')
    panel._name_cancel_btn.click()
    qapp.processEvents()
    assert applied == []
    assert held['text'] == _SOURCE
    assert panel._name_edit.isHidden()
    assert panel._name_cancel_btn.isHidden()
    assert not panel._add_btn.isHidden()


def test_ok_commits_rename(panel, qapp):
    part = _part()
    panel.load(part)
    panel.begin_rename('Thin')
    qapp.processEvents()
    assert panel._name_ok_btn.isVisible()
    panel._name_edit.setText('Slim')
    panel._name_ok_btn.click()
    qapp.processEvents()
    assert 'Slim' in part.configurations
    assert 'Thin' not in part.configurations
    assert panel._name_ok_btn.isHidden()
