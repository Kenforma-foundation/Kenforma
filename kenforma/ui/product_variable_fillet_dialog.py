"""
kenforma.ui.product_variable_fillet_dialog
==========================================
Ctrl+K Variable Size Fillet… form on :class:`ClearDialogBase`.

The edge comes from the real ``window.selection`` (read-only here).
Stations are (position 0–1, radius) pairs, one pair per grid row, with
Add / Remove buttons sharing one form row, so the form has three rows
however many stations there are. Plain checks run on every keystroke;
the kernel check (``Part.fillet_variable`` on a copy, then a build of
the copy) runs debounced and again on OK if still pending, and OK
stays off until it passes. The note sits in a scroll area so OK /
Cancel stay on screen while the note keeps heightForWidth. OK is the
only write (one undo step); Cancel / Esc write nothing.
"""

from __future__ import annotations

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import (
    QFormLayout, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QSizePolicy, QWidget,
)
from PyQt6.QtCore import Qt

from kenforma.ui.picking import Refusal
from kenforma.ui.product_clear_dialog_base import (
    ClearDialogBase, dialog_parent, open_clear_dialog,
)
from kenforma.ui.product_pipe_run import unit_label
from kenforma.ui.product_surface_extend_dialog import SurfaceExtendDialog
from kenforma.ui.product_variable_fillet import (
    IGNORED, NEED_EDGE, TITLE_VARIABLE_FILLET, apply_variable_fillet_to_window,
    preflight_variable_fillet, seed_edge, seed_rows,
    validate_variable_fillet, variable_fillet_disabled_reason, window_unit,
)

OBJECT_NAME = 'VariableFilletDialog'
OK_TOOLTIP = 'Add the variable-radius fillet to the part (one undo step).'
READY_NOTE = 'Rounds {edge} through {n} stations, radius {lo} to {hi} {unit}.'
NOT_DRAWN = ('The 3D view does not draw variable fillets yet: it shows the '
             'sharp edge and a "not drawn" notice. STEP export and drawings '
             'use the real fillet.')
READER_8 = ('Saving a file with this fillet needs Kenforma file format 8 '
            'or newer to open it.')
CHECKING = 'Checking the fillet against the part\u2026'
NO_EDGE_SHOWN = 'None selected'
DEBOUNCE_MS = 400
MIN_WIDTH_13PX = 360


def _shown(value: float) -> str:
    return f'{float(value):g}'


def ready_note(spec) -> str:
    radii = [r for _u, r in spec.stations]
    head = READY_NOTE.format(
        edge=spec.edge, n=len(radii), lo=_shown(min(radii)),
        hi=_shown(max(radii)), unit=unit_label(spec.unit))
    return '\n'.join((head, NOT_DRAWN, READER_8))


