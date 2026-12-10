"""
kenforma.ui.suggest_dimensions_panel
====================================
SuggestDimensionsPanel — the D4 "Suggest dimensions" deliverable:
Andrew opens a ``.kendraw``, clicks a button, and gets a complete
dimensioning scheme he can review and accept block by block.

Layout
------
┌──────────────────────────────────────────────────────────┐
│ Suggest dimensions · bracket.kendraw · 9 suggestions     │ ← header
│ [Suggest dimensions]                                     │ ← controls
│ [Copy all]  [Insert all]                                 │
├──────────────────────────────────────────────────────────┤
│  imports · kenforma.drawing.annotation                   │ ← per-block
│  diametral · Cut1.wall                                   │   list
│  linear · Boss1.side_0 → Boss1.side_2                    │
│  note [info] · side faces are not named                  │
├──────────────────────────────────────────────────────────┤
│ # Auto-dim suggestions for bracket.kendraw               │ ← full text,
│ # 1 diametral, 5 linear, 3 baseline + 2 notes            │   read-only
│ ...                                                      │
└──────────────────────────────────────────────────────────┘

Interactions
------------
- **Suggest dimensions** runs the pipeline in a worker thread, so the
  window stays live on a part that takes a few seconds.
- **Double-click a row**, or press Enter, or right click → Insert,
  writes that one block into the ``.kendraw`` after the last
  ``d.annotate`` and before ``d.export``. A held Enter inserts
  once. Notes and the header are listed but not insertable —
  they are commentary, not code.
- **Insert all** writes the imports block (merged into the file's
  annotation import) plus every suggestion, stacked as one block
  at that same point. **Copy all** puts the whole output on the
  clipboard.
- Progress and failures go to the status bar and the
  error panel. No modal dialogs.

All pipeline work — running it, gating it, splitting the output into
blocks — lives in ``kenforma.ui.autodim_controller`` with no Qt import,
so it is tested headlessly.

Signals
-------
insert_requested(str)  Text to write at the drawing's natural insert
                       point (after the last ``d.annotate``, before
                       ``d.export``). The window places it.
status_message(str)    Progress / informational text for the status bar.
error_message(str)     A failure, for the status bar and error panel.
run_started()          A run began.
run_finished(object)   An AutodimResult arrived.
"""

from __future__ import annotations

import html
import os
import re
from pathlib import Path
from typing import Optional

try:
    from PyQt6.QtWidgets import (
        QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QCheckBox,
        QListWidget, QListWidgetItem, QPlainTextEdit, QMenu, QApplication,
        QAbstractItemView, QSizePolicy, QStyle, QToolTip,
    )
    from PyQt6.QtCore import QDir, QEvent, Qt, QThread, QTimer, pyqtSignal
    from PyQt6.QtGui import QBrush, QColor, QFont, QFontMetrics, QFontMetricsF
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False

from kenforma.ui.autodim_controller import (
    BLOCK_IMPORTS, BLOCK_NOTE, KENDRAW_SUFFIX, AutodimResult, run_autodim,
)
from kenforma.ui._tip_fit import (  # noqa: F401 - re-exported for tests
    _break_wide_token, _keep_tip_on_screen, _pack_tip_line, _tip_budget,
    _tooltip_h_margins, _wrap_wide_tokens,
)
from kenforma.ui.tooltip_text import plain_tooltip


# ── Catppuccin Mocha palette (matches the other panels) ───────────────────────
_BG      = '#11111b'
_SURFACE = '#1e1e2e'
_MANTLE  = '#181825'
_OVERLAY = '#313244'
_TEXT    = '#cdd6f4'
_SUBTEXT = '#6c7086'
_YELLOW  = '#f9e2af'
_BLUE    = '#89b4fa'

#: Remembers the "Re-run after insert" checkbox.
RERUN_SETTING = 'autodimRerunAfterInsert'

#: Milliseconds an insert waits before the re-run starts. The editor's
#: own auto-run uses 500 for the same reason and it should stay the same
#: number: inserting every block one row at a time is a burst, and a
#: re-run per row would queue five runs of a pipeline that takes seconds.
RERUN_DEBOUNCE_MS = 500

_BLOCK_COLOR = {
    BLOCK_IMPORTS: _BLUE,
    BLOCK_NOTE:    _YELLOW,
}


class _AutodimWorker(QThread if _QT else object):
    """Runs the pipeline off the GUI thread.

    One shot, one signal, no shared state beyond the constructor
    arguments. The author's ``.kendraw`` is executed once per click.
    """

    if _QT:
        result_ready = pyqtSignal(object)      # AutodimResult

    def __init__(self, kendraw_path: str, parent=None):
        super().__init__(parent)
        self._path = kendraw_path

    def run(self):                             # pragma: no cover - thread body
        """The pipeline, and every way out of it as a result.

        **An exception escaping here aborts the process.** PyQt calls
        ``qFatal`` on an unhandled Python exception in a thread body, so
        a pipeline that raises does not fail the run — it takes the
        application down with it, and under pytest it takes the worker
        process down without a test failure to explain why. Measured:
        exit code 134, SIGABRT, from a one-line stub that raises.

        So every exit is a result. ``run_autodim`` already returns
        ``ok=False`` for the failures it knows about; this covers the
        ones it does not, and the panel's existing failure path — header
        says failed, the message reaches the user, ``run_finished``
        fires — handles both the same way.

        Deliberately broad: this is a top-level thread body, and the
        alternative to catching everything is aborting on everything.
        """
        try:
            result = run_autodim(self._path)
        except BaseException as exc:               # noqa: BLE001
            result = AutodimResult(
                ok=False,
                error=f'{type(exc).__name__}: {exc}',
            )
        self.result_ready.emit(result)


