"""
kenforma.ui.viewport_keys
=========================
One app-level filter for viewport keys that are also typing keys.

Hold-M and the numpad view keys (1 front, 3 right, 7 top, 0 isometric)
share a trap with the plain-letter viewport shortcuts: a window-level
handler swallows the key, so the code editor never sees the letter.
They fire only when focus is not in a text-editing widget. A text
field or the code editor keeps the key and types it.

Hold-M still asks whether the pointer is over the 3D view (or that
view has focus) before it latches. That aim check stays on the window;
this filter is what decides the key is allowed to ask.

Ctrl+M is a chord, not a plain letter, and is not taken here.
"""

from __future__ import annotations

try:
    from PyQt6.QtCore import QEvent, QObject, Qt
    from PyQt6.QtWidgets import QApplication
except ImportError:
    raise ImportError("PyQt6 required — pip install PyQt6")

from kenforma.ui.viewcube import VIEW_LABEL  # re-export; cube is the source


#: Plain letters that start a sketch tool, and only while sketching.
#: Line, rectangle, circle, and arc are the draw tools already on main.
#: D is Smart Dimension (S2a).
SKETCH_TOOL_LETTERS = {
    int(Qt.Key.Key_L): 'line',
    int(Qt.Key.Key_R): 'rectangle',
    int(Qt.Key.Key_C): 'circle',
    int(Qt.Key.Key_A): 'arc',
    int(Qt.Key.Key_D): 'dimension',
    int(Qt.Key.Key_T): 'trim',
    int(Qt.Key.Key_E): 'extend',
}

#: Numpad digit → ViewCube snap name. Main-row digits are not in here.
NUMPAD_VIEWS = {
    int(Qt.Key.Key_1): 'front',
    int(Qt.Key.Key_3): 'right',
    int(Qt.Key.Key_7): 'top',
    int(Qt.Key.Key_0): 'front_top_right',
}

_TEXT_CLASS_NAMES = frozenset({
    'QLineEdit',
    'QTextEdit',
    'QPlainTextEdit',
    'QTextBrowser',
    'QAbstractSpinBox',
    'QsciScintilla',
    'QsciScintillaBase',
    'KenformaEditor',
})


def _class_name(widget) -> str:
    try:
        return str(widget.metaObject().className())
    except (AttributeError, RuntimeError):
        return type(widget).__name__


def _text_types():
    from PyQt6.QtWidgets import (
        QAbstractSpinBox, QLineEdit, QPlainTextEdit, QTextEdit,
    )
    types = [QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox]
    try:
        from PyQt6.Qsci import QsciScintilla
        types.append(QsciScintilla)
    except ImportError:
        pass
    return tuple(types)


def is_text_editing(widget) -> bool:
    """True when ``widget`` or an ancestor is a text field or the editor."""
    if widget is None:
        return False
    types = _text_types()
    current = widget
    for _ in range(12):
        if current is None:
            return False
        if isinstance(current, types):
            return True
        if _class_name(current) in _TEXT_CLASS_NAMES:
            return True
        parent = getattr(current, 'parentWidget', None)
        try:
            current = parent() if callable(parent) else None
        except (AttributeError, RuntimeError):
            return False
    return False


def focus_is_text_editing(watched=None) -> bool:
    """The key is going to a text widget, or that widget already has focus."""
    if is_text_editing(watched):
        return True
    try:
        focus = QApplication.focusWidget()
    except (AttributeError, RuntimeError):
        focus = None
    return is_text_editing(focus)


def focus_in_dock(focus=None) -> bool:
    """Focus sits inside a dock widget (Relations, PMI, JARVIS, ...).

    Return / Enter that a dock's child ignores travels up to the main
    window. The main window's sketch Enter (commit the tool, else exit
    the sketch) is for the canvas, not for a key typed in a dock.
    """
    from PyQt6.QtWidgets import QDockWidget
    if focus is None:
        try:
            focus = QApplication.focusWidget()
        except (AttributeError, RuntimeError):
            return False
    w = focus
    while w is not None:
        if isinstance(w, QDockWidget):
            return True
        w = w.parentWidget()
    return False


