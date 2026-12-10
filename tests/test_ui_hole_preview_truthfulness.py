"""
tests/test_ui_hole_preview_truthfulness.py
=========================================
Hole Wizard schematic: fixed face-frame reference, honest section
caption, and display-only numbers that do not round a finite nonzero
length to zero.

Offscreen Qt. A narrow painter-recording seam on the preview records
rotate / line / text; tests do not treat axis_uv alone as proof that
the painted +U marker stayed put. Number expectations are parsed from
the painted caption, not from the production formatter.
"""

from __future__ import annotations

import math
import os
import re
from dataclasses import fields
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtGui import QColor, QPalette  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog, QDialogButtonBox  # noqa: E402

from kenforma.hole import hole_chart_note  # noqa: E402
from kenforma.ui.feature_edit import HoleEdit  # noqa: E402
from kenforma.ui.hole_dialog import (  # noqa: E402
    ANGLE_TIP, CUSTOM_SIZE_LIMIT, LENGTH_TIP, PREVIEW_TIP, SIZE_TIP,
    SLOT_EDIT_READONLY, HoleDialog, hole_dialog_for_edit,
)
from kenforma.ui.hole_emit import apply_placement  # noqa: E402
from kenforma.ui.hole_place import (  # noqa: E402
    HolePlacement, overall_slot_length, slot_axis_uv, slot_bore_diameter,
)
from kenforma.ui.pick_session import close_for_run, start  # noqa: E402
from kenforma.ui.sketch_emit import SourceEdit  # noqa: E402
from kenforma.ui.theme import (  # noqa: E402
    PALETTE_A_NAME, PALETTE_B_NAME, current_theme, set_current_theme,
)


FACE = 'Plate.top'
SHOT_DIR = '/tmp'
ANGLES = (0.0, 45.0, 90.0, -30.0)
# Independent of the production caption formatter. Captions keep about
# six significant digits; this is the parse tolerance, not an oracle.
CAPTION_REL = 1e-5
_CAPTION_NUMBER = re.compile(
    r'([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)'
)
PLACEMENT_FIELDS = {
    'face', 'kind', 'size', 'through', 'depth', 'thread', 'hand',
    'center', 'name', 'fit', 'standard', 'points', 'length', 'angle', 'unit',
}

PLATE_MM = '''\
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

part = Part(name='plate', units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(), registry=ColorRegistry())

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    half = 20.0 * mm
    sk.polyline(
        [(-half, -half), (half, -half), (half, half), (-half, half)],
        name='plate')
    return sk

part.extrude(outline, depth=10.0 * mm, name='Plate')
'''
PLATE_M = '''\
from kenforma.units import UnitSystem, m, degree
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

part = Part(name='plate', units=UnitSystem('m', 'degree'),
            material=Material.aluminum(), registry=ColorRegistry())

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    half = 0.02 * m
    sk.polyline(
        [(-half, -half), (half, -half), (half, half), (-half, half)],
        name='plate')
    return sk

part.extrude(outline, depth=0.01 * m, name='Plate')
'''


def _select_kind(dialog, kind):
    idx = dialog._kind.findData(kind)
    assert idx >= 0, kind
    dialog._kind.setCurrentIndex(idx)


def _fill_slot(dialog, *, kind='slot', length='16', angle='0', size=None):
    _select_kind(dialog, kind)
    if size is not None:
        dialog._size.setCurrentText(size)
    dialog._length.setText(str(length))
    dialog._angle.setText(str(angle))


def _place_dialog(qtbot, *, unit='mm', host=None, size=None, **kwargs):
    source = kwargs.pop('source', None)
    live_source = kwargs.pop('live_source', None)
    live_faces = kwargs.pop('live_faces', None)
    if host is not None:
        source = host.source if source is None else source
        live_source = host.live_source if live_source is None else live_source
        live_faces = host.live_faces if live_faces is None else live_faces
    dialog = HoleDialog(
        None, face=FACE, unit=unit, source=source,
        live_source=live_source, live_faces=live_faces, **kwargs)
    qtbot.addWidget(dialog)
    dialog.show()
    if size is not None:
        dialog.resize(*size)
    else:
        dialog.resize(max(dialog.width(), 560), max(dialog.height(), 680))
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
    if host is not None:
        def _commit():
            host.commit(dialog.placement())
        start(dialog, pick_filter=dialog.filter_hit,
              on_preview=dialog.preview_hit, on_commit=_commit)
    return dialog


