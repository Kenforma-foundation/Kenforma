"""Multi-branch route sub-assembly: auto-fittings, spool splitting, BOM & clash checks."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

import numpy as np

_DENSITY_KG_M3: dict[str, float] = {
    "ss_316l": 8000.0,
    "carbon_steel": 7850.0,
    "copper": 8960.0,
    "aluminum_6061": 2700.0,
}


@dataclass(frozen=True)
class RouteBranchSpec:
    """Single 3D polyline branch in a multi-branch piping/tubing route assembly."""

    branch_id: str
    waypoints_mm: tuple[tuple[float, float, float], ...]
    od_mm: float = 60.3
    wall_mm: float = 3.91
    bend_radius_mm: float = 90.0
    material: str = "ss_316l"
    service: str = "process"

    def validate(self) -> None:
        if len(self.waypoints_mm) < 2:
            raise ValueError(f"Branch {self.branch_id!r} needs at least 2 waypoints")
        if self.od_mm <= 2.0 * self.wall_mm or self.wall_mm <= 0.0:
            raise ValueError(f"Branch {self.branch_id!r} has invalid OD/wall")
        if self.bend_radius_mm < self.od_mm:
            raise ValueError(f"Branch {self.branch_id!r} bend_radius_mm must be >= od_mm")


@dataclass(frozen=True)
class InsertedFitting:
    """Automatically inserted elbow, tee, or spool break flange."""

    fitting_id: str
    kind: str  # elbow_90, elbow_45, bend_custom, tee, flange_pair
    branch_id: str
    position_mm: tuple[float, float, float]
    angle_deg: float
    od_mm: float
    mass_kg: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "fitting_id": self.fitting_id,
            "kind": self.kind,
            "branch_id": self.branch_id,
            "position_mm": [float(v) for v in self.position_mm],
            "angle_deg": float(self.angle_deg),
            "od_mm": float(self.od_mm),
            "mass_kg": float(self.mass_kg),
        }


@dataclass(frozen=True)
class FabricationSpool:
    """Shop-fabricable spool segment bounded by field-flange breaks."""

    spool_id: str
    branch_id: str
    cut_length_mm: float
    fitting_count: int
    estimated_mass_kg: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "spool_id": self.spool_id,
            "branch_id": self.branch_id,
            "cut_length_mm": float(self.cut_length_mm),
            "fitting_count": int(self.fitting_count),
            "estimated_mass_kg": float(self.estimated_mass_kg),
        }


@dataclass(frozen=True)
class RouteClash:
    """Detected clearance violation between two non-adjacent pipe segments."""

    branch_a: str
    seg_a_index: int
    branch_b: str
    seg_b_index: int
    centerline_dist_mm: float
    surface_clearance_mm: float
    required_clearance_mm: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "branch_a": self.branch_a,
            "seg_a_index": int(self.seg_a_index),
            "branch_b": self.branch_b,
            "seg_b_index": int(self.seg_b_index),
            "centerline_dist_mm": float(self.centerline_dist_mm),
            "surface_clearance_mm": float(self.surface_clearance_mm),
            "required_clearance_mm": float(self.required_clearance_mm),
        }


@dataclass(frozen=True)
class RouteBomRow:
    """Aggregated route assembly Bill of Materials row."""

    item_kind: str
    od_mm: float
    material: str
    quantity: int
    total_length_mm: float
    total_mass_kg: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_kind": self.item_kind,
            "od_mm": float(self.od_mm),
            "material": self.material,
            "quantity": int(self.quantity),
            "total_length_mm": float(self.total_length_mm),
            "total_mass_kg": float(self.total_mass_kg),
        }


@dataclass(frozen=True)
class RouteAssemblyResult:
    """Full multi-branch route sub-assembly result: fittings, spools, BOM & clash report."""

    assembly_name: str
    branch_count: int
    total_pipe_length_mm: float
    total_mass_kg: float
    fittings: tuple[InsertedFitting, ...]
    spools: tuple[FabricationSpool, ...]
    bom: tuple[RouteBomRow, ...]
    clashes: tuple[RouteClash, ...]
    clash_free: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "assembly_name": self.assembly_name,
            "branch_count": int(self.branch_count),
            "total_pipe_length_mm": float(self.total_pipe_length_mm),
            "total_mass_kg": float(self.total_mass_kg),
            "fittings": [f.to_dict() for f in self.fittings],
            "spools": [s.to_dict() for s in self.spools],
            "bom": [b.to_dict() for b in self.bom],
            "clashes": [c.to_dict() for c in self.clashes],
            "clash_free": bool(self.clash_free),
        }


def _pipe_linear_mass_kg_mm(od_mm: float, wall_mm: float, material: str) -> float:
    rho = _DENSITY_KG_M3.get(material, 7850.0)
    id_mm = max(0.0, od_mm - 2.0 * wall_mm)
    area_m2 = math.pi * 0.25 * (od_mm ** 2 - id_mm ** 2) * 1e-6
    return area_m2 * rho * 1e-3


def _segment_segment_distance(
    p1: np.ndarray, q1: np.ndarray, p2: np.ndarray, q2: np.ndarray
) -> float:
    """Exact minimum Euclidean distance between two 3D line segments [p1,q1] and [p2,q2]."""
    d1 = q1 - p1
    d2 = q2 - p2
    r = p1 - p2
    a = float(np.dot(d1, d1))
    e = float(np.dot(d2, d2))
    f = float(np.dot(d2, r))
    if a <= 1e-12 and e <= 1e-12:
        return float(np.linalg.norm(r))
    if a <= 1e-12:
        t = max(0.0, min(1.0, f / e))
        return float(np.linalg.norm(p1 - (p2 + t * d2)))
    c = float(np.dot(d1, r))
    if e <= 1e-12:
        s = max(0.0, min(1.0, -c / a))
        return float(np.linalg.norm((p1 + s * d1) - p2))
    b = float(np.dot(d1, d2))
    denom = a * e - b * b
    s = max(0.0, min(1.0, (b * f - c * e) / denom)) if denom > 1e-12 else 0.0
    t = (b * s + f) / e
    if t < 0.0:
        t = 0.0
        s = max(0.0, min(1.0, -c / a))
    elif t > 1.0:
        t = 1.0
        s = max(0.0, min(1.0, (b - c) / a))
    c1 = p1 + s * d1
    c2 = p2 + t * d2
    return float(np.linalg.norm(c1 - c2))


def build_route_assembly(
    assembly_name: str,
    branches: list[RouteBranchSpec],
    *,
    max_spool_length_mm: float = 3000.0,
    min_clearance_mm: float = 10.0,
    junction_tol_mm: float = 2.0,
) -> RouteAssemblyResult:
    """Build multi-branch route assembly with auto-fittings, spooling, BOM & clash check."""
    if not branches:
        raise ValueError("At least one RouteBranchSpec is required")
    for br in branches:
        br.validate()

    fittings: list[InsertedFitting] = []
    spools: list[FabricationSpool] = []
    # (branch_id, seg_idx, p0, p1, od_mm)
    all_segments: list[tuple[str, int, np.ndarray, np.ndarray, float]] = []
    bom_acc: dict[tuple[str, float, str], list[float]] = {}

    def _add_bom(kind: str, od: float, mat: str, qty: int, length_mm: float, mass_kg: float) -> None:
        key = (kind, round(od, 2), mat)
        if key not in bom_acc:
            bom_acc[key] = [0.0, 0.0, 0.0]
        bom_acc[key][0] += float(qty)
        bom_acc[key][1] += float(length_mm)
        bom_acc[key][2] += float(mass_kg)

    total_pipe_len = 0.0
    fit_seq = 1
    spool_seq = 1

    # 1. Auto-insert elbows at turns + split spools per branch
    for br in branches:
        pts = [np.asarray(p, dtype=float) for p in br.waypoints_mm]
        lin_mass = _pipe_linear_mass_kg_mm(br.od_mm, br.wall_mm, br.material)
        br_len = 0.0
        spool_len = 0.0
        spool_fits = 0

        for idx in range(len(pts) - 1):
            p0, p1 = pts[idx], pts[idx + 1]
            seg_len = float(np.linalg.norm(p1 - p0))
            if seg_len <= 1e-6:
                continue
            all_segments.append((br.branch_id, idx, p0, p1, br.od_mm))
            br_len += seg_len
            spool_len += seg_len

            if spool_len > max_spool_length_mm:
                n_breaks = int(spool_len // max_spool_length_mm)
                for _ in range(n_breaks):
                    flange_mass = max(0.5, lin_mass * br.od_mm * 5.0)
                    fittings.append(
                        InsertedFitting(
                            fitting_id=f"FIT-{fit_seq:03d}",
                            kind="flange_pair",
                            branch_id=br.branch_id,
                            position_mm=(float(p1[0]), float(p1[1]), float(p1[2])),
                            angle_deg=0.0,
                            od_mm=br.od_mm,
                            mass_kg=float(flange_mass),
                        )
                    )
                    fit_seq += 1
                    _add_bom("flange_pair", br.od_mm, br.material, 1, 0.0, flange_mass)
                    spools.append(
                        FabricationSpool(
                            spool_id=f"SPL-{spool_seq:03d}",
                            branch_id=br.branch_id,
                            cut_length_mm=float(max_spool_length_mm),
                            fitting_count=spool_fits,
                            estimated_mass_kg=float(max_spool_length_mm * lin_mass + flange_mass),
                        )
                    )
                    spool_seq += 1
                    spool_len -= max_spool_length_mm
                    spool_fits = 0

            # Check turn angle at internal vertex pts[idx + 1]
            if idx + 2 < len(pts):
                v_in = pts[idx + 1] - pts[idx]
                v_out = pts[idx + 2] - pts[idx + 1]
                n_in, n_out = float(np.linalg.norm(v_in)), float(np.linalg.norm(v_out))
                if n_in > 1e-6 and n_out > 1e-6:
                    cos_a = max(-1.0, min(1.0, float(np.dot(v_in / n_in, v_out / n_out))))
                    turn_deg = math.degrees(math.acos(cos_a))
                    if turn_deg > 5.0:
                        if abs(turn_deg - 90.0) <= 5.0:
                            kind = "elbow_90"
                        elif abs(turn_deg - 45.0) <= 5.0:
                            kind = "elbow_45"
                        else:
                            kind = "bend_custom"
                        fit_mass = max(0.1, lin_mass * br.bend_radius_mm * math.radians(turn_deg) * 1.15)
                        fittings.append(
                            InsertedFitting(
                                fitting_id=f"FIT-{fit_seq:03d}",
                                kind=kind,
                                branch_id=br.branch_id,
                                position_mm=(float(p1[0]), float(p1[1]), float(p1[2])),
                                angle_deg=float(turn_deg),
                                od_mm=br.od_mm,
                                mass_kg=float(fit_mass),
                            )
                        )
                        fit_seq += 1
                        spool_fits += 1
                        _add_bom(kind, br.od_mm, br.material, 1, 0.0, fit_mass)

        if spool_len > 0.0:
            spools.append(
                FabricationSpool(
                    spool_id=f"SPL-{spool_seq:03d}",
                    branch_id=br.branch_id,
                    cut_length_mm=float(spool_len),
                    fitting_count=spool_fits,
                    estimated_mass_kg=float(spool_len * lin_mass),
                )
            )
            spool_seq += 1

        total_pipe_len += br_len
        _add_bom("pipe", br.od_mm, br.material, 1, br_len, br_len * lin_mass)

    # 2. Detect branch-to-header tee junctions (branch endpoint touching another branch)
    junction_pairs: set[tuple[str, str]] = set()
    for i, br_a in enumerate(branches):
        end_pts = [np.asarray(br_a.waypoints_mm[0], dtype=float), np.asarray(br_a.waypoints_mm[-1], dtype=float)]
        for ep in end_pts:
            for j, br_b in enumerate(branches):
                if i == j:
                    continue
                b_pts = [np.asarray(p, dtype=float) for p in br_b.waypoints_mm]
                for k in range(len(b_pts) - 1):
                    dist = _segment_segment_distance(ep, ep, b_pts[k], b_pts[k + 1])
                    if dist <= junction_tol_mm:
                        pair = tuple(sorted((br_a.branch_id, br_b.branch_id)))
                        if pair not in junction_pairs:
                            junction_pairs.add(pair)
                            tee_od = max(br_a.od_mm, br_b.od_mm)
                            lin_m = _pipe_linear_mass_kg_mm(tee_od, br_b.wall_mm, br_b.material)
                            tee_mass = max(0.2, lin_m * tee_od * 3.5)
                            fittings.append(
                                InsertedFitting(
                                    fitting_id=f"FIT-{fit_seq:03d}",
                                    kind="tee",
                                    branch_id=br_a.branch_id,
                                    position_mm=(float(ep[0]), float(ep[1]), float(ep[2])),
                                    angle_deg=90.0,
                                    od_mm=tee_od,
                                    mass_kg=float(tee_mass),
                                )
                            )
                            fit_seq += 1
                            _add_bom("tee", tee_od, br_b.material, 1, 0.0, tee_mass)
                        break

    # 3. 3D segment-to-segment clash check (skip adjacent segments & intentional tee junctions)
    clashes: list[RouteClash] = []
    for i in range(len(all_segments)):
        ba, sa, p1, q1, oda = all_segments[i]
        for j in range(i + 1, len(all_segments)):
            bb, sb, p2, q2, odb = all_segments[j]
            if ba == bb and abs(sa - sb) <= 1:
                continue
            if tuple(sorted((ba, bb))) in junction_pairs:
                # Skip the connected pair at the intentional tee junction
                touch_dist = min(
                    _segment_segment_distance(p1, p1, p2, q2),
                    _segment_segment_distance(q1, q1, p2, q2),
                    _segment_segment_distance(p2, p2, p1, q1),
                    _segment_segment_distance(q2, q2, p1, q1),
                )
                if touch_dist <= junction_tol_mm:
                    continue
            cl_dist = _segment_segment_distance(p1, q1, p2, q2)
            surf_clr = cl_dist - 0.5 * (oda + odb)
            if surf_clr < min_clearance_mm:
                clashes.append(
                    RouteClash(
                        branch_a=ba,
                        seg_a_index=sa,
                        branch_b=bb,
                        seg_b_index=sb,
                        centerline_dist_mm=float(cl_dist),
                        surface_clearance_mm=float(surf_clr),
                        required_clearance_mm=float(min_clearance_mm),
                    )
                )

    bom_rows = tuple(
        RouteBomRow(
            item_kind=k[0],
            od_mm=k[1],
            material=k[2],
            quantity=int(v[0]),
            total_length_mm=float(v[1]),
            total_mass_kg=float(v[2]),
        )
        for k, v in sorted(bom_acc.items())
    )
    total_mass = sum(r.total_mass_kg for r in bom_rows)

    return RouteAssemblyResult(
        assembly_name=assembly_name,
        branch_count=len(branches),
        total_pipe_length_mm=float(total_pipe_len),
        total_mass_kg=float(total_mass),
        fittings=tuple(fittings),
        spools=tuple(spools),
        bom=bom_rows,
        clashes=tuple(clashes),
        clash_free=len(clashes) == 0,
    )
