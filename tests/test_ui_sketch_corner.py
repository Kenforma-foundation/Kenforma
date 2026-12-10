"""Sketch Fillet / Chamfer writer and the command-first pick session. No Qt."""

from __future__ import annotations

import math

import pytest

from kenforma.runner import KenformaRunner
from kenforma.solver import ConstraintSystemStatus
from kenforma.ui.context_menu import TIP_SKETCH_CHAMFER, TIP_SKETCH_FILLET
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import (
    OverlayCircle, OverlayLine, OverlayPoint, overlay_entities,
)
from kenforma.ui.sketch_corner import (
    DEFAULT_FILLET_M, CornerPlan, CornerSession, commit_corner,
    file_length_unit, preview_d1_anchor, preview_d2_anchor, preview_parts,
    preview_polylines, prompt_for, resolve_corner,
)
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.units import execute_kenforma_source

RECT = '''\
from kenforma.units import mm
from kenforma.part import Part
part = Part(name='plate')
@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(40.0 * mm, 20.0 * mm, name='C')
    D = sk.point(0.0 * mm, 20.0 * mm, name='D')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(B, C, name='L2')
    L3 = sk.line(C, D, name='L3')
    L4 = sk.line(D, A, name='L4')
    return sk
'''
_LINES = (
    "L1 = sk.line(A, B, name='L1')\n    L2 = sk.line(B, C, name='L2')\n"
    "    L3 = sk.line(C, D, name='L3')\n    L4 = sk.line(D, A, name='L4')")
BARE = RECT.replace(_LINES, "sk.line(A, B)\n    sk.line(B, C)")
BARE4 = RECT.replace(
    _LINES,
    "sk.line(A, B)\n    sk.line(B, C)\n    sk.line(C, D)\n    sk.line(D, A)")
HV = RECT.replace(
    '    return sk',
    '    sk.constrain(sk.horizontal(L1), sk.horizontal(L3), '
    'sk.vertical(L2), sk.vertical(L4))\n    return sk')
ISSUE_3143 = RECT.replace(_LINES, "sk.line(A, B)\n    sk.line(B, C)")

def _xy():
    return place_on_standard('xy')
def _named(cls, name, source=RECT):
    found = overlay_entities(source, _xy())
    assert not isinstance(found, Refusal), found
    return next(item for item in found if isinstance(item, cls) and item.name == name)
def _solved(source):
    result = KenformaRunner()._check_sketch(
        execute_kenforma_source(source)['profile']())
    assert result.errors == []
    assert result.system_status is not ConstraintSystemStatus.OVERCONSTRAINED
    return result

def test_resolve_two_lines_or_a_corner_point():
    l1, l2 = _named(OverlayLine, 'L1'), _named(OverlayLine, 'L2')
    assert resolve_corner((l1, l2)) == (l1, l2)
    got = resolve_corner((_named(OverlayPoint, 'B'),), overlay_entities(RECT, _xy()))
    assert {item.name for item in got} == {'L1', 'L2'}
    assert isinstance(resolve_corner((l1, _named(OverlayLine, 'L3'))), Refusal)


def test_prompt_for_fillet_and_chamfer():
    assert prompt_for('fillet') == (
        'Sketch Fillet: click a vertex, or two lines that meet. Esc cancels.')
    assert prompt_for('fillet', 1) == (
        'Sketch Fillet: click the second line. Esc cancels.')
    assert prompt_for('chamfer') == (
        'Sketch Chamfer: click a vertex, or two lines that meet. Esc cancels.')
    assert prompt_for('chamfer', 1) == (
        'Sketch Chamfer: click the second line. Esc cancels.')


def test_corner_session_vertex_is_ready():
    pool = overlay_entities(RECT, _xy())
    assert not isinstance(pool, Refusal), pool
    vertex = _named(OverlayPoint, 'B')
    session = CornerSession('fillet')
    assert session.ready is False
    assert session.wanted_types() == (OverlayPoint, OverlayLine)
    got = session.pick(vertex, pool)
    assert got is vertex
    assert session.ready is True
    assert session.picks == (vertex,)
    assert session.pending is False