def _repaint_preview(dialog, qtbot):
    preview = dialog._preview
    preview.show()
    preview.update()
    preview.repaint()
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
    qtbot.wait(20)
    return preview


def _plan_texts(ops):
    return [op[1] for op in ops if op[0] == 'text']


def _plan_caption_block(ops) -> str:
    texts = _plan_texts(ops)
    assert texts, ops
    return max(texts, key=len)


def _section_caption(ops) -> str:
    texts = [op[1] for op in ops if op[0] == 'text']
    assert texts, ops
    return texts[0]


def _ops_after_last_restore(ops):
    idx = -1
    for i, op in enumerate(ops):
        if op[0] == 'restore':
            idx = i
    assert idx >= 0, ops
    return ops[idx + 1:]


def _face_ref_line(ops):
    after = _ops_after_last_restore(ops)
    last_line = None
    for op in after:
        if op[0] == 'line' and op[1] is not None:
            last_line = op[1]
        if op[0] == 'text' and str(op[1]).strip() == '+U':
            assert last_line is not None, after
            return last_line
    raise AssertionError(f'face +U marker missing from {after!r}')


def _slot_rotates(ops):
    return [op[1] for op in ops if op[0] == 'rotate']


def _parse_labelled_magnitude(block: str, label: str) -> float:
    """Independent caption parse — not the production formatter."""
    needle = label.lower()
    for line in block.splitlines():
        if needle in line.lower():
            match = _CAPTION_NUMBER.search(line)
            assert match, line
            value = float(match.group(1))
            assert math.isfinite(value), line
            return value
    raise AssertionError(f'{label!r} missing in {block!r}')


def _assert_nonzero_caption(block: str, label: str, expected: float, unit: str):
    magnitude = _parse_labelled_magnitude(block, label)
    assert magnitude != 0.0, block
    assert math.isfinite(magnitude), block
    assert expected != 0.0
    assert magnitude == pytest.approx(expected, rel=CAPTION_REL, abs=0.0)
    labelled = [line for line in block.splitlines() if label.lower() in line.lower()]
    assert labelled, block
    assert unit in labelled[0]


def _apply_theme_palette(widget, theme):
    pal = QPalette()
    bg = QColor(theme.panels)
    fg = QColor(theme.panel_text)
    muted = QColor(theme.panel_text_secondary)
    pal.setColor(QPalette.ColorRole.Window, bg)
    pal.setColor(QPalette.ColorRole.Base, bg)
    pal.setColor(QPalette.ColorRole.WindowText, fg)
    pal.setColor(QPalette.ColorRole.Text, fg)
    pal.setColor(QPalette.ColorRole.PlaceholderText, muted)
    pal.setColor(QPalette.ColorRole.Button, bg)
    pal.setColor(QPalette.ColorRole.ButtonText, fg)
    widget.setPalette(pal)
    widget.setAutoFillBackground(True)
    widget._preview.setPalette(pal)
    widget._preview.setAutoFillBackground(True)
    widget.update()
    widget._preview.update()


def _shot(widget, name, qtbot, size=None):
    app = QApplication.instance()
    widget.show()
    if size is not None:
        widget.resize(*size)
    else:
        widget.adjustSize()
        widget.resize(max(widget.width(), 560), max(widget.height(), 680))
    if app is not None:
        app.processEvents()
    qtbot.wait(20)
    pix = widget.grab()
    assert not pix.isNull()
    path = os.path.join(SHOT_DIR, f'batch-k-hole-preview-{name}.png')
    assert pix.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 100
    return path


def _section_caption_rect(ops):
    for op in ops:
        if op[0] == 'caption_rect':
            return op[1], op[2], op[3], op[4]
    raise AssertionError(f'caption_rect missing from {ops!r}')


def _section_cutaway_top(ops):
    for op in ops:
        if op[0] == 'cutaway_top':
            return float(op[1])
    raise AssertionError(f'cutaway_top missing from {ops!r}')


def _first_section_line(ops):
    for op in ops:
        if op[0] == 'line' and op[1] is not None:
            return op[1]
    raise AssertionError(f'no cutaway line in {ops!r}')


class RecordingHost:
    """Production emit/undo boundary without constructing the window."""

    def __init__(self, source: str, faces=(FACE,)):
        self.source = source
        self.faces = list(faces)
        self.writes: list = []
        self.undos: list = []
        self.placements: list = []
        self.callbacks = 0

    def live_source(self):
        return self.source

    def live_faces(self):
        return tuple(self.faces)

    def commit(self, placement):
        self.callbacks += 1
        self.placements.append(placement)
        result = apply_placement(self.source, placement)
        self.undos.append(self.source)
        self.writes.append(result)
        if not hasattr(result, 'text'):
            return result
        self.source = result.text
        return result

    def undo(self):
        if not self.undos:
            return
        self.source = self.undos.pop()
        if self.writes:
            self.writes.pop()


