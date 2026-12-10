"""OCC smoke for ``tests/pattern_benchmark.py``.

The full N=6/24/48 median-of-3 run is the script, not this file. This
walks every strategy once on N=2 so collection under ``-m occ`` proves
the harness imports, builds seeds, and returns a markdown table. Face
count, solids, BRepCheck and relative volume must match pairwise (B1).
N=24 is a separate ``slow`` pin.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')

from tests.pattern_benchmark import (
    CELLSBUILDER,
    MULTITOOL,
    MULTITOOL_PARALLEL_OBB,
    PAIRWISE,
    PAIRWISE_CUT_RUN_PARALLEL,
    PAIRWISE_FUSE_RUN_PARALLEL,
    STRATEGIES,
    VOLUME_REL_TOL,
    equality_mismatches,
    format_markdown,
    host_info,
    pairwise_parallel_note,
    run_benchmark,
    six_plus_six_wheel_part,
    wheel_seed_part,
)


def _assert_equals_pairwise(rows):
    pairwise = next(row for row in rows if row.strategy == PAIRWISE)
    assert not equality_mismatches(rows)
    assert pairwise.n_faces > 0
    for row in rows:
        assert row.n_faces == pairwise.n_faces, (row.strategy, row.n_faces)
        assert row.n_solids == pairwise.n_solids, (row.strategy, row.n_solids)
        assert row.valid == pairwise.valid, row.strategy
        assert abs(row.volume_delta_mm3) <= VOLUME_REL_TOL * abs(
            pairwise.volume_mm3), (row.strategy, row.volume_delta_mm3)


def test_pattern_benchmark_strategies_run_on_n2():
    """N=2, one trial: faces/solids/valid/Δvol match pairwise."""
    rows = run_benchmark(counts=(2,), repeats=1, warmup=False)
    assert [row.strategy for row in rows] == list(STRATEGIES)
    assert all(row.count == 2 for row in rows)
    failed = [row for row in rows if row.error]
    assert not failed, {row.strategy: row.error for row in failed}
    pairwise = next(row for row in rows if row.strategy == PAIRWISE)
    assert pairwise.volume_mm3 > 0.0
    assert pairwise.n_solids == 1
    assert pairwise.valid
    assert pairwise.volume_delta_mm3 == pytest.approx(0.0, abs=1e-12)
    _assert_equals_pairwise(rows)
    table = format_markdown(rows, repeats=1)
    for name in (PAIRWISE, MULTITOOL, MULTITOOL_PARALLEL_OBB, CELLSBUILDER):
        assert f'`{name}`' in table
    assert 'Δ vol vs pairwise' in table
    assert 'BRepCheck' in table
    assert 'cpu_count:' in table
    info = host_info()
    assert info.occ_version in table
    assert info.hostname in table
    assert 'BRepCheck_Analyzer.IsValid()' in table
    assert 'self-intersection' in table
    note = pairwise_parallel_note()
    assert note in table
    assert PAIRWISE_FUSE_RUN_PARALLEL is True
    assert PAIRWISE_CUT_RUN_PARALLEL is False
    assert 'Fuse on' in note
    assert 'Cut off' in note
    import inspect

    from kenforma.export.step import FeatureEvaluator

    fuse_src = inspect.getsource(FeatureEvaluator._fuse_parallel)
    cut_src = inspect.getsource(FeatureEvaluator._cut)
    assert 'parallel=True' in fuse_src
    assert 'parallel=True' not in cut_src


def test_equality_mismatches_flags_faces_and_volume():
    """B1 comparator: face delta or |Δvol| above 1e-6·vol is a MISMATCH."""
    from tests.pattern_benchmark import StrategyResult

    pairwise = StrategyResult(
        count=2, strategy=PAIRWISE, median_s=1.0, trials_s=(1.0,),
        volume_mm3=1.0e6, volume_delta_mm3=0.0, n_faces=10, n_solids=1,
        valid=True)
    faces = StrategyResult(
        count=2, strategy=MULTITOOL, median_s=1.0, trials_s=(1.0,),
        volume_mm3=1.0e6, volume_delta_mm3=0.0, n_faces=11, n_solids=1,
        valid=True)
    volume = StrategyResult(
        count=2, strategy=CELLSBUILDER, median_s=1.0, trials_s=(1.0,),
        volume_mm3=1.0e6 + 2.0, volume_delta_mm3=2.0, n_faces=10, n_solids=1,
        valid=True)
    msgs = equality_mismatches([pairwise, faces, volume])
    assert any('faces 11 != pairwise 10' in line for line in msgs)
    assert any(
        'cellsbuilder' in line and '|Δvol|=' in line for line in msgs)


@pytest.mark.slow
@pytest.mark.timeout(600)
def test_pattern_benchmark_n24_equals_pairwise():
    """B1: one trial at N=24, where neighbouring blade roots can interact."""
    rows = run_benchmark(counts=(24,), repeats=1, warmup=False)
    assert [row.strategy for row in rows] == list(STRATEGIES)
    failed = [row for row in rows if row.error]
    assert not failed, {row.strategy: row.error for row in failed}
    _assert_equals_pairwise(rows)


def test_edit_last_harness_on_filleted_block(tmp_path, monkeypatch):
    """One trial: checkpoints-on resume matches checkpoints-off volume/faces."""
    from tests.pattern_benchmark import (
        format_edit_last_markdown,
        run_edit_last_benchmark,
    )

    path = Path(__file__).resolve().parents[1] / 'examples' / 'filleted_block.kenforma'
    rows = run_edit_last_benchmark([path], repeats=1)
    assert len(rows) == 2
    off, on = rows[0], rows[1]
    assert off.checkpoints is False
    assert on.checkpoints is True
    assert not off.error, off.error
    assert not on.error, on.error
    assert on.resume_through is not None
    assert off.resume_through is None
    assert on.n_faces == off.n_faces
    assert on.geometry_hash == off.geometry_hash
    assert on.volume_mm3 == pytest.approx(off.volume_mm3, abs=1e-6)
    table = format_edit_last_markdown(rows, repeats=1)
    assert 'Edit-the-last-feature rebuild' in table
    on_lines = [line for line in table.splitlines() if '| on |' in line]
    assert on_lines
    cells = [cell.strip() for cell in on_lines[0].strip().strip('|').split('|')]
    assert cells[2] == 'on'
    assert cells[7] not in ('—', '-', '')


def test_six_plus_six_wheel_part_tree():
    """Product-style 6+6 tree: hub, loft, blade pattern, hole, hole pattern."""
    part = six_plus_six_wheel_part(count=6)
    kinds = {feature.name: feature.kind for feature in part._features}
    assert kinds['Hub'] == 'revolve'
    assert kinds['Blade'] == 'loft'
    assert kinds['Blades'] == 'pattern_circular'
    assert kinds['Hole'] == 'cut_extrude'
    assert kinds['Holes'] == 'pattern_circular'
    assert part.get_feature('Blades').params['count'] == 6
    assert part.get_feature('Holes').params['count'] == 6
    seeds = wheel_seed_part()
    seed_kinds = {feature.name: feature.kind for feature in seeds._features}
    assert seed_kinds['Hole'] == 'extrude'
    assert 'Blades' not in seed_kinds
