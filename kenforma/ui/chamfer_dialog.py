"""
kenforma.ui.chamfer_dialog
==========================
The small chamfer form — distance, plus the face / edges the call
already names or the face / edge the menu just picked. Not a
SolidWorks Property Manager clone.

Place adds a Type selector (Edge Chamfer / Vertex Chamfer) on this
same dialog. Ordinary Edge Chamfer keeps the existing fields and
return record. Vertex Chamfer collects a named vertex or XYZ
coordinates plus three distances and emits ``part.chamfer_vertex``.
Edit of that advanced call is a read-only explanation — this slice
does not rewrite it as an ordinary distance.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.feature_edit.ChamferEdit` (edit) or
:class:`~kenforma.ui.rounding_place.RoundingPlacement` (place);
this widget only collects the distance. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_chamfer_edit`` /
``_ask_chamfer_place``.
"""

from __future__ import annotations

import math
from typing import Optional

from PyQt6.QtCore import QEvent, QTimer, Qt
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
    QLabel, QLineEdit, QVBoxLayout, QWidget,
)

from kenforma.ui._numeric_text import decimal_comma_hint, normalize_numeric_text
from kenforma.ui.fillet_dialog import (
    SCHEMATIC_TIP, _RoleSchematic, _apply_wrapping_note_policy,
    _author_rounding_value_focus, _defer_gap_above_buttons, _fit_wrapping_note,
    _qt_parent, _show_if_session_owner, _unit_for_dialog,
)
from kenforma.ui.dialog_row_fit import RowFitMixin, fit_dialog_to_rows
from kenforma.ui.form_gap import follow_chrome_gap
from kenforma.ui.rounding_place import (
    NONFINITE_MAGNITUDE,
    ROLE_NOT_A_VERTEX,
    VARIANT_VERTEX,
    VERTEX_NEEDS_DISTANCES,
    VERTEX_NEEDS_SELECTOR,
    detect_advanced_edit,
    host_is_stale,
    snapshot_host_source,
    snapshot_host_token,
)


TYPE_EDGE_CHAMFER = 'Edge Chamfer'
TYPE_VERTEX_CHAMFER = 'Vertex Chamfer'

VERTEX_CHAMFER_TIP = (
    'Type a <face>.vertex_N identifier, or XYZ coordinates as length '
    'values in the file unit. This viewport has no vertex-pick carrier '
    'and this slice does not add vertex highlighting. Face picks do not '
    'fill the vertex slot.')
EDGE_CHAMFER_TIP = (
    'Ordinary chamfer of a named edge or a whole face. Equal distance, '
    'two distances, or distance and angle.')


