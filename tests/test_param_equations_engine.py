"""Tests for AST-sandboxed parametric equation solver & design-table matrix evaluator."""

from __future__ import annotations

import json

import pytest

from kenforma.part.param_equations_engine import (
    EquationCycleError,
    EquationSecurityError,
    ParamEquation,
    convert_unit_value,
    evaluate_design_table,
    solve_param_equations,
)


def test_parametric_equations_and_design_table_matrix() -> None:
    eqs = [
        ParamEquation("bolt_pcd", "outer_dia - 2.0 * flange_margin", "mm"),
        ParamEquation("outer_dia", "bore_dia + 2.0 * wall_t", "mm"),
        ParamEquation("bore_dia", "60.0", "mm"),
        ParamEquation("wall_t", "12.0", "mm"),
        ParamEquation("flange_margin", "8.0", "mm"),
        ParamEquation("area_mm2", "pi * (outer_dia / 2.0) ** 2", "mm2"),
    ]
    rows = evaluate_design_table(
        eqs,
        {
            "Small": {"bore_dia": 40.0},
            "Large": {"bore_dia": 100.0, "wall_t": 15.0},
        },
    )
    assert len(rows) == 2
    by_name = {r.config_name: r for r in rows}
    assert by_name["Small"].values["outer_dia"] == pytest.approx(64.0)
    assert by_name["Small"].values["bolt_pcd"] == pytest.approx(48.0)
    assert by_name["Large"].values["outer_dia"] == pytest.approx(130.0)
    assert by_name["Large"].values["bolt_pcd"] == pytest.approx(114.0)
    assert '"config_name": "Large"' in json.dumps(by_name["Large"].to_dict())
    assert convert_unit_value(1.0, "inch", "mm") == pytest.approx(25.4)


def test_cycle_detection_and_ast_sandbox_security() -> None:
    cyclic = [ParamEquation("a", "b + 1"), ParamEquation("b", "a + 1")]
    with pytest.raises(EquationCycleError):
        solve_param_equations(cyclic)

    unsafe = [ParamEquation("x", "__import__('os').system('echo hi')")]
    with pytest.raises(EquationSecurityError):
        solve_param_equations(unsafe)

    attr_access = [ParamEquation("x", "(1).__class__")]
    with pytest.raises(EquationSecurityError):
        solve_param_equations(attr_access)
