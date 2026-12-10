"""Hole Wizard slot plan: measured caption band and invalid chart bore.

Closes #3862 residuals M1/M2 (fixed 114 px band clipping the face-frame
note) and pins the #3854 safe invalid preview when a chart bore is NaN
or inf. Offscreen Qt. Helpers copied from
``tests/test_ui_hole_preview_truthfulness.py``; that file is not edited.
"""

from __future__ import annotations

import inspect
import math
import os
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import QEvent, QPointF, QRect, QRectF, Qt  # noqa: E402
from PyQt6.QtGui import (  # noqa: E402
    QColor, QFont, QFontMetrics, QPalette, QTransform,
)
from PyQt6.QtWidgets import QApplication  # noqa: E402

import kenforma.hole  # noqa: E402
from kenforma.ui.hole_dialog import (  # noqa: E402
    FACE_REF_NOTE, HoleDialog, SlotSectionPreview, _CAPTION_GAP_PX,
)
from kenforma.ui.theme import (  # noqa: E402
    PALETTE_A, PALETTE_B, PALETTE_A_NAME, PALETTE_B_NAME,
    current_theme, set_current_theme,
)


FACE = 'Plate.top'
SHOT_DIR = '/tmp'
PREVIEW_WIDTH = 360
INVALID_CAPTION = (
    'Pick a chart size, or a positive custom bore for Slot.'
)
INVALID_OVERALL = 'Overall length = centre-to-centre + bore diameter.'
FACE_NOTE = 'face +X (U): selected face frame, not world or camera'
FLAGS = int(Qt.AlignmentFlag.AlignTop) | int(Qt.TextFlag.TextWordWrap)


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


def _place_dialog(qtbot, *, unit='mm'):
    dialog = HoleDialog(None, face=FACE, unit=unit)
    dialog.show()
    dialog.resize(max(dialog.width(), 560), max(dialog.height(), 680))
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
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


def _size_preview(preview, width=PREVIEW_WIDTH):
    height = max(int(preview.minimumHeight()), 232)
    preview.setFixedWidth(width)
    preview.resize(width, height)
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


def _plan_box(preview) -> QRectF:
    width = preview.width()
    height = preview.height()
    return QRectF(8, 8, width * 0.58 - 12, height - 16)


def _plan_texts(ops):
    return [op[1] for op in ops if op[0] == 'text']


def _plan_caption_block(ops) -> str:
    texts = _plan_texts(ops)
    assert texts, ops
    return max(texts, key=len)


def _plan_font(preview) -> QFont:
    font = QFont(preview.font())
    font.setPointSize(max(8, font.pointSize() - 1))
    return font


def _measure_caption(preview, text: str) -> QRect:
    caption_box = _plan_box(preview).adjusted(4, 2, -4, 0)
    host = QRect(
        int(caption_box.left()), int(caption_box.top()),
        max(1, int(caption_box.width())),
        max(1, int(caption_box.height())))
    return QFontMetrics(_plan_font(preview)).boundingRect(host, FLAGS, text)


def _mapped_line_points(ops):
    stack = [QTransform()]
    points = []
    for op in ops:
        kind = op[0]
        if kind == 'save':
            stack.append(QTransform(stack[-1]))
        elif kind == 'restore':
            if len(stack) > 1:
                stack.pop()
        elif kind == 'translate':
            args = op[1]
            dx = float(args[0]) if args else 0.0
            dy = float(args[1]) if len(args) > 1 else 0.0
            transform = QTransform(stack[-1])
            transform.translate(dx, dy)
            stack[-1] = transform
        elif kind == 'rotate':
            transform = QTransform(stack[-1])
            transform.rotate(float(op[1]))
            stack[-1] = transform
        elif kind == 'line' and op[1] is not None and len(op[1]) == 4:
            x1, y1, x2, y2 = (float(v) for v in op[1])
            transform = stack[-1]
            points.append((
                transform.map(QPointF(x1, y1)),
                transform.map(QPointF(x2, y2)),
            ))
    return points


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


def _shot(widget, name, qtbot):
    app = QApplication.instance()
    widget.show()
    if app is not None:
        app.processEvents()
    qtbot.wait(20)
    pix = widget.grab()
    assert not pix.isNull()
    path = os.path.join(SHOT_DIR, f'batch-l4-hole-plan-{name}.png')
    assert pix.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 100
    return path


def _snapshot_app(app):
    return (
        app.styleSheet(),
        QPalette(app.palette()),
        QFont(app.font()),
        current_theme().name,
    )


def _assert_app_unchanged(app, snap):
    sheet, palette, font, theme_name = snap
    assert app.styleSheet() == sheet
    assert app.palette() == palette
    assert app.font() == font
    assert current_theme().name == theme_name