class ChamferDialog(RowFitMixin, QDialog):
    """Distance plus the existing selector, pre-filled from the file."""

    _preview_scroll_name = 'chamferPreviewScroll'

    def __init__(self, parent: Optional[QWidget] = None, *,
                 unit: str = 'mm', distance: Optional[float] = None,
                 selector=(), title: str = 'Edit chamfer',
                 taken_names=None, mode: str = '',
                 distance2: Optional[float] = None,
                 angle: Optional[float] = None, flip: bool = False,
                 for_place: bool = False,
                 read_only_reason: str = '',
                 source_snapshot: str = '',
                 document_token=None,
                 selection_snapshot: str = ''):
        super().__init__(parent)
        self.setWindowTitle(title)
        unit, unit_refusal = _unit_for_dialog(source_snapshot, fallback=unit)
        self._unit = unit
        self._unit_refusal = unit_refusal
        self._for_place = bool(for_place)
        self._read_only_reason = str(read_only_reason or '')
        self._source_snapshot = source_snapshot or ''
        self._document_token = document_token
        self._selection_snapshot = selection_snapshot or ''
        self._place_title = title
        self._committed = False
        self._initial_value_focus_done = False

        from kenforma.ui.feature_edit import format_rounding_selector
        self._selector = QLabel(format_rounding_selector(selector))
        self._selector.setWordWrap(True)
        self._selector.setObjectName('chamferSelectorNote')
        self._selector.setTextFormat(Qt.TextFormat.PlainText)

        self._distance = QLineEdit()
        self._distance.setPlaceholderText(f'Distance ({unit})')
        if distance is not None:
            self._distance.setText(f'{distance:g}')
        self._distance_initial = self._distance.text()

        self._note = QLabel('')
        self._note.setWordWrap(True)
        self._note.setObjectName('chamferDistanceNote')
        _apply_wrapping_note_policy(self._note)
        self._fitting_note = False

        self._mode = QComboBox()
        self._mode.setObjectName('chamferMode')
        self._mode.addItems((
            'Equal distance', 'Two distances', 'Distance and angle'))
        self._second = QLineEdit()
        self._second.setObjectName('chamferSecond')
        self._second.setPlaceholderText(f'Second distance ({unit})')
        self._flip = QCheckBox('Flip side')
        self._flip.setObjectName('chamferFlip')
        self._flip.setEnabled(False)
        mode_index = {
            'equal': 0, 'distance-distance': 1, 'distance-angle': 2,
        }.get(mode, 0)
        self._mode.setCurrentIndex(mode_index)
        if mode_index == 2 and angle is not None:
            self._second.setText(f'{angle:g}')
        elif mode_index == 1 and distance2 is not None:
            self._second.setText(f'{distance2:g}')
        self._second_initial = self._second.text()
        self._flip.setChecked(bool(flip) and mode_index != 0)
        self._mode.currentIndexChanged.connect(self._sync_mode)
        self._edges = list(selector or ())

        self._type = QComboBox()
        self._type.setObjectName('chamferType')
        self._type.addItem(TYPE_EDGE_CHAMFER, '')
        self._type.addItem(TYPE_VERTEX_CHAMFER, VARIANT_VERTEX)
        self._type.setToolTip(EDGE_CHAMFER_TIP)
        self._type_label = QLabel('Type')

        self._vertex = QLineEdit()
        self._vertex.setObjectName('chamferVertex')
        self._vertex.setPlaceholderText('Box.top.vertex_0')
        self._vertex.setToolTip(VERTEX_CHAMFER_TIP)
        self._vertex_label = QLabel('Vertex')
        self._x = QLineEdit()
        self._x.setObjectName('chamferX')
        self._y = QLineEdit()
        self._y.setObjectName('chamferY')
        self._z = QLineEdit()
        self._z.setObjectName('chamferZ')
        self._x_label = QLabel(f'X ({unit})')
        self._y_label = QLabel(f'Y ({unit})')
        self._z_label = QLabel(f'Z ({unit})')
        for field in (self._x, self._y, self._z):
            field.setPlaceholderText(f'Coordinate ({unit})')
            field.setToolTip(VERTEX_CHAMFER_TIP)
        self._d1 = QLineEdit()
        self._d1.setObjectName('chamferD1')
        self._d2 = QLineEdit()
        self._d2.setObjectName('chamferD2')
        self._d3 = QLineEdit()
        self._d3.setObjectName('chamferD3')
        self._d1_label = QLabel(f'Distance 1 ({unit})')
        self._d2_label = QLabel(f'Distance 2 ({unit})')
        self._d3_label = QLabel(f'Distance 3 ({unit})')
        for field in (self._d1, self._d2, self._d3):
            field.setPlaceholderText(f'Distance ({unit})')
            field.setToolTip(VERTEX_CHAMFER_TIP)

        self._schematic = _RoleSchematic(self)
        self._schematic_natural_height = self._schematic.minimumHeight()
        self._preview = QLabel(
            f'Schematic — not OCC geometry. Distances in {unit}.')
        self._preview.setWordWrap(True)
        self._preview.setObjectName('chamferPreviewNote')
        self._preview.setTextFormat(Qt.TextFormat.PlainText)
        self._preview.setToolTip(SCHEMATIC_TIP)
        self._preview_scroll = None

        form = QFormLayout()
        follow_chrome_gap(form, self)
        form.addRow(self._type_label, self._type)
        self._selector_label = QLabel('Faces / edges')
        form.addRow(self._selector_label, self._selector)
        self._mode_label = QLabel('Mode')
        form.addRow(self._mode_label, self._mode)
        self._distance_label = QLabel(f'Distance ({unit})')
        form.addRow(self._distance_label, self._distance)
        self._second_label = QLabel('Second')
        form.addRow(self._second_label, self._second)
        form.addRow('', self._flip)
        form.addRow(self._vertex_label, self._vertex)
        form.addRow(self._x_label, self._x)
        form.addRow(self._y_label, self._y)
        form.addRow(self._z_label, self._z)
        form.addRow(self._d1_label, self._d1)
        form.addRow(self._d2_label, self._d2)
        form.addRow(self._d3_label, self._d3)
        form.addRow('', self._schematic)
        form.addRow('', self._preview)
        form.addRow('', self._note)
        self._form = form
        self._sync_mode()
        self._type.currentIndexChanged.connect(self._sync_type)
        for field in (
                self._vertex, self._x, self._y, self._z,
                self._d1, self._d2, self._d3, self._distance):
            field.textChanged.connect(self._refresh_preview)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self._buttons = buttons
        self._ok = buttons.button(QDialogButtonBox.StandardButton.Ok)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

        self._name_field = None
        if taken_names is not None:
            from kenforma.ui.feature_name_field import FeatureNameField
            self._name_field = FeatureNameField(
                self, form, buttons, taken_names, allow_blank=True)

        self.setTabOrder(self._type, self._vertex)
        self.setTabOrder(self._vertex, self._x)
        self.setTabOrder(self._x, self._y)
        self.setTabOrder(self._y, self._z)
        self.setTabOrder(self._z, self._d1)
        self.setTabOrder(self._d1, self._d2)
        self.setTabOrder(self._d2, self._d3)
        self.setTabOrder(self._d3, self._distance)

        if self._read_only_reason:
            self._set_note(self._read_only_reason)
            if self._ok is not None:
                self._ok.setEnabled(False)
            self._type.setEnabled(False)
            self._distance.setReadOnly(True)
            self._second.setReadOnly(True)
            self._mode.setEnabled(False)
            self._flip.setEnabled(False)

        self._sync_type()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._initial_value_focus_done:
            self._initial_value_focus_done = True
            self._focus_first_value_field(ignore_combo=True)
            QTimer.singleShot(0, self._focus_first_value_field_if_idle)
        self._ensure_note_height()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._ensure_note_height()

    def _set_note(self, text: str) -> None:
        self._note.setText(text)
        self._ensure_note_height()

    def _ensure_note_height(self) -> None:
        _fit_wrapping_note(self, self._note)

    def _value_focus_candidates(self):
        variant = self._current_variant()
        if variant == VARIANT_VERTEX:
            return (self._d1, self._d2, self._d3)
        return (self._distance, self._second)

    def _focus_first_value_field(self, *, preserve_current: bool = False,
                                 ignore_combo: bool = False) -> None:
        try:
            _author_rounding_value_focus(
                self, self._value_focus_candidates(),
                preserve_current=preserve_current,
                ignore_combo=ignore_combo)
        except RuntimeError:
            return

    def _focus_first_value_field_if_idle(self) -> None:
        self._focus_first_value_field(
            preserve_current=True, ignore_combo=True)

    def _current_variant(self) -> str:
        if not self._for_place:
            return ''
        return str(self._type.currentData() or '')

    def _sync_type(self, *_args) -> None:
        variant = self._current_variant()
        place = self._for_place and not self._read_only_reason
        self._type_label.setVisible(place)
        self._type.setVisible(place)
        vertex = variant == VARIANT_VERTEX
        ordinary = not vertex
        self._selector.setVisible(ordinary)
        self._selector_label.setVisible(ordinary)
        self._mode.setVisible(ordinary)
        self._mode_label.setVisible(ordinary)
        self._distance_label.setVisible(ordinary)
        self._distance.setVisible(ordinary)
        self._second_label.setVisible(ordinary)
        self._second.setVisible(ordinary)
        self._flip.setVisible(ordinary)
        for widget in (
                self._vertex, self._vertex_label, self._x, self._x_label,
                self._y, self._y_label, self._z, self._z_label,
                self._d1, self._d1_label, self._d2, self._d2_label,
                self._d3, self._d3_label):
            widget.setVisible(vertex)
        show_preview = place
        self._schematic.setVisible(show_preview)
        self._preview.setVisible(show_preview)
        if self._preview_scroll is not None:
            self._preview_scroll.setVisible(show_preview)
        if vertex:
            self._type.setToolTip(VERTEX_CHAMFER_TIP)
            self.setWindowTitle(TYPE_VERTEX_CHAMFER)
            self._schematic.set_mode('vertex')
        else:
            self._type.setToolTip(EDGE_CHAMFER_TIP)
            if place:
                self.setWindowTitle(self._place_title)
            self._schematic.set_mode('edge')
            self._sync_mode()
        self._refresh_preview()
        self._focus_first_value_field()
        # Once the shown / hidden rows and the preview text are laid out.
        QTimer.singleShot(0, self._fit_to_type)

    def _fit_to_type(self) -> None:
        # A shown dialog only ever grows on its own: after a Type change
        # or a chrome font change, fit it to the rows now shown.
        fit_dialog_to_rows(self)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            # After every row has the new font (Qt sends the change to the
            # dialog and its rows in no fixed order), as Fillet does.
            QTimer.singleShot(0, self._fit_to_type)

    def _refresh_preview(self, *_args) -> None:
        unit = self._unit
        if self._current_variant() == VARIANT_VERTEX:
            vertex = self._vertex.text().strip() or 'XYZ'
            self._preview.setText(
                f'Schematic — not OCC geometry. Vertex Chamfer at {vertex}: '
                f'{self._d1.text().strip() or "?"} / '
                f'{self._d2.text().strip() or "?"} / '
                f'{self._d3.text().strip() or "?"} {unit}. '
                f'No vertex picking in this viewport.')
            return
        self._preview.setText(
            f'Schematic — not OCC geometry. Edge Chamfer distance '
            f'{self._distance.text().strip() or "(empty)"} {unit}.')

    def _chosen_name(self) -> str:
        if self._name_field is None:
            return ''
        return self._name_field.text()

    def distance_magnitude(self) -> Optional[float]:
        text = normalize_numeric_text(self._distance.text())
        if not text:
            return None
        try:
            value = float(text)
        except ValueError:
            return None
        if value <= 0.0:
            return None
        return value

    def _positive_finite(self, field: QLineEdit) -> Optional[float]:
        text = normalize_numeric_text(field.text())
        if not text:
            return None
        try:
            value = float(text)
        except ValueError:
            return None
        if not math.isfinite(value) or value <= 0.0:
            return None
        return value

    def _sync_mode(self) -> None:
        if self._current_variant() == VARIANT_VERTEX:
            return
        asymmetric = self._mode.currentIndex() != 0
        self._second.setEnabled(asymmetric)
        self._flip.setEnabled(asymmetric)
        if self._mode.currentIndex() == 2:
            self._second.setPlaceholderText('Angle (degree)')
        else:
            self._second.setPlaceholderText(f'Second distance ({self._unit})')
        if not asymmetric:
            self._flip.setChecked(False)

    def mode_name(self) -> str:
        return ('equal', 'distance-distance', 'distance-angle')[
            self._mode.currentIndex()]

    def second_magnitude(self):
        if self._mode.currentIndex() == 0:
            return None
        text = normalize_numeric_text(self._second.text())
        if not text:
            return None
        try:
            value = float(text)
        except ValueError:
            return None
        if value <= 0.0:
            return None
        return value

    def filter_hit(self, hit):
        ident = hit if isinstance(hit, str) else getattr(hit, 'identifier', '')
        if self._current_variant() == VARIANT_VERTEX:
            return VERTEX_CHAMFER_TIP
        if not ident or '.' not in str(ident):
            return 'Chamfer takes a named edge or a named face.'
        return None

    def preview_hit(self, hit) -> None:
        if self._current_variant() == VARIANT_VERTEX:
            self.set_status(VERTEX_CHAMFER_TIP)
            return
        ident = hit if isinstance(hit, str) else getattr(hit, 'identifier', '')
        self._edges = [ident]
        from kenforma.ui.feature_edit import format_rounding_selector
        self._selector.setText(format_rounding_selector((ident,)))

    def set_status(self, text: str) -> None:
        self._set_note(text)

    def cancel(self) -> None:
        """Esc or a second pick session. Write nothing."""
        self.reject()

    def done(self, result: int) -> None:
        from kenforma.ui.pick_session import release
        release(self)
        self._initial_value_focus_done = False
        super().done(result)

    def _stale_message(self) -> str:
        host = getattr(self, '_stale_host', None)
        if host is None:
            host = self.parent()
        return host_is_stale(
            host,
            source_snapshot=self._source_snapshot,
            document_token=self._document_token,
            selection_snapshot=self._selection_snapshot,
        )

    def commit_error(self) -> str:
        if self._read_only_reason:
            return self._read_only_reason
        if self._unit_refusal is not None:
            return self._unit_refusal.message
        stale = self._stale_message()
        if stale:
            return stale
        if self._current_variant() == VARIANT_VERTEX:
            return self._vertex_error()
        hint = decimal_comma_hint(self._distance.text())
        if hint is not None:
            return hint
        if self.distance_magnitude() is None:
            return f'Chamfer needs a distance in {self._unit}.'
        if self._mode.currentIndex() != 0:
            hint = decimal_comma_hint(self._second.text())
            if hint is not None:
                return hint
            if self.second_magnitude() is None:
                return 'That chamfer mode needs a second distance or an angle.'
        if self._name_field is not None:
            problem = self._name_field.problem()
            if problem:
                return problem
        return ''

    def _vertex_error(self) -> str:
        from kenforma.geometry.vertex import is_vertex_identifier
        vertex = self._vertex.text().strip()
        xyz = (self._x.text().strip(), self._y.text().strip(),
               self._z.text().strip())
        has_xyz = any(xyz)
        if vertex and not is_vertex_identifier(vertex):
            return ROLE_NOT_A_VERTEX
        if not vertex and not all(xyz):
            if has_xyz:
                return VERTEX_NEEDS_SELECTOR
            return VERTEX_NEEDS_SELECTOR
        if has_xyz and vertex:
            # Named vertex wins; XYZ is the alternate form.
            pass
        if has_xyz and not vertex:
            for field in (self._x, self._y, self._z):
                hint = decimal_comma_hint(field.text())
                if hint is not None:
                    return hint
                text = normalize_numeric_text(field.text())
                try:
                    value = float(text)
                except ValueError:
                    return VERTEX_NEEDS_SELECTOR
                if not math.isfinite(value):
                    return NONFINITE_MAGNITUDE
        for field in (self._d1, self._d2, self._d3):
            if self._positive_finite(field) is None:
                hint = decimal_comma_hint(field.text())
                if hint is not None:
                    return hint
                text = normalize_numeric_text(field.text())
                if text:
                    try:
                        value = float(text)
                    except ValueError:
                        value = None
                    if value is not None and not math.isfinite(value):
                        return NONFINITE_MAGNITUDE
                return VERTEX_NEEDS_DISTANCES
        return ''

    def ordinary_placement(self, edge: str):
        from kenforma.ui.rounding_place import RoundingPlacement
        distance2 = None
        angle = None
        if self.mode_name() == 'distance-distance':
            distance2 = self.second_magnitude()
        elif self.mode_name() == 'distance-angle':
            angle = self.second_magnitude()
        return RoundingPlacement(
            kind='chamfer',
            edge=edge,
            magnitude=self.distance_magnitude(),
            name=self._chosen_name(),
            distance2=distance2,
            angle=angle,
            flip=bool(self._flip.isChecked()),
        )

    def modeless_ordinary_placement(self, edge: str):
        from kenforma.ui.rounding_place import RoundingPlacement
        if self.distance_magnitude() is None:
            return None
        edges = list(self._edges) or ([edge] if edge else [])
        if not edges:
            return None
        distance2 = None
        angle = None
        if self.mode_name() == 'distance-distance':
            distance2 = self.second_magnitude()
        elif self.mode_name() == 'distance-angle':
            angle = self.second_magnitude()
        return RoundingPlacement(
            kind='chamfer',
            edge=edges[0],
            magnitude=self.distance_magnitude(),
            name=self._chosen_name(),
            distance2=distance2,
            angle=angle,
            flip=bool(self._flip.isChecked()),
        )

    def placement(self):
        from kenforma.ui.rounding_place import RoundingPlacement
        if self.commit_error():
            return None
        if self._current_variant() != VARIANT_VERTEX:
            return None
        vertex = self._vertex.text().strip()
        xyz = None
        if not vertex:
            xyz = (
                float(normalize_numeric_text(self._x.text())),
                float(normalize_numeric_text(self._y.text())),
                float(normalize_numeric_text(self._z.text())),
            )
        return RoundingPlacement(
            kind='chamfer',
            edge=vertex or 'vertex',
            magnitude=self._positive_finite(self._d1),
            variant=VARIANT_VERTEX,
            vertex=vertex,
            vertex_xyz=xyz,
            distance2=self._positive_finite(self._d2),
            distance3=self._positive_finite(self._d3),
            name=self._chosen_name(),
        )

    def _apply_scroll_slot_height(self, needed: int) -> None:
        super()._apply_scroll_slot_height(needed)
        _defer_gap_above_buttons(self)

    def accept(self) -> None:
        if self._read_only_reason:
            self.reject()
            return
        error = self.commit_error()
        if error:
            self._set_note(error)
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


