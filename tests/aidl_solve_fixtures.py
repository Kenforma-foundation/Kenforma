"""Shared fixtures for the AIDL solve tests.

Helpers lifted out of ``tests/test_aidl_solve.py`` so each topic file
stays under the 1 MB tracked-file limit. This module is not collected:
its name does not match ``test_*.py``.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from kenforma.assembly import Assembly, PartInstance
from kenforma.color import ColorRegistry
from kenforma.drawing.document import Drawing, PartRef
from kenforma.drawing.sheet import Sheet
from kenforma.part import Material, Part
from kenforma.sketch import ConstraintExpr, Sketch, SketchPlane
from kenforma.solver import (
    ConstraintSolver,
    SolveResult,
    assembly_from_aidl,
    emit_aidl,
    parse_aidl,
    sketch_from_aidl,
    solve_aidl,
)
from kenforma.units import UnitSystem, degree, inch, mm


INCH_SI = 0.0254


def _sketch(length='inch'):
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem(length, 'degree'),
        registry=ColorRegistry(),
    )


def _length_off_target():
    """A at origin, B at 4 in; Horizontal + Length 5 in. B must move."""
    sk = _sketch()
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(4.0 * inch, 0.0 * inch, name='B')
    line = sk.line(a, b, name='L')
    sk.constrain(
        sk.fixed_point(a),
        sk.horizontal(line),
        sk.length(line) == 5.0 * inch,
    )
    return sk


def _coincident_off_target():
    """A fixed at origin; B starts at (4, 2) in. Coincident must pin B."""
    sk = _sketch()
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(4.0 * inch, 2.0 * inch, name='B')
    sk.constrain(sk.fixed_point(a), sk.coincident(a, b))
    return sk


def _midpoint_off_target():
    """A–B fixed 4 in span; M starts at (1, 2) in. Midpoint must pin M."""
    sk = _sketch()
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(4.0 * inch, 0.0 * inch, name='B')
    m = sk.point(1.0 * inch, 2.0 * inch, name='M')
    line = sk.line(a, b, name='L')
    sk.constrain(
        sk.fixed_point(a),
        sk.fixed_point(b),
        sk.midpoint(m, line),
    )
    return sk


def _equal_off_target():
    """L1 fixed at 4 in; L2 starts at 2 in. Equal must grow D.x."""
    sk = _sketch()
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(4.0 * inch, 0.0 * inch, name='B')
    c = sk.point(0.0 * inch, 2.0 * inch, name='C')
    d = sk.point(2.0 * inch, 2.0 * inch, name='D')
    l1 = sk.line(a, b, name='L1')
    l2 = sk.line(c, d, name='L2')
    sk.constrain(
        sk.fixed_point(a),
        sk.fixed_point(b),
        sk.fixed_point(c),
        sk.horizontal(l2),
        sk.equal(l1, l2),
    )
    return sk


def _distance_off_target():
    """A at origin, B at 2 in; Horizontal + Distance 5 in. B must move."""
    sk = _sketch()
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(2.0 * inch, 0.0 * inch, name='B')
    line = sk.line(a, b, name='L')
    sk.constrain(
        sk.fixed_point(a),
        sk.horizontal(line),
        sk.distance(a, b) == 5.0 * inch,
    )
    return sk


def _concentric_off_target():
    """C1 fixed at origin; C2 starts at (3, 2) in. Concentric must pin P."""
    sk = _sketch()
    o = sk.point(0.0 * inch, 0.0 * inch, name='O')
    p = sk.point(3.0 * inch, 2.0 * inch, name='P')
    c1 = sk.circle(o, 1.0 * inch, name='C1')
    c2 = sk.circle(p, 2.0 * inch, name='C2')
    sk.constrain(sk.fixed_point(o), sk.concentric(c1, c2))
    return sk


def _radius_off_target():
    """Circle starts at 1 in; radius 2 in. Spoke point P must move."""
    sk = _sketch()
    o = sk.point(0.0 * inch, 0.0 * inch, name='O')
    circle = sk.circle(o, 1.0 * inch, name='C')
    p = sk.point(1.0 * inch, 0.0 * inch, name='P')
    spoke = sk.line(o, p, name='L')
    sk.constrain(
        sk.fixed_point(o),
        sk.horizontal(spoke),
        sk.on_curve(p, circle),
        sk.radius(circle) == 2.0 * inch,
    )
    return sk


def _on_curve_off_target():
    """P starts at (2, 0) in; on_curve + Diameter must pin P onto C."""
    sk = _sketch()
    o = sk.point(0.0 * inch, 0.0 * inch, name='O')
    p = sk.point(2.0 * inch, 0.0 * inch, name='P')
    circle = sk.circle(o, 1.0 * inch, name='C')
    spoke = sk.line(o, p, name='L')
    sk.constrain(
        sk.fixed_point(o),
        sk.horizontal(spoke),
        sk.radius(circle) == 1.0 * inch,
        sk.on_curve(p, circle),
    )
    return sk


def _unary_angle_off_target():
    """B starts at 45° from +X; unary Angle asks 30°."""
    sk = _sketch()
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(3.0 * inch, 3.0 * inch, name='B')
    line = sk.line(a, b, name='L')
    sk.constrain(sk.fixed_point(a), sk.angle(line) == 30.0 * degree)
    return sk


def _two_line_angle_off_target():
    """L1 held by fixed A/B; L2 starts ~14° off +X; Angle asks 45°."""
    sk = _sketch()
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(4.0 * inch, 0.0 * inch, name='B')
    c = sk.point(0.0 * inch, 2.0 * inch, name='C')
    d = sk.point(2.0 * inch, 2.5 * inch, name='D')
    l1 = sk.line(a, b, name='L1')
    l2 = sk.line(c, d, name='L2')
    sk.constrain(
        sk.fixed_point(a),
        sk.fixed_point(b),
        sk.fixed_point(c),
        sk.angle(l1, l2) == 45.0 * degree,
    )
    return sk


def _length_mm():
    sk = _sketch('mm')
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 0.0 * mm, name='B')
    line = sk.line(a, b, name='L')
    sk.constrain(
        sk.fixed_point(a),
        sk.horizontal(line),
        sk.length(line) == 25.0 * mm,
    )
    return sk


def _disjoint_lengths():
    sk = _sketch()
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(4.0 * inch, 0.0 * inch, name='B')
    c = sk.point(8.0 * inch, 0.0 * inch, name='C')
    d = sk.point(10.0 * inch, 0.0 * inch, name='D')
    l1 = sk.line(a, b, name='L1')
    l2 = sk.line(c, d, name='L2')
    sk.constrain(
        sk.fixed_point(a),
        sk.horizontal(l1),
        sk.length(l1) == 5.0 * inch,
        sk.fixed_point(c),
        sk.horizontal(l2),
        sk.length(l2) == 3.0 * inch,
    )
    return sk


def _heading_deg(result, start: str, end: str) -> float:
    ax, ay = result.positions[start]
    bx, by = result.positions[end]
    return math.degrees(math.atan2(by - ay, bx - ax))


class _Extent:
    """Duck-typed part: canonical faces read ``bbox_si`` only."""

    def __init__(self, dx_si, dy_si, dz_si, name='extent'):
        self.name = name
        self._bbox = (
            (0.0, 0.0, 0.0),
            (float(dx_si), float(dy_si), float(dz_si)),
        )

    def bbox_si(self):
        return self._bbox


def _inch_box(dx, dy, dz, name='box'):
    return _Extent(dx * INCH_SI, dy * INCH_SI, dz * INCH_SI, name=name)


def _two_solids(name='stack', left='bracket', right='plate',
                left_part=None, right_part=None):
    """Part-less by default so consume cannot invent an AABB size."""
    units = UnitSystem('inch', 'degree')
    assembly = Assembly(name=name, units=units)
    a = PartInstance(left, Path(f'{left}.kenforma'), left_part, units)
    b = PartInstance(right, Path(f'{right}.kenforma'), right_part, units)
    assembly._instances.append(a)
    assembly._instances.append(b)
    return assembly, a, b


def _flush_above_from_mates():
    assembly, bracket, plate = _two_solids()
    assembly.mate_coincident(
        bracket.face('+Z'), plate.face('-Z'), name='flush',
    )
    return assembly


def _stack_above_from_mates():
    assembly, bracket, plate = _two_solids()
    assembly.mate_distance(
        bracket.face('+Z'), plate.face('-Z'),
        distance=0.375 * inch, name='gap',
    )
    return assembly


def _stack_left_of_from_mates():
    assembly, left, right = _two_solids(left='left', right='right')
    assembly.mate_distance(
        left.face('+X'), right.face('-X'),
        distance=0.25 * inch, name='gap',
    )
    return assembly


def _stack_in_front_from_mates():
    assembly, back, front = _two_solids(left='back', right='front')
    assembly.mate_distance(
        back.face('+Y'), front.face('-Y'),
        distance=0.25 * inch, name='gap',
    )
    return assembly


def _left_of_from_mates():
    assembly, left, right = _two_solids(left='left', right='right')
    assembly.mate_coincident(
        left.face('+X'), right.face('-X'), name='flush',
    )
    return assembly


def _in_front_from_mates():
    assembly, back, front = _two_solids(left='back', right='front')
    assembly.mate_coincident(
        back.face('+Y'), front.face('-Y'), name='flush',
    )
    return assembly


def _right_aligned_from_mates():
    assembly, left, right = _two_solids(left='left', right='right')
    assembly.mate_coincident(
        left.face('+X'), right.face('+X'), name='flush',
    )
    return assembly


def _stack_right_aligned_from_mates():
    assembly, left, right = _two_solids(left='left', right='right')
    assembly.mate_distance(
        left.face('+X'), right.face('+X'),
        distance=0.25 * inch, name='gap',
    )
    return assembly


def _left_aligned_from_mates():
    assembly, left, right = _two_solids(left='left', right='right')
    assembly.mate_coincident(
        left.face('-X'), right.face('-X'), name='flush',
    )
    return assembly


def _stack_left_aligned_from_mates():
    assembly, left, right = _two_solids(left='left', right='right')
    assembly.mate_distance(
        left.face('-X'), right.face('-X'),
        distance=0.25 * inch, name='gap',
    )
    return assembly


def _top_aligned_from_mates():
    assembly, left, right = _two_solids(left='left', right='right')
    assembly.mate_coincident(
        left.face('+Z'), right.face('+Z'), name='flush',
    )
    return assembly


def _stack_top_aligned_from_mates():
    assembly, left, right = _two_solids(left='left', right='right')
    assembly.mate_distance(
        left.face('+Z'), right.face('+Z'),
        distance=0.25 * inch, name='gap',
    )
    return assembly


def _bottom_aligned_from_mates():
    assembly, left, right = _two_solids(left='left', right='right')
    assembly.mate_coincident(
        left.face('-Z'), right.face('-Z'), name='flush',
    )
    return assembly


def _stack_bottom_aligned_from_mates():
    assembly, left, right = _two_solids(left='left', right='right')
    assembly.mate_distance(
        left.face('-Z'), right.face('-Z'),
        distance=0.25 * inch, name='gap',
    )
    return assembly


def _front_aligned_from_mates():
    assembly, left, right = _two_solids(left='left', right='right')
    assembly.mate_coincident(
        left.face('+Y'), right.face('+Y'), name='flush',
    )
    return assembly


def _stack_front_aligned_from_mates():
    assembly, left, right = _two_solids(left='left', right='right')
    assembly.mate_distance(
        left.face('+Y'), right.face('+Y'),
        distance=0.25 * inch, name='gap',
    )
    return assembly


def _back_aligned_from_mates():
    assembly, left, right = _two_solids(left='left', right='right')
    assembly.mate_coincident(
        left.face('-Y'), right.face('-Y'), name='flush',
    )
    return assembly


def _stack_back_aligned_from_mates():
    assembly, left, right = _two_solids(left='left', right='right')
    assembly.mate_distance(
        left.face('-Y'), right.face('-Y'),
        distance=0.25 * inch, name='gap',
    )
    return assembly


def _taller_from_mates():
    """Floors coincident + 1 in +Z offset. Extents make that pose consistent."""
    assembly, bracket, plate = _two_solids(
        left_part=_inch_box(1, 1, 1, 'bracket'),
        right_part=_inch_box(1, 1, 2, 'plate'),
    )
    assembly.mate_coincident(
        bracket.face('-Z'), plate.face('-Z'), name='floor',
    )
    assembly.mate_distance(
        bracket.face('+Z'), plate.face('+Z'),
        distance=1.0 * inch, name='tops',
    )
    return assembly


def _wider_from_mates():
    assembly, bracket, plate = _two_solids(
        left_part=_inch_box(1, 1, 1, 'bracket'),
        right_part=_inch_box(2, 1, 1, 'plate'),
    )
    assembly.mate_coincident(
        bracket.face('-X'), plate.face('-X'), name='left',
    )
    assembly.mate_distance(
        bracket.face('+X'), plate.face('+X'),
        distance=1.0 * inch, name='rights',
    )
    return assembly


def _deeper_from_mates():
    """Shared −Y backs plus 1 in +Y offset. Extents make that pose consistent."""
    assembly, bracket, plate = _two_solids(
        left_part=_inch_box(1, 1, 1, 'bracket'),
        right_part=_inch_box(1, 2, 1, 'plate'),
    )
    assembly.mate_coincident(
        bracket.face('-Y'), plate.face('-Y'), name='back',
    )
    assembly.mate_distance(
        bracket.face('+Y'), plate.face('+Y'),
        distance=1.0 * inch, name='fronts',
    )
    return assembly


def _inside_from_mates():
    """Asymmetric ±X and ±Z offsets nest plate strictly inside bracket.

    Extents match the emitted Taller / Wider size-deltas (2.5 in /
    1.75 in) so plus-face consume is consistent at identity.
    """
    assembly, bracket, plate = _two_solids(
        left_part=_inch_box(2.0, 1, 3.0, 'bracket'),
        right_part=_inch_box(0.25, 1, 0.5, 'plate'),
    )
    assembly.mate_distance(
        bracket.face('+Z'), plate.face('+Z'),
        distance=-2.0 * inch, name='tops',
    )
    assembly.mate_distance(
        bracket.face('-Z'), plate.face('-Z'),
        distance=-0.5 * inch, name='floors',
    )
    assembly.mate_distance(
        bracket.face('+X'), plate.face('+X'),
        distance=-1.5 * inch, name='rights',
    )
    assembly.mate_distance(
        bracket.face('-X'), plate.face('-X'),
        distance=-0.25 * inch, name='lefts',
    )
    return assembly


def _centered_from_mates():
    assembly, bracket, plate = _two_solids()
    assembly.mate_coincident(
        bracket.face('+Z'), plate.face('+Z'), name='tops',
    )
    assembly.mate_coincident(
        bracket.face('-Z'), plate.face('-Z'), name='floors',
    )
    assembly.mate_coincident(
        bracket.face('+X'), plate.face('+X'), name='rights',
    )
    assembly.mate_coincident(
        bracket.face('-X'), plate.face('-X'), name='lefts',
    )
    return assembly


def _plate_with_hole():
    """``Part.hole`` plate used by Hole-child Diameter emit/consume."""
    part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        centre = sk.point(0 * mm, 0 * mm, name='o')
        sk.circle(centre, 30 * mm, name='c')
        return sk

    part.extrude(disc, depth=10.0 * mm, name='Slab')
    top = part.offset_plane(part.XY_plane, offset=10.0 * mm)
    part.hole(
        plane=top, center=(0 * mm, 0 * mm),
        kind='simple', size='M8', through=True, name='Hole1',
    )
    return part


def _hole_child_diameter_off_target():
    """Authored Hole-child Diameter: spoke starts at 1 in, bore is 4 in."""
    return (
        'Solid("plate")\n'
        'h = Hole("h")\n'
        'with h:\n'
        '    O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
        '    P = Point((1.0 * inch, 0.0 * inch))\n'
        '    C = Circle(O, 1.0 * inch)\n'
        '    L = Line(O, P)\n'
        '    AddConstraint(Horizontal(L))\n'
        '    AddConstraint(Coincident(P, C))\n'
        '    AddConstraint(Diameter(C, 4.0 * inch))\n'
    )


def _plate_with_counterbore():
    """``Part.hole`` counterbore used by Hole-child cbore Diameter emit."""
    part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        centre = sk.point(0 * mm, 0 * mm, name='o')
        sk.circle(centre, 30 * mm, name='c')
        return sk

    part.extrude(disc, depth=10.0 * mm, name='Slab')
    top = part.offset_plane(part.XY_plane, offset=10.0 * mm)
    part.hole(
        plane=top, center=(0 * mm, 0 * mm),
        kind='counterbore', size='M8', through=True, name='CBore1',
    )
    return part


def _plate_with_countersink():
    """``Part.hole`` countersink used by Hole-child csk Diameter emit."""
    part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        centre = sk.point(0 * mm, 0 * mm, name='o')
        sk.circle(centre, 30 * mm, name='c')
        return sk

    part.extrude(disc, depth=10.0 * mm, name='Slab')
    top = part.offset_plane(part.XY_plane, offset=10.0 * mm)
    part.hole(
        plane=top, center=(0 * mm, 0 * mm),
        kind='countersink', size='M8', through=True, name='CSink1',
    )
    return part


def _plate_with_tapped():
    """``Part.hole`` tapped used by Hole-child tap-drill Diameter emit."""
    part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        centre = sk.point(0 * mm, 0 * mm, name='o')
        sk.circle(centre, 30 * mm, name='c')
        return sk

    part.extrude(disc, depth=10.0 * mm, name='Slab')
    top = part.offset_plane(part.XY_plane, offset=10.0 * mm)
    part.hole(
        plane=top, center=(0 * mm, 0 * mm),
        kind='tapped', size='M8', through=True, name='Tap1',
    )
    return part


def _hole_child_cbore_csk_diameter_off_target():
    """Authored Hole-child bore + pocket Diameter: spokes start short."""
    return (
        'Solid("plate")\n'
        'h = Hole("h")\n'
        'with h:\n'
        '    O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
        '    P = Point((1.0 * inch, 0.0 * inch))\n'
        '    C = Circle(O, 1.0 * inch)\n'
        '    L = Line(O, P)\n'
        '    AddConstraint(Horizontal(L))\n'
        '    AddConstraint(Coincident(P, C))\n'
        '    AddConstraint(Diameter(C, 4.0 * inch))\n'
        '    Q = Point((2.0 * inch, 0.0 * inch))\n'
        '    Pocket = Circle(O, 2.0 * inch)\n'
        '    L2 = Line(O, Q)\n'
        '    AddConstraint(Horizontal(L2))\n'
        '    AddConstraint(Coincident(Q, Pocket))\n'
        '    AddConstraint(Diameter(Pocket, 7.0 * inch))\n'
    )


def _hole_child_cbore_line_diameter_refuse():
    """Mismatched cbore Diameter on a line — must not invent bore Diameter."""
    return (
        'Solid("plate")\n'
        'h = Hole("h")\n'
        'with h:\n'
        '    O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
        '    P = Point((1.0 * inch, 0.0 * inch))\n'
        '    C = Circle(O, 1.0 * inch)\n'
        '    L = Line(O, P)\n'
        '    AddConstraint(Horizontal(L))\n'
        '    AddConstraint(Coincident(P, C))\n'
        '    A = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
        '    B = Point((3.0 * inch, 4.0 * inch))\n'
        '    Pocket = Line(A, B)\n'
        '    AddConstraint(Horizontal(Pocket))\n'
        '    AddConstraint(Diameter(Pocket, 7.0 * inch))\n'
    )


def _hole_child_tapped_line_diameter_refuse():
    """Mismatched tapped Diameter on a line — must not invent tap-drill."""
    return (
        'Solid("plate")\n'
        'h = Hole("h")\n'
        'with h:\n'
        '    O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
        '    P = Point((1.0 * inch, 0.0 * inch))\n'
        '    C = Circle(O, 1.0 * inch)\n'
        '    L = Line(O, P)\n'
        '    AddConstraint(Horizontal(L))\n'
        '    AddConstraint(Coincident(P, C))\n'
        '    A = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
        '    B = Point((3.0 * inch, 4.0 * inch))\n'
        '    Tap = Line(A, B)\n'
        '    AddConstraint(Horizontal(Tap))\n'
        '    AddConstraint(Diameter(Tap, 7.0625 * mm))\n'
    )


def _wrap_as_drawing(inner: str, title='sheet', ident='part') -> str:
    """Nest a Solid / Assembly program as a Drawing child."""
    lines = inner.strip('\n').splitlines()
    root = lines[0]
    body = lines[1:]
    out = [f'Drawing("{title}")', f'{ident} = {root}']
    if body:
        out.append(f'with {ident}:')
        out.extend(f'    {row}' for row in body)
    return '\n'.join(out) + '\n'


def _drawing_root_hole_diameter_off_target():
    """Authored Drawing-root Hole Diameter: spoke starts at 1 in."""
    return (
        'Drawing("sheet")\n'
        'h = Hole("h")\n'
        'with h:\n'
        '    O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
        '    P = Point((1.0 * inch, 0.0 * inch))\n'
        '    C = Circle(O, 1.0 * inch)\n'
        '    L = Line(O, P)\n'
        '    AddConstraint(Horizontal(L))\n'
        '    AddConstraint(Coincident(P, C))\n'
        '    AddConstraint(Diameter(C, 4.0 * inch))\n'
    )


def _drawing_root_hole_line_diameter_refuse():
    """Mismatched Drawing-root Hole Diameter on a line."""
    return (
        'Drawing("sheet")\n'
        'h = Hole("h")\n'
        'with h:\n'
        '    A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
        '    B = Point((4.0 * inch, 0.0 * inch))\n'
        '    L = Line(A, B)\n'
        '    AddConstraint(Horizontal(L))\n'
        '    AddConstraint(Diameter(L, 5.0 * inch))\n'
    )


def _sheet_drawing(title='sheet'):
    drawing = Drawing(sheet=Sheet.B())
    drawing.metadata.title = title
    return drawing


def _equallength_off_target():
    """L1 fixed at 4 in; L2 starts at 2 in. EqualLength must grow D.x."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
        'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
        'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
        'D = Point((2.0 * inch, 2.0 * inch))\n'
        'L1 = Line(A, B)\n'
        'L2 = Line(C, D)\n'
        'AddConstraint(Horizontal(L2))\n'
        'AddConstraint(EqualLength(L1, L2))\n'
    )


