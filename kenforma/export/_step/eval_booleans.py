"""Modular OCC boolean dispatcher with automatic boolean_healing fallback & volume guard."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

VALID_BOOLEAN_ALIASES: dict[str, str] = {
    "union": "fuse",
    "fuse": "fuse",
    "add": "fuse",
    "difference": "cut",
    "cut": "cut",
    "subtract": "cut",
    "intersection": "common",
    "common": "common",
}


class BooleanEvalError(RuntimeError):
    """Raised when a boolean operation fails or produces an empty/invalid solid."""


@dataclass(frozen=True)
class BooleanEvalConfig:
    """Configuration for modular OCC boolean evaluation and volume guards."""

    min_volume_mm3: float = 1e-6
    warn_on_noop_cut: bool = True
    use_healing_fallback: bool = True
    unify_same_domain: bool = False
    fuzzy_tolerance_mm: float = 0.0

    def validate(self) -> None:
        if self.min_volume_mm3 < 0.0:
            raise ValueError("min_volume_mm3 must be >= 0")
        if self.fuzzy_tolerance_mm < 0.0:
            raise ValueError("fuzzy_tolerance_mm must be >= 0")


@dataclass(frozen=True)
class BooleanEvalResult:
    """Result of an OCC boolean evaluation with volume telemetry and healing status."""

    op: str
    feature_name: str
    shape: Any
    is_valid: bool
    used_healing_fallback: bool
    volume_before_mm3: float
    volume_after_mm3: float
    volume_delta_mm3: float
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "op": self.op,
            "feature_name": self.feature_name,
            "is_valid": bool(self.is_valid),
            "used_healing_fallback": bool(self.used_healing_fallback),
            "volume_before_mm3": float(self.volume_before_mm3),
            "volume_after_mm3": float(self.volume_after_mm3),
            "volume_delta_mm3": float(self.volume_delta_mm3),
            "warnings": list(self.warnings),
        }


def normalize_boolean_op(op: str) -> str:
    """Normalize user boolean op name to canonical OCC op ('fuse', 'cut', 'common')."""
    key = op.strip().lower()
    if key not in VALID_BOOLEAN_ALIASES:
        raise ValueError(f"Unsupported boolean op {op!r}; expected one of {sorted(VALID_BOOLEAN_ALIASES)}")
    return VALID_BOOLEAN_ALIASES[key]


def _shape_volume_mm3(shape: Any) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return float(props.Mass())


def _is_valid_solid(shape: Any) -> bool:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    if shape is None or shape.IsNull():
        return False
    return bool(BRepCheck_Analyzer(shape).IsValid())


def _run_direct_occ_boolean(op: str, base_shape: Any, tool_shape: Any, fuzzy_mm: float) -> Any:
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse

    if op == "fuse":
        algo = BRepAlgoAPI_Fuse(base_shape, tool_shape)
    elif op == "cut":
        algo = BRepAlgoAPI_Cut(base_shape, tool_shape)
    else:
        algo = BRepAlgoAPI_Common(base_shape, tool_shape)

    if fuzzy_mm > 0.0:
        algo.SetFuzzyValue(fuzzy_mm)
    algo.Build()
    if not algo.IsDone():
        raise BooleanEvalError(f"OCC {op} failed to build")
    return algo.Shape()


def eval_boolean_op(
    op: str,
    base_shape: Any,
    tool_shape: Any,
    *,
    feature_name: str = "Boolean",
    config: BooleanEvalConfig | None = None,
) -> BooleanEvalResult:
    """Execute OCC boolean with volume guard and automatic boolean_healing fallback."""
    cfg = config or BooleanEvalConfig()
    cfg.validate()
    canon_op = normalize_boolean_op(op)

    vol_before = _shape_volume_mm3(base_shape)
    warnings: list[str] = []
    used_healing = False
    result_shape: Any = None
    is_valid = False

    try:
        result_shape = _run_direct_occ_boolean(canon_op, base_shape, tool_shape, cfg.fuzzy_tolerance_mm)
        is_valid = _is_valid_solid(result_shape)
    except Exception as exc:
        if not cfg.use_healing_fallback:
            raise BooleanEvalError(f"{feature_name!r}: {canon_op} failed: {exc}") from exc
        warnings.append(f"Direct {canon_op} failed ({exc}); invoking boolean_healing fallback")

    if (not is_valid or result_shape is None) and cfg.use_healing_fallback:
        from kenforma.geometry.boolean_healing import BooleanHealConfig, execute_healed_boolean

        heal_cfg = BooleanHealConfig(unify_same_domain=cfg.unify_same_domain)
        healed = execute_healed_boolean(canon_op, base_shape, tool_shape, config=heal_cfg)
        result_shape = healed.shape
        is_valid = bool(healed.is_valid)
        used_healing = True

    if not is_valid or result_shape is None:
        raise BooleanEvalError(f"{feature_name!r}: {canon_op} produced an invalid B-Rep solid")

    vol_after = _shape_volume_mm3(result_shape)
    if vol_after <= cfg.min_volume_mm3:
        raise BooleanEvalError(
            f"{feature_name!r}: {canon_op} produced no solid volume ({vol_after:.6f} mm3)."
        )

    vol_delta = vol_after - vol_before
    if canon_op == "cut" and cfg.warn_on_noop_cut and abs(vol_delta) <= 1e-6 * max(1.0, vol_before):
        warnings.append(
            f"Feature {feature_name!r} (cut) removed no material: volume unchanged at {vol_after:.3f} mm3."
        )

    return BooleanEvalResult(
        op=canon_op,
        feature_name=feature_name,
        shape=result_shape,
        is_valid=is_valid,
        used_healing_fallback=used_healing,
        volume_before_mm3=float(vol_before),
        volume_after_mm3=float(vol_after),
        volume_delta_mm3=float(vol_delta),
        warnings=tuple(warnings),
    )


def eval_boolean_chain(
    base_shape: Any,
    steps: list[tuple[str, str, Any]],
    *,
    config: BooleanEvalConfig | None = None,
) -> tuple[Any, list[BooleanEvalResult]]:
    """Evaluate a sequential chain of (feature_name, op, tool_shape) operations."""
    cur = base_shape
    history: list[BooleanEvalResult] = []
    for feat_name, op, tool in steps:
        res = eval_boolean_op(op, cur, tool, feature_name=feat_name, config=config)
        cur = res.shape
        history.append(res)
    return cur, history
