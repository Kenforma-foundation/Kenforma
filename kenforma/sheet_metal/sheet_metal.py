"""Parametric SheetMetalPart with 3D OCC B-Rep generation and 2D unfolding."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from kenforma.sheet_metal.unfold import (
    FlatPattern,
    compute_bend_allowance,
    compute_bend_deduction,
    compute_outside_setback,
    to_deg,
    to_mm,
    unfold_sheet_metal,
    validate_bend_relief,
    validate_relief_type,
    validate_relief_width,
)


@dataclass(frozen=True)
class FlangeSpec:
    """Specification of a single sheet-metal edge flange or hem bend."""

    edge: str
    length: float
    angle_deg: float
    direction: str
    radius: float
    k_factor: float
    is_hem: bool = False
    hem_type: str = "closed"
    hem_gap: float = 0.0


@dataclass(frozen=True)
class BendReliefSpec:
    """Specification of a bend-relief notch at the ends of a bend line.

    A rectangular relief sits at each requested end of a flanged edge's bend.
    Along the bend it spans ``width`` from the base corner inward. Across the
    bend it spans from ``depth`` inside the base mold line through the whole
    bend zone to the far tangent (never the flange leg). ``depth`` must be at
    least the outside setback; the default is ``R + t`` (exactly the bend
    zone at 90 deg). Reliefs are supported for bends of 90 degrees or less.
    """

    edge: str
    relief_type: str = "rectangular"
    width: float = 1.5
    depth: float = 3.0
    position: str = "both"


class SheetMetalPart:
    """Standalone kernel sheet-metal part: base flange, edge flanges, hems, and bend reliefs.

    This class is not a ``Part`` feature: it has no feature tree, save, or undo.
    The later Sheet Metal UI (Base Flange / Edge Flange / Flatten) builds on it.

    Floats are millimetres and angles are degrees; pint Quantities are converted.
    """

    def __init__(
        self,
        thickness: Any,
        bend_radius: Any,
        k_factor: float = 0.44,
        name: str = "sheet_metal_part",
    ) -> None:
        self.thickness = to_mm(thickness)
        self.bend_radius = to_mm(bend_radius)
        self.k_factor = float(k_factor)
        self.name = str(name)
        if self.thickness <= 0.0:
            raise ValueError(f"thickness must be > 0, got {self.thickness}")
        if self.bend_radius < 0.0:
            raise ValueError(f"bend_radius must be >= 0, got {self.bend_radius}")
        if not (0.0 <= self.k_factor <= 1.0):
            raise ValueError(f"k_factor must be in [0, 1], got {self.k_factor}")

        self._base: tuple[float, float, tuple[float, float, float]] | None = None
        self._flanges: list[FlangeSpec] = []
        self._reliefs: list[BendReliefSpec] = []
        self._cached_shape = None

    def _flange_on(self, edge: str) -> FlangeSpec | None:
        for fl in self._flanges:
            if fl.edge == edge:
                return fl
        return None

    def _require_edge_free(self, edge: str) -> None:
        if self._flange_on(edge) is not None:
            raise ValueError(
                f"The {edge} edge already has a flange; "
                "one flange or hem per edge for now."
            )

    def _flanged_edges(self) -> set[str]:
        return {fl.edge for fl in self._flanges}

    def _edge_length(self, edge: str) -> float:
        if self._base is None:
            raise RuntimeError("Call base_flange() before adding a bend relief.")
        w, l, _origin = self._base
        return w if edge in ("front", "back") else l

    def _refuse_reliefs_on_new_flange(self, edge: str) -> None:
        proposed = self._flanged_edges() | {edge}
        for rel in self._reliefs:
            validate_relief_width(rel, self._edge_length(rel.edge), proposed)

    def _make_relief_spec(
        self,
        edge: str,
        relief_type: str,
        width: Any,
        depth: Any,
        position: str,
    ) -> BendReliefSpec:
        rt = validate_relief_type(relief_type)
        pos = position.lower()
        if pos not in ("both", "start", "end"):
            raise ValueError(f"position must be 'both', 'start', or 'end', got {position!r}")
        rw = max(self.thickness, 1.0) if width is None else to_mm(width)
        rd = (self.bend_radius + self.thickness) if depth is None else to_mm(depth)
        spec = BendReliefSpec(
            edge=edge,
            relief_type=rt,
            width=rw,
            depth=rd,
            position=pos,
        )
        validate_relief_width(spec, self._edge_length(edge), self._flanged_edges())
        return spec

    def _validate_reliefs(self) -> None:
        flanged = self._flanged_edges()
        for rel in self._reliefs:
            fl = self._flange_on(rel.edge)
            if fl is not None:
                validate_bend_relief(fl, rel, self.thickness)
            if self._base is not None:
                validate_relief_width(rel, self._edge_length(rel.edge), flanged)

    def base_flange(
        self,
        width: Any,
        length: Any,
        origin: tuple[Any, Any, Any] = (0.0, 0.0, 0.0),
    ) -> "SheetMetalPart":
        """Define the planar rectangular base flange (width along X, length along Y, thickness +Z)."""
        w = to_mm(width)
        l = to_mm(length)
        if w <= 0.0 or l <= 0.0:
            raise ValueError(f"base_flange width and length must be > 0, got ({w}, {l})")
        ox, oy, oz = (to_mm(origin[0]), to_mm(origin[1]), to_mm(origin[2]))
        self._base = (w, l, (ox, oy, oz))
        self._cached_shape = None
        return self

    def bend_allowance(
        self,
        angle_deg: Any = 90.0,
        bend_radius: Any = None,
        k_factor: float | None = None,
    ) -> float:
        """Compute bend allowance (mm) for the given angle, radius, and K-factor."""
        r = self.bend_radius if bend_radius is None else to_mm(bend_radius)
        k = self.k_factor if k_factor is None else float(k_factor)
        return compute_bend_allowance(to_deg(angle_deg), r, self.thickness, k)

    def outside_setback(
        self,
        angle_deg: Any = 90.0,
        bend_radius: Any = None,
    ) -> float:
        """Compute outside setback OSSB (mm).

        For theta < 180 deg: OSSB = (R + t) * tan(theta / 2).
        For theta >= 180 deg (180 deg closed/open hem and 225 deg teardrop):
        OSSB = R + t — the fold's outer extreme sits on the base mold line.
        """
        r = self.bend_radius if bend_radius is None else to_mm(bend_radius)
        return compute_outside_setback(to_deg(angle_deg), r, self.thickness)

    def bend_deduction(
        self,
        angle_deg: Any = 90.0,
        bend_radius: Any = None,
        k_factor: float | None = None,
    ) -> float:
        """Compute bend deduction BD = 2 * OSSB - BA (mm)."""
        r = self.bend_radius if bend_radius is None else to_mm(bend_radius)
        k = self.k_factor if k_factor is None else float(k_factor)
        return compute_bend_deduction(to_deg(angle_deg), r, self.thickness, k)

    def edge_flange(
        self,
        edge: str,
        length: Any,
        angle_deg: Any = 90.0,
        direction: str = "up",
        bend_radius: Any = None,
        k_factor: float | None = None,
        relief: tuple[str, Any, Any] | None = None,
    ) -> "SheetMetalPart":
        """Add a bent edge flange along one of ('left', 'right', 'front', 'back')."""
        if self._base is None:
            raise RuntimeError("Call base_flange() before adding an edge_flange().")
        edge_l = edge.lower()
        if edge_l not in ("left", "right", "front", "back"):
            raise ValueError(f"Unsupported edge {edge!r}")
        self._require_edge_free(edge_l)
        dir_l = direction.lower()
        if dir_l not in ("up", "down"):
            raise ValueError(f"direction must be 'up' or 'down', got {direction!r}")
        flen = to_mm(length)
        ang = to_deg(angle_deg)
        r = self.bend_radius if bend_radius is None else to_mm(bend_radius)
        k = self.k_factor if k_factor is None else float(k_factor)
        ossb = compute_outside_setback(ang, r, self.thickness)
        if flen <= ossb:
            raise ValueError(
                f"Flange length ({flen} mm) must exceed outside setback ({ossb:.3f} mm)."
            )
        fl_spec = FlangeSpec(
            edge=edge_l,
            length=flen,
            angle_deg=ang,
            direction=dir_l,
            radius=r,
            k_factor=k,
        )
        rel_spec = None
        if relief is not None:
            rtype, rw, rd = relief
            rel_spec = self._make_relief_spec(edge_l, rtype, rw, rd, "both")
            validate_bend_relief(fl_spec, rel_spec, self.thickness)
        self._refuse_reliefs_on_new_flange(edge_l)
        self._flanges.append(fl_spec)
        if rel_spec is not None:
            self._reliefs.append(rel_spec)
        self._cached_shape = None
        return self

    def hem(
        self,
        edge: str,
        length: Any,
        hem_type: str = "closed",
        gap: Any = 0.0,
        direction: str = "up",
        bend_radius: Any = None,
    ) -> "SheetMetalPart":
        """Add a 180-deg ('closed'/'open') or 225-deg ('teardrop') hem along an edge."""
        if self._base is None:
            raise RuntimeError("Call base_flange() before adding a hem().")
        edge_l = edge.lower()
        if edge_l not in ("left", "right", "front", "back"):
            raise ValueError(f"Unsupported edge {edge!r}")
        self._require_edge_free(edge_l)
        ht = hem_type.lower()
        if ht not in ("closed", "open", "teardrop"):
            raise ValueError(
                f"hem_type must be 'closed', 'open', or 'teardrop', got {hem_type!r}"
            )
        dir_l = direction.lower()
        if dir_l not in ("up", "down"):
            raise ValueError(f"direction must be 'up' or 'down', got {direction!r}")
        g = to_mm(gap)
        if ht == "closed":
            r = max(
                0.25 * self.thickness,
                to_mm(bend_radius) if bend_radius is not None else 0.5 * self.thickness,
            )
            ang = 180.0
        elif ht == "open":
            if g <= 0.0:
                raise ValueError("open hem requires gap > 0")
            r = 0.5 * g if bend_radius is None else to_mm(bend_radius)
            ang = 180.0
        else:
            r = (
                to_mm(bend_radius)
                if bend_radius is not None
                else max(0.5 * self.thickness, self.bend_radius)
            )
            ang = 225.0
        hlen = to_mm(length)
        if hlen <= r + self.thickness:
            raise ValueError(
                f"Hem length ({hlen} mm) must exceed R + t ({r + self.thickness:.3f} mm)."
            )
        self._refuse_reliefs_on_new_flange(edge_l)
        self._flanges.append(
            FlangeSpec(
                edge=edge_l,
                length=hlen,
                angle_deg=ang,
                direction=dir_l,
                radius=r,
                k_factor=self.k_factor,
                is_hem=True,
                hem_type=ht,
                hem_gap=g,
            )
        )
        self._cached_shape = None
        return self

    def bend_relief(
        self,
        edge: str,
        relief_type: str = "rectangular",
        width: Any = None,
        depth: Any = None,
        position: str = "both",
    ) -> "SheetMetalPart":
        """Add a bend-relief notch at the ends of a flanged edge."""
        edge_l = edge.lower()
        if edge_l not in ("left", "right", "front", "back"):
            raise ValueError(f"Unsupported edge {edge!r}")
        spec = self._make_relief_spec(edge_l, relief_type, width, depth, position)
        fl = self._flange_on(edge_l)
        if fl is not None:
            validate_bend_relief(fl, spec, self.thickness)
        self._reliefs.append(spec)
        self._cached_shape = None
        return self

    def unfold(self) -> FlatPattern:
        """Unfold the sheet-metal part into a 2D FlatPattern with outer contour & bend lines."""
        if self._base is None:
            raise RuntimeError("Call base_flange() before unfold().")
        self._validate_reliefs()
        w, l, origin = self._base
        return unfold_sheet_metal(origin, w, l, self.thickness, self._flanges, self._reliefs)

    def export_dxf(
        self,
        path: Any = None,
        *,
        etch_notes: tuple[Any, ...] | list[Any] = (),
    ):
        """Unfold this sheet-metal part and export a production DXF R2013 (AC1027) CAM file."""
        return self.unfold().export_dxf(path, etch_notes=etch_notes)

    @property
    def shape(self):
        """Return the cached or newly built 3D OCC TopoDS_Shape solid."""
        if self._cached_shape is None:
            self._cached_shape = self.build_solid()
        return self._cached_shape

    def build_solid(self):
        """Build the 3D OpenCASCADE B-Rep solid for the base sheet, bends, flanges, hems & reliefs."""
        if self._base is None:
            raise RuntimeError("Call base_flange() before build_solid().")
        self._validate_reliefs()

        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeFace,
            BRepBuilderAPI_MakeWire,
        )
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakePrism
        from OCC.Core.GC import GC_MakeArcOfCircle, GC_MakeSegment
        from OCC.Core.gp import gp_Pnt, gp_Vec

        w, l, (ox, oy, oz) = self._base
        t = self.thickness

        setback: dict[str, float] = {"left": 0.0, "right": 0.0, "front": 0.0, "back": 0.0}
        flange_by_edge: dict[str, FlangeSpec] = {}
        for fl in self._flanges:
            flange_by_edge[fl.edge] = fl
            setback[fl.edge] = compute_outside_setback(fl.angle_deg, fl.radius, t)

        bx0 = ox + setback["left"]
        bx1 = ox + w - setback["right"]
        by0 = oy + setback["front"]
        by1 = oy + l - setback["back"]
        if bx1 <= bx0 or by1 <= by0:
            raise ValueError("Opposing flange setbacks exceed base_flange dimensions.")

        solid = BRepPrimAPI_MakeBox(gp_Pnt(bx0, by0, oz), bx1 - bx0, by1 - by0, t).Shape()

        def _make_flange_prism(fl: FlangeSpec):
            r_in = max(fl.radius, 0.05)
            r_out = r_in + t
            sgn_z = 1.0 if fl.direction == "up" else -1.0
            th = math.radians(fl.angle_deg)
            ossb = compute_outside_setback(fl.angle_deg, fl.radius, t)

            zc = (oz + t + r_in) if sgn_z > 0 else (oz - r_in)

            if sgn_z > 0:
                p_in_0 = (0.0, oz + t)
                p_out_0 = (0.0, oz)
                p_in_1 = (r_in * math.sin(th), zc - r_in * math.cos(th))
                p_out_1 = (r_out * math.sin(th), zc - r_out * math.cos(th))
                p_in_m = (r_in * math.sin(0.5 * th), zc - r_in * math.cos(0.5 * th))
                p_out_m = (r_out * math.sin(0.5 * th), zc - r_out * math.cos(0.5 * th))
                leg_dir = (math.cos(th), math.sin(th))
            else:
                p_in_0 = (0.0, oz)
                p_out_0 = (0.0, oz + t)
                p_in_1 = (r_in * math.sin(th), zc + r_in * math.cos(th))
                p_out_1 = (r_out * math.sin(th), zc + r_out * math.cos(th))
                p_in_m = (r_in * math.sin(0.5 * th), zc + r_in * math.cos(0.5 * th))
                p_out_m = (r_out * math.sin(0.5 * th), zc + r_out * math.cos(0.5 * th))
                leg_dir = (math.cos(th), -math.sin(th))

            leg_flat = fl.length - ossb
            inner_pts, outer_pts = _flange_profile_polylines(
                fl, p_in_1, p_out_1, leg_dir, leg_flat, oz, t, sgn_z
            )

            if fl.edge == "right":
                u0 = ox + w - setback["right"]
                sgn_u = 1.0
                along_x = False
                along0 = oy + setback["front"]
                along_span = l - setback["front"] - setback["back"]
            elif fl.edge == "left":
                u0 = ox + setback["left"]
                sgn_u = -1.0
                along_x = False
                along0 = oy + setback["front"]
                along_span = l - setback["front"] - setback["back"]
            elif fl.edge == "back":
                u0 = oy + l - setback["back"]
                sgn_u = 1.0
                along_x = True
                along0 = ox + setback["left"]
                along_span = w - setback["left"] - setback["right"]
            else:
                u0 = oy + setback["front"]
                sgn_u = -1.0
                along_x = True
                along0 = ox + setback["left"]
                along_span = w - setback["left"] - setback["right"]
            if along_x:
                prism_vec = gp_Vec(along_span, 0.0, 0.0)
            else:
                prism_vec = gp_Vec(0.0, along_span, 0.0)

            def to_3d(u: float, z: float) -> gp_Pnt:
                disp = u0 + sgn_u * u
                if along_x:
                    return gp_Pnt(along0, disp, z)
                return gp_Pnt(disp, along0, z)

            wb = BRepBuilderAPI_MakeWire()
            wb.Add(
                BRepBuilderAPI_MakeEdge(
                    GC_MakeSegment(to_3d(*p_out_0), to_3d(*p_in_0)).Value()
                ).Edge()
            )
            wb.Add(
                BRepBuilderAPI_MakeEdge(
                    GC_MakeArcOfCircle(to_3d(*p_in_0), to_3d(*p_in_m), to_3d(*inner_pts[0])).Value()
                ).Edge()
            )
            for a, b in zip(inner_pts, inner_pts[1:]):
                wb.Add(
                    BRepBuilderAPI_MakeEdge(GC_MakeSegment(to_3d(*a), to_3d(*b)).Value()).Edge()
                )
            wb.Add(
                BRepBuilderAPI_MakeEdge(
                    GC_MakeSegment(to_3d(*inner_pts[-1]), to_3d(*outer_pts[-1])).Value()
                ).Edge()
            )
            for a, b in zip(outer_pts[::-1], outer_pts[-2::-1]):
                wb.Add(
                    BRepBuilderAPI_MakeEdge(GC_MakeSegment(to_3d(*a), to_3d(*b)).Value()).Edge()
                )
            wb.Add(
                BRepBuilderAPI_MakeEdge(
                    GC_MakeArcOfCircle(
                        to_3d(*outer_pts[0]), to_3d(*p_out_m), to_3d(*p_out_0)
                    ).Value()
                ).Edge()
            )

            face = BRepBuilderAPI_MakeFace(wb.Wire()).Face()
            return BRepPrimAPI_MakePrism(face, prism_vec).Shape()

        for fl in self._flanges:
            solid = BRepAlgoAPI_Fuse(solid, _make_flange_prism(fl)).Shape()

        # OSSB×OSSB×t squares at meeting corners. Added after the flanges so
        # each cube shares a face with a shortened flange end rather than
        # touching the inner base at a point.
        for cx, cy, dx, dy in (
            (ox, oy, setback["left"], setback["front"]),
            (ox + w - setback["right"], oy, setback["right"], setback["front"]),
            (
                ox + w - setback["right"],
                oy + l - setback["back"],
                setback["right"],
                setback["back"],
            ),
            (ox, oy + l - setback["back"], setback["left"], setback["back"]),
        ):
            if dx > 0.0 and dy > 0.0:
                solid = BRepAlgoAPI_Fuse(
                    solid,
                    BRepPrimAPI_MakeBox(gp_Pnt(cx, cy, oz), dx, dy, t).Shape(),
                ).Shape()

        for rel in self._reliefs:
            fl = flange_by_edge.get(rel.edge)
            if fl is None:
                continue
            for cutter in _relief_cutters(
                rel, fl, ox, oy, oz, w, l, t, setback[rel.edge]
            ):
                solid = BRepAlgoAPI_Cut(solid, cutter).Shape()

        return solid


def _flange_profile_polylines(
    fl: FlangeSpec,
    p_in_1: tuple[float, float],
    p_out_1: tuple[float, float],
    leg_dir: tuple[float, float],
    leg_flat: float,
    oz: float,
    t: float,
    sgn_z: float,
) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    """Inner/outer polylines from the far tangent to the flange tip.

    A teardrop (angle > 180 deg) stops the diagonal leg at contact with the
    base slab and lays any remainder on the sheet so the leg does not pierce
    the base. Cross-section length is preserved, so volume still matches BA.
    """
    p_in_end = (p_in_1[0] + leg_flat * leg_dir[0], p_in_1[1] + leg_flat * leg_dir[1])
    p_out_end = (p_out_1[0] + leg_flat * leg_dir[0], p_out_1[1] + leg_flat * leg_dir[1])
    if not (fl.is_hem and fl.angle_deg > 180.0 + 1e-9) or leg_flat <= 0.0:
        return [p_in_1, p_in_end], [p_out_1, p_out_end]

    z_contact = (oz + t) if sgn_z > 0 else oz
    dz = leg_dir[1]
    if sgn_z > 0:
        if dz >= -1e-15:
            return [p_in_1, p_in_end], [p_out_1, p_out_end]
        s_hit = (p_in_1[1] - z_contact) / (-dz)
    else:
        if dz <= 1e-15:
            return [p_in_1, p_in_end], [p_out_1, p_out_end]
        s_hit = (z_contact - p_in_1[1]) / dz

    if s_hit >= leg_flat - 1e-12:
        return [p_in_1, p_in_end], [p_out_1, p_out_end]

    s_hit = max(0.0, s_hit)
    remaining = leg_flat - s_hit
    p_in_hit = (p_in_1[0] + s_hit * leg_dir[0], p_in_1[1] + s_hit * leg_dir[1])
    z_outer = z_contact + (t if sgn_z > 0 else -t)
    # Mitered return on the slab. A 45 deg inside corner of a thickness-t
    # strip has area t² tan(φ/2) less than length*t; lengthen the return by
    # that tan term so K=0.5 volume still matches BA + (L - OSSB).
    if abs(leg_dir[1]) < 1e-15:
        return [p_in_1, p_in_end], [p_out_1, p_out_end]
    s_miter = (z_outer - p_out_1[1]) / leg_dir[1]
    p_out_miter = (p_out_1[0] + s_miter * leg_dir[0], z_outer)
    return_dir = (-1.0, 0.0)
    cos_phi = max(-1.0, min(1.0, leg_dir[0] * return_dir[0] + leg_dir[1] * return_dir[1]))
    phi = math.acos(cos_phi)
    remaining_drawn = remaining + t * math.tan(0.5 * phi)
    p_in_ret = (p_in_hit[0] - remaining_drawn, z_contact)
    p_out_ret = (p_in_ret[0], z_outer)

    inner: list[tuple[float, float]] = [p_in_1]
    outer: list[tuple[float, float]] = [p_out_1]
    if s_hit > 1e-12:
        inner.append(p_in_hit)
    inner.append(p_in_ret)
    if s_miter > 1e-12:
        outer.append(p_out_miter)
    outer.append(p_out_ret)
    return inner, outer


def _relief_cutters(
    rel: BendReliefSpec,
    fl: FlangeSpec,
    ox: float,
    oy: float,
    oz: float,
    w: float,
    l: float,
    t: float,
    ossb: float,
):
    """Axis-aligned boxes covering the base strip plus the bend arc, not the flange leg."""
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    eps = 1e-3 * t
    th = math.radians(fl.angle_deg)
    r = fl.radius
    r_out = r + t
    far_u = r_out * math.sin(th)
    if fl.direction == "up":
        zc = oz + t + r
        z_lo = oz - eps
        z_hi = zc - r_out * math.cos(th) + eps
    else:
        zc = oz - r
        z_lo = zc + r_out * math.cos(th) - eps
        z_hi = oz + t + eps
    height = max(z_hi - z_lo, t + 2.0 * eps)

    along_positions: list[float] = []
    if rel.position in ("both", "start"):
        along_positions.append(0.0)
    if rel.position in ("both", "end"):
        along_positions.append(1.0)

    cutters = []
    if fl.edge in ("left", "right"):
        if fl.edge == "right":
            x_base = ox + w - rel.depth
            x_far = (ox + w - ossb) + far_u
            x0 = min(x_base, x_far) - eps
            dx = abs(x_far - x_base) + 2.0 * eps
        else:
            x_base = ox + rel.depth
            x_far = (ox + ossb) - far_u
            x0 = min(x_base, x_far) - eps
            dx = abs(x_far - x_base) + 2.0 * eps
        for end in along_positions:
            if end == 0.0:
                y0 = oy - eps
            else:
                y0 = oy + l - rel.width - eps
            cutters.append(
                BRepPrimAPI_MakeBox(
                    gp_Pnt(x0, y0, z_lo), dx, rel.width + 2.0 * eps, height
                ).Shape()
            )
    else:
        if fl.edge == "front":
            y_base = oy + rel.depth
            y_far = (oy + ossb) - far_u
            y0 = min(y_base, y_far) - eps
            dy = abs(y_far - y_base) + 2.0 * eps
        else:
            y_base = oy + l - rel.depth
            y_far = (oy + l - ossb) + far_u
            y0 = min(y_base, y_far) - eps
            dy = abs(y_far - y_base) + 2.0 * eps
        for end in along_positions:
            if end == 0.0:
                x0 = ox - eps
            else:
                x0 = ox + w - rel.width - eps
            cutters.append(
                BRepPrimAPI_MakeBox(
                    gp_Pnt(x0, y0, z_lo), rel.width + 2.0 * eps, dy, height
                ).Shape()
            )
    return cutters
