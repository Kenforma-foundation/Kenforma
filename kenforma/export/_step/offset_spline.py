"""Offset leftover canonicalization for Bezier/BSpline/pipe/loft."""

from __future__ import annotations

from kenforma.export._step.offset_analytic import _any_perp3, _face_from_plane_wire, _make_prism_solid_from_face, _make_revol_solid_from_face, _offset_closed_wire
from kenforma.export._step.offset_common import _stored_is_unsafe_offset_or_bspline


def _stored_extrusion_basis_is_bspline(stored) -> bool:
    """True when a leftover extrusion's basis is a STEP BSpline.

    Wave 157 laptop ``4fe45923``: STEP of a bezier+chord
    prism keeps ``SurfaceOfLinearExtrusion`` (the wrap is
    not Offset / BSpline) but stores the leftover bezier
    as a single-span BSpline of the same poles. The wrap
    looks fillet-safe; MakeFillet then loses
    ``Housing.extrusion_0``. That basis is this leftover,
    not a grown bezier.
    """
    if stored is None:
        return False
    from kenforma.drawing.binding.occ_attrs import (
        _downcast_extrusion_surface,
        _geom_dynamic_name,
        _peel_trimmed_curve,
        _peel_trimmed_surface,
    )

    peeled = _peel_trimmed_surface(stored)
    ext = _downcast_extrusion_surface(peeled)
    if ext is None:
        return False
    getter = getattr(ext, 'BasisCurve', None)
    if not callable(getter):
        return False
    try:
        curve = getter()
    except Exception:
        return False
    curve = _peel_trimmed_curve(curve)
    name = _geom_dynamic_name(curve)
    if not name:
        name = type(curve).__name__ if curve is not None else ''
    return bool(name and 'BSpline' in name)


def _classify_offset_extruded_bezier_face(face):
    """Extruded-bezier attrs of an Offset leftover face, or ``None``.

    Five-analytic leftovers stay on their Wave 146–150 paths.
    Ellipse leftovers stay on the #962 / #967 paths. Hyperbola
    leftovers stay on the #974 / #978 paths. Parabola leftovers
    stay on the #987 / #993 paths. A clean Geom_BezierCurve
    extrusion (already MakePrism of the leftover) is
    fillet-safe and left alone. A leftover whose basis
    STEP stored as a single-span BSpline is swapped — that
    is the Wave 157 laptop bind of ``Housing.extrusion_0``.
    A clean Extrusion of OffsetCurve (already the Wave 157
    MakePrism) is fillet-safe and left alone. #915 classified
    Offset of a line / circle extrusion leftover; this
    walker is the leftover fillet-safe swap of the bezier
    case, not a redo.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_extruded_bezier_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_extruded_bezier_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'extruded_bezier':
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > 1e-9 and _stored_is_unsafe_offset_or_bspline(stored):
            return _attach_bezier_u_span(found, face)
    # Laptop 4fe45923: wrap is a clean extrusion, basis is
    # the leftover bezier stored as BSpline. Swap that
    # leftover for a fresh MakePrism of Geom_BezierCurve
    # plus a closing chord. Do not invent grown poles.
    if _stored_extrusion_basis_is_bspline(stored):
        try:
            attrs = occ_face_attrs(face)
        except Exception:
            attrs = found if found is not None else None
        if attrs is None or attrs.get('kind') != 'extruded_bezier':
            attrs = found
        if attrs is not None and attrs.get('kind') == 'extruded_bezier':
            return _attach_bezier_u_span(attrs, face)
    if not _stored_is_unsafe_offset_or_bspline(stored):
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is None or attrs.get('kind') != 'extruded_bezier':
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return _attach_bezier_u_span(attrs, face)


def _attach_bezier_u_span(attrs, face):
    """Copy leftover UV onto classified attrs. Identity ignores it."""
    if attrs is None:
        return None
    out = dict(attrs)
    try:
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        adapt = BRepAdaptor_Surface(face)
        out['umin'] = float(adapt.FirstUParameter())
        out['umax'] = float(adapt.LastUParameter())
    except Exception:
        pass
    return out


def _canonicalize_offset_extruded_bezier_faces(solid):
    """Swap Offset(Extrusion(bezier)) leftovers for MakePrism.

    Wave 157: ``MakeFillet.Add`` on Offset(BSpline) rims is
    the same class as Wave 146 laptop ``9a813254``. Never
    feed that rim to MakeFillet. Swap only the extruded-
    bezier leftover for a fresh ``MakePrism`` of the
    leftover ``OffsetCurve`` plus a closing chord — or,
    when STEP stored the leftover bezier as a single-span
    BSpline basis (laptop ``4fe45923``), a fresh
    ``Geom_BezierCurve`` plus a closing chord. Do not
    invent grown poles. Five-analytic leftovers stay
    first-class (#956 ``MakeCylinder``, #947 ``MakeBox``,
    #944 ``MakeCone``, #938 ``MakeSphere``, #931
    ``MakeTorus``, #922 ``MakeCylinder``). Ellipse leftovers
    stay on #962 ``MakePrism`` / #967 ``MakeRevol``.
    Hyperbola leftovers stay on #974 ``MakePrism`` /
    #978 ``MakeRevol``. Parabola leftovers stay on
    #987 ``MakePrism`` / #993 ``MakeRevol``. Never
    UpdateFace an extruded-bezier leftover.
    """
    if solid is None:
        return None
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return solid
    classified = None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        found = _classify_offset_extruded_bezier_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    replacement = _prism_solid_equivalent_to_offset_extruded_bezier_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _prism_solid_equivalent_to_offset_extruded_bezier_leftover(
        classified, solid):
    """``MakePrism`` of the leftover OffsetCurve — never Offset rims.

    ``UpdateFace`` of a STEP-read Offset(Extrusion(bezier))
    leftover keeps the leftover's p-curves; MakeFillet.Add
    then fails the same way Wave 146 laptop ``9a813254``
    failed on Offset(Torus). A fresh MakePrism of the
    leftover offset curve plus a closing chord is
    fillet-safe. A leftover whose basis STEP stored as
    a single-span BSpline (offset 0) is the same swap —
    Wave 157 laptop ``4fe45923`` lost ``Housing.extrusion_0``
    when MakeFillet saw that BSpline basis. Identity
    still matches the imported ``Housing.offset_N`` /
    ``Housing.extrusion_N`` via the basis bezier + leftover
    offset. Five-analytic leftovers, ellipse leftovers,
    hyperbola leftovers, and parabola leftovers return
    ``None`` so those paths stay first-class. Opposite
    slab planes stay distinct. Do not invent grown poles.
    Never UpdateFace a leftover.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'extruded_bezier':
        return None
    try:
        float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    span = _extruded_bezier_cap_span(classified, solid)
    if span is None:
        return None
    origin, height = span
    if height <= 1e-6:
        return None
    return _make_offset_bezier_prism_solid(classified, origin, height)


def _bezier_from_poles(poles, weights):
    """``Geom_BezierCurve`` from leftover poles, or ``None``."""
    try:
        from OCC.Core.Geom import Geom_BezierCurve
        from OCC.Core.TColgp import TColgp_Array1OfPnt
        from OCC.Core.gp import gp_Pnt
    except ImportError:
        return None
    try:
        pts = [tuple(float(c) for c in p) for p in poles]
        wts = [float(w) for w in weights]
    except (TypeError, ValueError):
        return None
    n = len(pts)
    if n < 2 or n != len(wts) or any(len(p) != 3 for p in pts):
        return None
    try:
        arr = TColgp_Array1OfPnt(1, n)
        for i, p in enumerate(pts, 1):
            arr.SetValue(i, gp_Pnt(*p))
    except Exception:
        return None
    rational = any(abs(w - 1.0) > 1e-12 for w in wts)
    if rational:
        try:
            from OCC.Core.TColStd import TColStd_Array1OfReal
            warr = TColStd_Array1OfReal(1, n)
            for i, w in enumerate(wts, 1):
                warr.SetValue(i, w)
            return Geom_BezierCurve(arr, warr)
        except Exception:
            return None
    try:
        return Geom_BezierCurve(arr)
    except Exception:
        return None


def _bezier_chord_wire(poles, weights):
    """Open bezier + closing chord — a closed planar wire."""
    try:
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeWire,
        )
    except ImportError:
        return None
    curve = _bezier_from_poles(poles, weights)
    if curve is None:
        return None
    try:
        u1 = float(curve.FirstParameter())
        u2 = float(curve.LastParameter())
    except Exception:
        u1, u2 = 0.0, 1.0
    try:
        edge = BRepBuilderAPI_MakeEdge(curve, u1, u2).Edge()
    except Exception:
        try:
            edge = BRepBuilderAPI_MakeEdge(curve).Edge()
        except Exception:
            return None
    try:
        # Endpoints from the leftover curve. pythonocc has no
        # TopExp class on OCC.Core.TopExp (#974 laptop).
        chord = BRepBuilderAPI_MakeEdge(
            curve.Value(float(u1)), curve.Value(float(u2))).Edge()
        wire = BRepBuilderAPI_MakeWire(edge, chord).Wire()
    except Exception:
        return None
    return wire


