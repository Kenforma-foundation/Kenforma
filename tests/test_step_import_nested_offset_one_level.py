"""One-level nested-offset identity kept out of the shrunk S1 file.

Wave 166 Offset-of-Offset, and the one-level and triple Offset-of-other
cases, are real behaviour. The paused deep-nest chain stays deleted.
OCC-tier tests skip where pythonocc-core is absent.
"""

from __future__ import annotations

import math

import pytest

from kenforma.geometry.step_import import (
    named_import_face_pairs,
    read_step_compound,
    same_occ_face,
    same_surface_identity,
)
from kenforma.units import mm

from tests.test_step_import_s1_native_ops import (
    _DEFAULT_OTHER_LEFTOVER_BBOX,
    _DEFAULT_PARABOLIC_CONE_POLES,
    _default_bezier_surface_basis,
    _default_bspline_surface_basis,
    _default_canal_basis,
    _default_loft_basis,
    _default_other_basis,
    _default_pipe_basis,
    _part,
    _write_shape_step,
)

def _default_nested_offset_cylinder_basis():
    return {
        'kind':   'cylinder',
        'point':  (0.0, 0.0, 0.0),
        'axis':   (0.0, 0.0, 1.0),
        'radius': 10.0,
    }

def _offset_nested_offset_leftover_geom(
        *, radius=10.0, inner=1.5, outer=2.0):
    """Offset∘Offset of a canonic cylinder — Wave 166 leftover.

    Laptop pythonocc wants ``Geom_CylindricalSurface(gp_Ax3, r)``
    (or ``gp_Cylinder``), not an Ax2 frame — same class as the
    Wave 150 cylinder leftover fixture.
    """
    from OCC.Core.Geom import Geom_CylindricalSurface, Geom_OffsetSurface
    from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pnt

    origin = gp_Ax3(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    cyl = Geom_CylindricalSurface(origin, radius)

    def _off(surf, delta):
        try:
            return Geom_OffsetSurface(surf, delta)
        except TypeError:
            return Geom_OffsetSurface(surf, delta, True)

    return _off(_off(cyl, inner), outer)

def _offset_nested_offset_leftover_make_solid(
        *, radius=10.0, inner=1.5, outer=2.0, height=12.0):
    """Leftover cylinder — fillet-safe, not Offset, not a grown rebuild.

    ``inner`` / ``outer`` are unused on this write path. Do
    not invent a grown radius. Offset∘Offset of a canonic
    analytic is STEP-roundtrippable (OFFSET_SURFACE of a
    canonic). Leftover identity stays in-memory so we do
    not hand Offset rims to MakeFillet (Wave 146 laptop
    ``9a813254``). Fillet-survival writes
    ``_write_shape_step`` of this leftover. Do **not**
    rebuild an offset-0 leftover (Wave 158 laptop
    ``b0a1ff41`` lost ``Housing.plane_0``). Default is a
    closed cylinder so opposite caps stay distinct — the
    #956 / #1035 leftover pattern. Never FeatureEvaluator.
    Never ``part.sweep``. Never ``part.loft``. Never
    UpdateFace. Never stamp Offset. Never bare ``TopExp``.
    """
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    _ = inner, outer
    return BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
        radius, height,
    ).Solid()

def _offset_nested_offset_face(
        *, radius=10.0, inner=1.5, outer=2.0, umax=None, vmax=12.0):
    """Finite face on Offset∘Offset of a canonic cylinder."""
    import math as _math
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    if umax is None:
        umax = 2.0 * _math.pi / 3.0
    surf = _offset_nested_offset_leftover_geom(
        radius=radius, inner=inner, outer=outer)
    try:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax, 1e-6)
    except TypeError:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax)
    if not made.IsDone():
        raise RuntimeError('MakeFace offset nested Offset leftover failed')
    return made.Face()

def _import_offset_nested_offset_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_nested_offset_leftover.step'
    _write_shape_step(_offset_nested_offset_leftover_make_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_nested_name(part, prefix='Housing.'):
    """Prefer an offset / cylinder leftover name; else any non-plane."""
    ids = [f.identifier for f in part.named_faces()
           if f.identifier.startswith(prefix)]
    for ident in ids:
        if '.offset_' in ident:
            return ident
    for ident in ids:
        if '.cylinder_' in ident:
            return ident
    for ident in ids:
        if '.other_' in ident:
            return ident
    for ident in ids:
        if '.plane_' not in ident:
            return ident
    raise AssertionError(f'no leftover wall in {ids}')

def _offset_nested_offset_other_leftover_geom(*, inner=1.5, outer=2.0):
    """Offset∘Offset of an other leftover — Wave 179 leftover.

    Oblique circle extrusion: pull is not // the circle
    axis, so the named cylinder leftover refuses and the
    basis stays ``other``. Two Geom_OffsetSurface wraps.
    Correct Geom constructors. Not a five-analytic
    (#1053) and not a single Offset authored wrap
    (#1125). pythonocc may compose the two wraps
    into one Offset (combined δ); leftover identity
    still holds. Vendor STEP may keep Offset∘Offset.
    """
    from OCC.Core.Geom import (
        Geom_Circle,
        Geom_OffsetSurface,
        Geom_SurfaceOfLinearExtrusion,
    )
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Vec

    circ = Geom_Circle(gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
                       10.0)
    pull = gp_Vec(4.0, 0.0, 12.0)
    extr = Geom_SurfaceOfLinearExtrusion(circ, gp_Dir(pull))

    def _off(surf, delta):
        try:
            return Geom_OffsetSurface(surf, delta)
        except TypeError:
            return Geom_OffsetSurface(surf, delta, True)

    return _off(_off(extr, inner), outer)

def _offset_nested_offset_other_leftover_make_solid(*, inner=1.5, outer=2.0):
    """Oblique half-disk prism — fillet-safe, STEP-roundtrippable.

    ``inner`` / ``outer`` are unused on this write path. Do
    not invent an analytic kind. The leftover solid is
    STEP-roundtrippable (``MakePrism`` of a half-disk
    whose pull is not // the circle axis). Offset of
    that leftover is treated as not STEP-roundtrippable
    for MakeFillet rims — #962 learned that trap on
    Offset(Extrusion(ellipse)). Leftover identity stays
    in-memory so we do not hand Offset rims to MakeFillet
    (Wave 146 laptop ``9a813254``). Fillet-survival
    writes ``_write_shape_step`` of this leftover. Do
    **not** rebuild an offset-0 leftover (Wave 158 laptop
    ``b0a1ff41`` lost ``Housing.plane_0``). Opposite caps
    stay distinct. Never FeatureEvaluator. Never
    ``part.sweep``. Never ``part.loft``. Never UpdateFace.
    Never stamp Offset. Never bare ``TopExp``. No
    soft-skip. Convex solid with real thickness. Oblique
    pull — a right-circular #956 leftover is pull //
    axis. Tiny fillet radii — Wave 175 right-angle
    recess lesson. Caps stay last so
    ``Housing.plane_*[-1]`` is a Z-ish cap.
    """
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeWire,
    )
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.GC import GC_MakeArcOfCircle
    from OCC.Core.gp import gp_Pnt, gp_Vec

    _ = inner, outer
    p_l = gp_Pnt(-10.0, 0.0, 0.0)
    p_mid = gp_Pnt(0.0, 10.0, 0.0)
    p_r = gp_Pnt(10.0, 0.0, 0.0)
    arc = GC_MakeArcOfCircle(p_l, p_mid, p_r)
    if not arc.IsDone():
        raise RuntimeError('nested Offset-of-other leftover arc failed')
    arc_e = BRepBuilderAPI_MakeEdge(arc.Value()).Edge()
    diam = BRepBuilderAPI_MakeEdge(p_r, p_l).Edge()
    wire = BRepBuilderAPI_MakeWire(arc_e, diam)
    if not wire.IsDone():
        raise RuntimeError('nested Offset-of-other leftover wire failed')
    face = BRepBuilderAPI_MakeFace(wire.Wire())
    if not face.IsDone():
        raise RuntimeError('nested Offset-of-other leftover face failed')
    # oblique pull — not // the circle axis. Convex,
    # real thickness, STEP-roundtrippable.
    prism = BRepPrimAPI_MakePrism(face.Face(), gp_Vec(4.0, 0.0, 12.0))
    if not prism.IsDone():
        raise RuntimeError('nested Offset-of-other leftover prism failed')
    # BRepPrimAPI_MakePrism exposes Shape(), not Solid()
    # (MakeCylinder / MakeBox are the OneAxis leftovers
    # that expose Solid()).
    return prism.Shape()

