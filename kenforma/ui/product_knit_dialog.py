"""
kenforma.ui.product_knit_dialog
===============================
Keyboard-accessible Knit Surfaces… form.

Qt. Live scoring is cheap (ticks, names, tolerance). One OCC
preflight runs on OK with a wait cursor and "Checking knit…"; a
kernel refusal keeps the dialog open. Cancel / Esc leave source and
the model unchanged. Surfaces start unticked. Make solid is off.
Tolerance seeds the API default and is not emitted when unchanged.
Already-knit inputs are omitted, with an "N bodies already knit" line.
"""

from __future__ import annotations

from typing import Callable, Optional

from kenforma.ui.drawing_context import plain_tooltip
from kenforma.ui.picking import Refusal
from kenforma.ui.product_knit import (
    CHECKING,
    SOLID_TIP,
    TITLE_KNIT,
    UNCHANGED,
    already_knit_line,
    apply_knit,
    apply_knit_to_window,
    current_source,
    document_length_unit,
    echo_tolerance_text,
    hidden_already_knit_count,
    knit_disabled_reason,
    length_unit_label,
    list_surface_bodies,
    seed_tolerance_text,
    validate_knit_input,
)

try:
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QColor, QKeyEvent, QPalette
    from PyQt6.QtWidgets import (
        QApplication, QCheckBox, QDialog, QDialogButtonBox, QFormLayout,
        QLabel, QLineEdit, QListWidget, QListWidgetItem, QSizePolicy,
        QVBoxLayout, QWidget,
    )
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False


def _theme_colors() -> dict[str, str]:
    from kenforma.ui.theme import chrome_tokens, current_theme

    theme = current_theme()
    tokens = chrome_tokens(theme)
    return {
        'bg': tokens['window'],
        'surface': tokens['surface'],
        'text': tokens['text'],
        'subtext': tokens['secondary'],
        'accent': tokens['accent'],
        'error': theme.hex('error'),
        'line': tokens['line'],
    }


def _refusal_ink(widget: QWidget) -> QColor:
    """Ink that stays ≥ 3:1 on the live Window, not the construct palette."""
    from kenforma.ui.theme import contrast_ratio, current_theme

    surfaces = []
    node = widget
    while node is not None:
        pal = node.palette()
        surfaces.append(pal.color(QPalette.ColorRole.Window).name())
        node = node.parentWidget()
    if not surfaces:
        surfaces.append('#FFFFFF')
    dark = '#8B1A1A'
    light = current_theme().error
    dark_min = min(contrast_ratio(dark, bg) for bg in surfaces)
    light_min = min(contrast_ratio(light, bg) for bg in surfaces)
    if light_min > dark_min:
        return QColor(light)
    return QColor(dark)


