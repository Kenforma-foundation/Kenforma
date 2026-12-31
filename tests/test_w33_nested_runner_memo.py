"""Tests for Wave 33 PR 1/2: re-entrant run_memo_scope() & nested KenformaRunner.run() memo."""

from __future__ import annotations

from pathlib import Path
import pytest

from kenforma.assembly.insert_memo import current_nested_run_cache, run_memo_scope
from kenforma.runner import KenformaRunner
from kenforma.units import mm


def _write_counted_child_part(part_path: Path, counter_path: Path, depth_mm: float = 10.0) -> None:
    part_path.write_text(
        "# Classification: UNCONTROLLED\n"
        "from pathlib import Path\n"
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n"
        f"cpath = Path({str(counter_path)!r})\n"
        "n = int(cpath.read_text(encoding='utf-8')) if cpath.is_file() else 0\n"
        "cpath.write_text(str(n + 1), encoding='utf-8')\n"
        "part = Part(name='ChildPart', units=UnitSystem('mm', 'degree'), "
        "material=Material.aluminum(), registry=ColorRegistry())\n"
        f"d_default = {depth_mm!r} * mm\n"
        "d = part.param('depth', d_default)\n"
        "w = (parameters['w'] if 'parameters' in dir() and parameters else 40.0 * mm)\n"
        "@part.sketch(part.XY_plane)\n"
        "def sk(s):\n"
        "    s.polyline([(0*mm, 0*mm), (w, 0*mm), (w, 20*mm), (0*mm, 20*mm)], name='o')\n"
        "    return s\n"
        "part.extrude(sk, depth=d, name='Pad')\n",
        encoding='utf-8',
    )


def _read_count(counter_path: Path) -> int:
    return int(counter_path.read_text(encoding='utf-8')) if counter_path.is_file() else 0


def test_run_memo_scope_is_reentrant_and_clears_on_outer_exit() -> None:
    assert current_nested_run_cache() is None
    with run_memo_scope() as outer:
        c_outer = current_nested_run_cache()
        assert outer is not None and c_outer is not None
        c_outer['k'] = 'v'
        with run_memo_scope() as inner:
            assert inner is outer
            assert current_nested_run_cache() is c_outer
        # Still alive after inner exit
        assert current_nested_run_cache() is c_outer
        assert c_outer['k'] == 'v'
    assert current_nested_run_cache() is None


def test_nested_runner_executes_child_once_and_returns_independent_parts(tmp_path: Path) -> None:
    child = tmp_path / 'child.kenforma'
    counter = tmp_path / 'count.txt'
    _write_counted_child_part(child, counter)

    runner = KenformaRunner()
    with run_memo_scope():
        results = [runner.run(str(child)) for _ in range(5)]

    assert _read_count(counter) == 1
    assert all(r.success and r.part is not None for r in results)
    # Every returned Part is strictly independent (mutating one does not mutate others).
    part_ids = {id(r.part) for r in results}
    assert len(part_ids) == 5
    results[0].part.set_pose(10.0 * mm, 0.0 * mm, 0.0 * mm)
    assert float(results[0].part._pose[0, 3]) == pytest.approx(0.01)
    assert float(results[1].part._pose[0, 3]) == pytest.approx(0.0)


def test_nested_runner_misses_on_params_parameters_and_file_edit(tmp_path: Path) -> None:
    child = tmp_path / 'child.kenforma'
    counter = tmp_path / 'count.txt'
    _write_counted_child_part(child, counter, depth_mm=10.0)

    runner = KenformaRunner()
    with run_memo_scope():
        r1 = runner.run(str(child), params={'depth': 15.0 * mm})
        r2 = runner.run(str(child), params={'depth': 15.0 * mm})
        r3 = runner.run(str(child), params={'depth': 25.0 * mm})
        r4 = runner.run(str(child), parameters={'w': 60.0 * mm})
        assert _read_count(counter) == 3
        assert r1.part is not None and r2.part is not None and r3.part is not None and r4.part is not None
        assert r2.part.design_params()['depth'].value.to('mm').magnitude == pytest.approx(15.0)
        assert r3.part.design_params()['depth'].value.to('mm').magnitude == pytest.approx(25.0)

        # File edit changes size/mtime -> cache miss
        _write_counted_child_part(child, counter, depth_mm=30.0)
        r5 = runner.run(str(child))
        assert r5.success and r5.part is not None
        assert r5.part.design_params()['depth'].value.to('mm').magnitude == pytest.approx(30.0)
        assert _read_count(counter) == 4


def test_top_level_runs_do_not_share_state_and_env_opt_out_works(tmp_path: Path, monkeypatch) -> None:
    child = tmp_path / 'child.kenforma'
    counter = tmp_path / 'count.txt'
    _write_counted_child_part(child, counter)

    runner = KenformaRunner()
    # Two separate top-level runs must execute independently (no cross-run leak).
    r1 = runner.run(str(child))
    r2 = runner.run(str(child))
    assert r1.success and r2.success
    assert _read_count(counter) == 2

    # Opt-out env disables nested memo even inside run_memo_scope().
    monkeypatch.setenv('KENFORMA_DISABLE_RUN_MEMO', '1')
    with run_memo_scope():
        runner.run(str(child))
        runner.run(str(child))
    assert _read_count(counter) == 4
