"""
kenforma.ui.product_driven_patterns_dialog
==========================================
Pattern references/options… — retarget an existing curve / sketch /
fill pattern without editing the source by hand.

Opened from the existing Edit curve / sketch / fill forms. Apply
owns one ``_replace_feature_source`` write plus the host's rerun /
dirty / title / status. Cancel, Esc, and a refused Apply leave the
file and the live model unchanged. Pattern type and feature name stay
put.
"""

from __future__ import annotations

import math
from typing import Optional

from kenforma.ui._numeric_text import normalize_numeric_text
from kenforma.ui.feature_name import features_in_use
from kenforma.ui.picking import Refusal
from kenforma.ui._source_rewrite import (
    LENGTH_EXPORTS,
    convert_magnitude,
    detect_document_units,
    display_magnitude,
    parse_quantity_node,
    parse_source,
    refuse_exception,
)
from kenforma.ui.product_driven_patterns import (
    ALIGN_NONE_TIP,
    ALIGN_TANGENT_TIP,
    CURVE_TIP,
    FILL_SKETCH_TIP,
    FILL_SPACING_TIP,
    MISSING_HOST,
    NAME_TYPE_FIXED,
    OPTIONS_LABEL,
    POINTS_READONLY,
    PREVIEW_NOT_CERTIFIED,
    SEED_TIP,
    SKETCH_POINTS_TIP,
    DrivenPatternRetarget,
    apply_owned_driven_pattern,
    author_point_names,
    format_preview_rows,
    host_supports_driven_pattern_retarget,
    list_curve_options,
    list_fill_sketch_options,
    list_seed_options,
    list_sketch_point_options,
    missing_host_reason,
    preview_stations,
)

try:
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QColor, QPalette
    from PyQt6.QtWidgets import (
        QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
        QLabel, QLineEdit, QListWidget, QListWidgetItem, QSizePolicy,
        QVBoxLayout, QWidget,
    )
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False


_ALIGN_ROWS = (
    ('none', 'None (arc-length)'),
    ('tangent', 'Tangent'),
)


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
        'button_bg': tokens['button_bg'],
        'button_fg': tokens['button_fg'],
        'checked_bg': tokens['checked_bg'],
        'checked_fg': tokens['checked_fg'],
        'hover_bg': tokens['hover_bg'],
        'hover_fg': tokens['hover_fg'],
    }


def _paint(widget, colors: dict[str, str]) -> None:
    pal = widget.palette()
    pal.setColor(QPalette.ColorRole.Window, QColor(colors['bg']))
    pal.setColor(QPalette.ColorRole.Base, QColor(colors['surface']))
    pal.setColor(QPalette.ColorRole.Text, QColor(colors['text']))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(colors['text']))
    pal.setColor(QPalette.ColorRole.Button, QColor(colors['button_bg']))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(colors['button_fg']))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(colors['checked_bg']))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor(colors['checked_fg']))
    widget.setPalette(pal)
    widget.setAutoFillBackground(True)
    widget.setStyleSheet(
        f"QDialog, QWidget {{ background: {colors['bg']}; color: {colors['text']}; }}"
        f"QLabel {{ color: {colors['text']}; }}"
        f"QLabel#drivenPatternNote {{ color: {colors['error']}; }}"
        f"QLabel#drivenPatternHint {{ color: {colors['subtext']}; }}"
        f"QLabel#drivenPatternFixedNote, QLabel#drivenPatternPointsNote "
        f"{{ color: {colors['subtext']}; }}"
        f"QListWidget {{ background: {colors['surface']}; color: {colors['text']}; "
        f"border: 1px solid {colors['line']}; }}"
        f"QListWidget::item:selected {{ background: {colors['checked_bg']}; "
        f"color: {colors['checked_fg']}; }}"
        f"QListWidget::item:hover {{ background: {colors['hover_bg']}; "
        f"color: {colors['hover_fg']}; }}"
        f"QLineEdit, QComboBox {{ background: {colors['surface']}; "
        f"color: {colors['text']}; border: 1px solid {colors['line']}; }}"
    )


