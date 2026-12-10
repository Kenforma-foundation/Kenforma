"""
kenforma.ui.product_replace_face_dialog
=======================================
Keyboard-accessible Replace Face… form on :class:`ClearDialogBase`.

Qt. Apply is one existing source-undo write plus one rebuild.
Cancel / Esc leave source and the model unchanged. Geometry that
does not cut the solid is refused in preflight: OK stays off and
nothing is written. The face and surface seed from the live
``window.selection``; the note sits in a scroll area so OK / Cancel
stay on screen at large fonts (official FontChange then
``QTimer.singleShot(0, _fit_to_font)``).
"""

from __future__ import annotations

from typing import Callable, Optional

from kenforma.ui.picking import Refusal
from kenforma.ui.product_replace_face import (
    TITLE_REPLACE_FACE,
    UNCHANGED,
    apply_replace_face,
    apply_replace_face_to_window,
    current_source,
    list_solid_named_faces,
    list_surface_features,
    preflight_replace_face,
    replace_face_disabled_reason,
    seed_replace_face_from_selection,
    validate_replace_face_input,
)

CHECKING = 'Checking…'

try:
    from PyQt6.QtCore import QEvent, Qt, QTimer
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtWidgets import (
        QDialog, QFormLayout, QLabel, QLineEdit, QSizePolicy,
    )

    from kenforma.ui.product_clear_dialog_base import (
        ClearDialogBase,
        ElidedComboBox,
    )
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False
    ClearDialogBase = object


OBJECT_NAME = 'replaceFaceDialog'
_NOTE_EMPTY_HEIGHT = 36
_NOTE_BUTTON_GAP = 10
_DIALOG_MIN_WIDTH = 420


