"""
kenforma.ui.product_name_warning
================================
One home for a Ctrl+K note that warns but does not refuse.

A warning keeps OK on. Only the warning line is painted, in the theme's
``warning`` amber at weight 600; the line after it (the summary or the
ready line) keeps the neutral note ink. :func:`duplicate_name_note`
builds the host-part name warning the kernel's
``DuplicateFeatureNameWarning`` will raise, including the helper names a
call registers (``<name>_path`` for a pipe run) and a picked sketch that
is not registered yet.
"""

from __future__ import annotations

import html
from typing import Iterable, Sequence

WARNING_DARK = '#8A5A00'

_SKETCH_KINDS = ('sketch', 'sketch_3d', 'derived_sketch')
# Kind words for the note. The feature tree shows no kind word for these,
# only the row name, so use the stem of the default name it shows
# (``Path1``, ``Sketch3D1``) rather than the kind id.
_KIND_WORDS = {
    'polyline_path': 'path',
    'sketch_3d': '3D sketch',
    'derived_sketch': 'derived sketch',
}


def kind_words(kind: str) -> str:
    kind = str(kind or '')
    if kind in _KIND_WORDS:
        return _KIND_WORDS[kind]
    return kind.replace('_', ' ') or 'feature'


def warning_ink(widget=None) -> str:
    """Theme amber, or dark amber when the live surfaces are light.

    Same rule as ``refusal_ink``: the ink with the higher worst-case
    contrast over the widget's live Window chain wins.
    """
    from kenforma.ui.product_clear_dialog_base import theme_colors
    from kenforma.ui.theme import contrast_ratio, current_theme
    surfaces = []
    if widget is not None:
        try:
            from PyQt6.QtGui import QPalette
            node = widget
            while node is not None:
                surfaces.append(
                    node.palette().color(QPalette.ColorRole.Window).name())
                node = node.parentWidget()
        except Exception:
            surfaces = []
    if not surfaces:
        surfaces = [theme_colors()['bg']]
    light = current_theme().hex('warning')
    light_min = min(contrast_ratio(light, bg) for bg in surfaces)
    dark_min = min(contrast_ratio(WARNING_DARK, bg) for bg in surfaces)
    return light if light_min >= dark_min else WARNING_DARK


def warning_html(warning: str, rest: str, ink: str) -> str:
    """Rich text: the warning line in ``ink`` at 600, ``rest`` unstyled."""
    def esc(text: str) -> str:
        return html.escape(text, quote=False).replace('\n', '<br>')
    head = (f'<span style="color:{ink}; font-weight:600;">'
            f'{esc(warning)}</span>')
    return f'{head}<br>{esc(rest)}' if rest else head


def _registered(part) -> list:
    return list(getattr(part, '_features', None) or ())


def _and_join(items: Sequence[str]) -> str:
    items = list(items)
    if len(items) <= 1:
        return ''.join(items)
    if len(items) == 2:
        return f'{items[0]} and {items[1]}'
    return ', '.join(items[:-1]) + f', and {items[-1]}'


def duplicate_name_note(part, names: Sequence[str], *, noun: str,
                        pending: Iterable[tuple[str, str]] = (),
                        helpers: Sequence[str] = ()) -> str:
    """Present-tense warning from the host part, before OK.

    ``names`` are the names the call registers (the typed name first).
    ``pending`` are ``(name, kind)`` features the call registers first,
    such as a picked sketch that no call has consumed yet. Positions are
    1-based among the registered features; a sketch has no position.
    ``helpers`` are the extra features the call adds besides the typed
    name; when one of them clashes the note says the call adds them, so
    a name the user never typed is not a surprise. Clashes are listed
    by position (sketches and picked features last).
    Empty when every name is free or the part is missing.
    """
    if part is None:
        return ''
    wanted = [str(n or '').strip() for n in names]
    wanted = [n for n in wanted if n]
    if not wanted:
        return ''
    pending = list(pending)
    features = _registered(part)
    from kenforma.part.feature_names import feature_ordinals
    ordinals = feature_ordinals(features)
    found = []
    for order, proposed in enumerate(wanted):
        bits = []
        first = None
        for index, feature in enumerate(features):
            if getattr(feature, 'name', None) != proposed:
                continue
            kind = getattr(feature, 'kind', '') or 'feature'
            words = kind_words(kind)
            if kind in _SKETCH_KINDS:
                bits.append(words)
            else:
                position = ordinals.get(index, index + 1)
                if first is None:
                    first = position
                bits.append(f'position {position}, {words}')
        for pending_name, pending_kind in pending:
            if str(pending_name or '').strip() == proposed:
                bits.append(f'the picked {kind_words(pending_kind)}')
        if bits:
            found.append((first is None, first or 0, order, proposed,
                          _and_join(bits)))
    if not found:
        return ''
    found.sort(key=lambda item: item[:3])
    lines = [f'{proposed!r} ({where})'
             for _n, _p, _o, proposed, where in found]
    extra = [str(h or '').strip() for h in helpers]
    extra = [h for h in extra if h]
    clashing = {item[3] for item in found}
    share = 'the name' if len(lines) == 1 else 'each name'
    tail = (f'OK will still add this {noun}, so two features will '
            f'share {share}.')
    if extra and clashing & set(extra):
        also = _and_join([repr(h) for h in extra])
        if len(found) == 1:
            _n, _p, _o, proposed, where = found[0]
            used = f'{proposed!r} is already used ({where}).'
        else:
            used = 'these names are already used: ' + '; '.join(lines) + '.'
        return f'This {noun} also adds {also}; {used} {tail}'
    if len(lines) == 1:
        head = f'Another feature is already named {lines[0]}.'
    else:
        head = ('Other features already use these names: '
                + '; '.join(lines) + '.')
    return f'{head} {tail}'


class WarningNoteMixin:
    """``set_status(..., warning=)`` that paints only the warning line.

    Put it before :class:`ClearDialogBase` in the bases. ``warning`` is
    the leading line(s) of ``text`` to paint amber; ``True`` means the
    first line. The label keeps its neutral sheet so the rest of the
    note reads as the summary it is.
    """

    _note_warning = ''

    def set_status(self, text: str, *, informational: bool = False,
                   warning=False) -> None:
        display = text or ''
        if warning is True:
            warning = display.split('\n', 1)[0]
        warning = str(warning or '')
        if not display or not display.startswith(warning):
            warning = ''
        self._note_warning = warning
        self._note_display = display
        note = getattr(self, '_note', None)
        if note is not None:
            from PyQt6.QtCore import Qt
            note.setTextFormat(
                Qt.TextFormat.RichText if warning
                else Qt.TextFormat.PlainText)
        super().set_status(display, informational=informational)

    def _paint_note(self) -> None:
        super()._paint_note()
        warning = getattr(self, '_note_warning', '')
        note = getattr(self, '_note', None)
        if not warning or note is None:
            return
        display = getattr(self, '_note_display', '') or ''
        rest = display[len(warning):].lstrip('\n')
        note.setText(warning_html(warning, rest, warning_ink(self)))

    def warning_line(self) -> str:
        return getattr(self, '_note_warning', '')


__all__ = [
    'WARNING_DARK', 'WarningNoteMixin', 'duplicate_name_note', 'kind_words',
    'warning_html', 'warning_ink',
]
