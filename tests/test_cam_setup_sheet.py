"""Tests for multi-operation CNC setup sheet, tool-crib list, and cycle-time/cost rollup."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.cam.setup_sheet import (
    SetupOperationEntry,
    SetupSheetReport,
    SetupSheetSpec,
    compile_setup_sheet,
)


def test_zero_occ_qt_opengl_import_probe():
    code = (
        'import sys\n'
        'from kenforma.cam.setup_sheet import SetupOperationEntry, SetupSheetSpec, compile_setup_sheet\n'
        'assert SetupSheetSpec is not None and callable(compile_setup_sheet)\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout


def test_tool_change_transitions_cycle_time_and_cost_rollup():
    spec = SetupSheetSpec(
        part_number='BRK-400',
        revision='B',
        stock_dims_mm=(120.0, 80.0, 25.0),
        material='6061-T6 Aluminum',
        work_offset='G54',
        machine_rate_usd_per_hr=120.0,
        tool_change_time_s=10.0,
        setup_time_min=30.0,
    )
    # T1 -> T1 (no change) -> T2 (change 1) -> T1 (change 2)
    ops = [
        SetupOperationEntry(30, 'Pocket', 2, '10mm 3-Flute Endmill', 8000, 1200, 90.0, 'flood'),
        SetupOperationEntry(10, 'Face Top', 1, '50mm Face Mill', 4500, 1500, 40.0, 'flood', 'Skim 1mm'),
        SetupOperationEntry(20, 'Face Step', 1, '50mm Face Mill', 4500, 1500, 30.0, 'flood'),
        SetupOperationEntry(40, 'Finish Top', 1, '50mm Face Mill', 5000, 1200, 20.0, 'mist'),
    ]
    report = compile_setup_sheet(spec, ops, batch_qty=60)
    assert isinstance(report, SetupSheetReport)
    assert [op.op_number for op in report.operations] == [10, 20, 30, 40]
    assert len(report.tool_list) == 2
    assert [t.tool_number for t in report.tool_list] == [1, 2]
    assert report.tool_list[0].op_numbers == (10, 20, 40)
    assert report.tool_list[0].total_cutting_time_s == pytest.approx(90.0)
    assert report.tool_change_count == 2
    assert report.cutting_time_s == pytest.approx(180.0)
    assert report.total_cycle_time_s == pytest.approx(200.0)
    # Machine cost = (200 / 3600) * 120 = $6.6667
    assert report.machine_cost_per_part_usd == pytest.approx((200.0 / 3600.0) * 120.0)
    # Setup cost = (0.5 hr * $120) / 60 = $1.00 / part
    assert report.amortized_setup_cost_usd == pytest.approx(1.0)
    assert report.total_cost_per_part_usd == pytest.approx(report.machine_cost_per_part_usd + 1.0)


def test_batch_amortization_and_markdown_json_roundtrip():
    spec = SetupSheetSpec(
        part_number='HSG-900',
        revision='A',
        stock_dims_mm=(100.0, 100.0, 50.0),
        material='304 Stainless',
        machine_rate_usd_per_hr=100.0,
        tool_change_time_s=8.0,
        setup_time_min=60.0,
    )
    ops = [
        SetupOperationEntry(10, 'Rough Bore', 5, '16mm Carbide EM', 3200, 450, 120.0, 'flood'),
        SetupOperationEntry(20, 'Finish Bore', 5, '16mm Carbide EM', 3600, 300, 60.0, 'flood'),
    ]
    r_small = compile_setup_sheet(spec, ops, batch_qty=10)
    r_large = compile_setup_sheet(spec, ops, batch_qty=100)
    assert r_small.tool_change_count == 0
    assert r_small.amortized_setup_cost_usd == pytest.approx(10.0)
    assert r_large.amortized_setup_cost_usd == pytest.approx(1.0)
    assert r_large.total_cost_per_part_usd < r_small.total_cost_per_part_usd

    md = r_small.to_markdown()
    assert '# CNC Setup Sheet — HSG-900 Rev A' in md
    assert 'T05' in md
    assert 'Rough Bore' in md
    assert 'Total Cost / Part' in md

    parsed = json.loads(json.dumps(r_small.to_dict()))
    assert parsed['spec']['part_number'] == 'HSG-900'
    assert parsed['tool_change_count'] == 0
    assert len(parsed['tool_list']) == 1


def test_validation_refusals():
    spec = SetupSheetSpec('P-1', 'A', (50.0, 50.0, 10.0), 'Al 6061')
    op1 = SetupOperationEntry(10, 'Face', 1, 'Face Mill', 4000, 1000, 30.0)

    with pytest.raises(ValueError, match='coolant'):
        SetupOperationEntry(10, 'Face', 1, 'Face Mill', 4000, 1000, 30.0, coolant='oil')
    with pytest.raises(ValueError, match='stock_dims_mm'):
        SetupSheetSpec('P-1', 'A', (50.0, 50.0), 'Al 6061')
    with pytest.raises(ValueError, match='non-empty'):
        compile_setup_sheet(spec, [])
    with pytest.raises(ValueError, match='batch_qty'):
        compile_setup_sheet(spec, [op1], batch_qty=0)
    with pytest.raises(ValueError, match='Duplicate op_number'):
        compile_setup_sheet(spec, [op1, op1], batch_qty=10)
