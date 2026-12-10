"""
kenforma.ui.measure_tool
========================
Measure tool: a readout for one pick or two, in the document's units.

The numbers come from :mod:`kenforma.geometry.measure`, which speaks millimetres
and degrees. This module turns them into the document's length and
angle units. Three decimal places when the magnitude is at least
0.1, which is when those places still keep three significant figures
(``Distance: 12.000 mm``, ``Angle: 90.000 deg``). A smaller non-zero
value is shown to three significant figures (``Length: 0.0120 m`` for
a 12 mm edge on a metre part, ``Area: 0.00120 m²`` for a 30×40 mm
face). An exact zero stays ``0.000``. A length component smaller
than 1e-7 mm is zero before that conversion, so a centred block's
centre of mass does not show as ``1e-17`` and a negative zero does
not print as ``-0.000``.

A face pick is resolved by :func:`kenforma.ui.face_inspect.inspect`,
the same function the named-face inspector uses, so the two cannot
disagree about what a click named. An edge pick is the identifier the
solid already gave it (``<face>.edge_<N>``). A plain string is that
name, already chosen.

Esc clears the picks. Copy puts the readout on the clipboard and does
not change it. Picking the entity already held does not measure it
against itself.

The Part button reports the solid: mass properties when the evaluator
can answer, plus the world-axis-aligned bounding box from
:meth:`kenforma.part.Part.bbox_si` (X/Y/Z sizes and min/max, in the
document's length unit). That box follows the document axes, not the
oriented minimum box of the solid; the Part button tooltip and the
size/limit labels say so. Copy places exactly the canonical plain
text of those rows — no HTML, padding, or ellipsis. Size X/Y/Z live in a
left-anchored compact group whose width does not follow long min/max
strings; the full AABB corners sit in a second overflow group. Numeric
values stay right-aligned in tabular digits within each group. Wide
min/max coordinates stay on one line and scroll horizontally at a
narrow dock width; they do not wrap signs or units, and they do not
force the host wider or push the size rows off-screen at scroll zero.
The readout is a preview of the currently evaluated geometry:
it does not write the part, push document undo, or persist a
bounding-box feature.
A rerun through :meth:`MeasureTool.bind_part` refreshes the Part
readout when that is what is showing. An empty or unusable box is a
status notice, not a crash.

The toolbar, the View menu, and the viewport click that should call
:meth:`MeasureTool.pick` are not connected here. Those files are owned
by other open changes. :meth:`MeasureTool.bind_part` is the call that
lands once they merge. It keeps the picks that still resolve on the
new part and measures them again. A name that raises
``unknown_entity`` is dropped, and the status names it. Binding the
part already bound changes nothing. A pick on a different assembly
instance is refused (:data:`OTHER_INSTANCE`) and does not rebind.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Sequence

from kenforma.geometry.edge import NamedEdge
from kenforma.geometry.measure import (
    MeasureError,
    angle,
    area,
    distance,
    length,
    mass_properties,
    resolve_entity,
)
from kenforma.ui.face_inspect import inspect as inspect_face
from kenforma.ui.picking import Refusal
from kenforma.units import Q_, UnitSystem, degree, kg, meter, mm

try:
    from PyQt6.QtCore import QEvent, QRect, QSize, Qt, pyqtSignal
    from PyQt6.QtGui import (
        QColor, QFont, QFontDatabase, QGuiApplication, QKeySequence,
        QPainter, QShortcut,
    )
    from PyQt6.QtWidgets import (
        QBoxLayout, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
        QScrollArea, QScrollBar, QSizePolicy, QVBoxLayout, QWidget,
    )
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False


_SKIP_ANGLE = frozenset(('not_planar', 'not_linear', 'incompatible_pair'))


# ── Decision 5 — strings that promise a behaviour ────────────────────────────

HINT = (
    'Pick a face or an edge. A second pick adds distance and angle. '
    'Esc clears.'
)
RUN_THE_PART = 'Run the part before measuring.'
ONE_OR_TWO = 'Measure one entity, or two.'
UNNAMED_PICK = 'That pick did not name an entity.'
ALREADY_PICKED = 'That entity is already picked.'
DROPPED_ENTITY = '{name} is no longer on this part.'
OTHER_INSTANCE = (
    'Those two picks are on different instances. '
    'Measure one part at a time.'
)
NO_BOUNDS = 'This part has no bounding box to report.'
BOUNDS_UNAVAILABLE = 'Bounding box is not available for this part.'
PARTIAL_BOUNDS = 'Bounding box unavailable.'
AABB_TOOLTIP = (
    'World-axis-aligned box (AABB). Extents follow the document X, Y and Z '
    'axes, not the oriented minimum box of the solid.'
)
SIZE_X = 'Size X (world axes)'
SIZE_Y = 'Size Y (world axes)'
SIZE_Z = 'Size Z (world axes)'
MIN_WORLD = 'Min (world axes)'
MAX_WORLD = 'Max (world axes)'
_CENTRE_OF_MASS = 'Centre of mass'

# Faces tried for AABB digits. Tests prove the resolved face with
# QFontInfo / glyph metrics, not only the requested fixedPitch flag.
_TABULAR_FAMILIES = (
    'JetBrains Mono', 'Cascadia Code', 'Consolas', 'Courier New',
    'DejaVu Sans Mono', 'Noto Sans Mono', 'FreeMono', 'Monospace',
)


def _same_entity(names: Sequence[str]) -> bool:
    """True when a pair names one entity twice."""
    return len(names) == 2 and names[0] == names[1]


@dataclass(frozen=True)
class MeasureLine:
    """One readout row, still in OpenCASCADE units.

    ``dimension`` is ``length`` (mm), ``area`` (mm²), ``volume`` (mm³),
    ``angle`` (degrees), ``mass`` (kg), or ``point`` (millimetre
    coordinates in ``values``).
    """

    label: str
    value: float
    dimension: str
    values: tuple = ()


class PartMeasurer:
    """The headless measure API, as the one or two picks the panel asks.

    One face is its area. One edge is its length. Two entities are the
    minimum distance, plus the angle when both are planes or both are
    straight edges. A pair that has a distance but no angle — a bore
    and a cap — keeps the distance and omits the angle.

    ``part_lines`` is the solid: volume, surface area, centre of mass,
    and mass when the part's material (or an explicit ``density``,
    kg/m³) carries one, then the world-axis-aligned bounding box
    (X/Y/Z sizes and min/max). Mass properties need a built solid;
    the box is :meth:`kenforma.part.Part.bbox_si` and does not.
    """

    def __init__(self, part, density=None):
        self.part = part
        if density is None:
            material = getattr(part, 'material', None)
            density = getattr(material, 'density', None)
        self.density = density
        self.partial_status = ''

    def measure(self, names: Sequence[str]) -> list:
        picked = tuple(names)
        if len(picked) == 1:
            return self._one(picked[0])
        if len(picked) == 2:
            return self._pair(picked[0], picked[1])
        raise MeasureError('pick_count', ONE_OR_TWO)

    def part_lines(self) -> list:
        self.partial_status = ''
        lines = []
        mass_error = None
        try:
            props = mass_properties(self.part, density=self.density)
        except MeasureError as exc:
            mass_error = exc
        except Exception as exc:
            mass_error = MeasureError(
                'build_failed', f'The part did not build: {exc}',
            )
        else:
            lines = [
                MeasureLine('Volume', props.volume, 'volume'),
                MeasureLine('Surface area', props.surface_area, 'area'),
                MeasureLine(
                    _CENTRE_OF_MASS, 0.0, 'point',
                    tuple(props.centre_of_mass),
                ),
            ]
            if props.mass is not None:
                lines.append(MeasureLine('Mass', props.mass, 'mass'))
        try:
            lines.extend(_bound_lines(self.part))
        except MeasureError as bound_error:
            if lines:
                self.partial_status = PARTIAL_BOUNDS
                return lines
            if bound_error.code == 'no_bounds':
                raise bound_error
            if mass_error is not None:
                raise mass_error
            raise bound_error
        if not lines:
            if mass_error is not None:
                raise mass_error
            raise MeasureError('no_bounds', NO_BOUNDS)
        return lines

    def _one(self, name: str) -> list:
        entity = resolve_entity(self.part, name)
        if isinstance(entity, NamedEdge):
            return [MeasureLine('Length', length(self.part, name), 'length')]
        return [MeasureLine('Area', area(self.part, name), 'area')]

    def _pair(self, first: str, second: str) -> list:
        span = distance(self.part, first, second)
        lines = [MeasureLine('Distance', span.value, 'length')]
        try:
            degrees = angle(self.part, first, second)
        except MeasureError as exc:
            if exc.code not in _SKIP_ANGLE:
                raise
            return lines
        lines.append(MeasureLine('Angle', degrees, 'angle'))
        return lines


class NeedsRun:
    """The panel's measurer until a run has produced a part."""

    def measure(self, names: Sequence[str]) -> list:
        raise MeasureError('no_part', RUN_THE_PART)