def ask_chamfer_edit(parent: Optional[QWidget], edit, *, unit: str = 'mm'):
    """Modal form, pre-filled. None if the user cancels.

    ``edit`` is a :class:`~kenforma.ui.feature_edit.ChamferEdit`. The
    returned record keeps the feature's name and selector; the form
    only collects distance. An advanced ``chamfer_vertex`` call opens
    read-only and returns None so Edit cannot rewrite it as an
    ordinary distance.
    """
    from kenforma.ui.feature_edit import ChamferEdit

    reason = detect_advanced_edit(parent, edit)
    dialog = ChamferDialog(
        _qt_parent(parent),
        unit=unit,
        distance=getattr(edit, 'distance', None),
        selector=getattr(edit, 'selector', ()) or (),
        title=f"Edit {getattr(edit, 'name', 'chamfer')}",
        mode=getattr(edit, 'mode', '') or 'equal',
        distance2=getattr(edit, 'distance2', None),
        angle=getattr(edit, 'angle', None),
        flip=bool(getattr(edit, 'flip', False)),
        read_only_reason=reason,
        source_snapshot=snapshot_host_source(parent),
        document_token=snapshot_host_token(parent),
    )
    dialog._stale_host = parent
    if reason:
        dialog.exec()
        return None
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    distance2 = None
    angle = None
    if dialog.mode_name() == 'distance-distance':
        distance2 = dialog.second_magnitude()
    elif dialog.mode_name() == 'distance-angle':
        angle = dialog.second_magnitude()
    return ChamferEdit(
        name=edit.name,
        distance=dialog.distance_magnitude(),
        selector=getattr(edit, 'selector', ()) or (),
        mode=dialog.mode_name(),
        distance2=distance2,
        angle=angle,
        flip=bool(dialog._flip.isChecked()),
        distance_changed=dialog._distance.text().strip()
        != dialog._distance_initial.strip(),
        second_changed=dialog._second.text().strip()
        != dialog._second_initial.strip(),
    )