#: Panel text sizes are written for the shipped 13 px chrome.
_CHROME_PX = 13
_FONT_PX_RE = re.compile(r'font-size:\s*(\d+)px')
#: Unelided header is ``{prefix}{name}{suffix}``; only ``name`` is cut.
_HEADER_PREFIX = 'Suggest dimensions · '


def _scaled_sheet(sheet: str, chrome_px: int) -> str:
    """``sheet`` with every ``font-size: Npx`` scaled with the chrome.

    ``max(N, round(chrome * N / 13))``: unchanged at the shipped 13 px,
    never smaller (the l39_84 chrome rule).
    """
    def scale(match):
        base = int(match.group(1))
        px = max(base, round(chrome_px * base / _CHROME_PX))
        return f'font-size: {px}px'
    return _FONT_PX_RE.sub(scale, sheet)


_KENDRAW_EXT = '.kendraw'


def _split_header_text(full: str) -> Optional[tuple]:
    """``(prefix, name, suffix)`` for a file-header; ``None`` for empty-state."""
    if not full.startswith(_HEADER_PREFIX):
        return None
    rest = full[len(_HEADER_PREFIX):]
    name, sep, status = rest.rpartition(' · ')
    if sep:
        # An empty name still keeps the suffix (F6). A missing
        # separator is the empty-state sentence, not a file name.
        return _HEADER_PREFIX, name, f' · {status}'
    return None


def _stem_first_name(name: str, metrics, budget: int) -> str:
    """The file name for ``budget``, stem first (L39 #257, #4258 UXC F1).

    The whole name if it fits; else the stem alone (``.kendraw`` dropped
    whole); else the stem right-elided. A name with no stem right-elides.
    More budget never shows fewer leading letters, and ``.kendraw`` only
    comes back once the whole stem is shown, so there is no width where
    growing the dock swaps a long stem for a middle-elided one or a cut
    extension like ``bracket.k…``.
    """
    if budget <= 0:
        return ''
    if metrics.horizontalAdvance(name) <= budget:
        return name
    ext = _KENDRAW_EXT if name.endswith(_KENDRAW_EXT) else ''
    stem = name[:-len(ext)] if ext else ''
    if not stem:
        return metrics.elidedText(name, Qt.TextElideMode.ElideRight, budget)
    if metrics.horizontalAdvance(stem) <= budget:
        return stem
    return metrics.elidedText(stem, Qt.TextElideMode.ElideRight, budget)


def _compose_header(prefix: str, name: str, suffix: str) -> str:
    """Join header parts; skip an empty name so we do not leave `` ·  · ``."""
    if name:
        return f'{prefix}{name}{suffix}'
    if suffix.startswith(' · '):
        return f'{prefix}{suffix[3:]}'
    return f'{prefix}{suffix}'


def _native_separators(text: str) -> str:
    """``text`` with this platform's path separators."""
    if not text:
        return text
    if _QT:
        return QDir.toNativeSeparators(text)
    return text.replace('/', os.sep).replace('\\', os.sep)


def _folder_for_header_tip(path: Path) -> Optional[str]:
    """Parent directory for the header tooltip, or None if untitled.

    Home is collapsed to ``~``. Native separators. A name-only /
    untitled path has no folder, so the tooltip stays one line (no
    ``None`` and no empty second line).
    """
    if path is None or not path.name:
        return None
    parent = path.parent
    if parent is None or parent == Path('.') or parent == Path(''):
        return None
    if not parent.parts:
        return None
    try:
        home = Path.home()
    except (OSError, RuntimeError):
        home = None
    shown = _home_collapsed_folder(parent, home)
    if shown is None:
        shown = _native_separators(str(parent))
    if shown in ('.', '', 'None'):
        return None
    return shown


def _home_collapsed_folder(parent: Path, home: Optional[Path]) -> Optional[str]:
    """``~`` / ``~/rest`` when ``parent`` is under ``home``, else None.

    On Windows the prefix compare is case-insensitive (``os.path.normcase``).
    """
    if home is None:
        return None
    parent_s = _native_separators(str(parent))
    home_s = _native_separators(str(home)).rstrip('/\\')
    if not home_s:
        return None
    if os.name == 'nt':
        p_cmp = os.path.normcase(parent_s)
        h_cmp = os.path.normcase(home_s)
        sep_cmp = os.path.normcase(os.sep)
        if p_cmp == h_cmp:
            return '~'
        if p_cmp.startswith(h_cmp + sep_cmp):
            rest = parent_s[len(home_s):].lstrip('/\\')
            return '~' if not rest else '~' + os.sep + rest
        return None
    try:
        rel = parent.relative_to(home)
    except ValueError:
        return None
    if str(rel) == '.':
        return '~'
    return '~' + os.sep + _native_separators(str(rel))