def _offset_nested_offset_other_face(
        *, inner=1.5, outer=2.0, umax=None, vmax=1.0):
    """Finite face on Offset∘Offset of an other leftover."""
    import math as _math
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    if umax is None:
        umax = _math.pi
    surf = _offset_nested_offset_other_leftover_geom(inner=inner, outer=outer)
    try:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax, 1e-6)
    except TypeError:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax)
    if not made.IsDone():
        raise RuntimeError(
            'MakeFace offset nested Offset-of-other leftover failed')
    return made.Face()

def _import_offset_nested_offset_other_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_nested_offset_other_leftover.step'
    _write_shape_step(
        _offset_nested_offset_other_leftover_make_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_nested_other_name(part, prefix='Housing.'):
    """Prefer an offset / extrusion / other leftover name."""
    ids = [f.identifier for f in part.named_faces()
           if f.identifier.startswith(prefix)]
    for ident in ids:
        if '.offset_' in ident:
            return ident
    for ident in ids:
        if '.extrusion_' in ident:
            return ident
    for ident in ids:
        if '.other_' in ident:
            return ident
    for ident in ids:
        if '.revolution_' in ident:
            return ident
    for ident in ids:
        if '.plane_' not in ident:
            return ident
    raise AssertionError(f'no leftover wall in {ids}')

def _offset_triple_nested_offset_other_leftover_geom(
        *, inner=1.0, mid=1.5, outer=2.0):
    """Offset∘Offset∘Offset of an other leftover — Wave 180 leftover.

    Oblique circle extrusion: pull is not // the circle
    axis, so the named cylinder leftover refuses and the
    basis stays ``other``. Three Geom_OffsetSurface wraps.
    Correct Geom constructors. Not a five-analytic
    (#1053), not a single Offset authored wrap
    (#1125), and not Offset∘Offset (#1130).
    pythonocc may compose the three wraps into one
    Offset (combined δ); leftover identity still
    holds. Vendor STEP may keep Offset∘Offset∘Offset.
    """
    from OCC.Core.Geom import (
        Geom_Circle,
        Geom_OffsetSurface,
        Geom_SurfaceOfLinearExtrusion,
    )
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Vec

    circ = Geom_Circle(gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
                       10.0)
    pull = gp_Vec(4.0, 0.0, 12.0)
    extr = Geom_SurfaceOfLinearExtrusion(circ, gp_Dir(pull))

    def _off(surf, delta):
        try:
            return Geom_OffsetSurface(surf, delta)
        except TypeError:
            return Geom_OffsetSurface(surf, delta, True)

    return _off(_off(_off(extr, inner), mid), outer)

def _offset_triple_nested_offset_other_face(
        *, inner=1.0, mid=1.5, outer=2.0, umax=None, vmax=1.0):
    """Finite face on Offset∘Offset∘Offset of an other leftover."""
    import math as _math
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    if umax is None:
        umax = _math.pi
    surf = _offset_triple_nested_offset_other_leftover_geom(
        inner=inner, mid=mid, outer=outer)
    try:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax, 1e-6)
    except TypeError:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax)
    if not made.IsDone():
        raise RuntimeError(
            'MakeFace offset triple-nested Offset-of-other leftover failed')
    return made.Face()