def _restore_app(app, snap):
    sheet, palette, font, theme_name = snap
    app.setFont(font)
    set_current_theme(theme_name, settings=None)
    app.setStyleSheet(sheet)
    app.setPalette(palette)


def _close_dialog(dialog):
    if dialog is None:
        return
    try:
        dialog.close()
        dialog.deleteLater()
    except RuntimeError:
        return
    app = QApplication.instance()
    if app is not None:
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        app.processEvents()


def _paint_slot_preview(qtbot, *, angle='45', width=PREVIEW_WIDTH, font=None):
    dialog = _place_dialog(qtbot)
    if font is not None:
        dialog.setFont(font)
        dialog._preview.setFont(font)
    _fill_slot(dialog, kind='slot', length='16', angle=angle, size='M8')
    preview = dialog._preview
    _size_preview(preview, width)
    preview = _repaint_preview(dialog, qtbot)
    if preview.height() < preview.minimumHeight():
        preview.resize(width, int(preview.minimumHeight()))
        preview = _repaint_preview(dialog, qtbot)
    return dialog, preview


def _clip_to_plan(preview, rect: QRectF) -> QRect:
    plan = _plan_box(preview)
    left = max(int(plan.left()) + 4, int(math.floor(rect.left())))
    right = min(int(plan.right()) - 4, int(math.ceil(rect.right())))
    top = max(int(plan.top()), int(math.floor(rect.top())))
    bottom = min(int(plan.bottom()), int(math.ceil(rect.bottom())))
    width = max(0, right - left)
    height = max(0, bottom - top)
    return QRect(left, top, width, height)


def _ink_count(image, rect: QRect, bg: QColor, min_delta: int = 40) -> int:
    if rect.width() <= 0 or rect.height() <= 0:
        return 0
    left = max(0, rect.left())
    top = max(0, rect.top())
    right = min(image.width() - 1, rect.right())
    bottom = min(image.height() - 1, rect.bottom())
    count = 0
    bg_r, bg_g, bg_b = bg.red(), bg.green(), bg.blue()
    for y in range(top, bottom + 1):
        for x in range(left, right + 1):
            pixel = image.pixelColor(x, y)
            delta = (abs(pixel.red() - bg_r)
                     + abs(pixel.green() - bg_g)
                     + abs(pixel.blue() - bg_b))
            if delta >= min_delta:
                count += 1
    return count


def _assert_caption_ink(preview, *, match_metrics: bool = False):
    """Painted caption ink sits in the band; the 8 px gap and last line.

    ``match_metrics`` (12pt) also requires ink at the independently
    measured last wrap line, so a draw into the old top+114 rect or with
    a different font than the one measured cannot pass.
    """
    image = preview.grab().toImage()
    assert not image.isNull()
    bg = preview.palette().color(QPalette.ColorRole.Base)
    if not bg.isValid() or bg == preview.palette().color(
            QPalette.ColorRole.Window):
        bg = preview.palette().color(QPalette.ColorRole.Window)
    caption = preview._plan_caption_rect
    geom = preview._plan_geom_rect
    plan = _plan_box(preview)
    band_rect = _clip_to_plan(
        preview, QRectF(plan.left(), plan.top(), plan.width(),
                        max(1.0, geom.top() - plan.top())))
    assert _ink_count(image, band_rect, bg) > 20, 'caption band has no ink'
    gap = _clip_to_plan(
        preview,
        QRectF(plan.left() + 4, caption.bottom() + 1,
               plan.width() - 8,
               max(0.0, geom.top() - caption.bottom() - 1)))
    if gap.height() >= 2:
        gap_area = gap.width() * gap.height()
        gap_ink = _ink_count(image, gap, bg)
        assert gap_ink <= max(6, int(gap_area * 0.02)), (
            f'ink in the {_CAPTION_GAP_PX} px gap: {gap_ink}/{gap_area}')
    block = _plan_caption_block(preview._plan_ops)
    assert block.splitlines()[-1] == FACE_NOTE
    line_h = max(QFontMetrics(_plan_font(preview)).lineSpacing(), 10)
    last_drawn = _clip_to_plan(
        preview,
        QRectF(caption.left(), caption.bottom() - line_h,
               max(1.0, caption.width()), float(line_h)))
    assert last_drawn.height() > 0
    assert _ink_count(image, last_drawn, bg) > 8, (
        'face-frame note last line is not fully visible')
    if match_metrics:
        measured = _measure_caption(preview, block)
        last_measured = _clip_to_plan(
            preview,
            QRectF(float(measured.left()),
                   float(measured.bottom()) - line_h,
                   max(1.0, float(measured.width())), float(line_h)))
        assert last_measured.height() > 0
        assert _ink_count(image, last_measured, bg) > 8, (
            'measured face-frame note line has no ink')
        assert abs(caption.height() - measured.height()) <= 2
        assert abs(caption.bottom() - measured.bottom()) <= 2