def _modifiers(event) -> Qt.KeyboardModifier:
    try:
        return event.modifiers()
    except (AttributeError, RuntimeError):
        return Qt.KeyboardModifier.NoModifier


def is_context_menu_key(event) -> bool:
    """The Menu key with no chord, or Shift+F10."""
    try:
        key = event.key()
    except (AttributeError, RuntimeError):
        return False
    bare = _modifiers(event) & ~Qt.KeyboardModifier.KeypadModifier
    if key == Qt.Key.Key_Menu:
        return bare == Qt.KeyboardModifier.NoModifier
    return _is_shift_f10(event)


def _is_shift_f10(event) -> bool:
    try:
        key = event.key()
    except (AttributeError, RuntimeError):
        return False
    if key != Qt.Key.Key_F10:
        return False
    bare = _modifiers(event) & ~Qt.KeyboardModifier.KeypadModifier
    return bare == Qt.KeyboardModifier.ShiftModifier


def is_plain_m(event) -> bool:
    """Hold-M: the M key with no chord. Ctrl+M is not this."""
    try:
        key = event.key()
    except (AttributeError, RuntimeError):
        return False
    if key != Qt.Key.Key_M:
        return False
    bare = _modifiers(event) & ~Qt.KeyboardModifier.KeypadModifier
    return bare == Qt.KeyboardModifier.NoModifier


def sketch_letter_command(event) -> str | None:
    """The sketch tool a plain letter would start, or None.

    A chord (Ctrl, Alt, Shift) is not this. The caller still has to
    ask whether a sketch is sitting and whether a text field has focus.
    """
    try:
        key = int(event.key())
    except (AttributeError, RuntimeError, TypeError, ValueError):
        return None
    bare = _modifiers(event) & ~Qt.KeyboardModifier.KeypadModifier
    if bare != Qt.KeyboardModifier.NoModifier:
        return None
    return SKETCH_TOOL_LETTERS.get(key)


def numpad_view_name(event) -> str | None:
    """The ViewCube snap for this numpad digit, or None.

    The keypad modifier is required, so the main-row ``1`` still types.
    """
    try:
        key = int(event.key())
    except (AttributeError, RuntimeError, TypeError, ValueError):
        return None
    mods = _modifiers(event)
    if not (mods & Qt.KeyboardModifier.KeypadModifier):
        return None
    bare = mods & ~Qt.KeyboardModifier.KeypadModifier
    if bare != Qt.KeyboardModifier.NoModifier:
        return None
    return NUMPAD_VIEWS.get(key)


def _auto_repeat(event) -> bool:
    try:
        return bool(event.isAutoRepeat())
    except (AttributeError, RuntimeError):
        return False


def tab_direction(event):
    """True for Tab, False for Shift+Tab, None for any other key.

    Ctrl+Tab and Alt+Tab are not this. Qt delivers Shift+Tab as
    ``Key_Backtab`` on some platforms and as Tab plus Shift on others.
    """
    try:
        key = event.key()
    except (AttributeError, RuntimeError):
        return None
    if key == Qt.Key.Key_Backtab:
        return False
    if key != Qt.Key.Key_Tab:
        return None
    bare = _modifiers(event) & ~Qt.KeyboardModifier.KeypadModifier
    if bare & Qt.KeyboardModifier.ShiftModifier:
        return False
    if bare != Qt.KeyboardModifier.NoModifier:
        return None
    return True


def _widget_is_under(widget, ancestor) -> bool:
    current = widget
    for _ in range(16):
        if current is None:
            return False
        if ancestor is not None and current is ancestor:
            return True
        parent = getattr(current, 'parentWidget', None)
        try:
            current = parent() if callable(parent) else None
        except (AttributeError, RuntimeError):
            return False
    return False


def viewport_text_child(viewport, widget) -> bool:
    """True when ``widget`` is a text editor parented under the viewport.

    The Smart Dimension value box is one. The code editor is parented
    on the window, so Tab there still indents.
    """
    if viewport is None or widget is None or widget is viewport:
        return False
    if not is_text_editing(widget):
        return False
    return _widget_is_under(widget, viewport)


