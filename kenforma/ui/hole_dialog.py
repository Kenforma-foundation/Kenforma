"""
kenforma.ui.hole_dialog
=======================
Hole Wizard — standard, kind, size, fit, through, hand, and points
on the picked planar face.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.hole_place.HolePlacement` (place) or
:class:`~kenforma.ui.feature_edit.HoleEdit` (edit); this widget only
collects it. Tests that do not need a dialog stub
``KenformaMainWindow._ask_hole_placement`` /
``_ask_hole_edit``.

A countersink / counterbore row shows the chart numbers ``Part.hole``
will use (angle, sink Ø). Unchecking Through asks for a depth so the
written call is one ``Part.hole`` will accept. A tapped hole shows
Right / Left (default Right) so emit can write ``hand=`` for the
Kernel ``thread_hand`` stamp.

Place also offers Slot / Counterbore Slot / Countersink Slot, with
centre-to-centre length and axis angle. Circular EDIT does not convert
to those kinds: the modeless edit path reconstructs a HoleEdit without
length/angle, so a slot stays read-only here rather than silently
becoming Simple.
"""

from __future__ import annotations

import math
from typing import Optional

from PyQt6.QtCore import QRect, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPalette, QPen
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QPushButton,
    QRadioButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from kenforma.hole import (
    common_sizes, default_size, hole_chart_note, hole_spec,
)
from kenforma.ui._numeric_text import normalize_numeric_text
from kenforma.ui.form_gap import follow_chrome_gap
from kenforma.ui.hole_place import (
    HOLE_KINDS, PLACE_HOLE_KINDS, HolePlacement,
    _DISPLAY_PER_METRE, _chart_inches_to_display,
    face_uv_of_world, is_slot_kind, normalize_thread_hand,
    overall_slot_length, parse_finite_number, slot_axis_uv,
    slot_bore_diameter,
)
from kenforma.ui.wrap_dialog import _refusal_color as _warning_color


WINDOW_TITLE = 'Hole Wizard'
_FILE_PER_METRE = _DISPLAY_PER_METRE
OFF_FACE = 'Hole Wizard places points on the selected planar face.'
POINT_PARSE = 'Type a point as two numbers, like 10, 20.'
SLOT_LENGTH_PARSE = (
    'Slot length is a positive centre-to-centre spacing, '
    'not the overall stadium length.'
)
SLOT_ANGLE_PARSE = 'Slot angle is a finite number of degrees from face +X (U).'
NONFINITE = 'Length, depth, and coordinates must be finite numbers.'
CUSTOM_SIZE_LIMIT = (
    'A custom bore diameter is a positive number, and only for '
    'Simple or Slot. Counterbore Slot and Countersink Slot need a chart size.'
)
STALE_FACE = 'The selected face is no longer on this part. Nothing was written.'
SLOT_EDIT_READONLY = (
    'This Hole Wizard form cannot edit a slot. Centre-to-centre length '
    'and angle are not on the circular edit path, so the type stays '
    'locked and Apply writes nothing. Place a new slot instead of '
    'converting this hole.'
)
CIRCULAR_EDIT_NOTE = (
    'Editing keeps this hole circular. To make a slot, place a new slot '
    'with Hole Wizard, then Delete this hole.'
)
#: Slot-edit must fit a 1280×800 display. The body scrolls; buttons stay put.
_SLOT_EDIT_MAX_HEIGHT = 800
LENGTH_TIP = (
    'Centre-to-centre spacing between the two bore centres — not the '
    'overall stadium length. Overall length is that spacing plus the '
    'bore diameter.'
)
ANGLE_TIP = (
    'Slot axis from the face +X (U) axis in the face plane, not from '
    'screen left/right. 0° follows the plane frame.'
)
SIZE_TIP = (
    'Chart fastener sizes (M8, 1/4-20) work for every hole. A custom '
    'bore is a positive number in the document unit, and only for '
    'Simple or Slot — not Counterbore Slot or Countersink Slot.'
)
PREVIEW_TIP = (
    'Local UV plan and schematic entry section (not to scale, not a '
    'solved CAD section). +U is the selected face +X axis, not world X '
    'or the camera. Overall length = centre-to-centre + bore Ø. Head '
    'dimensions come from the shipped chart and are read-only.'
)
#: Visible title of the stylized plate/head cutaway. Intentionally not a
#: solved B-rep section — depths and widths are schematic.
SECTION_SCHEMATIC_CAPTION = 'Entry section (schematic, not to scale)'
#: Arrow in the face-UV plan. Stays on the selected face +U axis while
#: the slot rotates relative to it.
FACE_REF_LABEL = '+U'
FACE_REF_NOTE = 'face +X (U): selected face frame, not world or camera'
#: Gap between a wrapped caption and the geometry it must not overlap.
#: Shared by the plan band and the section cutaway.
_CAPTION_GAP_PX = 8


def _schematic_caption_number(value: float) -> str:
    """Display-only caption number. About six significant digits.

    Prefers fixed notation; scientific notation is used for magnitudes
    below 1e-4 or at/above 1e6 so a finite nonzero length never renders
    as 0. Signs stay visible. This is not stored precision, a quantity
    conversion, or an IEEE roundtrip of the underlying float.
    """
    number = float(value)
    if not math.isfinite(number):
        return str(number)
    if number == 0.0:
        return '0'
    text = format(number, '.6g')
    try:
        parsed = float(text)
    except ValueError:
        parsed = 0.0
    if parsed == 0.0:
        text = format(number, '.6e')
    return text


class _TracePainter:
    """Delegates to a QPainter while recording rotate / line / text.

    Tests use the recorded ops to check that the face-frame marker stays
    put while the slot rotates. Not a public API.
    """

    def __init__(self, painter: QPainter):
        object.__setattr__(self, '_p', painter)
        object.__setattr__(self, 'ops', [])

    def __getattr__(self, name):
        return getattr(self._p, name)

    def __setattr__(self, name, value):
        setattr(self._p, name, value)

    def save(self):
        self.ops.append(('save',))
        return self._p.save()

    def restore(self):
        self.ops.append(('restore',))
        return self._p.restore()

    def translate(self, *args):
        self.ops.append(('translate', args))
        return self._p.translate(*args)

    def rotate(self, angle):
        self.ops.append(('rotate', float(angle)))
        return self._p.rotate(angle)

    def drawLine(self, *args):
        coords = None
        if len(args) == 4:
            coords = tuple(float(a) for a in args)
        self.ops.append(('line', coords if coords is not None else args))
        return self._p.drawLine(*args)

    def drawText(self, *args):
        text = ''
        for item in args:
            if isinstance(item, str):
                text = item
                break
        self.ops.append(('text', text))
        return self._p.drawText(*args)

    def note(self, *op):
        self.ops.append(op)


