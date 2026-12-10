"""
kenforma.ui.sweep_dialog
========================
Create / Edit sweep. Palette and Features ▸ Sweep…, same shape as Chamfer.

Writes go through ``KenformaEditor.replace_spans`` as one undo step.
Sentences come from ``kenforma.geometry.sweep_path``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QEvent, QSize, QTimer, Qt
from PyQt6.QtWidgets import (
    QApplication, QBoxLayout, QComboBox, QDialog, QDialogButtonBox,
    QFormLayout, QLabel, QLayout, QLineEdit, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from kenforma.geometry.sweep_path import (
    ASSEMBLY_REFUSAL,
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
from kenforma.ui.dialog_row_fit import clamp_frame_to_available, fit_to_font
from kenforma.ui.elided_name import fit_name_label
from kenforma.ui.feature_edit import SweepEdit
from kenforma.ui.form_gap import follow_chrome_gap
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.wrapped_label_fit import (
    fit_wrapped_label, keep_wrapped_label_fitted,
)


#: SI metres per length kind the document can bind (unknown -> mm).
_M_PER_UNIT = {
    'mm': 0.001, 'cm': 0.01, 'meter': 1.0, 'm': 1.0,
    'um': 1e-6, '\u00b5m': 1e-6, 'inch': 0.0254, 'in': 0.0254,
    'ft': 0.3048, 'yard': 0.9144,
}

#: Helix seeds scale with the part (Andrew, 2026-11-26 13:16 CT):
#: a share of the largest bounding-box dimension, 2 significant figures.
HELIX_RADIUS_SHARE = 0.10
HELIX_PITCH_SHARE = 0.075
#: An empty part (no geometry yet) seeds these physical lengths.
HELIX_RADIUS_EMPTY_M = 0.020
HELIX_PITCH_EMPTY_M = 0.015
#: A new 3D polyline runs the largest bounding-box side along X and rises
#: 0.375 of that along Z (the old 40 / 15 shape), 2 significant figures.
#: An empty part seeds 40 mm / 15 mm physical (never 40 / 15 file units).
POLYLINE_RISE_SHARE = 0.375
POLYLINE_RUN_EMPTY_M = 0.040


def _two_figures(value: float) -> float:
    return float(f'{float(value):.2g}')


def part_largest_dimension_m(part) -> Optional[float]:
    """Largest bounding-box side of ``part`` in metres, or None if empty."""
    if part is None:
        return None
    try:
        lo, hi = part.bbox_si()
        largest = max(float(h) - float(l) for l, h in zip(lo, hi))
    except Exception:
        return None
    if not (largest > 0.0) or largest == float('inf'):
        return None
    return largest


def helix_seed(part, unit: str) -> tuple:
    """(radius, pitch) seeds in the file unit, 2 significant figures."""
    per = _M_PER_UNIT.get(unit, 0.001)
    largest = part_largest_dimension_m(part)
    if largest is None:
        radius_m, pitch_m = HELIX_RADIUS_EMPTY_M, HELIX_PITCH_EMPTY_M
    else:
        radius_m = HELIX_RADIUS_SHARE * largest
        pitch_m = HELIX_PITCH_SHARE * largest
    return _two_figures(radius_m / per), _two_figures(pitch_m / per)


def polyline_seed(part, unit: str) -> tuple:
    """Two seed points of a new 3D polyline in the file unit."""
    per = _M_PER_UNIT.get(unit, 0.001)
    largest = part_largest_dimension_m(part)
    run_m = POLYLINE_RUN_EMPTY_M if largest is None else largest
    rise_m = POLYLINE_RISE_SHARE * run_m
    return (
        (0.0, 0.0, 0.0),
        (_two_figures(run_m / per), 0.0, _two_figures(rise_m / per)),
    )


def length_note(unit: str) -> str:
    """Empty-length note. ``in`` reads as a word, so inch spells it out."""
    if unit in ('inch', 'in'):
        return 'Sweep needs a length in inches.'
    return f'Sweep needs a length in {unit_label(unit)}.'


_ORIENTATION_LABELS = (
    ('auto', 'Auto'),
    ('corrected_frenet', 'Keep section upright'),
    ('frenet', 'Follow curvature'),
    ('binormal', 'Fixed direction'),
)


def format_sweep_call(edit: SweepEdit, *, unit: str = 'mm') -> str:
    """The ``part.sweep(...)`` text this form would write.

    A circle profile, a sketch path, and every field at its default
    is today's shipped call: no ``orientation``, ``twist_rad``, or
    ``scale``.
    """
    profile = (edit.sketch_start or 'profile').strip()
    extras = []
    if edit.sketch_end and edit.sketch_end != edit.sketch_start:
        extras.append(edit.sketch_end)
    if edit.length is not None and edit.path_kind == 'straight':
        extras.append(f'length={_fmt_len(edit.length, unit)}')
    path_kind = edit.path_kind or 'sketch'
    if path_kind == 'sketch' and edit.spine:
        extras.append(f'spine={edit.spine}')
    elif path_kind in ('helix', 'polyline') and edit.path_feature:
        extras.append(f'path_feature={edit.path_feature}')
    orientation = (edit.orientation or 'auto').strip()
    if orientation and orientation != 'auto':
        extras.append(f'orientation={orientation!r}')
    if abs(float(edit.twist_deg or 0.0)) > 1e-12:
        extras.append(f'twist_rad={_twist_rad(edit.twist_deg)}')
    if abs(float(edit.scale or 1.0) - 1.0) > 1e-12:
        extras.append(f'scale=(1, {float(edit.scale):g})')
    if orientation == 'binormal' and edit.binormal:
        extras.append(f'binormal={tuple(float(c) for c in edit.binormal)}')
    extras.append(f'name={edit.name!r}')
    args = ', '.join([profile, *extras])
    return f'part.sweep({args})'


def default_sweep_call_text(profile: str = 'profile', spine: str = 'path',
                            name: str = 'Elbow') -> str:
    """Today's shipped circle + sketch-path call."""
    return format_sweep_call(SweepEdit(
        name=name, sketch_start=profile, spine=spine, path_kind='sketch',
    ))