class TestOffsetNestedOffsetLeftoverIdentity:

    """Offset∘Offset of an analytic leftover keeps the S1 name.

    Vendor STEP / ``MakeThickSolid`` may leave a nested
    ``OffsetSurface`` of a five-analytic leftover
    (Offset∘Offset of a plane / cylinder / cone / sphere /
    torus): ``Housing.offset_N`` binds via the innermost
    analytic + leftover offset after RectangularTrimmed
    peel. Do not invent grown radii — the offset of an
    offset analytic is not a grown analytic. A single
    Offset wrap is the Wave 140–150 leftover. A loft /
    pipe / canal / dish leftover stays first-class. A
    fillet of the imported wall uses ``_write_shape_step``
    of the leftover analytic — do **not** rebuild an
    offset-0 leftover (Wave 158 laptop ``b0a1ff41`` dropped
    ``Housing.plane_0``). Other leftovers stay first-class.
    A collapsed branch stays ``other``. Opposite slab
    planes stay distinct.
    Offset∘Offset of a canonic analytic is
    STEP-roundtrippable (OFFSET_SURFACE of a canonic);
    leftover identity stays in-memory so fillet-survival
    does not hand Offset rims to MakeFillet (Wave 146
    laptop ``9a813254``). Fillet-survival uses
    ``_write_shape_step`` of the leftover cylinder.
    Never ``_write_shape_step_with_faces``. No grown
    radii. No leftover stamp. No soft-skip.
    Not a redo of OffsetLoftLeftover (#1047),
    OffsetPipeLeftover (#1040),
    OffsetCanalLeftover (#1035),
    OffsetBSplineSurfaceLeftover (#1028),
    OffsetBezierSurfaceLeftover (#1022),
    OffsetRevolvedBsplineLeftover (#1016),
    OffsetExtrudedBsplineLeftover (#1011),
    OffsetRevolvedBezierLeftover (#1005),
    OffsetExtrudedBezierLeftover (#999),
    OffsetRevolvedParabolaLeftover (#993),
    OffsetExtrudedParabolaLeftover (#987),
    OffsetRevolvedHyperbolaLeftover (#978),
    OffsetExtrudedHyperbolaLeftover (#974),
    OffsetRevolvedEllipseLeftover (#967),
    OffsetExtrudedEllipseLeftover (#962),
    OffsetCylinderLeftover (#956), OffsetPlaneLeftover (#947),
    OffsetConeLeftover (#944), OffsetSphere (#938), OffsetTorus
    (#931), OffsetRevolution (#922), OffsetExtrusion (#915), or
    OffsetCone (#913). DualBrep / CADFS stay parked. Decision 9
    warn-and-write is held.
    """

    def test_offset_of_offset_of_a_cylinder_keeps_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import offset_nested_offset_attrs

        attrs = offset_nested_offset_attrs(
            _default_nested_offset_cylinder_basis(), 3.5)
        assert attrs is not None
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(10.0)
        assert attrs['point'] == (0.0, 0.0, 0.0)
        assert attrs['offset'] == pytest.approx(3.5)

    def test_an_inward_nested_offset_is_still_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import offset_nested_offset_attrs

        attrs = offset_nested_offset_attrs(
            _default_nested_offset_cylinder_basis(), -1.5)
        assert attrs is not None
        assert attrs['radius'] == pytest.approx(10.0)
        assert attrs['offset'] == pytest.approx(-1.5)

    def test_a_collapsed_branch_is_still_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import offset_nested_offset_attrs

        assert offset_nested_offset_attrs(
            _default_nested_offset_cylinder_basis(), -10.0) is None

    def test_offset_zero_is_the_authored_leftover_not_a_rebuild(self):
        from kenforma.drawing.binding.occ_attrs import offset_nested_offset_attrs

        # Wave 158 / #1005: do not rebuild an offset-0 leftover
        # (Housing.plane_0 trap). Identity stays the basis.
        assert offset_nested_offset_attrs(
            _default_nested_offset_cylinder_basis(), 0.0) is None
        assert offset_nested_offset_attrs(
            _default_nested_offset_cylinder_basis(), 1e-12) is None

    def test_a_single_offset_grows_and_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        grown = offset_analytic_attrs(
            _default_nested_offset_cylinder_basis(), 3.5)
        assert grown is not None
        assert grown['kind'] == 'cylinder'
        assert grown['radius'] == pytest.approx(13.5)
        assert grown.get('offset') in (None, 0.0)

    def test_nested_offset_does_not_invent_a_grown_radius(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_analytic_attrs,
            offset_nested_offset_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        nested = offset_nested_offset_attrs(
            _default_nested_offset_cylinder_basis(), 3.5)
        grown = offset_analytic_attrs(
            _default_nested_offset_cylinder_basis(), 3.5)
        assert nested['radius'] == pytest.approx(10.0)
        assert grown['radius'] == pytest.approx(13.5)
        assert not _attrs_same_surface(nested, grown)

    def test_a_loft_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import offset_nested_offset_attrs

        assert offset_nested_offset_attrs(_default_loft_basis(), 1.5) is None

    def test_a_pipe_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import offset_nested_offset_attrs

        assert offset_nested_offset_attrs(_default_pipe_basis(), 1.5) is None

    def test_a_canal_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import offset_nested_offset_attrs

        assert offset_nested_offset_attrs(_default_canal_basis(), 1.5) is None

    def test_a_dish_bspline_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import offset_nested_offset_attrs

        assert offset_nested_offset_attrs(
            _default_bspline_surface_basis(), 1.5) is None

    def test_a_bezier_surface_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import offset_nested_offset_attrs

        assert offset_nested_offset_attrs(
            _default_bezier_surface_basis(), 1.5) is None

    def test_offset_analytic_attrs_still_grows_a_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        attrs = offset_analytic_attrs(
            _default_nested_offset_cylinder_basis(), 2.0)
        assert attrs is not None
        assert attrs['radius'] == pytest.approx(12.0)

    def test_offset_identity_keeps_the_same_nested_leftover(self):
        from kenforma.drawing.binding.occ_attrs import offset_nested_offset_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_nested_offset_attrs(
            _default_nested_offset_cylinder_basis(), 3.5)
        right = offset_nested_offset_attrs(
            _default_nested_offset_cylinder_basis(), 3.5)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import offset_nested_offset_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_nested_offset_cylinder_basis()
        left = offset_nested_offset_attrs(basis, 3.5)
        right = offset_nested_offset_attrs(basis, 5.5)
        assert left['kind'] == right['kind'] == 'cylinder'
        assert left['radius'] == pytest.approx(right['radius'])
        assert not _attrs_same_surface(left, right)

    def test_a_nested_offset_is_not_the_basis_analytic(self):
        from kenforma.drawing.binding.occ_attrs import offset_nested_offset_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_nested_offset_cylinder_basis()
        offset = offset_nested_offset_attrs(basis, 3.5)
        assert not _attrs_same_surface(basis, offset)

    def test_combined_wraps_keep_the_innermost_radius(self):
        from kenforma.drawing.binding.occ_attrs import offset_nested_offset_attrs

        inner = offset_nested_offset_attrs(
            _default_nested_offset_cylinder_basis(), 1.5)
        assert inner is not None
        outer = offset_nested_offset_attrs(inner, 2.0)
        assert outer is not None
        assert outer['radius'] == pytest.approx(10.0)
        assert outer['offset'] == pytest.approx(3.5)

    def test_a_nested_plane_does_not_slide_the_point(self):
        from kenforma.drawing.binding.occ_attrs import offset_nested_offset_attrs

        attrs = offset_nested_offset_attrs(
            {'kind': 'plane',
             'point': (0.0, 0.0, 0.0),
             'normal': (0.0, 0.0, 1.0)},
            2.0)
        assert attrs is not None
        assert attrs['point'] == (0.0, 0.0, 0.0)
        assert attrs['offset'] == pytest.approx(2.0)

    def test_a_nested_sphere_does_not_grow_the_radius(self):
        from kenforma.drawing.binding.occ_attrs import offset_nested_offset_attrs

        attrs = offset_nested_offset_attrs(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 12.0},
            1.5)
        assert attrs is not None
        assert attrs['radius'] == pytest.approx(12.0)
        assert attrs['offset'] == pytest.approx(1.5)

    def test_a_flat_cone_is_not_invented_as_a_plane(self):
        from kenforma.drawing.binding.occ_attrs import offset_nested_offset_attrs

        assert offset_nested_offset_attrs(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': math.pi / 2},
            2.0,
        ) is None

    def test_patch_equivalent_leaves_other_leftovers_alone(self):
        from kenforma.export.step import (
            _canonicalize_offset_bezier_surface_faces,
            _canonicalize_offset_bspline_surface_faces,
            _canonicalize_offset_canal_faces,
            _canonicalize_offset_loft_faces,
            _canonicalize_offset_nested_offset_faces,
            _canonicalize_offset_pipe_faces,
            _canonicalize_offset_cone_faces,
            _canonicalize_offset_cylinder_faces,
            _canonicalize_offset_extruded_bspline_faces,
            _canonicalize_offset_plane_faces,
            _canonicalize_offset_revolution_faces,
            _canonicalize_offset_revolved_bspline_faces,
            _canonicalize_offset_sphere_faces,
            _canonicalize_offset_torus_faces,
            _classify_offset_nested_offset_face,
            _make_offset_nested_offset_solid,
            _solid_equivalent_to_offset_nested_offset_leftover,
            _box_solid_equivalent_to_offset_plane_leftover,
            _cylinder_solid_equivalent_to_offset_leftover,
            _sphere_solid_equivalent_to_offset_leftover,
            _torus_solid_equivalent_to_offset_leftover,
        )

        assert _canonicalize_offset_revolution_faces(None) is None
        assert _canonicalize_offset_torus_faces(None) is None
        assert _canonicalize_offset_sphere_faces(None) is None
        assert _canonicalize_offset_cone_faces(None) is None
        assert _canonicalize_offset_plane_faces(None) is None
        assert _canonicalize_offset_cylinder_faces(None) is None
        assert _canonicalize_offset_extruded_bspline_faces(None) is None
        assert _canonicalize_offset_revolved_bspline_faces(None) is None
        assert _canonicalize_offset_bezier_surface_faces(None) is None
        assert _canonicalize_offset_bspline_surface_faces(None) is None
        assert _canonicalize_offset_canal_faces(None) is None
        assert _canonicalize_offset_pipe_faces(None) is None
        assert _canonicalize_offset_loft_faces(None) is None
        assert _canonicalize_offset_nested_offset_faces(None) is None
        assert _classify_offset_nested_offset_face(None) is None
        assert _make_offset_nested_offset_solid(None) is None
        assert _solid_equivalent_to_offset_nested_offset_leftover(
            None, None) is None
        assert _solid_equivalent_to_offset_nested_offset_leftover(
            {'kind': 'other'}, None) is None
        plane = {
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 1.0, 0.0),
        }
        assert _solid_equivalent_to_offset_nested_offset_leftover(
            plane, None) is None
        assert _box_solid_equivalent_to_offset_plane_leftover(
            plane, None) is None
        assert _cylinder_solid_equivalent_to_offset_leftover(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 12.0},
            None) is None
        assert _torus_solid_equivalent_to_offset_leftover(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 8.0},
            None) is None
        assert _sphere_solid_equivalent_to_offset_leftover(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 12.0},
            None) is None
        assert _solid_equivalent_to_offset_nested_offset_leftover(
            _default_nested_offset_cylinder_basis(), None) is None
        assert _solid_equivalent_to_offset_nested_offset_leftover(
            _default_loft_basis(), None) is None
        assert _solid_equivalent_to_offset_nested_offset_leftover(
            _default_pipe_basis(), None) is None
        classified = dict(_default_nested_offset_cylinder_basis())
        classified['offset'] = 3.5
        assert _solid_equivalent_to_offset_nested_offset_leftover(
            classified, None) is None
        offset0 = dict(_default_nested_offset_cylinder_basis())
        offset0['offset'] = 0.0
        assert _solid_equivalent_to_offset_nested_offset_leftover(
            offset0, object()) is None
        assert _make_offset_nested_offset_solid(classified) is None
        from kenforma.drawing.binding.occ_attrs import (
            _nested_offset_chain,
            _offset_nested_offset_handle_as_analytic,
        )
        assert _offset_nested_offset_handle_as_analytic(None) is None
        assert _nested_offset_chain(None) is None


