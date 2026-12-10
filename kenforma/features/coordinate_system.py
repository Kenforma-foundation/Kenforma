"""
kenforma.features.coordinate_system
===================================
Self-registering plugin for ``kind='coordinate_system'`` (Monolith Burn-Down Wave 13).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import CoordinateSystem


def coordinate_system(
    self,
    origin,
    *,
    x_axis=None,
    y_axis=None,
    z_axis=None,
    name: Optional[str] = None,
) -> 'CoordinateSystem':
    """A feature-tree coordinate system (SW 2026 §23.7).

    ``origin`` is a Quantity triple or a :class:`ReferencePoint`.
    Axis arguments are directions, :class:`ReferenceAxis` objects,
    or principal ``part.axis.X`` / ``Y`` / ``Z``. At least one
    axis is required; the frame is completed to a right-handed
    orthonormal triple.
    """
    from kenforma.geometry.reference import orthonormal_frame
    from kenforma.part import CoordinateSystem, ReferenceAxis

    csys_name = name or self._auto_name('CSys')
    origin_si = self._resolve_ref_point(
        origin, method='Part.coordinate_system', arg='origin')

    def _dir(value, arg):
        if value is None:
            return None
        if isinstance(value, ReferenceAxis):
            return tuple(float(c) for c in value.direction)
        if isinstance(value, str):
            found = (getattr(self, '_datum_axes', {}) or {}).get(value)
            if found is not None:
                return tuple(float(c) for c in found.direction)
        if isinstance(value, (list, tuple)) and len(value) == 3:
            comps = []
            for raw in value:
                if hasattr(raw, 'to'):
                    comps.append(float(self._to_si_length(
                        raw, _method='Part.coordinate_system',
                        _arg_name=arg)))
                else:
                    comps.append(float(raw))
            return tuple(comps)
        _origin, direction = self._resolve_ref_axis(
            value, method='Part.coordinate_system')
        return direction

    o, x, y, z = orthonormal_frame(
        origin_si,
        x_dir=_dir(x_axis, 'x_axis'),
        y_dir=_dir(y_axis, 'y_axis'),
        z_dir=_dir(z_axis, 'z_axis'),
    )
    params = {
        'origin_si': [float(c) for c in o],
        'x_dir': [float(c) for c in x],
        'y_dir': [float(c) for c in y],
        'z_dir': [float(c) for c in z],
        'origin_ref': self._datum_token(origin),
        'x_axis_ref': self._datum_token(x_axis),
        'y_axis_ref': self._datum_token(y_axis),
        'z_axis_ref': self._datum_token(z_axis),
    }
    self._register_reference_feature(
        csys_name, 'coordinate_system', params)
    csys = CoordinateSystem(
        name=csys_name, origin=o, x_dir=x, y_dir=y, z_dir=z)
    self._datum_csys[csys_name] = csys
    return csys


def propagate_coordinate_system(reg, node, part):
    """User reference geometry names no faces."""
    return None


def eval_coordinate_system(evaluator, node, params, current_solid):
    """Reference geometry leaves the evaluated solid unchanged."""
    return current_solid


COORDINATE_SYSTEM_SPEC = register_feature(FeatureSpec(
    kind='coordinate_system',
    part_method='coordinate_system',
    part_builder=coordinate_system,
    propagate=propagate_coordinate_system,
    occ_eval='kenforma.features.coordinate_system:eval_coordinate_system',
    format_spec_shipped=False,
    modifies_faces=False,
))
