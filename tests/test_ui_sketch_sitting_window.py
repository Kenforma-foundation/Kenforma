"""#3373 T1/T2 — Edit Sketch on profile with two XY sketches.

Display-marked and listed in QUICK_XVFB_EXTRA. Stub GL only.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ._qt import require_editor_qt
from ._ui_window import closing, without_gl

require_editor_qt()

from PyQt6.QtCore import QSettings  # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget  # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from kenforma.ui.sketch_dof import SITTING_GONE, sitting_feature, sitting_sketch  # noqa: E402
from kenforma.ui.sketch_draw import SketchStroke  # noqa: E402
from kenforma.ui.sketch_on_plane import place_on_standard  # noqa: E402
from kenforma.ui.sketch_overlay import SketchOverlay  # noqa: E402
from kenforma.ui.undo_scope import SKETCH_UNDO_FLOOR  # noqa: E402
from kenforma.ui.viewport import (  # noqa: E402
    _set_sketch_frame_takes_feature, _sitting_key,
)
from kenforma.units import execute_kenforma_source  # noqa: E402
from tests.test_ui_sketch_sitting_identity import (  # noqa: E402
    THREE_XY, THREE_XY_ANON, THREE_XY_ANON_SWAP_RENAME, THREE_XY_PASTE_DUP,
    THREE_XY_REORDERED, THREE_XY_SWAP_RENAME, THREE_XY_SWAPPED, TWO_XY,
    _fn_src, _gone_xy, _pin_xy,
)

pytestmark = pytest.mark.display

OTHER_FILE = TWO_XY.replace("name='plate'", "name='other_plate'").replace(
    "name='P1'", "name='X1'")


class _GL(QWidget):
    def __init__(self):
        super().__init__()
        self._overlay = _Overlay()

    def load_part(self, part, *, keep_camera=False):
        del part, keep_camera
        return False


class _Overlay:
    def __init__(self):
        self._sitting_feature = None

    def set_sketch_frame(self, frame, label='', feature=None):
        self._sitting_feature = feature

    def clear_sketch_frame(self):
        self._sitting_feature = None

    def set_selected_names(self, names):
        return None

    def set_dynamic_mirror_axis(self, axis):
        return None

    def update(self, *args, **kwargs):
        return None


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    del qapp
    ini = tmp_path / 'kenforma.ini'
    (tmp_path / 'projects' / '.git').mkdir(parents=True)

    def _settings(self):
        return QSettings(str(ini), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    home = tmp_path / 'home'
    home.mkdir()
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))
    monkeypatch.delenv('XDG_CACHE_HOME', raising=False)
    monkeypatch.delenv('LOCALAPPDATA', raising=False)
    with without_gl():
        w = KenformaMainWindow()
    gl = _GL()
    w._viewport._gl_widget = gl
    w._viewport._get_or_create_gl = lambda: gl
    w._run_timer.stop()
    rec = getattr(w, '_recovery_timer', None)
    if rec is not None:
        rec.stop()
    yield w
    closing(w, destroy=True)


def _fn(part, name):
    for feat in part.features:
        if getattr(feat, 'kind', '') != 'sketch':
            continue
        if str((feat.params or {}).get('function') or feat.name) == name:
            return feat
    raise AssertionError(name)


def _load(window, source):
    part = execute_kenforma_source(source)['part']
    window._editor.setText(source)
    window._last_part = part
    window._viewport._part = part
    window._run_timer.stop()
    return part


def _sit(window, name):
    window._selected_feature_name = name
    assert window._edit_feature(name) is True


def test_edit_sketch_on_profile_isolates_two_xy_sketches(
        window, tmp_path, monkeypatch):
    monkeypatch.setattr(window, '_run_now_after_sketch_edit', lambda: None)
    part = _load(window, TWO_XY)
    profile, other = _fn(part, 'profile'), _fn(part, 'other')
    _sit(window, 'profile')
    vp = window._viewport
    assert vp._sitting_feature is profile
    overlay = vp._sketch_overlay() or _Overlay()
    overlay._sitting_feature = vp._sitting_feature
    assert SketchOverlay._sketch_is_sitting(overlay, profile) is True
    assert SketchOverlay._sketch_is_sitting(overlay, other) is False
    live = sitting_sketch(part, vp.sketch_plane, feature=vp._sitting_feature)
    assert live is profile.params.get('sketch')
    assert vp.dof_session._sketch is live
    assert window._dxf_import_sketch_func(sitting_only=True) == 'profile'
    assert window._sketch_entry_seq[1] == 'profile'
    assert window._sketch_entry_seq[0] >= 1

    window._on_sketch_drawn(SketchStroke('line', (0.01, 0.0), (0.03, 0.02)))
    head, tail = window._editor.text().split('def other', 1)
    assert head.count('sk.line(') == 2 and tail.count('sk.line(') == 1

    window._undo()
    window._apply_source_undo(redo=False)
    assert SKETCH_UNDO_FLOOR in window._statusbar._msg_label.text()
    assert window._sketch_entry_seq[1] == 'profile'

    window._on_sketch_drawn(SketchStroke('line', (0.01, 0.0), (0.03, 0.02)))
    rebuilt = execute_kenforma_source(window._editor.text())['part']
    window._last_part = rebuilt
    vp.load_part(rebuilt, keep_camera=True)
    assert vp._sitting_feature is _fn(rebuilt, 'profile')
    key = _sitting_key(vp.sketch_plane, vp._sitting_feature)
    assert key[0] == int(getattr(vp._sitting_feature, 'lineno', 0) or 0)
    assert key[0] > 0
    window._undo()
    window._redo()
    assert (vp._sitting_feature.params or {}).get('function') == 'profile'

    vp.set_selected_overlay_lines((object(),))
    _sit(window, 'other')
    assert vp._sitting_feature is _fn(window._last_part, 'other')
    assert vp.selected_overlay_lines == ()

    def old(frame, label=''):
        del frame, label

    def new(frame, label='', feature=None):
        raise TypeError('real error')

    assert _set_sketch_frame_takes_feature(old) is False
    assert _set_sketch_frame_takes_feature(new) is True

    _sit(window, 'profile')
    window._dirty = False
    window.new_document()
    window._run_timer.stop()
    assert vp._sitting_feature is None and vp._sitting_feature_index is None

    _load(window, TWO_XY)
    _sit(window, 'profile')
    path = tmp_path / 'other.kenforma'
    path.write_text(OTHER_FILE, encoding='utf-8')
    window._dirty = False
    window._load_file(path)
    window._run_timer.stop()
    assert window._viewport._sitting_feature is None
    assert window._viewport._sitting_feature_index is None

    _load(window, TWO_XY)
    _sit(window, 'profile')
    window._dirty = False
    window.close_document()
    window._run_timer.stop()
    assert window._viewport._sitting_feature is None
    assert window._viewport._sitting_feature_index is None


def _rebuild(window, source):
    part = execute_kenforma_source(source)['part']
    window._editor.setText(source)
    window._last_part = part
    window._viewport._part = part
    window._viewport.load_part(part, keep_camera=True)
    window._run_timer.stop()
    return part


def test_first_arc_without_degree_lands_in_profile(window, monkeypatch):
    """B3(a). Degree import must not end Edit Sketch or write other."""
    monkeypatch.setattr(window, '_run_now_after_sketch_edit', lambda: None)
    _load(window, TWO_XY)
    _sit(window, 'profile')
    window._on_sketch_drawn(SketchStroke(
        'arc', (0.01, 0.01), (0.015, 0.01), 0.005, 0.0, 1.570796))
    text = window._editor.text()
    head, tail = text.split('def other', 1)
    assert 'sk.arc' in head and 'sk.arc' not in tail
    assert 'degree' in text
    assert (window._viewport._sitting_feature.params or {}).get(
        'function') == 'profile'


def test_typing_a_line_above_keeps_the_profile_pin(window, monkeypatch):
    """B3(b). A typed line above the pin, then F5, still sits profile."""
    monkeypatch.setattr(window, '_run_now_after_sketch_edit', lambda: None)
    _load(window, TWO_XY)
    _sit(window, 'profile')
    part = _rebuild(window, '# keep\n' + TWO_XY)
    feat = window._viewport._sitting_feature
    assert feat is _fn(part, 'profile')


def test_undo_keeps_the_profile_pin(window, monkeypatch):
    """B3(b). Undo of the typed line above still sits profile."""
    monkeypatch.setattr(window, '_run_now_after_sketch_edit', lambda: None)
    _load(window, TWO_XY)
    _sit(window, 'profile')
    _rebuild(window, '# keep\n' + TWO_XY)
    part = _rebuild(window, TWO_XY)
    assert window._viewport._sitting_feature is _fn(part, 'profile')


def test_same_plane_sketch_on_old_line_is_sitting_gone(window, monkeypatch):
    """B3(c). Occupant of the old lineno gets no write."""
    from kenforma.ui.sketch_dof import SITTING_GONE

    monkeypatch.setattr(window, '_run_now_after_sketch_edit', lambda: None)
    _load(window, TWO_XY)
    _sit(window, 'profile')
    old = int(window._viewport.sketch_plane.sketch_lineno)
    s1 = (
        '@part.sketch(part.XY_plane)\ndef s1(sk):\n'
        "    E = sk.point(0.0 * mm, 0.0 * mm, name='E')\n"
        "    F = sk.point(10.0 * mm, 0.0 * mm, name='F')\n"
        "    sk.line(E, F, name='S1')\n"
        '    return sk\n')
    occupied = TWO_XY.replace(
        '@part.sketch(part.XY_plane)\ndef profile',
        s1 + '@part.sketch(part.XY_plane)\ndef profile', 1)
    window._editor.setText(occupied)
    before = window._editor.text()
    window._on_sketch_drawn(SketchStroke('line', (0.01, 0.0), (0.03, 0.02)))
    assert window._editor.text() == before
    assert SITTING_GONE in window._statusbar._msg_label.text()
    assert old == int(getattr(window._viewport.sketch_plane, 'sketch_lineno', 0)
                      or old)


def test_unpinned_miss_live_sketch_is_none_even_when_other_sketches_live(window):
    """#3373. YZ with no sketch is None, even with two live XY sketches."""
    part = _load(window, TWO_XY)
    assert any(getattr(feat, 'kind', '') == 'sketch' for feat in part.features)
    assert window._viewport.set_sketch_plane(place_on_standard('yz')) is True
    assert window._viewport._sitting_feature is None
    assert sitting_sketch(part, window._viewport.sketch_plane) is None
    assert window._sitting_live_sketch() is None


