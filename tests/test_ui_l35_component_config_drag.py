"""L35 #3: Configure Component keeps a taller user drag; note fits its text.

#4002 UXC: the dialog snapped a taller drag back (500 -> 219). It now
auto-sizes only while the height is still auto-sized. Once the user drags,
their height is kept above the fitted floor, and the extra height goes to a
stretch under the note, not the note. #4002 UI F-1 / F-3 / F-4 are
pinned here too.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from kenforma.ui.product_component_configuration import NEED_INSTANCE
from tests.test_ui_l17_component_configuration import (
    NEED_LITERAL_ADD,
    AssemblyHost,
    _apply_note_probe_qss,
    _restore_note_probe_qss,
    _run_assembly,
    _teardown,
)

pytest.importorskip('PyQt6.QtWidgets')

DIALOG_PY = (
    Path(__file__).resolve().parents[1]
    / 'kenforma' / 'ui' / 'product_component_configuration_dialog.py')
LONG = NEED_LITERAL_ADD.format(name='Light')
WIDTH = 340


def _open(qapp, tmp_path, probe):
    from kenforma.ui.product_component_configuration_dialog import (
        ComponentConfigurationDialog,
    )
    assembly, source = _run_assembly(tmp_path)
    dialog = ComponentConfigurationDialog(
        window=AssemblyHost(source, assembly), source=source,
        assembly=assembly)
    dialog.setFont(probe)
    dialog.show()
    dialog.setMinimumWidth(0)
    dialog.resize(WIDTH, max(dialog.height(), 1))
    qapp.processEvents()
    return dialog


def _status(dialog, qapp, text) -> int:
    dialog.set_status(text)
    qapp.processEvents()
    dialog.layout().activate()
    qapp.processEvents()
    return int(dialog.height())


def _drag(dialog, qapp, height) -> int:
    dialog.resize(dialog.width(), height)
    qapp.processEvents()
    return int(dialog.height())


def _text_height(note) -> int:
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFontMetrics
    rect = note.contentsRect()
    flags = int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft
                | Qt.AlignmentFlag.AlignTop)
    return int(QFontMetrics(note.font(), note).boundingRect(
        0, 0, max(1, rect.width()), 10000, flags, note.text()).height())


def _assert_fits(dialog):
    from PyQt6.QtCore import QPoint
    note = dialog._note
    rect = note.contentsRect()
    assert _text_height(note) <= rect.height()
    note_bottom = note.mapTo(dialog, QPoint(0, note.height())).y()
    ok_top = dialog._ok.mapTo(dialog, QPoint(0, 0)).y()
    assert note_bottom <= ok_top


@pytest.fixture(params=('13px', '14pt'))
def probe(request, qapp):
    previous, font = _apply_note_probe_qss(qapp, request.param)
    try:
        yield font
    finally:
        _restore_note_probe_qss(qapp, previous)


@pytest.mark.xdist_group('app_chrome')
def test_auto_sized_follows_both_ways(qapp, tmp_path, probe):
    dialog = _open(qapp, tmp_path, probe)
    try:
        empty = _status(dialog, qapp, '')
        short = _status(dialog, qapp, NEED_INSTANCE)
        _assert_fits(dialog)
        long = _status(dialog, qapp, LONG)
        _assert_fits(dialog)
        assert long > short >= empty
        assert _status(dialog, qapp, '') == empty
        assert getattr(dialog, '_user_height', None) is None
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
def test_taller_drag_is_kept_and_note_stays_text_sized(
        qapp, tmp_path, probe):
    dialog = _open(qapp, tmp_path, probe)
    try:
        _status(dialog, qapp, '')
        fitted_long = _status(dialog, qapp, LONG)
        _status(dialog, qapp, '')
        tall = fitted_long + 200
        assert _drag(dialog, qapp, tall) == tall
        assert dialog._user_height == tall
        assert _status(dialog, qapp, LONG) == tall
        _assert_fits(dialog)
        note = dialog._note
        # F-1: the extra height must not go to the note.
        assert note.height() <= note.minimumHeight() + 2
        assert _status(dialog, qapp, NEED_INSTANCE) == tall
        assert _status(dialog, qapp, '') == tall
        assert note.height() <= note.minimumHeight() + 2
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
def test_long_note_raises_a_short_drag(qapp, tmp_path, probe):
    dialog = _open(qapp, tmp_path, probe)
    try:
        empty = _status(dialog, qapp, '')
        fitted_long = _status(dialog, qapp, LONG)
        _status(dialog, qapp, '')
        dragged = empty + 4
        assert fitted_long > dragged
        assert _drag(dialog, qapp, dragged) == dragged
        assert _status(dialog, qapp, LONG) == fitted_long
        _assert_fits(dialog)
        assert _status(dialog, qapp, '') == dragged
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
def test_drag_back_to_the_floor_returns_to_auto_fit(
        qapp, tmp_path, probe):
    dialog = _open(qapp, tmp_path, probe)
    try:
        empty = _status(dialog, qapp, '')
        tall = empty + 200
        assert _drag(dialog, qapp, tall) == tall
        assert dialog._user_height == tall
        # A WM drag that ends at the minimum (or a flick below it)
        # must forget the remembered height, not snap back up.
        assert _drag(dialog, qapp, 40) == empty
        assert getattr(dialog, '_user_height', None) is None
        long = _status(dialog, qapp, LONG)
        _assert_fits(dialog)
        assert long > empty
        assert _status(dialog, qapp, '') == empty
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
def test_cannot_drag_below_fitted_floor(qapp, tmp_path, probe):
    dialog = _open(qapp, tmp_path, probe)
    try:
        fitted_long = _status(dialog, qapp, LONG)
        assert _drag(dialog, qapp, 40) == fitted_long
        assert getattr(dialog, '_user_height', None) is None
        _assert_fits(dialog)
    finally:
        _teardown(dialog)


def _fit_source() -> str:
    tree = ast.parse(DIALOG_PY.read_text(encoding='utf-8'))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and (
                node.name == '_fit_wrapped_labels'):
            return ast.unparse(node)
    raise AssertionError('_fit_wrapped_labels not found')


def test_dead_width_condition_and_inert_policy_gone():
    text = DIALOG_PY.read_text(encoding='utf-8')
    assert 'max(self.width(), 1) != self.width()' not in _fit_source()
    assert 'QSizePolicy' not in text
    assert "'_user_height'" in _fit_source()


@pytest.mark.xdist_group('app_chrome')
def test_qt_forced_growth_is_not_a_user_drag(qapp, tmp_path, probe):
    dialog = _open(qapp, tmp_path, probe)
    try:
        empty = _status(dialog, qapp, '')
        dialog.setMinimumHeight(empty + 60)
        qapp.processEvents()
        assert dialog.height() == empty + 60
        assert getattr(dialog, '_user_height', None) is None
        dialog.setMinimumHeight(0)
        qapp.processEvents()
        assert _status(dialog, qapp, '') == empty
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
def test_pre_show_resize_is_not_a_user_height(qapp, tmp_path, probe):
    from PyQt6.QtCore import QSize
    from PyQt6.QtGui import QResizeEvent
    from kenforma.ui.product_component_configuration_dialog import (
        ComponentConfigurationDialog,
    )
    assembly, source = _run_assembly(tmp_path)
    dialog = ComponentConfigurationDialog(
        window=AssemblyHost(source, assembly), source=source,
        assembly=assembly)
    dialog.setFont(probe)
    try:
        assert not dialog.isVisible()
        floor = max(
            int(dialog.minimumHeight()),
            int(dialog.minimumSizeHint().height()),
        )
        tall = floor + 200
        dialog.resize(WIDTH, tall)
        qapp.processEvents()
        assert getattr(dialog, '_user_height', None) is None
        # Qt defers a pre-show resize() until show() with an invalid
        # oldSize. Call the hook with a caller-shaped event while hidden
        # so dropping the isVisible guard would stick as the user height.
        dialog._note_user_height(QResizeEvent(
            QSize(WIDTH, tall), QSize(WIDTH, floor + 10)))
        assert getattr(dialog, '_user_height', None) is None
        dialog.show()
        qapp.processEvents()
        assert getattr(dialog, '_user_height', None) is None
        empty = _status(dialog, qapp, '')
        assert _status(dialog, qapp, LONG) > empty
        assert _status(dialog, qapp, '') == empty
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
def test_fit_shrink_to_the_floor_keeps_a_raised_drag(qapp, tmp_path, probe):
    # The fit's own shrink (long -> medium note) lands at the floor; only the
    # _fitting guard keeps it from clearing the user's height (review N5).
    dialog = _open(qapp, tmp_path, probe)
    try:
        medium = LONG[:len(LONG) // 2]
        empty = _status(dialog, qapp, '')
        mid = _status(dialog, qapp, medium)
        long = _status(dialog, qapp, LONG)
        _status(dialog, qapp, '')
        dragged = empty + 2
        assert long > mid > dragged
        assert _drag(dialog, qapp, dragged) == dragged
        assert _status(dialog, qapp, LONG) == long
        assert _status(dialog, qapp, medium) == mid
        assert dialog._user_height == dragged
        assert _status(dialog, qapp, '') == dragged
    finally:
        _teardown(dialog)
