"""
kenforma.ui.fillet_dialog
=========================
The small fillet form — radius, plus the face / edges the call
already names or the face / edge the menu just picked. Not a
SolidWorks Property Manager clone.

Place adds a Type selector (Edge Fillet / Full Round / Face Fillet)
on this same dialog. Ordinary Edge Fillet keeps the existing fields
and return record. Full Round and Face Fillet collect named-face
roles and emit the shipped factories. Edit of those advanced calls
is a read-only explanation — this slice does not rewrite them as
an ordinary radius.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.feature_edit.FilletEdit` (edit) or
:class:`~kenforma.ui.rounding_place.RoundingPlacement` (place);
this widget only collects the radii. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_fillet_edit`` /
``_ask_fillet_place``.
"""

from __future__ import annotations

import math
from typing import Optional

from PyQt6.QtCore import QEvent, QRect, QTimer, Qt
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel,
    QLineEdit, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from kenforma.ui._numeric_text import decimal_comma_hint, normalize_numeric_text
from kenforma.ui.dialog_row_fit import RowFitMixin, fit_dialog_to_rows
from kenforma.ui.form_gap import follow_chrome_gap
from kenforma.ui.rounding_place import (
    DUPLICATE_ROLES,
    FACE_FILLET_NEEDS_SETS,
    FULL_ROUND_EXTRA_TOKEN,
    FULL_ROUND_NEEDS_FACES,
    MIXED_INVALID_FACES,
    NONFINITE_MAGNITUDE,
    ROLE_NOT_A_FACE,
    VARIANT_FACES,
    VARIANT_FULL_ROUND,
    detect_advanced_edit,
    extra_full_round_tokens,
    host_is_stale,
    parse_named_faces,
    snapshot_host_source,
    snapshot_host_token,
)


def _qt_parent(parent):
    return parent if isinstance(parent, QWidget) else None


