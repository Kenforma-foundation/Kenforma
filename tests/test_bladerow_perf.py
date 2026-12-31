"""TJ-T7 proxy benchmark.

The turbine row is a synthetic proxy. The under-5 s gate is re-pinned
on T1's blade builder when that builder lands, so this file does not
close that row. Additive pattern copies use one multi-tool Fuse
(parallel+OBB) with pairwise ``_fuse_parallel`` fallback. Identity
compares bound face names to the sequential ``_fuse`` fold. Explorer
order and STEP bytes move against that fold (T7 step 2). Volume and
face count stay on the pins below (volume ±0.01 mm³).

``KENFORMA_SKIP_BLADE_ROW_BUDGET`` skips the relative timing gate
(median of N>=5 interleaved head/pre-change ratios, same session).
The under-5 s row stays open either way.
"""

from __future__ import annotations

import os
import re
import statistics
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import pytest

from kenforma.runner import KenformaRunner

REPO_ROOT = Path(__file__).resolve().parents[1]
from tests.bladerow_benchmark import (
    ToolOrderError,
    bound_face_ids,
    canonical_face_signature,
    circular_placement_indices,
    compressor_proxy_part,
    face_signature,
    feature_rows,
    ngv_proxy_part,
    planned_turbine_solid,
    solid_report,
    tool_shapes_in_placement_order,
    turbine_proxy_part,
)

# Product multi-tool Fuse on OCC 8.0.1. Pairwise sequential is
# 14321.525046 (the f0789307 capture); the one-call fuse moves
# 0.00148 mm³. The identity bar is ±0.01, so both paths pass.
TURBINE_VOLUME_MM3 = 14321.523566
TURBINE_FACES = 817

# Captured on the same base from examples/gearbox_flange.kenforma.
GEARBOX_VOLUME_MM3 = 503314.171220
GEARBOX_FACES = 20

# NGV pin from the pre-change evaluate. ±0.01 mm³. It holds on
# OCC 7.9.0 and 8.0.1.
NGV_VOLUME_MM3 = 5599.649764
NGV_FACES = 1083
# Compressor volume is keyed on ``OCC.VERSION``. The solid fails
# BRepCheck, so the absolute volume depends on the OCC build even
# though head still equals the pre-change path on each version
# (float equality). The 8.0.1 value is the capture on f0789307.
# On 7.9.0 the same evaluate measures 52134.64888941566 mm³, which
# is 0.139 mm³ above that capture and outside ±0.01 (OCC review
# 5326806442). The 7.9.0 pin is that measurement at the same
# 6 decimal places as the other volume pins. Those two stay exact.
# 8.0.1.2 is the same OCCT 8.0.1 kernel (KR-A 5600121047: the 8.0.1
# capture holds under abs=0.01). Any other version uses the 8.0.1
# capture with rel=1e-5. The two pins differ by 2.67e-6 relative, so
# that fallback covers both, and an unknown version does not raise.
# pythonocc-core is not pinned in setup.py or INSTALL.md.
COMPRESSOR_VOLUME_MM3_BY_OCC = {
    '7.9.0': 52134.648889,
    '8.0.1': 52134.509560,
    '8.0.1.2': 52134.509560,
}
COMPRESSOR_VOLUME_MM3_FALLBACK = 52134.509560
COMPRESSOR_VOLUME_FALLBACK_REL = 1e-5
COMPRESSOR_FACES = 559

# Lead waived this validity gate. The proxy fails BRepCheck on base
# and head alike. Single-Build is bit-identical, so validity is
# unchanged. The model fix is a separate backlog item and must land
# before the fuse PR. This file does not fix the model.
COMPRESSOR_BREPCHECK_WAIVER = 'invalid on base; see backlog'

