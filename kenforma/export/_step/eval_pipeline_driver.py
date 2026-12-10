"""Top-level feature-tree evaluation driver orchestrating modular kernel stages.

Coordinates ``EvaluationContext``, deterministic topological feature ordering,
suppression and cancellation handling, and pluggable stage handlers for
booleans, sweeps/lofts, dress-ups, and body operations without requiring
OpenCASCADE at import time.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import time
from typing import Any, Callable, Mapping, Sequence

from kenforma.export._step.eval_body_ops import BodyFilterSpec, apply_body_filter
from kenforma.export._step.eval_context import (
    EvaluationCancelledError,
    EvaluationContext,
)


class PipelineCycleError(ValueError):
    """Raised when the feature dependency graph contains a cycle."""


@dataclass(frozen=True)
class PipelineFeatureSpec:
    """Declarative node in the modular feature evaluation pipeline."""

    name: str
    kind: str  # "extrude" | "boolean" | "sweep_loft" | "dressup" | "body_op" | custom
    depends_on: tuple[str, ...] = ()
    params: dict[str, Any] = field(default_factory=dict)
    suppressed: bool = False


@dataclass(frozen=True)
class PipelineRunResult:
    """Structured outcome of executing a feature-tree pipeline."""

    success: bool
    execution_order: tuple[str, ...]
    skipped_features: tuple[str, ...]
    failed_feature: str | None
    error_message: str
    active_body_ids: tuple[str, ...]
    context_digest: str
    warnings: tuple[str, ...]


FeatureHandler = Callable[[PipelineFeatureSpec, EvaluationContext], None]


def resolve_feature_order(
    features: Sequence[PipelineFeatureSpec],
) -> tuple[PipelineFeatureSpec, ...]:
    """Deterministically topologically sort features via Kahn's algorithm."""
    by_name = {f.name: f for f in features}
    if len(by_name) != len(features):
        raise ValueError("Duplicate feature names in pipeline")

    in_deg: dict[str, int] = {f.name: 0 for f in features}
    children: dict[str, list[str]] = {f.name: [] for f in features}
    order_hint = {f.name: idx for idx, f in enumerate(features)}

    for feat in features:
        for dep in feat.depends_on:
            if dep not in by_name:
                raise KeyError(f"Feature {feat.name!r} depends on unknown feature {dep!r}")
            children[dep].append(feat.name)
            in_deg[feat.name] += 1

    ready = sorted((n for n, d in in_deg.items() if d == 0), key=lambda n: order_hint[n])
    q: deque[str] = deque(ready)
    ordered: list[PipelineFeatureSpec] = []

    while q:
        cur = q.popleft()
        ordered.append(by_name[cur])
        newly_ready: list[str] = []
        for nxt in children[cur]:
            in_deg[nxt] -= 1
            if in_deg[nxt] == 0:
                newly_ready.append(nxt)
        if newly_ready:
            merged = sorted(list(q) + newly_ready, key=lambda n: order_hint[n])
            q = deque(merged)

    if len(ordered) != len(features):
        remaining = sorted(set(by_name) - {f.name for f in ordered})
        raise PipelineCycleError(f"Feature dependency cycle detected involving: {remaining}")
    return tuple(ordered)


def _default_extrude_handler(spec: PipelineFeatureSpec, ctx: EvaluationContext) -> None:
    body_id = str(spec.params.get("body_id", spec.name))
    vol = float(spec.params.get("volume_mm3", 1000.0))
    ctx.register_body(body_id, {"kind": "extrude", "name": spec.name}, feature_name=spec.name, volume_mm3=vol)
    ctx.record_tnp_history(spec.name, generated={spec.name: (f"{spec.name}.top", f"{spec.name}.bottom")})


def _default_boolean_handler(spec: PipelineFeatureSpec, ctx: EvaluationContext) -> None:
    op = str(spec.params.get("op", "union")).lower()
    base_id = str(spec.params.get("base_body", ""))
    tool_id = str(spec.params.get("tool_body", ""))
    base = ctx.get_body(base_id)
    tool = ctx.get_body(tool_id)
    if op == "union":
        new_vol = base.volume_mm3 + tool.volume_mm3
    elif op == "difference":
        new_vol = max(0.0, base.volume_mm3 - tool.volume_mm3)
        if new_vol == base.volume_mm3:
            ctx.add_warning(spec.name, "ZERO_REMOVAL", "Boolean difference removed no volume")
    elif op == "intersection":
        new_vol = min(base.volume_mm3, tool.volume_mm3)
    else:
        raise ValueError(f"Unsupported boolean op {op!r}")
    ctx.deactivate_body(tool_id)
    ctx.register_body(
        base_id,
        {"kind": "boolean", "op": op, "tool": tool_id},
        feature_name=spec.name,
        volume_mm3=new_vol,
    )


