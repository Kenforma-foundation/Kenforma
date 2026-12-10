"""Tests for kenforma.export._step.eval_context."""

from __future__ import annotations

import pytest

from kenforma.export._step.eval_context import (
    CancellationToken,
    EvaluationCancelledError,
    EvaluationContext,
)


def test_unit_scale_conversion_and_validation() -> None:
    ctx = EvaluationContext(unit_scale_mm=1000.0)
    assert ctx.to_mm(0.025) == pytest.approx(25.0)
    assert ctx.from_mm(25.0) == pytest.approx(0.025)

    with pytest.raises(ValueError, match="positive"):
        EvaluationContext(unit_scale_mm=0.0)


def test_body_registration_primary_and_deactivation() -> None:
    ctx = EvaluationContext()
    assert ctx.primary_body is None

    ctx.register_body("Base", object(), feature_name="Pad", volume_mm3=12000.0)
    ctx.register_body("Boss", object(), feature_name="Boss1", volume_mm3=3500.0)
    assert ctx.active_body_ids() == ("Base", "Boss")
    assert ctx.primary_body is not None
    assert ctx.primary_body.body_id == "Boss"

    ctx.deactivate_body("Boss")
    assert ctx.active_body_ids() == ("Base",)
    assert ctx.primary_body is not None
    assert ctx.primary_body.body_id == "Base"

    with pytest.raises(KeyError):
        ctx.set_primary_body("Boss")


def test_tnp_history_forward_resolution_split_and_delete() -> None:
    ctx = EvaluationContext()
    ctx.record_tnp_history(
        "Fillet1",
        modified={"Pad.top": ("Pad.top#a", "Pad.top#b")},
        generated={"Pad.edge_0": ("Fillet1.blend_0",)},
    )
    res_split = ctx.resolve_entity_id("Pad.top")
    assert res_split.status == "MODIFIED"
    assert res_split.current_ids == ("Pad.top#a", "Pad.top#b")
    assert res_split.last_feature == "Fillet1"

    ctx.record_tnp_history("Cut1", deleted=("Pad.top#a", "Pad.top#b"))
    res_del = ctx.resolve_entity_id("Pad.top")
    assert res_del.status == "DELETED"
    assert res_del.current_ids == ()
    assert res_del.last_feature == "Cut1"

    res_untouched = ctx.resolve_entity_id("Pad.bottom")
    assert res_untouched.status == "ACTIVE"
    assert res_untouched.current_ids == ("Pad.bottom",)
    assert res_untouched.last_feature is None


def test_cancellation_token_raises_with_stage() -> None:
    token = CancellationToken()
    ctx = EvaluationContext(cancellation=token)
    ctx.check_cancelled("Sketch1")  # no-op before cancel

    token.cancel("user pressed Esc")
    assert token.is_cancelled is True
    with pytest.raises(EvaluationCancelledError, match=r"\[Extrude1\].*user pressed Esc"):
        ctx.check_cancelled("Extrude1")


def test_warnings_timings_and_deterministic_digest() -> None:
    def _build_ctx(timing: float) -> EvaluationContext:
        ctx = EvaluationContext()
        ctx.register_body("B1", "shape_stub", feature_name="Pad", volume_mm3=400.0)
        ctx.add_warning("Cut1", "ZERO_REMOVAL", "Cut removed no material")
        ctx.record_tnp_history("Pad", generated={"sk": ("Pad.top", "Pad.bottom")})
        ctx.record_timing("Pad", timing)
        return ctx

    c1 = _build_ctx(1.23)
    c2 = _build_ctx(9.87)
    assert c1.snapshot_digest() == c2.snapshot_digest()
    assert len(c1.warnings) == 1
    assert c1.timings_ms["Pad"] == pytest.approx(1.23)
