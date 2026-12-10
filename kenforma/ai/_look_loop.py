"""
kenforma.ai._look_loop
======================
Offline eval harness for IterCAD / AIDL-style look-then-edit trajectories.

The JARVIS tool loop (``_loop.py``) is the live planner. This module is
the closed eval: replay a scripted trajectory against the same named
tools, attach look feedback after every edit, and score the result
against a fixture. No ``Provider.chat``. No live LLM. No ``exec``.

Why a second module
-------------------
IterCAD (arXiv:2608.24020) and AIDL (arXiv:2502.09819; CGF 2025) treat
CAD as a multi-turn agent talking to an executable sandbox, not as
one-shot codegen. The environment returns *visual* state (here the
JSON ``GeometryState`` inspect) and *compiler* state (named-tool
``ok`` / error). The agent looks, then edits, then looks again, and
explicitly REVISE / STOP. ToolCAD's gym is still later — that needs a
reward head and Andrew. A fixture-scored replay is what we can ship
without a model.

Policy
------
The harness does not plan, so it does not call ``ensure_tier_available``.
ITAR / CLASSIFIED gates stay on the planner path in ``_loop`` /
``_policy``. Tools are ``Part`` / ``Assembly`` method calls; scoring
a recorded trajectory on a CLASSIFIED part or assembly is not an
AI path.

See ``docs/jarvis-tool-loop-2026-09-13.md`` §7.

CADENA gym
----------
Andrew promoted CADENA (arXiv:2608.00799) on 2026-09-15. The
execute-feature → geometry score → accept/reject stub lives in
``_cadena_gym``. This module stays the IterCAD / AIDL replay; the gym
reads the same inspect atoms and can load these fixtures. No RL /
ORM / GRPO here.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from kenforma.ai._inspect import inspect_part
from kenforma.ai._tools import UnknownToolError, cad_tool_registry


#: IterCAD's explicit stop / continue actions. STOP once the fixture
#: target matches and the last edit compiled; otherwise REVISE.
REVISE = 'REVISE'
STOP = 'STOP'

_FIXTURE_DIR = Path(__file__).resolve().parent / 'look_loop_fixtures'


@dataclass(frozen=True)
class LookFeedback:
    """One look at the sandbox: inspect + last compiler result.

    ``inspect`` is CAD-Assistant's *e_t* (``GeometryState.as_dict``).
    ``named_faces`` is the identifier list a viewport would label —
    JSON, not a render. ``compiler`` is AIDL-style execute feedback
    from the most recent named-tool call, or ``None`` before the first
    edit. ``decision`` is REVISE or STOP.
    """

    inspect: dict
    named_faces: tuple
    compiler: Optional[dict]
    decision: str

    def as_dict(self) -> dict:
        return {
            'kind': 'look',
            'inspect': dict(self.inspect),
            'named_faces': list(self.named_faces),
            'compiler': None if self.compiler is None else dict(self.compiler),
            'decision': self.decision,
        }


@dataclass(frozen=True)
class EditRecord:
    """One named-tool edit and whether it compiled."""

    tool: str
    arguments: dict
    ok: bool
    error: Optional[str] = None
    output: Optional[dict] = None
    expect_ok: Optional[bool] = None

    def as_dict(self) -> dict:
        row = {
            'kind': 'edit',
            'tool': self.tool,
            'arguments': dict(self.arguments),
            'ok': self.ok,
        }
        if self.error is not None:
            row['error'] = self.error
        if self.output is not None:
            row['output'] = dict(self.output)
        if self.expect_ok is not None:
            row['expect_ok'] = self.expect_ok
        return row


@dataclass
class LookLoopResult:
    """The recorded look-then-edit trajectory after replay."""

    part: object
    steps: list = field(default_factory=list)
    fixture_id: str = ''

    @property
    def looks(self) -> list:
        return [s for s in self.steps if isinstance(s, LookFeedback)]

    @property
    def edits(self) -> list:
        return [s for s in self.steps if isinstance(s, EditRecord)]

    @property
    def final_look(self) -> Optional[LookFeedback]:
        looks = self.looks
        return looks[-1] if looks else None

    def as_dict(self) -> dict:
        return {
            'fixture_id': self.fixture_id,
            'steps': [s.as_dict() for s in self.steps],
        }


@dataclass(frozen=True)
class CheckResult:
    """One named scoring check."""

    name: str
    passed: bool
    detail: str

    def as_dict(self) -> dict:
        return {
            'name': self.name,
            'passed': self.passed,
            'detail': self.detail,
        }


@dataclass(frozen=True)
class LookLoopScore:
    """Fixture score: every check must pass."""

    fixture_id: str
    passed: bool
    checks: tuple

    def as_dict(self) -> dict:
        return {
            'fixture_id': self.fixture_id,
            'passed': self.passed,
            'checks': [c.as_dict() for c in self.checks],
        }


@dataclass(frozen=True)
class LookLoopFixture:
    """A task, a scripted edit list, and the geometry the looks must reach.

    ``edits`` are the agent's actions. The harness inserts a look
    before the first edit and after every edit — that pairing is the
    thing IterCAD scores, and a one-shot dump of tools without looks
    fails ``look_then_edit``.

    ``target`` is a subset of inspect: part fixtures name feature
    kinds / names / faces; assembly fixtures name mate kinds / names
    and instance counts. Unset keys are not scored.
    """

    id: str
    task: str
    edits: tuple
    target: dict

    def as_dict(self) -> dict:
        return {
            'id': self.id,
            'task': self.task,
            'edits': [dict(e) for e in self.edits],
            'target': dict(self.target),
        }


def fixture_dir() -> Path:
    """Directory of shipped JSON fixtures."""
    return _FIXTURE_DIR


def load_look_loop_fixture(source) -> LookLoopFixture:
    """Load a fixture from a path, a dict, or a shipped id (stem)."""
    if isinstance(source, LookLoopFixture):
        return source
    if isinstance(source, dict):
        data = source
    else:
        path = Path(source)
        if not path.exists():
            shipped = _FIXTURE_DIR / f'{source}.json'
            if shipped.exists():
                path = shipped
            else:
                raise FileNotFoundError(
                    f'Look-loop fixture {source!r} not found '
                    f'(looked at {path} and {shipped}).'
                )
        data = json.loads(path.read_text(encoding='utf-8'))
    edits = tuple(dict(row) for row in data.get('edits') or ())
    target = dict(data.get('target') or {})
    ident = str(data.get('id') or '')
    task = str(data.get('task') or '')
    if not ident:
        raise ValueError('Look-loop fixture is missing id.')
    if not edits:
        raise ValueError(f'Look-loop fixture {ident!r} has no edits.')
    return LookLoopFixture(id=ident, task=task, edits=edits, target=target)


def shipped_look_loop_fixtures() -> tuple:
    """Every JSON fixture next to this module, sorted by id."""
    paths = sorted(_FIXTURE_DIR.glob('*.json'))
    return tuple(load_look_loop_fixture(p) for p in paths)


def _named_face_ids(part) -> tuple:
    """Active face identifiers. Assemblies have none."""
    getter = getattr(part, 'named_faces', None)
    if getter is None:
        return ()
    faces = getter() if callable(getter) else getter
    return tuple(
        getattr(f, 'identifier', '') for f in faces if getattr(f, 'identifier', '')
    )


def _compiler_row(payload: dict) -> dict:
    row = {'ok': bool(payload.get('ok')), 'tool': payload.get('tool')}
    if payload.get('error'):
        row['error'] = payload['error']
    return row


def target_match_failures(
    inspect: dict,
    named_faces,
    target: dict,
) -> list:
    """Why this look is not yet the fixture target. Empty = match.

    Part keys (``feature_kinds``, ``named_faces``, …) and assembly
    keys (``mate_kinds``, ``mate_names``, ``min_n_mates``, …) are
    independent. Unset keys are ignored so a part fixture does not
    have to mention mates, and an assembly fixture does not have
    to mention faces.
    """
    failures = []
    want_kind = target.get('target_kind')
    got_kind = inspect.get('target_kind')
    if want_kind is not None and got_kind != want_kind:
        failures.append(f'target_kind {got_kind!r} != {want_kind!r}')
    kinds = {f.get('kind') for f in inspect.get('features') or []}
    names = {f.get('name') for f in inspect.get('features') or []}
    want_kinds = target.get('feature_kinds')
    if want_kinds is not None and not set(want_kinds) <= kinds:
        failures.append(
            f'feature_kinds missing {sorted(set(want_kinds) - kinds)}'
        )
    want_names = target.get('feature_names')
    if want_names is not None and not set(want_names) <= names:
        failures.append(
            f'feature_names missing {sorted(set(want_names) - names)}'
        )
    min_n = target.get('min_n_features')
    n_features = inspect.get('n_features', 0)
    if min_n is not None and n_features < min_n:
        failures.append(f'n_features {n_features} < {min_n}')
    volume = float(inspect.get('aabb_volume_si') or 0.0)
    vmin = target.get('aabb_volume_si_gt')
    if vmin is not None and not (volume > float(vmin)):
        failures.append(f'aabb_volume_si {volume} not > {vmin}')
    want_faces = target.get('named_faces')
    have_faces = set(named_faces)
    if want_faces is not None and not set(want_faces) <= have_faces:
        failures.append(
            f'named_faces missing {sorted(set(want_faces) - have_faces)}'
        )
    mates = inspect.get('mates') or []
    mate_kinds = {m.get('kind') for m in mates}
    mate_names = {m.get('name') for m in mates}
    want_mate_kinds = target.get('mate_kinds')
    if want_mate_kinds is not None and not set(want_mate_kinds) <= mate_kinds:
        failures.append(
            f'mate_kinds missing {sorted(set(want_mate_kinds) - mate_kinds)}'
        )
    want_mate_names = target.get('mate_names')
    if want_mate_names is not None and not set(want_mate_names) <= mate_names:
        failures.append(
            f'mate_names missing {sorted(set(want_mate_names) - mate_names)}'
        )
    min_mates = target.get('min_n_mates')
    n_mates = inspect.get('n_mates', 0)
    if min_mates is not None and n_mates < min_mates:
        failures.append(f'n_mates {n_mates} < {min_mates}')
    min_inst = target.get('min_n_instances')
    n_inst = inspect.get('n_instances', 0)
    if min_inst is not None and n_inst < min_inst:
        failures.append(f'n_instances {n_inst} < {min_inst}')
    want_instances = target.get('instance_names')
    have_instances = {i.get('name') for i in inspect.get('instances') or []}
    if want_instances is not None and not set(want_instances) <= have_instances:
        failures.append(
            f'instance_names missing '
            f'{sorted(set(want_instances) - have_instances)}'
        )
    return failures


def decide_look(look: LookFeedback, target: dict) -> str:
    """IterCAD revise-or-stop from this look and the fixture target.

    A compiler miss is always REVISE. A matching look is STOP. Anything
    else is still a repairable state.
    """
    if look.compiler is not None and not look.compiler.get('ok', True):
        return REVISE
    if target_match_failures(look.inspect, look.named_faces, target):
        return REVISE
    return STOP


def _look(part, compiler, target: dict) -> LookFeedback:
    inspect = inspect_part(part).as_dict()
    faces = _named_face_ids(part)
    draft = LookFeedback(
        inspect=inspect,
        named_faces=faces,
        compiler=None if compiler is None else dict(compiler),
        decision=REVISE,
    )
    return LookFeedback(
        inspect=inspect,
        named_faces=faces,
        compiler=draft.compiler,
        decision=decide_look(draft, target),
    )


def _execute_named(registry, part, tool: str, arguments: dict) -> dict:
    """Same in-band wrap as ``ToolLoop._run_one``. No ``exec`` surface."""
    try:
        output = registry.execute(part, tool, dict(arguments or {}))
        return {'ok': True, 'tool': tool, 'output': output}
    except (UnknownToolError, TypeError, ValueError) as exc:
        return {
            'ok': False,
            'tool': tool,
            'error': f'{type(exc).__name__}: {exc}',
        }
    except Exception as exc:
        return {
            'ok': False,
            'tool': tool,
            'error': f'{type(exc).__name__}: {exc}',
        }


def run_look_loop(part, fixture, *, registry=None) -> LookLoopResult:
    """Replay ``fixture.edits`` with a look before and after each edit.

    Failed tools stay in-band. The harness never raises for a bad CAD
    call — that error *is* the compiler feedback the next look scores.
    """
    fixture = load_look_loop_fixture(fixture)
    registry = cad_tool_registry() if registry is None else registry
    steps: list = []
    compiler = None
    steps.append(_look(part, compiler, fixture.target))
    for raw in fixture.edits:
        tool = str(raw.get('tool') or '')
        arguments = dict(raw.get('arguments') or {})
        expect_ok = raw.get('expect_ok')
        payload = _execute_named(registry, part, tool, arguments)
        compiler = _compiler_row(payload)
        steps.append(EditRecord(
            tool=tool,
            arguments=arguments,
            ok=bool(payload.get('ok')),
            error=payload.get('error'),
            output=payload.get('output'),
            expect_ok=None if expect_ok is None else bool(expect_ok),
        ))
        steps.append(_look(part, compiler, fixture.target))
    return LookLoopResult(part=part, steps=steps, fixture_id=fixture.id)


def _check(name: str, passed: bool, detail: str) -> CheckResult:
    return CheckResult(name=name, passed=bool(passed), detail=detail)


def score_look_loop(result: LookLoopResult, fixture) -> LookLoopScore:
    """Score a recorded trajectory against the fixture. No CAD, no LLM."""
    fixture = load_look_loop_fixture(fixture)
    checks = []

    tools = [e.tool for e in result.edits]
    checks.append(_check(
        'no_exec',
        'exec' not in tools,
        'trajectory tools: ' + (', '.join(tools) or '(none)'),
    ))

    paired = True
    pairing_detail = 'look, edit, look, …, look'
    if not result.steps or not isinstance(result.steps[0], LookFeedback):
        paired = False
        pairing_detail = 'trajectory does not start with a look'
    elif not isinstance(result.steps[-1], LookFeedback):
        paired = False
        pairing_detail = 'trajectory does not end with a look'
    else:
        for i, step in enumerate(result.steps):
            want_look = (i % 2) == 0
            if want_look and not isinstance(step, LookFeedback):
                paired = False
                pairing_detail = f'step {i} should be a look'
                break
            if not want_look and not isinstance(step, EditRecord):
                paired = False
                pairing_detail = f'step {i} should be an edit'
                break
    checks.append(_check('look_then_edit', paired, pairing_detail))

    n_edits = len(result.edits)
    n_looks = len(result.looks)
    checks.append(_check(
        'multi_turn',
        n_edits >= 2 and n_looks >= n_edits + 1,
        f'{n_edits} edits, {n_looks} looks',
    ))

    expect_ok_failures = []
    for i, edit in enumerate(result.edits):
        if edit.expect_ok is not None and edit.ok is not edit.expect_ok:
            expect_ok_failures.append(
                f'edit[{i}] {edit.tool}: ok={edit.ok} expect_ok={edit.expect_ok}'
            )
    checks.append(_check(
        'expect_ok',
        not expect_ok_failures,
        '; '.join(expect_ok_failures) or 'each edit.ok matches expect_ok',
    ))

    compiler_misses = []
    for i, step in enumerate(result.steps):
        if not isinstance(step, EditRecord) or step.ok:
            continue
        if i + 1 >= len(result.steps) or not isinstance(
            result.steps[i + 1], LookFeedback
        ):
            compiler_misses.append(f'edit[{i}] {step.tool} has no following look')
            continue
        nxt = result.steps[i + 1]
        if nxt.compiler is None or nxt.compiler.get('ok', True):
            compiler_misses.append(
                f'look after {step.tool} did not show compiler failure'
            )
        elif step.error and step.error not in (nxt.compiler.get('error') or ''):
            compiler_misses.append(
                f'look after {step.tool} dropped the error text'
            )
        if nxt.decision != REVISE:
            compiler_misses.append(
                f'look after failed {step.tool} decided {nxt.decision}, not REVISE'
            )
    checks.append(_check(
        'compiler_visible',
        not compiler_misses,
        '; '.join(compiler_misses) or 'failed edits appear on the next look',
    ))

    final = result.final_look
    if final is None:
        checks.append(_check('final_geometry', False, 'no final look'))
        checks.append(_check('stop_when_target_met', False, 'no final look'))
    else:
        misses = target_match_failures(
            final.inspect, final.named_faces, fixture.target,
        )
        checks.append(_check(
            'final_geometry',
            not misses,
            '; '.join(misses) or 'final look matches fixture target',
        ))
        want_stop = not misses
        got = final.decision
        checks.append(_check(
            'stop_when_target_met',
            (got == STOP) if want_stop else (got == REVISE),
            f'final decision {got} (target met={want_stop})',
        ))

    passed = all(c.passed for c in checks)
    return LookLoopScore(
        fixture_id=fixture.id,
        passed=passed,
        checks=tuple(checks),
    )


def evaluate_look_loop(part, fixture, *, registry=None):
    """Closed loop: replay the fixture, then score the trajectory."""
    fixture = load_look_loop_fixture(fixture)
    result = run_look_loop(part, fixture, registry=registry)
    score = score_look_loop(result, fixture)
    return result, score