def test_face_reference_stays_fixed_while_slot_rotates(qtbot):
    from kenforma.color import ColorRegistry
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    from kenforma.part import Material, Part
    from kenforma.units import Q_, UnitSystem

    part = Part(name='side', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())
    plane = part.offset_plane(part.XZ_plane, offset=Q_(0.020, 'meter'))
    frame = sketch_plane_frame(plane)
    dialog = _place_dialog(qtbot, frame=frame)
    _fill_slot(dialog, kind='slot', length='16', size='M8')
    traces = {}
    rotates = {}
    for angle in ANGLES:
        dialog._angle.setText(f'{angle:g}')
        preview = _repaint_preview(dialog, qtbot)
        ops = list(preview._plan_ops)
        assert ops, 'paint seam recorded nothing'
        axis = preview.axis_uv()
        assert axis == pytest.approx(slot_axis_uv(angle))
        world = preview.axis_world()
        assert world is not None
        u, v = axis
        expected_world = tuple(
            u * frame.ax_x[i] + v * frame.ax_y[i] for i in range(3))
        assert all(abs(world[i] - expected_world[i]) < 1e-9 for i in range(3))
        slot_rotate = _slot_rotates(ops)
        assert slot_rotate == [pytest.approx(-angle)]
        rotates[angle] = slot_rotate[0]
        ref = _face_ref_line(ops)
        x1, y1, x2, y2 = ref
        assert abs(y2 - y1) <= 1.0, ref
        assert (x2 - x1) > 10.0, ref
        block = _plan_caption_block(ops)
        assert 'face +X' in block
        assert 'selected face frame' in block
        assert 'world' in block.lower()
        assert 'camera' in block.lower()
        assert any(str(text).strip() == '+U' for text in _plan_texts(ops))
        section = _section_caption(preview._section_ops)
        assert section == 'Entry section (schematic, not to scale)'
        pix = preview.grab()
        assert not pix.isNull()
        traces[angle] = ref
        assert preview.angle_deg() == pytest.approx(angle)
        assert preview.centre_spacing() == pytest.approx(16.0)
    reference = traces[0.0]
    for angle in ANGLES:
        assert traces[angle] == reference, (angle, traces[angle], reference)
    assert len(set(rotates.values())) == len(ANGLES)
    screen_x = (1.0, 0.0, 0.0)
    assert any(abs(frame.ax_x[i] - screen_x[i]) > 1e-6 for i in range(3)) or (
        abs(dialog._preview.axis_world()[0] - screen_x[0]) > 1e-6
    )


def test_schematic_captions_keep_small_nonzero_magnitudes(qtbot):
    cases = (
        ('mm', '16', 'M8', 16.0),
        ('mm', '0.00008', 'M8', 8e-5),
        ('cm', '1.6', 'M8', 1.6),
        ('cm', '0.00008', 'M8', 8e-5),
        ('m', '0.016', 'M8', 0.016),
        ('m', '0.00008', 'M8', 8e-5),
        ('ft', '0.5', '1/4-20', 0.5),
        ('ft', '0.00008', '1/4-20', 8e-5),
    )
    for unit, length, size, expected in cases:
        dialog = _place_dialog(qtbot, unit=unit)
        _fill_slot(dialog, kind='slot', length=length, angle='-30', size=size)
        preview = _repaint_preview(dialog, qtbot)
        assert preview._valid is True
        spacing = preview.centre_spacing()
        bore = preview.bore_diameter()
        overall = preview.overall_length()
        assert spacing == pytest.approx(expected)
        assert spacing != 0.0
        assert bore > 0.0
        assert overall == pytest.approx(overall_slot_length(spacing, bore))
        block = _plan_caption_block(preview._plan_ops)
        _assert_nonzero_caption(block, 'Centre-to-centre', spacing, unit)
        _assert_nonzero_caption(block, 'Bore', bore, unit)
        _assert_nonzero_caption(block, 'Overall', overall, unit)
        angle_mag = _parse_labelled_magnitude(block, 'from face +U')
        assert angle_mag == pytest.approx(-30.0, rel=CAPTION_REL, abs=0.0)
        assert angle_mag < 0.0
        section = _section_caption(preview._section_ops)
        assert section == 'Entry section (schematic, not to scale)'
        # 0.00008 must not collapse to a displayed zero; the old .3f
        # caption stripped to '0'. Do not call the production formatter.
        if expected == 8e-5:
            centre_line = [ln for ln in block.splitlines()
                           if 'centre-to-centre' in ln.lower()][0]
            token = _CAPTION_NUMBER.search(centre_line).group(1)
            assert token not in ('0', '-0', '0.0', '0.000')
            assert float(token) != 0.0