def _header_tip_text(path: Optional[Path], status: str) -> Optional[str]:
    """Two-line tooltip for a loaded drawing, or None when there is no name.

    Line 1 is the same tokens as the header (basename + status). Line 2
    is the folder. Untitled / name-only paths keep line 1 only.
    """
    if path is None or not path.name:
        return None
    line1 = _compose_header(_HEADER_PREFIX, path.name, f' · {status}')
    folder = _folder_for_header_tip(path)
    if not folder:
        return line1
    return f'{line1}\n{folder}'


def _fit_folder_to_width(folder: str, metrics, width: int) -> str:
    """Middle-elide ``folder`` to ``width``; unelided when ``width`` <= 0.

    Root and leaf stay visible (``~/a/…/leaf``). Uses
    ``elidedText(..., ElideMiddle)`` when even that shape is too wide.
    A non-positive width is the no-screen guard and returns ``folder``.
    """
    if not folder or width <= 0:
        return folder
    if not _QT or metrics.horizontalAdvance(folder) <= width:
        return folder
    sep = os.sep
    parts = folder.split(sep)
    leaf = parts[-1]
    ellipsis = '…'
    glue = sep + ellipsis + sep + leaf if len(parts) > 1 else ellipsis
    glue_w = metrics.horizontalAdvance(glue)
    if glue_w >= width or not leaf:
        return metrics.elidedText(
            folder, Qt.TextElideMode.ElideMiddle, width)
    prefix = folder[:-len(leaf)].rstrip('/\\') if leaf else folder
    prefix_budget = width - glue_w
    shown_prefix = prefix
    if metrics.horizontalAdvance(prefix) > prefix_budget:
        shown_prefix = metrics.elidedText(
            prefix, Qt.TextElideMode.ElideRight, prefix_budget)
        if shown_prefix.endswith(ellipsis):
            shown_prefix = shown_prefix[:-1].rstrip('/\\')
    result = shown_prefix + glue
    if (not shown_prefix
            or metrics.horizontalAdvance(result) > width):
        return metrics.elidedText(
            folder, Qt.TextElideMode.ElideMiddle, width)
    return result


def _header_tip_budget(header) -> int:
    """Pixel budget for the header tip, or 0 to leave it unpacked.

    The shared ``_tip_budget`` (0.9 of the header's screen, minus tooltip
    margins); no header returns 0.
    """
    if not _QT or header is None:
        return 0
    return _tip_budget(header)


def _display_header_tip(tip: str, metrics, width: int) -> str:
    """Middle-elide the folder (line 2) to ``width``; line 1 is untouched.

    Line 1 gets its U+200B points in ``_header_tip_markup``, after the
    U+00A0 binds, so a bound run is measured as it paints (#4304 FUs).
    """
    if not tip or width <= 0:
        return tip
    line1, nl, folder = tip.partition('\n')
    if not nl:
        return tip
    fitted = _fit_folder_to_width(folder, metrics, width) or folder
    return f'{line1}\n{fitted}'


_TIP_P = 'margin-top:0px;margin-bottom:0px'

#: Count + noun on line 1; U+00A0 so wrap cannot orphan the noun.
_COUNT_NOUN = re.compile(r'(\d+) (suggestion(?:s)?)')


def _bind_tip_line1(line1: str) -> str:
    """U+00A0 before each ' · ' dot and inside the last segment's count + noun.

    The dot trails the segment before it, so a wrapped line never starts
    with '·'. The count join touches only the last segment (the status),
    never a file name that contains '<n> suggestion'.
    """
    head, sep, last = line1.rpartition(' · ')
    last = _COUNT_NOUN.sub('\\1\xa0\\2', last)
    return (head + sep + last).replace(' · ', '\xa0· ')


