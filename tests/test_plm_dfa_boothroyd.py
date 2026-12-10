"""Tests for PLM v10: Design-for-Assembly (Boothroyd-Dewhurst) & Part-Count Consolidation."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.plm.dfa_boothroyd import (
    DFAPartSpec,
    IDEAL_PART_TIME_S,
    analyze_dfa_assembly,
)


def test_zero_occ_qt_gl_import_probe() -> None:
    """Module must import cleanly with zero OCC, PyQt6, or OpenGL loaded."""
    code = (
        "import sys; "
        "import kenforma.plm.dfa_boothroyd as dfa; "
        "bad = [m for m in sys.modules if m.startswith(('OCC', 'PyQt6', 'OpenGL'))]; "
        "assert not bad, f'Forbidden imports loaded: {bad}'"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_dfa_baseline_vs_consolidated_redesign() -> None:
    """Consolidating non-essential fasteners & switching to snap-fit raises E_ma & cuts cost."""
    baseline = [
        DFAPartSpec(
            part_id="P-01",
            name="Base Housing",
            qty=1,
            alpha_deg=360.0,
            beta_deg=180.0,
            fastening_method="none",
            is_base_part=True,
        ),
        DFAPartSpec(
            part_id="P-02",
            name="Rotor Shaft",
            qty=1,
            alpha_deg=180.0,
            beta_deg=0.0,
            fastening_method="press_fit",
            has_relative_motion=True,
        ),
        DFAPartSpec(
            part_id="P-03",
            name="Top Cover",
            qty=1,
            alpha_deg=360.0,
            beta_deg=180.0,
            fastening_method="screw",
            required_for_assembly_or_service=True,
        ),
        DFAPartSpec(
            part_id="P-04",
            name="M4 Mounting Screw",
            qty=4,
            alpha_deg=360.0,
            beta_deg=0.0,
            max_dim_mm=12.0,
            fastening_method="screw",
            tangles_or_nests=False,
        ),
        DFAPartSpec(
            part_id="P-05",
            name="Separate Bracket",
            qty=1,
            alpha_deg=360.0,
            beta_deg=360.0,
            fastening_method="screw",
            self_locating=False,
            restricted_access=True,
        ),
    ]
    r_base = analyze_dfa_assembly("MotorModule v1", baseline, labor_rate_usd_hr=60.0)

    assert r_base.total_part_count == 8
    assert r_base.theoretical_min_part_count == 3
    assert r_base.eliminable_part_count == 5
    assert r_base.dfa_efficiency == pytest.approx(
        (IDEAL_PART_TIME_S * 3) / r_base.total_assembly_time_s, rel=1e-12
    )
    assert r_base.assembly_labor_cost_usd == pytest.approx(
        (r_base.total_assembly_time_s / 3600.0) * 60.0, rel=1e-12
    )
    # 4 screws have the largest consolidation savings
    assert r_base.recommendations[0].part_id == "P-04"

    # Redesigned assembly: integrate bracket, snap-fit cover, eliminate 4 screws
    redesign = [
        DFAPartSpec(part_id="P-01", name="Base Housing", qty=1, alpha_deg=360.0, beta_deg=180.0, fastening_method="none", is_base_part=True),
        DFAPartSpec(part_id="P-02", name="Rotor Shaft", qty=1, alpha_deg=180.0, beta_deg=0.0, fastening_method="press_fit", has_relative_motion=True),
        DFAPartSpec(part_id="P-03", name="Snap-Fit Cover", qty=1, alpha_deg=180.0, beta_deg=180.0, fastening_method="snap_fit", required_for_assembly_or_service=True),
    ]
    r_new = analyze_dfa_assembly("MotorModule v2", redesign, labor_rate_usd_hr=60.0)

    assert r_new.total_part_count == 3
    assert r_new.eliminable_part_count == 0
    assert r_new.dfa_efficiency > r_base.dfa_efficiency * 2.0
    assert r_new.assembly_labor_cost_usd < r_base.assembly_labor_cost_usd

    payload = json.loads(json.dumps(r_base.to_dict()))
    assert payload["theoretical_min_part_count"] == 3
    md = r_base.to_markdown()
    assert "Boothroyd-Dewhurst DFA Dossier" in md and "MotorModule v1" in md


def test_handling_and_insertion_penalty_monotonicity() -> None:
    """Asymmetry, tangling, two-hand weight, and restricted access strictly increase time."""
    easy = analyze_dfa_assembly(
        "Easy",
        [DFAPartSpec(part_id="A", name="Pin", alpha_deg=180.0, beta_deg=0.0, fastening_method="snap_fit", is_base_part=True)],
    )
    hard = analyze_dfa_assembly(
        "Hard",
        [
            DFAPartSpec(
                part_id="A",
                name="Spring",
                alpha_deg=360.0,
                beta_deg=360.0,
                tangles_or_nests=True,
                fragile_or_slippery=True,
                two_hands_required=True,
                self_locating=False,
                restricted_access=True,
                fastening_method="weld",
                is_base_part=True,
            )
        ],
    )
    assert hard.total_handling_time_s > easy.total_handling_time_s
    assert hard.total_insertion_time_s > easy.total_insertion_time_s


def test_validation_refusals() -> None:
    """Invalid inputs raise clear ValueError diagnostics."""
    with pytest.raises(ValueError, match="non-empty"):
        analyze_dfa_assembly("Asm", [])
    with pytest.raises(ValueError, match="qty"):
        analyze_dfa_assembly("Asm", [DFAPartSpec(part_id="P1", name="X", qty=0)])
    with pytest.raises(ValueError, match="Unknown fastening_method"):
        analyze_dfa_assembly("Asm", [DFAPartSpec(part_id="P1", name="X", fastening_method="magic")])
    with pytest.raises(ValueError, match="alpha_deg"):
        analyze_dfa_assembly("Asm", [DFAPartSpec(part_id="P1", name="X", alpha_deg=400.0)])
    with pytest.raises(ValueError, match="labor_rate_usd_hr"):
        analyze_dfa_assembly("Asm", [DFAPartSpec(part_id="P1", name="X")], labor_rate_usd_hr=0.0)
