"""
tests/test_ui_product_pipe_run.py
=================================
Ctrl+K Pipe Run… model (l39_615): tables, parity with ``Part.pipe_run``,
emit round-trip, source edit. No Qt window; the ``occ`` class builds
real solids.

Parity (Lead 2 GO, condition 3): the form never accepts a run the
kernel refuses and never refuses a run the kernel accepts, and its
refusal copy is the kernel's sentence with the kernel prefix removed.
Both directions are pinned on one parametrized table plus a sweep of
every table size and schedule with both elbows.
"""

from __future__ import annotations

import copy
import math
import re
import warnings

import pytest

from kenforma.part import Material, Part
from kenforma.pipe import _TABLE, pipe_size
from kenforma.units import UnitSystem, degree, inch, mm

import kenforma.ui.product_pipe_run as M


def _part(units=mm):
    return Part(name='pr', material=Material.steel(),
                units=UnitSystem(length=units, angle=degree))


def _direct(points, nps, schedule, elbow='LR', bend=None, name=None,
            unit=mm, part=None):
    """``(part, error)`` from calling the kernel straight."""
    part = part if part is not None else _part(unit)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            part.pipe_run(
                [tuple(float(c) * unit for c in p) for p in points],
                pipe_size(nps, schedule), elbow=elbow,
                bend_radius=None if bend is None else float(bend) * unit,
                name=name)
    except Exception as exc:  # noqa: BLE001
        return part, str(exc)
    return part, ''


def _rows(points):
    return tuple(tuple(f'{c:g}' for c in p) for p in points)


L3 = ((0, 0, 0), (300, 0, 0), (300, 200, 0))

# (points, nps, schedule, elbow, bend) -- refused and accepted runs.
PARITY = [
    pytest.param(L3, 2.0, 40, 'LR', None, id='ok-l-bend'),
    pytest.param(((0, 0, 0), (40, 0, 15)), 2.0, 40, 'LR', None,
                 id='ok-seed-straight'),
    pytest.param(L3, 2.0, 'STD', 'SR', None, id='ok-sr'),
    pytest.param(L3, 2.0, 40, 'LR', 100, id='ok-override'),
    pytest.param(((0, 0, 0), (300, 0, 0)), 0.125, 40, 'LR', 20,
                 id='ok-eighth-with-override'),
    pytest.param(((0, 0, 0), (300, 0, 0), (600, 0, 0)), 2.0, 40, 'LR',
                 None, id='ok-collinear-waypoint'),
    pytest.param(L3, 2.0, 40, 'LR', None, id='ok-duplicate-non-run-name'),
    pytest.param(((0, 0, 0),), 2.0, 40, 'LR', None, id='refuse-one-point'),
    pytest.param(((0, 0, 0), (0, 0, 0)), 2.0, 40, 'LR', None,
                 id='refuse-repeat'),
    pytest.param(((0, 0, 0), (300, 0, 0), (300, 300, 0), (0, 0, 0)),
                 2.0, 40, 'LR', None, id='refuse-closed'),
    pytest.param(((0, 0, 0), (300, 0, 0), (100, 0, 0)), 2.0, 40, 'LR',
                 None, id='refuse-reversal'),
    pytest.param(((0, 0, 0), (50, 0, 0), (50, 50, 0)), 2.0, 40, 'LR',
                 None, id='refuse-leg-short'),
    pytest.param(((0, 0, 0), (300, 0, 0)), 0.125, 40, 'LR', None,
                 id='refuse-eighth-lr'),
    pytest.param(((0, 0, 0), (300, 0, 0)), 0.75, 40, 'SR', None,
                 id='refuse-sr-below-1'),
    pytest.param(L3, 2.0, 40, 'LR', 10, id='refuse-override-under-half-od'),
    pytest.param(L3, 2.0, 40, 'LR', 0, id='refuse-override-zero'),
    pytest.param(L3, 2.0, 40, 'LR', -50, id='refuse-override-negative'),
]