class VariableFilletDialog(ClearDialogBase):
    """One ``part.fillet_variable(...)`` line. Create only."""

    # The extend form's screen-fit helpers call no ``super()``, so they
    # are shared as-is rather than copied (same ClearDialogBase hooks).
    _keep_bottom_edge = SurfaceExtendDialog._keep_bottom_edge
    _clamp_frame_to_available = SurfaceExtendDialog._clamp_frame_to_available
    _cap_note_scroll_to_screen = SurfaceExtendDialog._cap_note_scroll_to_screen

    def __init__(self, parent=None, *, window):
        super().__init__(parent)
        self._window = window
        self._part = getattr(window, '_last_part', None)
        self._unit = window_unit(window)
        self._kernel: dict = {}
        self._rows: list = []
        self.setObjectName(OBJECT_NAME)
        self.setWindowTitle(TITLE_VARIABLE_FILLET.rstrip('\u2026'))
        root, form = self._root_layout(), QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self._edge, ignored = seed_edge(window)
        self._edge_label = QLabel('\n'.join(
            [self._edge or NO_EDGE_SHOWN]
            + [IGNORED.format(pick=p) for p in ignored]))
        self._edge_label.setObjectName(OBJECT_NAME + 'Edge')
        self._edge_label.setAccessibleName('Picked edge')
        self._edge_label.setWordWrap(True)
        self._edge_label.setTextFormat(Qt.TextFormat.PlainText)
        self._edge_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        form.addRow(QLabel('Edge'), self._edge_label)

        self._grid_host = QWidget()
        self._grid = QGridLayout(self._grid_host)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.addWidget(QLabel('Position (0\u20131)'), 0, 0)
        self._grid.addWidget(
            QLabel(f'Radius ({unit_label(self._unit)})'), 0, 1)
        self._stations_label = QLabel('S&tations')
        form.addRow(self._stations_label, self._grid_host)

        self._add = QPushButton('&Add station')
        self._remove = QPushButton('&Remove station')
        self._add.setObjectName(OBJECT_NAME + 'Add')
        self._remove.setObjectName(OBJECT_NAME + 'Remove')
        pair = QHBoxLayout()
        pair.addWidget(self._add)
        pair.addWidget(self._remove)
        form.addRow(QLabel(''), pair)
        root.addLayout(form)

        self._install_note(
            root, name=OBJECT_NAME + 'Note',
            accessible=TITLE_VARIABLE_FILLET.rstrip('\u2026') + ' status',
            scroll=True, selectable=True)
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        self._install_buttons(root, ok_tooltip=OK_TOOLTIP)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(DEBOUNCE_MS)
        self._timer.timeout.connect(self.flush_check)
        self._add.clicked.connect(self.add_station)
        self._remove.clicked.connect(self.remove_station)
        for u, r in seed_rows(self._unit):
            self._append_row(u, r)
        self._remember_empty_min_height()
        self._apply_chrome()
        self._refresh_validity()
        self.resize(MIN_WIDTH_13PX,
                    max(1, int(self.minimumSizeHint().height())))

    # -- stations ------------------------------------------------------------

    def _append_row(self, u_text: str, r_text: str, at: int | None = None):
        u, r = QLineEdit(u_text), QLineEdit(r_text)
        for field in (u, r):
            field.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            field.textChanged.connect(self._refresh_validity)
        at = len(self._rows) if at is None else at
        self._rows.insert(at, (u, r))
        self._relay_rows()

    def _relay_rows(self) -> None:
        unit = unit_label(self._unit)
        for i, (u, r) in enumerate(self._rows, start=1):
            self._grid.addWidget(u, i, 0)
            self._grid.addWidget(r, i, 1)
            u.setAccessibleName(f'Position, station {i}')
            r.setAccessibleName(f'Radius ({unit}), station {i}')
        if self._rows:
            self._stations_label.setBuddy(self._rows[0][0])
        self._remove.setEnabled(len(self._rows) > 1)

    def station_texts(self) -> tuple:
        return tuple((u.text(), r.text()) for u, r in self._rows)

    def add_station(self) -> None:
        """A new station halfway between the last two, before the end."""
        rows, at = self.station_texts(), max(len(self._rows) - 1, 0)
        try:
            (u0, r0), (u1, r1) = [(float(a), float(b)) for a, b in rows[-2:]]
            u_text, r_text = _shown((u0 + u1) / 2), _shown((r0 + r1) / 2)
        except ValueError:
            u_text, r_text, at = '', '', len(self._rows)
        self._append_row(u_text, r_text, at)
        self._rows[at][0].setFocus()
        self._regrow()

    def remove_station(self) -> None:
        """Drop the focused station, else the one before the end (the
        last of two), so the 0 start stays."""
        if len(self._rows) <= 1:
            return
        at = next((i for i, pair in enumerate(self._rows)
                   if any(f.hasFocus() for f in pair)),
                  len(self._rows) - (2 if len(self._rows) > 2 else 1))
        for field in self._rows.pop(at):
            self._grid.removeWidget(field)
            field.deleteLater()
        self._relay_rows()
        self._regrow()

    def _regrow(self) -> None:
        """Re-fit after a row change; grow upward so OK / Cancel stay put."""
        frame = self.frameGeometry()
        bottom = frame.y() + frame.height() if self.isVisible() else None
        self.layout().activate()
        self.resize(self.width(), max(int(self.height()),
                                      int(self.minimumSizeHint().height())))
        self._anchored_bottom = bottom
        try:
            self._keep_bottom_edge()
        finally:
            self._anchored_bottom = None
        self._refresh_validity()

    # -- state ---------------------------------------------------------------

    def _parsed(self):
        """``(spec, note, ok, pending)``."""
        spec, error = validate_variable_fillet(
            self._edge, self.station_texts(), self._unit)
        if spec is None:
            return None, error or NEED_EDGE, False, False
        if spec not in self._kernel:
            return None, CHECKING, False, True
        refusal = self._kernel[spec]
        if refusal:
            return None, refusal, False, False
        return spec, ready_note(spec), True, False

    def flush_check(self) -> None:
        """Run the pending kernel check now (debounce end, or OK)."""
        self._timer.stop()
        spec, _error = validate_variable_fillet(
            self._edge, self.station_texts(), self._unit)
        if spec is not None and spec not in self._kernel:
            self._kernel[spec] = preflight_variable_fillet(self._part, spec)
            self._refresh_validity()

    def _refresh_validity(self, *_args) -> None:
        frame = self.frameGeometry()
        self._anchored_bottom = (
            frame.y() + frame.height() if self.isVisible() else None)
        try:
            spec, note, ok, pending = self._parsed()
            self.set_status(note or '', informational=bool(ok or pending))
            if getattr(self, '_ok', None) is not None:
                self._ok.setEnabled(bool(ok))
            if pending:
                self._timer.start()
            self._keep_bottom_edge()
            self._keep_frame_on_screen()
        finally:
            self._anchored_bottom = None

    # -- fit -----------------------------------------------------------------

    def _fit_note(self) -> None:
        super()._fit_note()
        if getattr(self, '_keeping_extend_frame', False):
            return
        self._keeping_extend_frame = True
        try:
            if self.isVisible():
                self._cap_note_scroll_to_screen()
                self._keep_frame_on_screen()
                self._cap_note_scroll_to_screen()
        finally:
            self._keeping_extend_frame = False

    def _keep_frame_on_screen(self) -> None:
        super()._keep_frame_on_screen()
        if not getattr(self, '_keeping_frame', False):
            self._clamp_frame_to_available()

    def _fill_scrolled_frame_body(self, max_w: int, max_h: int) -> None:
        super()._fill_scrolled_frame_body(max_w, max_h)
        body = getattr(self, '_body_scroll', None)
        if body is not None and int(body.minimumHeight()) > int(
                body.maximumHeight()):
            body.setMinimumHeight(max(0, int(body.maximumHeight())))

    # -- commit --------------------------------------------------------------

    def _selection(self):
        self.flush_check()
        spec, _note, ok, _pending = self._parsed()
        return spec if ok else None

    def _apply(self, selection):
        if selection is None:
            _spec, note, _ok, _pending = self._parsed()
            return Refusal(note or NEED_EDGE)
        # The kernel check already passed for exactly this spec.
        return apply_variable_fillet_to_window(
            self._window, selection, check=False)


def open_variable_fillet_dialog(window):
    """Disabled reason on the status bar, else the modal form."""
    reason = variable_fillet_disabled_reason(window)
    if reason:
        return open_clear_dialog(window, None, disabled_reason=reason)
    dialog = VariableFilletDialog(dialog_parent(window), window=window)
    return open_clear_dialog(window, dialog, disabled_reason='')