def test_sitting_live_sketch_none_when_nothing_sitting(window):
    """F6. Nothing sitting → None, even with live sketches and a leftover pin."""
    part = _load(window, TWO_XY)
    assert any(getattr(feat, 'kind', '') == 'sketch' for feat in part.features)
    assert window._viewport.sketch_plane is None
    assert sitting_feature(part, None) is None
    assert window._sitting_live_sketch() is None
    window._viewport._sitting_feature = _fn(part, 'other')
    assert window._viewport.sketch_plane is None
    assert window._sitting_live_sketch() is None
    assert window._dxf_import_sketch_func(sitting_only=True) == ''


def test_set_sketch_plane_gone_pin_is_sitting_gone(window):
    """F8. set_sketch_plane with a gone pin is False and SITTING_GONE."""
    _rebuild(window, _gone_xy())
    assert window._viewport.set_sketch_plane(_pin_xy()) is False
    assert window._viewport._sitting_gone == SITTING_GONE
    assert window._viewport.sketch_plane is None
    assert window._viewport._sitting_feature is None


def test_reorder_s0_below_other_is_sitting_gone(window, monkeypatch):
    """B7. Move s0 below other while sitting on profile → SITTING_GONE."""
    monkeypatch.setattr(window, '_run_now_after_sketch_edit', lambda: None)
    _load(window, THREE_XY)
    _sit(window, 'profile')
    assert (window._viewport._sitting_feature.params or {}).get(
        'function') == 'profile'
    window._editor.setText(THREE_XY_REORDERED)
    before = window._editor.text()
    other_before = _fn_src(before, 'other')
    window._on_sketch_drawn(SketchStroke('line', (0.01, 0.0), (0.03, 0.02)))
    assert window._editor.text() == before
    assert _fn_src(window._editor.text(), 'other') == other_before
    assert SITTING_GONE in window._statusbar._msg_label.text()
    _load(window, THREE_XY)
    _sit(window, 'profile')
    _rebuild(window, THREE_XY_REORDERED)
    assert window._viewport._sitting_feature is None
    assert window._viewport._sitting_gone == SITTING_GONE


