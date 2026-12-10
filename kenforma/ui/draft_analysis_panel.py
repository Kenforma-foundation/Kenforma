"""
kenforma.ui.draft_analysis_panel
================================
DraftAnalysisPanel — View ▸ Draft Analysis.

A checkable View-menu row opens this dock. It runs
``Part.draft_analysis`` (read-only) and arms
``compiler.draft_overlay`` with the report. Unchecking clears the
overlay. Nothing is written to the part file or QSettings.

Pull is ``+X`` / ``-X`` / ``+Y`` / ``-Y`` / ``+Z`` / ``-Z``, or a
planar face's outward normal, or a cylindrical face's axis. A
picked face is stored by identifier and re-derived on rebuild so
the vector cannot go stale. Angle defaults to ``1 * deg``.

The legend shows the five class colours from
``kenforma.analysis.draft`` and the per-class face counts. A mode
selector switches the same dock to curvature (mean / gaussian /
max / min) with an Okabe–Ito min/max ramp in 1/mm.

Signals
-------
settings_changed()  Pull or angle changed. The window re-runs analysis.
pick_requested()    The user armed or toggled off "Pick face or axis".
pick_cancelled()    Combo change (or a second Pick press) drops pick mode.
"""

from __future__ import annotations

import logging
from typing import Optional

from kenforma.analysis.curvature import (
    KIND_GAUSSIAN,
    KIND_LABEL_GAUSSIAN,
    KIND_LABEL_MAX,
    KIND_LABEL_MEAN,
    KIND_LABEL_MIN,
    KIND_MAX,
    KIND_MEAN,
    KIND_MIN,
    CurvatureReport,
    display_scale,
    display_unit,
    kind_label,
)
from kenforma.analysis.draft import (
    COLOR_NEGATIVE,
    COLOR_POSITIVE,
    COLOR_REQUIRES_DRAFT,
    COLOR_STRADDLE,
    COLOR_UNKNOWN,
    DraftReport,
    KIND_NEGATIVE,
    KIND_POSITIVE,
    KIND_REQUIRES_DRAFT,
    KIND_STRADDLE,
    KIND_UNKNOWN,
    KINDS,
    unit_or_none,
)
from kenforma.color import Color
from kenforma.units import deg, degree

_LOG = logging.getLogger(__name__)

try:
    from PyQt6.QtWidgets import (
        QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox,
        QDoubleSpinBox, QPushButton, QFrame,
    )
    from PyQt6.QtCore import Qt, QTimer, pyqtSignal
    from PyQt6.QtGui import QColor, QPalette
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False


# ── Decision 5 — strings that promise a behaviour ────────────────────────────
#: Tests pin these with ``==`` on the quoted literal.

HEADER_IDLE = 'Draft analysis'
HEADER_ONE_FACE = 'Draft analysis  ·  1 face'
HEADER_N_FACES = 'Draft analysis  ·  {n} faces'

PICK_PROMPT = (
    'Pick a planar face or an axis for the pull direction. Esc cancels.')
PICK_CANCELLED = 'Draft analysis pick cancelled.'
PULL_FROM_FACE_MSG = 'Pull direction from {identifier}'

ACTION_TOOLTIP = (
    'Colour faces by draft against a pull direction. '
    'Read-only; nothing is written to the file.')

NEED_PART = 'Draft analysis needs a part to pick a pull direction.'
NEED_FACE = 'Pick a planar face or an axis.'
NO_PULL = (
    'Face {identifier!r} has no usable pull direction. '
    'Pick a planar face or an axis.')
ZERO_NORMAL = 'Face {identifier!r} has a zero-length normal.'
ZERO_AXIS = 'Face {identifier!r} has a zero-length axis.'
NOT_PLANE_OR_AXIS = (
    'Face {identifier!r} is not a plane or an axis. '
    'Pick a planar face or an axis.')

#: Spinbox / combo flood the GL compile; one shot after the last change.
SETTINGS_DEBOUNCE_MS = 150


# ── Catppuccin Mocha palette (matches named_face_panel.py) ────────────────────
_BG      = '#11111b'
_SURFACE = '#1e1e2e'
_MANTLE  = '#181825'
_OVERLAY = '#313244'
_TEXT    = '#cdd6f4'
_SUBTEXT = '#6c7086'

