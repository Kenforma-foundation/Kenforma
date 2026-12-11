"""
Real open-scale ladder.

Every open of 1k instances or more carries the ``scale`` marker and
is deselected unless ``-m`` selects ``scale`` or ``--run-scale`` is
passed. The cloud command
``not occ and not gpu and not display and not latex`` does not collect
them. The instanced N=100 rung stays in the default tier. GPU columns
stay ``not run`` on a headless open.

QA owns ``RATCHET_S``. Tighten a ceiling by lowering it. Instanced
rows have to finish under it, including part-build seconds. Distinct
1k and 10k used to die in solve (#2615). The default mate path now
auto-selects the sparse Jacobian once the mate count hits the
threshold, and both rungs finish under the 600 s ceiling. An
ImportError, a harness RuntimeError, or an OOM still fails. The
explicit form is the ratchet document. The loop form is checked for
the same poses at a small N; the harness times both when Lead runs it.

The build stage is the sketch solve plus the feature tree. It does not
need OpenCASCADE. ``report_clashes`` is still called, the way the GUI
calls it, and records ``unavailable`` when OCC is absent. That is not
a size break.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import gen_scale_assembly as gen  # noqa: E402
import open_scale_ladder as ladder  # noqa: E402
from tests.conftest import markexpr_selects_scale  # noqa: E402

# QA seat. Seconds, open-to-interactive and part build, explicit form,
# headless. The ceiling is also the child wall. Instanced is one plate
# inserted N times. The part-file memo (#2571) runs that file once
# and counts N-1 hits. Distinct is about N/10 files, so hits are N
# minus that count. The open is timed with the memo on.
# Ceilings are about 3× the measured open, and they are also the child
# wall. Instanced 100: sandbox 0.269 s; Lead's laptop opened it in
# about 2.0 s with the memo on. 6 s is 3× that laptop open.
# Instanced 1k: sandbox 1.472 s (part build 1.109 s). 5 s is 3.4×.
# Instanced 10k: sandbox 19.351 s (part build 12.546 s). 60 s is 3.1×.
# Distinct 1k and 10k stay on the 600 s wall. #2615 was the solve
# timeout; after the sparse auto-select both finish (sandbox 2026-09-29:
# 1k 5.788 s open / 0.167 s solve; 10k 63.926 s open / 1.675 s solve,
# sparse-lm, 3 iter). Memo hits were 900 and 9000.
RATCHET_S = {
    ('instanced', 100): 6.0,
    ('instanced', 1000): 5.0,
    ('instanced', 10000): 60.0,
    ('distinct', 1000): 600.0,
    ('distinct', 10000): 600.0,
}

# Extra seconds the child gets past an instanced ceiling before the
# harness kills it. The ceiling is still asserted on the measured
# open_to_interactive_s; this only keeps the kill wall from doubling as
# the assertion (main hw run 36406512019).
INSTANCED_KILL_MARGIN_S = 20.0

# Harness strings for the two known kills. The xfail reason appends
# the tracking-issue number when SCALE_BREAK_ISSUE is set.
SOLVE_BREAK = 'broke at solve: timeout'
PART_BUILD_BREAK = 'broke at part_build: timeout'
# GitHub issue for those kills. #2615 is closed; remaining scale
# follow-ups (ratchet, re-record) live on #2906.
# https://github.com/Kenforma-foundation/kenforma/issues/2906
SCALE_BREAK_ISSUE = 2906


def expected_memo_hits(family: str, n: int) -> int:
    """Hits from the part-insert memo (#2571) on one open.

    The first insert of each part file runs ``KenformaRunner``. Every
    later insert of that file is a hit. Instanced is one file, so the
    hits are N-1. Distinct authors ``max(1, N // 10)`` files and
    inserts each of them about ten times, so the hits are N minus
    that count.
    """
    if n < 1:
        raise ValueError(f'n must be >= 1, got {n}')
    if family == 'instanced':
        n_files = 1
    elif family == 'distinct':
        n_files = max(1, n // 10)
    else:
        raise ValueError(f'family must be instanced or distinct, got {family!r}')
    return n - n_files


class ExpectedScaleBreak(Exception):
    """The child was killed at the stage this test expects.

    Raised only when ``row['broke']`` is that string. The string is
    the wall-clock kill limit, not an exception from parse, the
    solver, or the part builder.
    """


def _xfail_reason(broke: str) -> str:
    if isinstance(SCALE_BREAK_ISSUE, int) and SCALE_BREAK_ISSUE > 0:
        return f'{broke} (#{SCALE_BREAK_ISSUE})'
    return broke


CLOUD_MARKEXPR = 'not occ and not gpu and not display and not latex'


def test_markexpr_selects_scale_only_when_named():
    assert markexpr_selects_scale('scale')
    assert markexpr_selects_scale('scale and not gpu')
    assert markexpr_selects_scale('not gpu and scale')
    assert not markexpr_selects_scale(CLOUD_MARKEXPR)
    assert not markexpr_selects_scale('not scale')
    assert not markexpr_selects_scale('')
    assert not markexpr_selects_scale('not occ and not scale')


def test_the_same_seed_writes_the_same_bytes(tmp_path):
    a = tmp_path / 'a'
    b = tmp_path / 'b'
    for family in ('instanced', 'distinct'):
        left = gen.generate(family, 32, a, seed=7, mates_per_instance=2)
        right = gen.generate(family, 32, b, seed=7, mates_per_instance=2)
        assert set(left['forms']) == {'explicit', 'loop'}
        for form in ('explicit', 'loop'):
            assert left['forms'][form]['sha256'] == right['forms'][form]['sha256']
            assert Path(left['forms'][form]['path']).read_bytes() == Path(
                right['forms'][form]['path']).read_bytes()


def test_distinct_parts_have_different_geometry_hashes(tmp_path):
    from kenforma.runner import KenformaRunner
    manifest = gen.generate('distinct', 40, tmp_path, seed=3)
    parts = sorted((tmp_path / 'distinct' / 'n40' / 'parts').glob('*.kenforma'))
    assert len(parts) == manifest['n_parts'] == 4
    hashes = []
    for path in parts:
        result = KenformaRunner().run(str(path))
        assert result.success, getattr(result, 'errors', None)
        hashes.append(result.part.geometry_hash)
    assert len(set(hashes)) == len(hashes)


def test_explicit_and_loop_agree_on_poses_and_mate_kinds(tmp_path):
    import numpy as np
    from kenforma.runner import KenformaRunner

    def poses(path):
        result = KenformaRunner().run(str(path))
        assert result.success, getattr(result, 'errors', None)
        assembly = result.assembly
        found = [(inst.name, np.asarray(inst.transform, dtype=float)) for inst in assembly.instances]
        kinds = tuple(sorted(
            mate.kind.name for mate in assembly.mates))
        return found, kinds, assembly.n_instances, assembly.n_mates

    for family in ('instanced', 'distinct'):
        manifest = gen.generate(family, 8, tmp_path, seed=1, mates_per_instance=2)
        explicit = poses(manifest['forms']['explicit']['path'])
        loop = poses(manifest['forms']['loop']['path'])
        assert [name for name, _ in explicit[0]] == [name for name, _ in loop[0]]
        for (ename, emat), (_, lmat) in zip(explicit[0], loop[0]):
            assert np.allclose(emat, lmat, rtol=0.0, atol=1e-8), (
                f'{family} {ename}: max diff {float(np.max(np.abs(emat - lmat))):.3e}'
            )
        assert explicit[1:] == loop[1:]
        assert explicit[2] == 8


def test_a_third_mate_per_instance_is_capped_and_recorded():
    applied, reason = gen.mates_applied('distinct', 3)
    assert applied == 2
    assert reason
    assert 'concentric' in reason
    used, why = gen.mates_applied('instanced', 2)
    assert used == 0
    assert why
    manifest_reason = gen.MATE_CAP_REASON
    assert '2' in manifest_reason


def test_the_generator_refuses_to_write_inside_the_repo(tmp_path):
    with pytest.raises(SystemExit, match='refusing to write'):
        gen.generate('instanced', 4, ROOT / 'scripts', seed=0)
    # A directory outside the repo is accepted. tmp_path is that.
    manifest = gen.generate('instanced', 2, tmp_path, seed=0)
    assert Path(manifest['forms']['explicit']['path']).is_file()


def test_broke_at_names_the_stage_and_the_kind():
    assert ladder.broke_at('solve', 'timeout') == 'broke at solve: timeout'
    assert ladder.broke_at('part_build', 'OOM') == 'broke at part_build: OOM'
    assert ladder.broke_at('parse_exec', 'error MemoryError') == (
        'broke at parse_exec: error MemoryError')


def test_markdown_marks_measured_figures_and_leaves_not_run_bare(tmp_path):
    row = {
        'family': 'instanced',
        'form': 'explicit',
        'n_instances': 4,
        'n_parts_authored': 1,
        'n_mates_opened': 1,
        'open_to_interactive_s': 0.35,
        'open_to_first_paint_s': None,
        'peak_rss_mb': 140.0,
        'broke': None,
        'stages': {
            'parse_exec': {'seconds': 0.01, 'peak_rss_mb': 100.0, 'status': 'ok'},
            'part_build': {'seconds': 0.2, 'peak_rss_mb': 120.0, 'status': 'ok'},
            'solve': {'seconds': 0.001, 'peak_rss_mb': 120.0, 'status': 'ok'},
            'clash': {
                'seconds': 0.0001, 'peak_rss_mb': 120.0, 'status': 'unavailable',
            },
            'gpu_prep': {'seconds': None, 'peak_rss_mb': None, 'status': 'not run'},
            'gpu_upload_paint': {
                'seconds': None, 'peak_rss_mb': None, 'status': 'not run',
            },
        },
    }
    text = ladder.render_markdown([row], ladder.machine_spec(), 'sandbox')
    assert '0.350 s (sandbox)' in text
    assert '140.000 MiB (sandbox)' in text
    assert '| not run |' in text
    json_path, md_path = ladder.write_report([row], tmp_path, label='sandbox')
    assert json_path.is_file() and md_path.is_file()
    assert 'paint_before_solve' in json_path.read_text(encoding='utf-8')


def test_a_small_open_records_the_compile_iterate_split(tmp_path):
    """The Kernel hook is readable through the real child-process open."""
    rows = ladder.run_ladder(
        cache_dir=tmp_path / 'cache',
        families=('instanced', 'distinct'),
        sizes=(4,),
        forms=('explicit',),
        seed=0,
        mates_per_instance=2,
        gpu=False,
        wall_s=120.0,
        rss_mb=2048.0,
        stop_on_break=False,
    )
    by_family = {row['family']: row for row in rows}
    assert set(by_family) == {'instanced', 'distinct'}
    for row in rows:
        assert row['broke'] is None, row['broke']
        assert row['stages']['gpu_prep']['status'] == 'not run'
        assert row['stages']['gpu_upload_paint']['status'] == 'not run'
        assert row['open_to_first_paint_s'] is None
        assert row['open_to_interactive_s'] is not None
        assert row['paint_before_solve'] is False
        solve = row['stages']['solve']
        assert solve['graph'] == 'batched'
        assert solve['iterate_s'] is not None
        assert solve['iterate_s'] >= 0.0
        # JAX warmup is compile time. NumPy and the scipy fallback
        # leave that block at 0 and say so in the note.
        if solve.get('gradient_backend') == 'jax':
            assert solve['xla_compile_s'] is not None
            assert solve['xla_compile_s'] > 0.0
        else:
            assert solve['xla_compile_s'] == 0.0
            assert 'scipy' in (solve.get('xla_note') or '')
    instanced = by_family['instanced']
    assert instanced['n_parts_authored'] == 1
    build = instanced['stages']['part_build']
    assert build['distinct_builds'] == 1
    assert build['resolves'] == 1
    assert build['memo_hits'] == expected_memo_hits('instanced', 4)
    distinct = by_family['distinct']
    assert distinct['n_parts_authored'] == 1  # 4 // 10
    distinct_build = distinct['stages']['part_build']
    assert distinct_build['distinct_builds'] == 1
    assert distinct_build['resolves'] == 1
    assert distinct_build['memo_hits'] == expected_memo_hits('distinct', 4)
    assert distinct['stages']['solve']['n_free_instances'] == 3
    assert distinct['stages']['solve']['converged'] is True


def _collect(extra: list[str]) -> str:
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', 'tests/test_open_scale_ladder.py',
         '--collect-only', '-q', *extra],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


# Opens of 1k instances or more. The default tier's guard test reads
# this tuple. Adding a large open without listing it here fails that test.
OPT_IN_OPENS = (
    'test_instanced_1k_and_10k_stay_under_the_ratchet',
    'test_distinct_1k_open_stays_under_the_ratchet',
    'test_distinct_10k_open_stays_under_the_ratchet',
    'test_scale_marker_opens_100k_and_1m',
)

#: Empty: #2615 (distinct 1k/10k solve timeout) is closed. The helper
#: and the xfail-shape pin stay so a later break can be listed again.
DISTINCT_XFAIL_REASON = {}

#: Default-tier instanced rung. Not in OPT_IN_OPENS, so it has no
#: ``scale`` mark and the cloud command collects it.
DEFAULT_RUNG = 'test_instanced_100_stays_under_the_ratchet'


def _marks(fn):
    marks = getattr(fn, 'pytestmark', [])
    if not isinstance(marks, list):
        marks = [marks]
    return marks


def test_ratchet_opens_carry_the_scale_marker():
    """Default tier. A 1k open has to wear ``scale`` or cloud CI collects it."""
    for name in OPT_IN_OPENS:
        fn = globals()[name]
        assert any(mark.name == 'scale' for mark in _marks(fn)), name
    for name, reason in DISTINCT_XFAIL_REASON.items():
        xfail = next(
            mark for mark in _marks(globals()[name]) if mark.name == 'xfail')
        assert xfail.kwargs.get('strict') is True
        assert xfail.kwargs.get('reason') == reason
        assert xfail.kwargs.get('raises') is ExpectedScaleBreak


def test_the_cloud_selection_does_not_collect_the_scale_marker():
    text = _collect(['-m', CLOUD_MARKEXPR])
    for name in OPT_IN_OPENS:
        assert name not in text, name
    assert DEFAULT_RUNG in text


def test_run_scale_and_the_marker_collect_the_opt_in():
    marked = _collect(['-m', 'scale'])
    for name in OPT_IN_OPENS:
        assert name in marked, name
    assert DEFAULT_RUNG not in marked
    both = _collect(['--run-scale'])
    for name in OPT_IN_OPENS:
        assert name in both, name
    assert DEFAULT_RUNG in both


def _open_explicit(tmp_path, family, n, ceiling, *, wall_s=None):
    """One explicit open. The child is killed at ``wall_s`` (default ``ceiling``).

    The distinct rungs keep wall == ceiling, because that kill is the
    expected break. The instanced rungs pass a looser kill wall so a
    slow runner reports its measured seconds against the ceiling
    instead of dying in the harness.
    """
    rows = ladder.run_ladder(
        cache_dir=tmp_path / 'cache',
        families=(family,),
        sizes=(n,),
        forms=('explicit',),
        seed=0,
        mates_per_instance=2,
        gpu=False,
        wall_s=ceiling if wall_s is None else wall_s,
        rss_mb=8192.0,
        stop_on_break=False,
    )
    assert len(rows) == 1
    return rows[0]


def _ceiling_problems(row, ceiling):
    """Empty when the row finished under ``ceiling`` with GPU left off."""
    problems = []
    if row.get('broke'):
        problems.append(
            f'{row["family"]} n={row["n_instances"]}: {row["broke"]}')
        return problems
    seconds = row.get('open_to_interactive_s')
    if seconds is None or seconds >= ceiling:
        problems.append(
            f'{row["family"]} n={row["n_instances"]}: '
            f'open-to-interactive {seconds} s, ceiling {ceiling} s')
    for name in ('gpu_prep', 'gpu_upload_paint'):
        status = (row.get('stages') or {}).get(name, {}).get('status')
        if status != 'not run':
            problems.append(
                f'{row["family"]} n={row["n_instances"]} {name}: {status}')
    if row.get('open_to_first_paint_s') is not None:
        problems.append(
            f'{row["family"]} n={row["n_instances"]}: '
            'first paint was measured without --gpu')
    solve = (row.get('stages') or {}).get('solve') or {}
    if solve.get('gradient_backend') not in ('jax',) and solve.get(
            'xla_compile_s') != 0.0:
        problems.append(
            f'{row["family"]} n={row["n_instances"]}: '
            f'xla_compile_s={solve.get("xla_compile_s")}')
    build = (row.get('stages') or {}).get('part_build') or {}
    family = row.get('family')
    n = row.get('n_instances')
    if isinstance(n, int) and family in ('instanced', 'distinct'):
        expected_hits = expected_memo_hits(family, n)
        if build.get('memo_hits') != expected_hits:
            problems.append(
                f'{family} n={n}: '
                f'memo_hits={build.get("memo_hits")}, expected {expected_hits}')
    build_s = build.get('seconds')
    if build_s is None or build_s >= ceiling:
        problems.append(
            f'{row["family"]} n={row["n_instances"]}: '
            f'part_build {build_s} s, ceiling {ceiling} s')
    return problems


def _assert_part_memo(row) -> None:
    """The insert memo is on. Hits are N minus the number of part files."""
    family = row['family']
    n = row['n_instances']
    build = (row.get('stages') or {}).get('part_build') or {}
    n_files = 1 if family == 'instanced' else max(1, n // 10)
    assert build.get('memo_hits') == expected_memo_hits(family, n)
    assert build.get('resolves') == n_files
    assert build.get('distinct_builds') == n_files


def _expect_scale_break(row, ceiling, expected: str) -> None:
    """Raise ExpectedScaleBreak only for the matching wall-clock kill.

    A finish under ``ceiling`` returns, so a strict xfail reports
    XPASS. Any other ``broke`` string, including an ImportError at
    parse or an OOM at solve, is an assertion failure.
    """
    observed = row.get('broke')
    if observed == expected:
        raise ExpectedScaleBreak(observed)
    problems = _ceiling_problems(row, ceiling)
    assert not problems, '\n'.join(problems)


@pytest.mark.scale
def test_instanced_1k_and_10k_stay_under_the_ratchet(tmp_path):
    """Explicit instanced opens. QA tightens RATCHET_S. Not in the cloud tier."""
    problems = []
    for n in (1000, 10000):
        ceiling = RATCHET_S[('instanced', n)]
        row = _open_explicit(tmp_path, 'instanced', n, ceiling,
                             wall_s=ceiling + INSTANCED_KILL_MARGIN_S)
        ladder.write_report([row], tmp_path / f'out-{n}', label='ci')
        problems.extend(_ceiling_problems(row, ceiling))
    assert not problems, '\n'.join(problems)


def test_instanced_100_stays_under_the_ratchet(tmp_path):
    """Default tier. Explicit instanced N=100, under 6 s.

    Shared 1k and 10k stay behind ``scale``. This rung is what the
    cloud command still opens.
    """
    ceiling = RATCHET_S[('instanced', 100)]
    row = _open_explicit(tmp_path, 'instanced', 100, ceiling,
                         wall_s=ceiling + INSTANCED_KILL_MARGIN_S)
    problems = _ceiling_problems(row, ceiling)
    assert not problems, '\n'.join(problems)


@pytest.mark.scale
def test_distinct_1k_open_stays_under_the_ratchet(tmp_path):
    """Distinct 1k. #2615 was a solve timeout; it now finishes on sparse-lm."""
    ceiling = RATCHET_S[('distinct', 1000)]
    row = _open_explicit(tmp_path, 'distinct', 1000, ceiling)
    ladder.write_report([row], tmp_path / 'out', label='ci')
    _assert_part_memo(row)
    problems = _ceiling_problems(row, ceiling)
    assert not problems, '\n'.join(problems)
    solve = (row.get('stages') or {}).get('solve') or {}
    assert solve.get('gradient_backend') == 'sparse-lm'
    assert solve.get('converged') is True


@pytest.mark.scale
def test_distinct_10k_open_stays_under_the_ratchet(tmp_path):
    """Distinct 10k — the #2615 case. 600 s ceiling; recorded 63.9 s open."""
    ceiling = RATCHET_S[('distinct', 10000)]
    row = _open_explicit(tmp_path, 'distinct', 10000, ceiling)
    ladder.write_report([row], tmp_path / 'out', label='ci')
    _assert_part_memo(row)
    assert row.get('broke') != PART_BUILD_BREAK
    assert row.get('broke') != SOLVE_BREAK
    problems = _ceiling_problems(row, ceiling)
    assert not problems, '\n'.join(problems)
    solve = (row.get('stages') or {}).get('solve') or {}
    assert solve.get('gradient_backend') == 'sparse-lm'
    assert solve.get('converged') is True
    assert solve.get('n_iter') is not None and solve['n_iter'] <= 20


@pytest.mark.scale
def test_scale_marker_opens_100k_and_1m(tmp_path):
    """Opt-in. Lead's laptop: ``pytest -m scale`` or ``--run-scale``.

    The harness ``--scale`` flag is the same two sizes without pytest.
    This test records whatever the machine gets through, including a
    break, so a laptop run leaves a JSON row either way. It does not
    assert a ceiling. QA's ratchet for these sizes is the laptop table.
    """
    rows = ladder.run_ladder(
        cache_dir=tmp_path / 'cache',
        families=('instanced', 'distinct'),
        sizes=(100_000, 1_000_000),
        forms=('explicit', 'loop'),
        seed=0,
        mates_per_instance=2,
        gpu=False,
        wall_s=3600.0,
        rss_mb=48000.0,
        stop_on_break=True,
    )
    json_path, _md_path = ladder.write_report(rows, tmp_path / 'out', label='laptop')
    assert json_path.is_file()
    assert rows
    assert any(row['n_instances'] == 100_000 for row in rows)


def test_part_build_stage_stays_until_solve(tmp_path):
    """A kill between inserts must still read part_build."""
    probe = ladder._Probe(tmp_path / 'stage.txt', tmp_path / 'progress.jsonl')
    assert probe.stage_path.read_text(encoding='utf-8') == 'parse_exec'
    probe.release_resolve()
    assert probe.stage_path.read_text(encoding='utf-8') == 'parse_exec'
    probe.builds_started = True
    probe._set('part_build')
    probe.release_resolve()
    assert probe.stage_path.read_text(encoding='utf-8') == 'part_build'
    probe._set('solve')
    assert probe.stage_path.read_text(encoding='utf-8') == 'solve'


def test_only_the_matching_break_raises_expected_scale_break():
    """A different harness string is a failure, not the expected kill."""
    expected = SOLVE_BREAK
    for broke in (
        'broke at parse_exec: error ImportError',
        'broke at solve: OOM',
        'broke at parse_exec: error RuntimeError',
        'broke at part_build: timeout',
    ):
        row = {
            'family': 'distinct',
            'n_instances': 1000,
            'broke': broke,
            'stages': {},
        }
        with pytest.raises(AssertionError):
            _expect_scale_break(row, 600.0, expected)
    match = {
        'family': 'distinct',
        'n_instances': 1000,
        'broke': expected,
        'stages': {},
    }
    with pytest.raises(ExpectedScaleBreak, match=expected):
        _expect_scale_break(match, 600.0, expected)


def test_a_slow_part_build_is_named_in_the_ceiling_problems():
    row = {
        'family': 'instanced',
        'n_instances': 100,
        'broke': None,
        'open_to_interactive_s': 10.0,
        'open_to_first_paint_s': None,
        'stages': {
            'gpu_prep': {'status': 'not run'},
            'gpu_upload_paint': {'status': 'not run'},
            'solve': {'gradient_backend': 'scipy', 'xla_compile_s': 0.0},
            'part_build': {
                'seconds': 70.0,
                'memo_hits': expected_memo_hits('instanced', 100),
            },
        },
    }
    problems = _ceiling_problems(row, 60.0)
    assert any(p.startswith('instanced n=100: part_build ') for p in problems)


def test_an_unrelated_exception_fails_the_strict_xfail(tmp_path):
    """pytest must not xfail ImportError, RuntimeError, or MemoryError.

    The strict mark names ExpectedScaleBreak. Only that exception is
    an xfail. This is the mutation QA ran by hand against the ladder
    tests, checked here without opening a 1k document.
    """
    module = tmp_path / 'test_scale_break_mutation.py'
    module.write_text(
        'import pytest\n'
        'from tests.test_open_scale_ladder import ExpectedScaleBreak\n'
        '\n'
        '@pytest.mark.xfail(strict=True, raises=ExpectedScaleBreak,\n'
        '                   reason="mutation")\n'
        'def test_import_error_fails():\n'
        '    raise ImportError("parse")\n'
        '\n'
        '@pytest.mark.xfail(strict=True, raises=ExpectedScaleBreak,\n'
        '                   reason="mutation")\n'
        'def test_runtime_error_fails():\n'
        '    raise RuntimeError("harness")\n'
        '\n'
        '@pytest.mark.xfail(strict=True, raises=ExpectedScaleBreak,\n'
        '                   reason="mutation")\n'
        'def test_oom_fails():\n'
        '    raise MemoryError("solve")\n'
        '\n'
        '@pytest.mark.xfail(strict=True, raises=ExpectedScaleBreak,\n'
        '                   reason="mutation")\n'
        'def test_expected_break_xfails():\n'
        '    raise ExpectedScaleBreak("broke at part_build: timeout")\n',
        encoding='utf-8',
    )
    env = os.environ.copy()
    env['PYTHONPATH'] = str(ROOT) + os.pathsep + env.get('PYTHONPATH', '')
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', str(module), '-q', '--tb=line',
         '-p', 'no:cacheprovider'],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
        env=env,
    )
    out = proc.stdout + '\n' + proc.stderr
    assert proc.returncode == 1, out
    assert '3 failed' in out, out
    assert '1 xfailed' in out, out
    assert 'XPASS' not in out
    for name in (
        'test_import_error_fails',
        'test_runtime_error_fails',
        'test_oom_fails',
    ):
        assert name in out, name
