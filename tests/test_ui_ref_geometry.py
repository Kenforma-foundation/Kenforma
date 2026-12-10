"""Insert ▸ Reference Geometry — emit, rebuild, dialog, menu, palette.

Pure tests cover the Qt-free emit. Offscreen Qt covers the dialog
slots, the menu disable tooltip, palette rows, and one undo step.
"""

from __future__ import annotations

import pytest

from kenforma.runner import KenformaRunner
from kenforma.ui.feature_name import EMPTY_FEATURE_NAME
from kenforma.ui.picking import Refusal
from kenforma.ui.primary_chrome import COMMAND_REGISTRY, filter_commands
from kenforma.ui.ref_geometry_emit import (
    KIND_AXIS, KIND_CSYS, KIND_PLANE_CURVE, KIND_PLANE_POINTS, KIND_POINT,
    KIND_TITLES, PART_REFUSAL, PICK_MORE, ReferenceGeometryPlacement,
    insert_reference_geometry_line, next_reference_name, pick_more_message,
    picks_from_selection, reference_source_line, slots_missing,
)
from kenforma.units import execute_kenforma_source


BOX = '''\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='box',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def profile(sk):
    a = sk.point(0.0 * mm, 0.0 * mm)
    b = sk.point(40.0 * mm, 0.0 * mm)
    c = sk.point(40.0 * mm, 40.0 * mm)
    d = sk.point(0.0 * mm, 40.0 * mm)
    sk.line(a, b, name='L1')
    sk.line(b, c, name='L2')
    sk.line(c, d, name='L3')
    sk.line(d, a, name='L4')
    return sk

part.extrude(profile, depth=20.0 * mm, name='Box')
'''

_KIND_PICKS = {
    KIND_AXIS: {
        'form': 'points',
        'points': [(0.0, 0.0, 0.0), (0.0, 0.0, 10.0)],
    },
    KIND_POINT: {'form': 'face', 'face': 'Box.top'},
    KIND_CSYS: {
        'form': 'origin',
        'origin': (0.0, 0.0, 0.0),
        'z_axis': 'Z',
    },
    KIND_PLANE_POINTS: {
        'form': 'points',
        'p1': (0.0, 0.0, 0.0),
        'p2': (10.0, 0.0, 0.0),
        'p3': (0.0, 10.0, 0.0),
    },
    KIND_PLANE_CURVE: {
        'form': 'curve',
        'curve': {'sketch': 'profile', 'entity': 'L1', 'collection': '_lines'},
        'at': 0.5,
    },
}

_KIND_COLLECTION = {
    KIND_AXIS: 'reference_axes',
    KIND_POINT: 'reference_points',
    KIND_CSYS: 'coordinate_systems',
    KIND_PLANE_POINTS: 'datum_planes',
    KIND_PLANE_CURVE: 'datum_planes',
}