def _equallength_line_circle_refuse():
    """Line–circle EqualLength — not Length / Diameter / Tangent / Hole."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
        'B = Point((6.0 * inch, 0.0 * inch), fixed=True)\n'
        'L = Line(A, B)\n'
        'O = Point((3.0 * inch, 2.0 * inch))\n'
        'C = Circle(O, 1.0 * inch)\n'
        'AddConstraint(EqualLength(C, L))\n'
    )


def _equalradius_off_target():
    """C1 pinned at r=2 in; C2 starts at r=1 in. EqualRadius must grow Q.x."""
    return (
        'Solid("sketch")\n'
        'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
        'A = Point((2.0 * inch, 0.0 * inch), fixed=True)\n'
        'P = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
        'C1 = Circle(O, 2.0 * inch)\n'
        'C2 = Circle(P, 1.0 * inch)\n'
        'Q = Point((5.0 * inch, 0.0 * inch))\n'
        'L = Line(P, Q)\n'
        'AddConstraint(Coincident(A, C1))\n'
        'AddConstraint(Horizontal(L))\n'
        'AddConstraint(Coincident(Q, C2))\n'
        'AddConstraint(EqualRadius(C1, C2))\n'
    )


def _equalradius_line_line_refuse():
    """Two-line EqualRadius — not EqualLength / Length / Diameter / Hole."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
        'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
        'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
        'D = Point((2.0 * inch, 2.0 * inch))\n'
        'L1 = Line(A, B)\n'
        'L2 = Line(C, D)\n'
        'AddConstraint(Horizontal(L2))\n'
        'AddConstraint(EqualRadius(L1, L2))\n'
    )


