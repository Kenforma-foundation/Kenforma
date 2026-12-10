"""
tests/test_ai_cadena_gym.py
===========================
CADENA look-loop gym stub: execute-feature → geometry score →
accept/reject on shipped Kenforma tools. One offline fixture.
No live LLM. No exec. No RL / ORM / GRPO. Policy modules are
not imported.

See ``kenforma/ai/_cadena_gym.py`` and arXiv:2608.00799.

Run with:
    pytest tests/test_ai_cadena_gym.py -v
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kenforma.ai import (
    cad_tool_registry,
    decide_cadena_step,
    evaluate_cadena_gym,
    inspect_part,
    load_cadena_gym_fixture,
    run_cadena_gym,
    score_cadena_gym,
    score_geometry,
    shipped_cadena_gym_fixtures,
)
from kenforma.ai._cadena_gym import ACCEPT, REJECT, fixture_dir
from kenforma.ai._look_loop import REVISE, STOP
from kenforma.part import Material, Part
from kenforma.runner import Classification
from kenforma.units import UnitSystem


def _part(name='cadena_part', classification=None) -> Part:
    part = Part(
        units=UnitSystem('mm', 'degree'),
        name=name,
        material=Material.steel(),
    )
    if classification is not None:
        part._classification = classification
    return part


def _gym_fixture():
    return load_cadena_gym_fixture('block_then_hole_cadena')


# ── Fixture load ──────────────────────────────────────────────────────────────

class TestCadenaGymFixture:

    def test_shipped_fixtures_include_core_and_solidworks_suite(self):
        fixtures = shipped_cadena_gym_fixtures()
        assert len(fixtures) == 25
        ids = {f.id for f in fixtures}
        for core_id in (
            'block_then_hole_cadena',
            'chamfered_mounting_boss_cadena',
            'filleted_bracket_cadena',
            'patterned_flange_cadena',
            'revolved_shaft_cadena',
            'shelled_enclosure_cadena',
        ):
            assert core_id in ids
        fixture = load_cadena_gym_fixture('block_then_hole_cadena')
        assert 'through-hole' in fixture.task
        tools = [e['tool'] for e in fixture.edits]
        assert tools == [
            'create_sketch_entity',
            'extrude_sketch',
            'cut_extrude',
            'list_features',
            'create_sketch_entity',
            'cut_extrude',
            'create_sketch_entity',
            'query_named_faces',
        ]
        assert fixture.edits[2]['expect_ok'] is False
        assert fixture.edits[2]['expect_decision'] == REJECT
        assert fixture.edits[6]['expect_decision'] == REJECT
        assert fixture.edits[6]['arguments']['sketch'] == 'extra'
        assert 'Hole.wall' in fixture.target['named_faces']

    def test_load_by_path(self):
        path = fixture_dir() / 'block_then_hole_cadena.json'
        fixture = load_cadena_gym_fixture(path)
        assert fixture.id == 'block_then_hole_cadena'

    def test_load_look_loop_id_as_fallback(self):
        fixture = load_cadena_gym_fixture('block_then_hole_repair')
        assert fixture.id == 'block_then_hole_repair'

    def test_unknown_id_raises(self):
        with pytest.raises(FileNotFoundError, match='not found'):
            load_cadena_gym_fixture('no_such_cadena_fixture')


# ── Score / decide ────────────────────────────────────────────────────────────

class TestGeometryScore:

    def test_empty_target_is_one(self):
        scored = score_geometry({'n_features': 0, 'features': []}, (), {})
        assert scored.value == 1.0
        assert scored.atoms == ()

    def test_empty_part_misses_the_block(self):
        scored = score_geometry(
            {
                'target_kind': 'part',
                'n_features': 0,
                'features': [],
                'aabb_volume_si': 0.0,
            },
            (),
            {
                'target_kind': 'part',
                'feature_kinds': ['extrude'],
                'named_faces': ['Block.top'],
                'aabb_volume_si_gt': 0.0,
            },
        )
        by_name = {n: v for n, v in scored.atoms}
        assert by_name['target_kind'] == 1.0
        assert by_name['feature_kind:extrude'] == 0.0
        assert by_name['named_face:Block.top'] == 0.0
        assert by_name['aabb_volume_si_gt'] == 0.0
        assert 0.0 < scored.value < 1.0

    def test_full_cover_is_one(self):
        scored = score_geometry(
            {
                'target_kind': 'part',
                'n_features': 2,
                'features': [
                    {'name': 'Block', 'kind': 'extrude'},
                    {'name': 'profile', 'kind': 'sketch'},
                ],
                'aabb_volume_si': 0.001,
            },
            ('Block.top',),
            {
                'target_kind': 'part',
                'feature_kinds': ['extrude', 'sketch'],
                'feature_names': ['Block', 'profile'],
                'min_n_features': 2,
                'aabb_volume_si_gt': 0.0,
                'named_faces': ['Block.top'],
            },
        )
        assert scored.value == 1.0


class TestDecideCadenaStep:

    def test_compiler_fail_is_reject(self):
        assert decide_cadena_step(False, 0.9, 0.1) == REJECT

    def test_strict_improve_is_accept(self):
        assert decide_cadena_step(True, 0.5, 0.2) == ACCEPT

    def test_tie_is_reject(self):
        assert decide_cadena_step(True, 0.5, 0.5) == REJECT

    def test_worse_is_reject(self):
        assert decide_cadena_step(True, 0.1, 0.5) == REJECT


# ── Replay ────────────────────────────────────────────────────────────────────

class TestCadenaGymReplay:

    def test_accepted_prefix_builds_the_part(self):
        part = _part()
        result = run_cadena_gym(part, _gym_fixture())
        assert result.fixture_id == 'block_then_hole_cadena'
        assert {f.kind for f in part.features} == {
            'sketch', 'extrude', 'cut_extrude',
        }
        assert {f.name for f in part.features} == {
            'profile', 'Block', 'hole', 'Hole',
        }
        assert part.get_feature('extra') is None
        assert part.has_named_face('Hole.wall')
        assert part.has_named_face('Block.top')

    def test_decisions_are_accept_reject_accept_reject(self):
        result = run_cadena_gym(_part(), _gym_fixture())
        assert [s.decision for s in result.steps] == [
            ACCEPT, ACCEPT, REJECT, REJECT, ACCEPT, ACCEPT, REJECT, REJECT,
        ]
        assert [e.tool for e in result.accepted] == [
            'create_sketch_entity',
            'extrude_sketch',
            'create_sketch_entity',
            'cut_extrude',
        ]
        assert [e.tool for e in result.rejected] == [
            'cut_extrude',
            'list_features',
            'create_sketch_entity',
            'query_named_faces',
        ]

    def test_opening_look_is_empty_and_revise(self):
        result = run_cadena_gym(_part(), _gym_fixture())
        first = result.opening
        assert first.inspect['n_features'] == 0
        assert first.inspect['aabb_volume_si'] == 0.0
        assert first.compiler is None
        assert first.decision == REVISE
        assert result.opening_score < result.best_score

    def test_failed_cut_is_zero_reject(self):
        result = run_cadena_gym(_part(), _gym_fixture())
        failed = result.steps[2]
        assert failed.edit.tool == 'cut_extrude'
        assert failed.edit.ok is False
        assert failed.edit.expect_ok is False
        assert 'missing_hole' in (failed.edit.error or '')
        assert failed.score == 0.0
        assert failed.decision == REJECT
        assert failed.look.compiler['ok'] is False
        assert failed.look.decision == REVISE

    def test_query_does_not_improve(self):
        result = run_cadena_gym(_part(), _gym_fixture())
        listed = result.steps[3]
        assert listed.edit.tool == 'list_features'
        assert listed.edit.ok is True
        assert listed.decision == REJECT
        assert listed.score == result.steps[1].score

    def test_scores_rise_only_on_accept(self):
        result = run_cadena_gym(_part(), _gym_fixture())
        accepted_scores = [s.score for s in result.steps if s.decision == ACCEPT]
        assert accepted_scores == sorted(accepted_scores)
        assert accepted_scores[0] > result.opening_score
        assert accepted_scores[-1] == result.best_score
        assert accepted_scores[-1] == 1.0

    def test_late_extra_sketch_is_rolled_back(self):
        part = _part()
        result = run_cadena_gym(part, _gym_fixture())
        extra = result.steps[6]
        assert extra.edit.tool == 'create_sketch_entity'
        assert extra.edit.ok is True
        assert extra.decision == REJECT
        assert extra.score == 1.0
        assert extra.look.inspect['n_features'] == 5
        assert part.get_feature('extra') is None
        assert part.n_features == 4

    def test_final_look_stops(self):
        result = run_cadena_gym(_part(), _gym_fixture())
        final = result.final_look
        assert 'Hole.wall' in final.named_faces
        assert 'cut_extrude' in {f['kind'] for f in final.inspect['features']}
        assert final.decision == STOP

    def test_exec_stays_in_band(self):
        fixture = load_cadena_gym_fixture({
            'id': 'exec_refused',
            'task': 'must not exec',
            'edits': [{'tool': 'exec', 'arguments': {'code': '1'}}],
            'target': {},
        })
        result = run_cadena_gym(_part(), fixture)
        assert result.steps[0].edit.ok is False
        assert result.steps[0].decision == REJECT
        assert result.steps[0].score == 0.0
        assert 'Unknown CAD tool' in (result.steps[0].edit.error or '')
        assert 'exec' not in cad_tool_registry().names()


# ── Scoring ───────────────────────────────────────────────────────────────────

class TestCadenaGymScore:

    def test_shipped_fixture_passes(self):
        result, score = evaluate_cadena_gym(_part(), 'block_then_hole_cadena')
        assert score.fixture_id == 'block_then_hole_cadena'
        assert score.passed is True
        names = [c.name for c in score.checks]
        assert names == [
            'no_exec',
            'expect_ok',
            'expect_decision',
            'fail_is_zero_reject',
            'accept_strictly_improves',
            'reject_does_not_keep',
            'best_prefix',
            'final_geometry',
        ]
        assert all(c.passed for c in score.checks)
        assert result.final_look.decision == STOP
        assert result.best_score == 1.0

    def test_exec_fails_no_exec(self):
        fixture = load_cadena_gym_fixture({
            'id': 'has_exec',
            'task': 'bad',
            'edits': [
                {'tool': 'list_features', 'arguments': {}},
                {'tool': 'exec', 'arguments': {}},
            ],
            'target': {},
        })
        result = run_cadena_gym(_part(), fixture)
        score = score_cadena_gym(result, fixture)
        by_name = {c.name: c for c in score.checks}
        assert by_name['no_exec'].passed is False
        assert score.passed is False

    def test_look_loop_repair_still_reaches_the_target(self):
        """Gym can replay a #597 look-loop fixture; no new JSON required."""
        result, score = evaluate_cadena_gym(_part(), 'block_then_hole_repair')
        assert result.fixture_id == 'block_then_hole_repair'
        assert score.passed is True
        assert [e.tool for e in result.accepted] == [
            'create_sketch_entity',
            'extrude_sketch',
            'create_sketch_entity',
            'cut_extrude',
        ]
        assert result.rejected[0].tool == 'cut_extrude'
        assert result.rejected[0].ok is False
        assert result.best_score == 1.0