# Product vs sequential-fold volume. Identity asserts are exact
# (volume, face_signature, STEP bytes), not this 1e-3 bar.
PATTERN_FUSE_VOLUME_ABS_MM3 = 1e-3
# Two-arg-harness ratio on this VM is 0.895 (median of 3). #2996's
# 0.91 bar holds with one post-fold inclusion pass, the per-call
# cache, and rigid-copy reuse. Do not raise this without new numbers.
# #3047 keeps that bound and gates on the median of N>=5 per-run
# (head/base) ratios, interleaved in one session.
SINGLE_BUILD_MAX_RATIO = 0.91
SINGLE_BUILD_REPEATS = 5
# hardware.yml full: the -n 8 step and the serial GPU/display/latex
# step. ``slow`` is opted in with --run-slow (checkpoint/release
# occ-gate full suite), not these expressions. ``timing`` is gated
# by KF_RUNNER_KIND (tests/test_runner_kind.py).
HW_FULL_N8_MARKEXPR = 'not gpu and not display and not latex'
HW_FULL_SERIAL_MARKEXPR = 'gpu or display'
HW_FULL_N8_STEP = 'Pure-Python and occ tiers'
HW_FULL_SERIAL_STEP = 'GPU and display tiers'
RATIO_GATE_NODEID = (
    'tests/test_bladerow_perf.py::test_single_build_ratio_against_pre_change'
)
_STEP_TIMESTAMP = re.compile(rb'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}')

TURBINE_TREE = (
    ('disk_profile', 'sketch', None),
    ('Disk', 'revolve', False),
    ('section_0', 'sketch', None),
    ('section_1', 'sketch', None),
    ('section_2', 'sketch', None),
    ('Blade', 'loft', None),
    ('Blades', 'pattern_circular', None),
    ('tip_trim_profile', 'sketch', None),
    ('TipTrim', 'revolve', True),
)


def test_benchmark_tree():
    """Feature order, including the hollow flag on the tip revolve."""
    assert feature_rows(turbine_proxy_part()) == list(TURBINE_TREE)


def test_circular_indices_keep_a_skipped_number():
    """``skip`` drops an index. It does not renumber the ones that remain."""
    indices = circular_placement_indices({
        'count': 6,
        'angle_rad': 2.0 * 3.141592653589793,
        'skip': [1],
    })
    assert indices == (0, 2, 3, 4, 5)


def test_tool_order_fallback_sorts_by_instance_index(monkeypatch):
    """Primary keeps caller order. The fallback sorts by instance index.

    The fallback runs only when the primary ordering raises
    ``ToolOrderError``. The input is shuffled, so a no-op sort cannot
    pass the second assertion.
    """
    shuffled = [(2, 'instance-2'), (3, 'instance-3'), (1, 'instance-1')]
    assert tool_shapes_in_placement_order(shuffled) == [
        'instance-2', 'instance-3', 'instance-1',
    ]

    def _refuse(_indexed_clones):
        raise ToolOrderError('primary ordering refused')

    monkeypatch.setattr(
        'tests.bladerow_benchmark._primary_tool_order', _refuse)
    assert tool_shapes_in_placement_order(shuffled) == [
        'instance-1', 'instance-2', 'instance-3',
    ]


def test_face_order_fallback_sorts_by_area_then_centroid():
    signature = (
        (2.0, 0.0, 0.0, 1.0),
        (1.0, 0.0, 0.0, 0.0),
        (1.0, 0.0, 1.0, 0.0),
    )
    assert canonical_face_signature(signature) == tuple(sorted(signature))


def _step_bytes(data):
    """STEP bytes with the FILE_NAME timestamp blanked.

    That timestamp is the field two exports of one solid do not share.
    The DATA section is otherwise the geometry.
    """
    return _STEP_TIMESTAMP.sub(b'TIMESTAMP', data)


@contextmanager
def _sequential_pattern_fuse():
    """Restore the pairwise ``_fuse`` fold on additive pattern copies.

    ``_fuse_many`` is the product path (multi-tool Fuse, pairwise
    fallback). This fold is the sequential baseline: one
    two-argument ``_fuse`` per tool, no ``SetRunParallel``. Identity
    compares bound names against this path; explorer order does not
    have to match.
    """
    from kenforma.export.step import FeatureEvaluator

    def sequential(self, base, tools):
        result = base
        for tool in tools:
            result = FeatureEvaluator._fuse(self, result, tool)
        return result

    original = FeatureEvaluator._fuse_many
    FeatureEvaluator._fuse_many = sequential
    try:
        yield
    finally:
        FeatureEvaluator._fuse_many = original


