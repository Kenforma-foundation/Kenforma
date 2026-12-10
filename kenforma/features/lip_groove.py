"""
kenforma.features.lip_groove
============================
Self-registering plugin for ``kind='lip_groove'`` (Monolith Burn-Down Wave 1).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def lip_groove(
    self,
    body_a,
    body_b,
    face,
    width,
    height,
    *,
    gap=None,
    lead=None,
    name: Optional[str] = None,
) -> FeatureNode:
    """Add an edge-loop lip on ``body_a`` and cut a matching groove
    in ``body_b``.

    The lip is the inward offset of the shared face's boundary
    loop, extruded with a lead angle. The OCC build edits
    ``current_solid`` directly on a cold walk: A and B are
    sub-solids identified by exact IsSame / IsPartner from their
    creating features. The groove is cut into B and the lip is
    fused onto A as separate solids. A fused A+B, a missing
    match, an ambiguous match, or a later feature on A or B
    that cannot be tracked is refused. A lip fuse that adds no
    volume is refused. Checkpoint resume is skipped.

    ``gap`` is a required non-negative length Quantity (``0 * mm``
    is allowed). An equal-footprint pair (A and B share the same
    outline) with ``gap>0`` is refused: the expanded groove
    would leave B. Bodies that do not touch, a face that is not
    on ``body_a``, or a face that is not shared, are refused.

        part.lip_groove(
            'Base', 'Lid', 'Base.top',
            width=4 * mm, height=2 * mm, gap=0.2 * mm,
        )
    """
    from kenforma.part import FeatureNode
    from kenforma.part._fastening import (
        DEFAULT_LEAD_RAD,
        LIP_GROOVE_BAD_LEAD,
        LIP_GROOVE_NEEDS_BODIES,
        LIP_GROOVE_SAME_BODY,
        _finite,
    )

    if body_a is None or body_b is None:
        raise TypeError(LIP_GROOVE_NEEDS_BODIES)
    lip_body = self._resolve_fastening_body(body_a)
    groove_body = self._resolve_fastening_body(body_b)
    if lip_body is groove_body or lip_body.name == groove_body.name:
        raise ValueError(LIP_GROOVE_SAME_BODY.format(body=lip_body.name))

    named = self._resolve_lip_face(face)
    width_si = self._positive_length(
        width, op='lip_groove', arg='width')
    height_si = self._positive_length(
        height, op='lip_groove', arg='height')
    gap_si = self._require_gap(gap)
    if lead is None:
        lead_rad = float(DEFAULT_LEAD_RAD)
    else:
        lead_rad = self._to_si_angle(
            lead, _method='Part.lip_groove', _arg_name='lead')
        if lead_rad is None or not _finite(lead_rad) or float(lead_rad) < 0.0:
            raise ValueError(LIP_GROOVE_BAD_LEAD)
        lead_rad = float(lead_rad)

    feature_name = name if name is not None else self._next_auto_name(
        'LipGroove')
    plane = self._require_lip_plane(named, feature_name)
    self._refuse_apart_bodies(lip_body, groove_body)
    mate = self._refuse_wrong_or_unshared_face(
        named, plane, lip_body, groove_body)
    self._refuse_bad_lip_loops(
        plane, mate, width_si=width_si, height_si=height_si,
        gap_si=gap_si, lead_rad=lead_rad, body_b=groove_body.name)

    if name is None:
        feature_name = self._auto_name('LipGroove')
    node = FeatureNode(
        name=feature_name,
        kind='lip_groove',
        params={
            'body_a': lip_body.name,
            'body_b': groove_body.name,
            'faces': [named.identifier],
            'loop_mm': [list(p) for p in plane['loop_mm']],
            'b_loop_mm': [list(p) for p in mate['loop_mm']],
            'normal': [float(v) for v in plane['normal']],
            'width_si': float(width_si),
            'height_si': float(height_si),
            'gap_si': float(gap_si),
            'lead_rad': float(lead_rad),
        },
        children=[lip_body, groove_body],
    )
    return self._register_feature(node)


def propagate_lip_groove(reg, node, part):
    """Host names survive. Lip and groove walls are unnamed this slice."""
    return list((node.params or {}).get('faces') or ())


LIP_GROOVE_SPEC = register_feature(FeatureSpec(
    kind='lip_groove',
    part_method='lip_groove',
    part_builder=lip_groove,
    propagate=propagate_lip_groove,
    occ_eval='kenforma.geometry.fastening:build_lip_groove',
    format_spec_shipped=True,
    modifies_faces=True,
))
