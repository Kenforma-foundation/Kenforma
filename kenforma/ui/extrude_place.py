"""
kenforma.ui.extrude_place
=========================
Which sketch Extruded Boss/Base will write ``part.extrude`` on.

No Qt. The window collects the sitting sketch, the feature-tree
current row, and the viewport highlight, then this module names
one FeatureNode or refuses. Identification is by object identity
(#3235): a name is only shown, never used to pick among sketches.
"""

from __future__ import annotations

from kenforma.ui.picking import Refusal


ASSEMBLY_REFUSAL = 'Extrudes belong on a part. Open the part, then place one.'

NO_SKETCH = (
    'Select a sketch first — Extruded Boss/Base writes part.extrude '
    'on that sketch.'
)
NO_SKETCH_FIX = (
    'Select one sketch in the feature tree or the viewport, or choose '
    'Extrude while that sketch is open.'
)

AMBIGUOUS = (
    'More than one sketch is selected. Select one sketch, then Extrude.'
)
AMBIGUOUS_SITTING = (
    'More than one sketch sits on this plane. Select one sketch in the '
    'feature tree, then Extrude.'
)

NOT_A_SKETCH = (
    '{name} is not a sketch. Select a sketch, then Extrude.'
)


def is_user_sketch(feature) -> bool:
    """True for a sketch the user wrote, not a hole/flange helper."""
    if feature is None:
        return False
    if str(getattr(feature, 'kind', '') or '') != 'sketch':
        return False
    method = getattr(feature, 'method', '') or ''
    return method != 'internal'


def user_sketches(part) -> tuple:
    """User sketch nodes on ``part``, in tree order."""
    if part is None:
        return ()
    return tuple(
        feature for feature in (getattr(part, 'features', ()) or ())
        if is_user_sketch(feature)
    )


def sketches_on_placed_plane(part, placed) -> tuple:
    """User sketch nodes whose plane is ``placed``, in tree order.

    Matches by plane identity (name + offset, or face handle), not
    the overlay label. Two hits mean Extrude must refuse rather than
    guess; the #3378 pin is what names one sketch on that plane.
    """
    if part is None or placed is None:
        return ()
    from kenforma.ui.sketch_draw import (
        face_handle, plane_name, plane_offset_si,
    )

    handle = face_handle(placed)
    want_plane = None if handle else plane_name(placed)
    want_offset = 0.0 if want_plane is None else float(plane_offset_si(placed))
    found = []
    for feature in user_sketches(part):
        params = getattr(feature, 'params', None) or {}
        sketch = params.get('sketch')
        if sketch is None or isinstance(sketch, str):
            continue
        plane_obj = params.get('plane_obj')
        if handle is not None:
            source = getattr(plane_obj, 'source_face', None)
            if source == handle or params.get('plane') == handle:
                found.append(feature)
            continue
        if want_plane is None:
            continue
        plane = getattr(sketch, 'plane', None)
        value = getattr(plane, 'value', plane)
        if str(value) != str(want_plane):
            continue
        offset = float(params.get('plane_offset') or 0.0)
        if abs(offset - want_offset) > 1e-9:
            continue
        found.append(feature)
    return tuple(found)


def sketch_nodes_for_ids(part, identities) -> 'tuple | Refusal':
    """Resolve overlay / viewport identities to live sketch nodes.

    ``identities`` is a sequence of FeatureNode objects (preferred)
    or kernel-resolved names the overlay already stored. A name that
    matches more than one live sketch is a refusal — never a guess.
    """
    if not identities:
        return ()
    live = list(user_sketches(part))
    found = []
    seen = set()
    for item in identities:
        if item is None:
            continue
        if not isinstance(item, str):
            node = item if is_user_sketch(item) else None
            if node is None:
                continue
            key = id(node)
            if key not in seen:
                seen.add(key)
                found.append(node)
            continue
        # Overlay highlight is a kernel-resolved name. More than one
        # live sketch with that name is a collision — refuse, do not
        # pick the first.
        matches = [
            node for node in live
            if getattr(node, 'name', None) == item
        ]
        if len(matches) > 1:
            return Refusal(AMBIGUOUS)
        if len(matches) == 1:
            node = matches[0]
            key = id(node)
            if key not in seen:
                seen.add(key)
                found.append(node)
    return tuple(found)


def resolve_extrude_sketch(
    *,
    sitting=None,
    sitting_ambiguous: bool = False,
    tree_node=None,
    viewport_nodes=(),
):
    """One sketch FeatureNode, or why Extrude will not guess.

    Sitting (the open sketch) wins when it is uniquely identified.
    Otherwise the tree current row, then a single viewport highlight.
    """
    if sitting_ambiguous:
        return Refusal(AMBIGUOUS_SITTING)
    if sitting is not None:
        if not is_user_sketch(sitting):
            name = getattr(sitting, 'name', '') or 'that feature'
            return Refusal(NOT_A_SKETCH.format(name=name))
        return sitting
    if tree_node is not None:
        if not is_user_sketch(tree_node):
            name = getattr(tree_node, 'name', '') or 'that feature'
            return Refusal(NOT_A_SKETCH.format(name=name))
        return tree_node
    nodes = []
    seen = set()
    for node in viewport_nodes or ():
        if not is_user_sketch(node):
            continue
        key = id(node)
        if key in seen:
            continue
        seen.add(key)
        nodes.append(node)
    if len(nodes) == 1:
        return nodes[0]
    if len(nodes) > 1:
        return Refusal(AMBIGUOUS)
    return Refusal(NO_SKETCH, NO_SKETCH_FIX)