def test_swap_same_plane_sketches_is_sitting_gone(window, monkeypatch):
    """B7. Swap profile and other; F5 and stroke refuse, other unchanged."""
    monkeypatch.setattr(window, '_run_now_after_sketch_edit', lambda: None)
    _load(window, THREE_XY)
    _sit(window, 'profile')
    window._editor.setText(THREE_XY_SWAPPED)
    before = window._editor.text()
    other_before = _fn_src(before, 'other')
    window._on_sketch_drawn(SketchStroke('line', (0.01, 0.0), (0.03, 0.02)))
    assert window._editor.text() == before
    assert _fn_src(window._editor.text(), 'other') == other_before
    assert SITTING_GONE in window._statusbar._msg_label.text()
    _load(window, THREE_XY)
    _sit(window, 'profile')
    _rebuild(window, THREE_XY_SWAPPED)
    assert window._viewport._sitting_feature is None
    assert window._viewport._sitting_gone == SITTING_GONE


def test_three_xy_unchanged_order_still_writes_profile(window, monkeypatch):
    """B7. Unchanged s0 / profile / other still writes profile."""
    monkeypatch.setattr(window, '_run_now_after_sketch_edit', lambda: None)
    _load(window, THREE_XY)
    _sit(window, 'profile')
    window._on_sketch_drawn(SketchStroke('line', (0.01, 0.0), (0.03, 0.02)))
    text = window._editor.text()
    assert _fn_src(text, 'profile').count('sk.line(') == 2
    assert _fn_src(text, 'other').count('sk.line(') == 1
    assert _fn_src(text, 's0').count('sk.line(') == 1
    assert (window._viewport._sitting_feature.params or {}).get(
        'function') == 'profile'