def _assert_caption_fit(preview, *, match_metrics: bool = False):
    assert preview._valid is True
    caption = preview._plan_caption_rect
    geom = preview._plan_geom_rect
    assert isinstance(caption, QRectF)
    assert isinstance(geom, QRectF)
    assert caption.isValid()
    assert geom.isValid()
    assert caption.bottom() + _CAPTION_GAP_PX <= geom.top()
    plan = _plan_box(preview)
    band = geom.top() - plan.top()
    assert band >= 114.0
    assert caption.top() >= plan.top()
    assert caption.bottom() <= plan.top() + band
    block = _plan_caption_block(preview._plan_ops)
    measured = _measure_caption(preview, block)
    assert measured.height() <= band
    assert caption.height() <= band
    for start, end in _mapped_line_points(preview._plan_ops):
        assert geom.contains(start), (start, geom)
        assert geom.contains(end), (end, geom)
    _assert_caption_ink(preview, match_metrics=match_metrics)


def _chart_row(bore_dia):
    return SimpleNamespace(
        bore_dia=bore_dia,
        clearance_dia=0.354,
        counterbore_dia=None,
        countersink_dia=None,
        countersink_angle_deg=None,
        counterbore_depth=None,
        thread=None,
    )


def test_plan_caption_face_frame_note_is_literal(qtbot):
    """Last logical plan-caption line is the face-frame note, exactly.

    Substring checks keep a mutant that appends ' view'.
    """
    app = QApplication.instance()
    snap = _snapshot_app(app)
    dialog = None
    try:
        dialog, preview = _paint_slot_preview(qtbot)
        block = _plan_caption_block(preview._plan_ops)
        assert block.splitlines()[-1] == FACE_NOTE
        assert FACE_NOTE == (
            'face +X (U): selected face frame, not world or camera')
        assert FACE_REF_NOTE == FACE_NOTE
        assert not FACE_NOTE.endswith(' view')
        _assert_app_unchanged(app, snap)
    finally:
        _close_dialog(dialog)
        _restore_app(app, snap)


def test_plan_caption_fits_at_default_and_12pt(qtbot):
    app = QApplication.instance()
    snap = _snapshot_app(app)
    dialog = None
    try:
        dialog, preview = _paint_slot_preview(qtbot)
        assert preview.width() == PREVIEW_WIDTH
        _assert_caption_fit(preview)
        _close_dialog(dialog)
        dialog = None

        large = QFont(snap[2])
        large.setPointSize(12)
        app.setFont(large)
        dialog, preview = _paint_slot_preview(qtbot, font=large)
        assert preview.width() == PREVIEW_WIDTH
        _assert_caption_fit(preview, match_metrics=True)
        app.setFont(snap[2])
        _assert_app_unchanged(app, snap)
    finally:
        _close_dialog(dialog)
        _restore_app(app, snap)


def test_invalid_chart_bore_preview_is_safe_and_recovers(qtbot, monkeypatch):
    app = QApplication.instance()
    snap = _snapshot_app(app)
    source = '# Classification: UNCONTROLLED\npart = None\n'
    dialog = None
    try:
        dialog = HoleDialog(None, face=FACE, unit='mm', source=source)
        dialog.show()
        app.processEvents()

        def _patch(bore_dia):
            monkeypatch.setattr(
                kenforma.hole, 'hole_spec',
                lambda *a, **k: _chart_row(bore_dia),
            )
            dialog._refresh_chart()

        _fill_slot(dialog, kind='slot', length='16', angle='0', size='M8')
        for bore in (float('nan'), float('inf')):
            raised = None
            try:
                _patch(bore)
            except TypeError as exc:
                raised = exc
            assert raised is None, (
                'invalid chart bore must keep a safe preview; '
                f'{type(raised).__name__} means valid=True ran '
                'overall_slot_length')
            preview = _repaint_preview(dialog, qtbot)
            assert preview._valid is False
            assert preview._caption == INVALID_CAPTION
            assert dialog._overall.text() == INVALID_OVERALL
        _patch(1.0)
        preview = _repaint_preview(dialog, qtbot)
        assert preview._valid is True
        assert dialog._opened_source == source
        assert source == '# Classification: UNCONTROLLED\npart = None\n'
        _assert_app_unchanged(app, snap)
    finally:
        _close_dialog(dialog)
        _restore_app(app, snap)


