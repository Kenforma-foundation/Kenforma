"""Replace Entity writer: one call, refusals, kernel coords."""

from __future__ import annotations

from kenforma.solver import ConstraintSolver
from kenforma.ui.context_menu import (
    TIP_SKETCH_REPLACE, TIP_SKETCH_REPLACE_EMPTY, sketch_entity_entries,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import OverlayLine, overlay_entities
from kenforma.ui.sketch_entity_feedback import menu_label_snapshot
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.sketch_replace import (
    MSG_EMPTY, TIP_SKETCH_REPLACE as WRITER_TIP,
    TIP_SKETCH_REPLACE_EMPTY as WRITER_EMPTY,
    commit_replace, replace_targets,
)
from kenforma.units import execute_kenforma_source


HALF = (
    "from kenforma.units import mm\nfrom kenforma.part import Part\n\n"
    "part = Part(name='plate')\n\n@part.sketch(part.XY_plane)\n"
    "def profile(sk):\n"
    "    A = sk.point(0.0 * mm, 0.0 * mm, name='A')\n"
    "    B = sk.point(40.0 * mm, 0.0 * mm, name='B')\n"
    "    C = sk.point(40.0 * mm, 20.0 * mm, name='C')\n"
    "    D = sk.point(0.0 * mm, 20.0 * mm, name='D')\n"
    "    L1 = sk.line(A, B, name='L1')\n"
    "    L2 = sk.line(B, C, name='L2')\n"
    "    L3 = sk.line(C, D, name='L3')\n"
    "    L4 = sk.line(D, A, name='L4')\n"
    "    L5 = sk.line(A, B, name='L5')\n"
    "    sk.constrain(sk.length(L1) == 40.0 * mm)\n"
    "    return sk\n")


def _xy():
    return place_on_standard('xy')


def _named(source, name):
    found = overlay_entities(source, _xy())
    assert not isinstance(found, Refusal), found
    return next(i for i in found if isinstance(i, OverlayLine) and i.name == name)


def test_one_call():
    l1, l5 = _named(HALF, 'L1'), _named(HALF, 'L5')
    got = commit_replace(HALF, _xy(), l1, l5)
    assert not isinstance(got, Refusal), got
    assert 'sk.replace_entity(L1, L5)' in got.text
    assert got.text.count('sk.replace_entity(L1, L5)') == 1


def test_emitted_source_remaps_length():
    l1, l5 = _named(HALF, 'L1'), _named(HALF, 'L5')
    ns = execute_kenforma_source(commit_replace(HALF, _xy(), l1, l5).text)
    sk = ns['profile']()
    assert sk.get_entity('L1') is sk.get_entity('L5')
    assert sk.constraints[0].lhs is sk.get_entity('L5')
    result = ConstraintSolver().solve(sk)
    assert result.converged and result.errors == []


def test_one_entity_and_kind_mismatch_leave_source():
    l1 = _named(HALF, 'L1')
    assert isinstance(replace_targets((l1,), l1), Refusal)
    assert str(replace_targets((l1,), l1)) == MSG_EMPTY
    assert isinstance(commit_replace(HALF, _xy(), l1, l1), Refusal)
    assert HALF.count('replace_entity') == 0


def test_row_label_and_tip_pins():
    assert TIP_SKETCH_REPLACE_EMPTY == MSG_EMPTY == WRITER_EMPTY == (
        'Select the entity to replace, then the replacement.')
    assert TIP_SKETCH_REPLACE is WRITER_TIP
    assert TIP_SKETCH_REPLACE == (
        'Replace the first selected entity with the second. '
        'Relations and dimensions move to the replacement.')
    l1 = OverlayLine('L1', 'A', 'B', (0.0, 0.0), (0.04, 0.0))
    entries = sketch_entity_entries(entity=l1)
    labels = menu_label_snapshot(entries)
    assert labels[1] == 'Move Entities'
    modify = next(e for e in entries if getattr(e, 'title', None) == 'Modify')
    row = next(c for c in modify.entries if c.label == 'Replace Entity')
    assert row.glyph == 'sketch_replace'
    assert row.enabled is False
    assert row.tooltip == TIP_SKETCH_REPLACE_EMPTY
    other = OverlayLine('L5', 'A', 'B', (0.0, 0.0), (0.04, 0.0))
    ready = sketch_entity_entries(entity=l1, selected=(l1, other))
    modify = next(e for e in ready if getattr(e, 'title', None) == 'Modify')
    enabled = next(c for c in modify.entries if c.label == 'Replace Entity')
    assert enabled.enabled is True
    assert enabled.tooltip == TIP_SKETCH_REPLACE