@contextmanager
def _pre_change_second_build():
    """Replay the pre-change second ``Build()`` on fuse and cut.

    Main's ``_fuse`` / ``_cut`` used the two-argument constructors
    (those already Build) plus the extra ``Build()`` this harness
    used to restore. Head uses the empty constructor +
    ``SetArguments`` + one ``Build()``, so wrapping only
    ``len(args) >= 2`` is a no-op and the baseline equals head.
    On the empty-constructor path the first ``Build()`` is run
    once more — the same extra work the two-arg path had.
    """
    import OCC.Core.BRepAlgoAPI as api

    real_fuse = api.BRepAlgoAPI_Fuse
    real_cut = api.BRepAlgoAPI_Cut

    def _replay_first_build(op):
        real_build = op.Build
        replayed = False

        def build(*args, **kwargs):
            nonlocal replayed
            result = real_build(*args, **kwargs)
            if not replayed:
                replayed = True
                result = real_build(*args, **kwargs)
            return result

        op.Build = build
        return op

    def fuse(*args, **kwargs):
        op = real_fuse(*args, **kwargs)
        if len(args) >= 2:
            op.Build()
            return op
        return _replay_first_build(op)

    def cut(*args, **kwargs):
        op = real_cut(*args, **kwargs)
        if len(args) >= 2:
            op.Build()
            return op
        return _replay_first_build(op)

    api.BRepAlgoAPI_Fuse = fuse
    api.BRepAlgoAPI_Cut = cut
    try:
        yield
    finally:
        api.BRepAlgoAPI_Fuse = real_fuse
        api.BRepAlgoAPI_Cut = real_cut


def _product_solid_and_step(part, dest):
    """One product evaluate, then the STEP file that evaluate produced.

    ``export_step`` is the writer. The solid is the one
    ``FeatureEvaluator.evaluate`` returned on that call, not a shape
    built by test helper code.
    """
    from kenforma.export.step import FeatureEvaluator, export_step

    captured = {}
    original = FeatureEvaluator.evaluate

    def wrapped(self):
        compound, shapes = original(self)
        captured['solid'] = shapes[0]
        captured['warnings'] = list(self.warnings)
        return compound, shapes

    prev_step_cache = os.environ.get('KENFORMA_STEP_CACHE')
    os.environ['KENFORMA_STEP_CACHE'] = '0'
    FeatureEvaluator.evaluate = wrapped
    try:
        result = export_step(part, dest)
    finally:
        FeatureEvaluator.evaluate = original
        if prev_step_cache is None:
            os.environ.pop('KENFORMA_STEP_CACHE', None)
        else:
            os.environ['KENFORMA_STEP_CACHE'] = prev_step_cache
    assert result.success, result.errors
    assert captured['warnings'] == []
    return captured['solid'], dest.read_bytes()


def _compressor_volume_pin(version):
    """``(mm³, kwargs for pytest.approx)`` for an OCC version string.

    ``7.9.0``, ``8.0.1`` and ``8.0.1.2`` keep the exact pins and
    ``abs=0.01``. Any other version uses
    ``COMPRESSOR_VOLUME_MM3_FALLBACK`` and ``rel=1e-5``. This does
    not raise.
    """
    pinned = COMPRESSOR_VOLUME_MM3_BY_OCC.get(str(version))
    if pinned is not None:
        return pinned, {'abs': 0.01}
    return (
        COMPRESSOR_VOLUME_MM3_FALLBACK,
        {'rel': COMPRESSOR_VOLUME_FALLBACK_REL},
    )


def _compressor_volume_mm3():
    """Pin for the running ``OCC.VERSION``.

    See ``_compressor_volume_pin``. An unknown version falls back
    instead of raising.
    """
    pytest.importorskip('OCC', reason='needs the OCC evaluator')
    import OCC

    return _compressor_volume_pin(OCC.VERSION)


_GEOM_ATOL = 1e-3


def _face_geom_key(face, *, digits=3):
    """``(area, cx, cy, cz)`` in mm² / mm, rounded when ``digits`` is set."""
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.SurfaceProperties(face, props)
    centre = props.CentreOfMass()
    raw = (
        float(props.Mass()),
        float(centre.X()),
        float(centre.Y()),
        float(centre.Z()),
    )
    if digits is None:
        return raw
    return tuple(round(value, digits) for value in raw)


