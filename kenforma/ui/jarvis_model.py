"""
kenforma.ui.jarvis_model
========================
Qt-free adapter the JARVIS chrome panel talks to.

The hosted planner and the editor AI panel were removed before the
public release (2026-09-26). This module is the smallest honest UI
surface onto the sandbox that remains: invoke one named CAD tool, or
replay a shipped look-loop fixture. No live LLM. No ``exec``.

Why this is not a file-writing agent
------------------------------------
The removed editor panel's tools wrote files and inited git. The
JARVIS registry mutates an in-memory ``Part``. This adapter only
calls ``cad_tool_registry`` and ``evaluate_look_loop``.

Why a sandbox Part
------------------
A look-loop fixture starts empty and builds the part itself. Running
the same tools against the viewport ``Part`` would either write
nothing back to the ``.kenforma`` buffer (viewport and source
diverge) or invent a source-emit path this slice does not have. The
panel therefore always starts from :func:`sandbox_part`. The
functions accept an injected ``part`` so a test can pin one; the
window does not pass the live session.

Policy
------
This module does not import a provider. It does not plan, so it does
not grow a CLASSIFIED / ITAR model gate. Scoring a fixture on a
CLASSIFIED part is still not a model call — same rule as
``_look_loop``.

See ``docs/jarvis-tool-loop-2026-09-13.md`` §8.

"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Optional

from kenforma.ai import (
    INVENTED_CONSTRAIN_AFTER_CENTERED,
    UnknownToolError,
    cad_tool_registry,
    evaluate_look_loop,
    inspect_part,
    load_look_loop_fixture,
    shipped_look_loop_fixtures,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem


#: What the dock header says. The panel and the tests share this
#: string so a later "we added a planner" change is a red test.
OFFLINE_BANNER = (
    'Offline named tools. No live LLM. No exec. Sandbox Part.'
)

#: The tool the combo lands on. Inspect-only, so a first click cannot
#: surprise anyone with a mutation.
DEFAULT_TOOL = 'list_features'


def invented_constrain_after_centered() -> frozenset:
    """House-inventory names after centered that are not tools."""
    return INVENTED_CONSTRAIN_AFTER_CENTERED


@dataclass(frozen=True)
class NamedToolInfo:
    """One registry entry the combo can show."""

    name: str
    description: str
    mutates: bool

    def as_dict(self) -> dict:
        return {
            'name': self.name,
            'description': self.description,
            'mutates': self.mutates,
        }


@dataclass(frozen=True)
class FixtureInfo:
    """One shipped look-loop fixture the combo can show."""

    id: str
    task: str
    n_edits: int

    def as_dict(self) -> dict:
        return {
            'id': self.id,
            'task': self.task,
            'n_edits': self.n_edits,
        }


@dataclass(frozen=True)
class ToolInvokeResult:
    """One named-tool call, in-band. Never raised to the panel."""

    tool: str
    arguments: dict
    ok: bool
    error: Optional[str] = None
    output: Optional[dict] = None
    inspect: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        row = {
            'kind': 'named_tool',
            'tool': self.tool,
            'arguments': dict(self.arguments),
            'ok': self.ok,
            'inspect': dict(self.inspect),
        }
        if self.error is not None:
            row['error'] = self.error
        if self.output is not None:
            row['output'] = dict(self.output)
        return row


@dataclass(frozen=True)
class FixtureRunResult:
    """A look-loop replay the panel can print."""

    fixture_id: str
    task: str
    passed: bool
    score: Optional[dict] = None
    steps: tuple = ()
    inspect: dict = field(default_factory=dict)
    error: Optional[str] = None

    def as_dict(self) -> dict:
        row = {
            'kind': 'look_loop',
            'fixture_id': self.fixture_id,
            'task': self.task,
            'passed': self.passed,
            'inspect': dict(self.inspect),
        }
        if self.score is not None:
            row['score'] = dict(self.score)
        if self.steps:
            row['steps'] = [dict(s) for s in self.steps]
        if self.error is not None:
            row['error'] = self.error
        return row


def sandbox_part(*, name: str = 'jarvis_sandbox') -> Part:
    """Fresh millimetre Part. Not the viewport's, not the editor's."""
    return Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.steel(),
    )


def listed_named_tools(registry=None) -> tuple:
    """Sorted ``NamedToolInfo`` from the CAD registry. No file/git tools."""
    registry = cad_tool_registry() if registry is None else registry
    return tuple(
        NamedToolInfo(
            name=spec.name,
            description=spec.description,
            mutates=spec.mutates,
        )
        for spec in (registry.get(n) for n in registry.names())
    )


def listed_look_loop_fixtures() -> tuple:
    """Shipped fixtures, already sorted by id."""
    return tuple(
        FixtureInfo(id=f.id, task=f.task, n_edits=len(f.edits))
        for f in shipped_look_loop_fixtures()
    )


def parse_tool_arguments(raw) -> dict:
    """JSON object → dict. Empty / ``None`` is ``{}``.

    Raises
    ------
    ValueError
        The text is not a JSON object.
    TypeError
        ``raw`` is neither a dict, a string, nor ``None``.
    """
    if raw is None:
        return {}
    if isinstance(raw, dict):
        return dict(raw)
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return {}
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f'arguments are not JSON: {exc}') from exc
        if not isinstance(data, dict):
            raise ValueError('tool arguments must be a JSON object')
        return data
    raise TypeError(
        f'tool arguments must be a dict or JSON object, not '
        f'{type(raw).__name__}'
    )


def _exec_refused(name: str) -> Optional[str]:
    """``exec`` is not a CAD tool. Refuse by name, before the registry."""
    if name == 'exec':
        return (
            'exec is not a named CAD tool. The JARVIS hook only runs '
            'registry tools.'
        )
    return None


def invoke_named_tool(name, arguments=None, *, part=None, registry=None):
    """Run one named tool against ``part`` (or a sandbox). In-band errors.

    Failed tools and unknown names return ``ok=False``. Nothing here
    calls ``exec``. The inspect snapshot is attached either way so the
    panel can show the state after a miss.
    """
    tool = '' if name is None else str(name)
    try:
        args = parse_tool_arguments(arguments)
    except (TypeError, ValueError) as exc:
        return ToolInvokeResult(
            tool=tool,
            arguments={},
            ok=False,
            error=f'{type(exc).__name__}: {exc}',
            inspect={},
        )
    refused = _exec_refused(tool)
    if refused is not None:
        return ToolInvokeResult(
            tool=tool,
            arguments=args,
            ok=False,
            error=refused,
            inspect={},
        )
    if not tool:
        return ToolInvokeResult(
            tool=tool,
            arguments=args,
            ok=False,
            error='No named tool selected.',
            inspect={},
        )
    target = sandbox_part() if part is None else part
    registry = cad_tool_registry() if registry is None else registry
    try:
        output = registry.execute(target, tool, args)
        payload = {'ok': True, 'output': output}
        error = None
    except (UnknownToolError, TypeError, ValueError) as exc:
        payload = {'ok': False}
        output = None
        error = f'{type(exc).__name__}: {exc}'
    except Exception as exc:
        # In-band, same wrap as look-loop: a bad CAD call is the result.
        payload = {'ok': False}
        output = None
        error = f'{type(exc).__name__}: {exc}'
    try:
        snapshot = inspect_part(target).as_dict()
    except Exception:
        snapshot = {}
    return ToolInvokeResult(
        tool=tool,
        arguments=args,
        ok=bool(payload.get('ok')),
        error=error,
        output=None if output is None else dict(output),
        inspect=snapshot,
    )


def run_look_loop_fixture(source, *, part=None, registry=None):
    """Replay and score a look-loop fixture. In-band load errors.

    Starts from ``part`` or a fresh sandbox. Does not plan. Does not
    call a provider.
    """
    try:
        fixture = load_look_loop_fixture(source)
    except (FileNotFoundError, ValueError, TypeError, json.JSONDecodeError) as exc:
        return FixtureRunResult(
            fixture_id='' if source is None else str(source),
            task='',
            passed=False,
            error=f'{type(exc).__name__}: {exc}',
        )
    target = sandbox_part() if part is None else part
    result, score = evaluate_look_loop(target, fixture, registry=registry)
    final = result.final_look
    inspect = {} if final is None else dict(final.inspect)
    return FixtureRunResult(
        fixture_id=fixture.id,
        task=fixture.task,
        passed=bool(score.passed),
        score=score.as_dict(),
        steps=tuple(s.as_dict() for s in result.steps),
        inspect=inspect,
    )


def format_result(result) -> str:
    """Pretty JSON for the result pane. ``as_dict`` key order is the contract."""
    return json.dumps(result.as_dict(), indent=2)