def test_corner_session_two_meeting_lines_are_ready():
    l1, l2 = _named(OverlayLine, 'L1'), _named(OverlayLine, 'L2')
    session = CornerSession('chamfer')
    assert session.pick(l1) is l1
    assert session.ready is False
    assert session.pending is True
    assert session.wanted_types() == (OverlayLine,)
    assert 'second line' in prompt_for(session.kind, len(session.picks))
    assert session.pick(l2) is l2
    assert session.ready is True
    assert session.picks == (l1, l2)


def test_corner_session_two_lines_that_do_not_meet_stay_armed():
    l1, l3 = _named(OverlayLine, 'L1'), _named(OverlayLine, 'L3')
    session = CornerSession('fillet')
    session.pick(l1)
    got = session.pick(l3)
    assert isinstance(got, Refusal)
    assert 'do not meet' in str(got)
    assert session.ready is False
    assert session.pending is True
    assert session.picks == (l1,)


def test_corner_session_esc_drops_a_pending_line():
    session = CornerSession('fillet')
    assert session.cancel() is False
    session.pick(_named(OverlayLine, 'L1'))
    assert session.cancel() is True
    assert session.picks == ()
    assert session.ready is False


def test_corner_session_refuses_a_non_corner_and_a_repeat():
    pool = overlay_entities(RECT, _xy())
    assert not isinstance(pool, Refusal), pool
    session = CornerSession('fillet')
    lonely = OverlayPoint(name='Z', uv=(1.0, 1.0))
    assert isinstance(session.pick(lonely, pool), Refusal)
    assert session.picks == ()
    l1 = _named(OverlayLine, 'L1')
    session.pick(l1)
    again = session.pick(l1)
    assert isinstance(again, Refusal)
    assert 'already selected' in str(again)
    assert session.picks == (l1,)
    circle = OverlayCircle(name='C1', center_name='O')
    assert isinstance(session.pick(circle, pool), Refusal)
    assert session.picks == (l1,)
    with pytest.raises(ValueError):
        CornerSession('nope')


def test_preview_fillet_and_chamfer():
    l1, l2 = _named(OverlayLine, 'L1'), _named(OverlayLine, 'L2')
    fillet = preview_polylines(l1, l2, CornerPlan(kind='fillet', distance_m=0.005))
    chamfer = preview_polylines(l1, l2, CornerPlan(kind='chamfer', distance_m=0.003))
    assert not isinstance(fillet, Refusal) and any(len(c) > 2 for c in fillet)
    assert not isinstance(chamfer, Refusal) and any(len(c) == 2 for c in chamfer)
    assert isinstance(
        preview_polylines(l1, l2, CornerPlan(kind='fillet', distance_m=0.0)), Refusal)


def _near_uv(left, right, tol=1e-9):
    return math.hypot(left[0] - right[0], left[1] - right[1]) <= tol