def _equalangle_off_target():
    """L1/L2 fixed at 90°; L4 starts off vertical. EqualAngle must pin F.x."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
        'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
        'C = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
        'L1 = Line(A, B)\n'
        'L2 = Line(A, C)\n'
        'D = Point((0.0 * inch, 1.0 * inch), fixed=True)\n'
        'E = Point((4.0 * inch, 1.0 * inch), fixed=True)\n'
        'F = Point((2.0 * inch, 5.0 * inch))\n'
        'G = Point((6.0 * inch, 5.0 * inch), fixed=True)\n'
        'L3 = Line(D, E)\n'
        'L4 = Line(D, F)\n'
        'H = Line(F, G)\n'
        'AddConstraint(Horizontal(H))\n'
        'AddConstraint(EqualAngle(L1, L2, L3, L4))\n'
    )


def _equalangle_two_line_refuse():
    """Two-line EqualAngle — not Angle / Equal / EqualLength / Hole."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
        'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
        'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
        'D = Point((2.0 * inch, 2.0 * inch))\n'
        'L1 = Line(A, B)\n'
        'L2 = Line(C, D)\n'
        'AddConstraint(Horizontal(L2))\n'
        'AddConstraint(EqualAngle(L1, L2))\n'
    )


def _equalpointlinedistance_off_target():
    """Q is 1 in above L2; P starts 3 in above L1. Consume must pin P.y."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
        'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
        'L1 = Line(A, B)\n'
        'C = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
        'D = Point((4.0 * inch, 4.0 * inch), fixed=True)\n'
        'L2 = Line(C, D)\n'
        'P = Point((1.0 * inch, 3.0 * inch))\n'
        'Q = Point((2.0 * inch, 5.0 * inch), fixed=True)\n'
        'AddConstraint(EqualPointLineDistance(P, L1, Q, L2))\n'
    )


def _equalpointlinedistance_two_arg_refuse():
    """Two-arg point–line EqualPointLineDistance — not Distance / OnCurve."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
        'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
        'L = Line(A, B)\n'
        'P = Point((1.0 * inch, 2.0 * inch))\n'
        'AddConstraint(EqualPointLineDistance(P, L))\n'
    )