def _rebuild(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success, result.errors
    assert result.part is not None
    return result.part


class TestEmitRebuildsTheFiveKinds:
    @pytest.mark.parametrize('kind', list(_KIND_PICKS))
    def test_the_emitted_line_rebuilds_with_the_default_name(self, kind):
        name = next_reference_name(kind, BOX)
        assert name == {
            KIND_AXIS: 'Axis_1',
            KIND_POINT: 'Point_1',
            KIND_CSYS: 'CSys_1',
            KIND_PLANE_POINTS: 'Plane_1',
            KIND_PLANE_CURVE: 'Plane_1',
        }[kind]
        line = reference_source_line(kind, _KIND_PICKS[kind], name, 'mm')
        assert f'name={name!r}' in line
        edit = insert_reference_geometry_line(
            BOX, kind, _KIND_PICKS[kind], name=name)
        assert not isinstance(edit, Refusal), edit
        assert line in edit.text
        part = _rebuild(edit.text)
        collection = getattr(part, _KIND_COLLECTION[kind])
        assert len(collection) == 1
        assert collection[0].name == name


def test_collinear_three_points_shows_the_kernel_refusal():
    picks = {
        'form': 'points',
        'p1': (0.0, 0.0, 0.0),
        'p2': (10.0, 0.0, 0.0),
        'p3': (20.0, 0.0, 0.0),
    }
    edit = insert_reference_geometry_line(
        BOX, KIND_PLANE_POINTS, picks, name='Plane_1')
    assert not isinstance(edit, Refusal), edit
    with pytest.raises(ValueError, match='datum points are collinear'):
        execute_kenforma_source(edit.text)


def test_decision_5_strings_are_exact_literals():
    assert PART_REFUSAL == (
        'Reference geometry belongs on a part. Open the part, then place one.'
    )
    assert KIND_TITLES == {
        KIND_AXIS: 'Axis…',
        KIND_POINT: 'Point…',
        KIND_CSYS: 'Coordinate System…',
        KIND_PLANE_POINTS: 'Plane Through 3 Points…',
        KIND_PLANE_CURVE: 'Plane Normal to Curve…',
    }
    assert EMPTY_FEATURE_NAME == 'A feature name cannot be empty.'


def test_pick_n_more_is_the_pinned_shortfall():
    assert pick_more_message(2) == PICK_MORE.format(n=2)
    assert pick_more_message(2) == 'Pick 2 more'
    assert slots_missing(KIND_AXIS, {'form': 'points'}) == 2
    assert slots_missing(KIND_AXIS, {
        'form': 'points', 'points': [(0.0, 0.0, 0.0)],
    }) == 1
    assert slots_missing(KIND_POINT, {'form': 'face'}) == 1
    assert insert_reference_geometry_line(
        BOX, KIND_AXIS, {'form': 'points'}) == Refusal('Pick 2 more')


def test_a_file_with_no_part_is_refused():
    got = insert_reference_geometry_line(
        'x = 1\n', KIND_AXIS, _KIND_PICKS[KIND_AXIS], name='Axis_1')
    assert isinstance(got, Refusal)
    assert str(got) == PART_REFUSAL


def test_palette_catalog_lists_all_five():
    titles = {cmd.id: cmd.title for cmd in COMMAND_REGISTRY}
    for key, title in KIND_TITLES.items():
        spec_id = {
            KIND_AXIS: 'ref_axis',
            KIND_POINT: 'ref_point',
            KIND_CSYS: 'ref_csys',
            KIND_PLANE_POINTS: 'ref_plane_points',
            KIND_PLANE_CURVE: 'ref_plane_curve',
        }[key]
        assert titles[spec_id] == title
        hits = filter_commands(title.rstrip('…'))
        assert any(cmd.id == spec_id for cmd in hits), title


def test_picks_from_a_named_face_fill_the_point_slot():
    picks = picks_from_selection(KIND_POINT, faces=('Box.top',))
    assert picks['form'] == 'face'
    assert picks['face'] == 'Box.top'
    assert slots_missing(KIND_POINT, picks) == 0


_QAPP = None


def _require_qt():
    from ._qt import require_qt
    require_qt(allow_module_level=False)


def _require_editor_qt():
    from ._qt import require_editor_qt
    require_editor_qt(allow_module_level=False)


def _qapp():
    """Keep one QApplication alive for the process. A local dies too soon."""
    global _QAPP
    from PyQt6.QtWidgets import QApplication
    _QAPP = QApplication.instance() or QApplication([])
    return _QAPP


def test_the_dialog_refuses_ok_until_the_slots_are_full():
    _require_qt()
    from kenforma.ui.ref_geometry_dialog import ReferenceGeometryDialog

    _qapp()
    dialog = ReferenceGeometryDialog(None, kind=KIND_AXIS)
    try:
        assert dialog._note.text() == 'Pick 2 more'
        assert not dialog._ok.isEnabled()
        dialog._slot_edits[0].setText('0, 0, 0')
        assert dialog._note.text() == 'Pick 1 more'
        assert not dialog._ok.isEnabled()
        dialog._slot_edits[1].setText('0, 0, 10')
        assert dialog._note.text() == ''
        assert dialog._ok.isEnabled()
        placement = dialog.placement()
        assert isinstance(placement, ReferenceGeometryPlacement)
        assert placement.kind == KIND_AXIS
        assert placement.name == 'Axis_1'
        dialog._name.setText('   ')
        assert dialog._note.text() == 'A feature name cannot be empty.'
        assert not dialog._ok.isEnabled()
    finally:
        dialog.close()
        dialog.deleteLater()


def test_the_dialog_defaults_the_name_per_kind():
    _require_qt()
    from kenforma.ui.ref_geometry_dialog import ReferenceGeometryDialog

    _qapp()
    dialog = ReferenceGeometryDialog(
        None, kind=KIND_POINT, picks={'form': 'face', 'face': 'Box.top'})
    try:
        assert dialog._name.text() == 'Point_1'
        dialog._kind.setCurrentIndex(
            dialog._kind.findData(KIND_CSYS))
        assert dialog._name.text() == 'CSys_1'
    finally:
        dialog.close()
        dialog.deleteLater()


def _window(tmp_path, monkeypatch):
    _require_editor_qt()
    from pathlib import Path

    from PyQt6.QtCore import QSettings

    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import without_gl

    _qapp()
    settings_file = tmp_path / 'ref-geometry.ini'

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    home = tmp_path / 'home'
    home.mkdir()
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))
    with without_gl():
        host = KenformaMainWindow()
    return host


