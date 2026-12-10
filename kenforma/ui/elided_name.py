"""
kenforma.ui.elided_name
=======================
One-line read-only name rows that never widen their dialog.

A sketch or face name is typed text with no length limit. On a plain
QLabel a 120-character name with no spaces sets the label's minimum
width, so the dialog opens wider than a 1280 px screen and OK / Cancel
fall off it. :func:`fit_name_label` keeps the row on one line at the
width the layout gives it: the name is cut in the middle ("Very…xyz")
and the full name goes in a plain-text tooltip. A name that fits is
shown as typed and keeps the label's own tooltip.
"""

from __future__ import annotations

try:
    from PyQt6.QtCore import QEvent, QObject, Qt
    from PyQt6.QtWidgets import QSizePolicy
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False

_REFIT = ()
if _QT:
    _REFIT = (
        QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.FontChange,
        QEvent.Type.StyleChange,
    )


def middle_elided(text: str, metrics, width: int) -> str:
    """``text`` cut in the middle to ``width`` px; ``text`` when it fits."""
    if not text or width <= 0 or metrics.horizontalAdvance(text) <= width:
        return text
    return metrics.elidedText(text, Qt.TextElideMode.ElideMiddle, width)


if _QT:
    class _NameFit(QObject):
        """Re-cut the name when the label is shown, resized or restyled."""

        def __init__(self, label, name: str, tip: str):
            super().__init__(label)
            self.name = name
            self.tip = tip

        def eventFilter(self, obj, event):  # noqa: N802
            if event.type() in _REFIT:
                refit_name_label(obj)
            return False


def fit_name_label(label, name: str) -> None:
    """Show ``name`` on ``label`` on one line, cut in the middle to fit.

    The label's current tooltip is kept for a name that fits; a cut name
    shows the full name, as plain text, in the tooltip instead.
    """
    if not _QT:                                    # pragma: no cover
        return
    fit = label.findChild(_NameFit, '', Qt.FindChildOption.FindDirectChildrenOnly)
    if fit is None:
        fit = _NameFit(label, name, label.toolTip())
        label.installEventFilter(fit)
    else:
        fit.name = name
    label.setTextFormat(Qt.TextFormat.PlainText)
    policy = label.sizePolicy()
    policy.setHorizontalPolicy(QSizePolicy.Policy.Ignored)
    label.setSizePolicy(policy)
    refit_name_label(label)


def refit_name_label(label) -> None:
    """Cut the stored name to the label's current width."""
    fit = label.findChild(_NameFit, '', Qt.FindChildOption.FindDirectChildrenOnly)
    if fit is None:
        return
    name = fit.name
    shown = name
    if label.isVisible():
        shown = middle_elided(
            name, label.fontMetrics(), label.contentsRect().width())
    if label.text() != shown:
        label.setText(shown)
    if shown == name:
        tip = fit.tip
    else:
        from kenforma.ui.drawing_context import plain_tooltip
        tip = plain_tooltip(name)
    if label.toolTip() != tip:
        label.setToolTip(tip)


__all__ = ('fit_name_label', 'middle_elided', 'refit_name_label')