def _default_sweep_loft_handler(spec: PipelineFeatureSpec, ctx: EvaluationContext) -> None:
    body_id = str(spec.params.get("body_id", spec.name))
    vol = float(spec.params.get("volume_mm3", 500.0))
    ctx.register_body(body_id, {"kind": "sweep_loft", "name": spec.name}, feature_name=spec.name, volume_mm3=vol)


def _default_dressup_handler(spec: PipelineFeatureSpec, ctx: EvaluationContext) -> None:
    target = str(spec.params.get("target_body", ""))
    slot = ctx.get_body(target)
    radius_mm = float(spec.params.get("radius_mm", 1.0))
    if radius_mm <= 0.0:
        raise ValueError(f"Dress-up radius must be positive, got {radius_mm}")
    ctx.record_tnp_history(spec.name, modified={f"{target}.top": (f"{target}.top#filleted",)})
    ctx.register_body(
        target,
        {"kind": "dressup", "radius_mm": radius_mm},
        feature_name=spec.name,
        volume_mm3=max(0.0, slot.volume_mm3 - radius_mm),
    )


def _default_body_op_handler(spec: PipelineFeatureSpec, ctx: EvaluationContext) -> None:
    mode = str(spec.params.get("mode", "keep"))
    body_ids = tuple(str(b) for b in spec.params.get("body_ids", ()))
    active_map = {b.body_id: b.shape for b in ctx.active_bodies()}
    _, removed = apply_body_filter(active_map, BodyFilterSpec(mode=mode, body_ids=body_ids))
    for rid in removed:
        ctx.deactivate_body(rid)


class FeatureEvalPipelineDriver:
    """Modular feature-tree evaluator dispatching to specialized kernel handlers."""

    def __init__(
        self,
        handlers: Mapping[str, FeatureHandler] | None = None,
    ) -> None:
        self._handlers: dict[str, FeatureHandler] = {
            "extrude": _default_extrude_handler,
            "boolean": _default_boolean_handler,
            "sweep_loft": _default_sweep_loft_handler,
            "dressup": _default_dressup_handler,
            "body_op": _default_body_op_handler,
        }
        if handlers:
            self._handlers.update(handlers)

    def register_handler(self, kind: str, handler: FeatureHandler) -> None:
        self._handlers[kind] = handler

    def run(
        self,
        features: Sequence[PipelineFeatureSpec],
        ctx: EvaluationContext | None = None,
    ) -> PipelineRunResult:
        eval_ctx = ctx or EvaluationContext()
        ordered = resolve_feature_order(features)
        executed: list[str] = []
        skipped: list[str] = []

        for feat in ordered:
            if feat.suppressed:
                skipped.append(feat.name)
                continue
            try:
                eval_ctx.check_cancelled(stage=feat.name)
                handler = self._handlers.get(feat.kind)
                if handler is None:
                    raise KeyError(f"No handler registered for feature kind {feat.kind!r}")
                t0 = time.perf_counter()
                handler(feat, eval_ctx)
                eval_ctx.record_timing(feat.name, (time.perf_counter() - t0) * 1000.0)
                executed.append(feat.name)
            except EvaluationCancelledError as exc:
                return PipelineRunResult(
                    success=False,
                    execution_order=tuple(executed),
                    skipped_features=tuple(skipped),
                    failed_feature=feat.name,
                    error_message=str(exc),
                    active_body_ids=eval_ctx.active_body_ids(),
                    context_digest=eval_ctx.snapshot_digest(),
                    warnings=tuple(w.message for w in eval_ctx.warnings),
                )
            except Exception as exc:
                return PipelineRunResult(
                    success=False,
                    execution_order=tuple(executed),
                    skipped_features=tuple(skipped),
                    failed_feature=feat.name,
                    error_message=str(exc),
                    active_body_ids=eval_ctx.active_body_ids(),
                    context_digest=eval_ctx.snapshot_digest(),
                    warnings=tuple(w.message for w in eval_ctx.warnings),
                )

        return PipelineRunResult(
            success=True,
            execution_order=tuple(executed),
            skipped_features=tuple(skipped),
            failed_feature=None,
            error_message="",
            active_body_ids=eval_ctx.active_body_ids(),
            context_digest=eval_ctx.snapshot_digest(),
            warnings=tuple(w.message for w in eval_ctx.warnings),
        )


__all__ = [
    "FeatureEvalPipelineDriver",
    "FeatureHandler",
    "PipelineCycleError",
    "PipelineFeatureSpec",
    "PipelineRunResult",
    "resolve_feature_order",
]