def format_readout(lines: Sequence[MeasureLine], units: UnitSystem) -> str:
    """The lines, in ``units``, one per row.

    Three decimal places when the magnitude is at least 0.1. Below
    that, three significant figures, still in the document's unit.
    An exact zero stays three decimal places.
    """
    return '\n'.join(_format_line(line, units) for line in lines)


# A centred block's centre of mass comes back a few times 1e-17 mm.
# Anything smaller than this, in millimetres, is zero. The cut is
# applied before unit conversion, and the replacement is a real +0,
# so the readout is ``0.000`` rather than ``-0.000`` or ``1e-17``.
_LENGTH_NOISE_MM = 1e-7


def _snap_mm(value: float) -> float:
    """A length component below 1e-7 mm, as zero."""
    if not math.isfinite(value):
        return value
    if abs(value) < _LENGTH_NOISE_MM:
        return 0.0
    return value


def _world_aabb_mm(part):
    """World-axis AABB in millimetres, or a :class:`MeasureError`.

    ``Part.bbox_si`` is metres. The rest of this module speaks
    millimetres, then :func:`format_readout` converts to the document
    unit. A missing, non-finite, or zero-extent box is an error, not a
    row of NaNs. Per-axis min/max so an inverted pair still reads as
    an AABB.
    """
    method = getattr(part, 'bbox_si', None)
    if not callable(method):
        raise MeasureError('bounds_unavailable', BOUNDS_UNAVAILABLE)
    try:
        box = method()
    except MeasureError:
        raise
    except Exception as exc:
        raise MeasureError(
            'bounds_unavailable', BOUNDS_UNAVAILABLE,
        ) from exc
    if box is None:
        raise MeasureError('bounds_unavailable', BOUNDS_UNAVAILABLE)
    try:
        lo_si, hi_si = box
        lo_raw = tuple(float(v) for v in lo_si)
        hi_raw = tuple(float(v) for v in hi_si)
    except (TypeError, ValueError) as exc:
        raise MeasureError(
            'bounds_unavailable', BOUNDS_UNAVAILABLE,
        ) from exc
    if len(lo_raw) != 3 or len(hi_raw) != 3:
        raise MeasureError('bounds_unavailable', BOUNDS_UNAVAILABLE)
    if not all(math.isfinite(v) for v in lo_raw + hi_raw):
        raise MeasureError('bounds_unavailable', BOUNDS_UNAVAILABLE)
    lo = []
    hi = []
    for i in range(3):
        a = float(Q_(lo_raw[i], meter).to(mm).magnitude)
        b = float(Q_(hi_raw[i], meter).to(mm).magnitude)
        lo.append(min(a, b))
        hi.append(max(a, b))
    lo_mm = (lo[0], lo[1], lo[2])
    hi_mm = (hi[0], hi[1], hi[2])
    sizes = tuple(hi_mm[i] - lo_mm[i] for i in range(3))
    if all(size <= _LENGTH_NOISE_MM for size in sizes):
        raise MeasureError('no_bounds', NO_BOUNDS)
    return lo_mm, hi_mm


