"""
kenforma.features.split
=======================
Self-registering plugin for ``kind='split'`` (Monolith Burn-Down Wave 4).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def split(
    self,
    plane,
    *,
    body=None,
    names=None,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Split a body by a principal plane into two named bodies.

    Default names are ``{name}.positive`` (plane-normal side)
    and ``{name}.negative``. Pass ``names=('Left', 'Right')``
    to choose them. A plane that misses the body is refused
    at evaluate.

        part.split(part.YZ_plane, name='Halves')
        part.split(part.offset_plane(part.YZ_plane, 5 * mm),
                   names=('A', 'B'))
    """
    from kenforma.part import FeatureNode
    from kenforma.part.multibody import (
        BAD_SPLIT_NAMES,
        SPLIT_NAME_TAKEN,
        as_xyz_tuple,
        named_bodies,
        plane_kind_and_offset,
        resolve_body_name,
        unknown_body,
    )

    kind, offset_si = plane_kind_and_offset(plane)
    live = named_bodies(self)
    if body is None:
        if len(live) == 1:
            body_id = live[0]
        elif len(live) == 0:
            body_id = None
        else:
            raise ValueError(unknown_body('split', '', live))
    else:
        if not isinstance(body, str):
            self._require_live_feature(body)
        body_id = resolve_body_name(self, body, op='split')

    if names is None:
        preview = name or self._next_auto_name('Split')
        result_names = [
            f'{preview}.positive',
            f'{preview}.negative',
        ]
    else:
        pair = as_xyz_tuple(names, n=2)
        if pair is None:
            raise ValueError(BAD_SPLIT_NAMES)
        result_names = [str(pair[0]), str(pair[1])]
    if result_names[0] == result_names[1]:
        raise ValueError(SPLIT_NAME_TAKEN.format(name=result_names[0]))
    reserved = set(live)
    if body_id:
        reserved.discard(body_id)
    for result in result_names:
        if result in reserved:
            raise ValueError(SPLIT_NAME_TAKEN.format(name=result))

    feature_name = name or self._auto_name('Split')
    if names is None:
        result_names = [
            f'{feature_name}.positive',
            f'{feature_name}.negative',
        ]

    params = {
        'plane_kind': kind,
        'plane_offset_si': float(offset_si),
        'result_names': result_names,
    }
    if body_id:
        params['body'] = body_id
    source_face = None
    if getattr(plane, 'source_face', None):
        source_face = plane.source_face
    node = FeatureNode(
        name=feature_name,
        kind='split',
        params=params,
        plane_source_face=source_face,
    )
    return self._register_feature(node)


def propagate_split(reg, node, part):
    """Split publishes a stem per named half."""
    from kenforma.geometry._propagation import _add

    for ident in (node.params or {}).get('result_names') or ():
        _add(reg, f'{ident}.body', node.name)


SPLIT_SPEC = register_feature(FeatureSpec(
    kind='split',
    part_method='split',
    part_builder=split,
    propagate=propagate_split,
    occ_eval='kenforma.geometry.multibody:build_split',
    format_spec_shipped=True,
    modifies_faces=True,
))