def _header_tip_markup(tip: str, metrics=None, width: int = 0) -> str:
    """``tip`` as escaped rich text whose folder line Qt never breaks.

    A ``<qt>`` tooltip turns on QTipLabel word wrap at QLabel's
    golden-ratio width (about 240 px at 13 px), which broke the fitted
    folder into 3-5 pieces. The folder (line 2, already fitted to the
    screen budget) goes in a ``white-space:pre`` paragraph, so the
    label is at least that wide. Line 1 goes through ``_bind_tip_line1``
    (U+00A0 before each dot and inside the status count + noun). With no
    budget (``metrics`` None or ``width`` <= 0) a folder-less tip is
    ``plain_tooltip`` of its bound line 1, and a with-folder line 1 is a
    plain paragraph that may wrap at its spaces. With a budget, with or
    without a folder (#4304 UXC FU-1), the command
    name is bound ('Suggest\xa0dimensions'), over-wide runs of the
    already-bound line are given ``_break_wide_token`` points (so a
    name that fitted unbound cannot overflow once ``'\\xa0·'`` is
    attached), then the line is packed to ``width`` by
    ``_pack_tip_line`` and set ``white-space:pre``, so the tip is as
    wide as its widest row (up to the budget) instead of QLabel's
    narrow golden-ratio width (#4303 UI/UXC LOW; #4304 r1).
    """
    budgeted = metrics is not None and width > 0
    if not tip or ('\n' not in tip and not budgeted):
        return plain_tooltip(_bind_tip_line1(tip) if tip else tip)
    line1, nl, folder = tip.partition('\n')
    if not budgeted:
        line1, folder = (html.escape(part, quote=False)
                         for part in (line1, folder))
        return (f'<qt><p style="{_TIP_P}">{_bind_tip_line1(line1)}</p>'
                f'<p style="{_TIP_P};white-space:pre">{folder}</p></qt>')
    line = _bind_tip_line1(line1)
    cmd = _HEADER_PREFIX.split(' · ')[0]
    if line.startswith(cmd):  # 'Suggest dimensions' never splits
        line = cmd.replace(' ', '\xa0') + line[len(cmd):]
    # Bind first, then wrap: name.kendraw can fit the budget while
    # name.kendraw + U+00A0 + '·' does not (#4304 r1 folder-less; #4304
    # UXC FU-1 with-folder: 731 px on a 720 budget). Same QToolTip
    # metrics the pack uses (the font QTipLabel paints). The with-folder
    # line 1 is packed too: as a plain paragraph Qt picked its own wrap
    # width (DejaVu Math N*80 at 26/144/533 painted 511 on 479).
    line = _wrap_wide_tokens(line, metrics, width)
    rows = _pack_tip_line(line, metrics, width)
    body = '<br>'.join(html.escape(r, quote=False) for r in rows)
    out = f'<qt><p style="{_TIP_P};white-space:pre">{body}</p>'
    if nl:
        out += (f'<p style="{_TIP_P};white-space:pre">'
                f'{html.escape(folder, quote=False)}</p>')
    return out + '</qt>'


def _elided_header_text(full: str, metrics, width: int, *,
                        parts: Optional[tuple] = None) -> str:
    """The header text for ``width``: a pure function of (text, font
    metrics, width).

    The empty-state sentence (``parts`` is None) is shown whole if it
    fits, else right-elided as a whole. A file header
    ``prefix + name + suffix`` (``suffix`` = `` · 1 suggestion``) takes
    the first of these that fits (L39 #257, one stem-first policy):

    1. the composed full text (an empty name has no `` ·  · ``); the
       prefix is shown only here, with the whole name;
    2. when ``suffix_w <= width``, name + suffix with no prefix, the name
       from ``_stem_first_name(name, width - suffix_w)``; an empty name
       drops its separator too;
    3. the suffix alone (`` · `` stripped), else right-elided.

    What is shown never shrinks as ``width`` grows: the summary first,
    then more leading letters of the stem, the whole stem, ``.kendraw``,
    and the prefix last. Re-growing to a width gives exactly what a
    fresh open there gives. ``parts`` is ``(prefix, name, suffix)`` when
    the caller has them (an empty name is not in ``full``).
    """
    if width <= 0:
        return full
    if parts is None:
        parts = _split_header_text(full)
    if parts is None:
        if metrics.horizontalAdvance(full) <= width:
            return full
        return metrics.elidedText(full, Qt.TextElideMode.ElideRight, width)
    prefix, name, suffix = parts
    # Skip an empty name even when the raw ' ·  · ' string would fit.
    composed = _compose_header(prefix, name, suffix)
    if metrics.horizontalAdvance(composed) <= width:
        return composed

    def fits(text: str) -> bool:
        return metrics.horizontalAdvance(text) <= width

    suffix_w = metrics.horizontalAdvance(suffix)
    if suffix_w <= width:
        shown_name = _stem_first_name(name, metrics, width - suffix_w)
        # An empty name drops the separator too (no leading ' · ').
        shown = _compose_header('', shown_name, suffix)
        if fits(shown):
            return shown
    # The summary is the last part left: whole if it fits, else
    # right-elided (#4172 FU-1).
    summary = _compose_header('', '', suffix)
    if not summary or fits(summary):
        return summary
    return metrics.elidedText(summary, Qt.TextElideMode.ElideRight, width)