def _lengthratio_off_target():
    """L1 fixed at 4 in; L2 starts at 2 in. LengthRatio(L1, L2, 2) grows D.x."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
        'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
        'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
        'D = Point((2.0 * inch, 2.0 * inch))\n'
        'L1 = Line(A, B)\n'
        'L2 = Line(C, D)\n'
        'AddConstraint(Horizontal(L2))\n'
        'AddConstraint(LengthRatio(L1, L2, 2.0))\n'
    )


def _lengthratio_two_line_refuse():
    """Two-line LengthRatio without a ratio — not Equal / EqualLength."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
        'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
        'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
        'D = Point((2.0 * inch, 2.0 * inch))\n'
        'L1 = Line(A, B)\n'
        'L2 = Line(C, D)\n'
        'AddConstraint(Horizontal(L2))\n'
        'AddConstraint(LengthRatio(L1, L2))\n'
    )


def _equation_distance_off_target():
    """A at origin, B at 2 in. Equation(Distance == 5 in) grows B.x."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
        'B = Point((2.0 * inch, 0.0 * inch))\n'
        'L = Line(A, B)\n'
        'AddConstraint(Horizontal(L))\n'
        'AddConstraint(Equation(Distance(A, B) == 5.0 * inch))\n'
    )


def _equation_entity_eq_refuse():
    """Equation(A == B) is not Coincident / Distance."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
        'B = Point((4.0 * inch, 2.0 * inch))\n'
        'AddConstraint(Equation(A == B))\n'
    )


