"""
kenforma.ui.editor
==================
KenformaEditor — QScintilla-based DSL editor.

Features
--------
- Kenforma Python DSL syntax highlighting (custom lexer)
- Line numbers in margin
- Code folding
- Auto-indent
- Matching bracket highlighting
- Current line highlight
- 80-column guide
- JetBrains Mono font, 12pt

Kenforma keyword categories
----------------------------
kf_keywords   Part, UnitSystem, fixed, free, inch, mm, degree, radian
kf_builtins   part.sketch(), sk.line(), sk.arc(), sk.circle(), sk.curve_*
              part.extrude(), part.revolve(), part.pattern_*
              sk.constrain(), sk.length(), sk.angle(), sk.radius()
kf_materials  aluminum, steel, titanium, inconel, carbon_fiber
kf_classify   UNCONTROLLED, ITAR CONTROLLED, CLASSIFIED
"""

from __future__ import annotations

try:
    from PyQt6.QtWidgets import QWidget
    from PyQt6.QtCore import QEvent, Qt
    from PyQt6.QtGui import QColor, QFont
    from PyQt6.Qsci import (
        QsciScintilla, QsciLexerPython,
        QsciAPIs, QsciCommand,
    )
except ImportError:
    raise ImportError(
        "PyQt6 and PyQt6-QScintilla required.\n"
        "Install: pip install PyQt6 PyQt6-QScintilla"
    )

from kenforma.ui.icon_ink import SUBTEXT0


# ── Catppuccin Mocha color palette ────────────────────────────────────────────
# Matches the dark theme in app.py

_BASE     = QColor('#1e1e2e')
_MANTLE   = QColor('#181825')
_SURFACE0 = QColor('#313244')
_SURFACE1 = QColor('#45475a')
_TEXT     = QColor('#cdd6f4')
_SUBTEXT  = QColor(SUBTEXT0)
_BLUE     = QColor('#89b4fa')
_GREEN    = QColor('#a6e3a1')
_YELLOW   = QColor('#f9e2af')
_PEACH    = QColor('#fab387')
_RED      = QColor('#f38ba8')
_MAUVE    = QColor('#cba6f7')
_TEAL     = QColor('#94e2d5')
_SKY      = QColor('#89dceb')
_LAVENDER = QColor('#b4befe')


