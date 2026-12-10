"""#3421 sketch-dimension contrast and lock-on-box pins.

Driving ink is main's white (Andrew #3477). The contrast helper
defaults to the live theme gradient, not Catppuccin ``#11111b``.
Driven ink is opaque sage; post-alpha hue and luminance keep it
apart from driving. Stroke casing is pinned on rendered pixels;
hex-only tests stay Qt-free, the offscreen pair skips without PyQt6.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from kenforma.ui.sketch_dimension import (
    DRIVING_RGBA, HALO_ALPHA, REFERENCE_ALPHA, VIEWPORT_BG,
    committed_ink_rgba, dimension_halo_hex, dimension_halo_rgba,
    ink_contrast_on_viewport, sitting_plate_hex,
    viewport_contrast_background,
)
from kenforma.ui.theme import (
    PALETTE_A, PALETTE_A_NAME, PALETTE_B, PALETTE_B_NAME,
    composite_hex, contrast_ratio, current_theme, relative_luminance,
    set_current_theme, tinted_plane_hex,
)


@pytest.fixture(autouse=True)
def _restore_incoming_chrome():
    """Leave the app font and sheet as this test found them (l39_153).

    A later file on the same hw worker inherits whatever chrome a test
    leaves behind; restore the incoming font and sheet, not a default.
    """
    from PyQt6.QtGui import QFont
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    font, sheet = QFont(app.font()), app.styleSheet()
    yield
    app.setStyleSheet(sheet)
    app.setFont(font)
    app.processEvents()


@pytest.fixture(autouse=True)
def _restore_palette_a():
    set_current_theme(PALETTE_A_NAME, settings=None)
    yield
    set_current_theme(PALETTE_A_NAME, settings=None)


def test_contrast_helper_defaults_to_gradient_top_not_catppuccin():
    """#3421 item 2. Default background is the live sky, not #11111b."""
    assert VIEWPORT_BG != '#11111b'
    assert viewport_contrast_background() == current_theme().gradient_top
    implicit = ink_contrast_on_viewport(DRIVING_RGBA)
    explicit = ink_contrast_on_viewport(
        DRIVING_RGBA, current_theme().gradient_top)
    assert implicit == pytest.approx(explicit)
    stale = ink_contrast_on_viewport(DRIVING_RGBA, '#11111b')
    assert implicit != pytest.approx(stale)

    set_current_theme(PALETTE_B_NAME, settings=None)
    assert viewport_contrast_background() == PALETTE_B.gradient_top
    from kenforma.ui.sketch_dimension import DRIVING_RGBA as live
    assert ink_contrast_on_viewport(live) == pytest.approx(
        ink_contrast_on_viewport(live, PALETTE_B.gradient_top))


_MAIN_DRIVING = '#FFFFFF'


@pytest.mark.parametrize('palette', [PALETTE_A, PALETTE_B], ids=['A', 'B'])
def test_driving_ink_matches_main_viewport_contrast(palette):
    """Andrew #3477. Driving is at least as bright as main's white."""
    driving = palette.dimension_driving
    for background in (palette.gradient_top, palette.gradient_bottom):
        assert contrast_ratio(driving, background) >= contrast_ratio(
            _MAIN_DRIVING, background), background
        assert relative_luminance(driving) >= relative_luminance(
            _MAIN_DRIVING)


def test_palette_driving_is_main_white_and_driven_is_sage():
    assert PALETTE_A.dimension_driving == _MAIN_DRIVING
    assert PALETTE_B.dimension_driving == _MAIN_DRIVING
    assert PALETTE_A.dimension_driven == '#8FA078'
    assert PALETTE_B.dimension_driven == '#94A884'


