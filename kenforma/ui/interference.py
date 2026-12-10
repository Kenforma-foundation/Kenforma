"""
kenforma.ui.interference
========================
What the chrome says about ``Assembly.clashes()``.

No Qt import: given an assembly, this asks the kernel's pairwise
volume-overlap query and returns rows, a sentence, and the instance
names to mark. The dock and the assembly tree only render what they
are handed.

Why this exists
---------------
``clash(a, b)`` / ``Assembly.clashes()`` (#588) already decide whether
two placed solids occupy overlapping volume. Until this module the
answer lived on the Assembly object and nowhere a user looking at the
viewport could see it. Interference is an Assemble / Feel-like-CAD
finding, not a solver residual and not a run failure — so the chrome
lists the pairs the kernel already computed, and does not invent a
second test.

What this is not
----------------
* A boolean. The query does not fuse, cut, or common the solids.
* An AABB test. Two L-shapes can share a box without sharing material.
* Contact. Face-to-face mates sit at distance zero on purpose.
* A solver. Instance transforms are read, not written.

Honesty
-------
Missing pythonocc-core is :class:`ClashUnavailableError`. This module
does not guess from boxes: it names the missing kernel. A part run has
no pairs. Fewer than two classifiable instances is an empty report,
the same early exit ``find_clashes`` already takes. This synchronous
report runs the kernel's crossing probe unless the caller passes
``thin=False``. The background pool runs that same probe inside
``clash_placed_solids``, with the probe on.
"""

from __future__ import annotations

import inspect

from dataclasses import dataclass
from typing import Optional, Tuple

from kenforma.assembly.clash import ClashUnavailableError

#: One listed pair: ``(a, b, note)``. ``a`` / ``b`` are instance names
#: already sorted by the kernel. ``note`` is '' for a crossing overlap
#: and a short "nested" clause when the boundaries do not meet.
ClashRow = Tuple[str, str, str]


#: Panel header while a check is in flight and no full pass has landed.
#: The list on screen is not yet the answer for this document revision.
VERIFYING_TITLE = 'Interference'
VERIFYING_CAPTION = 'Checking interference\u2026'

#: Appended when an edit has invalidated the list and the next pass
#: has not started. A stale list is still the previous answer, marked
#: so it cannot be read as the current one.
STALE_CAPTION = 'stale'


@dataclass(frozen=True)
class UncheckedPair:
    """One pair the kernel did not finish.

    The rest of the report still stands. ``reason`` is a short clause
    (a timeout, a worker exit, an exception), not a traceback.
    """

    a: str
    b: str
    reason: str = ''


@dataclass(frozen=True)
class ClashReport:
    """What the chrome can say about one assembly.

    ``clashes`` is empty when the query ran and found nothing, *or*
    when there was nothing to ask. ``unavailable`` is a sentence when
    the kernel could not run — never an empty string, so a caller
    cannot show a blank warning by forgetting to check.

    ``revision`` is the document revision the pairs were computed
    for. ``partial`` is true while pair results are still arriving.
    A partial report is not a finished pass.
    """

    clashes: tuple = ()
    unavailable: Optional[str] = None
    revision: int = 0
    partial: bool = False
    unchecked: tuple = ()

    @property
    def has_pairs(self) -> bool:
        return bool(self.clashes)

    @property
    def checked(self) -> bool:
        """True when the kernel ran (and may have found nothing)."""
        return self.unavailable is None


def report_clashes(assembly, *, thin: bool = True) -> ClashReport:
    """Ask ``assembly.clashes()`` and package the answer for chrome.

    ``assembly`` is anything with ``instances`` and ``clashes`` — a
    real :class:`~kenforma.assembly.Assembly`, or a stand-in. None, or
    fewer than two instances that have a ``Part``, is an empty report
    and does not call the query: there is no pair to classify.

    ``NoBoundaryDistance`` from the in-process query is caught here
    and returned as an unavailable report. It does not propagate.
    When ``clashes`` accepts ``thin``, this passes ``thin`` (default
    ``True``) so the crossing probe runs. ``thin=False`` is the
    opt-out. A stand-in without that parameter is called with no
    keyword arguments.
    """
    if assembly is None:
        return ClashReport()

    instances = [
        inst for inst in getattr(assembly, 'instances', ()) or ()
        if getattr(inst, 'part', None) is not None
    ]
    if len(instances) < 2:
        return ClashReport()

    clashes_fn = getattr(assembly, 'clashes', None)
    if not callable(clashes_fn):
        return ClashReport()

    try:
        # Pass the probe flag when the kernel accepts it. A stand-in
        # ``clashes()`` with no such argument is called as written.
        kwargs = {}
        try:
            parameters = inspect.signature(clashes_fn).parameters
        except (TypeError, ValueError):
            parameters = {}
        if 'thin' in parameters:
            kwargs['thin'] = thin
        hits = tuple(clashes_fn(**kwargs) or ())
    except ClashUnavailableError as exc:
        return ClashReport(unavailable=_unavailable_sentence(exc))
    except Exception as exc:                       # noqa: BLE001
        # The run already succeeded. A clash-query failure must not
        # take the viewport down; name what happened.
        return ClashReport(
            unavailable=f'Interference check failed: {exc}')
    return ClashReport(clashes=hits)