def dof_tab_allowed(viewport, focus_widget) -> bool:
    """Lead S2. True only when DOF cycling may take this Tab.

    The cycle must already be armed (a DOF chip click, #2696). Focus
    must be the viewport or its GL child. An active tool takes Tab
    first. A child ``QLineEdit``, including the value box, does not
    qualify. An under-constrained sketch does not arm the cycle.
    """
    if viewport is None or focus_widget is None:
        return False
    if getattr(viewport, 'smart_dimension', False):
        return False
    if not bool(getattr(viewport, '_dof_tab_cycling', False)):
        return False
    if viewport_text_child(viewport, focus_widget):
        return False
    gl = getattr(viewport, '_gl_widget', None)
    return focus_widget is viewport or (gl is not None and focus_widget is gl)


class ViewportKeyFilter(QObject):
    """Installed on ``QApplication``. One decision for Hold-M and numpad views."""

    def __init__(self, window):
        super().__init__(window)
        self._window = window

    def _view_surface(self, watched) -> bool:
        """The 3D pane, including a GL widget that is not parented yet.

        The viewport builds the GL widget before any part is shown and
        does not parent it until then. ``watched.window()`` is the GL
        widget itself in that state, so a parent walk would treat a key
        delivered to the 3D view as somebody else's window and drop it.
        """
        if watched is None:
            return False
        vp = getattr(self._window, '_viewport', None)
        if watched is vp:
            return True
        gl = getattr(vp, '_gl_widget', None) if vp is not None else None
        return gl is not None and watched is gl

    def _for_this_window(self, watched) -> bool:
        window = self._window
        if watched is window or self._view_surface(watched):
            return True
        try:
            owner = watched.window()
        except (AttributeError, RuntimeError, TypeError):
            return False
        return owner is window

    def _hold_latched(self) -> bool:
        from kenforma.ui.mate_chrome import LATCH_HOLD

        mate = getattr(self._window, '_mate', None)
        if mate is None or not getattr(mate, 'active', False):
            return False
        return getattr(mate, 'latch', '') == LATCH_HOLD

    def _typing_key(self, watched) -> bool:
        """True when this key belongs to a text field.

        A key delivered to the 3D pane is a view gesture even if the
        editor still reports focus. On a real display the editor takes
        focus when the window activates, and ``setFocus`` on the
        not-yet-parented GL widget does not move it. Qt still delivers
        a key aimed at that pane to the pane. A key delivered to the
        editor itself stays a letter.
        """
        if self._view_surface(watched):
            return False
        return focus_is_text_editing(watched)

    def _view_has_focus(self) -> bool:
        """The viewport or its GL child is the focus widget."""
        vp = getattr(self._window, '_viewport', None)
        gl = getattr(vp, '_gl_widget', None) if vp is not None else None
        try:
            focus = QApplication.focusWidget()
        except (AttributeError, RuntimeError):
            return False
        return focus is vp or (gl is not None and focus is gl)

    def _aimed_at_view(self, watched) -> bool:
        """The key was delivered to the 3D view, or that view has focus."""
        return self._view_surface(watched) or self._view_has_focus()

    def _route_context_menu_key(self, watched, event, kind) -> bool:
        """Menu (no mods) and Shift+F10. View only; swallow auto-repeat."""
        if not is_context_menu_key(event):
            return False
        if self._typing_key(watched):
            return False
        override = kind == QEvent.Type.ShortcutOverride
        if override:
            if not self._view_surface(watched):
                return False
            if not _is_shift_f10(event):
                return False
            event.accept()
            return True
        if kind != QEvent.Type.KeyPress:
            return False
        if not self._aimed_at_view(watched):
            return False
        if _auto_repeat(event):
            return True
        opener = getattr(self._window, '_open_viewport_menu_from_keyboard', None)
        if callable(opener):
            opener()
        return True

    def _route_hold_press(self, watched) -> None:
        window = self._window
        aimed = getattr(window, '_mate_hold_is_aimed', None)
        if callable(aimed) and aimed(watched):
            window._hold_mate_mode()
            return
        needs = getattr(window, '_mate_hold_needs_focus', None)
        if callable(needs):
            needs()

    def eventFilter(self, watched, event):
        try:
            kind = event.type()
        except (AttributeError, RuntimeError):
            return False
        if kind not in (
            QEvent.Type.KeyPress, QEvent.Type.KeyRelease, QEvent.Type.Wheel,
            QEvent.Type.ShortcutOverride,
        ):
            return False
        if kind == QEvent.Type.ShortcutOverride:
            try:
                if not self._for_this_window(watched):
                    return False
            except RuntimeError:
                return False
            if self._route_context_menu_key(watched, event, kind):
                return True
            return self._route_dimension_keys(watched, event, kind)
        if kind == QEvent.Type.Wheel:
            try:
                if not self._for_this_window(watched):
                    return False
            except RuntimeError:
                return False
            return self._route_dimension_wheel(watched, event)
        try:
            if not self._for_this_window(watched):
                return False
        except RuntimeError:
            return False

        if self._route_context_menu_key(watched, event, kind):
            return True
        if is_plain_m(event):
            return self._route_m(watched, event, kind)
        name = numpad_view_name(event)
        if name is not None:
            return self._route_numpad(watched, event, kind, name)
        if self._route_tab(watched, event, kind):
            return True
        if self._route_dimension_keys(watched, event, kind):
            return True
        letter = sketch_letter_command(event)
        if letter is not None:
            return self._route_sketch_letter(watched, event, kind, letter)
        if self._route_shape_keys(watched, event, kind):
            return True
        if self._route_sketch_snap(watched, event, kind):
            return True
        return False

    def _route_shape_keys(self, watched, event, kind) -> bool:
        """Digits set regular-polygon N; Tab toggles inscribed.

        Main-row digits only — keypad 1/3/7/0 stay ViewCube snaps.
        Tab is skipped while Smart Dimension owns it. ``.`` starts a
        typed length on the regular polygon so N digits stay free;
        centre-slot, slot-width, and centre-rectangle digits go to
        the length buffer. Enter commits that length in the file's unit.
        """
        if kind != QEvent.Type.KeyPress:
            return False
        if self._typing_key(watched):
            return False
        if self._drawing_document():
            return False
        viewport = getattr(self._window, '_viewport', None)
        if viewport is None or getattr(viewport, 'sketch_plane', None) is None:
            return False
        if getattr(viewport, 'smart_dimension', False):
            return False
        try:
            key = event.key()
        except (AttributeError, RuntimeError):
            return False
        bare = _modifiers(event) & ~Qt.KeyboardModifier.KeypadModifier
        if bare != Qt.KeyboardModifier.NoModifier:
            return False
        keypad = bool(event.modifiers() & Qt.KeyboardModifier.KeypadModifier)
        if keypad:
            return False
        zero = int(Qt.Key.Key_0)
        nine = int(Qt.Key.Key_9)
        try:
            code = int(key)
        except (TypeError, ValueError):
            return False
        is_tab = key == Qt.Key.Key_Tab
        is_period = key == Qt.Key.Key_Period
        is_enter = key in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
        is_digit = zero <= code <= nine
        if not (is_tab or is_period or is_enter or is_digit):
            return False
        if _auto_repeat(event):
            return True
        if is_tab:
            toggle = getattr(self._window, '_shape_toggle_inscribed', None)
            return bool(callable(toggle) and toggle())
        if is_period:
            begin = getattr(self._window, '_shape_begin_length', None)
            return bool(callable(begin) and begin())
        if is_enter:
            commit = getattr(self._window, '_shape_commit_length', None)
            return bool(callable(commit) and commit())
        digit = code - zero
        lengthen = getattr(self._window, '_shape_type_length_digit', None)
        if callable(lengthen) and lengthen(digit):
            return True
        typer = getattr(self._window, '_shape_type_digit', None)
        return bool(callable(typer) and typer(digit))

    def _route_sketch_snap(self, watched, event, kind) -> bool:
        """S toggles snap, only while a sketch is sitting.

        The viewport QShortcut for the command palette keeps S when
        no plane is sitting. Auto-repeat is swallowed.
        """
        if kind != QEvent.Type.KeyPress:
            return False
        if self._typing_key(watched):
            return False
        if self._drawing_document():
            return False
        try:
            key = event.key()
        except (AttributeError, RuntimeError):
            return False
        if key != Qt.Key.Key_S:
            return False
        bare = _modifiers(event) & ~Qt.KeyboardModifier.KeypadModifier
        if bare != Qt.KeyboardModifier.NoModifier:
            return False
        viewport = getattr(self._window, '_viewport', None)
        if viewport is None or getattr(viewport, 'sketch_plane', None) is None:
            return False
        if _auto_repeat(event):
            return True
        toggle = getattr(self._window, '_toggle_sketch_snap', None)
        if callable(toggle):
            toggle()
        return True

    def _drawing_document(self) -> bool:
        """Hold-M is inert for the whole .kendraw, not only its Drawing tab."""
        ctx = getattr(self._window, '_ui_context', None)
        if not callable(ctx):
            return False
        try:
            return ctx() == 'drawing'
        except (AttributeError, RuntimeError, TypeError):
            return False

    def _drawing_tab(self) -> bool:
        """Numpad snaps are inert only while the Drawing tab is current."""
        viewport = getattr(self._window, '_viewport', None)
        active = getattr(viewport, 'drawing_tab_active', None)
        if not callable(active):
            return False
        try:
            return bool(active())
        except (AttributeError, RuntimeError, TypeError):
            return False

    def _route_m(self, watched, event, kind) -> bool:
        # A hold that is already down must come up even if focus moved
        # into the editor, or the latch sticks for the rest of the session.
        if (kind == QEvent.Type.KeyRelease
                and not _auto_repeat(event)
                and self._hold_latched()):
            self._window._release_mate_hold()
            return True
        if self._drawing_document():
            return False
        if self._typing_key(watched):
            return False
        if kind == QEvent.Type.KeyPress:
            if not _auto_repeat(event):
                self._route_hold_press(watched)
            return True
        if kind == QEvent.Type.KeyRelease and not _auto_repeat(event):
            release = getattr(self._window, '_release_mate_hold', None)
            if callable(release):
                release()
        return True

    def _route_numpad(self, watched, event, kind, name: str) -> bool:
        if self._drawing_tab():
            return False
        if self._typing_key(watched):
            return False
        if kind == QEvent.Type.KeyPress and not _auto_repeat(event):
            snap = getattr(self._window, '_snap_numpad_view', None)
            if callable(snap):
                snap(name)
        return True

    def _dimension_value_box(self):
        return getattr(self._window, '_dimension_value', None)

    def _dimension_box_focused(self, watched) -> bool:
        box = self._dimension_value_box()
        if box is None:
            return False
        if watched is box:
            return True
        try:
            return QApplication.focusWidget() is box
        except (AttributeError, RuntimeError):
            return False

    def _route_tab(self, watched, event, kind) -> bool:
        """Tab and Shift+Tab. Lead S2, and Lead T3 (2026-09-27).

        The dimension value box keeps the key: focus stays there, and
        DOF cycling does not run. Another line edit keeps ordinary Tab,
        so a later inline editor is not stuck. Variant Tab and Shift+Tab
        apply only when focus is the viewport or its GL child (UX ruling
        T2 (a) for the direction). In the model tree, the docks, and any
        other widget, the key is not consumed, so focus moves. An
        under-constrained sketch does not change that.
        """
        if kind != QEvent.Type.KeyPress:
            return False
        forward = tab_direction(event)
        if forward is None:
            return False
        viewport = getattr(self._window, '_viewport', None)
        try:
            focus = QApplication.focusWidget()
        except (AttributeError, RuntimeError):
            focus = None
        box = self._dimension_value_box()
        if box is not None and (watched is box or focus is box):
            return True
        if viewport is None or not getattr(viewport, 'smart_dimension', False):
            return False
        if self._typing_key(watched) or is_text_editing(focus):
            return False
        # Lead T3. S2 meant the viewport only. A keyboard user in the
        # model tree or a dock still needs Tab to leave that widget.
        gl = getattr(viewport, '_gl_widget', None)
        on_view = focus is viewport or (gl is not None and focus is gl)
        if not on_view:
            return False
        cycle = getattr(self._window, '_smart_dimension_tab', None)
        if callable(cycle):
            cycle(forward=bool(forward))
        return True

    def _route_dimension_keys(self, watched, event, kind) -> bool:
        """Esc, Enter, Alt+Enter, and Alt+R while Dimension is the tool.

        Tab is ``_route_tab``. The value box keeps both directions.
        While placing, Tab steps forward and Shift+Tab steps backward.
        """
        viewport = getattr(self._window, '_viewport', None)
        if viewport is None or not getattr(viewport, 'smart_dimension', False):
            return False
        if kind not in (QEvent.Type.KeyPress, QEvent.Type.ShortcutOverride):
            return False
        in_box = self._dimension_box_focused(watched)
        if not in_box and self._typing_key(watched):
            return False
        try:
            key = event.key()
        except (AttributeError, RuntimeError):
            return False
        bare = _modifiers(event) & ~Qt.KeyboardModifier.KeypadModifier
        alt = bare == Qt.KeyboardModifier.AltModifier
        plain = bare == Qt.KeyboardModifier.NoModifier
        # ShortcutOverride is consumed so a leftover Alt+R menu
        # mnemonic cannot steal a deliberate reference toggle.
        # Run itself has no &R (#2993 item 4).
        override = kind == QEvent.Type.ShortcutOverride
        if plain and key == Qt.Key.Key_Escape:
            if override:
                event.accept()
                return True
            leave = getattr(self._window, '_smart_dimension_escape', None)
            return bool(callable(leave) and leave())
        if plain and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if override:
                event.accept()
                return True
            commit = getattr(self._window, '_smart_dimension_commit', None)
            if callable(commit):
                commit()
            return True
        if alt and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if override:
                event.accept()
                return True
            everywhere = getattr(self._window, '_smart_dimension_alt_enter', None)
            if callable(everywhere):
                everywhere()
            return True
        if alt and key == Qt.Key.Key_R:
            if override:
                event.accept()
                return True
            reference = getattr(self._window, '_smart_dimension_alt_r', None)
            if callable(reference):
                reference()
            return True
        return False

    def _route_sketch_letter(self, watched, event, kind, command: str) -> bool:
        """A sketch letter, only while a plane is sitting and nobody is typing.

        L, R, C, and A call the draw tools. D starts Dimension.
        T arms Trim, E arms Extend. Auto-repeat is swallowed so a
        held key does not restart the tool.
        """
        if kind != QEvent.Type.KeyPress:
            return False
        if self._typing_key(watched):
            return False
        if self._drawing_document():
            return False
        viewport = getattr(self._window, '_viewport', None)
        if viewport is None or getattr(viewport, 'sketch_plane', None) is None:
            return False
        if _auto_repeat(event):
            return True
        if command == 'dimension':
            start = getattr(self._window, '_start_smart_dimension', None)
            return bool(callable(start) and start())
        if command in ('trim', 'extend'):
            start = getattr(self._window, '_set_sketch_trim_kind', None)
            if not callable(start):
                return False
            start(command)
            return True
        if command in ('line', 'rectangle', 'circle', 'arc'):
            flyout = getattr(self._window, '_set_sketch_flyout_tool', None)
            if callable(flyout):
                flyout(command)
                return True
        choose = getattr(self._window, '_set_sketch_tool', None)
        if not callable(choose):
            return False
        choose(command)
        return True

    def _route_dimension_wheel(self, watched, event) -> bool:
        if not self._dimension_box_focused(watched):
            return False
        session = getattr(self._window, '_smart_session', None)
        wheel = getattr(session, 'wheel', None)
        if not callable(wheel):
            return False
        try:
            delta = event.angleDelta().y()
        except (AttributeError, RuntimeError):
            return False
        if delta == 0:
            return False
        mods = _modifiers(event)
        wheel(
            1 if delta > 0 else -1,
            shift=bool(mods & Qt.KeyboardModifier.ShiftModifier),
            ctrl=bool(mods & Qt.KeyboardModifier.ControlModifier),
        )
        sync = getattr(self._window, '_sync_dimension_box', None)
        if callable(sync):
            sync()
        return True