def test_offscreen_plan_caption_screenshots(qtbot):
    app = QApplication.instance()
    snap = _snapshot_app(app)
    shots = []
    dialog = None
    try:
        palettes = (
            (PALETTE_A_NAME, PALETTE_A),
            (PALETTE_B_NAME, PALETTE_B),
        )
        large = QFont(snap[2])
        large.setPointSize(12)
        for theme_name, theme in palettes:
            dialog, preview = _paint_slot_preview(qtbot)
            _apply_theme_palette(dialog, theme)
            preview = _repaint_preview(dialog, qtbot)
            _assert_caption_fit(preview)
            shots.append(_shot(preview, f'{theme_name}-360', qtbot))
            _close_dialog(dialog)
            dialog = None

            app.setFont(large)
            dialog, preview = _paint_slot_preview(qtbot, font=large)
            _apply_theme_palette(dialog, theme)
            preview = _repaint_preview(dialog, qtbot)
            _assert_caption_fit(preview, match_metrics=True)
            shots.append(_shot(preview, f'{theme_name}-12pt', qtbot))
            _close_dialog(dialog)
            dialog = None
            app.setFont(snap[2])
        _assert_app_unchanged(app, snap)
    finally:
        _close_dialog(dialog)
        _restore_app(app, snap)
    assert len(shots) == 4
    for path in shots:
        assert os.path.getsize(path) > 100


def test_caption_gap_is_eight():
    assert _CAPTION_GAP_PX == 8
    plan_src = inspect.getsource(SlotSectionPreview._paint_plan)
    section_src = inspect.getsource(SlotSectionPreview._paint_section)
    assert '_CAPTION_GAP_PX' in plan_src
    assert '_CAPTION_GAP_PX' in section_src


def test_preview_grows_when_plan_geometry_would_be_short(qtbot, monkeypatch):
    """Grow is driven by a measured band, not the environment's 12pt metrics.

    Baseline: a tall preview keeps geometry >= 40 px. Grow case: the same
    caption is given only ~25 px of stadium height (under 40, at/above 20)
    so production must raise minimumHeight. A runner whose fonts never
    wrap past 114 px still hits the branch. Dropping the grow, or
    lowering the threshold to 20, fails the explicit < 40 / min-height
    asserts instead of a vacuous 232 == 232.
    """
    app = QApplication.instance()
    snap = _snapshot_app(app)
    dialog = None
    grow_calls: list[int] = []
    original_set_min = SlotSectionPreview.setMinimumHeight

    def _spy_min_height(self, value):
        grow_calls.append(int(value))
        return original_set_min(self, value)

    monkeypatch.setattr(SlotSectionPreview, 'setMinimumHeight', _spy_min_height)
    try:
        dialog = _place_dialog(qtbot)
        _fill_slot(dialog, kind='slot', length='16', angle='45', size='M8')
        preview = dialog._preview
        width = PREVIEW_WIDTH
        preview.setFixedWidth(width)
        preview.setMinimumHeight(800)
        preview.resize(width, 800)
        preview = _repaint_preview(dialog, qtbot)
        baseline_geom = preview._plan_geom_rect.height()
        assert baseline_geom >= 40.0, (
            f'baseline plan geometry should be >= 40 px, got {baseline_geom}')
        plan = _plan_box(preview)
        band = preview._plan_geom_rect.top() - plan.top()
        # Remaining stadium ~25 px: production (< 40) grows; a 20 px
        # threshold mutant does not. Size without processEvents so the
        # first paint still sees the short height.
        short_h = int(math.ceil(band + 16.0 + 25.0))
        preview.setMinimumHeight(1)
        assert preview.minimumHeight() == 1
        preview.resize(width, short_h)
        assert preview.height() == short_h, (
            f'short preview height should be {short_h}, got {preview.height()}')
        computed = max(0.0, float(preview.height() - 16) - band)
        assert computed < 40.0, (
            f'computed grow-case geometry must be < 40 px, got {computed} '
            f'(band={band}, height={preview.height()})')
        assert computed >= 20.0, (
            f'computed grow-case geometry must stay >= 20 px so a 20 px '
            f'threshold mutant fails, got {computed}')
        grow_calls.clear()
        preview.repaint()
        short_geom = preview._plan_geom_rect.height()
        assert short_geom < 40.0, (
            f'painted grow-case geometry must be < 40 px, got {short_geom}')
        assert short_geom >= 20.0, (
            f'painted grow-case geometry must stay >= 20 px, got {short_geom}')
        assert grow_calls, (
            'production must call setMinimumHeight when plan geometry '
            f'is < 40 px (geom={short_geom}, height={short_h})')
        grown = max(grow_calls)
        if preview.minimumHeight() > grown:
            grown = preview.minimumHeight()
        assert grown > short_h, (
            f'minimumHeight should grow from short {short_h} px, got {grown} '
            f'(calls={grow_calls})')
        preview.setMinimumHeight(grown)
        preview.resize(width, grown)
        preview = _repaint_preview(dialog, qtbot)
        assert preview._plan_geom_rect.height() >= 40.0
        _assert_app_unchanged(app, snap)
    finally:
        _close_dialog(dialog)
        _restore_app(app, snap)