def test_one_undo_restores_byte_identical_source(tmp_path, monkeypatch):
    from ._ui_window import closing

    window = _window(tmp_path, monkeypatch)
    try:
        window._editor.setText(BOX)
        window._run_now = lambda: None
        window._ask_reference_geometry = lambda kind: ReferenceGeometryPlacement(
            kind=kind, picks=_KIND_PICKS[kind],
            name=next_reference_name(kind, BOX),
        )
        before = window._editor.text()
        window._insert_reference_axis()
        assert 'part.reference_axis(' in window._editor.text()
        assert window._editor.text() != before
        window._editor.undo()
        assert window._editor.text() == before
    finally:
        closing(window, destroy=True)


def test_a_non_part_document_disables_the_menu_with_the_pinned_tooltip(
        tmp_path, monkeypatch):
    from kenforma.ui.menu_walk import menu_label
    from ._ui_window import closing

    window = _window(tmp_path, monkeypatch)
    try:
        window._mate_result = type('R', (), {'assembly': object()})()
        window._refresh_reference_geometry_actions()
        assert window._reference_geometry_allowed() is False
        labels = []
        for action in window.menuBar().actions():
            menu = action.menu()
            if menu is None:
                continue
            if menu_label(action) == 'Insert':
                assert not menu.isEnabled()
                assert menu.toolTip() == PART_REFUSAL
                labels = [
                    menu_label(child) for child in menu.actions()
                ]
                for child in menu.actions():
                    sub = child.menu()
                    if sub is None:
                        continue
                    assert not sub.isEnabled()
                    assert sub.toolTip() == PART_REFUSAL
                    for item in sub.actions():
                        assert not item.isEnabled()
                        assert item.toolTip() == PART_REFUSAL
                        labels.append(menu_label(item))
        assert 'Reference Geometry' in labels
        for title in KIND_TITLES.values():
            assert title in labels
        window._insert_reference_axis()
        assert PART_REFUSAL in window._statusbar._msg_label.text()
    finally:
        closing(window, destroy=True)


def test_the_palette_harvest_lists_all_five_on_a_part(tmp_path, monkeypatch):
    from kenforma.ui.command_palette import bind_catalog, harvest_menu_commands
    from ._ui_window import closing

    window = _window(tmp_path, monkeypatch)
    try:
        window._editor.setText(BOX)
        window._refresh_reference_geometry_actions()
        bound = bind_catalog(
            window, harvest_menu_commands(window, context='part'))
        titles = {row.spec.title for row in bound}
        ids = {row.spec.id for row in bound}
        for key, title in KIND_TITLES.items():
            assert title in titles
            spec_id = {
                KIND_AXIS: 'ref_axis',
                KIND_POINT: 'ref_point',
                KIND_CSYS: 'ref_csys',
                KIND_PLANE_POINTS: 'ref_plane_points',
                KIND_PLANE_CURVE: 'ref_plane_curve',
            }[key]
            assert spec_id in ids
    finally:
        closing(window, destroy=True)