#: Legend sits on ``_SURFACE``. Counts use text ink (11.3:1). The
#: 12×12 chips and their border need ≥3:1 against that plane — Okabe
#: Unknown ``#595959`` is 2.3:1, so the chip is lifted; POS ``#0072b2``
#: already clears 3:1 and stays the overlay colour.
LEGEND_SURFACE = _SURFACE
LEGEND_COUNT_COLOR = _TEXT
LEGEND_SWATCH_BORDER = '#a6adc8'  # Catppuccin subtext0, 7.4:1
LEGEND_UNKNOWN_SWATCH = '#7f849c'  # overlay2, 4.4:1; overlay Unknown is darker
#: Mode / Kind captions on ``LEGEND_SURFACE``. overlay0 ``#6c7086``
#: is 3.36:1; subtext0 clears WCAG AA (4.5:1) for text.
CAPTION_COLOR = '#a6adc8'

DEFAULT_PULL = '+Z'
DEFAULT_ANGLE_DEG = 1.0

MODE_DRAFT = 'draft'
MODE_CURVATURE = 'curvature'
MODE_LABEL_DRAFT = 'Draft'
MODE_LABEL_CURVATURE = 'Curvature'

CURVATURE_KIND_LABELS = (
    (KIND_MEAN, KIND_LABEL_MEAN),
    (KIND_GAUSSIAN, KIND_LABEL_GAUSSIAN),
    (KIND_MAX, KIND_LABEL_MAX),
    (KIND_MIN, KIND_LABEL_MIN),
)

CURVATURE_HEADER_IDLE = 'Curvature analysis'
CURVATURE_HEADER_ONE_FACE = 'Curvature analysis  ·  1 face'
CURVATURE_HEADER_N_FACES = 'Curvature analysis  ·  {n} faces'

PULL_AXES = ('+X', '-X', '+Y', '-Y', '+Z', '-Z')

_AXIS_VEC = {
    '+X': (1.0, 0.0, 0.0),
    '-X': (-1.0, 0.0, 0.0),
    '+Y': (0.0, 1.0, 0.0),
    '-Y': (0.0, -1.0, 0.0),
    '+Z': (0.0, 0.0, 1.0),
    '-Z': (0.0, 0.0, -1.0),
}

_LEGEND = (
    (KIND_POSITIVE, 'positive', COLOR_POSITIVE),
    (KIND_NEGATIVE, 'negative', COLOR_NEGATIVE),
    (KIND_REQUIRES_DRAFT, 'requires-draft', COLOR_REQUIRES_DRAFT),
    (KIND_STRADDLE, 'straddle', COLOR_STRADDLE),
    (KIND_UNKNOWN, 'unknown', COLOR_UNKNOWN),
)

_MONO = (
    "'JetBrains Mono', 'Cascadia Code', 'Consolas', "
    "'Courier New', monospace"
)


def color_hex(rgb) -> str:
    """CSS hex for an authored sRGB class colour."""
    return Color(*rgb).to_hex()


def legend_swatch_hex(kind: str) -> str:
    """Chip fill on ``LEGEND_SURFACE``. Unknown is lifted for 3:1."""
    if kind == KIND_UNKNOWN:
        return LEGEND_UNKNOWN_SWATCH
    rgb = {
        KIND_POSITIVE: COLOR_POSITIVE,
        KIND_NEGATIVE: COLOR_NEGATIVE,
        KIND_REQUIRES_DRAFT: COLOR_REQUIRES_DRAFT,
        KIND_STRADDLE: COLOR_STRADDLE,
    }.get(kind)
    if rgb is None:
        return LEGEND_UNKNOWN_SWATCH
    return color_hex(rgb)


def log_refusal(reason) -> None:
    """Slot-boundary refusal. Logged, not swallowed."""
    _LOG.warning('Draft analysis refused: %s', reason)