@pytest.mark.occ
class TestOccAttrsReadsOffsetNestedOffsetLeftoverAsAnalytic:

    """In-memory Offset∘Offset of a cylinder: leftover, not grown."""

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset∘Offset leftover attrs')

    def test_offset_of_offset_of_a_cylinder_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_nested_offset_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_nested_offset_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] in ('cylinder', 'offset', 'other')
        assert attrs['kind'] != 'torus'
        assert attrs['kind'] != 'canal'
        assert attrs['kind'] != 'pipe'
        assert attrs['kind'] != 'loft'
        stored = _face_geom_surface(face)
        handled = _offset_nested_offset_handle_as_analytic(stored)
        if handled is not None:
            assert handled['kind'] == 'cylinder'
            assert handled['radius'] == pytest.approx(10.0, abs=1e-3)
            assert handled.get('offset') == pytest.approx(3.5, abs=1e-3)
        if attrs['kind'] == 'cylinder' and attrs.get('offset'):
            assert attrs['radius'] == pytest.approx(10.0, abs=1e-3)
            assert attrs.get('offset') == pytest.approx(3.5, abs=1e-3)

    def test_two_trims_of_one_nested_offset_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_nested_offset_face(inner=1.5, outer=2.0)
        b = _offset_nested_offset_face(inner=1.5, outer=2.0)
        kind_a = occ_face_attrs(a)['kind']
        kind_b = occ_face_attrs(b)['kind']
        assert kind_a == kind_b
        if kind_a == 'cylinder':
            assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)


