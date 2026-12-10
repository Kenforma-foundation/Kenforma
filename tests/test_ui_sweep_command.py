"""
tests/test_ui_sweep_command.py
==============================
Phase-2 Sweep command: menu order, hide-tier row, assembly refusal,
the shipped call text, one undo, status sentences, and Edit Feature.

Display-marked tests are listed in QUICK_XVFB_EXTRA so hardware
quick xvfb collects them.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ._qt import require_qt

require_qt()

from kenforma.export.step import (
    FeatureBuildError,
    SweepNoVolume,
    SweepProfileFarFromPath,
    SweepProfileHasHole,
    SweepProfileNotClosed,
    SweepSelfIntersection,
)
from kenforma.geometry.sweep_path import (
    ASSEMBLY_REFUSAL,
    DRAWING_TIER,
    FEATURES_SOLID_ORDER,
    PALETTE_DESCRIPTION,
    PALETTE_KEYWORDS,
    PALETTE_STEM,
    PALETTE_TITLE,
    STATUS_FAR,
    STATUS_HOLE,
    STATUS_NO_VOLUME,
    STATUS_NOT_CLOSED,
    STATUS_SELF,
    STATUS_TWIST_LAW,
    STATUS_TWIST_MULTI_EDGE,
    TWIST_MULTI_EDGE,
)
from kenforma.ui.drawing_buckets import bucket_for_palette_key, tier_counts
from kenforma.ui.feature_edit import SweepEdit, apply_edit, sweep_edit_from_source
from kenforma.ui.hole_emit import replacement_span
from kenforma.ui.primary_chrome import (
    PRIMARY_TOOLBAR,
    PRIMARY_TOOLBAR_LIMIT,
    primary_keys,
)
from kenforma.ui.sweep_dialog import (
    append_sweep_source,
    default_sweep_call_text,
    format_sweep_call,
    sweep_status_sentence,
)

REPO = Path(__file__).resolve().parents[1]


def test_sweep_not_on_primary_toolbar():
    assert 'sweep' not in primary_keys()
    assert len(PRIMARY_TOOLBAR) == PRIMARY_TOOLBAR_LIMIT


def test_default_call_text_is_the_shipped_call():
    assert default_sweep_call_text() == (
        "part.sweep(profile, spine=path, name='Elbow')"
    )
    assert format_sweep_call(SweepEdit(
        name='Elbow', sketch_start='profile', spine='path', path_kind='sketch',
    )) == "part.sweep(profile, spine=path, name='Elbow')"


def test_hide_tier_row():
    row = bucket_for_palette_key('sweep')
    assert row is not None
    assert row.drawing_tier == DRAWING_TIER
    assert DRAWING_TIER == 'hide'
    assert row.palette_key == 'sweep'
    assert row.toolbar_key == ''
    assert tier_counts()['hide'] == 182


def test_features_solid_order():
    assert FEATURES_SOLID_ORDER == (
        'Extrude', 'Rib…', 'Sweep…', 'Hole', 'Fillet', 'Chamfer', 'Draft',
        'Shell',
    )
    assert PALETTE_TITLE == 'Sweep…'
    assert PALETTE_STEM == 'Sweep'
    assert PALETTE_DESCRIPTION == (
        'Sweep a closed profile along a sketch path, a helix, or a 3D polyline.'
    )
    assert PALETTE_KEYWORDS == (
        'helix', 'twist', 'spine', 'orientation', 'path', 'pipe',
        'spring', 'coil',
    )


def test_mainwindow_features_menu_prefix():
    source = (REPO / 'kenforma' / 'ui' / 'mainwindow.py').read_text(encoding='utf-8')
    start = source.index("feat = add_owned_menu(mb, 'Fea&tures', self)")
    block = source[start:start + 800]
    assert 'feat.addAction(self._extrude_action)' in block
    assert 'feat.addAction(self._rib_action)' in block
    assert "QAction('Ri&b…'" in Path(
        'kenforma/ui/mainwindow.py').read_text(encoding='utf-8')
    assert "QAction('&Rib…'" not in Path(
        'kenforma/ui/mainwindow.py').read_text(encoding='utf-8')
    assert 'feat.addAction(self._sweep_action)' in block
    assert 'feat.addAction(self._boundary_action)' in block
    assert 'feat.addSeparator()' in block
    assert 'feat.addAction(self._hole_action)' in block
    assert block.index('self._extrude_action') < block.index('self._rib_action')
    assert block.index('self._rib_action') < block.index('self._sweep_action')
    assert block.index('self._sweep_action') < block.index('self._boundary_action')
    assert block.index('self._boundary_action') < block.index('feat.addSeparator()')
    assert block.index('feat.addSeparator()') < block.index('self._hole_action')


def test_assembly_refusal():
    assert ASSEMBLY_REFUSAL == (
        'Sweeps belong on a part. Open the part, then place one.'
    )


def test_status_sentences():
    assert sweep_status_sentence(SweepProfileNotClosed('x')) == STATUS_NOT_CLOSED
    assert sweep_status_sentence(SweepProfileFarFromPath('x')) == STATUS_FAR
    assert sweep_status_sentence(SweepSelfIntersection('x')) == STATUS_SELF
    assert sweep_status_sentence(SweepProfileHasHole('x')) == STATUS_HOLE
    assert sweep_status_sentence(SweepNoVolume('x')) == STATUS_NO_VOLUME
    assert STATUS_NOT_CLOSED == (
        'The sweep profile is not closed. Close the sketch, then sweep.'
    )
    assert STATUS_FAR == (
        'The profile is farther than 0.0001 m from the path start. '
        'Move it onto the path, then sweep.'
    )
    assert STATUS_SELF == 'The sweep intersects itself.'
    assert STATUS_HOLE == (
        'The sweep profile has a hole. Remove the inner profile, then sweep.'
    )
    assert STATUS_NO_VOLUME == 'The sweep produced a solid with no volume.'
    assert STATUS_TWIST_MULTI_EDGE != TWIST_MULTI_EDGE
    assert sweep_status_sentence(ValueError(TWIST_MULTI_EDGE)) == (
        STATUS_TWIST_MULTI_EDGE)
    assert sweep_status_sentence(
        FeatureBuildError(TWIST_MULTI_EDGE)) == STATUS_TWIST_MULTI_EDGE
    assert sweep_status_sentence(ValueError('other')) == 'other'


def test_one_undo_is_one_replace_spans():
    before = (
        "from kenforma.part import Part\n"
        "from kenforma.units import mm\n"
        "part = Part(name='pipe')\n"
    )
    edit = SweepEdit(
        name='Elbow', sketch_start='profile', spine='path',
        path_kind='sketch', creating=True,
    )
    written = append_sweep_source(before, edit)
    span = replacement_span(before, written.text)
    assert span is not None
    start, end, _old, new = span
    assert before[:start] + new + before[end:] == written.text
    assert "part.sweep(profile, spine=path, name='Elbow')" in written.text


def test_edit_feature_fills_general_fields():
    source = (
        "from kenforma.part import Part\n"
        "from kenforma.units import mm\n"
        "part = Part(name='pipe')\n"
        "part.sweep(profile, spine=path, orientation='frenet', "
        "twist_rad=1.0471975512, scale=(1, 2), name='Elbow')\n"
    )
    edit = sweep_edit_from_source(source, 'Elbow')
    assert not isinstance(edit, type(None))
    assert edit.name == 'Elbow'
    assert edit.spine == 'path'
    assert edit.orientation == 'frenet'
    assert edit.twist_deg == pytest.approx(60.0, abs=0.05)
    assert edit.scale == pytest.approx(2.0)
    rewritten = apply_edit(
        source,
        SweepEdit(
            name='Elbow', sketch_start='profile', spine='path',
            orientation='corrected_frenet', twist_deg=30.0, scale=1.5,
        ),
    )
    assert 'orientation' in rewritten.text
    assert 'corrected_frenet' in rewritten.text


def test_twist_law_refuses_the_form():
    source = (
        "from kenforma.part import Part\n"
        "part = Part(name='pipe')\n"
        "part.sweep(profile, spine=path, twist_law=law, name='Elbow')\n"
    )
    edit = sweep_edit_from_source(source, 'Elbow')
    assert edit.has_twist_law is True
    refused = apply_edit(source, SweepEdit(
        name='Elbow', has_twist_law=True, sketch_start='profile'))
    assert str(refused) == STATUS_TWIST_LAW


HELIX_SOURCE = (
    "from kenforma.part import Part\n"
    "from kenforma.units import mm\n"
    "part = Part(name='coil')\n"
    "Helix = part.helix(radius=20.0 * mm, pitch=15.0 * mm, turns=2, "
    "hand='right', name='Helix')\n"
    "part.sweep(profile, path_feature=Helix, orientation='frenet', "
    "name='Coil')\n"
)

POLY_SOURCE = (
    "from kenforma.part import Part\n"
    "from kenforma.units import mm\n"
    "part = Part(name='rail')\n"
    "Path = part.polyline_path(["
    "(0.0 * mm, 0.0 * mm, 0.0 * mm), "
    "(40.0 * mm, 0.0 * mm, 15.0 * mm)"
    "], name='Path')\n"
    "part.sweep(profile, path_feature=Path, name='Rail')\n"
)

SCALE_LAW_SOURCE = (
    "from kenforma.part import Part\n"
    "from kenforma.units import mm\n"
    "part = Part(name='pipe')\n"
    "part.sweep(profile, spine=path, scale=(1, 1.2, 1.8, 2), "
    "name='Elbow')\n"
)


def test_edit_feature_reads_helix_from_source_and_live_tuples():
    from types import SimpleNamespace

    from kenforma.ui.feature_edit import sweep_edit_from_feature

    edit = sweep_edit_from_source(HELIX_SOURCE, 'Coil')
    assert edit.path_kind == 'helix'
    assert edit.path_feature == 'Helix'
    assert edit.helix_radius == pytest.approx(20.0)
    assert edit.helix_pitch == pytest.approx(15.0)
    assert edit.helix_turns == pytest.approx(2.0)
    assert edit.helix_hand == 'right'

    helix = SimpleNamespace(
        name='Helix', kind='helix',
        params=dict(radius_si=0.025, pitch_si=0.010, turns=3.0, hand='left'),
    )
    sweep = SimpleNamespace(
        name='Coil', kind='sweep',
        params=dict(path_feature='Helix', sketch_start='profile'),
    )
    sweep._part_features = (helix, sweep)
    live = (('Helix', 'helix', 'Helix'), ('Coil', 'sweep', 'Sweep'))
    stamped = sweep_edit_from_feature(sweep, unit='mm', features=live)
    assert stamped.path_kind == 'helix'
    assert stamped.helix_radius == pytest.approx(25.0)
    assert stamped.helix_hand == 'left'

    no_stamps = SimpleNamespace(
        name='Coil', kind='sweep',
        params=dict(path_feature='Helix', sketch_start='profile'),
    )
    kind_only = sweep_edit_from_feature(no_stamps, unit='mm', features=live)
    assert kind_only.path_kind == 'helix'


def test_edit_feature_reads_polyline_from_source_and_live_tuples():
    from types import SimpleNamespace

    from kenforma.ui.feature_edit import sweep_edit_from_feature

    edit = sweep_edit_from_source(POLY_SOURCE, 'Rail')
    assert edit.path_kind == 'polyline'
    assert edit.path_feature == 'Path'
    assert edit.polyline_points[0] == pytest.approx((0.0, 0.0, 0.0))
    assert edit.polyline_points[1] == pytest.approx((40.0, 0.0, 15.0))

    path = SimpleNamespace(
        name='Path', kind='polyline_path',
        params=dict(points_si=((0.0, 0.0, 0.0), (0.05, 0.0, 0.01))),
    )
    sweep = SimpleNamespace(
        name='Rail', kind='sweep',
        params=dict(path_feature='Path', sketch_start='profile'),
    )
    sweep._part_features = (path, sweep)
    live = (('Path', 'polyline_path', 'Path'), ('Rail', 'sweep', 'Sweep'))
    stamped = sweep_edit_from_feature(sweep, unit='mm', features=live)
    assert stamped.path_kind == 'polyline'
    assert stamped.polyline_points[1] == pytest.approx((50.0, 0.0, 10.0))


def test_apply_sweep_edit_round_trips_helix_polyline_binormal_and_defaults():
    helix = apply_edit(
        HELIX_SOURCE,
        SweepEdit(
            name='Coil', sketch_start='profile', path_kind='helix',
            path_feature='Helix', helix_radius=18.0, helix_pitch=12.0,
            helix_turns=3.0, helix_hand='left', orientation='binormal',
            binormal=(0.0, 0.0, 1.0),
        ),
        unit='mm',
    )
    assert 'radius=18.0 * mm' in helix.text
    assert 'pitch=12.0 * mm' in helix.text
    assert 'turns=3' in helix.text
    assert "hand='left'" in helix.text
    assert "orientation='binormal'" in helix.text
    assert 'binormal=(0.0, 0.0, 1.0)' in helix.text

    no_binormal = apply_edit(
        HELIX_SOURCE,
        SweepEdit(
            name='Coil', sketch_start='profile', path_kind='helix',
            path_feature='Helix', helix_radius=20.0, helix_pitch=15.0,
            helix_turns=2.0, orientation='binormal', binormal=(),
        ),
        unit='mm',
    )
    assert "orientation='binormal'" not in no_binormal.text
    assert 'binormal=' not in no_binormal.text

    reset = apply_edit(
        HELIX_SOURCE,
        SweepEdit(
            name='Coil', sketch_start='profile', path_kind='helix',
            path_feature='Helix', helix_radius=20.0, helix_pitch=15.0,
            helix_turns=2.0, orientation='auto', twist_deg=0.0, scale=1.0,
        ),
        unit='mm',
    )
    assert 'orientation=' not in reset.text
    assert 'twist_rad=' not in reset.text
    assert 'scale=' not in reset.text

    poly = apply_edit(
        POLY_SOURCE,
        SweepEdit(
            name='Rail', sketch_start='profile', path_kind='polyline',
            path_feature='Path',
            polyline_points=((0.0, 0.0, 0.0), (50.0, 5.0, 10.0)),
        ),
        unit='mm',
    )
    assert '50.0 * mm' in poly.text
    assert '10.0 * mm' in poly.text

    kind = apply_edit(
        HELIX_SOURCE,
        SweepEdit(
            name='Coil', sketch_start='profile', path_kind='polyline',
            path_feature='Helix',
            polyline_points=((0.0, 0.0, 0.0), (30.0, 0.0, 5.0)),
        ),
        unit='mm',
    )
    assert 'polyline_path' in kind.text
    assert 'part.helix' not in kind.text

    law = apply_edit(
        SCALE_LAW_SOURCE,
        SweepEdit(
            name='Elbow', sketch_start='profile', spine='path',
            orientation='frenet', scale=1.7,
        ),
        unit='mm',
    )
    assert 'scale=(1, 1.2, 1.8, 2)' in law.text
    assert 'scale=(1, 1.7)' not in law.text


@pytest.mark.display
def test_features_menu_live_order():
    from kenforma.ui.mainwindow import KenformaMainWindow
    from PyQt6.QtWidgets import QApplication

    qapp = QApplication.instance() or QApplication([])
    window = KenformaMainWindow()
    qapp.processEvents()
    labels = []
    for action in window.menuBar().actions():
        menu = action.menu()
        if menu is None or action.text().replace('&', '') != 'Features':
            continue
        labels = [item.text().replace('&', '') for item in menu.actions()]
    solids = [label for label in labels if label and label != '']
    assert solids[0] == 'Extrude'
    assert solids[1] == 'Rib…'
    assert solids[2] == PALETTE_TITLE
    assert solids[3] == 'Boundary Boss…'
    hole_index = next(i for i, label in enumerate(solids) if label.startswith('Hole'))
    assert hole_index == 4
    window.close()


@pytest.mark.display
def test_place_sweep_none_mate_result_is_no_assembly(monkeypatch):
    """A fresh window leaves ``_mate_result`` None; that is not an assembly."""
    from kenforma.ui import sweep_dialog
    from kenforma.ui.mainwindow import KenformaMainWindow
    from PyQt6.QtWidgets import QApplication

    qapp = QApplication.instance() or QApplication([])
    window = KenformaMainWindow()
    qapp.processEvents()
    assert window._mate_result is None
    monkeypatch.setattr(sweep_dialog, 'ask_sweep_place', lambda *a, **k: None)
    window._place_sweep_from_menu()
    assert ASSEMBLY_REFUSAL not in window._statusbar._msg_label.text()
    window.close()


@pytest.mark.display
def test_assembly_refusal_is_shown(monkeypatch):
    from types import SimpleNamespace

    from kenforma.ui import sweep_dialog
    from kenforma.ui.mainwindow import KenformaMainWindow
    from PyQt6.QtWidgets import QApplication

    def fail_if_dialog(*_args, **_kwargs):
        raise AssertionError(
            'ask_sweep_place must not open when an assembly is active')

    qapp = QApplication.instance() or QApplication([])
    window = KenformaMainWindow()
    qapp.processEvents()
    window._mate_result = SimpleNamespace(assembly=SimpleNamespace())
    monkeypatch.setattr(sweep_dialog, 'ask_sweep_place', fail_if_dialog)
    window._place_sweep_from_menu()
    assert window._statusbar._msg_label.text() == f'✗ {ASSEMBLY_REFUSAL}'
    window.close()


SWEEP_EDIT_SOURCE = (
    "from kenforma.part import Part\n"
    "from kenforma.units import mm\n"
    "part = Part(name='pipe')\n"
    "part.sweep(profile, length=20.0 * mm, name='Helix')\n"
)


@pytest.mark.display
@pytest.mark.xdist_group('real_display_focus')
def test_window_undo_restores_a_sweep_edit(tmp_path, monkeypatch):
    """#3308 item 4: toolbar, Edit ▸ Undo, and Ctrl+Z restore a sweep edit."""
    from PyQt6.QtCore import QSettings, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication

    from kenforma.ui.mainwindow import KenformaMainWindow

    from ._ui_window import closing, present_active

    qapp = QApplication.instance() or QApplication([])
    store = QSettings(str(tmp_path / 'k.ini'), QSettings.Format.IniFormat)
    monkeypatch.setattr(KenformaMainWindow, '_settings', lambda self: store)
    window = KenformaMainWindow()
    try:
        window._run_now = lambda: None
        window._editor.setText(SWEEP_EDIT_SOURCE)
        before = window._editor.text()
        after = before.replace('20.0 * mm', '25.0 * mm')
        present_active(window)

        for name, fire in (
            ('toolbar', lambda: window._undo_toolbar_action.trigger()),
            ('edit_menu', lambda: window._undo_action.trigger()),
            ('ctrl_z', lambda: QTest.keyClick(
                window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)),
        ):
            window._editor.setText(before)
            assert window._replace_sweep_source(after, label='Sweep…')
            assert window._editor.text() == after
            window._refresh_undo_redo_actions()
            assert window._undo_action.isEnabled() is True
            assert window._undo_toolbar_action.isEnabled() is True
            fire()
            qapp.processEvents()
            assert window._editor.text() == before, name
    finally:
        closing(window)
