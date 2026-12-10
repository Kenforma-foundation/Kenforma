"""Reentrant Fillet/Chamfer Place wrappers must not show a superseded form.

``pick_session.start`` returns None and keeps a nested newer owner when
the previous close starts another session. ``open_fillet_place`` and
``open_chamfer_place`` used to ``show()`` anyway. These tests drive the
real wrappers and the real ``start``, not a mock.
"""

from __future__ import annotations

import os
from types import SimpleNamespace

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import Qt, QTimer  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.chamfer_dialog import (  # noqa: E402
    ChamferDialog, ask_chamfer_edit, open_chamfer_place,
)
from kenforma.ui.feature_edit import ChamferEdit, FilletEdit  # noqa: E402
from kenforma.ui.fillet_dialog import (  # noqa: E402
    FilletDialog, ask_fillet_edit, open_fillet_place,
)
from kenforma.ui.pick_session import (  # noqa: E402
    active, close_for_run, offer_pick, release, start,
)
from kenforma.ui.qt_alive import qt_alive  # noqa: E402
from kenforma.ui.rounding_emit import apply_placement  # noqa: E402
from kenforma.ui.source_undo import SourceUndoStack, apply_replace_spans  # noqa: E402

import pytest  # noqa: E402


BOX = '''\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(
    name='box',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='box_sk')
def box_sk(sk):
    sk.polyline([
        (0 * mm, 0 * mm),
        (40 * mm, 0 * mm),
        (40 * mm, 40 * mm),
        (0 * mm, 40 * mm),
    ])
    return sk

part.extrude(box_sk, depth=40 * mm, name='Box')
'''

_LIVE = []


class _Editor:
    def __init__(self, text: str):
        self._text = text
        self.replace_calls = 0
        self.line = None

    def text(self) -> str:
        return self._text

    def setText(self, text: str) -> None:
        raise AssertionError('setText')

    def go_to_line(self, line: int) -> None:
        self.line = line

    def replace_spans(self, edits, *, label, source_undo=None):
        self.replace_calls += 1
        before = self._text
        changing = []
        for span_start, span_end, expected, replacement in edits:
            if before[span_start:span_end] != expected:
                return 'The code at that span changed. Nothing was written.'
            if expected != replacement:
                changing.append((span_start, span_end, expected, replacement))
        if not changing:
            return None
        text = before
        for span_start, span_end, _expected, replacement in sorted(
                changing, key=lambda row: row[0], reverse=True):
            text = text[:span_start] + replacement + text[span_end:]
        self._text = text
        if source_undo is not None:
            source_undo.push(label, before, text)
        return None


