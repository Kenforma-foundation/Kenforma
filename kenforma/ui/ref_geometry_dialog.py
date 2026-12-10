"""The Insert ▸ Reference Geometry form (SW 2026 §23.7).

Qt. One dialog: a kind combo, the pick slots for that kind (filled
from the current named faces / edges / points), and a name field
that defaults to Axis_N / Point_N / CSys_N / Plane_N. OK stays off
until the slots are full — the note is the pinned ``Pick <n> more``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QEvent
from PyQt6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
    QVBoxLayout, QWidget,
)

from kenforma.ui.feature_name import EMPTY_FEATURE_NAME
from kenforma.ui.ref_geometry_emit import (
    KIND_AXIS, KIND_CSYS, KIND_PLANE_CURVE, KIND_PLANE_POINTS, KIND_POINT,
    KIND_TITLES, KINDS, NAME_PREFIX, ReferenceGeometryPlacement,
    next_reference_name, pick_more_message, picks_from_selection,
    slots_missing,
)
from kenforma.ui.wrapped_label_fit import (
    fit_wrapped_label, keep_wrapped_label_fitted,
)


# The chrome font the style's label gap is drawn for.
_CHROME_PX = 13

_AXIS_FORMS = (
    ('points', 'Two Points'),
    ('edge', 'Edge'),
    ('planes', 'Two Planes'),
    ('face', 'Cylindrical Face'),
    ('point_normal', 'Point and Face'),
)
_POINT_FORMS = (
    ('face', 'Face Centroid'),
    ('arc', 'Arc Centre'),
    ('intersection', 'Intersection'),
    ('projection', 'Projection'),
    ('offset', 'Offset Along Edge'),
)


class ReferenceGeometryDialog(QDialog):
    """Kind combo, construction slots, and a defaulted name."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 kind: str = KIND_AXIS, picks=None, name: str = '',
                 taken_names=(), title: str = 'Reference Geometry'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._taken = tuple(taken_names or ())
        incoming = dict(picks or {})
        has_selection = any(
            key in incoming for key in ('faces', 'edges', 'curves'))
        if has_selection:
            self._selection = {
                'faces': _as_tuple(incoming.pop('faces', ())),
                'edges': _as_tuple(incoming.pop('edges', ())),
                'points': _as_tuple(incoming.pop('points', ())),
                'curves': _as_tuple(incoming.pop('curves', ())),
            }
        else:
            self._selection = {
                'faces': (), 'edges': (), 'points': (), 'curves': (),
            }
        self._picks = incoming
        if not self._picks:
            self._picks = picks_from_selection(kind, **self._selection)

        self._kind = QComboBox()
        self._kind.setObjectName('refGeometryKind')
        for key in KINDS:
            self._kind.addItem(KIND_TITLES[key], key)
        index = self._kind.findData(kind)
        if index >= 0:
            self._kind.setCurrentIndex(index)

        self._form = QComboBox()
        self._form.setObjectName('refGeometryForm')

        self._slot_edits: list[QLineEdit] = []
        self._slot_keys: list[str] = []
        self._form_layout = QFormLayout()
        self._label_gap: Optional[int] = None
        self._form_layout.addRow('Kind', self._kind)
        self._form_layout.addRow('Construction', self._form)

        self._name = QLineEdit()
        self._name.setObjectName('featureName')
        self._name.setText(
            name or next_reference_name(kind, taken=self._taken))
        self._form_layout.addRow('Name', self._name)

        self._note = QLabel('')
        self._note.setWordWrap(True)
        self._note.setObjectName('refGeometryNote')
        keep_wrapped_label_fitted(self._note)
        self._form_layout.addRow('', self._note)

        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        self._ok = self._buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(self._form_layout)
        layout.addWidget(self._buttons)

        self._kind.currentIndexChanged.connect(self._on_kind_changed)
        self._form.currentIndexChanged.connect(self._on_form_changed)
        self._name.textChanged.connect(self._refresh_ok)
        self._rebuild_form()
        self._rebuild_slots()
        self._apply_chrome_spacing()
        self._refresh_ok()

    def _apply_chrome_spacing(self) -> None:
        """Grow the label-to-field gap with the chrome font.

        The style's gap is a fixed pixel count, so at a large chrome font
        a long label such as Construction runs into its combo. At 13 px
        the style's own gap is kept.
        """
        if self._label_gap is None:
            # The style's gap, read once the layout sits in the dialog.
            self._label_gap = max(self._form_layout.horizontalSpacing(), 0)
        chrome = self.fontInfo().pixelSize()
        gap = max(self._label_gap,
                  round(chrome * self._label_gap / _CHROME_PX))
        if self._form_layout.horizontalSpacing() != gap:
            self._form_layout.setHorizontalSpacing(gap)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if (event.type() == QEvent.Type.FontChange
                and getattr(self, '_form_layout', None) is not None):
            self._apply_chrome_spacing()

    def kind(self) -> str:
        return str(self._kind.currentData() or KIND_AXIS)

    def placement(self) -> Optional[ReferenceGeometryPlacement]:
        picks = self._collect_picks()
        name = self._name.text().strip()
        if not name or slots_missing(self.kind(), picks):
            return None
        return ReferenceGeometryPlacement(
            kind=self.kind(), picks=picks, name=name)

    def accept(self) -> None:
        if self.placement() is None:
            self._refresh_ok()
            return
        super().accept()

    def _on_kind_changed(self, _index: int = 0) -> None:
        kind = self.kind()
        current = self._name.text().strip()
        if not current or current.rsplit('_', 1)[0] in NAME_PREFIX.values():
            self._name.setText(next_reference_name(kind, taken=self._taken))
        self._picks = picks_from_selection(kind, **self._selection)
        self._rebuild_form()
        self._rebuild_slots()
        self._refresh_ok()
        self._fit_to_rows()

    def _on_form_changed(self, _index: int = 0) -> None:
        form = str(self._form.currentData() or '')
        if form:
            self._picks['form'] = form
        self._rebuild_slots()
        self._refresh_ok()
        self._fit_to_rows()

    def _fit_to_rows(self) -> None:
        # A shown dialog only ever grows on its own: after a Kind or
        # Construction change, fit it to the rows now shown (#4136 FU).
        if self.isVisible():
            self.adjustSize()

    def _rebuild_form(self) -> None:
        self._form.blockSignals(True)
        self._form.clear()
        kind = self.kind()
        rows = ()
        if kind == KIND_AXIS:
            rows = _AXIS_FORMS
        elif kind == KIND_POINT:
            rows = _POINT_FORMS
        # Hide or show the whole row, so the Construction label goes with
        # its combo for kinds that have no construction forms.
        if not rows:
            self._form_layout.setRowVisible(self._form, False)
            self._form.blockSignals(False)
            return
        self._form_layout.setRowVisible(self._form, True)
        wanted = str(self._picks.get('form') or rows[0][0])
        for key, label in rows:
            self._form.addItem(label, key)
        index = self._form.findData(wanted)
        self._form.setCurrentIndex(index if index >= 0 else 0)
        self._picks['form'] = str(self._form.currentData() or wanted)
        self._form.blockSignals(False)

    def _rebuild_slots(self) -> None:
        for edit in self._slot_edits:
            self._form_layout.removeRow(edit)
        self._slot_edits = []
        self._slot_keys = []
        for key, label, value in self._slot_specs():
            edit = QLineEdit()
            edit.setObjectName(f'refGeometrySlot_{key}')
            if value:
                edit.setText(_slot_text(value))
            edit.textChanged.connect(self._refresh_ok)
            self._form_layout.insertRow(
                self._form_layout.rowCount() - 2, label, edit)
            self._slot_edits.append(edit)
            self._slot_keys.append(key)

    def _slot_specs(self) -> list[tuple[str, str, object]]:
        kind = self.kind()
        form = str(self._picks.get('form') or self._form.currentData() or '')
        picks = self._picks
        if kind == KIND_AXIS:
            return _axis_slots(form, picks)
        if kind == KIND_POINT:
            return _point_slots(form, picks)
        if kind == KIND_CSYS:
            return [
                ('origin', 'Origin', picks.get('origin')),
                ('x_axis', 'X axis', picks.get('x_axis')),
                ('y_axis', 'Y axis', picks.get('y_axis')),
                ('z_axis', 'Z axis', picks.get('z_axis') or 'Z'),
            ]
        if kind == KIND_PLANE_POINTS:
            pts = list(picks.get('points') or ())
            return [
                ('p1', 'Point 1', picks.get('p1') or (pts[0] if pts else None)),
                ('p2', 'Point 2', picks.get('p2') or (pts[1] if len(pts) > 1 else None)),
                ('p3', 'Point 3', picks.get('p3') or (pts[2] if len(pts) > 2 else None)),
            ]
        return [
            ('curve', 'Curve', picks.get('curve')),
            ('at', 'At (0–1)', picks.get('at') if picks.get('at') is not None else 0.5),
        ]

    def _collect_picks(self) -> dict:
        form = str(self._form.currentData() or self._picks.get('form') or '')
        picks = {'form': form} if form else {}
        values = {
            key: _parse_slot(edit.text())
            for key, edit in zip(self._slot_keys, self._slot_edits)
        }
        kind = self.kind()
        if kind == KIND_AXIS:
            return _axis_picks(form, values)
        if kind == KIND_POINT:
            return _point_picks(form, values)
        if kind == KIND_PLANE_POINTS:
            picks.update({key: values.get(key) for key in ('p1', 'p2', 'p3')})
            return picks
        if kind == KIND_PLANE_CURVE:
            picks['curve'] = values.get('curve')
            at = values.get('at')
            picks['at'] = 0.5 if at in (None, '') else at
            return picks
        picks.update(values)
        if not picks.get('z_axis') and not picks.get('x_axis') and not picks.get('y_axis'):
            picks['z_axis'] = 'Z'
        return picks

    def _refresh_ok(self, _text: str = '') -> None:
        picks = self._collect_picks()
        missing = slots_missing(self.kind(), picks)
        name = self._name.text().strip()
        if not name:
            self._note.setText(EMPTY_FEATURE_NAME)
            fit_wrapped_label(self._note)
            self._ok.setEnabled(False)
            return
        if missing:
            self._note.setText(pick_more_message(missing))
            fit_wrapped_label(self._note)
            self._ok.setEnabled(False)
            return
        self._note.setText('')
        fit_wrapped_label(self._note)
        self._ok.setEnabled(True)


