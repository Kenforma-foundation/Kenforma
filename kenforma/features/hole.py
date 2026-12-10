"""
kenforma.features.hole
======================
Self-registering plugin for ``Part.hole`` (Monolith Burn-Down Wave 24).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional, Union

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode, ReferencePlane


def hole(
    self,
    plane: Optional['ReferencePlane'] = None,
    center: object = None,
    kind: str = 'simple',
    size: object = 'M8',
    through: bool = False,
    depth: Union[float, object] = None,
    thread: Optional[str] = None,
    hand: Optional[str] = None,
    left_handed: Optional[bool] = None,
    direction: Optional[str] = None,
    name: Optional[str] = None,
    fit: Optional[str] = None,
    face: object = None,
    at: object = None,
    length: Union[float, object] = None,
    angle: Union[float, object] = None,
    stack: object = None,
) -> 'FeatureNode':
    """A parametric Hole Wizard feature: type, size, and thread on one call.

    Supports ``simple``, ``tapped``, ``counterbore``, ``countersink``,
    ``slot``, ``counterbore_slot``, ``countersink_slot``, and ``advanced``
    stacked holes.
    """
    from kenforma.hole import (
        ADVANCED_HOLE_KIND,
        HOLE_WIZARD_KINDS,
        SLOT_HOLE_KINDS,
    )
    from kenforma.part._hole import (
        COUNTERBORE_SUFFIX,
        COUNTERSINK_SUFFIX,
        _HOLE_PREFIX,
        derived_feature_name,
    )
    from kenforma.units import Q_

    plane, center = self._resolve_hole_entry(
        plane, center, face=face, at=at)
    self._require_entry_plane(
        plane, _method='Part.hole',
        _what='the hole enters through')
    cut_dir = self._entry_cut_direction(plane, direction)

    kind = (kind or 'simple').strip().lower()
    if kind not in HOLE_WIZARD_KINDS:
        raise ValueError(
            f"Unknown hole kind {kind!r}. "
            f"Use {', '.join(HOLE_WIZARD_KINDS)}."
        )
    if kind == ADVANCED_HOLE_KIND:
        return self._cut_advanced_hole(
            plane, center, stack=stack, through=through, depth=depth,
            thread=thread, hand=hand, left_handed=left_handed,
            direction=cut_dir, name=name, fit=fit,
            length=length, angle=angle,
        )
    if length is not None and kind not in SLOT_HOLE_KINDS:
        raise ValueError(
            "length= is only valid for slot kinds "
            f"({', '.join(SLOT_HOLE_KINDS)})."
        )
    if stack is not None:
        raise ValueError(
            "stack= is only valid for kind='advanced'."
        )
    spec = self._resolve_hole_spec(
        size, kind=kind, thread=thread, fit=fit)
    u = self._units

    depth_amb, depth_si, cut_depth_amb = self._hole_depths(
        plane, spec=spec, through=through, depth=depth,
        direction=cut_dir)

    feature_name = name or self._auto_name(
        f"{_HOLE_PREFIX.get(kind, 'Hole')}_{spec['size_token']}")

    if kind in SLOT_HOLE_KINDS:
        return self._cut_slot_hole(
            plane, center, kind=kind, spec=spec,
            through=through, depth_si=depth_si,
            cut_depth_amb=cut_depth_amb, cut_dir=cut_dir,
            feature_name=feature_name, length=length, angle=angle,
            hand=hand, left_handed=left_handed,
        )

    if kind == 'tapped':
        node = self.thread_hole(
            plane=plane,
            center=center,
            spec=spec['thread_name'],
            depth=Q_(depth_amb, u.length),
            through=through,
            blind=not through,
            chamfer=True,
            hand=hand,
            left_handed=left_handed,
            direction=cut_dir,
            name=feature_name,
        )
        self._stamp_hole_params(
            node, spec=spec, through=through, depth_si=depth_si,
            extra={'hole_composed': 'thread_hole'})
        self._rebuild_face_registry()
        return node

    if hand is not None or left_handed is not None:
        raise ValueError(
            "hand= / left_handed= is only valid for kind='tapped'. "
            "Simple / counterbore / countersink holes are not threads."
        )

    cx, cy = self._extract_center(center, _method='Part.hole')
    bore_radius_amb = spec['bore_amb'] / 2.0

    if kind == 'counterbore':
        self._cut_hole_circle(
            plane, cx, cy, spec['cbore_dia_amb'] / 2.0,
            spec['cbore_depth_amb'],
            name=derived_feature_name(feature_name, COUNTERBORE_SUFFIX),
            hole_role='counterbore',
            direction=cut_dir,
        )
    elif kind == 'countersink':
        self._cut_hole_circle(
            plane, cx, cy, spec['csk_dia_amb'] / 2.0,
            spec['csk_depth_amb'],
            name=derived_feature_name(feature_name, COUNTERSINK_SUFFIX),
            hole_role='countersink',
            extra=self._countersink_viewport_params(spec),
            direction=cut_dir,
        )

    bore = self._cut_hole_circle(
        plane, cx, cy, bore_radius_amb, cut_depth_amb,
        name=feature_name,
        hole_role='bore',
        direction=cut_dir,
    )
    extra = {}
    if kind == 'countersink':
        extra.update(self._countersink_viewport_params(spec))
    self._stamp_hole_params(
        bore, spec=spec, through=through, depth_si=depth_si,
        extra=extra)
    self._rebuild_face_registry()
    return bore


HOLE_SPEC = register_feature(FeatureSpec(
    kind='hole',
    part_method='hole',
    part_builder=hole,
    propagate=None,
    occ_eval=None,
    format_spec_shipped=False,
    modifies_faces=False,
))