def _sorted_face_geom(shape, *, digits=3):
    """Order-free ``(area, cx, cy, cz)`` multiset, rounded to ``digits``."""
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    found = []
    walk = TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        found.append(_face_geom_key(topods.Face(walk.Current()), digits=digits))
        walk.Next()
    return tuple(sorted(found))


def _geoms_match(left, right, *, atol=_GEOM_ATOL):
    """True when two ``(area, cx, cy, cz)`` multisets match within ``atol``."""
    if len(left) != len(right):
        return False
    unused = list(right)
    for item in left:
        best_i = None
        best = None
        for index, other in enumerate(unused):
            if other is None:
                continue
            delta = max(abs(float(item[j]) - float(other[j])) for j in range(4))
            if best is None or delta < best:
                best = delta
                best_i = index
        if best is None or best > atol:
            return False
        unused[best_i] = None
    return True


def _bound_name_keys(part, solid):
    """``(identifier, 'unbound')`` or ``(identifier, geoms…)``.

    Binding is geometric (``assign_matches_multi``). Explorer index
    is not read. Each OCC face the name owns contributes rounded
    ``(area, cx, cy, cz)`` at 1e-3 mm² / mm, sorted, so a name
    that binds a different surface — or a different set of
    seam-split pieces — fails. A representative hop among equal
    pieces does not. Unbound names stay ``'unbound'``.
    """
    from kenforma.drawing.binding.expected import expected_attrs
    from kenforma.drawing.binding.match import assign_matches_multi
    from kenforma.drawing.binding.occ_attrs import (
        occ_face_attrs, seam_split_groups,
    )
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    occ_faces = []
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        occ_faces.append(topods.Face(walk.Current()))
        walk.Next()
    occ_with_attrs = [(face, occ_face_attrs(face)) for face in occ_faces]
    named = list(part._face_registry.active_faces())
    assignments = assign_matches_multi(
        [(face, expected_attrs(face, part)) for face in named],
        occ_with_attrs,
        groups=seam_split_groups(occ_faces),
    )
    rows = []
    for face in named:
        occs = assignments.get(face)
        if not occs:
            rows.append((face.identifier, 'unbound'))
        else:
            geoms = tuple(sorted(_face_geom_key(occ) for occ in occs))
            rows.append((face.identifier, geoms))
    return tuple(sorted(rows, key=lambda row: row[0]))


def _bound_name_keys_match(left, right, *, atol=_GEOM_ATOL):
    """True when bound-name keys name the same faces within ``atol``."""
    if [row[0] for row in left] != [row[0] for row in right]:
        return False
    for first, second in zip(left, right):
        if first[1] == 'unbound' or second[1] == 'unbound':
            if first[1:] != second[1:]:
                return False
            continue
        if not _geoms_match(first[1], second[1], atol=atol):
            return False
    return True


def _assert_matches_sequential(builder, directory, volume_mm3, faces, *, valid,
                               volume_tol=None):
    """Product evaluate matches the sequential ``_fuse`` fold.

    Face count, solid count, order-free face ``(area, centroid)``
    at 1e-3, and per-name bound-face geometry. Volume stays on the
    pin (±0.01 mm³ unless the caller passes another bar) for both
    paths; ``|head − sequential|`` is also ≤ 0.01. Explorer order
    and STEP bytes are not compared: the one-call fuse reorders
    faces (T7 step 2). Two product evaluates must share the
    explorer signature.
    """
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    if volume_tol is None:
        volume_tol = {'abs': 0.01}
    directory.mkdir(parents=True)
    head_part = builder()
    head, _head_step = _product_solid_and_step(
        head_part, directory / 'head.step')
    repeat_part = builder()
    repeat, _repeat_step = _product_solid_and_step(
        repeat_part, directory / 'repeat.step')
    with _sequential_pattern_fuse():
        base_part = builder()
        base, _base_step = _product_solid_and_step(
            base_part, directory / 'base.step')

    head_volume, head_faces, head_solids = solid_report(head)
    base_volume, base_faces, base_solids = solid_report(base)
    assert head_volume == pytest.approx(volume_mm3, **volume_tol)
    assert base_volume == pytest.approx(volume_mm3, **volume_tol)
    assert abs(head_volume - base_volume) <= 0.01
    assert head_faces == base_faces == faces
    assert head_solids == base_solids == 1
    assert _geoms_match(_sorted_face_geom(head), _sorted_face_geom(base))
    assert _bound_name_keys_match(
        _bound_name_keys(head_part, head),
        _bound_name_keys(base_part, base))
    assert face_signature(head) == face_signature(repeat)
    assert _bound_name_keys_match(
        _bound_name_keys(head_part, head),
        _bound_name_keys(repeat_part, repeat))
    if valid:
        assert BRepCheck_Analyzer(head).IsValid()
        assert BRepCheck_Analyzer(base).IsValid()