def _bound_lines(part) -> list:
    """World-axis size and min/max rows for ``part``."""
    lo, hi = _world_aabb_mm(part)
    sizes = (hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2])
    return [
        MeasureLine(SIZE_X, sizes[0], 'length'),
        MeasureLine(SIZE_Y, sizes[1], 'length'),
        MeasureLine(SIZE_Z, sizes[2], 'length'),
        MeasureLine(MIN_WORLD, 0.0, 'point', lo),
        MeasureLine(MAX_WORLD, 0.0, 'point', hi),
    ]


def _format_line(line: MeasureLine, units: UnitSystem) -> str:
    if line.dimension == 'point':
        converted = [
            _convert(_snap_mm(value), 'length', units)
            for value in line.values
        ]
        text = ', '.join(
            _format_magnitude(magnitude) for magnitude, _symbol in converted
        )
        symbol = converted[0][1] if converted else ''
        return f'{line.label}: {text} {symbol}'.rstrip()
    value = line.value
    if line.dimension == 'length':
        value = _snap_mm(value)
    return f'{line.label}: {_number(value, line.dimension, units)}'


def _number(value: float, dimension: str, units: UnitSystem) -> str:
    magnitude, symbol = _convert(value, dimension, units)
    return f'{_format_magnitude(magnitude)} {symbol}'


def _format_magnitude(magnitude: float) -> str:
    """Three decimals at and above 0.1, else three significant figures.

    ``|magnitude| >= 0.1`` still has three significant figures in three
    decimal places (``0.100``, ``12.000``). Below that, three decimals
    drop figures: ``0.012`` is a 12 mm edge with only two, and ``0.001``
    is a 0.0012 m² face printed 17% low. An exact zero stays ``0.000``.
    """
    if not math.isfinite(magnitude):
        return f'{magnitude:.3f}'
    if magnitude == 0.0 or abs(magnitude) >= 0.1:
        return f'{magnitude:.3f}'
    order = math.floor(math.log10(abs(magnitude)))
    decimals = 2 - order
    if decimals < 0 or decimals > 12:
        return f'{magnitude:.3e}'
    text = f'{magnitude:.{decimals}f}'
    if float(text) == 0.0:
        return f'{magnitude:.3e}'
    return text


def dropped_entity(name: str) -> str:
    """Status when a rerun no longer has ``name``."""
    return DROPPED_ENTITY.format(name=name)


def _dropped_status(names: Sequence[str]) -> str:
    return ' '.join(dropped_entity(name) for name in names)


# 2 px solid ring just outside the readout scroll, in the panel margins.
# A QFrame border would shrink the viewport and clip Size X/Y/Z at 240 px.
_MEASURE_FOCUS_RING_PX = 2


def _measure_overflow_colors(theme=None) -> dict:
    """Thumb/track/focus tokens for the Measure scroll area only.

    Track is the app gutter (``gradient_bottom``). The inherited thumb
    ``grid_minor`` on that gutter is below 3:1 on both palettes (UXC
    review of #3851: A ``#1A2C4A`` on ``#081022`` is 1.36:1; B
    ``#45193C`` on ``#2C001E`` is below 3:1). ``grid_major`` is already
    the chrome line with ≥3:1 on both gradient ends; hover/pressed mix
    toward ``panel_text``. Focus uses ``accent`` against ``panels``.
    """
    from kenforma.ui.theme import current_theme, mix_hex
    t = theme or current_theme()
    return {
        'track': t.gradient_bottom,
        'thumb': t.grid_major,
        'thumb_hover': mix_hex(t.grid_major, t.panel_text, 0.40),
        'thumb_pressed': mix_hex(t.grid_major, t.panel_text, 0.22),
        'thumb_disabled': mix_hex(t.grid_major, t.gradient_bottom, 0.55),
        'focus': t.accent,
        'adjacent': t.panels,
    }


