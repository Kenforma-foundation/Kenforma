"""Tests for per-bend allowance/deduction/K-factor/DIN 6935 overrides (Sprint 96 Track 1)."""

from __future__ import annotations

import subprocess
import sys

import pytest

from kenforma.sheet_metal.band_parameters import (
    DEFAULT_GAUGE_TABLE,
    BendOverride,
    compute_din6935_compensation,
    dump_gauge_table_csv,
    dump_gauge_table_json,
    load_gauge_table_csv,
    load_gauge_table_json,
    resolve_bend_parameters,
    resolve_bend_sequence,
)
from kenforma.units import mm


def test_bend_parameter_all_four_methods() -> None:
    r_kf = resolve_bend_parameters('B1', 2.0 * mm, 3.0 * mm, 90.0, default_k_factor=0.44)
    assert r_kf.method_used == 'k_factor'
    assert r_kf.effective_k_factor == pytest.approx(0.44)
    assert r_kf.bend_allowance_mm > 5.0
    assert r_kf.bend_deduction_mm > 2.0

    r_ba = resolve_bend_parameters(
        'B2', 2.0 * mm, 3.0 * mm, 90.0, override=BendOverride('B2', 'bend_allowance', 6.2)
    )
    assert r_ba.bend_allowance_mm == pytest.approx(6.2)
    assert r_ba.bend_deduction_mm == pytest.approx(2.0 * r_ba.outside_setback_mm - 6.2)

    r_bd = resolve_bend_parameters(
        'B3', 2.0 * mm, 3.0 * mm, 90.0, override=BendOverride('B3', 'bend_deduction', 3.5)
    )
    assert r_bd.bend_deduction_mm == pytest.approx(3.5)
    assert r_bd.bend_allowance_mm == pytest.approx(2.0 * r_bd.outside_setback_mm - 3.5)

    r_din = resolve_bend_parameters(
        'B4', 2.0 * mm, 3.0 * mm, 90.0, override=BendOverride('B4', 'din_6935')
    )
    bd_din, ba_din, k_din = compute_din6935_compensation(2.0, 3.0, 90.0)
    assert r_din.bend_deduction_mm == pytest.approx(bd_din)
    assert r_din.bend_allowance_mm == pytest.approx(ba_din)
    assert 0.25 <= k_din <= 0.50


def test_bend_sequence_and_gauge_table_csv_json_roundtrip() -> None:
    seq = resolve_bend_sequence(
        [('B1', 90.0), ('B2', 60.0), ('B3', 90.0)],
        thickness=2.0 * mm,
        default_bend_radius=3.0 * mm,
        overrides={'B2': BendOverride('B2', 'din_6935', bend_radius_mm=4.0)},
    )
    assert len(seq) == 3
    assert seq[1].method_used == 'din_6935'
    assert seq[1].bend_radius_mm == pytest.approx(4.0)

    csv_text = dump_gauge_table_csv(DEFAULT_GAUGE_TABLE)
    reloaded_csv = load_gauge_table_csv(csv_text)
    assert len(reloaded_csv) == len(DEFAULT_GAUGE_TABLE)
    assert reloaded_csv[0].gauge_name == DEFAULT_GAUGE_TABLE[0].gauge_name

    json_text = dump_gauge_table_json(DEFAULT_GAUGE_TABLE)
    reloaded_json = load_gauge_table_json(json_text)
    assert reloaded_json == DEFAULT_GAUGE_TABLE


def test_band_parameters_zero_occ_and_sketch_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.sheet_metal.band_parameters import compute_din6935_compensation\n'
        'bd, ba, k = compute_din6935_compensation(2.0, 3.0, 90.0)\n'
        'assert ba > 0 and bd > 0\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
