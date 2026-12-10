"""TJ-T8 phase 2: fixture pin, identity, MT-equals-ST, and the ratio gate."""

from __future__ import annotations

import os
import re
import statistics
import subprocess
import sys
from pathlib import Path

import pytest

from tests.clash_pins import (
    STARFIGHTER_CLASHES, TURBOJET_BLOBS, TURBOJET_CLASHES,
    TURBOJET_FIXTURE_PIN, TURBOJET_OUTCOME_MAIN_SHA, outcome_sha256,
)
from tests.clash_timing import (
    PHASE2_MAX_RATIO, PHASE2_REPEATS, time_clashes,
)
from tests.turbojet_fixture import (
    TURBOJET_ASSEMBLY, TURBOJET_DIR, load_turbojet, turbojet_paths,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
# hardware.yml full: the -n 8 step and the serial GPU/display/latex
# step. ``timing`` is gated by KF_RUNNER_KIND, not these expressions
# (tests/test_runner_kind.py).
HW_FULL_N8_MARKEXPR = 'not gpu and not display and not latex'
HW_FULL_SERIAL_MARKEXPR = 'gpu or display'
HW_FULL_N8_STEP = 'Pure-Python and occ tiers'
HW_FULL_SERIAL_STEP = 'GPU and display tiers'
RATIO_GATE_NODEID = (
    'tests/test_clash_perf.py::test_phase2_ratio_against_main_clash_path'
)


def test_the_turbojet_copy_matches_the_pinned_blobs():
    """Fixture under tests/. The shipped example is a no-drift copy."""
    assert TURBOJET_ASSEMBLY.is_file()
    assert TURBOJET_FIXTURE_PIN == 'd64f4b775e95c9427c4e3dc9d6d4f1d5e5608b53'
    assert TURBOJET_OUTCOME_MAIN_SHA
    paths = turbojet_paths()
    assert len(paths) == 22
    for path in paths:
        got = subprocess.check_output(
            ['git', 'hash-object', str(path)], text=True,
        ).strip()
        assert got == TURBOJET_BLOBS[path.name], path.name


def test_turbojet_clashes_is_the_empty_set_beside_starfighter():
    assert TURBOJET_CLASHES == frozenset()
    assert len(STARFIGHTER_CLASHES) == 4


def _hit_set(hits):
    return frozenset(frozenset((hit.a, hit.b)) for hit in hits)


def _extrema_record(extrema):
    done = bool(extrema.IsDone())
    value = float(extrema.Value()) if done else None
    count = int(extrema.NbSolution()) if done else 0
    solutions = []
    for index in range(1, count + 1):
        p1 = extrema.PointOnShape1(index)
        p2 = extrema.PointOnShape2(index)
        solutions.append((
            int(extrema.SupportTypeShape1(index)),
            int(extrema.SupportTypeShape2(index)),
            (p1.X(), p1.Y(), p1.Z()),
            (p2.X(), p2.Y(), p2.Z()),
            extrema.SupportOnShape1(index),
            extrema.SupportOnShape2(index),
        ))
    return done, value, count, solutions


def _records_equal(left, right, *, point_abs=1e-9):
    done_a, value_a, count_a, sols_a = left
    done_b, value_b, count_b, sols_b = right
    if done_a != done_b or count_a != count_b:
        return False
    if value_a is None or value_b is None:
        if value_a is not value_b:
            return False
    elif abs(value_a - value_b) > point_abs:
        return False
    if len(sols_a) != len(sols_b):
        return False
    for one, two in zip(sols_a, sols_b):
        if one[0] != two[0] or one[1] != two[1]:
            return False
        if any(abs(a - b) > point_abs for a, b in zip(one[2], two[2])):
            return False
        if any(abs(a - b) > point_abs for a, b in zip(one[3], two[3])):
            return False
        if not one[4].IsSame(two[4]) or not one[5].IsSame(two[5]):
            return False
    return True


@pytest.mark.occ
class TestPhase2Identity:

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for clash')

    def test_turbojet_outcomes_match_the_restored_base(
            self, monkeypatch):
        """Pair-outcome sequence vs the restored base.

        Both thin modes, precheck on: the in-process default and
        ``report_clashes``. Twelve full-fixture passes (both
        pre-checks, plus ``KENFORMA_CLASH_PRECHECK=0``) ran
        480–500 s on 7.9.0 and hit the 300 s occ timeout. Those
        off-precheck variants stay on the sliver cases (both thin
        modes). Hits stay the empty set.
        """
        import importlib

        from kenforma.assembly.clash import main_clash_path

        monkeypatch.delenv('KENFORMA_CLASH_PRECHECK', raising=False)
        result = load_turbojet()
        assembly = result.assembly
        mod = importlib.import_module('kenforma.assembly.clash')
        # Production (thin) and report_clashes (not thin). Four
        # find_clashes calls, not twelve.
        modes = (
            (True, True),
            (False, True),
        )
        for thin, precheck in modes:
            base_rows = []
            with main_clash_path():
                base_hits = mod.find_clashes(
                    assembly, precheck=precheck, thin=thin,
                    outcomes=base_rows,
                )
            head_rows = []
            head_hits = mod.find_clashes(
                assembly, precheck=precheck, thin=thin,
                outcomes=head_rows,
            )
            assert _hit_set(base_hits) == TURBOJET_CLASHES
            assert _hit_set(head_hits) == TURBOJET_CLASHES
            assert [hit.distance_si for hit in head_hits] == (
                [hit.distance_si for hit in base_hits]
            )
            assert head_rows == base_rows
            assert all(len(row) == 3 for row in head_rows)
            assert {row[2] for row in head_rows} <= {
                'aabb', 'proven', 'gap', 'shell', 'contact', 'clash',
            }
            assert 'clash' not in {row[2] for row in head_rows}
            digest = outcome_sha256(head_rows)
            assert digest
            assert TURBOJET_FIXTURE_PIN
            assert TURBOJET_OUTCOME_MAIN_SHA

    def test_a_nudged_vaporiser_crosses_the_manifold(self, monkeypatch):
        from kenforma.assembly.clash import main_clash_path
        from kenforma.units import mm

        monkeypatch.delenv('KENFORMA_CLASH_PRECHECK', raising=False)
        result = load_turbojet()
        assembly = result.assembly
        vaporiser = next(
            inst for inst in assembly.instances if inst.name == 'vaporiser_0'
        )
        vaporiser.translate(3 * mm, 0 * mm, 0 * mm)
        import importlib
        mod = importlib.import_module('kenforma.assembly.clash')
        pair = frozenset({'fuel_manifold', 'vaporiser_0'})
        # Production path only. Both thin × both precheck was
        # 282–289 s on 7.9.0, just under the 300 s occ timeout.
        thin = True
        precheck = True
        base_rows = []
        with main_clash_path():
            base_hits = mod.find_clashes(
                assembly, precheck=precheck, thin=thin,
                outcomes=base_rows,
            )
        head_rows = []
        head_hits = mod.find_clashes(
            assembly, precheck=precheck, thin=thin,
            outcomes=head_rows,
        )
        assert pair in _hit_set(base_hits)
        assert pair in _hit_set(head_hits)
        assert head_rows == base_rows
        assert any(
            frozenset((a, b)) == pair and label == 'clash'
            for a, b, label in head_rows
        )

    def test_thin_sliver_outcomes_match_the_restored_base(
            self, monkeypatch):
        """0.2 mm oblique plate (a clash in both thin modes), and the 9e-5 mm
        planar overlap (a clash with thin=True only)."""
        import importlib

        from kenforma.assembly.clash import main_clash_path
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, mm

        from tests.test_assembly_clash import (
            _assembly, _at_origin, _mm_box,
        )

        monkeypatch.delenv('KENFORMA_CLASH_PRECHECK', raising=False)
        mod = importlib.import_module('kenforma.assembly.clash')

        part = Part(
            units=UnitSystem(length=mm, angle=degree),
            name='plate', material=Material.aluminum(),
        )

        @part.sketch(part.XY_plane, name='plate_sk')
        def outline(sk):
            sk.polyline([
                (-40 * mm, -40 * mm), (40 * mm, -40 * mm),
                (40 * mm, 40 * mm), (-40 * mm, 40 * mm),
            ])
            return sk

        part.extrude(outline, depth=0.2 * mm, name='plate')
        plate = _at_origin('plate', part)
        plate.rotate_y(12 * degree)
        plate.translate(-20 * mm, 0 * mm, 10 * mm)
        block = _at_origin('block', _mm_box('block', 0, 0, 0, 50, 50, 50))
        oblique = _assembly(plate, block)

        planar_a = _at_origin('a', _mm_box('a', 0, 0, 0, 20, 20, 20))
        planar_b = _at_origin('b', _mm_box('b', 0, 0, 0, 20, 20, 20))
        planar_b.translate((20.0 - 9e-5) * mm, 0 * mm, 0 * mm)
        planar = _assembly(planar_a, planar_b)

        cases = (
            (oblique, True, frozenset({'block', 'plate'})),
            # Kernel 5883999060: block x plate is a real clash; the old
            # thin=False no-hit was a false negative.
            (oblique, False, frozenset({'block', 'plate'})),
            (planar, True, frozenset({'a', 'b'})),
            (planar, False, None),
        )
        for assembly, thin, expected in cases:
            for precheck in (True, False):
                base_rows = []
                with main_clash_path():
                    base_hits = mod.find_clashes(
                        assembly, precheck=precheck, thin=thin,
                        outcomes=base_rows,
                    )
                head_rows = []
                head_hits = mod.find_clashes(
                    assembly, precheck=precheck, thin=thin,
                    outcomes=head_rows,
                )
                assert head_rows == base_rows
                assert _hit_set(head_hits) == _hit_set(base_hits)
                if expected is None:
                    assert _hit_set(head_hits) == frozenset()
                else:
                    assert expected in _hit_set(head_hits)
                    assert all(hit.distance_si == 0.0 for hit in head_hits)
                    if assembly is oblique:
                        assert any(
                            frozenset((a, b)) == expected
                            and label == 'clash'
                            for a, b, label in head_rows
                        )
        assert mod._GRID == 5
        assert mod._PROBE_POINTS == 12
        assert mod._MAX_BOX_PAIRS == 32


@pytest.mark.occ
class TestExtremaMultithreadMatchesSingleThread:

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for clash')

    def test_thin_crossing_and_turbojet_sequences_match(self):
        """NbSolution, support, points, IsDone, and Value. No reorder."""
        import importlib

        # Package ``kenforma.assembly.clash`` is the ``clash`` function.
        clash_mod = importlib.import_module('kenforma.assembly.clash')

        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, mm

        from tests.test_assembly_clash import (
            _at_origin, _bored_block, _cylinder, _mm_box, _placed_pair,
        )

        part = Part(
            units=UnitSystem(length=mm, angle=degree),
            name='plate', material=Material.aluminum(),
        )

        @part.sketch(part.XY_plane, name='plate_sk')
        def outline(sk):
            sk.polyline([
                (-40 * mm, -40 * mm), (40 * mm, -40 * mm),
                (40 * mm, 40 * mm), (-40 * mm, 40 * mm),
            ])
            return sk

        part.extrude(outline, depth=0.2 * mm, name='plate')
        plate = _at_origin('plate', part)
        plate.rotate_y(12 * degree)
        plate.translate(-20 * mm, 0 * mm, 10 * mm)
        block = _at_origin('block', _mm_box('block', 0, 0, 0, 50, 50, 50))
        pin = _at_origin('pin', _cylinder('pin', 5.05, 0, 20))
        bore = _at_origin('bore', _bored_block('block'))
        pairs = [
            _placed_pair(plate, block),
            _placed_pair(pin, bore),
        ]
        result = load_turbojet()
        solids = {}
        placed = []
        for inst in result.assembly.instances:
            if inst.part is None:
                continue
            solid = clash_mod._placed_solid(inst, solids)
            if solid is not None:
                placed.append(solid)
        for i, solid_a in enumerate(placed):
            for solid_b in placed[i + 1:]:
                if clash_mod._overlap(
                    clash_mod._bnd(solid_a), clash_mod._bnd(solid_b),
                ) is None:
                    continue
                pairs.append((solid_a, solid_b))

        mismatches = []
        # Module-global flag, same one clash_placed_solids writes per
        # pair. Concurrent in-process callers can interleave it; MT==ST
        # so that race only affects speed. Restore even on a raise.
        previous_mt = clash_mod._EXTREMA_MULTITHREAD
        try:
            for solid_a, solid_b in pairs:
                clash_mod._EXTREMA_MULTITHREAD = False
                try:
                    _dist_st, st = clash_mod._boundary_extrema(
                        solid_a, solid_b)
                except clash_mod.NoBoundaryDistance:
                    st = None
                clash_mod._EXTREMA_MULTITHREAD = True
                try:
                    _dist_mt, mt = clash_mod._boundary_extrema(
                        solid_a, solid_b)
                except clash_mod.NoBoundaryDistance:
                    mt = None
                if st is None or mt is None:
                    if st is not mt:
                        mismatches.append('NoBoundaryDistance mismatch')
                    continue
                if not _records_equal(
                        _extrema_record(st), _extrema_record(mt)):
                    mismatches.append((
                        _extrema_record(st)[:3], _extrema_record(mt)[:3],
                    ))
        finally:
            clash_mod._EXTREMA_MULTITHREAD = previous_mt
        assert mismatches == [], (
            'multithreaded extrema sequence differed; keep multithread off. '
            f'{mismatches[:5]!r}'
        )


@pytest.mark.occ
@pytest.mark.timing
@pytest.mark.gpu
@pytest.mark.timeout(900)
def test_phase2_ratio_against_main_clash_path():
    """Median of N>=5 interleaved head/main-path ratios.

    Same session. Pair *i* even: head then the restored main path.
    Pair *i* odd: main path then head, so base is not always the
    warmer heap. The gate is the median of those per-run ratios,
    not a single sample and not ``min(head)/min(base)``. Bound
    stays ``PHASE2_MAX_RATIO`` (0.60). ``gpu`` reuses hardware.yml
    full's existing serial selector (``gpu or display or latex``,
    the #3047/#3048 slot), so this node is out of the ``-n 8``
    step (``not gpu and not display and not latex``). This file
    does not raise that step's or the job's timeout. ``timing``
    keeps the laptop-kind path (skipped when
    ``KF_RUNNER_KIND=cloud-gpu``). Skipped when
    ``KENFORMA_SKIP_CLASH_BUDGET`` is set. The bound is a ratio,
    not an absolute number of seconds.

    hardware.yml full's serial step sets ``faulthandler_timeout=240``.
    Five pairs take longer than 240 s on a loaded host, so a mid-run
    stack dump is expected and is not a hang. The item's
    ``timeout(900)`` beats the step's ``--timeout 300``.
    """
    if os.environ.get('KENFORMA_SKIP_CLASH_BUDGET'):
        pytest.skip('KENFORMA_SKIP_CLASH_BUDGET is set')
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for clash')
    from tests.clash_pins import TURBOJET_CLASHES as empty

    assert PHASE2_REPEATS >= 5
    assert PHASE2_MAX_RATIO == 0.60
    result = load_turbojet()
    timing = time_clashes(result.assembly, thin=True)
    printed = ', '.join(f'{ratio:.4f}' for ratio in timing.ratios)
    print(
        f'phase-2 per-run ratios {printed} '
        f'median {timing.ratio:.4f} '
        f'head {list(timing.head_times)} base {list(timing.base_times)} '
        f'load {timing.loadavg} cpu {timing.cpu_count} '
        f'OCC.VERSION {timing.occ_version} '
        f'fixture {TURBOJET_FIXTURE_PIN} main {TURBOJET_OUTCOME_MAIN_SHA}',
        flush=True,
    )
    assert timing.head_hits == timing.base_hits
    assert {
        frozenset((a, b)) for a, b, _d in timing.head_hits
    } == empty
    assert timing.ratio <= PHASE2_MAX_RATIO, (
        f'head/base median {timing.ratio:.3f}; per-run {list(timing.ratios)}; '
        f'head {list(timing.head_times)}; '
        f'base {list(timing.base_times)}; load {timing.loadavg}; '
        f'cpu {timing.cpu_count}; OCC {timing.occ_version}'
    )


def test_the_fixture_copy_is_not_an_examples_row():
    examples = Path(__file__).resolve().parents[1] / 'examples'
    assert not (examples / 'micro_turbojet.kenforma').exists()
    assert TURBOJET_DIR.is_relative_to(
        Path(__file__).resolve().parent
    ) or str(TURBOJET_DIR).startswith(str(Path(__file__).resolve().parent))


def test_phase2_gate_bound_and_repeats_are_pinned():
    """#3058 keeps the 0.60 bound and N>=5 interleaved pairs."""
    assert PHASE2_MAX_RATIO == 0.60
    assert PHASE2_REPEATS >= 5


class _FakeClashAssembly:
    """Records head vs restored-main order. Hits stay empty."""

    def __init__(self):
        self.order = []

    def clashes(self, thin=True):
        import importlib

        clash_mod = importlib.import_module('kenforma.assembly.clash')
        label = 'base' if clash_mod._MAIN_CLASH_PATH else 'head'
        self.order.append((label, thin))
        return ()


def test_time_clashes_median_of_interleaved_per_run_ratios(monkeypatch):
    """Gate is median of N>=5 per-run ratios; pair order alternates.

    Ticks are chosen so the median, ``min(head)/min(base)``, the mean,
    the first pair, and the last pair are five different numbers.
    A revert to min/min or to a single pair fails this pin.
    """
    assembly = _FakeClashAssembly()
    # warmup is untimed. Then five pairs, even head-then-base.
    ticks = iter((
        10.0, 11.0,     # pair 0 head 1.0
        20.0, 24.0,     # pair 0 base 4.0  → 0.25
        30.0, 34.0,     # pair 1 base 4.0
        40.0, 42.0,     # pair 1 head 2.0  → 0.50
        50.0, 52.0,     # pair 2 head 2.0
        60.0, 65.0,     # pair 2 base 5.0  → 0.40
        70.0, 74.0,     # pair 3 base 4.0
        80.0, 83.0,     # pair 3 head 3.0  → 0.75
        90.0, 93.0,     # pair 4 head 3.0
        100.0, 103.75,  # pair 4 base 3.75 → 0.80
    ))
    monkeypatch.setattr('tests.clash_timing._now', lambda: next(ticks))
    timing = time_clashes(assembly, thin=True)
    assert assembly.order == [
        ('head', True),
        ('head', True), ('base', True),
        ('base', True), ('head', True),
        ('head', True), ('base', True),
        ('base', True), ('head', True),
        ('head', True), ('base', True),
    ]
    assert timing.ratios == pytest.approx((0.25, 0.50, 0.40, 0.75, 0.80))
    assert timing.ratio == pytest.approx(0.50)
    assert timing.head_times == pytest.approx((1.0, 2.0, 2.0, 3.0, 3.0))
    assert timing.base_times == pytest.approx((4.0, 4.0, 5.0, 4.0, 3.75))
    min_over_min = timing.head_min / timing.base_min
    mean_ratio = statistics.mean(timing.ratios)
    assert timing.ratio != pytest.approx(min_over_min)
    assert timing.ratio != pytest.approx(mean_ratio)
    assert timing.ratio != pytest.approx(timing.ratios[0])
    assert timing.ratio != pytest.approx(timing.ratios[-1])
    assert timing.head_hits == ()
    assert timing.base_hits == ()


def test_time_clashes_refuses_fewer_than_five_repeats():
    with pytest.raises(ValueError, match='repeats must be >= 5'):
        time_clashes(_FakeClashAssembly(), repeats=3)


def _collect_this_file(markexpr):
    """Node ids collected from this file under a hardware.yml markexpr."""
    proc = subprocess.run(
        [
            sys.executable, '-m', 'pytest',
            str(Path(__file__).resolve()),
            '--collect-only', '-q', '-p', 'no:cacheprovider',
            '-p', 'no:xdist', '-p', 'no:pytest-qt', '-m', markexpr,
        ],
        capture_output=True, text=True, check=False,
        cwd=str(REPO_ROOT),
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    return [
        line.strip() for line in proc.stdout.splitlines()
        if line.startswith('tests/test_clash_perf.py::')
    ]


def _hardware_full_step_run(step_name):
    """The run script of one named full-job step in hardware.yml."""
    text = (REPO_ROOT / '.github' / 'workflows' / 'hardware.yml').read_text(
        encoding='utf-8')
    needle = f'- name: {step_name}\n'
    start = text.find(needle)
    assert start != -1, step_name
    rest = text[start + len(needle):]
    nxt = rest.find('\n      - name:')
    return rest if nxt == -1 else rest[:nxt]


def _markexprs_in(block):
    found = re.findall(r'-m "([^"]+)"', block)
    assert found, block
    return found


@pytest.fixture(scope='module')
def collected_this_file():
    """One collect-only per hardware.yml full markexpr for this file."""
    return {
        HW_FULL_N8_MARKEXPR: _collect_this_file(HW_FULL_N8_MARKEXPR),
        HW_FULL_SERIAL_MARKEXPR: _collect_this_file(HW_FULL_SERIAL_MARKEXPR),
    }


def test_hardware_full_markexprs_match_this_file():
    """The collect pins use the -m strings of the two full-job steps."""
    n8 = _markexprs_in(_hardware_full_step_run(HW_FULL_N8_STEP))
    serial = _markexprs_in(_hardware_full_step_run(HW_FULL_SERIAL_STEP))
    assert n8 and all(expr == HW_FULL_N8_MARKEXPR for expr in n8)
    assert serial and all(expr == HW_FULL_SERIAL_MARKEXPR for expr in serial)


def test_ratio_gate_is_not_in_the_n8_pure_tier(collected_this_file):
    """hardware.yml full ``-n 8`` does not collect the speed gate."""
    assert RATIO_GATE_NODEID not in collected_this_file[HW_FULL_N8_MARKEXPR]


def test_ratio_gate_is_in_the_serial_tier(collected_this_file):
    """hardware.yml full's serial GPU/display/latex step collects it."""
    assert RATIO_GATE_NODEID in collected_this_file[HW_FULL_SERIAL_MARKEXPR]


def test_no_other_test_in_this_file_changed_tier(collected_this_file):
    """Only the ratio gate in this file is routed into the serial slot."""
    assert set(collected_this_file[HW_FULL_SERIAL_MARKEXPR]) == {
        RATIO_GATE_NODEID,
    }