def test_preview_parts_cuts_d1_and_flip_emit():
    l1, l2 = _named(OverlayLine, 'L1'), _named(OverlayLine, 'L2')
    equal = CornerPlan(kind='chamfer', distance_m=0.003)
    parts = preview_parts(l1, l2, equal)
    assert not isinstance(parts, Refusal), parts
    kept, cuts, d1, d2 = parts
    assert d1 is None and d2 is None
    assert len(cuts) == 2
    vertex = (0.040, 0.0)
    for span in cuts:
        assert _near_uv(span[0], vertex)
        assert any(
            _near_uv(span[1], chain[0]) or _near_uv(span[1], chain[-1])
            for chain in kept)
    oversize = preview_parts(l1, l2, CornerPlan(kind='fillet', distance_m=0.0))
    assert isinstance(oversize, Refusal)
    assert oversize == preview_polylines(
        l1, l2, CornerPlan(kind='fillet', distance_m=0.0))
    assert preview_d1_anchor(l1, l2, CornerPlan(kind='fillet', distance_m=0.005)) is None
    assert preview_d1_anchor(l1, l2, equal) is None
    two = CornerPlan(kind='chamfer', distance_m=0.003, distance2_m=0.004)
    d1_a = preview_d1_anchor(l1, l2, two)
    d2_a = preview_d2_anchor(l1, l2, two)
    assert d1_a is not None and abs(d1_a[1] - 0.0) < 1e-9
    assert d2_a is not None and abs(d2_a[0] - 0.040) < 1e-9
    flipped_two = CornerPlan(
        kind='chamfer', distance_m=0.003, distance2_m=0.004, flip=True)
    d1_b = preview_d1_anchor(l1, l2, flipped_two)
    d2_b = preview_d2_anchor(l1, l2, flipped_two)
    assert d1_b is not None and abs(d1_b[0] - 0.040) < 1e-9
    assert d2_b is not None and abs(d2_b[1] - 0.0) < 1e-9
    _kept, _cuts, _d1, second = preview_parts(l1, l2, two)
    assert second is not None and second[1] == 'D2'
    angled = CornerPlan(kind='chamfer', distance_m=0.003, angle_rad=math.pi / 4)
    _kept, _cuts, _d1, angle_mark = preview_parts(l1, l2, angled)
    assert angle_mark is not None and angle_mark[1] == '∠'
    wall = preview_parts(l1, l2, CornerPlan(kind='chamfer', distance_m=0.025))
    assert str(wall) == (
        "Line 'L2' cannot take a 25 mm chamfer; the longest chamfer on 'L2' "
        "is 20 mm. Change the size or pick another corner.")
    generic = (
        'Chamfer angle must be at least 0.1° and less than 180°. '
        'Enter an angle in that open range.')
    for bad in (0.0, math.radians(0.0002), math.radians(0.001), math.pi, 2.0 * math.pi):
        refused = preview_parts(
            l1, l2, CornerPlan(kind='chamfer', distance_m=0.003, angle_rad=bad))
        assert str(refused) == generic
        assert str(refused) != str(wall)
    miss = preview_parts(
        l1, l2, CornerPlan(
            kind='chamfer', distance_m=0.003, angle_rad=math.pi / 2))
    assert str(miss) == (
        'At this corner the chamfer angle must be between 0.1° and 81.4°.')
    long = preview_parts(
        l1, l2, CornerPlan(
            kind='chamfer', distance_m=0.003, angle_rad=math.radians(85)))
    assert str(long) == (
        'At this corner the chamfer angle must be between 0.1° and 81.4°. '
        'Change the angle or Flip.')
    plain = commit_corner(RECT, _xy(), (l1, l2), equal)
    same = commit_corner(
        RECT, _xy(), (l1, l2), CornerPlan(kind='chamfer', distance_m=0.003, flip=False))
    assert not isinstance(plain, Refusal), plain
    assert plain.text == same.text
    assert 'sk.chamfer(L1, L2, 3.0 * mm)' in plain.text
    flipped = commit_corner(
        RECT, _xy(), (l1, l2),
        CornerPlan(kind='chamfer', distance_m=0.003, flip=True))
    assert not isinstance(flipped, Refusal), flipped
    assert 'sk.chamfer(L2, L1, 3.0 * mm)' in flipped.text
    assert 'sk.chamfer(L1, L2, 3.0 * mm)' not in flipped.text


def test_commit_writes_sk_fillet_and_chamfer():
    assert TIP_SKETCH_FILLET == 'Round the selected corner.'
    assert TIP_SKETCH_CHAMFER == 'Cut the selected corner.'
    l1, l2 = _named(OverlayLine, 'L1', HV), _named(OverlayLine, 'L2', HV)
    fillet = commit_corner(
        HV, _xy(), (l1, l2), CornerPlan(kind='fillet', distance_m=0.005))
    assert 'sk.fillet(L1, L2, 5.0 * mm)' in fillet.text
    assert fillet.summary == 'Fillet L1 / L2 radius 5.0 * mm.'
    assert execute_kenforma_source(fillet.text)['profile']()._arcs
    _solved(fillet.text)
    equal = commit_corner(
        HV, _xy(), (l1, l2), CornerPlan(kind='chamfer', distance_m=0.003))
    assert equal.summary == 'Chamfer L1 / L2 3.0 * mm.'
    _solved(equal.text)
    two = commit_corner(
        HV, _xy(), (l1, l2),
        CornerPlan(kind='chamfer', distance_m=0.003, distance2_m=0.004))
    assert two.summary == 'Chamfer L1 / L2 3.0 * mm × 4.0 * mm.'
    _solved(two.text)
    angled = commit_corner(
        HV, _xy(), (l1, l2),
        CornerPlan(kind='chamfer', distance_m=0.003, angle_rad=math.pi / 6))
    assert angled.summary == (
        'Chamfer L1 / L2 3.0 * mm at 29.999999999999996 * degree.')
    _solved(angled.text)
    assert file_length_unit(RECT) == 'mm'