class TestTables:
    def test_every_size_is_listed(self):
        assert M.nps_values() == tuple(sorted({float(n) for n, _ in _TABLE}))
        assert len(M.nps_values()) == 24

    def test_every_size_schedule_pair_is_listed(self):
        listed = {(n, s) for n in M.nps_values() for s in M.schedules_for(n)}
        assert listed == {(float(n), s) for n, s in _TABLE}
        assert len(listed) == len(_TABLE)

    def test_default_exists(self):
        assert (float(M.DEFAULT_NPS), M.DEFAULT_SCHEDULE) in {
            (float(n), s) for n, s in _TABLE}
        assert M.nps_values().index(float(M.DEFAULT_NPS)) > 0
        assert M.schedules_for(M.DEFAULT_NPS).index(M.DEFAULT_SCHEDULE) > 0

    @pytest.mark.parametrize('nps, label', [
        (0.125, '1/8'), (0.375, '3/8'), (1.25, '1-1/4'), (2.5, '2-1/2'),
        (3.5, '3-1/2'), (2.0, '2'), (24.0, '24')])
    def test_nps_labels(self, nps, label):
        assert M.nps_label(nps) == label

    def test_schedule_labels(self):
        assert M.schedule_label(40) == 'Sch 40'
        assert M.schedule_label('STD') == 'STD'
        assert M.schedule_label('10S') == '10S'


def _host_for_parity(param_id):
    """A part that already holds ``Guide`` for the duplicate-name row."""
    part = _part()
    if param_id == 'ok-duplicate-non-run-name':
        part.polyline_path(
            [(0.0 * mm, 0.0 * mm, 0.0 * mm),
             (120.0 * mm, 0.0 * mm, 0.0 * mm)],
            name='Guide')
    return part


class TestParity:
    @pytest.mark.parametrize('points, nps, schedule, elbow, bend', PARITY)
    def test_form_matches_kernel_both_ways(
            self, points, nps, schedule, elbow, bend, request):
        name = 'Guide' if request.node.callspec.id == 'ok-duplicate-non-run-name' \
            else ''
        host = _host_for_parity(request.node.callspec.id)
        _part_, kernel = _direct(
            points, nps, schedule, elbow, bend,
            name=name or None, part=copy.deepcopy(host))
        spec, error, field = M.validate(
            _rows(points), nps, schedule, elbow,
            '' if bend is None else f'{bend:g}', name, 'mm', part=host)
        if kernel:
            assert spec is None and field == 'run', (kernel, error)
            assert error == M.plain_copy(Exception(kernel))
            for bad in ('Part.', 'pipe_run', 'RouteError', 'elbow_radius:',
                        'fillet_route:', 'Traceback'):
                assert bad not in error, error
        else:
            assert spec is not None and field == '', error
            if name:
                note = M.duplicate_name_note(host, name)
                assert error == note and note
                _assert_host_duplicate_copy(error, host)
            else:
                assert error == '', error

    def test_table_covers_both_directions(self):
        ids = [p.id for p in PARITY]
        assert sum(i.startswith('ok-') for i in ids) >= 5
        assert sum(i.startswith('refuse-') for i in ids) >= 9

    def test_every_size_and_schedule_both_elbows(self):
        points = ((0, 0, 0), (2500, 0, 0), (2500, 2500, 0))
        refused = accepted = 0
        for nps in M.nps_values():
            for schedule in M.schedules_for(nps):
                for elbow in M.ELBOWS:
                    _p, kernel = _direct(points, nps, schedule, elbow)
                    spec, error, _f = M.validate(
                        _rows(points), nps, schedule, elbow, '', '', 'mm')
                    assert (spec is None) == bool(kernel), (
                        nps, schedule, elbow, kernel, error)
                    if kernel:
                        refused += 1
                        assert error == M.plain_copy(Exception(kernel))
                    else:
                        accepted += 1
        assert refused and accepted

    def test_inch_file_parity(self):
        points = ((0, 0, 0), (12, 0, 0), (12, 2, 0))
        _p, kernel = _direct(points, 2.0, 40, unit=inch)
        spec, error, _f = M.validate(
            _rows(points), 2.0, 40, 'LR', '', '', 'inch')
        assert kernel and spec is None
        # The kernel words leg lengths in mm even in an inch file; the
        # form keeps the kernel's sentence (parity), so no unit rewrite.
        assert error == M.plain_copy(Exception(kernel))