@pytest.mark.occ
class TestImportedOffsetNestedOffsetLeftoverIdentitySurvivesFillet:

    """Fillet of the imported nested-Offset leftover keeps the S1 name.

    Offset∘Offset of a canonic analytic is STEP-roundtrippable
    (OFFSET_SURFACE of a canonic). Leftover identity stays
    in-memory
    (``TestOccAttrsReadsOffsetNestedOffsetLeftoverAsAnalytic``).
    This class imports ``_write_shape_step`` of the leftover
    cylinder that STEP already transfers — never a
    FeatureEvaluator rebuild (that rebuild is the
    Housing.plane_0 trap). A single Offset of a cylinder is
    the Wave 150 leftover. Do **not** rebuild that offset-0
    leftover: Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0`` when a fresh solid from STEP
    poles replaced one authored plane.
    Do not invent grown radii. Opposite planes stay
    distinct. Plane-phantom 0 is untouched. Decision 9
    warn-and-write is untouched. DualBrep / CADFS stay
    parked. Not a redo of the five-analytic leftover
    stamps or #962 / #967 ellipse leftovers or #974 /
    #978 hyperbola leftovers or #987 / #993 parabola
    leftovers or #999 / #1005 bezier leftovers or
    #1011 / #1016 curve-bspline leftovers or #1022
    BezierSurface leftover or #1028 BSplineSurface leftover
    or #1035 canal leftover or #1040 pipe leftover or
    #1047 loft leftover.
    """

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset∘Offset leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_nested_offset_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_nested_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_nested_offset_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_nested_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_nested_offset_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        found = False
        for i, n0 in enumerate(caps):
            for n1 in caps[i + 1:]:
                if not same_surface_identity(pairs[n0], pairs[n1]):
                    found = True
                    break
            if found:
                break
        assert found, f'opposite caps must stay distinct; planes={list(pairs)}'


_PINNED_CLASSIFY: dict[int, dict] = {}


