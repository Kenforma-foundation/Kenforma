"""
kenforma.features.snap_hook
===========================
Self-registering plugin for ``kind='snap_hook'`` (Monolith Burn-Down Wave 1).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def snap_hook(
    self,
    face,
    at,
    width,
    height,
    depth,
    lip,
    *,
    hook_height=None,
    name: Optional[str] = None,
) -> FeatureNode:
    """Fuse a cantilever snap hook onto a planar face.

    ``at`` is a 2-tuple of length Quantities in the *creating
    sketch* UV (sketch origin, not the predicted-face centroid) or
    a 3-tuple of world-XYZ Quantities. Hook +X / +Y are that
    sketch's ``ax_x`` / ``ax_y``, so a tilted sketch pins the
    overhang along the sketch +X. A side face whose sketch does
    not lie in the face plane, or a frameless face, is refused.
    The same origin and axes are stored for the OCC build. The
    hook footprint must lie on the face.

        part.snap_hook(
            'Pad.top', (10 * mm, 5 * mm),
            width=4 * mm, height=8 * mm,
            depth=2 * mm, lip=1.5 * mm,
        )
    """
    from kenforma.part import FeatureNode
    from kenforma.part._fastening import HOOK_TALLER_THAN_BODY, parse_at_components
    from kenforma.part.face_ops import collect_face_ids

    ids = collect_face_ids(self, face, method='snap_hook')
    at_si = parse_at_components(
        at, to_si=self._to_si_length, method='Part.snap_hook')
    width_si = self._positive_length(
        width, op='snap_hook', arg='width')
    height_si = self._positive_length(
        height, op='snap_hook', arg='height')
    depth_si = self._positive_length(
        depth, op='snap_hook', arg='depth')
    lip_si = self._positive_length(
        lip, op='snap_hook', arg='lip')
    if hook_height is None:
        hook_si = lip_si
    else:
        hook_si = self._positive_length(
            hook_height, op='snap_hook', arg='hook_height')
    if hook_si >= height_si:
        raise ValueError(HOOK_TALLER_THAN_BODY)

    feature_name = name if name is not None else self._next_auto_name(
        'SnapHook')
    frame = None
    for ident in ids:
        frame = self._snap_hook_frame(ident, feature_name)
        self._refuse_off_face_hook(
            ident, feature_name, frame, at_si,
            width_si=width_si, depth_si=depth_si,
        )

    at_world_si = self._at_world_from_frame(frame, at_si)
    if name is None:
        feature_name = self._auto_name('SnapHook')
    node = FeatureNode(
        name=feature_name,
        kind='snap_hook',
        params={
            'faces': ids,
            'at_si': [float(v) for v in at_si],
            'at_origin_si': [float(v) for v in frame['origin_si']],
            'at_u_si': [float(v) for v in frame['u']],
            'at_v_si': [float(v) for v in frame['v']],
            'at_normal_si': [float(v) for v in frame['normal']],
            'at_world_si': [float(v) for v in at_world_si],
            'width_si': float(width_si),
            'height_si': float(height_si),
            'depth_si': float(depth_si),
            'lip_si': float(lip_si),
            'hook_height_si': float(hook_si),
        },
    )
    return self._register_feature(node)


def propagate_snap_hook(reg, node, part):
    """Host names survive. Hook walls are unnamed this slice."""
    return list((node.params or {}).get('faces') or ())


SNAP_HOOK_SPEC = register_feature(FeatureSpec(
    kind='snap_hook',
    part_method='snap_hook',
    part_builder=snap_hook,
    propagate=propagate_snap_hook,
    occ_eval='kenforma.geometry.fastening:build_snap_hook',
    format_spec_shipped=True,
    modifies_faces=True,
))