def _renamed_three():
    return THREE_XY.replace('def profile', 'def renamed').replace(
        'profile()\n', 'renamed()\n')


def test_inplace_rename_keeps_sitting_and_writes_renamed(window, monkeypatch):
    """B7. In-place rename at the same lineno keeps sitting and writes it."""
    monkeypatch.setattr(window, '_run_now_after_sketch_edit', lambda: None)
    renamed = _renamed_three()
    _load(window, THREE_XY)
    _sit(window, 'profile')
    window._editor.setText(renamed)
    window._on_sketch_drawn(SketchStroke('line', (0.01, 0.0), (0.03, 0.02)))
    text = window._editor.text()
    assert SITTING_GONE not in window._statusbar._msg_label.text()
    assert window._viewport.sketch_plane is not None
    assert window._viewport._sitting_feature is not None
    assert _fn_src(text, 'renamed').count('sk.line(') == 2
    assert _fn_src(text, 'other').count('sk.line(') == 1
    assert _fn_src(text, 's0').count('sk.line(') == 1
    _load(window, THREE_XY)
    _sit(window, 'profile')
    part = _rebuild(window, renamed)
    assert window._viewport._sitting_gone is None
    assert window._viewport._sitting_feature is _fn(part, 'renamed')
    assert (window._viewport._sitting_feature.params or {}).get(
        'function') == 'renamed'
    assert window._viewport.sketch_plane.sketch_function == 'renamed'


