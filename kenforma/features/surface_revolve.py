"""
kenforma.features.surface_revolve
=================================
Self-registering plugin for ``kind='surface_revolve'`` (Monolith Burn-Down Wave 5).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING, Union

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode
    from kenforma.sketch import Sketch


def surface_revolve(
    self,
    sketch_or_func: Union['Sketch', object],
    angle=None,
    axis: str = 'Z',
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Revolve a sketch into an open surface body.

    The sketch may be open or closed. The profile is revolved as a
    wire (not a filled face) about a world axis through the origin
    (``'X'``, ``'Y'``, or ``'Z'``; default ``'Z'``), so an open
    line becomes one face of revolution and a closed profile
    becomes one face per off-axis segment with no caps. On-axis
    segments mint no name and the remaining ``side_<i>`` indices
    compact (``side_k`` is the k-th face-producing segment, not
    sketch segment k). ``angle`` defaults to a full turn and must
    be in (0°, 360°]. A positive angle is counter-clockwise about
    +axis by the right-hand rule. A closed profile at less than
    360° is an open shell with no caps, so ``knit(solid=True)``
    refuses it. The result is a surface body, not a solid.

        part.surface_revolve(profile, angle=90 * degree, axis='Z',
                             name='Dome')
    """
    from kenforma.part import FeatureNode
    from kenforma.part.surfaces import (
        BODY_KIND_SURFACE,
        NO_REVOLVE_SKETCH,
        SURFACE_REVOLVE_AXES,
        SURFACE_REVOLVE_BAD_ANGLE,
        SURFACE_REVOLVE_BAD_AXIS,
        _FULL_TURN_RAD,
        _finite_positive,
        refuse_surface_revolve_profile,
    )
    from kenforma.units import degree

    if angle is None:
        angle = 360 * degree
    angle_rad = self._to_si_angle(
        angle, _method='Part.surface_revolve', _arg_name='angle')
    if (angle_rad is None or not _finite_positive(angle_rad)
            or angle_rad > _FULL_TURN_RAD + 1e-12):
        raise ValueError(SURFACE_REVOLVE_BAD_ANGLE)
    axis_name = axis.upper() if isinstance(axis, str) else None
    if axis_name not in SURFACE_REVOLVE_AXES:
        raise ValueError(SURFACE_REVOLVE_BAD_AXIS)
    axis_dir = SURFACE_REVOLVE_AXES[axis_name]
    axis_point = (0.0, 0.0, 0.0)

    sk = self._resolve_sketch(sketch_or_func)
    if sk is None:
        raise TypeError(NO_REVOLVE_SKETCH)
    self._require_profile(
        sk, _method='Part.surface_revolve', _arg_name='sketch')
    refuse_surface_revolve_profile(sk, axis_dir, axis_point)

    feature_name = self._name_planar_feature(
        name, 'SurfaceRevolve', sketch_or_func,
        refs=(sketch_or_func,), verb='surface_revolve')

    node = FeatureNode(
        name=feature_name,
        kind='surface_revolve',
        params={
            'sketch': sk.name if sk else 'unknown',
            'angle_rad': float(min(angle_rad, _FULL_TURN_RAD)),
            'axis': axis_name,
            'axis_point': [0.0, 0.0, 0.0],
            'axis_dir': list(axis_dir),
            'body_kind': BODY_KIND_SURFACE,
        },
    )
    return self._register_feature(node)


def propagate_surface_revolve(reg, node, part):
    """A surface revolve names one ``side_<i>`` per face actually built."""
    from kenforma.geometry._propagation import _add, _stem, _surface_revolve_n_faces

    n_faces = _surface_revolve_n_faces(node, part)
    if n_faces is None:
        _add(reg, f'{_stem(node)}.face', node.name)
        return
    for i in range(n_faces):
        _add(reg, f'{_stem(node)}.side_{i}', node.name)


SURFACE_REVOLVE_SPEC = register_feature(FeatureSpec(
    kind='surface_revolve',
    part_method='surface_revolve',
    part_builder=surface_revolve,
    propagate=propagate_surface_revolve,
    occ_eval='kenforma.export._step.surfaces:build_surface_revolve',
    format_spec_shipped=True,
    modifies_faces=False,
))