def clash_rows(report: Optional[ClashReport]) -> list[ClashRow]:
    """The pairs the panel lists, in the kernel's order."""
    if report is None or not report.clashes:
        return []
    return [(_name(c, 'a'), _name(c, 'b'), pair_note(c))
            for c in report.clashes]


def pair_label(clash) -> str:
    """``bracket_1 ∩ plate_1`` — volume overlap, not a mate."""
    return f'{_name(clash, "a")} ∩ {_name(clash, "b")}'


def pair_note(clash) -> str:
    """How the pair overlaps, or '' when the boundaries meet or cross.

    ``distance_si`` is the B-rep boundary distance in metres: zero
    when the solids cross, positive when one is nested inside the
    other without touching. The chrome says "nested" for the second
    case and does not invent a volume.
    """
    distance = getattr(clash, 'distance_si', 0.0)
    try:
        distance = float(distance)
    except (TypeError, ValueError):
        return ''
    if distance <= 0.0:
        return ''
    mm = distance * 1000.0
    return f'nested · {mm:.3g} mm'


def clash_notice(report: Optional[ClashReport]) -> Optional[str]:
    """The sentence for the status bar, or None when there is nothing
    to say.

    None rather than an empty string so a caller cannot blank the
    status bar by forgetting to check. A clear assembly stays quiet:
    "Assembly solved" is still the right line. Missing OCC is a
    sentence — silent-clear would be a lie.
    """
    if report is None:
        return None
    if report.unavailable:
        return report.unavailable
    rows = clash_rows(report)
    if not rows:
        return None
    listed = '; '.join(_row_text(a, b, note) for a, b, note in rows)
    if len(rows) == 1:
        return f'Interference: {listed}'
    noun = 'pair' if len(rows) == 1 else 'pairs'
    return f'Interference: {len(rows)} {noun} — {listed}'


def header_clause(report: Optional[ClashReport]) -> str:
    """Suffix for an assembly header, or '' when the header should
    stay as it is.

    A clear check adds nothing. A finding adds the count. An
    unavailable check names the gap in six words so the header does
    not claim "no clashes".
    """
    if report is None:
        return ''
    if report.unavailable:
        return '  ·  clash check unavailable'
    n = len(report.clashes)
    if n == 0:
        return ''
    noun = 'clash' if n == 1 else 'clashes'
    return f'  ·  {n} {noun}'


def panel_title(report: Optional[ClashReport], *, has_assembly: bool = True
                ) -> str:
    """The dock header. Always a complete sentence-fragment.

    An instance with no part is unavailable on the pool path. The
    caption is that error. ``find_clashes`` skips the instance
    instead. Either way the header must not say "no volume overlap".
    """
    if not has_assembly or report is None:
        return 'Interference'
    if report.unavailable:
        return 'Interference  ·  unavailable'
    n = len(report.clashes)
    if n == 0 and tuple(getattr(report, 'unchecked', ()) or ()):
        return 'Interference  ·  unchecked'
    if n == 0:
        return 'Interference  ·  no volume overlap'
    noun = 'pair' if n == 1 else 'pairs'
    return f'Interference  ·  {n} {noun}'


def clashing_names(report: Optional[ClashReport]) -> frozenset:
    """Instance names that appear in at least one pair."""
    names: set[str] = set()
    for a, b, _note in clash_rows(report):
        names.add(a)
        names.add(b)
    return frozenset(names)


def partners(report: Optional[ClashReport], name: str) -> tuple:
    """The other name in every pair that includes ``name``."""
    found = []
    for a, b, _note in clash_rows(report):
        if a == name:
            found.append(b)
        elif b == name:
            found.append(a)
    return tuple(found)


def _name(clash, attr: str) -> str:
    value = getattr(clash, attr, None)
    if value is None:
        return '?'
    text = str(value)
    return text or '?'


def _row_text(a: str, b: str, note: str) -> str:
    label = f'{a} ∩ {b}'
    return f'{label} ({note})' if note else label


def unchecked_sentence(report: Optional[ClashReport]) -> Optional[str]:
    """``N pairs could not be checked``, or None when every pair finished."""
    if report is None:
        return None
    n = len(tuple(getattr(report, 'unchecked', ()) or ()))
    if n == 0:
        return None
    noun = 'pair' if n == 1 else 'pairs'
    return f'{n} {noun} could not be checked'


def _unavailable_sentence(exc: BaseException) -> str:
    """Name the missing kernel. Do not invent a box test."""
    text = str(exc).strip()
    if 'pythonocc' in text.lower() or 'occ' in text.lower():
        # The kernel's own message already names the install. Keep the
        # first line — chrome is one sentence, not a conda recipe.
        first = text.splitlines()[0].rstrip('.')
        return first + '.'
    return (
        'Interference check needs pythonocc-core. '
        'Volume overlap is not guessed from boxes.'
    )
