"""
tests.test_ui_l12_features_numeric_text
======================================
Older Features dialogs adopt ``kenforma.ui._numeric_text``.

Extrude, Revolve edit, Chamfer, Fillet, Thicken and Offset Face parse
Unicode minus, full-width and Arabic decimals through the shared
normaliser, write ASCII numbers, and hint on a decimal comma.

Offscreen Qt. Copy pins are the literals written here.
Screenshots: /tmp/l12-04-features-numeric-{kind}-{palette}.png
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import QEvent  # noqa: E402
from PyQt6.QtGui import QFont, QPalette  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QDialog, QDialogButtonBox,
)

from kenforma.ui.chamfer_dialog import ChamferDialog  # noqa: E402
from kenforma.ui.extrude_dialog import ExtrudeDialog  # noqa: E402
from kenforma.ui.feature_edit import (  # noqa: E402
    ChamferEdit, ExtrudeEdit, FilletEdit, RevolveEdit, apply_edit,
)
from kenforma.ui.fillet_dialog import FilletDialog  # noqa: E402
from kenforma.ui.offset_face_dialog import (  # noqa: E402
    DISTANCE_NEEDED, OffsetFaceDialog, _field_refusal as offset_field_refusal,
)
from kenforma.ui.offset_face_emit import call_text as offset_call  # noqa: E402
from kenforma.ui.offset_face_place import OffsetFacePlacement  # noqa: E402
from kenforma.ui.picking import Refusal  # noqa: E402
from kenforma.ui.revolve_dialog import RevolveDialog  # noqa: E402
from kenforma.ui.rounding_emit import call_text as rounding_call  # noqa: E402
from kenforma.ui.rounding_place import RoundingPlacement  # noqa: E402
from kenforma.ui.theme import (  # noqa: E402
    PALETTE_A, PALETTE_B, current_theme, set_current_theme,
)
from kenforma.ui.thicken_dialog import (  # noqa: E402
    THICKNESS_NOT_FINITE, THICKNESS_NOT_POSITIVE, THICKNESS_OVERFLOWS,
    ThickenDialog, _field_refusal as thicken_field_refusal,
    unit_unresolved_reason,
)
from kenforma.ui.thicken_emit import call_text as thicken_call  # noqa: E402
from kenforma.ui.thicken_place import ThickenPlacement  # noqa: E402


SHOT = '/tmp/l12-04-features-numeric-{kind}-{palette}.png'
COMMA = '2,5'
COMMA_HINT = 'Use a point for decimals: 2.5, not 2,5.'
MINUS = '\u22125'
FULLWIDTH = '２．５'
ARABIC = '٢٫٥'
PADDED = '\u00a02.5\u00a0'
ASCII = '2.5'
FULLWIDTH_INT = '２'
SUPER = '10²'
VERTEX_NEEDS_XYZ = (
    'Vertex Chamfer needs a named vertex (<face>.vertex_N) or XYZ '
    'coordinates.')

EXTRUDE_SRC = """\
from kenforma.part import Part
from kenforma.units import UnitSystem, mm

part = Part(name='pad', units=UnitSystem('mm', 'degree'))

@part.sketch(part.XY_plane)
def pad_profile(sk):
    sk.polyline([
        (0 * mm, 0 * mm), (10 * mm, 0 * mm),
        (10 * mm, 10 * mm), (0 * mm, 10 * mm),
    ])
    return sk

part.extrude(pad_profile, depth=8.0 * mm, name='Pad')
"""

FILLET_SRC = EXTRUDE_SRC + "part.fillet('Pad.top', radius=1.0 * mm, name='Round')\n"
CHAMFER_SRC = EXTRUDE_SRC + "part.chamfer('Pad.top', distance=1.0 * mm, name='Lead')\n"

REVOLVE_SRC = """\
from kenforma.part import Part
from kenforma.units import UnitSystem, degree, mm

part = Part(name='ring', units=UnitSystem('mm', 'degree'))

@part.sketch(part.XZ_plane, name='sk_ring')
def profile(sk):
    sk.polyline([
        (10.0 * mm, 0.0 * mm), (20.0 * mm, 0.0 * mm),
        (20.0 * mm, 10.0 * mm), (10.0 * mm, 10.0 * mm),
    ], name='ring')
    return sk