_ISO_FITS = ('fine', 'medium', 'coarse')
_ANSI_FITS = ('close', 'normal', 'loose')
_SLOT_CHART_KIND = {
    'slot': 'simple',
    'counterbore_slot': 'counterbore',
    'countersink_slot': 'countersink',
}


_KIND_LABELS = {
    'simple':            'Simple (clearance)',
    'tapped':            'Tapped',
    'counterbore':       'Counterbore',
    'countersink':       'Countersink',
    'slot':              'Slot',
    'counterbore_slot':  'Counterbore Slot',
    'countersink_slot':  'Countersink Slot',
}


class SlotSectionPreview(QWidget):
    """Labelled local-UV stadium plan plus an entry/head section."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName('holeSlotPreview')
        self.setMinimumHeight(232)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,
                           QSizePolicy.Policy.Fixed)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAutoFillBackground(True)
        self.setToolTip(PREVIEW_TIP)
        self._kind = 'slot'
        self._spacing = 0.0
        self._bore = 0.0
        self._overall = 0.0
        self._angle = 0.0
        self._head = 0.0
        self._unit = 'mm'
        self._valid = False
        self._frame = None
        self._caption = 'Enter a centre-to-centre length to preview the slot.'
        self._plan_ops: list = []
        self._section_ops: list = []
        self._section_caption_rect = QRectF()
        self._section_cutaway_top = 0.0
        self._plan_caption_rect = QRectF()
        self._plan_geom_rect = QRectF()

    def set_frame(self, frame) -> None:
        self._frame = frame
        self.update()

    def set_geometry(self, *, kind: str, spacing: float, bore: float,
                     angle: float, unit: str, head: float = 0.0,
                     valid: bool = True, caption: str = '') -> None:
        self._kind = kind
        self._spacing = float(spacing)
        self._bore = float(bore)
        self._overall = overall_slot_length(self._spacing, self._bore)
        self._angle = float(angle)
        self._head = float(head or 0.0)
        self._unit = unit
        self._valid = bool(valid and self._spacing > 0.0 and self._bore > 0.0)
        self._caption = caption
        self.update()

    def centre_spacing(self) -> float:
        return self._spacing

    def bore_diameter(self) -> float:
        return self._bore

    def head_diameter(self) -> float:
        return self._head

    def overall_length(self) -> float:
        return self._overall

    def angle_deg(self) -> float:
        return self._angle

    def axis_uv(self) -> tuple[float, float]:
        return slot_axis_uv(self._angle)

    def axis_world(self) -> Optional[tuple]:
        """Slot axis in world metres when a plane frame is known."""
        frame = self._frame
        if frame is None:
            return None
        u, v = self.axis_uv()
        ax_x = frame.ax_x
        ax_y = frame.ax_y
        return tuple(u * ax_x[i] + v * ax_y[i] for i in range(3))

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        bg = pal.color(QPalette.ColorRole.Base)
        if not bg.isValid() or bg == pal.color(QPalette.ColorRole.Window):
            bg = pal.color(QPalette.ColorRole.Window)
        ink = pal.color(QPalette.ColorRole.WindowText)
        muted = pal.color(QPalette.ColorRole.PlaceholderText)
        if not muted.isValid() or muted.alpha() == 0:
            muted = QColor(ink)
            muted.setAlpha(180)
        painter.fillRect(self.rect(), bg)
        painter.setPen(QPen(ink, 1))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        if not self._valid:
            painter.setPen(ink)
            message = self._caption or PREVIEW_TIP
            painter.drawText(self.rect().adjusted(8, 8, -8, -8),
                             Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                             message)
            self._plan_ops = [('text', message)]
            self._section_ops = []
            self._section_caption_rect = QRectF()
            self._section_cutaway_top = 0.0
            return
        width = self.width()
        height = self.height()
        plan = QRectF(8, 8, width * 0.58 - 12, height - 16)
        section = QRectF(width * 0.58 + 4, 8, width * 0.42 - 12, height - 16)
        painter.save()
        painter.setClipRect(plan)
        plan_trace = _TracePainter(painter)
        self._paint_plan(plan_trace, plan, ink, muted)
        self._plan_ops = list(plan_trace.ops)
        painter.restore()
        painter.save()
        painter.setClipRect(section)
        section_trace = _TracePainter(painter)
        self._paint_section(section_trace, section, ink, muted)
        self._section_ops = list(section_trace.ops)
        painter.restore()

    def _paint_plan(self, painter: QPainter, box: QRectF, ink, muted) -> None:
        spacing = max(self._spacing, 1e-9)
        bore = max(self._bore, 1e-9)
        overall = max(self._overall, spacing + bore)
        head = max(self._head, bore)
        font = QFont(painter.font())
        font.setPointSize(max(8, font.pointSize() - 1))
        u_dir, v_dir = slot_axis_uv(self._angle)
        lines = [
            f'Centre-to-centre {self._fmt(self._spacing)} {self._unit}',
            f'Bore Ø {self._fmt(self._bore)} {self._unit}',
            f'Overall {self._fmt(self._overall)} {self._unit}',
            (f'axis {self._fmt(self._angle)}° from face +U  '
             f'UV ({u_dir:.2f}, {v_dir:.2f})'),
            FACE_REF_NOTE,
        ]
        text = '\n'.join(lines)
        flags = int(Qt.AlignmentFlag.AlignTop) | int(Qt.TextFlag.TextWordWrap)
        caption_box = box.adjusted(4, 2, -4, 0)
        host = QRect(
            int(caption_box.left()), int(caption_box.top()),
            max(1, int(caption_box.width())),
            max(1, int(caption_box.height())))
        measured = QFontMetrics(font).boundingRect(host, flags, text)
        band = max(114.0, math.ceil(measured.height()) + 2 + _CAPTION_GAP_PX)
        geom = QRectF(box.left(), box.top() + band,
                      box.width(), max(0.0, box.height() - band))
        if geom.height() < 40.0:
            needed = int(math.ceil(band + 40.0 + 16.0))
            if needed > self.minimumHeight():
                self.setMinimumHeight(needed)
        self._plan_geom_rect = QRectF(geom)
        pad = 14.0
        span = overall * 1.35 if overall > 0 else 1.0
        inner_w = max(1.0, geom.width() - 2 * pad)
        inner_h = max(1.0, geom.height() - 2 * pad)
        scale = min(inner_w / span,
                    inner_h / max(head * 2.6, bore * 2.6, 1.0))
        cx = geom.center().x()
        cy = geom.center().y()
        painter.save()
        painter.setClipRect(geom)
        painter.translate(cx, cy)
        # Slot geometry rotates in the face-UV plan. The face +U marker
        # below is drawn after restore, so it stays on the selected face
        # frame instead of tracking this angle.
        painter.rotate(-self._angle)
        def _stadium(length, diameter, pen, fill=None):
            radius = diameter * scale * 0.5
            half = length * scale * 0.5
            painter.setPen(pen)
            if fill is not None:
                painter.setBrush(fill)
            else:
                painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(
                QRectF(-half - radius, -radius, length * scale + 2 * radius,
                       diameter * scale),
                radius, radius)
        if self._head > self._bore + 1e-9:
            dash = QPen(muted, 1, Qt.PenStyle.DashLine)
            _stadium(spacing, head, dash)
        _stadium(spacing, bore, QPen(ink, 2))
        painter.setPen(QPen(ink, 1))
        half = spacing * scale * 0.5
        painter.drawLine(int(-half), 0, int(half), 0)
        painter.drawEllipse(int(-2), int(-2), 4, 4)
        painter.drawEllipse(int(-half) - 2, -2, 4, 4)
        painter.drawEllipse(int(half) - 2, -2, 4, 4)
        painter.restore()
        painter.save()
        painter.setClipRect(QRectF(box.left(), box.top(), box.width(), band))
        painter.setFont(font)
        painter.setPen(ink)
        drawn = painter.drawText(caption_box, flags, text)
        painter.restore()
        if isinstance(drawn, QRectF):
            caption_rect = QRectF(drawn)
        elif isinstance(drawn, QRect):
            caption_rect = QRectF(
                drawn.x(), drawn.y(), drawn.width(), drawn.height())
        else:
            caption_rect = QRectF(
                float(measured.x()), float(measured.y()),
                float(measured.width()), float(measured.height()))
        self._plan_caption_rect = QRectF(caption_rect)
        note = getattr(painter, 'note', None)
        if callable(note):
            note('plan_caption_rect',
                 float(caption_rect.left()), float(caption_rect.top()),
                 float(caption_rect.right()), float(caption_rect.bottom()))
            note('plan_band', float(band))
        # Face +U / face +X in the geometry band: fixed in the selected
        # face frame (plan +x), not world X, not the camera, and not the
        # slot axis. The slot above rotates relative to this arrow.
        painter.setPen(QPen(ink, 1))
        ax = geom.left() + 12
        ay = geom.bottom() - 10
        painter.drawLine(int(ax), int(ay), int(ax + 18), int(ay))
        painter.drawText(int(ax + 22), int(ay - 4), FACE_REF_LABEL)

    def _paint_section(self, painter: QPainter, box: QRectF, ink, _muted) -> None:
        painter.setPen(QPen(ink, 1))
        painter.drawRect(box)
        font = QFont(painter.font())
        font.setPointSize(max(8, font.pointSize() - 1))
        painter.setFont(font)
        flags = int(Qt.AlignmentFlag.AlignTop) | int(Qt.TextFlag.TextWordWrap)
        caption_box = box.adjusted(4, 2, -4, 0)
        drawn = painter.drawText(caption_box, flags, SECTION_SCHEMATIC_CAPTION)
        if isinstance(drawn, QRectF):
            caption_rect = QRectF(drawn)
        elif isinstance(drawn, QRect):
            caption_rect = QRectF(
                drawn.x(), drawn.y(), drawn.width(), drawn.height())
        else:
            host = QRect(
                int(caption_box.left()), int(caption_box.top()),
                max(1, int(caption_box.width())),
                max(1, int(caption_box.height())))
            metrics_rect = QFontMetrics(painter.font()).boundingRect(
                host, flags, SECTION_SCHEMATIC_CAPTION)
            caption_rect = QRectF(
                metrics_rect.x(), metrics_rect.y(),
                metrics_rect.width(), metrics_rect.height())
        # Cutaway starts below the real wrapped caption, not at a fixed
        # +22 px that draws through "not to scale" when the title wraps.
        top = math.ceil(caption_rect.bottom() + _CAPTION_GAP_PX)
        self._section_caption_rect = QRectF(caption_rect)
        self._section_cutaway_top = float(top)
        note = getattr(painter, 'note', None)
        if callable(note):
            note('caption_rect',
                 float(caption_rect.left()), float(caption_rect.top()),
                 float(caption_rect.right()), float(caption_rect.bottom()))
            note('cutaway_top', float(top))
        mid_x = box.center().x()
        bottom = box.bottom() - 18
        plate_h = max(bottom - top, 20)
        bore_w = min(box.width() * 0.28, 36)
        head_w = bore_w * (self._head / self._bore if self._bore else 1.2)
        head_w = min(max(head_w, bore_w), box.width() * 0.42)
        painter.setPen(QPen(ink, 2))
        painter.drawLine(int(box.left() + 8), int(top),
                         int(box.right() - 8), int(top))
        painter.drawLine(int(box.left() + 8), int(bottom),
                         int(box.right() - 8), int(bottom))
        cut_pen = QPen(ink, 2)
        painter.setPen(cut_pen)
        left = mid_x - bore_w / 2
        right = mid_x + bore_w / 2
        if self._kind == 'countersink_slot' and self._head > self._bore:
            sink_h = plate_h * 0.28
            painter.drawLine(int(mid_x - head_w / 2), int(top),
                             int(left), int(top + sink_h))
            painter.drawLine(int(mid_x + head_w / 2), int(top),
                             int(right), int(top + sink_h))
            painter.drawLine(int(left), int(top + sink_h),
                             int(left), int(bottom))
            painter.drawLine(int(right), int(top + sink_h),
                             int(right), int(bottom))
            painter.setPen(ink)
            painter.drawText(int(box.left() + 6), int(bottom - 2),
                             f'head Ø {self._fmt(self._head)}')
        elif self._kind == 'counterbore_slot' and self._head > self._bore:
            pocket_h = plate_h * 0.28
            painter.drawLine(int(mid_x - head_w / 2), int(top),
                             int(mid_x - head_w / 2), int(top + pocket_h))
            painter.drawLine(int(mid_x + head_w / 2), int(top),
                             int(mid_x + head_w / 2), int(top + pocket_h))
            painter.drawLine(int(mid_x - head_w / 2), int(top + pocket_h),
                             int(left), int(top + pocket_h))
            painter.drawLine(int(mid_x + head_w / 2), int(top + pocket_h),
                             int(right), int(top + pocket_h))
            painter.drawLine(int(left), int(top + pocket_h),
                             int(left), int(bottom))
            painter.drawLine(int(right), int(top + pocket_h),
                             int(right), int(bottom))
            painter.setPen(ink)
            painter.drawText(int(box.left() + 6), int(bottom - 2),
                             f'head Ø {self._fmt(self._head)}')
        else:
            painter.drawLine(int(left), int(top), int(left), int(bottom))
            painter.drawLine(int(right), int(top), int(right), int(bottom))
            painter.setPen(ink)
            painter.drawText(int(box.left() + 6), int(bottom - 2),
                             f'bore Ø {self._fmt(self._bore)}')

    @staticmethod
    def _fmt(value: float) -> str:
        return _schematic_caption_number(value)


class HoleDialog(QDialog):
    """Kind / size / through. Face and centre come from the caller.

    Place hole and Edit hole share this form. ``title`` and the
    initial kind / size / through / depth / hand are how an edit
    opens on the values the feature already has; omitting them is
    Place. ``role='edit'`` is the internal edit-vs-place policy:
    circular holes cannot convert to slots, and an existing slot is
    read-only.
    """

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', unit: str = 'mm',
                 kind: str = 'simple', size: Optional[str] = None,
                 through: bool = True, depth: Optional[float] = None,
                 hand: str = 'right',
                 fit: Optional[str] = None,
                 standard: Optional[str] = None,
                 title: str = WINDOW_TITLE,
                 taken_names=None,
                 center: Optional[tuple] = None,
                 single_point: bool = False,
                 length: Optional[float] = None,
                 angle: Optional[float] = None,
                 role: str = 'place',
                 source: Optional[str] = None,
                 live_source=None,
                 live_faces=None,
                 frame=None):
        super().__init__(parent)
        self.setWindowTitle(WINDOW_TITLE)
        self.setModal(False)
        self._face = face
        self._unit = unit
        self._points: list[tuple[float, float]] = []
        self._single_point = bool(single_point)
        self._role = 'edit' if str(role).strip().lower() == 'edit' else 'place'
        self._opened_source = source
        self._live_source = live_source
        self._live_faces = live_faces
        self._frame = frame
        self._slot_locked = False
        self._initial_kind = (kind or 'simple').strip().lower()

        self._kind = QComboBox()
        self._kind.setObjectName('holeKind')
        self._kind.setToolTip(
            'Place offers circular holes and slots. Edit of a circular '
            'hole cannot convert it to a slot.')
        self._populate_kinds(self._initial_kind)

        self._standard = QComboBox()
        self._standard.addItem('ISO metric', 'ISO')
        self._standard.addItem('ANSI inch', 'ANSI')
        initial = (standard or ('ANSI' if unit in ('inch', 'in', 'ft') else 'ISO'))
        std_idx = self._standard.findData(initial)
        self._standard.setCurrentIndex(std_idx if std_idx >= 0 else 0)

        self._size = QComboBox()
        self._size.setEditable(True)
        self._size.setToolTip(SIZE_TIP)
        self._refill_sizes(size or default_size(unit=unit))

        self._fit = QComboBox()
        self._fit.setObjectName('holeFit')
        self._refill_fits(fit)

        self._through = QCheckBox('Through')
        self._through.setChecked(bool(through))

        self._depth = QLineEdit()
        self._depth.setPlaceholderText(f'Depth ({unit})')
        if depth is not None:
            self._depth.setText(f'{depth:g}')

        self._length = QLineEdit()
        self._length.setObjectName('holeLength')
        self._length.setPlaceholderText(f'Centre-to-centre ({unit})')
        self._length.setToolTip(LENGTH_TIP)
        if length is not None:
            self._length.setText(f'{length:g}')
        self._length_unit = QLabel(unit)
        self._length_unit.setObjectName('holeLengthUnit')
        length_row = QWidget()
        length_layout = QHBoxLayout(length_row)
        length_layout.setContentsMargins(0, 0, 0, 0)
        length_layout.addWidget(self._length)
        length_layout.addWidget(self._length_unit)

        self._angle = QLineEdit()
        self._angle.setObjectName('holeAngle')
        self._angle.setPlaceholderText('0')
        self._angle.setToolTip(ANGLE_TIP)
        self._angle.setText('0' if angle is None else f'{angle:g}')
        self._angle_unit = QLabel('degree')
        self._angle_unit.setObjectName('holeAngleUnit')
        angle_row = QWidget()
        angle_layout = QHBoxLayout(angle_row)
        angle_layout.setContentsMargins(0, 0, 0, 0)
        angle_layout.addWidget(self._angle)
        angle_layout.addWidget(self._angle_unit)

        self._hand = QWidget()
        self._hand.setObjectName('holeHand')
        hand_row = QHBoxLayout(self._hand)
        hand_row.setContentsMargins(0, 0, 0, 0)
        self._right = QRadioButton('Right')
        self._right.setObjectName('holeHandRight')
        self._left = QRadioButton('Left')
        self._left.setObjectName('holeHandLeft')
        if normalize_thread_hand(hand) == 'left':
            self._left.setChecked(True)
        else:
            self._right.setChecked(True)
        hand_row.addWidget(self._right)
        hand_row.addWidget(self._left)
        hand_row.addStretch(1)

        self._point = QLineEdit()
        self._point.setPlaceholderText('u, v')
        self._point.setObjectName('holePoint')
        self._add_point = QPushButton('Add point')
        self._add_point.clicked.connect(self._add_typed_point)
        point_row = QWidget()
        point_layout = QHBoxLayout(point_row)
        point_layout.setContentsMargins(0, 0, 0, 0)
        point_layout.addWidget(self._point)
        point_layout.addWidget(self._add_point)
        self._point_list = QListWidget()
        self._point_list.setObjectName('holePoints')

        self._preview = SlotSectionPreview(self)
        if frame is not None:
            self._preview.set_frame(frame)
        self._overall = QLabel('')
        self._overall.setObjectName('holeOverall')
        self._overall.setWordWrap(True)
        self._head = QLabel('')
        self._head.setObjectName('holeHeadDims')
        self._head.setWordWrap(True)
        self._warning = QLabel('')
        self._warning.setObjectName('holeEditWarning')
        self._warning.setWordWrap(True)
        self._warning.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self._warning.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self._warning_hex = ''
        self._paint_warning_ink()
        self._warning.hide()

        self._circular_edit_note = QLabel(CIRCULAR_EDIT_NOTE)
        self._circular_edit_note.setObjectName('holeCircularEditNote')
        self._circular_edit_note.setWordWrap(True)
        self._circular_edit_note.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self._circular_edit_note.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self._circular_edit_note.hide()

        self._note = QLabel('')
        self._note.setWordWrap(True)
        self._note.setObjectName('holeChartNote')
        self._status = QLabel('')
        self._status.setWordWrap(True)
        self._status.setObjectName('holeStatus')

        form = QFormLayout()
        follow_chrome_gap(form, self)
        form.addRow('Standard', self._standard)
        form.addRow('Type', self._kind)
        form.addRow('', self._circular_edit_note)
        form.addRow('Size', self._size)
        form.addRow('Fit', self._fit)
        form.addRow('', self._through)
        form.addRow('Depth', self._depth)
        form.addRow('Length', length_row)
        form.addRow('Angle', angle_row)
        form.addRow('Hand', self._hand)
        form.addRow('Point', point_row)
        form.addRow('', self._point_list)
        form.addRow('Preview', self._preview)
        form.addRow('', self._overall)
        form.addRow('', self._head)
        form.addRow('', self._note)
        form.addRow('', self._status)
        self._form = form
        self._length_row = length_row
        self._angle_row = angle_row

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self._buttons = buttons

        body = QWidget(self)
        body.setObjectName('holeWizardBody')
        body.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.addWidget(self._warning)
        body_layout.addLayout(form)

        scroll = QScrollArea(self)
        scroll.setObjectName('holeWizardScroll')
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        scroll.setWidget(body)
        self._body = body
        self._scroll = scroll

        layout = QVBoxLayout(self)
        layout.addWidget(scroll, 1)
        layout.addWidget(buttons)
        self.setMinimumWidth(440)
        self.setMaximumHeight(_SLOT_EDIT_MAX_HEIGHT)

        self._name_field = None
        if taken_names is not None:
            from kenforma.ui.feature_name_field import FeatureNameField
            self._name_field = FeatureNameField(
                self, form, buttons, taken_names, allow_blank=True)

        self._kind.currentIndexChanged.connect(self._refresh_chart)
        self._standard.currentIndexChanged.connect(self._on_standard)
        self._size.currentTextChanged.connect(self._refresh_chart)
        self._fit.currentIndexChanged.connect(self._refresh_chart)
        self._through.toggled.connect(self._refresh_chart)
        self._right.toggled.connect(self._refresh_chart)
        self._left.toggled.connect(self._refresh_chart)
        self._length.textChanged.connect(self._refresh_chart)
        self._angle.textChanged.connect(self._refresh_chart)
        self._refresh_chart()
        self._apply_edit_policy()
        self._set_tab_order()
        if center is not None:
            self.add_point(float(center[0]), float(center[1]))

    def _populate_kinds(self, initial: str) -> None:
        self._kind.clear()
        if self._role == 'edit' and is_slot_kind(initial):
            self._kind.addItem(_KIND_LABELS[initial], initial)
            self._kind.setCurrentIndex(0)
            self._kind.setEnabled(False)
            self._slot_locked = True
            return
        keys = PLACE_HOLE_KINDS if self._role != 'edit' else HOLE_KINDS
        for key in keys:
            self._kind.addItem(_KIND_LABELS[key], key)
        token = initial if initial in keys else 'simple'
        idx = self._kind.findData(token)
        self._kind.setCurrentIndex(idx if idx >= 0 else 0)
        self._slot_locked = False

    def _apply_edit_policy(self) -> None:
        circular_edit = self._role == 'edit' and not self._slot_locked
        if circular_edit:
            self._circular_edit_note.show()
            self._kind.setAccessibleDescription(CIRCULAR_EDIT_NOTE)
            self._ensure_label_height(self._circular_edit_note)
        else:
            self._circular_edit_note.hide()
            self._kind.setAccessibleDescription('')
        if not self._slot_locked:
            self._warning.clear()
            self._warning.hide()
            return
        self._warning.setText(SLOT_EDIT_READONLY)
        self._paint_warning_ink()
        self._warning.show()
        self._ensure_label_height(self._warning)
        for widget in (
                self._standard, self._size, self._fit, self._through,
                self._depth, self._length, self._angle, self._right,
                self._left, self._point, self._add_point, self._point_list):
            widget.setEnabled(False)
        ok = self._buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok is not None:
            ok.setEnabled(False)
            ok.setToolTip(SLOT_EDIT_READONLY)

    def _set_tab_order(self) -> None:
        chain = [
            self._standard, self._kind, self._size, self._fit, self._through,
            self._depth, self._length, self._angle, self._right, self._left,
            self._point, self._add_point, self._point_list,
        ]
        if self._name_field is not None:
            chain.append(self._name_field.edit)
        ok = self._buttons.button(QDialogButtonBox.StandardButton.Ok)
        cancel = self._buttons.button(QDialogButtonBox.StandardButton.Cancel)
        if ok is not None:
            chain.append(ok)
        if cancel is not None:
            chain.append(cancel)
        for first, second in zip(chain, chain[1:]):
            self.setTabOrder(first, second)

    def sizeHint(self):
        hint = super().sizeHint()
        body = getattr(self, '_body', None)
        buttons = getattr(self, '_buttons', None)
        if body is None or buttons is None:
            return hint
        extra = 0
        layout = self.layout()
        if layout is not None:
            margins = layout.contentsMargins()
            extra = margins.top() + margins.bottom() + layout.spacing()
        height = (
            body.sizeHint().height() + buttons.sizeHint().height() + extra)
        height = min(max(height, hint.height()), _SLOT_EDIT_MAX_HEIGHT)
        return QSize(max(hint.width(), self.minimumWidth()), height)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._warning.isVisible() and self._warning.text():
            self._paint_warning_ink()
            self._ensure_label_height(self._warning)
        if self._circular_edit_note.isVisible():
            self._ensure_label_height(self._circular_edit_note)
        self._sync_body_min_height()
        self.resize(
            max(self.width(), self.minimumWidth()),
            min(self.sizeHint().height(), _SLOT_EDIT_MAX_HEIGHT))

    def _paint_warning_ink(self) -> None:
        ink = _warning_color(self._warning)
        self._warning_hex = ink.name()
        self._warning.setStyleSheet(
            f'color: {self._warning_hex}; font-weight: 600;')

    def _ensure_label_height(self, label: QLabel) -> None:
        if not label.text():
            return
        width = max(label.width(), label.minimumWidth(), 200)
        needed = max(label.sizeHint().height(), label.heightForWidth(width))
        if needed > 0:
            label.setMinimumHeight(needed)

    def _sync_body_min_height(self) -> None:
        layout = self._body.layout()
        if layout is None:
            return
        hint = layout.sizeHint().height()
        if hint > 0:
            self._body.setMinimumHeight(hint)

    def standard(self) -> str:
        return str(self._standard.currentData() or 'ISO')

    def _refill_sizes(self, keep: Optional[str] = None) -> None:
        current = keep if keep is not None else self._size.currentText()
        self._size.blockSignals(True)
        self._size.clear()
        for chart_size in common_sizes(standard=self.standard()):
            self._size.addItem(chart_size)
        if current:
            self._size.setCurrentText(current)
        self._size.blockSignals(False)

    def _refill_fits(self, keep: Optional[str] = None) -> None:
        classes = _ISO_FITS if self.standard() == 'ISO' else _ANSI_FITS
        default = 'medium' if self.standard() == 'ISO' else 'normal'
        token = (keep or default).strip().lower()
        if token not in classes:
            token = default
        self._fit.blockSignals(True)
        self._fit.clear()
        for name in classes:
            self._fit.addItem(name, name)
        idx = self._fit.findData(token)
        self._fit.setCurrentIndex(idx if idx >= 0 else 0)
        self._fit.blockSignals(False)

    def _on_standard(self) -> None:
        """A standard switch drops a fit from the other chart."""
        self._refill_sizes(default_size(
            unit='inch' if self.standard() == 'ANSI' else 'mm'))
        self._refill_fits(None)
        self._refresh_chart()

    def _selected_hand(self) -> str:
        if self._left.isChecked():
            return 'left'
        return 'right'

    def set_status(self, text: str) -> None:
        self._status.setText(text)

    def done(self, result: int) -> None:
        """Esc, Cancel, and the title-bar close end the pick session.

        ``commit`` already cleared it on accept. Clearing here does
        not write: a hidden dialog must not keep swallowing face clicks.
        """
        from kenforma.ui.pick_session import release
        release(self)
        super().done(result)

    def cancel(self) -> None:
        """Esc or a second pick session. Write nothing."""
        self.reject()

    def add_point(self, u: float, v: float) -> None:
        point = (float(u), float(v))
        if self._single_point:
            self._points = [point]
            self._point_list.clear()
        else:
            self._points.append(point)
        self._point_list.addItem(f'{u:g}, {v:g}')

    def _add_typed_point(self) -> None:
        text = self._point.text()
        parts = [normalize_numeric_text(p) for p in text.split(',')]
        if len(parts) != 2:
            self.set_status(POINT_PARSE)
            return
        try:
            u, v = float(parts[0]), float(parts[1])
        except ValueError:
            self.set_status(POINT_PARSE)
            return
        if not (math.isfinite(u) and math.isfinite(v)):
            self.set_status(NONFINITE)
            return
        self.add_point(u, v)
        self._point.clear()
        self.set_status('')

    def filter_hit(self, hit) -> Optional[str]:
        face = getattr(hit, 'face', None)
        if face is None and isinstance(hit, str):
            face = hit
        kind = getattr(hit, 'kind', 'face')
        uv = getattr(hit, 'uv', None)
        if kind == 'edge' or face != self._face or uv is None:
            return OFF_FACE
        return None

    def preview_hit(self, hit) -> None:
        uv = hit.uv
        frame = getattr(hit, 'frame', None)
        if frame is not None:
            self._frame = frame
            self._preview.set_frame(frame)
        if getattr(hit, 'world', None) is not None and getattr(hit, 'frame', None) is not None:
            metres = face_uv_of_world(hit.frame, hit.world)
            scale = _FILE_PER_METRE.get(self._unit, 1000.0)
            uv = (metres[0] * scale, metres[1] * scale)
        self.add_point(uv[0], uv[1])

    def _chart_kind(self, kind: str) -> str:
        return _SLOT_CHART_KIND.get(kind, kind)

    def _refresh_chart(self) -> None:
        kind = self._kind.currentData() or 'simple'
        size = self._size.currentText().strip() or default_size(unit=self._unit)
        tapped = str(kind) == 'tapped'
        slot = is_slot_kind(kind)
        fit = None if tapped else str(self._fit.currentData() or '')
        if tapped:
            note = _tap_drill_readout(size, self._unit)
            if self._selected_hand() == 'left' and note:
                note = f'{note} LH'
        else:
            note = hole_chart_note(
                self._chart_kind(str(kind)), size, unit=self._unit,
                fit=fit or None)
        self._note.setText(note)
        blind = not self._through.isChecked()
        self._depth.setVisible(blind)
        label = self._form.labelForField(self._depth)
        if label is not None:
            label.setVisible(blind)
        self._hand.setVisible(tapped)
        hand_label = self._form.labelForField(self._hand)
        if hand_label is not None:
            hand_label.setVisible(tapped)
        self._fit.setVisible(not tapped)
        fit_label = self._form.labelForField(self._fit)
        if fit_label is not None:
            fit_label.setVisible(not tapped)
        self._length_row.setVisible(slot)
        length_label = self._form.labelForField(self._length_row)
        if length_label is not None:
            length_label.setVisible(slot)
        self._angle_row.setVisible(slot)
        angle_label = self._form.labelForField(self._angle_row)
        if angle_label is not None:
            angle_label.setVisible(slot)
        self._preview.setVisible(slot)
        preview_label = self._form.labelForField(self._preview)
        if preview_label is not None:
            preview_label.setVisible(slot)
        self._overall.setVisible(slot)
        self._head.setVisible(slot)
        self._note.setVisible(not slot)
        self._update_slot_readout(str(kind), size, fit, slot)

    def _update_slot_readout(self, kind: str, size: str, fit, slot: bool) -> None:
        if not slot:
            self._overall.clear()
            self._head.clear()
            self._preview.set_geometry(
                kind=kind, spacing=0.0, bore=0.0, angle=0.0,
                unit=self._unit, valid=False, caption='')
            return
        spacing = parse_finite_number(self._length.text())
        angle = parse_finite_number(self._angle.text())
        if angle is None and not self._angle.text().strip():
            angle = 0.0
        bore = slot_bore_diameter(kind, size, unit=self._unit, fit=fit or None)
        head = _head_diameter(kind, size, unit=self._unit, fit=fit or None)
        valid = (
            spacing is not None and spacing > 0.0
            and bore is not None and bore > 0.0
            and angle is not None
        )
        if valid:
            overall = overall_slot_length(spacing, bore)
            self._overall.setText(
                f'Overall length {overall:g} {self._unit} '
                f'(centre-to-centre {spacing:g} {self._unit} '
                f'+ bore Ø {bore:g} {self._unit})'
            )
            self._preview.set_geometry(
                kind=kind, spacing=spacing, bore=bore, angle=angle,
                unit=self._unit, head=head or 0.0, valid=True)
        else:
            self._overall.setText(
                'Overall length = centre-to-centre + bore diameter.')
            if spacing is None or spacing <= 0.0:
                caption = 'Enter a positive centre-to-centre length.'
            elif bore is None or bore <= 0.0:
                caption = (
                    'Pick a chart size, or a positive custom bore for Slot.'
                )
            elif angle is None:
                caption = SLOT_ANGLE_PARSE
            else:
                caption = 'Slot preview needs a finite length and bore.'
            self._preview.set_geometry(
                kind=kind, spacing=spacing or 0.0, bore=bore or 0.0,
                angle=angle or 0.0, unit=self._unit, head=head or 0.0,
                valid=False, caption=caption)
        self._head.setText(_head_readout(kind, size, self._unit, fit) or '')

    def _depth_magnitude(self) -> Optional[float]:
        if self._through.isChecked():
            return None
        text = self._depth.text().strip()
        if not text:
            return None
        value = parse_finite_number(text)
        if value is None or value <= 0.0:
            return None
        return value

    def _length_magnitude(self) -> Optional[float]:
        return parse_finite_number(self._length.text())

    def _angle_magnitude(self) -> Optional[float]:
        text = self._angle.text().strip()
        if not text:
            return 0.0
        return parse_finite_number(text)

    def _chosen_name(self) -> str:
        if self._name_field is None:
            return ''
        return self._name_field.text()

    def _live_face_names(self):
        if callable(self._live_faces):
            return self._live_faces()
        parent = self.parent()
        part = getattr(parent, '_last_part', None) if parent is not None else None
        if part is None:
            return None
        named = getattr(part, 'named_faces', None)
        if not callable(named):
            return None
        try:
            faces = named()
        except Exception:
            return None
        names = []
        for face in faces or ():
            ident = getattr(face, 'identifier', None)
            names.append(ident if ident else str(face))
        return tuple(names)

    def _binding_error(self) -> Optional[str]:
        names = self._live_face_names()
        if names is not None and self._face not in names:
            return STALE_FACE
        current = None
        if callable(self._live_source):
            current = self._live_source()
        else:
            parent = self.parent()
            editor = getattr(parent, '_editor', None) if parent is not None else None
            if editor is not None and hasattr(editor, 'text'):
                current = editor.text()
        if (current is not None and self._opened_source is not None
                and current != self._opened_source
                and self._face not in str(current)):
            return STALE_FACE
        return None

    def _form_error(self) -> Optional[str]:
        if self._slot_locked:
            return SLOT_EDIT_READONLY
        stale = self._binding_error()
        if stale:
            return stale
        kind = str(self._kind.currentData() or 'simple')
        if not self._through.isChecked() and self._depth_magnitude() is None:
            text = self._depth.text().strip()
            if text and parse_finite_number(text) is None:
                return NONFINITE
            return f'Blind hole needs a depth in {self._unit}.'
        for u, v in self._points:
            if not (math.isfinite(u) and math.isfinite(v)):
                return NONFINITE
        if is_slot_kind(kind):
            length = self._length_magnitude()
            if length is None or length <= 0.0:
                text = self._length.text().strip()
                if text and parse_finite_number(text) is None:
                    return NONFINITE
                return SLOT_LENGTH_PARSE
            angle = self._angle_magnitude()
            if angle is None:
                return SLOT_ANGLE_PARSE
            size = self._size.currentText().strip()
            custom = parse_finite_number(size)
            chart = _is_chart_size(size, kind)
            if not chart:
                if custom is None or custom <= 0.0:
                    return CUSTOM_SIZE_LIMIT
                if kind != 'slot':
                    return CUSTOM_SIZE_LIMIT
        return None

    def accept(self) -> None:
        error = self._form_error()
        if error:
            self.set_status(error)
            return
        if self._name_field is not None and self._name_field.refuse():
            return
        from kenforma.ui.pick_session import active, commit
        session = active()
        if session is not None and session.owner is self:
            commit()
            self.close()
            return
        super().accept()

    def placement(self) -> HolePlacement:
        kind = str(self._kind.currentData() or 'simple')
        hand = self._selected_hand() if kind == 'tapped' else 'right'
        size = self._size.currentText().strip() or default_size(unit=self._unit)
        fit = None if kind == 'tapped' else str(self._fit.currentData() or '')
        points = tuple(self._points)
        center = points[0] if points else (0.0, 0.0)
        length = self._length_magnitude() if is_slot_kind(kind) else None
        angle = self._angle_magnitude() if is_slot_kind(kind) else None
        if is_slot_kind(kind) and (angle is None) and not self._angle.text().strip():
            angle = 0.0
        return HolePlacement(
            face=self._face,
            kind=kind,
            size=size,
            through=self._through.isChecked(),
            depth=self._depth_magnitude(),
            hand=hand,
            name=self._chosen_name(),
            fit=fit or None,
            standard=self.standard(),
            center=center,
            points=points,
            length=length,
            angle=angle,
            unit=self._unit or '',
        )


def ask_hole_placement(parent: Optional[QWidget], *,
                       face: str, unit: str = 'mm',
                       taken_names=None
                       ) -> Optional[HolePlacement]:
    """Modal form. None if the user cancels.

    ``taken_names`` is the part's feature names. When it is passed
    (including an empty tuple) the form asks for a name and refuses
    one that is already in use. ``None`` leaves the form as Place
    without a name row — tests that stub the dialog, and Edit.
    """
    dialog = HoleDialog(parent, face=face, unit=unit, taken_names=taken_names)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.placement()


def _tap_drill_readout(size: str, unit: str) -> str:
    """``Tap drill 6.8 mm`` — three decimals, trailing zeros stripped."""
    try:
        row = hole_spec(size, kind='tapped')
    except ValueError:
        return ''
    if row.tap_drill is None:
        return ''
    metric = unit not in ('inch', 'in', 'ft')
    value = row.tap_drill * 25.4 if metric else row.tap_drill
    text = f'{value:.3f}'.rstrip('0').rstrip('.')
    return f'Tap drill {text} {"mm" if metric else "in"}'


def standard_for_size(size) -> Optional[str]:
    """ISO or ANSI from the chart row, not from the file's unit."""
    if not size or not str(size).strip():
        return None
    try:
        row = hole_spec(str(size))
    except ValueError:
        return None
    token = (row.standard or '').strip().upper()
    if token == 'ISO':
        return 'ISO'
    if token in ('UN', 'ANSI', 'ASME'):
        return 'ANSI'
    return None