class KnitSurfacesDialog(QDialog if _QT else object):
    """Sew two or more surface bodies on one evaluated Part."""

    def __init__(
        self,
        parent=None,
        *,
        source: str = '',
        part=None,
        window=None,
        apply_edit: Optional[Callable] = None,
        source_get: Optional[Callable[[], str]] = None,
        unit: str = '',
    ):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._restyling = False
        self._window = window
        self._part = part if part is not None else getattr(
            window, '_last_part', None)
        self._base = source if source else (
            current_source(window) if window is not None else '')
        self._apply_edit = apply_edit
        self._source_get = source_get
        self._unit = unit or document_length_unit(self._base, self._part)
        self._unit_label = length_unit_label(self._unit)
        self._error = ''
        self._committed = False
        self._last_edit = None
        self._checking = False
        self._cancelled_in_check = False
        self._note_live = False
        self._refusal_hex = '#8B1A1A'
        self.setObjectName('knitSurfacesDialog')
        self.setModal(True)
        self.setWindowTitle(TITLE_KNIT)
        self._build()
        self._seed()
        self._refresh_validity()

    @property
    def last_error(self) -> str:
        return self._error

    @property
    def committed(self) -> bool:
        return self._committed

    @property
    def last_edit(self):
        return self._last_edit

    def ticked_names(self) -> list[str]:
        names = []
        for index in range(self._surfaces.count()):
            item = self._surfaces.item(index)
            if item is None:
                continue
            if item.checkState() == Qt.CheckState.Checked:
                ident = item.data(Qt.ItemDataRole.UserRole) or item.text()
                names.append(str(ident))
        return names

    def set_ticked(self, names) -> None:
        wanted = {str(name) for name in names or ()}
        self._surfaces.blockSignals(True)
        try:
            for index in range(self._surfaces.count()):
                item = self._surfaces.item(index)
                if item is None:
                    continue
                ident = item.data(Qt.ItemDataRole.UserRole) or item.text()
                if ident in wanted:
                    item.setCheckState(Qt.CheckState.Checked)
                else:
                    item.setCheckState(Qt.CheckState.Unchecked)
        finally:
            self._surfaces.blockSignals(False)
        self._refresh_validity()

    def make_solid(self) -> bool:
        return self._solid.isChecked()

    def set_make_solid(self, on: bool) -> None:
        self._solid.setChecked(bool(on))

    def tolerance_text(self) -> str:
        return self._tol.text()

    def set_tolerance(self, text: str) -> None:
        self._tol.setText(text)

    def name_text(self) -> str:
        return self._name.text()

    def set_name(self, text: str) -> None:
        self._name.setText(text)

    def echo_fields(self) -> None:
        """Strip-only echo of Tolerance. Never writes folded digits."""
        shown = echo_tolerance_text(self._tol.text())
        if shown != self._tol.text():
            self._tol.setText(shown)

    def _apply_chrome(self) -> None:
        if getattr(self, '_restyling', False):
            return
        self._restyling = True
        try:
            colors = _theme_colors()
            pal = self.palette()
            pal.setColor(QPalette.ColorRole.Window, QColor(colors['bg']))
            pal.setColor(QPalette.ColorRole.WindowText, QColor(colors['text']))
            pal.setColor(QPalette.ColorRole.Base, QColor(colors['surface']))
            pal.setColor(QPalette.ColorRole.Text, QColor(colors['text']))
            self.setPalette(pal)
            self.setAutoFillBackground(True)
            ink = _refusal_ink(self)
            self._refusal_hex = ink.name()
            self.setStyleSheet(
                f'QDialog#knitSurfacesDialog {{'
                f' background-color: {colors["bg"]}; color: {colors["text"]}; }}'
                f'QLabel {{ color: {colors["text"]}; }}'
                f'QLabel#knitNote {{ color: {self._refusal_hex}; '
                f'font-weight: 600; }}'
                f'QCheckBox {{ color: {colors["text"]}; }}'
                f'QListWidget#knitSurfaces {{'
                f' background: {colors["surface"]}; color: {colors["text"]}; }}'
            )
            if getattr(self, '_note', None) is not None:
                self._paint_refusal_ink()
        finally:
            self._restyling = False

    def changeEvent(self, event):  # noqa: N802
        super().changeEvent(event)
        if not _QT or event is None:
            return
        from PyQt6.QtCore import QEvent
        if event.type() == QEvent.Type.StyleChange:
            self._apply_chrome()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._paint_refusal_ink()
        self._fit_wrapped_labels()
        self._refresh_validity()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit_wrapped_labels()

    def _build(self) -> None:
        self._apply_chrome()
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        surfaces_label = QLabel('&Surfaces')
        surfaces_label.setObjectName('knitSurfacesLabel')
        self._surfaces = QListWidget()
        self._surfaces.setObjectName('knitSurfaces')
        self._surfaces.setAccessibleName('Surfaces')
        self._surfaces.setToolTip(
            'Tick two or more surface bodies to sew. Names are written '
            'in feature-tree order.')
        self._surfaces.itemChanged.connect(self._on_fields_changed)
        surfaces_label.setBuddy(self._surfaces)
        root.addWidget(surfaces_label)
        root.addWidget(self._surfaces, 1)

        form = QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self._solid = QCheckBox('Make solid')
        self._solid.setObjectName('knitMakeSolid')
        self._solid.setAccessibleName('Make solid')
        self._solid.setToolTip(SOLID_TIP)
        self._solid.setChecked(False)
        self._solid.toggled.connect(self._on_fields_changed)
        form.addRow('', self._solid)

        self._tol = QLineEdit()
        self._tol.setObjectName('knitTolerance')
        self._tol.setAccessibleName(f'Tolerance ({self._unit_label})')
        self._tol.setToolTip(
            f'Sew gap in {self._unit_label}. 0 is allowed. The API '
            'default is omitted from the call.')
        self._tol.textChanged.connect(self._on_fields_changed)
        self._tol.editingFinished.connect(self._echo_tolerance)
        tol_label = QLabel(f'&Tolerance ({self._unit_label})')
        tol_label.setBuddy(self._tol)
        form.addRow(tol_label, self._tol)

        self._name = QLineEdit()
        self._name.setObjectName('knitName')
        self._name.setAccessibleName('Name')
        self._name.setPlaceholderText('Optional')
        self._name.setToolTip(
            'Optional feature name. Empty lets the kernel auto-name.')
        self._name.textChanged.connect(self._on_fields_changed)
        name_label = QLabel('&Name')
        name_label.setBuddy(self._name)
        form.addRow(name_label, self._name)
        root.addLayout(form)

        self._note = QLabel('')
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        self._note.setObjectName('knitNote')
        self._note.setWordWrap(True)
        self._note.setMinimumHeight(36)
        self._note.setMaximumHeight(16777215)
        self._note.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self._note.setAccessibleName('Knit Surfaces status')
        root.addWidget(self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        self._ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        self._ok.setObjectName('knitOk')
        self._cancel.setObjectName('knitCancel')
        self._ok.setDefault(True)
        self._ok.setToolTip(
            'Write one part.knit call and rebuild.')
        self._cancel.setToolTip('Close without writing source or rebuilding.')
        self._ok.clicked.connect(self.accept)
        self._cancel.clicked.connect(self.reject)
        root.addWidget(buttons)
        self._buttons = buttons

        self.setTabOrder(self._surfaces, self._solid)
        self.setTabOrder(self._solid, self._tol)
        self.setTabOrder(self._tol, self._name)
        self.setTabOrder(self._name, self._ok)
        self.setTabOrder(self._ok, self._cancel)
        self.resize(460, 420)
        self._fit_wrapped_labels()

    def _seed(self) -> None:
        self._load_surfaces()
        self._tol.setText(seed_tolerance_text(self._unit))
        self._solid.setChecked(False)

    def _load_surfaces(self) -> None:
        self._surfaces.blockSignals(True)
        try:
            self._surfaces.clear()
            for name in list_surface_bodies(self._part):
                item = QListWidgetItem(name)
                item.setData(Qt.ItemDataRole.UserRole, name)
                item.setFlags(
                    item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Unchecked)
                item.setToolTip(plain_tooltip(
                    f'{name} is a surface body. Tick it to include it in the knit.'))
                self._surfaces.addItem(item)
        finally:
            self._surfaces.blockSignals(False)

    def _on_fields_changed(self, *_args) -> None:
        self._refresh_validity()

    def _echo_tolerance(self) -> None:
        self.echo_fields()

    def _already_knit_note(self) -> str:
        return already_knit_line(hidden_already_knit_count(self._part))

    def _refresh_validity(self) -> None:
        spec, error, _field = self._collect()
        ok = not error and spec is not None
        if getattr(self, '_ok', None) is not None:
            self._ok.setEnabled(ok)
        extra = self._already_knit_note()
        if error:
            self.set_status('\n'.join(x for x in (extra, error) if x))
        elif extra:
            self.set_status(extra)
        elif self._note_live or self._error:
            self.set_status('')
            self._note_live = False

    def _fit_wrapped_labels(self) -> None:
        if not _QT or getattr(self, '_fitting', False):
            return
        self._fitting = True
        try:
            label = getattr(self, '_note', None)
            if label is None:
                return
            width = max(1, label.width())
            hfw = label.heightForWidth(width)
            if hfw > 0:
                label.setMinimumHeight(hfw)
            hint = self.sizeHint()
            need = min(max(self.height(), hint.height()), 720)
            if need > self.height():
                self.resize(max(self.width(), 460), need)
        finally:
            self._fitting = False

    def _paint_refusal_ink(self) -> None:
        if getattr(self, '_note', None) is None:
            return
        ink = _refusal_ink(self)
        self._refusal_hex = ink.name()
        self._note.setStyleSheet(
            f'color: {self._refusal_hex}; font-weight: 600;')

    def set_status(self, text: str) -> None:
        self._error = text or ''
        if self._error:
            self._note_live = True
        self._note.setText(self._error)
        self._note.setToolTip(plain_tooltip(self._error))
        self._paint_refusal_ink()
        self._fit_wrapped_labels()

    def _live_source(self) -> str:
        if callable(self._source_get):
            return str(self._source_get() or '')
        if self._window is not None:
            return current_source(self._window)
        return self._base

    def _focus_field(self, field: str) -> None:
        widget = {
            'surfaces': self._surfaces,
            'tolerance': self._tol,
            'name': self._name,
        }.get(field)
        if widget is not None:
            widget.setFocus(Qt.FocusReason.OtherFocusReason)

    def _collect(self) -> tuple:
        return validate_knit_input(
            ticked=self.ticked_names(),
            solid=self.make_solid(),
            tol_text=self.tolerance_text(),
            name=self.name_text(),
            length_unit=self._unit,
            part=self._part,
        )

    def _begin_check(self) -> None:
        if _QT:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        self.set_status(CHECKING)
        note = getattr(self, '_note', None)
        if note is not None:
            note.repaint()
        self.repaint()
        if _QT:
            QApplication.processEvents()

    def _end_check(self) -> None:
        note = getattr(self, '_note', None)
        if note is not None and note.text() == CHECKING:
            self.set_status('')
        if _QT:
            QApplication.restoreOverrideCursor()

    def commit(self) -> bool:
        """Validate, preflight, and write. False leaves the buffer alone."""
        if self._checking:
            return False
        live = self._live_source()
        spec, error, field = self._collect()
        if error:
            self.set_status(error)
            self._focus_field(field)
            return False
        if spec is None:
            self.set_status(error or UNCHANGED)
            self._refresh_validity()
            return False
        self._checking = True
        self._cancelled_in_check = False
        self._begin_check()
        try:
            if self._cancelled_in_check:
                return False
            if self._window is not None and self._apply_edit is None:
                edit = apply_knit_to_window(self._window, spec)
            else:
                edit = apply_knit(live, spec, part=self._part)
                if not isinstance(edit, Refusal) and callable(self._apply_edit):
                    ok = self._apply_edit(edit)
                    if ok is False:
                        self.set_status(UNCHANGED)
                        return False
            if isinstance(edit, Refusal):
                self.set_status(str(edit))
                return False
            self._last_edit = edit
            self._committed = True
            self.set_status('')
            return True
        finally:
            self._checking = False
            self._end_check()

    def accept(self) -> None:
        if not self.commit():
            return
        super().accept()

    def reject(self) -> None:
        if self._checking:
            self._cancelled_in_check = True
        self._committed = False
        self._last_edit = None
        super().reject()

    def keyPressEvent(self, event: QKeyEvent):  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
            event.accept()
            return
        super().keyPressEvent(event)


def open_knit_dialog(window, *, exec_dialog: bool = True):
    """Palette entry: open the form bound to ``window``."""
    reason = knit_disabled_reason(window)
    if reason:
        bar = getattr(window, '_statusbar', None)
        show = getattr(bar, 'show_error', None)
        if callable(show):
            show(reason)
        return None
    parent = None
    if _QT:
        from PyQt6.QtWidgets import QWidget
        if isinstance(window, QWidget):
            parent = window
    dialog = KnitSurfacesDialog(
        parent=parent,
        window=window,
        source=current_source(window),
        part=getattr(window, '_last_part', None),
    )
    if window is not None:
        window._knit_dialog = dialog
    if exec_dialog and _QT:
        dialog.exec()
    return dialog


__all__ = (
    'KnitSurfacesDialog',
    'open_knit_dialog',
)