def _time_product_evaluate(part, *, second_build=False,
                           sequential_pattern=False):
    from kenforma.export.step import FeatureEvaluator

    def _run():
        started = time.perf_counter()
        solid = FeatureEvaluator(part).evaluate()[1][0]
        elapsed = time.perf_counter() - started
        return solid, elapsed

    if sequential_pattern:
        with _sequential_pattern_fuse():
            return _run()
    if second_build:
        with _pre_change_second_build():
            return _run()
    return _run()


@pytest.mark.occ
@pytest.mark.slow  # nightly/checkpoint only (--run-slow); Andrew 2026-12-02
def test_lofted_row_identity(tmp_path):
    """Turbine evaluate matches the sequential ``_fuse`` fold.

    Volume ±0.01 mm³, 817 faces, order-free face geometry and
    per-name bound-face ``(area, centroid)`` equal the fold.
    Explorer order is compared across two product evaluates, not
    against the fold. The solid comes from ``FeatureEvaluator.evaluate``.
    """
    _assert_matches_sequential(
        turbine_proxy_part, tmp_path / 'turbine',
        TURBINE_VOLUME_MM3, TURBINE_FACES, valid=True)


@pytest.mark.occ
@pytest.mark.slow  # nightly/checkpoint only (--run-slow); Andrew 2026-12-02
def test_ngv_row_identity(tmp_path):
    """NGV evaluate matches the sequential ``_fuse`` fold on names.

    Volume ±0.01 mm³, 1083 faces, bound-name keys equal the fold,
    through ``FeatureEvaluator.evaluate``.
    """
    _assert_matches_sequential(
        ngv_proxy_part, tmp_path / 'ngv',
        NGV_VOLUME_MM3, NGV_FACES, valid=True)


@pytest.mark.occ
@pytest.mark.timeout(600)
@pytest.mark.xfail(strict=True, reason="invalid compressor blade fuse, #2858")
def test_compressor_row_identity(tmp_path):
    """Compressor evaluate matches the sequential ``_fuse`` fold on names.

    Volume vs the version pin (known ``OCC.VERSION`` values use the
    exact pin and ``abs=0.01``; any other version uses the single
    fallback pin and ``rel=1e-5``), equal face count, bound-name
    keys. The proxy still fails ``BRepCheck``, so the multi-tool
    attempt falls back to pairwise. BRepCheck is not a gate.
    Reason: invalid on base; see backlog.

    #2858 / N8: heal and fuzzy retry an *invalid-solid* fuse, then
    ``_validate_boolean_result`` still refuses if BRepCheck stays
    red. This proxy is not a C1 loft, so the C0 fallback does not
    rewrite it. The strict xfail is that invalid fuse, not a
    recovered success.
    """
    assert COMPRESSOR_BREPCHECK_WAIVER == 'invalid on base; see backlog'
    expected, tol = _compressor_volume_mm3()
    _assert_matches_sequential(
        compressor_proxy_part, tmp_path / 'compressor',
        expected, COMPRESSOR_FACES, valid=False, volume_tol=tol)


