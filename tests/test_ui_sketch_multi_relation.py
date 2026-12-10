"""Multi-entity Add Relation: a star of N-1 constraints from preselection.

N-pick is preselection only. The click path stays ready at two.
No Qt, no OCC, no public API change. Decision 5: summaries are
exact literals.
"""

from __future__ import annotations

import ast

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import (
    KIND_COINCIDENT, KIND_COLLINEAR, KIND_CONCENTRIC, KIND_DISTANCE,
    KIND_EQUAL, KIND_HORIZONTAL, KIND_PARALLEL, KIND_PERPENDICULAR,
    KIND_VERTICAL,
    ConstraintSession, OverlayLine,
    _bind_entity_name, apply_constraint, overlay_entities, overlay_lines,
    take_for,
)
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.sketch_on_plane import place_on_standard


THREE_LINES = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    C = sk.point(0.0 * mm, 4.0 * mm, name='C')
    D = sk.point(10.0 * mm, 5.0 * mm, name='D')
    E = sk.point(0.0 * mm, 8.0 * mm, name='E')
    F = sk.point(10.0 * mm, 9.0 * mm, name='F')
    L0 = sk.line(A, B)
    L1 = sk.line(C, D)
    L2 = sk.line(E, F)
    return sk
'''

FOUR_LINES = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    C = sk.point(0.0 * mm, 4.0 * mm, name='C')
    D = sk.point(10.0 * mm, 5.0 * mm, name='D')
    E = sk.point(0.0 * mm, 8.0 * mm, name='E')
    F = sk.point(10.0 * mm, 9.0 * mm, name='F')
    G = sk.point(0.0 * mm, 12.0 * mm, name='G')
    H = sk.point(10.0 * mm, 13.0 * mm, name='H')
    L0 = sk.line(A, B)
    L1 = sk.line(C, D)
    L2 = sk.line(E, F)
    L3 = sk.line(G, H)
    return sk
'''

COLLINEAR_THREE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    C = sk.point(2.0 * mm, 3.0 * mm, name='C')
    D = sk.point(12.0 * mm, 4.0 * mm, name='D')
    E = sk.point(4.0 * mm, 6.0 * mm, name='E')
    F = sk.point(14.0 * mm, 7.0 * mm, name='F')
    L0 = sk.line(A, B)
    L1 = sk.line(C, D)
    L2 = sk.line(E, F)
    return sk
'''

COINCIDENT_THREE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(2.0 * mm, 3.0 * mm, name='A')
    B = sk.point(4.0 * mm, 5.0 * mm, name='B')
    return sk
'''

CONCENTRIC_THREE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * mm, 0.0 * mm, name='O')
    P = sk.point(8.0 * mm, 0.0 * mm, name='P')
    Q = sk.point(16.0 * mm, 0.0 * mm, name='Q')
    C0 = sk.circle(O, 2.0 * mm)
    C1 = sk.circle(P, 3.0 * mm)
    C2 = sk.circle(Q, 4.0 * mm)
    return sk
'''

EQUAL_THREE_CIRCLES = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    P = sk.point(2.0 * inch, 0.0 * inch, name='P')
    Q = sk.point(4.0 * inch, 0.0 * inch, name='Q')
    C1 = sk.circle(O, 0.5 * inch)
    C2 = sk.circle(P, 0.25 * inch)
    C3 = sk.circle(Q, 0.4 * inch)
    sk.constrain(
        sk.radius(C1) == 0.5 * inch,
        sk.radius(C2) == 0.25 * inch,
    )
    return sk
'''

ALL_RELATED = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    C = sk.point(0.0 * mm, 4.0 * mm, name='C')
    D = sk.point(10.0 * mm, 5.0 * mm, name='D')
    E = sk.point(0.0 * mm, 8.0 * mm, name='E')
    F = sk.point(10.0 * mm, 9.0 * mm, name='F')
    L0 = sk.line(A, B)
    L1 = sk.line(C, D)
    L2 = sk.line(E, F)
    sk.constrain(sk.parallel(L0, L1))
    sk.constrain(sk.parallel(L0, L2))
    return sk
'''

REVERSE_PAIR = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    C = sk.point(0.0 * mm, 4.0 * mm, name='C')
    D = sk.point(10.0 * mm, 5.0 * mm, name='D')
    E = sk.point(0.0 * mm, 8.0 * mm, name='E')
    F = sk.point(10.0 * mm, 9.0 * mm, name='F')
    L0 = sk.line(A, B)
    L1 = sk.line(C, D)
    L2 = sk.line(E, F)
    sk.constrain(sk.parallel(L1, L0))
    return sk
'''

