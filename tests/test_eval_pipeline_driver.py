"""Tests for kenforma.export._step.eval_pipeline_driver."""

from __future__ import annotations

import pytest

from kenforma.export._step.eval_context import CancellationToken, EvaluationContext
from kenforma.export._step.eval_pipeline_driver import (
    FeatureEvalPipelineDriver,
    PipelineCycleError,
    PipelineFeatureSpec,
    resolve_feature_order,
)


def test_pipeline_orchestrates_extrude_boolean_dressup_and_body_op() -> None:
    feats = [
        PipelineFeatureSpec("Fillet1", "dressup", depends_on=("Union1",), params={"target_body": "Base", "radius_mm": 2.0}),
        PipelineFeatureSpec("Base", "extrude", params={"body_id": "Base", "volume_mm3": 10000.0}),
        PipelineFeatureSpec("Boss", "extrude", params={"body_id": "Boss", "volume_mm3": 2500.0}),
        PipelineFeatureSpec("Union1", "boolean", depends_on=("Base", "Boss"), params={"op": "union", "base_body": "Base", "tool_body": "Boss"}),
        PipelineFeatureSpec("DraftSkip", "dressup", suppressed=True, params={"target_body": "Base"}),
        PipelineFeatureSpec("KeepBase", "body_op", depends_on=("Fillet1",), params={"mode": "keep", "body_ids": ("Base",)}),
    ]
    ctx = EvaluationContext()
    driver = FeatureEvalPipelineDriver()
    res = driver.run(feats, ctx=ctx)

    assert res.success is True
    assert res.execution_order == ("Base", "Boss", "Union1", "Fillet1", "KeepBase")
    assert res.skipped_features == ("DraftSkip",)
    assert res.active_body_ids == ("Base",)
    assert len(res.context_digest) == 64
    assert ctx.get_body("Base").volume_mm3 == pytest.approx(12498.0)


def test_pipeline_cycle_and_cancellation() -> None:
    cyclic = [
        PipelineFeatureSpec("A", "extrude", depends_on=("B",)),
        PipelineFeatureSpec("B", "extrude", depends_on=("A",)),
    ]
    with pytest.raises(PipelineCycleError):
        resolve_feature_order(cyclic)

    token = CancellationToken()
    token.cancel("abort")
    ctx = EvaluationContext(cancellation=token)
    res = FeatureEvalPipelineDriver().run(
        [PipelineFeatureSpec("Pad", "extrude", params={"body_id": "Pad"})],
        ctx=ctx,
    )
    assert res.success is False
    assert res.failed_feature == "Pad"
    assert "abort" in res.error_message
