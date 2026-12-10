"""
kenforma/ui/tree_pick_selection.py
==================================
A tree row click *is* the selection.

Before this, a feature-tree or assembly-tree click left
``window.selection`` holding whatever face the user last picked in 3D,
so the tree and the viewport kept two selections and every Ctrl+K
dialog that seeds from ``window.selection`` (Bolt, Width / Symmetric /
Path Mate, Vent, Mounting boss) seeded from a stale 3D pick. SolidWorks,
NX and Fusion keep one selection: clicking a tree row replaces it.

:func:`share_tree_pick` is that rule. The window calls it from its two
tree-click handlers. The row itself (``_selected_feature_name`` /
``_selected_instance_name``) is what is now selected, so the 3D face
picks, their highlight, and the edge handle a face pick named are
dropped. A 3D pick never comes through here: the viewport mirrors a 3D
pick onto the tree quietly (``select_solid`` / ``select_instance``
without ``announce``).

An assembly-tree pick also moves the 3D whole-instance tint onto the
picked instance (#4241 F1): before, the tint stayed on the instance
the user last picked in 3D while the tree named another one, so the
viewport and the tree disagreed. A row that is not a top-level
instance (a sub-assembly row) drops the tint. A feature-tree pick drops
the instance tint too and names the feature on the status line (#4246
UXC F1): the feature is now the one selection, so a body tint and a
``Selected: B`` left from the last instance pick would name a part the
user no longer has selected. In a part run the feature's own faces
light up instead (l39_260, #4256 FU(b) slice 2): every ACTIVE named
face the feature created goes to the GL widget's ``set_highlight_faces``
in the selected-face colour, capped at 16 by the widget. A feature with
no face that can be placed, and any feature pick in an assembly run
(the tree names no owning instance), tints nothing.

A feature-tree pick also drops the window's instance and face handles
(#4256 UXC F1, F2): ``_selected_instance_name``,
``_selected_face_identifier`` and the 3D instance picks. Width / Path /
Symmetric Mate, Ctrl+K and Move seed from those, so a leftover would
seed a part the viewport and the status line no longer show. A tree
pick that drops a 3D face pick drops that face's identifier with it.

No Qt import; a bare host object works, which is what the pure tests
use.
"""

from __future__ import annotations

_CHROME_HOOKS = ('_clear_highlight', '_push_multi_tint',
                 '_refresh_selection_toolbar')


def share_tree_pick(window, name, *, feature: bool | None = None) -> bool:
    """Make a tree pick of ``name`` the one selection.

    Returns whether a 3D face selection was dropped. An empty ``name``
    (the tree lost its row) changes nothing: losing a row is not a new
    pick. A tree pick with no faces selected repaints nothing, except
    that an assembly-tree pick always moves the instance tint to the
    picked row and a feature-tree pick always drops it
    (:func:`_tint_tree_instance`).

    ``feature`` says which tree the pick came from. ``None`` infers it:
    the window names an assembly-tree row in ``_selected_instance_name``
    before calling, so any other name is a feature row (#4256 UI FU:
    a caller that knows should pass it).
    """
    if window is None or not str(name or '').strip():
        return False
    if feature is None:
        feature = name != getattr(window, '_selected_instance_name', None)
    selection = getattr(window, 'selection', None)
    clear = getattr(selection, 'clear', None)
    dropped = bool(callable(clear) and clear())
    instances = bool(feature and _drop_instance_handles(window))
    if dropped:
        # The edge a face pick named goes with that face: Fillet /
        # Chamfer would otherwise act on an edge of a face that is no
        # longer picked. So does the face's identifier.
        window._selected_edge_identifier = ''
        window._selected_edge_identifiers = ()
        window._selected_face_identifier = ''
        window._multi_edge_gesture = False
    if dropped or instances:
        for hook in _CHROME_HOOKS:
            fn = getattr(window, hook, None)
            if callable(fn):
                fn()
    _tint_tree_instance(window, name, feature)
    return dropped


