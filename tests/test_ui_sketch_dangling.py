"""
tests/test_ui_sketch_dangling.py
================================
Row 11 dangling detector. Pure. No Qt.
"""

from __future__ import annotations

import copy

import pytest

from kenforma.color import ColorRegistry
from kenforma.sketch import Sketch, SketchPlane
from kenforma.ui.sketch_dangling import dangling_relations
from kenforma.units import UnitSystem, mm


def _sketch():
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
    )


def test_sound_sketch_has_no_dangling():
    sk = _sketch()
    a = sk.point(0 * mm, 0 * mm, name='A')
    b = sk.point(10 * mm, 0 * mm, name='B')
    line = sk.line(a, b, name='L')
    sk.constrain(sk.length(line) == 10 * mm, sk.fixed_point(a))
    assert dangling_relations(sk) == ()


def test_foreign_entity_operand_is_dangling():
    """Kernel does not refuse a constrain() operand from another sketch."""
    host = _sketch()
    other = _sketch()
    foreign = other.point(0 * mm, 0 * mm, name='A')
    host.constrain(host.fixed_point(foreign))
    hits = dangling_relations(host)
    assert len(hits) == 1
    assert hits[0] is host.constraints[0]


def test_construction_wrapper_is_unwrapped():
    sk = _sketch()
    a = sk.point(0 * mm, 0 * mm, name='A')
    b = sk.point(10 * mm, 0 * mm, name='B')
    line = sk.line(a, b, name='L')
    wrapped = sk.construction(line, name='CL')
    sk.constrain(sk.horizontal(wrapped))
    assert dangling_relations(sk) == ()


def test_origin_is_not_dangling():
    sk = _sketch()
    b = sk.point(5 * mm, 0 * mm, name='B')
    sk.constrain(sk.coincident(sk.origin, b))
    assert dangling_relations(sk) == ()
    assert sk.origin in sk._points.values()
    with pytest.raises(ValueError, match='name fallback is refused'):
        sk.get_entity('origin')


def test_derived_operands_are_not_dangling():
    """F2: midpoint, concentric, on_curve, arc centre, and an axis."""
    from kenforma.units import degree

    sk = _sketch()
    a = sk.point(0 * mm, 0 * mm, name='A')
    b = sk.point(10 * mm, 0 * mm, name='B')
    line = sk.line(a, b, name='L')
    mid = sk.point(5 * mm, 0 * mm, name='M')
    axis = sk.construction(line, name='CL')
    left = sk.point(-4 * mm, 3 * mm, name='Left')
    right = sk.point(4 * mm, 3 * mm, name='Right')
    o1 = sk.point(0 * mm, 8 * mm, name='O1')
    o2 = sk.point(0 * mm, 8 * mm, name='O2')
    c1 = sk.circle(o1, 3 * mm, name='C1')
    c2 = sk.circle(o2, 4 * mm, name='C2')
    on = sk.point(3 * mm, 8 * mm, name='On')
    centre = sk.point(20 * mm, 0 * mm, name='Centre')
    arc = sk.arc(centre, 3 * mm, 0 * degree, 90 * degree, name='Arc')
    pin = sk.point(20 * mm, 0 * mm, name='Pin')
    sk.constrain(
        sk.midpoint(mid, line),
        sk.symmetric(left, right, about=axis),
        sk.horizontally_symmetric(left, right),
        sk.concentric(c1, c2),
        sk.on_curve(on, c1),
        sk.coincident(arc.center, pin),
        sk.coincident(c1.center, o1),
    )
    assert dangling_relations(sk) == ()


def test_unnamed_and_auto_named_operands_are_not_dangling():
    """F2: a sound sketch with omitted / empty names is never Dangling."""
    from kenforma.solver import entity_dof
    from kenforma.ui.sketch_dof import DofSession
    from kenforma.ui.sketch_status import report_chip_text

    sk = _sketch()
    a = sk.point(0 * mm, 0 * mm)
    b = sk.point(10 * mm, 0 * mm)
    line = sk.line(a, b)
    mid = sk.point(5 * mm, 0 * mm)
    sk.constrain(
        sk.length(line) == 10 * mm,
        sk.fixed_point(a),
        sk.midpoint(mid, line),
    )
    assert dangling_relations(sk) == ()
    a._name = ''
    line._name = ''
    assert dangling_relations(sk) == ()
    report = entity_dof(sk)
    text = report_chip_text(report, dangling=len(dangling_relations(sk)))
    assert text != 'Unsolvable'
    assert not (text or '').startswith('Dangling')
    session = DofSession(clock=lambda: 0.0)
    session.bind_sketch(sk)
    session.accept_report(report, session.generation)
    assert session.chip_text() != 'Dangling · 1'
    assert not session.chip_text().startswith('Dangling')


def _chip_text(sk):
    from kenforma.solver import entity_dof
    from kenforma.ui.sketch_dof import DofSession
    from kenforma.ui.sketch_status import report_chip_text

    report = entity_dof(sk)
    session = DofSession(clock=lambda: 0.0)
    session.bind_sketch(sk)
    session.accept_report(report, session.generation)
    text = session.chip_text()
    expected = report_chip_text(report, dangling=0)
    assert text == expected
    return text