def _offset_curve_bezier_wire(poles, weights, axis_dir, offset_mm, u1=None,
                              u2=None):
    """``Geom_OffsetCurve`` of the leftover bezier plus a closing chord."""
    try:
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeWire,
        )
        from OCC.Core.Geom import Geom_OffsetCurve, Geom_TrimmedCurve
        from OCC.Core.gp import gp_Dir
    except ImportError:
        return None
    curve = _bezier_from_poles(poles, weights)
    if curve is None:
        return None
    try:
        first = float(curve.FirstParameter()) if u1 is None else float(u1)
        last = float(curve.LastParameter()) if u2 is None else float(u2)
    except Exception:
        first, last = 0.0, 1.0
    try:
        off = Geom_OffsetCurve(curve, float(offset_mm), gp_Dir(*axis_dir))
    except TypeError:
        try:
            off = Geom_OffsetCurve(
                curve, float(offset_mm), gp_Dir(*axis_dir), True)
        except Exception:
            return None
    except Exception:
        return None
    try:
        trimmed = Geom_TrimmedCurve(off, first, last)
    except Exception:
        trimmed = off
    edge = None
    for maker in (
        lambda: BRepBuilderAPI_MakeEdge(trimmed),
        lambda: BRepBuilderAPI_MakeEdge(off, first, last),
        lambda: BRepBuilderAPI_MakeEdge(off),
    ):
        try:
            mk = maker()
        except Exception:
            continue
        try:
            if hasattr(mk, 'IsDone') and not mk.IsDone():
                continue
        except Exception:
            pass
        try:
            edge = mk.Edge()
            break
        except Exception:
            continue
    if edge is None:
        return None
    try:
        sample = trimmed if trimmed is not None else off
        # Endpoints from the leftover OffsetCurve. pythonocc
        # has no TopExp class on OCC.Core.TopExp (#974
        # laptop). Same Geom.Value path as the
        # bezier+chord leftover disk.
        chord = BRepBuilderAPI_MakeEdge(
            sample.Value(float(first)), sample.Value(float(last))).Edge()
        wire = BRepBuilderAPI_MakeWire(edge, chord).Wire()
    except Exception:
        return None
    try:
        if not wire.Closed():
            wire.Closed(True)
    except Exception:
        pass
    return wire


def _make_offset_bezier_prism_solid(classified, origin, height):
    """``BRepPrimAPI_MakePrism`` of the leftover offset bezier+chord.

    Same class as #987 ``MakePrism`` / #974 ``MakePrism`` /
    #962 ``MakePrism`` / #956 ``MakeCylinder``: a fresh
    Make* of the leftover span, not sew-of-MakeFace rims
    and not ``MakePrism.Solid()``. Peel the rectangular
    trim on classify; this builder only sees the leftover
    bezier + offset + cap span. Opposite caps stay
    distinct. Prefer ``Geom_OffsetCurve`` of the bezier
    (fillet-safe leftover identity). Never ``UpdateFace`` an
    Offset(Extrusion(bezier)) leftover onto this prism:
    #962 learned Offset of an ellipse leftover is not
    STEP-roundtrippable — do not invent that trap here.
    """
    if classified is None or origin is None or height is None:
        return None
    if not isinstance(classified, dict):
        return None
    try:
        loc = tuple(float(c) for c in origin)
        axis = tuple(float(c) for c in classified['axis'])
        poles = [tuple(float(c) for c in p) for p in classified['poles']]
        weights = [float(w) for w in classified['weights']]
        offset = float(classified.get('offset') or 0.0)
        h = float(height)
    except (KeyError, TypeError, ValueError):
        return None
    try:
        u1 = classified.get('umin')
        u2 = classified.get('umax')
        u1 = None if u1 is None else float(u1)
        u2 = None if u2 is None else float(u2)
    except (TypeError, ValueError):
        u1, u2 = None, None
    if (len(loc) != 3 or len(axis) != 3 or len(poles) < 2
            or len(poles) != len(weights) or h <= 1e-6):
        return None
    import math
    ax_len = math.sqrt(sum(c * c for c in axis))
    if ax_len <= 1e-12:
        return None
    axis = tuple(c / ax_len for c in axis)
    # Shift leftover poles onto the recovered cap station.
    try:
        first = poles[0]
        along = sum((first[i] - loc[i]) * axis[i] for i in range(3))
        poles = [
            tuple(p[i] - along * axis[i] for i in range(3)) for p in poles
        ]
    except (TypeError, ValueError, IndexError):
        return None
    try:
        from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt, gp_Vec
    except ImportError:
        return None
    plane = gp_Pln(gp_Pnt(*loc), gp_Dir(*axis))
    vec = gp_Vec(*(c * h for c in axis))
    # Offset 0 is the Wave 157 laptop swap of a leftover
    # bezier that STEP stored as BSpline — fresh
    # Geom_BezierCurve + chord, not a grown bezier.
    if abs(offset) <= 1e-9:
        off_wire = _bezier_chord_wire(poles, weights)
    else:
        off_wire = _offset_curve_bezier_wire(
            poles, weights, axis, offset, u1, u2)
        if off_wire is None:
            basis = _bezier_chord_wire(poles, weights)
            off_wire = _offset_closed_wire(basis, offset)
    if off_wire is None:
        return None
    face = _face_from_plane_wire(plane, off_wire)
    if face is None:
        return None
    return _make_prism_solid_from_face(face, vec)


