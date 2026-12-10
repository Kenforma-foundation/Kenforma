"""Volume, mass, BRepCheck and BSpline loft pins for the fixture rows.

Measured on ``FeatureEvaluator.evaluate``. Density is the material
table: aluminium 2700 kg/m³, Inconel 8190 kg/m³. Mass is
``density * volume_mm3 * 1e-9`` kilograms. The mass absolute
tolerance is the volume tolerance scaled by that same factor
(``0.01 mm³ × density × 1e-9``), so the two pins are one bar.

The four-row build gate is a same-run ratio against the extruded
reference from main ``9709a908``, not an absolute number of seconds.
``FIXTURE_ROW_MAX_RATIO`` is QA1's laptop median ratio + 25%. The
ratio is the median of N>=5 interleaved per-run lofted/extruded
pairs, asserted on hardware.yml full's serial step.
"""

from __future__ import annotations

import os
import re
import statistics
import subprocess
import sys
import uuid
import warnings
from pathlib import Path

import pytest

from kenforma.geometry.measure import mass_properties
from kenforma.runner import KenformaRunner

from tests.fixture_row_timing import (
    FIXTURE_ROW_REPEATS,
    time_fixture_rows,
)
from tests.gpu_edge_numbering_support import RUN_ENV
from tests.fixtures.micro_turbojet.airfoils import BLADE_ROW_FILES
from tests.turbojet_fixture import TURBOJET_DIR

pytestmark = [pytest.mark.timeout(300)]

REPO_ROOT = Path(__file__).resolve().parents[1]

# Frozen extruded rows from merge-base main ``9709a908``. Shallow
# hardware checkouts do not have that commit, so the files live here
# rather than being read with ``git show``.
EXTRUDED_DIR = (
    Path(__file__).resolve().parent / 'fixtures' / 'micro_turbojet_extruded')
EXTRUDED_MAIN_SHA = '9709a908d414e4f870855f08770feb1ed18fed44'

# QA1 laptop n=3 median ratio 6.838 × 1.25 = 8.547
# (https://github.com/Kenforma-foundation/kenforma/pull/3027#issuecomment-5957887581).
# That laptop number is pythonocc-core 8.0.1. hardware.yml full
# runs 7.9.0 (37059218881). #3069 keeps 8.547 and gates on the
# median of N>=5 per-run (lofted/extruded) ratios. Record the
# first hardware-full median next to QA1's.
FIXTURE_ROW_MAX_RATIO = 8.547
# hardware.yml full: the -n 8 step and the serial GPU/display/latex
# step. ``timing`` is gated by KF_RUNNER_KIND, not these expressions
# (tests/test_runner_kind.py).
HW_FULL_N8_MARKEXPR = 'not gpu and not display and not latex'
HW_FULL_SERIAL_MARKEXPR = 'gpu or display'
HW_FULL_N8_STEP = 'Pure-Python and occ tiers'
HW_FULL_SERIAL_STEP = 'GPU and display tiers'
RATIO_GATE_NODEID = (
    'tests/test_micro_turbojet_airfoils_occ.py::'
    'test_fixture_row_ratio_against_extruded_main'
)

VOLUME_ABS_MM3 = 0.01

# Captured on this PR after the lofted rows built. ±0.01 mm³.
# Mass abs follows VOLUME_ABS_MM3. Old extruded-rectangle volumes
# are in the PR body.
ROW_PINS = {
    'micro_turbojet_compressor.kenforma': {
        'volume_mm3': 8233.190545,
        'mass_kg': 0.022229614471,
        'density': 2700.0,
        'solid': 'Blade',
        'pattern': 'Blades',
        'count': 12,
        'section': 'polyline',
        'seed_faces': 68,
    },
    'micro_turbojet_diffuser.kenforma': {
        'volume_mm3': 63123.712759,
        'mass_kg': 0.170434024449,
        'density': 2700.0,
        'solid': 'Vane',
        'pattern': 'Vanes',
        'count': 12,
        'section': 'polyline',
        'seed_faces': 68,
    },
    'micro_turbojet_ngv.kenforma': {
        'volume_mm3': 47535.789445,
        'mass_kg': 0.389318115554,
        'density': 8190.0,
        'solid': 'Vane',
        'pattern': 'Vanes',
        'count': 8,
        'section': 'polyline',
        'seed_faces': 68,
    },
    'micro_turbojet_turbine.kenforma': {
        'volume_mm3': 7773.234525,
        'mass_kg': 0.063662790760,
        'density': 8190.0,
        'solid': 'Blade',
        'pattern': 'Blades',
        'count': 8,
        'section': 'polyline',
        'seed_faces': 68,
    },
}