def _horizontally_symmetric_off_target():
    """A fixed at (2, 1) in. B off-mirror. HS moves B to (-2, 1)."""
    return (
        'Solid("sketch")\n'
        'A = Point((2.0 * inch, 1.0 * inch), fixed=True)\n'
        'B = Point((3.0 * inch, 3.0 * inch))\n'
        'AddConstraint(HorizontallySymmetric(A, B))\n'
    )


def _horizontally_symmetric_two_line_refuse():
    """Two-line HorizontallySymmetric — not Symmetric / Horizontal / Equal."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
        'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
        'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
        'D = Point((2.0 * inch, 2.0 * inch))\n'
        'L1 = Line(A, B)\n'
        'L2 = Line(C, D)\n'
        'AddConstraint(Horizontal(L2))\n'
        'AddConstraint(HorizontallySymmetric(L1, L2))\n'
    )


def _vertically_symmetric_off_target():
    """A fixed at (2, 1) in. B off-mirror. VS moves B to (2, -1)."""
    return (
        'Solid("sketch")\n'
        'A = Point((2.0 * inch, 1.0 * inch), fixed=True)\n'
        'B = Point((3.0 * inch, 3.0 * inch))\n'
        'AddConstraint(VerticallySymmetric(A, B))\n'
    )


def _vertically_symmetric_two_line_refuse():
    """Two-line VerticallySymmetric — not Symmetric / Vertical / Equal."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
        'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
        'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
        'D = Point((2.0 * inch, 2.0 * inch))\n'
        'L1 = Line(A, B)\n'
        'L2 = Line(C, D)\n'
        'AddConstraint(Horizontal(L2))\n'
        'AddConstraint(VerticallySymmetric(L1, L2))\n'
    )


