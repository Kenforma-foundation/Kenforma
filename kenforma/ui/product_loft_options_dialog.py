"""
kenforma.ui.product_loft_options_dialog
=======================================
Advanced loft options — guides, connectors, or a centerline.

Opened from Edit Loft / Edit Cut Loft. Prefills from the unique
source call. Apply binds the parent's ``_replace_feature_source``
and the established dirty / title / status / rerun path. Cancel and
Esc write nothing. Keystrokes do not execute the file.
"""

from __future__ import annotations

import math
from typing import Optional

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QComboBox, QDialog,
    QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QListWidget,
    QListWidgetItem, QPushButton, QRadioButton, QScrollArea,
    QSizePolicy, QStackedWidget, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from kenforma.ui._numeric_text import decimal_comma_hint, normalize_numeric_text
from kenforma.ui._source_rewrite import (
    BAD_VALUE,
    canonical_unit_kind,
    display_magnitude,
    parse_finite_number,
    refuse_exception,
    unit_dimension,
)
from kenforma.ui.form_gap import follow_chrome_gap
from kenforma.ui.product_loft_options import (
    CELL_GRAMMAR,
    CELL_GRAMMAR_FIX,
    CONNECTOR_LIMIT,
    EMPTY_CENTERLINE,
    MAX_CONNECTORS,
    MAX_GUIDES,
    MISSING_HOST_TIP,
    MUTUAL_EXCLUSION,
    MUTUAL_FIX,
    NONFINITE,
    NONFINITE_FIX,
    TOO_MANY_GUIDES,
    ConnectorPoint,
    LoftAdvancedSnapshot,
    LoftAdvancedWrite,
    apply_loft_advanced,
    commit_loft_advanced,
    current_source,
    document_token,
    host_supports_loft_advanced,
    named_sketches_from_part,
    parse_loft_advanced,
    _connector_name_from_refusal,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.row_keys import DELETE_KEYS, on_row_keys
from kenforma.ui.theme import chrome_tokens, contrast_ratio, current_theme


_ERROR_OBJECT = 'loftAdvancedError'
_MODE_NONE = 'none'
_MODE_GUIDES = 'guides'
_MODE_CONNECTORS = 'connectors'
_MODE_CENTERLINE = 'centerline'

_ORDER_TIP = (
    'Sections stay in the order listed — first is the start profile, '
    'last is the end. Correspondence rows match that order, one point '
    'per section, in that section\'s sketch coordinates.')
_GUIDES_TIP = (
    f'Named open curves. At most {MAX_GUIDES}. Cannot be combined with '
    'connectors or a centerline.')
_CONNECTORS_TIP = (
    'Point correspondence: one (x, y) or sketch-point name per section, '
    f'with the file\'s length unit. At most {MAX_CONNECTORS} rows. '
    'May be combined with a centerline. Cannot be combined with guides.')
_CENTERLINE_TIP = (
    'One named open-curve sketch that crosses every profile. May be '
    'combined with connectors. Cannot be combined with guides.')
_PREVIEW_CAPTION = (
    'Input correspondence (authored). Not the certified B-rep — rebuild '
    'certifies the solid.')
_NARROW_MIN = QSize(280, 360)


class LoftCorrespondencePreview(QWidget):
    """Local schematic of section order and authored correspondence.

    This is input correspondence, not a hidden-line or OCC preview.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('loftAdvancedSchematic')
        self.setMinimumHeight(110)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._sketches = ()
        self._mode = _MODE_NONE
        self._guides = ()
        self._connectors = ()
        self._centerline = ''
        self._tokens = chrome_tokens()
        self.setToolTip(_PREVIEW_CAPTION)
        self.setAccessibleName('Loft correspondence schematic')

    def set_state(self, *, sketches, mode, guides=(), connectors=(),
                  centerline=''):
        self._sketches = tuple(sketches or ())
        self._mode = mode
        self._guides = tuple(guides or ())
        self._connectors = tuple(connectors or ())
        self._centerline = str(centerline or '')
        self.update()

    def paintEvent(self, event):
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        tokens = chrome_tokens()
        theme = current_theme()
        bg = QColor(tokens['surface'])
        painter.fillRect(self.rect(), bg)
        painter.setPen(QPen(QColor(tokens['line']), 1))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        names = self._sketches or ('start', 'end')
        n = len(names)
        width = max(self.width(), 1)
        height = max(self.height(), 1)
        margin = 18
        usable = max(width - 2 * margin, 1)
        y = max(height // 2 - 8, 22)
        points = []
        for i in range(n):
            x = margin + (usable * i / max(n - 1, 1) if n > 1 else usable / 2)
            points.append((x, y))
        ink = QColor(tokens['text'])
        accent = QColor(theme.accent)
        secondary = QColor(tokens['secondary'])
        drew = False
        if self._guides and self._mode == _MODE_GUIDES:
            painter.setPen(QPen(accent, 2))
            for offset, _guide in enumerate(self._guides[:MAX_GUIDES]):
                dy = 8 + 8 * offset
                for a, b in zip(points, points[1:]):
                    painter.drawLine(
                        int(a[0]), int(a[1] + dy),
                        int(b[0]), int(b[1] + dy))
            drew = True
        if self._connectors and self._mode != _MODE_GUIDES:
            painter.setPen(QPen(accent, 2))
            for row in self._connectors:
                count = min(len(row), len(points))
                for a, b in zip(range(count - 1), range(1, count)):
                    painter.drawLine(
                        int(points[a][0]), int(points[a][1] - 10),
                        int(points[b][0]), int(points[b][1] - 10))
            drew = True
        if self._centerline and self._mode != _MODE_GUIDES:
            painter.setPen(QPen(accent, 2, Qt.PenStyle.DashLine))
            for a, b in zip(points, points[1:]):
                painter.drawLine(
                    int(a[0]), int(a[1] + 14),
                    int(b[0]), int(b[1] + 14))
            drew = True
        if not drew:
            painter.setPen(QPen(secondary, 1, Qt.PenStyle.DashLine))
            for a, b in zip(points, points[1:]):
                painter.drawLine(int(a[0]), int(a[1]), int(b[0]), int(b[1]))
        painter.setPen(ink)
        for (x, cy), name in zip(points, names):
            painter.setBrush(QColor(tokens['button_bg']))
            painter.drawEllipse(int(x) - 7, int(cy) - 7, 14, 14)
            painter.drawText(
                int(x) - 40, int(cy) + 16, 80, 16,
                Qt.AlignmentFlag.AlignHCenter, str(name))
        painter.end()


class LoftOptionsDialog(QDialog):
    """Guides XOR connectors XOR centerline, plus section order."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 snapshot: LoftAdvancedSnapshot,
                 live_sketches=(), unit: str = 'mm',
                 pending_sketches=(), part=None):
        super().__init__(parent)
        self._snapshot = snapshot
        self._live = tuple(live_sketches or snapshot.sketches)
        self._unit = snapshot.unit_alias or snapshot.unit or unit or 'mm'
        self._pending_sketches = tuple(pending_sketches or ())
        self._part = part
        self._committed = False
        self._refused_cell = None
        self._cell_refusal_pending = False
        title_kind = (
            'Cut Loft' if snapshot.call_kind == 'cut_loft' else 'Loft')
        self.setWindowTitle(f'Advanced options — {title_kind}: {snapshot.name}')
        self.setObjectName('loftAdvancedDialog')
        self.setMinimumSize(_NARROW_MIN)
        self.resize(480, 580)

        self._sections = QLabel(' → '.join(snapshot.sketches) or '(none)')
        self._sections.setObjectName('loftAdvancedSections')
        self._sections.setWordWrap(True)
        self._sections.setToolTip(_ORDER_TIP)

        self._mode_none = QRadioButton('None')
        self._mode_none.setObjectName('loftAdvancedModeNone')
        self._mode_guides = QRadioButton('Guides')
        self._mode_guides.setObjectName('loftAdvancedModeGuides')
        self._mode_guides.setToolTip(_GUIDES_TIP)
        self._mode_connectors = QRadioButton('Connectors')
        self._mode_connectors.setObjectName('loftAdvancedModeConnectors')
        self._mode_connectors.setToolTip(_CONNECTORS_TIP)
        self._mode_centerline = QRadioButton('Centerline')
        self._mode_centerline.setObjectName('loftAdvancedModeCenterline')
        self._mode_centerline.setToolTip(_CENTERLINE_TIP)
        self._modes = QButtonGroup(self)
        for btn in (self._mode_none, self._mode_guides,
                    self._mode_connectors, self._mode_centerline):
            self._modes.addButton(btn)
        self._modes.buttonClicked.connect(self._sync_mode_page)

        mode_row = QVBoxLayout()
        mode_top = QHBoxLayout()
        mode_top.addWidget(self._mode_none)
        mode_top.addWidget(self._mode_guides)
        mode_top.addStretch(1)
        mode_bot = QHBoxLayout()
        mode_bot.addWidget(self._mode_connectors)
        mode_bot.addWidget(self._mode_centerline)
        mode_bot.addStretch(1)
        mode_row.addLayout(mode_top)
        mode_row.addLayout(mode_bot)

        self._pages = QStackedWidget()
        self._pages.setObjectName('loftAdvancedPages')
        self._pages.addWidget(self._none_page())
        self._pages.addWidget(self._guides_page())
        self._pages.addWidget(self._correspondence_page())

        self._preview = LoftCorrespondencePreview(self)
        self._preview_caption = QLabel(_PREVIEW_CAPTION)
        self._preview_caption.setObjectName('loftAdvancedPreviewCaption')
        self._preview_caption.setWordWrap(True)
        self._preview_caption.setToolTip(_PREVIEW_CAPTION)
        self._error = QLabel('')
        self._error.setObjectName(_ERROR_OBJECT)
        self._error.setWordWrap(True)
        self._error.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._error.hide()

        note = QLabel(
            'Sections stay ordered. Guides cannot mix with connectors or '
            'a centerline. Connectors and a centerline may be used together. '
            'The schematic is authored correspondence, not the certified '
            'B-rep.')
        note.setWordWrap(True)
        note.setObjectName('loftAdvancedNote')
        note.setToolTip(_ORDER_TIP)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Apply
            | QDialogButtonBox.StandardButton.Cancel)
        self._apply_btn = buttons.button(QDialogButtonBox.StandardButton.Apply)
        self._apply_btn.setObjectName('loftAdvancedApply')
        self._apply_btn.setText('Apply')
        self._apply_btn.setDefault(True)
        buttons.rejected.connect(self.reject)
        self._apply_btn.clicked.connect(self._on_apply)

        form = QFormLayout()
        follow_chrome_gap(form, self)
        form.addRow('Sections', self._sections)
        form.addRow('Mode', self._mode_wrap(mode_row))
        form.addRow('', self._pages)
        form.addRow('', self._preview)
        form.addRow('', self._preview_caption)
        form.addRow('', note)

        inner = QWidget(self)
        inner.setObjectName('loftAdvancedInner')
        inner.setLayout(form)
        scroll = QScrollArea(self)
        scroll.setObjectName('loftAdvancedScroll')
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(inner)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        layout = QVBoxLayout(self)
        layout.addWidget(scroll, 1)
        layout.addWidget(self._error)
        layout.addWidget(buttons)

        self._prefill()
        self._set_tab_order()
        self._sync_preview()
        self._apply_theme()

    def _mode_wrap(self, inner):
        wrap = QWidget(self)
        wrap.setLayout(inner)
        wrap.setObjectName('loftAdvancedModeRow')
        return wrap

    def _none_page(self):
        page = QWidget(self)
        label = QLabel(
            'No guides, connectors, or centerline. The loft follows '
            'the section order only.')
        label.setWordWrap(True)
        box = QVBoxLayout(page)
        box.addWidget(label)
        box.addStretch(1)
        return page

    def _guides_page(self):
        page = QWidget(self)
        self._guides_list = QListWidget()
        self._guides_list.setObjectName('loftAdvancedGuidesList')
        self._guides_list.setMaximumHeight(120)
        self._guide_pick = QComboBox()
        self._guide_pick.setObjectName('loftAdvancedGuidePick')
        self._guide_pick.setEditable(False)
        self._guide_pick.setToolTip(_GUIDES_TIP)
        self._fill_named_combo(self._guide_pick)
        add = QPushButton('Add')
        add.setObjectName('loftAdvancedGuideAdd')
        add.clicked.connect(self._add_guide)
        remove = QPushButton('Remove')
        remove.setObjectName('loftAdvancedGuideRemove')
        remove.setToolTip('Remove the selected guide (Delete or Backspace)')
        remove.clicked.connect(self._remove_guide)
        # Delete / Backspace on a guide row is the Remove button.
        self._guide_keys = on_row_keys(
            self._guides_list, DELETE_KEYS, remove.click)
        row = QHBoxLayout()
        row.addWidget(self._guide_pick, 1)
        row.addWidget(add)
        row.addWidget(remove)
        box = QVBoxLayout(page)
        box.addWidget(self._guides_list)
        box.addLayout(row)
        hint = QLabel(f'At most {MAX_GUIDES} named curves.')
        hint.setWordWrap(True)
        box.addWidget(hint)
        return page

    def _correspondence_page(self):
        page = QWidget(self)
        self._table = QTableWidget(0, max(len(self._snapshot.sketches), 2))
        self._table.setObjectName('loftAdvancedConnectorsTable')
        self._table.setHorizontalHeaderLabels(
            list(self._snapshot.sketches) or ['start', 'end'])
        self._table.horizontalHeaderItem(0).setToolTip(_CONNECTORS_TIP)
        self._table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setMaximumHeight(140)
        add = QPushButton('Add row')
        add.setObjectName('loftAdvancedConnectorAdd')
        add.clicked.connect(self._add_connector_row)
        remove = QPushButton('Remove row')
        remove.setObjectName('loftAdvancedConnectorRemove')
        remove.clicked.connect(self._remove_connector_row)
        row = QHBoxLayout()
        row.addWidget(add)
        row.addWidget(remove)
        row.addStretch(1)
        unit = QLabel(
            f'Points are {self._unit} in each section\'s sketch '
            f'coordinates, or a sketch-point name.')
        unit.setWordWrap(True)
        unit.setObjectName('loftAdvancedConnectorUnits')
        self._centerline_pick = QComboBox()
        self._centerline_pick.setObjectName('loftAdvancedCenterline')
        self._centerline_pick.setEditable(False)
        self._centerline_pick.setToolTip(_CENTERLINE_TIP)
        self._fill_named_combo(self._centerline_pick, include_blank=True)
        box = QVBoxLayout(page)
        box.addWidget(self._table)
        box.addLayout(row)
        box.addWidget(unit)
        box.addWidget(QLabel('Centerline (open-curve sketch)'))
        box.addWidget(self._centerline_pick)
        hint = QLabel(
            'Connectors and a centerline may be used together. '
            'The curve must cross every profile. Rebuild certifies that.')
        hint.setWordWrap(True)
        box.addWidget(hint)
        box.addStretch(1)
        return page

    def _fill_named_combo(self, combo: QComboBox, include_blank: bool = False):
        combo.clear()
        if include_blank:
            combo.addItem('(none)', '')
        sections = set(self._snapshot.sketches)
        for name in self._live:
            if name in sections:
                continue
            combo.addItem(name, name)
        if combo.count() == 0 or (include_blank and combo.count() == 1):
            combo.addItem('(no named curves)', '')

    def _prefill(self):
        snap = self._snapshot
        for name in snap.guides:
            self._guides_list.addItem(QListWidgetItem(name))
        for row in snap.connectors:
            self._append_connector_row(row)
        if snap.centerline:
            index = self._centerline_pick.findData(snap.centerline)
            if index < 0:
                self._centerline_pick.addItem(snap.centerline, snap.centerline)
                index = self._centerline_pick.findData(snap.centerline)
            self._centerline_pick.setCurrentIndex(max(index, 0))
        if snap.guides:
            self._mode_guides.setChecked(True)
        elif snap.connectors:
            self._mode_connectors.setChecked(True)
        elif snap.centerline:
            self._mode_centerline.setChecked(True)
        else:
            self._mode_none.setChecked(True)
        self._sync_mode_page()

    def _sync_mode_page(self, *_args):
        mode = self.mode()
        if mode == _MODE_GUIDES:
            index = 1
        elif mode in (_MODE_CONNECTORS, _MODE_CENTERLINE):
            index = 2
        else:
            index = 0
        self._pages.setCurrentIndex(index)
        self._set_tab_order()
        self._sync_preview()
        self._clear_error()

    def mode(self) -> str:
        if self._mode_guides.isChecked():
            return _MODE_GUIDES
        if self._mode_connectors.isChecked():
            return _MODE_CONNECTORS
        if self._mode_centerline.isChecked():
            return _MODE_CENTERLINE
        return _MODE_NONE

    def set_mode(self, mode: str) -> None:
        mapping = {
            _MODE_NONE: self._mode_none,
            _MODE_GUIDES: self._mode_guides,
            _MODE_CONNECTORS: self._mode_connectors,
            _MODE_CENTERLINE: self._mode_centerline,
        }
        button = mapping.get(mode, self._mode_none)
        button.setChecked(True)
        self._sync_mode_page()

    def set_guides(self, names) -> None:
        self._guides_list.clear()
        for name in names or ():
            if name:
                self._guides_list.addItem(QListWidgetItem(str(name)))
        self.set_mode(_MODE_GUIDES)

    def set_connectors(self, rows) -> None:
        self._table.setRowCount(0)
        for row in rows or ():
            self._append_connector_row(row)
        self.set_mode(_MODE_CONNECTORS)

    def set_centerline(self, name: str) -> None:
        index = self._centerline_pick.findData(name)
        if index < 0 and name:
            self._centerline_pick.addItem(name, name)
            index = self._centerline_pick.findData(name)
        self._centerline_pick.setCurrentIndex(max(index, 0))
        self.set_mode(_MODE_CENTERLINE)

    def guides(self) -> tuple:
        names = []
        for row in range(self._guides_list.count()):
            text = self._guides_list.item(row).text().strip()
            if text:
                names.append(text)
        return tuple(names)

    def connectors(self) -> 'tuple | Refusal':
        rows = []
        n_sec = self._table.columnCount()
        self._refused_cell = None
        self._cell_refusal_pending = False
        for r in range(self._table.rowCount()):
            points = []
            for c in range(n_sec):
                item = self._table.item(r, c)
                text = item.text() if item is not None else ''
                parsed = parse_connector_cell(text, self._unit)
                if isinstance(parsed, Refusal):
                    self._refused_cell = (r, c)
                    return parsed
                points.append(parsed)
            rows.append(tuple(points))
        return tuple(rows)

    def centerline(self) -> str:
        data = self._centerline_pick.currentData()
        if data:
            text = str(data).strip()
        else:
            text = self._centerline_pick.currentText().strip()
        if not text or text.startswith('('):
            return ''
        return text

    def collected_write(self) -> 'LoftAdvancedWrite | Refusal':
        try:
            return self._collected_write()
        except Exception as exc:
            return refuse_exception(exc)

    def _collected_write(self) -> 'LoftAdvancedWrite | Refusal':
        mode = self.mode()
        guides = self.guides() if mode == _MODE_GUIDES else ()
        if mode in (_MODE_CONNECTORS, _MODE_CENTERLINE):
            connectors = self.connectors()
            centerline = self.centerline()
        else:
            connectors = ()
            centerline = ''
        if isinstance(connectors, Refusal):
            self._cell_refusal_pending = True
            return connectors
        if (mode == _MODE_CENTERLINE and not centerline
                and not connectors):
            return Refusal(EMPTY_CENTERLINE)
        if mode == _MODE_GUIDES and len(guides) > MAX_GUIDES:
            return Refusal(
                TOO_MANY_GUIDES.format(
                    name=self._snapshot.name, max=MAX_GUIDES, n=len(guides)))
        if len(connectors) > MAX_CONNECTORS:
            return Refusal(CONNECTOR_LIMIT.format(max=MAX_CONNECTORS))
        if guides and (connectors or centerline):
            return Refusal(
                MUTUAL_EXCLUSION.format(name=self._snapshot.name), MUTUAL_FIX)
        pending = self._pending_sketches
        return LoftAdvancedWrite(
            name=self._snapshot.name,
            call_kind=self._snapshot.call_kind,
            guides=guides,
            connectors=connectors,
            centerline=centerline,
            unit=self._snapshot.unit,
            unit_alias=self._unit,
            live_sketches=self._live,
            snapshot_source=self._snapshot.source,
            document=self._snapshot.document,
            pending_sketches=pending,
            part=self._part,
        )

    def apply_advanced(self, parent=None) -> bool:
        """Validate, rewrite, and commit. True when the host wrote once."""
        try:
            return self._apply_advanced(parent)
        except Exception as exc:
            self._show_error(str(refuse_exception(exc)))
            return False

    def _apply_advanced(self, parent=None) -> bool:
        host = parent if parent is not None else self.parent()
        if not host_supports_loft_advanced(host):
            self._show_error(MISSING_HOST_TIP)
            return False
        collected = self.collected_write()
        if isinstance(collected, Refusal):
            self._show_error(
                str(collected),
                connector_name=_connector_name_from_refusal(collected))
            return False
        source = current_source(host)
        part = getattr(host, '_last_part', None)
        if collected.part is None and part is not None:
            collected = LoftAdvancedWrite(
                **{**collected.__dict__, 'part': part})
        live = getattr(part, 'features', ()) or ()
        result = apply_loft_advanced(source, collected, live=live)
        if isinstance(result, Refusal):
            self._show_error(
                str(result),
                connector_name=_connector_name_from_refusal(result))
            return False
        committed = commit_loft_advanced(
            host, result, snapshot=self._snapshot)
        if isinstance(committed, Refusal):
            self._show_error(
                str(committed),
                connector_name=_connector_name_from_refusal(committed))
            return False
        self._committed = True
        self._refused_cell = None
        self._cell_refusal_pending = False
        self._clear_error()
        return True

    def committed(self) -> bool:
        return self._committed

    def _on_apply(self) -> None:
        if self.apply_advanced():
            self.accept()

    def reject(self) -> None:
        self._committed = False
        super().reject()

    def _add_guide(self) -> None:
        name = self._guide_pick.currentData() or self._guide_pick.currentText()
        name = str(name or '').strip()
        if not name or name.startswith('('):
            self._show_error('Pick a named sketch to add as a guide.')
            return
        if name in self.guides():
            return
        if len(self.guides()) >= MAX_GUIDES:
            self._show_error(
                TOO_MANY_GUIDES.format(
                    name=self._snapshot.name, max=MAX_GUIDES,
                    n=len(self.guides()) + 1))
            return
        self._guides_list.addItem(QListWidgetItem(name))
        self._sync_preview()
        self._clear_error()

    def _remove_guide(self) -> None:
        row = self._guides_list.currentRow()
        if row < 0:
            return
        self._guides_list.takeItem(row)
        self._sync_preview()

    def _add_connector_row(self) -> None:
        if self._table.rowCount() >= MAX_CONNECTORS:
            self._show_error(CONNECTOR_LIMIT.format(max=MAX_CONNECTORS))
            return
        zeros = tuple(
            ConnectorPoint(kind='xy', x=0.0, y=0.0, unit=self._unit,
                           unit_alias=self._unit)
            for _ in range(self._table.columnCount()))
        self._append_connector_row(zeros)
        self._sync_preview()

    def _remove_connector_row(self) -> None:
        row = self._table.currentRow()
        if row < 0:
            return
        self._table.removeRow(row)
        self._sync_preview()

    def _append_connector_row(self, row) -> None:
        r = self._table.rowCount()
        self._table.insertRow(r)
        cells = list(row)
        while len(cells) < self._table.columnCount():
            cells.append(
                ConnectorPoint(kind='xy', x=0.0, y=0.0, unit=self._unit,
                               unit_alias=self._unit))
        for c, pt in enumerate(cells[:self._table.columnCount()]):
            item = QTableWidgetItem(_cell_text(pt, self._unit))
            self._table.setItem(r, c, item)

    def _sync_preview(self) -> None:
        connectors = ()
        centerline = ''
        guides = ()
        mode = self.mode()
        if mode == _MODE_GUIDES:
            guides = self.guides()
        elif mode in (_MODE_CONNECTORS, _MODE_CENTERLINE):
            got = self.connectors()
            if not isinstance(got, Refusal):
                connectors = got
            centerline = self.centerline()
        self._preview.set_state(
            sketches=self._snapshot.sketches,
            mode=mode,
            guides=guides,
            connectors=connectors,
            centerline=centerline,
        )

    def _show_error(self, text: str, *, connector_name: str = '') -> None:
        if not self._cell_refusal_pending:
            self._refused_cell = None
        self._cell_refusal_pending = False
        self._error.setText(text)
        self._error.show()
        self._table.setAccessibleDescription(text)
        cell = self._refused_cell
        if cell is None:
            cell = self._cell_for_named_connector(connector_name)
        if cell is not None and self._table.isVisible():
            self._table.setCurrentCell(cell[0], cell[1])
            self._table.setFocus()
            return
        focused = QApplication.focusWidget()
        if (focused is self._error or focused is None
                or not focused.isVisible()):
            self._focus_visible_control()

    def _cell_for_named_connector(self, name: str):
        wanted = str(name or '').strip()
        if not wanted:
            return None
        for r in range(self._table.rowCount()):
            for c in range(self._table.columnCount()):
                item = self._table.item(r, c)
                if item is not None and item.text().strip() == wanted:
                    return (r, c)
        return None

    def _focus_visible_control(self) -> None:
        for widget in (self._table, self._guides_list, self._centerline_pick,
                       self._apply_btn):
            if widget is not None and widget.isVisible():
                widget.setFocus()
                return
        if self.isVisible():
            self.setFocus()

    def _clear_error(self) -> None:
        self._error.clear()
        self._error.hide()
        self._table.setAccessibleDescription('')
        self._refused_cell = None
        self._cell_refusal_pending = False

    def _set_tab_order(self) -> None:
        QWidget.setTabOrder(self._mode_none, self._mode_guides)
        QWidget.setTabOrder(self._mode_guides, self._mode_connectors)
        QWidget.setTabOrder(self._mode_connectors, self._mode_centerline)
        mode = self.mode()
        if mode == _MODE_GUIDES:
            QWidget.setTabOrder(self._mode_centerline, self._guides_list)
            QWidget.setTabOrder(self._guides_list, self._guide_pick)
            QWidget.setTabOrder(self._guide_pick, self._apply_btn)
        elif mode in (_MODE_CONNECTORS, _MODE_CENTERLINE):
            QWidget.setTabOrder(self._mode_centerline, self._table)
            QWidget.setTabOrder(self._table, self._centerline_pick)
            QWidget.setTabOrder(self._centerline_pick, self._apply_btn)
        else:
            QWidget.setTabOrder(self._mode_centerline, self._apply_btn)

    def radio_indicator_colors(self):
        """Unchecked border, checked fill, focus ring. Each ≥3:1 on surface."""
        tokens = chrome_tokens()
        theme = current_theme()
        surface = tokens['surface']
        candidates = (
            theme.panel_text, tokens['text'], theme.accent, theme.edges,
            theme.selection, '#FFFFFF', '#000000',
        )
        picked = []
        for color in candidates:
            if contrast_ratio(color, surface) >= 3.0:
                picked.append(color)
            if len(picked) >= 3:
                break
        while len(picked) < 3:
            picked.append(tokens['text'])
        return picked[0], picked[1], picked[2]

    def _apply_theme(self) -> None:
        tokens = chrome_tokens()
        theme = current_theme()
        text = tokens['text']
        surface = tokens['surface']
        secondary = tokens['secondary']
        error = theme.error
        if contrast_ratio(text, surface) < 4.5:
            text = theme.panel_text
        if contrast_ratio(error, surface) < 3.0:
            error = theme.error
        border, checked, focus = self.radio_indicator_colors()
        self.setStyleSheet(
            f'QDialog, QScrollArea, QWidget#loftAdvancedInner {{'
            f' background: {surface}; color: {text}; }}'
            f'QLabel {{ color: {text}; }}'
            f'QLabel#{_ERROR_OBJECT} {{ color: {error}; }}'
            f'QLabel#loftAdvancedNote, QLabel#loftAdvancedPreviewCaption '
            f'{{ color: {secondary}; }}'
            f'QRadioButton {{ color: {text}; }}'
            f'QRadioButton::indicator {{'
            f' width: 14px; height: 14px; border-radius: 8px;'
            f' border: 2px solid {border}; background: {surface}; }}'
            f'QRadioButton::indicator:checked {{'
            f' background: {checked}; border: 2px solid {checked}; }}'
            f'QRadioButton::indicator:focus {{'
            f' border: 2px solid {focus}; }}'
            f'QRadioButton::indicator:checked:focus {{'
            f' background: {checked}; border: 2px solid {focus}; }}'
            f'QPushButton {{ color: {tokens["button_fg"]}; '
            f'background: {tokens["button_bg"]}; }}'
        )
        scroll = self.findChild(QScrollArea, 'loftAdvancedScroll')
        if scroll is not None:
            scroll.viewport().setStyleSheet(
                f'background: {surface}; color: {text};')
        inner = self.findChild(QWidget, 'loftAdvancedInner')
        if inner is not None:
            inner.setStyleSheet(f'background: {surface}; color: {text};')


