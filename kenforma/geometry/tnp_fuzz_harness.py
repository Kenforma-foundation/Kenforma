"""Deterministic TNP Parametric Mutation Fuzzer using BRepTools_History.

Verifies that downstream face IDs, fillet edge bindings, and chamfer bindings
survive deterministic parametric mutations (dimension scaling, boss/pocket shifts,
fillet radius perturbations) tracked via OCC ``BRepTools_History``.
"""

from __future__ import annotations

import math
import random
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class TNPFuzzConfig:
    """Configuration for deterministic TNP mutation fuzzing."""

    seed: int = 42
    n_mutations: int = 8
    base_width_mm: float = 40.0
    base_depth_mm: float = 30.0
    base_height_mm: float = 16.0
    hole_radius_mm: float = 4.0
    fillet_radius_mm: float = 1.5
    chamfer_size_mm: float = 1.0
    scale_jitter_frac: float = 0.20

    def __post_init__(self) -> None:
        if self.n_mutations < 1:
            raise ValueError('n_mutations must be >= 1.')
        if self.base_width_mm <= 0.0 or self.base_depth_mm <= 0.0 or self.base_height_mm <= 0.0:
            raise ValueError('Base dimensions must be > 0.')
        if not (0.0 <= self.scale_jitter_frac < 0.5):
            raise ValueError('scale_jitter_frac must be in [0.0, 0.5).')


@dataclass(frozen=True)
class TNPMutationSample:
    """Single deterministic parametric mutation instance."""

    mutation_id: int
    width_mm: float
    depth_mm: float
    height_mm: float
    hole_dx_mm: float
    hole_dy_mm: float
    fillet_radius_mm: float
    chamfer_size_mm: float