def hole_dialog_for_edit(parent, edit, *, unit: str = 'mm') -> HoleDialog:
    """The wizard opened on an existing hole's size, fit, and centre.

    Circular EDIT lists only the four circular kinds, so a Simple
    hole cannot be converted to a slot (the edit rewrite would drop
    length/angle). An existing slot opens read-only with the shipped
    kind, never defaulted to Simple.
    """
    size = getattr(edit, 'size', None)
    kind = str(getattr(edit, 'kind', 'simple') or 'simple').strip().lower()
    return HoleDialog(
        parent,
        face=getattr(edit, 'face', '') or '',
        unit=unit,
        kind=kind,
        size=size,
        through=getattr(edit, 'through', True),
        depth=getattr(edit, 'depth', None),
        hand=getattr(edit, 'hand', 'right'),
        fit=getattr(edit, 'fit', None),
        standard=standard_for_size(size),
        center=getattr(edit, 'center', None),
        single_point=True,
        length=getattr(edit, 'length', None),
        angle=getattr(edit, 'angle', None),
        role='edit',
    )


def ask_hole_edit(parent: Optional[QWidget], edit, *, unit: str = 'mm'):
    """Same form, pre-filled. None if the user cancels.

    ``edit`` is a :class:`~kenforma.ui.feature_edit.HoleEdit`. The
    returned record keeps the feature's name, face, and thread; the
    form only collects kind / size / through / depth / hand.
    Slot edits stay read-only and return None rather than a HoleEdit
    that would strip length and angle.
    """
    from kenforma.ui.feature_edit import HoleEdit

    dialog = hole_dialog_for_edit(parent, edit, unit=unit)
    if is_slot_kind(getattr(edit, 'kind', '')):
        dialog.exec()
        return None
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    placement = dialog.placement()
    return HoleEdit(
        name=edit.name,
        kind=placement.kind,
        size=placement.size,
        through=placement.through,
        depth=placement.depth,
        thread=placement.thread or getattr(edit, 'thread', None),
        hand=placement.hand,
        face=getattr(edit, 'face', ''),
        fit=None if placement.kind == 'tapped' else placement.fit,
        center=placement.center,
    )


def _is_chart_size(size: str, kind: str) -> bool:
    try:
        hole_spec(size, kind=kind)
    except (TypeError, ValueError):
        return False
    return True


def _head_diameter(kind: str, size: str, *, unit: str, fit) -> Optional[float]:
    try:
        row = hole_spec(size, kind=kind, fit=fit)
    except (TypeError, ValueError):
        return None
    inches = None
    if kind == 'counterbore_slot' and row.counterbore_dia is not None:
        inches = row.counterbore_dia
    elif kind == 'countersink_slot' and row.countersink_dia is not None:
        inches = row.countersink_dia
    if inches is None:
        return None
    return _chart_inches_to_display(float(inches), unit)


def _head_readout(kind: str, size: str, unit: str, fit) -> str:
    note = hole_chart_note(
        _SLOT_CHART_KIND.get(kind, kind), size, unit=unit, fit=fit or None)
    if kind == 'counterbore_slot' and note:
        return f'Counterbore (chart, read-only): {note}'
    if kind == 'countersink_slot' and note:
        return f'Countersink (chart, read-only): {note}'
    if kind == 'slot' and note:
        return f'Bore (chart): {note}'
    return note