def _classify_pinned_depth(depth):
    """Classify one synthetic extrusion nest. Cached across depths.

    ``make`` / ``solid_equivalent`` always return None, so a test
    that only calls them cannot fail when classify drifts. This
    runs the real classifier on a duck-typed chain.
    """
    if not _PINNED_CLASSIFY:
        import subprocess
        import sys
        import textwrap
        from pathlib import Path

        script = textwrap.dedent(
            '''
            from tests.test_occ_attrs_nest_loop import (
                Extrusion, Face, install_fake_occ, nest,
            )
            install_fake_occ()
            from kenforma.export.step import (
                _classify_offset_nested_offset_other_face,
            )
            depths = (1, 2, 3, 45, 46, 50, 284, 285)
            for depth in depths:
                face = Face(nest(Extrusion(), depth))
                classified = _classify_offset_nested_offset_other_face(face)
                assert classified is not None, depth
                print(depth, classified['kind'], classified['offset'])
            '''
        )
        proc = subprocess.run(
            [sys.executable, '-c', script],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        for line in proc.stdout.splitlines():
            parts = line.split()
            if len(parts) != 3 or not parts[0].isdigit():
                continue
            _PINNED_CLASSIFY[int(parts[0])] = {
                'kind': parts[1],
                'offset': float(parts[2]),
            }
    return _PINNED_CLASSIFY[depth]


class TestOffsetNestedOffsetOtherLeftoverIdentity:

    """Offset∘Offset of an ``other`` leftover keeps the S1 name.

    Vendor STEP / ``MakeThickSolid`` may leave a nested
    ``OffsetSurface`` of an unclassified leftover
    (oblique circle extrusion, tilted-circle
    revolution): ``Housing.offset_N`` binds via leftover
    fields + combined leftover offset after
    RectangularTrimmed peel. Do **not** invent an
    analytic kind — Offset∘Offset of an other leftover
    is not a grown analytic. A single Offset of other
    is Wave 178 (#1125). Offset∘Offset of a
    five-analytic is Wave 166 (#1053). A circular
    cone is the Wave 148 leftover. Canal / pipe stay
    first-class. A fillet of the imported wall uses
    ``_write_shape_step`` of the sewn leftover — do
    **not** rebuild an offset-0 leftover (Wave 158
    laptop ``b0a1ff41`` dropped ``Housing.plane_0``).
    Other leftovers stay first-class. Opposite slab
    planes stay distinct.
    The leftover solid is STEP-roundtrippable
    (``MakePrism`` of an oblique half-disk). Offset of
    that leftover is treated as not STEP-roundtrippable
    for MakeFillet rims — #962 learned that trap on
    Offset(Extrusion(ellipse)); leftover identity stays
    in-memory so fillet-survival does not hand Offset
    rims to MakeFillet (Wave 146 laptop ``9a813254``).
    Fillet-survival uses ``_write_shape_step`` of the
    sewn leftover. Never ``_write_shape_step_with_faces``.
    No grown poles. No leftover stamp. No soft-skip.
    Not a redo of OffsetNestedOffsetLeftover (#1053),
    OffsetOtherLeftover (#1125),
    OffsetParabolicConeLeftover (#1119),
    OffsetHyperbolicConeLeftover (#1113),
    OffsetBezierSurfaceLeftover (#1022),
    OffsetParabolicCylinderLeftover (#1107),
    OffsetHyperbolicCylinderLeftover (#1100),
    OffsetEllipticCylinderLeftover (#1094),
    OffsetEllipticConeLeftover (#1089),
    OffsetConeLeftover (#944), OffsetCone (#913),
    OffsetCylinderLeftover (#956), OffsetPlaneLeftover
    (#947), OffsetSphere (#938), OffsetTorus (#931),
    OffsetRevolution (#922), or OffsetExtrusion (#915).
    DualBrep / CADFS stay parked. Decision 9
    warn-and-write is held.
    """

    def test_offset_of_a_nested_offset_other_keeps_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_nested_offset_other_attrs,
        )

        attrs = offset_nested_offset_other_attrs(_default_other_basis(), 3.5)
        assert attrs is not None
        assert attrs['kind'] == 'other'
        assert attrs['bbox'] == _DEFAULT_OTHER_LEFTOVER_BBOX
        assert attrs['offset'] == pytest.approx(3.5)

    def test_an_inward_nested_offset_is_still_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_nested_offset_other_attrs,
        )

        attrs = offset_nested_offset_other_attrs(_default_other_basis(), -3.5)
        assert attrs is not None
        assert attrs['kind'] == 'other'
        assert attrs['offset'] == pytest.approx(-3.5)

    def test_offset_zero_is_the_authored_leftover_not_a_rebuild(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_nested_offset_other_attrs,
        )

        # Wave 158 / #1005: do not rebuild an offset-0 leftover
        # (Housing.plane_0 trap). Identity stays the basis.
        assert offset_nested_offset_other_attrs(
            _default_other_basis(), 0.0) is None
        assert offset_nested_offset_other_attrs(
            _default_other_basis(), 1e-12) is None

    def test_a_named_leftover_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_nested_offset_other_attrs,
        )

        assert offset_nested_offset_other_attrs({
            'kind': 'parabolic_cone',
            'poles': _DEFAULT_PARABOLIC_CONE_POLES,
        }, 3.5) is None
        assert offset_nested_offset_other_attrs({
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 0.0, 1.0),
        }, 3.5) is None
        assert offset_nested_offset_other_attrs({
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'radius': 10.0,
        }, 3.5) is None
        assert offset_nested_offset_other_attrs({
            'kind': 'canal',
            'center': (0.0, 0.0, 0.0),
        }, 3.5) is None
        assert offset_nested_offset_other_attrs({
            'kind': 'pipe',
            'center': (0.0, 0.0, 0.0),
        }, 3.5) is None
        assert offset_nested_offset_other_attrs(
            _default_loft_basis(), 3.5) is None

    def test_wave_166_nested_analytic_still_refuses_an_other(self):
        from kenforma.drawing.binding.occ_attrs import offset_nested_offset_attrs

        assert offset_nested_offset_attrs(_default_other_basis(), 3.5) is None

    def test_wave_178_offset_other_is_not_this_nested_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_nested_offset_other_attrs,
            offset_other_attrs,
        )

        # Distinct function — Wave 178 Offset-other alone
        # replaces offset; Wave 179 combines an inner
        # leftover offset with the outer wrap.
        inner = offset_other_attrs(_default_other_basis(), 1.5)
        assert inner is not None
        assert inner['kind'] == 'other'
        assert inner['offset'] == pytest.approx(1.5)
        nested = offset_nested_offset_other_attrs(inner, 2.0)
        assert nested is not None
        assert nested['kind'] == 'other'
        assert nested['offset'] == pytest.approx(3.5)
        replaced = offset_other_attrs(inner, 2.0)
        assert replaced['offset'] == pytest.approx(2.0)

    def test_offset_identity_keeps_the_same_wall(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_nested_offset_other_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_nested_offset_other_attrs(_default_other_basis(), 3.5)
        right = offset_nested_offset_other_attrs(_default_other_basis(), 3.5)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_nested_offset_other_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_other_basis()
        left = offset_nested_offset_other_attrs(basis, 3.5)
        right = offset_nested_offset_other_attrs(basis, 4.5)
        assert left['kind'] == right['kind'] == 'other'
        assert not _attrs_same_surface(left, right)

    def test_a_nested_offset_wall_is_not_the_basis(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_nested_offset_other_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_other_basis()
        offset = offset_nested_offset_other_attrs(basis, 3.5)
        assert not _attrs_same_surface(basis, offset)

    def test_leftover_fields_keep_the_wall_across_bbox(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_nested_offset_other_attrs,
            other_circle_extrusion_leftover_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        leftover = other_circle_extrusion_leftover_attrs(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (4.0, 0.0, 12.0), 10.0)
        assert leftover is not None
        assert leftover['kind'] == 'other'
        assert leftover['leftover'] == 'extrusion'
        left = offset_nested_offset_other_attrs(dict(leftover, bbox=(
            0.0, 0.0, 0.0, 20.0, 16.0, 12.0)), 3.5)
        right = offset_nested_offset_other_attrs(dict(leftover, bbox=(
            1.0, 1.0, 1.0, 8.0, 7.0, 6.0)), 3.5)
        assert _attrs_same_surface(left, right)
        other_offset = offset_nested_offset_other_attrs(dict(leftover), 4.5)
        assert not _attrs_same_surface(left, other_offset)

    def test_canonicalize_refuses_an_analytic_rebuild(self):
        from kenforma.export.step import (
            _canonicalize_offset_nested_offset_other_faces,
            _classify_offset_nested_offset_other_face,
            _make_offset_nested_offset_other_solid,
            _solid_equivalent_to_offset_nested_offset_other_leftover,
        )

        assert _canonicalize_offset_nested_offset_other_faces(None) is None
        assert _classify_offset_nested_offset_other_face(None) is None
        assert _make_offset_nested_offset_other_solid(None) is None
        assert _solid_equivalent_to_offset_nested_offset_other_leftover(
            None, None) is None
        assert _solid_equivalent_to_offset_nested_offset_other_leftover(
            {}, None) is None
        assert _solid_equivalent_to_offset_nested_offset_other_leftover(
            {'kind': 'other', 'offset': 0.0},
            object()) is None
        classified = dict(_default_other_basis())
        classified['offset'] = 3.5
        offset0 = dict(classified, offset=0.0)
        assert _solid_equivalent_to_offset_nested_offset_other_leftover(
            classified, object()) is None
        assert _make_offset_nested_offset_other_solid(classified) is None
        assert _make_offset_nested_offset_other_solid(offset0) is None

    @pytest.mark.parametrize(
        'depth', (1, 2, 3, 45, 46, 50, 284, 285))
    def test_rebuild_stays_refused_at_pinned_depths(self, depth):
        """STEP does not swap the solid at the depths S6a pinned.

        ``solid_equivalent`` and ``make`` ignore ``depth`` and
        always return None, so those two calls cannot fail when
        classify changes. Classify is what depends on depth: an
        extrusion nest is ``other`` with offset ``0.25 * depth``.
        Depth 1 is the single wrap the nested handle misses; the
        face binder still reports ``other``.
        """
        from kenforma.export.step import (
            _make_offset_nested_offset_other_solid,
            _solid_equivalent_to_offset_nested_offset_other_leftover,
        )

        classified = {
            'kind': 'other',
            'offset': 0.25 * depth,
            'leftover': 'extrusion',
            'radius': 10.0,
        }
        solid = object()
        assert _solid_equivalent_to_offset_nested_offset_other_leftover(
            classified, solid) is None
        assert _make_offset_nested_offset_other_solid(classified) is None
        found = _classify_pinned_depth(depth)
        assert found['kind'] == 'other', (depth, found)
        assert found['offset'] == 0.25 * depth

    def test_canonicalize_returns_the_solid_when_occ_is_absent(
            self, monkeypatch):
        import builtins

        from kenforma.export.step import (
            _canonicalize_offset_nested_offset_other_faces,
        )

        real_import = builtins.__import__

        def guarded(name, globals=None, locals=None, fromlist=(), level=0):
            if name == 'OCC' or str(name).startswith('OCC.'):
                raise ImportError(name)
            return real_import(name, globals, locals, fromlist, level)

        monkeypatch.setattr(builtins, '__import__', guarded)
        solid = object()
        assert _canonicalize_offset_nested_offset_other_faces(solid) is solid
        assert _canonicalize_offset_nested_offset_other_faces(None) is None


@pytest.mark.occ
class TestOccAttrsReadsOffsetNestedOffsetOtherLeftoverAsOther:

    """In-memory Offset∘Offset of an other leftover: not stolen."""

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for nested Offset-of-other leftover attrs')

    def test_nested_offset_of_an_other_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_nested_offset_handle_as_analytic,
            _offset_nested_offset_other_handle_as_analytic,
            _other_leftover_kind,
            occ_face_attrs,
        )

        face = _offset_nested_offset_other_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] in ('other', 'offset', 'extrusion')
        assert attrs['kind'] != 'cylinder'
        assert attrs['kind'] != 'cone'
        assert attrs['kind'] != 'parabolic_cone'
        assert attrs['kind'] != 'hyperbolic_cone'
        assert attrs['kind'] != 'elliptic_cone'
        assert attrs['kind'] != 'bezier_surface'
        assert attrs['kind'] != 'canal'
        assert attrs['kind'] != 'pipe'
        assert attrs['kind'] != 'loft'
        stored = _face_geom_surface(face)
        # leftover_kind refuse — canal / pipe Offset-iso
        # must not steal this leftover (laptop 3dd75479).
        assert _other_leftover_kind(stored) == 'other'
        # Wave 166 nested analytic Offset refuses other.
        assert _offset_nested_offset_handle_as_analytic(stored) is None
        # pythonocc Geom_OffsetSurface(Offset, δ) composes
        # into one wrap (combined offset). Vendor STEP may
        # keep Offset∘Offset; Wave 179 handle fires then.
        handled = _offset_nested_offset_other_handle_as_analytic(stored)
        if handled is not None:
            assert handled['kind'] == 'other'
            assert handled.get('offset') == pytest.approx(3.5, abs=1e-3)
            assert handled.get('leftover') == 'extrusion'
            assert handled.get('radius') == pytest.approx(10.0, abs=1e-3)
        if attrs['kind'] == 'other' and attrs.get('offset'):
            assert attrs.get('offset') == pytest.approx(3.5, abs=1e-3)

    def test_two_trims_of_one_offset_wall_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import same_surface_identity

        a = _offset_nested_offset_other_face(inner=1.5, outer=2.0,
                                             umax=1.8, vmax=0.7)
        b = _offset_nested_offset_other_face(inner=1.5, outer=2.0)
        kind_a = occ_face_attrs(a)['kind']
        kind_b = occ_face_attrs(b)['kind']
        assert kind_a == kind_b
        assert kind_a != 'canal'
        assert kind_a != 'pipe'
        if kind_a == 'other':
            from kenforma.geometry.step_import import _attrs_same_surface
            assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)