def sweep_status_sentence(exc) -> str:
    """Map the four build errors plus a hole onto the status sentences."""
    from kenforma.export.step import (
        SweepNoVolume, SweepProfileFarFromPath, SweepProfileHasHole,
        SweepProfileNotClosed, SweepSelfIntersection,
    )

    mapping = (
        (SweepProfileNotClosed, STATUS_NOT_CLOSED),
        (SweepProfileFarFromPath, STATUS_FAR),
        (SweepSelfIntersection, STATUS_SELF),
        (SweepProfileHasHole, STATUS_HOLE),
        (SweepNoVolume, STATUS_NO_VOLUME),
    )
    for cls, sentence in mapping:
        if isinstance(exc, cls):
            return sentence
    text = str(exc)
    if text == STATUS_TWIST_LAW:
        return STATUS_TWIST_LAW
    if text == TWIST_MULTI_EDGE:
        return STATUS_TWIST_MULTI_EDGE
    return text


def append_sweep_source(source: str, edit: SweepEdit, *, unit: str = 'mm'
                        ) -> SourceEdit:
    """Append helix / polyline / sweep calls. One block, one undo."""
    # Write the name the file binds (``meter as m`` writes ``* m``);
    # the canonical kind ``meter`` is not bound there (NameError).
    from kenforma.ui._source_rewrite import resolve_bound_spelling
    spelling = resolve_bound_spelling(source or '', unit) or unit
    block = _create_block(edit, unit=spelling)
    text = source
    if text and not text.endswith('\n'):
        text += '\n'
    if not text.endswith('\n\n') and text:
        text += '\n'
    start_line = text.count('\n') + 1
    text += block
    if not text.endswith('\n'):
        text += '\n'
    return SourceEdit(
        text=text,
        call_line=start_line,
        summary=f"Swept {edit.name}",
    )