def _load(name: str, directory=None):
    directory = TURBOJET_DIR if directory is None else directory
    result = KenformaRunner(verbose=False).run(str(directory / name))
    assert result.success and result.part is not None, getattr(
        result, 'errors', None)
    return result.part


def _load_four(directory):
    return [_load(name, directory) for name in BLADE_ROW_FILES]


def _evaluate_four(parts):
    """``FeatureEvaluator.evaluate`` on already-loaded rows.

    Load stays outside ``time_fixture_rows``'s clock so the ratio
    matches the laptop medians that set ``FIXTURE_ROW_MAX_RATIO``.
    """
    from kenforma.export.step import FeatureEvaluator

    for part in parts:
        _, shapes = FeatureEvaluator(part).evaluate()
        assert len(shapes) == 1, (part.name, len(shapes))


def _evaluate(part):
    from kenforma.export.step import FeatureEvaluator

    _, shapes = FeatureEvaluator(part).evaluate()
    assert len(shapes) == 1, (part.name, len(shapes))
    return shapes[0]


def _is_valid(shape) -> bool:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    return bool(BRepCheck_Analyzer(shape).IsValid())


def _bop_self_interference_count(shape) -> int:
    """QA1 #3351 finding: BRepCheck misses suction/pressure skin folds."""
    from OCC.Core.BOPAlgo import BOPAlgo_ArgumentAnalyzer

    analyzer = BOPAlgo_ArgumentAnalyzer()
    setter = getattr(analyzer, 'SetShape1', None) or analyzer.SetShape
    setter(shape)
    analyzer.SetSelfInterMode(True)
    analyzer.Perform()
    result = analyzer.GetCheckResult()
    if hasattr(result, 'Size'):
        return int(result.Size())
    return int(bool(analyzer.HasFaulty()))


def _solid_count(shape) -> int:
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer

    found = 0
    explorer = TopExp_Explorer(shape, TopAbs_SOLID)
    while explorer.More():
        found += 1
        explorer.Next()
    return found


def _bspline_face_count(shape) -> int:
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_BSplineSurface
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    found = 0
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        if BRepAdaptor_Surface(explorer.Current(), True).GetType() == (
                GeomAbs_BSplineSurface):
            found += 1
        explorer.Next()
    return found


def _mass_abs(density: float) -> float:
    return VOLUME_ABS_MM3 * float(density) * 1e-9


@pytest.mark.occ
@pytest.mark.parametrize('filename', sorted(ROW_PINS))
def test_each_row_is_one_valid_solid_with_pinned_mass(filename):
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    pin = ROW_PINS[filename]
    part = _load(filename)
    node = part.get_feature(pin['solid'])
    assert node.kind == 'loft'
    assert node.params.get('guides') == ['le', 'te']
    assert 'continuity' not in node.params
    laterals = [
        face.identifier for face in part.named_faces()
        if face.identifier == f"{pin['solid']}.lateral"
    ]
    assert laterals == [f"{pin['solid']}.lateral"], (filename, laterals)
    pattern = part.get_feature(pin['pattern'])
    assert pattern.kind == 'pattern_circular'
    assert pattern.params.get('count') == pin['count'], filename
    shape = _evaluate(part)
    assert _solid_count(shape) == 1
    assert _is_valid(shape)
    props = mass_properties(part, density=pin['density'])
    assert props.volume == pytest.approx(pin['volume_mm3'], abs=VOLUME_ABS_MM3)
    assert props.mass == pytest.approx(
        pin['mass_kg'], abs=_mass_abs(pin['density']))
    assert props.volume > 0.0
    assert props.mass > 0.0