def _orthogonal_off_target():
    """L1 fixed horizontal. L2 off-perp. Orthogonal moves D onto the vertical."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
        'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
        'C = Point((2.0 * inch, 0.0 * inch), fixed=True)\n'
        'D = Point((3.0 * inch, 3.0 * inch))\n'
        'L1 = Line(A, B)\n'
        'L2 = Line(C, D)\n'
        'AddConstraint(Orthogonal(L1, L2))\n'
    )


def _orthogonal_two_point_refuse():
    """Two-point Orthogonal — not Symmetric / Coincident / HS / VS."""
    return (
        'Solid("sketch")\n'
        'A = Point((2.0 * inch, 1.0 * inch), fixed=True)\n'
        'B = Point((3.0 * inch, 3.0 * inch))\n'
        'AddConstraint(Orthogonal(A, B))\n'
    )


def _lengthdifference_off_target():
    """L1 fixed at 4 in; L2 starts at 2 in. LengthDifference(L2, L1, 2 in) grows D.x."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
        'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
        'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
        'D = Point((2.0 * inch, 2.0 * inch))\n'
        'L1 = Line(A, B)\n'
        'L2 = Line(C, D)\n'
        'AddConstraint(Horizontal(L2))\n'
        'AddConstraint(LengthDifference(L2, L1, 2.0 * inch))\n'
    )


