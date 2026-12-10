"""
kenforma.ui.product_library_dialog
==================================
Insert Library Feature… — local fragment onto a planar named face.

Opened from the Named Faces dock, not the command palette. Preview and
Apply are explicit: the existing loader executes the selected
``.kenforma`` file. Cancel / Esc writes nothing.
"""

from __future__ import annotations

import html
from typing import Optional

from kenforma.ui.form_gap import follow_chrome_gap
from kenforma.ui.picking import Refusal
from kenforma.ui.product_library import (
    COLLISION_PREFIX_NOTE,
    EXECUTABLE_SOURCE_NOTE,
    INSERT_LIBRARY_TITLE,
    MISSING_HOST_SHOWN,
    NO_CHANGE,
    NO_PREVIEW_AFTER_CHANGE,
    PORTABILITY_NOTE,
    SCHEMATIC_CAPTION,
    UVN_LEGEND,
    HostIdentity,
    LibraryPlacement,
    apply_insert_to_host,
    apply_placement,
    capture_identity,
    face_insert_reason,
    host_document_path,
    host_source,
    host_supports_library_write,
    identity_refusal,
    preview_insert,
    resolve_library_path,
)
from kenforma.ui._source_rewrite import refuse_exception

try:
    from PyQt6.QtWidgets import (
        QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QFrame,
        QHBoxLayout, QLabel, QLineEdit, QListWidget, QPushButton,
        QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
    )
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPalette, QPen
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False


APPLY_LABEL = 'Apply'
PREVIEW_LABEL = 'Preview'


def _plain_tooltip(text: str) -> str:
    """Show a tooltip as typed. Wrap only when Qt would read it as rich text."""
    if not text or not _QT:
        return text
    if not Qt.mightBeRichText(text):
        return text
    return '<qt>' + html.escape(text, quote=False).replace('\n', '<br>') + '</qt>'
BROWSE_LABEL = 'Browse…'
PATH_PLACEHOLDER = 'Local .kenforma fragment'
NAME_PLACEHOLDER = 'Optional prefix (library stem if empty)'
TARGET_EMPTY = 'No planar face selected'


def _theme_colors() -> dict[str, str]:
    from kenforma.ui.theme import chrome_tokens, current_theme

    theme = current_theme()
    tokens = chrome_tokens(theme)
    return {
        'bg': tokens['window'],
        'surface': tokens['surface'],
        'mantle': tokens['checked_bg'],
        'overlay': tokens['line'],
        'text': tokens['text'],
        'subtext': tokens['secondary'],
        'accent': tokens['accent'],
        'error': theme.hex('error'),
        'button_hover_fg': tokens['button_hover_fg'],
        'button_hover_bg': tokens['button_hover_bg'],
    }


def _mono_font(point=11) -> 'QFont':
    font = QFont()
    font.setPointSize(point)
    for family in ('JetBrains Mono', 'Cascadia Code', 'Consolas',
                   'Courier New'):
        if family in QFontDatabase.families():
            font.setFamily(family)
            break
    return font


