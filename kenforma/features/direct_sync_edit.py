"""History-free direct / synchronous B-Rep editing engine with neighbor re-trimming.

Supports face push-pull, coaxial hole resize, and concentric boss move without
a feature history replay, maintaining wall-thickness / neighbor-trimming
invariants and optional live OCC solid reconstruction + BRepCheck verification.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Sequence


class DirectEditKind(str, Enum):
    """Supported history-free direct/synchronous editing operations."""

    FACE_PUSH_PULL = "face_push_pull"
    COAXIAL_HOLE_RESIZE = "coaxial_hole_resize"
    CONCENTRIC_BOSS_MOVE = "concentric_boss_move"


@dataclass(frozen=True)
class CoaxialHoleFeature:
    """Cylindrical through-hole in a direct-edit B-Rep block."""

    hole_id: str
    center_xy_mm: tuple[float, float]
    diameter_mm: float


@dataclass(frozen=True)
class ConcentricBossFeature:
    """Cylindrical boss on the top face of a direct-edit B-Rep block."""

    boss_id: str
    center_xy_mm: tuple[float, float]
    outer_diameter_mm: float
    height_mm: float


@dataclass(frozen=True)
class DirectSolidState:
    """History-free topological & geometric state of a direct-editable solid."""

    solid_id: str
    lx_mm: float
    ly_mm: float
    lz_mm: float
    holes: tuple[CoaxialHoleFeature, ...] = ()
    bosses: tuple[ConcentricBossFeature, ...] = ()

    def __post_init__(self) -> None:
        if self.lx_mm <= 0.0 or self.ly_mm <= 0.0 or self.lz_mm <= 0.0:
            raise ValueError("Block dimensions must be strictly positive.")

    def volume_mm3(self) -> float:
        base_vol = self.lx_mm * self.ly_mm * self.lz_mm
        boss_vol = sum(
            math.pi * (0.5 * b.outer_diameter_mm) ** 2 * b.height_mm for b in self.bosses
        )
        hole_vol = sum(
            math.pi * (0.5 * h.diameter_mm) ** 2 * self.lz_mm for h in self.holes
        )
        return base_vol + boss_vol - hole_vol

    def min_wall_clearance_mm(self) -> float:
        min_clr = min(self.lx_mm, self.ly_mm)
        for h in self.holes:
            r = 0.5 * h.diameter_mm
            cx, cy = h.center_xy_mm
            min_clr = min(min_clr, cx - r, self.lx_mm - cx - r, cy - r, self.ly_mm - cy - r)
        for b in self.bosses:
            r = 0.5 * b.outer_diameter_mm
            cx, cy = b.center_xy_mm
            min_clr = min(min_clr, cx - r, self.lx_mm - cx - r, cy - r, self.ly_mm - cy - r)
        return float(min_clr)


@dataclass(frozen=True)
class DirectEditOp:
    """Single synchronous direct-edit command."""

    kind: DirectEditKind
    target_id: str
    delta_mm: float = 0.0
    new_diameter_mm: float | None = None
    delta_xy_mm: tuple[float, float] = (0.0, 0.0)


@dataclass(frozen=True)
class DirectEditResult:
    """Result of applying one or more synchronous edits with neighbor re-trimming."""

    initial_state: DirectSolidState
    final_state: DirectSolidState
    retrimmed_neighbors: tuple[str, ...]
    volume_before_mm3: float
    volume_after_mm3: float
    min_wall_clearance_mm: float
    occ_valid: bool
    occ_volume_mm3: float | None
    sha256: str
    occ_shape: Any = field(default=None, repr=False, compare=False)


def _apply_single_op(
    state: DirectSolidState,
    op: DirectEditOp,
    min_wall_mm: float,
) -> tuple[DirectSolidState, list[str]]:
    retrimmed: list[str] = []
    if op.kind == DirectEditKind.FACE_PUSH_PULL:
        lx, ly, lz = state.lx_mm, state.ly_mm, state.lz_mm
        if op.target_id in ("+X", "X_MAX"):
            lx += op.delta_mm
            retrimmed.extend(["Y_MIN", "Y_MAX", "Z_MIN", "Z_MAX"])
        elif op.target_id in ("+Y", "Y_MAX"):
            ly += op.delta_mm
            retrimmed.extend(["X_MIN", "X_MAX", "Z_MIN", "Z_MAX"])
        elif op.target_id in ("+Z", "Z_MAX"):
            lz += op.delta_mm
            retrimmed.extend(["X_MIN", "X_MAX", "Y_MIN", "Y_MAX"])
            retrimmed.extend(h.hole_id for h in state.holes)
        else:
            raise ValueError(f"Unsupported face target: {op.target_id!r}")
        if lx <= 0.0 or ly <= 0.0 or lz <= 0.0:
            raise ValueError("Push-pull edit collapsed solid dimension to <= 0.")
        new_state = DirectSolidState(state.solid_id, lx, ly, lz, state.holes, state.bosses)

    elif op.kind == DirectEditKind.COAXIAL_HOLE_RESIZE:
        new_holes: list[CoaxialHoleFeature] = []
        found = False
        for h in state.holes:
            if h.hole_id == op.target_id:
                found = True
                nd = op.new_diameter_mm if op.new_diameter_mm is not None else h.diameter_mm + op.delta_mm
                if nd <= 0.0:
                    raise ValueError("Hole diameter must remain strictly positive.")
                new_holes.append(CoaxialHoleFeature(h.hole_id, h.center_xy_mm, nd))
                retrimmed.extend(["Z_MIN", "Z_MAX"])
            else:
                new_holes.append(h)
        if not found:
            raise ValueError(f"Unknown hole target: {op.target_id!r}")
        new_state = DirectSolidState(state.solid_id, state.lx_mm, state.ly_mm, state.lz_mm, tuple(new_holes), state.bosses)

    else:
        # CONCENTRIC_BOSS_MOVE (also moves any coaxial hole sharing the boss center!)
        new_bosses: list[ConcentricBossFeature] = []
        moved_from: tuple[float, float] | None = None
        dx, dy = op.delta_xy_mm
        for b in state.bosses:
            if b.boss_id == op.target_id:
                moved_from = b.center_xy_mm
                new_bosses.append(
                    ConcentricBossFeature(
                        b.boss_id,
                        (b.center_xy_mm[0] + dx, b.center_xy_mm[1] + dy),
                        b.outer_diameter_mm,
                        b.height_mm,
                    )
                )
                retrimmed.append("Z_MAX")
            else:
                new_bosses.append(b)
        if moved_from is None:
            raise ValueError(f"Unknown boss target: {op.target_id!r}")
        new_holes = []
        for h in state.holes:
            if math.hypot(h.center_xy_mm[0] - moved_from[0], h.center_xy_mm[1] - moved_from[1]) < 1e-6:
                new_holes.append(
                    CoaxialHoleFeature(h.hole_id, (h.center_xy_mm[0] + dx, h.center_xy_mm[1] + dy), h.diameter_mm)
                )
                retrimmed.append(h.hole_id)
            else:
                new_holes.append(h)
        new_state = DirectSolidState(state.solid_id, state.lx_mm, state.ly_mm, state.lz_mm, tuple(new_holes), tuple(new_bosses))

    if new_state.min_wall_clearance_mm() < min_wall_mm:
        raise ValueError(
            f"Direct edit violates min wall clearance ({new_state.min_wall_clearance_mm():.2f} < {min_wall_mm:.2f} mm)."
        )
    return new_state, retrimmed


def _build_occ_solid(state: DirectSolidState) -> tuple[Any, bool, float]:
    """Reconstruct the live OCC B-Rep solid and measure volume via GProp_GProps."""
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCC.Core.GProp import GProp_GProps

    shape = BRepPrimAPI_MakeBox(state.lx_mm, state.ly_mm, state.lz_mm).Shape()
    for b in state.bosses:
        ax = gp_Ax2(gp_Pnt(b.center_xy_mm[0], b.center_xy_mm[1], state.lz_mm), gp_Dir(0.0, 0.0, 1.0))
        cyl = BRepPrimAPI_MakeCylinder(ax, 0.5 * b.outer_diameter_mm, b.height_mm).Shape()
        shape = BRepAlgoAPI_Fuse(shape, cyl).Shape()
    for h in state.holes:
        max_h = state.lz_mm + max((b.height_mm for b in state.bosses), default=0.0) + 4.0
        ax = gp_Ax2(gp_Pnt(h.center_xy_mm[0], h.center_xy_mm[1], -2.0), gp_Dir(0.0, 0.0, 1.0))
        cyl = BRepPrimAPI_MakeCylinder(ax, 0.5 * h.diameter_mm, max_h).Shape()
        shape = BRepAlgoAPI_Cut(shape, cyl).Shape()

    valid = bool(BRepCheck_Analyzer(shape).IsValid())
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return shape, valid, float(props.Mass())


def apply_direct_sync_edits(
    initial: DirectSolidState,
    ops: Sequence[DirectEditOp],
    min_wall_mm: float = 1.5,
    build_occ: bool = False,
) -> DirectEditResult:
    """Apply history-free synchronous edits with neighbor re-trimming and optional OCC build."""
    cur = initial
    retrimmed: list[str] = []
    for op in ops:
        cur, names = _apply_single_op(cur, op, min_wall_mm=min_wall_mm)
        retrimmed.extend(names)

    occ_shape: Any = None
    occ_valid = False
    occ_vol: float | None = None
    if build_occ:
        occ_shape, occ_valid, occ_vol = _build_occ_solid(cur)

    unique_retrimmed = tuple(sorted(set(retrimmed)))
    payload = {
        "solid_id": cur.solid_id,
        "dims": [round(cur.lx_mm, 5), round(cur.ly_mm, 5), round(cur.lz_mm, 5)],
        "holes": [[h.hole_id, round(h.center_xy_mm[0], 5), round(h.center_xy_mm[1], 5), round(h.diameter_mm, 5)] for h in cur.holes],
        "bosses": [[b.boss_id, round(b.center_xy_mm[0], 5), round(b.center_xy_mm[1], 5), round(b.outer_diameter_mm, 5), round(b.height_mm, 5)] for b in cur.bosses],
        "retrimmed": list(unique_retrimmed),
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    return DirectEditResult(
        initial_state=initial,
        final_state=cur,
        retrimmed_neighbors=unique_retrimmed,
        volume_before_mm3=initial.volume_mm3(),
        volume_after_mm3=cur.volume_mm3(),
        min_wall_clearance_mm=cur.min_wall_clearance_mm(),
        occ_valid=occ_valid,
        occ_volume_mm3=occ_vol,
        sha256=digest,
        occ_shape=occ_shape,
    )