def _measure_readout_scroll_qss(theme=None) -> str:
    """Local QSS for Measure overflow bars. Does not rewrite app QScrollBar."""
    colors = _measure_overflow_colors(theme)
    track = colors['track']
    thumb = colors['thumb']
    thumb_hover = colors['thumb_hover']
    thumb_pressed = colors['thumb_pressed']
    thumb_disabled = colors['thumb_disabled']
    return f'''
QScrollArea#measureReadoutScroll {{
    background: transparent;
    border: none;
}}
QScrollBar#measureReadoutVBar:vertical {{
    background-color: {track};
    width: 10px;
    border-radius: 5px;
}}
QScrollBar#measureReadoutVBar::handle:vertical {{
    background-color: {thumb};
    border-radius: 5px;
    min-height: 20px;
}}
QScrollBar#measureReadoutVBar::handle:vertical:hover {{
    background-color: {thumb_hover};
}}
QScrollBar#measureReadoutVBar::handle:vertical:pressed {{
    background-color: {thumb_pressed};
}}
QScrollBar#measureReadoutVBar::handle:vertical:disabled {{
    background-color: {thumb_disabled};
}}
QScrollBar#measureReadoutVBar::add-line:vertical,
QScrollBar#measureReadoutVBar::sub-line:vertical {{
    height: 0px;
}}
QScrollBar#measureReadoutVBar::add-page:vertical,
QScrollBar#measureReadoutVBar::sub-page:vertical {{
    background: {track};
    border: none;
}}
QScrollBar#measureReadoutHBar:horizontal {{
    background-color: {track};
    height: 10px;
    border-radius: 5px;
}}
QScrollBar#measureReadoutHBar::handle:horizontal {{
    background-color: {thumb};
    border-radius: 5px;
    min-width: 20px;
}}
QScrollBar#measureReadoutHBar::handle:horizontal:hover {{
    background-color: {thumb_hover};
}}
QScrollBar#measureReadoutHBar::handle:horizontal:pressed {{
    background-color: {thumb_pressed};
}}
QScrollBar#measureReadoutHBar::handle:horizontal:disabled {{
    background-color: {thumb_disabled};
}}
QScrollBar#measureReadoutHBar::add-line:horizontal,
QScrollBar#measureReadoutHBar::sub-line:horizontal {{
    width: 0px;
}}
QScrollBar#measureReadoutHBar::add-page:horizontal,
QScrollBar#measureReadoutHBar::sub-page:horizontal {{
    background: {track};
    border: none;
}}
QScrollBar#measureReadoutVBar:disabled,
QScrollBar#measureReadoutHBar:disabled {{
    background-color: {track};
}}
'''.strip()


def _convert(value: float, dimension: str, units: UnitSystem):
    if dimension == 'length':
        quantity = Q_(value, mm).to(units.length)
    elif dimension == 'area':
        quantity = Q_(value, mm ** 2).to(units.length ** 2)
    elif dimension == 'volume':
        quantity = Q_(value, mm ** 3).to(units.length ** 3)
    elif dimension == 'angle':
        quantity = Q_(value, degree).to(units.angle)
    elif dimension == 'mass':
        quantity = Q_(value, kg).to(units.mass)
    else:
        raise MeasureError(
            'bad_dimension',
            f'Cannot format a {dimension!r} measurement.',
        )
    return float(quantity.magnitude), f'{quantity.units:~P}'