def _extruded_bezier_cap_span(classified, solid):
    """``(origin, height)`` from leftover + canonic cap planes.

    Cap stations are the leftover planes whose normals align
    with the pull. Opposite discs stay distinct. Missing
    wraps or fewer than two caps return ``None`` so the
    sandbox can pin the refuse.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'extruded_bezier':
        return None
    try:
        axis = tuple(float(c) for c in classified['axis'])
        point = tuple(float(c) for c in classified['center'])
    except (KeyError, TypeError, ValueError):
        return None
    if len(axis) != 3 or len(point) != 3:
        return None
    import math
    ax_len = math.sqrt(sum(c * c for c in axis))
    if ax_len <= 1e-12:
        return None
    axis = tuple(c / ax_len for c in axis)
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
    except ImportError:
        return None
    stations = []
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        try:
            attrs = occ_face_attrs(face)
        except Exception:
            continue
        if attrs.get('kind') != 'plane':
            continue
        loc = attrs.get('point')
        if loc is None:
            continue
        try:
            pt = tuple(float(c) for c in loc)
        except (TypeError, ValueError):
            continue
        if len(pt) != 3:
            continue
        stations.append(sum((pt[i] - point[i]) * axis[i] for i in range(3)))
    if len(stations) < 2:
        return None
    lo, hi = min(stations), max(stations)
    height = hi - lo
    if height <= 1e-6:
        return None
    origin = tuple(point[i] + lo * axis[i] for i in range(3))
    return origin, height


def _stored_revolution_basis_is_bspline(stored) -> bool:
    """True when a leftover revolution's basis is a STEP BSpline.

    Wave 157 laptop ``4fe45923`` / Wave 158: STEP of a
    bezier+chord revolve keeps ``SurfaceOfRevolution``
    (the wrap is not Offset / BSpline) but stores the
    leftover bezier as a single-span BSpline of the same
    poles. The wrap looks fillet-safe; MakeFillet then
    loses ``Housing.revolution_0``. That basis is this
    leftover, not a grown bezier.
    """
    if stored is None:
        return False
    from kenforma.drawing.binding.occ_attrs import (
        _downcast_revolution_surface,
        _geom_dynamic_name,
        _peel_trimmed_curve,
        _peel_trimmed_surface,
    )

    peeled = _peel_trimmed_surface(stored)
    rev = _downcast_revolution_surface(peeled)
    if rev is None:
        return False
    getter = getattr(rev, 'BasisCurve', None)
    if not callable(getter):
        return False
    try:
        curve = getter()
    except Exception:
        return False
    curve = _peel_trimmed_curve(curve)
    name = _geom_dynamic_name(curve)
    if not name:
        name = type(curve).__name__ if curve is not None else ''
    return bool(name and 'BSpline' in name)


def _classify_offset_revolved_bezier_face(face):
    """Revolved-bezier attrs of an Offset leftover face, or ``None``.

    Five-analytic leftovers stay on their Wave 146–150 paths.
    Ellipse leftovers stay on the #962 / #967 paths. Hyperbola
    leftovers stay on the #974 / #978 paths. Parabola leftovers
    stay on the #987 / #993 paths. An extruded-bezier leftover
    stays on the #999 path. A clean Geom_BezierCurve revolution
    (already MakeRevol of the leftover) is fillet-safe and
    left alone. A leftover whose basis STEP stored as a
    single-span BSpline is still this leftover — honesty
    stays in ``occ_face_attrs`` so ``Housing.revolution_0``
    binds — but do **not** rebuild that offset-0 solid.
    Wave 158 laptop ``b0a1ff41``: swapping the authored
    2π/3 meridians for a fresh MakeRevol from STEP poles
    (often reported on the end station) dropped
    ``Housing.plane_0``. Opposite meridians stay on the
    leftover (#967 / #931 class). A clean Revolution of
    OffsetCurve (already the Wave 158 MakeRevol) is
    fillet-safe and left alone. #922 classified Offset
    of a circle / line revolution leftover; this walker
    is the leftover fillet-safe swap of the Offset
    bezier case, not a redo.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_revolved_bezier_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_revolved_bezier_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'revolved_bezier':
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > 1e-9 and _stored_is_unsafe_offset_or_bspline(stored):
            return _attach_bezier_u_span(found, face)
    # Wave 158 laptop b0a1ff41: a clean revolution whose
    # leftover bezier STEP stored as BSpline must not
    # rebuild the solid. Honesty keeps Housing.revolution_0;
    # a full-solid swap lost Housing.plane_0. Do not invent
    # grown poles. Opposite meridians stay authored.
    if not _stored_is_unsafe_offset_or_bspline(stored):
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is None or attrs.get('kind') != 'revolved_bezier':
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return _attach_bezier_u_span(attrs, face)


def _canonicalize_offset_revolved_bezier_faces(solid):
    """Swap Offset(Revolution(bezier)) leftovers for MakeRevol.

    Wave 158: ``MakeFillet.Add`` on Offset(BSpline) rims is
    the same class as Wave 146 laptop ``9a813254``. Never
    feed that rim to MakeFillet. Swap only the revolved-
    bezier leftover for a fresh ``MakeRevol`` of the
    leftover ``OffsetCurve`` plus a closing chord. Do
    **not** rebuild an offset-0 leftover whose basis
    STEP stored as a single-span BSpline — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0`` when
    that swap replaced the authored meridians. Honesty
    stays in ``occ_face_attrs``. Do not
    invent grown poles. Five-analytic leftovers stay
    first-class (#956 ``MakeCylinder``, #947 ``MakeBox``,
    #944 ``MakeCone``, #938 ``MakeSphere``, #931
    ``MakeTorus``, #922 ``MakeCylinder``). Ellipse leftovers
    stay on #962 ``MakePrism`` / #967 ``MakeRevol``.
    Hyperbola leftovers stay on #974 ``MakePrism`` /
    #978 ``MakeRevol``. Parabola leftovers stay on
    #987 ``MakePrism`` / #993 ``MakeRevol``. The Wave
    157 extruded-bezier leftover stays on ``MakePrism``.
    Never UpdateFace a revolved-bezier leftover.
    """
    if solid is None:
        return None
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return solid
    classified = None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        found = _classify_offset_revolved_bezier_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    replacement = _revol_solid_equivalent_to_offset_revolved_bezier_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _revol_solid_equivalent_to_offset_revolved_bezier_leftover(
        classified, solid):
    """``MakeRevol`` of the leftover OffsetCurve — never Offset rims.

    ``UpdateFace`` of a STEP-read Offset(Revolution(bezier))
    leftover keeps the leftover's p-curves; MakeFillet.Add
    then fails the same way Wave 146 laptop ``9a813254``
    failed on Offset(Torus). A fresh MakeRevol of the
    leftover offset curve plus a closing chord is
    fillet-safe. A leftover whose basis STEP stored as
    a single-span BSpline (offset 0) is **not** rebuilt
    — Wave 158 laptop ``b0a1ff41`` lost ``Housing.plane_0``
    when a fresh MakeRevol from STEP poles replaced one
    authored meridian. Identity still
    matches the imported ``Housing.offset_N`` /
    ``Housing.revolution_N`` via the basis bezier + leftover
    offset. Five-analytic leftovers, ellipse leftovers,
    hyperbola leftovers, parabola leftovers, and the Wave
    157 extruded-bezier leftover return ``None`` so those
    paths stay first-class. Opposite meridian planes stay
    distinct — prefer UV / meridians, then a 2π/3 default.
    A π sector puts opposite meridians on one infinite
    plane (laptop #967). Do not invent grown poles.
    Never UpdateFace a leftover.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'revolved_bezier':
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    span = _revolved_bezier_meridian_span(classified, solid)
    if span is None:
        import math
        try:
            axis = tuple(float(c) for c in classified['axis'])
        except (KeyError, TypeError, ValueError):
            return None
        span = (2.0 * math.pi / 3.0, _any_perp3(axis))
    if span is None:
        return None
    angle, x_dir = span
    if angle <= 1e-6:
        return None
    return _make_offset_bezier_revol_solid(classified, angle, x_dir)


def _revolved_bezier_meridian_span(classified, solid):
    """``(angle_rad, x_dir)`` from leftover meridian planes.

    Meridians are leftover planes that contain the revolution
    axis. A π pair puts opposite caps on one infinite
    plane — after STEP they can share identity (laptop
    #967, same class as #931/#922/#947). Construction
    and the default stay at 2π/3 so those leftovers
    stay distinct. Missing wraps or fewer than two
    meridians return ``None`` so the sandbox can pin
    the refuse. Never invent a plane (plane-phantom 0).
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'revolved_bezier':
        return None
    try:
        axis = tuple(float(c) for c in classified['axis'])
        point = tuple(float(c) for c in classified.get(
            'axis_point', classified.get('center')))
    except (KeyError, TypeError, ValueError):
        return None
    if len(axis) != 3 or len(point) != 3:
        return None
    import math
    ax_len = math.sqrt(sum(c * c for c in axis))
    if ax_len <= 1e-12:
        return None
    axis = tuple(c / ax_len for c in axis)
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
    except ImportError:
        return None
    meridians = []
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        try:
            attrs = occ_face_attrs(face)
        except Exception:
            continue
        if attrs.get('kind') != 'plane':
            continue
        normal = attrs.get('normal')
        loc = attrs.get('point')
        if normal is None or loc is None:
            continue
        try:
            nrm = tuple(float(c) for c in normal)
            pt = tuple(float(c) for c in loc)
        except (TypeError, ValueError):
            continue
        if len(nrm) != 3 or len(pt) != 3:
            continue
        n_len = math.sqrt(sum(c * c for c in nrm))
        if n_len <= 1e-12:
            continue
        nrm = tuple(c / n_len for c in nrm)
        # Meridian: plane contains the axis (normal ⟂ axis)
        # and the axis line lies in the plane.
        if abs(sum(nrm[i] * axis[i] for i in range(3))) > 1e-6:
            continue
        along = sum((pt[i] - point[i]) * axis[i] for i in range(3))
        closest = tuple(point[i] + along * axis[i] for i in range(3))
        if math.sqrt(sum((pt[i] - closest[i]) ** 2 for i in range(3))) > 1e-3:
            if abs(sum((point[i] - pt[i]) * nrm[i] for i in range(3))) > 1e-3:
                continue
        meridians.append(nrm)
    if len(meridians) < 2:
        return None
    n0 = meridians[0]
    n1 = None
    for candidate in meridians[1:]:
        aligned = abs(abs(sum(n0[i] * candidate[i] for i in range(3))) - 1.0)
        if aligned > 1e-6 or sum(n0[i] * candidate[i] for i in range(3)) < 0.0:
            n1 = candidate
            break
    if n1 is None:
        return None
    cosine = max(-1.0, min(1.0, sum(n0[i] * n1[i] for i in range(3))))
    angle = math.acos(cosine)
    if angle <= 1e-3:
        return None
    if abs(angle - math.pi) < 0.05:
        # Opposite meridians on one infinite plane — a π
        # reconstruction collapses leftover identity
        # (laptop #967). Fall through to the 2π/3 default.
        return None
    if angle < math.pi / 2.0:
        # Acute pair is the flipped-normal supplement of
        # a 2π/3 leftover (laptop #967 class). Rebuilding
        # that 60° sector drops one authored meridian
        # (Wave 158 ``Housing.plane_0``). Fall through
        # to the 2π/3 default.
        return None
    x_dir = (
        axis[1] * n0[2] - axis[2] * n0[1],
        axis[2] * n0[0] - axis[0] * n0[2],
        axis[0] * n0[1] - axis[1] * n0[0],
    )
    x_len = math.sqrt(sum(c * c for c in x_dir))
    if x_len <= 1e-12:
        return None
    return angle, tuple(c / x_len for c in x_dir)


def _make_offset_bezier_revol_solid(classified, angle, x_dir):
    """``BRepPrimAPI_MakeRevol`` of the leftover offset bezier+chord.

    Same class as #993 ``MakeRevol`` / #999 ``MakePrism``:
    a fresh Make* of the leftover span, not sew-of-MakeFace
    rims and not ``MakeRevol.Solid()``. Peel the rectangular
    trim on classify; this builder only sees the leftover
    bezier + offset + meridian span. Opposite caps stay
    distinct. Prefer ``Geom_OffsetCurve`` of the bezier
    (fillet-safe leftover identity). An offset-0 leftover
    whose basis STEP stored as a single-span BSpline is
    not rebuilt here — that swap lost ``Housing.plane_0``
    (Wave 158 laptop). Never ``UpdateFace`` an
    Offset(Revolution(bezier)) leftover onto this revolve:
    #962 learned Offset of an ellipse leftover is not
    STEP-roundtrippable — do not invent that trap here.
    """
    if classified is None or angle is None:
        return None
    if not isinstance(classified, dict):
        return None
    try:
        loc = tuple(float(c) for c in classified['center'])
        axis = tuple(float(c) for c in classified['axis'])
        axis_point = tuple(float(c) for c in classified.get(
            'axis_point', classified['center']))
        poles = [tuple(float(c) for c in p) for p in classified['poles']]
        weights = [float(w) for w in classified['weights']]
        offset = float(classified.get('offset') or 0.0)
        sweep = float(angle)
    except (KeyError, TypeError, ValueError):
        return None
    try:
        u1 = classified.get('umin')
        u2 = classified.get('umax')
        u1 = None if u1 is None else float(u1)
        u2 = None if u2 is None else float(u2)
    except (TypeError, ValueError):
        u1, u2 = None, None
    if (len(loc) != 3 or len(axis) != 3 or len(axis_point) != 3
            or len(poles) < 2 or len(poles) != len(weights)
            or sweep <= 1e-6):
        return None
    import math
    ax_len = math.sqrt(sum(c * c for c in axis))
    if ax_len <= 1e-12:
        return None
    axis = tuple(c / ax_len for c in axis)
    try:
        from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pln, gp_Pnt
    except ImportError:
        return None
    radial = tuple(loc[i] - axis_point[i] for i in range(3))
    along = sum(radial[i] * axis[i] for i in range(3))
    radial = tuple(radial[i] - along * axis[i] for i in range(3))
    rad_len = math.sqrt(sum(c * c for c in radial))
    if rad_len <= 1e-12:
        if x_dir is None:
            return None
        try:
            radial = tuple(float(c) for c in x_dir)
        except (TypeError, ValueError):
            return None
        rad_len = math.sqrt(sum(c * c for c in radial))
        if rad_len <= 1e-12:
            return None
    radial = tuple(c / rad_len for c in radial)
    normal = (
        axis[1] * radial[2] - axis[2] * radial[1],
        axis[2] * radial[0] - axis[0] * radial[2],
        axis[0] * radial[1] - axis[1] * radial[0],
    )
    n_len = math.sqrt(sum(c * c for c in normal))
    if n_len <= 1e-12:
        return None
    normal = tuple(c / n_len for c in normal)
    plane = gp_Pln(gp_Pnt(*loc), gp_Dir(*normal))
    try:
        ax1 = gp_Ax1(gp_Pnt(*axis_point), gp_Dir(*axis))
    except Exception:
        return None
    # Offset 0 is the Wave 158 laptop swap of a leftover
    # bezier that STEP stored as BSpline — fresh
    # Geom_BezierCurve + chord, not a grown bezier.
    if abs(offset) <= 1e-9:
        off_wire = _bezier_chord_wire(poles, weights)
    else:
        off_wire = _offset_curve_bezier_wire(
            poles, weights, normal, offset, u1, u2)
        if off_wire is None:
            basis = _bezier_chord_wire(poles, weights)
            off_wire = _offset_closed_wire(basis, offset)
    if off_wire is None:
        return None
    face = _face_from_plane_wire(plane, off_wire)
    if face is None:
        return None
    return _make_revol_solid_from_face(face, ax1, sweep)


def _classify_offset_extruded_bspline_face(face):
    """Extruded-bspline attrs of an Offset leftover face, or ``None``.

    Five-analytic leftovers stay on their Wave 146–150 paths.
    Ellipse leftovers stay on the #962 / #967 paths. Hyperbola
    leftovers stay on the #974 / #978 paths. Parabola leftovers
    stay on the #987 / #993 paths. Bezier leftovers stay on
    the #999 / #1005 paths. A clean Extrusion of OffsetCurve
    (already the Wave 159 MakePrism) is fillet-safe and left
    alone. A leftover whose basis is a multi-span BSpline at
    offset 0 is **not** rebuilt — Wave 158 laptop
    ``b0a1ff41`` lost ``Housing.plane_0`` when that swap
    replaced authored meridians. Honesty stays in
    ``occ_face_attrs`` so ``Housing.extrusion_0`` binds.
    A single-span BSpline of the same poles is the Wave
    157 / 158 bezier leftover. #915 classified Offset of
    a line / circle extrusion leftover; this walker is
    the leftover fillet-safe swap of the Offset bspline
    case, not a redo.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_extruded_bspline_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_extruded_bspline_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'extruded_bspline':
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > 1e-9 and _stored_is_unsafe_offset_or_bspline(stored):
            return _attach_bezier_u_span(found, face)
    # Wave 158 laptop b0a1ff41: a clean extrusion whose
    # leftover is already a multi-span BSpline must not
    # rebuild the solid. Honesty keeps Housing.extrusion_0;
    # a full-solid swap lost Housing.plane_0. Do not invent
    # grown poles / knots. Opposite caps stay authored.
    if not _stored_is_unsafe_offset_or_bspline(stored):
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is None or attrs.get('kind') != 'extruded_bspline':
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return _attach_bezier_u_span(attrs, face)


def _canonicalize_offset_extruded_bspline_faces(solid):
    """Swap Offset(Extrusion(bspline)) leftovers for MakePrism.

    Wave 159: ``MakeFillet.Add`` on Offset(BSpline) rims is
    the same class as Wave 146 laptop ``9a813254``. Never
    feed that rim to MakeFillet. Swap only the extruded-
    bspline leftover for a fresh ``MakePrism`` of the
    leftover ``OffsetCurve`` plus a closing chord. Do
    **not** rebuild an offset-0 leftover — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0`` when
    that swap replaced authored meridians. Honesty
    stays in ``occ_face_attrs``. Do not invent grown
    poles / knots. A single-span BSpline of the same
    poles is the Wave 157 / 158 bezier leftover.
    Five-analytic leftovers stay first-class
    (#956 ``MakeCylinder``, #947 ``MakeBox``,
    #944 ``MakeCone``, #938 ``MakeSphere``, #931
    ``MakeTorus``, #922 ``MakeCylinder``). Ellipse leftovers
    stay on #962 ``MakePrism`` / #967 ``MakeRevol``.
    Hyperbola leftovers stay on #974 ``MakePrism`` /
    #978 ``MakeRevol``. Parabola leftovers stay on
    #987 ``MakePrism`` / #993 ``MakeRevol``. Bezier
    leftovers stay on #999 ``MakePrism`` / #1005
    ``MakeRevol``. Never UpdateFace an extruded-bspline
    leftover.
    """
    if solid is None:
        return None
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return solid
    classified = None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        found = _classify_offset_extruded_bspline_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    replacement = _prism_solid_equivalent_to_offset_extruded_bspline_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _prism_solid_equivalent_to_offset_extruded_bspline_leftover(
        classified, solid):
    """``MakePrism`` of the leftover OffsetCurve — never Offset rims.

    ``UpdateFace`` of a STEP-read Offset(Extrusion(bspline))
    leftover keeps the leftover's p-curves; MakeFillet.Add
    then fails the same way Wave 146 laptop ``9a813254``
    failed on Offset(Torus). A fresh MakePrism of the
    leftover offset curve plus a closing chord is
    fillet-safe. A leftover whose offset is 0 is **not**
    rebuilt — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0`` when a full-solid swap replaced
    authored meridians. Identity still matches the
    imported ``Housing.offset_N`` / ``Housing.extrusion_N``
    via the basis bspline + leftover offset.
    Five-analytic leftovers, ellipse leftovers, hyperbola
    leftovers, parabola leftovers, and the Wave 157 / 158
    bezier leftovers return ``None`` so those paths stay
    first-class. Opposite slab planes stay distinct. Do
    not invent grown poles / knots. Never UpdateFace a
    leftover.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'extruded_bspline':
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    span = _extruded_bspline_cap_span(classified, solid)
    if span is None:
        return None
    origin, height = span
    if height <= 1e-6:
        return None
    return _make_offset_bspline_prism_solid(classified, origin, height)


def _bspline_from_poles(poles, weights, knots, multiplicities, degree):
    """``Geom_BSplineCurve`` from leftover poles / knots, or ``None``."""
    try:
        from OCC.Core.Geom import Geom_BSplineCurve
        from OCC.Core.TColgp import TColgp_Array1OfPnt
        from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
        from OCC.Core.gp import gp_Pnt
    except ImportError:
        return None
    try:
        pts = [tuple(float(c) for c in p) for p in poles]
        wts = [float(w) for w in weights]
        knot_vals = [float(k) for k in knots]
        mults = [int(m) for m in multiplicities]
        deg = int(degree)
    except (TypeError, ValueError):
        return None
    n = len(pts)
    nk = len(knot_vals)
    if n < 3 or n != len(wts) or nk < 2 or nk != len(mults):
        return None
    if any(len(p) != 3 for p in pts) or deg < 1 or n == deg + 1:
        return None
    if sum(mults) != n + deg + 1:
        return None
    try:
        arr = TColgp_Array1OfPnt(1, n)
        for i, p in enumerate(pts, 1):
            arr.SetValue(i, gp_Pnt(*p))
        karr = TColStd_Array1OfReal(1, nk)
        for i, k in enumerate(knot_vals, 1):
            karr.SetValue(i, k)
        marr = TColStd_Array1OfInteger(1, nk)
        for i, m in enumerate(mults, 1):
            marr.SetValue(i, m)
    except Exception:
        return None
    rational = any(abs(w - 1.0) > 1e-12 for w in wts)
    if rational:
        try:
            warr = TColStd_Array1OfReal(1, n)
            for i, w in enumerate(wts, 1):
                warr.SetValue(i, w)
            return Geom_BSplineCurve(arr, warr, karr, marr, deg)
        except Exception:
            return None
    try:
        return Geom_BSplineCurve(arr, karr, marr, deg)
    except Exception:
        return None


def _bspline_chord_wire(poles, weights, knots, multiplicities, degree):
    """Open bspline + closing chord — a closed planar wire."""
    try:
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeWire,
        )
    except ImportError:
        return None
    curve = _bspline_from_poles(
        poles, weights, knots, multiplicities, degree)
    if curve is None:
        return None
    try:
        u1 = float(curve.FirstParameter())
        u2 = float(curve.LastParameter())
    except Exception:
        u1, u2 = 0.0, 1.0
    try:
        edge = BRepBuilderAPI_MakeEdge(curve, u1, u2).Edge()
    except Exception:
        try:
            edge = BRepBuilderAPI_MakeEdge(curve).Edge()
        except Exception:
            return None
    try:
        # Endpoints from the leftover curve. pythonocc has no
        # TopExp class on OCC.Core.TopExp (#974 laptop).
        chord = BRepBuilderAPI_MakeEdge(
            curve.Value(float(u1)), curve.Value(float(u2))).Edge()
        wire = BRepBuilderAPI_MakeWire(edge, chord).Wire()
    except Exception:
        return None
    return wire


def _offset_curve_bspline_wire(poles, weights, knots, multiplicities,
                               degree, axis_dir, offset_mm, u1=None,
                               u2=None):
    """``Geom_OffsetCurve`` of the leftover bspline plus a closing chord."""
    try:
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeWire,
        )
        from OCC.Core.Geom import Geom_OffsetCurve, Geom_TrimmedCurve
        from OCC.Core.gp import gp_Dir
    except ImportError:
        return None
    curve = _bspline_from_poles(
        poles, weights, knots, multiplicities, degree)
    if curve is None:
        return None
    try:
        first = float(curve.FirstParameter()) if u1 is None else float(u1)
        last = float(curve.LastParameter()) if u2 is None else float(u2)
    except Exception:
        first, last = 0.0, 1.0
    try:
        off = Geom_OffsetCurve(curve, float(offset_mm), gp_Dir(*axis_dir))
    except TypeError:
        try:
            off = Geom_OffsetCurve(
                curve, float(offset_mm), gp_Dir(*axis_dir), True)
        except Exception:
            return None
    except Exception:
        return None
    try:
        trimmed = Geom_TrimmedCurve(off, first, last)
    except Exception:
        trimmed = off
    edge = None
    for maker in (
        lambda: BRepBuilderAPI_MakeEdge(trimmed),
        lambda: BRepBuilderAPI_MakeEdge(off, first, last),
        lambda: BRepBuilderAPI_MakeEdge(off),
    ):
        try:
            mk = maker()
        except Exception:
            continue
        try:
            if hasattr(mk, 'IsDone') and not mk.IsDone():
                continue
        except Exception:
            pass
        try:
            edge = mk.Edge()
            break
        except Exception:
            continue
    if edge is None:
        return None
    try:
        sample = trimmed if trimmed is not None else off
        # Endpoints from the leftover OffsetCurve. pythonocc
        # has no TopExp class on OCC.Core.TopExp (#974
        # laptop). Same Geom.Value path as the
        # bspline+chord leftover disk.
        chord = BRepBuilderAPI_MakeEdge(
            sample.Value(float(first)), sample.Value(float(last))).Edge()
        wire = BRepBuilderAPI_MakeWire(edge, chord).Wire()
    except Exception:
        return None
    try:
        if not wire.Closed():
            wire.Closed(True)
    except Exception:
        pass
    return wire


def _make_offset_bspline_prism_solid(classified, origin, height):
    """``BRepPrimAPI_MakePrism`` of the leftover offset bspline+chord.

    Same class as #999 ``MakePrism`` / #987 ``MakePrism`` /
    #974 ``MakePrism`` / #962 ``MakePrism`` / #956
    ``MakeCylinder``: a fresh Make* of the leftover span,
    not sew-of-MakeFace rims and not ``MakePrism.Solid()``.
    Peel the rectangular trim on classify; this builder
    only sees the leftover bspline + offset + cap span.
    Opposite caps stay distinct. Prefer
    ``Geom_OffsetCurve`` of the bspline (fillet-safe
    leftover identity). Never ``UpdateFace`` an
    Offset(Extrusion(bspline)) leftover onto this prism:
    #962 learned Offset of an ellipse leftover is not
    STEP-roundtrippable — do not invent that trap here.
    Do not rebuild an offset-0 leftover.
    """
    if classified is None or origin is None or height is None:
        return None
    if not isinstance(classified, dict):
        return None
    try:
        loc = tuple(float(c) for c in origin)
        axis = tuple(float(c) for c in classified['axis'])
        poles = [tuple(float(c) for c in p) for p in classified['poles']]
        weights = [float(w) for w in classified['weights']]
        knots = [float(k) for k in classified['knots']]
        mults = [int(m) for m in classified['multiplicities']]
        degree = int(classified['degree'])
        offset = float(classified.get('offset') or 0.0)
        h = float(height)
    except (KeyError, TypeError, ValueError):
        return None
    try:
        u1 = classified.get('umin')
        u2 = classified.get('umax')
        u1 = None if u1 is None else float(u1)
        u2 = None if u2 is None else float(u2)
    except (TypeError, ValueError):
        u1, u2 = None, None
    if (len(loc) != 3 or len(axis) != 3 or len(poles) < 3
            or len(poles) != len(weights) or h <= 1e-6):
        return None
    if abs(offset) <= 1e-9:
        return None
    import math
    ax_len = math.sqrt(sum(c * c for c in axis))
    if ax_len <= 1e-12:
        return None
    axis = tuple(c / ax_len for c in axis)
    try:
        first = poles[0]
        along = sum((first[i] - loc[i]) * axis[i] for i in range(3))
        poles = [
            tuple(p[i] - along * axis[i] for i in range(3)) for p in poles
        ]
    except (TypeError, ValueError, IndexError):
        return None
    try:
        from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt, gp_Vec
    except ImportError:
        return None
    plane = gp_Pln(gp_Pnt(*loc), gp_Dir(*axis))
    vec = gp_Vec(*(c * h for c in axis))
    off_wire = _offset_curve_bspline_wire(
        poles, weights, knots, mults, degree, axis, offset, u1, u2)
    if off_wire is None:
        basis = _bspline_chord_wire(
            poles, weights, knots, mults, degree)
        off_wire = _offset_closed_wire(basis, offset)
    if off_wire is None:
        return None
    face = _face_from_plane_wire(plane, off_wire)
    if face is None:
        return None
    return _make_prism_solid_from_face(face, vec)


def _extruded_bspline_cap_span(classified, solid):
    """``(origin, height)`` from leftover + canonic cap planes.

    Cap stations are the leftover planes whose normals align
    with the pull. Opposite discs stay distinct. Missing
    wraps or fewer than two caps return ``None`` so the
    sandbox can pin the refuse.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'extruded_bspline':
        return None
    try:
        axis = tuple(float(c) for c in classified['axis'])
        point = tuple(float(c) for c in classified['center'])
    except (KeyError, TypeError, ValueError):
        return None
    if len(axis) != 3 or len(point) != 3:
        return None
    import math
    ax_len = math.sqrt(sum(c * c for c in axis))
    if ax_len <= 1e-12:
        return None
    axis = tuple(c / ax_len for c in axis)
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
    except ImportError:
        return None
    stations = []
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        try:
            attrs = occ_face_attrs(face)
        except Exception:
            continue
        if attrs.get('kind') != 'plane':
            continue
        loc = attrs.get('point')
        if loc is None:
            continue
        try:
            pt = tuple(float(c) for c in loc)
        except (TypeError, ValueError):
            continue
        if len(pt) != 3:
            continue
        stations.append(sum((pt[i] - point[i]) * axis[i] for i in range(3)))
    if len(stations) < 2:
        return None
    lo, hi = min(stations), max(stations)
    height = hi - lo
    if height <= 1e-6:
        return None
    origin = tuple(point[i] + lo * axis[i] for i in range(3))
    return origin, height


def _classify_offset_revolved_bspline_face(face):
    """Revolved-bspline attrs of an Offset leftover face, or ``None``.

    Five-analytic leftovers stay on their Wave 146–150 paths.
    Ellipse leftovers stay on the #962 / #967 paths. Hyperbola
    leftovers stay on the #974 / #978 paths. Parabola leftovers
    stay on the #987 / #993 paths. Bezier leftovers stay on
    the #999 / #1005 paths. An extruded-bspline leftover stays
    on the #1011 path. A clean Revolution of OffsetCurve
    (already the Wave 160 MakeRevol) is fillet-safe and left
    alone. A leftover whose basis is a multi-span BSpline at
    offset 0 is **not** rebuilt — Wave 158 laptop
    ``b0a1ff41`` lost ``Housing.plane_0`` when that swap
    replaced authored meridians. Honesty stays in
    ``occ_face_attrs`` so ``Housing.revolution_0`` binds.
    A single-span BSpline of the same poles is the Wave
    157 / 158 bezier leftover. #922 classified Offset of
    a circle / line revolution leftover; this walker is
    the leftover fillet-safe swap of the Offset bspline
    case, not a redo.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_revolved_bspline_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_revolved_bspline_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'revolved_bspline':
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > 1e-9 and _stored_is_unsafe_offset_or_bspline(stored):
            return _attach_bezier_u_span(found, face)
    # Wave 158 laptop b0a1ff41: a clean revolution whose
    # leftover is already a multi-span BSpline must not
    # rebuild the solid. Honesty keeps Housing.revolution_0;
    # a full-solid swap lost Housing.plane_0. Do not invent
    # grown poles / knots. Opposite meridians stay authored.
    if not _stored_is_unsafe_offset_or_bspline(stored):
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is None or attrs.get('kind') != 'revolved_bspline':
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return _attach_bezier_u_span(attrs, face)


def _canonicalize_offset_revolved_bspline_faces(solid):
    """Swap Offset(Revolution(bspline)) leftovers for MakeRevol.

    Wave 160: ``MakeFillet.Add`` on Offset(BSpline) rims is
    the same class as Wave 146 laptop ``9a813254``. Never
    feed that rim to MakeFillet. Swap only the revolved-
    bspline leftover for a fresh ``MakeRevol`` of the
    leftover ``OffsetCurve`` plus a closing chord. Do
    **not** rebuild an offset-0 leftover — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0`` when
    that swap replaced authored meridians. Honesty
    stays in ``occ_face_attrs``. Do not invent grown
    poles / knots. A single-span BSpline of the same
    poles is the Wave 157 / 158 bezier leftover.
    Five-analytic leftovers stay first-class
    (#956 ``MakeCylinder``, #947 ``MakeBox``,
    #944 ``MakeCone``, #938 ``MakeSphere``, #931
    ``MakeTorus``, #922 ``MakeCylinder``). Ellipse leftovers
    stay on #962 ``MakePrism`` / #967 ``MakeRevol``.
    Hyperbola leftovers stay on #974 ``MakePrism`` /
    #978 ``MakeRevol``. Parabola leftovers stay on
    #987 ``MakePrism`` / #993 ``MakeRevol``. Bezier
    leftovers stay on #999 ``MakePrism`` / #1005
    ``MakeRevol``. The Wave 159 extruded-bspline leftover
    stays on ``MakePrism``. Never UpdateFace a
    revolved-bspline leftover.
    """
    if solid is None:
        return None
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return solid
    classified = None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        found = _classify_offset_revolved_bspline_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    replacement = _revol_solid_equivalent_to_offset_revolved_bspline_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _revol_solid_equivalent_to_offset_revolved_bspline_leftover(
        classified, solid):
    """``MakeRevol`` of the leftover OffsetCurve — never Offset rims.

    ``UpdateFace`` of a STEP-read Offset(Revolution(bspline))
    leftover keeps the leftover's p-curves; MakeFillet.Add
    then fails the same way Wave 146 laptop ``9a813254``
    failed on Offset(Torus). A fresh MakeRevol of the
    leftover offset curve plus a closing chord is
    fillet-safe. A leftover whose offset is 0 is **not**
    rebuilt — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0`` when a fresh MakeRevol from STEP
    poles replaced one authored meridian. Identity still
    matches the imported ``Housing.offset_N`` /
    ``Housing.revolution_N`` via the basis bspline + leftover
    offset. Five-analytic leftovers, ellipse leftovers,
    hyperbola leftovers, parabola leftovers, the Wave
    157 / 158 bezier leftovers, and the Wave 159
    extruded-bspline leftover return ``None`` so those
    paths stay first-class. Opposite meridian planes stay
    distinct — prefer UV / meridians, then a 2π/3 default.
    A π sector puts opposite meridians on one infinite
    plane (laptop #967). Do not invent grown poles /
    knots. Never UpdateFace a leftover.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'revolved_bspline':
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    span = _revolved_bspline_meridian_span(classified, solid)
    if span is None:
        import math
        try:
            axis = tuple(float(c) for c in classified['axis'])
        except (KeyError, TypeError, ValueError):
            return None
        span = (2.0 * math.pi / 3.0, _any_perp3(axis))
    if span is None:
        return None
    angle, x_dir = span
    if angle <= 1e-6:
        return None
    return _make_offset_bspline_revol_solid(classified, angle, x_dir)


def _revolved_bspline_meridian_span(classified, solid):
    """``(angle_rad, x_dir)`` from leftover meridian planes.

    Meridians are leftover planes that contain the revolution
    axis. A π pair puts opposite caps on one infinite
    plane — after STEP they can share identity (laptop
    #967, same class as #931/#922/#947). Construction
    and the default stay at 2π/3 so those leftovers
    stay distinct. Missing wraps or fewer than two
    meridians return ``None`` so the sandbox can pin
    the refuse. Never invent a plane (plane-phantom 0).
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'revolved_bspline':
        return None
    try:
        axis = tuple(float(c) for c in classified['axis'])
        point = tuple(float(c) for c in classified.get(
            'axis_point', classified.get('center')))
    except (KeyError, TypeError, ValueError):
        return None
    if len(axis) != 3 or len(point) != 3:
        return None
    import math
    ax_len = math.sqrt(sum(c * c for c in axis))
    if ax_len <= 1e-12:
        return None
    axis = tuple(c / ax_len for c in axis)
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
    except ImportError:
        return None
    meridians = []
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        try:
            attrs = occ_face_attrs(face)
        except Exception:
            continue
        if attrs.get('kind') != 'plane':
            continue
        normal = attrs.get('normal')
        loc = attrs.get('point')
        if normal is None or loc is None:
            continue
        try:
            nrm = tuple(float(c) for c in normal)
            pt = tuple(float(c) for c in loc)
        except (TypeError, ValueError):
            continue
        if len(nrm) != 3 or len(pt) != 3:
            continue
        n_len = math.sqrt(sum(c * c for c in nrm))
        if n_len <= 1e-12:
            continue
        nrm = tuple(c / n_len for c in nrm)
        # Meridian: plane contains the axis (normal ⟂ axis)
        # and the axis line lies in the plane.
        if abs(sum(nrm[i] * axis[i] for i in range(3))) > 1e-6:
            continue
        along = sum((pt[i] - point[i]) * axis[i] for i in range(3))
        closest = tuple(point[i] + along * axis[i] for i in range(3))
        if math.sqrt(sum((pt[i] - closest[i]) ** 2 for i in range(3))) > 1e-3:
            if abs(sum((point[i] - pt[i]) * nrm[i] for i in range(3))) > 1e-3:
                continue
        meridians.append(nrm)
    if len(meridians) < 2:
        return None
    n0 = meridians[0]
    n1 = None
    for candidate in meridians[1:]:
        aligned = abs(abs(sum(n0[i] * candidate[i] for i in range(3))) - 1.0)
        if aligned > 1e-6 or sum(n0[i] * candidate[i] for i in range(3)) < 0.0:
            n1 = candidate
            break
    if n1 is None:
        return None
    cosine = max(-1.0, min(1.0, sum(n0[i] * n1[i] for i in range(3))))
    angle = math.acos(cosine)
    if angle <= 1e-3:
        return None
    if abs(angle - math.pi) < 0.05:
        # Opposite meridians on one infinite plane — a π
        # reconstruction collapses leftover identity
        # (laptop #967). Fall through to the 2π/3 default.
        return None
    if angle < math.pi / 2.0:
        # Acute pair is the flipped-normal supplement of
        # a 2π/3 leftover (laptop #967 class). Rebuilding
        # that 60° sector drops one authored meridian
        # (Wave 158 ``Housing.plane_0``). Fall through
        # to the 2π/3 default.
        return None
    x_dir = (
        axis[1] * n0[2] - axis[2] * n0[1],
        axis[2] * n0[0] - axis[0] * n0[2],
        axis[0] * n0[1] - axis[1] * n0[0],
    )
    x_len = math.sqrt(sum(c * c for c in x_dir))
    if x_len <= 1e-12:
        return None
    return angle, tuple(c / x_len for c in x_dir)


def _make_offset_bspline_revol_solid(classified, angle, x_dir):
    """``BRepPrimAPI_MakeRevol`` of the leftover offset bspline+chord.

    Same class as #1005 ``MakeRevol`` / #1011 ``MakePrism``:
    a fresh Make* of the leftover span, not sew-of-MakeFace
    rims and not ``MakeRevol.Solid()``. Peel the rectangular
    trim on classify; this builder only sees the leftover
    bspline + offset + meridian span. Opposite caps stay
    distinct. Prefer ``Geom_OffsetCurve`` of the bspline
    (fillet-safe leftover identity). Do **not** rebuild an
    offset-0 leftover — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0``. Never ``UpdateFace`` an
    Offset(Revolution(bspline)) leftover onto this revolve:
    #962 learned Offset of an ellipse leftover is not
    STEP-roundtrippable — do not invent that trap here.
    """
    if classified is None or angle is None:
        return None
    if not isinstance(classified, dict):
        return None
    try:
        loc = tuple(float(c) for c in classified['center'])
        axis = tuple(float(c) for c in classified['axis'])
        axis_point = tuple(float(c) for c in classified.get(
            'axis_point', classified['center']))
        poles = [tuple(float(c) for c in p) for p in classified['poles']]
        weights = [float(w) for w in classified['weights']]
        knots = [float(k) for k in classified['knots']]
        mults = [int(m) for m in classified['multiplicities']]
        degree = int(classified['degree'])
        offset = float(classified.get('offset') or 0.0)
        sweep = float(angle)
    except (KeyError, TypeError, ValueError):
        return None
    try:
        u1 = classified.get('umin')
        u2 = classified.get('umax')
        u1 = None if u1 is None else float(u1)
        u2 = None if u2 is None else float(u2)
    except (TypeError, ValueError):
        u1, u2 = None, None
    if (len(loc) != 3 or len(axis) != 3 or len(axis_point) != 3
            or len(poles) < 3 or len(poles) != len(weights)
            or sweep <= 1e-6):
        return None
    if abs(offset) <= 1e-9:
        return None
    import math
    ax_len = math.sqrt(sum(c * c for c in axis))
    if ax_len <= 1e-12:
        return None
    axis = tuple(c / ax_len for c in axis)
    try:
        from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pln, gp_Pnt
    except ImportError:
        return None
    radial = tuple(loc[i] - axis_point[i] for i in range(3))
    along = sum(radial[i] * axis[i] for i in range(3))
    radial = tuple(radial[i] - along * axis[i] for i in range(3))
    rad_len = math.sqrt(sum(c * c for c in radial))
    if rad_len <= 1e-12:
        if x_dir is None:
            return None
        try:
            radial = tuple(float(c) for c in x_dir)
        except (TypeError, ValueError):
            return None
        rad_len = math.sqrt(sum(c * c for c in radial))
        if rad_len <= 1e-12:
            return None
    radial = tuple(c / rad_len for c in radial)
    normal = (
        axis[1] * radial[2] - axis[2] * radial[1],
        axis[2] * radial[0] - axis[0] * radial[2],
        axis[0] * radial[1] - axis[1] * radial[0],
    )
    n_len = math.sqrt(sum(c * c for c in normal))
    if n_len <= 1e-12:
        return None
    normal = tuple(c / n_len for c in normal)
    plane = gp_Pln(gp_Pnt(*loc), gp_Dir(*normal))
    try:
        ax1 = gp_Ax1(gp_Pnt(*axis_point), gp_Dir(*axis))
    except Exception:
        return None
    off_wire = _offset_curve_bspline_wire(
        poles, weights, knots, mults, degree, normal, offset, u1, u2)
    if off_wire is None:
        basis = _bspline_chord_wire(poles, weights, knots, mults, degree)
        off_wire = _offset_closed_wire(basis, offset)
    if off_wire is None:
        return None
    face = _face_from_plane_wire(plane, off_wire)
    if face is None:
        return None
    return _make_revol_solid_from_face(face, ax1, sweep)


def _classify_offset_bezier_surface_face(face):
    """BezierSurface attrs of an Offset leftover face, or ``None``.

    Five-analytic leftovers stay on their Wave 146–150 paths.
    Ellipse leftovers stay on the #962 / #967 paths. Hyperbola
    leftovers stay on the #974 / #978 paths. Parabola leftovers
    stay on the #987 / #993 paths. Bezier leftovers stay on
    the #999 / #1005 paths. Bspline leftovers stay on the
    #1011 / #1016 paths. A leftover whose basis is a
    BezierSurface at offset 0 is **not** rebuilt — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0`` when that
    swap replaced authored meridians. Honesty stays in
    ``occ_face_attrs`` so ``Housing.bezier_0`` binds. A
    single-span BSplineSurface of the same poles is this
    leftover. A planar patch is the Wave 149 leftover. A
    ruled extrusion is the Wave 157 leftover. Never
    UpdateFace a BezierSurface leftover.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_bezier_surface_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_bezier_surface_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'bezier_surface':
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > 1e-9 and _stored_is_unsafe_offset_or_bspline(stored):
            return found
    # Wave 158 laptop b0a1ff41: a clean leftover whose
    # offset is 0 must not rebuild the solid. Honesty
    # keeps Housing.bezier_0; a full-solid swap lost
    # Housing.plane_0. Do not invent grown poles.
    if not _stored_is_unsafe_offset_or_bspline(stored):
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is None or attrs.get('kind') != 'bezier_surface':
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return attrs


def _canonicalize_offset_bezier_surface_faces(solid):
    """Refuse to invent a grown-pole swap for Offset(BezierSurface).

    Wave 161: ``MakeFillet.Add`` on Offset(BSpline) rims is
    the same class as Wave 146 laptop ``9a813254``. Never
    feed that rim to MakeFillet by inventing grown poles —
    the offset of a bezier patch is not a bezier patch.
    Do **not** rebuild an offset-0 leftover — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0`` when
    that swap replaced authored meridians. Honesty
    stays in ``occ_face_attrs``. A single-span
    BSplineSurface of the same poles is this leftover.
    Five-analytic leftovers stay first-class
    (#956 ``MakeCylinder``, #947 ``MakeBox``,
    #944 ``MakeCone``, #938 ``MakeSphere``, #931
    ``MakeTorus``, #922 ``MakeCylinder``). Ellipse leftovers
    stay on #962 ``MakePrism`` / #967 ``MakeRevol``.
    Hyperbola leftovers stay on #974 ``MakePrism`` /
    #978 ``MakeRevol``. Parabola leftovers stay on
    #987 ``MakePrism`` / #993 ``MakeRevol``. Bezier
    leftovers stay on #999 ``MakePrism`` / #1005
    ``MakeRevol``. Bspline leftovers stay on #1011
    ``MakePrism`` / #1016 ``MakeRevol``. Never UpdateFace
    a BezierSurface leftover. Returns the solid unchanged
    when there is no honest fillet-safe equivalent.
    """
    if solid is None:
        return None
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return solid
    classified = None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        found = _classify_offset_bezier_surface_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    replacement = _solid_equivalent_to_offset_bezier_surface_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _solid_equivalent_to_offset_bezier_surface_leftover(classified, solid):
    """No honest grown-pole equivalent — never Offset rims, never UpdateFace.

    Offset of a BezierSurface is not another BezierSurface.
    Do **not** invent grown poles. A leftover whose offset
    is 0 is **not** rebuilt — Wave 158 laptop ``b0a1ff41``
    lost ``Housing.plane_0`` when a fresh solid from STEP
    poles replaced one authored plane. Identity still
    matches the imported ``Housing.offset_N`` /
    ``Housing.bezier_N`` via the basis poles + leftover
    offset. Five-analytic leftovers, ellipse leftovers,
    hyperbola leftovers, parabola leftovers, the Wave
    157 / 158 bezier leftovers, and the Wave 159 / 160
    bspline leftovers return ``None`` so those paths stay
    first-class. Opposite slab planes stay distinct.
    Never UpdateFace a leftover. #962 learned Offset of
    an ellipse leftover is not STEP-roundtrippable — do
    not invent that trap here.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'bezier_surface':
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    # There is no fillet-safe analytic equivalent that
    # keeps leftover identity without inventing grown
    # poles. Leave the leftover in place.
    return None


def _make_offset_bezier_surface_solid(classified):
    """Refuse a grown-pole rebuild of Offset(BezierSurface).

    Same class as #1016 ``MakeRevol`` / #1011 ``MakePrism``:
    this builder only sees leftover poles + offset. Do
    **not** rebuild an offset-0 leftover — Wave 158 laptop
    ``b0a1ff41`` lost ``Housing.plane_0``. Never
    ``UpdateFace`` an Offset(BezierSurface) leftover onto
    a box: #962 learned Offset of an ellipse leftover is
    not STEP-roundtrippable — do not invent that trap
    here. There is no honest grown-pole solid.
    """
    if classified is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'bezier_surface':
        return None
    try:
        offset = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(offset) <= 1e-9:
        return None
    return None


def _classify_offset_bspline_surface_face(face):
    """BSplineSurface attrs of an Offset leftover face, or ``None``.

    Five-analytic leftovers stay on their Wave 146–150 paths.
    Ellipse leftovers stay on the #962 / #967 paths. Hyperbola
    leftovers stay on the #974 / #978 paths. Parabola leftovers
    stay on the #987 / #993 paths. Bezier leftovers stay on
    the #999 / #1005 / #1022 paths. Curve-bspline leftovers
    stay on the #1011 / #1016 paths. A leftover whose basis
    is a multi-span BSplineSurface at offset 0 is **not**
    rebuilt — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0`` when that swap replaced authored
    meridians. Honesty stays in ``occ_face_attrs`` so
    ``Housing.bspline_0`` binds. A single-span
    BSplineSurface of the same poles is the Wave 161
    leftover. A planar patch is the Wave 149 leftover. A
    ruled extrusion is the Wave 159 leftover. Never
    UpdateFace a BSplineSurface leftover.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_bspline_surface_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_bspline_surface_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'bspline_surface':
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > 1e-9 and _stored_is_unsafe_offset_or_bspline(stored):
            return found
    # Wave 158 laptop b0a1ff41: a clean leftover whose
    # offset is 0 must not rebuild the solid. Honesty
    # keeps Housing.bspline_0; a full-solid swap lost
    # Housing.plane_0. Do not invent grown poles / knots.
    if not _stored_is_unsafe_offset_or_bspline(stored):
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is None or attrs.get('kind') != 'bspline_surface':
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return attrs


def _classify_offset_canal_face(face):
    """Canal attrs of an Offset leftover face, or ``None``.

    Five-analytic leftovers stay on their Wave 146–150 paths.
    Ellipse leftovers stay on the #962 / #967 paths. Hyperbola
    leftovers stay on the #974 / #978 paths. Parabola leftovers
    stay on the #987 / #993 paths. Bezier leftovers stay on
    the #999 / #1005 / #1022 paths. Curve-bspline leftovers
    stay on the #1011 / #1016 paths. A dish BSplineSurface
    stays on the Wave 162 path. A leftover whose basis is
    a canal at offset 0 is **not** rebuilt — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0`` when that
    swap replaced authored meridians. Honesty stays in
    ``occ_face_attrs`` so ``Housing.offset_N`` /
    ``Housing.other_N`` binds. An equal-radius arc is the
    torus leftover. Never UpdateFace a canal leftover.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_canal_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_canal_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'canal':
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > 1e-9 and _stored_is_unsafe_offset_or_bspline(stored):
            return found
    if not _stored_is_unsafe_offset_or_bspline(stored):
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is None or attrs.get('kind') != 'canal':
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return attrs


def _canonicalize_offset_canal_faces(solid):
    """Refuse to invent a grown-minor swap for Offset(canal).

    Wave 163: ``MakeFillet.Add`` on Offset(BSpline) rims is
    the same class as Wave 146 laptop ``9a813254``. Never
    feed that rim to MakeFillet by inventing grown minor
    radii — the offset of a canal is not a grown canal.
    Do **not** rebuild an offset-0 leftover — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0`` when that
    swap replaced authored meridians. Honesty stays in
    ``occ_face_attrs``. A canal BSpline is this leftover,
    not Wave 162. An equal-radius arc is the torus
    leftover. Five-analytic leftovers stay first-class.
    Curve leftovers stay on their Wave 151–160 paths.
    Bezier / BSpline patches stay on #1022 / #1028.
    Never UpdateFace a canal leftover. Returns the
    solid unchanged when there is no honest fillet-safe
    equivalent.
    """
    if solid is None:
        return None
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return solid
    classified = None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        found = _classify_offset_canal_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return solid
    # Offset-0 leftover stays as-authored. Wave 158 laptop
    # ``b0a1ff41`` lost Housing.plane_0 when a full-solid
    # swap replaced authored meridians / planes.
    if abs(delta) <= 1e-9:
        return solid
    replacement = _solid_equivalent_to_offset_canal_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _solid_equivalent_to_offset_canal_leftover(classified, solid):
    """No honest grown-minor equivalent — never Offset rims, never UpdateFace.

    Offset of a canal is not another canal. Do **not**
    invent grown minor radii. A leftover whose offset is
    0 is **not** rebuilt — Wave 158 laptop ``b0a1ff41``
    lost ``Housing.plane_0`` when a fresh solid from STEP
    poles replaced one authored plane. Identity still
    matches the imported ``Housing.offset_N`` via the
    basis canal + leftover offset. Five-analytic leftovers,
    ellipse leftovers, hyperbola leftovers, parabola
    leftovers, the Wave 157–160 curve leftovers, and the
    Wave 161 / 162 patch leftovers return ``None`` so
    those paths stay first-class. Opposite slab planes
    stay distinct. Never UpdateFace a leftover. #962
    learned Offset of an ellipse leftover is not
    STEP-roundtrippable — do not invent that trap here.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'canal':
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return None


def _make_offset_canal_solid(classified):
    """Refuse a grown-minor rebuild of Offset(canal).

    Same class as #1028 dish / #1022 dish: this builder
    only sees leftover canal fields + offset. Do **not**
    rebuild an offset-0 leftover — Wave 158 laptop
    ``b0a1ff41`` lost ``Housing.plane_0``. Never
    ``UpdateFace`` an Offset(canal) leftover onto a box:
    #962 learned Offset of an ellipse leftover is not
    STEP-roundtrippable — do not invent that trap here.
    There is no honest grown-minor solid.
    """
    if classified is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'canal':
        return None
    try:
        offset = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(offset) <= 1e-9:
        return None
    return None


def _classify_offset_pipe_face(face):
    """Pipe attrs of an Offset leftover face, or ``None``.

    Five-analytic leftovers stay on their Wave 146–150 paths.
    Ellipse leftovers stay on the #962 / #967 paths. Hyperbola
    leftovers stay on the #974 / #978 paths. Parabola leftovers
    stay on the #987 / #993 paths. Bezier leftovers stay on
    the #999 / #1005 / #1022 paths. Curve-bspline leftovers
    stay on the #1011 / #1016 paths. A canal leftover stays
    on the Wave 163 path. A dish BSplineSurface stays on the
    Wave 162 path. A leftover whose basis is a pipe at
    offset 0 is **not** rebuilt — Wave 158 laptop
    ``b0a1ff41`` lost ``Housing.plane_0`` when that swap
    replaced authored meridians. Honesty stays in
    ``occ_face_attrs`` so ``Housing.offset_N`` /
    ``Housing.other_N`` binds. A circular spine is the
    canal leftover. Never UpdateFace a pipe leftover.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_pipe_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_pipe_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'pipe':
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > 1e-9 and _stored_is_unsafe_offset_or_bspline(stored):
            return found
    if not _stored_is_unsafe_offset_or_bspline(stored):
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is None or attrs.get('kind') != 'pipe':
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return attrs


def _canonicalize_offset_pipe_faces(solid):
    """Refuse to invent a grown-minor swap for Offset(pipe).

    Wave 164: ``MakeFillet.Add`` on Offset(BSpline) rims is
    the same class as Wave 146 laptop ``9a813254``. Never
    feed that rim to MakeFillet by inventing grown minor
    radii — the offset of a pipe is not a grown pipe.
    Do **not** rebuild an offset-0 leftover — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0`` when that
    swap replaced authored meridians. Honesty stays in
    ``occ_face_attrs``. A pipe BSpline is this leftover,
    not Wave 162. A circular spine is the canal leftover.
    Five-analytic leftovers stay first-class. Curve
    leftovers stay on their Wave 151–160 paths. Bezier /
    BSpline patches stay on #1022 / #1028. Never
    UpdateFace a pipe leftover. Returns the solid
    unchanged when there is no honest fillet-safe
    equivalent.
    """
    if solid is None:
        return None
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return solid
    classified = None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        found = _classify_offset_pipe_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return solid
    # Offset-0 leftover stays as-authored. Wave 158 laptop
    # ``b0a1ff41`` lost Housing.plane_0 when a full-solid
    # swap replaced authored meridians / planes.
    if abs(delta) <= 1e-9:
        return solid
    replacement = _solid_equivalent_to_offset_pipe_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _solid_equivalent_to_offset_pipe_leftover(classified, solid):
    """No honest grown-minor equivalent — never Offset rims, never UpdateFace.

    Offset of a pipe is not another pipe. Do **not**
    invent grown minor radii. A leftover whose offset is
    0 is **not** rebuilt — Wave 158 laptop ``b0a1ff41``
    lost ``Housing.plane_0`` when a fresh solid from STEP
    poles replaced one authored plane. Identity still
    matches the imported ``Housing.offset_N`` via the
    basis pipe + leftover offset. Five-analytic leftovers,
    ellipse leftovers, hyperbola leftovers, parabola
    leftovers, the Wave 157–160 curve leftovers, the
    Wave 161 / 162 patch leftovers, and the Wave 163
    canal leftover return ``None`` so those paths stay
    first-class. Opposite slab planes stay distinct.
    Never UpdateFace a leftover. #962 learned Offset of
    an ellipse leftover is not STEP-roundtrippable — do
    not invent that trap here.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'pipe':
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return None


def _make_offset_pipe_solid(classified):
    """Refuse a grown-minor rebuild of Offset(pipe).

    Same class as #1035 canal / #1028 dish: this builder
    only sees leftover pipe fields + offset. Do **not**
    rebuild an offset-0 leftover — Wave 158 laptop
    ``b0a1ff41`` lost ``Housing.plane_0``. Never
    ``UpdateFace`` an Offset(pipe) leftover onto a box:
    #962 learned Offset of an ellipse leftover is not
    STEP-roundtrippable — do not invent that trap here.
    There is no honest grown-minor solid.
    """
    if classified is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'pipe':
        return None
    try:
        offset = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(offset) <= 1e-9:
        return None
    return None


def _classify_offset_loft_face(face):
    """Loft attrs of an Offset leftover face, or ``None``.

    Five-analytic leftovers stay on their Wave 146–150 paths.
    Ellipse leftovers stay on the #962 / #967 paths. Hyperbola
    leftovers stay on the #974 / #978 paths. Parabola leftovers
    stay on the #987 / #993 paths. Bezier leftovers stay on
    the #999 / #1005 / #1022 paths. Curve-bspline leftovers
    stay on the #1011 / #1016 paths. A canal leftover stays
    on the Wave 163 path. A pipe leftover stays on the Wave
    164 path. A dish BSplineSurface stays on the Wave 162
    path. A leftover whose basis is a loft at offset 0 is
    **not** rebuilt — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0`` when that swap replaced authored
    meridians. Honesty stays in ``occ_face_attrs`` so
    ``Housing.offset_N`` / ``Housing.other_N`` binds.
    Circular sections stay on the pipe / canal leftover.
    Never UpdateFace a loft leftover.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_loft_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_loft_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'loft':
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > 1e-9 and _stored_is_unsafe_offset_or_bspline(stored):
            return found
    if not _stored_is_unsafe_offset_or_bspline(stored):
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is None or attrs.get('kind') != 'loft':
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return attrs


def _canonicalize_offset_loft_faces(solid):
    """Refuse to invent a grown-section swap for Offset(loft).

    Wave 165: ``MakeFillet.Add`` on Offset(BSpline) rims is
    the same class as Wave 146 laptop ``9a813254``. Never
    feed that rim to MakeFillet by inventing grown loft
    sections — the offset of a loft is not a grown loft.
    Do **not** rebuild an offset-0 leftover — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0`` when that
    swap replaced authored meridians. Honesty stays in
    ``occ_face_attrs``. A loft BSpline is this leftover,
    not Wave 162. Circular sections stay on the pipe /
    canal leftover. Five-analytic leftovers stay
    first-class. Curve leftovers stay on their Wave
    151–160 paths. Bezier / BSpline patches stay on
    #1022 / #1028. Never UpdateFace a loft leftover.
    Returns the solid unchanged when there is no honest
    fillet-safe equivalent.
    """
    if solid is None:
        return None
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return solid
    classified = None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        found = _classify_offset_loft_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return solid
    # Offset-0 leftover stays as-authored. Wave 158 laptop
    # ``b0a1ff41`` lost Housing.plane_0 when a full-solid
    # swap replaced authored meridians / planes.
    if abs(delta) <= 1e-9:
        return solid
    replacement = _solid_equivalent_to_offset_loft_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _solid_equivalent_to_offset_loft_leftover(classified, solid):
    """No honest grown-section equivalent — never Offset rims, never UpdateFace.

    Offset of a loft is not another loft. Do **not**
    invent grown loft sections. A leftover whose offset
    is 0 is **not** rebuilt — Wave 158 laptop
    ``b0a1ff41`` lost ``Housing.plane_0`` when a fresh
    solid from STEP poles replaced one authored plane.
    Identity still matches the imported ``Housing.offset_N``
    via the basis loft + leftover offset. Five-analytic
    leftovers, ellipse leftovers, hyperbola leftovers,
    parabola leftovers, the Wave 157–160 curve leftovers,
    the Wave 161 / 162 patch leftovers, the Wave 163
    canal leftover, and the Wave 164 pipe leftover
    return ``None`` so those paths stay first-class.
    Opposite slab planes stay distinct. Never UpdateFace
    a leftover. #962 learned Offset of an ellipse leftover
    is not STEP-roundtrippable — do not invent that trap
    here.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'loft':
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return None


def _make_offset_loft_solid(classified):
    """Refuse a grown-section rebuild of Offset(loft).

    Same class as #1040 pipe / #1035 canal / #1028 dish:
    this builder only sees leftover loft fields + offset.
    Do **not** rebuild an offset-0 leftover — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0``. Never
    ``UpdateFace`` an Offset(loft) leftover onto a box:
    #962 learned Offset of an ellipse leftover is not
    STEP-roundtrippable — do not invent that trap here.
    There is no honest grown-section solid.
    """
    if classified is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'loft':
        return None
    try:
        offset = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(offset) <= 1e-9:
        return None
    return None


def _canonicalize_offset_bspline_surface_faces(solid):
    """Refuse to invent a grown-pole swap for Offset(BSplineSurface).

    Wave 162: ``MakeFillet.Add`` on Offset(BSpline) rims is
    the same class as Wave 146 laptop ``9a813254``. Never
    feed that rim to MakeFillet by inventing grown poles /
    knots — the offset of a bspline patch is not a
    bspline patch. Do **not** rebuild an offset-0 leftover
    — Wave 158 laptop ``b0a1ff41`` lost ``Housing.plane_0``
    when that swap replaced authored meridians. Honesty
    stays in ``occ_face_attrs``. A single-span
    BSplineSurface of the same poles is the Wave 161
    leftover. Five-analytic leftovers stay first-class
    (#956 ``MakeCylinder``, #947 ``MakeBox``,
    #944 ``MakeCone``, #938 ``MakeSphere``, #931
    ``MakeTorus``, #922 ``MakeCylinder``). Ellipse leftovers
    stay on #962 ``MakePrism`` / #967 ``MakeRevol``.
    Hyperbola leftovers stay on #974 ``MakePrism`` /
    #978 ``MakeRevol``. Parabola leftovers stay on
    #987 ``MakePrism`` / #993 ``MakeRevol``. Bezier
    leftovers stay on #999 ``MakePrism`` / #1005
    ``MakeRevol`` / #1022 dish. Curve-bspline leftovers
    stay on #1011 ``MakePrism`` / #1016 ``MakeRevol``.
    Never UpdateFace a BSplineSurface leftover. Returns
    the solid unchanged when there is no honest
    fillet-safe equivalent.
    """
    if solid is None:
        return None
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return solid
    classified = None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        found = _classify_offset_bspline_surface_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    replacement = _solid_equivalent_to_offset_bspline_surface_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _solid_equivalent_to_offset_bspline_surface_leftover(classified, solid):
    """No honest grown-pole equivalent — never Offset rims, never UpdateFace.

    Offset of a BSplineSurface is not another BSplineSurface.
    Do **not** invent grown poles / knots. A leftover whose
    offset is 0 is **not** rebuilt — Wave 158 laptop
    ``b0a1ff41`` lost ``Housing.plane_0`` when a fresh
    solid from STEP poles replaced one authored plane.
    Identity still matches the imported ``Housing.offset_N``
    / ``Housing.bspline_N`` via the basis poles / knots +
    leftover offset. Five-analytic leftovers, ellipse
    leftovers, hyperbola leftovers, parabola leftovers,
    the Wave 157 / 158 bezier leftovers, the Wave 159 /
    160 curve-bspline leftovers, and the Wave 161
    BezierSurface leftover return ``None`` so those paths
    stay first-class. Opposite slab planes stay distinct.
    Never UpdateFace a leftover. #962 learned Offset of
    an ellipse leftover is not STEP-roundtrippable — do
    not invent that trap here.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'bspline_surface':
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    # There is no fillet-safe analytic equivalent that
    # keeps leftover identity without inventing grown
    # poles / knots. Leave the leftover in place.
    return None


def _make_offset_bspline_surface_solid(classified):
    """Refuse a grown-pole rebuild of Offset(BSplineSurface).

    Same class as #1022 dish / #1016 ``MakeRevol`` /
    #1011 ``MakePrism``: this builder only sees leftover
    poles / knots + offset. Do **not** rebuild an
    offset-0 leftover — Wave 158 laptop ``b0a1ff41``
    lost ``Housing.plane_0``. Never ``UpdateFace`` an
    Offset(BSplineSurface) leftover onto a box: #962
    learned Offset of an ellipse leftover is not
    STEP-roundtrippable — do not invent that trap
    here. There is no honest grown-pole solid.
    """
    if classified is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'bspline_surface':
        return None
    try:
        offset = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(offset) <= 1e-9:
        return None
    return None
