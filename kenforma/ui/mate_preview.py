"""
kenforma.ui.mate_preview
========================
Solve the assembly with the picked mate in it, before anything is
written.

No Qt import. Andrew's answer for U1 item 1 was the slow honest one —
**solve the whole assembly, with a busy indicator** — rather than
solving the two instances alone, which is fast and occasionally wrong.
So a preview is a real run of a real candidate file, and the only
question this module answers is what to tell the user about it.

How the candidate is run
------------------------
``KenformaRunner.run_source(text, path)`` runs it, and **nothing is
written to disk at all** — not to ``path``, and not beside it.

This used to write a sibling of the original and run that, because
``run_source`` took its ``file_path`` for display only and executed a
system temp file, so an assembly's ``insert('mount_plate.kenforma')``
— resolved against the directory of the file being executed — could not
find its own parts. The sibling was named with a leading dot and the
process id, and a crash between write and unlink left one in the
author's git working tree. ``run_source`` honours the path now, so the
whole arrangement is gone.

:func:`leftover_previews` stays for one release, and only to clean up
after the version that wrote them. Nothing here creates one any more.

What "did it work" means
------------------------
Converging is not the whole answer. A mate can solve and still be wrong
for the assembly: it can pull a previously-converged model into a state
the solver cannot satisfy, and the user would see only "solved" while
three other mates quietly went slack. So the outcome compares against
the solve the file already had — the one F5 produced, which the UI is
holding anyway, so nothing is run twice.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from kenforma.ui.mate_controller import MateRequest
from kenforma.ui.mate_emit import apply_request
from kenforma.ui.picking import Refusal

#: Outcome statuses. The widget dispatches on these, never on message
#: text — same rule as the context menu's entry keys.
SOLVED      = 'solved'
UNCONVERGED = 'unconverged'
FAILED      = 'failed'
REFUSED     = 'refused'

#: How many mates the detail lists before it stops. A residual table
#: with forty rows is not a preview, it is a wall.
MAX_LISTED = 4


@dataclass(frozen=True)
class PreviewOutcome:
    """What the preview found, ready for the status bar and the pane.

    ``source`` is the candidate file — what gets written on accept, and
    empty on a refusal, so there is never a half-applied gesture to
    accept. ``result`` is the ``RunResult``, which the viewport can draw
    the solved position from.
    """

    status:    str
    message:   str
    detail:    str = ''
    source:    str = ''
    result:    object = None
    regressed: bool = False
    residuals: dict = field(default_factory=dict)

    @property
    def acceptable(self) -> bool:
        """True when there is something the user could sensibly write.

        An unconverged solve is still acceptable: the file is valid and
        the author may be mid-way through constraining the assembly.
        A refusal and a failed run are not.
        """
        return self.status in (SOLVED, UNCONVERGED) and bool(self.source)


def busy_message(request: MateRequest) -> str:
    """What the status bar says while the solve runs.

    Names the whole assembly, because that is what is being solved and
    the wait is otherwise unexplained.
    """
    return f'Solving the assembly with {request.name}…'


# ── Reading a solve ───────────────────────────────────────────────────────────

def _residuals_of(solve) -> dict:
    raw = getattr(solve, 'residuals', None)
    if not isinstance(raw, dict):
        return {}
    out = {}
    for name, value in raw.items():
        try:
            out[str(name)] = float(value)
        except (TypeError, ValueError):
            continue
    return out


def _worst(residuals: dict, exclude: str = '') -> list[tuple[str, float]]:
    items = [(n, v) for n, v in residuals.items() if n != exclude]
    return sorted(items, key=lambda kv: -abs(kv[1]))[:MAX_LISTED]


def slackened(before: dict, after: dict, *, factor: float = 10.0,
              floor: float = 1e-9) -> list[str]:
    """Mates whose residual grew by more than ``factor``, worst first.

    The floor keeps a mate that went from 1e-15 to 1e-13 — numerical
    noise on a mate that is satisfied either way — out of the list. What
    we are looking for is a mate that was holding and now is not.
    """
    worse = []
    for name, was in before.items():
        now = after.get(name)
        if now is None:
            continue
        if abs(now) > floor and abs(now) > factor * max(abs(was), floor):
            worse.append((name, abs(now)))
    return [n for n, _ in sorted(worse, key=lambda kv: -kv[1])]


def describe_solve(request: MateRequest, solve, before=None) -> PreviewOutcome:
    """Turn a ``MateSolveResult`` into something a person can read.

    ``before`` is the solve the file already had, or None for a file
    that had no mates to solve. Pure: no runner, no file, no Qt — which
    is what lets the interesting half of this module be tested on the
    cloud tier.
    """
    after = _residuals_of(solve)
    mine = after.get(request.name)
    converged = bool(getattr(solve, 'converged', False))

    was = _residuals_of(before) if before is not None else {}
    slack = slackened(was, after)
    was_converged = bool(getattr(before, 'converged', False)) if before else False
    regressed = bool(slack) or (was_converged and not converged)

    lines = []
    if mine is not None:
        lines.append(f'{request.name}: residual {abs(mine):.2e}')
    for name, value in _worst(after, exclude=request.name):
        lines.append(f'{name}: residual {abs(value):.2e}')
    if slack:
        lines.append('Slackened by this mate: ' + ', '.join(slack[:MAX_LISTED]))

    if converged:
        message = f'{request.name} solves'
        if regressed:
            message += (f' — but {len(slack)} other mate'
                        f'{"s" if len(slack) != 1 else ""} no longer hold'
                        f'{"" if len(slack) != 1 else "s"}')
        status = SOLVED
    else:
        rms = getattr(solve, 'residual', None)
        tail = f' (RMS {float(rms):.2e})' if isinstance(rms, (int, float)) else ''
        message = f'The assembly does not solve with {request.name}{tail}'
        if was_converged:
            message += ' — it did before'
        status = UNCONVERGED

    return PreviewOutcome(status=status, message=message,
                          detail='\n'.join(lines), regressed=regressed,
                          residuals=after)


# ── Running the candidate ─────────────────────────────────────────────────────

def preview(source: str, request: MateRequest, path, runner,
            before=None) -> PreviewOutcome:
    """Write the mate into ``source``, run it, and report what happened.

    ``path`` is the real file the source came from; the candidate is run
    *as* that path, so its relative inserts resolve exactly as a real
    run's would. ``runner`` is a ``KenformaRunner``; it is passed in
    rather than built here so a test can hand over a fake and this stays
    runnable without OpenCASCADE.

    Nothing is written to disk, on any outcome — not ``path``, and
    nothing beside it.
    """
    edit = apply_request(source, request)
    if isinstance(edit, Refusal):
        return PreviewOutcome(status=REFUSED, message=edit.message,
                              detail=edit.fix)

    try:
        result = runner.run_source(edit.text, str(path))
    except Exception as exc:                      # pragma: no cover - defensive
        return PreviewOutcome(status=FAILED,
                              message=f'The preview run failed: {exc}',
                              detail='')

    if not getattr(result, 'success', False):
        errors = list(getattr(result, 'errors', None) or [])
        return PreviewOutcome(
            status=FAILED,
            message=f'The file does not run with {request.name} in it.',
            detail='\n'.join(str(e) for e in errors[:MAX_LISTED]),
            result=result)

    solve = getattr(result, 'assembly_solve_result', None)
    if solve is None:
        return PreviewOutcome(
            status=SOLVED,
            message=f'{request.name} written; the assembly has no solve to '
                    f'report.',
            source=edit.text, result=result)

    outcome = describe_solve(request, solve, before)
    return PreviewOutcome(status=outcome.status, message=outcome.message,
                          detail=outcome.detail, source=edit.text,
                          result=result, regressed=outcome.regressed,
                          residuals=outcome.residuals)


def leftover_previews(path) -> list[Path]:
    """Preview files beside ``path`` that a killed process left behind.

    The UI sweeps these on load. **Nothing writes one any more** — the
    preview runs from memory since ``run_source`` began honouring its
    path — so this exists only to clean up after the version that did,
    and comes out one release from now. A stray
    ``.bolt_stack.preview.4212.kenforma`` in the author's git working
    tree is exactly the kind of thing that gets committed by accident,
    and an upgrade should not leave one behind.
    """
    original = Path(path)
    try:
        return sorted(original.parent.glob(
            f'.{original.stem}.preview.*{original.suffix}'))
    except OSError:                               # pragma: no cover - defensive
        return []