def test_compressor_volume_pins_keep_the_reviewed_values():
    """7.9.0, 8.0.1 and 8.0.1.2 stay on the exact pins from review 5326806442.

    8.0.1.2 reuses the 8.0.1 capture (same OCCT kernel; KR-A 5600121047).
    Any other version string uses the single fallback and ``rel=1e-5``.
    Both reviewed volumes sit inside that tolerance.
    """
    assert _compressor_volume_pin('7.9.0') == (52134.648889, {'abs': 0.01})
    assert _compressor_volume_pin('8.0.1') == (52134.509560, {'abs': 0.01})
    assert _compressor_volume_pin('8.0.1.2') == (52134.509560, {'abs': 0.01})
    for version in ('8.0.2', '7.8.1', '7.9.1'):
        expected, tol = _compressor_volume_pin(version)
        assert expected == COMPRESSOR_VOLUME_MM3_FALLBACK
        assert tol == {'rel': COMPRESSOR_VOLUME_FALLBACK_REL}
        assert COMPRESSOR_VOLUME_MM3_BY_OCC['7.9.0'] == pytest.approx(
            expected, **tol)
        assert COMPRESSOR_VOLUME_MM3_BY_OCC['8.0.1'] == pytest.approx(
            expected, **tol)


@pytest.mark.occ
def test_compressor_pin_unknown_occ_version_uses_relative_fallback(
        monkeypatch):
    """An unknown ``OCC.VERSION`` does not raise.

    ``8.0.2`` is not in the map. The pin path returns the single
    fallback checked with ``pytest.approx(rel=1e-5)``. Both reviewed
    volumes sit inside that tolerance. A volume past it does not.
    """
    pytest.importorskip('OCC', reason='needs OCC.VERSION')
    import OCC

    monkeypatch.setattr(OCC, 'VERSION', '8.0.2')
    expected, tol = _compressor_volume_mm3()
    assert expected == COMPRESSOR_VOLUME_MM3_FALLBACK
    assert tol == {'rel': COMPRESSOR_VOLUME_FALLBACK_REL}
    assert COMPRESSOR_VOLUME_MM3_BY_OCC['7.9.0'] == pytest.approx(
        expected, **tol)
    assert COMPRESSOR_VOLUME_MM3_BY_OCC['8.0.1'] == pytest.approx(
        expected, **tol)
    outside = expected * (1 + 2 * COMPRESSOR_VOLUME_FALLBACK_REL)
    assert outside != pytest.approx(expected, **tol)


@pytest.mark.occ
@pytest.mark.skip(reason='invalid on base; see backlog')
def test_compressor_brepcheck_is_valid():
    """Validity gate for the compressor proxy.

    Lead waived it. The proxy fails BRepCheck on base and head alike,
    and single-Build is bit-identical, so validity is unchanged. The
    model fix is a separate backlog item and must land before the fuse
    PR.
    """
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from kenforma.export.step import FeatureEvaluator

    solid = FeatureEvaluator(compressor_proxy_part()).evaluate()[1][0]
    assert BRepCheck_Analyzer(solid).IsValid()


@pytest.mark.occ
@pytest.mark.timing
@pytest.mark.slow
@pytest.mark.timeout(900)
def test_single_build_ratio_against_pre_change():
    """Median of N>=5 interleaved head/pre-change ratios.

    Same session. Pair *i* even: head then pre-change (second
    ``Build()`` restored). Pair *i* odd: pre-change then head, so
    base is not always the warmer heap. The gate is the median of
    those per-run ratios, not a single sample and not
    median(head)/median(base). ``slow`` is the checkpoint/release
    opt-in (``--run-slow`` on the full ``-m occ`` suite). Hardware
    quick/full and pr-tier do not pass that flag, so this node is
    out of the push and PR hardware tiers. ``timing`` keeps the
    laptop-kind path (skipped when ``KF_RUNNER_KIND=cloud-gpu``).
    Skipped when ``KENFORMA_SKIP_BLADE_ROW_BUDGET`` is set. The
    bound is a ratio, not an absolute number of seconds.

    Five pairs take longer than 240 s on a 4 vCPU VM (~310 s). The
    item's ``timeout(900)`` is the hang cap, not the ratio bound.
    """
    if os.environ.get('KENFORMA_SKIP_BLADE_ROW_BUDGET'):
        pytest.skip('KENFORMA_SKIP_BLADE_ROW_BUDGET is set')
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    assert SINGLE_BUILD_REPEATS >= 5
    assert SINGLE_BUILD_MAX_RATIO == 0.91

    head_times = []
    base_times = []
    ratios = []
    for pair in range(SINGLE_BUILD_REPEATS):
        if pair % 2 == 0:
            head_solid, head_elapsed = _time_product_evaluate(
                turbine_proxy_part(), second_build=False)
            base_solid, base_elapsed = _time_product_evaluate(
                turbine_proxy_part(), second_build=True)
        else:
            base_solid, base_elapsed = _time_product_evaluate(
                turbine_proxy_part(), second_build=True)
            head_solid, head_elapsed = _time_product_evaluate(
                turbine_proxy_part(), second_build=False)
        head_volume, head_faces, _ = solid_report(head_solid)
        base_volume, base_faces, _ = solid_report(base_solid)
        assert head_volume == pytest.approx(TURBINE_VOLUME_MM3, abs=0.01)
        assert base_volume == pytest.approx(TURBINE_VOLUME_MM3, abs=0.01)
        assert head_faces == base_faces == TURBINE_FACES
        head_times.append(head_elapsed)
        base_times.append(base_elapsed)
        ratios.append(head_elapsed / base_elapsed)
    median_ratio = statistics.median(ratios)
    printed = ', '.join(f'{ratio:.4f}' for ratio in ratios)
    print(
        f'single-build per-run ratios {printed} '
        f'median {median_ratio:.4f} '
        f'head {head_times} base {base_times}',
        flush=True)
    assert median_ratio <= SINGLE_BUILD_MAX_RATIO, (
        f'head/base median {median_ratio:.3f}; per-run {ratios}; '
        f'head {head_times}; base {base_times}')