@dataclass(frozen=True)
class TNPMutationOutcome:
    """Outcome of a single TNP mutation trial."""

    mutation_id: int
    top_face_survived: bool
    bottom_face_survived: bool
    side_faces_survived: int
    fillet_valid: bool
    chamfer_valid: bool
    final_volume_mm3: float
    history_modified_count: int
    passed: bool
    notes: str = ''

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class TNPFuzzReport:
    """Aggregate report from deterministic TNP parametric mutation fuzzing."""

    seed: int
    total_mutations: int
    passed_mutations: int
    survival_rate: float
    outcomes: tuple[TNPMutationOutcome, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['outcomes'] = [o.to_dict() for o in self.outcomes]
        return data


def generate_tnp_mutations(config: TNPFuzzConfig) -> tuple[TNPMutationSample, ...]:
    """Generate deterministic parametric mutations for TNP fuzzing."""
    rng = random.Random(config.seed)
    samples: list[TNPMutationSample] = []
    for idx in range(config.n_mutations):
        f_w = 1.0 + rng.uniform(-config.scale_jitter_frac, config.scale_jitter_frac)
        f_d = 1.0 + rng.uniform(-config.scale_jitter_frac, config.scale_jitter_frac)
        f_h = 1.0 + rng.uniform(-config.scale_jitter_frac, config.scale_jitter_frac)
        w = round(config.base_width_mm * f_w, 3)
        d = round(config.base_depth_mm * f_d, 3)
        h = round(config.base_height_mm * f_h, 3)
        dx = round(rng.uniform(-0.15 * w, 0.15 * w), 3)
        dy = round(rng.uniform(-0.15 * d, 0.15 * d), 3)
        fillet_r = round(min(config.fillet_radius_mm * rng.uniform(0.7, 1.3), 0.18 * h), 3)
        chamfer_s = round(min(config.chamfer_size_mm * rng.uniform(0.7, 1.3), 0.15 * h), 3)
        samples.append(
            TNPMutationSample(
                mutation_id=idx,
                width_mm=w,
                depth_mm=d,
                height_mm=h,
                hole_dx_mm=dx,
                hole_dy_mm=dy,
                fillet_radius_mm=fillet_r,
                chamfer_size_mm=chamfer_s,
            )
        )
    return tuple(samples)


def _face_normal_z(face: Any) -> float:
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from OCC.Core.TopAbs import TopAbs_REVERSED

    surf = BRepAdaptor_Surface(face)
    if surf.GetType() != GeomAbs_Plane:
        return 0.0
    nz = float(surf.Plane().Axis().Direction().Z())
    if face.Orientation() == TopAbs_REVERSED:
        nz = -nz
    return nz


def _collect_faces(shape: Any) -> list[Any]:
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    faces = []
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        faces.append(topods.Face(exp.Current()))
        exp.Next()
    return faces


def _collect_edges_of_face(face: Any) -> list[Any]:
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    edges = []
    exp = TopExp_Explorer(face, TopAbs_EDGE)
    while exp.More():
        edges.append(topods.Edge(exp.Current()))
        exp.Next()
    return edges


def _edge_is_straight(edge: Any) -> bool:
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.GeomAbs import GeomAbs_Line

    return BRepAdaptor_Curve(edge).GetType() == GeomAbs_Line


def _shape_volume(shape: Any) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return float(props.Mass())


def _resolve_face_via_history(history: Any, old_face: Any) -> list[Any]:
    from OCC.Core.TopTools import TopTools_ListIteratorOfListOfShape
    from OCC.Core.TopoDS import topods

    if history.IsRemoved(old_face):
        return []
    modified = history.Modified(old_face)
    if modified.Size() > 0:
        out = []
        it = TopTools_ListIteratorOfListOfShape(modified)
        while it.More():
            out.append(topods.Face(it.Value()))
            it.Next()
        return out
    return [old_face]


def run_tnp_fuzz_harness(config: TNPFuzzConfig | None = None) -> TNPFuzzReport:
    """Execute OCC BRepTools_History TNP mutation fuzzing across parametric samples."""
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepFilletAPI import BRepFilletAPI_MakeChamfer, BRepFilletAPI_MakeFillet
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    cfg = config or TNPFuzzConfig()
    samples = generate_tnp_mutations(cfg)
    outcomes: list[TNPMutationOutcome] = []

    for sample in samples:
        box = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), sample.width_mm, sample.depth_mm, sample.height_mm).Shape()
        orig_faces = _collect_faces(box)
        top_faces = [f for f in orig_faces if _face_normal_z(f) > 0.9]
        bot_faces = [f for f in orig_faces if _face_normal_z(f) < -0.9]
        side_faces = [f for f in orig_faces if math.fabs(_face_normal_z(f)) < 0.1]

        cx = 0.5 * sample.width_mm + sample.hole_dx_mm
        cy = 0.5 * sample.depth_mm + sample.hole_dy_mm
        cyl = BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(cx, cy, -2.0), gp_Dir(0.0, 0.0, 1.0)),
            cfg.hole_radius_mm,
            sample.height_mm + 4.0,
        ).Shape()

        cut = BRepAlgoAPI_Cut(box, cyl)
        cut.Build()
        cut_shape = cut.Shape()
        hist_cut = cut.History()

        resolved_top = _resolve_face_via_history(hist_cut, top_faces[0]) if top_faces else []
        resolved_bot = _resolve_face_via_history(hist_cut, bot_faces[0]) if bot_faces else []
        side_survived = sum(1 for sf in side_faces if _resolve_face_via_history(hist_cut, sf))
        mod_count = hist_cut.Modified(top_faces[0]).Size() if top_faces else 0

        # Downstream fillet on outer straight edges of tracked top face
        fillet_valid = False
        filleted = cut_shape
        if resolved_top:
            mk_fillet = BRepFilletAPI_MakeFillet(cut_shape)
            for edge in _collect_edges_of_face(resolved_top[0]):
                if _edge_is_straight(edge):
                    mk_fillet.Add(sample.fillet_radius_mm, edge)
            mk_fillet.Build()
            if mk_fillet.IsDone():
                filleted = mk_fillet.Shape()
                fillet_valid = bool(BRepCheck_Analyzer(filleted).IsValid())

        # Downstream chamfer on outer straight edges of tracked bottom face
        chamfer_valid = False
        final_shape = filleted
        if resolved_bot and fillet_valid:
            mk_chamfer = BRepFilletAPI_MakeChamfer(filleted)
            for edge in _collect_edges_of_face(resolved_bot[0]):
                if _edge_is_straight(edge):
                    mk_chamfer.Add(sample.chamfer_size_mm, edge)
            mk_chamfer.Build()
            if mk_chamfer.IsDone():
                final_shape = mk_chamfer.Shape()
                chamfer_valid = bool(BRepCheck_Analyzer(final_shape).IsValid())

        vol = _shape_volume(final_shape)
        passed = bool(
            resolved_top
            and resolved_bot
            and side_survived == 4
            and fillet_valid
            and chamfer_valid
            and vol > 0.0
        )
        outcomes.append(
            TNPMutationOutcome(
                mutation_id=sample.mutation_id,
                top_face_survived=bool(resolved_top),
                bottom_face_survived=bool(resolved_bot),
                side_faces_survived=side_survived,
                fillet_valid=fillet_valid,
                chamfer_valid=chamfer_valid,
                final_volume_mm3=vol,
                history_modified_count=int(mod_count),
                passed=passed,
            )
        )

    n_pass = sum(1 for o in outcomes if o.passed)
    return TNPFuzzReport(
        seed=cfg.seed,
        total_mutations=len(outcomes),
        passed_mutations=n_pass,
        survival_rate=n_pass / len(outcomes),
        outcomes=tuple(outcomes),
    )
