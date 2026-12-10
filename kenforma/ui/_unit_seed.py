"""Millimetre dialog seeds shown in the document's metric unit.

#4406 UI MED: Vent, Snap Hook and Mounting Boss seeded their millimetre
numbers in a micrometre document, so a vent opened at 2 µm. A µm seed
is now the same physical size as the mm seed. cm and m documents had
the same bug (a 2 m vent); Andrew approved converting them too
(2026-11-25 17:24 CT, #4406 FU). Inch documents keep their seeds.
"""

from __future__ import annotations

from kenforma.ui.product_extrude_conditions import _canonical_length_name

_MM_PER_UNIT = {'um': 0.001, 'cm': 10.0, 'meter': 1000.0}


def mm_seed_text(mm_text: str, length_unit: str) -> str:
    """``mm_text`` (a millimetre seed) in µm, cm or m; other units keep it."""
    per = _MM_PER_UNIT.get(_canonical_length_name(length_unit))
    if per is None:
        return mm_text
    return f'{float(mm_text) / per:.6g}'


def mm_seed_texts(mm_texts, length_unit: str, *, counts=()) -> tuple:
    """Each millimetre seed in ``length_unit``; indexes in ``counts`` stay."""
    return tuple(
        text if index in counts else mm_seed_text(text, length_unit)
        for index, text in enumerate(mm_texts))