def parse_connector_cell(text: str, unit: str) -> 'ConnectorPoint | Refusal':
    """``0, 0`` / ``0 * mm, 0 * mm`` / a sketch-point name."""
    try:
        return _parse_connector_cell(text, unit)
    except Exception as exc:
        return refuse_exception(exc)


def _parse_connector_cell(text: str, unit: str) -> 'ConnectorPoint | Refusal':
    raw = str(text or '').strip()
    if not raw:
        return Refusal(NONFINITE, NONFINITE_FIX)
    if raw.startswith('(') and raw.endswith(')') and ',' in raw:
        raw = raw[1:-1].strip()
    if raw.isidentifier() and raw.isascii():
        return ConnectorPoint(kind='name', name=raw)
    parts = [p.strip() for p in raw.split(',')]
    if len(parts) != 2:
        return Refusal(CELL_GRAMMAR, CELL_GRAMMAR_FIX)
    xs = _parse_cell_length(parts[0], unit)
    ys = _parse_cell_length(parts[1], unit)
    if isinstance(xs, Refusal):
        return xs
    if isinstance(ys, Refusal):
        return ys
    x, ux, x_text = xs
    y, uy, y_text = ys
    if ux != uy:
        return Refusal(NONFINITE, 'Use the same length unit for x and y.')
    if not (math.isfinite(x) and math.isfinite(y)):
        return Refusal(NONFINITE, NONFINITE_FIX)
    kind = canonical_unit_kind(ux) or ux
    return ConnectorPoint(
        kind='xy', x=x, y=y, unit=kind, unit_alias=ux,
        x_text=x_text, y_text=y_text)