class TestFormOnlyRefusals:
    @pytest.mark.parametrize('cell', ['', 'abc', 'nan', 'inf'])
    def test_cell_not_a_number(self, cell):
        rows = (('0', '0', '0'), ('300', cell, '0'))
        spec, error, field = M.validate(rows, 2.0, 40, 'LR', '', '', 'mm')
        assert spec is None and field == 'points'
        assert error == M.POINT_INVALID.format(row=2, axis='Y', unit='mm')

    def test_bend_not_a_number(self):
        spec, error, field = M.validate(
            _rows(L3), 2.0, 40, 'LR', 'big', '', 'mm')
        assert spec is None and field == 'bend'
        assert error == M.BEND_INVALID.format(unit='mm')

    def test_empty_bend_is_the_elbow(self):
        spec, error, _f = M.validate(_rows(L3), 2.0, 40, 'LR', '  ', '', 'mm')
        assert error == '' and spec.bend_radius is None

    def test_unicode_minus_point(self):
        rows = (('0', '0', '0'), ('300', '\u2212200', '0'))
        spec, error, _f = M.validate(rows, 2.0, 40, 'LR', '', '', 'mm')
        assert error == '' and spec.points[1][1] == -200.0

    def test_taken_name_is_refused(self):
        # Flipped: a duplicate non-run name is a host warning, not a
        # form refusal. Insert stays enabled (spec is returned).
        part = _part()
        part.polyline_path(
            [(0.0 * mm, 0.0 * mm, 0.0 * mm),
             (120.0 * mm, 0.0 * mm, 0.0 * mm)],
            name='Guide')
        spec, error, field = M.validate(
            _rows(L3), 2.0, 40, 'LR', '', 'Guide', 'mm', part=part)
        assert spec is not None and field == '' and error
        assert error == M.duplicate_name_note(part, 'Guide')
        _assert_host_duplicate_copy(error, part)

    def test_duplicate_run_name_is_refused(self):
        host = _part()
        host, first = _direct(L3, 2.0, 40, name='Run', part=host)
        assert first == ''
        _scratch, kernel = _direct(
            L3, 2.0, 40, name='Run', part=copy.deepcopy(host))
        assert kernel
        spec, error, field = M.validate(
            _rows(L3), 2.0, 40, 'LR', '', 'Run', 'mm', part=host)
        assert spec is None and field == 'run'
        assert error == M.plain_copy(Exception(kernel))


def _assert_host_duplicate_copy(text: str, host) -> None:
    n_feat = len(list(getattr(host, '_features', None) or host.features))
    positions = [int(n) for n in re.findall(r'position (\d+)', text)]
    assert positions and max(positions) <= n_feat, (positions, n_feat, text)
    assert not re.search(r'\b[a-z]+(?:_[a-z]+)+\b', text), text
    assert 'OK will still add this run' in text
    assert 'polyline_path' not in text and 'snake' not in text


class TestDuplicateNameCopy:
    def test_host_copy_is_present_tense_plain_words(self):
        part = _part()
        part.polyline_path(
            [(0.0 * mm, 0.0 * mm, 0.0 * mm),
             (120.0 * mm, 0.0 * mm, 0.0 * mm)],
            name='Guide')
        note = M.duplicate_name_note(part, 'Guide')
        assert note == (
            "Another feature is already named 'Guide' "
            "(position 1, path). OK will still add this run, "
            "so two features will share the name.")
        _assert_host_duplicate_copy(note, part)
        assert M.duplicate_name_note(part, 'Supply') == ''
        assert M.duplicate_name_note(None, 'Guide') == ''


def _exec(call, unit='mm'):
    src = (f'from kenforma.units import {unit}\n'
           'from kenforma.pipe import pipe_size\n'
           'from kenforma.part import Part\n'
           f'part = Part(name="pr")\n{call}\n')
    scope = {}
    exec(compile(src, '<emit>', 'exec'), scope)  # noqa: S102
    return scope['part']