@pytest.mark.occ
@pytest.mark.parametrize('filename', sorted(ROW_PINS))
def test_each_blade_row_has_no_self_intersection(filename):
    """BRepCheck valid and BOPAlgo self-intersection empty on every row.

    QA1 on #3351: BRepCheck_Analyzer called the folded compressor
    seed valid. The pin is the self-intersection analyzer.
    """
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    pin = ROW_PINS[filename]
    part = _load(filename)
    shape = _evaluate(part)
    assert _solid_count(shape) == 1
    assert _is_valid(shape)
    assert _bop_self_interference_count(shape) == 0, filename
    node = part.get_feature(pin['solid'])
    keep = (
        set(node.params.get('sketches') or [])
        | set(node.params.get('guides') or [])
        | {pin['solid']}
    )
    for feature in part.features:
        if feature.name not in keep and feature.kind != 'sketch':
            part.suppress(feature)
    seed = _evaluate(part)
    assert _solid_count(seed) == 1
    assert _is_valid(seed)
    assert _bop_self_interference_count(seed) == 0, filename


@pytest.mark.occ
@pytest.mark.parametrize('filename', sorted(ROW_PINS))
def test_seed_is_a_two_guide_spline_loft(filename):
    """#3370 acceptance: the seed is a two-guide spline loft.

    Suppress every solid except the seed loft. ThruSections of two
    open splines plus the intermediate stations is about 22 faces
    (20–28), not 17 C1 laterals and not a 612-face ruled polygon.
    """
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    pin = ROW_PINS[filename]
    part = _load(filename)
    node = part.get_feature(pin['solid'])
    keep = set(node.params.get('sketches') or []) | {pin['solid']}
    for feature in part.features:
        if feature.name not in keep and feature.kind != 'sketch':
            part.suppress(feature)
    shape = _evaluate(part)
    assert _solid_count(shape) == 1
    assert _is_valid(shape)
    n_faces = _bspline_face_count(shape)
    if pin.get('section') == 'polyline':
        assert n_faces == pin['seed_faces'], (filename, n_faces)
        assert _solid_count(shape) == 1
    else:
        assert 20 <= n_faces <= 28, (filename, n_faces)