def _parse_cell_length(text: str, default_unit: str):
    original = '' if text is None else str(text)
    raw = normalize_numeric_text(text)
    if not raw:
        return Refusal(NONFINITE, NONFINITE_FIX)
    if '*' in raw:
        left, sep, right = raw.partition('*')
        del sep
        mag_text = left.strip()
        unit = right.strip()
        if not mag_text or not unit or any(ch.isspace() for ch in unit):
            return Refusal(CELL_GRAMMAR, CELL_GRAMMAR_FIX)
        extra = unit.split()
        if len(extra) != 1:
            return Refusal(CELL_GRAMMAR, CELL_GRAMMAR_FIX)
        unit = extra[0]
    else:
        bits = raw.split()
        mag_text = (bits[0] if bits else '').strip()
        if len(bits) == 1:
            unit = default_unit
        elif len(bits) == 2:
            unit = bits[1]
        else:
            return Refusal(CELL_GRAMMAR, CELL_GRAMMAR_FIX)
    hint = decimal_comma_hint(original) or decimal_comma_hint(mag_text)
    if hint is not None:
        return Refusal(hint, 'Use a point for the decimal, not a comma.')
    value = parse_finite_number(mag_text)
    if isinstance(value, Refusal):
        shown = original.strip() or mag_text
        orig_mag = shown.split()[0] if shown.split() else shown
        orig_mag = orig_mag.partition('*')[0].strip() or shown
        if orig_mag != mag_text:
            return Refusal(BAD_VALUE.format(raw=orig_mag), value.fix)
        return value
    kind = canonical_unit_kind(unit)
    if unit_dimension(kind) != 'length':
        from kenforma.ui.product_loft_options import BAD_UNIT
        return Refusal(BAD_UNIT.format(unit=unit), NONFINITE_FIX)
    return (float(value), unit, mag_text)