def test_fillet_and_chamfer_each_bare_rectangle_corner():
    two = [item for item in overlay_entities(BARE, _xy())
           if isinstance(item, OverlayLine)]
    named = commit_corner(
        BARE, _xy(), tuple(two),
        CornerPlan(kind='fillet', distance_m=DEFAULT_FILLET_M))
    assert "L0 = sk.line(A, B, name='L0')" in named.text
    assert "L1 = sk.line(B, C, name='L1')" in named.text
    assert 'sk.fillet(L0, L1, 5.0 * mm)' in named.text
    lines = [item for item in overlay_entities(BARE4, _xy())
             if isinstance(item, OverlayLine)]
    assert len(lines) == 4
    for i in range(4):
        pair = (lines[i], lines[(i + 1) % 4])
        for kind in ('fillet', 'chamfer'):
            got = commit_corner(
                BARE4, _xy(), pair, CornerPlan(kind=kind, distance_m=0.003))
            assert not isinstance(got, Refusal), (i, kind, got)
            execute_kenforma_source(got.text)['profile']()


def _snap_line(source):
    from kenforma.ui.sketch_draw import SketchStroke
    from kenforma.ui.sketch_emit import SourceEdit
    from kenforma.ui.sketch_snap import apply_snapped_stroke
    got = apply_snapped_stroke(
        source, _xy(), SketchStroke('line', (0.010, 0.010), (0.030, 0.010)),
        None, None, link=True)
    assert isinstance(got, SourceEdit), got
    execute_kenforma_source(got.text)['profile']()
    return got


def test_snap_after_fillet_executes():
    l1, l2 = _named(OverlayLine, 'L1', HV), _named(OverlayLine, 'L2', HV)
    fillet = commit_corner(
        HV, _xy(), (l1, l2), CornerPlan(kind='fillet', distance_m=0.005))
    assert not isinstance(fillet, Refusal), fillet
    _snap_line(fillet.text)


def test_snap_after_chamfer_on_bare_rectangle_executes():
    lines = [item for item in overlay_entities(BARE4, _xy())
             if isinstance(item, OverlayLine)]
    chamfer = commit_corner(
        BARE4, _xy(), (lines[0], lines[1]),
        CornerPlan(kind='chamfer', distance_m=0.003))
    assert not isinstance(chamfer, Refusal), chamfer
    _snap_line(chamfer.text)


def test_construction_toggle_after_fillet_executes():
    from kenforma.ui.sketch_construction import toggle_construction
    from kenforma.ui.sketch_emit import SourceEdit
    l1, l2 = _named(OverlayLine, 'L1', HV), _named(OverlayLine, 'L2', HV)
    fillet = commit_corner(
        HV, _xy(), (l1, l2), CornerPlan(kind='fillet', distance_m=0.005))
    assert not isinstance(fillet, Refusal), fillet
    line = next(
        item for item in overlay_entities(fillet.text, _xy())
        if isinstance(item, OverlayLine) and item.name == 'L3')
    got = toggle_construction(fillet.text, _xy(), (line,))
    assert isinstance(got, SourceEdit), got
    execute_kenforma_source(got.text)['profile']()


DRIFTED = RECT.replace(
    _LINES,
    "L3 = sk.line(A, B)\n    L1 = sk.line(B, C)\n"
    "    L2 = sk.line(C, D)\n    L4 = sk.line(D, A)\n"
    "    sk.line(B, D)")


