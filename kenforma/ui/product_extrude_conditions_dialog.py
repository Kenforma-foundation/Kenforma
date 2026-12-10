"""
kenforma.ui.product_extrude_conditions_dialog
============================================
Property form for Extrude / Cut with End Conditions.

Qt. What to write lives on
:class:`~kenforma.ui.product_extrude_conditions.ConditionsSpec`; this
widget collects sketch, boss/cut, end condition, named targets, offset,
thin/draft, and direction. The preview is an isolated labelled
schematic — not B-rep — and never mutates live geometry. Apply is one
existing editor-undo write; Cancel / Esc restore the opened source.
"""

from __future__ import annotations

import math
from typing import Callable, Optional

from kenforma.ui._numeric_text import decimal_comma_hint, normalize_numeric_text
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    DEFAULT_DRAFT_DIR,
    DIRECTIONS,
    DRAFT_DIRS,
    END_BLIND,
    END_LABELS,
    END_MIDPLANE,
    END_TWO_DIRECTION,
    END_UP_TO_BODY,
    END_UP_TO_FACE,
    END_UP_TO_VERTEX,
    KIND_BOSS,
    KIND_CUT,
    PREVIEW_CAPTION,
    SCHEMATIC_CAPTION,
    STALE_SOURCE,
    THIN_DIRS,
    THIN_WITH_UP_TO,
    TITLE_CUT_CONDITIONS,
    TITLE_EXTRUDE_CONDITIONS,
    UNCHANGED,
    ConditionsSpec,
    apply_conditions,
    apply_conditions_to_window,
    conditions_disabled_reason,
    current_source,
    default_depth,
    default_direction,
    default_thin_dir,
    default_thickness,
    document_angle_unit,
    document_length_unit,
    list_named_faces,
    list_reference_points,
    list_sketches,
    list_solid_bodies,
    parse_finite,
    schematic_description,
    validate_spec,
)

try:
    from PyQt6.QtCore import QRectF, Qt
    from PyQt6.QtGui import QColor, QKeyEvent, QPainter, QPen
    from PyQt6.QtWidgets import (
        QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
        QLabel, QLineEdit, QSizePolicy, QVBoxLayout, QWidget,
    )
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False


_KIND_ROWS = (
    (KIND_BOSS, 'Boss (extrude)'),
    (KIND_CUT, 'Cut'),
)
_END_TIP = (
    'Blind is a depth. Mid-plane is symmetric=True. Two-direction is '
    'Part.extrude depth_1/depth_2 only. Named face, vertex, and body '
    'are exclusive up-to targets with an optional offset.'
)
_THIN_BOSS_TIP = (
    'Part.extrude thin=True with thickness= in the document unit. '
    'Direction is both, inward, or outward.'
)
_THIN_CUT_TIP = (
    'Part.cut_extrude thin= is a wall-thickness Quantity, not a boolean. '
    'Default thin_dir is inward. Thin cannot combine with up-to.'
)
_DRAFT_TIP = (
    "Draft angle in the document angle unit. draft_dir is 'outward' "
    "(far end grows) or 'inward'."
)
_TARGET_TIP = (
    'The named face, reference point, or solid body must belong to this '
    'part. Only one termination is legal.'
)
_THIN_UNAVAILABLE_NOTE = (
    'A thin cut cannot combine with an up-to target. '
    'Choose Blind or Mid-plane to cut a thin wall.'
)
_DIALOG_MIN_WIDTH = 480
_DIALOG_MIN_HEIGHT = 720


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


_THROW = {
    '+Z': (0.0, -1.0),
    '-Z': (0.0, 1.0),
    '+X': (1.0, 0.0),
    '-X': (-1.0, 0.0),
    '+Y': (0.7, -0.7),
    '-Y': (-0.7, 0.7),
}