def _cell_text(pt, unit: str) -> str:
    if isinstance(pt, ConnectorPoint):
        if pt.kind == 'name':
            return pt.name
        alias = pt.unit_alias or pt.unit or unit
        x = display_magnitude(pt.x, pt.x_text or None)
        y = display_magnitude(pt.y, pt.y_text or None)
        return f'{x} * {alias}, {y} * {alias}'
    return str(pt)


def ask_loft_advanced(parent, snapshot: LoftAdvancedSnapshot, *,
                      live_sketches=(), unit: str = 'mm',
                      pending_sketches=(), part=None) -> bool:
    """Modal advanced form. True when Apply committed a source replace."""
    dialog = LoftOptionsDialog(
        parent, snapshot=snapshot, live_sketches=live_sketches, unit=unit,
        pending_sketches=pending_sketches, part=part)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return False
    return dialog.committed()


def open_loft_advanced_from_host(parent, edit, *, unit: str = 'mm',
                                 sketches=(), pending_sketches=()) -> bool:
    """Parse the live buffer, open the form, commit on Apply."""
    if not host_supports_loft_advanced(parent):
        return False
    source = current_source(parent)
    name = getattr(edit, 'name', '') or ''
    part = getattr(parent, '_last_part', None)
    live_names = named_sketches_from_part(part, extra=sketches)
    snapshot = parse_loft_advanced(
        source, name, live=getattr(part, 'features', ()) or (),
        unit=unit, document=document_token(parent))
    if isinstance(snapshot, Refusal):
        status = getattr(parent, '_statusbar', None)
        show = getattr(status, 'show_error', None)
        if callable(show):
            show(str(snapshot))
        return False
    expected = getattr(edit, 'call_kind', '') or snapshot.call_kind
    if expected and snapshot.call_kind != expected:
        status = getattr(parent, '_statusbar', None)
        show = getattr(status, 'show_error', None)
        if callable(show):
            show(str(Refusal(
                f'{name}: the source call is {snapshot.call_kind}, '
                f'not {expected}.')))
        return False
    return ask_loft_advanced(
        parent, snapshot, live_sketches=live_names, unit=unit,
        pending_sketches=pending_sketches, part=part)