def _on_segment(pt, a, b, tol=1e-6):
    ax, ay = a
    bx, by = b
    px, py = pt
    abx, aby = bx - ax, by - ay
    apx, apy = px - ax, py - ay
    length = abx * abx + aby * aby
    if length <= 0.0:
        return False
    t = (apx * abx + apy * aby) / length
    if t < -tol or t > 1.0 + tol:
        return False
    return math.hypot(px - (ax + t * abx), py - (ay + t * aby)) <= tol


def test_fillet_on_a_drifted_file_names_the_right_wall():
    from kenforma.sketch._corner import SketchCornerError
    from kenforma.ui.sketch_constraint import _bind_entity_name, _sitting_function
    from kenforma.ui.sketch_emit import _parse, _part_name, reserved_sketch_names

    entities = overlay_entities(DRIFTED, _xy())
    assert not isinstance(entities, Refusal), entities
    corner = next(
        item for item in entities
        if isinstance(item, OverlayPoint) and item.name == 'A')
    pair = resolve_corner((corner,), entities)
    assert not isinstance(pair, Refusal), pair
    assert {item.name for item in pair} == {'L3', 'L4'}
    got = commit_corner(
        DRIFTED, _xy(), pair, CornerPlan(kind='fillet', distance_m=0.005))
    assert not isinstance(got, Refusal), got
    assert 'sk.fillet(L3, L4,' in got.text or 'sk.fillet(L4, L3,' in got.text
    result = KenformaRunner().run_source(got.text)
    assert result.errors == []
    _assert_not_overconstrained(got.text)
    sketch = execute_kenforma_source(got.text)['profile']()
    arc = next(iter(sketch._arcs.values()))
    pts = (
        (float(arc.start_point.x), float(arc.start_point.y)),
        (float(arc.end_point.x), float(arc.end_point.y)),
    )
    ab = ((0.0, 0.0), (0.040, 0.0))
    da = ((0.0, 0.020), (0.0, 0.0))
    assert any(_on_segment(pt, *ab) for pt in pts)
    assert any(_on_segment(pt, *da) for pt in pts)
    blown = got.text.replace('5.0 * mm', '30.0 * mm', 1)
    try:
        execute_kenforma_source(blown)['profile']()
    except SketchCornerError as exc:
        message = str(exc)
    else:
        raise AssertionError('expected a too-large fillet refusal')
    assert 'already exists' not in message
    assert "cannot take" in message
    assert "Line 'L4'" in message
    assert "Line 'L3'" not in message
    unbound = next(
        item for item in entities
        if isinstance(item, OverlayLine) and not item.write_name)
    tree = _parse(DRIFTED)
    func = _sitting_function(tree, _part_name(tree), _xy())
    used = reserved_sketch_names(DRIFTED, func)
    name, text, _func, _used = _bind_entity_name(DRIFTED, func, unbound, used)
    assert not isinstance(name, Refusal), name
    line = next(
        raw for raw in text.splitlines() if raw.strip().endswith('sk.line(B, D)'))
    assert line.strip() == f'{name} = sk.line(B, D)'
    execute_kenforma_source(text)['profile']()


def _assert_not_overconstrained(source):
    from kenforma.solver import (
        ConstraintSystemStatus, diagnose_sketch, redundant_constraints,
    )
    sketch = execute_kenforma_source(source)['profile']()
    assert diagnose_sketch(sketch) is not ConstraintSystemStatus.OVERCONSTRAINED
    assert redundant_constraints(sketch) == ()


