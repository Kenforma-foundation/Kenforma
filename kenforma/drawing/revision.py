"""
kenforma.drawing.revision
=========================
Revision letters and the history a drawing records — D6 item 5.

What Andrew settled, and what it rules out
------------------------------------------
Q3 in ``docs/phase-d6-outline.md`` §4: revision letters are **recorded,
never gating**. ``release()`` does not refuse to overwrite an
already-released revision, and there is no sign-off chain.

That is narrower than ``docs/drawings-architecture.md`` §"Draft vs
released modes", which describes released mode as enforcing the chain of
custody, with hash mismatches as hard errors, and bundles the revision
letter into the same paragraph. **Andrew's answer separates the two.**
The hard error on a stale drawing is a property of the *hash* check,
which stays and is the drawing-relevant filter's job
(``kenforma/drawing/relevance.py``). The *revision letter* is a record.
Nothing in this module raises because of what a letter is or is not
next to another one.

Where the history lives
-----------------------
**In the ``.kendraw``, declared like everything else on the sheet.**

    d.revise('A', 'Initial release', date=date(2026, 9, 7))
    d.revise('B', 'Hole pattern moved 2 mm aft')

The architecture doc proposed the other thing — ``release()`` writing a
structured comment block back into the source file, which the loader
would then respect. Three reasons this does not:

* It makes rendering **mutate the author's file**, which nothing else in
  the pipeline does and which Andrew did not ask for.
* Git already carries this. D4.1 autocommits the ``.kendraw`` on render
  with a greppable ``autodraw:`` subject, so the revision history of the
  file is a first-class thing already; a second history written *into*
  the file would be a copy that can disagree with it.
* Declared rows are diffable and reviewable. A generated block inside a
  source file is neither — it shows up in every diff as noise, and a
  reviewer cannot tell an edit from a regeneration.

The cost is that the author types the row. That is the same cost as
typing a dimension, and it is paid in the same place.

The letter rules are not the datum letter rules
-----------------------------------------------
Y14.5 excludes **I, O, Q** from datum letters because they read as 1 and
0; ``validate_datum_letter`` enforces that and is shared between
``DatumReference`` and ``NamedFace.as_datum``. Y14.35 excludes **I, O,
Q, S, X and Z** from revision letters.

Two standards, two sets, and the tempting move — reusing the datum
validator, which is right there and already tested — would silently
admit ``S``, ``X`` and ``Z``. So this module has its own, and says why
in the error message rather than pointing at the other one.

After ``Y`` (the twentieth legal letter, ``Z`` being excluded) revisions
double up: ``AA``, ``AB``, and so on.
"""

from __future__ import annotations

import string
from dataclasses import dataclass
from datetime import date as _date
from typing import Optional

#: Letters Y14.35 keeps out of revision level identification. ``I``,
#: ``O`` and ``Q`` for the same reason Y14.5 does; ``S``, ``X`` and
#: ``Z`` because they read as 5, a multiplication sign and 2.
RESERVED_REVISION_LETTERS: frozenset = frozenset('IOQSXZ')

#: The legal single letters, in order. Twenty of the twenty-six.
REVISION_LETTERS: tuple = tuple(
    c for c in string.ascii_uppercase if c not in RESERVED_REVISION_LETTERS)

#: What an unrevised original issue is marked with. Y14.35 uses a dash
#: rather than leaving the field blank, so that a sheet at its original
#: issue is distinguishable from one whose revision field was forgotten.
ORIGINAL_ISSUE: str = '-'


def validate_revision_letter(letter: str) -> str:
    """Return ``letter`` normalised, or raise ``ValueError``.

    Accepts :data:`ORIGINAL_ISSUE` and any run of legal letters, so
    ``AA`` past ``Y`` validates as readily as ``B``.
    """
    if not isinstance(letter, str):
        raise ValueError(
            f'Revision letter must be a string, got {type(letter).__name__}.')
    normalised = letter.strip().upper()
    if normalised == ORIGINAL_ISSUE:
        return normalised
    if not normalised or not normalised.isalpha():
        raise ValueError(
            f'Revision letter must be one or more letters, or '
            f'{ORIGINAL_ISSUE!r} for the original issue; got {letter!r}.')
    bad = sorted(set(normalised) & RESERVED_REVISION_LETTERS)
    if bad:
        raise ValueError(
            f'Revision letter {normalised!r} uses {", ".join(bad)}, which '
            f'Y14.35 excludes — I, O, Q, S, X and Z read as 1, 0, 0, 5, a '
            f'multiplication sign and 2. Note this is a longer list than '
            f'the Y14.5 datum letters, which only exclude I, O and Q.')
    return normalised


def next_revision_letter(previous: Optional[str] = None) -> str:
    """The letter that follows ``previous``, skipping the reserved ones.

    ``None`` or :data:`ORIGINAL_ISSUE` gives ``'A'``; ``'Y'`` gives
    ``'AA'``, because ``Z`` is not available to roll through.
    """
    if previous is None or previous.strip() == ORIGINAL_ISSUE:
        return REVISION_LETTERS[0]

    current = validate_revision_letter(previous)
    digits = [REVISION_LETTERS.index(c) for c in current]
    base = len(REVISION_LETTERS)

    index = 0
    for digit in digits:
        index = index * base + digit + 1     # bijective base-20
    index += 1

    out = ''
    while index > 0:
        index, remainder = divmod(index - 1, base)
        out = REVISION_LETTERS[remainder] + out
    return out


@dataclass(frozen=True)
class Revision:
    """One row of a drawing's revision history.

    Parameters
    ----------
    letter
        The revision level. Validated against Y14.35's letter rules.
    description
        What changed, in the author's words. Y14.35 wants this specific
        enough that a shop reading the block knows whether the part in
        their hands is affected.
    date
        When. Defaults to today at construction, which is what an author
        recording a revision as they make it wants.
    author
        Who approved it. Optional, and never checked against anything:
        Andrew's Q3 removed the sign-off chain, so this is a name in a
        column rather than a signature.
    """

    letter:      str
    description: str
    date:        _date = None
    author:      Optional[str] = None

    def __post_init__(self):
        object.__setattr__(self, 'letter',
                           validate_revision_letter(self.letter))
        if not str(self.description).strip():
            raise ValueError(
                f'Revision {self.letter!r} needs a description. A revision '
                f'row that does not say what changed is the one thing the '
                f'block exists to carry — Y14.35 wants it specific enough '
                f'that a shop can tell whether the part in their hands is '
                f'affected.')
        if self.date is None:
            object.__setattr__(self, 'date', _date.today())
        elif isinstance(self.date, str):
            object.__setattr__(self, 'date', _date.fromisoformat(self.date))