def _signature(part, name):
    path = part.get_feature(f'{name}_path')
    sweep = part.get_feature(name)
    pts = path.params.get('points_si') or path.params.get('points')
    return (round(path.params['bend_radius_si'], 12), repr(pts),
            sweep.kind, sweep.params['path_feature'])


ROUND_TRIP = [
    pytest.param(M.PipeRunSpec(L3, 2.0, 40, name='R'), id='lr'),
    pytest.param(M.PipeRunSpec(L3, 2.0, 'XS', 'SR', name='R'), id='sr'),
    pytest.param(M.PipeRunSpec(L3, 2.0, '10S', bend_radius=120.0,
                               name='R'), id='override'),
    pytest.param(M.PipeRunSpec(((0, 0, 0), (300, 0, 0)), 0.125, 40,
                               bend_radius=20.0, name='R'), id='eighth'),
    pytest.param(M.PipeRunSpec(((0, 0, 0), (1200, 0, 0), (1200, 900, 400)),
                               14.0, 'STD', name='R'), id='nps14'),
]


class TestEmit:
    def test_default_form(self):
        assert M.emit_pipe_run_call(M.PipeRunSpec(L3, 2.0, 40)) == (
            'part.pipe_run([(0.0 * mm, 0.0 * mm, 0.0 * mm), '
            '(300.0 * mm, 0.0 * mm, 0.0 * mm), '
            '(300.0 * mm, 200.0 * mm, 0.0 * mm)], pipe_size(2, 40))')

    def test_bend_radius_only_when_set(self):
        plain = M.emit_pipe_run_call(M.PipeRunSpec(L3, 2.0, 40))
        assert 'bend_radius' not in plain and 'elbow' not in plain
        sr = M.emit_pipe_run_call(M.PipeRunSpec(L3, 2.0, 40, 'SR'))
        assert "elbow='SR'" in sr and 'bend_radius' not in sr
        over = M.emit_pipe_run_call(
            M.PipeRunSpec(L3, 2.0, 40, 'SR', bend_radius=90.0))
        assert 'bend_radius=90.0 * mm' in over and 'elbow' not in over

    def test_size_literals(self):
        call = M.emit_pipe_run_call(M.PipeRunSpec(L3, 0.125, '10S'))
        assert "pipe_size(0.125, '10S')" in call
        call = M.emit_pipe_run_call(M.PipeRunSpec(L3, 14.0, 'STD'))
        assert "pipe_size(14, 'STD')" in call

    @pytest.mark.parametrize('spec', ROUND_TRIP)
    def test_round_trip_matches_direct_call(self, spec):
        built = _exec(M.emit_pipe_run_call(spec))
        direct, error = _direct(spec.points, spec.nps, spec.schedule,
                                spec.elbow, spec.bend_radius, name='R')
        assert error == ''
        assert _signature(built, 'R') == _signature(direct, 'R')
        assert [f.name for f in built.features] == \
            [f.name for f in direct.features]

    def test_guide_name_emit_matches_direct_call(self):
        spec = M.PipeRunSpec(L3, 2.0, 40, name='Guide')
        call = M.emit_pipe_run_call(spec)
        assert "name='Guide'" in call
        host = _part()
        host.polyline_path(
            [(0.0 * mm, 0.0 * mm, 0.0 * mm),
             (120.0 * mm, 0.0 * mm, 0.0 * mm)],
            name='Guide')
        parsed, error, field = M.validate(
            _rows(L3), 2.0, 40, 'LR', '', 'Guide', 'mm', part=host)
        assert parsed is not None and field == '' and error

        def last_run(part):
            sweeps = [f for f in part.features if f.kind == 'sweep']
            paths = [f for f in part.features
                     if f.kind == 'polyline_path'
                     and (f.params or {}).get('bend_radius_si') is not None]
            sweep, path = sweeps[-1], paths[-1]
            pts = path.params.get('points_si') or path.params.get('points')
            return (round(path.params['bend_radius_si'], 12), repr(pts),
                    sweep.kind, sweep.params['path_feature'],
                    sweep.name, path.name)

        built = copy.deepcopy(host)
        scope = {'part': built, 'pipe_size': pipe_size, 'mm': mm}
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            exec(compile(call, '<emit>', 'exec'), scope)  # noqa: S102
        direct, kernel = _direct(
            spec.points, spec.nps, spec.schedule, spec.elbow,
            spec.bend_radius, name='Guide', part=copy.deepcopy(host))
        assert kernel == ''
        assert last_run(scope['part']) == last_run(direct)