def test_swap_then_rename_is_sitting_gone(window, monkeypatch):
    """B7. Swap then rename profile → p2 must not sit or write other."""
    monkeypatch.setattr(window, '_run_now_after_sketch_edit', lambda: None)
    _load(window, THREE_XY)
    _sit(window, 'profile')
    window._editor.setText(THREE_XY_SWAP_RENAME)
    before = window._editor.text()
    other_before = _fn_src(before, 'other')
    window._on_sketch_drawn(SketchStroke('line', (0.01, 0.0), (0.03, 0.02)))
    assert window._editor.text() == before
    assert _fn_src(window._editor.text(), 'other') == other_before
    assert SITTING_GONE in window._statusbar._msg_label.text()
    _load(window, THREE_XY)
    _sit(window, 'profile')
    _rebuild(window, THREE_XY_SWAP_RENAME)
    assert window._viewport._sitting_feature is None
    assert window._viewport._sitting_gone == SITTING_GONE


def test_paste_duplicate_of_other_is_sitting_gone(window, monkeypatch):
    """B7. Pasted duplicate of other at the pin is SITTING_GONE."""
    monkeypatch.setattr(window, '_run_now_after_sketch_edit', lambda: None)
    _load(window, THREE_XY)
    _sit(window, 'profile')
    window._editor.setText(THREE_XY_PASTE_DUP)
    before = window._editor.text()
    other_before = _fn_src(before, 'other')
    window._on_sketch_drawn(SketchStroke('line', (0.01, 0.0), (0.03, 0.02)))
    assert window._editor.text() == before
    assert _fn_src(window._editor.text(), 'other') == other_before
    assert SITTING_GONE in window._statusbar._msg_label.text()
    _load(window, THREE_XY)
    _sit(window, 'profile')
    _rebuild(window, THREE_XY_PASTE_DUP)
    assert window._viewport._sitting_feature is None
    assert window._viewport._sitting_gone == SITTING_GONE


def test_anon_swap_then_rename_is_sitting_gone(window, monkeypatch):
    """B7. No name= entities: swap+rename must not sit or write other."""
    monkeypatch.setattr(window, '_run_now_after_sketch_edit', lambda: None)
    _load(window, THREE_XY_ANON)
    _sit(window, 'profile')
    window._editor.setText(THREE_XY_ANON_SWAP_RENAME)
    before = window._editor.text()
    other_before = _fn_src(before, 'other')
    window._on_sketch_drawn(SketchStroke('line', (0.01, 0.0), (0.03, 0.02)))
    assert window._editor.text() == before
    assert _fn_src(window._editor.text(), 'other') == other_before
    assert SITTING_GONE in window._statusbar._msg_label.text()
    _load(window, THREE_XY_ANON)
    _sit(window, 'profile')
    _rebuild(window, THREE_XY_ANON_SWAP_RENAME)
    assert window._viewport._sitting_feature is None
    assert window._viewport._sitting_gone == SITTING_GONE


def test_stroke_after_inplace_rename_keeps_sitting(window, monkeypatch):
    """B7. A stroke after an in-place rename re-stamps and still writes."""
    monkeypatch.setattr(window, '_run_now_after_sketch_edit', lambda: None)
    renamed = _renamed_three()
    _load(window, THREE_XY)
    _sit(window, 'profile')
    window._editor.setText(renamed)
    window._on_sketch_drawn(SketchStroke('line', (0.01, 0.0), (0.03, 0.02)))
    assert SITTING_GONE not in window._statusbar._msg_label.text()
    window._on_sketch_drawn(SketchStroke('line', (0.04, 0.0), (0.06, 0.02)))
    text = window._editor.text()
    assert SITTING_GONE not in window._statusbar._msg_label.text()
    assert window._viewport.sketch_plane is not None
    assert window._viewport.sketch_plane.sketch_body_key
    assert _fn_src(text, 'renamed').count('sk.line(') == 3
    assert _fn_src(text, 'other').count('sk.line(') == 1
    assert _fn_src(text, 's0').count('sk.line(') == 1
