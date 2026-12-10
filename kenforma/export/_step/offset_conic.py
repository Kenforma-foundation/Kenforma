"""Offset leftover canonicalization for ellipse/hyperbola/parabola."""

from __future__ import annotations

from kenforma.export._step.offset_analytic import _any_perp3, _face_from_plane_wire, _make_prism_solid_from_face, _make_revol_solid_from_face, _offset_closed_wire
from kenforma.export._step.offset_common import _stored_is_unsafe_offset_or_bspline


def _classify_offset_extruded_ellipse_face(face):
    """Extruded-ellipse attrs of an Offset leftover face, or ``None``.

    Five-analytic leftovers stay on their Wave 146–150 paths.
    A basis extruded-ellipse (offset 0) is left alone — that
    is #788, not this leftover. A clean Extrusion of
    OffsetCurve (already the Wave 151 MakePrism) is
    fillet-safe and left alone. #915 classified Offset of
    a line / circle extrusion leftover; this walker is the
    leftover fillet-safe swap of the ellipse case, not a
    redo.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_extruded_ellipse_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_extruded_ellipse_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'extruded_ellipse':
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
    if attrs is None or attrs.get('kind') != 'extruded_ellipse':
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return attrs


def _canonicalize_offset_extruded_ellipse_faces(solid):
    """Swap Offset(Extrusion(ellipse)) leftovers for MakePrism.

    Wave 151: ``MakeFillet.Add`` on Offset(BSpline) rims is
    the same class as Wave 146 laptop ``9a813254``. Never
    feed that rim to MakeFillet. Swap only the extruded-
    ellipse leftover for a fresh ``MakePrism`` of the
    leftover ``OffsetCurve``. Do not invent grown major /
    minor. Five-analytic leftovers stay first-class
    (#956 ``MakeCylinder``, #947 ``MakeBox``, #944
    ``MakeCone``, #938 ``MakeSphere``, #931 ``MakeTorus``,
    #922 ``MakeCylinder``). Never UpdateFace an
    extruded-ellipse leftover.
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
        found = _classify_offset_extruded_ellipse_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    replacement = _prism_solid_equivalent_to_offset_extruded_ellipse_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _prism_solid_equivalent_to_offset_extruded_ellipse_leftover(
        classified, solid):
    """``MakePrism`` of the leftover OffsetCurve — never Offset rims.

    ``UpdateFace`` of a STEP-read Offset(Extrusion(ellipse))
    leftover keeps the leftover's p-curves; MakeFillet.Add
    then fails the same way Wave 146 laptop ``9a813254``
    failed on Offset(Torus). A fresh MakePrism of the
    leftover offset curve is fillet-safe. Identity still
    matches the imported ``Housing.offset_N`` via the
    basis oval + leftover offset. Five-analytic leftovers
    return ``None`` so those paths stay first-class.
    Opposite slab planes stay distinct. Do not invent
    grown major / minor.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'extruded_ellipse':
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    span = _extruded_ellipse_cap_span(classified, solid)
    if span is None:
        return None
    origin, height = span
    if height <= 1e-6:
        return None
    return _make_offset_ellipse_prism_solid(classified, origin, height)


def _ellipse_wire(axes, major, minor):
    """Closed ``gp_Elips`` wire — same MakeEdge path as a circle disk."""
    try:
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeWire,
        )
        from OCC.Core.gp import gp_Elips
    except ImportError:
        return None
    try:
        edge = BRepBuilderAPI_MakeEdge(gp_Elips(axes, major, minor)).Edge()
        wire = BRepBuilderAPI_MakeWire(edge).Wire()
    except Exception:
        return None
    return wire


def _offset_curve_ellipse_wire(axes, axis_dir, major, minor, offset_mm):
    """``Geom_OffsetCurve`` of the leftover oval as a closed wire."""
    import math
    try:
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeWire,
        )
        from OCC.Core.Geom import Geom_Ellipse, Geom_OffsetCurve, Geom_TrimmedCurve
        from OCC.Core.gp import gp_Dir
    except ImportError:
        return None
    try:
        elips = Geom_Ellipse(axes, major, minor)
    except TypeError:
        try:
            from OCC.Core.gp import gp_Elips
            elips = Geom_Ellipse(gp_Elips(axes, major, minor))
        except Exception:
            return None
    except Exception:
        return None
    try:
        off = Geom_OffsetCurve(elips, float(offset_mm), gp_Dir(*axis_dir))
    except TypeError:
        try:
            off = Geom_OffsetCurve(
                elips, float(offset_mm), gp_Dir(*axis_dir), True)
        except Exception:
            return None
    except Exception:
        return None
    try:
        trimmed = Geom_TrimmedCurve(off, 0.0, 2.0 * math.pi)
    except Exception:
        trimmed = off
    edge = None
    period = 2.0 * math.pi
    for maker in (
        lambda: BRepBuilderAPI_MakeEdge(trimmed),
        lambda: BRepBuilderAPI_MakeEdge(off, 0.0, period),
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
        wire = BRepBuilderAPI_MakeWire(edge).Wire()
    except Exception:
        return None
    try:
        if not wire.Closed():
            wire.Closed(True)
    except Exception:
        pass
    return wire


def _make_offset_ellipse_prism_solid(classified, origin, height):
    """``BRepPrimAPI_MakePrism`` of the leftover offset oval.

    Same class as #956 ``MakeCylinder`` / #947 ``MakeBox``:
    a fresh Make* of the leftover span, not sew-of-MakeFace
    rims and not ``MakePrism.Solid()`` (that method does not
    exist — Wave 151 laptop fell through to
    ``TopoDS::Shell`` on a sew compound). Peel the
    rectangular trim on classify; this builder only sees
    the leftover oval + offset + cap span. Opposite caps
    stay distinct.

    Prefer ``Geom_OffsetCurve`` of the oval (fillet-safe
    leftover identity, STEP-writable SurfaceOfExtrusion).
    ``BRepOffsetAPI_MakeOffset`` is the fallback wire —
    that path may BSpline-approximate. Never
    ``UpdateFace`` an Offset(Extrusion(ellipse)) leftover
    onto this prism: laptop ``ec41370a`` wrote ShapeType=2
    with ~20 ents and ``import_step`` found no
    ``Housing.*`` names.
    """
    if classified is None or origin is None or height is None:
        return None
    if not isinstance(classified, dict):
        return None
    try:
        loc = tuple(float(c) for c in origin)
        axis = tuple(float(c) for c in classified['axis'])
        major_dir = tuple(float(c) for c in classified['major_dir'])
        major = float(classified['major'])
        minor = float(classified['minor'])
        offset = float(classified.get('offset') or 0.0)
        h = float(height)
    except (KeyError, TypeError, ValueError):
        return None
    if (len(loc) != 3 or len(axis) != 3 or len(major_dir) != 3
            or major <= 1e-6 or minor <= 1e-6 or h <= 1e-6):
        return None
    if abs(offset) <= 1e-9:
        return None
    import math
    ax_len = math.sqrt(sum(c * c for c in axis))
    if ax_len <= 1e-12:
        return None
    axis = tuple(c / ax_len for c in axis)
    try:
        from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pln, gp_Pnt, gp_Vec
    except ImportError:
        return None
    try:
        axes = gp_Ax2(gp_Pnt(*loc), gp_Dir(*axis), gp_Dir(*major_dir))
    except Exception:
        try:
            axes = gp_Ax2(gp_Pnt(*loc), gp_Dir(*axis))
        except Exception:
            return None
    plane = gp_Pln(gp_Pnt(*loc), gp_Dir(*axis))
    vec = gp_Vec(*(c * h for c in axis))
    # OffsetCurve first — leftover identity without inventing
    # grown major / minor, and a SurfaceOfExtrusion STEP can
    # actually transfer (laptop ec41370a).
    off_wire = _offset_curve_ellipse_wire(
        axes, axis, major, minor, offset)
    if off_wire is None:
        basis = _ellipse_wire(axes, major, minor)
        off_wire = _offset_closed_wire(basis, offset)
    if off_wire is None:
        return None
    face = _face_from_plane_wire(plane, off_wire)
    if face is None:
        return None
    return _make_prism_solid_from_face(face, vec)


def _extruded_ellipse_cap_span(classified, solid):
    """``(origin, height)`` from leftover + canonic cap planes.

    Cap stations are the leftover planes whose normals align
    with the pull. Opposite discs stay distinct. Missing
    wraps or fewer than two caps return ``None`` so the
    sandbox can pin the refuse.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'extruded_ellipse':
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


def _classify_offset_revolved_ellipse_face(face):
    """Revolved-ellipse attrs of an Offset leftover face, or ``None``.

    Five-analytic leftovers stay on their Wave 146–150 paths.
    An extruded-ellipse leftover stays on the #962 path.
    A basis revolved-ellipse (offset 0) is left alone — that
    is #791, not this leftover. A clean Revolution of
    OffsetCurve (already the Wave 152 MakeRevol) is
    fillet-safe and left alone. #922 classified Offset of
    a circle / line revolution leftover; this walker is the
    leftover fillet-safe swap of the ellipse case, not a
    redo.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_revolved_ellipse_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_revolved_ellipse_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'revolved_ellipse':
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
    if attrs is None or attrs.get('kind') != 'revolved_ellipse':
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return attrs


def _canonicalize_offset_revolved_ellipse_faces(solid):
    """Swap Offset(Revolution(ellipse)) leftovers for MakeRevol.

    Wave 152: ``MakeFillet.Add`` on Offset(BSpline) rims is
    the same class as Wave 146 laptop ``9a813254``. Never
    feed that rim to MakeFillet. Swap only the revolved-
    ellipse leftover for a fresh ``MakeRevol`` of the
    leftover ``OffsetCurve``. Do not invent grown major /
    minor. Five-analytic leftovers stay first-class
    (#956 ``MakeCylinder``, #947 ``MakeBox``, #944
    ``MakeCone``, #938 ``MakeSphere``, #931 ``MakeTorus``,
    #922 ``MakeCylinder``). The Wave 151 extruded-ellipse
    leftover stays on ``MakePrism``. Never UpdateFace a
    revolved-ellipse leftover.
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
        found = _classify_offset_revolved_ellipse_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    replacement = _revol_solid_equivalent_to_offset_revolved_ellipse_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _revol_solid_equivalent_to_offset_revolved_ellipse_leftover(
        classified, solid):
    """``MakeRevol`` of the leftover OffsetCurve — never Offset rims.

    ``UpdateFace`` of a STEP-read Offset(Revolution(ellipse))
    leftover keeps the leftover's p-curves; MakeFillet.Add
    then fails the same way Wave 146 laptop ``9a813254``
    failed on Offset(Torus). A fresh MakeRevol of the
    leftover offset curve is fillet-safe. Identity still
    matches the imported ``Housing.offset_N`` via the
    basis oval + leftover offset. Five-analytic leftovers
    and the Wave 151 extruded-ellipse leftover return
    ``None`` so those paths stay first-class. Opposite
    meridian planes stay distinct — prefer UV / meridians,
    then a 2π/3 default. A π sector puts opposite
    meridians on one infinite plane (laptop #967). Do
    not invent grown major / minor.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'revolved_ellipse':
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    span = _revolved_ellipse_meridian_span(classified, solid)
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
    return _make_offset_ellipse_revol_solid(classified, angle, x_dir)


def _revolved_ellipse_meridian_span(classified, solid):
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
    if classified.get('kind') != 'revolved_ellipse':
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
            # Plane may still contain the axis if the reported
            # point is off-axis but the normal is ⟂ axis and
            # the axis point sits on the plane.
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
    x_dir = (
        axis[1] * n0[2] - axis[2] * n0[1],
        axis[2] * n0[0] - axis[0] * n0[2],
        axis[0] * n0[1] - axis[1] * n0[0],
    )
    x_len = math.sqrt(sum(c * c for c in x_dir))
    if x_len <= 1e-12:
        return None
    return angle, tuple(c / x_len for c in x_dir)


def _make_offset_ellipse_revol_solid(classified, angle, x_dir):
    """``BRepPrimAPI_MakeRevol`` of the leftover offset oval.

    Same class as #962 ``MakePrism`` / #956 ``MakeCylinder``:
    a fresh Make* of the leftover span, not sew-of-MakeFace
    rims and not ``MakeRevol.Solid()``. Peel the rectangular
    trim on classify; this builder only sees the leftover
    oval + offset + meridian span. Opposite caps stay
    distinct.

    Prefer ``Geom_OffsetCurve`` of the oval (fillet-safe
    leftover identity). ``BRepOffsetAPI_MakeOffset`` is the
    fallback wire. Never ``UpdateFace`` an
    Offset(Revolution(ellipse)) leftover onto this revolve:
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
        major_dir = tuple(float(c) for c in classified['major_dir'])
        major = float(classified['major'])
        minor = float(classified['minor'])
        offset = float(classified.get('offset') or 0.0)
        sweep = float(angle)
    except (KeyError, TypeError, ValueError):
        return None
    if (len(loc) != 3 or len(axis) != 3 or len(axis_point) != 3
            or len(major_dir) != 3
            or major <= 1e-6 or minor <= 1e-6 or sweep <= 1e-6):
        return None
    if abs(offset) <= 1e-9:
        return None
    import math
    ax_len = math.sqrt(sum(c * c for c in axis))
    if ax_len <= 1e-12:
        return None
    axis = tuple(c / ax_len for c in axis)
    try:
        from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pln, gp_Pnt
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
    try:
        axes = gp_Ax2(gp_Pnt(*loc), gp_Dir(*normal), gp_Dir(*major_dir))
    except Exception:
        try:
            axes = gp_Ax2(gp_Pnt(*loc), gp_Dir(*normal))
        except Exception:
            return None
    plane = gp_Pln(gp_Pnt(*loc), gp_Dir(*normal))
    try:
        ax1 = gp_Ax1(gp_Pnt(*axis_point), gp_Dir(*axis))
    except Exception:
        return None
    off_wire = _offset_curve_ellipse_wire(
        axes, normal, major, minor, offset)
    if off_wire is None:
        basis = _ellipse_wire(axes, major, minor)
        off_wire = _offset_closed_wire(basis, offset)
    if off_wire is None:
        return None
    face = _face_from_plane_wire(plane, off_wire)
    if face is None:
        return None
    return _make_revol_solid_from_face(face, ax1, sweep)


def _classify_offset_extruded_hyperbola_face(face):
    """Extruded-hyperbola attrs of an Offset leftover face, or ``None``.

    Five-analytic leftovers stay on their Wave 146–150 paths.
    Ellipse leftovers stay on the #962 / #967 paths. A basis
    extruded-hyperbola (offset 0) is left alone. A clean
    Extrusion of OffsetCurve (already the Wave 153 MakePrism)
    is fillet-safe and left alone. #915 classified Offset of
    a line / circle extrusion leftover; this walker is the
    leftover fillet-safe swap of the hyperbola case, not a
    redo.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_extruded_hyperbola_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_extruded_hyperbola_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'extruded_hyperbola':
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > 1e-9 and _stored_is_unsafe_offset_or_bspline(stored):
            return _attach_hyperbola_u_span(found, face)
    if not _stored_is_unsafe_offset_or_bspline(stored):
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is None or attrs.get('kind') != 'extruded_hyperbola':
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return _attach_hyperbola_u_span(attrs, face)


def _attach_hyperbola_u_span(attrs, face):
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


def _canonicalize_offset_extruded_hyperbola_faces(solid):
    """Swap Offset(Extrusion(hyperbola)) leftovers for MakePrism.

    Wave 153: ``MakeFillet.Add`` on Offset(BSpline) rims is
    the same class as Wave 146 laptop ``9a813254``. Never
    feed that rim to MakeFillet. Swap only the extruded-
    hyperbola leftover for a fresh ``MakePrism`` of the
    leftover ``OffsetCurve`` plus a closing chord. Do not
    invent grown major / minor. Five-analytic leftovers
    stay first-class (#956 ``MakeCylinder``, #947
    ``MakeBox``, #944 ``MakeCone``, #938 ``MakeSphere``,
    #931 ``MakeTorus``, #922 ``MakeCylinder``). Ellipse
    leftovers stay on #962 ``MakePrism`` / #967
    ``MakeRevol``. Never UpdateFace an extruded-hyperbola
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
        found = _classify_offset_extruded_hyperbola_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    replacement = _prism_solid_equivalent_to_offset_extruded_hyperbola_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _prism_solid_equivalent_to_offset_extruded_hyperbola_leftover(
        classified, solid):
    """``MakePrism`` of the leftover OffsetCurve — never Offset rims.

    ``UpdateFace`` of a STEP-read Offset(Extrusion(hyperbola))
    leftover keeps the leftover's p-curves; MakeFillet.Add
    then fails the same way Wave 146 laptop ``9a813254``
    failed on Offset(Torus). A fresh MakePrism of the
    leftover offset curve plus a closing chord is
    fillet-safe. Identity still matches the imported
    ``Housing.offset_N`` via the basis hyperbola + leftover
    offset. Five-analytic leftovers and ellipse leftovers
    return ``None`` so those paths stay first-class.
    Opposite slab planes stay distinct. Do not invent
    grown major / minor. Never UpdateFace a leftover.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'extruded_hyperbola':
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    span = _extruded_hyperbola_cap_span(classified, solid)
    if span is None:
        return None
    origin, height = span
    if height <= 1e-6:
        return None
    return _make_offset_hyperbola_prism_solid(classified, origin, height)


def _hyperbola_chord_wire(axes, major, minor, u1, u2):
    """Open hyperbola + closing chord — a closed planar wire."""
    try:
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeWire,
        )
        from OCC.Core.gp import gp_Hypr
    except ImportError:
        return None
    try:
        edge = BRepBuilderAPI_MakeEdge(gp_Hypr(axes, major, minor), u1, u2).Edge()
    except Exception:
        return None
    try:
        from OCC.Core.Geom import Geom_Hyperbola
        try:
            curve = Geom_Hyperbola(axes, major, minor)
        except TypeError:
            curve = Geom_Hyperbola(gp_Hypr(axes, major, minor))
        # Endpoints from the leftover curve. pythonocc has no
        # TopExp class on OCC.Core.TopExp (#974 laptop).
        chord = BRepBuilderAPI_MakeEdge(
            curve.Value(float(u1)), curve.Value(float(u2))).Edge()
        wire = BRepBuilderAPI_MakeWire(edge, chord).Wire()
    except Exception:
        return None
    return wire


def _offset_curve_hyperbola_wire(axes, axis_dir, major, minor, offset_mm,
                                 u1, u2):
    """``Geom_OffsetCurve`` of the leftover hyperbola plus a closing chord."""
    try:
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeWire,
        )
        from OCC.Core.Geom import Geom_Hyperbola, Geom_OffsetCurve, Geom_TrimmedCurve
        from OCC.Core.gp import gp_Dir
    except ImportError:
        return None
    try:
        hypr = Geom_Hyperbola(axes, major, minor)
    except TypeError:
        try:
            from OCC.Core.gp import gp_Hypr
            hypr = Geom_Hyperbola(gp_Hypr(axes, major, minor))
        except Exception:
            return None
    except Exception:
        return None
    try:
        off = Geom_OffsetCurve(hypr, float(offset_mm), gp_Dir(*axis_dir))
    except TypeError:
        try:
            off = Geom_OffsetCurve(
                hypr, float(offset_mm), gp_Dir(*axis_dir), True)
        except Exception:
            return None
    except Exception:
        return None
    try:
        trimmed = Geom_TrimmedCurve(off, float(u1), float(u2))
    except Exception:
        trimmed = off
    edge = None
    for maker in (
        lambda: BRepBuilderAPI_MakeEdge(trimmed),
        lambda: BRepBuilderAPI_MakeEdge(off, float(u1), float(u2)),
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
        # hyperbola+chord leftover disk.
        chord = BRepBuilderAPI_MakeEdge(
            sample.Value(float(u1)), sample.Value(float(u2))).Edge()
        wire = BRepBuilderAPI_MakeWire(edge, chord).Wire()
    except Exception:
        return None
    try:
        if not wire.Closed():
            wire.Closed(True)
    except Exception:
        pass
    return wire


def _make_offset_hyperbola_prism_solid(classified, origin, height):
    """``BRepPrimAPI_MakePrism`` of the leftover offset hyperbola+chord.

    Same class as #962 ``MakePrism`` / #956 ``MakeCylinder``:
    a fresh Make* of the leftover span, not sew-of-MakeFace
    rims and not ``MakePrism.Solid()``. Peel the rectangular
    trim on classify; this builder only sees the leftover
    hyperbola + offset + cap span. Opposite caps stay
    distinct. Prefer ``Geom_OffsetCurve`` of the hyperbola
    (fillet-safe leftover identity). Never ``UpdateFace`` an
    Offset(Extrusion(hyperbola)) leftover onto this prism:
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
        major_dir = tuple(float(c) for c in classified['major_dir'])
        major = float(classified['major'])
        minor = float(classified['minor'])
        offset = float(classified.get('offset') or 0.0)
        h = float(height)
    except (KeyError, TypeError, ValueError):
        return None
    try:
        u1 = float(classified.get('umin', -1.0))
        u2 = float(classified.get('umax', 1.0))
    except (TypeError, ValueError):
        u1, u2 = -1.0, 1.0
    if u2 <= u1:
        u1, u2 = -1.0, 1.0
    if (len(loc) != 3 or len(axis) != 3 or len(major_dir) != 3
            or major <= 1e-6 or minor <= 1e-6 or h <= 1e-6):
        return None
    if abs(offset) <= 1e-9:
        return None
    import math
    ax_len = math.sqrt(sum(c * c for c in axis))
    if ax_len <= 1e-12:
        return None
    axis = tuple(c / ax_len for c in axis)
    try:
        from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pln, gp_Pnt, gp_Vec
    except ImportError:
        return None
    try:
        axes = gp_Ax2(gp_Pnt(*loc), gp_Dir(*axis), gp_Dir(*major_dir))
    except Exception:
        try:
            axes = gp_Ax2(gp_Pnt(*loc), gp_Dir(*axis))
        except Exception:
            return None
    plane = gp_Pln(gp_Pnt(*loc), gp_Dir(*axis))
    vec = gp_Vec(*(c * h for c in axis))
    off_wire = _offset_curve_hyperbola_wire(
        axes, axis, major, minor, offset, u1, u2)
    if off_wire is None:
        basis = _hyperbola_chord_wire(axes, major, minor, u1, u2)
        off_wire = _offset_closed_wire(basis, offset)
    if off_wire is None:
        return None
    face = _face_from_plane_wire(plane, off_wire)
    if face is None:
        return None
    return _make_prism_solid_from_face(face, vec)


def _extruded_hyperbola_cap_span(classified, solid):
    """``(origin, height)`` from leftover + canonic cap planes.

    Cap stations are the leftover planes whose normals align
    with the pull. Opposite discs stay distinct. Missing
    wraps or fewer than two caps return ``None`` so the
    sandbox can pin the refuse.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'extruded_hyperbola':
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


def _classify_offset_revolved_hyperbola_face(face):
    """Revolved-hyperbola attrs of an Offset leftover face, or ``None``.

    Five-analytic leftovers stay on their Wave 146–150 paths.
    Ellipse leftovers stay on the #962 / #967 paths. An
    extruded-hyperbola leftover stays on the #974 path. A
    basis revolved-hyperbola (offset 0) is left alone. A
    clean Revolution of OffsetCurve (already the Wave 154
    MakeRevol) is fillet-safe and left alone. #922
    classified Offset of a circle / line revolution
    leftover; this walker is the leftover fillet-safe
    swap of the hyperbola case, not a redo.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_revolved_hyperbola_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_revolved_hyperbola_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'revolved_hyperbola':
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > 1e-9 and _stored_is_unsafe_offset_or_bspline(stored):
            return _attach_hyperbola_u_span(found, face)
    if not _stored_is_unsafe_offset_or_bspline(stored):
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is None or attrs.get('kind') != 'revolved_hyperbola':
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return _attach_hyperbola_u_span(attrs, face)


def _canonicalize_offset_revolved_hyperbola_faces(solid):
    """Swap Offset(Revolution(hyperbola)) leftovers for MakeRevol.

    Wave 154: ``MakeFillet.Add`` on Offset(BSpline) rims is
    the same class as Wave 146 laptop ``9a813254``. Never
    feed that rim to MakeFillet. Swap only the revolved-
    hyperbola leftover for a fresh ``MakeRevol`` of the
    leftover ``OffsetCurve`` plus a closing chord. Do not
    invent grown major / minor. Five-analytic leftovers
    stay first-class (#956 ``MakeCylinder``, #947
    ``MakeBox``, #944 ``MakeCone``, #938 ``MakeSphere``,
    #931 ``MakeTorus``, #922 ``MakeCylinder``). Ellipse
    leftovers stay on #962 ``MakePrism`` / #967
    ``MakeRevol``. The Wave 153 extruded-hyperbola leftover
    stays on ``MakePrism``. Never UpdateFace a
    revolved-hyperbola leftover.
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
        found = _classify_offset_revolved_hyperbola_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    replacement = _revol_solid_equivalent_to_offset_revolved_hyperbola_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _revol_solid_equivalent_to_offset_revolved_hyperbola_leftover(
        classified, solid):
    """``MakeRevol`` of the leftover OffsetCurve — never Offset rims.

    ``UpdateFace`` of a STEP-read Offset(Revolution(hyperbola))
    leftover keeps the leftover's p-curves; MakeFillet.Add
    then fails the same way Wave 146 laptop ``9a813254``
    failed on Offset(Torus). A fresh MakeRevol of the
    leftover offset curve plus a closing chord is
    fillet-safe. Identity still matches the imported
    ``Housing.offset_N`` via the basis hyperbola + leftover
    offset. Five-analytic leftovers, ellipse leftovers, and
    the Wave 153 extruded-hyperbola leftover return ``None``
    so those paths stay first-class. Opposite meridian
    planes stay distinct — prefer UV / meridians, then a
    2π/3 default. A π sector puts opposite meridians on
    one infinite plane (laptop #967). Do not invent grown
    major / minor.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'revolved_hyperbola':
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    span = _revolved_hyperbola_meridian_span(classified, solid)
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
    return _make_offset_hyperbola_revol_solid(classified, angle, x_dir)


def _revolved_hyperbola_meridian_span(classified, solid):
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
    if classified.get('kind') != 'revolved_hyperbola':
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
            # Plane may still contain the axis if the reported
            # point is off-axis but the normal is ⟂ axis and
            # the axis point sits on the plane.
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
    x_dir = (
        axis[1] * n0[2] - axis[2] * n0[1],
        axis[2] * n0[0] - axis[0] * n0[2],
        axis[0] * n0[1] - axis[1] * n0[0],
    )
    x_len = math.sqrt(sum(c * c for c in x_dir))
    if x_len <= 1e-12:
        return None
    return angle, tuple(c / x_len for c in x_dir)


def _make_offset_hyperbola_revol_solid(classified, angle, x_dir):
    """``BRepPrimAPI_MakeRevol`` of the leftover offset hyperbola+chord.

    Same class as #967 ``MakeRevol`` / #974 ``MakePrism``:
    a fresh Make* of the leftover span, not sew-of-MakeFace
    rims and not ``MakeRevol.Solid()``. Peel the rectangular
    trim on classify; this builder only sees the leftover
    hyperbola + offset + meridian span. Opposite caps stay
    distinct. Prefer ``Geom_OffsetCurve`` of the hyperbola
    (fillet-safe leftover identity). Never ``UpdateFace`` an
    Offset(Revolution(hyperbola)) leftover onto this revolve:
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
        major_dir = tuple(float(c) for c in classified['major_dir'])
        major = float(classified['major'])
        minor = float(classified['minor'])
        offset = float(classified.get('offset') or 0.0)
        sweep = float(angle)
    except (KeyError, TypeError, ValueError):
        return None
    try:
        u1 = float(classified.get('umin', -1.0))
        u2 = float(classified.get('umax', 1.0))
    except (TypeError, ValueError):
        u1, u2 = -1.0, 1.0
    if u2 <= u1:
        u1, u2 = -1.0, 1.0
    if (len(loc) != 3 or len(axis) != 3 or len(axis_point) != 3
            or len(major_dir) != 3
            or major <= 1e-6 or minor <= 1e-6 or sweep <= 1e-6):
        return None
    if abs(offset) <= 1e-9:
        return None
    import math
    ax_len = math.sqrt(sum(c * c for c in axis))
    if ax_len <= 1e-12:
        return None
    axis = tuple(c / ax_len for c in axis)
    try:
        from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pln, gp_Pnt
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
    try:
        axes = gp_Ax2(gp_Pnt(*loc), gp_Dir(*normal), gp_Dir(*major_dir))
    except Exception:
        try:
            axes = gp_Ax2(gp_Pnt(*loc), gp_Dir(*normal))
        except Exception:
            return None
    plane = gp_Pln(gp_Pnt(*loc), gp_Dir(*normal))
    try:
        ax1 = gp_Ax1(gp_Pnt(*axis_point), gp_Dir(*axis))
    except Exception:
        return None
    off_wire = _offset_curve_hyperbola_wire(
        axes, normal, major, minor, offset, u1, u2)
    if off_wire is None:
        basis = _hyperbola_chord_wire(axes, major, minor, u1, u2)
        off_wire = _offset_closed_wire(basis, offset)
    if off_wire is None:
        return None
    face = _face_from_plane_wire(plane, off_wire)
    if face is None:
        return None
    return _make_revol_solid_from_face(face, ax1, sweep)


def _classify_offset_extruded_parabola_face(face):
    """Extruded-parabola attrs of an Offset leftover face, or ``None``.

    Five-analytic leftovers stay on their Wave 146–150 paths.
    Ellipse leftovers stay on the #962 / #967 paths. Hyperbola
    leftovers stay on the #974 / #978 paths. A basis
    extruded-parabola (offset 0) is left alone. A clean
    Extrusion of OffsetCurve (already the Wave 155 MakePrism)
    is fillet-safe and left alone. #915 classified Offset of
    a line / circle extrusion leftover; this walker is the
    leftover fillet-safe swap of the parabola case, not a
    redo.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_extruded_parabola_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_extruded_parabola_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'extruded_parabola':
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > 1e-9 and _stored_is_unsafe_offset_or_bspline(stored):
            return _attach_parabola_u_span(found, face)
    if not _stored_is_unsafe_offset_or_bspline(stored):
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is None or attrs.get('kind') != 'extruded_parabola':
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return _attach_parabola_u_span(attrs, face)


def _attach_parabola_u_span(attrs, face):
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


def _canonicalize_offset_extruded_parabola_faces(solid):
    """Swap Offset(Extrusion(parabola)) leftovers for MakePrism.

    Wave 155: ``MakeFillet.Add`` on Offset(BSpline) rims is
    the same class as Wave 146 laptop ``9a813254``. Never
    feed that rim to MakeFillet. Swap only the extruded-
    parabola leftover for a fresh ``MakePrism`` of the
    leftover ``OffsetCurve`` plus a closing chord. Do not
    invent a grown focal. Five-analytic leftovers stay
    first-class (#956 ``MakeCylinder``, #947 ``MakeBox``,
    #944 ``MakeCone``, #938 ``MakeSphere``, #931
    ``MakeTorus``, #922 ``MakeCylinder``). Ellipse leftovers
    stay on #962 ``MakePrism`` / #967 ``MakeRevol``.
    Hyperbola leftovers stay on #974 ``MakePrism`` /
    #978 ``MakeRevol``. Never UpdateFace an extruded-
    parabola leftover.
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
        found = _classify_offset_extruded_parabola_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    replacement = _prism_solid_equivalent_to_offset_extruded_parabola_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _prism_solid_equivalent_to_offset_extruded_parabola_leftover(
        classified, solid):
    """``MakePrism`` of the leftover OffsetCurve — never Offset rims.

    ``UpdateFace`` of a STEP-read Offset(Extrusion(parabola))
    leftover keeps the leftover's p-curves; MakeFillet.Add
    then fails the same way Wave 146 laptop ``9a813254``
    failed on Offset(Torus). A fresh MakePrism of the
    leftover offset curve plus a closing chord is
    fillet-safe. Identity still matches the imported
    ``Housing.offset_N`` via the basis parabola + leftover
    offset. Five-analytic leftovers, ellipse leftovers,
    and hyperbola leftovers return ``None`` so those
    paths stay first-class. Opposite slab planes stay
    distinct. Do not invent a grown focal. Never
    UpdateFace a leftover.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'extruded_parabola':
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    span = _extruded_parabola_cap_span(classified, solid)
    if span is None:
        return None
    origin, height = span
    if height <= 1e-6:
        return None
    return _make_offset_parabola_prism_solid(classified, origin, height)


def _parabola_chord_wire(axes, focal, u1, u2):
    """Open parabola + closing chord — a closed planar wire."""
    try:
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeWire,
        )
        from OCC.Core.gp import gp_Parab
    except ImportError:
        return None
    try:
        edge = BRepBuilderAPI_MakeEdge(gp_Parab(axes, focal), u1, u2).Edge()
    except Exception:
        return None
    try:
        from OCC.Core.Geom import Geom_Parabola
        try:
            curve = Geom_Parabola(axes, focal)
        except TypeError:
            curve = Geom_Parabola(gp_Parab(axes, focal))
        # Endpoints from the leftover curve. pythonocc has no
        # TopExp class on OCC.Core.TopExp (#974 laptop).
        chord = BRepBuilderAPI_MakeEdge(
            curve.Value(float(u1)), curve.Value(float(u2))).Edge()
        wire = BRepBuilderAPI_MakeWire(edge, chord).Wire()
    except Exception:
        return None
    return wire


def _offset_curve_parabola_wire(axes, axis_dir, focal, offset_mm, u1, u2):
    """``Geom_OffsetCurve`` of the leftover parabola plus a closing chord."""
    try:
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeWire,
        )
        from OCC.Core.Geom import Geom_OffsetCurve, Geom_Parabola, Geom_TrimmedCurve
        from OCC.Core.gp import gp_Dir
    except ImportError:
        return None
    try:
        parab = Geom_Parabola(axes, focal)
    except TypeError:
        try:
            from OCC.Core.gp import gp_Parab
            parab = Geom_Parabola(gp_Parab(axes, focal))
        except Exception:
            return None
    except Exception:
        return None
    try:
        off = Geom_OffsetCurve(parab, float(offset_mm), gp_Dir(*axis_dir))
    except TypeError:
        try:
            off = Geom_OffsetCurve(
                parab, float(offset_mm), gp_Dir(*axis_dir), True)
        except Exception:
            return None
    except Exception:
        return None
    try:
        trimmed = Geom_TrimmedCurve(off, float(u1), float(u2))
    except Exception:
        trimmed = off
    edge = None
    for maker in (
        lambda: BRepBuilderAPI_MakeEdge(trimmed),
        lambda: BRepBuilderAPI_MakeEdge(off, float(u1), float(u2)),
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
        # parabola+chord leftover disk.
        chord = BRepBuilderAPI_MakeEdge(
            sample.Value(float(u1)), sample.Value(float(u2))).Edge()
        wire = BRepBuilderAPI_MakeWire(edge, chord).Wire()
    except Exception:
        return None
    try:
        if not wire.Closed():
            wire.Closed(True)
    except Exception:
        pass
    return wire


def _make_offset_parabola_prism_solid(classified, origin, height):
    """``BRepPrimAPI_MakePrism`` of the leftover offset parabola+chord.

    Same class as #974 ``MakePrism`` / #962 ``MakePrism`` /
    #956 ``MakeCylinder``: a fresh Make* of the leftover
    span, not sew-of-MakeFace rims and not
    ``MakePrism.Solid()``. Peel the rectangular trim on
    classify; this builder only sees the leftover
    parabola + offset + cap span. Opposite caps stay
    distinct. Prefer ``Geom_OffsetCurve`` of the parabola
    (fillet-safe leftover identity). Never ``UpdateFace`` an
    Offset(Extrusion(parabola)) leftover onto this prism:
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
        major_dir = tuple(float(c) for c in classified['major_dir'])
        focal = float(classified['focal'])
        offset = float(classified.get('offset') or 0.0)
        h = float(height)
    except (KeyError, TypeError, ValueError):
        return None
    try:
        u1 = float(classified.get('umin', -8.0))
        u2 = float(classified.get('umax', 8.0))
    except (TypeError, ValueError):
        u1, u2 = -8.0, 8.0
    if u2 <= u1:
        u1, u2 = -8.0, 8.0
    if (len(loc) != 3 or len(axis) != 3 or len(major_dir) != 3
            or focal <= 1e-6 or h <= 1e-6):
        return None
    if abs(offset) <= 1e-9:
        return None
    import math
    ax_len = math.sqrt(sum(c * c for c in axis))
    if ax_len <= 1e-12:
        return None
    axis = tuple(c / ax_len for c in axis)
    try:
        from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pln, gp_Pnt, gp_Vec
    except ImportError:
        return None
    try:
        axes = gp_Ax2(gp_Pnt(*loc), gp_Dir(*axis), gp_Dir(*major_dir))
    except Exception:
        try:
            axes = gp_Ax2(gp_Pnt(*loc), gp_Dir(*axis))
        except Exception:
            return None
    plane = gp_Pln(gp_Pnt(*loc), gp_Dir(*axis))
    vec = gp_Vec(*(c * h for c in axis))
    off_wire = _offset_curve_parabola_wire(
        axes, axis, focal, offset, u1, u2)
    if off_wire is None:
        basis = _parabola_chord_wire(axes, focal, u1, u2)
        off_wire = _offset_closed_wire(basis, offset)
    if off_wire is None:
        return None
    face = _face_from_plane_wire(plane, off_wire)
    if face is None:
        return None
    return _make_prism_solid_from_face(face, vec)


def _extruded_parabola_cap_span(classified, solid):
    """``(origin, height)`` from leftover + canonic cap planes.

    Cap stations are the leftover planes whose normals align
    with the pull. Opposite discs stay distinct. Missing
    wraps or fewer than two caps return ``None`` so the
    sandbox can pin the refuse.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'extruded_parabola':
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


def _classify_offset_revolved_parabola_face(face):
    """Revolved-parabola attrs of an Offset leftover face, or ``None``.

    Five-analytic leftovers stay on their Wave 146–150 paths.
    Ellipse leftovers stay on the #962 / #967 paths. Hyperbola
    leftovers stay on the #974 / #978 paths. An
    extruded-parabola leftover stays on the #987 path. A
    basis revolved-parabola (offset 0) is left alone. A
    clean Revolution of OffsetCurve (already the Wave 156
    MakeRevol) is fillet-safe and left alone. #922
    classified Offset of a circle / line revolution
    leftover; this walker is the leftover fillet-safe
    swap of the parabola case, not a redo.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_revolved_parabola_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_revolved_parabola_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'revolved_parabola':
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > 1e-9 and _stored_is_unsafe_offset_or_bspline(stored):
            return _attach_parabola_u_span(found, face)
    if not _stored_is_unsafe_offset_or_bspline(stored):
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is None or attrs.get('kind') != 'revolved_parabola':
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return _attach_parabola_u_span(attrs, face)


def _canonicalize_offset_revolved_parabola_faces(solid):
    """Swap Offset(Revolution(parabola)) leftovers for MakeRevol.

    Wave 156: ``MakeFillet.Add`` on Offset(BSpline) rims is
    the same class as Wave 146 laptop ``9a813254``. Never
    feed that rim to MakeFillet. Swap only the revolved-
    parabola leftover for a fresh ``MakeRevol`` of the
    leftover ``OffsetCurve`` plus a closing chord. Do not
    invent a grown focal. Five-analytic leftovers
    stay first-class (#956 ``MakeCylinder``, #947
    ``MakeBox``, #944 ``MakeCone``, #938 ``MakeSphere``,
    #931 ``MakeTorus``, #922 ``MakeCylinder``). Ellipse
    leftovers stay on #962 ``MakePrism`` / #967
    ``MakeRevol``. Hyperbola leftovers stay on
    #974 ``MakePrism`` / #978 ``MakeRevol``. The Wave
    155 extruded-parabola leftover stays on
    ``MakePrism``. Never UpdateFace a
    revolved-parabola leftover.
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
        found = _classify_offset_revolved_parabola_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    replacement = _revol_solid_equivalent_to_offset_revolved_parabola_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _revol_solid_equivalent_to_offset_revolved_parabola_leftover(
        classified, solid):
    """``MakeRevol`` of the leftover OffsetCurve — never Offset rims.

    ``UpdateFace`` of a STEP-read Offset(Revolution(parabola))
    leftover keeps the leftover's p-curves; MakeFillet.Add
    then fails the same way Wave 146 laptop ``9a813254``
    failed on Offset(Torus). A fresh MakeRevol of the
    leftover offset curve plus a closing chord is
    fillet-safe. Identity still matches the imported
    ``Housing.offset_N`` via the basis parabola + leftover
    offset. Five-analytic leftovers, ellipse leftovers,
    hyperbola leftovers, and the Wave 155 extruded-parabola
    leftover return ``None`` so those paths stay first-class.
    Opposite meridian planes stay distinct — prefer UV /
    meridians, then a 2π/3 default. A π sector puts
    opposite meridians on one infinite plane (laptop #967).
    Do not invent a grown focal.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'revolved_parabola':
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    span = _revolved_parabola_meridian_span(classified, solid)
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
    return _make_offset_parabola_revol_solid(classified, angle, x_dir)


def _revolved_parabola_meridian_span(classified, solid):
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
    if classified.get('kind') != 'revolved_parabola':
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
            # Plane may still contain the axis if the reported
            # point is off-axis but the normal is ⟂ axis and
            # the axis point sits on the plane.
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
    x_dir = (
        axis[1] * n0[2] - axis[2] * n0[1],
        axis[2] * n0[0] - axis[0] * n0[2],
        axis[0] * n0[1] - axis[1] * n0[0],
    )
    x_len = math.sqrt(sum(c * c for c in x_dir))
    if x_len <= 1e-12:
        return None
    return angle, tuple(c / x_len for c in x_dir)


def _make_offset_parabola_revol_solid(classified, angle, x_dir):
    """``BRepPrimAPI_MakeRevol`` of the leftover offset parabola+chord.

    Same class as #978 ``MakeRevol`` / #987 ``MakePrism``:
    a fresh Make* of the leftover span, not sew-of-MakeFace
    rims and not ``MakeRevol.Solid()``. Peel the rectangular
    trim on classify; this builder only sees the leftover
    parabola + offset + meridian span. Opposite caps stay
    distinct. Prefer ``Geom_OffsetCurve`` of the parabola
    (fillet-safe leftover identity). Never ``UpdateFace`` an
    Offset(Revolution(parabola)) leftover onto this revolve:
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
        major_dir = tuple(float(c) for c in classified['major_dir'])
        focal = float(classified['focal'])
        offset = float(classified.get('offset') or 0.0)
        sweep = float(angle)
    except (KeyError, TypeError, ValueError):
        return None
    try:
        u1 = float(classified.get('umin', -8.0))
        u2 = float(classified.get('umax', 8.0))
    except (TypeError, ValueError):
        u1, u2 = -8.0, 8.0
    if u2 <= u1:
        u1, u2 = -8.0, 8.0
    if (len(loc) != 3 or len(axis) != 3 or len(axis_point) != 3
            or len(major_dir) != 3
            or focal <= 1e-6 or sweep <= 1e-6):
        return None
    if abs(offset) <= 1e-9:
        return None
    import math
    ax_len = math.sqrt(sum(c * c for c in axis))
    if ax_len <= 1e-12:
        return None
    axis = tuple(c / ax_len for c in axis)
    try:
        from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pln, gp_Pnt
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
    try:
        axes = gp_Ax2(gp_Pnt(*loc), gp_Dir(*normal), gp_Dir(*major_dir))
    except Exception:
        try:
            axes = gp_Ax2(gp_Pnt(*loc), gp_Dir(*normal))
        except Exception:
            return None
    plane = gp_Pln(gp_Pnt(*loc), gp_Dir(*normal))
    try:
        ax1 = gp_Ax1(gp_Pnt(*axis_point), gp_Dir(*axis))
    except Exception:
        return None
    off_wire = _offset_curve_parabola_wire(
        axes, normal, focal, offset, u1, u2)
    if off_wire is None:
        basis = _parabola_chord_wire(axes, focal, u1, u2)
        off_wire = _offset_closed_wire(basis, offset)
    if off_wire is None:
        return None
    face = _face_from_plane_wire(plane, off_wire)
    if face is None:
        return None
    return _make_revol_solid_from_face(face, ax1, sweep)
