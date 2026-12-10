"""
kenforma.ui.feature_name_field
==============================
The Name row a feature-create dialog shows.

Place hole / fillet / chamfer / draft / shell add one when the
window hands them the names already in the part. Edit dialogs do
not: they do not rename. A blank field means "kernel auto-name",
which is how those calls are written today. Whitespace-only and a
name some other feature already has keep the dialog open, select
the text, and leave OK disabled. The sentence is
:func:`kenforma.ui.feature_name.feature_name_message`.
"""

from __future__ import annotations

from typing import Optional, Sequence

from PyQt6.QtCore import QEvent, QObject, Qt
from PyQt6.QtWidgets import (
    QDialogButtonBox, QLabel, QLineEdit, QWidget,
)

from kenforma.ui.feature_name import feature_name_message


class _NoteFit(QObject):
    """Refit the note's height when it is shown or its width changes."""

    def __init__(self, field: 'FeatureNameField'):
        super().__init__(field.note)
        self._field = field

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.Show, QEvent.Type.Resize):
            self._field._fit_note()
        return False


class FeatureNameField:
    """Name box plus the inline note under it. Not a dialog of its own."""

    def __init__(self, parent: QWidget, form, buttons: QDialogButtonBox,
                 taken_names: Sequence[str], *, allow_blank: bool = True):
        self._parent = parent
        self._names = tuple(taken_names or ())
        self._allow_blank = allow_blank

        self._edit = QLineEdit(parent)
        self._edit.setObjectName('featureName')
        self._edit.setPlaceholderText(
            'Leave blank to auto-name' if allow_blank else 'Feature name')

        self._note = QLabel('', parent)
        self._note.setWordWrap(True)
        # The note quotes the typed name ("A feature named 'Pad<A>&B'
        # already exists ..."); plain text keeps <A> from being a tag.
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        self._note.setObjectName('featureNameNote')

        form.addRow('Name', self._edit)
        form.addRow('', self._note)
        self._fitting = False
        self._grown = None
        self._note_fit = _NoteFit(self)
        self._note.installEventFilter(self._note_fit)

        self._ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._edit.textChanged.connect(self.refresh)
        self._edit.returnPressed.connect(self._on_return)
        self.refresh()

    @property
    def edit(self) -> QLineEdit:
        return self._edit

    @property
    def note(self) -> QLabel:
        return self._note

    def text(self) -> str:
        """The name as typed. Blank is the kernel auto-name."""
        return self._edit.text()

    def problem(self) -> Optional[str]:
        return feature_name_message(
            self._names, self._edit.text(), allow_blank=self._allow_blank)

    def refresh(self, _text: str = '') -> None:
        message = self.problem()
        self._note.setText(message or '')
        self._fit_note()
        if self._ok is not None:
            self._ok.setEnabled(message is None)

    def refuse(self) -> bool:
        """True when the dialog must stay open. Selects the text."""
        message = self.problem()
        if message is None:
            return False
        self._note.setText(message)
        self._fit_note()
        self._edit.setFocus()
        self._edit.selectAll()
        if self._ok is not None:
            self._ok.setEnabled(False)
        return True

    def _fit_note(self) -> None:
        """Give the wrapped note the height its text needs at its width.

        A word-wrapped QLabel in a form row is laid out at one line, so
        a two- or three-line sentence was cut off. The label's minimum
        height is its heightForWidth at the width it has now (lowered
        too, when the text is shorter or the row wider). The window then
        grows to fit if it must, keeping its width, and gives that growth
        back when the note shortens -- never below its height before the
        note grew it, and never once the user has resized it.
        """
        note = self._note
        if not note.isVisible() or self._fitting:
            return
        self._fitting = True
        try:
            # Two passes at most: growing the window can widen it to its
            # new minimum width, which rewraps the note.
            for _ in range(2):
                width = note.width()
                self._fit_note_once()
                if note.width() == width:
                    break
        finally:
            self._fitting = False

    def _fit_note_once(self) -> None:
        note = self._note
        window = note.window()
        layout = window.layout()
        before = window.height()
        # Measure from the floor: heightForWidth and the label's cached
        # size hints never answer below a minimum already set.
        note.setMinimumHeight(0)
        if layout is not None:
            # Settle the width first: a long word in the new text can
            # raise the window's minimum width, which rewraps the note.
            layout.invalidate()
            layout.activate()
        needed = note.heightForWidth(max(note.width(), 1)) \
            if note.text() else 0
        note.setMinimumHeight(max(needed, 0))
        if layout is None:
            return
        layout.invalidate()
        layout.activate()
        want = window.minimumSizeHint().height()
        if window.height() < want:
            window.resize(window.width(), want)
        grown = self._grown
        if window.height() > before:
            self._grown = (grown[0] if grown is not None else before,
                           window.height())
        elif grown is not None and window.height() == grown[1]:
            # Give back only what this field's fits added, and only
            # while the window is still the height a fit left it at: a
            # window the user resized since is never shrunk.
            back = max(grown[0], want)
            if back < window.height():
                window.resize(window.width(), back)
            self._grown = None if back <= grown[0] else (grown[0], back)
        else:
            self._grown = None

    def _on_return(self) -> None:
        if self.problem():
            self.refuse()
            return
        self._parent.accept()
