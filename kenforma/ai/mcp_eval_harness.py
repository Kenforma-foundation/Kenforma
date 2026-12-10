"""
kenforma.ai.mcp_eval_harness
============================
Deterministic offline evaluation harness for AI-generated ``.kenforma`` CAD
scripts. Scores candidates on ``kenforma_check`` exit-0, zero sketch DOF
warnings, lazy-OCC ``BRepCheck_Analyzer`` + Euler-Poincare topology validity,
optional DFM pass rate, and relative volume accuracy in ``[0.0, 1.0]``.

Zero LLM, HTTP, Qt, or OCC imports at module load time.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import tempfile
from typing import Any, Optional, Sequence


@dataclass(frozen=True)
class CADEvalCase:
    """Single deterministic CAD evaluation case for a candidate ``.kenforma`` script."""

    case_id: str
    description: str
    source: str
    expected_volume_mm3: Optional[float] = None
    volume_rel_tol: float = 0.02
    run_dfm: bool = False
    expected_min_features: int = 1

    def as_dict(self) -> dict[str, Any]:
        return {
            'case_id': self.case_id,
            'description': self.description,
            'expected_volume_mm3': self.expected_volume_mm3,
            'volume_rel_tol': self.volume_rel_tol,
            'run_dfm': self.run_dfm,
            'expected_min_features': self.expected_min_features,
        }


@dataclass(frozen=True)
class CADEvalScore:
    """Deterministic score breakdown in ``[0.0, 1.0]`` for a candidate script."""

    case_id: str
    check_exit_code: int
    check_clean: bool
    zero_dof_warnings: bool
    n_features: int
    occ_evaluated: bool
    brep_valid: Optional[bool]
    euler_poincare_valid: Optional[bool]
    volume_mm3: Optional[float]
    volume_rel_error: Optional[float]
    volume_score: Optional[float]
    dfm_pass_rate: Optional[float]
    overall_score: float
    passed: bool
    errors: tuple[str, ...]
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'case_id': self.case_id,
            'check_exit_code': self.check_exit_code,
            'check_clean': self.check_clean,
            'zero_dof_warnings': self.zero_dof_warnings,
            'n_features': self.n_features,
            'occ_evaluated': self.occ_evaluated,
            'brep_valid': self.brep_valid,
            'euler_poincare_valid': self.euler_poincare_valid,
            'volume_mm3': None if self.volume_mm3 is None else round(self.volume_mm3, 6),
            'volume_rel_error': None if self.volume_rel_error is None else round(self.volume_rel_error, 6),
            'volume_score': None if self.volume_score is None else round(self.volume_score, 6),
            'dfm_pass_rate': None if self.dfm_pass_rate is None else round(self.dfm_pass_rate, 6),
            'overall_score': round(self.overall_score, 6),
            'passed': self.passed,
            'errors': list(self.errors),
            'warnings': list(self.warnings),
        }


def _evaluate_occ_metrics(part: Any, *, run_dfm: bool) -> dict[str, Any]:
    """Lazily evaluate OCC BRepCheck, Euler-Poincare, volume, and optional DFM."""
    try:
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_SHELL, TopAbs_VERTEX
        from OCC.Core.TopExp import topexp
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape
        from kenforma.export._step.evaluator import FeatureEvaluator
    except Exception:
        return {'occ_evaluated': False}

    ev = FeatureEvaluator(part).evaluate()
    shape = ev[0] if isinstance(ev, tuple) else getattr(ev, 'shape', ev)
    brep_valid = bool(BRepCheck_Analyzer(shape).IsValid())

    v_map, e_map, f_map, s_map = (
        TopTools_IndexedMapOfShape(),
        TopTools_IndexedMapOfShape(),
        TopTools_IndexedMapOfShape(),
        TopTools_IndexedMapOfShape(),
    )
    topexp.MapShapes(shape, TopAbs_VERTEX, v_map)
    topexp.MapShapes(shape, TopAbs_EDGE, e_map)
    topexp.MapShapes(shape, TopAbs_FACE, f_map)
    topexp.MapShapes(shape, TopAbs_SHELL, s_map)
    chi = v_map.Extent() - e_map.Extent() + f_map.Extent()
    n_shells = max(1, s_map.Extent())
    # Closed orientable manifold shell(s): chi == 2 * (n_shells - g) -> even and <= 2 * n_shells
    euler_ok = (f_map.Extent() > 0) and (chi % 2 == 0) and (chi <= 2 * n_shells)

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    vol_mm3 = float(props.Mass())

    dfm_rate: Optional[float] = None
    if run_dfm:
        from kenforma.analysis.dfm import run_dfm_report
        rep = run_dfm_report(part)
        checks = [
            getattr(rep.draft, 'passed', True) if rep.draft is not None else True,
            getattr(rep.wall_thickness, 'passed', True) if rep.wall_thickness is not None else True,
            getattr(rep.internal_corners, 'passed', True) if rep.internal_corners is not None else True,
        ]
        dfm_rate = sum(1.0 for c in checks if c) / len(checks)

    return {
        'occ_evaluated': True,
        'brep_valid': brep_valid,
        'euler_poincare_valid': euler_ok,
        'volume_mm3': vol_mm3,
        'dfm_pass_rate': dfm_rate,
    }


def evaluate_candidate_source(
    source: str,
    *,
    case_id: str = 'candidate',
    expected_volume_mm3: Optional[float] = None,
    volume_rel_tol: float = 0.02,
    run_dfm: bool = False,
    use_occ: bool = True,
    expected_min_features: int = 1,
) -> CADEvalScore:
    """Deterministically score a candidate ``.kenforma`` script in ``[0.0, 1.0]``."""
    from kenforma.runner import KenformaRunner, kenforma_check

    if expected_volume_mm3 is not None and expected_volume_mm3 <= 0.0:
        raise ValueError(f'expected_volume_mm3 must be > 0, got {expected_volume_mm3!r}.')
    if volume_rel_tol <= 0.0:
        raise ValueError(f'volume_rel_tol must be > 0, got {volume_rel_tol!r}.')

    with tempfile.TemporaryDirectory(prefix='kf_eval_') as tmpdir:
        part_file = Path(tmpdir) / f'{case_id}.kenforma'
        part_file.write_text(source, encoding='utf-8')
        exit_code = int(kenforma_check([str(part_file)]))
        run_res = KenformaRunner().run(str(part_file))

    errors = tuple(str(e) for e in (run_res.errors or ()))
    warnings = tuple(str(w) for w in (run_res.warnings or ()))
    check_clean = (exit_code == 0) and run_res.success and (not errors)
    zero_dof = not any('degree(s) of freedom' in w.lower() for w in warnings)
    n_features = len(run_res.part.features) if run_res.part is not None else 0

    occ_evaluated = False
    brep_valid: Optional[bool] = None
    euler_ok: Optional[bool] = None
    vol_mm3: Optional[float] = None
    vol_rel_err: Optional[float] = None
    vol_score: Optional[float] = None
    dfm_rate: Optional[float] = None

    if use_occ and run_res.success and run_res.part is not None:
        try:
            occ_info = _evaluate_occ_metrics(run_res.part, run_dfm=run_dfm)
            occ_evaluated = bool(occ_info.get('occ_evaluated', False))
            if occ_evaluated:
                brep_valid = occ_info['brep_valid']
                euler_ok = occ_info['euler_poincare_valid']
                vol_mm3 = occ_info['volume_mm3']
                dfm_rate = occ_info['dfm_pass_rate']
        except Exception as exc:
            occ_evaluated = True
            brep_valid = False
            euler_ok = False
            errors = errors + (f'OCC evaluation error: {exc}',)

    if expected_volume_mm3 is not None and vol_mm3 is not None:
        vol_rel_err = abs(vol_mm3 - expected_volume_mm3) / expected_volume_mm3
        vol_score = 1.0 if vol_rel_err <= volume_rel_tol else max(0.0, 1.0 - vol_rel_err)

    # Deterministic weighted average across active components
    components: list[tuple[float, float]] = [
        (0.35, 1.0 if check_clean else (0.5 if exit_code == 1 and run_res.success else 0.0)),
        (0.15, 1.0 if (zero_dof and n_features >= expected_min_features) else 0.0),
    ]
    if occ_evaluated:
        components.append((0.25, 1.0 if (brep_valid and euler_ok) else 0.0))
        if vol_score is not None:
            components.append((0.15, vol_score))
        if dfm_rate is not None:
            components.append((0.10, dfm_rate))

    total_w = sum(w for w, _ in components)
    overall = sum(w * s for w, s in components) / total_w if total_w > 0 else 0.0

    passed = (
        check_clean
        and zero_dof
        and n_features >= expected_min_features
        and (not occ_evaluated or (bool(brep_valid) and bool(euler_ok)))
        and (vol_rel_err is None or vol_rel_err <= volume_rel_tol)
    )
    return CADEvalScore(
        case_id=case_id,
        check_exit_code=exit_code,
        check_clean=check_clean,
        zero_dof_warnings=zero_dof,
        n_features=n_features,
        occ_evaluated=occ_evaluated,
        brep_valid=brep_valid,
        euler_poincare_valid=euler_ok,
        volume_mm3=vol_mm3,
        volume_rel_error=vol_rel_err,
        volume_score=vol_score,
        dfm_pass_rate=dfm_rate,
        overall_score=overall,
        passed=passed,
        errors=errors,
        warnings=warnings,
    )


def evaluate_eval_suite(
    cases: Sequence[CADEvalCase],
    *,
    use_occ: bool = True,
) -> dict[str, Any]:
    """Run a sequence of ``CADEvalCase``s and return a JSON-serializable summary."""
    results = [
        evaluate_candidate_source(
            c.source,
            case_id=c.case_id,
            expected_volume_mm3=c.expected_volume_mm3,
            volume_rel_tol=c.volume_rel_tol,
            run_dfm=c.run_dfm,
            use_occ=use_occ,
            expected_min_features=c.expected_min_features,
        )
        for c in cases
    ]
    n = len(results)
    n_passed = sum(1 for r in results if r.passed)
    mean_score = sum(r.overall_score for r in results) / n if n else 1.0
    return {
        'n_cases': n,
        'n_passed': n_passed,
        'pass_rate': round(n_passed / n, 6) if n else 1.0,
        'mean_score': round(mean_score, 6),
        'results': [r.to_dict() for r in results],
    }