if _QT:
    def _measure_focus_ring_rects(scroll_geom: QRect) -> tuple:
        """Four filled strips just outside the readout scroll (parent coords)."""
        width = _MEASURE_FOCUS_RING_PX
        g = scroll_geom
        return (
            QRect(g.x() - width, g.y() - width, g.width() + 2 * width, width),
            QRect(g.x() - width, g.y() + g.height(), g.width() + 2 * width, width),
            QRect(g.x() - width, g.y(), width, g.height()),
            QRect(g.x() + g.width(), g.y(), width, g.height()),
        )

    def _tabular_font(base):
        """Fixed-pitch digits so AABB values share one numeric column.

        Picks a family that is actually installed, then the system
        fixed font, so ``QFontInfo`` can resolve a real mono face.
        """
        font = QFont(base)
        font.setStyleHint(
            QFont.StyleHint.TypeWriter, QFont.StyleStrategy.PreferMatch)
        font.setFixedPitch(True)
        families = QFontDatabase.families()
        chosen = ''
        for family in _TABULAR_FAMILIES:
            if family in families:
                chosen = family
                break
        if not chosen:
            chosen = QFontDatabase.systemFont(
                QFontDatabase.SystemFont.FixedFont,
            ).family()
        if chosen:
            font.setFamily(chosen)
        return font

    def _split_formatted_row(line: str) -> tuple[str, str]:
        """Label and value from one ``format_readout`` line. No re-rounding."""
        label, sep, value = line.partition(': ')
        if not sep:
            return line, ''
        return f'{label}:', value

    def _overflow_row(label: str, value: str) -> bool:
        """True for full-coordinate rows that may be wider than the dock."""
        head = label[:-1] if label.endswith(':') else label
        if head in (MIN_WORLD, MAX_WORLD, _CENTRE_OF_MASS):
            return True
        return value.count(',') >= 2

    def _clear_grid(grid) -> None:
        while grid.count():
            item = grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    class _MeasureReadout(QWidget):
        """Compact size group plus overflow coordinates; ``text()`` is canonical."""

        def __init__(self, parent=None):
            super().__init__(parent)
            self.setObjectName('measureReadout')
            self._text = ''
            self._tip = ''
            self._interaction = Qt.TextInteractionFlag.NoTextInteraction
            root = QVBoxLayout(self)
            root.setContentsMargins(0, 0, 0, 0)
            root.setSpacing(8)
            root.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

            compact = QWidget()
            compact.setObjectName('measureReadoutCompact')
            compact.setSizePolicy(
                QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Minimum)
            compact_layout = QVBoxLayout(compact)
            compact_layout.setContentsMargins(0, 0, 0, 0)
            compact_layout.setSpacing(2)

            coords = QWidget()
            coords.setObjectName('measureReadoutCoordinates')
            coords.setSizePolicy(
                QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Maximum)
            coord_grid = QGridLayout(coords)
            coord_grid.setContentsMargins(0, 0, 0, 0)
            coord_grid.setHorizontalSpacing(12)
            coord_grid.setVerticalSpacing(2)
            coord_grid.setColumnStretch(0, 0)
            coord_grid.setColumnStretch(1, 1)

            root.addWidget(compact, 0, Qt.AlignmentFlag.AlignLeft)
            root.addWidget(coords, 0, Qt.AlignmentFlag.AlignLeft)
            root.addStretch(1)
            self._compact_host = compact
            self._coord_host = coords
            self._compact_layout = compact_layout
            self._coord_grid = coord_grid
            self._names: list = []
            self._values: list = []
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.setSizePolicy(
                QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Minimum)

        def text(self) -> str:
            return self._text

        def setText(self, text: str) -> None:
            self._text = text if isinstance(text, str) else ''
            self._rebuild()

        def setToolTip(self, tip: str) -> None:
            self._tip = tip or ''
            super().setToolTip(self._tip)
            self._apply_tips()

        def setTextInteractionFlags(self, flags) -> None:
            self._interaction = flags
            for value in self._values:
                value.setTextInteractionFlags(flags)

        def setWordWrap(self, wrap: bool) -> None:
            del wrap

        def setAlignment(self, alignment) -> None:
            del alignment

        def set_compact_bound(self, width: int) -> None:
            """Cap the compact group at the visible viewport width."""
            if width <= 0:
                return
            bound = max(80, int(width))
            if self._compact_host.maximumWidth() != bound:
                self._compact_host.setMaximumWidth(bound)
            self._apply_compact_direction()
            self._compact_host.updateGeometry()
            self.updateGeometry()

        def _apply_tips(self) -> None:
            for widget in (*self._names, *self._values):
                widget.setToolTip(self._tip)

        def _clear_rows(self) -> None:
            _clear_grid(self._compact_layout)
            _clear_grid(self._coord_grid)
            self._names = []
            self._values = []

        def _apply_compact_direction(self) -> None:
            bound = self._compact_host.maximumWidth()
            for i in range(self._compact_layout.count()):
                item = self._compact_layout.itemAt(i)
                row = item.widget() if item is not None else None
                if row is None:
                    continue
                box = row.layout()
                if not isinstance(box, QBoxLayout):
                    continue
                name = row.findChild(QLabel, 'measureReadoutName')
                amount = row.findChild(QLabel, 'measureReadoutValue')
                if name is None or amount is None:
                    continue
                needed = (
                    name.sizeHint().width()
                    + box.spacing()
                    + amount.sizeHint().width()
                )
                if bound > 0 and needed > bound:
                    box.setDirection(QBoxLayout.Direction.TopToBottom)
                    if box.count() >= 2:
                        box.setStretch(1, 0)
                else:
                    box.setDirection(QBoxLayout.Direction.LeftToRight)
                    if box.count() >= 2:
                        box.setStretch(1, 1)

        def _make_pair(self, label: str, value: str):
            font = _tabular_font(self.font())
            selectable = Qt.TextInteractionFlag.TextSelectableByMouse
            name = QLabel(label)
            name.setObjectName('measureReadoutName')
            name.setWordWrap(False)
            name.setTextFormat(Qt.TextFormat.PlainText)
            name.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            name.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            name.setSizePolicy(
                QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            name.setMinimumHeight(max(name.sizeHint().height(), 16))
            amount = QLabel(value)
            amount.setObjectName('measureReadoutValue')
            amount.setWordWrap(False)
            amount.setTextFormat(Qt.TextFormat.PlainText)
            amount.setAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            amount.setFont(font)
            amount.setTextInteractionFlags(self._interaction)
            amount.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            amount.setSizePolicy(
                QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            amount.setMinimumHeight(max(amount.sizeHint().height(), 16))
            if self._interaction & selectable:
                amount.setCursor(Qt.CursorShape.IBeamCursor)
            self._names.append(name)
            self._values.append(amount)
            return name, amount

        def _sync_compact_from_scroll(self) -> None:
            viewport = self.parentWidget()
            if viewport is None:
                return
            scroll = viewport.parentWidget()
            if isinstance(scroll, QScrollArea):
                self.set_compact_bound(viewport.width())

        def _rebuild(self) -> None:
            self._clear_rows()
            lines = [line for line in self._text.split('\n') if line]
            compact_rows = []
            coord_rows = []
            for line in lines:
                label, value = _split_formatted_row(line)
                if _overflow_row(label, value):
                    coord_rows.append((label, value))
                else:
                    compact_rows.append((label, value))
            for label, value in compact_rows:
                name, amount = self._make_pair(label, value)
                row = QWidget()
                row.setObjectName('measureReadoutCompactRow')
                box = QBoxLayout(QBoxLayout.Direction.LeftToRight, row)
                box.setContentsMargins(0, 0, 0, 0)
                box.setSpacing(8)
                box.addWidget(name, 0, Qt.AlignmentFlag.AlignVCenter)
                box.addStretch(1)
                box.addWidget(
                    amount, 0,
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
                self._compact_layout.addWidget(row)
            for row, (label, value) in enumerate(coord_rows):
                name, amount = self._make_pair(label, value)
                self._coord_grid.addWidget(name, row, 0)
                self._coord_grid.addWidget(amount, row, 1)
            self._compact_host.setVisible(bool(compact_rows))
            self._coord_host.setVisible(bool(coord_rows))
            self._apply_tips()
            self._sync_compact_from_scroll()
            self.updateGeometry()

    class _ReadoutScroll(QScrollArea):
        """Clip wide AABB rows instead of growing the host dock."""

        def __init__(self, parent=None):
            super().__init__(parent)
            self._overflow_chrome_guard = False
            self.setObjectName('measureReadoutScroll')
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self.viewport().setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self.viewport().installEventFilter(self)
            self._name_overflow_bars()
            self._apply_overflow_chrome()

        def sizeHint(self):
            return QSize(240, 120)

        def minimumSizeHint(self):
            return QSize(80, 48)

        def resizeEvent(self, event):  # noqa: N802 — Qt override
            super().resizeEvent(event)
            self._name_overflow_bars()
            self._sync_compact_bound()

        def changeEvent(self, event):  # noqa: N802 — Qt override
            super().changeEvent(event)
            if event.type() == QEvent.Type.StyleChange:
                self._apply_overflow_chrome()
                self._notify_focus_chrome()

        def focusInEvent(self, event):  # noqa: N802 — Qt override
            super().focusInEvent(event)
            self._notify_focus_chrome()

        def focusOutEvent(self, event):  # noqa: N802 — Qt override
            super().focusOutEvent(event)
            self._notify_focus_chrome()

        def setVerticalScrollBar(self, bar):  # noqa: N802 — Qt override
            super().setVerticalScrollBar(bar)
            self._name_overflow_bars()

        def setHorizontalScrollBar(self, bar):  # noqa: N802 — Qt override
            super().setHorizontalScrollBar(bar)
            self._name_overflow_bars()

        def _watch_overflow_bar_hosts(self) -> None:
            """Qt parents the bars under qt_scrollarea_*container widgets."""
            for bar in (self.verticalScrollBar(), self.horizontalScrollBar()):
                host = bar.parentWidget()
                if host is not None and host is not self:
                    host.installEventFilter(self)

        def _name_overflow_bars(self) -> None:
            """Keep IDs on this area's own bars if Qt replaces either widget."""
            vbar = self.verticalScrollBar()
            hbar = self.horizontalScrollBar()
            if vbar.objectName() != 'measureReadoutVBar':
                vbar.setObjectName('measureReadoutVBar')
            if hbar.objectName() != 'measureReadoutHBar':
                hbar.setObjectName('measureReadoutHBar')
            self._watch_overflow_bar_hosts()

        def _apply_overflow_chrome(self) -> None:
            if self._overflow_chrome_guard:
                return
            self._name_overflow_bars()
            qss = _measure_readout_scroll_qss()
            if self.styleSheet() == qss:
                return
            self._overflow_chrome_guard = True
            try:
                self.setStyleSheet(qss)
            finally:
                self._overflow_chrome_guard = False
                self._name_overflow_bars()

        def _notify_focus_chrome(self) -> None:
            parent = self.parentWidget()
            if parent is not None:
                parent.update()
            self.update()

        def _sync_compact_bound(self) -> None:
            widget = self.widget()
            bound = getattr(widget, 'set_compact_bound', None)
            if callable(bound):
                bound(self.viewport().width())

        def eventFilter(self, obj, event):
            if event.type() == QEvent.Type.ChildAdded:
                child = event.child() if hasattr(event, 'child') else None
                if isinstance(child, QScrollBar):
                    self._name_overflow_bars()
            if obj is self.viewport():
                kind = event.type()
                if kind == QEvent.Type.KeyPress:
                    if self._handle_scroll_key(event):
                        return True
                elif kind in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
                    self._notify_focus_chrome()
            return super().eventFilter(obj, event)

        def keyPressEvent(self, event):  # noqa: N802 — Qt override
            if self._handle_scroll_key(event):
                return
            super().keyPressEvent(event)

        def _handle_scroll_key(self, event) -> bool:
            key = event.key()
            hbar = self.horizontalScrollBar()
            vbar = self.verticalScrollBar()
            h_step = max(int(hbar.singleStep()), 16)
            v_step = max(int(vbar.singleStep()), 16)
            page_v = max(int(vbar.pageStep()), v_step)
            if key == Qt.Key.Key_Left:
                hbar.setValue(hbar.value() - h_step)
            elif key == Qt.Key.Key_Right:
                hbar.setValue(hbar.value() + h_step)
            elif key == Qt.Key.Key_Up:
                vbar.setValue(vbar.value() - v_step)
            elif key == Qt.Key.Key_Down:
                vbar.setValue(vbar.value() + v_step)
            elif key == Qt.Key.Key_PageUp:
                vbar.setValue(vbar.value() - page_v)
            elif key == Qt.Key.Key_PageDown:
                vbar.setValue(vbar.value() + page_v)
            elif key == Qt.Key.Key_Home:
                hbar.setValue(hbar.minimum())
            elif key == Qt.Key.Key_End:
                hbar.setValue(hbar.maximum())
            else:
                return False
            event.accept()
            return True


class MeasureTool(QWidget if _QT else object):
    """Panel and controller for one pick, then an optional second.

    ``measurer.measure(names)`` returns :class:`MeasureLine` rows.
    :class:`PartMeasurer` is the one backed by the part. A test passes
    a fake. ``units`` is the document's :class:`~kenforma.units.UnitSystem`.
    """

    if _QT:
        readout_changed = pyqtSignal(str)

    def __init__(self, measurer=None, *, units=None, parent=None):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 is required for the measure tool')
        super().__init__(parent)
        self.setObjectName('measureTool')
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._measurer = measurer if measurer is not None else NeedsRun()
        self._units = units if units is not None else UnitSystem('mm', 'degree')
        self._names: list = []
        self._instance: Optional[str] = None
        self._showing_part = False
        self._readout_text = ''
        self._status_text = ''
        self._build()
        escape = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        escape.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        escape.activated.connect(self.clear)
        self._render()

    def _build(self) -> None:
        self.setMinimumWidth(240)
        self.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        self._hint = QLabel(HINT)
        self._hint.setWordWrap(True)
        self._hint.setObjectName('measureHint')
        layout.addWidget(self._hint)

        self.readout_label = _MeasureReadout()
        self.readout_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        self._readout_scroll = _ReadoutScroll()
        self._readout_scroll.setObjectName('measureReadoutScroll')
        self._readout_scroll.setWidget(self.readout_label)
        self._readout_scroll.setWidgetResizable(True)
        self._readout_scroll.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self._readout_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._readout_scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._readout_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._readout_scroll.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._readout_scroll.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout.addWidget(self._readout_scroll, 1)
        self._readout_scroll._sync_compact_bound()

        self._status = QLabel('')
        self._status.setObjectName('measureStatus')
        # A refusal quotes a pick (Pad<b>1.top is no longer on this
        # part.); plain text keeps <b> from being read as a tag.
        self._status.setTextFormat(Qt.TextFormat.PlainText)
        self._status.setWordWrap(True)
        self._status.hide()
        layout.addWidget(self._status)

        buttons = QHBoxLayout()
        self.copy_button = QPushButton('Copy')
        self.copy_button.setObjectName('measureCopy')
        self.copy_button.clicked.connect(self.copy)
        buttons.addWidget(self.copy_button)
        self.part_button = QPushButton('Part')
        self.part_button.setObjectName('measurePart')
        self.part_button.setToolTip(AABB_TOOLTIP)
        self.part_button.clicked.connect(self.show_part)
        self.part_button.setVisible(
            callable(getattr(self._measurer, 'part_lines', None)))
        buttons.addWidget(self.part_button)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        QWidget.setTabOrder(self._readout_scroll, self.copy_button)
        QWidget.setTabOrder(self.copy_button, self.part_button)

    def changeEvent(self, event):  # noqa: N802 — Qt override
        super().changeEvent(event)
        if event.type() != QEvent.Type.StyleChange:
            return
        scroll = getattr(self, '_readout_scroll', None)
        apply = getattr(scroll, '_apply_overflow_chrome', None)
        if callable(apply):
            apply()
        self.update()

    def paintEvent(self, event):  # noqa: N802 — Qt override
        super().paintEvent(event)
        scroll = getattr(self, '_readout_scroll', None)
        if scroll is None:
            return
        if not (scroll.hasFocus() or scroll.viewport().hasFocus()):
            return
        from kenforma.ui.theme import current_theme
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(current_theme().accent))
        for strip in _measure_focus_ring_rects(scroll.geometry()):
            painter.drawRect(strip)

    @property
    def readout(self) -> str:
        """The measurement text Copy places on the clipboard."""
        return self._readout_text

    @property
    def picks(self) -> tuple:
        return tuple(self._names)

    def bind_part(self, part, *, instance: Optional[str] = None) -> bool:
        """Measure ``part``, keeping picks that still resolve.

        A rerun passes the new part and the same instance. The pick
        names stay, they are measured again, and a name that raises
        ``unknown_entity`` is the only one dropped. The status then
        names that entity. Units on the part are adopted even when the
        object is the same. A Part readout on that same object is
        measured again, so an in-place edit or a units change does not
        go stale. Picks on the same object with unchanged units are
        not remeasured.

        A different assembly instance, while picks are already held,
        is refused. The part already bound stays, and the status is
        :data:`OTHER_INSTANCE`. Returns False in that case.

        Switching measurer *kind* (for example back to :class:`NeedsRun`)
        still goes through :meth:`set_measurer`, which clears.
        """
        if self._refuse_other_instance(instance):
            return False
        current = getattr(self._measurer, 'part', None)
        units = getattr(part, 'units', None)
        units_changed = False
        if units is not None:
            units_changed = units != self._units
            self._units = units
        same = current is part
        self._measurer = PartMeasurer(part)
        if instance:
            self._instance = instance.strip() or self._instance
        self.part_button.setVisible(
            callable(getattr(self._measurer, 'part_lines', None)))
        if same and not self._showing_part and not units_changed:
            return True
        self._remeasure_kept_picks()
        return True

    def set_measurer(self, measurer, units: Optional[UnitSystem] = None) -> None:
        """Replace the measurer and drop the picks.

        A kind change (a real part back to :class:`NeedsRun`, or a test
        fake) has no names to remeasure. A rerun uses :meth:`bind_part`,
        which keeps them.
        """
        self._measurer = measurer
        if units is not None:
            self._units = units
        self.part_button.setVisible(
            callable(getattr(measurer, 'part_lines', None)))
        self.clear()

    def pick(self, first, second=None) -> str:
        """Take one entity, or a pair.

        A second call adds the other entity. The same entity again is
        ignored: the picks and the readout stay, and the status says
        it is already picked, so a face is never measured against
        itself. A third distinct pick starts over with that entity
        alone. A second instance is refused (:data:`OTHER_INSTANCE`):
        the picks stay and the part already bound is not replaced.
        ``first`` may be a name or a viewport pick; a face pick
        goes through :func:`kenforma.ui.face_inspect.inspect`.
        """
        incoming = (first,) if second is None else (first, second)
        instances = [
            item for item in (self._payload_instance(payload) for payload in incoming)
            if item
        ]
        if len(set(instances)) > 1 or (
            instances and self._refuse_other_instance(instances[0])
        ):
            self._status_text = OTHER_INSTANCE
            self._render()
            return self.readout
        names = []
        for payload in incoming:
            name = self._entity_name(payload)
            if name is None:
                self._render()
                return self.readout
            names.append(name)
        if _same_entity(names) or (
            second is None
            and len(self._names) == 1
            and names[0] == self._names[0]
        ):
            self._status_text = ALREADY_PICKED
            self._render()
            return self.readout
        if second is None:
            if len(self._names) == 1:
                self._names = [self._names[0], names[0]]
            else:
                self._names = [names[0]]
        else:
            self._names = list(names)
        if instances:
            self._instance = instances[0]
        self._showing_part = False
        self._refresh()
        return self.readout

    def clear(self) -> None:
        """Drop the picks and the readout. Esc does this."""
        self._names = []
        self._instance = None
        self._showing_part = False
        self._readout_text = ''
        self._status_text = ''
        self._render()

    def copy(self) -> None:
        """Put the readout on the clipboard."""
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self._readout_text)

    def show_part(self) -> None:
        """Replace the picks with the solid's mass properties and AABB."""
        report = getattr(self._measurer, 'part_lines', None)
        if not callable(report):
            return
        self._names = []
        self._instance = None
        self._showing_part = True
        try:
            lines = list(report())
        except MeasureError as exc:
            self._readout_text = ''
            self._status_text = str(exc)
        except Exception as exc:
            self._readout_text = ''
            self._status_text = str(exc) or BOUNDS_UNAVAILABLE
        else:
            self._readout_text = format_readout(lines, self._units)
            self._status_text = getattr(
                self._measurer, 'partial_status', '',
            ) or ''
        self._render()

    def keyPressEvent(self, event):  # noqa: N802 — Qt override
        if event.key() == Qt.Key.Key_Escape:
            self.clear()
            event.accept()
            return
        super().keyPressEvent(event)

    def _refuse_other_instance(self, instance: Optional[str]) -> bool:
        """True when ``instance`` must not be measured against the picks.

        The picks, the readout, and the part already bound stay. The
        status is :data:`OTHER_INSTANCE`.
        """
        incoming = (instance or '').strip()
        if not incoming or not self._names:
            return False
        held = (self._instance or '').strip()
        if not held or incoming == held:
            return False
        self._status_text = OTHER_INSTANCE
        self._render()
        return True

    @staticmethod
    def _payload_instance(payload) -> Optional[str]:
        if isinstance(payload, str):
            return None
        if isinstance(payload, dict):
            raw = payload.get('instance', payload.get('instance_name'))
        else:
            raw = getattr(payload, 'instance_name', None)
            if raw is None:
                raw = getattr(payload, 'instance', None)
        if not isinstance(raw, str):
            return None
        text = raw.strip()
        return text or None

    def _remeasure_kept_picks(self) -> None:
        """Measure the current names on the part just bound.

        Names that raise ``unknown_entity`` are dropped. Any other
        failure keeps the name and shows that error. A Part readout
        with no picks is measured again so a rerun refreshes the box.
        """
        if not self._names:
            if self._showing_part:
                self.show_part()
                return
            self._readout_text = ''
            self._status_text = ''
            self._render()
            return
        part = getattr(self._measurer, 'part', None)
        kept = []
        dropped = []
        for name in self._names:
            try:
                resolve_entity(part, name)
            except MeasureError as exc:
                if exc.code == 'unknown_entity':
                    dropped.append(name)
                    continue
                self._readout_text = ''
                self._status_text = str(exc)
                self._render()
                return
            kept.append(name)
        self._names = kept
        if not kept:
            self._instance = None
            self._readout_text = ''
            self._status_text = _dropped_status(dropped)
            self._render()
            return
        try:
            lines = list(self._measurer.measure(tuple(kept)))
        except MeasureError as exc:
            self._readout_text = ''
            self._status_text = (
                _dropped_status(dropped) if dropped else str(exc)
            )
        else:
            self._readout_text = format_readout(lines, self._units)
            self._status_text = _dropped_status(dropped) if dropped else ''
        self._render()

    def _entity_name(self, payload):
        if isinstance(payload, str):
            text = payload.strip()
            if not text:
                self._status_text = UNNAMED_PICK
                return None
            self._status_text = ''
            return text
        identifier = getattr(payload, 'identifier', None)
        if isinstance(identifier, str) and '.edge_' in identifier:
            self._status_text = ''
            return identifier
        report = inspect_face(payload)
        if isinstance(report, Refusal):
            self._status_text = str(report)
            return None
        self._status_text = ''
        return report.identifier

    def _refresh(self) -> None:
        try:
            lines = list(self._measurer.measure(tuple(self._names)))
        except MeasureError as exc:
            self._readout_text = ''
            self._status_text = str(exc)
        else:
            self._readout_text = format_readout(lines, self._units)
            self._status_text = ''
        self._render()

    def _render(self) -> None:
        self.readout_label.setText(self._readout_text)
        self.readout_label.setToolTip(
            AABB_TOOLTIP if self._showing_part and self._readout_text else '',
        )
        if not self._readout_text:
            self._readout_scroll.horizontalScrollBar().setValue(0)
            self._readout_scroll.verticalScrollBar().setValue(0)
        self.copy_button.setEnabled(bool(self._readout_text))
        if self._status_text:
            self._status.setText(self._status_text)
            self._status.show()
        else:
            self._status.clear()
            self._status.hide()
        self.readout_changed.emit(self._readout_text)
