"""
tests/test_ui_l39_mate_remedy_first.py
======================================
Mate refusals lead with the remedy (#4236 UXC F4, #4232 UXC F1) and a
live Path Mate pick moves an untouched role off the picked component
(#4232 UXC F4).

At 26 px / DPI 144 on a 533x533 screen, with the frame parked at the
bottom edge, the note scroller shows only its first lines. The shared
pin: the note's first sentence starts with the action verb and, wrapped
at the label width, fits inside the scroller viewport at scroll 0. Width,
Symmetric and Path Mate are driven through real preselects and seeds.

Fails on main by assertion (main leads with "The picked face" and "That
edge"; a live vertex pick on the Path component shows SAME_PART). DPI
144 and DejaVu-only cells relaunch this file's own node in a
subprocess. No display marker.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PyQt6')

from PyQt6.QtCore import QPoint, QRect, Qt  # noqa: E402
from PyQt6.QtGui import QFontMetrics, QScreen  # noqa: E402

from . import test_ui_l39_path_mate as pm  # noqa: E402
from . import test_ui_l39_symmetric_mate as sym  # noqa: E402
from . import test_ui_l39_width_mate as wid  # noqa: E402
from .test_ui_l39_path_mate import (  # noqa: E402,F401
    _chrome,
    _click,
    _dejavu,
    _load_assembly,
    _open_dialog,
    _park_at_bottom,
    _process_dpi,
    _relaunch,
    _require_api,
    _settle,
    _set,
    _stub_edges,
    _teardown,
    _texts,
    _write_stack,
    qapp,
    strip,
    window,
)

try:
    from kenforma.ui.product_path_mate import (  # noqa: E402
        CURVED_EDGE,
        NOT_A_VERTEX_OR_EDGE,
        PICK_NO_EDGES,
        PICKED_PATH,
        PICKED_POINT,
        SAME_PART,
    )
except ImportError:  # pragma: no cover - collection on a tree without it
    CURVED_EDGE = NOT_A_VERTEX_OR_EDGE = PICK_NO_EDGES = ''
    PICKED_PATH = PICKED_POINT = SAME_PART = ''

VERBS = ('Choose ', 'Pick ', 'Type ')
EDGE_FIRST = {
    'width': (('box_a', '+X.e0'), ('box_b', '+Z')),
    'symmetric': (('box_a', '+X.e0'), ('box_b', '+Z'), ('box_c', '-Z')),
}


def _first_sentence(text: str) -> str:
    head, dot, _rest = text.partition('. ')
    return head + ('.' if dot else '')


def _assert_remedy_visible(dialog):
    """First sentence leads with a verb and fits the scroller at scroll 0."""
    note = dialog._note
    text = strip(note.text())
    assert text, 'expected a refusal note'
    first = _first_sentence(text)
    assert first.startswith(VERBS), (
        f'note must lead with the remedy; first sentence {first!r}')
    scroll = dialog._note_scroll
    assert scroll is not None, 'note must sit in a scroll area'
    assert scroll.verticalScrollBar().value() == 0
    port = scroll.viewport()
    body = note.contentsRect()
    need = QFontMetrics(note.font()).boundingRect(
        QRect(0, 0, body.width(), 100000),
        int(Qt.TextFlag.TextWordWrap), first).height()
    top = note.mapTo(port, QPoint(0, body.top())).y()
    assert top >= 0 and top + need <= port.height(), (
        f'first sentence {first!r} needs {need} px from y={top} but the '
        f'note viewport is {port.height()} px tall (label width '
        f'{body.width()})')


def _open_refusing(kind, window, qapp, tmp_path, monkeypatch):
    if kind in EDGE_FIRST:
        mod = wid if kind == 'width' else sym
        dest, _source = mod._write_stack(tmp_path)
        mod._load_assembly(window, qapp, dest)
        mod._preselect(window, EDGE_FIRST[kind])
        dialog = mod._open_dialog(window, qapp)
        assert "'+X.e0'" in strip(dialog._note.text())
        return dialog
    _stub_edges(monkeypatch)
    dest, _source = _write_stack(tmp_path)
    _load_assembly(window, qapp, dest)
    pm.TestOpenSeed._seed(window, 'box_a', (40.0, 30.0, 10.0),
                          edge='Round.edge_0')
    dialog = _open_dialog(window, qapp)
    assert strip(dialog._note.text()) == CURVED_EDGE.format(inst='box_a')
    return dialog


def _on_533(kind, window, qapp, tmp_path, monkeypatch, *, live_grow):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    _chrome(qapp, '13px' if live_grow else '26px')
    dialog = _open_refusing(kind, window, qapp, tmp_path, monkeypatch)
    try:
        _settle(qapp, 8)
        if live_grow:
            _chrome(qapp, '26px')
            _settle(qapp, 8)
        _park_at_bottom(dialog, qapp)
        assert dialog._ok.isEnabled() is False
        _assert_remedy_visible(dialog)
        if kind == 'path':
            for text in (NOT_A_VERTEX_OR_EDGE.format(inst='box_a'),
                         PICK_NO_EDGES.format(inst='box_a')):
                dialog.set_status(text)
                _settle(qapp, 8)
                _assert_remedy_visible(dialog)
    finally:
        _teardown(dialog)


KINDS = ('width', 'symmetric', 'path')


class TestRemedyFirstOn533:
    """26 px / DPI 144 / 533x533, frame parked at the bottom edge."""

    @pytest.mark.parametrize('kind', KINDS)
    @pytest.mark.parametrize('live_grow', (False, True),
                             ids=('fresh26', 'live13to26'))
    def test_box_fonts(self, kind, live_grow, window, qapp, tmp_path,
                       monkeypatch, request):
        _require_api()
        if _process_dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144)
            return
        _on_533(kind, window, qapp, tmp_path, monkeypatch,
                live_grow=live_grow)

    @pytest.mark.parametrize('kind', KINDS)
    @pytest.mark.parametrize('live_grow', (False, True),
                             ids=('fresh26', 'live13to26'))
    def test_dejavu(self, kind, live_grow, window, qapp, tmp_path,
                    monkeypatch, request):
        _require_api()
        if _process_dpi() != 144 or not _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=True)
            return
        _on_533(kind, window, qapp, tmp_path, monkeypatch,
                live_grow=live_grow)


class TestLivePickMovesOff:
    """A live pick moves an untouched other role off the picked part."""

    def _open(self, window, qapp, tmp_path, monkeypatch):
        _require_api()
        _stub_edges(monkeypatch)
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        return _open_dialog(window, qapp)

    def test_vertex_on_untouched_path_part_moves_the_path(
            self, window, qapp, tmp_path, monkeypatch):
        dialog = self._open(window, qapp, tmp_path, monkeypatch)
        try:
            assert dialog._path_part.currentData() == 'box_b'
            _click(window, qapp, 'box_b', (40.0, 40.0, 39.95))
            assert dialog._point_part.currentData() == 'box_b'
            assert dialog._path_part.currentData() == 'box_a'
            assert _texts(dialog._point) == ('40', '40', '40')
            note = strip(dialog._note.text())
            assert note == PICKED_POINT.format(inst='box_b'), note
        finally:
            _teardown(dialog)

    def test_edge_on_untouched_point_part_moves_the_point(
            self, window, qapp, tmp_path, monkeypatch):
        dialog = self._open(window, qapp, tmp_path, monkeypatch)
        try:
            assert dialog._point_part.currentData() == 'box_a'
            _click(window, qapp, 'box_a', (20.0, 0.0, 40.0),
                   edge='Box.top.edge_0')
            assert dialog._path_part.currentData() == 'box_a'
            assert dialog._point_part.currentData() == 'box_b'
            assert _texts(dialog._point) == ('0', '0', '0')
            note = strip(dialog._note.text())
            assert note == PICKED_PATH.format(inst='box_a'), note
        finally:
            _teardown(dialog)

    def test_typed_path_is_never_moved(
            self, window, qapp, tmp_path, monkeypatch):
        dialog = self._open(window, qapp, tmp_path, monkeypatch)
        try:
            dialog._start[2].setText('40')
            _settle(qapp, 2)
            _click(window, qapp, 'box_b', (40.0, 40.0, 39.95))
            assert dialog._point_part.currentData() == 'box_b'
            assert dialog._path_part.currentData() == 'box_b'
            assert SAME_PART in strip(dialog._note.text())
        finally:
            _teardown(dialog)

    def test_chosen_point_part_is_never_moved(
            self, window, qapp, tmp_path, monkeypatch):
        dialog = self._open(window, qapp, tmp_path, monkeypatch)
        try:
            _set(dialog._point_part, 'box_b')
            _set(dialog._point_part, 'box_a')
            dialog._point[0].setText('5')
            _settle(qapp, 2)
            _click(window, qapp, 'box_a', (20.0, 0.0, 40.0),
                   edge='Box.top.edge_0')
            assert dialog._point_part.currentData() == 'box_a'
            assert dialog._path_part.currentData() == 'box_a'
            assert SAME_PART in strip(dialog._note.text())
        finally:
            _teardown(dialog)

    def test_combo_activated_point_is_never_moved(
            self, window, qapp, tmp_path, monkeypatch):
        """Re-choosing Point (activated) with no field edit marks it touched."""
        dialog = self._open(window, qapp, tmp_path, monkeypatch)
        try:
            _set(dialog._point_part, 'box_b')
            dialog._point_part.activated.emit(
                dialog._point_part.currentIndex())
            _set(dialog._point_part, 'box_a')
            dialog._point_part.activated.emit(
                dialog._point_part.currentIndex())
            _settle(qapp, 2)
            assert _texts(dialog._point) == ('0', '0', '0')
            _click(window, qapp, 'box_a', (20.0, 0.0, 40.0),
                   edge='Box.top.edge_0')
            assert dialog._point_part.currentData() == 'box_a'
            assert dialog._path_part.currentData() == 'box_a'
            assert SAME_PART in strip(dialog._note.text())
        finally:
            _teardown(dialog)


class TestSeededRoleIsNeverMoved:
    """A role the open-time seed filled from a pick is user-set."""

    def _open_seeded(self, window, qapp, tmp_path, monkeypatch, inst,
                     world, edge=None):
        _require_api()
        _stub_edges(monkeypatch)
        dest, _source = _write_stack(tmp_path)
        _load_assembly(window, qapp, dest)
        if edge is None:
            _click(window, qapp, inst, world)
        else:
            _click(window, qapp, inst, world, edge=edge)
        return _open_dialog(window, qapp)

    def test_seeded_point_is_never_moved(
            self, window, qapp, tmp_path, monkeypatch):
        dialog = self._open_seeded(
            window, qapp, tmp_path, monkeypatch, 'box_a', (0.0, 0.0, 40.0))
        try:
            assert dialog._point_part.currentData() == 'box_a'
            assert _texts(dialog._point) == ('0', '0', '40')
            _click(window, qapp, 'box_a', (20.0, 0.0, 40.0),
                   edge='Box.top.edge_0')
            assert dialog._path_part.currentData() == 'box_a'
            assert dialog._point_part.currentData() == 'box_a'
            assert SAME_PART in strip(dialog._note.text())
        finally:
            _teardown(dialog)

    def test_seeded_path_is_never_moved(
            self, window, qapp, tmp_path, monkeypatch):
        dialog = self._open_seeded(
            window, qapp, tmp_path, monkeypatch, 'box_b', (20.0, 0.0, 40.0),
            edge='Box.top.edge_0')
        try:
            assert dialog._path_part.currentData() == 'box_b'
            assert _texts(dialog._start) == ('0', '0', '40')
            _click(window, qapp, 'box_b', (40.0, 40.0, 39.95))
            assert dialog._point_part.currentData() == 'box_b'
            assert dialog._path_part.currentData() == 'box_b'
            assert SAME_PART in strip(dialog._note.text())
        finally:
            _teardown(dialog)
