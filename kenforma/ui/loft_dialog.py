"""
kenforma.ui.loft_dialog
=======================
The Edit-loft / Edit-cut-loft form. Sections are the same editable
fields on both kinds; guides stay put (chrome) on this form. OK pins
``name=`` when the call omitted it. **Guides, connectors, centerline…**
edits those options through a private writer and the parent's
``_replace_feature_source``; a successful advanced commit returns no
basic LoftEdit. Pending section edits ride in the same write.

Qt. The decision of *what* to write for sections lives on
:class:`~kenforma.ui.feature_edit.LoftEdit`; this widget collects
those. Advanced options do not go through that rewriter. Tests that
do not need a dialog stub ``KenformaMainWindow._ask_loft_edit``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
    QPushButton, QVBoxLayout, QWidget,
)
from kenforma.ui.form_gap import follow_chrome_gap


_ERROR_STYLE = 'color: #f38ba8;'


class LoftDialog(QDialog):
    """Edit loft / cut loft. Sections are inputs; guides stay chrome."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 sketches=(), guides=(), title: str = 'Edit Loft',
                 call_kind: str = 'loft', live_sketches=(),
                 unit: str = 'mm', feature_name: str = ''):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._call_kind = call_kind or 'loft'
        self._unit = unit or 'mm'
        self._feature_name = feature_name
        self._advanced_committed = False
        # (height before the error grew the window, height after); the
        # clear gives that growth back while the window still has it.
        self._error_grown = None
        self._live_sketches = tuple(
            str(name) for name in (live_sketches or ()) if name)

        from kenforma.ui.feature_edit import format_loft_guides

        self._sections = QLineEdit()
        self._sections.setObjectName('loftSectionsEdit')
        self._sections.setPlaceholderText('start, end')
        items = tuple(str(name) for name in (sketches or ()) if name)
        if items:
            self._sections.setText(', '.join(items))

        self._guides = QLabel(format_loft_guides(guides))
        self._guides.setWordWrap(True)
        self._guides.setObjectName('loftGuidesNote')
        self._guides.setTextFormat(Qt.TextFormat.PlainText)

        kind = 'cut loft' if self._call_kind == 'cut_loft' else 'loft'
        self._note = QLabel(
            f'Sections are the {kind} profiles. Guides, connectors, and a '
            f'centerline are edited from Guides, connectors, centerline…')
        self._note.setWordWrap(True)
        self._note.setObjectName('loftEditNote')

        self._error = QLabel('')
        self._error.setWordWrap(True)
        self._error.setObjectName('loftEditError')
        self._error.setTextFormat(Qt.TextFormat.PlainText)
        self._error.setStyleSheet(_ERROR_STYLE)
        self._error.hide()

        from kenforma.ui.product_loft_options import ADVANCED_BUTTON

        self._advanced = QPushButton(ADVANCED_BUTTON)
        self._advanced.setObjectName('loftAdvancedOptions')
        self._advanced.clicked.connect(self._open_advanced)
        self._bind_advanced_enabled()

        form = QFormLayout()
        follow_chrome_gap(form, self)
        form.addRow('Sections', self._sections)
        form.addRow('Guides', self._guides)
        form.addRow('', self._advanced)
        form.addRow('', self._note)
        form.addRow('', self._error)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def advanced_committed(self) -> bool:
        """True when Advanced options already wrote the source."""
        return self._advanced_committed

    def _bind_advanced_enabled(self) -> None:
        from kenforma.ui.product_loft_options import (
            MISSING_HOST_TIP, host_supports_loft_advanced,
        )

        parent = self.parent()
        ok = host_supports_loft_advanced(parent) and bool(self._feature_name)
        self._advanced.setEnabled(ok)
        if ok:
            self._advanced.setToolTip(
                'Edit guides, connectors, or a centerline on this loft.')
        else:
            self._advanced.setToolTip(MISSING_HOST_TIP)

    def _open_advanced(self) -> None:
        from kenforma.ui.feature_edit import LoftEdit
        from kenforma.ui.picking import Refusal
        from kenforma.ui.product_loft_options_dialog import (
            open_loft_advanced_from_host,
        )

        parsed = self._parsed_sections()
        if isinstance(parsed, Refusal):
            self._error.setText(str(parsed))
            self._error.show()
            self._fit_error_height()
            return
        # The sections parse now: an error from an earlier try is stale,
        # and Advanced options can come back here without closing.
        self._clear_error()
        parent = self.parent()
        edit = LoftEdit(
            name=self._feature_name,
            sketches=parsed,
            guides=(),
            call_kind=self._call_kind,
        )
        if open_loft_advanced_from_host(
                parent, edit, unit=self._unit,
                sketches=self._live_sketches,
                pending_sketches=parsed):
            self._advanced_committed = True
            self.reject()

    def _parsed_sections(self):
        from kenforma.ui.feature_edit import parse_loft_sections

        return parse_loft_sections(
            self._sections.text(), sketches=self._live_sketches or None)

    def _fit_error_height(self) -> None:
        """Grow the window by wrapped-label shortfall; never narrower.

        ``minimumSizeHint`` uses each word-wrapped label's one-line
        hint, so growing to that squeezed the explain note and left
        the error overlapping OK/Cancel. The window grows by the sum
        of (heightForWidth - height) over the explain note and the
        error at their current widths, keeping its width.
        """
        error = self._error
        note = self._note
        layout = self.layout()
        before = self.height()
        # Measure from the floor: heightForWidth never answers below
        # a minimum already set.
        for label in (note, error):
            label.setMinimumHeight(0)
        if layout is not None:
            layout.invalidate()
            layout.activate()
        shortfall = 0
        for label in (note, error):
            if not label.isVisible():
                continue
            needed = label.heightForWidth(max(label.width(), 1))
            if needed < 0:
                needed = 0
            shortfall += max(0, needed - label.height())
            if needed > 0:
                label.setMinimumHeight(needed)
        if layout is not None:
            layout.invalidate()
            layout.activate()
        want = before + shortfall
        if self.height() < want:
            self.resize(self.width(), want)
            if layout is not None:
                layout.invalidate()
                layout.activate()
        if self.height() > before:
            grown = self._error_grown
            self._error_grown = (
                grown[0] if grown is not None else before, self.height())

    def _clear_error(self) -> None:
        """Hide the error; give back the height it added, if still there.

        Only while the window is the height the error fit left it at: a
        window the user resized since keeps its size.
        """
        self._error.clear()
        self._error.hide()
        self._error.setMinimumHeight(0)
        self._note.setMinimumHeight(0)
        grown, self._error_grown = self._error_grown, None
        if grown is None or self.height() != grown[1]:
            return
        layout = self.layout()
        if layout is not None:
            layout.invalidate()
            layout.activate()
        back = max(grown[0], self.minimumSizeHint().height())
        if back < self.height():
            self.resize(self.width(), back)

    def section_names(self):
        """Parsed section names, or a Refusal. Never an empty fallback."""
        return self._parsed_sections()

    def accept(self) -> None:
        from kenforma.ui.picking import Refusal

        parsed = self._parsed_sections()
        if isinstance(parsed, Refusal):
            self._error.setText(str(parsed))
            self._error.show()
            self._fit_error_height()
            return
        self._clear_error()
        super().accept()