def _lengthdifference_two_line_refuse():
    """Two-line LengthDifference without a difference — not Equal / EqualLength."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
        'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
        'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
        'D = Point((2.0 * inch, 2.0 * inch))\n'
        'L1 = Line(A, B)\n'
        'L2 = Line(C, D)\n'
        'AddConstraint(Horizontal(L2))\n'
        'AddConstraint(LengthDifference(L1, L2))\n'
    )


def _atright_sketch_refuse():
    """Two-point AtRight — not RightAligned / LeftOf / Wider / LengthDifference."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch))\n'
        'B = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
        'AddConstraint(AtRight(A, B))\n'
    )


def _atleft_sketch_refuse():
    """Two-point AtLeft — not LeftAligned / LeftOf / Wider / LengthDifference."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch))\n'
        'B = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
        'AddConstraint(AtLeft(A, B))\n'
    )


def _attop_sketch_refuse():
    """Two-point AtTop — not TopAligned / Above / Taller / LengthDifference."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch))\n'
        'B = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
        'AddConstraint(AtTop(A, B))\n'
    )


def _atbottom_sketch_refuse():
    """Two-point AtBottom — not BottomAligned / Above / Taller / LengthDifference."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch))\n'
        'B = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
        'AddConstraint(AtBottom(A, B))\n'
    )


def _atfront_sketch_refuse():
    """Two-point AtFront — not FrontAligned / InFront / Deeper / LengthDifference."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch))\n'
        'B = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
        'AddConstraint(AtFront(A, B))\n'
    )


