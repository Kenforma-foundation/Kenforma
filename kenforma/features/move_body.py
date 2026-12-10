"""
kenforma.features.move_body
===========================
Self-registering plugin for ``kind='move_body'`` (Monolith Burn-Down Wave 4).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def move_body(
    self,
    body,
    translate=None,
    rotate=None,
    *,
    copy: bool = False,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Translate and/or rotate a named body.

    ``translate`` is ``(dx, dy, dz)`` length Quantities.
    ``rotate`` is ``(rx, ry, rz)`` angle Quantities, applied as
    ``R = Rx·Ry·Rz`` about the world origin (same convention as
    :meth:`set_pose`). ``copy=True`` keeps the original and adds
    the transformed solid as a new named body.

        part.move_body(pad, translate=(10 * mm, 0 * mm, 0 * mm))
        part.move_body('Pad', rotate=(0 * degree, 0 * degree, 90 * degree),
                       copy=True, name='Copy')
    """
    from kenforma.part import FeatureNode
    from kenforma.part.multibody import (
        BAD_COPY,
        BAD_ROTATE,
        BAD_TRANSLATE,
        MOVE_NEEDS_BODY,
        as_xyz_tuple,
        resolve_body_name,
    )

    if body is None:
        raise TypeError(MOVE_NEEDS_BODY)
    if not isinstance(copy, bool):
        raise TypeError(BAD_COPY)
    if not isinstance(body, str):
        self._require_live_feature(body)
    body_id = resolve_body_name(self, body, op='move_body')

    if translate is None:
        translate_si = (0.0, 0.0, 0.0)
    else:
        triple = as_xyz_tuple(translate)
        if triple is None:
            raise TypeError(BAD_TRANSLATE)
        translate_si = tuple(
            float(self._to_si_length(
                coord, _method='Part.move_body',
                _arg_name=f'translate[{axis}]'))
            for axis, coord in enumerate(triple)
        )

    if rotate is None:
        rotate_si = (0.0, 0.0, 0.0)
    else:
        triple = as_xyz_tuple(rotate)
        if triple is None:
            raise TypeError(BAD_ROTATE)
        rotate_si = tuple(
            float(self._to_si_angle(
                coord, _method='Part.move_body',
                _arg_name=f'rotate[{axis}]'))
            for axis, coord in enumerate(triple)
        )

    feature_name = name or self._auto_name('Copy' if copy else 'Move')
    params = {
        'body': body_id,
        'translate_si': translate_si,
        'rotate_si': rotate_si,
        'copy': bool(copy),
    }
    if copy:
        params['copy_name'] = feature_name
    node = FeatureNode(
        name=feature_name,
        kind='move_body',
        params=params,
    )
    return self._register_feature(node)


def propagate_move_body(reg, node, part):
    """A rigid body move keeps host names."""
    return None


MOVE_BODY_SPEC = register_feature(FeatureSpec(
    kind='move_body',
    part_method='move_body',
    part_builder=move_body,
    propagate=propagate_move_body,
    occ_eval='kenforma.geometry.multibody:build_move_body',
    format_spec_shipped=True,
    modifies_faces=True,
))