def test_fillet_on_a_drifted_file_includes_the_bare_wall():
    from kenforma.ui.sketch_constraint import _sitting_function
    from kenforma.ui.sketch_emit import _auto_names_in, _parse, _part_name

    entities = overlay_entities(DRIFTED, _xy())
    assert not isinstance(entities, Refusal), entities
    named = next(
        item for item in entities
        if isinstance(item, OverlayLine) and item.name == 'L1')
    bare = next(
        item for item in entities
        if isinstance(item, OverlayLine) and not item.write_name)
    got = commit_corner(
        DRIFTED, _xy(), (named, bare), CornerPlan(kind='fillet', distance_m=0.005))
    assert not isinstance(got, Refusal), got
    tree = _parse(got.text)
    func = _sitting_function(tree, _part_name(tree), _xy())
    auto = _auto_names_in(func).get(bare.lineno, '')
    bound = next(
        raw.strip() for raw in got.text.splitlines()
        if 'sk.line(B, D' in raw)
    var = bound.split('=', 1)[0].strip()
    assert var == auto or bound.startswith(f'{auto} = ') or f"name='{auto}'" in bound
    result = KenformaRunner().run_source(got.text)
    assert result.errors == []
    _assert_not_overconstrained(got.text)
    sketch = execute_kenforma_source(got.text)['profile']()
    assert var in sketch._lines
    assert sketch._lines[var].name == var
    arc = next(iter(sketch._arcs.values()))
    pts = (
        (float(arc.start_point.x), float(arc.start_point.y)),
        (float(arc.end_point.x), float(arc.end_point.y)),
    )
    bc = ((0.040, 0.0), (0.040, 0.020))
    bd = ((0.040, 0.0), (0.0, 0.020))
    assert any(_on_segment(pt, *bc) for pt in pts)
    assert any(_on_segment(pt, *bd) for pt in pts)


def _corner_succeeds(source, selected, kind='fillet', distance_m=0.005):
    got = commit_corner(
        source, _xy(), selected, CornerPlan(kind=kind, distance_m=distance_m))
    assert not isinstance(got, Refusal), got
    assert 'already exists' not in got.text
    result = KenformaRunner().run_source(got.text)
    assert result.errors == []
    execute_kenforma_source(got.text)['profile']()
    return got


def test_fillet_on_a_wall_whose_variable_is_an_earlier_lines_kernel_name_does_not_collide():
    source = RECT.replace(
        _LINES,
        "L1 = sk.line(A, B)\n    L2 = sk.line(B, C)\n"
        "    L0 = sk.line(C, D)\n    L3 = sk.line(D, A)")
    entities = overlay_entities(source, _xy())
    assert not isinstance(entities, Refusal), entities
    corner = next(
        item for item in entities
        if isinstance(item, OverlayPoint) and item.name == 'D')
    pair = resolve_corner((corner,), entities)
    assert not isinstance(pair, Refusal), pair
    assert {item.name for item in pair} == {'L0', 'L3'}
    got = _corner_succeeds(source, pair)
    assert "L3 = sk.line(D, A, name='L3')" in got.text
    assert 'sk.fillet(L0, L3, 5.0 * mm)' in got.text


def test_fillet_on_a_bare_wall_after_an_earlier_fillet_does_not_collide():
    source = RECT.replace(
        "L3 = sk.line(C, D, name='L3')\n    L4 = sk.line(D, A, name='L4')\n"
        "    return sk",
        "sk.fillet(L1, L2, 5.0 * mm)\n    sk.line(C, D)\n"
        "    sk.line(D, A)\n    return sk")
    entities = overlay_entities(source, _xy())
    assert not isinstance(entities, Refusal), entities
    corner = next(
        item for item in entities
        if isinstance(item, OverlayPoint) and item.name == 'D')
    pair = resolve_corner((corner,), entities)
    assert not isinstance(pair, Refusal), pair
    assert {item.start_name + item.end_name for item in pair} == {'CD', 'DA'}
    got = _corner_succeeds(source, pair)
    assert '    L0 = sk.line(C, D)\n    L3 = sk.line(D, A)\n' in got.text
    assert 'sk.fillet(L0, L3, 5.0 * mm)' in got.text
    assert got.text.index('sk.fillet(L1, L2, 5.0 * mm)') < got.text.index(
        'L0 = sk.line(C, D)')


