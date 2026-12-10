"""Weldment fabrication operations: trim_extend_member and end_cap.

Pure Python at module load time — zero ``OCC``, ``scipy``, ``networkx``,
or ``pint`` imports at import time. All OpenCASCADE calls are deferred
inside :meth:`EndCapSpec.build_shape`.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from kenforma.routing.structural_profiles import (
    CircularTube,
    RectangularTube,
    StructuralMember,
    StructuralProfile,
    _coord_mm,
    _length_mm,
    get_structural_profile,
)


def _nonneg_length_mm(value: Any, arg_name: str) -> float:
    """Convert strict Pint length Quantity (>= 0) to mm; refuse bare numbers."""
    if value is None:
        return 0.0
    if isinstance(value, (int, float, bool)) or not hasattr(value, 'to'):
        raise TypeError(
            f'{arg_name} requires a Pint length Quantity (e.g. 2 * mm), '
            f'got {type(value).__name__}.'
        )
    try:
        val = float(value.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{arg_name} must be a length Quantity, got {value!r}.') from exc
    if not math.isfinite(val) or val < 0.0:
        raise ValueError(f'{arg_name} must be finite and >= 0, got {value!r}.')
    return val


def _unit_vec3(vec: tuple[float, float, float], name: str) -> tuple[float, float, float]:
    if not isinstance(vec, (tuple, list)) or len(vec) != 3:
        raise TypeError(f'{name} must be a 3-tuple of floats.')
    x, y, z = float(vec[0]), float(vec[1]), float(vec[2])
    mag = math.sqrt(x * x + y * y + z * z)
    if not math.isfinite(mag) or mag <= 1e-12:
        raise ValueError(f'{name} must be a finite non-zero 3-vector.')
    return x / mag, y / mag, z / mag


class _MMQty:
    """Lightweight Pint-compatible length shim (avoids importing pint at module load)."""

    __slots__ = ('_mm',)

    def __init__(self, mm_val: float) -> None:
        self._mm = float(mm_val)

    def to(self, unit: str) -> Any:
        if str(unit) == 'mm':
            return _Mag(self._mm)
        raise ValueError(unit)


class _DegQty:
    """Lightweight Pint-compatible angle shim (avoids importing pint at module load)."""

    __slots__ = ('_deg',)

    def __init__(self, deg_val: float) -> None:
        self._deg = float(deg_val)

    def to(self, unit: str) -> Any:
        if str(unit) == 'degree':
            return _Mag(self._deg)
        raise ValueError(unit)


class _Mag:
    __slots__ = ('magnitude',)

    def __init__(self, magnitude: float) -> None:
        self.magnitude = magnitude


# ---------------------------------------------------------------------------
# trim_extend_member
# ---------------------------------------------------------------------------


def trim_extend_member(
    member: StructuralMember,
    plane_point: tuple[Any, Any, Any],
    plane_normal: tuple[float, float, float],
    *,
    end: str = 'end',
) -> StructuralMember:
    """Trim or extend ``member`` to a target plane, updating length & miter angle.

    Intersects the member's 3-D centerline ray with ``(P - plane_point) . n = 0``
    and returns a new :class:`StructuralMember` whose ``length_mm`` and
    ``start_miter_deg`` / ``end_miter_deg`` are exact for
    :func:`build_weldment_cut_list`.
    """
    if not isinstance(member, StructuralMember):
        raise TypeError(
            f'member must be a StructuralMember, got {type(member).__name__}.'
        )
    end_l = str(end).lower()
    if end_l not in ('start', 'end'):
        raise ValueError(f"end must be 'start' or 'end', got {end!r}.")
    if not isinstance(plane_point, (tuple, list)) or len(plane_point) != 3:
        raise TypeError('plane_point must be a 3-tuple of Pint length Quantities.')

    px, py, pz = tuple(_coord_mm(c, 'plane_point') for c in plane_point)
    nx, ny, nz = _unit_vec3(plane_normal, 'plane_normal')

    sx, sy, sz = member.start_mm
    ux, uy, uz = member.unit_axis
    denom = ux * nx + uy * ny + uz * nz
    if abs(denom) < 1e-9:
        raise ValueError(
            'trim_extend_member: member axis is parallel to the target plane.'
        )

    t_hit = ((px - sx) * nx + (py - sy) * ny + (pz - sz) * nz) / denom
    hit_mm = (sx + t_hit * ux, sy + t_hit * uy, sz + t_hit * uz)

    # Miter angle = angle between plane normal and member axis (0 deg = square cut).
    miter_deg = math.degrees(math.acos(max(-1.0, min(1.0, abs(denom)))))
    if miter_deg >= 75.0:
        raise ValueError(
            f'trim_extend_member: resulting miter angle {miter_deg:.2f} deg '
            f'exceeds 75 deg limit.'
        )

    if end_l == 'end':
        if t_hit <= 1e-6:
            raise ValueError(
                'trim_extend_member: target plane lies behind the member start point.'
            )
        new_start_mm = member.start_mm
        new_end_mm = hit_mm
        new_start_miter = member.start_miter_deg
        new_end_miter = miter_deg
    else:
        if t_hit >= member.length_mm - 1e-6:
            raise ValueError(
                'trim_extend_member: target plane lies past the member end point.'
            )
        new_start_mm = hit_mm
        new_end_mm = member.end_mm
        new_start_miter = miter_deg
        new_end_miter = member.end_miter_deg

    return StructuralMember(
        member.profile,
        tuple(_MMQty(c) for c in new_start_mm),
        tuple(_MMQty(c) for c in new_end_mm),
        start_miter_angle=_DegQty(new_start_miter),
        end_miter_angle=_DegQty(new_end_miter),
        name=member.name,
        material=member.material,
    )


# ---------------------------------------------------------------------------
# end_cap
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EndCapSpec:
    """Parametric weldment tube/HSS end-cap specification + lazy-OCC 3D builder."""

    profile_name: str
    shape_kind: str  # 'rectangular' | 'circular'
    thickness_mm: float
    inset_mm: float
    chamfer_mm: float
    end: str
    width_mm: float
    height_mm: float
    diameter_mm: float | None
    area_mm2: float
    volume_mm3: float
    mass_kg: float
    material: str
    name: str

    def to_cut_list_dict(self) -> dict[str, Any]:
        return {
            'name': self.name,
            'profile': self.profile_name,
            'shape_kind': self.shape_kind,
            'end': self.end,
            'thickness_mm': round(self.thickness_mm, 4),
            'inset_mm': round(self.inset_mm, 4),
            'chamfer_mm': round(self.chamfer_mm, 4),
            'width_mm': round(self.width_mm, 4),
            'height_mm': round(self.height_mm, 4),
            'diameter_mm': None if self.diameter_mm is None else round(self.diameter_mm, 4),
            'area_mm2': round(self.area_mm2, 4),
            'volume_mm3': round(self.volume_mm3, 4),
            'mass_kg': round(self.mass_kg, 6),
            'material': self.material,
        }

    def build_shape(self) -> Any:
        """Build the 3D watertight OpenCASCADE B-Rep solid for this end-cap."""
        from OCC.Core.BRepFilletAPI import BRepFilletAPI_MakeChamfer
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
        from OCC.Core.TopAbs import TopAbs_EDGE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
        from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

        t = self.thickness_mm
        if self.shape_kind == 'circular':
            assert self.diameter_mm is not None
            solid = BRepPrimAPI_MakeCylinder(
                gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
                0.5 * self.diameter_mm,
                t,
            ).Shape()
            if self.chamfer_mm > 1e-6:
                from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
                ch = BRepFilletAPI_MakeChamfer(solid)
                exp = TopExp_Explorer(solid, TopAbs_EDGE)
                while exp.More():
                    e = topods.Edge(exp.Current())
                    c = BRepAdaptor_Curve(e)
                    pm = c.Value(0.5 * (c.FirstParameter() + c.LastParameter()))
                    if abs(pm.Z() - t) < 1e-3:
                        ch.Add(self.chamfer_mm, e)
                    exp.Next()
                ch.Build()
                if ch.IsDone() and not ch.Shape().IsNull():
                    solid = ch.Shape()
            return solid

        w, h = self.width_mm, self.height_mm
        solid = BRepPrimAPI_MakeBox(gp_Pnt(-0.5 * w, -0.5 * h, 0.0), w, h, t).Shape()
        if self.chamfer_mm > 1e-6:
            from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
            ch = BRepFilletAPI_MakeChamfer(solid)
            exp = TopExp_Explorer(solid, TopAbs_EDGE)
            while exp.More():
                e = topods.Edge(exp.Current())
                c = BRepAdaptor_Curve(e)
                p0, p1 = c.Value(c.FirstParameter()), c.Value(c.LastParameter())
                # Vertical corner edges span Z from 0 to t.
                if abs(p0.X() - p1.X()) < 1e-4 and abs(p0.Y() - p1.Y()) < 1e-4:
                    ch.Add(self.chamfer_mm, e)
                exp.Next()
            ch.Build()
            if ch.IsDone() and not ch.Shape().IsNull():
                solid = ch.Shape()
        return solid


def end_cap(
    profile: StructuralProfile | str,
    *,
    thickness: Any,
    inset: Any | None = None,
    chamfer: Any | None = None,
    end: str = 'end',
    material: str = 'A36 Steel',
    name: str = '',
) -> EndCapSpec:
    """Create a parametric weldment tube/HSS end-cap (flush, inset, or chamfered)."""
    prof = get_structural_profile(profile) if isinstance(profile, str) else profile
    if not isinstance(prof, StructuralProfile):
        raise TypeError(
            f'profile must be a StructuralProfile or catalog name, '
            f'got {type(profile).__name__}.'
        )
    end_l = str(end).lower()
    if end_l not in ('start', 'end'):
        raise ValueError(f"end must be 'start' or 'end', got {end!r}.")

    t_mm = _length_mm(thickness, 'thickness')
    inset_mm = _nonneg_length_mm(inset, 'inset')
    chamfer_mm = _nonneg_length_mm(chamfer, 'chamfer')

    if isinstance(prof, CircularTube):
        dia = prof.outer_diameter_mm - 2.0 * inset_mm
        if dia <= 0.0:
            raise ValueError(f'inset ({inset_mm:.3f} mm) exceeds tube radius.')
        if chamfer_mm >= min(t_mm, 0.5 * dia):
            raise ValueError(
                f'chamfer ({chamfer_mm:.3f} mm) must be smaller than thickness and radius.'
            )
        area = math.pi * (0.5 * dia) ** 2
        vol = area * t_mm
        mass = vol * 1e-9 * prof.density_kg_m3
        return EndCapSpec(
            profile_name=prof.name,
            shape_kind='circular',
            thickness_mm=t_mm,
            inset_mm=inset_mm,
            chamfer_mm=chamfer_mm,
            end=end_l,
            width_mm=dia,
            height_mm=dia,
            diameter_mm=dia,
            area_mm2=area,
            volume_mm3=vol,
            mass_kg=mass,
            material=str(material),
            name=str(name or f'{prof.name}_cap'),
        )

    if isinstance(prof, RectangularTube):
        w = prof.width_mm - 2.0 * inset_mm
        h = prof.height_mm - 2.0 * inset_mm
    else:
        w = getattr(prof, 'width_mm', getattr(prof, 'flange_width_mm', 0.0)) - 2.0 * inset_mm
        h = getattr(prof, 'height_mm', getattr(prof, 'depth_mm', 0.0)) - 2.0 * inset_mm

    if w <= 0.0 or h <= 0.0:
        raise ValueError(f'inset ({inset_mm:.3f} mm) exceeds profile outer dimensions.')
    if chamfer_mm > 0.0 and 2.0 * chamfer_mm >= min(w, h):
        raise ValueError(f'chamfer ({chamfer_mm:.3f} mm) is too large for cap ({w:.2f} x {h:.2f} mm).')

    area = w * h - 2.0 * (chamfer_mm ** 2)
    vol = area * t_mm
    mass = vol * 1e-9 * prof.density_kg_m3
    return EndCapSpec(
        profile_name=prof.name,
        shape_kind='rectangular',
        thickness_mm=t_mm,
        inset_mm=inset_mm,
        chamfer_mm=chamfer_mm,
        end=end_l,
        width_mm=w,
        height_mm=h,
        diameter_mm=None,
        area_mm2=area,
        volume_mm3=vol,
        mass_kg=mass,
        material=str(material),
        name=str(name or f'{prof.name}_cap'),
    )
