"""
kenforma.ui.sketch_reenter
==========================
Sit the overlay on an existing sketch feature. Does not write a sketch.

Edit Sketch on a history-list row uses this to recover the same
``SketchOnPlane`` Sketch on Face / Sketch on Plane already sit. A
missing plane is a Refusal, not a new ``@part.sketch``.
"""

from __future__ import annotations

from kenforma.geometry.sketch_frame import placed_sketch_frame
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_on_plane import (
    STANDARD_PLANES, place_on_frame, place_on_identifier, place_on_offset,
    place_on_standard,
)

HOST_HANDLE = '{name} sits on a datum or host handle this cannot re-enter.'
HOST_HANDLE_FIX = (
    'Sit a new sketch on XY, XZ, YZ, an offset of those, or a '
    'named planar face.')


def _standard_key(name) -> str:
    text = str(name or '').strip()
    if not text:
        return ''
    folded = text.replace('_plane', '').replace(' plane', '').replace('_', '')
    folded = folded.upper()
    for standard in STANDARD_PLANES:
        if standard.plane == folded or standard.key == folded.lower():
            return standard.key
        if standard.plane.replace('_', '') == folded:
            return standard.key
    return ''


def placed_for_sketch_feature(part, feature):
    """The sitting frame for ``feature``, or why it cannot be re-entered."""
    if part is None or feature is None:
        return Refusal(
            'No sketch to edit.',
            'Select a sketch in the feature tree first.')
    kind = str(getattr(feature, 'kind', '') or '')
    if kind not in ('sketch', 'wrapped_section'):
        name = getattr(feature, 'name', '') or 'that feature'
        return Refusal(
            f'{name} is not a sketch.',
            'Edit Sketch sits on a sketch row.')
    params = getattr(feature, 'params', None) or {}
    plane_obj = params.get('plane_obj')
    source_face = getattr(plane_obj, 'source_face', None)
    source = source_face or params.get('plane')
    if source and '.' in str(source):
        return place_on_identifier(str(source), part)
    # A datum plane carries its own frame and leaves ``source_face``
    # empty. Sit on that frame — XY / XZ / YZ would drop the tilt.
    # K4 host handles and a frame that does not place stay refused.
    if source_face is None:
        name = getattr(feature, 'name', '') or 'that sketch'
        if getattr(plane_obj, 'source_kind', None) == 'host':
            return Refusal(
                HOST_HANDLE.format(name=name), HOST_HANDLE_FIX)
        has_frame = getattr(plane_obj, 'frame', None) is not None
        frame = placed_sketch_frame(plane_obj)
        if has_frame and frame is None:
            return Refusal(
                HOST_HANDLE.format(name=name), HOST_HANDLE_FIX)
        if frame is not None:
            ident = (
                getattr(plane_obj, 'name', None)
                or getattr(feature, 'name', None)
                or 'datum'
            )
            registered = any(
                str(getattr(plane, 'name', '') or '') == str(ident)
                for plane in getattr(part, 'datum_planes', ()) or ())
            return place_on_frame(
                str(ident), frame, registered=registered)
    plane_enum = getattr(getattr(plane_obj, 'plane', None), 'value', None)
    key = (
        _standard_key(plane_enum)
        or _standard_key(getattr(plane_obj, 'name', None))
        or _standard_key(params.get('plane'))
    )
    if not key:
        name = getattr(feature, 'name', '') or 'that sketch'
        return Refusal(
            f'{name} has no plane this can sit on.',
            'Sit the sketch on XY, XZ, YZ, an offset of those, or a '
            'named planar face.')
    offset = params.get('plane_offset')
    if offset is None:
        offset = getattr(plane_obj, 'offset', 0.0)
    try:
        offset_si = float(offset or 0.0)
    except (TypeError, ValueError):
        offset_si = 0.0
    if abs(offset_si) > 1e-12:
        return place_on_offset(key, offset_si)
    return place_on_standard(key)
