"""Wave 36 PR 3/3 tests: 3-way sharded hardware/quick and pytest target partitioning."""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.shard_pytest_targets import discover_test_files, main, partition_targets

REPO_ROOT = Path(__file__).resolve().parent.parent
HARDWARE_YML = REPO_ROOT / '.github' / 'workflows' / 'hardware.yml'


def test_partition_targets_is_disjoint_complete_and_deterministic() -> None:
    files = [f'tests/test_mod_{i:02d}.py' for i in range(11)]
    shards = [partition_targets(files, shard=s, total=3) for s in range(3)]
    # Disjoint and complete union == sorted input
    flat = [item for part in shards for item in part]
    assert len(flat) == len(files)
    assert set(flat) == set(files)
    assert sorted(flat) == sorted(files)
    # Deterministic across input permutation and deduplicates duplicates
    assert partition_targets(list(reversed(files)) + [files[0]], shard=1, total=3) == shards[1]


def test_partition_targets_handles_small_lists_and_validation() -> None:
    # Fewer files than shards: later shards are empty, union still exact
    shards = [partition_targets(['tests/test_only.py'], shard=s, total=3) for s in range(3)]
    assert shards == [['tests/test_only.py'], [], []]
    with pytest.raises(ValueError):
        partition_targets(['a.py'], shard=-1, total=3)
    with pytest.raises(ValueError):
        partition_targets(['a.py'], shard=3, total=3)
    with pytest.raises(ValueError):
        partition_targets(['a.py'], shard=0, total=0)


def test_discover_and_cli_file_list(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / 'test_alpha.py').write_text('pass\n', encoding='utf-8')
    (tmp_path / 'beta_test.py').write_text('pass\n', encoding='utf-8')
    (tmp_path / 'helper.py').write_text('pass\n', encoding='utf-8')
    found = discover_test_files(tmp_path)
    assert len(found) == 2

    flist = tmp_path / 'targets.txt'
    flist.write_text('tests/test_a.py\ntests/test_b.py\ntests/test_c.py\n', encoding='utf-8')
    assert main(['--shard', '1', '--total', '3', '--file-list', str(flist)]) == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert out == ['tests/test_b.py']


def test_hardware_yml_has_3_way_quick_shard_and_preserved_aggregator_gate() -> None:
    yaml = pytest.importorskip('yaml')
    doc = yaml.safe_load(HARDWARE_YML.read_text(encoding='utf-8'))
    jobs = doc['jobs']

    shard_job = jobs['quick-shard']
    assert shard_job['strategy']['fail-fast'] is False
    assert shard_job['strategy']['matrix']['shard'] == [0, 1, 2]
    pure_step = next(s for s in shard_job['steps'] if s.get('name') == 'Pure-Python tier')
    assert 'scripts/shard_pytest_targets.py' in str(pure_step.get('run', ''))

    gate = jobs['quick']
    assert gate['name'] == 'quick (pytest -n 8, pure-Python)'
    assert gate['needs'] == ['quick-shard']
    assert gate['runs-on'] == ['self-hosted', 'linux', 'kf-hw-quick']
