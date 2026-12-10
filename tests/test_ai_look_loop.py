"""
tests/test_ai_look_loop.py
==========================
JARVIS IterCAD / AIDL look-loop eval harness: fixture load, replay
through named tools, and scoring. Part repair fixture plus the
assembly mates fixtures (``mate_distance`` / ``mate_angle`` /
``mate_parallel`` plus ``mate_coincident`` / ``mate_coaxial``).
No live LLM. No exec. Policy modules are not imported.

See ``docs/jarvis-tool-loop-2026-09-13.md`` §7.

Run with:
    pytest tests/test_ai_look_loop.py -v
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kenforma.ai import (
    EditRecord,
    LookFeedback,
    LookLoopFixture,
    LookLoopResult,
    cad_tool_registry,
    decide_look,
    evaluate_look_loop,
    inspect_part,
    load_look_loop_fixture,
    run_look_loop,
    score_look_loop,
    shipped_look_loop_fixtures,
)
from kenforma.ai._look_loop import REVISE, STOP, fixture_dir, target_match_failures
from kenforma.assembly import Assembly, PartInstance
from kenforma.part import Material, Part
from kenforma.runner import Classification
from kenforma.units import UnitSystem


def _part(name='look_part', classification=None) -> Part:
    part = Part(
        units=UnitSystem('mm', 'degree'),
        name=name,
        material=Material.steel(),
    )
    if classification is not None:
        part._classification = classification
    return part


def _repair_fixture() -> LookLoopFixture:
    return load_look_loop_fixture('block_then_hole_repair')


def _assembly(names=('base', 'cover'), *, classification=None) -> Assembly:
    """Two Part-less instances, same shape as ``test_ai_tool_loop``.

    The look-loop fixture declares mates; it does not insert files.
    Both sit at the origin until a test moves one.
    """
    units = UnitSystem('mm', 'degree')
    assembly = Assembly(name='stack', units=units)
    if classification is not None:
        assembly._file_classification = classification
    for name in names:
        assembly._instances.append(PartInstance(
            name=name,
            source_path=Path(f'{name}.kenforma'),
            part=None,
            units=units,
        ))
    return assembly


def _mates_fixture() -> LookLoopFixture:
    return load_look_loop_fixture('stack_then_mates_repair')


def _flush_fixture() -> LookLoopFixture:
    return load_look_loop_fixture('stack_then_flush_repair')


# ── Fixture load ──────────────────────────────────────────────────────────────

class TestLookLoopFixture:

    def test_shipped_repair_fixture_loads(self):
        fixtures = shipped_look_loop_fixtures()
        assert [f.id for f in fixtures] == [
            'block_then_hole_repair',
            'stack_then_flush_repair',
            'stack_then_mates_repair',
        ]
        fixture = fixtures[0]
        assert 'through-hole' in fixture.task
        assert fixture.edits[2]['tool'] == 'cut_extrude'
        assert fixture.edits[2]['expect_ok'] is False
        assert 'Hole.wall' in fixture.target['named_faces']

    def test_shipped_mates_fixture_loads(self):
        fixture = load_look_loop_fixture('stack_then_mates_repair')
        assert fixture.id == 'stack_then_mates_repair'
        tools = [e['tool'] for e in fixture.edits]
        assert tools == [
            'mate_distance',
            'mate_distance',
            'mate_angle',
            'mate_parallel',
            'query_mates',
        ]
        assert fixture.edits[0]['expect_ok'] is False
        assert fixture.target['mate_kinds'] == ['offset', 'angle', 'parallel']
        assert fixture.target['target_kind'] == 'assembly'

    def test_shipped_flush_fixture_loads(self):
        fixture = load_look_loop_fixture('stack_then_flush_repair')
        assert fixture.id == 'stack_then_flush_repair'
        tools = [e['tool'] for e in fixture.edits]
        assert tools == [
            'mate_coincident',
            'mate_coincident',
            'mate_coaxial',
            'query_mates',
        ]
        assert fixture.edits[0]['expect_ok'] is False
        assert fixture.target['mate_kinds'] == ['coincident', 'concentric']
        assert fixture.target['target_kind'] == 'assembly'

    def test_load_by_path(self):
        path = fixture_dir() / 'block_then_hole_repair.json'
        fixture = load_look_loop_fixture(path)
        assert fixture.id == 'block_then_hole_repair'

    def test_load_from_dict(self):
        fixture = load_look_loop_fixture({
            'id': 'tiny',
            'task': 'nothing',
            'edits': [{'tool': 'list_features', 'arguments': {}}],
            'target': {},
        })
        assert fixture.id == 'tiny'
        assert len(fixture.edits) == 1

    def test_missing_id_raises(self):
        with pytest.raises(ValueError, match='missing id'):
            load_look_loop_fixture({
                'edits': [{'tool': 'list_features', 'arguments': {}}],
            })

    def test_empty_edits_raises(self):
        with pytest.raises(ValueError, match='no edits'):
            load_look_loop_fixture({'id': 'empty', 'edits': []})

    def test_unknown_id_raises(self):
        with pytest.raises(FileNotFoundError, match='not found'):
            load_look_loop_fixture('no_such_fixture')


# ── Replay ────────────────────────────────────────────────────────────────────

class TestLookLoopReplay:

    def test_repair_trajectory_builds_the_part(self):
        part = _part()
        result = run_look_loop(part, _repair_fixture())
        assert result.fixture_id == 'block_then_hole_repair'
        assert {f.kind for f in part.features} == {
            'sketch', 'extrude', 'cut_extrude',
        }
        assert part.get_feature('Hole').kind == 'cut_extrude'
        assert part.has_named_face('Hole.wall')
        assert part.has_named_face('Block.top')

    def test_looks_bracket_every_edit(self):
        result = run_look_loop(_part(), _repair_fixture())
        assert len(result.edits) == 5
        assert len(result.looks) == 6
        assert isinstance(result.steps[0], LookFeedback)
        assert isinstance(result.steps[-1], LookFeedback)
        for i, step in enumerate(result.steps):
            if i % 2 == 0:
                assert isinstance(step, LookFeedback)
            else:
                assert isinstance(step, EditRecord)

    def test_first_look_is_empty(self):
        result = run_look_loop(_part(), _repair_fixture())
        first = result.looks[0]
        assert first.inspect['n_features'] == 0
        assert first.inspect['aabb_volume_si'] == 0.0
        assert first.compiler is None
        assert first.decision == REVISE
        assert first.named_faces == ()

    def test_failed_cut_is_in_band(self):
        result = run_look_loop(_part(), _repair_fixture())
        failed = result.edits[2]
        assert failed.tool == 'cut_extrude'
        assert failed.ok is False
        assert failed.expect_ok is False
        assert 'missing_hole' in (failed.error or '')
        look = result.steps[result.steps.index(failed) + 1]
        assert look.compiler['ok'] is False
        assert look.compiler['tool'] == 'cut_extrude'
        assert 'missing_hole' in look.compiler['error']
        assert look.decision == REVISE

    def test_successful_cut_follows_the_repair(self):
        result = run_look_loop(_part(), _repair_fixture())
        last_edit = result.edits[-1]
        assert last_edit.tool == 'cut_extrude'
        assert last_edit.ok is True
        assert last_edit.output['name'] == 'Hole'
        final = result.final_look
        assert 'Hole.wall' in final.named_faces
        assert 'cut_extrude' in {f['kind'] for f in final.inspect['features']}
        assert final.decision == STOP

    def test_exec_stays_in_band(self):
        fixture = load_look_loop_fixture({
            'id': 'exec_refused',
            'task': 'must not exec',
            'edits': [{'tool': 'exec', 'arguments': {'code': '1'}}],
            'target': {},
        })
        result = run_look_loop(_part(), fixture)
        assert result.edits[0].ok is False
        assert 'Unknown CAD tool' in (result.edits[0].error or '')
        assert 'exec' not in cad_tool_registry().names()


# ── Scoring ───────────────────────────────────────────────────────────────────

class TestLookLoopScore:

    def test_shipped_fixture_passes(self):
        result, score = evaluate_look_loop(_part(), 'block_then_hole_repair')
        assert score.fixture_id == 'block_then_hole_repair'
        assert score.passed is True
        names = [c.name for c in score.checks]
        assert names == [
            'no_exec',
            'look_then_edit',
            'multi_turn',
            'expect_ok',
            'compiler_visible',
            'final_geometry',
            'stop_when_target_met',
        ]
        assert all(c.passed for c in score.checks)
        assert result.final_look.decision == STOP

    def test_exec_fails_no_exec(self):
        fixture = load_look_loop_fixture({
            'id': 'has_exec',
            'task': 'bad',
            'edits': [
                {'tool': 'list_features', 'arguments': {}},
                {'tool': 'exec', 'arguments': {}},
            ],
            'target': {},
        })
        result = run_look_loop(_part(), fixture)
        score = score_look_loop(result, fixture)
        by_name = {c.name: c for c in score.checks}
        assert by_name['no_exec'].passed is False
        assert score.passed is False

    def test_one_shot_edits_fail_look_then_edit(self):
        fixture = load_look_loop_fixture({
            'id': 'one_shot',
            'task': 'no looks',
            'edits': [{'tool': 'list_features', 'arguments': {}}],
            'target': {},
        })
        result = LookLoopResult(
            part=_part(),
            fixture_id='one_shot',
            steps=[
                EditRecord(tool='list_features', arguments={}, ok=True, output={}),
            ],
        )
        score = score_look_loop(result, fixture)
        by_name = {c.name: c for c in score.checks}
        assert by_name['look_then_edit'].passed is False
        assert by_name['multi_turn'].passed is False
        assert score.passed is False

    def test_missed_target_is_revise(self):
        fixture = load_look_loop_fixture({
            'id': 'too_small',
            'task': 'need a solid',
            'edits': [{'tool': 'list_features', 'arguments': {}}],
            'target': {
                'feature_kinds': ['extrude'],
                'aabb_volume_si_gt': 0.0,
            },
        })
        result = run_look_loop(_part(), fixture)
        score = score_look_loop(result, fixture)
        by_name = {c.name: c for c in score.checks}
        assert by_name['final_geometry'].passed is False
        assert result.final_look.decision == REVISE
        assert by_name['stop_when_target_met'].passed is True

    def test_expect_ok_mismatch_fails(self):
        fixture = load_look_loop_fixture({
            'id': 'wrong_expect',
            'task': 'claim a missing sketch compiled',
            'edits': [{
                'tool': 'cut_extrude',
                'arguments': {
                    'sketch': 'nope',
                    'depth': 1,
                    'unit': 'mm',
                },
                'expect_ok': True,
            }],
            'target': {},
        })
        result = run_look_loop(_part(), fixture)
        score = score_look_loop(result, fixture)
        by_name = {c.name: c for c in score.checks}
        assert result.edits[0].ok is False
        assert by_name['expect_ok'].passed is False


# ── Decide / target ───────────────────────────────────────────────────────────

class TestDecideLook:

    def test_compiler_fail_is_revise(self):
        look = LookFeedback(
            inspect={'n_features': 1, 'features': [], 'aabb_volume_si': 1.0},
            named_faces=('Block.top',),
            compiler={'ok': False, 'tool': 'loft', 'error': 'one section'},
            decision=REVISE,
        )
        assert decide_look(look, {'named_faces': ['Block.top']}) == REVISE

    def test_match_is_stop(self):
        inspect = {
            'n_features': 1,
            'features': [{'name': 'Block', 'kind': 'extrude'}],
            'aabb_volume_si': 0.001,
        }
        look = LookFeedback(
            inspect=inspect,
            named_faces=('Block.top',),
            compiler={'ok': True, 'tool': 'extrude_sketch'},
            decision=STOP,
        )
        assert decide_look(look, {
            'feature_kinds': ['extrude'],
            'named_faces': ['Block.top'],
            'aabb_volume_si_gt': 0.0,
        }) == STOP

    def test_target_failures_name_the_gap(self):
        misses = target_match_failures(
            {'n_features': 0, 'features': [], 'aabb_volume_si': 0.0},
            (),
            {'feature_kinds': ['extrude'], 'named_faces': ['Hole.wall']},
        )
        assert any('extrude' in m for m in misses)
        assert any('Hole.wall' in m for m in misses)

    def test_assembly_target_failures_name_the_mates(self):
        misses = target_match_failures(
            {
                'target_kind': 'part',
                'n_mates': 0,
                'mates': [],
                'n_instances': 0,
                'instances': [],
            },
            (),
            {
                'target_kind': 'assembly',
                'mate_kinds': ['offset', 'parallel'],
                'mate_names': ['gap'],
                'min_n_mates': 3,
                'instance_names': ['base', 'cover'],
            },
        )
        assert any('target_kind' in m for m in misses)
        assert any('offset' in m for m in misses)
        assert any('gap' in m for m in misses)
        assert any('n_mates' in m for m in misses)
        assert any('base' in m for m in misses)


# ── Policy surface ────────────────────────────────────────────────────────────

class TestLookLoopDoesNotPlan:

    def test_classified_part_still_replays(self):
        """Eval is not a planner. CLASSIFIED does not lock the feature tree."""
        part = _part(classification=Classification.CLASSIFIED)
        result, score = evaluate_look_loop(part, 'block_then_hole_repair')
        assert score.passed is True
        assert part.has_named_face('Hole.wall')
        assert inspect_part(part).n_features >= 4

    def test_module_does_not_import_policy(self):
        source = Path('kenforma/ai/_look_loop.py').read_text(encoding='utf-8')
        assert 'from kenforma.ai._policy' not in source
        assert 'import kenforma.ai._policy' not in source
        assert 'from kenforma.ai._loop import' not in source

    def test_score_as_dict_is_json(self):
        _, score = evaluate_look_loop(_part(), 'block_then_hole_repair')
        blob = json.dumps(score.as_dict())
        parsed = json.loads(blob)
        assert parsed['passed'] is True
        assert parsed['fixture_id'] == 'block_then_hole_repair'


# ── Assembly mates fixture ────────────────────────────────────────────────────

class TestLookLoopMatesFixture:
    """The shipped assembly trajectory: fail a distance mate on an
    axis, look, then declare mate_distance / mate_angle /
    mate_parallel and query. No live LLM. No exec.
    """

    def test_mates_trajectory_declares_the_three_kinds(self):
        assembly = _assembly()
        result = run_look_loop(assembly, _mates_fixture())
        assert result.fixture_id == 'stack_then_mates_repair'
        assert assembly.n_mates == 3
        by_name = {m.name: m for m in assembly.mates}
        assert by_name['gap'].kind.name == 'OFFSET'
        assert by_name['right'].kind.name == 'ANGLE'
        assert by_name['flat'].kind.name == 'PARALLEL'

    def test_looks_bracket_every_edit(self):
        result = run_look_loop(_assembly(), _mates_fixture())
        assert len(result.edits) == 5
        assert len(result.looks) == 6
        assert isinstance(result.steps[0], LookFeedback)
        assert isinstance(result.steps[-1], LookFeedback)
        for i, step in enumerate(result.steps):
            if i % 2 == 0:
                assert isinstance(step, LookFeedback)
            else:
                assert isinstance(step, EditRecord)

    def test_first_look_has_instances_and_no_mates(self):
        result = run_look_loop(_assembly(), _mates_fixture())
        first = result.looks[0]
        assert first.inspect['target_kind'] == 'assembly'
        assert first.inspect['n_instances'] == 2
        assert first.inspect['n_mates'] == 0
        assert first.compiler is None
        assert first.decision == REVISE
        assert first.named_faces == ()

    def test_failed_distance_on_an_axis_is_in_band(self):
        result = run_look_loop(_assembly(), _mates_fixture())
        failed = result.edits[0]
        assert failed.tool == 'mate_distance'
        assert failed.ok is False
        assert failed.expect_ok is False
        assert 'is an axis' in (failed.error or '')
        look = result.steps[result.steps.index(failed) + 1]
        assert look.compiler['ok'] is False
        assert look.compiler['tool'] == 'mate_distance'
        assert 'is an axis' in look.compiler['error']
        assert look.decision == REVISE
        assert look.inspect['n_mates'] == 0

    def test_successful_mates_follow_the_repair(self):
        result = run_look_loop(_assembly(), _mates_fixture())
        assert [e.tool for e in result.edits] == [
            'mate_distance',
            'mate_distance',
            'mate_angle',
            'mate_parallel',
            'query_mates',
        ]
        assert result.edits[1].ok is True
        assert result.edits[1].output['name'] == 'gap'
        assert result.edits[2].ok is True
        assert result.edits[2].output['kind'] == 'angle'
        assert result.edits[3].ok is True
        assert result.edits[3].output['kind'] == 'parallel'
        assert result.edits[4].ok is True
        assert result.edits[4].output['n_mates'] == 3
        final = result.final_look
        kinds = {m['kind'] for m in final.inspect['mates']}
        names = {m['name'] for m in final.inspect['mates']}
        assert kinds == {'offset', 'angle', 'parallel'}
        assert names == {'gap', 'right', 'flat'}
        assert final.inspect['n_mates'] == 3
        assert final.decision == STOP

    def test_shipped_fixture_passes(self):
        result, score = evaluate_look_loop(_assembly(), 'stack_then_mates_repair')
        assert score.fixture_id == 'stack_then_mates_repair'
        assert score.passed is True
        names = [c.name for c in score.checks]
        assert names == [
            'no_exec',
            'look_then_edit',
            'multi_turn',
            'expect_ok',
            'compiler_visible',
            'final_geometry',
            'stop_when_target_met',
        ]
        assert all(c.passed for c in score.checks)
        assert result.final_look.decision == STOP
        assert 'exec' not in [e.tool for e in result.edits]

    def test_missed_mate_target_is_revise(self):
        fixture = load_look_loop_fixture({
            'id': 'no_parallel',
            'task': 'need the parallel mate',
            'edits': [{
                'tool': 'mate_distance',
                'arguments': {
                    'instance_a': 'base',
                    'face_a': '+Z',
                    'instance_b': 'cover',
                    'face_b': '-Z',
                    'distance': 10,
                    'name': 'gap',
                    'unit': 'mm',
                },
            }],
            'target': {
                'target_kind': 'assembly',
                'mate_kinds': ['offset', 'parallel'],
                'min_n_mates': 2,
            },
        })
        result = run_look_loop(_assembly(), fixture)
        score = score_look_loop(result, fixture)
        by_name = {c.name: c for c in score.checks}
        assert by_name['final_geometry'].passed is False
        assert 'parallel' in by_name['final_geometry'].detail
        assert result.final_look.decision == REVISE
        assert by_name['stop_when_target_met'].passed is True

    def test_classified_assembly_still_replays(self):
        """Eval is not a planner. CLASSIFIED does not lock the mates."""
        assembly = _assembly(classification=Classification.CLASSIFIED)
        result, score = evaluate_look_loop(assembly, 'stack_then_mates_repair')
        assert score.passed is True
        assert assembly.n_mates == 3
        assert inspect_part(assembly).n_mates == 3

    def test_exec_stays_in_band_on_an_assembly(self):
        fixture = load_look_loop_fixture({
            'id': 'exec_refused_asm',
            'task': 'must not exec',
            'edits': [{'tool': 'exec', 'arguments': {'code': '1'}}],
            'target': {'target_kind': 'assembly'},
        })
        result = run_look_loop(_assembly(), fixture)
        assert result.edits[0].ok is False
        assert 'Unknown CAD tool' in (result.edits[0].error or '')
        assert 'exec' not in cad_tool_registry().names()


# ── Assembly flush / coaxial fixture ──────────────────────────────────────────

class TestLookLoopFlushFixture:
    """The shipped coincident / coaxial trajectory: fail a coincident
    mate on an axis, look, then declare mate_coincident /
    mate_coaxial and query. No live LLM. No exec.
    """

    def test_flush_trajectory_declares_the_two_kinds(self):
        assembly = _assembly()
        result = run_look_loop(assembly, _flush_fixture())
        assert result.fixture_id == 'stack_then_flush_repair'
        assert assembly.n_mates == 2
        by_name = {m.name: m for m in assembly.mates}
        assert by_name['flush'].kind.name == 'COINCIDENT'
        assert by_name['bore'].kind.name == 'CONCENTRIC'

    def test_looks_bracket_every_edit(self):
        result = run_look_loop(_assembly(), _flush_fixture())
        assert len(result.edits) == 4
        assert len(result.looks) == 5
        assert isinstance(result.steps[0], LookFeedback)
        assert isinstance(result.steps[-1], LookFeedback)
        for i, step in enumerate(result.steps):
            if i % 2 == 0:
                assert isinstance(step, LookFeedback)
            else:
                assert isinstance(step, EditRecord)

    def test_first_look_has_instances_and_no_mates(self):
        result = run_look_loop(_assembly(), _flush_fixture())
        first = result.looks[0]
        assert first.inspect['target_kind'] == 'assembly'
        assert first.inspect['n_instances'] == 2
        assert first.inspect['n_mates'] == 0
        assert first.compiler is None
        assert first.decision == REVISE
        assert first.named_faces == ()

    def test_failed_coincident_on_an_axis_is_in_band(self):
        result = run_look_loop(_assembly(), _flush_fixture())
        failed = result.edits[0]
        assert failed.tool == 'mate_coincident'
        assert failed.ok is False
        assert failed.expect_ok is False
        assert 'is an axis' in (failed.error or '')
        look = result.steps[result.steps.index(failed) + 1]
        assert look.compiler['ok'] is False
        assert look.compiler['tool'] == 'mate_coincident'
        assert 'is an axis' in look.compiler['error']
        assert look.decision == REVISE
        assert look.inspect['n_mates'] == 0

    def test_successful_mates_follow_the_repair(self):
        result = run_look_loop(_assembly(), _flush_fixture())
        assert [e.tool for e in result.edits] == [
            'mate_coincident',
            'mate_coincident',
            'mate_coaxial',
            'query_mates',
        ]
        assert result.edits[1].ok is True
        assert result.edits[1].output['name'] == 'flush'
        assert result.edits[1].output['kind'] == 'coincident'
        assert result.edits[2].ok is True
        assert result.edits[2].output['kind'] == 'concentric'
        assert result.edits[2].output['name'] == 'bore'
        assert result.edits[3].ok is True
        assert result.edits[3].output['n_mates'] == 2
        final = result.final_look
        kinds = {m['kind'] for m in final.inspect['mates']}
        names = {m['name'] for m in final.inspect['mates']}
        assert kinds == {'coincident', 'concentric'}
        assert names == {'flush', 'bore'}
        assert final.inspect['n_mates'] == 2
        assert final.decision == STOP

    def test_shipped_fixture_passes(self):
        result, score = evaluate_look_loop(_assembly(), 'stack_then_flush_repair')
        assert score.fixture_id == 'stack_then_flush_repair'
        assert score.passed is True
        names = [c.name for c in score.checks]
        assert names == [
            'no_exec',
            'look_then_edit',
            'multi_turn',
            'expect_ok',
            'compiler_visible',
            'final_geometry',
            'stop_when_target_met',
        ]
        assert all(c.passed for c in score.checks)
        assert result.final_look.decision == STOP
        assert 'exec' not in [e.tool for e in result.edits]

    def test_missed_coaxial_target_is_revise(self):
        fixture = load_look_loop_fixture({
            'id': 'no_bore',
            'task': 'need the coaxial mate',
            'edits': [{
                'tool': 'mate_coincident',
                'arguments': {
                    'instance_a': 'base',
                    'face_a': '+Z',
                    'instance_b': 'cover',
                    'face_b': '-Z',
                    'name': 'flush',
                },
            }],
            'target': {
                'target_kind': 'assembly',
                'mate_kinds': ['coincident', 'concentric'],
                'min_n_mates': 2,
            },
        })
        result = run_look_loop(_assembly(), fixture)
        score = score_look_loop(result, fixture)
        by_name = {c.name: c for c in score.checks}
        assert by_name['final_geometry'].passed is False
        assert 'concentric' in by_name['final_geometry'].detail
        assert result.final_look.decision == REVISE
        assert by_name['stop_when_target_met'].passed is True

    def test_classified_assembly_still_replays(self):
        """Eval is not a planner. CLASSIFIED does not lock the mates."""
        assembly = _assembly(classification=Classification.CLASSIFIED)
        result, score = evaluate_look_loop(assembly, 'stack_then_flush_repair')
        assert score.passed is True
        assert assembly.n_mates == 2
        assert inspect_part(assembly).n_mates == 2