@pytest.mark.occ
class TestImportedOffsetNestedOffsetOtherLeftoverIdentitySurvivesFillet:

    """Fillet of the imported nested Offset-of-other leftover keeps the S1 name.

    The leftover solid is STEP-roundtrippable (``MakePrism``
    of an oblique half-disk). Offset of that leftover is
    treated as not STEP-roundtrippable for MakeFillet rims
    — #962 trap. Leftover identity stays in-memory
    (``TestOccAttrsReadsOffsetNestedOffsetOtherLeftoverAsOther``).
    This class imports ``_write_shape_step`` of the sewn
    leftover that STEP already transfers — never a
    FeatureEvaluator rebuild (that rebuild is the
    Housing.plane_0 trap). A circular cylinder is the
    Wave 150 leftover. Offset∘Offset of a five-analytic
    is Wave 166. A single Offset of other is Wave 178.
    Do **not** rebuild that offset-0 leftover: Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0`` when a
    fresh solid from STEP poles replaced one authored
    plane. Do not invent an analytic kind. Opposite
    planes stay distinct. Plane-phantom 0 is untouched.
    Decision 9 warn-and-write is untouched. DualBrep /
    CADFS stay parked. Not a redo of #1053 nested
    analytic Offset or #1125 Offset-other alone. No
    soft-skip.
    """

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported nested Offset-of-other leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_nested_offset_other_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_nested_other_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        # Convex oblique half-disk prism. Tiny radii —
        # Wave 175 right-angle recess lesson.
        part.fillet(part.named_face(wall), radius=0.15 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_nested_offset_other_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_nested_other_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.10 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_nested_offset_other_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        found = False
        for i, n0 in enumerate(caps):
            for n1 in caps[i + 1:]:
                if not same_surface_identity(pairs[n0], pairs[n1]):
                    found = True
                    break
            if found:
                break
        assert found, f'opposite caps must stay distinct; planes={list(pairs)}'


class TestOffsetTripleNestedOffsetOtherLeftoverIdentity:

    """Offset∘Offset∘Offset of an ``other`` leftover keeps the S1 name.

    Vendor STEP / ``MakeThickSolid`` may leave a triple-nested
    ``OffsetSurface`` of an unclassified leftover
    (oblique circle extrusion, tilted-circle
    revolution): ``Housing.offset_N`` binds via leftover
    fields + combined leftover offset after
    RectangularTrimmed peel. Do **not** invent an
    analytic kind — ≥3 Offset wraps of an other leftover
    is not a grown analytic. A single Offset of other
    is Wave 178 (#1125). Offset∘Offset of other is
    Wave 179 (#1130). Offset∘Offset of a five-analytic
    is Wave 166 (#1053). A circular cone is the Wave
    148 leftover. Canal / pipe stay first-class. A
    fillet of the imported wall uses
    ``_write_shape_step`` of the sewn leftover — do
    **not** rebuild an offset-0 leftover (Wave 158
    laptop ``b0a1ff41`` dropped ``Housing.plane_0``).
    Other leftovers stay first-class. Opposite slab
    planes stay distinct.
    The leftover solid is STEP-roundtrippable
    (``MakePrism`` of an oblique half-disk). Offset of
    that leftover is treated as not STEP-roundtrippable
    for MakeFillet rims — #962 learned that trap on
    Offset(Extrusion(ellipse)); leftover identity stays
    in-memory so fillet-survival does not hand Offset
    rims to MakeFillet (Wave 146 laptop ``9a813254``).
    Fillet-survival uses ``_write_shape_step`` of the
    sewn leftover. Never ``_write_shape_step_with_faces``.
    No grown poles. No leftover stamp. No soft-skip.
    Not a redo of OffsetNestedOffsetOtherLeftover
    (#1130), OffsetOtherLeftover (#1125),
    OffsetNestedOffsetLeftover (#1053),
    OffsetParabolicConeLeftover (#1119),
    OffsetHyperbolicConeLeftover (#1113),
    OffsetBezierSurfaceLeftover (#1022),
    OffsetParabolicCylinderLeftover (#1107),
    OffsetHyperbolicCylinderLeftover (#1100),
    OffsetEllipticCylinderLeftover (#1094),
    OffsetEllipticConeLeftover (#1089),
    OffsetConeLeftover (#944), OffsetCone (#913),
    OffsetCylinderLeftover (#956), OffsetPlaneLeftover
    (#947), OffsetSphere (#938), OffsetTorus (#931),
    OffsetRevolution (#922), or OffsetExtrusion (#915).
    DualBrep / CADFS stay parked. Decision 9
    warn-and-write is held.
    """

    def test_combined_nested_offsets_compose_across_three_wraps(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_nested_offset_other_attrs,
            offset_other_attrs,
        )

        # One attrs function composes every further wrap.
        # Wave 178 Offset-other alone replaces offset.
        inner = offset_other_attrs(_default_other_basis(), 1.0)
        assert inner is not None
        assert inner['kind'] == 'other'
        assert inner['offset'] == pytest.approx(1.0)
        nested = offset_nested_offset_other_attrs(inner, 1.5)
        assert nested is not None
        assert nested['kind'] == 'other'
        assert nested['offset'] == pytest.approx(2.5)
        triple = offset_nested_offset_other_attrs(nested, 2.0)
        assert triple is not None
        assert triple['kind'] == 'other'
        assert triple['offset'] == pytest.approx(4.5)
        replaced = offset_other_attrs(nested, 2.0)
        assert replaced['offset'] == pytest.approx(2.0)

    def test_wave_179_nested_other_is_not_this_triple_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_nested_offset_other_attrs,
        )

        two = offset_nested_offset_other_attrs(_default_other_basis(), 3.5)
        assert two is not None
        assert two['offset'] == pytest.approx(3.5)
        # A further wrap adds. The retired per-depth name was
        # this same function.
        triple = offset_nested_offset_other_attrs(two, 1.0)
        assert triple is not None
        assert triple['kind'] == 'other'
        assert triple['offset'] == pytest.approx(4.5)