def legend_counts(report: Optional[DraftReport]) -> dict:
    """Per-class face counts. Empty when ``report`` is None."""
    if report is None or not isinstance(report, DraftReport):
        return {kind: 0 for kind in KINDS}
    return {
        KIND_POSITIVE: len(report.positive),
        KIND_NEGATIVE: len(report.negative),
        KIND_REQUIRES_DRAFT: len(report.requires_draft),
        KIND_STRADDLE: len(report.straddle),
        KIND_UNKNOWN: len(report.unknown),
    }


def pull_from_face(part, identifier: str):
    """Unit pull from a planar face normal or a cylindrical face axis.

    Raises
    ------
    ValueError
        No part, empty identifier, or a face that is neither a plane
        nor a cylinder with a usable direction.
    FaceNotActiveError
        The face exists but a later feature consumed it.
    """
    from kenforma.geometry.face_frame import named_face_frame

    if part is None:
        raise ValueError(NEED_PART)
    if not identifier:
        raise ValueError(NEED_FACE)
    frame = named_face_frame(part, identifier)
    if frame is None:
        raise ValueError(NO_PULL.format(identifier=identifier))
    if frame.is_plane:
        pull = unit_or_none(frame.normal)
        if pull is None:
            raise ValueError(ZERO_NORMAL.format(identifier=identifier))
        return pull
    if frame.is_cylinder:
        pull = unit_or_none(frame.axis)
        if pull is None:
            raise ValueError(ZERO_AXIS.format(identifier=identifier))
        return pull
    raise ValueError(NOT_PLANE_OR_AXIS.format(identifier=identifier))


def header_text(report: Optional[DraftReport]) -> str:
    """Legend header. Decision 5 pins the idle / 1-face / N-faces forms."""
    if isinstance(report, CurvatureReport):
        n = len(report.faces)
        if n == 0:
            return CURVATURE_HEADER_IDLE
        if n == 1:
            return CURVATURE_HEADER_ONE_FACE
        return CURVATURE_HEADER_N_FACES.format(n=n)
    if report is None:
        return HEADER_IDLE
    n = sum(legend_counts(report).values())
    if n == 1:
        return HEADER_ONE_FACE
    return HEADER_N_FACES.format(n=n)


def curvature_legend_text(report: Optional[CurvatureReport]) -> str:
    """Min/max magnitude legend in 1/mm (1/mm² for gaussian)."""
    kind = KIND_MEAN if report is None else report.kind
    label = kind_label(kind)
    unit = display_unit(kind)
    if report is None or not report.faces:
        return f'{label}\nmin  —  {unit}\nmax  —  {unit}'
    vmin, vmax = report.span
    scale = display_scale(kind)
    return (
        f'{label}\n'
        f'min  {vmin * scale:.6g}  {unit}\n'
        f'max  {vmax * scale:.6g}  {unit}'
    )


def _axis_key_for(pull) -> Optional[str]:
    """Principal-axis label when ``pull`` is one of ±X/Y/Z."""
    if isinstance(pull, str):
        key = pull.strip()
        if key in ('X', 'Y', 'Z'):
            key = f'+{key}'
        return key if key in _AXIS_VEC else None
    unit = unit_or_none(pull)
    if unit is None:
        return None
    for key, vec in _AXIS_VEC.items():
        if (abs(unit[0] - vec[0]) <= 1e-9
                and abs(unit[1] - vec[1]) <= 1e-9
                and abs(unit[2] - vec[2]) <= 1e-9):
            return key
    return None