def test_derived_arc_end_operands_are_not_dangling():
    """B1 / A1: default sk.arc ends are live when the arc is sitting."""
    from kenforma.units import degree

    sk = _sketch()
    o = sk.point(0 * mm, 0 * mm, name='O')
    arc = sk.arc(o, 10 * mm, 0 * degree, 90 * degree, name='A')
    p = sk.point(10 * mm, 0 * mm, name='P')
    q = sk.point(20 * mm, 0 * mm, name='Q')
    line = sk.line(p, q, name='L')
    r = sk.point(-10 * mm, 10 * mm, name='R')
    s = sk.point(0 * mm, 10 * mm, name='S')
    other = sk.line(r, s, name='M')
    sk.constrain(
        sk.coincident(arc.end, line.start),
        sk.coincident(arc.start, other.end),
        sk.coincident(line.end, arc.start),
        sk.coincident(arc.end, p),
    )
    assert dangling_relations(sk) == ()
    text = _chip_text(sk)
    assert not text.startswith('Dangling')
    assert text != 'Unsolvable'
    assert text.endswith(' DOF left') or text == 'Fully constrained'


def test_fillet_that_consumes_a_wall_is_not_dangling():
    """B2: 90° fillet with radius == wall length (gone['a'])."""
    sk = _sketch()
    a = sk.point(0 * mm, 0 * mm, name='A')
    b = sk.point(10 * mm, 0 * mm, name='B')
    c = sk.point(10 * mm, 20 * mm, name='C')
    wall = sk.line(a, b, name='wall')
    up = sk.line(b, c, name='up')
    sk.constrain(sk.length(wall) == 10 * mm, sk.horizontal(wall))
    sk.fillet(wall, up, 10.0 * mm)
    assert sk._lines.get('wall') is None
    assert dangling_relations(sk) == ()


def test_slot_from_two_fillets_is_not_dangling():
    """B2: rectangle, two fillets of radius half the short side."""
    sk = _sketch()
    a = sk.point(0 * mm, 0 * mm, name='A')
    b = sk.point(40 * mm, 0 * mm, name='B')
    c = sk.point(40 * mm, 20 * mm, name='C')
    d = sk.point(0 * mm, 20 * mm, name='D')
    bottom = sk.line(a, b, name='bottom')
    right = sk.line(b, c, name='right')
    top = sk.line(c, d, name='top')
    sk.line(d, a, name='left')
    sk.fillet(right, top, 10.0 * mm)
    sk.fillet(bottom, right, 10.0 * mm)
    assert sk._lines.get('right') is None
    assert dangling_relations(sk) == ()


def test_chamfer_that_consumes_a_wall_is_not_dangling():
    """B2: chamfer distance equals the consumed wall."""
    sk = _sketch()
    a = sk.point(0 * mm, 0 * mm, name='A')
    b = sk.point(40 * mm, 0 * mm, name='B')
    c = sk.point(40 * mm, 20 * mm, name='C')
    d = sk.point(0 * mm, 20 * mm, name='D')
    sk.line(a, b, name='bottom')
    right = sk.line(b, c, name='right')
    top = sk.line(c, d, name='top')
    sk.line(d, a, name='left')
    sk.constrain(sk.length(right) == 20 * mm, sk.vertical(right))
    sk.chamfer(right, top, 20.0 * mm)
    assert sk._lines.get('right') is None
    assert dangling_relations(sk) == ()


def test_ellipse_operands_are_not_dangling():
    """B3 / A1: ellipse sits in _ellipses, not get_entity()."""
    sk = _sketch()
    o = sk.point(0 * mm, 0 * mm, name='O')
    ellipse = sk.ellipse(o, 8 * mm, 4 * mm, name='E0')
    p = sk.point(8 * mm, 0 * mm, name='P')
    a = sk.point(-10 * mm, -4 * mm, name='A')
    b = sk.point(10 * mm, -4 * mm, name='B')
    line = sk.line(a, b, name='L')
    sk.constrain(sk.on_curve(p, ellipse), sk.tangent(line, ellipse))
    assert dangling_relations(sk) == ()
    text = _chip_text(sk)
    assert not text.startswith('Dangling')
    assert text != 'Unsolvable'
    assert text.endswith(' DOF left') or text == 'Fully constrained'


def test_derived_end_of_a_removed_arc_is_dangling():
    from kenforma.units import degree

    sk = _sketch()
    o = sk.point(0 * mm, 0 * mm, name='O')
    arc = sk.arc(o, 10 * mm, 0 * degree, 90 * degree, name='A')
    p = sk.point(10 * mm, 0 * mm, name='P')
    sk.constrain(sk.coincident(arc.end, p))
    assert dangling_relations(sk) == ()
    del sk._arcs[arc.name]
    sk._entities = [item for item in sk._entities if item is not arc]
    hits = dangling_relations(sk)
    assert len(hits) == 1
    assert hits[0] is sk.constraints[0]


def test_unregistered_line_without_virtual_sharps_is_dangling():
    sk = _sketch()
    a = sk.point(0 * mm, 0 * mm, name='A')
    b = sk.point(10 * mm, 0 * mm, name='B')
    line = sk.line(a, b, name='L')
    sk.constrain(sk.length(line) == 10 * mm, sk.horizontal(line))
    del sk._lines[line.name]
    sk._entities = [item for item in sk._entities if item is not line]
    assert getattr(line, '_extent_start', None) is None
    assert getattr(line, '_extent_end', None) is None
    hits = dangling_relations(sk)
    assert hits
    assert all(expr.lhs is line or expr.rhs is line for expr in hits)


def test_foreign_unnamed_operand_is_dangling():
    host = _sketch()
    other = _sketch()
    foreign = other.point(0 * mm, 0 * mm)
    foreign._name = ''
    host.constrain(host.fixed_point(foreign))
    hits = dangling_relations(host)
    assert len(hits) == 1
    assert hits[0] is host.constraints[0]


def test_copied_entity_operand_is_dangling():
    sk = _sketch()
    point = sk.point(0 * mm, 0 * mm, name='A')
    sk.constrain(sk.fixed_point(copy.copy(point)))
    hits = dangling_relations(sk)
    assert len(hits) == 1
    assert hits[0] is sk.constraints[0]
