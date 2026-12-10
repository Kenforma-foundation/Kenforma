"""
tests/test_drawing_annotation_radial_occ.py
============================================
OCC-gated tests for ``_resolve_circle`` and end-to-end render of
``RadialDimension`` / ``DiametralDimension`` on parts with real
cylindrical features. Skips cleanly when pythonocc isn't available.

Coordinates in mm — matches the OCC compound's internal convention.
"""

from __future__ import annotations

import math

import pytest

from kenforma.drawing.view._hidden_line import _occ_available

pytestmark = [
    pytest.mark.occ,
    pytest.mark.skipif(
        not _occ_available(),
        reason='pythonocc-core not available; ViewCircle OCC paths skipped.',
    ),
]


# ── Imports past skipif ───────────────────────────────────────────────────────

from kenforma.drawing.view import OrthographicView, ViewCircle
from kenforma.drawing.annotation import (
    RadialDimension,
    DiametralDimension,
    BilateralTol,
)

from kenforma.part import Part, Material
from kenforma.units import UnitSystem, mm
from kenforma.color import ColorRegistry


# ── Fixtures ──────────────────────────────────────────────────────────────────

def _make_plate_with_hole(plate_w=40.0, plate_d=40.0, plate_h=5.0,
                          hole_r=3.0, hole_x=20.0, hole_y=20.0,
                          with_absent_face=False):
    """A plate with a single through-hole. plate_w×plate_d×plate_h mm,
    hole radius and centre as given.

    Hole NamedFace identifier is 'Cut1.wall'.

    Note: this fixture deliberately mirrors the construction in
    ``examples/bracket.kenforma``. Two things that look optional
    actually matter for the face binder:

      1. **Base sketch uses ``sk.line`` + constraints**, not
         ``sk.polyline``. The polyline path produces Boss1.side_N
         NamedFaces (an A1-deferred matcher path); explicit lines
         with constraint solving produce a single Boss1.lateral
         face that the matcher handles cleanly. The hole's
         ``Cut1.wall`` binding is sensitive to this — likely because
         the matcher disambiguates by face-set size.

      2. **Hole sketched on the top face** (via
         ``offset_plane(XY_plane, plate_h)``), not on ``XY_plane``
         directly. Matches the bracket's pattern; cutting from
         XY_plane downward produces a degenerate topological case.

    ``with_absent_face=True`` adds ``Slot1``, a rectangular pocket cut
    clean through, whose ``Slot1.bottom`` is **named but not on the
    solid**. Several tests need such a face — a frame or symbol on a
    face the view cannot bind, a datum kind that has to fall back —
    and they used ``Cut1.bottom`` until the propagator stopped naming a
    floor for a through cut it can prove goes through
    (`docs/through-cut-floor-2026-09-09.md`). It cannot prove it for a
    non-circular cut, which is the gap this leans on: **if someone
    teaches the through test polygons, these tests fail**, and the fix
    is to find another named-and-absent face rather than to weaken the
    through test.
    """
    units = UnitSystem('mm', 'degree')
    p = Part(name='plate', units=units, material=Material.steel(),
             registry=ColorRegistry())

    @p.sketch(p.XY_plane)
    def base(sk):
        A = sk.point(0.0*mm,       0.0*mm)
        B = sk.point(plate_w*mm,   0.0*mm)
        C = sk.point(plate_w*mm,   plate_d*mm)
        D = sk.point(0.0*mm,       plate_d*mm)

        L1 = sk.line(A, B)
        L2 = sk.line(B, C)
        L3 = sk.line(C, D)
        L4 = sk.line(D, A)

        sk.constrain(
            sk.coincident(A, sk.origin),
            sk.horizontal(L1), sk.horizontal(L3),
            sk.vertical(L2),   sk.vertical(L4),
            sk.length(L1) == plate_w*mm,
            sk.length(L2) == plate_d*mm,
        )
        return sk

    p.extrude(base, depth=plate_h*mm, name='Boss1')

    if with_absent_face:
        slot_plane = p.offset_plane(p.XY_plane, offset=plate_h*mm)

        @p.sketch(slot_plane)
        def slot_sketch(sk):
            sk.polyline([(4.0*mm, 4.0*mm), (12.0*mm, 4.0*mm),
                         (12.0*mm, 9.0*mm), (4.0*mm, 9.0*mm)],
                        name='slot')
            return sk

        p.cut_extrude(slot_sketch, depth=plate_h*mm, direction='-Z',
                      name='Slot1')

    # Drill the hole — sketch on the top face, cut downward through
    # the plate (mirrors the bracket's hole-cutting pattern).
    top_plane = p.offset_plane(p.XY_plane, offset=plate_h*mm)

    @p.sketch(top_plane)
    def hole_sketch(sk):
        centre = sk.point(hole_x*mm, hole_y*mm)
        sk.circle(centre, radius=hole_r*mm, name='hole')
        sk.constrain(sk.fixed_point(centre))
        return sk

    p.cut_extrude(hole_sketch, depth=plate_h*mm, name='Cut1')
    return p