part.revolve(profile, axis=part.axis.Z, angle=90 * degree, name='Body')
"""

POSITIVE_OK = (
    (FULLWIDTH, 2.5),
    (ARABIC, 2.5),
    (PADDED, 2.5),
    (ASCII, 2.5),
)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _close(dialog) -> None:
    if dialog is None:
        return
    try:
        dialog.close()
        dialog.deleteLater()
    except RuntimeError:
        return
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


def _snapshot_app(app):
    return app.styleSheet(), QPalette(app.palette()), current_theme()


def _restore_app(app, sheet, palette, theme) -> None:
    set_current_theme(theme, settings=None)
    app.setStyleSheet(sheet)
    app.setPalette(palette)


def _assert_app_unchanged(app, sheet, palette, theme) -> None:
    assert app.styleSheet() == sheet
    assert app.palette() == palette
    assert current_theme() is theme


def _thicken_refusal(text: str):
    return thicken_field_refusal(
        text,
        finite=THICKNESS_NOT_FINITE.format(unit='mm'),
        overflow=THICKNESS_OVERFLOWS.format(unit='mm'),
        unresolved=unit_unresolved_reason('mm'),
        needed=THICKNESS_NOT_POSITIVE.format(unit='mm'),
        allow_blank=False,
        unit='mm',
    )


def _offset_refusal(text: str):
    return offset_field_refusal(
        text,
        finite='finite',
        needed=DISTANCE_NEEDED.format(unit='mm'),
        unresolved='unresolved',
        unit='mm',
    )


def _call_line(source: str, needle: str) -> str:
    return next(line for line in source.splitlines() if needle in line)


# ── Parse pins ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize('raw, expected', POSITIVE_OK)
def test_extrude_depth_parses_unicode(qapp, raw, expected):
    dialog = ExtrudeDialog(None, unit='mm', depth=10.0)
    try:
        dialog._depth.setText(raw)
        assert dialog.depth_magnitude() == expected
    finally:
        _close(dialog)


def test_extrude_unicode_minus_keeps_existing_copy(qapp):
    dialog = ExtrudeDialog(None, unit='mm', depth=10.0)
    try:
        dialog._depth.setText(MINUS)
        assert dialog.depth_magnitude() is None
        dialog.accept()
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert dialog._note.text() == 'Extrude needs a depth in mm.'
    finally:
        _close(dialog)


@pytest.mark.parametrize('raw, expected', POSITIVE_OK)
def test_revolve_angle_parses_unicode(qapp, raw, expected):
    dialog = RevolveDialog(None, unit='degree', angle=90.0)
    try:
        dialog._angle.setText(raw)
        assert dialog.angle_magnitude() == expected
    finally:
        _close(dialog)


def test_revolve_unicode_minus_keeps_existing_copy(qapp):
    dialog = RevolveDialog(None, unit='degree', angle=90.0)
    try:
        dialog._angle.setText(MINUS)
        assert dialog.angle_magnitude() is None
        dialog.accept()
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert dialog._note.text() == 'Revolve needs an angle in degree.'
    finally:
        _close(dialog)


@pytest.mark.parametrize('raw, expected', POSITIVE_OK)
def test_chamfer_distance_parses_unicode(qapp, raw, expected):
    dialog = ChamferDialog(None, unit='mm', distance=1.0)
    try:
        dialog._distance.setText(raw)
        assert dialog.distance_magnitude() == expected
    finally:
        _close(dialog)


def test_chamfer_unicode_minus_keeps_existing_copy(qapp):
    dialog = ChamferDialog(None, unit='mm', distance=1.0)
    try:
        dialog._distance.setText(MINUS)
        assert dialog.distance_magnitude() is None
        assert dialog.commit_error() == 'Chamfer needs a distance in mm.'
    finally:
        _close(dialog)


@pytest.mark.parametrize('raw, expected', POSITIVE_OK)
def test_fillet_radius_parses_unicode(qapp, raw, expected):
    dialog = FilletDialog(None, unit='mm', radius=1.0)
    try:
        dialog._radius.setText(raw)
        assert dialog.radius_magnitude() == expected
    finally:
        _close(dialog)


def test_fillet_unicode_minus_keeps_existing_copy(qapp):
    dialog = FilletDialog(None, unit='mm', radius=1.0)
    try:
        dialog._radius.setText(MINUS)
        assert dialog.radius_magnitude() is None
        assert dialog.commit_error() == 'Fillet needs a radius in mm.'
    finally:
        _close(dialog)


@pytest.mark.parametrize('raw, expected', POSITIVE_OK)
def test_thicken_thickness_parses_unicode(qapp, raw, expected):
    dialog = ThickenDialog(None, unit='mm', thickness=2.0, face='Box.top')
    try:
        dialog._thickness.setText(raw)
        assert dialog.thickness_magnitude() == expected
    finally:
        _close(dialog)


def test_thicken_unicode_minus_keeps_existing_copy(qapp):
    dialog = ThickenDialog(None, unit='mm', thickness=2.0, face='Box.top')
    try:
        dialog._thickness.setText(MINUS)
        assert dialog.thickness_magnitude() is None
        assert _thicken_refusal(MINUS) == (
            'Thicken needs a positive thickness in mm.')
    finally:
        _close(dialog)


@pytest.mark.parametrize('raw, expected', POSITIVE_OK)
def test_offset_face_distance_parses_unicode(qapp, raw, expected):
    dialog = OffsetFaceDialog(None, unit='mm', distance=2.0, face='Box.top')
    try:
        dialog._distance.setText(raw)
        assert dialog.distance_magnitude() == expected
    finally:
        _close(dialog)


def test_offset_face_unicode_minus_is_signed(qapp):
    dialog = OffsetFaceDialog(None, unit='mm', distance=2.0, face='Box.top')
    try:
        dialog._distance.setText(MINUS)
        assert dialog.distance_magnitude() == -5.0
        assert _offset_refusal(MINUS) is None
    finally:
        _close(dialog)


# ── Decimal comma ────────────────────────────────────────────────────────────


def test_extrude_decimal_comma_is_accept_note(qapp):
    dialog = ExtrudeDialog(None, unit='mm', depth=10.0)
    try:
        dialog._depth.setText(COMMA)
        dialog.accept()
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert dialog._note.text() == COMMA_HINT
    finally:
        _close(dialog)


def test_revolve_decimal_comma_is_accept_note(qapp):
    dialog = RevolveDialog(None, unit='degree', angle=90.0)
    try:
        dialog._angle.setText(COMMA)
        dialog.accept()
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert dialog._note.text() == COMMA_HINT
    finally:
        _close(dialog)


def test_chamfer_decimal_comma_is_refusal_return(qapp):
    dialog = ChamferDialog(None, unit='mm', distance=1.0)
    try:
        dialog._distance.setText(COMMA)
        assert dialog.commit_error() == COMMA_HINT
    finally:
        _close(dialog)


def test_fillet_decimal_comma_is_refusal_return(qapp):
    dialog = FilletDialog(None, unit='mm', radius=1.0)
    try:
        dialog._radius.setText(COMMA)
        assert dialog.commit_error() == COMMA_HINT
    finally:
        _close(dialog)


def test_thicken_decimal_comma_is_field_refusal():
    assert _thicken_refusal(COMMA) == COMMA_HINT


def test_offset_face_decimal_comma_is_field_refusal():
    assert _offset_refusal(COMMA) == COMMA_HINT


# ── Superscripts stay refused (H1) ───────────────────────────────────────────


def _vertex_xyz_dialog():
    dialog = ChamferDialog(
        None, unit='mm', selector=('Box.top',), title='Chamfer face',
        for_place=True)
    dialog._type.setCurrentText('Vertex Chamfer')
    dialog._vertex.setText('')
    dialog._d1.setText('1')
    dialog._d2.setText('1')
    dialog._d3.setText('1')
    return dialog


def test_extrude_superscript_is_existing_refusal(qapp):
    source = EXTRUDE_SRC
    dialog = ExtrudeDialog(None, unit='mm', depth=10.0)
    try:
        dialog._depth.setText(SUPER)
        assert dialog.depth_magnitude() is None
        dialog.accept()
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert dialog._note.text() == 'Extrude needs a depth in mm.'
        got = apply_edit(
            source, ExtrudeEdit(name='Pad', depth=dialog.depth_magnitude()))
        assert isinstance(got, Refusal)
        assert source == EXTRUDE_SRC
    finally:
        _close(dialog)


def test_revolve_superscript_is_existing_refusal(qapp):
    source = REVOLVE_SRC
    dialog = RevolveDialog(None, unit='degree', angle=90.0)
    try:
        dialog._angle.setText(SUPER)
        assert dialog.angle_magnitude() is None
        dialog.accept()
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert dialog._note.text() == 'Revolve needs an angle in degree.'
        got = apply_edit(
            source, RevolveEdit(name='Body', angle=dialog.angle_magnitude()))
        assert isinstance(got, Refusal)
        assert source == REVOLVE_SRC
    finally:
        _close(dialog)


def test_chamfer_distance_superscript_is_existing_refusal(qapp):
    source = CHAMFER_SRC
    dialog = ChamferDialog(None, unit='mm', distance=1.0)
    try:
        dialog._distance.setText(SUPER)
        assert dialog.distance_magnitude() is None
        assert dialog.commit_error() == 'Chamfer needs a distance in mm.'
        dialog.accept()
        assert dialog.result() != QDialog.DialogCode.Accepted
        got = apply_edit(
            source,
            ChamferEdit(name='Lead', distance=dialog.distance_magnitude()))
        assert isinstance(got, Refusal)
        assert source == CHAMFER_SRC
    finally:
        _close(dialog)


def _assert_vertex_axis_superscript_refused(qapp, axis):
    source = CHAMFER_SRC
    dialog = _vertex_xyz_dialog()
    try:
        dialog._x.setText('1')
        dialog._y.setText('2')
        dialog._z.setText('3')
        getattr(dialog, f'_{axis}').setText(SUPER)
        assert dialog.commit_error() == VERTEX_NEEDS_XYZ
        dialog.accept()
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert dialog.placement() is None
        assert source == CHAMFER_SRC
    finally:
        _close(dialog)


def test_chamfer_vertex_x_superscript_is_existing_refusal(qapp):
    _assert_vertex_axis_superscript_refused(qapp, 'x')


def test_chamfer_vertex_y_superscript_is_existing_refusal(qapp):
    _assert_vertex_axis_superscript_refused(qapp, 'y')


def test_chamfer_vertex_z_superscript_is_existing_refusal(qapp):
    _assert_vertex_axis_superscript_refused(qapp, 'z')


def test_fillet_superscript_is_existing_refusal(qapp):
    source = FILLET_SRC
    dialog = FilletDialog(None, unit='mm', radius=1.0)
    try:
        dialog._radius.setText(SUPER)
        assert dialog.radius_magnitude() is None
        assert dialog.commit_error() == 'Fillet needs a radius in mm.'
        dialog.accept()
        assert dialog.result() != QDialog.DialogCode.Accepted
        got = apply_edit(
            source, FilletEdit(name='Round', radius=dialog.radius_magnitude()))
        assert isinstance(got, Refusal)
        assert source == FILLET_SRC
    finally:
        _close(dialog)


def test_thicken_superscript_is_existing_refusal(qapp):
    source = EXTRUDE_SRC
    dialog = ThickenDialog(None, unit='mm', thickness=2.0, face='Box.top')
    try:
        dialog._thickness.setText(SUPER)
        assert dialog.thickness_magnitude() is None
        assert _thicken_refusal(SUPER) == (
            'Thicken needs a positive thickness in mm.')
        dialog.accept()
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert dialog._thickness_reason.text() == (
            'Thicken needs a positive thickness in mm.')
        assert source == EXTRUDE_SRC
    finally:
        _close(dialog)


def test_offset_face_superscript_is_existing_refusal(qapp):
    source = EXTRUDE_SRC
    dialog = OffsetFaceDialog(None, unit='mm', distance=2.0, face='Box.top')
    try:
        dialog._distance.setText(SUPER)
        assert dialog.distance_magnitude() is None
        assert _offset_refusal(SUPER) == (
            'Offset face needs a non-zero distance in mm.')
        dialog.accept()
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert dialog._distance_reason.text() == (
            'Offset face needs a non-zero distance in mm.')
        assert source == EXTRUDE_SRC
    finally:
        _close(dialog)


# ── Chamfer vertex XYZ ───────────────────────────────────────────────────────


def test_chamfer_vertex_xyz_normalises_unicode(qapp):
    dialog = ChamferDialog(
        None, unit='mm', selector=('Box.top',), title='Chamfer face',
        for_place=True)
    try:
        dialog._type.setCurrentText('Vertex Chamfer')
        dialog._vertex.setText('')
        dialog._x.setText('\u22121')
        dialog._y.setText('２')
        dialog._z.setText('3')
        dialog._d1.setText('1')
        dialog._d2.setText('1')
        dialog._d3.setText('1')
        assert dialog.commit_error() == ''
        placement = dialog.placement()
        assert placement is not None
        assert placement.vertex_xyz == (-1.0, 2.0, 3.0)
    finally:
        _close(dialog)


# ── Emitted source is ASCII ──────────────────────────────────────────────────


def test_extrude_fullwidth_write_is_ascii_literal(qapp):
    dialog = ExtrudeDialog(None, unit='mm', depth=8.0)
    try:
        dialog._depth.setText(FULLWIDTH_INT)
        depth = dialog.depth_magnitude()
        assert depth == 2.0
        got = apply_edit(EXTRUDE_SRC, ExtrudeEdit(name='Pad', depth=depth))
        line = _call_line(got.text, 'part.extrude')
        assert line == (
            "part.extrude(pad_profile, depth=2.0 * mm, name='Pad')")
        assert line.isascii()
        assert '２' not in got.text
    finally:
        _close(dialog)


def test_revolve_fullwidth_write_is_ascii_literal(qapp):
    dialog = RevolveDialog(None, unit='degree', angle=90.0)
    try:
        dialog._angle.setText(FULLWIDTH_INT)
        angle = dialog.angle_magnitude()
        assert angle == 2.0
        got = apply_edit(
            REVOLVE_SRC, RevolveEdit(name='Body', angle=angle))
        line = _call_line(got.text, 'part.revolve')
        assert line == (
            'part.revolve(profile, axis=part.axis.Z, '
            "angle=2.0 * degree, name='Body')")
        assert line.isascii()
        assert '２' not in got.text
    finally:
        _close(dialog)


def test_chamfer_fullwidth_write_is_ascii_literal(qapp):
    dialog = ChamferDialog(None, unit='mm', distance=1.0)
    try:
        dialog._distance.setText(FULLWIDTH_INT)
        magnitude = dialog.distance_magnitude()
        assert magnitude == 2.0
        text = rounding_call(
            'part',
            RoundingPlacement(
                kind='chamfer', edge='Box.top.edge_0', magnitude=magnitude),
            'mm')
        assert text == (
            "part.chamfer('Box.top.edge_0', distance=2.0 * mm)")
        assert text.isascii()
        got = apply_edit(
            CHAMFER_SRC, ChamferEdit(name='Lead', distance=magnitude))
        line = _call_line(got.text, 'part.chamfer')
        assert line == (
            "part.chamfer('Pad.top', distance=2.0 * mm, name='Lead')")
        assert line.isascii()
        assert '２' not in got.text
    finally:
        _close(dialog)


def test_fillet_fullwidth_write_is_ascii_literal(qapp):
    dialog = FilletDialog(None, unit='mm', radius=1.0)
    try:
        dialog._radius.setText(FULLWIDTH_INT)
        radius = dialog.radius_magnitude()
        assert radius == 2.0
        text = rounding_call(
            'part',
            RoundingPlacement(
                kind='fillet', edge='Box.top.edge_0', magnitude=radius),
            'mm')
        assert text == (
            "part.fillet('Box.top.edge_0', radius=2.0 * mm, "
            'tangent_chain=True)')
        assert text.isascii()
        got = apply_edit(
            FILLET_SRC, FilletEdit(name='Round', radius=radius))
        line = _call_line(got.text, 'part.fillet')
        assert line == (
            "part.fillet('Pad.top', radius=2.0 * mm, name='Round')")
        assert line.isascii()
        assert '２' not in got.text
    finally:
        _close(dialog)


def test_thicken_fullwidth_write_is_ascii_literal(qapp):
    dialog = ThickenDialog(None, unit='mm', thickness=1.0, face='sheet_profile')
    try:
        dialog._thickness.setText(FULLWIDTH_INT)
        thickness = dialog.thickness_magnitude()
        assert thickness == 2.0
        text = thicken_call(
            'part',
            ThickenPlacement(face='sheet_profile', thickness=thickness),
            'mm')
        assert text == "part.thicken('sheet_profile', 2.0 * mm)"
        assert text.isascii()
        assert '２' not in text
    finally:
        _close(dialog)


def test_offset_face_fullwidth_write_is_ascii_literal(qapp):
    dialog = OffsetFaceDialog(None, unit='mm', distance=1.0, face='Box.top')
    try:
        dialog._distance.setText(FULLWIDTH_INT)
        distance = dialog.distance_magnitude()
        assert distance == 2.0
        text = offset_call(
            'part',
            OffsetFacePlacement(face='Box.top', distance=distance),
            'mm')
        assert text == "part.offset_face('Box.top', 2.0 * mm)"
        assert text.isascii()
        assert '２' not in text
    finally:
        _close(dialog)


def test_chamfer_vertex_xyz_write_is_ascii_literal(qapp):
    dialog = ChamferDialog(
        None, unit='mm', selector=('Box.top',), title='Chamfer face',
        for_place=True)
    try:
        dialog._type.setCurrentText('Vertex Chamfer')
        dialog._x.setText('\u22121')
        dialog._y.setText('２')
        dialog._z.setText('3')
        dialog._d1.setText('１')
        dialog._d2.setText('２')
        dialog._d3.setText('3')
        placement = dialog.placement()
        assert placement.vertex_xyz == (-1.0, 2.0, 3.0)
        text = rounding_call('part', placement, 'mm')
        assert text == (
            'part.chamfer_vertex(('
            '-1.0 * mm, 2.0 * mm, 3.0 * mm), '
            '1.0 * mm, 2.0 * mm, 3.0 * mm)')
        assert text.isascii()
        assert '\u2212' not in text
        assert '２' not in text
        assert '１' not in text
    finally:
        _close(dialog)


# ── Screenshots ──────────────────────────────────────────────────────────────


def _shot(widget, kind, palette_name, qapp):
    widget.show()
    widget.adjustSize()
    hint = widget.minimumSizeHint()
    widget.resize(max(widget.width(), hint.width(), 420),
                  max(widget.height(), hint.height(), 180))
    qapp.processEvents()
    path = SHOT.format(kind=kind, palette=palette_name)
    pix = widget.grab()
    assert not pix.isNull(), path
    assert pix.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 100
    return path


@pytest.mark.xdist_group('app_chrome')
def test_decimal_comma_screenshots_both_palettes(qapp):
    from kenforma.ui.app import application_stylesheet

    sheet, palette, theme = _snapshot_app(qapp)
    dialogs = []
    try:
        qapp.setPalette(qapp.style().standardPalette())
        qapp.processEvents()
        for pal in (PALETTE_A, PALETTE_B):
            set_current_theme(pal, settings=None)
            qapp.setStyleSheet(application_stylesheet(pal))
            extrude = ExtrudeDialog(None, unit='mm', depth=10.0)
            dialogs.append(extrude)
            extrude.show()
            qapp.processEvents()
            extrude._depth.setText(COMMA)
            extrude.accept()
            assert extrude.result() != QDialog.DialogCode.Accepted
            assert extrude._note.text() == COMMA_HINT
            _shot(extrude, 'extrude-comma', pal.name, qapp)

            offset = OffsetFaceDialog(
                None, unit='mm', distance=2.0, face='Box.top')
            dialogs.append(offset)
            offset.show()
            qapp.processEvents()
            offset._distance.setText(COMMA)
            offset.accept()
            assert offset.result() != QDialog.DialogCode.Accepted
            assert offset._distance_reason.text() == COMMA_HINT
            _shot(offset, 'offset-comma', pal.name, qapp)
        _restore_app(qapp, sheet, palette, theme)
        _assert_app_unchanged(qapp, sheet, palette, theme)
    finally:
        for dialog in dialogs:
            _close(dialog)
        _assert_app_unchanged(qapp, sheet, palette, theme)
        _restore_app(qapp, sheet, palette, theme)


# ── Comma-hint geometry (UXC 6783364437) ─────────────────────────────────────


NARROW_WIDTH = 360
_HINT_FONT_CASES = (
    ('px', 13, None, '13px-default'),
    ('px', 13, NARROW_WIDTH, '13px-narrow'),
    ('pt', 12, None, '12pt-default'),
    ('pt', 12, NARROW_WIDTH, '12pt-narrow'),
    ('pt', 14, None, '14pt-default'),
    ('pt', 14, NARROW_WIDTH, '14pt-narrow'),
)
_HINT_KINDS = ('extrude', 'revolve', 'chamfer', 'fillet', 'offset')


def _snapshot_chrome(app):
    return (
        app.styleSheet(),
        QPalette(app.palette()),
        QFont(app.font()),
        current_theme(),
    )


def _restore_chrome(app, sheet, palette, font, theme) -> None:
    set_current_theme(theme, settings=None)
    app.setFont(font)
    app.setStyleSheet(sheet)
    app.setPalette(palette)


def _assert_chrome_unchanged(app, sheet, palette, font, theme) -> None:
    assert app.styleSheet() == sheet
    assert app.palette() == palette
    assert app.font() == font
    assert current_theme() is theme


def _apply_probe_chrome(app, *, kind: str, size: int) -> None:
    from kenforma.ui.app import application_stylesheet

    app.setPalette(app.style().standardPalette())
    app.processEvents()
    set_current_theme(PALETTE_A, settings=None)
    sheet = application_stylesheet(PALETTE_A)
    font = QFont(app.font())
    if kind == 'px':
        sheet = sheet.replace('font-size: 13px;', f'font-size: {size}px;')
        font.setPixelSize(size)
    else:
        sheet = sheet.replace('font-size: 13px;', f'font-size: {size}pt;')
        font.setPointSize(size)
    app.setStyleSheet(sheet)
    app.setFont(font)
    app.processEvents()


def _comma_dialog(kind: str):
    if kind == 'extrude':
        dialog = ExtrudeDialog(None, unit='mm', depth=10.0)
        return dialog, dialog._depth, dialog._note
    if kind == 'revolve':
        dialog = RevolveDialog(None, unit='degree', angle=90.0)
        return dialog, dialog._angle, dialog._note
    if kind == 'chamfer':
        dialog = ChamferDialog(None, unit='mm', distance=1.0)
        return dialog, dialog._distance, dialog._note
    if kind == 'fillet':
        dialog = FilletDialog(None, unit='mm', radius=1.0)
        return dialog, dialog._radius, dialog._note
    dialog = OffsetFaceDialog(None, unit='mm', distance=2.0, face='Box.top')
    return dialog, dialog._distance, dialog._distance_reason


def _mapped_rect(dialog, widget):
    rect = widget.rect()
    rect.moveTopLeft(widget.mapTo(dialog, widget.rect().topLeft()))
    return rect


def _assert_hint_geometry(dialog, note, qapp) -> None:
    qapp.processEvents()
    assert note.isVisible() is True
    assert note.text() == COMMA_HINT
    assert note.width() > 0
    needed = note.heightForWidth(max(note.width(), 1))
    assert needed > 0
    assert note.height() >= needed, (
        note.objectName(), note.width(), note.height(), needed)
    box = dialog.findChild(QDialogButtonBox)
    assert box is not None
    note_rect = _mapped_rect(dialog, note)
    for widget in (
            box,
            box.button(QDialogButtonBox.StandardButton.Ok),
            box.button(QDialogButtonBox.StandardButton.Cancel),
    ):
        assert widget is not None
        other = _mapped_rect(dialog, widget)
        assert not note_rect.intersects(other), (
            note.objectName(), note_rect, widget.objectName(), other)
    if isinstance(dialog, OffsetFaceDialog):
        guidance = dialog._note
        assert guidance.text() == 'Positive is along the face normal.'
        assert not note_rect.intersects(_mapped_rect(dialog, guidance)), (
            note_rect, _mapped_rect(dialog, guidance))


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('kind', _HINT_KINDS)
@pytest.mark.parametrize(
    'font_kind, font_size, width',
    [(k, s, w) for k, s, w, _id in _HINT_FONT_CASES],
    ids=[_id for _k, _s, _w, _id in _HINT_FONT_CASES],
)
def test_comma_hint_geometry_unclipped(
        qapp, kind, font_kind, font_size, width):
    sheet, palette, font, theme = _snapshot_chrome(qapp)
    dialog = None
    try:
        _apply_probe_chrome(qapp, kind=font_kind, size=font_size)
        dialog, field, note = _comma_dialog(kind)
        dialog.show()
        qapp.processEvents()
        field.setText(COMMA)
        dialog.accept()
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert note.text() == COMMA_HINT
        qapp.processEvents()
        if width is not None:
            dialog.resize(
                width,
                max(dialog.height(), dialog.minimumSizeHint().height()))
            qapp.processEvents()
        _assert_hint_geometry(dialog, note, qapp)
        _restore_chrome(qapp, sheet, palette, font, theme)
        _assert_chrome_unchanged(qapp, sheet, palette, font, theme)
    finally:
        _close(dialog)
        _restore_chrome(qapp, sheet, palette, font, theme)