@pytest.mark.occ
@pytest.mark.timing
@pytest.mark.gpu
@pytest.mark.timeout(600)
def test_fixture_row_ratio_against_extruded_main():
    """Median of N>=5 interleaved lofted/extruded four-row ratios.

    Same session. Pair *i* even: lofted then extruded. Pair *i*
    odd: extruded then lofted, so base is not always the warmer
    heap. The gate is the median of those per-run ratios, not a
    single sample and not ``min(head)/min(base)`` or
    median(head)/median(base). Bound stays
    ``FIXTURE_ROW_MAX_RATIO`` (8.547). ``KENFORMA_SKIP_BLADE_ROW_BUDGET``
    skips this gate and the bladerow ``SINGLE_BUILD_MAX_RATIO``
    gate. The reference seeds stay ``kind='extrude'`` so a swapped
    lofted copy cannot collapse the ratio to ~1.

    The ratio is asserted on hardware.yml full's serial
    GPU/display/latex step (``gpu or display or latex``, ``-n 1``).
    ``gpu`` keeps it out of that job's ``-n 8`` pass
    (``not gpu and not display and not latex``). This file does
    not raise that step's or the job's timeout. ``timing`` skips
    it when ``KF_RUNNER_KIND=cloud-gpu`` (pr-tier, GCE, the
    release occ and noocc shards). ci.yml and hardware.yml
    quick do not collect ``gpu``. Skipped when
    ``KENFORMA_SKIP_BLADE_ROW_BUDGET`` is set. The bound is a
    ratio, not an absolute number of seconds.
    """
    if os.environ.get('KENFORMA_SKIP_BLADE_ROW_BUDGET'):
        pytest.skip('KENFORMA_SKIP_BLADE_ROW_BUDGET is set')
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    assert FIXTURE_ROW_REPEATS >= 5
    assert FIXTURE_ROW_MAX_RATIO == 8.547

    for name in BLADE_ROW_FILES:
        pin = ROW_PINS[name]
        ref = _load(name, EXTRUDED_DIR)
        assert ref.get_feature(pin['solid']).kind == 'extrude', (
            name, EXTRUDED_MAIN_SHA)

    timing = time_fixture_rows(
        lambda: _load_four(TURBOJET_DIR),
        lambda: _load_four(EXTRUDED_DIR),
        _evaluate_four,
    )
    printed = ', '.join(f'{ratio:.4f}' for ratio in timing.ratios)
    line = (
        f'fixture-row per-run ratios {printed} '
        f'median {timing.ratio:.4f} '
        f'lofted {list(timing.head_times)} '
        f'extruded {list(timing.base_times)} '
        f'max {FIXTURE_ROW_MAX_RATIO} base {EXTRUDED_MAIN_SHA}'
    )
    print(line, flush=True)
    # -rfEs on the serial step; xdist does not forward stdout.
    warnings.warn(line, stacklevel=1)
    assert timing.ratio <= FIXTURE_ROW_MAX_RATIO, (
        f'lofted/extruded median {timing.ratio:.3f}; '
        f'per-run {list(timing.ratios)}; '
        f'lofted {list(timing.head_times)}; '
        f'extruded {list(timing.base_times)}; max {FIXTURE_ROW_MAX_RATIO}')


def test_fixture_row_gate_bound_and_repeats_are_pinned():
    """#3069 keeps the 8.547 bound and N>=5 interleaved pairs."""
    assert FIXTURE_ROW_MAX_RATIO == 8.547
    assert FIXTURE_ROW_REPEATS >= 5


class _FakeRowLoader:
    """Records load vs evaluate order. Parts are the arm label."""

    def __init__(self, label, order):
        self.label = label
        self.order = order

    def __call__(self):
        self.order.append(('load', self.label))
        return self.label


def test_time_fixture_rows_median_of_interleaved_per_run_ratios(monkeypatch):
    """Gate is median of N>=5 per-run ratios; pair order alternates.

    Ticks are chosen so the median, ``min(head)/min(base)``,
    median(head)/median(base), the mean, the first pair, and the
    last pair are different numbers. A revert to min/min, to
    median/median (#3027), or to a single pair fails this pin.
    """
    order = []
    load_head = _FakeRowLoader('head', order)
    load_base = _FakeRowLoader('base', order)

    def evaluate(parts):
        order.append(('eval', parts))

    # warmup is untimed. Then five pairs, even head-then-base.
    ticks = iter((
        10.0, 11.0,     # pair 0 head 1.0
        20.0, 24.0,     # pair 0 base 4.0  → 0.25
        30.0, 34.0,     # pair 1 base 4.0
        40.0, 41.5,     # pair 1 head 1.5  → 0.375
        50.0, 52.0,     # pair 2 head 2.0
        60.0, 65.0,     # pair 2 base 5.0  → 0.40
        70.0, 74.0,     # pair 3 base 4.0
        80.0, 83.0,     # pair 3 head 3.0  → 0.75
        90.0, 93.0,     # pair 4 head 3.0
        100.0, 103.75,  # pair 4 base 3.75 → 0.80
    ))
    monkeypatch.setattr('tests.fixture_row_timing._now', lambda: next(ticks))
    timing = time_fixture_rows(load_head, load_base, evaluate)
    assert order == [
        ('load', 'head'), ('eval', 'head'),
        ('load', 'base'), ('eval', 'base'),
        ('load', 'head'), ('eval', 'head'),
        ('load', 'base'), ('eval', 'base'),
        ('load', 'base'), ('eval', 'base'),
        ('load', 'head'), ('eval', 'head'),
        ('load', 'head'), ('eval', 'head'),
        ('load', 'base'), ('eval', 'base'),
        ('load', 'base'), ('eval', 'base'),
        ('load', 'head'), ('eval', 'head'),
        ('load', 'head'), ('eval', 'head'),
        ('load', 'base'), ('eval', 'base'),
    ]
    assert timing.ratios == pytest.approx((0.25, 0.375, 0.40, 0.75, 0.80))
    assert timing.ratio == pytest.approx(0.40)
    assert timing.head_times == pytest.approx((1.0, 1.5, 2.0, 3.0, 3.0))
    assert timing.base_times == pytest.approx((4.0, 4.0, 5.0, 4.0, 3.75))
    min_over_min = timing.head_min / timing.base_min
    median_over_median = (
        statistics.median(timing.head_times)
        / statistics.median(timing.base_times)
    )
    mean_ratio = statistics.mean(timing.ratios)
    assert timing.ratio != pytest.approx(min_over_min)
    assert timing.ratio != pytest.approx(median_over_median)
    assert timing.ratio != pytest.approx(min(timing.ratios))
    assert timing.ratio != pytest.approx(mean_ratio)
    assert timing.ratio != pytest.approx(timing.ratios[0])
    assert timing.ratio != pytest.approx(timing.ratios[-1])
    assert min_over_min == pytest.approx(1.0 / 3.75)
    assert median_over_median == pytest.approx(0.50)
    leftover = list(ticks)
    assert leftover == []