EQUAL_SECOND_PAIR_WARN = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    P = sk.point(2.0 * inch, 0.0 * inch, name='P')
    Q = sk.point(4.0 * inch, 0.0 * inch, name='Q')
    C1 = sk.circle(O, 0.5 * inch)
    C2 = sk.circle(P, 0.5 * inch)
    C3 = sk.circle(Q, 0.25 * inch)
    sk.constrain(
        sk.radius(C1) == 0.5 * inch,
        sk.radius(C2) == 0.5 * inch,
        sk.radius(C3) == 0.25 * inch,
    )
    return sk
'''

EXISTING_PAIR = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    C = sk.point(0.0 * mm, 4.0 * mm, name='C')
    D = sk.point(10.0 * mm, 5.0 * mm, name='D')
    E = sk.point(0.0 * mm, 8.0 * mm, name='E')
    F = sk.point(10.0 * mm, 9.0 * mm, name='F')
    L0 = sk.line(A, B)
    L1 = sk.line(C, D)
    L2 = sk.line(E, F)
    sk.constrain(sk.parallel(L0, L1))
    return sk
'''

BIND_L1 = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    C = sk.point(0.0 * mm, 4.0 * mm, name='C')
    D = sk.point(10.0 * mm, 5.0 * mm, name='D')
    L1 = sk.line(A, B)
    sk.line(C, D)
    return sk