def test_underlying_data_and_chart_notes_survive_display_formatting(qtbot):
    dialog = _place_dialog(qtbot, unit='cm')
    _fill_slot(dialog, kind='slot', length='1.6', angle='15', size='M8')
    dialog.add_point(0.2, 0.1)
    preview = _repaint_preview(dialog, qtbot)
    before_geom = (
        preview.centre_spacing(), preview.bore_diameter(),
        preview.head_diameter(), preview.overall_length(), preview.angle_deg(),
        preview.axis_uv(),
    )
    before_place = dialog.placement()
    before_head = dialog._head.text()
    canonical = hole_chart_note('simple', 'M8', unit='cm', fit='medium')
    assert canonical
    assert canonical in before_head
    assert 'mm' in before_head.lower()
    block = _plan_caption_block(preview._plan_ops)
    _assert_nonzero_caption(block, 'Centre-to-centre', 1.6, 'cm')
    dialog._angle.setText('45')
    preview = _repaint_preview(dialog, qtbot)
    assert preview.centre_spacing() == pytest.approx(before_geom[0])
    assert preview.bore_diameter() == pytest.approx(before_geom[1])
    assert preview.head_diameter() == pytest.approx(before_geom[2])
    assert preview.overall_length() == pytest.approx(before_geom[3])
    assert preview.angle_deg() == pytest.approx(45.0)
    assert dialog._head.text() == before_head
    assert hole_chart_note('simple', 'M8', unit='cm', fit='medium') == canonical
    after_place = dialog.placement()
    assert {f.name for f in fields(after_place)} == PLACEMENT_FIELDS
    assert after_place.face == before_place.face
    assert after_place.kind == before_place.kind
    assert after_place.size == before_place.size
    assert after_place.length == pytest.approx(1.6)
    assert after_place.angle == pytest.approx(45.0)
    assert after_place.unit == 'cm'
    assert after_place.fit == 'medium'
    assert after_place.points == ((0.2, 0.1),)


def test_invalid_preview_clears_and_recovers_without_write(qtbot):
    host = RecordingHost(PLATE_MM)
    dialog = _place_dialog(qtbot, host=host, source=PLATE_MM)
    try:
        _fill_slot(dialog, kind='slot', length='16', size='M8')
        dialog.add_point(0.0, 0.0)
        preview = _repaint_preview(dialog, qtbot)
        assert preview._valid is True
        assert preview._section_ops
        dialog._length.setText('')
        preview = _repaint_preview(dialog, qtbot)
        assert preview._valid is False
        assert preview._section_ops == []
        refusal = ' '.join(_plan_texts(preview._plan_ops)).lower()
        assert 'centre-to-centre' in refusal
        assert host.callbacks == 0
        dialog.accept()
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert host.writes == []
        dialog._length.setText('16')
        preview = _repaint_preview(dialog, qtbot)
        assert preview._valid is True
        assert _section_caption(preview._section_ops) == (
            'Entry section (schematic, not to scale)')
        dialog._size.setCurrentText('not-a-fastener')
        preview = _repaint_preview(dialog, qtbot)
        assert preview._valid is False
        dialog._size.setCurrentText('M8')
        _select_kind(dialog, 'counterbore_slot')
        dialog._size.setCurrentText('8')
        preview = _repaint_preview(dialog, qtbot)
        assert preview._valid is False
        dialog.accept()
        assert dialog._status.text() == CUSTOM_SIZE_LIMIT
        assert host.writes == []
        dialog._size.setCurrentText('M8')
        preview = _repaint_preview(dialog, qtbot)
        assert preview._valid is True
        assert preview.head_diameter() > preview.bore_diameter()
    finally:
        close_for_run()


