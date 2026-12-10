"""
kenforma.ai._cadena_gym
=======================
Offline CADENA look-loop gym stub: execute a named feature, score the
geometry against a fixture target, then ACCEPT or REJECT the step.

CADENA (arXiv:2608.00799) grows a CAD program one operation at a time
and keeps a step only when executed geometry improves against the
target. Failed execution scores zero. The returned program is the
highest-scoring prefix, not necessarily the last edit.

This is the Kenforma stub of that loop on the #597 look-loop harness.
Edits are scripted fixtures through ``cad_tool_registry`` — the same
named tools IterCAD / AIDL already replay. The score is inspect
coverage of the fixture target atoms (feature kinds / names, named
faces, AABB volume floor, mates), not mesh volumetric IoU and not
GMS. No ``Provider.chat``. No live LLM. No ``exec``. No RL / ORM /
GRPO. CadQuery inference is out of this slice.

Policy
------
The gym does not plan, so it does not call ``ensure_tier_available``.
ITAR / CLASSIFIED gates stay on the planner path in ``_loop`` /
``_policy``. Tools are ``Part`` method calls; scoring a recorded
trajectory on a CLASSIFIED part is not an AI path.

See ``kenforma/ai/_look_loop.py`` and ``docs/jarvis-tool-loop-2026-09-13.md``
§7. Andrew promoted CADENA 2026-09-15.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from kenforma.ai._look_loop import (
    CheckResult,
    EditRecord,
    LookFeedback,
    LookLoopFixture,
    _compiler_row,
    _execute_named,
    _look,
    load_look_loop_fixture,
    target_match_failures,
)
from kenforma.ai._tools import cad_tool_registry


#: CADENA keep / drop. ACCEPT only when the executed step compiled
#: and the geometry score strictly beat the best prefix so far.
ACCEPT = 'ACCEPT'
REJECT = 'REJECT'

_FIXTURE_DIR = Path(__file__).resolve().parent / 'cadena_gym_fixtures'


@dataclass(frozen=True)
class GeometryScore:
    """Inspect coverage of a fixture target, in ``[0, 1]``.

    Not CADENA's mesh IoU. Each target atom is 0 or 1 (or a ratio for
    ``min_n_*`` floors). The value is the mean. An empty target is
    vacuously 1.0.
    """

    value: float
    atoms: tuple = ()

    def as_dict(self) -> dict:
        return {
            'value': float(self.value),
            'atoms': [
                {'name': name, 'value': float(val)} for name, val in self.atoms
            ],
        }


@dataclass(frozen=True)
class CadenaGymStep:
    """One execute → look → score → accept/reject tick."""

    edit: EditRecord
    look: LookFeedback
    score: float
    decision: str
    geometry: GeometryScore

    def as_dict(self) -> dict:
        return {
            'kind': 'cadena_step',
            'edit': self.edit.as_dict(),
            'look': self.look.as_dict(),
            'score': float(self.score),
            'decision': self.decision,
            'geometry': self.geometry.as_dict(),
        }


@dataclass
class CadenaGymResult:
    """A recorded gym trajectory. ``part`` holds the accepted prefix only."""

    part: object
    steps: list = field(default_factory=list)
    fixture_id: str = ''
    opening: Optional[LookFeedback] = None
    opening_score: float = 0.0
    best_score: float = 0.0

    @property
    def accepted(self) -> list:
        return [s.edit for s in self.steps if s.decision == ACCEPT]

    @property
    def rejected(self) -> list:
        return [s.edit for s in self.steps if s.decision == REJECT]

    @property
    def final_look(self) -> Optional[LookFeedback]:
        accepted = [s for s in self.steps if s.decision == ACCEPT]
        if accepted:
            return accepted[-1].look
        return self.opening

    def as_dict(self) -> dict:
        return {
            'fixture_id': self.fixture_id,
            'opening_score': float(self.opening_score),
            'best_score': float(self.best_score),
            'accepted_tools': [e.tool for e in self.accepted],
            'steps': [s.as_dict() for s in self.steps],
        }


@dataclass(frozen=True)
class CadenaGymScore:
    """Gym score: every check must pass."""

    fixture_id: str
    passed: bool
    checks: tuple

    def as_dict(self) -> dict:
        return {
            'fixture_id': self.fixture_id,
            'passed': self.passed,
            'checks': [c.as_dict() for c in self.checks],
        }


def fixture_dir() -> Path:
    """Directory of shipped CADENA gym JSON fixtures."""
    return _FIXTURE_DIR


def load_cadena_gym_fixture(source) -> LookLoopFixture:
    """Load a gym fixture from a path, a dict, a gym id, or a look-loop id.

    Same schema as ``load_look_loop_fixture``. Extra edit keys
    (``expect_decision``) are kept on the raw edit dict and ignored by
    the IterCAD harness.
    """
    if isinstance(source, LookLoopFixture):
        return source
    if isinstance(source, dict):
        return load_look_loop_fixture(source)
    path = Path(source)
    if path.exists():
        return load_look_loop_fixture(path)
    shipped = _FIXTURE_DIR / f'{source}.json'
    if shipped.exists():
        return load_look_loop_fixture(shipped)
    return load_look_loop_fixture(source)


def shipped_cadena_gym_fixtures() -> tuple:
    """Every JSON fixture next to this module, sorted by id."""
    paths = sorted(_FIXTURE_DIR.glob('*.json'))
    return tuple(load_cadena_gym_fixture(p) for p in paths)


def score_geometry(inspect: dict, named_faces, target: dict) -> GeometryScore:
    """Coverage of fixture-target atoms. Empty target → 1.0.

    Part atoms (kinds / names / faces / volume) and assembly atoms
    (mates / instances) are independent. Unset keys are not scored.
    """
    atoms = []
    want_kind = target.get('target_kind')
    if want_kind is not None:
        atoms.append((
            'target_kind',
            1.0 if inspect.get('target_kind') == want_kind else 0.0,
        ))

    kinds = {f.get('kind') for f in inspect.get('features') or []}
    for kind in target.get('feature_kinds') or ():
        atoms.append((f'feature_kind:{kind}', 1.0 if kind in kinds else 0.0))

    names = {f.get('name') for f in inspect.get('features') or []}
    for name in target.get('feature_names') or ():
        atoms.append((f'feature_name:{name}', 1.0 if name in names else 0.0))

    min_n = target.get('min_n_features')
    if min_n is not None:
        n_features = float(inspect.get('n_features') or 0)
        floor = float(min_n)
        atoms.append((
            'min_n_features',
            1.0 if floor <= 0 else min(1.0, n_features / floor),
        ))

    vmin = target.get('aabb_volume_si_gt')
    if vmin is not None:
        volume = float(inspect.get('aabb_volume_si') or 0.0)
        atoms.append((
            'aabb_volume_si_gt',
            1.0 if volume > float(vmin) else 0.0,
        ))

    have_faces = set(named_faces)
    for face in target.get('named_faces') or ():
        atoms.append((f'named_face:{face}', 1.0 if face in have_faces else 0.0))

    mates = inspect.get('mates') or []
    mate_kinds = {m.get('kind') for m in mates}
    mate_names = {m.get('name') for m in mates}
    for kind in target.get('mate_kinds') or ():
        atoms.append((f'mate_kind:{kind}', 1.0 if kind in mate_kinds else 0.0))
    for name in target.get('mate_names') or ():
        atoms.append((f'mate_name:{name}', 1.0 if name in mate_names else 0.0))

    min_mates = target.get('min_n_mates')
    if min_mates is not None:
        n_mates = float(inspect.get('n_mates') or 0)
        floor = float(min_mates)
        atoms.append((
            'min_n_mates',
            1.0 if floor <= 0 else min(1.0, n_mates / floor),
        ))

    min_inst = target.get('min_n_instances')
    if min_inst is not None:
        n_inst = float(inspect.get('n_instances') or 0)
        floor = float(min_inst)
        atoms.append((
            'min_n_instances',
            1.0 if floor <= 0 else min(1.0, n_inst / floor),
        ))

    have_instances = {i.get('name') for i in inspect.get('instances') or []}
    for name in target.get('instance_names') or ():
        atoms.append((
            f'instance_name:{name}',
            1.0 if name in have_instances else 0.0,
        ))

    if not atoms:
        return GeometryScore(value=1.0, atoms=())
    value = sum(v for _, v in atoms) / len(atoms)
    return GeometryScore(value=float(value), atoms=tuple(atoms))


def decide_cadena_step(ok: bool, score: float, best_score: float) -> str:
    """CADENA keep/drop: compile and strictly improve, or REJECT.

    A compiler miss is always REJECT (recorded score is zero). A look
    that does not beat the best prefix is REJECT even if it compiled.
    """
    if not ok:
        return REJECT
    if float(score) > float(best_score):
        return ACCEPT
    return REJECT


def _feature_names(part) -> tuple:
    feats = getattr(part, 'features', None)
    if not feats:
        return ()
    return tuple(getattr(f, 'name', '') for f in feats)


def _restore_features(part, names: tuple) -> None:
    """Undo until the feature-name tuple matches ``names``.

    Query tools do not register features, so a REJECT of ``list_features``
    is a no-op here. A REJECT of a successful extra sketch walks undo
    until the accepted prefix is back. Assemblies have no feature tree.
    """
    undo = getattr(part, 'undo', None)
    if undo is None or not callable(undo):
        return
    while _feature_names(part) != names:
        if not undo():
            break


def _check(name: str, passed: bool, detail: str) -> CheckResult:
    return CheckResult(name=name, passed=bool(passed), detail=detail)


def run_cadena_gym(part, fixture, *, registry=None) -> CadenaGymResult:
    """Execute each fixture edit, score inspect, ACCEPT or REJECT.

    REJECT rolls the part back to the accepted prefix. Failed tools
    stay in-band — the gym never raises for a bad CAD call. The
    compiler miss *is* the zero-score signal CADENA trains on.
    """
    fixture = load_cadena_gym_fixture(fixture)
    registry = cad_tool_registry() if registry is None else registry
    opening = _look(part, None, fixture.target)
    opening_geom = score_geometry(
        opening.inspect, opening.named_faces, fixture.target,
    )
    best_score = float(opening_geom.value)
    steps: list = []
    for raw in fixture.edits:
        tool = str(raw.get('tool') or '')
        arguments = dict(raw.get('arguments') or {})
        expect_ok = raw.get('expect_ok')
        before = _feature_names(part)
        payload = _execute_named(registry, part, tool, arguments)
        compiler = _compiler_row(payload)
        ok = bool(payload.get('ok'))
        look = _look(part, compiler, fixture.target)
        geometry = score_geometry(
            look.inspect, look.named_faces, fixture.target,
        )
        recorded = 0.0 if not ok else float(geometry.value)
        decision = decide_cadena_step(ok, recorded, best_score)
        if decision == REJECT:
            _restore_features(part, before)
        else:
            best_score = recorded
        steps.append(CadenaGymStep(
            edit=EditRecord(
                tool=tool,
                arguments=arguments,
                ok=ok,
                error=payload.get('error'),
                output=payload.get('output'),
                expect_ok=None if expect_ok is None else bool(expect_ok),
            ),
            look=look,
            score=recorded,
            decision=decision,
            geometry=geometry,
        ))
    return CadenaGymResult(
        part=part,
        steps=steps,
        fixture_id=fixture.id,
        opening=opening,
        opening_score=float(opening_geom.value),
        best_score=best_score,
    )


def score_cadena_gym(result: CadenaGymResult, fixture) -> CadenaGymScore:
    """Score a recorded gym run against the fixture. No CAD, no LLM."""
    fixture = load_cadena_gym_fixture(fixture)
    checks = []

    tools = [s.edit.tool for s in result.steps]
    checks.append(_check(
        'no_exec',
        'exec' not in tools,
        'trajectory tools: ' + (', '.join(tools) or '(none)'),
    ))

    expect_ok_failures = []
    for i, step in enumerate(result.steps):
        edit = step.edit
        if edit.expect_ok is not None and edit.ok is not edit.expect_ok:
            expect_ok_failures.append(
                f'step[{i}] {edit.tool}: ok={edit.ok} expect_ok={edit.expect_ok}'
            )
    checks.append(_check(
        'expect_ok',
        not expect_ok_failures,
        '; '.join(expect_ok_failures) or 'each edit.ok matches expect_ok',
    ))

    expect_decision_failures = []
    for i, (raw, step) in enumerate(zip(fixture.edits, result.steps)):
        want = raw.get('expect_decision')
        if want is None:
            continue
        if step.decision != want:
            expect_decision_failures.append(
                f'step[{i}] {step.edit.tool}: '
                f'decision={step.decision} expect_decision={want}'
            )
    checks.append(_check(
        'expect_decision',
        not expect_decision_failures,
        '; '.join(expect_decision_failures)
        or 'each step.decision matches expect_decision',
    ))

    fail_zero = []
    for i, step in enumerate(result.steps):
        if step.edit.ok:
            continue
        if step.score != 0.0:
            fail_zero.append(f'step[{i}] {step.edit.tool} score={step.score}')
        if step.decision != REJECT:
            fail_zero.append(
                f'step[{i}] {step.edit.tool} decided {step.decision}, not REJECT'
            )
        if step.look.compiler is None or step.look.compiler.get('ok', True):
            fail_zero.append(
                f'step[{i}] {step.edit.tool} look hid the compiler miss'
            )
    checks.append(_check(
        'fail_is_zero_reject',
        not fail_zero,
        '; '.join(fail_zero) or 'failed edits score 0 and REJECT',
    ))

    improve_misses = []
    best = float(result.opening_score)
    for i, step in enumerate(result.steps):
        if step.decision == ACCEPT:
            if not (step.score > best):
                improve_misses.append(
                    f'step[{i}] {step.edit.tool} ACCEPT {step.score} '
                    f'not > best {best}'
                )
            else:
                best = step.score
        elif step.edit.ok and step.score > best:
            improve_misses.append(
                f'step[{i}] {step.edit.tool} REJECT {step.score} '
                f'but beat best {best}'
            )
    checks.append(_check(
        'accept_strictly_improves',
        not improve_misses,
        '; '.join(improve_misses) or 'ACCEPT iff score beats the best prefix',
    ))

    kept_names = set(_feature_names(result.part))
    # The last ACCEPT look is the accepted prefix. REJECT after that
    # must undo, so the live part matches that look — not a later
    # extra sketch CADENA would drop.
    prefix_inspect = {}
    if result.final_look is not None:
        prefix_inspect = result.final_look.inspect
    want_names = {
        f.get('name')
        for f in (prefix_inspect.get('features') or [])
        if f.get('name')
    }
    keep_misses = []
    if kept_names != want_names:
        keep_misses.append(
            f'part features {sorted(kept_names)} != accepted prefix '
            f'{sorted(want_names)}'
        )
    checks.append(_check(
        'reject_does_not_keep',
        not keep_misses,
        '; '.join(keep_misses) or 'part holds the accepted prefix only',
    ))

    accepted_scores = [s.score for s in result.steps if s.decision == ACCEPT]
    want_best = max(accepted_scores, default=result.opening_score)
    checks.append(_check(
        'best_prefix',
        result.best_score == want_best,
        f'best_score={result.best_score} max_accepted={want_best}',
    ))

    final = result.final_look
    if final is None:
        checks.append(_check('final_geometry', False, 'no final look'))
    else:
        misses = target_match_failures(
            final.inspect, final.named_faces, fixture.target,
        )
        checks.append(_check(
            'final_geometry',
            not misses,
            '; '.join(misses) or 'accepted prefix matches fixture target',
        ))

    passed = all(c.passed for c in checks)
    return CadenaGymScore(
        fixture_id=fixture.id,
        passed=passed,
        checks=tuple(checks),
    )


def evaluate_cadena_gym(part, fixture, *, registry=None):
    """Closed gym: execute → score → accept/reject, then score the run."""
    fixture = load_cadena_gym_fixture(fixture)
    result = run_cadena_gym(part, fixture, registry=registry)
    score = score_cadena_gym(result, fixture)
    return result, score