class DraftAnalysisPanel(QWidget if _QT else object):
    """Dockable draft-analysis controls and legend."""

    if _QT:
        settings_changed = pyqtSignal()
        pick_requested = pyqtSignal()
        pick_cancelled = pyqtSignal()

    def __init__(self, parent=None):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._report = None
        self._mode = MODE_DRAFT
        self._curvature_kind = KIND_MEAN
        self._pull = DEFAULT_PULL
        self._picked_name = ''
        self._settings_timer = QTimer(self)
        self._settings_timer.setSingleShot(True)
        self._settings_timer.setInterval(SETTINGS_DEBOUNCE_MS)
        self._settings_timer.timeout.connect(self.settings_changed.emit)
        self._setup_ui()

    # ── UI setup ──────────────────────────────────────────────────────────────

    def _setup_ui(self):
        self.setAutoFillBackground(True)
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor(_BG))
        self.setPalette(pal)
        self.setMinimumWidth(220)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._header = QLabel(HEADER_IDLE)
        self._header.setStyleSheet(f"""
            QLabel {{
                background: {_MANTLE};
                color: {_SUBTEXT};
                font-family: {_MONO};
                font-size: 10px;
                padding: 4px 8px;
                border-bottom: 1px solid {_OVERLAY};
            }}
        """)
        root.addWidget(self._header)

        controls = QWidget()
        controls.setStyleSheet(f'background: {_SURFACE};')
        form = QVBoxLayout(controls)
        form.setContentsMargins(8, 8, 8, 8)
        form.setSpacing(6)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(6)
        mode_lbl = QLabel('Mode')
        self._mode_lbl = mode_lbl
        mode_lbl.setStyleSheet(
            f'color: {CAPTION_COLOR}; font-family: {_MONO}; font-size: 10px;')
        self._mode_combo = QComboBox()
        self._mode_combo.addItem(MODE_LABEL_DRAFT, MODE_DRAFT)
        self._mode_combo.addItem(MODE_LABEL_CURVATURE, MODE_CURVATURE)
        self._mode_combo.setCurrentText(MODE_LABEL_DRAFT)
        self._mode_combo.setStyleSheet(f"""
            QComboBox {{
                background: {_MANTLE};
                color: {_TEXT};
                font-family: {_MONO};
                font-size: 11px;
                border: 1px solid {_OVERLAY};
                padding: 2px 6px;
            }}
        """)
        self._mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        mode_row.addWidget(mode_lbl)
        mode_row.addWidget(self._mode_combo, 1)
        form.addLayout(mode_row)

        pull_row = QHBoxLayout()
        pull_row.setSpacing(6)
        pull_lbl = QLabel('Pull')
        pull_lbl.setStyleSheet(
            f'color: {_SUBTEXT}; font-family: {_MONO}; font-size: 10px;')
        self._pull_combo = QComboBox()
        for axis in PULL_AXES:
            self._pull_combo.addItem(axis, axis)
        self._pull_combo.setCurrentText(DEFAULT_PULL)
        self._pull_combo.setStyleSheet(f"""
            QComboBox {{
                background: {_MANTLE};
                color: {_TEXT};
                font-family: {_MONO};
                font-size: 11px;
                border: 1px solid {_OVERLAY};
                padding: 2px 6px;
            }}
        """)
        self._pull_combo.currentTextChanged.connect(self._on_pull_axis)
        self._pick_btn = QPushButton('Pick face or axis')
        self._pick_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pick_btn.setStyleSheet(f"""
            QPushButton {{
                background: {_MANTLE};
                color: {_TEXT};
                font-family: {_MONO};
                font-size: 10px;
                border: 1px solid {_OVERLAY};
                padding: 3px 8px;
            }}
            QPushButton:hover {{ background: {_OVERLAY}; }}
        """)
        self._pick_btn.clicked.connect(self.pick_requested.emit)
        pull_row.addWidget(pull_lbl)
        pull_row.addWidget(self._pull_combo, 1)
        pull_row.addWidget(self._pick_btn)
        form.addLayout(pull_row)

        self._pull_label = QLabel('')
        self._pull_label.setWordWrap(True)
        self._pull_label.setStyleSheet(
            f'color: {_SUBTEXT}; font-family: {_MONO}; font-size: 10px;')
        self._pull_label.hide()
        form.addWidget(self._pull_label)

        angle_row = QHBoxLayout()
        angle_row.setSpacing(6)
        angle_lbl = QLabel('Angle')
        angle_lbl.setStyleSheet(
            f'color: {_SUBTEXT}; font-family: {_MONO}; font-size: 10px;')
        self._angle = QDoubleSpinBox()
        self._angle.setRange(0.0, 90.0)
        self._angle.setDecimals(2)
        self._angle.setSingleStep(0.5)
        self._angle.setValue(DEFAULT_ANGLE_DEG)
        self._angle.setSuffix(' °')
        self._angle.setStyleSheet(f"""
            QDoubleSpinBox {{
                background: {_MANTLE};
                color: {_TEXT};
                font-family: {_MONO};
                font-size: 11px;
                border: 1px solid {_OVERLAY};
                padding: 2px 6px;
            }}
        """)
        self._angle.valueChanged.connect(self._on_angle_changed)
        angle_row.addWidget(angle_lbl)
        angle_row.addWidget(self._angle, 1)
        form.addLayout(angle_row)

        kind_row = QHBoxLayout()
        kind_row.setSpacing(6)
        kind_lbl = QLabel('Kind')
        kind_lbl.setStyleSheet(
            f'color: {CAPTION_COLOR}; font-family: {_MONO}; font-size: 10px;')
        self._kind_combo = QComboBox()
        for value, label in CURVATURE_KIND_LABELS:
            self._kind_combo.addItem(label, value)
        self._kind_combo.setCurrentText(KIND_LABEL_MEAN)
        self._kind_combo.setStyleSheet(f"""
            QComboBox {{
                background: {_MANTLE};
                color: {_TEXT};
                font-family: {_MONO};
                font-size: 11px;
                border: 1px solid {_OVERLAY};
                padding: 2px 6px;
            }}
        """)
        self._kind_combo.currentIndexChanged.connect(self._on_kind_changed)
        kind_row.addWidget(kind_lbl)
        kind_row.addWidget(self._kind_combo, 1)
        form.addLayout(kind_row)
        self._kind_lbl = kind_lbl
        root.addWidget(controls)

        self._draft_widgets = (
            pull_lbl, self._pull_combo, self._pick_btn, self._pull_label,
            angle_lbl, self._angle,
        )
        self._curvature_widgets = (kind_lbl, self._kind_combo)

        rule = QFrame()
        rule.setFrameShape(QFrame.Shape.HLine)
        rule.setStyleSheet(f'color: {_OVERLAY};')
        root.addWidget(rule)

        legend = QWidget()
        legend.setStyleSheet(f'background: {_SURFACE};')
        legend_col = QVBoxLayout(legend)
        legend_col.setContentsMargins(8, 6, 8, 8)
        legend_col.setSpacing(4)
        self._count_labels = {}
        self._swatches = {}
        for kind, title, _rgb in _LEGEND:
            row = QHBoxLayout()
            row.setSpacing(8)
            swatch = QLabel()
            swatch.setFixedSize(12, 12)
            hex_color = legend_swatch_hex(kind)
            swatch.setStyleSheet(
                f'background: {hex_color}; '
                f'border: 1px solid {LEGEND_SWATCH_BORDER};')
            name = QLabel(title)
            name.setStyleSheet(
                f'color: {_TEXT}; font-family: {_MONO}; font-size: 11px;')
            count = QLabel('0')
            count.setAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            count.setStyleSheet(
                f'color: {LEGEND_COUNT_COLOR}; font-family: {_MONO}; '
                f'font-size: 11px;')
            row.addWidget(swatch)
            row.addWidget(name, 1)
            row.addWidget(count)
            legend_col.addLayout(row)
            self._count_labels[kind] = count
            self._swatches[kind] = swatch
        root.addWidget(legend)
        self._draft_legend = legend

        curv_legend = QWidget()
        curv_legend.setStyleSheet(f'background: {_SURFACE};')
        curv_col = QVBoxLayout(curv_legend)
        curv_col.setContentsMargins(8, 6, 8, 8)
        curv_col.setSpacing(4)
        self._curvature_ramp = QLabel()
        self._curvature_ramp.setFixedHeight(12)
        lo_hex = color_hex(COLOR_NEGATIVE)
        hi_hex = color_hex(COLOR_POSITIVE)
        self._curvature_ramp.setStyleSheet(
            f'background: qlineargradient(x1:0, y1:0, x2:1, y2:0, '
            f'stop:0 {lo_hex}, stop:1 {hi_hex}); '
            f'border: 1px solid {LEGEND_SWATCH_BORDER};')
        self._curvature_values = QLabel(curvature_legend_text(None))
        self._curvature_values.setStyleSheet(
            f'color: {LEGEND_COUNT_COLOR}; font-family: {_MONO}; '
            f'font-size: 11px;')
        curv_col.addWidget(self._curvature_ramp)
        curv_col.addWidget(self._curvature_values)
        root.addWidget(curv_legend)
        self._curvature_legend = curv_legend
        root.addStretch(1)
        self._apply_mode_visibility()
        self._sync_legend()

    # ── Public API ────────────────────────────────────────────────────────────

    @property
    def report(self):
        return self._report

    @property
    def mode(self) -> str:
        """``'draft'`` or ``'curvature'``."""
        return self._mode

    @property
    def curvature_kind(self) -> str:
        """``'mean'``, ``'gaussian'``, ``'max'``, or ``'min'``."""
        return self._curvature_kind

    def analyze(self, part):
        """Run the active analysis on ``part``."""
        if self._mode == MODE_CURVATURE:
            from kenforma.analysis import analyze_curvature
            return analyze_curvature(part, kind=self._curvature_kind)
        return part.draft_analysis(pull=self.pull, angle=self.angle)

    def set_mode(self, mode: str, *, emit: bool = True) -> None:
        """Switch Draft / Curvature. Unknown names raise ``ValueError``."""
        key = str(mode).strip().lower()
        if key not in (MODE_DRAFT, MODE_CURVATURE):
            raise ValueError(
                "DraftAnalysisPanel.set_mode expects 'draft' or 'curvature'.")
        if key == self._mode:
            self._apply_mode_visibility()
            if emit:
                self.settings_changed.emit()
            return
        self._mode = key
        self._mode_combo.blockSignals(True)
        label = (
            MODE_LABEL_CURVATURE if key == MODE_CURVATURE else MODE_LABEL_DRAFT)
        self._mode_combo.setCurrentText(label)
        self._mode_combo.blockSignals(False)
        self._apply_mode_visibility()
        if emit:
            self.settings_changed.emit()

    def set_curvature_kind(self, kind: str, *, emit: bool = True) -> None:
        """Set the curvature kind combo."""
        from kenforma.analysis.curvature import KINDS as CURV_KINDS, UNKNOWN_KIND
        key = str(kind).strip().lower()
        if key not in CURV_KINDS:
            raise ValueError(UNKNOWN_KIND)
        self._curvature_kind = key
        self._kind_combo.blockSignals(True)
        for i in range(self._kind_combo.count()):
            if self._kind_combo.itemData(i) == key:
                self._kind_combo.setCurrentIndex(i)
                break
        self._kind_combo.blockSignals(False)
        if emit:
            self.settings_changed.emit()

    @property
    def pull(self):
        """Value for ``Part.draft_analysis(pull=…)``."""
        return self._pull

    @property
    def picked_face(self) -> str:
        """Named face that owns the pull, or ``''`` for a combo axis."""
        return self._picked_name

    @property
    def angle(self):
        """Required draft as an angle Quantity."""
        return float(self._angle.value()) * deg

    def legend_counts(self) -> dict:
        """The five class counts currently shown."""
        return {kind: int(label.text())
                for kind, label in self._count_labels.items()}

    def set_pull(self, pull, *, emit: bool = True) -> None:
        """Set the pull. A principal axis updates the combo."""
        axis = _axis_key_for(pull)
        self._pull = axis if axis is not None else pull
        self._pull_combo.blockSignals(True)
        if axis is not None:
            self._pull_combo.setCurrentText(axis)
        self._pull_combo.blockSignals(False)
        self._sync_pull_label()
        if emit:
            self.settings_changed.emit()

    def set_angle(self, angle, *, emit: bool = True) -> None:
        """Set the required draft. ``angle`` is an angle Quantity."""
        if not hasattr(angle, 'to'):
            raise TypeError(
                'DraftAnalysisPanel.set_angle requires an angle Quantity '
                '(e.g. 1 * deg).')
        deg_val = float(angle.to(degree).magnitude)
        if deg_val < 0.0:
            raise ValueError(
                'DraftAnalysisPanel.set_angle needs a non-negative angle.')
        self._angle.blockSignals(True)
        self._angle.setValue(deg_val)
        self._angle.blockSignals(False)
        if emit:
            self.settings_changed.emit()

    def apply_picked_face(self, part, identifier: str) -> None:
        """Use a named face's normal (plane) or axis (cylinder) as pull."""
        pull = pull_from_face(part, identifier)
        self._picked_name = str(identifier)
        self.set_pull(pull, emit=True)

    def sync_pull_from_part(self, part) -> None:
        """Re-read a picked face so a rebuild cannot freeze the vector.

        Combo-axis pull is already a named direction and stays put.
        Raises the same refusals as :func:`pull_from_face` when the
        stored face is gone or has no usable direction.
        """
        if not self._picked_name:
            return
        pull = pull_from_face(part, self._picked_name)
        axis = _axis_key_for(pull)
        self._pull = axis if axis is not None else pull
        self._pull_combo.blockSignals(True)
        if axis is not None:
            self._pull_combo.setCurrentText(axis)
        self._pull_combo.blockSignals(False)
        self._sync_pull_label()

    def set_report(self, report) -> None:
        """Fill the legend from ``report``. ``None`` zeroes the counts."""
        if report is not None and not isinstance(
                report, (DraftReport, CurvatureReport)):
            raise TypeError(
                'DraftAnalysisPanel.set_report expects a DraftReport, '
                f'CurvatureReport, or None, got {type(report).__name__}.')
        self._report = report
        self._sync_legend()

    def clear(self) -> None:
        """Drop the report. Pull and angle stay put."""
        self.set_report(None)

    # ── Slots ─────────────────────────────────────────────────────────────────

    def _on_mode_changed(self, _index: int) -> None:
        data = self._mode_combo.currentData()
        key = data if data in (MODE_DRAFT, MODE_CURVATURE) else MODE_DRAFT
        self._mode = key
        self._apply_mode_visibility()
        self.settings_changed.emit()

    def _on_kind_changed(self, _index: int) -> None:
        data = self._kind_combo.currentData()
        if data:
            self._curvature_kind = data
        self._schedule_settings_changed()

    def _apply_mode_visibility(self) -> None:
        curvature = self._mode == MODE_CURVATURE
        for widget in getattr(self, '_draft_widgets', ()):
            widget.setVisible(not curvature)
        for widget in getattr(self, '_curvature_widgets', ()):
            widget.setVisible(curvature)
        legend = getattr(self, '_draft_legend', None)
        if legend is not None:
            legend.setVisible(not curvature)
        curv_legend = getattr(self, '_curvature_legend', None)
        if curv_legend is not None:
            curv_legend.setVisible(curvature)
        if curvature:
            report = self._report if isinstance(
                self._report, CurvatureReport) else None
            self._header.setText(
                header_text(report) if report is not None
                else CURVATURE_HEADER_IDLE)
        else:
            report = self._report if isinstance(
                self._report, DraftReport) else None
            self._header.setText(header_text(report))

    def _on_pull_axis(self, text: str) -> None:
        if text not in _AXIS_VEC:
            return
        self._picked_name = ''
        self._pull = text
        self._sync_pull_label()
        self.pick_cancelled.emit()
        self._schedule_settings_changed()

    def _on_angle_changed(self, _value: float) -> None:
        self._schedule_settings_changed()

    def _schedule_settings_changed(self) -> None:
        """One refresh after the last combo / spinbox change."""
        self._settings_timer.start()

    def _sync_pull_label(self) -> None:
        if self._picked_name:
            unit = unit_or_none(self._pull) if not isinstance(
                self._pull, str) else _AXIS_VEC.get(self._pull)
            if unit is None:
                shown = self._picked_name
            else:
                shown = (
                    f'{self._picked_name}  '
                    f'({unit[0]:+.2f}, {unit[1]:+.2f}, {unit[2]:+.2f})')
            self._pull_label.setText(shown)
            self._pull_label.show()
            return
        self._pull_label.clear()
        self._pull_label.hide()

    def _sync_legend(self) -> None:
        if self._mode == MODE_CURVATURE:
            report = self._report if isinstance(
                self._report, CurvatureReport) else None
            self._header.setText(
                header_text(report) if report is not None
                else CURVATURE_HEADER_IDLE)
            values = getattr(self, '_curvature_values', None)
            if values is not None:
                values.setText(curvature_legend_text(report))
            return
        report = self._report if isinstance(self._report, DraftReport) else None
        counts = legend_counts(report)
        self._header.setText(header_text(report))
        for kind, label in self._count_labels.items():
            label.setText(str(counts[kind]))
