"""Live PyQt6 wrappers after a toolbar or menu rebuild.

``QToolBar.clear`` and ``QMenu.clear`` delete child widgets on the C++
side. sip can still hand back the old Python wrapper from
``QToolBar.widgetForAction`` or from a cache the next time the bar is
filled. Calling a method on that wrapper is ``Fatal Python error:
Segmentation fault`` when sip does not know the C++ object is gone
(``sip.isdeleted`` is then False). That is the crash in
``_apply_history_button_focus`` (#3101, #3108, #3109) and in
``_refresh_undo_redo_actions`` → ``_editor_is_focused`` when
``_undo_focus_widget`` or ``QApplication.focusWidget()`` is already
gone (``tests/test_ui_extrude_place*`` on xdist gw0).

``sip.isdeleted`` only helps when sip *does* know (``sip.delete``, or
``deleteLater`` after events). It does not catch #3101 or CI
37156092458 (``setFocusPolicy`` during ``KenformaMainWindow.__init__``
on an interned ``widgetForAction`` wrapper). The protection is:
``qt_alive`` / ``apply_no_focus`` skip dead or interned-stale
wrappers, never keep a ``QToolButton`` across ``populate_toolbar``,
and resolve ``widgetForAction`` fresh when a lookup is still
required. Do not wrap ``QApplication.style()`` in a toolbar-parented
``QProxyStyle`` — tearing the toolbar down frees the app style.

Menus are the same lifetime question. ``addMenu(title)`` interned a
stale ``QMenu`` on #3109 (Export STEP) and hardware full 37094686485
(Edit Undo). ``add_owned_menu`` builds the ``QMenu`` in Python first.
``add_live_action`` skips a dead menu or action.

PyQt6's question is ``sip.isdeleted``. PySide's is
``shiboken6.isValid``. This module is that check for this tree.
"""

from __future__ import annotations


def _sip_module():
    try:
        from PyQt6 import sip
    except ImportError:
        return None
    return sip


def _shiboken_is_valid(obj):
    """``True`` / ``False`` from shiboken6, or ``None`` if it is absent."""
    try:
        from shiboken6 import isValid
    except ImportError:
        return None
    try:
        return bool(isValid(obj))
    except (AttributeError, TypeError, RuntimeError, ValueError):
        return None


def _sip_wrapper_alive(obj, sip) -> bool | None:
    """``True`` / ``False`` from sip, or ``None`` when sip does not wrap *obj*."""
    try:
        if sip.isdeleted(obj):
            return False
    except (AttributeError, TypeError, RuntimeError, ValueError):
        return None
    try:
        if not sip.unwrapinstance(obj):
            return False
    except (AttributeError, TypeError, RuntimeError, ValueError, SystemError):
        return False
    return True


def qt_alive(obj) -> bool:
    """True when *obj* still has a live C++ instance.

    ``None`` is dead. shiboken6 ``isValid`` and sip ``isdeleted`` /
    ``unwrapinstance`` are checked before any Qt method. A non-Qt
    object with no sip wrapper is treated as live only when a cheap
    attribute probe does not raise ``RuntimeError``.
    """
    if obj is None:
        return False
    shiboken = _shiboken_is_valid(obj)
    if shiboken is False:
        return False
    sip = _sip_module()
    if sip is not None:
        answered = _sip_wrapper_alive(obj, sip)
        if answered is not None:
            return answered
    probe = getattr(obj, 'objectName', None)
    if callable(probe):
        try:
            probe()
        except RuntimeError:
            return False
    return True


def live_qt(obj):
    """Return *obj* when it is a live C++ instance, else ``None``."""
    return obj if qt_alive(obj) else None


def toolbar_widget_for_action(toolbar, action):
    """``widgetForAction`` when both sides and the button are still live.

    Resolves the widget on every call. A cached ``QToolButton`` from an
    earlier ``addAction`` is the stale-wrapper crash.
    """
    if not qt_alive(toolbar) or not qt_alive(action):
        return None
    try:
        widget = toolbar.widgetForAction(action)
    except (AttributeError, RuntimeError, TypeError):
        return None
    return live_qt(widget)


def apply_no_focus(widget) -> bool:
    """Set ``NoFocus`` on a live widget. False if the wrapper was dead.

    CI 37156092458 segfaulted here on a ``widgetForAction`` wrapper
    sip had not marked deleted. Skip ``None`` and dead wrappers;
    do not let ``setFocusPolicy`` run on them.
    """
    if widget is None:
        return False
    button = live_qt(widget)
    if button is None:
        return False
    try:
        from PyQt6.QtCore import Qt
    except ImportError:
        return False
    try:
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    except (AttributeError, RuntimeError, TypeError, SystemError):
        return False
    return True


def apply_history_action_no_focus(toolbar, action) -> bool:
    """NoFocus on the tool button created for a history ``QAction``.

    Call this immediately after ``toolbar.addAction(action)``, while the
    button is guaranteed alive. A later pass may see a deleted wrapper.
    """
    return apply_no_focus(toolbar_widget_for_action(toolbar, action))


_HISTORY_ACTION_ATTRS = (
    '_undo_toolbar_action',
    '_redo_toolbar_action',
)


def history_toolbar_actions(window):
    """The Undo / Redo toolbar QActions, if they still exist."""
    found = []
    for name in _HISTORY_ACTION_ATTRS:
        action = getattr(window, name, None)
        if qt_alive(action):
            found.append(action)
    return tuple(found)


def add_owned_menu(parent, title, owner=None):
    """Create a ``QMenu`` in Python, then attach it.

    ``QMenuBar.addMenu(title)`` / ``QMenu.addMenu(title)`` builds the
    C++ menu first and lets sip intern a wrapper by address. After
    another window dies that address can still hold a stale wrapper —
    ``edit_menu.addAction(Undo)`` on hardware full 37094686485 and
    ``em.addAction(Export STEP)`` on #3109. Own the ``QMenu`` from
    birth, then ``addMenu(menu)``.
    """
    try:
        from PyQt6.QtWidgets import QMenu
    except ImportError:
        return None
    host = owner if owner is not None else parent
    menu = QMenu(title, host if qt_alive(host) else None)
    if qt_alive(parent):
        try:
            parent.addMenu(menu)
        except (AttributeError, RuntimeError, TypeError):
            pass
    return menu


def add_live_action(menu, action):
    """``addAction`` when both sides are still live. ``None`` if not."""
    if not qt_alive(menu) or not qt_alive(action):
        return None
    try:
        menu.addAction(action)
    except (AttributeError, RuntimeError, TypeError):
        return None
    return action


def is_history_toolbar_widget(window, widget) -> bool:
    """True when *widget* is a live Undo / Redo tool button (or child).

    ``widgetForAction`` is resolved fresh. A deleted button is not a
    history widget: comparing against it, or calling
    ``isAncestorOf``, is the same crash as ``setFocusPolicy``.
    """
    if not qt_alive(widget):
        return False
    tb = live_qt(getattr(window, '_toolbar', None))
    if tb is None:
        return False
    for action in history_toolbar_actions(window):
        button = toolbar_widget_for_action(tb, action)
        if button is None:
            continue
        if widget is button:
            return True
        ancestor = getattr(button, 'isAncestorOf', None)
        if callable(ancestor):
            try:
                if ancestor(widget):
                    return True
            except (AttributeError, RuntimeError, TypeError):
                continue
    return False
