"""Grow a word-wrapped QLabel to the height its text needs.

A QLabel with ``setWordWrap(True)`` reports its wrapped height through
``heightForWidth``, but a top-level dialog that is already shown does
not re-run that sum when the label's text changes later (a refusal
written by ``accept``, a note written when a field empties). The label
keeps its old height and the new sentence is cut off.

:func:`fit_wrapped_label` is the grow-only fit Lead ruled for
``FeatureNameField`` (L39): the label's ``minimumHeight`` follows
``heightForWidth`` at its current width, and the window is only ever
made taller, never narrower or shorter, so a window the user stretched
keeps its size. :func:`keep_wrapped_label_fitted` re-runs the fit when
the label is resized (a narrower window wraps to more lines).

Private to ``kenforma.ui``; product Revolve and Fillet keep their own
fits for now.
"""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QObject


def fit_wrapped_label(label) -> None:
    """Raise ``label``'s minimum height to its wrapped text; grow only.

    Call after ``setText``. An empty label drops its minimum to 0. No
    ``adjustSize``: the window only grows to fit the new minimum.
    """
    if label is None or getattr(label, '_wrapped_fit_busy', False):
        return
    label._wrapped_fit_busy = True
    try:
        if not label.text():
            label.setMinimumHeight(0)
            return
        window = label.window()
        layout = window.layout() if window is not None else None
        if layout is not None:
            layout.activate()
        needed = label.heightForWidth(max(label.width(), 1))
        if needed <= 0:
            return
        label.setMinimumHeight(needed)
        if layout is not None:
            # The window's layout raises the window to its new minimum
            # size; Qt never shrinks a window for a larger minimum, so a
            # window the user stretched keeps its width and height.
            layout.activate()
    finally:
        label._wrapped_fit_busy = False


class _ResizeRefit(QObject):
    def eventFilter(self, watched, event):  # noqa: N802 (Qt override)
        if event.type() == QEvent.Type.Resize:
            fit_wrapped_label(watched)
        return False


def keep_wrapped_label_fitted(label) -> None:
    """Re-run :func:`fit_wrapped_label` whenever ``label`` is resized."""
    if label is None or getattr(label, '_wrapped_fit_filter', None):
        return
    refit = _ResizeRefit(label)
    label._wrapped_fit_filter = refit
    label.installEventFilter(refit)
