"""
tests/test_ui_auto_explode_runtime_rollback.py
=============================================
Auto Explode… author/write/apply is one transaction.

A RuntimeError after the candidate view exists must not leave a
ghost row, must restore the previous overlay (or collapsed poses)
and source, and must not push chrome or emit applied. Restoration
that itself refuses is visible through the existing refuse
caption; the original error stays on ``__cause__``.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import QEvent, Qt                          # noqa: E402
from PyQt6.QtGui import QKeyEvent                            # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

import kenforma.ui.explode_panel as explode_panel_mod        # noqa: E402
from kenforma.assembly import Assembly, PartInstance         # noqa: E402
from kenforma.assembly.explode import (                      # noqa: E402
    apply_explode,
    explode_state_hash,
    instance_display_transform,
    instance_solved_transform,
)
from kenforma.ui.explode_panel import (                      # noqa: E402
    REFUSE_DISTANCE,
    REFUSE_DUPLICATE,
    REFUSE_EMPTY_NAME,
    STATUS_APPLY,
    STATUS_REFUSE,
    ExplodePanel,
    _RESTORE_FAILED_DETAIL,
    _WRITE_REFUSE_DETAIL,
    explode_active_name,
    explode_view_rows,
)
from kenforma.ui.undo_scope import ChromeUndoStack           # noqa: E402
from kenforma.units import UnitSystem, mm                    # noqa: E402

pytestmark = pytest.mark.display


_ASM_SOURCE = (
    '# Classification: UNCONTROLLED\n'
    'from kenforma.assembly import Assembly\n'
    'from kenforma.units import UnitSystem, mm\n'
    "asm = Assembly(name='explode_case')\n"
)

_WRITE_BOOM = 'write boom'
_EMIT_BOOM = 'emit boom'
_APPLY_BOOM = 'apply boom'
_RESTORE_BOOM = 'restore boom'
_WRITE_REFUSE = 'Exploded Views: Could not write auto explode into the file.'
_RESTORE_REFUSE = (
    'Exploded Views: Could not restore the previous exploded state.')


class _Cube:
    def __init__(self, name='cube', side=0.010):
        self.name = name
        self._side = float(side)

    def bbox_si(self):
        s = self._side
        return (0.0, 0.0, 0.0), (s, s, s)


def _units():
    return UnitSystem('mm', 'degree')


def _attach(assembly, name, tx=0.0, ty=0.0, tz=0.0, part=None):
    inst = PartInstance(name, Path(f'{name}.kenforma'), part, assembly._units)
    inst.transform[0, 3] = float(tx)
    inst.transform[1, 3] = float(ty)
    inst.transform[2, 3] = float(tz)
    inst._initial_transform = inst.transform.copy()
    inst._assembly = assembly
    assembly._bind_visibility_clock(inst)
    inst._slot_index = len(assembly._instances)
    assembly._instances.append(inst)
    return inst


def _three_instance_assembly():
    asm = Assembly(name='explode_case', units=_units())
    _attach(asm, 'a', tx=0.0, ty=0.0, part=_Cube('a'))
    _attach(asm, 'b', tx=0.020, ty=0.0, part=_Cube('b'))
    _attach(asm, 'c', tx=0.010, ty=0.020, part=_Cube('c'))
    return asm


def _bind_source(panel, held):
    panel.bind_source(lambda: held['text'])
    panel.bind_apply(lambda edit: held.update(text=edit.text) or True)
    return held


def _poses(assembly):
    return {
        inst.name: np.array(inst.transform, dtype=float, copy=True)
        for inst in assembly.instances
    }


def _assert_poses(assembly, expected):
    for inst in assembly.instances:
        np.testing.assert_allclose(
            inst.transform, expected[inst.name], atol=1e-15)
        np.testing.assert_allclose(
            instance_solved_transform(inst),
            expected[inst.name],
            atol=1e-15,
        )


def _assert_display_matches_solved(assembly):
    for inst in assembly.instances:
        np.testing.assert_allclose(
            instance_display_transform(inst),
            instance_solved_transform(inst),
            atol=1e-15,
        )


def _armed_panel(panel, *, exploded=True, chrome=None):
    asm = _three_instance_assembly()
    asm.explode_view('service').step(
        instances=['c'], direction='+Z', distance=20.0 * mm,
    )
    held = {'text': _ASM_SOURCE}
    _bind_source(panel, held)
    if chrome is not None:
        panel.bind_chrome(chrome)
    panel.load(asm)
    if exploded:
        panel.apply_named_view('service', record=False)
    applied = []
    status = []
    panel.applied.connect(applied.append)
    panel.status_message.connect(status.append)
    return asm, held, applied, status


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    p = ExplodePanel()
    yield p
    p.deleteLater()


def test_runtime_rollback_strings_are_pinned():
    assert _WRITE_REFUSE_DETAIL == (
        'Could not write auto explode into the file.')
    assert _RESTORE_FAILED_DETAIL == (
        'Could not restore the previous exploded state.')
    assert STATUS_REFUSE == 'Exploded Views: {detail}'
    assert STATUS_APPLY == 'Exploded view: {name}.'
    assert REFUSE_DISTANCE == (
        'Explode step distance must be a positive finite length.')
    assert REFUSE_DUPLICATE == 'Explode view {name!r} already exists.'
    assert REFUSE_EMPTY_NAME == 'Explode view name is empty.'
    assert STATUS_REFUSE.format(detail=_WRITE_REFUSE_DETAIL) == _WRITE_REFUSE
    assert STATUS_REFUSE.format(
        detail=_RESTORE_FAILED_DETAIL) == _RESTORE_REFUSE
    assert _WRITE_REFUSE == (
        'Exploded Views: Could not write auto explode into the file.')
    assert _RESTORE_REFUSE == (
        'Exploded Views: Could not restore the previous exploded state.')


def test_source_callback_raises_after_authoring_restores_previous_view(panel):
    chrome = ChromeUndoStack()
    asm, held, applied, status = _armed_panel(panel, chrome=chrome)
    before_poses = _poses(asm)
    before_hash = explode_state_hash(asm)
    assert explode_active_name(asm) == 'service'

    def boom(_edit):
        raise RuntimeError(_WRITE_BOOM)

    panel.bind_apply(boom)
    with pytest.raises(RuntimeError) as info:
        panel.apply_auto_explode()
    assert str(info.value) == _WRITE_BOOM
    assert explode_view_rows(asm) == ('service',)
    assert explode_active_name(asm) == 'service'
    assert panel.row_names() == ('service',)
    assert panel.is_row_bold('service') is True
    assert held['text'] == _ASM_SOURCE
    _assert_poses(asm, before_poses)
    assert explode_state_hash(asm) == before_hash
    assert applied == []
    assert status == []
    assert chrome.kinds == ()
    assert panel._caption.text() == STATUS_REFUSE.format(detail=_WRITE_BOOM)
    assert 'auto' not in explode_view_rows(asm)


def test_source_mutates_then_raises_restores_source_and_collapsed(panel):
    chrome = ChromeUndoStack()
    asm, held, applied, status = _armed_panel(
        panel, exploded=False, chrome=chrome)
    before_poses = _poses(asm)
    assert explode_active_name(asm) is None

    writes = {'n': 0}

    def mutate_then_raise(edit):
        writes['n'] += 1
        held['text'] = edit.text
        if writes['n'] == 1:
            raise RuntimeError(_WRITE_BOOM)
        return True

    panel.bind_apply(mutate_then_raise)
    with pytest.raises(RuntimeError) as info:
        panel.apply_auto_explode()
    assert str(info.value) == _WRITE_BOOM
    assert writes['n'] == 2
    assert held['text'] == _ASM_SOURCE
    assert explode_view_rows(asm) == ('service',)
    assert explode_active_name(asm) is None
    assert panel.is_row_bold('service') is False
    assert applied == []
    assert chrome.kinds == ()
    _assert_poses(asm, before_poses)
    _assert_display_matches_solved(asm)
    assert status == []
    assert panel._caption.text() == STATUS_REFUSE.format(detail=_WRITE_BOOM)


def test_apply_explode_mutates_then_raises_restores_view_and_poses(
        panel, monkeypatch):
    chrome = ChromeUndoStack()
    asm, held, applied, status = _armed_panel(panel, chrome=chrome)
    before_poses = _poses(asm)
    before_hash = explode_state_hash(asm)
    real = explode_panel_mod.apply_explode
    calls = {'n': 0}

    def flaky(assembly, name):
        calls['n'] += 1
        if calls['n'] == 1:
            assembly.instances[0].transform[0, 3] += 1.0
            assembly._active_explode = name
            raise RuntimeError(_APPLY_BOOM)
        return real(assembly, name)

    monkeypatch.setattr(explode_panel_mod, 'apply_explode', flaky)
    with pytest.raises(RuntimeError) as info:
        panel.apply_auto_explode()
    assert str(info.value) == _APPLY_BOOM
    assert 'auto_explode' not in held['text']
    assert held['text'] == _ASM_SOURCE
    assert explode_view_rows(asm) == ('service',)
    assert explode_active_name(asm) == 'service'
    assert panel.is_row_bold('service') is True
    _assert_poses(asm, before_poses)
    assert explode_state_hash(asm) == before_hash
    assert applied == []
    assert chrome.kinds == ()
    assert status == []
    assert panel._caption.text() == STATUS_REFUSE.format(detail=_APPLY_BOOM)


def test_apply_explode_mutates_then_raises_from_collapsed(
        panel, monkeypatch):
    chrome = ChromeUndoStack()
    asm, held, applied, _status = _armed_panel(
        panel, exploded=False, chrome=chrome)
    before_poses = _poses(asm)
    real = explode_panel_mod.apply_explode
    calls = {'n': 0}

    def flaky(assembly, name):
        calls['n'] += 1
        if calls['n'] == 1:
            assembly.instances[1].transform[1, 3] += 0.5
            assembly._active_explode = name
            raise RuntimeError(_APPLY_BOOM)
        return real(assembly, name)

    monkeypatch.setattr(explode_panel_mod, 'apply_explode', flaky)
    with pytest.raises(RuntimeError) as info:
        panel.apply_auto_explode()
    assert str(info.value) == _APPLY_BOOM
    assert held['text'] == _ASM_SOURCE
    assert explode_view_rows(asm) == ('service',)
    assert explode_active_name(asm) is None
    assert panel.is_row_bold('service') is False
    _assert_poses(asm, before_poses)
    _assert_display_matches_solved(asm)
    assert applied == []
    assert chrome.kinds == ()


def test_source_callback_false_drops_ghost_and_keeps_previous(panel):
    chrome = ChromeUndoStack()
    asm, held, applied, status = _armed_panel(panel, chrome=chrome)
    before_poses = _poses(asm)

    panel.bind_apply(lambda _edit: False)
    with pytest.raises(RuntimeError) as info:
        panel.apply_auto_explode()
    assert str(info.value) == _WRITE_REFUSE
    assert str(info.value) == STATUS_REFUSE.format(
        detail=_WRITE_REFUSE_DETAIL)
    assert held['text'] == _ASM_SOURCE
    assert explode_view_rows(asm) == ('service',)
    assert explode_active_name(asm) == 'service'
    assert panel.is_row_bold('service') is True
    _assert_poses(asm, before_poses)
    assert applied == []
    assert chrome.kinds == ()
    assert status == []
    assert panel._caption.text() == _WRITE_REFUSE


def test_source_line_emission_raises_drops_ghost(panel, monkeypatch):
    chrome = ChromeUndoStack()
    asm, held, applied, status = _armed_panel(panel, chrome=chrome)
    before_poses = _poses(asm)

    def boom(*_args, **_kwargs):
        raise RuntimeError(_EMIT_BOOM)

    monkeypatch.setattr(explode_panel_mod, 'insert_auto_explode_line', boom)
    with pytest.raises(RuntimeError) as info:
        panel.apply_auto_explode()
    assert str(info.value) == _EMIT_BOOM
    assert held['text'] == _ASM_SOURCE
    assert explode_view_rows(asm) == ('service',)
    assert explode_active_name(asm) == 'service'
    _assert_poses(asm, before_poses)
    assert applied == []
    assert chrome.kinds == ()
    assert status == []
    assert panel._caption.text() == STATUS_REFUSE.format(detail=_EMIT_BOOM)


def test_restore_write_false_retains_primary_and_reports_incomplete(
        panel, monkeypatch):
    chrome = ChromeUndoStack()
    asm, held, applied, status = _armed_panel(panel, chrome=chrome)

    def write_then_refuse(edit):
        if 'auto_explode' in edit.text:
            held['text'] = edit.text
            return True
        return False

    panel.bind_apply(write_then_refuse)

    def boom(assembly, name):
        assembly._active_explode = name
        raise RuntimeError(_APPLY_BOOM)

    monkeypatch.setattr(explode_panel_mod, 'apply_explode', boom)
    with pytest.raises(RuntimeError) as info:
        panel.apply_auto_explode()
    assert str(info.value) == _RESTORE_REFUSE
    assert str(info.value) == STATUS_REFUSE.format(
        detail=_RESTORE_FAILED_DETAIL)
    assert info.value.__cause__ is not None
    assert str(info.value.__cause__) == _APPLY_BOOM
    assert 'auto_explode' in held['text']
    assert held['text'] != _ASM_SOURCE
    assert 'auto' not in explode_view_rows(asm)
    assert applied == []
    assert chrome.kinds == ()
    assert status == []
    assert panel._caption.text() == _RESTORE_REFUSE


def test_restore_write_raises_retains_primary(panel, monkeypatch):
    chrome = ChromeUndoStack()
    asm, held, applied, status = _armed_panel(panel, chrome=chrome)
    writes = {'n': 0}

    def write_then_raise(edit):
        writes['n'] += 1
        if writes['n'] == 1:
            held['text'] = edit.text
            return True
        raise RuntimeError(_RESTORE_BOOM)

    panel.bind_apply(write_then_raise)

    def boom(assembly, name):
        assembly._active_explode = name
        raise RuntimeError(_APPLY_BOOM)

    monkeypatch.setattr(explode_panel_mod, 'apply_explode', boom)
    with pytest.raises(RuntimeError) as info:
        panel.apply_auto_explode()
    assert str(info.value) == _RESTORE_REFUSE
    assert info.value.__cause__ is not None
    assert str(info.value.__cause__) == _APPLY_BOOM
    assert str(info.value.__context__) == _RESTORE_BOOM
    assert 'auto_explode' in held['text']
    assert applied == []
    assert chrome.kinds == ()
    assert status == []
    assert panel._caption.text() == _RESTORE_REFUSE
    assert 'auto' not in explode_view_rows(asm)


def test_qt_slot_swallows_runtimeerror_and_keeps_form(panel):
    chrome = ChromeUndoStack()
    asm, held, applied, status = _armed_panel(panel, chrome=chrome)
    panel.begin_auto_explode()
    assert panel._auto_form.isHidden() is False
    assert panel._auto_open is True

    def boom(_edit):
        raise RuntimeError(_WRITE_BOOM)

    panel.bind_apply(boom)
    panel._on_auto_commit()
    assert panel._auto_open is True
    assert panel._auto_form.isHidden() is False
    assert explode_view_rows(asm) == ('service',)
    assert explode_active_name(asm) == 'service'
    assert held['text'] == _ASM_SOURCE
    assert applied == []
    assert chrome.kinds == ()
    assert status[-1] == STATUS_REFUSE.format(detail=_WRITE_BOOM)
    assert panel._caption.text() == STATUS_REFUSE.format(detail=_WRITE_BOOM)


def test_successful_author_is_one_undo_redo(panel):
    chrome = ChromeUndoStack()
    asm, held, applied, status = _armed_panel(panel, chrome=chrome)
    source_before = held['text']
    panel.apply_auto_explode()
    assert explode_view_rows(asm) == ('service', 'auto')
    assert explode_active_name(asm) == 'auto'
    assert chrome.kinds == ('explode',)
    assert applied == ['auto']
    assert status[-1] == STATUS_APPLY.format(name='auto')
    assert STATUS_APPLY.format(name='auto') == 'Exploded view: auto.'
    assert chrome.undo() is True
    assert held['text'] == source_before == _ASM_SOURCE
    assert explode_active_name(asm) == 'service'
    assert explode_view_rows(asm) == ('service',)
    assert chrome.redo() is True
    assert explode_active_name(asm) == 'auto'
    assert explode_view_rows(asm) == ('service', 'auto')
    assert 'auto_explode' in held['text']
    assert chrome.kinds == ('explode',)


def test_duplicate_name_and_invalid_distance_unchanged(panel):
    asm, held, applied, status = _armed_panel(panel)
    panel.apply_auto_explode(name='auto')
    before = held['text']
    rows = panel.row_names()
    with pytest.raises(ValueError) as dup:
        panel.apply_auto_explode(name='auto')
    assert str(dup.value) == REFUSE_DUPLICATE.format(name='auto')
    assert str(dup.value) == "Explode view 'auto' already exists."
    assert panel.row_names() == rows
    assert held['text'] == before
    with pytest.raises(ValueError) as dist:
        panel.apply_auto_explode(name='auto_2', distance=0)
    assert str(dist.value) == REFUSE_DISTANCE
    assert str(dist.value) == (
        'Explode step distance must be a positive finite length.')
    assert panel.row_names() == rows
    assert held['text'] == before
    assert applied == ['auto']
    assert status[-1] == STATUS_APPLY.format(name='auto')


def test_push_raise_does_not_signal_success(panel):
    class _NoPush:
        pass

    asm, held, applied, status = _armed_panel(
        panel, chrome=_NoPush())
    before_poses = _poses(asm)
    before_hash = explode_state_hash(asm)
    with pytest.raises(TypeError) as info:
        panel.apply_auto_explode()
    assert str(info.value) == 'Explode chrome stack has no push().'
    assert applied == []
    assert status == []
    assert explode_view_rows(asm) == ('service',)
    assert explode_active_name(asm) == 'service'
    assert panel.is_row_bold('service') is True
    assert held['text'] == _ASM_SOURCE
    assert 'auto' not in explode_view_rows(asm)
    _assert_poses(asm, before_poses)
    assert explode_state_hash(asm) == before_hash
    assert panel._caption.text() == STATUS_REFUSE.format(
        detail='Explode chrome stack has no push().')
    assert panel._caption.text() == (
        'Exploded Views: Explode chrome stack has no push().')


def test_direct_valueerror_sets_the_caption(panel):
    asm, held, applied, status = _armed_panel(panel)
    with pytest.raises(ValueError) as empty:
        panel.apply_auto_explode(name='')
    assert str(empty.value) == REFUSE_EMPTY_NAME
    assert str(empty.value) == 'Explode view name is empty.'
    assert panel._caption.text() == REFUSE_EMPTY_NAME
    assert panel._caption.text() == 'Explode view name is empty.'
    assert explode_view_rows(asm) == ('service',)
    assert explode_active_name(asm) == 'service'
    assert held['text'] == _ASM_SOURCE
    assert applied == []
    assert status == []

    with pytest.raises(ValueError) as dup:
        panel.apply_auto_explode(name='service')
    assert str(dup.value) == REFUSE_DUPLICATE.format(name='service')
    assert str(dup.value) == "Explode view 'service' already exists."
    assert panel._caption.text() == "Explode view 'service' already exists."
    assert panel._caption.text() == REFUSE_DUPLICATE.format(name='service')
    assert explode_view_rows(asm) == ('service',)
    assert held['text'] == _ASM_SOURCE
    assert applied == []

    with pytest.raises(ValueError) as dist:
        panel.apply_auto_explode(name='auto_2', distance=0)
    assert str(dist.value) == REFUSE_DISTANCE
    assert str(dist.value) == (
        'Explode step distance must be a positive finite length.')
    assert panel._caption.text() == REFUSE_DISTANCE
    assert panel._caption.text() == (
        'Explode step distance must be a positive finite length.')
    assert explode_view_rows(asm) == ('service',)
    assert held['text'] == _ASM_SOURCE
    assert applied == []


def test_rebuild_raise_does_not_leave_a_phantom_undo(panel):
    chrome = ChromeUndoStack()
    asm, held, applied, status = _armed_panel(
        panel, exploded=False, chrome=chrome)
    panel.apply_named_view('service', record=True)
    assert chrome.kinds == ('explode',)
    before_kinds = chrome.kinds
    before_peek = chrome.peek_undo()
    before_poses = _poses(asm)
    before_source = held['text']
    real = panel._rebuild
    calls = {'n': 0}

    def flaky():
        calls['n'] += 1
        if calls['n'] == 1:
            raise RuntimeError('rebuild boom')
        return real()

    panel._rebuild = flaky
    try:
        with pytest.raises(RuntimeError) as info:
            panel.apply_auto_explode()
    finally:
        panel._rebuild = real
    assert str(info.value) == 'rebuild boom'
    assert chrome.kinds == before_kinds == ('explode',)
    assert chrome.peek_undo() is before_peek
    assert explode_view_rows(asm) == ('service',)
    assert explode_active_name(asm) == 'service'
    assert panel.is_row_bold('service') is True
    assert held['text'] == before_source == _ASM_SOURCE
    assert applied == ['service']
    assert 'auto' not in explode_view_rows(asm)
    _assert_poses(asm, before_poses)
    assert status[-1] == STATUS_APPLY.format(name='service')


def test_esc_drops_the_form_and_does_not_write(panel):
    asm, held, applied, status = _armed_panel(panel)
    panel.begin_auto_explode()
    assert panel._auto_form.isHidden() is False
    key = QKeyEvent(
        QEvent.Type.KeyPress,
        Qt.Key.Key_Escape,
        Qt.KeyboardModifier.NoModifier,
    )
    assert panel.eventFilter(panel._auto_name, key) is True
    assert panel._auto_open is False
    assert panel._auto_form.isHidden() is True
    assert held['text'] == _ASM_SOURCE
    assert explode_view_rows(asm) == ('service',)
    assert applied == []
    assert status == []
    assert explode_active_name(asm) == 'service'