@pytest.mark.parametrize('palette', [PALETTE_A, PALETTE_B], ids=['A', 'B'])
def test_ink_clears_gradient_ends_and_the_sitting_plate(palette):
    """#3421 item 2. Pins against both gradient ends and the plate mix."""
    set_current_theme(palette.name, settings=None)
    driving = palette.rgba8('dimension_driving')
    driven = palette.rgba8('dimension_driven', REFERENCE_ALPHA)
    plate_face = sitting_plate_hex(palette.faces)
    plate_sky = sitting_plate_hex(palette.gradient_top)
    assert plate_face == tinted_plane_hex(palette, palette.faces)
    for background in (palette.gradient_top, palette.gradient_bottom):
        assert ink_contrast_on_viewport(driving, background) >= 3.0, background
        assert ink_contrast_on_viewport(driven, background) >= 3.0, background
    halo = dimension_halo_hex()
    # Driven ink is already ≥3:1 on the plate. Driving text uses the
    # halo so the glyph is measured against edges_shaded, not the mix.
    for plate in (plate_face, plate_sky):
        assert ink_contrast_on_viewport(driven, plate) >= 3.0, plate
    assert ink_contrast_on_viewport(driving, halo) >= 3.0


@pytest.mark.parametrize('palette', [PALETTE_A, PALETTE_B], ids=['A', 'B'])
def test_driven_text_on_a_bare_face_clears_3_to_1_via_halo(palette):
    """#3421 item 3. Halo behind the glyph; face #5E7898 was 2.09:1."""
    set_current_theme(palette.name, settings=None)
    assert REFERENCE_ALPHA == 255
    assert HALO_ALPHA == 255
    driven = palette.rgba8('dimension_driven', REFERENCE_ALPHA)
    halo = dimension_halo_hex()
    assert halo == palette.hex('edges_shaded')
    assert dimension_halo_rgba()[3] == HALO_ALPHA
    # Glyph composites onto the halo; halo sits on the face.
    assert ink_contrast_on_viewport(driven, halo) >= 4.5
    assert contrast_ratio(halo, palette.faces) >= 3.0
    from kenforma.ui.dimension_drag import DimensionBox
    box = DimensionBox(
        index=0, label='L1', a=(0.0, 0.0), b=(50.0, 0.0),
        text_pos=(25.0, 8.0), length_mm=50.0, drawn_mm=50.0,
        reference=True)
    assert committed_ink_rgba(box)[3] == REFERENCE_ALPHA