# ── Policy surface ────────────────────────────────────────────────────────────

class TestCadenaGymDoesNotPlan:

    def test_classified_part_still_replays(self):
        """Eval is not a planner. CLASSIFIED does not lock the feature tree."""
        part = _part(classification=Classification.CLASSIFIED)
        result, score = evaluate_cadena_gym(part, 'block_then_hole_cadena')
        assert score.passed is True
        assert part.has_named_face('Hole.wall')
        assert inspect_part(part).n_features == 4

    def test_module_does_not_import_policy(self):
        source = Path('kenforma/ai/_cadena_gym.py').read_text(encoding='utf-8')
        assert 'from kenforma.ai._policy' not in source
        assert 'import kenforma.ai._policy' not in source
        assert 'from kenforma.ai._loop import' not in source
        assert '2608.00799' in source

    def test_score_as_dict_is_json(self):
        _, score = evaluate_cadena_gym(_part(), 'block_then_hole_cadena')
        blob = json.dumps(score.as_dict())
        parsed = json.loads(blob)
        assert parsed['passed'] is True
        assert parsed['fixture_id'] == 'block_then_hole_cadena'


# ── SolidWorks / NX-style offline fixture suite ──────────────────────────────

_NEW_FIXTURE_CASES = (
    (
        'filleted_bracket_cadena',
        {'sketch', 'extrude', 'fillet', 'cut_extrude'},
        ('Bracket.top', 'Bracket.top.side_0.fillet', 'MountHole.wall'),
        5,
    ),
    (
        'revolved_shaft_cadena',
        {'sketch', 'revolve', 'chamfer'},
        ('Shaft.lateral', 'Shaft.lateral_0', 'Shaft.lateral_4'),
        3,
    ),
    (
        'patterned_flange_cadena',
        {'sketch', 'extrude', 'cut_extrude', 'pattern_circular'},
        (
            'Flange.top',
            'BoltHole.wall',
            'BoltCircle.instance_1.BoltHole.wall',
            'BoltCircle.instance_5.BoltHole.wall',
        ),
        5,
    ),
    (
        'shelled_enclosure_cadena',
        {'sketch', 'extrude', 'shell', 'fillet'},
        ('Wall.inner', 'Wall.outer', 'Enclosure.bottom'),
        4,
    ),
    (
        'chamfered_mounting_boss_cadena',
        {'sketch', 'extrude', 'chamfer', 'cut_extrude'},
        ('Plate.top', 'Boss.top', 'Boss.lateral', 'PilotHole.wall'),
        7,
    ),
)