@pytest.mark.occ
class TestOccAttrsReadsOffsetTripleNestedOffsetOtherLeftoverAsOther:

    """In-memory Offset∘Offset∘Offset of an other leftover: not stolen."""

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for triple-nested Offset-of-other leftover attrs')

    def test_triple_nested_offset_of_an_other_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_nested_offset_handle_as_analytic,
            _offset_nested_offset_other_handle_as_analytic,
            _other_leftover_kind,
            occ_face_attrs,
        )

        face = _offset_triple_nested_offset_other_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] in ('other', 'offset', 'extrusion')
        assert attrs['kind'] != 'cylinder'
        assert attrs['kind'] != 'cone'
        assert attrs['kind'] != 'parabolic_cone'
        assert attrs['kind'] != 'hyperbolic_cone'
        assert attrs['kind'] != 'elliptic_cone'
        assert attrs['kind'] != 'bezier_surface'
        assert attrs['kind'] != 'canal'
        assert attrs['kind'] != 'pipe'
        assert attrs['kind'] != 'loft'
        stored = _face_geom_surface(face)
        # leftover_kind refuse — canal / pipe Offset-iso
        # must not steal this leftover (laptop 3dd75479).
        assert _other_leftover_kind(stored) == 'other'
        # Wave 166 nested analytic Offset refuses other.
        assert _offset_nested_offset_handle_as_analytic(stored) is None
        # pythonocc Geom_OffsetSurface(Offset, δ) may compose
        # into one wrap (combined offset). Vendor STEP may
        # keep Offset∘Offset∘Offset. The peel loop (any depth
        # >= 2) binds a true 3-wrap as other. There is no
        # exact-depth name left to disagree with it.
        nested = _offset_nested_offset_other_handle_as_analytic(stored)
        # Real OCC collapses Offset∘Offset∘Offset to one wrap, so
        # the depth>=2 handle misses. A returned nest would be a
        # failure, not a second success path.
        assert nested is None
        if attrs['kind'] == 'other' and attrs.get('offset'):
            assert attrs.get('offset') == pytest.approx(4.5, abs=1e-3)