class _StubDrawing:
    default_tolerance = BilateralTol(0.005)


# ── _resolve_circle on a real cylindrical face ────────────────────────────────

class TestResolveCircle:

    def test_resolve_returns_centre_and_radius(self):
        # Top view of a plate with a hole. The hole's cylindrical wall
        # (Cut1.wall) has its axis along Z, which is parallel to the
        # top view's look_dir (0, 0, -1) — projection is a true circle.
        part = _make_plate_with_hole()
        view = OrthographicView(part=part, projection='top', pos=(150, 150))
        face = part.named_face('Cut1.wall')
        vc = view.circle(face)
        (cx, cy), radius = vc.resolve()
        assert math.isclose(radius, 3.0, abs_tol=1e-3)
        # Centre projects to (x, y) in view-frame; OCC's projector may
        # apply an internal rotation, but the magnitude of the 2D point
        # should be in mm range and finite.
        assert isinstance(cx, float) and isinstance(cy, float)
        magnitude = math.hypot(cx, cy)
        assert 1.0 < magnitude < 100.0  # roughly near the part's centre

    def test_resolve_raises_for_non_cylindrical_face(self):
        # Boss1.top is a planar face; ViewCircle should reject it.
        part = _make_plate_with_hole()
        view = OrthographicView(part=part, projection='top', pos=(150, 150))
        face = part.named_face('Boss1.top')
        vc = view.circle(face)
        with pytest.raises(ValueError, match='not cylindrical or conical'):
            vc.resolve()

    def test_resolve_raises_for_non_parallel_axis(self):
        # The hole's axis is along Z; the FRONT view's look_dir is -Y.
        # The axis is perpendicular to the look direction, so the
        # projection is a degenerate-ellipse (line segment). Should raise.
        part = _make_plate_with_hole()
        view = OrthographicView(part=part, projection='front', pos=(150, 150))
        face = part.named_face('Cut1.wall')
        vc = view.circle(face)
        with pytest.raises(ValueError, match='axis is not parallel'):
            vc.resolve()


# ── End-to-end render with a real part ────────────────────────────────────────

class TestEndToEndRender:

    def test_diametral_dimension_renders(self):
        # Full pipeline: real part, real OCC face, real
        # ViewCircle.resolve(), real RadialDimension.render().
        part = _make_plate_with_hole()
        view = OrthographicView(part=part, projection='top', pos=(150, 150))
        face = part.named_face('Cut1.wall')
        dim = DiametralDimension(
            circle=view.circle(face),
            pos=(200, 200),
            tolerance=BilateralTol(0.025),
        )

        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        # Trigger HLR for the view so its bbox is populated.
        view.hidden_line_data()
        dim.render(backend, _StubDrawing())
        out = '\n'.join(backend._lines)

        assert 'class="circular-dimension' in out
        assert 'diametral' in out
        # Diameter = 6.000 mm (radius 3.0 * 2)
        assert '6.000' in out
        # Diameter symbol.
        assert ('\u2300' in out) or ('&#8960;' in out)
        # Tolerance shows.
        assert ('±0.025' in out) or ('&#177;0.025' in out)

    def test_radial_dimension_renders(self):
        part = _make_plate_with_hole()
        view = OrthographicView(part=part, projection='top', pos=(150, 150))
        face = part.named_face('Cut1.wall')
        dim = RadialDimension(
            circle=view.circle(face),
            pos=(200, 200),
            tolerance=BilateralTol(0.025),
        )

        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        view.hidden_line_data()
        dim.render(backend, _StubDrawing())
        out = '\n'.join(backend._lines)

        assert 'class="circular-dimension' in out
        # Radius = 3.000 mm
        assert 'R3.000' in out