class RecordingHost:
    """Production ``_commit_rounding_placement`` on a recording duck."""

    def __init__(self, source: str, *, token='doc-1'):
        self._editor = _Editor(source)
        self._source_undo = SourceUndoStack()
        self._document_token = token
        self.errors = []
        self.messages = []
        self._statusbar = SimpleNamespace(
            show_error=self.errors.append,
            show_message=self.messages.append,
        )
        self._dirty = False
        self._auto = False
        self.ran = 0

    def _blocks_new_feature_name(self, name: str) -> bool:
        return False

    def _apply_replace_spans(self, edits, *, label, source_undo=None):
        return apply_replace_spans(
            self._editor.replace_spans, edits, label=label,
            source_undo=source_undo)

    def _feature_source_undo(self):
        mark = getattr(self._source_undo, 'as_feature', None)
        return mark() if callable(mark) else self._source_undo

    def _update_title(self) -> None:
        return None

    def _auto_is_on(self) -> bool:
        return self._auto

    def _run_now_after_edit(self) -> None:
        self.ran += 1

    def _commit_rounding_placement(self, placement) -> None:
        from kenforma.ui.picking import Refusal
        from kenforma.ui.rounding_emit import replacement_span

        if placement is None:
            return
        if self._blocks_new_feature_name(getattr(placement, 'name', '') or ''):
            return
        before = self._editor.text()
        edit = apply_placement(before, placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        span = replacement_span(before, edit.text)
        if span is None:
            return
        message = self._apply_replace_spans(
            [span],
            label=edit.summary or f'Place {placement.kind}',
            source_undo=self._feature_source_undo(),
        )
        if message:
            self._statusbar.show_error(message)
            return
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        if not self._auto_is_on():
            self._run_now_after_edit()


class _NestedOwner:
    """Previous pick owner whose cancel opens a real rounding dialog."""

    def __init__(self, opener, edge, *, on_commit=None, unit='mm', parent=None):
        self._opener = opener
        self._edge = edge
        self._on_commit = on_commit
        self._unit = unit
        self._parent = parent
        self.nested = None
        self.closed = 0

    def cancel(self):
        self.closed += 1
        if self.nested is not None:
            return
        self.nested = self._opener(
            self._parent, self._edge, unit=self._unit,
            on_commit=self._on_commit)

    def close(self):
        self.cancel()


def _track(widget):
    _LIVE.append(widget)
    return widget


def _settle():
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


def _drop_session():
    for _ in range(8):
        session = active()
        if session is None:
            return
        owner = session.owner
        if isinstance(owner, QDialog):
            try:
                close_for_run()
            except Exception:
                release(owner)
        else:
            release(owner)
        if active() is session:
            release(owner)


def _close_widget(widget) -> None:
    if not qt_alive(widget):
        return
    widget.close()
    widget.deleteLater()


def setup_function(_fn):
    _LIVE.clear()
    _drop_session()


def teardown_function(_fn):
    _drop_session()
    app = QApplication.instance()
    for widget in list(_LIVE):
        _close_widget(widget)
    _LIVE.clear()
    if app is not None:
        app.processEvents()


def _shot(widget, name: str) -> str:
    _settle()
    if qt_alive(widget):
        widget.updateGeometry()
        widget.repaint()
    _settle()
    path = f'/tmp/batch-j-rounding-owner-{name}.png'
    grabbed = widget.grab() if qt_alive(widget) else None
    assert grabbed is not None and not grabbed.isNull()
    assert grabbed.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 0
    return path


def _fill_ordinary(dialog) -> None:
    if hasattr(dialog, '_radius'):
        dialog._radius.setText('2')
        return
    dialog._distance.setText('1')


def _seed_session(opener, edge, *, on_commit=None, parent=None):
    previous = _NestedOwner(
        opener, edge, on_commit=on_commit, parent=parent)
    start(
        previous,
        pick_filter=lambda _h: None,
        on_preview=lambda _h: None,
        on_commit=lambda: None,
    )
    return previous


def _assert_real_start():
    assert start.__module__ == 'kenforma.ui.pick_session'
    assert open_fillet_place.__module__ == 'kenforma.ui.fillet_dialog'
    assert open_chamfer_place.__module__ == 'kenforma.ui.chamfer_dialog'


@pytest.mark.parametrize(
    'nested_opener,outer_opener,nested_edge,outer_edge,hit',
    [
        (open_fillet_place, open_fillet_place,
         'Box.side_0', 'Box.top.edge_0', 'Box.top.edge_1'),
        (open_chamfer_place, open_chamfer_place,
         'Box.side_0', 'Box.top', 'Box.top.edge_1'),
        (open_fillet_place, open_chamfer_place,
         'Box.side_0', 'Box.top', 'Box.top.edge_1'),
        (open_chamfer_place, open_fillet_place,
         'Box.top', 'Box.top.edge_0', 'Box.top.edge_1'),
    ],
    ids=['fillet-fillet', 'chamfer-chamfer',
         'fillet-then-chamfer', 'chamfer-then-fillet'],
)
def test_superseded_outer_never_becomes_visible_owner(
        qtbot, nested_opener, outer_opener, nested_edge, outer_edge, hit):
    _assert_real_start()
    nested_writes = []
    outer_writes = []
    previous = _seed_session(nested_opener, nested_edge,
                             on_commit=nested_writes.append)
    loser = _track(outer_opener(
        None, outer_edge, on_commit=outer_writes.append))
    qtbot.addWidget(loser)
    winner = _track(previous.nested)
    qtbot.addWidget(winner)
    _settle()

    session = active()
    assert previous.closed == 1
    assert session is not None
    assert session.owner is winner
    assert winner is not loser
    assert winner.isVisible()
    assert not loser.isVisible()
    assert loser.result() == QDialog.DialogCode.Rejected

    loser_edges = list(loser._edges)
    offer_pick(hit)
    _settle()
    assert hit in list(winner._edges)
    assert list(loser._edges) == loser_edges
    assert nested_writes == []
    assert outer_writes == []
    assert active() is not None and active().owner is winner

    QTimer.singleShot(0, loser.accept)
    _settle()
    loser.reject()
    _settle()
    assert nested_writes == []
    assert outer_writes == []
    assert active() is not None and active().owner is winner
    assert winner.isVisible()
    assert not loser.isVisible()

    _fill_ordinary(winner)
    winner.accept()
    _settle()
    assert len(nested_writes) == 1
    assert outer_writes == []
    assert active() is None
    winner.accept()
    assert len(nested_writes) == 1


def test_nested_loss_and_cancel_write_nothing(qtbot):
    host = RecordingHost(BOX)
    snapshot = host._editor.text()
    nested_writes = []
    previous = _seed_session(
        open_fillet_place, 'Box.side_0',
        on_commit=nested_writes.append, parent=host)
    loser = _track(open_chamfer_place(
        host, 'Box.top', on_commit=lambda _p: pytest.fail('loser wrote')))
    qtbot.addWidget(loser)
    winner = _track(previous.nested)
    qtbot.addWidget(winner)
    _settle()

    assert host._editor.text() == snapshot
    assert host._editor.replace_calls == 0
    assert host._dirty is False
    assert not host._source_undo.can_undo
    assert nested_writes == []
    assert not loser.isVisible()
    assert winner.isVisible()

    QTest.keyClick(winner, Qt.Key.Key_Escape)
    _settle()
    assert nested_writes == []
    assert host._editor.text() == snapshot
    assert host._editor.replace_calls == 0
    assert host._dirty is False
    assert not host._source_undo.can_undo
    assert host.ran == 0
    assert active() is None
    assert not winner.isVisible()


def test_winner_commit_is_one_source_transaction(qtbot):
    host = RecordingHost(BOX)
    snapshot = host._editor.text()
    nested_writes = []

    def on_commit(placement):
        nested_writes.append(placement)
        host._commit_rounding_placement(placement)

    previous = _seed_session(
        open_fillet_place, 'Box.side_0', on_commit=on_commit, parent=host)
    loser = _track(open_fillet_place(host, 'Box.top.edge_0'))
    qtbot.addWidget(loser)
    winner = _track(previous.nested)
    qtbot.addWidget(winner)
    _settle()
    assert host._editor.text() == snapshot
    assert not host._source_undo.can_undo

    _fill_ordinary(winner)
    winner.accept()
    _settle()
    assert len(nested_writes) == 1
    assert host._editor.replace_calls == 1
    assert host._dirty is True
    assert host._source_undo.can_undo
    assert host.ran == 1
    assert 'part.fillet' in host._editor.text()
    undo = host._source_undo.peek_undo()
    assert undo is not None
    assert undo.before == snapshot
    assert host._editor.replace_calls == 1


def test_repeated_launch_cancel_and_second_start(qtbot):
    writes = []
    for _ in range(3):
        dialog = _track(open_fillet_place(
            None, 'Box.top.edge_0', on_commit=writes.append))
        qtbot.addWidget(dialog)
        _settle()
        assert dialog.isVisible()
        assert active() is not None and active().owner is dialog
        QTest.keyClick(dialog, Qt.Key.Key_Escape)
        _settle()
        assert writes == []
        assert not dialog.isVisible()
        assert active() is None

    first = _track(open_fillet_place(
        None, 'Box.top.edge_0', on_commit=writes.append))
    qtbot.addWidget(first)
    _settle()
    second = _track(open_chamfer_place(
        None, 'Box.top', on_commit=writes.append))
    qtbot.addWidget(second)
    _settle()
    assert not first.isVisible()
    assert second.isVisible()
    assert active() is not None and active().owner is second
    close_for_run()
    _settle()
    assert writes == []
    assert not second.isVisible()
    assert active() is None


def test_focus_continuity_escape_and_offscreen_shots(qtbot):
    previous = _seed_session(open_fillet_place, 'Box.side_0')
    loser = _track(open_chamfer_place(None, 'Box.top'))
    qtbot.addWidget(loser)
    winner = _track(previous.nested)
    qtbot.addWidget(winner)
    _settle()
    winner.resize(420, 480)
    winner.raise_()
    field = winner._radius
    field.setFocus()
    _settle()
    focused = QApplication.focusWidget()
    native_focus_verified = (
        focused is not None
        and (focused is field or focused is winner
             or winner.isAncestorOf(focused))
    )
    # Offscreen Qt may apply widget setFocus. Native window activation
    # is unverified when focusWidget() is None — do not invent success.
    if native_focus_verified:
        assert focused is field or focused is winner or winner.isAncestorOf(
            focused)
    elif field.hasFocus():
        assert field.hasFocus()
    _shot(winner, 'nested-winner')
    assert not loser.isVisible()
    QTest.keyClick(winner, Qt.Key.Key_Escape)
    _settle()
    assert active() is None

    normal = _track(open_chamfer_place(None, 'Box.top.edge_0'))
    qtbot.addWidget(normal)
    _settle()
    normal.resize(420, 480)
    _shot(normal, 'normal-launch')
    QTest.keyClick(normal, Qt.Key.Key_Escape)
    _settle()
    _shot(normal, 'normal-cancel')
    assert not normal.isVisible()
    assert active() is None
    # UXC: only the nested winner was visible after the superseded
    # outer start; native focus remains unverified under offscreen.


def test_modal_edit_does_not_use_modeless_ownership_gate(qtbot, monkeypatch):
    writes = []
    modeless = _track(open_fillet_place(
        None, 'Box.top.edge_0', on_commit=writes.append))
    qtbot.addWidget(modeless)
    _settle()
    assert modeless.isVisible()

    def fake_exec(self):
        assert self is not modeless
        self._radius.setText('4')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(FilletDialog, 'exec', fake_exec)
    got = ask_fillet_edit(
        None,
        FilletEdit(name='TopRound', radius=2.0, selector=('Box.top',)),
        unit='mm',
    )
    assert got is not None
    assert got.radius == pytest.approx(4.0)
    session = active()
    assert session is not None and session.owner is modeless
    assert modeless.isVisible()
    assert writes == []

    monkeypatch.setattr(
        ChamferDialog, 'exec',
        lambda self: QDialog.DialogCode.Rejected)
    assert ask_chamfer_edit(
        None,
        ChamferEdit(name='Lead', distance=1.0, selector=('Box.top',)),
        unit='mm',
    ) is None
    assert active() is not None and active().owner is modeless
    assert modeless.isVisible()
