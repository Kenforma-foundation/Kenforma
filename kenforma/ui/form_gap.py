"""
kenforma.ui.form_gap
====================
Form label-to-field gaps that grow with the chrome font.

``QFormLayout`` draws the gap between a row's label and its field with
the style's fixed pixel count, so at a large chrome font (26 px) a long
label such as ``Length (mm)`` runs close to its field. :func:`follow_chrome_gap`
scales that gap by the app's chrome rule,
``max(gap, round(chrome_px * gap / 13))``: unchanged at the shipped 13 px
(the layout is not touched there), 9 px at 14 pt and 12 px at 26 px for
the style's 6 px. It re-applies when the host's font changes.
"""

from __future__ import annotations

__all__ = ['chrome_form_gap', 'follow_chrome_gap']

# The chrome font the style's gap is drawn for.
CHROME_PX = 13


def chrome_form_gap(style_gap: int, chrome_px: int) -> int:
    """The gap for ``chrome_px``; never below the style's own."""
    return max(style_gap, round(chrome_px * style_gap / CHROME_PX))


_KEEPER = None


def _keeper_class():
    """The event filter class, built on first use (Qt imported lazily)."""
    global _KEEPER
    if _KEEPER is not None:
        return _KEEPER
    from PyQt6.QtCore import QEvent, QObject

    class _ChromeGap(QObject):
        _EVENTS = (QEvent.Type.Polish, QEvent.Type.FontChange,
                   QEvent.Type.Show)

        def __init__(self, form, host):
            super().__init__(host)
            self._form = form
            self._host = host
            self._style_gap = None

        def eventFilter(self, obj, event):  # noqa: N802
            if event.type() in self._EVENTS:
                self.apply()
            return False

        def apply(self) -> None:
            form, host = self._form, self._host
            try:
                if self._style_gap is None:
                    gap = form.horizontalSpacing()
                    if gap < 0:
                        # Not in a widget yet, or the style spaces per
                        # control pair: read again on the next event.
                        return
                    self._style_gap = gap
                want = chrome_form_gap(
                    self._style_gap, host.fontInfo().pixelSize())
                if form.horizontalSpacing() != want:
                    form.setHorizontalSpacing(want)
            except RuntimeError:
                # The form or host was deleted before the event.
                return

    _KEEPER = _ChromeGap
    return _KEEPER


def follow_chrome_gap(form, host):
    """Keep ``form``'s horizontal spacing on the chrome rule for ``host``.

    ``host`` is the dialog whose font is the chrome font; call this
    right after the form is made. The style gap is read once the form
    sits in a widget (before that ``horizontalSpacing()`` is -1), and is
    re-applied on the host's Polish, Show and FontChange. At 13 px the
    form is never touched. Returns the event filter, which ``host`` owns.
    """
    keeper = _keeper_class()(form, host)
    host.installEventFilter(keeper)
    return keeper
