"""
kenforma.collab._boundary
=========================
Phase C1.d — the export-control boundary.

One rule, in one function, called from both places a part can enter an
assembly: ``pull_part`` (before anything is written to disk) and
``Assembly.insert`` (before the part's source is executed). Two copies of
a boundary rule is one copy too many.

The rule
--------
From ``docs/phase-c1-collaboration-design.md``, "The rule":

===================== ============================ ==================
Part                  Assembly                     Behaviour
===================== ============================ ==================
UNCONTROLLED          any                          proceeds
ITAR / CLASSIFIED     same or higher               proceeds
ITAR / CLASSIFIED     UNCONTROLLED or undeclared   **refused**
===================== ============================ ==================

**No flag override** (Andrew's decision 1, 2026-09-06). The only way
through is the consuming assembly declaring its own classification in
its ``# Classification:`` header — a deliberate, reviewable, diffable
act by someone asserting they may hold the data. A flag lives in shell
history; a header lives in the repo.

What "the assembly's classification" means here
-----------------------------------------------
The assembly's **own declared** header, never its escalated
:attr:`~kenforma.assembly.Assembly.classification_level`. Those differ,
and the difference is the whole point: ``classification_level`` takes
the most restrictive of the assembly and everything already in it, so
gating on it would let the first controlled part through the boundary
unlock every one after it. The declaration has to come from the author.

Escalation is not replaced, it is what happens *after* this passes. An
ITAR assembly that inserts an ITAR part is still ITAR, and the STEP
export gate still reads that.
"""

from __future__ import annotations

from kenforma.collab._errors import ClassificationBoundaryError


def check_classification_boundary(
    part_classification,
    assembly_classification,
    *,
    part_description: str,
    assembly_description: str = 'the consuming assembly',
) -> None:
    """Refuse a controlled part entering an assembly not cleared for it.

    Parameters
    ----------
    part_classification : Classification
        What the part's own source declares. Detected from the file's
        header by the fail-closed reader, or read off a Part the runner
        built — never from the reporting reader, which fails open.
    assembly_classification : Classification or None
        What the consuming assembly *declares for itself*. ``None`` means
        no header, which is not a claim and is treated as UNCONTROLLED.
    part_description : str
        Names the part in the message: a pin's ``path from url@ref``, or
        a file path.
    assembly_description : str
        Names the assembly in the message.

    Raises
    ------
    ClassificationBoundaryError
        The part is controlled and the assembly does not declare itself
        at least as controlled.
    """
    from kenforma.runner import at_least_as_restrictive, Classification

    from kenforma.collab._cache import is_controlled

    if not is_controlled(part_classification):
        return
    if at_least_as_restrictive(assembly_classification, part_classification):
        return

    part_value = getattr(part_classification, 'value', part_classification)
    assembly_value = getattr(
        assembly_classification or Classification.UNCONTROLLED, 'value',
        assembly_classification,
    )
    declared = ('declares no classification'
                if assembly_classification is None
                else f'declares {assembly_value}')

    raise ClassificationBoundaryError(
        f'Refusing to bring {part_description} into '
        f'{assembly_description}: the part is {part_value}, and the '
        f'assembly {declared}.\n'
        f'There is no flag for this. The way through is for the '
        f'assembly to declare itself — put\n'
        f'    # Classification: {part_value}\n'
        f'in the assembly file\'s header comment, which is a reviewable '
        f'edit by someone asserting they may hold the data. A flag would '
        f'live in shell history; a header lives in the repo.'
    )