class SuggestDimensionsPanel(QWidget if _QT else object):
    """Panel offering auto-dim suggestions for the open ``.kendraw``."""

    if _QT:
        insert_requested = pyqtSignal(str)
        #: An insert landed and the panel wants the suggestions refreshed.
        #:
        #: The panel asks rather than re-running itself, and that is the
        #: whole design of this feature. ``run_autodim`` reads the
        #: ``.kendraw`` **off disk**; an insert only changes the editor's
        #: buffer. A panel that called its own ``run()`` here would
        #: re-run the unchanged file and hand back the same suggestions,
        #: including the one just inserted — the feature looking broken
        #: in exactly the way that is hardest to notice. Only the window
        #: owns the document, so only the window can get the buffer onto
        #: disk first.
        rerun_requested  = pyqtSignal()
        status_message   = pyqtSignal(str)
        error_message    = pyqtSignal(str)
        run_started      = pyqtSignal()
        run_finished     = pyqtSignal(object)

    def __init__(self, parent=None):
        if not _QT:                            # pragma: no cover
            raise ImportError("PyQt6 required")
        super().__init__(parent)
        self._path: Optional[Path] = None
        self._result = None
        self._worker: Optional[_AutodimWorker] = None
        from kenforma.ui.settings import app_settings
        self._settings = app_settings()

        # The insert → re-run debounce. Single-shot and restarted by
        # every insert, so "Insert all" is one re-run rather than one
        # per block.
        self._rerun_timer = QTimer(self)
        self._rerun_timer.setSingleShot(True)
        self._rerun_timer.timeout.connect(self._request_rerun)
        #: (widget, 13 px base sheet) for every sheet this panel sets.
        self._styled = []
        # Resolve the chrome font (application QSS included) before the
        # first sheets are scaled: a sheet re-set while this panel is
        # being polished does not reach its already-polished children,
        # so a panel built under a 12 pt / 14 pt / 26 px QSS kept 11 px.
        self.ensurePolished()
        self._setup_ui()
        self._refresh_enabled()

    # ── UI setup ──────────────────────────────────────────────────────────────

    def _setup_ui(self):
        self.setAutoFillBackground(True)
        from PyQt6.QtGui import QPalette
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor(_BG))
        self.setPalette(pal)
        self.setMinimumWidth(320)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._header = QLabel('Suggest dimensions')
        self._header.setTextFormat(Qt.TextFormat.PlainText)
        # The shown tip stays inside the screen (#4304 FU-2).
        _keep_tip_on_screen(self._header)
        self._header_full = 'Suggest dimensions'
        self._header_tip = None
        # The header elides to whatever width it is given, so its text
        # must not drive the panel's size hint: with a Preferred policy
        # the hint followed the shown text (286-328 px at 320 by header
        # state) and an unheld dock could resize as the header changed
        # (#4174 UXC NIT). Ignored keeps the hint text-independent.
        self._header.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            self._header.sizePolicy().verticalPolicy())
        self._style(self._header, f"""
            QLabel {{
                background: {_MANTLE}; color: {_SUBTEXT};
                font-family: 'JetBrains Mono', monospace; font-size: 10px;
                padding: 4px 8px; border-bottom: 1px solid {_OVERLAY};
            }}
        """)
        root.addWidget(self._header)

        controls = QWidget()
        crow = QHBoxLayout(controls)
        crow.setContentsMargins(6, 6, 6, 3)
        crow.setSpacing(6)

        self._run_btn = QPushButton('Suggest dimensions')
        self._style(self._run_btn, self._button_style())
        self._run_btn.clicked.connect(self.run)
        crow.addWidget(self._run_btn)

        self._rerun_cb = QCheckBox('Re-run after insert')
        self._rerun_cb.setToolTip(
            'Inserting a suggestion changes the drawing, so the rest of '
            'the list is stale by one dimension. With this on, the file '
            'is saved and the suggestions are rebuilt half a second '
            'after the last insert. Off by default: the pipeline takes '
            'seconds on a real part.')
        self._rerun_cb.setChecked(
            str(self._settings.value(RERUN_SETTING, 'false')).lower()
            in ('true', '1'))
        self._rerun_cb.toggled.connect(self._on_rerun_toggled)
        self._style(self._rerun_cb,
            f'QCheckBox {{ color: {_TEXT}; font-size: 11px; }}'
            f'QCheckBox:disabled {{ color: {_SUBTEXT}; }}'
        )
        crow.addWidget(self._rerun_cb)
        crow.addStretch(1)
        root.addWidget(controls)
        self._controls_row = crow

        actions = QWidget()
        arow = QHBoxLayout(actions)
        arow.setContentsMargins(6, 0, 6, 6)
        arow.setSpacing(6)
        self._copy_btn = QPushButton('Copy all')
        self._style(self._copy_btn, self._button_style())
        self._copy_btn.clicked.connect(self.copy_all)
        arow.addWidget(self._copy_btn)
        self._insert_btn = QPushButton('Insert all')
        self._insert_btn.setToolTip(
            'Write every snippet after the last annotation and '
            'before d.export — the natural point in a .kendraw, '
            'not wherever the caret is.')
        self._style(self._insert_btn, self._button_style())
        self._insert_btn.clicked.connect(self.insert_all)
        arow.addWidget(self._insert_btn)
        arow.addStretch(1)
        root.addWidget(actions)
        self._actions_row = arow

        self._list = QListWidget()
        self._list.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection)
        self._style(self._list, f"""
            QListWidget {{
                background: {_SURFACE}; color: {_TEXT};
                font-family: 'JetBrains Mono', monospace; font-size: 11px;
                border: none; border-top: 1px solid {_OVERLAY}; outline: none;
            }}
            QListWidget::item {{ padding: 3px 6px; }}
            QListWidget::item:selected {{ background: {_OVERLAY}; }}
        """)
        self._list.setToolTip(
            'Double-click a suggestion to insert it before d.export.')
        self._list.itemDoubleClicked.connect(self._on_item_double_clicked)
        self._list.installEventFilter(self)
        self._list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._list.customContextMenuRequested.connect(self._on_context_menu)
        root.addWidget(self._list, 1)

        self._text = QPlainTextEdit()
        self._text.setReadOnly(True)
        self._style(self._text, f"""
            QPlainTextEdit {{
                background: {_BG}; color: {_TEXT};
                font-family: 'JetBrains Mono', monospace; font-size: 11px;
                border: none; border-top: 1px solid {_OVERLAY};
            }}
        """)
        root.addWidget(self._text, 2)

    def _chrome_px(self) -> int:
        return self.fontInfo().pixelSize()

    def _header_font_metrics(self):
        """Metrics at the header's scaled QSS size, not a stale ``QWidget.font()``."""
        font = QFont(self._header.font())
        px = max(10, round(self._chrome_px() * 10 / _CHROME_PX))
        font.setPixelSize(px)
        return QFontMetrics(font)

    def _style(self, widget, sheet: str) -> None:
        """Set ``sheet`` scaled with the chrome; re-scaled on a font change."""
        self._styled.append((widget, sheet))
        widget.setStyleSheet(_scaled_sheet(sheet, self._chrome_px()))

    def _sync_fonts(self) -> None:
        chrome = self._chrome_px()
        for widget, sheet in getattr(self, '_styled', ()):
            scaled = _scaled_sheet(sheet, chrome)
            if widget.styleSheet() != scaled:
                widget.setStyleSheet(scaled)
                # setStyleSheet inside a FontChange / StyleChange can
                # leave the widget's font at the old QSS size, and the
                # label then paints at that size while the elide
                # measures the new one. Re-polish so the painted font
                # is the one the sheet names.
                style = widget.style()
                style.unpolish(widget)
                style.polish(widget)
        self._reflow_rows()

    def _reflow_rows(self) -> None:
        """Stack a button row only when it does not fit side by side.

        The dock opens at its 320 px minimum; a larger chrome font makes
        "Suggest dimensions" / "Re-run after insert" wider than half of
        that, and a side-by-side row would crop them. The row stays
        horizontal whenever the buttons fit (always at the shipped
        13 px), and stacks them left-aligned otherwise.
        """
        from PyQt6.QtWidgets import QBoxLayout
        width = self.contentsRect().width()
        for row in (getattr(self, '_controls_row', None),
                    getattr(self, '_actions_row', None)):
            if row is None:
                continue
            widgets = [row.itemAt(i).widget() for i in range(row.count())]
            widgets = [w for w in widgets if w is not None]
            m = row.contentsMargins()
            need = (m.left() + m.right()
                    + sum(w.sizeHint().width() for w in widgets)
                    + row.spacing() * (len(widgets) - 1))
            stack = need > width
            direction = (QBoxLayout.Direction.TopToBottom if stack
                         else QBoxLayout.Direction.LeftToRight)
            if row.direction() == direction:
                continue
            align = (Qt.AlignmentFlag.AlignLeft if stack
                     else Qt.AlignmentFlag(0))
            for w in widgets:
                row.setAlignment(w, align)
            row.setDirection(direction)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._reflow_rows()
        self._apply_header_elide()

    def changeEvent(self, event):  # noqa: N802
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._sync_fonts()
            # header.font() can still be the previous size here; metrics
            # come from the scaled chrome size. Defer a second pass so
            # contentsRect is measured after polish.
            self._apply_header_elide()
            QTimer.singleShot(0, self._apply_header_elide)

    @staticmethod
    def _button_style() -> str:
        return f"""
            QPushButton {{
                background: {_OVERLAY}; color: {_TEXT};
                border: none; border-radius: 3px;
                padding: 4px 10px; font-size: 11px;
            }}
            QPushButton:hover:enabled {{ background: #45475a; }}
            QPushButton:disabled {{ color: {_SUBTEXT}; background: {_MANTLE}; }}
        """

    # ── Public API ────────────────────────────────────────────────────────────

    def set_kendraw_path(self, path) -> None:
        """Point the panel at the open document.

        Anything that is not a ``.kendraw`` (including None) disables the
        panel and clears the previous run — suggestions belong to the
        drawing they came from.
        """
        new_path = Path(path) if path else None
        if new_path is not None and new_path.suffix != KENDRAW_SUFFIX:
            new_path = None
        if new_path == self._path:
            return
        self.cancel_rerun()          # it belonged to the file being left
        self._path = new_path
        self.clear()

    @property
    def kendraw_path(self) -> Optional[Path]:
        return self._path

    @property
    def result(self):
        """The last ``AutodimResult``, or None."""
        return self._result

    @property
    def can_run(self) -> bool:
        return self._path is not None and not self.is_running

    @property
    def is_running(self) -> bool:
        return self._worker is not None and self._worker.isRunning()

    def clear(self) -> None:
        """Drop the previous run's suggestions."""
        self.cancel_rerun()          # nothing left to be stale against
        self._result = None
        self._list.clear()
        self._text.setPlainText('')
        self._update_header()
        self._refresh_enabled()

    def run(self) -> None:
        """Start a run. No-op when there is no ``.kendraw`` or one is
        already in flight."""
        if not self.can_run:
            return

        self._worker = _AutodimWorker(str(self._path), parent=self)
        self._worker.result_ready.connect(self._on_result)
        self._worker.finished.connect(self._on_worker_finished)
        self._refresh_enabled()
        self.status_message.emit(
            f'Suggesting dimensions for {self._path.name}…')
        self.run_started.emit()
        self._worker.start()

    def copy_all(self) -> None:
        """Put the whole formatted output on the clipboard."""
        if self._result is None or not self._result.text:
            return
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self._result.text)
        self.status_message.emit('Copied all auto-dim suggestions.')

    def insert_all(self) -> None:
        """Insert the imports block plus every suggestion into the drawing."""
        if self._result is None:
            return
        blocks = self._result.insertable_blocks
        if not blocks:
            self.status_message.emit('Nothing to insert.')
            return
        self.status_message.emit(
            f'Inserted {len(blocks)} block{"s" if len(blocks) != 1 else ""} '
            f'before d.export.'
        )
        self.insert_requested.emit('\n\n'.join(b.text for b in blocks) + '\n')
        self._schedule_rerun()

    def insert_block(self, block) -> None:
        """Insert one block into the drawing."""
        if block is None or not block.insertable:
            self.status_message.emit(
                'That row is a note, not code — nothing to insert.')
            return
        self.status_message.emit(f'Inserted: {block.label}')
        self.insert_requested.emit(block.text + '\n')
        self._schedule_rerun()

    # ── Re-running after an insert ────────────────────────────────────────────

    @property
    def rerun_after_insert(self) -> bool:
        return self._rerun_cb.isChecked()

    def set_rerun_after_insert(self, on: bool) -> None:
        self._rerun_cb.setChecked(bool(on))

    def _on_rerun_toggled(self, on: bool) -> None:
        self._settings.setValue(RERUN_SETTING, bool(on))
        if not on:
            self._rerun_timer.stop()

    def _schedule_rerun(self) -> None:
        """Start (or restart) the debounce after an insert.

        Restart rather than start: ``insert_all`` is one call but a user
        clicking rows is a burst, and one re-run per row would queue
        several runs of a pipeline that takes seconds on a real part.
        """
        if self._rerun_cb.isChecked() and self._path is not None:
            self._rerun_timer.start(RERUN_DEBOUNCE_MS)

    def cancel_rerun(self) -> None:
        """Drop a pending re-run.

        Called wherever the document under the panel changes. A timer
        that survived a path change would rebuild suggestions for the
        drawing the author has just left, and write the *new* file's
        buffer to disk to do it.
        """
        self._rerun_timer.stop()

    def _request_rerun(self) -> None:
        """Ask the window to save and re-run. See ``rerun_requested``."""
        if self._path is None or self.is_running:
            return
        self.rerun_requested.emit()

    # ── Worker plumbing ───────────────────────────────────────────────────────

    def _on_result(self, result) -> None:
        self._result = result

        if not result.ok:
            self._list.clear()
            self._text.setPlainText(result.error)
            self.error_message.emit(f'Suggest dimensions: {result.error}')
        else:
            self._text.setPlainText(result.text)
            self._populate_list(result)
            for warning in result.warnings:
                self.error_message.emit(warning)
            if not result.warnings:
                self.status_message.emit(
                    f'{self._path.name}: {result.summary()}.')
        self._update_header()
        self.run_finished.emit(result)

    def _on_worker_finished(self) -> None:
        """The thread ended. Make sure the panel says something true.

        A backstop, not the normal path: ``_on_result`` runs first for
        every run that produced one. It exists because a thread that
        ends without emitting leaves the header reading "working…"
        forever — the panel's own docstring calls being stuck there the
        thing to avoid — and because the run this window is waiting on
        must be reported as finished either way, or a caller that waits
        on ``run_finished`` waits for good.
        """
        started = self._worker is not None
        self._worker = None
        self._refresh_enabled()
        if started and self._result is None:
            self._result = AutodimResult(
                ok=False,
                error='The suggestion run ended without a result.',
            )
            self._update_header()
            self.error_message.emit(self._result.error)
            self.run_finished.emit(self._result)

    # ── Rendering ─────────────────────────────────────────────────────────────

    def _populate_list(self, result) -> None:
        self._list.clear()
        for block in result.blocks:
            item = QListWidgetItem(block.label)
            item.setData(Qt.ItemDataRole.UserRole, block)
            item.setToolTip(plain_tooltip(block.text))
            colour = _BLOCK_COLOR.get(block.kind, _TEXT)
            item.setForeground(QBrush(QColor(colour)))
            if not block.insertable:
                item.setForeground(QBrush(QColor(_SUBTEXT)))
            self._list.addItem(item)

    def _update_header(self):
        if self._path is None:
            self._header_parts = None
            self._header_tip = None
            self._header_full = (
                'Suggest dimensions · open a .kendraw drawing')
            self._apply_header_elide()
            return
        if self.is_running:
            status = 'working…'
        elif self._result is None:
            status = 'not run yet'
        elif not self._result.ok:
            status = 'failed'
        else:
            status = self._result.summary()
        # Compose so an empty name has no ' ·  · ' in the full text or
        # the tooltip (#4172 FU-2); keep the parts for the elide.
        self._header_parts = (
            _HEADER_PREFIX, self._path.name, f' · {status}')
        self._header_full = _compose_header(*self._header_parts)
        # #4271 UXC FU: two-line tooltip — header tokens, then the
        # folder — so two drawings with one file name can be told apart.
        self._header_tip = _header_tip_text(self._path, status)
        self._apply_header_elide()

    def _apply_header_elide(self) -> None:
        """Elide the file name into the header width; tooltip keeps the full path.

        The shown text is ``_elided_header_text(full, metrics, width)``
        for the header's contents width (see there for the exact rule:
        the prefix shows only with the whole name, the stem is cut from
        the right, the summary goes last). No state is kept between
        calls. The empty-state sentence is right-elided as a whole.
        """
        header = getattr(self, '_header', None)
        full = getattr(self, '_header_full', None)
        if header is None or full is None:
            return
        header.ensurePolished()
        width = header.contentsRect().width()
        tip = getattr(self, '_header_tip', None)
        tip_metrics = QFontMetrics(QToolTip.font())
        # Packing measures with the tooltip font at the header's live
        # DPI, fractional, so a packed row is never soft-wrapped by Qt.
        pack_metrics = QFontMetricsF(QToolTip.font(), header)
        budget = _header_tip_budget(header)
        if tip:
            tip = _display_header_tip(tip, tip_metrics, budget)
        if width <= 0:
            header.setText(full)
            header.setToolTip(_header_tip_markup(tip, pack_metrics, budget))
            return
        metrics = self._header_font_metrics()
        parts = getattr(self, '_header_parts', None)
        if parts is None or _compose_header(*parts) != full:
            parts = _split_header_text(full)
        # Stateless (Lead 00:12): the header depends only on text, font
        # and width, so a re-grow equals a fresh open at that width.
        shown = _elided_header_text(full, metrics, width, parts=parts)
        header.setText(shown)
        if tip:
            header.setToolTip(_header_tip_markup(tip, pack_metrics, budget))
        elif shown != full:
            header.setToolTip(plain_tooltip(full))
        else:
            header.setToolTip('')

    def _refresh_enabled(self):
        running = self.is_running
        self._run_btn.setEnabled(self._path is not None and not running)
        has_output = self._result is not None and self._result.ok
        self._copy_btn.setEnabled(has_output)
        self._insert_btn.setEnabled(
            has_output and bool(self._result.insertable_blocks))
        self._update_header()

    # ── Interactions ──────────────────────────────────────────────────────────

    def selected_block(self):
        item = self._list.currentItem()
        return None if item is None else item.data(Qt.ItemDataRole.UserRole)

    def _on_item_double_clicked(self, item):
        self.insert_block(item.data(Qt.ItemDataRole.UserRole))

    def eventFilter(self, obj, event):
        """Enter on the current row inserts it like a double-click.

        Accepted here, so the key never reaches the main window. A held
        Enter is one insert: auto-repeat Return/Enter is accepted and
        ignored.
        """
        if (obj is getattr(self, '_list', None)
                and event.type() == QEvent.Type.KeyPress
                and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)):
            if event.isAutoRepeat():
                event.accept()
                return True
            item = self._list.currentItem()
            if item is not None:
                had_focus = self._list.hasFocus()
                self._on_item_double_clicked(item)
                if had_focus:
                    # The window moves focus to the editor on insert. A
                    # held Enter's repeats would then type newlines into
                    # the drawing, so a keyboard insert keeps the
                    # keyboard on the list (the repeats land on the
                    # guard above) and the next row is one arrow away.
                    self._list.setFocus(Qt.FocusReason.OtherFocusReason)
            event.accept()
            return True
        return super().eventFilter(obj, event)

    def _on_context_menu(self, pos):
        item = self._list.itemAt(pos)
        if item is None:
            return
        block = item.data(Qt.ItemDataRole.UserRole)
        menu = QMenu(self)
        menu.setStyleSheet(_scaled_sheet(f"""
            QMenu {{ background: {_SURFACE}; color: {_TEXT};
                     border: 1px solid {_OVERLAY}; font-size: 11px; }}
            QMenu::item:selected {{ background: {_OVERLAY}; }}
        """, self._chrome_px()))
        insert_act = menu.addAction('Insert before export')
        insert_act.setEnabled(bool(block and block.insertable))
        copy_act = menu.addAction('Copy this block')

        chosen = menu.exec(self._list.viewport().mapToGlobal(pos))
        if chosen is None or block is None:
            return
        if chosen == insert_act:
            self.insert_block(block)
        elif chosen == copy_act:
            clipboard = QApplication.clipboard()
            if clipboard is not None:
                clipboard.setText(block.text)
            self.status_message.emit(f'Copied: {block.label}')
