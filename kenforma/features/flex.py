"""
kenforma.features.flex
======================
Self-registering plugin for ``kind='flex'`` (Monolith Burn-Down Wave 2).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

import math
from typing import Optional, TYPE_CHECKING

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def flex(
    self,
    body,
    mode,
    *,
    trim_planes,
    angle=None,
    factor=None,
    distance=None,
    deflection=None,
    axis=None,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Warp a solid between two trim planes (SolidWorks Flex).

    ``mode`` is ``'bend'``, ``'twist'``, ``'taper'``, or
    ``'stretch'``. Each mode takes one driving kwarg and refuses
    the others:

    * bend / twist — ``angle=`` (angle Quantity)
    * taper — ``factor=`` (positive dimensionless number)
    * stretch — ``distance=`` (length Quantity)

    ``trim_planes`` is a pair of parallel, distinct planes
    (``part.XY_plane``, an ``offset_plane``, or a named planar
    face). The region between them is warped; material outside
    follows rigidly.

    ``deflection=`` is a positive length: the chord tolerance of
    the v1 faceted rebuild. The default is 0.5 % of the body AABB
    diagonal. At authoring the stand-in diagonal is √3 × the
    trim-plane gap so the value is stored before OCC runs; the
    builder then uses the real AABB diagonal when the default
    was taken. The stored value is always positive.

    ``axis=`` is the bend / twist axis (**v**). Pass ``'X'`` /
    ``'Y'`` / ``'Z'``, a signed name, or a 3-vector. The default
    is the right-handed complement of the trim normal, preferring
    +X then +Y (so a +Z trim bends around +X). The axis must not
    be parallel to the trim-plane normal.

    Taper scales the far rigid region by ``factor`` (t=1) as well
    as the flex slab. Angle ``|θ| ≥ 360°`` is refused. A bend
    whose radius is smaller than the inner half-width is refused
    (self-fold), as is a 180–360° large-radius bend whose far
    section swings back into the unbent solid. Both are decided
    from the arguments and the body AABB at call time when that
    is enough; the feature is not registered. Degenerate taper
    or twist (zero cross-section about the axis) is refused.

    The result is flagged ``faceted=True``. Host face names are
    marked ``REMOVED``. Fillet, chamfer, shell, draft, and
    ``named_face`` after ``bend`` or ``twist`` raise
    ``FeatureBuildError``.

    New kwargs are stored only when set so a part that never
    called ``flex`` serializes as before. ``faceted`` and
    ``deflection_si`` are always stored on a flex node.
    """
    from kenforma.part import FeatureNode
    from kenforma.part.flex import (
        ANGLE_MODES,
        ANGLE_WRAP,
        DISTANCE_MODE,
        FACTOR_MODE,
        FLEX_KIND,
        KWARG_NOT_FOR_MODE,
        MISSING_ANGLE,
        MISSING_DISTANCE,
        MISSING_FACTOR,
        NONPOSITIVE_DEFLECTION,
        STRETCH_INVERT,
        TRIM_COUNT,
        ZERO_ANGLE,
        ZERO_DISTANCE,
        _PLANE_SEP_SI,
        angle_wraps,
        default_deflection_si,
        normalize_mode,
        orient_trim_pair,
        refuse_authored_bend,
        resolve_body_name,
        resolve_flex_axis,
        resolve_trim_plane,
        taper_factor,
    )

    feature_name = name or self._next_auto_name('Flex')
    key = normalize_mode(mode)
    body_name = resolve_body_name(self, body)

    if key in ANGLE_MODES:
        if factor is not None:
            raise TypeError(
                KWARG_NOT_FOR_MODE.format(mode=key, kwarg='factor'))
        if distance is not None:
            raise TypeError(
                KWARG_NOT_FOR_MODE.format(mode=key, kwarg='distance'))
        if angle is None:
            raise TypeError(MISSING_ANGLE.format(mode=key))
        angle_si = self._to_si_angle(
            angle, _method='Part.flex', _arg_name='angle')
        if (angle_si is None
                or not math.isfinite(angle_si)
                or abs(angle_si) < 1e-12):
            raise ValueError(ZERO_ANGLE.format(name=feature_name))
        if angle_wraps(angle_si):
            raise ValueError(ANGLE_WRAP.format(name=feature_name))
    elif key == FACTOR_MODE:
        if angle is not None:
            raise TypeError(
                KWARG_NOT_FOR_MODE.format(mode=key, kwarg='angle'))
        if distance is not None:
            raise TypeError(
                KWARG_NOT_FOR_MODE.format(mode=key, kwarg='distance'))
        if factor is None:
            raise TypeError(MISSING_FACTOR)
        taper_factor(factor)
    else:
        if angle is not None:
            raise TypeError(
                KWARG_NOT_FOR_MODE.format(mode=key, kwarg='angle'))
        if factor is not None:
            raise TypeError(
                KWARG_NOT_FOR_MODE.format(mode=key, kwarg='factor'))
        if distance is None:
            raise TypeError(MISSING_DISTANCE)
        distance_si = self._to_si_length(
            distance, _method='Part.flex', _arg_name='distance')
        if (distance_si is None
                or not math.isfinite(distance_si)
                or abs(distance_si) < 1e-12):
            raise ValueError(ZERO_DISTANCE.format(name=feature_name))

    if not (isinstance(trim_planes, (list, tuple))
            and len(trim_planes) == 2):
        raise TypeError(TRIM_COUNT.format(value=trim_planes))

    o1, n1, lab1 = resolve_trim_plane(
        self, trim_planes[0], label='trim_planes[0]',
        feature_name=feature_name)
    o2, n2, lab2 = resolve_trim_plane(
        self, trim_planes[1], label='trim_planes[1]',
        feature_name=feature_name)
    o1, n1, o2, n2, sep = orient_trim_pair(
        o1, n1, o2, n2, name=feature_name)

    if key == DISTANCE_MODE:
        distance_si = float(distance_si)
        if sep + distance_si <= _PLANE_SEP_SI:
            raise ValueError(STRETCH_INVERT.format(name=feature_name))

    axis_vec = resolve_flex_axis(axis, n1, name=feature_name)
    if key == 'bend':
        refuse_authored_bend(
            self, body_name, feature_name, float(angle_si),
            o1, n1, float(sep), axis_vec)

    deflection_auto = deflection is None
    if deflection is None:
        deflection_si = default_deflection_si(sep)
    else:
        deflection_si = self._to_si_length(
            deflection, _method='Part.flex', _arg_name='deflection')
        if (deflection_si is None
                or not math.isfinite(deflection_si)
                or deflection_si <= 0.0):
            raise ValueError(NONPOSITIVE_DEFLECTION)

    params = {
        'body': body_name,
        'mode': key,
        'trim_origins_si': [list(o1), list(o2)],
        'trim_normals': [list(n1), list(n2)],
        'trim_planes': [lab1, lab2],
        'faceted': True,
        'deflection_si': float(deflection_si),
    }
    if deflection_auto:
        params['deflection_auto'] = True
    if axis_vec is not None:
        params['axis'] = [float(c) for c in axis_vec]
    if key in ANGLE_MODES:
        params['angle_si'] = float(angle_si)
    elif key == FACTOR_MODE:
        params['factor'] = taper_factor(factor)
    else:
        params['distance_si'] = float(distance_si)

    if not name:
        feature_name = self._auto_name('Flex')
    node = FeatureNode(name=feature_name, kind=FLEX_KIND, params=params)
    return self._register_feature(node)


def propagate_flex(reg, node, part):
    """Flex rebuilds a faceted mesh; host names do not survive.

    Every ACTIVE face is marked ``REMOVED``. Fillet, chamfer, shell,
    draft, and ``named_face`` after ``bend`` or ``twist`` then refuse
    with ``FeatureBuildError`` rather than retargeting onto facets.
    """
    from kenforma.geometry._propagation import _remove

    for face in list(reg.active_faces()):
        _remove(reg, face.identifier, node.name)
    return ()


FLEX_SPEC = register_feature(FeatureSpec(
    kind='flex',
    part_method='flex',
    part_builder=flex,
    propagate=propagate_flex,
    occ_eval='kenforma.geometry.flex:build_flex',
    format_spec_shipped=True,
    modifies_faces=True,
))
