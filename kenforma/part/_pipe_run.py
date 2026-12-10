"""
kenforma.part._pipe_run
=======================
``Part.pipe_run``: a hollow pipe swept along straight legs joined by
tangent circular bends (pipe-routing M1).

It is built from features that already exist: a ``polyline_path``
that also stores ``bend_radius_si`` (the evaluator then fillets every
corner with a ``GC_MakeArcOfCircle`` edge instead of a sharp mitre),
a datum plane normal to the first leg, a section sketch holding the
pipe OD, and a thin sweep with ``thin=wall, thin_dir='inside'``.
A ``polyline_path`` made by :meth:`Part.polyline_path` never stores
``bend_radius_si``, so plain polyline sweeps are unchanged.
"""

from __future__ import annotations

import math
from typing import Optional, TYPE_CHECKING

from kenforma.units import Q_, inch

if TYPE_CHECKING:
    from kenforma.part import FeatureNode

_INCH_SI = 0.0254


def _section_axes(d):
    """Two unit vectors perpendicular to ``d`` and to each other."""
    ref = (0.0, 0.0, 1.0) if abs(d[2]) < 0.9 else (1.0, 0.0, 0.0)
    u = (d[1] * ref[2] - d[2] * ref[1],
         d[2] * ref[0] - d[0] * ref[2],
         d[0] * ref[1] - d[1] * ref[0])
    n = math.sqrt(sum(c * c for c in u))
    u = tuple(c / n for c in u)
    v = (d[1] * u[2] - d[2] * u[1],
         d[2] * u[0] - d[0] * u[2],
         d[0] * u[1] - d[1] * u[0])
    return u, v


class PipeRunMixin:
    """Adds ``pipe_run`` to Part."""

    def pipe_run(
        self,
        points,
        pipe,
        *,
        elbow: str = 'LR',
        bend_radius=None,
        name: Optional[str] = None,
    ) -> 'FeatureNode':
        """Hollow pipe along ``points`` with tangent bends at each corner.

        ``points`` is two or more ``(x, y, z)`` length Quantities (the
        centerline waypoints). ``pipe`` is a :class:`kenforma.pipe.PipeSize`
        from :func:`kenforma.pipe.pipe_size`. The bend radius is the
        ASME B16.9 90-degree elbow radius for ``pipe.nominal`` and
        ``elbow`` ('LR' or 'SR'), unless ``bend_radius`` (a length
        Quantity) is given. Returns the sweep feature; the path is
        ``<name>_path`` and the section sketch ``<name>_section``.
        """
        from kenforma.geometry.sweep_path import (
            round_hash_float, validate_polyline,
        )
        from kenforma.pipe import PipeSize
        from kenforma.part import FeatureNode
        from kenforma.routing.weldment import elbow_radius, fillet_route

        if not isinstance(pipe, PipeSize):
            raise TypeError(
                "Part.pipe_run(pipe=...) needs a PipeSize from "
                f"kenforma.pipe.pipe_size(), got {type(pipe).__name__}.")
        run_name = name or self._auto_name('PipeRun')
        stored = []
        for index, point in enumerate(points):
            if len(point) != 3:
                raise TypeError(
                    "Part.pipe_run(points=...) needs (x, y, z) triples, "
                    f"got a point of length {len(point)}.")
            stored.append(tuple(
                round_hash_float(self._to_si_length(
                    coord, _method='Part.pipe_run',
                    _arg_name=f'points[{index}][{axis}]'))
                for axis, coord in enumerate(point)))
        validate_polyline(stored, name=run_name)
        if bend_radius is None:
            radius_si = elbow_radius(pipe.nominal, elbow) * _INCH_SI
        else:
            radius_si = self._to_si_length(
                bend_radius, _method='Part.pipe_run', _arg_name='bend_radius')
        radius_si = round_hash_float(radius_si)
        if radius_si * 2.0 < pipe.OD * _INCH_SI:
            raise ValueError(
                f"Part.pipe_run: bend radius {radius_si * 1000.0:.3f} mm is "
                f"under half the pipe OD ({pipe.OD * 25.4 / 2.0:.3f} mm), "
                f"so the bend would fold the wall.")
        fillet_route(stored, radius_si)
        path = self._register_feature(FeatureNode(
            name=f'{run_name}_path',
            kind='polyline_path',
            params={'points_si': tuple(stored), 'bend_radius_si': radius_si},
        ))
        p0, p1 = stored[0], stored[1]
        d = tuple(b - a for a, b in zip(p0, p1))
        length = math.sqrt(sum(c * c for c in d))
        d = tuple(c / length for c in d)
        u, v = _section_axes(d)
        m = Q_(1.0, 'meter')
        plane = self.plane_through_points(
            tuple(c * m for c in p0),
            tuple((c + uc) * m for c, uc in zip(p0, u)),
            tuple((c + vc) * m for c, vc in zip(p0, v)),
            name=f'{run_name}_start')

        def _section(sk):
            origin = sk.point(0.0 * inch, 0.0 * inch, name='O')
            sk.circle(origin, radius=pipe.OD / 2.0 * inch, name='outer')
            return sk

        section = self.sketch(plane, name=f'{run_name}_section')(_section)
        return self.sweep(
            section, path_feature=path, thin=pipe.wall * inch,
            thin_dir='inside', name=run_name)