def _apply_wrapping_note_policy(note: QLabel) -> None:
    policy = QSizePolicy(
        QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
    policy.setHeightForWidth(True)
    note.setSizePolicy(policy)
    note.setWordWrap(True)


def _wrapping_note_needed_height(note: QLabel) -> int:
    """max(sizeHint, heightForWidth, fontMetrics boundingRect)."""
    width = max(note.width(), 1)
    hfw = note.heightForWidth(width)
    if hfw < 0:
        hfw = 0
    box = note.contentsRect()
    if box.width() < 1:
        box = QRect(0, 0, width, 1)
    bounds = QFontMetrics(note.font()).boundingRect(
        box, int(Qt.TextFlag.TextWordWrap), note.text())
    return max(
        int(note.sizeHint().height()), int(hfw), int(bounds.height()), 1)


def _mapped_dialog_rect(dialog, widget):
    rect = widget.rect()
    rect.moveTopLeft(widget.mapTo(dialog, widget.rect().topLeft()))
    return rect


# Gap between the in-row note scroller and OK / Cancel so the last
# line of a taller inner note is not painted on the buttons (#4160 F1,
# DPI 144 / 26 px Fillet Edge: slot bottom sat on the button top).
BUTTON_SCROLL_GAP = 8


def _leave_gap_above_buttons(dialog, gap: int = BUTTON_SCROLL_GAP) -> None:
    """Shorten the preview scroller so it stops ``gap`` px above OK / Cancel.

    During the first layout pass the scroller is still at (0, 0), so
    mapTo is not usable yet (dialog_row_fit.py notes the same). A
    deferred singleShot(0) call runs this again after the slot has
    its final y.
    """
    scroll = getattr(dialog, '_preview_scroll', None)
    buttons = getattr(dialog, '_buttons', None)
    if scroll is None or buttons is None:
        return
    try:
        if not dialog.isVisible():
            return
        top = scroll.mapTo(dialog, scroll.rect().topLeft()).y()
        by = buttons.mapTo(dialog, buttons.rect().topLeft()).y()
    except RuntimeError:
        return
    if top <= 0:
        return
    keep = max(1, by - top - gap)
    if scroll.height() > keep:
        scroll.setFixedHeight(keep)
        layout = dialog.layout()
        if layout is not None:
            layout.activate()


def _defer_gap_above_buttons(dialog, *, attempts: int = 8) -> None:
    from PyQt6.QtCore import QTimer

    def _try(remaining: int) -> None:
        _leave_gap_above_buttons(dialog)
        scroll = getattr(dialog, '_preview_scroll', None)
        buttons = getattr(dialog, '_buttons', None)
        if remaining <= 0 or scroll is None or buttons is None:
            return
        try:
            if not dialog.isVisible():
                QTimer.singleShot(0, lambda: _try(remaining - 1))
                return
            top = scroll.mapTo(dialog, scroll.rect().topLeft()).y()
            by = buttons.mapTo(dialog, buttons.rect().topLeft()).y()
            gap_now = by - (top + scroll.height())
        except RuntimeError:
            return
        # First layout still has the scroller at (0, 0). A later pass can
        # also restretch the slot onto the buttons. Retry until the gap
        # holds or the attempts run out.
        if top <= 0 or gap_now < BUTTON_SCROLL_GAP:
            QTimer.singleShot(0, lambda: _try(remaining - 1))

    _try(attempts)


def _fit_wrapping_note(dialog, note: QLabel, *, keep_clear=()) -> None:
    """Grow ``note`` to heightForWidth; keep it off buttons and ``keep_clear``.

    Same heightForWidth refit product Revolve uses, plus the three-way
    max UXC needs for the comma hint.
    """
    if getattr(dialog, '_fitting_note', False):
        return
    dialog._fitting_note = True
    try:
        if not note.text():
            note.setMinimumHeight(0)
            return
        _apply_wrapping_note_policy(note)
        if not note.isVisible():
            note.setVisible(True)
        layout = dialog.layout()
        for _ in range(3):
            if layout is not None:
                layout.activate()
            needed = _wrapping_note_needed_height(note)
            note.setMinimumHeight(needed)
            wrap = note.parentWidget()
            if (wrap is not None and wrap is not dialog
                    and wrap.layout() is not None):
                extra = wrap.layout().spacing()
                siblings_h = 0
                for i in range(wrap.layout().count()):
                    item = wrap.layout().itemAt(i)
                    child = item.widget() if item is not None else None
                    if child is None or child is note:
                        continue
                    siblings_h += max(
                        child.sizeHint().height(), child.height(), 0)
                wrap.setMinimumHeight(siblings_h + extra + needed)
            if layout is not None:
                layout.activate()
            hint = dialog.minimumSizeHint()
            target_w = max(dialog.width(), hint.width())
            target_h = max(dialog.height(), hint.height())
            if note.height() < needed:
                target_h = max(
                    target_h,
                    dialog.height() + (needed - note.height()))
            note_rect = _mapped_dialog_rect(dialog, note)
            buttons = dialog.findChild(QDialogButtonBox)
            if buttons is not None:
                try:
                    visible = buttons.isVisible()
                except RuntimeError:
                    visible = False
                if visible:
                    other_rect = _mapped_dialog_rect(dialog, buttons)
                    if (note_rect.intersects(other_rect)
                            or note_rect.bottom() >= other_rect.top()):
                        target_h = max(
                            target_h,
                            dialog.height()
                            + max(0, note_rect.bottom() - other_rect.top())
                            + 8)
            for other in keep_clear:
                if other is None or other is note:
                    continue
                try:
                    if not other.isVisible():
                        continue
                except RuntimeError:
                    continue
                other_rect = _mapped_dialog_rect(dialog, other)
                if note_rect.intersects(other_rect):
                    target_h = max(
                        target_h,
                        dialog.height()
                        + other_rect.intersected(note_rect).height()
                        + 8)
            grew = False
            if dialog.width() < target_w or dialog.height() < target_h:
                dialog.resize(target_w, target_h)
                grew = True
            if layout is not None:
                layout.activate()
            note_rect = _mapped_dialog_rect(dialog, note)
            still_short = note.height() < needed
            still_hit = False
            if buttons is not None:
                try:
                    visible = buttons.isVisible()
                except RuntimeError:
                    visible = False
                if visible:
                    other_rect = _mapped_dialog_rect(dialog, buttons)
                    still_hit = still_hit or note_rect.intersects(other_rect)
            for other in keep_clear:
                if other is None or other is note:
                    continue
                try:
                    if not other.isVisible():
                        continue
                except RuntimeError:
                    continue
                other_rect = _mapped_dialog_rect(dialog, other)
                still_hit = still_hit or note_rect.intersects(other_rect)
            if not still_short and not still_hit:
                break
            if not grew:
                break
    finally:
        dialog._fitting_note = False


def _show_if_session_owner(dialog) -> None:
    """Show a modeless Place form only when it owns the pick session.

    ``start`` returns None and keeps a nested newer owner when the
    previous close started another session. Showing anyway would leave
    an orphaned form that cannot receive viewport picks. A superseded
    form is rejected without a source write. ``release`` is
    identity-safe, so cleanup does not cancel or drop a different
    owner. A destroyed Qt wrapper is skipped; programmer exceptions
    and ``KeyboardInterrupt`` still propagate.
    """
    from kenforma.ui.pick_session import active
    from kenforma.ui.qt_alive import qt_alive

    session = active()
    if session is not None and session.owner is dialog:
        if qt_alive(dialog):
            dialog.show()
        return
    if not qt_alive(dialog):
        return
    try:
        dialog.reject()
    except RuntimeError:
        # Nested close already destroyed the C++ wrapper.
        return


def _unit_for_dialog(source, fallback='mm'):
    """Document unit from :func:`document_length_unit`, else ``fallback``.

    The Place form labels and the emitter must share this detector so
    a ``u.inch`` file never shows millimetres while writing inches.
    """
    from kenforma.ui.picking import Refusal
    from kenforma.ui.rounding_emit import document_length_unit

    if not str(source or '').strip():
        return fallback or 'mm', None
    got = document_length_unit(source)
    if isinstance(got, Refusal):
        return fallback or 'mm', got
    return got, None


SETBACK_UNAVAILABLE = (
    "Part.fillet cannot apply a vertex setback: OpenCASCADE's "
    "BRepFilletAPI_MakeFillet has no setback-distance API. The vertex "
    "blend, when three filleted edges meet, is computed from the incoming "
    "radii only. See the Later row Variable/face fillet setbacks."
)

#: Kernel / UI #3001 N1. A two-radius pair drops tangent_chain=;
#: the form says so instead of only unchecking the box.
TANGENT_CHAIN_OFF_NOTE = (
    'Tangent chain is off for a two-radius fillet.')

TYPE_EDGE_FILLET = 'Edge Fillet'
TYPE_FULL_ROUND = 'Full Round'
TYPE_FACE_FILLET = 'Face Fillet'

FULL_ROUND_TIP = (
    'Consumes the center face between two planar parallel sides. '
    'The blend radius is half the Side 1–Side 2 spacing — this form '
    'has no radius field. Viewport picks fill the focused face slot. '
    'Vertex setback and variable-law fillets are not in this slice.')
FACE_FILLET_TIP = (
    'Rounds shared edges between two named-face sets at a positive '
    'radius. Type names or pick faces into the focused set. '
    'Variable-law (#3665) is not in this slice.')
EDGE_FILLET_TIP = (
    'Ordinary constant-radius fillet of a named edge or a whole face. '
    'End radius is one named edge only.')
SCHEMATIC_TIP = (
    'Schematic of the selection roles, not OpenCASCADE geometry.')
NO_FAKE_RADIUS_TIP = (
    'Full Round has no typed radius. The kernel uses half the spacing '
    'between Side 1 and Side 2.')


def _rounding_type_combo_is_active(dialog: QDialog, combo: QComboBox) -> bool:
    """True while Type is the keyboard target (arrows, wheel, or popup)."""
    if combo is None or not combo.isVisible() or not combo.isEnabled():
        return False
    try:
        if combo.hasFocus() or dialog.focusWidget() is combo:
            return True
    except RuntimeError:
        return False
    view = combo.view()
    if view is None:
        return False
    if view.hasFocus():
        return True
    popup = view.window()
    return (
        popup is not None
        and popup is not combo.window()
        and popup.isVisible()
    )


def _rounding_field_is_editable(widget) -> bool:
    if widget is None:
        return False
    try:
        if not widget.isVisible() or not widget.isEnabled():
            return False
    except RuntimeError:
        return False
    if isinstance(widget, QLineEdit) and widget.isReadOnly():
        return False
    return widget.focusPolicy() != Qt.FocusPolicy.NoFocus


def _rounding_cancel_button(dialog: QDialog):
    buttons = getattr(dialog, '_buttons', None)
    if buttons is None:
        return None
    return buttons.button(QDialogButtonBox.StandardButton.Cancel)


def _author_rounding_value_focus(dialog: QDialog, candidates, *,
                                 preserve_current: bool = False,
                                 ignore_combo: bool = False) -> None:
    """Focus the first typed value, or Cancel when the form is read-only.

    Type changes retarget only when the combo is not the keyboard
    target. Arrows, wheel, and ``activated`` keep it focused; a
    programmatic ``setCurrentText`` does not. First show passes
    ``ignore_combo`` so Qt's default combo focus can be replaced.
    ``preserve_current`` is the deferred first-show timer: do not
    yank a value field the user already moved to.
    """
    try:
        if not dialog.isVisible():
            return
    except RuntimeError:
        return
    combo = getattr(dialog, '_type', None)
    if (
            not ignore_combo
            and isinstance(combo, QComboBox)
            and _rounding_type_combo_is_active(dialog, combo)
    ):
        return
    try:
        current = dialog.focusWidget()
    except RuntimeError:
        current = None
    target = None
    if str(getattr(dialog, '_read_only_reason', '') or ''):
        target = _rounding_cancel_button(dialog)
        if not _rounding_field_is_editable(target):
            target = None
            for child in dialog.findChildren(QPushButton):
                if _rounding_field_is_editable(child):
                    target = child
                    break
    else:
        for widget in candidates:
            if _rounding_field_is_editable(widget):
                target = widget
                break
        if target is None:
            target = _rounding_cancel_button(dialog)
    if target is None:
        return
    # A deferred first-show timer must not yank the user (or a viewport
    # pick slot) off another editable value field of this variant.
    if (
            preserve_current
            and current is not None
            and current is not target
            and _rounding_field_is_editable(current)
            and current in tuple(candidates)
    ):
        return
    target.setFocus(Qt.FocusReason.OtherFocusReason)


class _RoleSchematic(QWidget):
    """2D role sketch. Not a B-rep preview."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName('roundingSchematic')
        self.setMinimumHeight(108)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setToolTip(SCHEMATIC_TIP)
        self._mode = 'edge'
        self._ink = QColor('#E8F0FA')
        self._muted = QColor('#C3D0E2')
        self._fill = QColor('#0E1A30')
        self._accent = QColor('#3FA9FF')
        try:
            from kenforma.ui.theme import current_theme
            theme = current_theme()
            self._ink = QColor(theme.panel_text)
            self._muted = QColor(theme.panel_text_secondary)
            self._fill = QColor(theme.panels)
            self._accent = QColor(theme.accent)
        except Exception:
            pass

    def set_mode(self, mode: str) -> None:
        self._mode = mode or 'edge'
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), self._fill)
        painter.setPen(QPen(self._ink, 2))
        font = QFont(self.font())
        font.setPixelSize(11)
        painter.setFont(font)
        width, height = self.width(), self.height()
        mode = self._mode
        if mode == VARIANT_FULL_ROUND:
            self._paint_full_round(painter, width, height)
        elif mode == VARIANT_FACES:
            self._paint_faces(painter, width, height)
        elif mode == 'vertex':
            self._paint_vertex(painter, width, height)
        else:
            self._paint_edge(painter, width, height)
        painter.setPen(self._muted)
        painter.drawText(
            8, height - 8,
            'Schematic — not OCC geometry')

    def _paint_edge(self, painter: QPainter, width: int, height: int) -> None:
        painter.drawRoundedRect(24, 18, width - 48, height - 44, 6, 6)
        painter.setPen(QPen(self._accent, 3))
        painter.drawArc(28, 14, 36, 36, 0, 90 * 16)
        painter.setPen(self._ink)
        painter.drawText(72, 36, 'Edge / face + radius')

    def _paint_full_round(self, painter: QPainter, width: int,
                          height: int) -> None:
        left, right = 28, width - 28
        painter.setPen(QPen(self._accent, 2))
        painter.drawLine(left, 22, left, height - 36)
        painter.drawLine(right, 22, right, height - 36)
        painter.setPen(QPen(self._ink, 2))
        painter.drawArc(
            left, 18, right - left, height - 52, 0, 180 * 16)
        painter.drawText(left + 4, 18, 'Side 1')
        painter.drawText(right - 44, 18, 'Side 2')
        painter.drawText((width // 2) - 22, height - 40, 'Center')

    def _paint_faces(self, painter: QPainter, width: int, height: int) -> None:
        painter.drawRect(20, 16, width // 2 - 28, height - 48)
        painter.drawRect(width // 2 + 8, 16, width // 2 - 28, height - 48)
        painter.setPen(QPen(self._accent, 3))
        mid = width // 2
        painter.drawArc(mid - 16, 28, 32, 48, -90 * 16, 180 * 16)
        painter.setPen(self._ink)
        painter.drawText(28, 32, 'Set 1')
        painter.drawText(width // 2 + 16, 32, 'Set 2')

    def _paint_vertex(self, painter: QPainter, width: int, height: int) -> None:
        painter.drawLine(28, height - 36, 28, 20)
        painter.drawLine(28, height - 36, width - 24, height - 36)
        painter.setPen(QPen(self._accent, 2))
        painter.drawLine(28, 44, 72, height - 36)
        painter.drawLine(72, height - 36, 28, height - 36)
        painter.setPen(self._ink)
        painter.drawText(80, 40, 'Vertex + d1, d2, d3')


class FilletDialog(RowFitMixin, QDialog):
    """Radii plus the existing selector, pre-filled from the file."""

    _preview_scroll_name = 'filletPreviewScroll'

    def __init__(self, parent: Optional[QWidget] = None, *,
                 unit: str = 'mm', radius: Optional[float] = None,
                 radius_end: Optional[float] = None,
                 selector=(), title: str = 'Edit fillet',
                 taken_names=None, tangent_chain=None,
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
        self._active_role = 'side1'

        from kenforma.ui.feature_edit import format_rounding_selector
        self._selector = QLabel(format_rounding_selector(selector))
        self._selector.setWordWrap(True)
        self._selector.setObjectName('filletSelectorNote')
        self._selector.setTextFormat(Qt.TextFormat.PlainText)

        self._radius = QLineEdit()
        self._radius.setPlaceholderText(f'Radius ({unit})')
        if radius is not None:
            self._radius.setText(f'{radius:g}')
        self._radius_initial = self._radius.text()

        self._radius_end = QLineEdit()
        self._radius_end.setObjectName('filletEndRadius')
        self._radius_end.setPlaceholderText(f'End radius ({unit})')
        if radius_end is not None:
            self._radius_end.setText(f'{radius_end:g}')
        self._radius_end_initial = self._radius_end.text()

        self._setback = QLineEdit()
        self._setback.setObjectName('filletSetback')
        self._setback.setEnabled(False)
        self._setback.setPlaceholderText('not available')
        self._setback.setToolTip(SETBACK_UNAVAILABLE)

        self._note = QLabel('')
        self._note.setWordWrap(True)
        self._note.setObjectName('filletRadiusNote')
        _apply_wrapping_note_policy(self._note)
        self._fitting_note = False

        self._chain = QCheckBox('Tangent chain')
        self._chain.setObjectName('filletTangentChain')
        if tangent_chain is None:
            # A new fillet starts checked. Edit with no stored key does not.
            self._chain.setChecked(not str(title).startswith('Edit'))
        else:
            self._chain.setChecked(bool(tangent_chain))
        self._chain_initial = self._chain.isChecked()
        self._edges = list(selector or ())

        self._type = QComboBox()
        self._type.setObjectName('filletType')
        self._type.addItem(TYPE_EDGE_FILLET, '')
        self._type.addItem(TYPE_FULL_ROUND, VARIANT_FULL_ROUND)
        self._type.addItem(TYPE_FACE_FILLET, VARIANT_FACES)
        self._type.setToolTip(EDGE_FILLET_TIP)
        self._type_label = QLabel('Type')

        self._side1 = QLineEdit()
        self._side1.setObjectName('filletSide1')
        self._side1.setPlaceholderText('Named face')
        self._side1_label = QLabel('Side 1')
        self._center = QLineEdit()
        self._center.setObjectName('filletCenter')
        self._center.setPlaceholderText('Named face')
        self._center_label = QLabel('Center')
        self._side2 = QLineEdit()
        self._side2.setObjectName('filletSide2')
        self._side2.setPlaceholderText('Named face')
        self._side2_label = QLabel('Side 2')
        for field, tip in (
                (self._side1, FULL_ROUND_TIP),
                (self._center, FULL_ROUND_TIP),
                (self._side2, FULL_ROUND_TIP),
        ):
            field.setToolTip(tip)
            field.installEventFilter(self)

        self._set1 = QLineEdit()
        self._set1.setObjectName('filletSet1')
        self._set1.setPlaceholderText('Named faces, comma-separated')
        self._set1_label = QLabel('Set 1')
        self._set2 = QLineEdit()
        self._set2.setObjectName('filletSet2')
        self._set2.setPlaceholderText('Named faces, comma-separated')
        self._set2_label = QLabel('Set 2')
        self._set1.setToolTip(FACE_FILLET_TIP)
        self._set2.setToolTip(FACE_FILLET_TIP)
        self._set1.installEventFilter(self)
        self._set2.installEventFilter(self)

        seed = ''
        if selector:
            seed = str(selector[0] or '')
            if seed and '.edge_' not in seed and '.vertex_' not in seed:
                self._side1.setText(seed)
                self._set1.setText(seed)

        self._schematic = _RoleSchematic(self)
        self._schematic_natural_height = self._schematic.minimumHeight()
        self._preview_scroll = None
        self._preview = QLabel(
            f'Schematic — not OCC geometry. Radius in {unit}.')
        self._preview.setWordWrap(True)
        self._preview.setObjectName('filletPreviewNote')
        self._preview.setTextFormat(Qt.TextFormat.PlainText)
        self._preview.setToolTip(SCHEMATIC_TIP)

        form = QFormLayout()
        follow_chrome_gap(form, self)
        form.addRow(self._type_label, self._type)
        self._selector_label = QLabel('Faces / edges')
        form.addRow(self._selector_label, self._selector)
        self._radius_label = QLabel(f'Radius ({unit})')
        form.addRow(self._radius_label, self._radius)
        self._end_label = QLabel(f'End radius ({unit})')
        form.addRow(self._end_label, self._radius_end)
        self._setback_label = QLabel('Setback (not available)')
        form.addRow(self._setback_label, self._setback)
        form.addRow('', self._chain)
        form.addRow(self._side1_label, self._side1)
        form.addRow(self._center_label, self._center)
        form.addRow(self._side2_label, self._side2)
        form.addRow(self._set1_label, self._set1)
        form.addRow(self._set2_label, self._set2)
        form.addRow('', self._schematic)
        form.addRow('', self._preview)
        form.addRow('', self._note)
        self._form = form
        self._sync_end_radius()
        self._radius_end.textChanged.connect(self._sync_chain_for_end)
        self._radius.textChanged.connect(self._refresh_preview)
        self._side1.textChanged.connect(self._refresh_preview)
        self._center.textChanged.connect(self._refresh_preview)
        self._side2.textChanged.connect(self._refresh_preview)
        self._set1.textChanged.connect(self._refresh_preview)
        self._set2.textChanged.connect(self._refresh_preview)
        self._type.currentIndexChanged.connect(self._sync_type)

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

        self.setTabOrder(self._type, self._side1)
        self.setTabOrder(self._side1, self._center)
        self.setTabOrder(self._center, self._side2)
        self.setTabOrder(self._side2, self._set1)
        self.setTabOrder(self._set1, self._set2)
        self.setTabOrder(self._set2, self._radius)
        self.setTabOrder(self._radius, self._radius_end)

        if self._read_only_reason:
            self._set_note(self._read_only_reason)
            if self._ok is not None:
                self._ok.setEnabled(False)
            self._type.setEnabled(False)
            self._radius.setReadOnly(True)
            self._radius_end.setReadOnly(True)
            self._chain.setEnabled(False)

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
        if variant == VARIANT_FULL_ROUND:
            return (self._side1, self._center, self._side2)
        if variant == VARIANT_FACES:
            return (self._set1, self._set2, self._radius)
        return (self._radius, self._radius_end)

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

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.FocusIn:
            mapping = {
                self._side1: 'side1',
                self._center: 'center',
                self._side2: 'side2',
                self._set1: 'set1',
                self._set2: 'set2',
            }
            role = mapping.get(obj)
            if role:
                self._active_role = role
        return super().eventFilter(obj, event)

    def _current_variant(self) -> str:
        if not self._for_place:
            return ''
        return str(self._type.currentData() or '')

    def _sync_type(self, *_args) -> None:
        variant = self._current_variant()
        place = self._for_place and not self._read_only_reason
        self._type_label.setVisible(place)
        self._type.setVisible(place)
        ordinary = variant == ''
        full = variant == VARIANT_FULL_ROUND
        faces = variant == VARIANT_FACES
        self._selector.setVisible(ordinary)
        self._selector_label.setVisible(ordinary)
        self._chain.setVisible(ordinary)
        self._setback.setVisible(ordinary)
        self._setback_label.setVisible(ordinary)
        show_radius = ordinary or faces
        self._radius_label.setVisible(show_radius)
        self._radius.setVisible(show_radius)
        if not ordinary:
            self._end_label.setVisible(False)
            self._radius_end.setVisible(False)
            self._radius_end.setEnabled(False)
        else:
            self._sync_end_radius()
        for widget in (
                self._side1, self._side1_label, self._center,
                self._center_label, self._side2, self._side2_label):
            widget.setVisible(full)
        for widget in (self._set1, self._set1_label, self._set2, self._set2_label):
            widget.setVisible(faces)
        show_preview = place
        self._schematic.setVisible(show_preview)
        self._preview.setVisible(show_preview)
        if self._preview_scroll is not None:
            self._preview_scroll.setVisible(show_preview)
        if full:
            self._type.setToolTip(FULL_ROUND_TIP)
            self._radius.setToolTip(NO_FAKE_RADIUS_TIP)
            self.setWindowTitle(TYPE_FULL_ROUND)
            self._schematic.set_mode(VARIANT_FULL_ROUND)
        elif faces:
            self._type.setToolTip(FACE_FILLET_TIP)
            self._radius.setToolTip(FACE_FILLET_TIP)
            self.setWindowTitle(TYPE_FACE_FILLET)
            self._schematic.set_mode(VARIANT_FACES)
        else:
            self._type.setToolTip(EDGE_FILLET_TIP)
            self._radius.setToolTip(EDGE_FILLET_TIP)
            if place:
                self.setWindowTitle(self._place_title)
            self._schematic.set_mode('edge')
        self._refresh_preview()
        self._focus_first_value_field()
        # Once the shown / hidden rows and the preview text are laid out.
        QTimer.singleShot(0, self._fit_to_type)

    def _fit_to_type(self) -> None:
        # A shown dialog only ever grows on its own: after a Type change
        # or a chrome font change, fit it to the rows now shown, as Chamfer.
        fit_dialog_to_rows(self)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            # After every row has the new font (Qt sends the change to the
            # dialog and its rows in no fixed order), as Reference Geometry.
            QTimer.singleShot(0, self._fit_to_type)

    def _refresh_preview(self, *_args) -> None:
        variant = self._current_variant()
        unit = self._unit
        if variant == VARIANT_FULL_ROUND:
            self._preview.setText(
                f'Schematic — not OCC geometry. Full Round has no typed '
                f'radius; the blend is half the Side 1–Side 2 spacing '
                f'({unit}). '
                f'Side 1 {self._side1.text().strip() or "(empty)"}; '
                f'Center {self._center.text().strip() or "(empty)"}; '
                f'Side 2 {self._side2.text().strip() or "(empty)"}.')
            return
        if variant == VARIANT_FACES:
            radius = self._radius.text().strip() or '(empty)'
            self._preview.setText(
                f'Schematic — not OCC geometry. Face Fillet radius '
                f'{radius} {unit}. Set 1 {self._set1.text().strip() or "(empty)"}; '
                f'Set 2 {self._set2.text().strip() or "(empty)"}.')
            return
        radius = self._radius.text().strip() or '(empty)'
        self._preview.setText(
            f'Schematic — not OCC geometry. Edge Fillet radius '
            f'{radius} {unit}.')

    def _chosen_name(self) -> str:
        if self._name_field is None:
            return ''
        return self._name_field.text()

    def radius_magnitude(self) -> Optional[float]:
        return self._positive_magnitude(self._radius)

    def radius_end_magnitude(self) -> Optional[float]:
        """Optional end radius. Blank keeps the constant form."""
        text = self._radius_end.text().strip()
        if not text:
            return None
        return self._positive_magnitude(self._radius_end)

    def _positive_magnitude(self, field: QLineEdit) -> Optional[float]:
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

    def _one_named_edge(self) -> bool:
        from kenforma.geometry.rounding_select import is_edge_identifier
        edges = [item for item in self._edges if is_edge_identifier(item)]
        faces = [item for item in self._edges if item and not is_edge_identifier(item)]
        return len(edges) == 1 and not faces

    def _sync_end_radius(self) -> None:
        """End radius is one named edge only; whole-face stays constant.

        A pre-filled end (a two-radius feature whose selector chrome
        is empty) still shows the field so Edit Feature does not hide
        r1.
        """
        if self._current_variant():
            return
        one_edge = self._one_named_edge()
        has_end = bool(self._radius_end_initial.strip())
        show_end = one_edge or has_end
        self._end_label.setVisible(show_end)
        self._radius_end.setVisible(show_end)
        self._radius_end.setEnabled(show_end)
        if show_end:
            self._radius_label.setText(f'Start radius ({self._unit})')
            self._radius.setPlaceholderText(f'Start radius ({self._unit})')
        else:
            self._radius_label.setText(f'Radius ({self._unit})')
            self._radius.setPlaceholderText(f'Radius ({self._unit})')
            self._radius_end.clear()
        self._sync_chain_for_end()

    def _sync_chain_for_end(self, *_args) -> None:
        """A two-radius pair cannot travel with tangent_chain=."""
        has_end = bool(self._radius_end.text().strip()) and self._one_named_edge()
        self._chain.setEnabled(not has_end and not self._read_only_reason)
        if has_end:
            self._chain.setChecked(False)
            self._set_note(TANGENT_CHAIN_OFF_NOTE)
        elif self._note.text() == TANGENT_CHAIN_OFF_NOTE:
            self._set_note('')

    def filter_hit(self, hit):
        """None to accept a named edge or face. A string refuses it."""
        ident = hit if isinstance(hit, str) else getattr(hit, 'identifier', '')
        if not ident:
            return 'Fillet takes a named edge or a named face.'
        from kenforma.geometry.rounding_select import is_edge_identifier
        from kenforma.geometry.vertex import is_vertex_identifier
        variant = self._current_variant()
        if variant in (VARIANT_FULL_ROUND, VARIANT_FACES):
            if is_edge_identifier(ident) or is_vertex_identifier(ident):
                return ROLE_NOT_A_FACE
            if '.' not in ident:
                return ROLE_NOT_A_FACE
            return None
        if is_edge_identifier(ident) or '.' in ident:
            return None
        return 'Fillet takes a named edge or a named face.'

    def preview_hit(self, hit) -> None:
        """Toggle a named edge on the active set. A face replaces it.

        Preview does not write the file.
        """
        ident = hit if isinstance(hit, str) else getattr(hit, 'identifier', '')
        from kenforma.geometry.rounding_select import is_edge_identifier
        variant = self._current_variant()
        if variant == VARIANT_FULL_ROUND:
            self._assign_full_round_pick(ident)
            self._refresh_preview()
            return
        if variant == VARIANT_FACES:
            self._assign_face_set_pick(ident)
            self._refresh_preview()
            return
        if is_edge_identifier(ident):
            if ident in self._edges:
                self._edges = [item for item in self._edges if item != ident]
            else:
                self._edges.append(ident)
        else:
            self._edges = [ident]
        from kenforma.ui.feature_edit import format_rounding_selector
        self._selector.setText(format_rounding_selector(tuple(self._edges)))
        self._sync_end_radius()

    def _assign_full_round_pick(self, ident: str) -> None:
        role = self._active_role
        if role == 'center':
            self._center.setText(ident)
        elif role == 'side2':
            self._side2.setText(ident)
        else:
            self._side1.setText(ident)

    def _assign_face_set_pick(self, ident: str) -> None:
        field = self._set2 if self._active_role == 'set2' else self._set1
        try:
            faces = list(parse_named_faces(field.text()))
        except ValueError as exc:
            self._set_note(str(exc) or MIXED_INVALID_FACES)
            return
        if ident in faces:
            faces = [item for item in faces if item != ident]
        else:
            faces.append(ident)
        field.setText(', '.join(faces))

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
        """Readable refusal, or '' when Apply may write."""
        if self._read_only_reason:
            return self._read_only_reason
        if self._unit_refusal is not None:
            return self._unit_refusal.message
        stale = self._stale_message()
        if stale:
            return stale
        variant = self._current_variant()
        if variant == VARIANT_FULL_ROUND:
            return self._full_round_error()
        if variant == VARIANT_FACES:
            return self._face_fillet_error()
        hint = decimal_comma_hint(self._radius.text())
        if hint is not None:
            return hint
        if self.radius_magnitude() is None:
            text = normalize_numeric_text(self._radius.text())
            if text:
                try:
                    value = float(text)
                except ValueError:
                    value = None
                if value is not None and not math.isfinite(value):
                    return NONFINITE_MAGNITUDE
            return f'Fillet needs a radius in {self._unit}.'
        if self._radius_end.text().strip():
            hint = decimal_comma_hint(self._radius_end.text())
            if hint is not None:
                return hint
            if self.radius_end_magnitude() is None:
                return f'Fillet needs an end radius in {self._unit}.'
        if self._name_field is not None:
            problem = self._name_field.problem()
            if problem:
                return problem
        return ''

    def _full_round_error(self) -> str:
        from kenforma.ui.rounding_place import _named_face_token

        side1, center, side2 = (
            self._side1.text().strip(),
            self._center.text().strip(),
            self._side2.text().strip(),
        )
        for token in (side1, center, side2):
            if extra_full_round_tokens(token):
                return FULL_ROUND_EXTRA_TOKEN
        faces = []
        for token in (side1, center, side2):
            if not token:
                continue
            face = _named_face_token(token)
            if not face:
                return ROLE_NOT_A_FACE
            faces.append(face)
        if len(faces) != 3:
            if side1 and center and side2 and len(set(
                    (side1, center, side2))) != 3:
                return DUPLICATE_ROLES
            return FULL_ROUND_NEEDS_FACES
        if len(set(faces)) != 3:
            return DUPLICATE_ROLES
        return ''

    def _face_fillet_error(self) -> str:
        try:
            set1 = parse_named_faces(self._set1.text())
            set2 = parse_named_faces(self._set2.text())
        except ValueError as exc:
            return str(exc) or MIXED_INVALID_FACES
        if self._set1.text().strip() and not set1:
            return ROLE_NOT_A_FACE
        if self._set2.text().strip() and not set2:
            return ROLE_NOT_A_FACE
        if set1 and set2 and set(set1) & set(set2):
            return DUPLICATE_ROLES
        if not set1 or not set2 or self.radius_magnitude() is None:
            hint = decimal_comma_hint(self._radius.text())
            if hint is not None:
                return hint
            text = normalize_numeric_text(self._radius.text())
            if text:
                try:
                    value = float(text)
                except ValueError:
                    value = None
                if value is not None and not math.isfinite(value):
                    return NONFINITE_MAGNITUDE
            return FACE_FILLET_NEEDS_SETS
        return ''

    def ordinary_placement(self, edge: str):
        """The pre-Type-selector Place record. ``edge`` is the menu handle."""
        from kenforma.ui.rounding_place import RoundingPlacement
        return RoundingPlacement(
            kind='fillet',
            edge=edge,
            magnitude=self.radius_magnitude(),
            radius_end=self.radius_end_magnitude(),
            name=self._chosen_name(),
            tangent_chain=bool(self._chain.isChecked()),
        )

    def modeless_ordinary_placement(self):
        """The pre-Type-selector modeless Place record from picked edges."""
        from kenforma.ui.rounding_place import RoundingPlacement
        if self.radius_magnitude() is None:
            return None
        edges = list(self._edges)
        if not edges:
            return None
        return RoundingPlacement(
            kind='fillet',
            edge=edges[0],
            magnitude=self.radius_magnitude(),
            radius_end=self.radius_end_magnitude(),
            name=self._chosen_name(),
            tangent_chain=bool(self._chain.isChecked()),
            sets=((self.radius_magnitude(), tuple(edges)),)
            if len(edges) > 1 else (),
        )

    def placement(self):
        """Current Type's placement, or None when the form is invalid."""
        from kenforma.ui.rounding_place import RoundingPlacement
        if self.commit_error():
            return None
        variant = self._current_variant()
        if variant == VARIANT_FULL_ROUND:
            return RoundingPlacement(
                kind='fillet',
                edge=self._center.text().strip(),
                variant=VARIANT_FULL_ROUND,
                side1=self._side1.text().strip(),
                center=self._center.text().strip(),
                side2=self._side2.text().strip(),
                name=self._chosen_name(),
            )
        if variant == VARIANT_FACES:
            try:
                set1 = parse_named_faces(self._set1.text())
                set2 = parse_named_faces(self._set2.text())
            except ValueError:
                return None
            if not set1 or not set2:
                return None
            return RoundingPlacement(
                kind='fillet',
                edge=set1[0],
                magnitude=self.radius_magnitude(),
                variant=VARIANT_FACES,
                set1=set1,
                set2=set2,
                name=self._chosen_name(),
            )
        return self.modeless_ordinary_placement()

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
            if not self._current_variant() and not self._edges:
                self._set_note('Fillet needs a named edge or a named face.')
                return
            commit()
            self.close()
            return
        super().accept()


def ask_fillet_edit(parent: Optional[QWidget], edit, *, unit: str = 'mm'):
    """Modal form, pre-filled. None if the user cancels.

    ``edit`` is a :class:`~kenforma.ui.feature_edit.FilletEdit`. The
    returned record keeps the feature's name and selector; the form
    only collects radius. An advanced ``fillet_full_round`` /
    ``fillet_faces`` call opens read-only and returns None so Edit
    cannot rewrite it as an ordinary radius.
    """
    from kenforma.ui.feature_edit import FilletEdit

    reason = detect_advanced_edit(parent, edit)
    dialog = FilletDialog(
        _qt_parent(parent),
        unit=unit,
        radius=getattr(edit, 'radius', None),
        radius_end=getattr(edit, 'radius_end', None),
        selector=getattr(edit, 'selector', ()) or (),
        title=f"Edit {getattr(edit, 'name', 'fillet')}",
        tangent_chain=getattr(edit, 'tangent_chain', None),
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
    radius = dialog.radius_magnitude()
    radius_end = dialog.radius_end_magnitude()
    sets = tuple(getattr(edit, 'sets', ()) or ())
    # One set takes the dialog radius, including when the source parse
    # stored None for a raw ``(2.0 * mm, edges)`` tuple. Two or more
    # sets keep their own radii; the apply path refuses a radius change.
    if len(sets) == 1:
        sets = ((radius, tuple(sets[0][1])),)
    return FilletEdit(
        name=edit.name,
        radius=radius,
        radius_end=radius_end,
        selector=getattr(edit, 'selector', ()) or (),
        sets=sets,
        tangent_chain=bool(dialog._chain.isChecked()),
        chain_changed=dialog._chain.isChecked() != dialog._chain_initial,
        radius_changed=dialog._radius.text().strip()
        != dialog._radius_initial.strip(),
        radius_end_changed=dialog._radius_end.text().strip()
        != dialog._radius_end_initial.strip(),
    )


def ask_fillet_place(parent: Optional[QWidget], edge: str, *,
                     unit: str = 'mm', taken_names=None):
    """Modal Place-fillet form. None if the user cancels.

    Reuses :class:`FilletDialog`; the selector is the face or
    named edge the menu named and stays put. The returned record
    is a :class:`~kenforma.ui.rounding_place.RoundingPlacement`.
    Ordinary Edge Fillet still returns the same fields as before
    the Type selector.
    """
    from kenforma.geometry.rounding_select import is_edge_identifier

    title = 'Fillet edge' if is_edge_identifier(edge) else 'Fillet face'
    dialog = FilletDialog(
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


def open_fillet_place(parent, edge: str, *, unit: str = 'mm',
                      taken_names=None, on_commit=None):
    """Modeless Place-fillet. ``show()``, not ``exec()``.

    Uses U1's pick session: ``start()`` returns None, viewport
    clicks go through ``offer_pick(hit)``, and OK runs module
    ``commit()``. A pick updates the dialog and writes nothing.
    Shown only when this form owns the installed session; a
    superseded start rejects the never-shown form.
    """
    from kenforma.geometry.rounding_select import is_edge_identifier
    from kenforma.ui.pick_session import start

    title = 'Fillet edge' if is_edge_identifier(edge) else 'Fillet face'
    dialog = FilletDialog(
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
            if dialog.radius_magnitude() is None:
                return
            placement = dialog.modeless_ordinary_placement()
        if placement is None:
            return
        dialog._committed = True
        if on_commit is not None:
            on_commit(placement)

    start(dialog, pick_filter=dialog.filter_hit,
          on_preview=dialog.preview_hit, on_commit=_commit)
    _show_if_session_owner(dialog)
    return dialog
