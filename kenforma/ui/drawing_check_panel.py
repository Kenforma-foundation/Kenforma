"""
kenforma.ui.drawing_check_panel
===============================
Dock for ``kenforma.drawing.commands.check`` — coverage, balloons,
title-block, and placeholder findings.

The Qt-free model is :func:`check_rows`. The widget paints those rows,
jumps the editor to a finding's ``source_span``, and re-runs after
each successful drawing rebuild. A missing or stale drawing is
:data:`UNAVAILABLE_STATE`, not a clean check.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import NamedTuple

try:
    from PyQt6.QtCore import QEvent, Qt
    from PyQt6.QtGui import QColor, QPalette
    from PyQt6.QtWidgets import (
        QFrame, QLabel, QListWidget, QListWidgetItem, QPushButton,
        QVBoxLayout, QWidget,
    )
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False


EMPTY_STATE = 'No drawing problems found'
UNAVAILABLE_STATE = 'Drawing not built - check unavailable.'
RECHECK_LABEL = 'Re-check'
PANEL_TITLE = 'Drawing check'

#: Pinned captions. :func:`check_rows` keeps :func:`check` order.
KIND_LABELS = {
    'unshown_dimensions': 'Dimension not shown on sheet',
    'uncovered_declarations': 'Declaration not covered',
    'unshown_tolerances': 'Tolerance not shown',
    'stale_part_refs': 'Stale part reference',
    'duplicate_balloon_items': 'Duplicate balloon',
    'unballooned_items': 'Part not ballooned',
    'title_block_identifier': 'Title-block field too long',
    'title_block_cage': 'CAGE code longer than 5',
    'placeholder_note': 'Placeholder note',
    'placeholder_revision': 'Placeholder revision',
}

_BG = '#11111b'
_SURFACE = '#1e1e2e'
_MANTLE = '#181825'
_OVERLAY = '#313244'
_TEXT = '#cdd6f4'

#: Window attribute: ``_warm_document_id`` stamped with the basis.
#: Not a public epoch API; hosts without the token keep path-only
#: identity (existing duck-typed tests).
_BASIS_TOKEN_ATTR = '_drawing_check_basis_token'
#: Last document token bound to :data:`GENERATION_ATTR`. A change
#: bumps the generation so the rebuild panel's captured-generation
#: comparison rejects a queued worker after A→B→A.
_SEEN_TOKEN_ATTR = '_drawing_check_seen_token'
_UNSET = object()


@dataclass(frozen=True)
class CheckRow:
    """One painted finding.

    ``source_span`` is a :class:`~kenforma.drawing.commands.SourceSpan`
    when the sheet source names the item, else ``None``. A row without
    a span is listed and is not clickable.
    """

    kind_label: str
    detail: str
    source_span: object | None = None


def check_rows(findings) -> list[CheckRow]:
    """Qt-free rows for ``check(drawing)``, in that list's order.

    Spans start as ``None``. The panel fills them with
    :func:`kenforma.drawing.commands.source_span` when the editor
    buffer and the live drawing are in hand.
    """
    rows: list[CheckRow] = []
    for finding in findings or ():
        kind = str(getattr(finding, 'kind', '') or '')
        label = KIND_LABELS.get(kind, _fallback_label(kind))
        rows.append(CheckRow(label, _detail(finding), None))
    return rows


def _fallback_label(kind: str) -> str:
    text = (kind or '').replace('_', ' ').strip()
    return text[:1].upper() + text[1:] if text else 'Drawing problem'


def _detail(finding) -> str:
    item = getattr(finding, 'item', finding)
    kind = str(getattr(finding, 'kind', '') or '')
    if kind == 'duplicate_balloon_items':
        return str(getattr(item, 'item', item))
    if kind == 'unballooned_items':
        return str(getattr(item, 'item', item))
    if kind == 'stale_part_refs':
        path = getattr(item, 'path', None)
        if path is not None:
            return str(path)
    return str(item)


def _span_for(source, drawing, item):
    if not isinstance(source, str) or drawing is None or item is None:
        return None
    from kenforma.drawing.commands import source_span

    candidates = [item]
    balloons = getattr(item, 'balloons', None)
    if balloons:
        candidates.extend(balloons)
    for candidate in candidates:
        try:
            return source_span(source, drawing, candidate)
        except Exception:
            continue
    return None


def rows_with_spans(findings, source=None, drawing=None) -> list[CheckRow]:
    """``check_rows`` plus a span when ``source_span`` can name the item."""
    rows = check_rows(findings)
    if not findings:
        return rows
    filled: list[CheckRow] = []
    for row, finding in zip(rows, findings):
        span = _span_for(source, drawing, getattr(finding, 'item', None))
        filled.append(CheckRow(row.kind_label, row.detail, span))
    return filled


def _document_path(window):
    """The open file, preferring ``_active_path()`` when the window has one."""
    if window is None:
        return None
    getter = getattr(window, '_active_path', None)
    if callable(getter):
        path = getter()
        if path is not None:
            return path
    return getattr(window, '_file_path', None)


def _normal_path(value):
    """Absolute, normalised path for ``value`` whether or not it exists."""
    import os
    from pathlib import Path

    try:
        return Path(os.path.normcase(os.path.abspath(os.path.expanduser(os.fspath(value)))))
    except (TypeError, ValueError, OSError):
        return None


def _paths_match(left, right) -> bool:
    """Same document path. ``None`` never matches anything."""
    if left is None or right is None:
        return False
    a, b = _normal_path(left), _normal_path(right)
    if a is None or b is None:
        return str(left) == str(right)
    if a == b:
        return True
    try:
        return a.resolve(strict=False) == b.resolve(strict=False)
    except (OSError, RuntimeError):
        return False


def _owned_by_current(bound_path, current) -> bool:
    """Whether an object bound to ``bound_path`` belongs to the open document.

    An object with no recorded path is accepted (nothing says it is
    foreign). An object bound to a path is accepted only when the open
    document has a path and it is the same one; an unknown current
    path is never a wildcard.
    """
    if bound_path is None:
        return True
    return _paths_match(bound_path, current)


def _latest_run_failed(window) -> bool:
    latest = getattr(window, '_mate_result', None)
    if latest is None:
        return False
    return getattr(latest, 'success', True) is False


def _empty_state_ink() -> str:
    """Foreground for the empty/unavailable label.

    Overlay0 ``#6c7086`` is below 4.5:1 on both dock backgrounds.
    Palette ``panel_text`` (and Catppuccin ``SUBTEXT0``) meet WCAG
    normal-text contrast on ``_BG`` and ``_SURFACE``.
    """
    try:
        from kenforma.ui.theme import chrome_tokens, current_theme
        return chrome_tokens(current_theme())['text']
    except Exception:
        from kenforma.ui.icon_ink import SUBTEXT0
        return SUBTEXT0


def _chrome_paint() -> dict[str, str]:
    """Live foreground/background pairs for the panel QSS and palettes.

    Legacy ``_BG`` / ``_SURFACE`` / ``_TEXT`` stay as module constants
    for existing contrast tests. An already-open panel paints from
    :func:`kenforma.ui.theme.chrome_tokens` so a theme switch cannot
    leave mocha ink on a Palette B dock, or the reverse.

    ``control_border`` is ``Theme.grid_major``, not ``button_border`` /
    ``line`` (both ``grid_minor``). Minor-grid on ``button_bg`` is
    ~1.2:1 in both palettes — below the 3:1 UI-component boundary.
    Major-grid is already the ≥3:1 grid stroke on both gradient ends.
    ``focus_border`` is ``accent`` (fills and focus rings).
    """
    try:
        from kenforma.ui.theme import chrome_tokens, current_theme
        theme = current_theme()
        tokens = chrome_tokens(theme)
        text = tokens['text']
        return {
            'window': tokens['window'],
            'surface': tokens['surface'],
            'text': text,
            'empty': text,
            'button_bg': tokens['button_bg'],
            'button_fg': tokens['button_fg'],
            'button_hover_bg': tokens['button_hover_bg'],
            'button_hover_fg': tokens['button_hover_fg'],
            'disabled_fg': tokens['secondary'],
            'selected_bg': tokens['checked_bg'],
            'selected_fg': tokens['checked_fg'],
            'hover_bg': tokens['hover_bg'],
            'hover_fg': tokens['hover_fg'],
            'accent': tokens['accent'],
            'line': tokens['line'],
            'control_border': theme.grid_major,
            'focus_border': tokens['accent'],
        }
    except Exception:
        try:
            ink = _empty_state_ink()
        except Exception:
            ink = _TEXT
        return {
            'window': _BG,
            'surface': _SURFACE,
            'text': ink,
            'empty': ink,
            'button_bg': _MANTLE,
            'button_fg': _TEXT,
            'button_hover_bg': _OVERLAY,
            'button_hover_fg': _TEXT,
            'disabled_fg': _TEXT,
            'selected_bg': _OVERLAY,
            'selected_fg': _TEXT,
            'hover_bg': _OVERLAY,
            'hover_fg': _TEXT,
            'accent': _OVERLAY,
            'line': _OVERLAY,
            'control_border': _OVERLAY,
            'focus_border': _TEXT,
        }


def _panel_stylesheet(paint=None) -> str:
    """Local QSS from the live (or given) chrome paint table.

    Recheck and the findings list keep a 2 px control boundary in every
    enabled state. Native ``outline`` is dropped only because this sheet
    replaces it: unfocused uses ``control_border``, keyboard focus uses
    ``focus_border``. ``::item:selected:focus`` adds a row stroke so a
    selected row is not the only cue when the list itself is focused.
    ``::item:focus`` takes the 3 px stroke off the 10 px left padding
    (it also applies to a selected focused row), so row text does not
    shift when the stroke appears (#3864 UI LOW).
    """
    p = paint or _chrome_paint()
    border = p['control_border']
    focus = p['focus_border']
    return (
        f'QWidget#drawing-check-panel {{'
        f' background-color: {p["window"]}; color: {p["text"]}; }}'
        f'QWidget#drawing-check-panel:disabled {{'
        f' background-color: {p["window"]}; color: {p["disabled_fg"]}; }}'
        f'QLabel#drawing-check-empty {{'
        f' color: {p["empty"]}; padding: 16px 12px; }}'
        f'QLabel#drawing-check-empty:disabled {{'
        f' color: {p["disabled_fg"]}; }}'
        f'QListWidget#drawing-check-list {{'
        f' background-color: {p["surface"]}; color: {p["text"]};'
        f' border: 2px solid {border}; border-radius: 0px;'
        f' outline: none; }}'
        f'QListWidget#drawing-check-list:focus {{'
        f' border: 2px solid {focus}; }}'
        f'QListWidget#drawing-check-list:disabled {{'
        f' color: {p["disabled_fg"]}; border: 2px solid {border}; }}'
        f'QListWidget#drawing-check-list::item {{'
        f' padding: 6px 10px; color: {p["text"]}; }}'
        f'QListWidget#drawing-check-list::item:hover {{'
        f' background-color: {p["hover_bg"]}; color: {p["hover_fg"]}; }}'
        f'QListWidget#drawing-check-list::item:selected {{'
        f' background-color: {p["selected_bg"]}; color: {p["selected_fg"]}; }}'
        f'QListWidget#drawing-check-list::item:selected:focus {{'
        f' background-color: {p["selected_bg"]}; color: {p["selected_fg"]};'
        f' border-left: 3px solid {focus}; }}'
        f'QListWidget#drawing-check-list::item:focus {{'
        f' border-left: 3px solid {focus}; padding-left: 7px; }}'
        f'QPushButton#drawing-check-recheck {{'
        f' background-color: {p["button_bg"]}; color: {p["button_fg"]};'
        f' padding: 6px 10px; border: 2px solid {border};'
        f' border-radius: 0px; outline: none; }}'
        f'QPushButton#drawing-check-recheck:hover {{'
        f' background-color: {p["button_hover_bg"]};'
        f' color: {p["button_hover_fg"]};'
        f' border: 2px solid {border}; }}'
        f'QPushButton#drawing-check-recheck:focus {{'
        f' background-color: {p["button_bg"]}; color: {p["button_fg"]};'
        f' border: 2px solid {focus}; }}'
        f'QPushButton#drawing-check-recheck:hover:focus {{'
        f' background-color: {p["button_bg"]}; color: {p["button_fg"]};'
        f' border: 2px solid {focus}; }}'
        f'QPushButton#drawing-check-recheck:disabled {{'
        f' background-color: {p["button_bg"]}; color: {p["disabled_fg"]};'
        f' border: 2px solid {border}; }}'
    )


def _qcolor(value: str):
    return QColor(value)


def _fill_widget_palette(
    widget,
    *,
    window: str,
    window_text: str,
    base: str | None = None,
    text: str | None = None,
    button: str | None = None,
    button_text: str | None = None,
    highlight: str | None = None,
    highlighted_text: str | None = None,
    disabled_text: str | None = None,
) -> None:
    """Push coherent roles so tests can read rendered palette colours."""
    pal = QPalette(widget.palette())
    window_c = _qcolor(window)
    window_text_c = _qcolor(window_text)
    pal.setColor(QPalette.ColorRole.Window, window_c)
    pal.setColor(QPalette.ColorRole.WindowText, window_text_c)
    if base is not None:
        pal.setColor(QPalette.ColorRole.Base, _qcolor(base))
    if text is not None:
        pal.setColor(QPalette.ColorRole.Text, _qcolor(text))
    if button is not None:
        pal.setColor(QPalette.ColorRole.Button, _qcolor(button))
    if button_text is not None:
        pal.setColor(QPalette.ColorRole.ButtonText, _qcolor(button_text))
    if highlight is not None:
        highlight_c = _qcolor(highlight)
        for group in (
            QPalette.ColorGroup.Active,
            QPalette.ColorGroup.Inactive,
            QPalette.ColorGroup.Disabled,
        ):
            pal.setColor(group, QPalette.ColorRole.Highlight, highlight_c)
    if highlighted_text is not None:
        highlighted_text_c = _qcolor(highlighted_text)
        for group in (
            QPalette.ColorGroup.Active,
            QPalette.ColorGroup.Inactive,
            QPalette.ColorGroup.Disabled,
        ):
            pal.setColor(
                group, QPalette.ColorRole.HighlightedText, highlighted_text_c)
    if disabled_text is not None:
        disabled_c = _qcolor(disabled_text)
        pal.setColor(
            QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText,
            disabled_c)
        pal.setColor(
            QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, disabled_c)
        pal.setColor(
            QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText,
            disabled_c)
        pal.setColor(
            QPalette.ColorGroup.Disabled, QPalette.ColorRole.Window, window_c)
        if button is not None:
            pal.setColor(
                QPalette.ColorGroup.Disabled, QPalette.ColorRole.Button,
                _qcolor(button))
        if base is not None:
            pal.setColor(
                QPalette.ColorGroup.Disabled, QPalette.ColorRole.Base,
                _qcolor(base))
    widget.setPalette(pal)
    widget.setAutoFillBackground(True)


def _document_token(window):
    """The host's existing internal document token, or ``None``.

    ``_warm_document_id`` is reminted on document chrome reset. It
    distinguishes reopened A from the previous A even when the path
    repeats. Missing or non-string tokens are absent: the host has
    no epoch identity and freshness stays path + generation.
    """
    if window is None:
        return None
    token = getattr(window, '_warm_document_id', None)
    if isinstance(token, str) and token:
        return token
    return None


def _stamp_basis_token(window, token) -> None:
    try:
        setattr(window, _BASIS_TOKEN_ATTR, token)
    except (AttributeError, TypeError):
        pass


def _bind_seen_token(window, token) -> None:
    if token is None:
        return
    try:
        setattr(window, _SEEN_TOKEN_ATTR, token)
    except (AttributeError, TypeError):
        pass


def _drop_stale_basis(window) -> None:
    try:
        setattr(window, BASIS_ATTR, None)
        setattr(window, _BASIS_TOKEN_ATTR, None)
    except (AttributeError, TypeError):
        return


def _sync_generation_epoch(window, generation: int) -> int:
    """Bump the check generation when the document token changes.

    The rebuild panel captures :func:`check_generation` at schedule
    and accepts only when that value is still current. Binding the
    existing ``_warm_document_id`` here means A→B→A remints the token
    and a queued A worker's captured generation no longer matches,
    even if this panel never read B and the document_changed slot
    has not rechecked yet. This is not a missing-generation path:
    Run / schedule / fail / cancel still bump as before.
    """
    current = _document_token(window)
    if current is None:
        return generation
    seen = getattr(window, _SEEN_TOKEN_ATTR, _UNSET)
    if seen is _UNSET:
        _bind_seen_token(window, current)
        return generation
    if seen == current:
        return generation
    generation = generation + 1
    try:
        setattr(window, GENERATION_ATTR, generation)
    except (AttributeError, TypeError):
        pass
    _bind_seen_token(window, current)
    _drop_stale_basis(window)
    return generation


def _basis_token_matches(window) -> bool:
    """True when the stamped basis token is still this document.

    A missing stamp or a host without a token is conservative path
    identity: do not invent an epoch. Both present and unequal means
    this is a different sitting of the same path.
    """
    stored = getattr(window, _BASIS_TOKEN_ATTR, None)
    current = _document_token(window)
    if stored is None or current is None:
        return True
    return stored == current


#: Window attribute holding the positive check signal. ``None`` (or a
#: missing basis on a host that has been through the rebuild pipeline)
#: means no fresh successful drawing for the current document.
BASIS_ATTR = '_drawing_check_basis'


class CheckBasis(NamedTuple):
    """A fresh, successful drawing build, and the document it is for."""

    drawing: object
    path: object


def mark_check_basis(window, drawing, path, generation=None) -> None:
    """Record a fresh successful build as the only thing ``check`` may use.

    Called on the GUI thread when an accepted rebuild generation
    rendered successfully. ``generation`` is the check generation the
    worker captured when it was scheduled; when it is not
    :func:`check_generation` the result is stale (a Run or another
    invalidation came after it) and nothing is set. ``drawing`` or
    ``path`` of ``None`` is not a success and invalidates instead.
    """
    if window is None:
        return
    if generation is not None and generation != check_generation(window):
        return
    if drawing is None or path is None:
        invalidate_check_basis(window)
        return
    token = _document_token(window)
    setattr(window, BASIS_ATTR, CheckBasis(drawing, path))
    _stamp_basis_token(window, token)
    _bind_seen_token(window, token)
    refresh_after_rebuild(window)


def invalidate_check_basis(window, *, refresh: bool = True) -> None:
    """No fresh successful drawing: a failed, cancelled, superseded or
    crashed build or run, or a build still in flight. The panel shows
    :data:`UNAVAILABLE_STATE` until :func:`mark_check_basis` runs."""
    if window is None:
        return
    try:
        setattr(window, BASIS_ATTR, None)
        setattr(window, _BASIS_TOKEN_ATTR, None)
        setattr(window, GENERATION_ATTR, check_generation(window) + 1)
        _bind_seen_token(window, _document_token(window))
    except (AttributeError, TypeError):
        return
    if refresh:
        refresh_after_rebuild(window)


#: Window attribute: monotonically increasing check generation. Every
#: invalidation (each Run, each scheduled build, each failure) bumps it.
#: A preview worker captures it when scheduled; a result whose captured
#: generation is not current never sets :data:`BASIS_ATTR`.
GENERATION_ATTR = '_drawing_check_generation'


def check_generation(window) -> int:
    """The current check generation (0 before any invalidation).

    Also bound to the host's ``_warm_document_id`` when that token
    exists: a remint is an epoch change, so the integer the rebuild
    panel captured is no longer current.
    """
    value = getattr(window, GENERATION_ATTR, 0)
    generation = value if isinstance(value, int) else 0
    if window is None:
        return generation
    return _sync_generation_epoch(window, generation)


def _basis_drawing(window, current):
    """The drawing from a fresh successful build of the open document."""
    basis = getattr(window, BASIS_ATTR, None)
    if not isinstance(basis, CheckBasis):
        return None
    if not _paths_match(basis.path, current):
        return None
    if not _basis_token_matches(window):
        return None
    preview = getattr(getattr(window, '_viewport', None), 'drawing_preview', None)
    result = getattr(preview, 'result', None) if preview is not None else None
    if result is None and preview is not None:
        result = getattr(preview, '_result', None)
    if result is not None and getattr(result, 'ok', True) is False:
        return None
    return basis.drawing


def drawing_from_window(window):
    """The live ``Drawing`` for the current document, or ``None``.

    A host that has been through the rebuild pipeline (it carries
    :data:`BASIS_ATTR`) is checked only on a positive signal: the
    latest accepted build of *this* document succeeded and nothing has
    failed, been cancelled, superseded or crashed since. Every other
    outcome leaves no basis, so the answer is ``None`` (check
    unavailable), never the last-good sheet.

    A plain host with no basis attribute keeps the duck-typed rules:
    ``None`` when the latest run failed, when a preview result failed
    or has no drawing, and when a retained preview or held drawing is
    bound to another document, or to any path while the open document
    has none.
    """
    if window is None:
        return None
    if _latest_run_failed(window):
        return None
    if getattr(window, '_run_in_progress', False) is True:
        # The model phase of a Run: nothing on screen is this Run's.
        return None
    current = _document_path(window)
    if hasattr(window, BASIS_ATTR):
        return _basis_drawing(window, current)
    preview = getattr(getattr(window, '_viewport', None), 'drawing_preview', None)
    result = getattr(preview, 'result', None) if preview is not None else None
    if result is None and preview is not None:
        result = getattr(preview, '_result', None)
    if result is not None and getattr(result, 'ok', True) is False:
        return None
    drawing = getattr(result, 'drawing', None) if result is not None else None
    preview_path = getattr(preview, '_path', None) if preview is not None else None
    if preview is not None and not _owned_by_current(preview_path, current):
        return None
    if drawing is not None:
        return drawing
    if result is not None:
        return None
    held = getattr(window, '_drawing', None)
    held_path = getattr(held, 'source_path', None) if held is not None else None
    if held is not None and not _owned_by_current(held_path, current):
        return None
    return held


def source_from_window(window) -> str | None:
    """Editor buffer, or ``None``."""
    if window is None:
        return None
    editor = getattr(window, '_editor', None)
    text = getattr(editor, 'text', None)
    if not callable(text):
        return None
    source = text()
    return source if isinstance(source, str) else None


def check_drawing_enabled(window) -> bool:
    """True when the open document is a ``.kendraw``."""
    from kenforma.ui.drawing_context import CONTEXT_DRAWING, ui_context
    return ui_context(window) == CONTEXT_DRAWING


def update_check_drawing_enabled(window) -> None:
    """Enable the action and panel only in a drawing document.

    Rechecks so a document switch cannot keep another file's findings
    or last-good preview as a clean result for this one.
    """
    enabled = check_drawing_enabled(window)
    action = getattr(window, '_check_drawing_action', None)
    if action is not None:
        action.setEnabled(enabled)
        action.setToolTip(
            'List coverage, balloon, title-block, and placeholder findings'
            if enabled else
            'Open a .kendraw drawing to check it'
        )
    panel = getattr(window, '_drawing_check_panel', None)
    if panel is not None and hasattr(panel, 'setEnabled'):
        panel.setEnabled(enabled)
    if panel is not None and hasattr(panel, 'recheck'):
        panel.recheck()


def open_drawing_check(window) -> None:
    """Drawing ▸ Check Drawing. Raise the dock and run ``check``."""
    if not check_drawing_enabled(window):
        return
    dock = getattr(window, '_drawing_check_dock', None)
    panel = getattr(window, '_drawing_check_panel', None)
    if dock is not None:
        dock.setVisible(True)
        dock.raise_()
    if panel is not None:
        panel.recheck()


def refresh_after_rebuild(window) -> None:
    """Re-run after a drawing rebuild or a failed run. No-op with no panel."""
    panel = getattr(window, '_drawing_check_panel', None)
    if panel is None:
        return
    panel.recheck()


class DrawingCheckPanel(QWidget if _QT else object):
    """List of drawing-check rows, with Re-check."""

    def __init__(self, parent=None):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        qt_parent = parent if isinstance(parent, QWidget) else None
        super().__init__(qt_parent)
        self._host = parent
        self._rows: list[CheckRow] = []
        self._findings: list = []
        self._checked = False
        self._observing_document = False
        self._refreshing_theme = False
        self._chrome_ready = False
        self._live_paint: dict[str, str] | None = None
        self.setObjectName('drawing-check-panel')
        self.setWindowTitle(PANEL_TITLE)
        self._build()
        self._observe_document_changes()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        self._recheck = QPushButton(RECHECK_LABEL, self)
        self._recheck.setObjectName('drawing-check-recheck')
        self._recheck.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._recheck.setAutoDefault(False)
        self._recheck.setDefault(False)
        self._recheck.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self._recheck.clicked.connect(self.recheck)
        layout.addWidget(self._recheck)

        self._empty = QLabel(EMPTY_STATE, self)
        self._empty.setObjectName('drawing-check-empty')
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        layout.addWidget(self._empty)

        self._list = QListWidget(self)
        self._list.setObjectName('drawing-check-list')
        self._list.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._list.setFrameShape(QFrame.Shape.NoFrame)
        self._list.setSelectionMode(
            QListWidget.SelectionMode.SingleSelection)
        self._list.itemClicked.connect(self._on_item)
        self._list.itemActivated.connect(self._on_item)
        self._list.hide()
        layout.addWidget(self._list, 1)
        QWidget.setTabOrder(self._recheck, self._list)
        self._chrome_ready = True
        self._apply_live_chrome()
        self.set_unavailable()

    def changeEvent(self, event) -> None:
        """Refresh local QSS when the application stylesheet changes.

        ``set_current_theme`` restyles ``QApplication``; that posts
        ``StyleChange`` to open widgets. DrawingCheckPanel is not in
        ``theme.py``'s ``apply_theme`` dispatch, so this is the live
        follow-up. Setting local QSS posts another ``StyleChange``:
        ``_refreshing_theme`` plus an identity check stop recursion.
        """
        from kenforma.ui.qt_alive import qt_alive

        if not qt_alive(self):
            return
        try:
            super().changeEvent(event)
        except RuntimeError:
            return
        if event is None:
            return
        try:
            kind = event.type()
        except RuntimeError:
            return
        if kind != QEvent.Type.StyleChange:
            return
        if not getattr(self, '_chrome_ready', False):
            return
        self._apply_live_chrome()

    def _apply_live_chrome(self) -> None:
        """Restyle in place. No rebuild, recheck, or signal reconnect."""
        if getattr(self, '_refreshing_theme', False):
            return
        from kenforma.ui.qt_alive import qt_alive
        if not qt_alive(self):
            return
        try:
            from PyQt6.QtWidgets import QApplication
            if QApplication.instance() is None:
                return
        except Exception:
            return
        try:
            paint = _chrome_paint()
            sheet = _panel_stylesheet(paint)
        except Exception:
            return
        if (sheet == self.styleSheet()
                and getattr(self, '_live_paint', None) == paint):
            return
        self._refreshing_theme = True
        try:
            self.setStyleSheet(sheet)
            self._live_paint = paint
            self._apply_live_palettes(paint)
        except RuntimeError:
            return
        finally:
            self._refreshing_theme = False

    def _apply_live_palettes(self, paint) -> None:
        from kenforma.ui.qt_alive import qt_alive

        _fill_widget_palette(
            self,
            window=paint['window'],
            window_text=paint['text'],
            disabled_text=paint['disabled_fg'],
        )
        empty = getattr(self, '_empty', None)
        if qt_alive(empty):
            _fill_widget_palette(
                empty,
                window=paint['window'],
                window_text=paint['empty'],
                disabled_text=paint['disabled_fg'],
            )
        listing = getattr(self, '_list', None)
        if qt_alive(listing):
            _fill_widget_palette(
                listing,
                window=paint['surface'],
                window_text=paint['text'],
                base=paint['surface'],
                text=paint['text'],
                highlight=paint['selected_bg'],
                highlighted_text=paint['selected_fg'],
                disabled_text=paint['disabled_fg'],
            )
        button = getattr(self, '_recheck', None)
        if qt_alive(button):
            _fill_widget_palette(
                button,
                window=paint['button_bg'],
                window_text=paint['button_fg'],
                button=paint['button_bg'],
                button_text=paint['button_fg'],
                disabled_text=paint['disabled_fg'],
            )

    def _observe_document_changes(self) -> None:
        """Invalidate on the host's existing ``document_changed``.

        Idempotent and safe on fake hosts: no signal is a no-op, not
        a crash. UniqueConnection plus a flag so construction cannot
        stack two slots. The receiver is this QWidget, so Qt drops
        the connection when the panel is destroyed.
        """
        if self._observing_document:
            return
        host = self._host
        signal = getattr(host, 'document_changed', None)
        connect = getattr(signal, 'connect', None)
        if not callable(connect):
            return
        slot = self._on_host_document_changed
        try:
            connect(slot, Qt.ConnectionType.UniqueConnection)
        except TypeError:
            try:
                connect(slot)
            except (TypeError, RuntimeError, AttributeError, ValueError):
                return
        except (RuntimeError, AttributeError, ValueError):
            return
        self._observing_document = True

    def _on_host_document_changed(self, path=None) -> None:
        """A document transition, including returning to the same path."""
        window = self._host or self.window()
        invalidate_check_basis(window)

    def rows(self) -> list[CheckRow]:
        return list(self._rows)

    def set_rows(self, rows) -> None:
        """Paint ``rows``. An empty list is a successful empty check."""
        self._checked = True
        self._rows = list(rows or ())
        self._list.clear()
        empty = not self._rows
        self._empty.setVisible(empty)
        self._empty.setText(EMPTY_STATE)
        self._list.setVisible(not empty)
        if empty:
            return
        for row in self._rows:
            text = row.kind_label
            if row.detail:
                text = f'{row.kind_label} — {row.detail}'
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, row)
            if row.source_span is None:
                item.setToolTip('No source location on the sheet')
            else:
                line = getattr(row.source_span, 'start_line', None)
                item.setToolTip(
                    f'Go to line {line}' if line else 'Go to source')
            self._list.addItem(item)

    def set_unavailable(self) -> None:
        """No valid drawing for the current document — not a clean check."""
        self._checked = False
        self._rows = []
        self._findings = []
        self._list.clear()
        self._list.hide()
        self._empty.setText(UNAVAILABLE_STATE)
        self._empty.setVisible(True)

    def recheck(self) -> None:
        """Run ``check`` on the host's drawing and repaint.

        A host with no drawing that matches the current document is
        :data:`UNAVAILABLE_STATE`, not :data:`EMPTY_STATE`.
        """
        window = self._host or self.window()
        drawing = drawing_from_window(window)
        if drawing is None:
            self.set_unavailable()
            return
        from kenforma.drawing.commands import check
        source = source_from_window(window)
        findings = list(check(drawing))
        self._findings = findings
        self.set_rows(rows_with_spans(findings, source, drawing))

    def activate_row(self, index: int) -> None:
        """Jump to ``rows()[index]`` when that row has a span."""
        if not self._checked:
            return
        if index < 0 or index >= len(self._rows):
            return
        self._jump(self._rows[index])

    def _on_item(self, item) -> None:
        if item is None or not self._checked:
            return
        row = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(row, CheckRow):
            self._jump(row)

    def _jump(self, row: CheckRow) -> None:
        if not self._checked:
            return
        span = row.source_span
        if span is None:
            return
        line = getattr(span, 'start_line', None)
        if not isinstance(line, int):
            return
        window = self._host or self.window()
        editor = getattr(window, '_editor', None)
        go = getattr(editor, 'go_to_line', None)
        if callable(go):
            go(line)


__all__ = (
    'BASIS_ATTR',
    'CheckBasis',
    'CheckRow',
    'DrawingCheckPanel',
    'EMPTY_STATE',
    'KIND_LABELS',
    'PANEL_TITLE',
    'RECHECK_LABEL',
    'UNAVAILABLE_STATE',
    'check_drawing_enabled',
    'check_rows',
    'GENERATION_ATTR',
    'check_generation',
    'drawing_from_window',
    'invalidate_check_basis',
    'mark_check_basis',
    'open_drawing_check',
    'refresh_after_rebuild',
    'rows_with_spans',
    'source_from_window',
    'update_check_drawing_enabled',
)