def ask_loft_edit(parent: Optional[QWidget], edit, *, unit: str = 'mm',
                  sketches=()):
    """Modal form. None if the user cancels.

    ``edit`` is a :class:`~kenforma.ui.feature_edit.LoftEdit`. The
    returned record keeps the feature's name, guides, and call kind;
    the form collects the section names. Title is ``Edit Loft: <name>``
    or ``Edit Cut Loft: <name>``. ``sketches`` is the live part's
    sketch names; a field that does not name two of them is refused.
    A successful Guides, connectors, centerline… commit returns None
    so the window does not apply a second stale LoftEdit. Pending
    section edits are carried into that write.
    """
    from kenforma.ui.feature_edit import LoftEdit, loft_edit_title
    from kenforma.ui.picking import Refusal

    call_kind = getattr(edit, 'call_kind', 'loft') or 'loft'
    dialog = LoftDialog(
        parent,
        sketches=getattr(edit, 'sketches', ()) or (),
        guides=getattr(edit, 'guides', ()) or (),
        title=loft_edit_title(edit),
        call_kind=call_kind,
        live_sketches=sketches,
        unit=unit or 'mm',
        feature_name=getattr(edit, 'name', '') or '',
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    if dialog.advanced_committed():
        return None
    names = dialog.section_names()
    if isinstance(names, Refusal):
        return None
    return LoftEdit(
        name=edit.name,
        sketches=names,
        guides=getattr(edit, 'guides', ()) or (),
        call_kind=call_kind,
    )
