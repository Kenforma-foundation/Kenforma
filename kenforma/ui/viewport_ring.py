"""
kenforma.ui.viewport_ring
=========================
The six directions the radial menu offers, and always the same six.

No Qt import. U2 step 5, and the counterpart to
:mod:`kenforma.ui.context_menu`: **same state, and one of them varies on
purpose while the other must not.**

The defect this fixes
---------------------
``_viewport_ring_entries`` has carried this sentence since the ring
shipped: *"Mate mode and the named-face dock are always there, disabled
with a reason rather than dropped — a ring teaches directions, and
directions that move with the situation teach nothing."*

Two of the six obeyed it. The other four did not, and the result is
worse than a ring that merely changes size. Measured on `main` at
`2de0599`:

    no run, or an assembly with nothing picked
        mate_mode, named_faces                                    (2)
    an assembly with an instance picked
        mate_mode, named_faces, toggle_transparency, open         (4)
    a part run
        mate_mode, named_faces, drag_sketch_dimension, drag_feature (4)

So the third direction is **Transparent** in an assembly and **Drag
dimension** in a part editor, and the fourth is **Open** or **Drag
depth**. A ring exists so the hand can learn a direction and stop
reading. This one taught a direction and then changed what it meant —
which is not a ring that teaches nothing, it is a ring that misleads.

Fixed, here: six entries, always present, always in this order. Nothing
is removed — every command the ring could reach it can still reach — and
a direction that cannot be used says why, exactly as the two
well-behaved ones already did.

Why the menu is allowed to do the opposite
------------------------------------------
``context_menu`` drops what does not apply, and that is right for it:
a menu is read top to bottom, has no geometry to learn, and a dead row
is one the eye skips every time. The ring's whole value is the geometry.
The two rules disagree because the two shapes do, which is worth saying
out loud in both files rather than looking like an inconsistency.
"""

from __future__ import annotations

from typing import List

from kenforma.ui.context_menu import (
    KEY_DRAG_FEATURE, KEY_DRAG_SKETCH_DIMENSION, KEY_MATE_MODE,
    KEY_NAMED_FACES, KEY_OPEN, KEY_SKETCH_ARC, KEY_SKETCH_CIRCLE,
    KEY_SKETCH_EXIT, KEY_SKETCH_LINE, KEY_SKETCH_RECTANGLE,
    KEY_SKETCH_SMART_DIMENSION, KEY_SKETCH_TRIM, KEY_TOGGLE_TRANSPARENCY,
    MenuState, sketch_canvas_entries,
)
from kenforma.ui.radial_menu_model import RADIAL_GAP

#: The order is the ring's geometry. Changing it moves every direction
#: a user has learned, so it is a decision rather than a detail: append
#: rather than insert, and only up to ``radial_menu_model.MAX_ITEMS``.
RING_ORDER = (
    KEY_MATE_MODE,
    KEY_NAMED_FACES,
    KEY_DRAG_SKETCH_DIMENSION,
    KEY_DRAG_FEATURE,
    KEY_TOGGLE_TRANSPARENCY,
    KEY_OPEN,
)

#: Sketch ring, clockwise from north, one slot per compass point.
#: ``None`` is the inert northwest gap. UX owns this tuple: moving a
#: key moves that direction, and moving ``None`` moves the hole.
#: North, northeast, east, southeast, south, southwest, west, northwest.
SKETCH_RING_ORDER = (
    KEY_SKETCH_LINE,
    KEY_SKETCH_RECTANGLE,
    KEY_SKETCH_CIRCLE,
    KEY_SKETCH_ARC,
    KEY_SKETCH_SMART_DIMENSION,
    KEY_SKETCH_TRIM,
    KEY_SKETCH_EXIT,
    None,
)


def ring_entries(state: MenuState, *, has_instance: bool = False) -> List:
    """The six, in ``RING_ORDER``, each enabled or explained.

    ``has_instance`` is whether a part is selected in the viewport —
    the two instance commands need one, and the pick that would provide
    it is the window's to know.

    Every tooltip on a disabled entry names **what to do**, not what is
    wrong. "Run an assembly first (F5)" is a direction; "no assembly" is
    a complaint.
    """
    from kenforma.ui.radial_menu_model import RadialItem

    # A drawing document has no hold-ring. Part context is unchanged.
    if getattr(state, 'drawing_doc', False):
        return []

    if getattr(state, 'sketch_active', False):
        return sketch_ring_slots()

    entries = {
        KEY_MATE_MODE: RadialItem(
            key=KEY_MATE_MODE, label='Mate two faces',
            enabled=state.in_assembly,
            checked=state.mate_active,
            tooltip='' if state.in_assembly else 'Run an assembly first (F5)'),

        KEY_NAMED_FACES: RadialItem(
            key=KEY_NAMED_FACES, label='Named faces',
            checked=state.named_faces_open),

        KEY_DRAG_SKETCH_DIMENSION: RadialItem(
            key=KEY_DRAG_SKETCH_DIMENSION, label='Drag dimension',
            enabled=(not state.in_assembly
                     and state.draggable_sketch_dimension),
            checked=state.sketch_dimension_on,
            tooltip=_sketch_reason(state)),

        KEY_DRAG_FEATURE: RadialItem(
            key=KEY_DRAG_FEATURE,
            label=(f'Drag {state.draggable_parameter}'
                   if state.draggable_parameter and not state.in_assembly
                   else 'Drag depth'),
            enabled=not state.in_assembly and bool(state.draggable_parameter),
            checked=state.gizmo_on,
            tooltip=_feature_reason(state)),

        KEY_TOGGLE_TRANSPARENCY: RadialItem(
            key=KEY_TOGGLE_TRANSPARENCY, label='Transparent',
            enabled=has_instance,
            tooltip='' if has_instance else 'Click a part first'),

        KEY_OPEN: RadialItem(
            key=KEY_OPEN, label='Open this part',
            enabled=has_instance,
            tooltip='' if has_instance else 'Click a part first'),
    }
    return [entries[key] for key in RING_ORDER]


def sketch_ring_slots() -> list:
    """Eight compass slots while a sketch is sitting.

    The live directions are the same rows as the empty-canvas menu, so
    a disabled tool keeps the tooltip the menu already shows. The
    northwest slot is :data:`RADIAL_GAP`: no segment, no hit.
    """
    by_key = {item.key: item for item in sketch_canvas_entries()}
    slots = []
    for key in SKETCH_RING_ORDER:
        if key is None:
            slots.append(RADIAL_GAP)
        else:
            slots.append(by_key[key])
    return slots


def _sketch_reason(state: MenuState) -> str:
    """Why *Drag dimension* is dark, or '' when it is not.

    An assembly is named first and separately. It is not that this run
    happens to have no draggable dimension — an assembly run has no
    sketch tab at all, so the answer is a different run rather than a
    different selection, and saying "open a sketch tab" to someone
    looking at an assembly would send them hunting for one.
    """
    if state.in_assembly:
        return 'Open a part rather than an assembly'
    if not state.draggable_sketch_dimension:
        return ('Open a sketch tab whose profile carries a length or '
                'radius constraint')
    return ''


def _feature_reason(state: MenuState) -> str:
    """Why *Drag depth* is dark, or '' when it is not."""
    if state.in_assembly:
        return 'Open a part rather than an assembly'
    if not state.draggable_parameter:
        return ('Select a feature with a length — an extrude, a cut, a '
                'fillet, a chamfer or a linear pattern')
    return ''