class EndConditionPreview(QWidget if _QT else object):
    """Isolated section schematic. Not B-rep. Never mutates geometry."""

    def __init__(self, parent=None):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self.setObjectName('endConditionPreview')
        self.setMinimumHeight(168)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._caption = SCHEMATIC_CAPTION
        self._end = END_BLIND
        self._kind = KIND_BOSS
        self._thin = False
        self._draft = False
        self._draft_outward = True
        self._direction = '+Z'
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 6)
        layout.addStretch(1)
        self._caption_label = QLabel(SCHEMATIC_CAPTION)
        self._caption_label.setObjectName('endConditionCaption')
        self._caption_label.setWordWrap(True)
        self._caption_label.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom)
        layout.addWidget(self._caption_label)
        self.setToolTip(PREVIEW_CAPTION)
        self.setAccessibleName(PREVIEW_CAPTION)

    def set_schematic(self, spec: ConditionsSpec) -> None:
        self._caption = schematic_description(spec)
        self._end = spec.end
        self._kind = spec.kind
        self._thin = bool(spec.thin)
        draft = spec.draft
        self._draft = (
            draft is not None
            and math.isfinite(draft)
            and draft != 0.0
        )
        outward = spec.draft_dir != 'inward'
        if (spec.draft is not None and math.isfinite(spec.draft)
                and spec.draft < 0.0):
            outward = not outward
        self._draft_outward = outward
        self._direction = spec.direction or '+Z'
        self._caption_label.setText(self._caption)
        self.setToolTip(self._caption)
        self.update()

    def paintEvent(self, event):  # noqa: N802
        colors = _theme_colors()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(colors['surface']))
        painter.setPen(QPen(QColor(colors['line']), 1))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))

        box = QRectF(18, 28, 70, 36)
        painter.setPen(QPen(QColor(colors['text']), 2))
        painter.setBrush(QColor(colors['accent']))
        if self._thin:
            painter.drawRect(box)
            inner = box.adjusted(10, 8, -10, -8)
            painter.setBrush(QColor(colors['surface']))
            painter.drawRect(inner)
        else:
            painter.drawRect(box)

        dx, dy = _THROW.get(self._direction, (0.0, -1.0))
        if self._kind == KIND_CUT:
            painter.setPen(QPen(QColor(colors['error']), 2, Qt.PenStyle.DashLine))
        else:
            painter.setPen(QPen(QColor(colors['accent']), 2))
        cx, cy = box.center().x(), box.center().y()
        throw = 26.0
        both = self._end in (END_MIDPLANE, END_TWO_DIRECTION)
        signs = (-1.0, 1.0) if both else (1.0,)
        far_half = 22.0 if (self._draft and self._draft_outward) else (
            8.0 if self._draft else 14.0)
        px, py = -dy, dx
        for sign in signs:
            fx = cx + dx * throw * sign
            fy = cy + dy * throw * sign
            painter.drawLine(int(cx), int(cy), int(fx), int(fy))
            painter.drawLine(
                int(fx - px * far_half), int(fy - py * far_half),
                int(fx + px * far_half), int(fy + py * far_half))

        if self._end in (END_UP_TO_FACE, END_UP_TO_VERTEX, END_UP_TO_BODY):
            painter.setPen(QPen(QColor(colors['text']), 2))
            y = 10
            painter.drawLine(12, y, self.width() - 12, y)
            label = {
                END_UP_TO_FACE: 'face',
                END_UP_TO_VERTEX: 'vertex',
                END_UP_TO_BODY: 'body',
            }[self._end]
            painter.drawText(self.width() - 86, y + 14, label)

        painter.end()