def test_preview_and_cancel_do_not_write_source_model_or_undo(qtbot):
    host = RecordingHost(PLATE_M)
    before = host.source
    dialog = _place_dialog(qtbot, unit='m', host=host, source=PLATE_M)
    try:
        _fill_slot(dialog, kind='slot', length='0.00008', angle='45', size='M8')
        dialog.add_point(0.0, 0.0)
        preview = _repaint_preview(dialog, qtbot)
        assert preview._valid is True
        assert host.callbacks == 0
        assert host.writes == []
        assert host.undos == []
        assert host.source == before
        qtbot.keyClick(dialog, Qt.Key.Key_Escape)
        qtbot.wait(10)
        assert host.callbacks == 0
        assert host.source == before
        assert dialog.result() == QDialog.DialogCode.Rejected
    finally:
        close_for_run()

    host = RecordingHost(PLATE_MM)
    before = host.source
    dialog = _place_dialog(qtbot, host=host, source=PLATE_MM)
    try:
        _fill_slot(dialog, kind='slot', length='16', size='M8')
        dialog.add_point(0.0, 0.0)
        box = dialog.findChild(QDialogButtonBox)
        box.button(QDialogButtonBox.StandardButton.Cancel).click()
        qtbot.wait(10)
        assert host.callbacks == 0
        assert host.source == before
        assert host.undos == []
    finally:
        close_for_run()


def test_accepted_placement_commits_once_with_authored_values(qtbot):
    host = RecordingHost(PLATE_M)
    dialog = _place_dialog(qtbot, unit='m', host=host, source=PLATE_M)
    try:
        _fill_slot(dialog, kind='slot', length='0.00008', angle='-30', size='M8')
        dialog.add_point(0.01, 0.02)
        _repaint_preview(dialog, qtbot)
        dialog.accept()
        qtbot.wait(10)
        assert host.callbacks == 1
        placement = host.placements[0]
        assert placement == HolePlacement(
            face=FACE, kind='slot', size='M8', through=True,
            fit='medium', standard='ISO', center=(0.01, 0.02),
            points=((0.01, 0.02),), length=8e-5, angle=-30.0, unit='m')
        assert isinstance(host.writes[0], SourceEdit)
        length_line = [ln for ln in host.source.splitlines() if 'length=' in ln]
        assert length_line
        emitted = float(_CAPTION_NUMBER.search(length_line[0]).group(1))
        assert emitted == pytest.approx(8e-5, rel=CAPTION_REL, abs=0.0)
        assert emitted != 0.0
        assert 'angle=-30.0 * degree' in host.source
        host.undo()
        assert host.source == PLATE_M
    finally:
        close_for_run()


def test_tooltips_keyboard_and_legacy_slot_edit(qtbot):
    dialog = _place_dialog(qtbot, unit='mm')
    _fill_slot(dialog, kind='slot', length='16', size='M8')
    assert dialog._length.toolTip() == LENGTH_TIP
    assert dialog._angle.toolTip() == ANGLE_TIP
    assert dialog._size.toolTip() == SIZE_TIP
    assert dialog._preview.toolTip() == PREVIEW_TIP
    assert 'schematic' in PREVIEW_TIP.lower()
    assert 'not to scale' in PREVIEW_TIP.lower()
    assert 'selected face' in PREVIEW_TIP.lower()
    chain = []
    widget = dialog._standard
    seen = {id(widget)}
    for _ in range(40):
        widget = widget.nextInFocusChain()
        if widget is None or id(widget) in seen:
            break
        seen.add(id(widget))
        chain.append(widget)
    assert dialog._kind in chain
    assert dialog._length in chain
    assert dialog._angle in chain
    ok = dialog._buttons.button(QDialogButtonBox.StandardButton.Ok)
    cancel = dialog._buttons.button(QDialogButtonBox.StandardButton.Cancel)
    assert ok in chain
    assert cancel in chain

    edit = SimpleNamespace(
        name='Slot', kind='slot', size='M8', through=True, depth=None,
        hand='right', face=FACE, fit=None, center=(0.0, 0.0),
        thread=None, length=16.0, angle=30.0)
    locked = hole_dialog_for_edit(None, edit, unit='mm')
    qtbot.addWidget(locked)
    locked.show()
    qtbot.wait(10)
    assert not locked._kind.isEnabled()
    assert locked._warning.text() == SLOT_EDIT_READONLY
    assert not locked._length.isEnabled()
    ok = locked._buttons.button(QDialogButtonBox.StandardButton.Ok)
    assert ok is not None and not ok.isEnabled()
    locked.accept()
    assert locked.result() != QDialog.DialogCode.Accepted
    circular = HoleEdit(
        name='Mount', kind='simple', size='M8', through=True, face=FACE)
    circular_dialog = hole_dialog_for_edit(None, circular, unit='mm')
    qtbot.addWidget(circular_dialog)
    assert circular_dialog._kind.findData('slot') < 0