class PatternDrivenOptionsDialog(QDialog if _QT else object):
    """Seed / curve / sketch / spacing retarget form."""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        kind: str = 'pattern_curve',
        edit=None,
        host=None,
        part=None,
        source: str = '',
        unit: str = 'mm',
        count=None,
        align: str = 'none',
        spacing=None,
    ):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._kind = kind
        self._edit = edit
        self._host = host if host is not None else parent
        self._part = part if part is not None else getattr(
            self._host, '_last_part', None)
        editor = getattr(self._host, '_editor', None)
        if source:
            self._base_source = source
        elif editor is not None and callable(getattr(editor, 'text', None)):
            self._base_source = editor.text()
        else:
            self._base_source = ''
        self._unit = unit or 'mm'
        self._file_path = getattr(self._host, '_file_path', None)
        self._document_id = getattr(self._host, '_warm_document_id', None)
        self._consumed = False
        self._last_error = ''
        self._last_edit = None
        self._fitting_note = False
        name = str(getattr(edit, 'name', '') or '')
        title = f'{OPTIONS_LABEL} — {name}' if name else OPTIONS_LABEL
        self.setWindowTitle(title)
        self.setObjectName('drivenPatternOptions')
        self.setModal(True)
        self.setMinimumWidth(320)
        colors = _theme_colors()
        _paint(self, colors)

        seed = str(getattr(edit, 'feature', '') or '')
        curve = str(getattr(edit, 'curve', '') or '')
        sketch = str(getattr(edit, 'sketch', '') or '')
        if count is None:
            count = getattr(edit, 'count', None)
        if spacing is None:
            spacing = getattr(edit, 'spacing', None)
        align = align or getattr(edit, 'align', 'none') or 'none'

        self._name = QLabel(name or '—')
        self._name.setObjectName('drivenPatternName')
        self._name.setWordWrap(True)
        self._name.setToolTip(NAME_TYPE_FIXED)
        self._kind_label = QLabel(kind.replace('_', ' '))
        self._kind_label.setObjectName('drivenPatternKind')
        self._kind_label.setWordWrap(True)
        self._kind_label.setToolTip(NAME_TYPE_FIXED)
        self._fixed_note = QLabel(NAME_TYPE_FIXED)
        self._fixed_note.setObjectName('drivenPatternFixedNote')
        self._fixed_note.setWordWrap(True)

        self._seed = QComboBox()
        self._seed.setObjectName('drivenPatternSeed')
        self._seed.setToolTip(SEED_TIP)
        self._fill_combo(self._seed, list_seed_options(self._part, name), seed)

        self._curve = QComboBox()
        self._curve.setObjectName('drivenPatternCurve')
        self._curve.setToolTip(CURVE_TIP)
        self._fill_combo(
            self._curve, list_curve_options(self._part, name), curve)

        self._sketch = QComboBox()
        self._sketch.setObjectName('drivenPatternSketch')
        self._points = QListWidget()
        self._points.setObjectName('drivenPatternPoints')
        self._points.setMinimumHeight(72)
        self._points.setAlternatingRowColors(False)
        self._points.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._points.setWordWrap(True)

        self._count = QLineEdit()
        self._count.setObjectName('drivenPatternCount')
        self._count.setPlaceholderText('Count (≥ 2)')
        if count is not None:
            self._count.setText(str(int(count)))
        self._align = QComboBox()
        self._align.setObjectName('drivenPatternAlign')
        for key, label in _ALIGN_ROWS:
            self._align.addItem(label, key)
        index = self._align.findData(align if align in ('none', 'tangent') else 'none')
        if index >= 0:
            self._align.setCurrentIndex(index)
        none_idx = self._align.findData('none')
        tan_idx = self._align.findData('tangent')
        if none_idx >= 0:
            self._align.setItemData(none_idx, ALIGN_NONE_TIP, Qt.ItemDataRole.ToolTipRole)
        if tan_idx >= 0:
            self._align.setItemData(tan_idx, ALIGN_TANGENT_TIP, Qt.ItemDataRole.ToolTipRole)
        self._align.setToolTip(ALIGN_NONE_TIP if align != 'tangent' else ALIGN_TANGENT_TIP)

        self._spacing = QLineEdit()
        self._spacing.setObjectName('drivenPatternSpacing')
        self._spacing.setPlaceholderText(f'Spacing ({self._unit})')
        self._spacing.setToolTip(FILL_SPACING_TIP)
        self._spacing_unit = QComboBox()
        self._spacing_unit.setObjectName('drivenPatternSpacingUnit')
        self._spacing_unit.setToolTip(FILL_SPACING_TIP)
        for token in LENGTH_EXPORTS:
            self._spacing_unit.addItem(token)
        display_unit = self._unit
        detected = detect_document_units(self._base_source)
        if detected.length_label:
            display_unit = detected.length_label
        index = self._spacing_unit.findText(display_unit)
        if index >= 0:
            self._spacing_unit.setCurrentIndex(index)
        elif display_unit:
            self._spacing_unit.insertItem(0, display_unit)
            self._spacing_unit.setCurrentIndex(0)
        prefill = self._prefill_spacing(spacing, display_unit)
        if prefill is not None:
            mag_text, unit_name = prefill
            self._spacing.setText(mag_text)
            unit_index = self._spacing_unit.findText(unit_name)
            if unit_index >= 0:
                self._spacing_unit.setCurrentIndex(unit_index)

        if kind == 'pattern_sketch':
            self._sketch.setToolTip(SKETCH_POINTS_TIP)
            sketches = [row[0] for row in list_sketch_point_options(
                self._part, name)]
            self._fill_combo(self._sketch, sketches, sketch)
            self._reload_points()
        elif kind == 'pattern_fill':
            self._sketch.setToolTip(FILL_SKETCH_TIP)
            self._fill_combo(
                self._sketch, list_fill_sketch_options(self._part, name),
                sketch)
        self._sketch.currentTextChanged.connect(self._on_path_changed)
        self._curve.currentTextChanged.connect(self._on_path_changed)
        self._count.textChanged.connect(self._refresh_preview)
        self._align.currentIndexChanged.connect(self._refresh_preview)
        self._spacing.textChanged.connect(self._refresh_preview)
        self._spacing_unit.currentTextChanged.connect(self._refresh_preview)
        self._seed.currentTextChanged.connect(self._refresh_preview)

        self._preview = QListWidget()
        self._preview.setObjectName('drivenPatternPreview')
        self._preview.setMinimumHeight(88)
        self._preview.setWordWrap(True)
        self._preview.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._preview.setTextElideMode(Qt.TextElideMode.ElideNone)
        self._preview.setToolTip(
            'Instance 0 is the seed (identity). Later rows are relative '
            'placements. ' + PREVIEW_NOT_CERTIFIED)

        self._hint = QLabel('')
        self._hint.setObjectName('drivenPatternHint')
        self._hint.setWordWrap(True)
        if kind == 'pattern_curve':
            self._hint.setText(ALIGN_NONE_TIP)
        elif kind == 'pattern_fill':
            self._hint.setText(FILL_SPACING_TIP)
        else:
            self._hint.setText(SKETCH_POINTS_TIP)

        self._note = QLabel('')
        self._note.setObjectName('drivenPatternNote')
        self._note.setWordWrap(True)
        self._note.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        form = QFormLayout()
        form.addRow('Pattern', self._name)
        form.addRow('Type', self._kind_label)
        form.addRow('', self._fixed_note)
        form.addRow('Seed', self._seed)
        if kind == 'pattern_curve':
            form.addRow('Curve', self._curve)
            form.addRow('Count', self._count)
            form.addRow('Align', self._align)
        elif kind == 'pattern_sketch':
            form.addRow('Sketch', self._sketch)
            form.addRow('Author points', self._points)
            self._points_note = QLabel(POINTS_READONLY)
            self._points_note.setObjectName('drivenPatternPointsNote')
            self._points_note.setWordWrap(True)
            form.addRow('', self._points_note)
        else:
            form.addRow('Boundary', self._sketch)
            spacing_row = QWidget()
            spacing_layout = QHBoxLayout(spacing_row)
            spacing_layout.setContentsMargins(0, 0, 0, 0)
            spacing_layout.addWidget(self._spacing)
            spacing_layout.addWidget(self._spacing_unit)
            form.addRow('Spacing', spacing_row)
        form.addRow('Stations', self._preview)
        form.addRow('', self._hint)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Apply
            | QDialogButtonBox.StandardButton.Cancel)
        self._apply_btn = buttons.button(QDialogButtonBox.StandardButton.Apply)
        self._apply_btn.setObjectName('drivenPatternApply')
        self._apply_btn.setText('Apply')
        self._apply_btn.clicked.connect(self.apply_retarget)
        buttons.rejected.connect(self.reject)
        self._buttons = buttons

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        layout.addLayout(form)
        layout.addWidget(self._note)
        layout.addWidget(buttons)
        # Fields this kind does not lay out stay hidden children of the
        # dialog. Parentless, they were hidden top-level widgets that
        # outlived close() until garbage collection (UI #4001 F-1 class).
        for field in (self._curve, self._count, self._align, self._sketch,
                      self._points, self._spacing, self._spacing_unit):
            if field.parent() is None:
                field.setParent(self)
                field.hide()

        if not host_supports_driven_pattern_retarget(self._host):
            self._apply_btn.setEnabled(False)
            self._show_note(missing_host_reason())
        self._refresh_preview()

    @property
    def consumed(self) -> bool:
        return self._consumed

    @property
    def last_error(self) -> str:
        return self._last_error

    @property
    def last_edit(self):
        return self._last_edit

    def _fill_combo(self, combo: QComboBox, names, current: str) -> None:
        combo.clear()
        seen = []
        for name in names:
            if name and name not in seen:
                combo.addItem(name)
                seen.append(name)
        if current and current not in seen:
            combo.insertItem(0, current)
        if current:
            index = combo.findText(current)
            if index >= 0:
                combo.setCurrentIndex(index)

    def _prefill_spacing(self, spacing, display_unit: str):
        """Document-unit magnitude plus the combo unit. Never ``:g``."""
        parsed = self._original_spacing()
        if parsed is not None:
            magnitude, orig_unit = parsed
            converted = convert_magnitude(magnitude, orig_unit, display_unit)
            if isinstance(converted, Refusal):
                return display_magnitude(magnitude), orig_unit
            return display_magnitude(converted), display_unit
        if spacing is None:
            return None
        if isinstance(spacing, str):
            spacing = normalize_numeric_text(spacing)
        try:
            value = float(spacing)
        except (TypeError, ValueError, OverflowError):
            return None
        if not math.isfinite(value):
            return None
        return display_magnitude(value), display_unit

    def _original_spacing(self):
        if self._kind != 'pattern_fill' or not self._base_source:
            return None
        from kenforma.ui.feature_edit import (
            _find_pattern_fill_call, _keyword,
        )

        name = str(getattr(self._edit, 'name', '') or '')
        tree = parse_source(self._base_source)
        if isinstance(tree, Refusal):
            return None
        found = _find_pattern_fill_call(tree, name, ())
        if isinstance(found, Refusal):
            return None
        _name, call = found
        spacing_kw = _keyword(call, 'spacing')
        spacing_arg = None if spacing_kw is not None else (
            call.args[2] if len(call.args) >= 3 else None)
        node = spacing_kw.value if spacing_kw is not None else spacing_arg
        parsed = parse_quantity_node(node, self._base_source)
        if not parsed or isinstance(parsed, Refusal):
            return None
        return parsed['magnitude'], parsed['unit_name']

    def _reload_points(self) -> None:
        self._points.clear()
        sketch = self._sketch.currentText().strip()
        names = author_point_names(self._part, sketch) if sketch else ()
        for name in names:
            item = QListWidgetItem(name)
            item.setFlags(
                Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self._points.addItem(item)

    def _on_path_changed(self, _text: str = '') -> None:
        if self._kind == 'pattern_sketch':
            self._reload_points()
        if self._kind == 'pattern_curve':
            align = str(self._align.currentData() or 'none')
            self._align.setToolTip(
                ALIGN_TANGENT_TIP if align == 'tangent' else ALIGN_NONE_TIP)
        self._refresh_preview()

    def _selected_points(self) -> tuple[str, ...]:
        names = []
        for row in range(self._points.count()):
            item = self._points.item(row)
            if item is not None:
                names.append(item.text())
        return tuple(names)

    def current_spec(self) -> DrivenPatternRetarget:
        name = str(getattr(self._edit, 'name', '') or '')
        count = None
        raw = normalize_numeric_text(self._count.text())
        if raw:
            try:
                count = int(raw)
            except ValueError:
                count = raw  # type: ignore[assignment]
        spacing = None
        typed = self._spacing.text()
        raw = normalize_numeric_text(typed)
        if raw:
            try:
                spacing = float(raw)
                if not math.isfinite(spacing):
                    spacing = typed
            except ValueError:
                spacing = typed
        return DrivenPatternRetarget(
            kind=self._kind,
            name=name,
            seed=self._seed.currentText().strip(),
            curve=self._curve.currentText().strip(),
            sketch=self._sketch.currentText().strip(),
            points=self._selected_points(),
            count=count if self._kind == 'pattern_curve' else None,
            align=str(self._align.currentData() or 'none'),
            spacing=spacing if self._kind == 'pattern_fill' else None,
            unit=self._unit,
            spacing_unit=(
                self._spacing_unit.currentText().strip() or self._unit
                if self._kind == 'pattern_fill' else ''),
        )

    def _refresh_preview(self) -> None:
        try:
            spec = self.current_spec()
            rows = preview_stations(self._part, spec)
        except Exception as exc:
            rows = refuse_exception(exc)
        self._preview.clear()
        if isinstance(rows, Refusal):
            self._preview.addItem(str(rows))
            return
        for line in format_preview_rows(rows, unit=self._unit):
            self._preview.addItem(line)

    def apply_retarget(self) -> bool:
        """Validate, write once, consume. False leaves source unchanged."""
        try:
            return self._apply_retarget()
        except Exception as exc:
            refused = refuse_exception(exc)
            self._last_error = str(refused)
            self._show_note(self._last_error)
            return False

    def _apply_retarget(self) -> bool:
        if not host_supports_driven_pattern_retarget(self._host):
            self._last_error = missing_host_reason()
            self._show_note(self._last_error)
            return False
        spec = self.current_spec()
        result = apply_owned_driven_pattern(
            self._host,
            spec,
            base_source=self._base_source,
            part=self._part,
            live=features_in_use(self._part),
            file_path=self._file_path,
            document_id=self._document_id,
        )
        if isinstance(result, Refusal):
            self._last_error = str(result)
            self._show_note(self._last_error)
            return False
        self._last_edit = result
        self._consumed = True
        self._show_note('')
        self.accept()
        return True

    def _show_note(self, text: str) -> None:
        self._note.setText(text)
        self._note.setToolTip(text)
        self._ensure_note_height()

    def _ensure_note_height(self) -> None:
        if self._fitting_note:
            return
        self._fitting_note = True
        try:
            note = self._note
            if not note.text():
                note.setMinimumHeight(0)
                return
            layout = self.layout()
            if layout is not None:
                layout.activate()
            width = max(note.width(), 1)
            needed = note.heightForWidth(width)
            if needed > 0:
                note.setMinimumHeight(needed)
            if layout is not None:
                layout.activate()
            hint = self.minimumSizeHint()
            target_h = max(self.height(), hint.height())
            if note.height() < max(note.minimumHeight(), needed):
                target_h = max(
                    target_h,
                    self.height() + (
                        max(note.minimumHeight(), needed) - note.height()))
            if self.height() < target_h:
                self.resize(max(self.width(), hint.width()), target_h)
        finally:
            self._fitting_note = False


def open_driven_pattern_options(
    parent: Optional[QWidget],
    edit,
    *,
    kind: str,
    unit: str = 'mm',
    host=None,
    part=None,
    source: str = '',
    count=None,
    align: str = 'none',
    spacing=None,
) -> PatternDrivenOptionsDialog:
    """Modal options form. ``consumed`` is True after a successful Apply."""
    dialog = PatternDrivenOptionsDialog(
        parent,
        kind=kind,
        edit=edit,
        host=host if host is not None else parent,
        part=part,
        source=source,
        unit=unit,
        count=count,
        align=align,
        spacing=spacing,
    )
    dialog.exec()
    return dialog