def test_chamfer_on_a_bare_wall_after_loop_drawn_lines_does_not_collide():
    source = '''\
from kenforma.units import mm
from kenforma.part import Part
part = Part(name='plate')
@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(40.0 * mm, 20.0 * mm, name='C')
    D = sk.point(0.0 * mm, 20.0 * mm, name='D')
    sk.line(A, B)
    sk.line(B, C)
    sk.line(C, D)
    extras = ((A, C), (B, D))
    for start, end in extras:
        sk.line(start, end)
    sk.line(D, A)
    return sk
'''
    entities = overlay_entities(source, _xy())
    assert not isinstance(entities, Refusal), entities
    corner = next(
        item for item in entities
        if isinstance(item, OverlayPoint) and item.name == 'D')
    pair = resolve_corner((corner,), entities)
    assert not isinstance(pair, Refusal), pair
    got = _corner_succeeds(source, pair, kind='chamfer', distance_m=0.003)
    assert "L2 = sk.line(C, D, name='L2')" in got.text
    assert 'L4 = sk.line(D, A)' in got.text
    assert 'sk.chamfer(L2, L4, 3.0 * mm)' in got.text


def test_bind_entity_name_does_not_invent_a_counter(monkeypatch):
    from kenforma.ui.sketch_constraint import _bind_entity_name, _sitting_function
    from kenforma.ui.sketch_emit import _parse, _part_name, reserved_sketch_names

    monkeypatch.setattr('kenforma.ui.sketch_emit._auto_names_in', lambda *_a, **_k: {})
    entities = overlay_entities(DRIFTED, _xy())
    unbound = next(
        item for item in entities
        if isinstance(item, OverlayLine) and not item.write_name)
    tree = _parse(DRIFTED)
    func = _sitting_function(tree, _part_name(tree), _xy())
    used = reserved_sketch_names(DRIFTED, func)
    name, _text, _func, _used = _bind_entity_name(DRIFTED, func, unbound, used)
    assert isinstance(name, Refusal)


def _meet(len_a_m, len_b_m, name_a='LA', name_b='LB'):
    return (
        OverlayLine(
            name=name_a, start_name='A', end_name='B',
            start_uv=(0.0, 0.0), end_uv=(float(len_a_m), 0.0)),
        OverlayLine(
            name=name_b, start_name='B', end_name='C',
            start_uv=(float(len_a_m), 0.0),
            end_uv=(float(len_a_m), float(len_b_m))),
    )


def test_oversize_request_echoes_typed_size():
    l1, l2 = _named(OverlayLine, 'L1'), _named(OverlayLine, 'L2')
    chamfer = preview_parts(
        l1, l2, CornerPlan(kind='chamfer', distance_m=0.0200001))
    assert str(chamfer) == (
        "Line 'L2' cannot take a 20.0001 mm chamfer; the longest chamfer on "
        "'L2' is 20 mm. Change the size or pick another corner.")
    fillet = preview_parts(
        l1, l2, CornerPlan(kind='fillet', distance_m=0.0200001))
    assert str(fillet) == (
        "Line 'L2' cannot take a 20.0001 mm fillet; the longest fillet on "
        "'L2' is 20 mm. Change the size or pick another corner.")
    mid = preview_parts(
        l1, l2, CornerPlan(kind='chamfer', distance_m=0.02005))
    assert str(mid) == (
        "Line 'L2' cannot take a 20.05 mm chamfer; the longest chamfer on "
        "'L2' is 20 mm. Change the size or pick another corner.")
    near, short = _meet(0.040, 0.0195)
    just_under = preview_parts(
        near, short, CornerPlan(kind='chamfer', distance_m=0.01999))
    assert str(just_under) == (
        "Line 'LB' cannot take a 19.99 mm chamfer; the longest chamfer on "
        "'LB' is 19.5 mm. Change the size or pick another corner.")