def _create_block(edit: SweepEdit, *, unit: str) -> str:
    lines = []
    path_kind = edit.path_kind or 'sketch'
    path_name = edit.path_feature or (
        'Helix' if path_kind == 'helix' else
        'Path' if path_kind == 'polyline' else edit.spine
    )
    if path_kind == 'helix':
        seed_r, seed_p = helix_seed(None, unit)
        radius = edit.helix_radius if edit.helix_radius is not None else seed_r
        pitch = edit.helix_pitch if edit.helix_pitch is not None else seed_p
        turns = edit.helix_turns if edit.helix_turns is not None else 2.0
        args = [
            f'radius={_fmt_len(radius, unit)}',
            f'pitch={_fmt_len(pitch, unit)}',
            f'turns={turns:g}',
            f'hand={edit.helix_hand!r}',
        ]
        if edit.helix_end_radius is not None:
            args.append(f'end_radius={_fmt_len(edit.helix_end_radius, unit)}')
        args.append(f'name={path_name!r}')
        lines.append(f'{path_name} = part.helix({", ".join(args)})')
        filled = SweepEdit(
            **{**edit.__dict__, 'path_feature': path_name},
        )
        lines.append(format_sweep_call(filled, unit=unit))
    elif path_kind == 'polyline':
        pts = edit.polyline_points or polyline_seed(None, unit)
        rows = ', '.join(
            f'({_fmt_len(p[0], unit)}, {_fmt_len(p[1], unit)}, '
            f'{_fmt_len(p[2], unit)})'
            for p in pts
        )
        lines.append(
            f'{path_name} = part.polyline_path([{rows}], name={path_name!r})'
        )
        filled = SweepEdit(
            **{**edit.__dict__, 'path_feature': path_name},
        )
        lines.append(format_sweep_call(filled, unit=unit))
    else:
        lines.append(format_sweep_call(edit, unit=unit))
    return '\n'.join(lines) + '\n'


def _fmt_len(value, unit: str) -> str:
    return f'{float(value):g} * {unit}'


def unit_label(unit: str) -> str:
    """Caption for a length kind: ``meter`` -> m, ``um`` -> µm, inch -> in."""
    if unit == 'um':
        return '\u00b5m'
    if unit == 'meter':
        return 'm'
    return 'in' if unit in ('inch', 'in') else (unit or 'mm')


def _twist_rad(degrees: float) -> str:
    return f'{float(degrees) * 3.141592653589793 / 180.0:.12g}'