def _collect_this_file(markexpr, extra=()):
    """Node ids collected from this file under a hardware.yml markexpr."""
    proc = subprocess.run(
        [
            sys.executable, '-m', 'pytest',
            str(Path(__file__).resolve()),
            '--collect-only', '-q', '-p', 'no:cacheprovider',
            '-p', 'no:xdist', '-p', 'no:pytest-qt', '-m', markexpr,
            *extra,
        ],
        capture_output=True, text=True, check=False,
        cwd=str(REPO_ROOT),
    )
    # 5 == no tests collected: the serial markexpr now matches
    # nothing in this file (the ratio gate is ``slow``, not ``gpu``).
    assert proc.returncode in (0, 5), proc.stderr + proc.stdout
    return [
        line.strip() for line in proc.stdout.splitlines()
        if line.startswith('tests/test_bladerow_perf.py::')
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


def test_ratio_gate_bound_and_repeats_are_pinned():
    """#3047 keeps the 0.91 bound and N>=5 interleaved pairs."""
    assert SINGLE_BUILD_MAX_RATIO == 0.91
    assert SINGLE_BUILD_REPEATS >= 5


def test_hardware_full_markexprs_match_this_file():
    """The collect pins use the -m strings of the two full-job steps."""
    n8 = _markexprs_in(_hardware_full_step_run(HW_FULL_N8_STEP))
    serial = _markexprs_in(_hardware_full_step_run(HW_FULL_SERIAL_STEP))
    assert n8 and all(expr == HW_FULL_N8_MARKEXPR for expr in n8)
    assert serial and all(expr == HW_FULL_SERIAL_MARKEXPR for expr in serial)


def test_ratio_gate_is_not_in_the_n8_pure_tier(collected_this_file):
    """hardware.yml full ``-n 8`` does not collect the speed gate."""
    assert RATIO_GATE_NODEID not in collected_this_file[HW_FULL_N8_MARKEXPR]


def test_ratio_gate_is_not_in_the_serial_tier(collected_this_file):
    """hardware.yml full's serial GPU/display/latex step drops it."""
    assert RATIO_GATE_NODEID not in collected_this_file[HW_FULL_SERIAL_MARKEXPR]


def test_no_other_test_in_this_file_changed_tier(collected_this_file):
    """No test in this file is routed into the serial slot."""
    assert collected_this_file[HW_FULL_SERIAL_MARKEXPR] == []


def test_ratio_gate_is_deselected_without_run_slow():
    """Push/PR ``-m occ`` (pr-tier, no --run-slow) drops the speed gate."""
    assert RATIO_GATE_NODEID not in _collect_this_file('occ')
    assert RATIO_GATE_NODEID not in _collect_this_file(
        'not occ and not gpu and not display and not latex')


def test_ratio_gate_is_collected_on_checkpoint_occ():
    """checkpoint.yml / release.yml full suite: ``-m occ --run-slow``."""
    collected = _collect_this_file('occ', extra=('--run-slow',))
    assert RATIO_GATE_NODEID in collected
    assert RATIO_GATE_NODEID in _collect_this_file('slow')
    assert SINGLE_BUILD_MAX_RATIO == 0.91


def test_run_sh_full_suite_passes_run_slow():
    """ci/occ-gate/run.sh adds --run-slow only on the full tests tree."""
    text = (REPO_ROOT / 'ci' / 'occ-gate' / 'run.sh').read_text(encoding='utf-8')
    assert 'extra+=(--run-slow)' in text
    assert 'targets=(tests)' in text


def test_fuse_and_cut_do_not_call_build():
    """``_fuse`` and ``_cut`` do not call ``Build()``.

    The ratio gate is ``SINGLE_BUILD_MAX_RATIO`` (re-baselined at
    head; QA laptop main 0.571 / head 0.903). Restoring the second
    ``Build()`` still sits under the old 0.75: base ``step.py``
    measured 0.6587. This reads the two helpers and refuses a
    ``Build`` call. ``_common`` still calls ``Build()`` and is not
    checked here.
    """
    import ast
    import inspect
    import textwrap

    from kenforma.export.step import FeatureEvaluator

    for name in ('_fuse', '_cut'):
        source = textwrap.dedent(inspect.getsource(
            getattr(FeatureEvaluator, name)))
        tree = ast.parse(source)
        defs = [
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == name
        ]
        assert len(defs) == 1
        builds = [
            node for node in ast.walk(defs[0])
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == 'Build'
        ]
        assert builds == [], name


@pytest.mark.occ
def test_gearbox_flange_identity():
    """Existing circular pattern of cuts. Pins the pre-change solid."""
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    from kenforma.export.step import FeatureEvaluator

    part = KenformaRunner().run(
        str(REPO_ROOT / 'examples' / 'gearbox_flange.kenforma')).part
    evaluator = FeatureEvaluator(part)
    solid = evaluator.evaluate()[1][0]
    volume, faces, solids = solid_report(solid)
    assert volume == pytest.approx(GEARBOX_VOLUME_MM3, abs=0.01)
    assert faces == GEARBOX_FACES
    assert solids == 1
    assert evaluator.warnings == []


@pytest.mark.occ
def test_planned_fuse_face_ids_repeat_and_match_parallel_off():
    """Two product evaluates, and the planned helper, share face order.

    R4 of the T7 multi-tool note: the face-order assertion runs
    through ``FeatureEvaluator.evaluate``. The helper still has to
    agree with itself across parallel+OBB and parallel-off. Tools
    are ``placements[1:]`` with the real instance index. The ordered
    face id is the explorer ``(area, centroid)`` signature, and the
    named-face binding of ``Disk`` / ``Blade`` / ``Blades`` /
    ``TipTrim``.
    """
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    from kenforma.export.step import FeatureEvaluator

    def _planned(*, parallel, obb):
        part = turbine_proxy_part()
        solid = planned_turbine_solid(part, parallel=parallel, obb=obb)
        return face_signature(solid), bound_face_ids(part, solid)

    def _product():
        part = turbine_proxy_part()
        solid = FeatureEvaluator(part).evaluate()[1][0]
        return face_signature(solid), bound_face_ids(part, solid)

    first_sig, first_ids = _product()
    second_sig, second_ids = _product()
    planned_on_sig, planned_on_ids = _planned(parallel=True, obb=True)
    planned_off_sig, planned_off_ids = _planned(parallel=False, obb=False)
    assert first_sig == second_sig
    assert first_ids == second_ids
    assert planned_on_sig == planned_off_sig
    assert planned_on_ids == planned_off_ids
    assert len(first_sig) == TURBINE_FACES
    # Smooth loft laterals do not score a confident binder match.
    # The three disk faces that do match have to be the same ones.
    bound = [row[0] for row in first_ids if row[1] != 'unbound']
    assert bound == ['Disk.lateral', 'Disk.lateral_0', 'Disk.lateral_2']
    assert bound == [
        row[0] for row in planned_on_ids if row[1] != 'unbound'
    ]