def _atback_sketch_refuse():
    """Two-point AtBack — not BackAligned / InFront / Deeper / LengthDifference."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch))\n'
        'B = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
        'AddConstraint(AtBack(A, B))\n'
    )


def _horizontally_aligned_sketch_refuse():
    """Two-point HorizontallyAligned — not HorizontallyCentered / Centered / Wider."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch))\n'
        'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
        'AddConstraint(HorizontallyAligned(A, B))\n'
    )


def _vertically_aligned_sketch_refuse():
    """Two-point VerticallyAligned — not VerticallyCentered / Centered / Deeper."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch))\n'
        'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
        'AddConstraint(VerticallyAligned(A, B))\n'
    )


def _longitudinally_aligned_sketch_refuse():
    """Two-point LongitudinallyAligned — not LongitudinallyCentered / Centered / Taller."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch))\n'
        'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
        'AddConstraint(LongitudinallyAligned(A, B))\n'
    )


def _centered_horizontally_sketch_refuse():
    """Two-point CenteredHorizontally — not HorizontallyCentered / Centered / Wider."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch))\n'
        'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
        'AddConstraint(CenteredHorizontally(A, B))\n'
    )


def _centered_vertically_sketch_refuse():
    """Two-point CenteredVertically — not VerticallyCentered / Centered / Deeper."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch))\n'
        'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
        'AddConstraint(CenteredVertically(A, B))\n'
    )


def _aligned_horizontally_sketch_refuse():
    """Two-point AlignedHorizontally — not HorizontallyAligned / Centered / Wider."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch))\n'
        'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
        'AddConstraint(AlignedHorizontally(A, B))\n'
    )


def _aligned_vertically_sketch_refuse():
    """Two-point AlignedVertically — not VerticallyAligned / Centered / Deeper."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch))\n'
        'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
        'AddConstraint(AlignedVertically(A, B))\n'
    )


def _aligned_longitudinally_sketch_refuse():
    """Two-point AlignedLongitudinally — not LongitudinallyAligned / Centered / Taller."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch))\n'
        'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
        'AddConstraint(AlignedLongitudinally(A, B))\n'
    )


def _centered_longitudinally_sketch_refuse():
    """Two-point CenteredLongitudinally — not LongitudinallyCentered / Centered / Taller."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch))\n'
        'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
        'AddConstraint(CenteredLongitudinally(A, B))\n'
    )


def _centered_with_sketch_refuse():
    """Two-point CenteredWith — not Centered / CenteredLongitudinally / Taller."""
    return (
        'Solid("sketch")\n'
        'A = Point((0.0 * inch, 0.0 * inch))\n'
        'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
        'AddConstraint(CenteredWith(A, B))\n'
    )


def _arc_oncurve_off_target():
    """Authored Arc + OnCurve: P starts at 2 in on +X; residual is r = 1 in."""
    return (
        'Solid("sketch")\n'
        'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
        'S = Point((1.0 * inch, 0.0 * inch), fixed=True)\n'
        'E = Point((0.0 * inch, 1.0 * inch), fixed=True)\n'
        'A = Arc(O, S, E)\n'
        'P = Point((2.0 * inch, 0.0 * inch))\n'
        'L = Line(O, P)\n'
        'AddConstraint(Horizontal(L))\n'
        'AddConstraint(Radius(A, 1.0 * inch))\n'
        'AddConstraint(OnCurve(P, A))\n'
    )


def _arc_line_refuse():
    """Mismatched Arc with a line operand — not Length / OnCurve / Hole Diameter."""
    return (
        'Solid("sketch")\n'
        'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
        'S = Point((1.0 * inch, 0.0 * inch), fixed=True)\n'
        'B = Point((4.0 * inch, 0.0 * inch))\n'
        'L = Line(O, B)\n'
        'AddConstraint(Horizontal(L))\n'
        'A = Arc(O, S, L)\n'
    )
