"""B-Rep Boolean Healing, Fuzzy Retry Ladder & Self-Intersection Diagnostics.

Provides deterministic OCC boolean hardening:
  - Tolerance normalization & ``ShapeFix_Shape`` pre-healing
  - ``ShapeUpgrade_UnifySameDomain`` coplanar/coaxial face & edge unification
  - Progressive ``SetFuzzyValue`` retry ladder (default 0.0 -> 1e-5 -> 1e-4 -> 1e-3 mm)
  - Self-intersection & free-boundary diagnostics via ``BRepCheck_Analyzer`` and
    ``BOPAlgo_ArgumentAnalyzer``
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

VALID_BOOLEAN_OPS = ('fuse', 'cut', 'common')
DEFAULT_FUZZY_LADDER_MM = (0.0, 1e-5, 1e-4, 1e-3)


@dataclass(frozen=True)
class BooleanHealConfig:
    """Configuration for hardened OCC boolean execution & healing."""

    fuzzy_ladder_mm: tuple[float, ...] = DEFAULT_FUZZY_LADDER_MM
    unify_same_domain: bool = True
    unify_edges: bool = True
    unify_faces: bool = True
    fix_shape_before: bool = True
    fix_shape_after: bool = True
    min_tolerance_mm: float = 1e-7
    max_tolerance_mm: float = 1e-2

    def __post_init__(self) -> None:
        if not self.fuzzy_ladder_mm:
            raise ValueError('fuzzy_ladder_mm must be non-empty.')
        if any(f < 0.0 for f in self.fuzzy_ladder_mm):
            raise ValueError('fuzzy_ladder_mm values must be >= 0.0.')
        if self.min_tolerance_mm <= 0.0 or self.max_tolerance_mm < self.min_tolerance_mm:
            raise ValueError('Invalid tolerance bounds.')


@dataclass(frozen=True)
class ShapeDiagnosticReport:
    """Topological validity & self-intersection diagnostic snapshot."""

    is_valid: bool
    has_self_intersection: bool
    n_solids: int
    n_faces: int
    n_edges: int
    volume_mm3: float
    surface_area_mm2: float
    max_vertex_tol_mm: float
    issues: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class HealedBooleanResult:
    """Result of hardened boolean execution with healing & retry provenance."""

    op: str
    shape: Any
    success: bool
    is_valid: bool
    attempts: int
    fuzzy_used_mm: float
    unified_faces_before: int
    unified_faces_after: int
    volume_mm3: float
    surface_area_mm2: float
    diagnostics: ShapeDiagnosticReport
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        data = {
            'op': self.op,
            'success': self.success,
            'is_valid': self.is_valid,
            'attempts': self.attempts,
            'fuzzy_used_mm': self.fuzzy_used_mm,
            'unified_faces_before': self.unified_faces_before,
            'unified_faces_after': self.unified_faces_after,
            'volume_mm3': self.volume_mm3,
            'surface_area_mm2': self.surface_area_mm2,
            'diagnostics': self.diagnostics.to_dict(),
            'warnings': list(self.warnings),
        }
        return data


def _count_topology(shape: Any) -> tuple[int, int, int]:
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer

    counts = []
    for kind in (TopAbs_SOLID, TopAbs_FACE, TopAbs_EDGE):
        exp = TopExp_Explorer(shape, kind)
        n = 0
        while exp.More():
            n += 1
            exp.Next()
        counts.append(n)
    return counts[0], counts[1], counts[2]


def _measure_volume_area(shape: Any) -> tuple[float, float]:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    vprops = GProp_GProps()
    brepgprop.VolumeProperties(shape, vprops)
    sprops = GProp_GProps()
    brepgprop.SurfaceProperties(shape, sprops)
    return float(vprops.Mass()), float(sprops.Mass())


def _max_vertex_tolerance(shape: Any) -> float:
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    max_tol = 0.0
    exp = TopExp_Explorer(shape, TopAbs_VERTEX)
    while exp.More():
        vtx = topods.Vertex(exp.Current())
        tol = float(BRep_Tool.Tolerance(vtx))
        if tol > max_tol:
            max_tol = tol
        exp.Next()
    return max_tol


def diagnose_shape(shape: Any) -> ShapeDiagnosticReport:
    """Run BRepCheck_Analyzer + BOPAlgo_ArgumentAnalyzer self-intersection check."""
    from OCC.Core.BOPAlgo import BOPAlgo_ArgumentAnalyzer
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    analyzer = BRepCheck_Analyzer(shape)
    is_valid = bool(analyzer.IsValid())
    n_solids, n_faces, n_edges = _count_topology(shape)
    vol, area = _measure_volume_area(shape)
    max_tol = _max_vertex_tolerance(shape)

    arg_check = BOPAlgo_ArgumentAnalyzer()
    arg_check.SetShape1(shape)
    arg_check.SetSelfInterMode(True)
    arg_check.SetSmallEdgeMode(True)
    arg_check.Perform()
    has_self_inter = bool(arg_check.HasFaulty())

    issues: list[str] = []
    if not is_valid:
        issues.append('BRepCheck_Analyzer reported invalid topology.')
    if has_self_inter:
        issues.append('BOPAlgo_ArgumentAnalyzer detected self-intersection or small-edge fault.')
    if n_solids == 0:
        issues.append('Shape contains zero solids.')
    if vol <= 0.0:
        issues.append(f'Non-positive solid volume ({vol:.6f} mm3).')

    return ShapeDiagnosticReport(
        is_valid=is_valid,
        has_self_intersection=has_self_inter,
        n_solids=n_solids,
        n_faces=n_faces,
        n_edges=n_edges,
        volume_mm3=vol,
        surface_area_mm2=area,
        max_vertex_tol_mm=max_tol,
        issues=tuple(issues),
    )


def heal_shape(shape: Any, config: BooleanHealConfig | None = None) -> tuple[Any, int, int]:
    """Normalize tolerances, run ShapeFix_Shape, and optionally unify same-domain faces."""
    from OCC.Core.ShapeFix import ShapeFix_Shape
    from OCC.Core.ShapeUpgrade import ShapeUpgrade_UnifySameDomain

    cfg = config or BooleanHealConfig()
    current = shape
    if cfg.fix_shape_before:
        fixer = ShapeFix_Shape(current)
        fixer.SetMinTolerance(cfg.min_tolerance_mm)
        fixer.SetMaxTolerance(cfg.max_tolerance_mm)
        fixer.Perform()
        current = fixer.Shape()

    _, faces_before, _ = _count_topology(current)
    if cfg.unify_same_domain:
        unifier = ShapeUpgrade_UnifySameDomain(current, cfg.unify_edges, cfg.unify_faces, False)
        unifier.Build()
        current = unifier.Shape()
    _, faces_after, _ = _count_topology(current)
    return current, faces_before, faces_after


def execute_healed_boolean(
    op: str,
    base_shape: Any,
    tool_shape: Any,
    *,
    config: BooleanHealConfig | None = None,
) -> HealedBooleanResult:
    """Execute OCC boolean (fuse/cut/common) with pre-healing & progressive fuzzy ladder."""
    if op not in VALID_BOOLEAN_OPS:
        raise ValueError(f'op must be one of {VALID_BOOLEAN_OPS}, got {op!r}.')

    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.ShapeFix import ShapeFix_Shape

    cfg = config or BooleanHealConfig()
    op_cls = {
        'fuse': BRepAlgoAPI_Fuse,
        'cut': BRepAlgoAPI_Cut,
        'common': BRepAlgoAPI_Common,
    }[op]

    base_clean, _, _ = heal_shape(base_shape, BooleanHealConfig(
        fuzzy_ladder_mm=cfg.fuzzy_ladder_mm,
        unify_same_domain=False,
        fix_shape_before=cfg.fix_shape_before,
        fix_shape_after=False,
        min_tolerance_mm=cfg.min_tolerance_mm,
        max_tolerance_mm=cfg.max_tolerance_mm,
    ))
    tool_clean, _, _ = heal_shape(tool_shape, BooleanHealConfig(
        fuzzy_ladder_mm=cfg.fuzzy_ladder_mm,
        unify_same_domain=False,
        fix_shape_before=cfg.fix_shape_before,
        fix_shape_after=False,
        min_tolerance_mm=cfg.min_tolerance_mm,
        max_tolerance_mm=cfg.max_tolerance_mm,
    ))

    warnings: list[str] = []
    best_shape: Any = None
    best_diag: ShapeDiagnosticReport | None = None
    used_fuzzy = cfg.fuzzy_ladder_mm[0]
    faces_before = 0
    faces_after = 0
    attempts = 0

    for fuzzy in cfg.fuzzy_ladder_mm:
        attempts += 1
        used_fuzzy = float(fuzzy)
        algo = op_cls()
        algo.SetArguments(_shape_list(base_clean))
        algo.SetTools(_shape_list(tool_clean))
        if fuzzy > 0.0:
            algo.SetFuzzyValue(float(fuzzy))
        algo.SetNonDestructive(True)
        algo.Build()
        if not algo.IsDone():
            warnings.append(f'Attempt {attempts} (fuzzy={fuzzy:g} mm): BOPAlgo did not complete.')
            continue

        candidate = algo.Shape()
        if cfg.fix_shape_after:
            fixer = ShapeFix_Shape(candidate)
            fixer.SetMinTolerance(cfg.min_tolerance_mm)
            fixer.SetMaxTolerance(cfg.max_tolerance_mm)
            fixer.Perform()
            candidate = fixer.Shape()

        candidate, faces_before, faces_after = heal_shape(
            candidate,
            BooleanHealConfig(
                fuzzy_ladder_mm=cfg.fuzzy_ladder_mm,
                unify_same_domain=cfg.unify_same_domain,
                unify_edges=cfg.unify_edges,
                unify_faces=cfg.unify_faces,
                fix_shape_before=False,
                fix_shape_after=False,
            ),
        )
        diag = diagnose_shape(candidate)
        best_shape = candidate
        best_diag = diag
        if diag.is_valid and not diag.has_self_intersection and diag.volume_mm3 > 0.0:
            if fuzzy > 0.0:
                warnings.append(f'Succeeded on retry attempt {attempts} with fuzzy={fuzzy:g} mm.')
            return HealedBooleanResult(
                op=op,
                shape=candidate,
                success=True,
                is_valid=True,
                attempts=attempts,
                fuzzy_used_mm=used_fuzzy,
                unified_faces_before=faces_before,
                unified_faces_after=faces_after,
                volume_mm3=diag.volume_mm3,
                surface_area_mm2=diag.surface_area_mm2,
                diagnostics=diag,
                warnings=tuple(warnings),
            )
        warnings.append(f'Attempt {attempts} (fuzzy={fuzzy:g} mm) produced warnings: {diag.issues}')

    final_diag = best_diag or ShapeDiagnosticReport(
        is_valid=False,
        has_self_intersection=False,
        n_solids=0,
        n_faces=0,
        n_edges=0,
        volume_mm3=0.0,
        surface_area_mm2=0.0,
        max_vertex_tol_mm=0.0,
        issues=('Boolean failed across entire fuzzy retry ladder.',),
    )
    return HealedBooleanResult(
        op=op,
        shape=best_shape,
        success=False,
        is_valid=final_diag.is_valid,
        attempts=attempts,
        fuzzy_used_mm=used_fuzzy,
        unified_faces_before=faces_before,
        unified_faces_after=faces_after,
        volume_mm3=final_diag.volume_mm3,
        surface_area_mm2=final_diag.surface_area_mm2,
        diagnostics=final_diag,
        warnings=tuple(warnings),
    )


def _shape_list(shape: Any) -> Any:
    from OCC.Core.TopTools import TopTools_ListOfShape

    lst = TopTools_ListOfShape()
    lst.Append(shape)
    return lst


def export_healed_step(result: HealedBooleanResult, out_path: str | Path) -> Path:
    """Export a healed boolean solid to STEP AP214/AP242."""
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    if result.shape is None:
        raise ValueError('Cannot export STEP: healed boolean produced no shape.')
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = STEPControl_Writer()
    writer.Transfer(result.shape, STEPControl_AsIs)
    status = writer.Write(str(path))
    if status != IFSelect_RetDone:
        raise RuntimeError(f'STEP export failed with status {status}.')
    return path