def ask_chamfer_place(parent: Optional[QWidget], edge: str, *,
                      unit: str = 'mm', taken_names=None):
    """Modal Place-chamfer form. None if the user cancels.

    Reuses :class:`ChamferDialog`; the selector is the face or
    named edge the menu named and stays put. The returned record
    is a :class:`~kenforma.ui.rounding_place.RoundingPlacement`.
    Ordinary Edge Chamfer still returns the same fields as before
    the Type selector.
    """
    from kenforma.geometry.rounding_select import is_edge_identifier

    title = 'Chamfer edge' if is_edge_identifier(edge) else 'Chamfer face'
    dialog = ChamferDialog(
        _qt_parent(parent),
        unit=unit,
        selector=(edge,) if edge else (),
        title=title,
        taken_names=taken_names,
        for_place=True,
        source_snapshot=snapshot_host_source(parent),
        document_token=snapshot_host_token(parent),
        selection_snapshot=edge,
    )
    dialog._stale_host = parent
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    if dialog._current_variant():
        return dialog.placement()
    return dialog.ordinary_placement(edge)


def open_chamfer_place(parent, edge: str, *, unit: str = 'mm',
                       taken_names=None, on_commit=None):
    """Modeless Place-chamfer. ``show()``, not ``exec()``.

    Uses U1's pick session: ``start()`` returns None, viewport
    clicks go through ``offer_pick(hit)``, and OK runs module
    ``commit()``. A pick updates the dialog and writes nothing.
    Shown only when this form owns the installed session; a
    superseded start rejects the never-shown form.
    """
    from kenforma.geometry.rounding_select import is_edge_identifier
    from kenforma.ui.pick_session import start

    title = 'Chamfer edge' if is_edge_identifier(edge) else 'Chamfer face'
    dialog = ChamferDialog(
        _qt_parent(parent),
        unit=unit,
        selector=(edge,) if edge else (),
        title=title,
        taken_names=taken_names,
        for_place=True,
        source_snapshot=snapshot_host_source(parent),
        document_token=snapshot_host_token(parent),
        selection_snapshot=edge,
    )
    dialog._stale_host = parent

    def _commit():
        if dialog._committed:
            return
        error = dialog.commit_error()
        if error:
            dialog.set_status(error)
            return
        if dialog._current_variant():
            placement = dialog.placement()
        else:
            if dialog.distance_magnitude() is None:
                return
            placement = dialog.modeless_ordinary_placement(edge)
        if placement is None:
            return
        dialog._committed = True
        if on_commit is not None:
            on_commit(placement)

    start(dialog, pick_filter=dialog.filter_hit,
          on_preview=dialog.preview_hit, on_commit=_commit)
    _show_if_session_owner(dialog)
    return dialog
