"""ci/t4_skip_allowlist.txt: the eight T4 runner-kind skips, pinned."""

from __future__ import annotations

from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
ALLOWLIST = REPO_ROOT / 'ci' / 't4_skip_allowlist.txt'
PAINT = REPO_ROOT / 'tests' / 'test_ui_sketch_dimension_paint_timing.py'

EIGHT = (
    'tests/test_ui_sketch_dimension_paint_timing.py::'
    'test_the_paint_pin_skips_under_xdist',
    'tests/test_ui_sketch_dimension_paint_timing.py::'
    'test_hardware_full_runs_this_file_isolated',
    'tests/test_ui_sketch_dimension_paint_timing.py::'
    'test_dropping_a_cpu_ratio_node_from_the_isolated_step_fails',
    'tests/test_ui_sketch_dimension_paint_timing.py::'
    'test_dropping_no_xdist_from_the_isolated_step_fails',
    'tests/test_ui_sketch_dimension_paint_timing.py::'
    'test_the_old_paint_only_step_name_fails_the_pin',
    'tests/test_ui_sketch_dimension_paint_timing.py::'
    'test_gate_rejects_twofold_of_the_load_band',
    'tests/test_ui_sketch_dimension_paint_timing.py::'
    'test_fifty_committed_dims_paint_under_two_ms_median',
    'tests/test_ui_sketch_dimension_paint_timing.py::'
    'test_a_twofold_committed_dim_paint_still_fails_the_budget',
)


def test_the_eight_t4_skips_are_named_and_exist():
    text = ALLOWLIST.read_text(encoding='utf-8')
    source = PAINT.read_text(encoding='utf-8')
    assert 'pytestmark = pytest.mark.timing' in source
    for nodeid in EIGHT:
        assert nodeid in text, nodeid
        name = nodeid.rsplit('::', 1)[1]
        assert f'def {name}(' in source, name
    listed = [
        line.strip() for line in text.splitlines()
        if line.startswith('tests/')
    ]
    assert listed == list(EIGHT), listed
