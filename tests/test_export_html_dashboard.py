"""Tests for Export v10 self-contained HTML5 engineering dashboard."""

from __future__ import annotations

import json
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from kenforma.export.html_dashboard import (
    CostBreakdownItem,
    DashboardKPI,
    DashboardTableRow,
    EngineeringDashboardSpec,
    MarginBarItem,
    compile_html_dashboard,
)


def _sample_dashboard(*, failing_margin: bool = False) -> EngineeringDashboardSpec:
    return EngineeringDashboardSpec(
        project_name='6U CubeSat Bus & Payload',
        part_number='SAT-6U-001',
        revision='C',
        kpis=(
            DashboardKPI('K1', 'Dry Mass', 9.4, 'kg', '<= 12.0 kg', 'PASS'),
            DashboardKPI('K2', 'Peak Temp', 68.5, 'C', '<= 70.0 C', 'WARN'),
            DashboardKPI('K3', 'Unit Cost', '$42,500', 'USD', '<= $50k', 'PASS'),
        ),
        margins=(
            MarginBarItem('Chassis Buckling', 'STRUCTURAL', 2.45, 1.50),
            MarginBarItem('Solar Hinge Lug', 'STRUCTURAL', 1.10 if failing_margin else 1.85, 1.50),
            MarginBarItem('Battery Thermal', 'THERMAL', 1.62, 1.25),
        ),
        cost_items=(
            CostBreakdownItem('CNC Structure', 12000.0, 3.2, 85.0),
            CostBreakdownItem('Solar Arrays', 18500.0, 2.4, 140.0),
            CostBreakdownItem('Avionics & EPS', 12000.0, 3.8, 210.0),
        ),
        rows=(
            DashboardTableRow('REQ-01', '6U Envelope', 'MECHANICAL', '100x226.3x366 mm', 'PASS', 'CDS Rev 14'),
            DashboardTableRow('REQ-02', 'Eclipse DoD', 'POWER', '28% DoD', 'WARN', 'Margin < 5%'),
        ),
    )


def test_dashboard_rollups_svg_charts_and_self_contained_html5() -> None:
    dash = compile_html_dashboard(_sample_dashboard(failing_margin=False))
    assert dash.overall_status == 'WARN'
    assert dash.total_cost_usd == pytest.approx(42500.0, rel=1e-9)
    assert dash.total_mass_kg == pytest.approx(9.4, rel=1e-9)
    assert dash.total_co2e_kg == pytest.approx(435.0, rel=1e-9)
    assert dash.min_safety_factor == pytest.approx(1.62, rel=1e-9)
    assert dash.governing_margin_name == 'Battery Thermal'

    # Both inline SVG charts parse cleanly as XML
    m_root = ET.fromstring(dash.margins_svg)
    c_root = ET.fromstring(dash.cost_svg)
    assert m_root.attrib['id'] == 'margin-bar-chart'
    assert c_root.attrib['id'] == 'cost-breakdown-chart'

    # Self-contained HTML5 with filter controls, embedded JSON, and SHA-256
    assert dash.html5.startswith('<!DOCTYPE html>')
    assert 'id="row-filter"' in dash.html5
    assert 'id="status-filter"' in dash.html5
    assert 'id="kenforma-dashboard-data"' in dash.html5
    assert dash.content_sha256 in dash.html5
    assert '6U CubeSat Bus &amp; Payload' in dash.html5
    # Deterministic SHA-256 across repeated compilations
    dash2 = compile_html_dashboard(_sample_dashboard(failing_margin=False))
    assert dash.content_sha256 == dash2.content_sha256

    # Failing safety margin escalates overall status to FAIL
    dash_fail = compile_html_dashboard(_sample_dashboard(failing_margin=True))
    assert dash_fail.overall_status == 'FAIL'
    assert dash_fail.governing_margin_name == 'Solar Hinge Lug'

    payload = json.loads(dash.to_json())
    assert payload['content_sha256'] == dash.content_sha256


def test_validation_refusals() -> None:
    with pytest.raises(TypeError):
        compile_html_dashboard('bad')  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        DashboardKPI('K1', 'Mass', 5.0, status='UNKNOWN')
    with pytest.raises(ValueError):
        MarginBarItem('Lug', 'FEM', -1.0, 1.5)
    with pytest.raises(ValueError):
        CostBreakdownItem('CNC', -100.0)
    with pytest.raises(ValueError):
        EngineeringDashboardSpec('Proj', 'PN', 'A', kpis=())


def test_fresh_subprocess_zero_occ_qt_gl() -> None:
    code = (
        'import sys\n'
        'import kenforma.export.html_dashboard\n'
        'loaded = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not loaded, f"Unexpected heavy imports: {loaded}"\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