class KenformaEditor(QsciScintilla):
    """
    QScintilla editor configured for the Kenforma DSL.

    The DSL is a Python superset, so we use QsciLexerPython as the
    base lexer and layer Kenforma-specific API completions on top.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        # Positions are UTF-8 bytes. Set once here; replace_spans does
        # not set it again when the document is already UTF-8.
        self.SendScintilla(
            QsciScintilla.SCI_SETCODEPAGE, QsciScintilla.SC_CP_UTF8)
        self._setup_font()
        self._setup_lexer()
        self._setup_margins()
        self._setup_folding()
        self._setup_editing()
        self._setup_colors()
        self._setup_autocomplete()
        self._setup_markers()
        self._release_stolen_window_chords()
        # Window Ctrl+Z / redo. QScintilla accepts ShortcutOverride for
        # the bound Undo/Redo commands, so the window QAction never
        # fires while this widget is focused. event() takes those
        # chords and calls this; the main window sets it to the
        # focus-split handler so the error panel can re-run.
        self.window_history_handler = None

    def event(self, event):
        """Steal Undo/Redo ShortcutOverride so a real Ctrl+Z reaches us.

        #3013's ViewportKeyFilter also accepts ShortcutOverride, but
        only for smart-dimension Esc / Enter / Alt+Enter / Alt+R on
        the 3D pane. Ctrl+Z is not among those keys, and a typing
        widget (this editor) is not the dimension box. The two
        filters do not share a chord.
        """
        try:
            kind = event.type()
        except (AttributeError, RuntimeError):
            return super().event(event)
        if kind in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress):
            chord = _history_chord(event)
            handler = getattr(self, 'window_history_handler', None)
            if chord is not None and callable(handler):
                event.accept()
                if kind == QEvent.Type.KeyPress:
                    handler(redo=(chord == 'redo'))
                return True
        return super().event(event)

    def _release_stolen_window_chords(self) -> None:
        """Drop editor keys that are a different command from the window.

        QScintilla accepts ShortcutOverride for a bound command, so the
        window action never fires while the editor is focused.

        LineCopy is Ctrl+Shift+T. That chord is the PMI inspector.
        Word-part right is Ctrl+\\. That chord shows or hides the 3D
        view. Both the key and the alternate key go. Undo and redo
        stay bound as QsciCommands (same family as the window). A
        real Ctrl+Z is routed in :meth:`event` so the window handler
        runs; the QAction still does not fire. Ctrl+C still copies
        a selection.
        """
        commands = self.standardCommands()
        for command in (
            QsciCommand.Command.LineCopy,
            QsciCommand.Command.WordPartRight,
        ):
            bound = commands.find(command)
            if bound is None:
                continue
            bound.setKey(0)
            bound.setAlternateKey(0)

    def _setup_font(self):
        from PyQt6.QtGui import QFontDatabase
        font = QFont()
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setPointSize(12)   # must set size before family
        font.setFixedPitch(True)
        families = QFontDatabase.families()
        for candidate in ('JetBrains Mono', 'Cascadia Code', 'Fira Code',
                          'Courier New', 'Consolas'):
            if candidate in families:
                font.setFamily(candidate)
                break
        self.setFont(font)

    def _setup_lexer(self):
        self._lexer = QsciLexerPython(self)

        # Base colors
        self._lexer.setDefaultPaper(_BASE)
        self._lexer.setDefaultColor(_TEXT)
        self._lexer.setFont(self.font())

        # Python token colors mapped to Catppuccin Mocha
        # QsciLexerPython style indices:
        #   0  Default / whitespace
        #   1  Comment
        #   2  Number
        #   3  Double-quoted string
        #   4  Single-quoted string
        #   5  Keyword
        #   6  Triple single-quoted string
        #   7  Triple double-quoted string
        #   8  Class name
        #   9  Function/method name
        #  10  Operator
        #  11  Identifier
        #  12  Comment block
        #  13  Unclosed string
        style_map = {
            0:  (_TEXT,    _BASE),       # Default
            1:  (_SUBTEXT, _BASE),       # Comment
            2:  (_PEACH,   _BASE),       # Number
            3:  (_GREEN,   _BASE),       # Double-quoted string
            4:  (_GREEN,   _BASE),       # Single-quoted string
            5:  (_MAUVE,   _BASE),       # Keyword (def, class, for, if…)
            6:  (_GREEN,   _BASE),       # Triple single string
            7:  (_GREEN,   _BASE),       # Triple double string
            8:  (_BLUE,    _BASE),       # Class name
            9:  (_SKY,     _BASE),       # Function name
            10: (_TEAL,    _BASE),       # Operator
            11: (_TEXT,    _BASE),       # Identifier
            12: (_SUBTEXT, _BASE),       # Comment block
            13: (_RED,     _BASE),       # Unclosed string (error)
        }
        for idx, (fg, bg) in style_map.items():
            self._lexer.setColor(fg, idx)
            self._lexer.setPaper(bg, idx)
            self._lexer.setFont(self.font(), idx)

        self.setLexer(self._lexer)

    def _setup_margins(self):
        # Margin 0: line numbers
        self.setMarginType(0, QsciScintilla.MarginType.NumberMargin)
        self.setMarginWidth(0, '00000')
        self.setMarginsForegroundColor(_SUBTEXT)
        self.setMarginsBackgroundColor(_MANTLE)

        # Margin 1: fold markers
        self.setMarginType(1, QsciScintilla.MarginType.SymbolMargin)
        self.setMarginWidth(1, 12)
        self.setMarginSensitivity(1, True)
        self.setFoldMarginColors(_MANTLE, _MANTLE)

    def _setup_folding(self):
        self.setFolding(QsciScintilla.FoldStyle.BoxedTreeFoldStyle, 1)

    def _setup_editing(self):
        # Auto-indent
        self.setAutoIndent(True)
        self.setIndentationGuides(True)
        self.setIndentationsUseTabs(False)
        self.setTabWidth(4)
        self.setBackspaceUnindents(True)

        # Bracket matching
        self.setBraceMatching(QsciScintilla.BraceMatch.SloppyBraceMatch)
        self.setMatchedBraceBackgroundColor(_SURFACE0)
        self.setMatchedBraceForegroundColor(_YELLOW)
        self.setUnmatchedBraceBackgroundColor(_BASE)
        self.setUnmatchedBraceForegroundColor(_RED)

        # Current line highlight
        self.setCaretLineVisible(True)
        self.setCaretLineBackgroundColor(_SURFACE0)
        self.setCaretForegroundColor(_TEXT)

        # 80-column guide
        self.setEdgeMode(QsciScintilla.EdgeMode.EdgeLine)
        self.setEdgeColumn(88)
        self.setEdgeColor(_SURFACE1)

        # Whitespace visibility (subtle)
        self.setWhitespaceVisibility(
            QsciScintilla.WhitespaceVisibility.WsInvisible
        )

        # EOL mode
        self.setEolMode(QsciScintilla.EolMode.EolUnix)

        # Selection colors
        self.setSelectionBackgroundColor(_SURFACE1)
        self.setSelectionForegroundColor(_TEXT)

    def _setup_colors(self):
        self.setPaper(_BASE)
        self.setColor(_TEXT)

    def _setup_autocomplete(self):
        """Register Kenforma DSL symbols for completion."""
        self._apis = QsciAPIs(self._lexer)

        # Kenforma-specific completions
        kf_completions = [
            # Top-level
            'Part(', 'UnitSystem(', 'fixed(', 'free(',
            # Units
            'inch', 'mm', 'meter', 'degree', 'radian',
            # Part methods
            'part.sketch(', 'part.extrude(', 'part.cut_extrude(',
            'part.revolve(', 'part.cut_revolve(', 'part.loft(',
            'part.cut_loft(', 'part.union(',
            'part.difference(', 'part.intersection(', 'part.smooth_union(',
            'part.pattern_linear(', 'part.pattern_circular(', 'part.mirror(',
            'part.offset_plane(', 'part.hole(', 'part.thread(',
            'part.thread_hole(',
            'part.reference_axis(', 'part.reference_point(',
            'part.coordinate_system(',
            # Sketch methods
            'sk.point(', 'sk.line(', 'sk.arc(', 'sk.circle(',
            'sk.curve_parametric(', 'sk.curve_explicit(', 'sk.curve_implicit(',
            'sk.curve_from_points(',
            'sk.constrain(', 'sk.coincident(', 'sk.horizontal(',
            'sk.vertical(', 'sk.length(', 'sk.distance(', 'sk.angle(',
            'sk.radius(', 'sk.parallel(', 'sk.perpendicular(', 'sk.equal(',
            'sk.fixed_point(', 'sk.midpoint(', 'sk.concentric(',
            'sk.symmetric(',
            'move_entities(', 'rotate_entities(', 'scale_entities(',
            'stretch_entities(',
            # Materials
            'Material.aluminum', 'Material.steel', 'Material.titanium',
            'Material.inconel', 'Material.carbon_fiber',
            # Classification keywords
            'UNCONTROLLED', 'ITAR CONTROLLED', 'CLASSIFIED',
        ]
        for word in kf_completions:
            self._apis.add(word)

        self._apis.prepare()

        self.setAutoCompletionSource(
            QsciScintilla.AutoCompletionSource.AcsAll
        )
        self.setAutoCompletionThreshold(2)
        self.setAutoCompletionCaseSensitivity(True)
        self.setAutoCompletionReplaceWord(False)



    def _setup_markers(self):
        """Define margin markers for error line highlighting."""
        # Marker 0: error line — red background
        self._error_marker = 0
        self.markerDefine(QsciScintilla.MarkerSymbol.Background,
                          self._error_marker)
        self.setMarkerBackgroundColor(QColor('#3d1a1f'), self._error_marker)
        # Last setup step, so _setup_autocomplete's APIs exist. Cancel
        # their prepare() worker when the editor dies (l35_07: the
        # worker reads the lexer, and Qt destroys the lexer under it).
        # QWidget emits destroyed before it deletes its children, so
        # the lexer and its APIs are still whole here. cancelPreparation
        # is not a Qt slot: PyQt calls it through a Python proxy owned
        # by this editor, which Qt does not drop when the APIs die. The
        # APIs must outlive this signal; they do while they stay a child
        # of self._lexer, itself a child of this editor.
        self.destroyed.connect(self._apis.cancelPreparation)
    # ── Public API ────────────────────────────────────────────────────────────

    def text(self) -> str:
        """Return the current editor text."""
        return super().text()

    def setText(self, text: str) -> None:
        """Set the editor text, resetting undo history."""
        super().setText(text)
        self.setModified(False)

    def is_modified(self) -> bool:
        return self.isModified()
    def go_to_line(self, line: int) -> None:
        """
        Scroll to and highlight a line number (1-based).
        Called by the error panel when the user clicks a traceback reference.
        """
        if line < 1:
            return
        # QScintilla lines are 0-based internally
        line_idx = line - 1
        self.setCursorPosition(line_idx, 0)
        self.ensureLineVisible(line_idx)
        # Highlight the line with a temporary indicator
        self.markerDeleteAll(-1)
        self.markerAdd(line_idx, self._error_marker)

    def clear_error_markers(self) -> None:
        """Remove all error line highlights."""
        self.markerDeleteAll(-1)

    def replace_spans(
        self,
        edits: list[tuple[int, int, str, str]],
        *,
        label: str,
        source_undo=None,
    ) -> str | None:
        """Apply every edit inside one undo action.

        Each tuple is ``(start, end, expected, text)``. ``start`` and
        ``end`` are Python ``str`` indices (Unicode code points).
        QScintilla positions are UTF-8 bytes:
        ``len(text[:index].encode('utf-8'))``. ``text[start:end]`` must
        equal ``expected``. Success returns None.

        One mismatch, a negative start, a start past the end, or
        ``end < start`` returns
        ``The code at that span changed. Nothing was written.`` and
        writes nothing. Overlapping half-open ranges raise
        ``ValueError`` (``Span edits overlap.``) before the buffer
        changes. An empty list, or a batch whose every ``expected``
        already equals its replacement, writes nothing and does not
        push ``source_undo``.

        ``source_undo``, when passed, is duck-typed: a real change
        calls ``push(label, before, after)`` once. This does not copy
        ``SourceUndoStack`` (or a duck-typed stand-in) and does not
        call ``setText``.
        """
        before = self.text()
        parsed: list[tuple[int, int, str, str]] = []
        for edit in edits:
            start, end, expected, replacement = edit
            if _span_structurally_invalid(
                    before, start, end, expected, replacement):
                return _SPAN_CHANGED
            parsed.append((start, end, expected, replacement))
        if _spans_overlap(parsed):
            raise ValueError(_SPAN_OVERLAP)
        for start, end, expected, _replacement in parsed:
            if before[start:end] != expected:
                return _SPAN_CHANGED
        changing = [edit for edit in parsed if edit[2] != edit[3]]
        if not changing:
            return None
        self._ensure_utf8_code_page()
        earliest = min(edit[0] for edit in parsed)
        self.beginUndoAction()
        try:
            for start, end, _expected, replacement in sorted(
                    changing, key=lambda edit: edit[0], reverse=True):
                self._replace_utf8(before, start, end, replacement)
            caret = len(before[:earliest].encode('utf-8'))
            self.SendScintilla(QsciScintilla.SCI_GOTOPOS, caret)
            line = int(self.SendScintilla(
                QsciScintilla.SCI_LINEFROMPOSITION, caret))
            self.ensureLineVisible(line)
        finally:
            self.endUndoAction()
        self.setModified(True)
        after = self.text()
        push = getattr(source_undo, 'push', None)
        if after != before and callable(push):
            push(label, before, after)
        return None

    def replace_span(
        self,
        start: int,
        end: int,
        expected: str,
        replacement: str,
        *,
        label: str,
        source_undo=None,
    ) -> str | None:
        """One edit. A wrapper around :meth:`replace_spans`."""
        return self.replace_spans(
            [(start, end, expected, replacement)],
            label=label,
            source_undo=source_undo,
        )

    def _ensure_utf8_code_page(self) -> None:
        """Set UTF-8 only when the document is not already UTF-8."""
        current = int(self.SendScintilla(QsciScintilla.SCI_GETCODEPAGE))
        if current != QsciScintilla.SC_CP_UTF8:
            self.SendScintilla(
                QsciScintilla.SCI_SETCODEPAGE, QsciScintilla.SC_CP_UTF8)

    def _replace_utf8(self, original: str, start: int, end: int,
                      replacement: str) -> None:
        """Replace one span. Offsets are Python indices into ``original``."""
        start_b = len(original[:start].encode('utf-8'))
        end_b = len(original[:end].encode('utf-8'))
        encoded = replacement.encode('utf-8')
        self.SendScintilla(QsciScintilla.SCI_SETTARGETSTART, start_b)
        self.SendScintilla(QsciScintilla.SCI_SETTARGETEND, end_b)
        self.SendScintilla(
            QsciScintilla.SCI_REPLACETARGET, len(encoded), encoded)


_SPAN_CHANGED = 'The code at that span changed. Nothing was written.'
_SPAN_OVERLAP = 'Span edits overlap.'

_HISTORY_CTRL = Qt.KeyboardModifier.ControlModifier
_HISTORY_CTRL_SHIFT = (
    Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
)
_HISTORY_STRIP = (
    Qt.KeyboardModifier.KeypadModifier | Qt.KeyboardModifier.GroupSwitchModifier
)


def _history_chord(event) -> str | None:
    """``'undo'`` / ``'redo'`` for Ctrl+Z, Ctrl+Shift+Z, and Ctrl+Y."""
    try:
        key = event.key()
        mods = event.modifiers()
    except (AttributeError, RuntimeError):
        return None
    bare = mods & ~_HISTORY_STRIP
    if bare == _HISTORY_CTRL and key == Qt.Key.Key_Z:
        return 'undo'
    if bare == _HISTORY_CTRL_SHIFT and key == Qt.Key.Key_Z:
        return 'redo'
    if bare == _HISTORY_CTRL and key == Qt.Key.Key_Y:
        return 'redo'
    return None


def _span_structurally_invalid(text: str, start, end, expected,
                               replacement) -> bool:
    """True for a range that is not a span of ``text``.

    A wrong ``expected`` is a separate check, so overlapping ranges
    still raise before any write.
    """
    if (isinstance(start, bool) or isinstance(end, bool)
            or not isinstance(start, int) or not isinstance(end, int)):
        return True
    if not isinstance(expected, str) or not isinstance(replacement, str):
        return True
    return start < 0 or end < start or start > len(text) or end > len(text)


def _spans_overlap(edits: list[tuple[int, int, str, str]]) -> bool:
    """Half-open ranges that intersect, including two inserts at one start."""
    ordered = sorted(edits, key=lambda edit: (edit[0], edit[1]))
    for prev, nxt in zip(ordered, ordered[1:]):
        if nxt[0] == prev[0] or nxt[0] < prev[1]:
            return True
    return False


def source_undo_step(editor, source_undo, *, redo: bool = False) -> bool:
    """Consume one source-undo command, or leave it for a plain editor step.

    Undo consumes the command only when ``editor.text()`` equals the
    command's ``after``, then calls ``editor.undo()`` once. Redo
    consumes only when the buffer equals ``before``, then
    ``editor.redo()`` once. A mismatch, including a command left behind
    after the editor's own Ctrl+Z, leaves the command on the stack and
    returns False. The caller falls through to plain ``editor.undo()``
    or ``editor.redo()``. This never calls ``setText`` and never
    returns text to write.

    ``source_undo`` is duck-typed (``peek_undo`` / ``undo`` /
    ``peek_redo`` / ``redo``).
    """
    if editor is None or source_undo is None:
        return False
    if redo:
        peek = getattr(source_undo, 'peek_redo', None)
        take = getattr(source_undo, 'redo', None)
        step = getattr(editor, 'redo', None)
        field = 'before'
    else:
        peek = getattr(source_undo, 'peek_undo', None)
        take = getattr(source_undo, 'undo', None)
        step = getattr(editor, 'undo', None)
        field = 'after'
    if not callable(peek) or not callable(take) or not callable(step):
        return False
    command = peek()
    if command is None:
        return False
    if editor.text() != getattr(command, field, None):
        return False
    if take() is None:
        return False
    step()
    want = 'before' if not redo else 'after'
    if editor.text() != getattr(command, want, None):
        put_back = getattr(source_undo, 'redo' if not redo else 'undo', None)
        if callable(put_back):
            put_back()
        return False
    return True


class SourceUndoCommand:
    """One ``replace_spans`` write: buffers before and after."""

    __slots__ = ('label', 'before', 'after', 'seq')

    def __init__(self, label: str, before: str, after: str):
        from kenforma.ui.undo_scope import next_history_seq

        self.label = label
        self.before = before
        self.after = after
        self.seq = next_history_seq()


class SourceUndoStack:
    """Newest source write. Duck-typed by ``source_undo_step``."""

    def __init__(self) -> None:
        self._undo: list[SourceUndoCommand] = []
        self._redo: list[SourceUndoCommand] = []

    def push(self, label: str, before: str, after: str) -> None:
        if before == after:
            return
        self._undo.append(SourceUndoCommand(label, before, after))
        self._redo.clear()
        hook = getattr(self, 'on_push', None)
        if callable(hook):
            hook()

    def clear_redo(self) -> None:
        self._redo.clear()

    def peek_undo(self):
        return self._undo[-1] if self._undo else None

    def peek_redo(self):
        return self._redo[-1] if self._redo else None

    def undo(self):
        if not self._undo:
            return None
        command = self._undo.pop()
        self._redo.append(command)
        return command

    def redo(self):
        if not self._redo:
            return None
        command = self._redo.pop()
        self._undo.append(command)
        return command

    def clear(self) -> None:
        self._undo.clear()
        self._redo.clear()

