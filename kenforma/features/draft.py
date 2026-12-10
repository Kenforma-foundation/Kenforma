"""
kenforma.features.draft
=======================
Self-registering plugin for ``kind='draft'`` (Monolith Burn-Down Wave 11).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

import math
from typing import Optional, TYPE_CHECKING

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def draft(
    self,
    faces,
    angle,
    direction: str = '+Z',
    neutral=None,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Tilt a named face, or a list of named faces, by a draft angle.

    The faces rotate about their intersection with a plane
    perpendicular to ``direction`` (the mould pull). Positive
    ``angle`` is OCC's sign: a +Z boss shrinks toward the free
    end. ``neutral`` is an optional named face or
    :class:`ReferencePlane` that stays put; omit it for the
    principal plane through the origin with ``direction`` as
    normal.

        part.draft('Boss.side_0', 2 * degree)
        part.draft(
            ['Boss.side_0', 'Boss.side_1',
             'Boss.side_2', 'Boss.side_3'],
            2 * degree, direction='+Z',
            neutral='Boss.bottom', name='Taper',
        )

    Identifiers are stored and resolved late — the same
    spelling fillet, chamfer, and shell openings use. A typo
    is still an error here, where the author can see it.
    """
    from kenforma.geometry.rounding_select import (
        identifier_of,
        parse_pull_direction,
    )
    from kenforma.part import FeatureNode
    from kenforma.part.flex import refuse_face_op_after_flex

    refuse_face_op_after_flex(self, 'draft')

    angle_si = self._to_si_angle(
        angle, _method='Part.draft', _arg_name='angle')
    if angle_si is None or abs(angle_si) < 1e-12:
        raise ValueError(
            "Part.draft(angle=...) needs a non-zero draft angle."
        )
    if abs(angle_si) >= math.pi / 2.0:
        raise ValueError(
            "Part.draft(angle=...) must be inside ±90 degrees — "
            "OCC cannot draft a face onto the pull direction."
        )

    try:
        parse_pull_direction(direction)
    except ValueError as exc:
        raise ValueError(
            f"Part.draft(direction=...) {exc}."
        ) from exc

    items = (list(faces)
             if isinstance(faces, (list, tuple, set))
             else [faces])
    if not items:
        raise TypeError(
            "Part.draft needs a named face or a non-empty list "
            "of named faces."
        )

    face_ids = []
    seen = set()
    for item in items:
        if isinstance(item, (list, tuple, set)):
            raise TypeError(
                "Part.draft(faces=...) takes named faces or "
                "identifiers, not a nested collection."
            )
        raw = identifier_of(item)
        named = self.named_face(raw)
        if named.identifier not in seen:
            seen.add(named.identifier)
            face_ids.append(named.identifier)

    params = {
        'faces':     face_ids,
        'angle_si':  angle_si,
        'direction': str(direction),
    }
    if neutral is not None:
        if hasattr(neutral, 'source_face') and neutral.source_face:
            params['neutral'] = str(neutral.source_face)
        elif hasattr(neutral, 'identifier'):
            named = self.named_face(neutral.identifier)
            params['neutral'] = named.identifier
        elif hasattr(neutral, 'plane'):
            kind = str(getattr(neutral.plane, 'value', neutral.plane))
            kind = kind.replace('_plane', '').upper()
            if kind not in ('XY', 'XZ', 'YZ'):
                raise ValueError(
                    "Part.draft(neutral=...) takes a named planar "
                    "face or an XY/XZ/YZ ReferencePlane."
                )
            params['neutral_kind'] = kind
            try:
                params['neutral_offset_si'] = float(neutral.offset or 0.0)
            except (TypeError, ValueError):
                params['neutral_offset_si'] = 0.0
        else:
            named = self.named_face(str(neutral))
            params['neutral'] = named.identifier

    feature_name = name or self._auto_name('Draft')
    node = FeatureNode(
        name   = feature_name,
        kind   = 'draft',
        params = params,
    )
    return self._register_feature(node)


def propagate_draft(reg, node, part):
    """A draft creates no names, and retires none."""
    return None


def eval_draft(evaluator, node, params, current_solid):
    """Lazy OCC evaluator hook for ``kind='draft'``."""
    if evaluator._draft_targets_import(params):
        return evaluator._draft_imported_bodies(node, params, current_solid)
    return evaluator._draft(node, params, current_solid)


DRAFT_SPEC = register_feature(FeatureSpec(
    kind='draft',
    part_method='draft',
    part_builder=draft,
    propagate=propagate_draft,
    occ_eval='kenforma.features.draft:eval_draft',
    format_spec_shipped=True,
    modifies_faces=True,
))