class SweepDialog(QDialog):
    """Length plus the existing start / end / spine, pre-filled.

    Main's Edit-sweep form for a stored circle / two-section call.
    Features ▸ Sweep… uses :class:`SweepPlaceDialog`.
    """

    def __init__(self, parent: Optional[QWidget] = None, *,
                 unit: str = 'mm', length: Optional[float] = None,
                 sketch_start: str = '', sketch_end: str = '',
                 spine: str = '', title: str = 'Edit sweep'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._unit = unit

        from kenforma.ui.feature_edit import (
            format_sweep_end, format_sweep_spine, format_sweep_start,
        )
        self._start = QLabel(format_sweep_start(sketch_start))
        self._start.setWordWrap(True)
        self._start.setObjectName('sweepStartNote')
        # Section and spine names are typed text (a sketch called
        # Part<b>1& keeps its <b>); plain text, never a tag.
        self._start.setTextFormat(Qt.TextFormat.PlainText)

        self._end = QLabel(format_sweep_end(sketch_end))
        self._end.setWordWrap(True)
        self._end.setObjectName('sweepEndNote')
        self._end.setTextFormat(Qt.TextFormat.PlainText)

        self._spine = QLabel(format_sweep_spine(spine))
        self._spine.setWordWrap(True)
        self._spine.setObjectName('sweepSpineNote')
        self._spine.setTextFormat(Qt.TextFormat.PlainText)
        # A typed name has no length limit: one line, cut in the middle,
        # the full name in a plain tooltip, so it never widens the form.
        for label, typed in ((self._start, sketch_start),
                             (self._end, sketch_end),
                             (self._spine, spine)):
            if (typed or '').strip():
                fit_name_label(label, label.text())

        self._length = QLineEdit()
        self._length.setPlaceholderText(f'Length ({unit_label(unit)})')
        if length is not None:
            self._length.setText(f'{length:g}')

        self._note = QLabel('')
        self._note.setWordWrap(True)
        self._note.setObjectName('sweepLengthNote')
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        keep_wrapped_label_fitted(self._note)

        form = QFormLayout()
        follow_chrome_gap(form, self)
        form.addRow('Start', self._start)
        form.addRow('End', self._end)
        form.addRow('Spine', self._spine)
        form.addRow(f'Length ({unit_label(unit)})', self._length)
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def length_magnitude(self) -> Optional[float]:
        text = self._length.text().strip()
        if not text:
            return None
        try:
            value = float(text)
        except ValueError:
            return None
        if value <= 0.0:
            return None
        return value

    def accept(self) -> None:
        if self.length_magnitude() is None:
            self._note.setText(length_note(self._unit))
            fit_wrapped_label(self._note)
            return
        super().accept()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            # Once every row has the new chrome font (Qt sends the change
            # to the dialog and its rows in no fixed order), as Fillet.
            QTimer.singleShot(0, self._fit_to_font)

    def _fit_to_font(self) -> None:
        # A shown dialog takes the size a fresh open at this font gets,
        # moved / clamped onto the screen (both axes).
        fit_to_font(
            self, reset_minimum=True, clamp_width=True, activate=True)

    def _clamp_frame_to_available(self) -> None:
        clamp_frame_to_available(
            self, reset_minimum=True, clamp_width=True, activate=True)


class _PlaceFrame(QDialog):
    """Place Sweep frame: sized to its rows, kept on the screen."""

    def sizeHint(self):
        # A scroll area caps its hint; a fresh open still fits every row,
        # and only the screen clamp makes the body scroll.
        hint = super().sizeHint()
        scroll = self.findChild(QScrollArea, 'sweepPlaceScroll')
        if scroll is None or scroll.widget() is None:
            return hint
        # QScrollArea caches its widget's first hint (a 13 px open keeps
        # the 13 px width after a re-zoom, a fresh 26 px one the side-by-
        # side width after wrapping): take the body's hint now, both ways.
        inner = scroll.widget().sizeHint()
        have = scroll.sizeHint()
        frame = 2 * scroll.frameWidth()
        hint.setWidth(hint.width() + inner.width() + frame - have.width())
        hint.setHeight(hint.height() + inner.height() + frame - have.height())
        return hint

    def showEvent(self, event) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, self._fit_to_font)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            QTimer.singleShot(0, self._refit_after_font)

    def _refit_after_font(self) -> None:
        # A font change drops a QComboBox's cached sizeHint but not its
        # minimumSizeHint, so a 26 px open re-zoomed to 13 px kept the
        # 26 px combo floors (447x547 at 1200 against a fresh 438x493). A
        # StyleChange clears both; then fit exactly like a fresh open.
        body = self._body()
        if body is not None:
            for combo in body.findChildren(QComboBox):
                QApplication.sendEvent(
                    combo, QEvent(QEvent.Type.StyleChange))
        self._fit_to_font()

    def _set_row_wrap(self, wrap: bool) -> None:
        body = self._body()
        if body is None:
            return
        policy = (QFormLayout.RowWrapPolicy.WrapAllRows if wrap
                  else QFormLayout.RowWrapPolicy.DontWrapRows)
        for form in body.findChildren(QFormLayout):
            form.setRowWrapPolicy(policy)
        path_row = body.findChild(QBoxLayout, 'sweepPathRow')
        if path_row is not None:
            path_row.setDirection(
                QBoxLayout.Direction.TopToBottom if wrap
                else QBoxLayout.Direction.LeftToRight)
        # The body sits under the scroll area, outside the frame's layout
        # tree: settle it so the frame's hint reads the new rows.
        for layout in body.findChildren(QLayout):
            layout.invalidate()
            layout.activate()
        if body.layout() is not None:
            body.layout().activate()

    def _body(self):
        scroll = self.findChild(QScrollArea, 'sweepPlaceScroll')
        return None if scroll is None else scroll.widget()

    def _wrap_rows_to_screen(self) -> None:
        # Side by side first (a fresh 13 px open, and every re-zoom back,
        # looks the same). When that is wider than the screen allows, put
        # each caption above its field and stack the path choices, so the
        # body fits the viewport and never scrolls sideways (#4455 MED).
        self._set_row_wrap(False)
        layout = self.layout()
        if layout is not None:
            layout.activate()
        screen = self.screen()
        if screen is None:
            return
        if self._fitted_hint(screen).width() < self.sizeHint().width():
            self._set_row_wrap(True)

    def _fitted_hint(self, screen):
        # The rows' hint bounded by the screen less the frame; when the
        # height is cut the body scrolls, so make room for the vertical bar.
        hint = self.sizeHint()
        available = screen.availableGeometry()
        frame = self.frameGeometry()
        chrome_w = max(0, frame.width() - self.width())
        chrome_h = max(0, frame.height() - self.height())
        room = QSize(max(1, available.width() - chrome_w),
                     max(1, available.height() - chrome_h))
        scroll = self.findChild(QScrollArea, 'sweepPlaceScroll')
        if scroll is not None and hint.height() > room.height():
            hint.setWidth(
                hint.width() + scroll.verticalScrollBar().sizeHint().width())
        return hint.boundedTo(room)

    def _fit_to_font(self) -> None:
        # Not adjustSize: with a scroll body Qt caps a window's adjusted
        # size at 2/3 of the screen. Take the full hint, bounded by the
        # screen less the frame, then move / clamp onto it.
        if not self.isVisible():
            return
        self._wrap_rows_to_screen()
        layout = self.layout()
        if layout is not None:
            layout.activate()
        screen = self.screen()
        hint = (self.sizeHint() if screen is None
                else self._fitted_hint(screen))
        self.resize(hint)
        clamp_frame_to_available(
            self, reset_minimum=True, clamp_width=True, activate=True)


