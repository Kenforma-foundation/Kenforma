"""
kenforma.features.revolve
=========================
Self-registering plugin for ``kind='revolve'`` (Monolith Burn-Down Wave 21).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Optional

import pint

from kenforma.features.registry import FeatureSpec, register_feature
from kenforma.units import degree

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def revolve(
    self,
    sketch: object,
    name: Optional[str] = None,
    angle: object = None,
    axis: object = None,
    thin: object = None,
    angle2: object = None,
) -> 'FeatureNode':
    """Revolve a closed 2D profile around an axis (default Z).

    Supports partial revolution ``angle``, opposite-direction ``angle2``
    (``angle + angle2 <= 360°``), arbitrary ``axis``, and thin-feature
    wall thickness ``thin``.
    """
    from kenforma.part import (
        FeatureNode,
        REVOLVE_NEGATIVE_ANGLE2,
        REVOLVE_NONPOSITIVE_THIN,
        REVOLVE_PROFILE_CROSSES_AXIS,
        REVOLVE_SWEEP_EXCEEDS_360,
        REVOLVE_THIN_COLLAPSES_PROFILE,
        REVOLVE_THIN_NEEDS_POLYLINE,
        _check_revolve_axis_crossing,
    )

    thin_si = None
    if thin is not None:
        thin_si = self._to_si_length(
            thin, _method='Part.revolve', _arg_name='thin')
        if thin_si is not None and thin_si <= 0.0:
            raise ValueError(REVOLVE_NONPOSITIVE_THIN)

    angle2_rad = None
    angle2_deg = None
    if angle2 is not None:
        angle2_rad = self._to_si_angle(
            angle2, _method='Part.revolve', _arg_name='angle2')
        if angle2_rad is not None and angle2_rad < 0.0:
            raise ValueError(REVOLVE_NEGATIVE_ANGLE2)
        try:
            angle2_deg = float(angle2.to('degree').magnitude)
        except pint.errors.DimensionalityError:
            raise TypeError(
                "Part.revolve(angle2=...) requires an angle Quantity "
                "(e.g. 30 * degree); got a Quantity with non-angle "
                "dimensionality."
            )
        probe = 360 * degree if angle is None else angle
        if not hasattr(probe, 'to'):
            raise TypeError(
                f"Part.revolve(angle=...) requires an angle Quantity "
                f"(e.g. 360 * degree), got {type(probe).__name__}."
            )
        try:
            probe_deg = float(probe.to('degree').magnitude)
        except pint.errors.DimensionalityError:
            raise TypeError(
                "Part.revolve(angle=...) requires an angle Quantity "
                "(e.g. 360 * degree); got a Quantity with non-angle "
                "dimensionality."
            )
        if probe_deg + angle2_deg > 360.0 + 1e-12:
            raise ValueError(REVOLVE_SWEEP_EXCEEDS_360)

    if thin_si is not None:
        from kenforma.geometry._propagation import (
            thin_offset_is_invalid,
            thin_revolve_polyline_points,
        )
        sk_thin = self._require_profile(
            self._resolve_sketch(sketch),
            _method='Part.revolve', _arg_name='sketch')
        thin_pts = thin_revolve_polyline_points(sk_thin)
        if thin_pts is None:
            raise ValueError(REVOLVE_THIN_NEEDS_POLYLINE)
        if thin_offset_is_invalid(thin_pts, thin_si):
            raise ValueError(REVOLVE_THIN_COLLAPSES_PROFILE)

    feature_name = self._name_planar_feature(
        name, 'Revolve', sketch, refs=(sketch,), verb='revolve')
    sk = self._require_profile(
        self._resolve_sketch(sketch),
        _method='Part.revolve', _arg_name='sketch')

    if angle is None:
        angle = 360 * degree

    if not hasattr(angle, 'to'):
        raise TypeError(
            f"Part.revolve(angle=...) requires an angle Quantity "
            f"(e.g. 360 * degree), got {type(angle).__name__}."
        )
    try:
        angle_deg = float(angle.to('degree').magnitude)
    except pint.errors.DimensionalityError:
        raise TypeError(
            "Part.revolve(angle=...) requires an angle Quantity "
            "(e.g. 360 * degree); got a Quantity with non-angle "
            "dimensionality."
        )

    angle_rad = angle_deg * math.pi / 180.0

    axis_point = [0.0, 0.0, 0.0]
    axis_dir = [0.0, 0.0, 1.0]
    axis_name = 'Z'

    if axis is not None:
        axis_str = str(getattr(axis, 'name', None) or axis).upper()
        if 'X' in axis_str and 'Y' not in axis_str and 'Z' not in axis_str:
            axis_name = 'X'
            axis_dir = [1.0, 0.0, 0.0]
        elif 'Y' in axis_str and 'X' not in axis_str and 'Z' not in axis_str:
            axis_name = 'Y'
            axis_dir = [0.0, 1.0, 0.0]
        elif isinstance(axis, (list, tuple)) and len(axis) == 2:
            p_raw, d_raw = axis
            axis_point = [float(v) for v in p_raw[:3]]
            d = [float(v) for v in d_raw[:3]]
            mag = math.sqrt(sum(v * v for v in d))
            axis_dir = [v / mag for v in d]
            axis_name = 'CUSTOM'
        elif hasattr(axis, '__len__') and len(axis) == 3:
            d = [float(v) for v in axis[:3]]
            mag = math.sqrt(sum(v * v for v in d))
            axis_dir = [v / mag for v in d]
            axis_name = 'CUSTOM'
        else:
            axis_name = 'Z'
            axis_dir = [0.0, 0.0, 1.0]

    params = {
        'sketch': sk.name if sk else 'unknown',
        'angle_deg': angle_deg,
        'angle_rad': angle_rad,
        'z_offset': self._current_z_offset(),
        'axis': axis_name,
        'axis_point': axis_point,
        'axis_dir': axis_dir,
        'hollow': False,
    }
    if thin_si is not None:
        params['thin_si'] = float(thin_si)
    if angle2_rad is not None:
        params['angle2_rad'] = float(angle2_rad)
        params['angle2_deg'] = float(angle2_deg)

    node = FeatureNode(
        name=feature_name,
        kind='revolve',
        params=params,
    )

    crossing_warnings = _check_revolve_axis_crossing(
        sk, axis_name, axis_dir, axis_point, feature_name,
    )
    if crossing_warnings:
        if thin_si is not None:
            raise ValueError(REVOLVE_PROFILE_CROSSES_AXIS)
        node.params['_axis_crossing_warnings'] = crossing_warnings

    return self._register_feature(node)


def propagate_revolve_plugin(reg, node, part):
    """Propagate named faces for ``kind='revolve'``."""
    from kenforma.geometry._propagation import propagate_revolve

    return propagate_revolve(reg, node, part)


def eval_revolve(evaluator, node, params, current_solid):
    """Lazy OCC evaluator hook for ``kind='revolve'``."""
    from kenforma.export._step.errors import FeatureBuildError

    hollow = bool(params.get('hollow', False))
    try:
        new_solid = evaluator._revolve(node, params)
    except FeatureBuildError:
        raise
    except Exception as exc:
        if hollow:
            raise FeatureBuildError(
                f"'{node.name}': cut_revolve tool failed to "
                f"build: {type(exc).__name__}: {exc}. Raised "
                f"as a build error rather than a warning "
                f"because a revolving cut that does not "
                f"happen must never pass for one that did."
            ) from exc
        raise
    evaluator._cache_seed_shape(
        node.name, new_solid, additive=not hollow, node=node)
    if hollow:
        if current_solid is None and evaluator._imported_shapes:
            try:
                return evaluator._cut_imported_bodies(node, new_solid)
            except FeatureBuildError:
                raise
            except Exception as exc:
                raise FeatureBuildError(
                    f"'{node.name}': cut_revolve of imported "
                    f"body failed: {type(exc).__name__}: "
                    f"{exc}."
                ) from exc
        cut = evaluator._cut(current_solid, new_solid)
        evaluator._warn_if_cut_removed_nothing(node, current_solid, cut)
        return cut
    return evaluator._fuse(current_solid, new_solid)


REVOLVE_SPEC = register_feature(FeatureSpec(
    kind='revolve',
    part_method='revolve',
    part_builder=revolve,
    propagate=propagate_revolve_plugin,
    occ_eval='kenforma.features.revolve:eval_revolve',
    format_spec_shipped=True,
    modifies_faces=False,
))