'''


def _xy():
    return place_on_standard('xy')


def _lines(source):
    got = overlay_lines(source, _xy())
    assert isinstance(got, list), got
    return got


def _named_lines(source, *names):
    by_name = {item.name: item for item in _lines(source)}
    return [by_name[name] for name in names]


def _circles(source):
    entities = overlay_entities(source, _xy())
    assert isinstance(entities, list), entities
    from kenforma.ui.sketch_constraint import OverlayCircle
    return [item for item in entities if isinstance(item, OverlayCircle)]


def _points(source):
    entities = overlay_entities(source, _xy())
    assert isinstance(entities, list), entities
    from kenforma.ui.sketch_constraint import OverlayPoint
    return [item for item in entities if isinstance(item, OverlayPoint)]


def _apply(source, kind, selected):
    got = apply_constraint(source, _xy(), kind, selected)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


def _sketch_from_source(source: str):
    from kenforma.units import execute_kenforma_source
    namespace = execute_kenforma_source(source)
    fn = namespace.get('sketch')
    if callable(fn) and getattr(fn, '_is_kenforma_sketch', False):
        built = fn()
        if built is not None:
            return built
    raise AssertionError('executed source built no sketch')


def _solve(source: str):
    from kenforma.solver import ConstraintSolver, SolveMethod, SolverConfig
    sketch = _sketch_from_source(source)
    return ConstraintSolver(SolverConfig(
        method=SolveMethod.LBFGS, tol=1e-6, max_iter=3000,
        verbose=False, sympy_simplify=True,
    )).solve(sketch)


def test_equal_three_lines_writes_two_relations():
    lines = _named_lines(THREE_LINES, 'L0', 'L1', 'L2')
    got = _apply(THREE_LINES, KIND_EQUAL, lines)
    assert 'sk.constrain(sk.equal(L0, L1))' in got.text
    assert 'sk.constrain(sk.equal(L0, L2))' in got.text
    assert got.text.count('sk.constrain(sk.equal(') == 2
    assert got.summary == 'Marked 3 lines equal to L0 on XY.'


def test_parallel_four_lines_writes_three_relations_one_undo_and_converges():
    lines = _named_lines(FOUR_LINES, 'L0', 'L1', 'L2', 'L3')
    got = _apply(FOUR_LINES, KIND_PARALLEL, lines)
    assert isinstance(got, SourceEdit)
    assert 'sk.constrain(sk.parallel(L0, L1))' in got.text
    assert 'sk.constrain(sk.parallel(L0, L2))' in got.text
    assert 'sk.constrain(sk.parallel(L0, L3))' in got.text
    assert got.text.count('sk.constrain(sk.parallel(') == 3
    block = got.text[got.text.index('sk.constrain(sk.parallel(L0, L1))'):
                     got.text.index('return sk')]
    assert block.count('sk.constrain(sk.parallel(') == 3
    result = _solve(got.text)
    assert result.converged, result.summary()
    assert got.summary == 'Marked 4 lines parallel to L0 on XY.'


def test_collinear_three():
    lines = _named_lines(COLLINEAR_THREE, 'L0', 'L1', 'L2')
    got = _apply(COLLINEAR_THREE, KIND_COLLINEAR, lines)
    assert 'sk.constrain(sk.collinear(L0, L1))' in got.text
    assert 'sk.constrain(sk.collinear(L0, L2))' in got.text
    assert got.summary == 'Marked 3 lines collinear to L0 on XY.'


def test_coincident_three_points_origin_swap_per_pair():
    from kenforma.ui.sketch_constraint import is_overlay_origin
    points = _points(COINCIDENT_THREE)
    origin = next(item for item in points if is_overlay_origin(item))
    a = next(item for item in points if getattr(item, 'name', '') == 'A')
    b = next(item for item in points if getattr(item, 'name', '') == 'B')
    got = _apply(COINCIDENT_THREE, KIND_COINCIDENT, (origin, a, b))
    assert 'sk.constrain(sk.coincident(A, sk.origin))' in got.text
    assert 'sk.constrain(sk.coincident(B, sk.origin))' in got.text
    assert 'sk.coincident(sk.origin, A)' not in got.text
    assert 'sk.coincident(sk.origin, B)' not in got.text
    assert got.summary == 'Marked 3 points coincident to sk.origin on XY.'


def test_concentric_three_circles():
    circles = _circles(CONCENTRIC_THREE)
    by_name = {item.name: item for item in circles}
    got = _apply(
        CONCENTRIC_THREE, KIND_CONCENTRIC,
        (by_name['C0'], by_name['C1'], by_name['C2']))
    assert 'sk.constrain(sk.concentric(C0, C1))' in got.text
    assert 'sk.constrain(sk.concentric(C0, C2))' in got.text
    assert got.summary == 'Marked 3 circles concentric to C0 on XY.'


def test_equal_three_circles_warns_on_radius_conflict():
    circles = _circles(EQUAL_THREE_CIRCLES)
    by_name = {item.name: item for item in circles}
    got = _apply(
        EQUAL_THREE_CIRCLES, KIND_EQUAL,
        (by_name['C1'], by_name['C2'], by_name['C3']))
    assert 'sk.constrain(sk.equal(C1, C2))' in got.text
    assert 'sk.constrain(sk.equal(C1, C3))' in got.text
    assert got.summary == (
        'Marked 3 circles equal to C1 on XY. '
        'Warning: radii differ (R 0.5 in vs R 0.25 in). The solve may not '
        'converge; delete the radius dimension on C2 (or C1). (and 1 more)')


def test_perpendicular_three_refuses_with_exact_message():
    lines = _named_lines(THREE_LINES, 'L0', 'L1', 'L2')
    taken = take_for(KIND_PERPENDICULAR, lines)
    assert isinstance(taken, Refusal)
    assert taken.message == 'Perpendicular takes exactly two lines.'
    got = apply_constraint(THREE_LINES, _xy(), KIND_PERPENDICULAR, lines)
    assert isinstance(got, Refusal)
    assert got.message == 'Perpendicular takes exactly two lines.'


def test_parallel_three_no_longer_drops_the_third():
    lines = _named_lines(THREE_LINES, 'L0', 'L1', 'L2')
    taken = take_for(KIND_PARALLEL, lines)
    assert taken == tuple(lines)
    got = _apply(THREE_LINES, KIND_PARALLEL, lines)
    assert 'sk.constrain(sk.parallel(L0, L1))' in got.text
    assert 'sk.constrain(sk.parallel(L0, L2))' in got.text
    assert got.summary == 'Marked 3 lines parallel to L0 on XY.'


def test_existing_pair_skipped():
    lines = _named_lines(EXISTING_PAIR, 'L0', 'L1', 'L2')
    got = _apply(EXISTING_PAIR, KIND_PARALLEL, lines)
    assert got.text.count('sk.constrain(sk.parallel(L0, L1))') == 1
    assert 'sk.constrain(sk.parallel(L0, L2))' in got.text
    assert got.summary == (
        'Marked 3 lines parallel to L0 on XY. Skipped 1 already related.')


def test_existing_pair_skipped_in_reverse_order():
    lines = _named_lines(REVERSE_PAIR, 'L0', 'L1', 'L2')
    got = _apply(REVERSE_PAIR, KIND_PARALLEL, lines)
    assert got.text.count('sk.constrain(sk.parallel(L1, L0))') == 1
    assert 'sk.constrain(sk.parallel(L0, L1))' not in got.text
    assert 'sk.constrain(sk.parallel(L0, L2))' in got.text
    assert got.summary == (
        'Marked 3 lines parallel to L0 on XY. Skipped 1 already related.')


def test_equal_radius_warning_uses_the_second_star_pair():
    circles = _circles(EQUAL_SECOND_PAIR_WARN)
    by_name = {item.name: item for item in circles}
    got = _apply(
        EQUAL_SECOND_PAIR_WARN, KIND_EQUAL,
        (by_name['C1'], by_name['C2'], by_name['C3']))
    assert 'sk.constrain(sk.equal(C1, C2))' in got.text
    assert 'sk.constrain(sk.equal(C1, C3))' in got.text
    assert got.summary == (
        'Marked 3 circles equal to C1 on XY. '
        'Warning: radii differ (R 0.5 in vs R 0.25 in). The solve may not '
        'converge; delete the radius dimension on C3 (or C1).')


def test_distance_three_points_refuses_with_exact_message():
    from kenforma.ui.sketch_constraint import is_overlay_origin
    points = _points(COINCIDENT_THREE)
    origin = next(item for item in points if is_overlay_origin(item))
    a = next(item for item in points if getattr(item, 'name', '') == 'A')
    b = next(item for item in points if getattr(item, 'name', '') == 'B')
    taken = take_for(KIND_DISTANCE, (origin, a, b))
    assert isinstance(taken, Refusal)
    assert taken.message == 'Distance takes exactly two points.'
    got = apply_constraint(
        COINCIDENT_THREE, _xy(), KIND_DISTANCE, (origin, a, b))
    assert isinstance(got, Refusal)
    assert got.message == 'Distance takes exactly two points.'


def test_all_star_pairs_already_related_is_refusal():
    lines = _named_lines(ALL_RELATED, 'L0', 'L1', 'L2')
    got = apply_constraint(ALL_RELATED, _xy(), KIND_PARALLEL, lines)
    assert isinstance(got, Refusal)
    assert got.message == 'Already related: nothing was changed.'
    assert 'sk.constrain' not in getattr(got, 'text', '')


def test_two_pick_already_related_is_refusal():
    lines = _named_lines(EXISTING_PAIR, 'L0', 'L1')
    got = apply_constraint(EXISTING_PAIR, _xy(), KIND_PARALLEL, lines)
    assert isinstance(got, Refusal)
    assert got.message == 'Already related: nothing was changed.'
    assert 'sk.constrain' not in getattr(got, 'text', '')


def test_horizontal_several_lines_writes_one_each():
    lines = _named_lines(THREE_LINES, 'L0', 'L1', 'L2')
    got = _apply(THREE_LINES, KIND_HORIZONTAL, lines)
    assert 'sk.constrain(sk.horizontal(L0))' in got.text
    assert 'sk.constrain(sk.horizontal(L1))' in got.text
    assert 'sk.constrain(sk.horizontal(L2))' in got.text
    assert got.text.count('sk.constrain(sk.horizontal(') == 3
    assert got.summary == 'Marked 3 lines horizontal on XY.'


def test_vertical_several_lines_writes_one_each():
    lines = _named_lines(THREE_LINES, 'L0', 'L1', 'L2')
    got = _apply(THREE_LINES, KIND_VERTICAL, lines)
    assert 'sk.constrain(sk.vertical(L0))' in got.text
    assert 'sk.constrain(sk.vertical(L1))' in got.text
    assert 'sk.constrain(sk.vertical(L2))' in got.text
    assert got.text.count('sk.constrain(sk.vertical(') == 3
    assert got.summary == 'Marked 3 lines vertical on XY.'


def test_parallel_mixed_selection_ignores_a_point():
    lines = _named_lines(THREE_LINES, 'L0', 'L1', 'L2')
    points = _points(THREE_LINES)
    a = next(item for item in points if getattr(item, 'name', '') == 'A')
    got = _apply(THREE_LINES, KIND_PARALLEL, (*lines, a))
    assert 'sk.constrain(sk.parallel(L0, L1))' in got.text
    assert 'sk.constrain(sk.parallel(L0, L2))' in got.text
    assert got.summary == (
        'Marked 3 lines parallel to L0 on XY. Ignored 1 point')


def test_two_pick_summary_unchanged():
    lines = _named_lines(THREE_LINES, 'L0', 'L1')
    got = _apply(THREE_LINES, KIND_PARALLEL, lines)
    assert 'sk.constrain(sk.parallel(L0, L1))' in got.text
    assert got.summary == 'Marked L0 and L1 parallel on XY.'


def test_session_ready_at_two_picks_unchanged():
    session = ConstraintSession(KIND_PARALLEL)
    a = OverlayLine('L0', 'A', 'B')
    b = OverlayLine('L1', 'C', 'D')
    assert session.ready is False
    session.pick(a)
    assert session.ready is False
    session.pick(b)
    assert session.ready
    assert session.picks == (a, b)


def test_bind_entity_name_never_reuses_existing_L1():
    tree = ast.parse(BIND_L1)
    func = next(node for node in tree.body if isinstance(node, ast.FunctionDef))
    bare = next(item for item in _lines(BIND_L1) if not item.name)
    name, text, _, _ = _bind_entity_name(BIND_L1, func, bare, set())
    assert name == 'L1_2'
    assert 'L1 = sk.line(A, B)' in text
    assert 'L1_2 = sk.line(C, D)' in text
    assert text.count('L1 = sk.line') == 1