class SweepPlaceDialog:
    """Create / edit a general sweep. Qt widgets are built lazily."""

    def __init__(self, parent=None, *, unit: str = 'mm',
                 edit: Optional[SweepEdit] = None,
                 sketches=(), title: str = PALETTE_TITLE, part=None):
        self._parent = parent
        self._unit = unit
        self._sketches = tuple(sketches)
        self._edit = edit or SweepEdit(name='Sweep', creating=True)
        self._title = title
        if part is None:
            part = getattr(parent, '_last_part', None)
        self._seed = helix_seed(part, unit)
        self._poly_seed = polyline_seed(part, unit)
        # An existing helix keeps what it has: a radius or pitch the form
        # could not read (radius=R, an expression) stays blank and is not
        # rewritten. Only a new helix takes the part-scaled seed.
        self._use_seed = bool(
            getattr(self._edit, 'creating', False)
            or getattr(self._edit, 'path_kind', '') != 'helix')
        self._dialog = None
        self._widgets = {}

    def _build(self):
        from PyQt6.QtWidgets import (
            QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
            QFormLayout, QHBoxLayout, QLabel, QLineEdit, QRadioButton,
            QStackedWidget, QTableWidget, QVBoxLayout, QWidget,
        )

        dialog = _PlaceFrame(self._parent)
        dialog.setWindowTitle(self._title)
        edit = self._edit

        profile = QComboBox()
        profile.setObjectName('sweepProfile')
        for name in self._sketches or (edit.sketch_start,):
            if name:
                profile.addItem(str(name))
        if edit.sketch_start:
            idx = profile.findText(edit.sketch_start)
            if idx >= 0:
                profile.setCurrentIndex(idx)

        path_sketch = QRadioButton('Sketch path')
        path_helix = QRadioButton('Helix')
        path_poly = QRadioButton('3D polyline')
        kind = edit.path_kind or 'sketch'
        path_sketch.setChecked(kind == 'sketch')
        path_helix.setChecked(kind == 'helix')
        path_poly.setChecked(kind == 'polyline')

        spine = QComboBox()
        spine.setObjectName('sweepSpine')
        for name in self._sketches or (edit.spine,):
            if name:
                spine.addItem(str(name))
        if edit.spine:
            idx = spine.findText(edit.spine)
            if idx >= 0:
                spine.setCurrentIndex(idx)

        radius = QLineEdit()
        label = unit_label(self._unit)
        radius.setPlaceholderText(f'Radius ({label})')
        seed_r, seed_p = self._seed if self._use_seed else (None, None)
        if edit.helix_radius is not None or seed_r is not None:
            radius.setText(f'{edit.helix_radius if edit.helix_radius is not None else seed_r:g}')
        pitch = QLineEdit()
        pitch.setPlaceholderText(f'Pitch ({label})')
        if edit.helix_pitch is not None or seed_p is not None:
            pitch.setText(f'{edit.helix_pitch if edit.helix_pitch is not None else seed_p:g}')
        turns = QLineEdit()
        turns.setPlaceholderText('Turns')
        if edit.helix_turns is not None:
            turns.setText(f'{edit.helix_turns:g}')
        hand = QComboBox()
        hand.addItems(['Right-hand', 'Left-hand'])
        hand.setCurrentIndex(0 if edit.helix_hand != 'left' else 1)
        end_radius = QLineEdit()
        end_radius.setPlaceholderText(f'End radius ({label}), optional')
        if edit.helix_end_radius is not None:
            end_radius.setText(f'{edit.helix_end_radius:g}')
        axis_note = QLabel('Axis is +Z through the origin.')
        axis_note.setWordWrap(True)

        table = QTableWidget(2, 3)
        table.setHorizontalHeaderLabels(
            [f'x ({label})', f'y ({label})', f'z ({label})'])
        # A new polyline takes the part-scaled seed; an existing one keeps
        # main's placeholder rows (its points are not re-seeded).
        new_poly = bool(getattr(edit, 'creating', False)
                        or getattr(edit, 'path_kind', '') != 'polyline')
        points = edit.polyline_points or (
            self._poly_seed if new_poly
            else ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0)))
        table.setRowCount(max(2, len(points)))
        from PyQt6.QtWidgets import QTableWidgetItem
        for row, point in enumerate(points):
            for col, value in enumerate(point):
                table.setItem(row, col, QTableWidgetItem(f'{float(value):g}'))

        helix_page = QWidget()
        helix_form = QFormLayout(helix_page)
        follow_chrome_gap(helix_form, dialog)
        helix_form.addRow(f'Radius ({label})', radius)
        helix_form.addRow(f'Pitch (rise per turn) ({label})', pitch)
        helix_form.addRow('Turns', turns)
        helix_form.addRow('Hand', hand)
        helix_form.addRow(f'End radius ({label})', end_radius)
        helix_form.addRow('', axis_note)

        sketch_page = QWidget()
        sketch_form = QFormLayout(sketch_page)
        follow_chrome_gap(sketch_form, dialog)
        sketch_form.addRow('Sketch path', spine)

        poly_page = QWidget()
        poly_form = QFormLayout(poly_page)
        follow_chrome_gap(poly_form, dialog)
        poly_form.addRow('Points', table)

        stack = QStackedWidget()
        stack.addWidget(sketch_page)
        stack.addWidget(helix_page)
        stack.addWidget(poly_page)
        stack.setCurrentIndex(
            0 if kind == 'sketch' else 1 if kind == 'helix' else 2)

        def _show_path():
            if path_helix.isChecked():
                stack.setCurrentIndex(1)
            elif path_poly.isChecked():
                stack.setCurrentIndex(2)
            else:
                stack.setCurrentIndex(0)

        path_sketch.toggled.connect(_show_path)
        path_helix.toggled.connect(_show_path)
        path_poly.toggled.connect(_show_path)

        orientation = QComboBox()
        for key, label in _ORIENTATION_LABELS:
            orientation.addItem(label, key)
        current = edit.orientation or 'auto'
        for i in range(orientation.count()):
            if orientation.itemData(i) == current:
                orientation.setCurrentIndex(i)
                break
        direction = QLineEdit()
        direction.setPlaceholderText('x, y, z')
        if edit.binormal:
            direction.setText(', '.join(str(c) for c in edit.binormal))
        direction.setVisible(current == 'binormal')

        def _show_dir(index):
            direction.setVisible(orientation.itemData(index) == 'binormal')

        orientation.currentIndexChanged.connect(_show_dir)

        twist = QDoubleSpinBox()
        twist.setRange(-3600.0, 3600.0)
        twist.setValue(float(edit.twist_deg or 0.0))
        twist_note = QLabel('twist_law is code-only.')
        scale = QDoubleSpinBox()
        scale.setRange(1e-6, 1e6)
        scale.setValue(float(edit.scale or 1.0))

        form = QFormLayout()
        follow_chrome_gap(form, dialog)
        form.addRow('Profile', profile)
        path_row = QHBoxLayout()
        path_row.setObjectName('sweepPathRow')
        path_row.addWidget(path_sketch)
        path_row.addWidget(path_helix)
        path_row.addWidget(path_poly)
        path_box = QWidget()
        path_box.setLayout(path_row)
        form.addRow('Path', path_box)
        form.addRow('', stack)
        form.addRow('Orientation', orientation)
        form.addRow('Direction', direction)
        form.addRow('Twist (degrees)', twist)
        form.addRow('', twist_note)
        form.addRow('Scale (end)', scale)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)

        # The form scrolls; OK / Cancel stay outside it, so a frame the
        # screen clamps (533 px at 26 px / DPI 144) keeps both buttons.
        body = QWidget()
        body.setObjectName('sweepPlaceBody')
        body.setLayout(form)
        form.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setObjectName('sweepPlaceScroll')
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(body)
        # Preferred, not Expanding: an expanding child makes Qt cap a
        # fresh top-level open at 2/3 of the screen (355 px on 533).
        scroll.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)

        layout = QVBoxLayout(dialog)
        layout.addWidget(scroll, 1)
        layout.addWidget(buttons)

        self._dialog = dialog
        self._widgets = {
            'profile': profile,
            'path_sketch': path_sketch,
            'path_helix': path_helix,
            'path_poly': path_poly,
            'spine': spine,
            'radius': radius,
            'pitch': pitch,
            'turns': turns,
            'hand': hand,
            'end_radius': end_radius,
            'table': table,
            'orientation': orientation,
            'direction': direction,
            'twist': twist,
            'scale': scale,
        }
        return dialog

    def collect(self) -> SweepEdit:
        w = self._widgets
        if w.get('path_helix') is not None and w['path_helix'].isChecked():
            path_kind = 'helix'
        elif w.get('path_poly') is not None and w['path_poly'].isChecked():
            path_kind = 'polyline'
        else:
            path_kind = 'sketch'
        orientation = 'auto'
        if w.get('orientation') is not None:
            orientation = w['orientation'].currentData() or 'auto'
        binormal = ()
        if orientation == 'binormal' and w.get('direction') is not None:
            parts = [p.strip() for p in w['direction'].text().split(',')]
            if len(parts) == 3:
                try:
                    binormal = tuple(float(p) for p in parts)
                except ValueError:
                    binormal = ()
        points = []
        table = w.get('table')
        if table is not None:
            for row in range(table.rowCount()):
                coords = []
                for col in range(3):
                    item = table.item(row, col)
                    if item is None or not item.text().strip():
                        coords = []
                        break
                    try:
                        coords.append(float(item.text()))
                    except ValueError:
                        coords = []
                        break
                if coords:
                    points.append(tuple(coords))
        radius = _optional_float(w.get('radius'))
        pitch = _optional_float(w.get('pitch'))
        if path_kind == 'helix' and self._use_seed:
            # A cleared field takes the seed it showed, never 20 file units.
            radius = self._seed[0] if radius is None else radius
            pitch = self._seed[1] if pitch is None else pitch
        turns = _optional_float(w.get('turns'))
        end_radius = _optional_float(w.get('end_radius'))
        hand = 'right'
        if w.get('hand') is not None and w['hand'].currentIndex() == 1:
            hand = 'left'
        profile = self._edit.sketch_start
        if w.get('profile') is not None:
            profile = w['profile'].currentText()
        spine = self._edit.spine
        if w.get('spine') is not None:
            spine = w['spine'].currentText()
        twist_deg = 0.0
        if w.get('twist') is not None:
            twist_deg = float(w['twist'].value())
        scale = 1.0
        if w.get('scale') is not None:
            scale = float(w['scale'].value())
        return SweepEdit(
            name=self._edit.name or 'Sweep',
            length=self._edit.length,
            call_kind=self._edit.call_kind,
            sketch_start=profile,
            sketch_end=self._edit.sketch_end or profile,
            spine=spine,
            path_kind=path_kind,
            path_feature=self._edit.path_feature,
            orientation=orientation,
            twist_deg=twist_deg,
            scale=scale,
            binormal=binormal,
            helix_radius=radius,
            helix_pitch=pitch,
            helix_turns=turns,
            helix_hand=hand,
            helix_end_radius=end_radius,
            polyline_points=tuple(points),
            has_twist_law=self._edit.has_twist_law,
            creating=self._edit.creating,
        )