class TestSolidWorksStyleCadenaFixtures:

    @pytest.mark.parametrize(
        'fixture_id,expected_kinds,expected_faces,expected_n_features',
        _NEW_FIXTURE_CASES,
    )
    def test_fixture_passes_deterministic_scoring(
        self,
        fixture_id,
        expected_kinds,
        expected_faces,
        expected_n_features,
    ):
        part = _part(name=fixture_id)
        result, score = evaluate_cadena_gym(part, fixture_id)
        assert score.fixture_id == fixture_id
        assert score.passed is True, [
            (c.name, c.detail) for c in score.checks if not c.passed
        ]
        assert result.best_score == 1.0
        assert result.final_look is not None
        assert result.final_look.decision == STOP
        assert {f.kind for f in part.features} == expected_kinds
        assert part.n_features == expected_n_features
        assert part.get_feature('extra') is None
        for face in expected_faces:
            assert part.has_named_face(face), f'{fixture_id} missing {face}'

        # Every fixture exercises both a compiler-miss REJECT (score 0) and
        # a rolled-back noise/query REJECT, plus strictly rising ACCEPT scores.
        failed_steps = [s for s in result.steps if not s.edit.ok]
        assert len(failed_steps) >= 1
        assert all(
            s.score == 0.0 and s.decision == REJECT for s in failed_steps
        )
        accepted_scores = [
            s.score for s in result.steps if s.decision == ACCEPT
        ]
        assert accepted_scores == sorted(accepted_scores)
        assert len(set(accepted_scores)) == len(accepted_scores)
        assert accepted_scores[0] > result.opening_score
        assert accepted_scores[-1] == 1.0

