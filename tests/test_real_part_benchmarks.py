"""Tests for real-part end-to-end measured benchmarks and docs/performance-benchmarks.md."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
BENCH_SCRIPT = REPO_ROOT / "scripts" / "benchmark_real_parts.py"
BENCH_DOC = REPO_ROOT / "docs" / "performance-benchmarks.md"


def _load_bench_module() -> Any:
    spec = importlib.util.spec_from_file_location("benchmark_real_parts", BENCH_SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["benchmark_real_parts"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_real_part_benchmarks_plain_tier() -> None:
    """Verify non-OCC real-part benchmarks execute cleanly and produce structured Markdown."""
    mod = _load_bench_module()
    data = mod.run_all_benchmarks(include_occ=False)
    assert "environment" in data
    assert "accelerator" in data["environment"]
    assert len(data["rows"]) >= 25
    categories = {r["category"] for r in data["rows"]}
    assert {
        "CLI",
        "Part API",
        "Solver",
        "Assembly",
        "Multiphysics CLI",
        "Multiphysics Part API",
        "Scale GPU Pipeline",
        "GPU Compute Kernels",
        "Scale Assembly",
    }.issubset(categories)
    for row in data["rows"]:
        assert row["cold_ms"] >= 0.0
        if row["category"] in ("CLI", "Multiphysics CLI"):
            assert row["detail"] == "exit=0"

    md = mod.render_markdown_report(data)
    assert "| Category | Benchmark | Cold (ms) | Warm (ms) | Speedup | Details |" in md
    assert "ConstraintSolver + cluster_memo_cache" in md
    assert "Accelerator / Compute Device" in md


def test_performance_benchmarks_doc_has_real_measured_tables() -> None:
    """Verify docs/performance-benchmarks.md exists and contains measured Wave 1-4 tables."""
    assert BENCH_DOC.is_file()
    text = BENCH_DOC.read_text(encoding="utf-8")
    assert "## Environment" in text
    assert "## Measured Results" in text
    for expected in (
        "Accelerator / Compute Device",
        "OCC Build + Cache",
        "OCC STEP Cache",
        "OCC Partial Rebuild",
        "Drawing Parallel HLR",
        "CLI",
        "Part API",
        "Multiphysics CLI",
        "Multiphysics Part API",
        "Scale GPU Pipeline",
        "GPU Compute Kernels",
        "Scale Assembly",
        "Solver",
        "Assembly",
        "first_hour.kenforma",
        "castle_dice_tower.kenforma",
        "drawings/bracket.kendraw",
    ):
        assert expected in text, f"Missing {expected!r} in docs/performance-benchmarks.md"


@pytest.mark.occ
def test_real_part_benchmarks_occ_tier() -> None:
    """Verify live OCC B-Rep build + cache + parallel HLR drawing benchmarks execute cleanly."""
    pytest.importorskip("OCC.Core.BRepPrimAPI", reason="pythonocc-core required")
    mod = _load_bench_module()
    rows = mod.bench_occ_build_and_drawing()
    assert len(rows) >= 5
    names = {r.name for r in rows}
    assert "first_hour.kenforma" in names
    assert "drawings/bracket.kendraw (SVG)" in names
    for row in rows:
        assert row.cold_ms > 0.0
        assert row.warm_ms is not None and row.warm_ms > 0.0

    scale_mod = mod._load_scale_helpers()
    pr_rows = scale_mod.bench_occ_prefix_checkpoint_partial_rebuild()
    assert len(pr_rows) == 1
    assert pr_rows[0]["category"] == "OCC Partial Rebuild"
    assert pr_rows[0]["cold_ms"] > 0.0
    assert pr_rows[0]["warm_ms"] > 0.0
    assert "rebuilt=1" in pr_rows[0]["detail"]