def ask_reference_geometry(parent: Optional[QWidget], *, kind: str = KIND_AXIS,
                           picks=None, name: str = '', taken_names=()):
    """Modal form. None if the user cancels."""
    dialog = ReferenceGeometryDialog(
        parent, kind=kind, picks=picks, name=name, taken_names=taken_names,
        title=KIND_TITLES.get(kind, 'Reference Geometry'),
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.placement()


def _axis_slots(form: str, picks: dict) -> list[tuple[str, str, object]]:
    pts = list(picks.get('points') or ())
    planes = list(picks.get('planes') or ())
    if form == 'edge':
        return [('edge', 'Edge', picks.get('edge'))]
    if form == 'planes':
        return [
            ('plane_a', 'Plane 1', planes[0] if planes else None),
            ('plane_b', 'Plane 2', planes[1] if len(planes) > 1 else None),
        ]
    if form == 'face':
        return [('face', 'Face', picks.get('face'))]
    if form == 'point_normal':
        return [
            ('point', 'Point', picks.get('point')),
            ('face', 'Face', picks.get('face')),
        ]
    return [
        ('p1', 'Point 1', pts[0] if pts else picks.get('p1')),
        ('p2', 'Point 2', pts[1] if len(pts) > 1 else picks.get('p2')),
    ]


def _point_slots(form: str, picks: dict) -> list[tuple[str, str, object]]:
    if form == 'arc':
        return [('arc', 'Arc', picks.get('arc'))]
    if form == 'intersection':
        items = list(picks.get('intersection') or ())
        return [
            ('item_a', 'Item 1', items[0] if items else None),
            ('item_b', 'Item 2', items[1] if len(items) > 1 else None),
        ]
    if form == 'projection':
        items = list(picks.get('projection') or ())
        return [
            ('source', 'Point', items[0] if items else picks.get('source')),
            ('onto', 'Onto', items[1] if len(items) > 1 else picks.get('onto')),
        ]
    if form == 'offset':
        items = list(picks.get('offset') or ())
        return [
            ('edge', 'Edge', items[0] if items else picks.get('edge')),
            ('distance', 'Distance', items[1] if len(items) > 1 else picks.get('distance')),
        ]
    return [('face', 'Face', picks.get('face'))]


def _axis_picks(form: str, values: dict) -> dict:
    picks = {'form': form}
    if form == 'edge':
        picks['edge'] = values.get('edge')
    elif form == 'planes':
        picks['planes'] = [values.get('plane_a'), values.get('plane_b')]
    elif form == 'face':
        picks['face'] = values.get('face')
    elif form == 'point_normal':
        picks['point'] = values.get('point')
        picks['face'] = values.get('face')
    else:
        picks['points'] = [values.get('p1'), values.get('p2')]
    return picks


def _point_picks(form: str, values: dict) -> dict:
    picks = {'form': form}
    if form == 'arc':
        picks['arc'] = values.get('arc')
    elif form == 'intersection':
        picks['intersection'] = [values.get('item_a'), values.get('item_b')]
    elif form == 'projection':
        picks['source'] = values.get('source')
        picks['onto'] = values.get('onto')
    elif form == 'offset':
        picks['edge'] = values.get('edge')
        picks['distance'] = values.get('distance')
    else:
        picks['face'] = values.get('face')
    return picks


def _slot_text(value) -> str:
    if value is None:
        return ''
    if isinstance(value, dict):
        from kenforma.ui.ref_geometry_emit import _curve_expr
        return _curve_expr('part', value)
    if isinstance(value, (list, tuple)):
        return ', '.join(str(item) for item in value)
    return str(value)


def _parse_slot(text: str):
    raw = (text or '').strip()
    if not raw:
        return None
    if ',' in raw:
        parts = [part.strip() for part in raw.split(',')]
        if len(parts) == 3:
            try:
                return tuple(float(part) for part in parts)
            except ValueError:
                return raw
    try:
        return float(raw)
    except ValueError:
        return raw


def _as_tuple(value) -> tuple:
    if not value:
        return ()
    if isinstance(value, (list, tuple)):
        return tuple(value)
    return (value,)