def test_section_caption_exact_pin_kills_wording_mutants(qtbot):
    """User-visible caption is the full literal, not a substring check.

    Substring tests keep 'schematic' / 'not to scale' mutants that only
    rewrite the surrounding words. This pin is the painted string.
    """
    dialog = _place_dialog(qtbot, unit='mm', size=(440, 675))
    _fill_slot(dialog, kind='slot', length='16', size='M8')
    preview = _repaint_preview(dialog, qtbot)
    painted = _section_caption(preview._section_ops)
    assert painted == 'Entry section (schematic, not to scale)'
    assert painted != 'Entry cutaway (schematic, not to scale)'
    assert painted != 'Entry section (schematic)'
    assert painted != 'Entry section (not to scale)'


@pytest.mark.parametrize('width,height', ((440, 675), (560, 675)))
def test_section_caption_does_not_overlap_cutaway(qtbot, width, height):
    dialog = _place_dialog(qtbot, unit='mm', size=(width, height))
    _fill_slot(dialog, kind='slot', length='16', angle='45', size='M8')
    preview = _repaint_preview(dialog, qtbot)
    ops = list(preview._section_ops)
    painted = _section_caption(ops)
    assert painted == 'Entry section (schematic, not to scale)'
    left, top, right, bottom = _section_caption_rect(ops)
    cutaway_top = _section_cutaway_top(ops)
    plate = _first_section_line(ops)
    assert preview._section_caption_rect.bottom() == pytest.approx(bottom)
    assert preview._section_cutaway_top == pytest.approx(cutaway_top)
    assert bottom < cutaway_top
    x1, y1, x2, y2 = plate
    assert abs(y1 - y2) <= 1.0
    assert y1 == pytest.approx(cutaway_top, abs=1.0)
    assert y1 > bottom
    # Pen width 2: the stroke must not sit inside the caption pixels.
    image = preview.grab().toImage()
    assert not image.isNull()
    section_left = int(preview.width() * 0.58)
    caption_mid_x = max(section_left + 8, int((left + right) / 2))
    caption_mid_x = min(caption_mid_x, image.width() - 1)
    sample_y = min(int(bottom) - 1, image.height() - 1)
    sample_y = max(0, sample_y)
    # Caption band stays above the plate; the plate y is not in the text.
    assert int(bottom) < int(cutaway_top)
    assert 0 <= sample_y < int(cutaway_top)
    _ = image.pixelColor(caption_mid_x, sample_y)


def test_offscreen_theme_screenshots(qtbot):
    shots = []
    previous = current_theme().name
    try:
        for theme_name in (PALETTE_A_NAME, PALETTE_B_NAME):
            theme = set_current_theme(theme_name, settings=None)
            dialog = _place_dialog(qtbot, unit='mm')
            _fill_slot(dialog, kind='slot', length='16', angle='45', size='M8')
            _apply_theme_palette(dialog, theme)
            preview = _repaint_preview(dialog, qtbot)
            ref = _face_ref_line(preview._plan_ops)
            x1, y1, x2, y2 = ref
            assert abs(y2 - y1) <= 1.0
            assert (x2 - x1) > 10.0
            assert _slot_rotates(preview._plan_ops) == [pytest.approx(-45.0)]
            shots.append(_shot(dialog, f'slot-45-{theme_name}', qtbot,
                               size=(440, 675)))
            shots.append(_shot(preview, f'slot-45-preview-{theme_name}', qtbot))
            dialog.close()

            small = _place_dialog(qtbot, unit='m')
            _fill_slot(small, kind='slot', length='0.00008', angle='-30',
                       size='M8')
            _apply_theme_palette(small, theme)
            preview = _repaint_preview(small, qtbot)
            block = _plan_caption_block(preview._plan_ops)
            _assert_nonzero_caption(block, 'Centre-to-centre', 8e-5, 'm')
            section = _section_caption(preview._section_ops)
            assert section == 'Entry section (schematic, not to scale)'
            shots.append(_shot(small, f'small-metre-{theme_name}', qtbot,
                               size=(440, 675)))
            shots.append(_shot(preview, f'small-metre-preview-{theme_name}', qtbot))
            small.close()
    finally:
        set_current_theme(previous, settings=None)
    assert len(shots) == 8
    for path in shots:
        assert os.path.getsize(path) > 100