class ReplaceFaceDialog(ClearDialogBase):
    """Swap one solid named face for a surface body."""

    def __init__(
        self,
        parent=None,
        *,
        source: str = '',
        part=None,
        window=None,
        apply_edit: Optional[Callable] = None,
        source_get: Optional[Callable[[], str]] = None,
    ):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._window = window
        self._part = part if part is not None else getattr(
            window, '_last_part', None)
        self._base = source if source else (
            current_source(window) if window is not None else '')
        self._apply_edit = apply_edit
        self._source_get = source_get
        self._geo_key = None
        self._geo_error = ''
        self.setObjectName(OBJECT_NAME)
        self.setWindowTitle(TITLE_REPLACE_FACE)
        self._build()
        self._seed()
        self._remember_empty_min_height()
        self._apply_chrome()
        self._refresh_validity()

    def selected_face(self) -> str:
        return str(
            self._face.currentData() or self._face.currentText() or '')

    def selected_surface(self) -> str:
        return str(
            self._surface.currentData() or self._surface.currentText() or '')

    def name_text(self) -> str:
        return self._name.text()

    def set_face(self, ident: str) -> None:
        index = self._face.findData(ident)
        if index < 0:
            index = self._face.findText(ident)
        if index >= 0:
            self._face.setCurrentIndex(index)

    def set_surface(self, name: str) -> None:
        index = self._surface.findData(name)
        if index < 0:
            index = self._surface.findText(name)
        if index >= 0:
            self._surface.setCurrentIndex(index)

    def set_name(self, text: str) -> None:
        self._name.setText(text)

    def _combo(self, name: str, accessible: str, tip: str) -> ElidedComboBox:
        combo = ElidedComboBox()
        combo.setObjectName(name)
        combo.setAccessibleName(accessible)
        combo.setToolTip(tip)
        combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        return combo

    def _build(self) -> None:
        root, form = self._root_layout(), QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self._form = form
        self._face = self._combo(
            'replaceFaceFace', 'Face to replace',
            'A named face on a solid body. Surface-body faces are not listed.')
        face_label = QLabel('Face to &replace')
        face_label.setBuddy(self._face)
        form.addRow(face_label, self._face)
        self._surface = self._combo(
            'replaceFaceSurface', 'Replacement surface',
            'A surface body (surface_extrude or an open knit). '
            'Solids are not listed.')
        surface_label = QLabel('Replacement &surface')
        surface_label.setBuddy(self._surface)
        form.addRow(surface_label, self._surface)
        self._name = QLineEdit()
        self._name.setObjectName('replaceFaceName')
        self._name.setAccessibleName('Name')
        self._name.setPlaceholderText('Optional')
        self._name.setToolTip(
            'Optional feature name. Empty lets the kernel auto-name. '
            "The name cannot be 'part'.")
        name_label = QLabel('&Name')
        name_label.setBuddy(self._name)
        form.addRow(name_label, self._name)
        root.addLayout(form)
        self._install_note(
            root, name='replaceFaceNote', accessible='Replace Face status',
            scroll=True, selectable=True)
        root.addSpacing(_NOTE_BUTTON_GAP)
        self._install_buttons(
            root, ok_name='replaceFaceOk', cancel_name='replaceFaceCancel',
            ok_tooltip=(
                "Write one part.replace_face('Face', 'Surface') call "
                'and rebuild.'),
            cancel_tooltip='Close without writing source or rebuilding.')
        self.setTabOrder(self._face, self._surface)
        self.setTabOrder(self._surface, self._name)
        self.setTabOrder(self._name, self._ok)
        self.setTabOrder(self._ok, self._cancel)
        self._face.currentIndexChanged.connect(self._on_geometry_changed)
        self._surface.currentIndexChanged.connect(self._on_geometry_changed)
        self._name.textChanged.connect(self._on_name_changed)

    def _seed(self) -> None:
        for combo in (self._face, self._surface):
            combo.blockSignals(True)
            combo.clear()
        for ident in list_solid_named_faces(self._part):
            self._face.addItem(ident, ident)
        for name in list_surface_features(self._part):
            self._surface.addItem(name, name)
        face, surface = seed_replace_face_from_selection(
            self._part, self._window)
        # No first-row fallback for the face: an empty or unknown pick
        # leaves it unset and OK off. A single surface body is the
        # only possible answer, so it is preselected.
        self._face.setCurrentIndex(self._face.findData(face) if face else -1)
        if surface:
            self._surface.setCurrentIndex(self._surface.findData(surface))
        elif self._surface.count() == 1:
            self._surface.setCurrentIndex(0)
        else:
            self._surface.setCurrentIndex(-1)
        for combo in (self._face, self._surface):
            combo.blockSignals(False)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._refresh_validity(geometry=False)

    def _on_geometry_changed(self, *_args) -> None:
        self._geo_key = None
        self._geo_error = ''
        self._refresh_validity(geometry=True)

    def _on_name_changed(self, *_args) -> None:
        self._refresh_validity(geometry=False)

    def _refresh_validity(self, *, geometry: bool = True) -> None:
        spec, error, _field = self._collect()
        if not error and spec is not None:
            pre = self._geometry_error(spec, run=geometry)
            if pre:
                error = pre
                spec = None
        ok = not error and spec is not None
        if getattr(self, '_ok', None) is not None:
            self._ok.setEnabled(ok)
        if error:
            self.set_status(error)
        elif self._note_live or self._error or self._note.text():
            self.set_status('')
            self._note_live = False

    def _geometry_error(self, spec, *, run: bool) -> str:
        """OCC walk on face/surface change; reuse the result on name/OK."""
        key = (spec.face, spec.surface)
        if not run and self._geo_key == key:
            return self._geo_error
        if getattr(self, '_ok', None) is not None:
            self._ok.setEnabled(False)
        self.set_status(CHECKING, informational=True)
        pre = preflight_replace_face(self._part, spec)
        self._geo_key = key
        self._geo_error = pre
        return pre

    def set_status(self, text: str, *, informational: bool = False) -> None:
        super().set_status(text, informational=informational)
        if self.isVisible():
            # A grown note can push OK / Cancel past the screen bottom;
            # translate (and if needed scroll) the frame back on screen.
            # A second pass re-translates after the first pass shrank
            # the frame to the screen width.
            for _ in range(2):
                self._keep_frame_on_screen()
            self._fit_note_scroll_to_frame()

    def _fit_note_scroll_to_frame(self) -> None:
        """Shrink the note viewport (never the note label) to the frame.

        After the frame is capped to the screen, a tall note would
        otherwise squash the layout so OK / Cancel overlap the note.
        The label keeps its heightForWidth inside the scroll area, so
        every line stays reachable by scrolling.
        """
        scroll, note, layout = self._note_scroll, self._note, self.layout()
        if scroll is None or layout is None:
            return
        layout.activate()
        overflow = max(
            int(layout.totalMinimumSize().height()) - int(self.height()),
            int(scroll.geometry().bottom()) + 1 + _NOTE_BUTTON_GAP
            - int(self._buttons.geometry().top()))
        if overflow <= 0:
            return
        shrunk = max(24, int(scroll.height()) - overflow)
        scroll.setMinimumHeight(shrunk)
        scroll.setMaximumHeight(shrunk)
        needed = note.heightForWidth(max(note.width(), 1))
        if needed > 0:
            note.setMinimumHeight(needed)
            note.setMaximumHeight(16777215)
        layout.activate()

    def _live_source(self) -> str:
        if callable(self._source_get):
            return str(self._source_get() or '')
        if self._window is not None:
            return current_source(self._window)
        return self._base

    def _focus_field(self, field: str) -> None:
        widget = {
            'face': self._face,
            'surface': self._surface,
            'name': self._name,
        }.get(field)
        if widget is not None:
            widget.setFocus(Qt.FocusReason.OtherFocusReason)

    def _collect(self) -> tuple:
        return validate_replace_face_input(
            face=self.selected_face(),
            surface=self.selected_surface(),
            name=self.name_text(),
            part=self._part,
        )

    def commit(self) -> bool:
        """Validate, preflight, and write. False leaves the buffer alone."""
        live = self._live_source()
        spec, error, field = self._collect()
        if error:
            self.set_status(error)
            self._focus_field(field)
            if getattr(self, '_ok', None) is not None:
                self._ok.setEnabled(False)
            return False
        if spec is None:
            self.set_status(error or UNCHANGED)
            self._refresh_validity(geometry=False)
            return False
        pre = self._geometry_error(spec, run=False)
        if pre:
            self.set_status(pre)
            if getattr(self, '_ok', None) is not None:
                self._ok.setEnabled(False)
            return False
        if self._window is not None and self._apply_edit is None:
            edit = apply_replace_face_to_window(
                self._window, spec, geometry=False)
        else:
            edit = apply_replace_face(
                live, spec, part=self._part, geometry=False)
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

    def accept(self) -> None:
        if not self.commit():
            return
        # Skip ClearDialogBase.accept: it would commit (write) again.
        QDialog.accept(self)

    def reject(self) -> None:
        self._committed = False
        self._last_edit = None
        super().reject()

    def keyPressEvent(self, event: QKeyEvent):  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
            event.accept()
            return
        super().keyPressEvent(event)


def open_replace_face_dialog(window, *, exec_dialog: bool = True):
    """Palette entry: open the form bound to ``window``."""
    reason = replace_face_disabled_reason(window)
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
    dialog = ReplaceFaceDialog(
        parent=parent,
        window=window,
        source=current_source(window),
        part=getattr(window, '_last_part', None),
    )
    if window is not None:
        window._replace_face_dialog = dialog
    if exec_dialog and _QT:
        dialog.exec()
    return dialog


__all__ = (
    'CHECKING',
    'ReplaceFaceDialog',
    'open_replace_face_dialog',
)
