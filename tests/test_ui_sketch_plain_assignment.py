"""#3545: sketch constraints do not crash on a plain assignment.

A width such as ``w = 2 * inch`` is an ``ast.BinOp``, not an
``ast.Call``. Overlay writers that walk the sitting sketch used to
read ``call.keywords`` and raise. No Qt, no OCC, no public API change.
"""

from __future__ import annotations

import ast

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import (
    _kw_name, apply_constraint, overlay_lines,
)
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.sketch_mirror import _ast_bound_names
from kenforma.ui.sketch_on_plane import place_on_standard


PLAIN = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    w = 2 * inch
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(w, 0.0 * inch, name='B')
    C = sk.point(w, 0.5 * inch, name='C')
    L = sk.line(A, B)
    M = sk.line(B, C)
    return sk
'''

CONSTANTS = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    p = (1, 2)
    k = inch
    n: int = 3
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(1.0 * inch, 0.0 * inch, name='B')
    L = sk.line(A, B)
    return sk
'''


def _xy():
    return place_on_standard('xy')


def _sitting_fn(source: str):
    tree = ast.parse(source)
    return next(node for node in tree.body if isinstance(node, ast.FunctionDef))


def _line(source: str, name: str):
    got = overlay_lines(source, _xy())
    assert isinstance(got, list), got
    return next(item for item in got if item.name == name)


def test_kw_name_returns_empty_for_non_call():
    assert _kw_name(ast.parse('2*inch').body[0].value, 'name') == ''


def test_horizontal_with_plain_assignment_writes_constraint():
    line = _line(PLAIN, 'L')
    got = apply_constraint(PLAIN, _xy(), 'horizontal', [line])
    assert isinstance(got, SourceEdit), got
    assert 'sk.constrain(sk.horizontal(L))' in got.text
    assert got.summary == 'Marked L horizontal on XY.'


def test_equal_with_plain_assignment_writes_constraint():
    first, second = _line(PLAIN, 'L'), _line(PLAIN, 'M')
    got = apply_constraint(PLAIN, _xy(), 'equal', [first, second])
    assert isinstance(got, SourceEdit), got
    assert 'sk.constrain(sk.equal(L, M))' in got.text
    assert got.summary == 'Marked L and M equal on XY.'


def test_mirror_bound_names_skip_plain_assignment():
    names = _ast_bound_names(_sitting_fn(PLAIN))
    assert {'A', 'B', 'C', 'L', 'M'} <= names


def test_constant_tuple_and_attribute_assignments_do_not_crash():
    line = _line(CONSTANTS, 'L')
    got = apply_constraint(CONSTANTS, _xy(), 'horizontal', [line])
    assert isinstance(got, SourceEdit), got
    assert not isinstance(got, Refusal)
    assert 'sk.constrain(sk.horizontal(L))' in got.text
    assert got.summary == 'Marked L horizontal on XY.'