def _optional_float(widget) -> Optional[float]:
    if widget is None:
        return None
    text = widget.text().strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def ask_sweep_edit(parent, edit, *, unit: str = 'mm', sketches=()):
    """Modal form. None if the user cancels.

    A stored circle / two-section call uses :class:`SweepDialog`
    (length only). A helix, polyline, or create-form call uses
    :class:`SweepPlaceDialog`. ``sketches`` is the live sketch list
    for the place form; the length form ignores it.
    """
    from kenforma.geometry.sweep_path import STATUS_TWIST_LAW

    if getattr(edit, 'has_twist_law', False):
        if parent is not None and hasattr(parent, '_statusbar'):
            parent._statusbar.show_error(STATUS_TWIST_LAW)
        return None
    path_kind = getattr(edit, 'path_kind', 'sketch') or 'sketch'
    if path_kind in ('helix', 'polyline') or getattr(edit, 'creating', False):
        form = SweepPlaceDialog(
            parent, unit=unit, edit=edit, sketches=sketches,
            title=f"Edit {getattr(edit, 'name', 'sweep')}",
        )
        dialog = form._build()
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return form.collect()
    dialog = SweepDialog(
        parent,
        unit=unit,
        length=getattr(edit, 'length', None),
        sketch_start=getattr(edit, 'sketch_start', '') or '',
        sketch_end=getattr(edit, 'sketch_end', '') or '',
        spine=getattr(edit, 'spine', '') or '',
        title=f"Edit {getattr(edit, 'name', 'sweep')}",
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return SweepEdit(
        name=edit.name,
        length=dialog.length_magnitude(),
        call_kind=getattr(edit, 'call_kind', 'sweep'),
        sketch_start=getattr(edit, 'sketch_start', '') or '',
        sketch_end=getattr(edit, 'sketch_end', '') or '',
        spine=getattr(edit, 'spine', '') or '',
        path_kind=path_kind,
        path_feature=getattr(edit, 'path_feature', '') or '',
        orientation=getattr(edit, 'orientation', 'auto') or 'auto',
        twist_deg=getattr(edit, 'twist_deg', 0.0) or 0.0,
        scale=getattr(edit, 'scale', 1.0) or 1.0,
        binormal=getattr(edit, 'binormal', ()) or (),
    )


def ask_sweep_place(parent, *, unit: str = 'mm', sketches=(),
                    taken_names=()):
    """Place-sweep form. None if the user cancels."""
    edit = SweepEdit(name='Sweep', creating=True, path_kind='sketch')
    form = SweepPlaceDialog(
        parent, unit=unit, edit=edit, sketches=sketches, title=PALETTE_TITLE)
    dialog = form._build()
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return form.collect()


__all__ = (
    'ASSEMBLY_REFUSAL',
    'PALETTE_DESCRIPTION',
    'PALETTE_KEYWORDS',
    'PALETTE_STEM',
    'PALETTE_TITLE',
    'SweepDialog',
    'append_sweep_source',
    'ask_sweep_edit',
    'ask_sweep_place',
    'default_sweep_call_text',
    'format_sweep_call',
    'sweep_status_sentence',
    'STATUS_TWIST_MULTI_EDGE',
)