class PlacementSchematic(QWidget if _QT else object):
    """Local UVN sketch of the placement. Not OCC HLR."""

    def __init__(self, parent=None):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self.setObjectName('libraryPlacementSchematic')
        self.setMinimumHeight(132)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._face = ''
        self._prefix = ''
        self._ok = False
        self.setAccessibleName(SCHEMATIC_CAPTION)
        self.setToolTip(f'{SCHEMATIC_CAPTION}. {UVN_LEGEND}')

    def set_placement(self, face: str, prefix: str = '', *, ok: bool = False):
        self._face = face or ''
        self._prefix = prefix or ''
        self._ok = bool(ok)
        self.update()

    def paintEvent(self, event):
        c = _theme_colors()
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(c['surface']))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(QPen(QColor(c['overlay']), 1))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        mid_x = self.width() // 2
        mid_y = self.height() // 2 + 4
        face_w, face_h = min(self.width() - 48, 180), 56
        left = mid_x - face_w // 2
        top = mid_y - face_h // 2
        painter.setPen(QPen(QColor(c['accent']), 2))
        painter.drawRect(left, top, face_w, face_h)
        painter.setPen(QColor(c['text']))
        painter.setFont(_mono_font(9))
        painter.drawText(left + 6, top - 6, 'U →')
        painter.drawText(left - 14, top + 18, 'V')
        painter.drawText(left + face_w + 6, top + 18, 'N')
        painter.setPen(QColor(c['subtext']))
        painter.setFont(_mono_font(8))
        painter.drawText(
            self.rect().adjusted(8, 4, -8, 0),
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft
            | Qt.TextFlag.TextWordWrap,
            UVN_LEGEND)
        box = 28
        painter.setPen(QPen(QColor(c['subtext']), 1, Qt.PenStyle.DashLine))
        painter.drawRect(mid_x - box // 2, top + 10, box, box)
        painter.setPen(QColor(c['subtext']))
        label = self._prefix or 'library'
        painter.drawText(left + 8, top + face_h - 8, label)
        caption = SCHEMATIC_CAPTION
        if self._face:
            caption = f'{self._face}  ·  {caption}'
        painter.drawText(
            self.rect().adjusted(8, 0, -8, -6),
            Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft
            | Qt.TextFlag.TextWordWrap,
            caption)
        painter.end()


class ProductLibraryDialog(QDialog if _QT else object):
    """Target face, local fragment, prefix, remap summary, schematic."""

    def __init__(
        self,
        parent=None,
        *,
        part=None,
        face: str = '',
        host=None,
        row=None,
    ):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._part = part
        self._host = host
        self._row = row
        self._face = (face or '').strip()
        self._identity = capture_identity(host, part, self._face)
        self._preview = None
        self._mapping_stale = False
        self._error = ''
        self._committed = False
        self._wrote = False
        self._pick_library_file = None
        self.setObjectName('productLibraryDialog')
        self.setModal(True)
        self.setWindowTitle(INSERT_LIBRARY_TITLE)
        self._setup()

    @property
    def last_error(self) -> str:
        return self._error

    @property
    def committed(self) -> bool:
        return self._committed

    @property
    def wrote(self) -> bool:
        return self._wrote

    @property
    def identity(self) -> HostIdentity:
        return self._identity

    def _setup(self) -> None:
        c = _theme_colors()
        self._paint(c)
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        scroll = QScrollArea()
        scroll.setObjectName('libraryScroll')
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        column = QVBoxLayout(body)
        column.setContentsMargins(4, 4, 4, 4)
        column.setSpacing(8)

        self._exec_note = QLabel(EXECUTABLE_SOURCE_NOTE)
        self._exec_note.setObjectName('libraryExecutableNote')
        self._exec_note.setWordWrap(True)
        self._exec_note.setFont(_mono_font(10))
        self._exec_note.setStyleSheet(f"color: {c['text']};")
        column.addWidget(self._exec_note)

        self._port_note = QLabel(PORTABILITY_NOTE)
        self._port_note.setObjectName('libraryPortabilityNote')
        self._port_note.setWordWrap(True)
        self._port_note.setFont(_mono_font(10))
        self._port_note.setStyleSheet(f"color: {c['subtext']};")
        column.addWidget(self._port_note)

        form = QFormLayout()
        follow_chrome_gap(form, self)
        form.setSpacing(6)
        self._target = QLabel(self._target_text())
        self._target.setObjectName('libraryTargetFace')
        self._target.setWordWrap(True)
        self._target.setTextFormat(Qt.TextFormat.PlainText)
        self._target.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        self._target.setToolTip(_plain_tooltip(self._target_tooltip()))
        form.addRow('Target face', self._target)

        path_row = QHBoxLayout()
        self._path = QLineEdit()
        self._path.setObjectName('libraryPath')
        self._path.setPlaceholderText(PATH_PLACEHOLDER)
        self._path.setFont(_mono_font(11))
        self._path.setToolTip(PORTABILITY_NOTE)
        self._path.setClearButtonEnabled(True)
        self._path.setStyleSheet(
            f"QLineEdit {{ color: {c['text']}; background: {c['surface']}; "
            f"border: 1px solid {c['overlay']}; padding: 3px; }} "
            f"QLineEdit:focus {{ border: 2px solid {c['accent']}; }}")
        self._path.textChanged.connect(self._invalidate_preview)
        self._browse = QPushButton(BROWSE_LABEL)
        self._browse.setObjectName('libraryBrowse')
        self._browse.setAutoDefault(False)
        self._browse.clicked.connect(self._browse_file)
        path_row.addWidget(self._path, 1)
        path_row.addWidget(self._browse)
        form.addRow('Library file', path_row)

        self._name = QLineEdit()
        self._name.setObjectName('libraryName')
        self._name.setPlaceholderText(NAME_PLACEHOLDER)
        self._name.setFont(_mono_font(11))
        self._name.setToolTip(
            'Optional insertion name/prefix. Empty uses the library file stem. '
            'The prefix is prepended only when a library feature name already '
            'exists on the host; Preview lists the effective inserted names.')
        self._name.textChanged.connect(self._invalidate_preview)
        self._name.setStyleSheet(
            f"QLineEdit {{ color: {c['text']}; background: {c['surface']}; "
            f"border: 1px solid {c['overlay']}; padding: 3px; }} "
            f"QLineEdit:focus {{ border: 2px solid {c['accent']}; }}")
        form.addRow('Name / prefix', self._name)
        column.addLayout(form)

        self._summary = QListWidget()
        self._summary.setObjectName('libraryRemapSummary')
        self._summary.setFont(_mono_font(10))
        self._summary.setMaximumHeight(140)
        self._summary.setAlternatingRowColors(False)
        self._summary.setAccessibleName(
            'Read-only source-node and reference-remap summary')
        self._summary.addItem('Preview to list source nodes and remapped references.')
        column.addWidget(self._summary)

        self._schematic = PlacementSchematic(self)
        self._schematic.set_placement(self._face)
        self._schematic.setToolTip(_plain_tooltip(self._target_tooltip()))
        column.addWidget(self._schematic)

        self._error_label = QLabel('')
        self._error_label.setObjectName('libraryError')
        self._error_label.setWordWrap(True)
        self._error_label.setTextFormat(Qt.TextFormat.PlainText)
        self._error_label.setFont(_mono_font(10))
        self._error_label.setStyleSheet(
            f"color: {c['error']}; padding: 4px 0 0 0;")
        self._error_label.setMinimumHeight(24)
        self._error_label.hide()
        column.addWidget(self._error_label)
        column.addStretch(1)
        scroll.setWidget(body)
        root.addWidget(scroll, 1)

        buttons = QDialogButtonBox()
        self._preview_btn = buttons.addButton(
            PREVIEW_LABEL, QDialogButtonBox.ButtonRole.ActionRole)
        self._preview_btn.setObjectName('libraryPreview')
        self._preview_btn.setAutoDefault(False)
        self._apply_btn = buttons.addButton(
            APPLY_LABEL, QDialogButtonBox.ButtonRole.AcceptRole)
        self._apply_btn.setObjectName('libraryApply')
        self._apply_btn.setDefault(True)
        cancel = buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        cancel.setObjectName('libraryCancel')
        self._preview_btn.clicked.connect(self.preview)
        self._apply_btn.clicked.connect(self.commit)
        cancel.clicked.connect(self.reject)
        root.addWidget(buttons)

        self.setMinimumWidth(300)
        self.resize(540, 600)
        self._path.setFocus(Qt.FocusReason.OtherFocusReason)

    def _paint(self, c: dict) -> None:
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor(c['bg']))
        pal.setColor(QPalette.ColorRole.WindowText, QColor(c['text']))
        pal.setColor(QPalette.ColorRole.Base, QColor(c['surface']))
        pal.setColor(QPalette.ColorRole.Text, QColor(c['text']))
        pal.setColor(QPalette.ColorRole.Button, QColor(c['surface']))
        pal.setColor(QPalette.ColorRole.ButtonText, QColor(c['text']))
        pal.setColor(QPalette.ColorRole.Highlight, QColor(c['accent']))
        self.setPalette(pal)
        self.setAutoFillBackground(True)

    def _target_text(self) -> str:
        if not self._face:
            return TARGET_EMPTY
        row = self._row
        bits = [self._face]
        if row is not None:
            kind = getattr(row, 'kind', '') or ''
            status = getattr(row, 'status', '') or ''
            feature = getattr(row, 'feature', '') or ''
            if kind:
                bits.append(kind)
            if feature:
                bits.append(feature)
            if status:
                bits.append(status)
        return ' · '.join(bits)

    def _target_tooltip(self) -> str:
        units = ''
        if self._part is not None:
            from kenforma.ui.product_library import _units_tooltip
            units = _units_tooltip(self._part)
        frame = (
            f'Target face {self._face or "(none)"}. {SCHEMATIC_CAPTION}. '
            f'{UVN_LEGEND}'
        )
        if units:
            return f'{frame} {units}'
        return frame

    def library_path_text(self) -> str:
        return self._path.text().strip()

    def set_library_path(self, path: str) -> None:
        self._path.setText(path)

    def prefix_text(self) -> str:
        return self._name.text().strip()

    def set_prefix(self, name: str) -> None:
        self._name.setText(name)

    def _show_error(self, text: str) -> None:
        self._error = text
        self._error_label.setText(text)
        self._error_label.setVisible(bool(text))

    def _clear_error(self) -> None:
        self._show_error('')

    def _browse_file(self) -> None:
        picker = self._pick_library_file
        if callable(picker):
            chosen = picker()
        else:
            start = ''
            doc = host_document_path(self._host)
            if doc is not None:
                start = str(doc.parent)
            chosen, _flt = QFileDialog.getOpenFileName(
                self,
                'Choose a local .kenforma library file',
                start,
                'Kenforma library (*.kenforma);;All files (*)',
            )
        if chosen:
            self._path.setText(chosen)

    def _resolved_path(self):
        doc = host_document_path(self._host)
        return resolve_library_path(
            self.library_path_text(),
            document_path=doc,
        )

    def _live_evaluated_part(self):
        """The host/panel Part now, not the snapshot captured at open."""
        parent = self.parent()
        live = getattr(parent, 'current_part', None) if parent is not None else None
        if live is not None:
            return live
        host = self._host
        if host is not None:
            for attr in ('_last_part', 'part'):
                value = getattr(host, attr, None)
                if value is not None:
                    return value
        return self._part

    def _invalidate_preview(self, *_args) -> None:
        """Drop a stale preview. Does not execute the library file."""
        if self._preview is None:
            return
        self._preview = None
        self._mapping_stale = True
        self._summary.clear()
        self._summary.addItem(NO_PREVIEW_AFTER_CHANGE)
        self._schematic.set_placement(self._face, ok=False)

    def _revalidate_target(self) -> Optional[str]:
        if not host_supports_library_write(self._host):
            return MISSING_HOST_SHOWN
        live = self._live_evaluated_part()
        stale = identity_refusal(
            self._host, live, self._face, self._identity)
        if stale is not None:
            return str(stale)
        live_source = host_source(self._host)
        if live_source is not None and live_source != self._identity.source:
            from kenforma.ui.product_library import STALE_SOURCE, STALE_SOURCE_FIX
            return str(Refusal(STALE_SOURCE, STALE_SOURCE_FIX))
        return face_insert_reason(live, self._face, host=self._host)

    def preview(self) -> bool:
        """Explicit loader run. Does not write source or the live part."""
        try:
            return self._preview_impl()
        except Exception as exc:
            self._preview = None
            self._show_error(str(refuse_exception(exc)))
            return False

    def _preview_impl(self) -> bool:
        self._clear_error()
        reason = self._revalidate_target()
        if reason:
            self._show_error(reason)
            return False
        resolved = self._resolved_path()
        if isinstance(resolved, Refusal):
            self._show_error(str(resolved))
            return False
        result = preview_insert(
            self._live_evaluated_part(), resolved, self._face,
            name=self.prefix_text(),
            source=self._identity.source,
        )
        if isinstance(result, Refusal):
            self._show_error(str(result))
            self._preview = None
            self._fill_summary(None)
            self._schematic.set_placement(self._face, ok=False)
            return False
        self._preview = result
        self._mapping_stale = False
        self._fill_summary(result)
        self._schematic.set_placement(
            self._face, result.prefix, ok=True)
        self._schematic.setToolTip(_plain_tooltip(
            result.frame_tip or self._target_tooltip()))
        self._target.setToolTip(_plain_tooltip(
            ' '.join(p for p in (result.frame_tip, result.units_tip) if p)
            or self._target_tooltip()))
        return True

    def _fill_summary(self, preview) -> None:
        self._summary.clear()
        if preview is None:
            self._summary.addItem('No preview.')
            return
        self._summary.addItem(
            f'Library {preview.path} → {preview.face}  prefix={preview.prefix}')
        self._summary.addItem('Source nodes (read-only):')
        for name, kind in preview.source_nodes:
            self._summary.addItem(f'  {name}  ({kind})')
        names = ', '.join(
            n for n, _kind in preview.inserted_nodes if n) or '(none)'
        self._summary.addItem(COLLISION_PREFIX_NOTE.format(names=names))
        if preview.remaps:
            self._summary.addItem('Name remaps (collision with host):')
            for old, new, kind in preview.remaps:
                self._summary.addItem(f'  {old} → {new}  ({kind})')
        else:
            self._summary.addItem('No name collisions with the host.')
        if preview.references:
            self._summary.addItem('Remapped references:')
            for node, key, value in preview.references:
                self._summary.addItem(f'  {node}.{key} = {value}')
        self._summary.addItem(f'{SCHEMATIC_CAPTION}. {UVN_LEGEND}')

    def commit(self) -> bool:
        """Revalidate, emit, one source-replace. Cancel path never calls this."""
        try:
            return self._commit_impl()
        except Exception as exc:
            self._show_error(str(refuse_exception(exc)))
            return False

    def _commit_impl(self) -> bool:
        self._clear_error()
        if self._mapping_stale:
            self._show_error(NO_PREVIEW_AFTER_CHANGE)
            return False
        reason = self._revalidate_target()
        if reason:
            self._show_error(reason)
            return False
        resolved = self._resolved_path()
        if isinstance(resolved, Refusal):
            self._show_error(str(resolved))
            return False
        preview = preview_insert(
            self._live_evaluated_part(), resolved, self._face,
            name=self.prefix_text(),
            source=self._identity.source,
        )
        if isinstance(preview, Refusal):
            self._show_error(str(preview))
            return False
        self._preview = preview
        self._fill_summary(preview)
        placement = LibraryPlacement(
            face=self._face,
            path=str(resolved),
            name=self.prefix_text(),
            identity=self._identity,
        )
        live = host_source(self._host)
        if live is None:
            self._show_error(MISSING_HOST_SHOWN)
            return False
        if live != self._identity.source:
            from kenforma.ui.product_library import STALE_SOURCE, STALE_SOURCE_FIX
            self._show_error(str(Refusal(STALE_SOURCE, STALE_SOURCE_FIX)))
            return False
        edit = apply_placement(live, placement)
        if isinstance(edit, Refusal):
            self._show_error(str(edit))
            return False
        outcome = apply_insert_to_host(self._host, edit)
        self._wrote = bool(outcome.wrote)
        if not outcome.wrote and not outcome.error:
            self._show_error(NO_CHANGE)
            return False
        if outcome.error and not outcome.wrote:
            self._show_error(outcome.error)
            return False
        if outcome.error:
            self._show_error(outcome.error)
        self._committed = True
        self.accept()
        return True

    def reject(self) -> None:
        if self._committed or self._wrote:
            super().reject()
            return
        super().reject()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
            return
        super().keyPressEvent(event)


def ask_insert_library_feature(parent, *, part, face: str, host=None, row=None):
    """Modal Insert Library Feature…. False if cancelled."""
    dialog = ProductLibraryDialog(
        parent, part=part, face=face, host=host, row=row)
    result = dialog.exec()
    return bool(dialog.committed) or result == QDialog.DialogCode.Accepted
