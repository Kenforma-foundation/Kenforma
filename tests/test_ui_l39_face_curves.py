"""
tests/test_ui_l39_face_curves.py
================================
Ctrl+K Face Curves… — linked UV isolines of one named face into the open
used sketch (l39_306; design held/face_curves_design.md D1-D7 with the
UXC rulings).

Pins: third Sketch row in cmd_73 with its own refusal copy; source faces
of bodies made before the sketch, seeded from the real
``window.selection`` face (non-first row; a body pick seeds nothing; an
unknown face refuses); "Curves along &U / &V" 0-50, default 1/1, 0/0 is
OK-off with plain copy; count changes coalesce into one 0 ms resolve;
ratio note when projection drops curves; all-dropped is OK-off and never
writes; per-direction ghost emphasis on hover / focus / last change;
one write, one undo byte-identical; Cancel / Esc write nothing and clear
the ghost; unique mnemonics; 13 -> 26 -> 13 live == fresh (box and
DejaVu); note >= hfw and buttons clear of the body at 26 px / DPI 144 /
533 parked at the bottom edge (box and DejaVu), plus longer-note cells
parked bottom-right at 13px/96, 14pt/120, 26px/144/533. OCC cells
skip without Open CASCADE. No display marker.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from kenforma.ui.picking import Refusal  # noqa: E402
from kenforma.ui.primary_chrome import COMMAND_REGISTRY, filter_commands  # noqa: E402
from kenforma.ui.sketch_emit import SourceEdit  # noqa: E402
from kenforma.ui.sketch_on_plane import place_on_standard  # noqa: E402

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtCore import QEvent, QRect, Qt  # noqa: E402
from PyQt6.QtGui import QFocusEvent, QKeySequence, QScreen  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QLabel, QSpinBox  # noqa: E402

from .test_ui_l39_linked_curves import (  # noqa: E402,F401
    USED,
    _API,
    _Painter,
    _assert_buttons_clear_of_body,
    _assert_frame_and_buttons_on_screen,
    _assert_note_reaches_hfw,
    _chrome,
    _count_writes,
    _dejavu,
    _discovered,
    _ghost,
    _install_overlay,
    _park_bottom,
    _pen_rgba,
    _plain,
    _process_dpi,
    _relaunch,
    _settle,
    _sit_idle,
    _sit_used,
    _stub_curves,
    _stub_verify,
    _teardown,
    qapp,
    window,
)

try:
    from kenforma.ui.product_linked_curves import (  # noqa: E402
        COUNT_MAX,
        FACE_ASSEMBLY_REFUSAL,
        FACE_NOT_USED,
        FACE_OCC_REQUIRED_PLAIN,
        KEY_FACE_CURVES,
        KEY_INTERSECTION,
        KEY_SILHOUETTE,
        NEED_COUNT,
        NO_SKETCH,
        NOT_USED,
        SOURCE_FACE_LABEL,
        TITLE_FACE_CURVES,
        U_LABEL,
        U_TOOLTIP,
        V_LABEL,
        V_TOOLTIP,
        apply_linked_to_window,
        face_not_listed,
        face_rows,
        face_will_add,
        linked_preview_chains,
        none_would_show,
        plain_error_text,
        refusal_strings,
        sketch_disabled_reason,
        will_add,
    )
    from kenforma.ui.product_linked_curves_dialog import open_linked  # noqa: E402
    from kenforma.ui.sketch_emit import (  # noqa: E402
        apply_linked_curve, linked_curve_call,
    )
    _FACE = _API
except ImportError:
    _FACE = False

FACE = 'face_curves'


def _require_face():
    assert _FACE, 'Face Curves… is missing on this pin'


def _stub_face(monkeypatch, *, n_u=None, n_v=None, merged=None, err=''):
    """Fake ``preview_face_curves``: u / v curves (or n_u / n_v) per side."""
    calls = []

    def fake(_part, ident, _sketch, u, v):
        calls.append((ident, int(u), int(v)))
        if int(u) <= 0 and int(v) <= 0:
            return None, NEED_COUNT
        if err:
            return None, err
        along_u = _stub_curves(
            (int(u) if n_u is None else n_u) if u else 0)
        along_v = tuple(
            c.__class__(kind='line', start=(0.003 * k, 0.0),
                        end=(0.003 * k, 0.01))
            for k, c in enumerate(_stub_curves(
                (int(v) if n_v is None else n_v) if v else 0)))
        total = along_u + along_v
        keep = len(total) if merged is None else int(merged)
        out = total[:keep]
        if not out:
            return (along_u, along_v, ()), none_would_show(int(u) + int(v))
        return (along_u, along_v, out), ''

    for target in ('kenforma.ui.product_linked_curves.preview_face_curves',
                   'kenforma.ui.product_linked_curves_dialog.'
                   'preview_face_curves'):
        monkeypatch.setattr(target, fake)
    return calls


def _open_face(window, qapp):
    _require_face()
    dialog = open_linked(window, FACE)
    assert dialog is not None
    _settle(qapp, 6)
    return dialog


def _note(dialog) -> str:
    return dialog._error or dialog._note.text()


# ── literals / emit (no window) ──────────────────────────────────────────

class TestLiterals:
    def test_labels_and_tooltips(self):
        _require_face()
        assert KEY_FACE_CURVES == 'sketch_face_curves'
        assert TITLE_FACE_CURVES == 'Face Curves…'
        assert SOURCE_FACE_LABEL == 'Source face'
        assert (U_LABEL, V_LABEL) == ('Curves along &U', 'Curves along &V')
        assert U_TOOLTIP == (
            "Evenly spaced curves of constant V, running along the face's "
            'U direction.')
        assert V_TOOLTIP == (
            "Evenly spaced curves of constant U, running along the face's "
            'V direction.')
        assert 'Direction' not in U_LABEL + V_LABEL

    @pytest.mark.parametrize('n,asked,text', [
        (1, 4, "Adds 1 of 4 curves that follow 'Body.lateral' when it "
               'changes. 3 are edge-on to this sketch plane or land on '
               'another curve.'),
        (2, 3, "Adds 2 of 3 curves that follow 'Body.lateral' when it "
               'changes. 1 is edge-on to this sketch plane or lands on '
               'another curve.'),
        (4, 4, "Adds 4 curves that follow 'Body.lateral' when it changes."),
        (6, 4, "Adds 6 curves that follow 'Body.lateral' when it changes."),
        (1, 1, "Adds 1 curve that follows 'Body.lateral' when it changes."),
    ])
    def test_ratio_note(self, n, asked, text):
        _require_face()
        assert face_will_add(n, asked, 'Body.lateral') == text

    def test_none_would_show(self):
        _require_face()
        assert none_would_show(2) == (
            'None of the 2 curves would show: they are edge-on to this '
            'sketch plane. Pick another face or a sketch plane that faces '
            'it.')
        assert none_would_show(1).startswith('The curve would not show: ')
        assert 'Drew 0' not in none_would_show(1) + none_would_show(3)

    def test_refusal_strings_are_plain(self):
        _require_face()
        for text in refusal_strings():
            _plain(text)
        assert NEED_COUNT == 'Set at least one count above 0.'
        assert face_not_listed('Later.top') == (
            "'Later.top' is not a face of a body made before this sketch. "
            'Pick a source face from the list.')

    def test_occ_required_names_face_curves(self):
        _require_face()
        from kenforma.sketch._linked import LinkedError

        exc = LinkedError('needs pythonocc-core', code='occ_required')
        assert plain_error_text(exc, 'Pad.top', FACE) == (
            FACE_OCC_REQUIRED_PLAIN)
        assert 'Intersection' not in FACE_OCC_REQUIRED_PLAIN

    @pytest.mark.parametrize('u,v', [(1, 1), (2, 0), (0, 3), (50, 50)])
    def test_linked_curve_call_counts(self, u, v):
        _require_face()
        assert linked_curve_call(FACE, 'Pad.top', {'u': u, 'v': v}) == (
            f"sk.face_curves('Pad.top', u={u}, v={v})")
        assert linked_curve_call('silhouette', 'Pad') == "sk.silhouette('Pad')"


class TestEmit:
    def test_apply_writes_face_curves(self):
        _require_face()
        edit = apply_linked_curve(
            USED, place_on_standard('xz'), FACE, 'Pad.top',
            params={'u': 2, 'v': 1})
        assert isinstance(edit, SourceEdit), edit
        body = edit.text.split('def cut_profile(sk):\n', 1)[1]
        assert "sk.face_curves('Pad.top', u=2, v=1)" in body.split(
            'return sk', 1)[0]
        assert 'face curve' in edit.summary


# ── discovery / gates ────────────────────────────────────────────────────

class TestDiscovery:
    def test_third_row_same_module(self):
        _require_face()
        found = {cmd.spec.key: cmd for cmd in _discovered()}
        assert KEY_FACE_CURVES in found
        spec = found[KEY_FACE_CURVES].spec
        assert spec.title == TITLE_FACE_CURVES
        assert spec.group == 'Sketch'
        assert spec.contexts == frozenset(('part',))
        assert found[KEY_FACE_CURVES].origin.endswith('.cmd_73_linked_curves')

    @pytest.mark.parametrize('query', [
        'face curves', 'isoparametric', 'uv curves', 'mesh curves',
        'iso curves'])
    def test_palette_keywords(self, query):
        _require_face()
        specs = [row.spec for row in _discovered()] + list(COMMAND_REGISTRY)
        rows = filter_commands(query, specs)
        assert rows and rows[0].title == TITLE_FACE_CURVES, (
            query, [r.title for r in rows[:3]])

    def test_gates_name_face_curves(self, window, qapp):
        _require_face()
        found = {cmd.spec.key: cmd for cmd in _discovered()}
        face = found[KEY_FACE_CURVES]
        window._editor.setText(USED)
        _settle(qapp)
        assert face.disabled_reason(window) == NO_SKETCH
        _sit_idle(window, qapp)
        assert face.disabled_reason(window) == FACE_NOT_USED
        assert face.spec.enabled(window) is False
        for key in (KEY_INTERSECTION, KEY_SILHOUETTE):
            assert found[key].disabled_reason(window) == NOT_USED
        _sit_used(window, qapp)
        assert face.disabled_reason(window) == ''
        assert face.spec.enabled(window) is True
        from types import SimpleNamespace

        asm = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=object()),
            _viewport=SimpleNamespace(sketch_plane=object()),
            _sitting_feature_pin=lambda: object(),
        )
        assert sketch_disabled_reason(asm, FACE) == FACE_ASSEMBLY_REFUSAL


# ── source faces / seed ──────────────────────────────────────────────────

class TestSource:
    def test_rows_are_faces_of_earlier_bodies(self, window, qapp):
        _require_face()
        _sit_used(window, qapp)
        idents = [value for _label, value in face_rows(window)]
        assert 'Pad.top' in idents and 'Boss.top' in idents
        assert all(i.split('.', 1)[0] in ('Pad', 'Boss') for i in idents)
        assert not any(i.startswith('Cut1.') for i in idents)

    def test_seed_from_picked_face_non_first(self, window, qapp, monkeypatch):
        _stub_face(monkeypatch)
        _sit_used(window, qapp)
        window.selection.replace(None, 'Pad.top')
        dialog = _open_face(window, qapp)
        try:
            assert dialog._source.currentIndex() > 0
            assert dialog._source.currentData() == 'Pad.top'
            assert dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    def test_body_pick_seeds_nothing(self, window, qapp, monkeypatch):
        _stub_face(monkeypatch)
        _sit_used(window, qapp)
        window.selection.replace(None, 'Pad')
        dialog = _open_face(window, qapp)
        try:
            assert dialog._source.currentIndex() == 0
            assert not dialog._unknown
        finally:
            _teardown(dialog)

    def test_unknown_face_refuses(self, window, qapp, monkeypatch):
        _stub_face(monkeypatch)
        _sit_used(window, qapp)
        window.selection.replace(None, 'Cut1.bottom')
        dialog = _open_face(window, qapp)
        try:
            assert _note(dialog) == face_not_listed('Cut1.bottom')
            assert not dialog._ok.isEnabled()
            _plain(_note(dialog))
        finally:
            _teardown(dialog)


# ── counts / notes ───────────────────────────────────────────────────────

class TestCounts:
    def test_defaults_and_clamp(self, window, qapp, monkeypatch):
        _stub_face(monkeypatch)
        _sit_used(window, qapp)
        dialog = _open_face(window, qapp)
        try:
            for spin, tip in ((dialog._u, U_TOOLTIP), (dialog._v, V_TOOLTIP)):
                assert isinstance(spin, QSpinBox)
                assert (spin.minimum(), spin.maximum()) == (0, COUNT_MAX)
                assert spin.value() == 1
                assert spin.toolTip() == tip
                spin.setValue(99)
                assert spin.value() == COUNT_MAX
        finally:
            _teardown(dialog)

    def test_zero_zero_disables_ok_with_plain_copy(
            self, window, qapp, monkeypatch):
        calls = _stub_face(monkeypatch)
        _sit_used(window, qapp)
        dialog = _open_face(window, qapp)
        try:
            dialog._u.setValue(0)
            _settle(qapp, 4)
            asked = len(calls)
            dialog._v.setValue(0)
            _settle(qapp, 4)
            assert len(calls) == asked, 'no kernel resolve for 0/0'
            assert _note(dialog) == NEED_COUNT
            assert not dialog._ok.isEnabled()
            dialog._v.setValue(2)
            _settle(qapp, 4)
            assert dialog._ok.isEnabled()
            assert dialog._note.text() == will_add(2, dialog._source.currentData())
        finally:
            _teardown(dialog)

    def test_held_arrow_coalesces_to_one_resolve(
            self, window, qapp, monkeypatch):
        calls = _stub_face(monkeypatch)
        _sit_used(window, qapp)
        dialog = _open_face(window, qapp)
        try:
            opened = len(calls)
            for value in range(2, 9):
                dialog._u.setValue(value)
            assert len(calls) == opened
            _settle(qapp, 4)
            assert len(calls) == opened + 1
            assert calls[-1][1:] == (8, 1)
        finally:
            _teardown(dialog)

    def test_ratio_note_when_curves_drop(self, window, qapp, monkeypatch):
        _stub_face(monkeypatch, n_u=3, n_v=1, merged=1)
        _sit_used(window, qapp)
        window.selection.replace(None, 'Pad.top')
        dialog = _open_face(window, qapp)
        try:
            dialog._u.setValue(3)
            _settle(qapp, 4)
            assert dialog._note.text() == face_will_add(1, 4, 'Pad.top')
            assert dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    def test_all_dropped_is_ok_off_and_never_writes(
            self, window, qapp, monkeypatch):
        _stub_face(monkeypatch, n_u=0, n_v=0)
        _stub_verify(monkeypatch, ok=True)
        _sit_used(window, qapp)
        _install_overlay(window, monkeypatch)
        window.selection.replace(None, 'Pad.top')
        writes = _count_writes(window)
        dialog = _open_face(window, qapp)
        try:
            assert _note(dialog) == none_would_show(2)
            assert not dialog._ok.isEnabled()
            assert _ghost(window).linked_preview == ()
            refused = apply_linked_to_window(
                window, FACE, 'Pad.top', params={'u': 1, 'v': 1})
            assert isinstance(refused, Refusal)
            assert str(refused) == none_would_show(2)
            assert writes == []
        finally:
            _teardown(dialog)


# ── emphasis ─────────────────────────────────────────────────────────────

class TestEmphasis:
    def test_direction_in_play_is_emphasised(self, window, qapp, monkeypatch):
        _stub_face(monkeypatch)
        _sit_used(window, qapp)
        _install_overlay(window, monkeypatch)
        dialog = _open_face(window, qapp)
        try:
            ghost = _ghost(window)
            assert dialog.emphasis() == ''
            assert len(ghost.linked_preview) == 2
            assert ghost.linked_preview_dim == ()
            dialog._u.setValue(2)
            _settle(qapp, 4)
            assert dialog.emphasis() == 'u'
            u_chains = linked_preview_chains(_stub_curves(2))
            assert ghost.linked_preview == u_chains
            assert len(ghost.linked_preview_dim) == 1
            assert ghost.linked_emphasis is True
            QApplication.sendEvent(
                dialog._v, QFocusEvent(QEvent.Type.FocusIn))
            assert dialog.emphasis() == 'v'
            assert len(ghost.linked_preview) == 1
            assert ghost.linked_preview_dim == u_chains
            QApplication.sendEvent(dialog._u, QEvent(QEvent.Type.Enter))
            assert dialog.emphasis() == 'u'
            QApplication.sendEvent(dialog._u, QEvent(QEvent.Type.Leave))
            assert dialog.emphasis() == 'v'
            dialog._cancel.click()
            _settle(qapp, 4)
            assert ghost.linked_preview == ()
            assert ghost.linked_preview_dim == ()
        finally:
            _teardown(dialog)

    def test_dim_and_emphasis_pens(self, qapp, monkeypatch):
        _require_face()
        from kenforma.ui import sketch_draw
        from kenforma.ui import sketch_overlay as so

        overlay = so.SketchOverlay()
        monkeypatch.setattr(so, '_project', lambda *a: (1.0, 2.0))
        monkeypatch.setattr(
            sketch_draw, 'world_from_uv', lambda f, u, v: (u, v, 0.0))
        overlay._active_frame = object()
        chain = (((0.0, 0.0), (0.01, 0.0)),)
        overlay.set_linked_preview(chain, chain, emphasized=True)
        painter = _Painter()
        overlay._draw_linked_preview(painter, None, 100, 100)
        overlay.set_linked_preview(())
        assert overlay.linked_preview_dim == ()
        overlay.deleteLater()
        dim, bold = painter.pens
        ink = so.sketch_color('driven')
        assert so.LINKED_DIM_ALPHA == 215
        assert so.LINKED_EMPHASIS_WIDTH == 3.0
        assert so.LINKED_DIM_DASH == (2, 4)
        assert _pen_rgba(dim)[:3] == (ink.red(), ink.green(), ink.blue())
        assert _pen_rgba(dim)[3] == so.LINKED_DIM_ALPHA < ink.alpha()
        assert _pen_rgba(bold)[3] == ink.alpha() == 255
        assert dim.widthF() == 1.5
        assert bold.widthF() == so.LINKED_EMPHASIS_WIDTH > dim.widthF()
        assert tuple(dim.dashPattern()) == tuple(
            float(x) for x in so.LINKED_DIM_DASH)
        assert dim.style() == Qt.PenStyle.CustomDashLine
        assert bold.style() == Qt.PenStyle.DashLine


# ── write / cancel ───────────────────────────────────────────────────────

class TestApply:
    def test_ok_writes_once_and_one_undo_restores(
            self, window, qapp, monkeypatch):
        _stub_face(monkeypatch)
        calls = _stub_verify(monkeypatch, ok=True)
        _sit_used(window, qapp)
        window.selection.replace(None, 'Boss.top')
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open_face(window, qapp)
        try:
            dialog._u.setValue(2)
            _settle(qapp, 4)
            dialog._ok.click()
            _settle(qapp, 6)
            assert calls and calls[0]['use_cache'] is False
            assert len(writes) == 1
            assert "sk.face_curves('Boss.top', u=2, v=1)" in (
                window._editor.text())
        finally:
            _teardown(dialog)
        window._editor.undo()
        _settle(qapp, 4)
        assert window._editor.text() == before

    def test_ok_before_the_timer_uses_the_new_counts(
            self, window, qapp, monkeypatch):
        calls = _stub_face(monkeypatch)
        _stub_verify(monkeypatch, ok=True)
        _sit_used(window, qapp)
        window.selection.replace(None, 'Boss.top')
        dialog = _open_face(window, qapp)
        try:
            dialog._v.setValue(3)
            dialog._apply_and_close = None
            result = dialog._apply('Boss.top')
            assert isinstance(result, SourceEdit), result
            assert "sk.face_curves('Boss.top', u=1, v=3)" in result.text
            assert calls[-1][1:] == (1, 3)
        finally:
            _teardown(dialog)

    def test_open_then_ok_resolves_once(self, window, qapp, monkeypatch):
        calls = _stub_face(monkeypatch)
        _stub_verify(monkeypatch, ok=True)
        _sit_used(window, qapp)
        window.selection.replace(None, 'Boss.top')
        dialog = _open_face(window, qapp)
        try:
            opened = len(calls)
            dialog._ok.click()
            _settle(qapp, 6)
            assert len(calls) == opened
        finally:
            _teardown(dialog)

    @pytest.mark.parametrize('how', ['cancel', 'escape'])
    def test_cancel_writes_nothing(self, window, qapp, monkeypatch, how):
        _stub_face(monkeypatch)
        _sit_used(window, qapp)
        _install_overlay(window, monkeypatch)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open_face(window, qapp)
        try:
            assert _ghost(window).linked_preview
            if how == 'cancel':
                dialog._cancel.click()
            else:
                QTest.keyClick(dialog, Qt.Key.Key_Escape)
            _settle(qapp)
            assert window._editor.text() == before
            assert writes == []
            assert _ghost(window).linked_preview == ()
        finally:
            _teardown(dialog)


class TestMnemonics:
    def test_source_u_v_unique(self, window, qapp, monkeypatch):
        _stub_face(monkeypatch)
        _sit_used(window, qapp)
        dialog = _open_face(window, qapp)
        try:
            labels = [
                lb for lb in dialog.findChildren(QLabel)
                if lb.buddy() is not None]
            assert sorted(lb.text() for lb in labels) == sorted(
                ('&' + SOURCE_FACE_LABEL, U_LABEL, V_LABEL))
            keys = [QKeySequence.mnemonic(lb.text()).toString()
                    for lb in labels]
            for button in (dialog._ok, dialog._cancel):
                seq = QKeySequence.mnemonic(button.text())
                if not seq.isEmpty():
                    keys.append(seq.toString())
            assert all(keys) and len(keys) == len(set(keys)), keys
        finally:
            _teardown(dialog)


# ── typography / on-screen ───────────────────────────────────────────────

def _live_equals_fresh(window, qapp, monkeypatch):
    _stub_face(monkeypatch)
    _sit_used(window, qapp)

    def fresh(font_spec):
        _chrome(qapp, font_spec)
        dialog = _open_face(window, qapp)
        try:
            _settle(qapp, 8)
            return dialog.size()
        finally:
            _teardown(dialog)

    fresh_13 = fresh('13px')
    fresh_26 = fresh('26px')
    _chrome(qapp, '13px')
    dialog = _open_face(window, qapp)
    try:
        _settle(qapp, 8)
        _chrome(qapp, '26px')
        _settle(qapp, 8)
        assert dialog.width() == fresh_26.width()
        _chrome(qapp, '13px')
        _settle(qapp, 8)
        assert dialog.size() == fresh_13
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


class TestTypography:
    def test_live_13_26_13_this_cell(self, window, qapp, monkeypatch):
        _require_face()
        _live_equals_fresh(window, qapp, monkeypatch)

    def test_live_13_26_13_dejavu(self, window, qapp, monkeypatch, request):
        _require_face()
        if not _dejavu():
            _relaunch(request.node.nodeid, dpi=_process_dpi(), dejavu=True)
            return
        _live_equals_fresh(window, qapp, monkeypatch)


def _face_notes():
    return tuple(t for t in refusal_strings()) + (
        face_will_add(1, 100, 'Pad.side_1'),
        none_would_show(100),
    )


def _on_533(window, qapp, monkeypatch, *, live_grow=False):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    _stub_face(monkeypatch)
    _sit_used(window, qapp)
    _chrome(qapp, '26px')
    dialog = _open_face(window, qapp)
    try:
        _settle(qapp, 8)
        _park_bottom(dialog, qapp)
        _assert_note_reaches_hfw(dialog)
        _assert_buttons_clear_of_body(dialog)
        _assert_frame_and_buttons_on_screen(dialog)
        if live_grow:
            dialog._u.setValue(0)
            dialog._v.setValue(0)
            _settle(qapp, 8)
            assert _note(dialog) == NEED_COUNT
            dialog.set_status(none_would_show(100))
            _park_bottom(dialog, qapp)
            _assert_note_reaches_hfw(dialog)
            _assert_buttons_clear_of_body(dialog)
            _assert_frame_and_buttons_on_screen(dialog)
        else:
            for text in _face_notes():
                dialog.set_status(text)
                _park_bottom(dialog, qapp)
                _settle(qapp, 4)
                _plain(_note(dialog))
                _assert_note_reaches_hfw(dialog)
                _assert_buttons_clear_of_body(dialog)
                _assert_frame_and_buttons_on_screen(dialog)
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


class TestOnScreen:
    @pytest.mark.parametrize('dejavu', [False, True])
    def test_notes_at_533_dpi144(
            self, window, qapp, monkeypatch, request, dejavu):
        _require_face()
        if _process_dpi() != 144 or _dejavu() != dejavu:
            _relaunch(request.node.nodeid, dpi=144, dejavu=dejavu)
            return
        _on_533(window, qapp, monkeypatch, live_grow=False)

    @pytest.mark.parametrize('dejavu', [False, True])
    def test_live_grow_at_533_dpi144(
            self, window, qapp, monkeypatch, request, dejavu):
        _require_face()
        if _process_dpi() != 144 or _dejavu() != dejavu:
            _relaunch(request.node.nodeid, dpi=144, dejavu=dejavu)
            return
        _on_533(window, qapp, monkeypatch, live_grow=True)

    @pytest.mark.parametrize('font_spec,dpi', [
        ('13px', 96), ('14pt', 120)])
    def test_long_note_parked_bottom_right(
            self, window, qapp, monkeypatch, request, font_spec, dpi):
        _require_face()
        if _process_dpi() != dpi or _dejavu():
            _relaunch(request.node.nodeid, dpi=dpi)
            return
        _stub_face(monkeypatch)
        _sit_used(window, qapp)
        _chrome(qapp, font_spec)
        dialog = _open_face(window, qapp)
        try:
            for text in (face_will_add(1, 100, 'Pad.side_1'),
                         none_would_show(100)):
                dialog.set_status(text)
                available = dialog.screen().availableGeometry()
                frame = dialog.frameGeometry()
                dialog.move(
                    dialog.x() + available.right() - frame.right(),
                    dialog.y() + available.bottom() - frame.bottom())
                _settle(qapp, 6)
                _assert_note_reaches_hfw(dialog)
                _assert_buttons_clear_of_body(dialog)
                _assert_frame_and_buttons_on_screen(dialog)
        finally:
            _teardown(dialog)
            _chrome(qapp, '13px')


# ── unstubbed (Open CASCADE) ─────────────────────────────────────────────
# Real write on a consumed sketch is the kernel FU (Lead ruling pending):
# the rebuild refuses 'source is missing', so only the preview is pinned.

class TestOccLive:
    def test_real_preview_ratio_and_all_dropped(
            self, window, qapp, monkeypatch):
        _require_face()
        pytest.importorskip('OCC')
        _sit_used(window, qapp)
        _install_overlay(window, monkeypatch)
        window.selection.replace(None, 'Pad.side_1')
        dialog = _open_face(window, qapp)
        try:
            assert dialog._source.currentData() == 'Pad.side_1'
            assert dialog._note.text() == will_add(1, 'Pad.side_1') or (
                dialog._note.text() == face_will_add(1, 2, 'Pad.side_1'))
            dialog._u.setValue(2)
            dialog._v.setValue(3)
            _settle(qapp, 6)
            assert dialog._note.text() == face_will_add(1, 5, 'Pad.side_1')
            assert dialog._ok.isEnabled()
            ghost = _ghost(window)
            assert dialog.emphasis() == 'v'
            assert ghost.linked_preview == ()
            assert len(ghost.linked_preview_dim) >= 1
            dialog._u.setValue(0)
            dialog._v.setValue(2)
            _settle(qapp, 6)
            assert _note(dialog) == none_would_show(2)
            assert not dialog._ok.isEnabled()
            assert _ghost(window).linked_preview == ()
            assert _ghost(window).linked_preview_dim == ()
        finally:
            _teardown(dialog)
        window.selection.replace(None, 'Boss.top')
        dialog = _open_face(window, qapp)
        try:
            assert dialog._note.text() == will_add(2, 'Boss.top')
            assert dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    @pytest.mark.xfail(
        strict=True,
        reason="'Cut1': sketch 'cut_profile' has open loops (L0) and (L1); "
               'linked-isolines profile policy pending Andrew ruling')
    def test_real_ok_writes_once_on_used_sketch(
            self, window, qapp, monkeypatch):
        _require_face()
        pytest.importorskip('OCC')
        _sit_used(window, qapp)
        _install_overlay(window, monkeypatch)
        window.selection.replace(None, 'Boss.top')
        writes = _count_writes(window)
        dialog = _open_face(window, qapp)
        try:
            dialog._ok.click()
            _settle(qapp, 6)
            assert len(writes) == 1
            assert "sk.face_curves('Boss.top', u=1, v=1)" in (
                window._editor.text())
        finally:
            _teardown(dialog)