def _drop_instance_handles(window) -> bool:
    """A feature row is the one selection: no instance or face is.

    Returns whether 3D instance picks were dropped (their multi-tint
    chrome then needs a repaint).
    """
    window._selected_instance_name = ''
    window._selected_face_identifier = ''
    picks = getattr(window, 'instance_selection', None)
    clear = getattr(picks, 'clear', None)
    return bool(callable(clear) and clear())


def _tint_tree_instance(window, name, feature: bool) -> None:
    """Put the 3D whole-instance tint on an assembly-tree pick.

    The window names an assembly-tree row in ``_selected_instance_name``
    before calling :func:`share_tree_pick`; a feature-tree pick names
    ``_selected_feature_name`` instead. For an instance row the index is
    the row's position in ``assembly.instances`` (see
    ``face_inspect.instance_index``); a row that is not a top-level
    instance gets -1, which drops a stale tint. A feature row gets -1
    and the status line names the feature. The GL widget's
    ``partSelected`` is blocked: the tree already shows the row, and the
    3D->tree mirror would clear it for -1.
    """
    if feature:
        _say_selected(window, name)
    gl_of = getattr(window, '_gl', None)
    gl = gl_of() if callable(gl_of) else None
    setter = getattr(gl, 'set_selected_instance', None)
    if not callable(setter):
        return
    if feature:
        idx = None
    else:
        from kenforma.ui.face_inspect import instance_index
        assembly = getattr(getattr(window, '_mate_result', None),
                           'assembly', None)
        idx = instance_index(assembly, name)
    block = getattr(gl, 'blockSignals', None)
    was = block(True) if callable(block) else None
    try:
        if not (feature and _light_feature_faces(window, gl, name)):
            setter(-1 if idx is None else idx)
    except (AttributeError, RuntimeError, TypeError):
        pass
    finally:
        if callable(block):
            block(bool(was))


def _feature_faces(part, name) -> list:
    """Identifiers of the ACTIVE named faces ``name`` created, in order."""
    named = getattr(part, 'named_faces', None)
    if not callable(named):
        return []
    try:
        faces = named()
    except Exception:
        # A part whose faces cannot be listed is not a reason to fail a
        # tree click; it tints nothing, as before.
        return []
    return [f.identifier for f in faces
            if getattr(f, 'created_by', None) == name
            and getattr(f, 'identifier', None)]


def _light_feature_faces(window, gl, name) -> bool:
    """Light a feature pick's faces in a part run. Whether any lit.

    A part run only: in an assembly run the feature tree names no
    owning instance, so there is nothing to put the faces on (Lead 2
    ruling (ii) on l39_252). The widget resolves each identifier, drops
    what it cannot place and caps the set; 0 lit means the caller
    drops the tint rather than leave a whole-part tint for a feature.
    """
    assembly = getattr(getattr(window, '_mate_result', None),
                       'assembly', None)
    part = getattr(window, '_last_part', None)
    light = getattr(gl, 'set_highlight_faces', None)
    if assembly is not None or part is None or not callable(light):
        return False
    faces = _feature_faces(part, name)
    if not faces:
        return False
    lit = light(None, faces)
    if 0 < lit < len(faces):
        # The widget caps the set (16) and drops what it cannot place;
        # say so, or a 20-face feature reads as wholly lit (#4274 UXC).
        _say_selected(window, name, lit=lit, total=len(faces))
    return lit > 0


def _say_selected(window, name, *, lit=None, total=None) -> None:
    """Name a feature-tree pick on the status line, as an instance pick is.

    ``Selected: TopRound (showing 16 of 20 faces)`` when only some of the
    feature's faces are lit.
    """
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_message', None)
    if callable(show):
        note = f' (showing {lit} of {total} faces)' if lit is not None else ''
        show(f'Selected: {name}{note}')


__all__ = ['share_tree_pick']