def _hue_deg(color: str) -> float:
    red, green, blue = (
        int(color.lstrip('#')[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    high, low = max(red, green, blue), min(red, green, blue)
    delta = high - low
    if delta < 1e-12:
        return 0.0
    if high == red:
        hue = ((green - blue) / delta) % 6
    elif high == green:
        hue = (blue - red) / delta + 2
    else:
        hue = (red - green) / delta + 4
    return hue * 60.0


def _hue_delta(left: str, right: str) -> float:
    delta = abs(_hue_deg(left) - _hue_deg(right))
    return min(delta, 360.0 - delta)


def _luminance_ratio(left: str, right: str) -> float:
    light = relative_luminance(left)
    dark = relative_luminance(right)
    if light < dark:
        light, dark = dark, light
    if dark <= 0.0:
        return float('inf')
    return light / dark


@pytest.mark.parametrize('palette', [PALETTE_A, PALETTE_B], ids=['A', 'B'])
def test_blended_driving_and_driven_stay_apart(palette):
    """UX #3477 r3. Post-alpha hue ≥60°, luma ≥1.25; driven ≥4.5 on halo."""
    set_current_theme(palette.name, settings=None)
    halo = dimension_halo_hex()
    plate = sitting_plate_hex(palette.faces)
    driven = palette.rgba8('dimension_driven', REFERENCE_ALPHA)
    for background in (palette.gradient_top, halo, plate):
        driving_hex = composite_hex(
            palette.dimension_driving, background, 255)
        driven_hex = composite_hex(
            palette.dimension_driven, background, REFERENCE_ALPHA)
        assert _hue_delta(driving_hex, driven_hex) >= 60.0, background
        assert _luminance_ratio(driving_hex, driven_hex) >= 1.25, background
    assert ink_contrast_on_viewport(driven, halo) >= 4.5


def test_committed_driven_ink_is_not_overlay_inactive():
    """Committed reference stays the sage role, not overlay subtext0."""
    from kenforma.ui.sketch_dimension import (
        DRIVING_RGBA, INACTIVE_RGB, REFERENCE_RGBA, committed_ink_rgba,
        drawn_dimension,
    )
    from kenforma.ui.dimension_drag import DimensionBox

    driven = DimensionBox(
        index=0, label='L1', a=(0.0, 0.0), b=(50.0, 0.0),
        text_pos=(25.0, 8.0), length_mm=50.0, drawn_mm=50.0,
        reference=True)
    driving = DimensionBox(
        index=1, label='L1', a=(0.0, 0.0), b=(50.0, 0.0),
        text_pos=(25.0, 8.0), length_mm=50.0, drawn_mm=50.0,
        reference=False)
    ink = committed_ink_rgba(driven)
    sage = PALETTE_A.rgba8('dimension_driven', REFERENCE_ALPHA)
    assert ink[:3] != INACTIVE_RGB
    assert ink[:3] == PALETTE_A.rgb8('dimension_driven')
    assert ink[3] == REFERENCE_ALPHA
    assert ink == sage
    assert ink == REFERENCE_RGBA
    _caption, drawn = drawn_dimension(driven)
    assert drawn == ink
    assert drawn[:3] != INACTIVE_RGB
    drive = committed_ink_rgba(driving)
    assert drive[:3] == PALETTE_A.rgb8('dimension_driving')
    assert drive[:3] != ink[:3]
    assert drive[:3] != INACTIVE_RGB
    assert drive == DRIVING_RGBA
    assert drive[3] == 255
    _drive_caption, drive_drawn = drawn_dimension(driving)
    assert drive_drawn == drive


def test_committed_label_paths_draw_the_one_pixel_halo():
    """Committed casing/halo paint; preview labels stay unhaloed (UX #3477)."""
    from PyQt6.QtCore import Qt

    from kenforma.ui.sketch_constraint import OverlayLine
    from kenforma.ui.sketch_dimension import TEXT_CAP_PX
    from kenforma.ui.sketch_dimension_infer import HoverChoice
    from kenforma.ui.sketch_dimension_paint import (
        CASING_EXTRA_PX, _HALO_OFFSETS, paint_committed_dimension,
        paint_committed_dimensions, paint_dimension_preview,
        project_committed_dimension,
    )
    from kenforma.ui.sketch_on_plane import place_on_standard
    from kenforma.ui.sketch_smart_dimension import SmartDimensionSession

    _require_dim_qt()
    _qapp()
    assert _HALO_OFFSETS == ((-1, 0), (1, 0), (0, -1), (0, 1))
    assert CASING_EXTRA_PX == 2.0
    assert all(abs(dx) + abs(dy) == 1 for dx, dy in _HALO_OFFSETS)

    rec = _HaloPaint()
    paint_committed_dimension(rec, _driving_box(), _mm_project, halo=True)
    assert rec.text_xy
    assert rec.lines >= 1
    solid = [
        width for style, width in rec.pens
        if style == Qt.PenStyle.SolidLine]
    dotted = [
        width for style, width in rec.pens
        if style == Qt.PenStyle.DotLine]
    assert 1.5 + CASING_EXTRA_PX in solid
    assert 1.5 in solid
    assert dotted
    assert all(width == 1.0 for width in dotted)
    assert 1.0 + CASING_EXTRA_PX not in dotted
    ink_xy = [
        (x, y) for x, y, _text in rec.text_xy
        if (x, y) == rec.text_xy[-1][:2]]
    origin = rec.text_xy[-1][:2]
    halo_xy = {
        (origin[0] + dx, origin[1] + dy) for dx, dy in _HALO_OFFSETS}
    drawn = {(x, y) for x, y, _text in rec.text_xy}
    assert origin in drawn
    assert halo_xy <= drawn
    assert ink_xy

    preview_rec = _HaloPaint()
    session = SmartDimensionSession(
        'from kenforma.units import mm\n', place_on_standard('xy'))
    line = OverlayLine('L1', 'A', 'B', (0.0, 0.0), (0.05, 0.0))
    session.start([line])
    session.press(HoverChoice(), (0.025, 0.02))
    preview = session.preview_state()
    assert preview.label
    paint_dimension_preview(
        preview_rec, preview,
        lambda u, v: (u * 4000.0, v * 4000.0),
        pointer_px=(40, 40))
    assert preview_rec.text_xy
    preview_positions = [(x, y) for x, y, text in preview_rec.text_xy
                         if text == preview.label]
    assert preview_positions
    for x, y in preview_positions:
        neighbours = {
            (x + dx, y + dy) for dx, dy in _HALO_OFFSETS}
        same = {(px, py) for px, py, text in preview_rec.text_xy
                if text == preview.label}
        assert not (neighbours & same)

    batch = _HaloPaint()
    items = [project_committed_dimension(_driving_box(), _mm_project)]
    assert items[0] is not None
    paint_committed_dimensions(batch, items, halo=True)
    assert batch.static_xy
    label, caption = items[0].label, items[0].caption
    hx = int(label[0]) + 6
    hy = int(label[1]) - TEXT_CAP_PX - 2
    ink = (hx, hy, caption)
    assert ink in batch.static_xy
    for dx, dy in _HALO_OFFSETS:
        assert (hx + dx, hy + dy, caption) in batch.static_xy

    on, plate = _paint_dim_image(PALETTE_A, halo=True)
    off, _ = _paint_dim_image(PALETTE_A, halo=False)
    halo = PALETTE_A.rgb8('edges_shaded')
    ink_rgb, _halo_rgb, plate_rgb = _role_rgbs(PALETTE_A, plate)
    assert _halo_hits_on_dim_line(on, halo) >= 6
    assert _halo_hits_on_dim_line(off, halo) == 0
    _assert_floors(on, ink_rgb, halo, plate_rgb, label='committed halo')


def test_show_dimension_field_uses_the_lock_tooltip():
    """#3421 item 4. Lock state is on the value box, not only the status bar."""
    from PyQt6.QtWidgets import QCheckBox, QLineEdit

    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.sketch_constraint import OverlayCircle
    from kenforma.ui.sketch_dimension_infer import (
        MSG_ARC_LENGTH_MEASURED, HoverChoice,
    )
    from kenforma.ui.sketch_on_plane import place_on_standard
    from kenforma.ui.sketch_smart_dimension import (
        LOCK_LINE, SmartDimensionSession,
    )
    from tests._qt import require_editor_qt
    from tests._ui_window import closing, without_gl

    require_editor_qt(allow_module_level=False)
    _qapp()
    with without_gl():
        window = KenformaMainWindow()
    try:
        window._ensure_dimension_box()
        box = window._dimension_value
        lock = window._dimension_lock
        assert isinstance(box, QLineEdit)
        assert box.objectName() == 'smart-dimension-value'
        assert isinstance(lock, QCheckBox)
        assert lock.objectName() == 'smart-dimension-lock'

        source = 'from kenforma.units import mm, degree\n'
        session = SmartDimensionSession(source, place_on_standard('xy'))
        arc = OverlayCircle(
            'A1', 'O', radius=0.01, center_uv=(0.0, 0.0), kind='arc',
            start_angle=0.0, sweep_angle=1.5707963267948966)
        session.start([arc])
        session.tab()
        session.press(HoverChoice(), (0.01, 0.01))
        assert session.value_readonly is True
        window._show_dimension_field(session)
        assert box.isReadOnly() is True
        assert box.toolTip() == MSG_ARC_LENGTH_MEASURED
        assert lock.isChecked() is False
        assert lock.toolTip() == 'Lock orientation'

        radius = SmartDimensionSession(source, place_on_standard('xy'))
        radius.start([arc])
        radius.press(HoverChoice(), (0.01, 0.01))
        assert radius.intent.variant == 'radius'
        assert radius.value_readonly is False
        window._show_dimension_field(radius)
        assert box.isReadOnly() is False
        assert box.toolTip() == ''
        assert lock.isChecked() is False

        assert radius.set_orientation_locked(True) is True
        window._show_dimension_field(radius)
        assert lock.isChecked() is True
        assert lock.toolTip() == LOCK_LINE
        assert box.toolTip() == LOCK_LINE
        assert box.isReadOnly() is False
        assert radius.set_orientation_locked(False) is False
        window._show_dimension_field(radius)
        assert lock.isChecked() is False
        assert lock.toolTip() == 'Lock orientation'
        assert box.toolTip() == ''
    finally:
        closing(window, destroy=True)


# ── Rendered pixels (UX #3477 blocker 2) ─────────────────────────────────────

_RENDER_W, _RENDER_H = 320, 200
_LINE_Y = 80.0
_TEXT_Y = 68.0
_A = (40.0, _LINE_Y)
_B = (240.0, _LINE_Y)
_TEXT = (140.0, _TEXT_Y)


def _require_dim_qt():
    from ._qt import require_qt
    require_qt(allow_module_level=False)


_QAPP = None


def _qapp():
    global _QAPP
    from PyQt6.QtWidgets import QApplication
    _QAPP = QApplication.instance() or QApplication([])
    return _QAPP


class _HaloPaint:
    """Records pens, labels, and static-text coordinates."""

    def __init__(self):
        self.pens = []
        self.text_xy = []
        self.static_xy = []
        self.lines = 0

    def save(self):
        return None

    def restore(self):
        return None

    def setPen(self, pen):
        width = getattr(pen, 'widthF', None)
        style = getattr(pen, 'style', None)
        if callable(width) and callable(style):
            try:
                self.pens.append((style(), float(width())))
            except (TypeError, ValueError):
                return None
        return None

    def setBrush(self, *args):
        return None

    def setFont(self, *args):
        return None

    def font(self):
        from PyQt6.QtGui import QFont
        return QFont()

    def fontMetrics(self):
        class _Metrics:
            def horizontalAdvance(self, text):
                return max(len(str(text)), 0) * 6
        return _Metrics()

    def setRenderHint(self, *args):
        return None

    def drawLine(self, *args):
        self.lines += 1

    def drawLines(self, *args):
        self.lines += 1

    def drawPolygon(self, *args):
        return None

    def drawArc(self, *args):
        return None

    def drawEllipse(self, *args):
        return None

    def drawRect(self, *args):
        return None

    def drawRoundedRect(self, *args):
        return None

    def drawPath(self, *args):
        return None

    def fillPath(self, *args):
        return None

    def strokePath(self, *args):
        return None

    def drawText(self, *args):
        if len(args) >= 3:
            self.text_xy.append((int(args[0]), int(args[1]), str(args[-1])))

    def drawStaticText(self, x, y, text):
        raw = text.text() if hasattr(text, 'text') else text
        self.static_xy.append((int(x), int(y), str(raw)))


def _hex_rgb(rgb):
    return '#%02X%02X%02X' % tuple(int(c) for c in rgb)


def _rgb_at(image, x, y):
    if x < 0 or y < 0 or x >= image.width() or y >= image.height():
        return None
    color = image.pixelColor(int(x), int(y))
    return (color.red(), color.green(), color.blue())


def _median_rgb(samples):
    import statistics
    return tuple(
        int(statistics.median(pixel[i] for pixel in samples))
        for i in range(3))


def _mm_project(u, v):
    return (float(u) * 1000.0, float(v) * 1000.0)


_DRIVEN_A = (40.0, 160.0)
_DRIVEN_B = (240.0, 160.0)
_DRIVEN_TEXT = (140.0, 148.0)


def _dim_box(*, reference=False, index=0, a=_A, b=_B, text=_TEXT):
    from kenforma.ui.dimension_drag import DimensionBox
    return DimensionBox(
        index=index, label='L1', a=a, b=b, text_pos=text,
        length_mm=200.0, drawn_mm=200.0, reference=reference)


def _driving_box():
    return _dim_box()


def _driven_box():
    return _dim_box(reference=True)


def _paint_dim_image(palette, *, halo, box=None, antialias=False,
                     batch_boxes=None, hover_index=None):
    """Committed dim(s) on the plate-over-face mix."""
    from PyQt6.QtGui import QColor, QImage, QPainter
    from kenforma.ui.sketch_dimension_paint import (
        paint_committed_dimension, paint_committed_dimensions,
        project_committed_dimension,
    )
    from kenforma.ui.theme import set_current_theme, tinted_plane_hex

    _qapp()
    set_current_theme(palette.name, settings=None)
    plate = tinted_plane_hex(palette, palette.faces)
    image = QImage(_RENDER_W, _RENDER_H, QImage.Format.Format_ARGB32)
    image.fill(QColor(plate))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, antialias)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, antialias)
    if batch_boxes is not None:
        items = [
            project_committed_dimension(item, _mm_project)
            for item in batch_boxes]
        paint_committed_dimensions(
            painter, items, hover_index=hover_index, halo=halo)
    else:
        paint_committed_dimension(
            painter, box or _driving_box(), _mm_project, halo=halo)
    painter.end()
    return image, plate


def _dist2(a, b):
    return sum((x - y) ** 2 for x, y in zip(a, b))


def _closest_to(image, target, xs, ys, limit=None):
    """Pixels in ``xs``×``ys`` nearest ``target``. ``limit`` keeps the closest."""
    hits = []
    for y in ys:
        for x in xs:
            rgb = _rgb_at(image, x, y)
            if rgb is None:
                continue
            hits.append((_dist2(rgb, target), rgb))
    hits.sort(key=lambda item: item[0])
    if limit is not None:
        hits = hits[:limit]
    return hits


def _cluster_ratio(image, ink_rgb, halo_rgb, xs, ys):
    """Most ink-like vs most halo-like rendered pixels in a band."""
    ink_hits = [
        rgb for dist, rgb in _closest_to(image, ink_rgb, xs, ys)
        if dist <= 20 ** 2]
    halo_hits = [
        rgb for dist, rgb in _closest_to(image, halo_rgb, xs, ys)
        if dist <= 12 ** 2]
    if len(ink_hits) < 2 or len(halo_hits) < 2:
        return None
    return contrast_ratio(
        _hex_rgb(_median_rgb(ink_hits[:8])),
        _hex_rgb(_median_rgb(halo_hits[:8])))


def _line_and_arrow_ratios(image, ink_rgb, *, text=None, a=None, b=None,
                           halo_rgb=None, antialiased=False):
    """Stroke vs the pixel immediately under it (casing, or the plate)."""
    import statistics
    text = _TEXT if text is None else text
    a = _A if a is None else a
    b = _B if b is None else b
    line_y = int(text[1])
    slop = 12 ** 2
    line = []
    # Away from the value so the 11 px caption cannot steal the sample.
    for x in range(80, 120, 2):
        for y in (line_y - 1, line_y):
            glyph = _rgb_at(image, x, y)
            beside = _rgb_at(image, x, y + 1)
            if glyph is None or beside is None or glyph == beside:
                continue
            if _dist2(glyph, ink_rgb) > slop:
                continue
            line.append(contrast_ratio(_hex_rgb(glyph), _hex_rgb(beside)))
            break
    if antialiased and halo_rgb is not None and len(line) < 6:
        clustered = _cluster_ratio(
            image, ink_rgb, halo_rgb,
            range(int(a[0]), int(a[0]) + 80),
            range(line_y - 3, line_y + 4))
        if clustered is not None:
            line = [clustered]
    arrow = []
    for tip_x in (int(a[0]), int(b[0])):
        for y in range(line_y - 2, line_y + 3):
            for x in range(tip_x - 1, tip_x + 5):
                glyph = _rgb_at(image, x, y)
                if glyph is None or _dist2(glyph, ink_rgb) > slop:
                    continue
                beside = _rgb_at(image, x, y + 1)
                if beside is None or beside == glyph:
                    beside = _rgb_at(image, x, y - 1)
                if beside is None or beside == glyph:
                    continue
                arrow.append(contrast_ratio(_hex_rgb(glyph), _hex_rgb(beside)))
    if antialiased and halo_rgb is not None and not arrow:
        clustered = _cluster_ratio(
            image, ink_rgb, halo_rgb,
            range(int(a[0]) - 2, int(a[0]) + 12),
            range(line_y - 4, line_y + 5))
        if clustered is not None:
            arrow = [clustered]
    if len(line) < 1 if antialiased else len(line) < 6:
        raise AssertionError(f'not enough line samples: {len(line)}')
    if not arrow:
        raise AssertionError('no arrow samples')
    return statistics.median(line), statistics.median(arrow)


def _text_ratio(image, ink_rgb, halo_rgb, plate_rgb, *, text=None,
                static=False):
    """Most ink-like glyph vs the painted halo (or the plate if none).

    11 px ``drawText`` anti-aliases, so a pairwise median of every
    neighbour is ~1.4:1. The overlay pin (#3369) keeps the stroke
    closest to the token; this does the same for the caption.
    """
    from kenforma.ui.sketch_dimension import TEXT_CAP_PX

    text = _TEXT if text is None else text
    origin_x = int(text[0]) + 6
    if static:
        origin_y = int(text[1]) - TEXT_CAP_PX - 2
        ys = range(origin_y, origin_y + TEXT_CAP_PX + 2)
    else:
        origin_y = int(text[1]) - 6
        ys = range(origin_y - 12, origin_y + 2)
    xs = range(origin_x, origin_x + 60)
    ink_hits = _closest_to(image, ink_rgb, xs, ys, limit=8)
    if not ink_hits or ink_hits[0][0] > 40 ** 2:
        raise AssertionError('no ink text pixels in the label box')
    glyph = ink_hits[0][1]
    halo_hits = [
        rgb for dist, rgb in _closest_to(image, halo_rgb, xs, ys)
        if dist <= 8 ** 2]
    ground = _median_rgb(halo_hits) if halo_hits else plate_rgb
    return contrast_ratio(_hex_rgb(glyph), _hex_rgb(ground))


def _role_rgbs(palette, plate_hex):
    return (
        palette.rgb8('dimension_driving'),
        palette.rgb8('edges_shaded'),
        tuple(int(plate_hex.lstrip('#')[i:i + 2], 16) for i in (0, 2, 4)),
    )


def _assert_floors(image, ink, halo, plate_rgb, *, label, text=None,
                   a=None, b=None, static=False, antialiased=False):
    text_ratio = _text_ratio(
        image, ink, halo, plate_rgb, text=text, static=static)
    line, arrow = _line_and_arrow_ratios(
        image, ink, text=text, a=a, b=b, halo_rgb=halo,
        antialiased=antialiased)
    assert text_ratio >= 4.5, f'{label} text {text_ratio:.2f} < 4.5'
    assert line >= 3.0, f'{label} line {line:.2f} < 3.0'
    assert arrow >= 3.0, f'{label} arrow {arrow:.2f} < 3.0'


@pytest.mark.parametrize('palette', [PALETTE_A, PALETTE_B], ids=['A', 'B'])
def test_rendered_dimension_pixels_clear_text_and_line_floors(palette):
    """UX #3477. Offscreen plate-over-face: text ≥4.5, lines/arrows ≥3.0."""
    _require_dim_qt()
    image, plate = _paint_dim_image(palette, halo=True)
    ink, halo, plate_rgb = _role_rgbs(palette, plate)
    _assert_floors(image, ink, halo, plate_rgb, label=palette.name)


@pytest.mark.parametrize('palette', [PALETTE_A, PALETTE_B], ids=['A', 'B'])
def test_rendered_driven_value_box_clears_floors(palette):
    """UX #3477 r3. Opaque sage driven box on the plate-over-face mix."""
    _require_dim_qt()
    image, plate = _paint_dim_image(
        palette, halo=True, box=_driven_box())
    _halo, plate_rgb = (
        palette.rgb8('edges_shaded'),
        tuple(int(plate.lstrip('#')[i:i + 2], 16) for i in (0, 2, 4)))
    ink = palette.rgb8('dimension_driven')
    _assert_floors(
        image, ink, _halo, plate_rgb, label=f'{palette.name} driven')


def test_rendered_batched_hovered_dimensions_clear_floors():
    """UX #3477 r3. Batch path: hovered driving + sitting driven."""
    _require_dim_qt()
    driving = _dim_box(index=0)
    driven = _dim_box(
        index=1, reference=True, a=_DRIVEN_A, b=_DRIVEN_B,
        text=_DRIVEN_TEXT)
    image, plate = _paint_dim_image(
        PALETTE_A, halo=True, batch_boxes=(driving, driven),
        hover_index=0)
    from kenforma.ui.sketch_dimension import HOVER_RGBA
    halo, plate_rgb = (
        PALETTE_A.rgb8('edges_shaded'),
        tuple(int(plate.lstrip('#')[i:i + 2], 16) for i in (0, 2, 4)))
    _assert_floors(
        image, HOVER_RGBA[:3], halo, plate_rgb,
        label='batched hover', static=True)
    _assert_floors(
        image, PALETTE_A.rgb8('dimension_driven'), halo, plate_rgb,
        label='batched driven', text=_DRIVEN_TEXT, a=_DRIVEN_A,
        b=_DRIVEN_B, static=True)


def test_rendered_antialiased_dimension_clears_floors():
    """UX #3477 r3. One AA variant of the driving pin."""
    _require_dim_qt()
    image, plate = _paint_dim_image(PALETTE_A, halo=True, antialias=True)
    ink, halo, plate_rgb = _role_rgbs(PALETTE_A, plate)
    _assert_floors(
        image, ink, halo, plate_rgb, label='AA driving', antialiased=True)


def _halo_hits_on_dim_line(image, halo_rgb):
    hits = 0
    for x in range(80, 120, 2):
        for y in (int(_TEXT_Y) - 1, int(_TEXT_Y), int(_TEXT_Y) + 1):
            rgb = _rgb_at(image, x, y)
            if rgb is not None and _dist2(rgb, halo_rgb) <= 8 ** 2:
                hits += 1
    return hits


def test_rendered_dimension_halo_is_present_only_when_asked():
    """Andrew #3477. Casing must actually paint at 1×; halo=False skips it."""
    _require_dim_qt()
    on, plate = _paint_dim_image(PALETTE_A, halo=True)
    off, _ = _paint_dim_image(PALETTE_A, halo=False)
    halo = PALETTE_A.rgb8('edges_shaded')
    assert _halo_hits_on_dim_line(on, halo) >= 6
    assert _halo_hits_on_dim_line(off, halo) == 0
    # Sage still needs the halo for the 4.5 text floor on the plate.
    driven, _ = _paint_dim_image(PALETTE_A, halo=False, box=_driven_box())
    plate_rgb = tuple(int(plate.lstrip('#')[i:i + 2], 16) for i in (0, 2, 4))
    text = _text_ratio(
        driven, PALETTE_A.rgb8('dimension_driven'), halo, plate_rgb)
    assert text < 4.5, f'halo-off driven text still {text:.2f}'


def test_dotted_extension_casing_does_not_dash_a_solid_sketch_edge():
    """Andrew #3477. L4 / stretch looked dashed: witness casing on the edge."""
    _require_dim_qt()
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QColor, QImage, QPainter, QPen
    from kenforma.ui.dimension_drag import DimensionBox
    from kenforma.ui.sketch_dimension_paint import paint_committed_dimension
    from kenforma.ui.theme import set_current_theme

    _qapp()
    set_current_theme(PALETTE_A_NAME, settings=None)
    sky = PALETTE_A.gradient_top
    image = QImage(_RENDER_W, _RENDER_H, QImage.Format.Format_ARGB32)
    image.fill(QColor(sky))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    painter.setPen(QPen(QColor('#FFFFFF'), 1.5, Qt.PenStyle.SolidLine))
    painter.drawLine(40, 40, 40, 160)
    box = DimensionBox(
        index=0, label='L4', a=(40.0, 40.0), b=(240.0, 40.0),
        text_pos=(140.0, 180.0), length_mm=200.0, drawn_mm=200.0)
    paint_committed_dimension(painter, box, _mm_project, halo=True)
    painter.end()
    halo = PALETTE_A.rgb8('edges_shaded')
    white = (255, 255, 255)
    dark = 0
    bright = 0
    for y in range(70, 130, 2):
        rgb = _rgb_at(image, 40, y)
        if rgb is None:
            continue
        if _dist2(rgb, halo) <= 12 ** 2:
            dark += 1
        if _dist2(rgb, white) <= 20 ** 2:
            bright += 1
    assert dark == 0, f'dotted casing punched {dark} holes in L4'
    assert bright >= 20, f'solid edge lost ink ({bright} bright samples)'