def test_too_large_limit_truncates_and_never_prints_zero():
    from kenforma.sketch._corner import SketchCornerError
    from kenforma.ui.sketch_corner import (
        _kernel_size_message, _pair_user_mm, _truncate_mm,
    )

    def _exc(requested_m, max_m, name="'L2'"):
        return SketchCornerError(
            f"Line {name} cannot take a 99 mm chamfer; "
            f"the longest chamfer on {name} is 1 mm.",
            'too_large', requested_m=requested_m, max_m=max_m)

    assert _kernel_size_message(_exc(0.0200001, 0.019987654)) == (
        "Line 'L2' cannot take a 20.0001 mm chamfer; "
        "the longest chamfer on 'L2' is 19.9876 mm.")
    named = _kernel_size_message(
        _exc(0.0200001, 0.020, name="'slot 5 mm'"))
    assert named == (
        "Line 'slot 5 mm' cannot take a 20.0001 mm chamfer; "
        "the longest chamfer on 'slot 5 mm' is 20 mm.")
    tiny, wall = _meet(0.040, 0.00004)
    got = preview_parts(
        tiny, wall, CornerPlan(kind='chamfer', distance_m=0.0001))
    assert str(got) == (
        "Line 'LB' cannot take a 0.1 mm chamfer; the longest chamfer on "
        "'LB' is 0.04 mm. Change the size or pick another corner.")
    assert _pair_user_mm(0.001, 5e-10) == (
        '1 mm', 'less than 0.000001 mm')
    assert _truncate_mm(20.0, 1) == '20'
    assert _truncate_mm(20.1, 1) == '20.1'
    assert _truncate_mm(20.09, 1) == '20'
    assert _pair_user_mm(0.021, 0.019999999999) == ('21 mm', '20 mm')


def test_epsilon_request_is_not_a_distinct_pair():
    l1, l2 = _named(OverlayLine, 'L1'), _named(OverlayLine, 'L2')
    for kind in ('chamfer', 'fillet'):
        got = preview_parts(
            l1, l2, CornerPlan(kind=kind, distance_m=0.0200000004))
        assert str(got) == (
            f"Line 'L2' cannot take a 20 mm {kind}; the longest {kind} on "
            f"'L2' is 20 mm. Change the size or pick another corner.")


def test_round_mm_in_text_fallback_is_nearest():
    from kenforma.ui.sketch_corner import _round_mm_in_text

    # Bare fallback has no metres, so both figures can land on 20 mm.
    kernel = (
        "Line 'L2' cannot take a 20.0001 mm chamfer; the longest chamfer on "
        "'L2' is 19.987654 mm.")
    assert _round_mm_in_text(kernel) == (
        "Line 'L2' cannot take a 20 mm chamfer; the longest chamfer on "
        "'L2' is 20 mm.")
    other = 'Offset 12.34567 mm from the wall.'
    assert _round_mm_in_text(other) == 'Offset 12.3 mm from the wall.'


def test_angle_mode_too_large_names_typed_or_derived_length(monkeypatch):
    from kenforma.ui import sketch_corner as sc
    from kenforma.sketch._corner import SketchCornerError

    l1, l2 = _named(OverlayLine, 'L1'), _named(OverlayLine, 'L2')
    none = preview_parts(
        l1, l2, CornerPlan(
            kind='chamfer', distance_m=0.0400001, angle_rad=math.pi / 4))
    assert str(none) == (
        "Line 'L1' cannot take a 40.0001 mm chamfer; the longest chamfer on "
        "'L1' is 40 mm. Change the size or pick another corner.")
    monkeypatch.setattr(sc, '_usable_angle_span_deg', lambda *a, **k: None)
    miss = preview_parts(
        l1, l2, CornerPlan(
            kind='chamfer', distance_m=0.003, angle_rad=math.pi / 2))
    assert str(miss) == (
        'That chamfer does not meet the second line. '
        'Change the size or pick another corner.')
    derived = preview_parts(
        l1, l2, CornerPlan(
            kind='chamfer', distance_m=0.003, angle_rad=math.radians(85)))
    assert str(derived) == (
        "Line 'L2' cannot take the 34.290157 mm this chamfer needs; "
        "the longest chamfer on 'L2' is 20 mm. "
        "Change the size or pick another corner.")

    def _bare(*_a, **_k):
        raise SketchCornerError(
            "Line 'L2' cannot take a 20.0001 mm chamfer; "
            "the longest chamfer on 'L2' is 19.987654 mm.",
            'too_large')

    monkeypatch.setattr(sc, '_apply', _bare)
    fallback = preview_parts(
        l1, l2, CornerPlan(kind='chamfer', distance_m=0.025))
    assert str(fallback) == (
        "Line 'L2' cannot take a 20 mm chamfer; the longest chamfer on "
        "'L2' is 20 mm. Change the size or pick another corner.")
