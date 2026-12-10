"""
kenforma.ui.unbuilt
===================
Which features in a run the kernel will not build, said before export.

No Qt import: given a run, this returns names and a sentence, so the
decision is testable on the cloud tier and the window only has to show
what it is handed.

Why this exists
---------------
``kenforma/geometry/_propagation.py`` keeps
:data:`~kenforma.geometry._propagation.UNBUILT_FEATURE_KINDS` — the
kinds the evaluator has a branch for and no ``Part`` method builds:
``smooth_union`` (``union`` / ``difference`` / ``intersection``
now build). A part using one
runs, appears in the viewport, and looks finished. The first thing that
disagrees is **STEP export**, which raises.

That is the wrong moment to find out. A user who has modelled for an
hour meets a refusal at the point they are trying to hand the file to
someone else, and nothing before it hinted that the shape on screen was
not the shape the file would contain. So the run says it, once, in the
panel the run already writes to.

What it does not claim
----------------------
Not "this part is broken". The kinds are real, the syntax is accepted,
and the rest of the part builds — a notice, not an error, and the run
is still a success. The wording says what will refuse it and leaves the
user to decide whether they care, because for a work in progress they
often will not.

Suppressed features are left out. Suppression already excludes a
feature from the rebuild, so naming one here would report a problem the
user has explicitly parked.
"""

from __future__ import annotations

from typing import Iterable, List, Optional, Tuple

#: ``(feature name, kind)``, in the order the feature list has them.
Unbuilt = Tuple[str, str]


def _kinds() -> frozenset:
    """The kernel's own list, read at call time.

    Imported here rather than at module scope so this module stays
    importable without the geometry package, and so a kind added to
    that set is picked up without a second list to update — the same
    reason the set lives there and not here.
    """
    from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS

    return UNBUILT_FEATURE_KINDS


def unbuilt_in_part(part) -> List[Unbuilt]:
    """Every feature of ``part`` the kernel will not build.

    ``part`` is anything with a ``features`` sequence of nodes carrying
    ``name``, ``kind`` and ``suppressed`` — a ``Part``, or a stand-in.
    None, or a part without features, gives an empty list rather than
    an error: "nothing to report" is the common case and is not a
    failure to compute.
    """
    if part is None:
        return []
    kinds = _kinds()
    found: List[Unbuilt] = []
    for node in getattr(part, 'features', ()) or ():
        if getattr(node, 'suppressed', False):
            continue
        kind = getattr(node, 'kind', None)
        if kind in kinds:
            found.append((str(getattr(node, 'name', '') or kind), str(kind)))
    return found


def unbuilt_in_result(result) -> List[Unbuilt]:
    """The same, for whichever kind of run is on screen.

    A part run has one body. An assembly has instances, each with its
    own part, and the answer is about the file the user would export —
    so an assembly reports every instance's, with the instance named,
    because "loft" alone would not say which part to go and look at.

    An instance whose part appears twice is reported twice, on purpose:
    two instances of the same part are two places in the assembly, and
    a user reading the notice is trying to find them.
    """
    if result is None:
        return []

    assembly = getattr(result, 'assembly', None)
    if assembly is not None:
        found: List[Unbuilt] = []
        for instance in getattr(assembly, 'instances', ()) or ():
            label = str(getattr(instance, 'name', '') or '?')
            for name, kind in unbuilt_in_part(getattr(instance, 'part', None)):
                found.append((f'{label}.{name}', kind))
        return found

    return unbuilt_in_part(getattr(result, 'part', None))


def notice(entries: Iterable[Unbuilt], *, subject: str = 'part'
           ) -> Optional[str]:
    """The sentence to show, or None when there is nothing to say.

    None rather than an empty string so a caller cannot show a blank
    warning by forgetting to check — the panel takes a list of
    messages, and an empty one there is a warning with no text in it.

    Each feature is named with its kind in brackets. The name is what
    the user wrote and what the feature tree shows; the kind is what
    the refusal will be about, and a part with three mirrors is easier
    to act on when the notice says which is which.

    "Left out" is the evaluator's own behaviour rather than a guess:
    ``_propagation`` returns early for these kinds, so they build no
    geometry **and name no faces** — which is worth saying, because a
    missing face identifier is the other way a user meets this, and
    from the far end.
    """
    entries = list(entries)
    if not entries:
        return None
    named = ', '.join(f'{name} ({kind})' for name, kind in entries)
    return (
        f'This {subject} contains features kenforma cannot build: '
        f'{named}. They add no geometry and name no faces, and STEP '
        f'export will refuse the {subject} until they are removed or '
        f'suppressed.'
    )