@pytest.mark.occ
class TestEmitOcc:
    @pytest.mark.parametrize('spec', ROUND_TRIP[:3])
    def test_round_trip_volume(self, spec):
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from kenforma.export.step import FeatureEvaluator

        def volume(part):
            _, shapes = FeatureEvaluator(part).evaluate()
            props = GProp_GProps()
            brepgprop.VolumeProperties(shapes[0], props)
            return props.Mass()

        built = _exec(M.emit_pipe_run_call(spec))
        direct, error = _direct(spec.points, spec.nps, spec.schedule,
                                spec.elbow, spec.bend_radius, name='R')
        assert error == ''
        assert math.isclose(volume(built), volume(direct), rel_tol=1e-9)
        assert volume(built) > 0


SOURCE = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plant')
RISER = 100 * mm
"""


class TestSourceEdit:
    def test_after_a_wrapped_call_goes_in_at_column_0(self):
        source = (
            "from kenforma.units import mm\n"
            "from kenforma.part import Part\n\n"
            "part = Part(name='plant')\n"
            "part.polyline_path([(0 * mm, 0 * mm, 0 * mm),\n"
            "                    (120 * mm, 0 * mm, 0 * mm)],\n"
            "                   name='Guide')\n")
        spec = M.PipeRunSpec(((0.0, 0.0, 0.0), (300.0, 0.0, 0.0)), 2.0, 40)
        text, line = M.apply_pipe_run(source, spec)
        assert text.splitlines()[line - 1].startswith('part.pipe_run(')
        scope = {}
        exec(compile(text, '<src>', 'exec'), scope)  # noqa: S102
        assert [f.kind for f in scope['part'].features][-1] == 'sweep'

    def test_adds_import_once_and_appends_call(self):
        spec = M.PipeRunSpec(L3, 2.0, 40)
        text, line = M.apply_pipe_run(SOURCE, spec)
        assert text.count('from kenforma.pipe import pipe_size') == 1
        lines = text.splitlines()
        assert lines[line - 1] == M.emit_pipe_run_call(spec, 'part', text)
        again, _ = M.apply_pipe_run(text, spec)
        assert again.count('from kenforma.pipe import pipe_size') == 1
        assert again.count('.pipe_run(') == 2
        scope = {}
        exec(compile(again, '<src>', 'exec'), scope)  # noqa: S102
        assert [f.name for f in scope['part'].features if f.kind == 'sweep'] \
            == ['PipeRun1', 'PipeRun2']

    def test_adds_length_unit_when_missing(self):
        source = SOURCE.replace('from kenforma.units import mm\n', '') \
            .replace('RISER = 100 * mm\n', '')
        text, _line = M.apply_pipe_run(source, M.PipeRunSpec(L3, 2.0, 40))
        scope = {}
        exec(compile(text, '<src>', 'exec'), scope)  # noqa: S102
        assert scope['part'].get_feature('PipeRun1').kind == 'sweep'

    def test_shadowed_pipe_size_is_refused(self):
        source = SOURCE + 'pipe_size = 3\n'
        result = M.apply_pipe_run(source, M.PipeRunSpec(L3, 2.0, 40))
        assert str(result) .startswith(M.NAME_SHADOWED[:20])


class TestCommandRow:
    def test_disabled_reasons(self):
        from types import SimpleNamespace
        asm = SimpleNamespace(_mate_result=SimpleNamespace(assembly=object()))
        assert M.disabled_reason(asm) == M.ASSEMBLY_REASON
        assert M.command_enabled(asm) is False
        empty = SimpleNamespace(_editor=SimpleNamespace(text=lambda: ''))
        assert M.disabled_reason(empty) == M.NO_SOURCE_REASON
        ok = SimpleNamespace(_editor=SimpleNamespace(text=lambda: SOURCE))
        assert M.disabled_reason(ok) == '' and M.command_enabled(ok)