class ExtrudeConditionsDialog(QDialog if _QT else object):
    """Sketch, boss/cut, end condition, targets, thin/draft, Apply."""

    def __init__(
        self,
        parent=None,
        *,
        kind: str = KIND_BOSS,
        source: str = '',
        part=None,
        apply_edit: Optional[Callable] = None,
        source_get: Optional[Callable[[], str]] = None,
        window=None,
        unit: str = '',
        angle_unit: str = '',
    ):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._window = window
        self._part = part
        self._base = source if isinstance(source, str) else ''
        self._apply_edit = apply_edit
        self._source_get = source_get
        self._unit = unit or document_length_unit(self._base, part)
        self._angle = angle_unit or document_angle_unit(self._base, part)
        self._error = ''
        self._committed = False
        self._last_edit = None
        self._programmatic_resize = False
        self._user_min_height = _DIALOG_MIN_HEIGHT
        self.setObjectName('extrudeConditionsDialog')
        self.setModal(True)
        self.setWindowTitle(
            TITLE_CUT_CONDITIONS if kind == KIND_CUT else TITLE_EXTRUDE_CONDITIONS
        )
        self._build(kind)
        self._apply_kind_tips(kind)
        self._sync_visibility()
        self._refresh_preview()
        self._sync_apply()

    @property
    def last_error(self) -> str:
        return self._error

    @property
    def committed(self) -> bool:
        return self._committed

    @property
    def last_edit(self):
        return self._last_edit

    def _build(self, kind: str) -> None:
        colors = _theme_colors()
        self.setStyleSheet(
            f'QDialog#extrudeConditionsDialog {{'
            f' background-color: {colors["bg"]}; color: {colors["text"]}; }}'
            f'QLabel, QCheckBox {{ color: {colors["text"]}; }}'
            f'QLabel#conditionsNote {{ color: {colors["error"]}; }}'
            f'QLabel#conditionsThinUnavailable {{ color: {colors["subtext"]}; }}'
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        self._preview = EndConditionPreview(self)
        root.addWidget(self._preview)

        form = QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self._form = form

        self._sketch = QComboBox()
        self._sketch.setObjectName('conditionsSketch')
        self._sketch.setToolTip(
            'The @part.sketch function this feature will extrude or cut.')
        for option in list_sketches(self._base, self._part):
            label = option.name if option.name == option.token else (
                f'{option.name} ({option.token})')
            self._sketch.addItem(label, (option.token, option.lineno, option.name))
        sketch_label = QLabel('&Sketch')
        sketch_label.setBuddy(self._sketch)
        form.addRow(sketch_label, self._sketch)

        self._kind = QComboBox()
        self._kind.setObjectName('conditionsKind')
        self._kind.setToolTip(
            'Boss writes part.extrude. Cut writes part.cut_extrude. '
            'Thin semantics differ.')
        for key, label in _KIND_ROWS:
            self._kind.addItem(label, key)
        index = self._kind.findData(kind)
        if index >= 0:
            self._kind.setCurrentIndex(index)
        kind_label = QLabel('&Feature')
        kind_label.setBuddy(self._kind)
        form.addRow(kind_label, self._kind)
        self._kind.currentIndexChanged.connect(self._on_kind_changed)

        self._end = QComboBox()
        self._end.setObjectName('conditionsEnd')
        self._end.setToolTip(_END_TIP)
        self._fill_end_options()
        end_label = QLabel('&End condition')
        end_label.setBuddy(self._end)
        form.addRow(end_label, self._end)
        self._end.currentIndexChanged.connect(self._sync_visibility)

        self._direction = QComboBox()
        self._direction.setObjectName('conditionsDirection')
        self._direction.setToolTip(
            "Extrude/cut direction: '+Z', '-Z', '+X', '-X', '+Y', '-Y'.")
        for item in DIRECTIONS:
            self._direction.addItem(item, item)
        self._set_combo(self._direction, default_direction(kind))
        dir_label = QLabel('D&irection')
        dir_label.setBuddy(self._direction)
        form.addRow(dir_label, self._direction)
        self._direction.currentIndexChanged.connect(self._refresh_preview)

        self._depth = QLineEdit()
        self._depth.setObjectName('conditionsDepth')
        self._depth.setText(f'{default_depth(self._unit):g}')
        self._depth.setPlaceholderText(f'Depth ({self._unit})')
        self._depth.setToolTip(
            f'Blind / mid-plane depth in {self._unit}. Must be finite and positive.')
        self._depth_label = QLabel(f'&Depth ({self._unit})')
        self._depth_label.setBuddy(self._depth)
        form.addRow(self._depth_label, self._depth)
        self._depth.textChanged.connect(self._on_fields_changed)

        self._depth_1 = QLineEdit()
        self._depth_1.setObjectName('conditionsDepth1')
        self._depth_1.setPlaceholderText(f'Direction 1 ({self._unit})')
        self._depth_1.setToolTip(
            f'Part.extrude depth_1 in {self._unit}. Two-direction, boss only.')
        self._depth_1_label = QLabel(f'Depth &1 ({self._unit})')
        self._depth_1_label.setBuddy(self._depth_1)
        form.addRow(self._depth_1_label, self._depth_1)

        self._depth_2 = QLineEdit()
        self._depth_2.setObjectName('conditionsDepth2')
        self._depth_2.setPlaceholderText(f'Direction 2 ({self._unit})')
        self._depth_2.setToolTip(
            f'Part.extrude depth_2 in {self._unit}. Two-direction, boss only.')
        self._depth_2_label = QLabel(f'Depth &2 ({self._unit})')
        self._depth_2_label.setBuddy(self._depth_2)
        form.addRow(self._depth_2_label, self._depth_2)
        self._depth_1.textChanged.connect(self._on_fields_changed)
        self._depth_2.textChanged.connect(self._on_fields_changed)

        self._face = QComboBox()
        self._face.setObjectName('conditionsFace')
        self._face.setToolTip(_TARGET_TIP)
        self._face.addItem('(none)', '')
        for ident in list_named_faces(self._part):
            self._face.addItem(ident, ident)
        self._face_label = QLabel('Named &face')
        self._face_label.setBuddy(self._face)
        form.addRow(self._face_label, self._face)
        self._face.currentIndexChanged.connect(self._sync_apply)

        self._vertex = QComboBox()
        self._vertex.setObjectName('conditionsVertex')
        self._vertex.setToolTip(_TARGET_TIP)
        self._vertex.addItem('(none)', '')
        for name in list_reference_points(self._part):
            self._vertex.addItem(name, name)
        self._vertex_label = QLabel('&Vertex')
        self._vertex_label.setBuddy(self._vertex)
        form.addRow(self._vertex_label, self._vertex)
        self._vertex.currentIndexChanged.connect(self._sync_apply)

        self._body = QComboBox()
        self._body.setObjectName('conditionsBody')
        self._body.setToolTip(_TARGET_TIP)
        self._body.addItem('(none)', '')
        for name in list_solid_bodies(self._part):
            self._body.addItem(name, name)
        self._body_label = QLabel('&Body')
        self._body_label.setBuddy(self._body)
        form.addRow(self._body_label, self._body)
        self._body.currentIndexChanged.connect(self._sync_apply)

        self._offset = QLineEdit()
        self._offset.setObjectName('conditionsOffset')
        self._offset.setPlaceholderText(f'Offset ({self._unit}), optional')
        self._offset.setToolTip(
            f'Offset from the up-to target along the extrude direction, in {self._unit}. '
            '0 is a no-op. Offset without a target is refused.')
        self._offset_label = QLabel(f'&Offset ({self._unit})')
        self._offset_label.setBuddy(self._offset)
        form.addRow(self._offset_label, self._offset)
        self._offset.textChanged.connect(self._on_fields_changed)

        self._thin = QCheckBox('Thin feature')
        self._thin.setObjectName('conditionsThin')
        form.addRow('', self._thin)
        self._thin.toggled.connect(self._sync_visibility)

        self._thin_unavailable = QLabel(_THIN_UNAVAILABLE_NOTE)
        self._thin_unavailable.setObjectName('conditionsThinUnavailable')
        self._thin_unavailable.setWordWrap(True)
        self._thin_unavailable.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self._thin_unavailable.setAlignment(
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        form.addRow('', self._thin_unavailable)

        self._thickness = QLineEdit()
        self._thickness.setObjectName('conditionsThickness')
        self._thickness.setPlaceholderText(f'Thickness ({self._unit})')
        self._thickness.setText(f'{default_thickness(self._unit):g}')
        self._thickness_label = QLabel(f'&Thickness ({self._unit})')
        self._thickness_label.setBuddy(self._thickness)
        form.addRow(self._thickness_label, self._thickness)
        self._thickness.textChanged.connect(self._on_fields_changed)

        self._thin_dir = QComboBox()
        self._thin_dir.setObjectName('conditionsThinDir')
        for item in THIN_DIRS:
            self._thin_dir.addItem(item, item)
        self._set_combo(self._thin_dir, default_thin_dir(kind))
        thin_dir_label = QLabel('Thin d&ir')
        thin_dir_label.setBuddy(self._thin_dir)
        form.addRow(thin_dir_label, self._thin_dir)
        self._thin_dir.currentIndexChanged.connect(self._refresh_preview)

        self._draft = QLineEdit()
        self._draft.setObjectName('conditionsDraft')
        self._draft.setPlaceholderText(f'Draft ({self._angle}), optional')
        self._draft.setToolTip(_DRAFT_TIP)
        draft_label = QLabel(f'Dr&aft ({self._angle})')
        draft_label.setBuddy(self._draft)
        form.addRow(draft_label, self._draft)
        self._draft.textChanged.connect(self._on_fields_changed)

        self._draft_dir = QComboBox()
        self._draft_dir.setObjectName('conditionsDraftDir')
        self._draft_dir.setToolTip(_DRAFT_TIP)
        for item in DRAFT_DIRS:
            self._draft_dir.addItem(item, item)
        self._set_combo(self._draft_dir, DEFAULT_DRAFT_DIR)
        draft_dir_label = QLabel('Draft di&r')
        draft_dir_label.setBuddy(self._draft_dir)
        form.addRow(draft_dir_label, self._draft_dir)
        self._draft_dir.currentIndexChanged.connect(self._refresh_preview)

        self._name = QLineEdit()
        self._name.setObjectName('conditionsName')
        self._name.setPlaceholderText('Auto')
        self._name.setToolTip('Optional feature name.')
        name_label = QLabel('&Name')
        name_label.setBuddy(self._name)
        form.addRow(name_label, self._name)
        self._sketch.currentIndexChanged.connect(self._sync_apply)

        root.addLayout(form)
        self._note = QLabel('')
        self._note.setObjectName('conditionsNote')
        self._note.setWordWrap(True)
        self._note.setMinimumHeight(48)
        self._note.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self._note.setAlignment(
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        root.addWidget(self._note)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self._buttons = buttons
        self._ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        root.addWidget(buttons)
        self.setMinimumSize(_DIALOG_MIN_WIDTH, _DIALOG_MIN_HEIGHT)
        self._resize_dialog(_DIALOG_MIN_WIDTH, _DIALOG_MIN_HEIGHT)

    def _fill_end_options(self) -> None:
        kind = self.kind()
        current = self._end.currentData() if self._end.count() else END_BLIND
        self._end.blockSignals(True)
        self._end.clear()
        for key, label in END_LABELS:
            if key == END_TWO_DIRECTION and kind == KIND_CUT:
                continue
            self._end.addItem(label, key)
        restore = current if self._end.findData(current) >= 0 else END_BLIND
        self._set_combo(self._end, restore)
        self._end.blockSignals(False)

    def _set_combo(self, combo: QComboBox, value) -> None:
        index = combo.findData(value)
        if index >= 0:
            combo.setCurrentIndex(index)

    def _on_kind_changed(self) -> None:
        kind = self.kind()
        self.setWindowTitle(
            TITLE_CUT_CONDITIONS if kind == KIND_CUT else TITLE_EXTRUDE_CONDITIONS
        )
        self._set_combo(self._direction, default_direction(kind))
        self._set_combo(self._thin_dir, default_thin_dir(kind))
        self._apply_kind_tips(kind)
        self._fill_end_options()
        self._sync_visibility()

    def _apply_kind_tips(self, kind: str) -> None:
        tip = _THIN_CUT_TIP if kind == KIND_CUT else _THIN_BOSS_TIP
        self._thin.setToolTip(tip)
        self._thickness.setToolTip(tip)

    def kind(self) -> str:
        return str(self._kind.currentData() or KIND_BOSS)

    def end_condition(self) -> str:
        return str(self._end.currentData() or END_BLIND)

    def _set_row_visible(self, field, show: bool, label=None) -> None:
        field.setVisible(show)
        field.setEnabled(show)
        if label is not None:
            label.setVisible(show)
        form = getattr(self, '_form', None)
        setter = getattr(form, 'setRowVisible', None) if form is not None else None
        if callable(setter):
            setter(field, show)

    def _sync_visibility(self) -> None:
        end = self.end_condition()
        kind = self.kind()
        blind = end in (END_BLIND, END_MIDPLANE)
        two = end == END_TWO_DIRECTION
        up_face = end == END_UP_TO_FACE
        up_vertex = end == END_UP_TO_VERTEX
        up_body = end == END_UP_TO_BODY
        up_any = up_face or up_vertex or up_body
        self._set_row_visible(self._depth, blind, self._depth_label)
        self._set_row_visible(self._depth_1, two, self._depth_1_label)
        self._set_row_visible(self._depth_2, two, self._depth_2_label)
        self._set_row_visible(self._face, up_face, self._face_label)
        self._set_row_visible(self._vertex, up_vertex, self._vertex_label)
        self._set_row_visible(self._body, up_body, self._body_label)
        self._set_row_visible(self._offset, up_any, self._offset_label)
        cut_up = kind == KIND_CUT and up_any
        if cut_up:
            self._thin.setChecked(False)
            self._thin.setEnabled(False)
            self._thin.setToolTip(THIN_WITH_UP_TO)
            self._thin.setAccessibleDescription(_THIN_UNAVAILABLE_NOTE)
        else:
            self._thin.setEnabled(True)
            self._apply_kind_tips(kind)
            self._thin.setAccessibleDescription('')
        self._set_row_visible(self._thin_unavailable, cut_up)
        if cut_up:
            self._grow_for_thin_unavailable()
        else:
            self._shrink_after_thin_unavailable()
        thin_on = bool(self._thin.isChecked()) and not cut_up
        self._thickness.setEnabled(thin_on)
        self._thin_dir.setEnabled(thin_on)
        self._refresh_preview()
        self._sync_apply()

    def _activate_layouts(self) -> None:
        form = getattr(self, '_form', None)
        root = self.layout()
        if form is not None:
            form.activate()
        if root is not None:
            root.activate()

    def _resize_dialog(self, width: int, height: int) -> None:
        self._programmatic_resize = True
        try:
            self.resize(width, height)
        finally:
            self._programmatic_resize = False

    def _available_dialog_height(self) -> int:
        screen = self.screen()
        if screen is None:
            return 10**9
        chrome = 0
        if self.isVisible():
            chrome = max(0, self.frameGeometry().height() - self.height())
        return max(1, screen.availableGeometry().height() - chrome)

    def _grow_for_thin_unavailable(self) -> None:
        """Give the Thin-unavailable note its wrapped height; grow, clamp to screen."""
        note = self._thin_unavailable
        self._activate_layouts()
        width = note.width()
        if width <= 1:
            margins = self.contentsMargins()
            width = max(self.width() - margins.left() - margins.right(), 1)
        needed = note.heightForWidth(width)
        if needed > 0:
            note.setMinimumHeight(needed)
            self._activate_layouts()
        hint = self.minimumSizeHint()
        width = max(self.width(), hint.width())
        height = max(self.height(), hint.height())
        cap = self._available_dialog_height()
        if height > cap:
            height = cap
            if self.minimumHeight() > cap:
                self.setMinimumHeight(max(1, cap))
        self._resize_dialog(width, height)

    def _shrink_after_thin_unavailable(self) -> None:
        """Shrink toward the default opening size; never below 720 or a user floor."""
        self._thin_unavailable.setMinimumHeight(0)
        self.setMinimumSize(_DIALOG_MIN_WIDTH, _DIALOG_MIN_HEIGHT)
        self._activate_layouts()
        self._programmatic_resize = True
        try:
            self.adjustSize()
        finally:
            self._programmatic_resize = False
        floor = max(_DIALOG_MIN_HEIGHT, int(self._user_min_height))
        cap = self._available_dialog_height()
        width = max(self.width(), _DIALOG_MIN_WIDTH)
        height = max(self.height(), floor)
        if height > cap:
            height = cap
        self._resize_dialog(width, height)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if not self._programmatic_resize:
            self._user_min_height = max(self._user_min_height, self.height())

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if self.kind() == KIND_CUT and self.end_condition() in (
                END_UP_TO_FACE, END_UP_TO_VERTEX, END_UP_TO_BODY):
            self.ensurePolished()
            self._grow_for_thin_unavailable()

    def collect(self) -> ConditionsSpec:
        token, lineno, shown = '', 0, ''
        data = self._sketch.currentData()
        if isinstance(data, tuple) and len(data) >= 2:
            token = str(data[0] or '')
            lineno = int(data[1] or 0)
            shown = str(data[2] if len(data) > 2 else token)
        kind = self.kind()
        end = self.end_condition()
        thin = bool(self._thin.isChecked())
        if kind == KIND_CUT and end in (
                END_UP_TO_FACE, END_UP_TO_VERTEX, END_UP_TO_BODY):
            thin = False
        raw_thickness = normalize_numeric_text(self._thickness.text())
        thickness = parse_finite(raw_thickness, positive=False)
        if thin:
            if raw_thickness and thickness is None:
                thickness = float('nan')
            elif thickness is None:
                thickness = default_thickness(self._unit)
        else:
            thickness = None
        raw_draft = normalize_numeric_text(self._draft.text())
        draft = parse_finite(raw_draft, positive=False)
        if raw_draft and draft is None:
            draft = float('nan')
        elif not raw_draft:
            draft = None
        raw_offset = normalize_numeric_text(self._offset.text())
        offset = parse_finite(raw_offset, positive=False)
        if raw_offset and offset is None:
            offset = float('nan')
        elif not raw_offset:
            offset = None
        return ConditionsSpec(
            kind=kind,
            sketch_token=token,
            sketch_lineno=lineno,
            end=end,
            direction=str(self._direction.currentData() or default_direction(kind)),
            depth=self._optional_length(self._depth.text(), positive=True),
            depth_1=self._optional_length(self._depth_1.text(), positive=True),
            depth_2=self._optional_length(self._depth_2.text(), positive=True),
            up_to_face=(
                str(self._face.currentData() or '') if end == END_UP_TO_FACE else ''),
            up_to_vertex=(
                str(self._vertex.currentData() or '') if end == END_UP_TO_VERTEX else ''),
            up_to_body=(
                str(self._body.currentData() or '') if end == END_UP_TO_BODY else ''),
            offset=offset if end in (
                END_UP_TO_FACE, END_UP_TO_VERTEX, END_UP_TO_BODY) else None,
            thin=thin,
            thickness=thickness,
            thin_dir=str(self._thin_dir.currentData() or default_thin_dir(kind)),
            draft=draft,
            draft_dir=str(self._draft_dir.currentData() or DEFAULT_DRAFT_DIR),
            name=self._name.text().strip(),
            length_unit=self._unit,
            angle_unit=self._angle,
            sketch_name=shown,
        )

    def _optional_length(self, text, *, positive: bool) -> Optional[float]:
        raw = normalize_numeric_text(text)
        if not raw:
            return None
        value = parse_finite(raw, positive=positive)
        if value is None:
            return float('nan')
        return value

    def _numeric_field_hint(self) -> str:
        for widget in (
            self._depth, self._depth_1, self._depth_2,
            self._thickness, self._draft, self._offset,
        ):
            hint = decimal_comma_hint(widget.text())
            if hint:
                return hint
        return ''

    def _on_fields_changed(self, *_args) -> None:
        self._refresh_preview()
        self._sync_apply()

    def _refresh_preview(self) -> None:
        try:
            spec = self.collect()
        except Exception:
            return
        self._preview.set_schematic(spec)

    def _sync_apply(self) -> None:
        try:
            spec = self.collect()
        except Exception:
            if getattr(self, '_ok', None) is not None:
                self._ok.setEnabled(False)
            return
        hint = self._numeric_field_hint()
        if hint:
            if getattr(self, '_ok', None) is not None:
                self._ok.setEnabled(False)
            self.set_status(hint)
            return
        refused = validate_spec(spec, part=self._part)
        if getattr(self, '_ok', None) is not None:
            self._ok.setEnabled(refused is None)
        if refused is not None:
            self.set_status(refused.message)
        else:
            self.set_status('')

    def set_status(self, text: str) -> None:
        self._error = text or ''
        self._note.setText(self._error)
        self._note.setToolTip(self._error)
        self._note.adjustSize()

    def _live_source(self) -> str:
        if callable(self._source_get):
            return str(self._source_get() or '')
        if self._window is not None:
            return current_source(self._window)
        return self._base

    def commit(self) -> bool:
        """Validate and write one source edit. False leaves the buffer alone."""
        live = self._live_source()
        if live != self._base:
            self.set_status(STALE_SOURCE)
            return False
        spec = self.collect()
        hint = self._numeric_field_hint()
        if hint:
            self.set_status(hint)
            return False
        refused = validate_spec(spec, part=self._part)
        if refused is not None:
            self.set_status(refused.message)
            return False
        if callable(self._apply_edit):
            edit = apply_conditions(self._base, spec, part=self._part)
            if isinstance(edit, Refusal):
                self.set_status(str(edit))
                return False
            ok = self._apply_edit(edit)
            if ok is False:
                self.set_status(UNCHANGED)
                return False
            self._last_edit = edit
            self._committed = True
            self._error = ''
            self._note.setText('')
            return True
        if self._window is not None:
            edit = apply_conditions_to_window(self._window, spec)
            if isinstance(edit, Refusal):
                self.set_status(str(edit))
                return False
            self._last_edit = edit
            self._committed = True
            self._error = ''
            self._note.setText('')
            return True
        edit = apply_conditions(self._base, spec, part=self._part)
        if isinstance(edit, Refusal):
            self.set_status(str(edit))
            return False
        self._last_edit = edit
        self._committed = True
        return True

    def accept(self) -> None:
        if not self.commit():
            return
        super().accept()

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


def open_conditions_dialog(window, *, kind: str = KIND_BOSS, exec_dialog: bool = True):
    """Palette entry: open the form bound to ``window``."""
    reason = conditions_disabled_reason(window)
    if reason:
        bar = getattr(window, '_statusbar', None)
        show = getattr(bar, 'show_error', None)
        if callable(show):
            show(reason)
        return None
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    parent = None
    if _QT:
        from PyQt6.QtWidgets import QWidget
        if isinstance(window, QWidget):
            parent = window
    dialog = ExtrudeConditionsDialog(
        parent=parent,
        kind=kind,
        source=source,
        part=part,
        window=window,
        source_get=lambda: current_source(window),
    )
    if window is not None:
        window._extrude_conditions_dialog = dialog
    if exec_dialog and _QT:
        dialog.exec()
    return dialog


__all__ = (
    'EndConditionPreview',
    'ExtrudeConditionsDialog',
    'open_conditions_dialog',
)