def test_time_fixture_rows_refuses_fewer_than_five_repeats():
    order = []
    with pytest.raises(ValueError, match='repeats must be >= 5'):
        time_fixture_rows(
            _FakeRowLoader('head', order),
            _FakeRowLoader('base', order),
            lambda parts: None,
            repeats=3,
        )
    assert order == []


def _collect_env():
    """Child env with its own gpu-edge run id (Kernel B1 / #3069).

    A collect-only subprocess that inherits ``KENFORMA_GPU_EDGE_RUN``
    is not an xdist worker, so ``pytest_sessionfinish`` treats it as
    the controller and ``rmtree``s the parent publish directory.
    """
    env = dict(os.environ)
    env[RUN_ENV] = f'collect-only-{uuid.uuid4().hex}'
    return env


def _collect_this_file(markexpr):
    """Node ids collected from this file under a hardware.yml markexpr."""
    env = _collect_env()
    assert env[RUN_ENV] != os.environ.get(RUN_ENV)
    proc = subprocess.run(
        [
            sys.executable, '-m', 'pytest',
            str(Path(__file__).resolve()),
            '--collect-only', '-q', '-p', 'no:cacheprovider',
            '-p', 'no:xdist', '-p', 'no:pytest-qt', '-m', markexpr,
        ],
        capture_output=True, text=True, check=False,
        cwd=str(REPO_ROOT),
        env=env,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    return [
        line.strip() for line in proc.stdout.splitlines()
        if line.startswith('tests/test_micro_turbojet_airfoils_occ.py::')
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


def test_collect_only_does_not_inherit_the_parent_gpu_edge_run(monkeypatch):
    """B1: collect-only must not rmtree the parent gpu-edge publish dir."""
    monkeypatch.setenv(RUN_ENV, 'parent-run-key')
    captured = {}

    def fake_run(*args, **kwargs):
        captured['env'] = kwargs.get('env')

        class _Proc:
            returncode = 0
            stdout = ''
            stderr = ''

        return _Proc()

    monkeypatch.setattr(subprocess, 'run', fake_run)
    assert _collect_this_file(HW_FULL_N8_MARKEXPR) == []
    child = captured['env'][RUN_ENV]
    assert child != 'parent-run-key'
    assert child.startswith('collect-only-')
    assert os.environ[RUN_ENV] == 'parent-run-key'
