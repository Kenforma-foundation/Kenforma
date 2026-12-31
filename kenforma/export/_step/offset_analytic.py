"""Offset leftover canonicalization for the five analytics."""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)
_OCC_STEP_ERRORS = (RuntimeError, AttributeError, TypeError, ValueError, IndexError, KeyError, ArithmeticError)

from kenforma.export._step.offset_common import _stored_is_unsafe_offset_or_bspline


def _offset_of_canonic_like_896(classified, stored):
    """Offset of the equivalent canonic — the leftover #896 fillets.

    ``Geom_OffsetSurface.Surface()`` of a plane / cylinder /
    cone / sphere / torus basis is that analytic (offset
    already applied). Offset of a revolution leftover is a
    BSpline, so MakeFillet never sees a real cylinder.
    Prefer ``Surface()`` when it already is analytic. Otherwise
    un-apply the offset, build that canonic basis, and wrap
    ``OffsetSurface`` again — the same leftover #896 / #915
    hand MakeFillet. Missing wraps return ``None``.
    """
    if not isinstance(classified, dict):
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _downcast_offset_surface,
        _geom_surface_analytic_attrs,
        _offset_distance,
        _offset_equivalent_surface,
        _peel_trimmed_surface,
        offset_analytic_attrs,
    )

    peeled = _peel_trimmed_surface(stored) if stored is not None else None
    offset_h = _downcast_offset_surface(peeled) if peeled is not None else None
    if offset_h is not None:
        equiv = _offset_equivalent_surface(offset_h)
        if equiv is not None:
            try:
                attrs = _geom_surface_analytic_attrs(equiv)
            except Exception:
                attrs = None
            if attrs and attrs.get('kind') in (
                    'plane', 'cylinder', 'cone', 'sphere', 'torus'):
                return equiv
    delta = _offset_distance(offset_h) if offset_h is not None else None
    basis_attrs = classified
    if delta:
        basis_attrs = offset_analytic_attrs(classified, -float(delta))
        if basis_attrs is None:
            basis_attrs = classified
            delta = None
    basis = _canonic_geom_from_analytic_attrs(basis_attrs)
    if basis is None:
        return None
    if not delta:
        return basis
    try:
        from OCC.Core.Geom import Geom_OffsetSurface
        try:
            return Geom_OffsetSurface(basis, float(delta))
        except TypeError:
            return Geom_OffsetSurface(basis, float(delta), True)
    except Exception:
        return basis


def _rebuild_face_on_surface(face, geom):
    """New face: existing 3D wire on ``geom``, p-curves recomputed.

    ``UpdateFace`` keeps the leftover's p-curves, which belong to
    Offset(Revolution) UV. #896 MakeFace-then-sew builds p-curves
    on the Offset of a canonic; do the same so MakeFillet sees
    cylinder∩plane, not a BSpline leftover.
    """
    if face is None or geom is None:
        return None
    try:
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
        from OCC.Core.BRepTools import breptools
        from OCC.Core.TopAbs import TopAbs_REVERSED
    except ImportError:
        return None
    try:
        wire = breptools.OuterWire(face)
    except Exception:
        return None
    if wire is None:
        return None
    try:
        if wire.IsNull():
            return None
    except _OCC_STEP_ERRORS as exc:
        logger.debug('offset_analytic fallback: %s', exc)
    maker = None
    try:
        maker = BRepBuilderAPI_MakeFace(geom, wire)
    except TypeError:
        try:
            maker = BRepBuilderAPI_MakeFace(geom, wire, 1e-6)
        except Exception:
            return None
    except Exception:
        return None
    try:
        if maker is None or not maker.IsDone():
            return None
        new_face = maker.Face()
    except Exception:
        return None
    if new_face is None:
        return None
    try:
        if face.Orientation() == TopAbs_REVERSED:
            new_face.Reverse()
    except _OCC_STEP_ERRORS as exc:
        logger.debug('offset_analytic fallback: %s', exc)
    return new_face


def _canonic_geom_from_analytic_attrs(attrs):
    """``Geom_*`` handle for a classified analytic, or ``None``.

    Pure enough that the sandbox can pin the dispatch; the OCC
    constructors run only when pythonocc is present.
    """
    if not isinstance(attrs, dict):
        return None
    kind = attrs.get('kind')
    try:
        from OCC.Core.Geom import (
            Geom_ConicalSurface,
            Geom_CylindricalSurface,
            Geom_Plane,
            Geom_SphericalSurface,
            Geom_ToroidalSurface,
        )
        from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pln, gp_Pnt
    except ImportError:
        return None

    def ax3(point, direction):
        return gp_Ax3(gp_Pnt(*point), gp_Dir(*direction))

    try:
        if kind == 'plane':
            return Geom_Plane(gp_Pln(
                gp_Pnt(*attrs['point']), gp_Dir(*attrs['normal'])))
        if kind == 'cylinder':
            return Geom_CylindricalSurface(
                ax3(attrs['point'], attrs['axis']), float(attrs['radius']))
        if kind == 'sphere':
            return Geom_SphericalSurface(
                ax3(attrs['center'], (0.0, 0.0, 1.0)),
                float(attrs['radius']))
        if kind == 'torus':
            return Geom_ToroidalSurface(
                ax3(attrs['center'], attrs['axis']),
                float(attrs['major_radius']),
                float(attrs['minor_radius']))
        if kind == 'cone':
            frame = ax3(attrs['apex'], attrs['axis'])
            half = float(attrs['half_angle'])
            try:
                return Geom_ConicalSurface(frame, half, 0.0)
            except TypeError:
                from OCC.Core.gp import gp_Cone
                return Geom_ConicalSurface(gp_Cone(frame, half, 0.0))
    except Exception:
        return None
    return None


def _cylinder_solid_equivalent_to_offset_revolution(classified, solid):
    """``MakeCylinder`` of the grown leftover — the solid #896 fillets.

    ``UpdateFace`` of a STEP-read Offset(Revolution) to a canonic
    cylinder keeps the leftover's p-curves; MakeFillet then
    segfaults or refuses the rims. A fresh canonic cylinder of
    the same axis / radius / cap span is the solid those
    slices already fillet. Identity still matches the imported
    ``Housing.offset_N`` via the classified analytic.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'cylinder':
        return None
    try:
        axis = tuple(float(c) for c in classified['axis'])
        point = tuple(float(c) for c in classified['point'])
        radius = float(classified['radius'])
    except (KeyError, TypeError, ValueError):
        return None
    if radius <= 0.0 or len(axis) != 3 or len(point) != 3:
        return None
    try:
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
        from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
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
    try:
        return BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(*origin), gp_Dir(*axis)), radius, height,
        ).Solid()
    except Exception:
        return None


def _torus_solid_equivalent_to_offset_leftover(classified, solid):
    """``MakeTorus`` of the grown leftover — never Offset(BSpline) rims.

    ``UpdateFace`` of a STEP-read Offset(Torus) leftover keeps the
    leftover's p-curves; MakeFillet.Add then segfaults (Wave 146
    laptop ``9a813254``, same class as #922 OffsetRevolution).
    A fresh canonic torus of the same axis / major / minor /
    meridian span is fillet-safe. Identity still matches the
    imported ``Housing.offset_N`` via the classified analytic.
    A cylinder / sphere / cone / plane leftover returns
    ``None`` so those paths stay first-class. When OCC is
    present and the leftover is a torus, prefer UV span, then
    meridian caps, then a 2π/3 default — never fall through to
    UpdateFace. A π sector puts opposite meridians on one
    infinite plane; do not collapse distinct opposite-cap leftovers
    into one identity (same as #922 / #896 opposite slabs).
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'torus':
        return None
    try:
        axis = tuple(float(c) for c in classified['axis'])
        center = tuple(float(c) for c in classified['center'])
        major = float(classified['major_radius'])
        minor = float(classified['minor_radius'])
    except (KeyError, TypeError, ValueError):
        return None
    if (major <= 0.0 or minor <= 0.0
            or len(axis) != 3 or len(center) != 3):
        return None
    import math
    ax_len = math.sqrt(sum(c * c for c in axis))
    if ax_len <= 1e-12:
        return None
    axis = tuple(c / ax_len for c in axis)
    span = _torus_wall_uv_span(classified, solid)
    if span is None:
        span = _torus_meridian_span(classified, solid)
    if span is None:
        span = (2.0 * math.pi / 3.0, _any_perp3(axis))
    if span is None:
        return None
    angle, x_dir = span
    return _make_torus_solid(center, axis, major, minor, angle, x_dir)


def _make_torus_solid(center, axis, major, minor, angle, x_dir):
    """``BRepPrimAPI_MakeTorus`` of the classified leftover, or ``None``."""
    try:
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeTorus
        from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
    except ImportError:
        return None
    try:
        origin = gp_Pnt(*center)
        vz = gp_Dir(*axis)
        vx = gp_Dir(*x_dir) if x_dir is not None else None
    except Exception:
        return None
    axes = None
    if vx is not None:
        try:
            axes = gp_Ax2(origin, vz, vx)
        except TypeError:
            axes = None
    if axes is None:
        try:
            axes = gp_Ax2(origin, vz)
        except Exception:
            return None
    try:
        return BRepPrimAPI_MakeTorus(axes, major, minor, float(angle)).Solid()
    except TypeError:
        try:
            return BRepPrimAPI_MakeTorus(axes, major, minor).Solid()
        except Exception:
            return None
    except Exception:
        return None


def _any_perp3(axis):
    """A unit vector perpendicular to ``axis``, or ``None``."""
    if axis is None or len(axis) != 3:
        return None
    ref = (0.0, 0.0, 1.0) if abs(axis[2]) < 0.9 else (1.0, 0.0, 0.0)
    crossed = (
        axis[1] * ref[2] - axis[2] * ref[1],
        axis[2] * ref[0] - axis[0] * ref[2],
        axis[0] * ref[1] - axis[1] * ref[0],
    )
    length = (crossed[0] ** 2 + crossed[1] ** 2 + crossed[2] ** 2) ** 0.5
    if length <= 1e-12:
        return None
    return (crossed[0] / length, crossed[1] / length, crossed[2] / length)


def _torus_wall_uv_span(classified, solid):
    """``(angle_rad, x_dir)`` from the leftover wall UV, or ``None``.

    After STEP the meridian planes may drift; the wall's U
    period is the authored sweep. A full 2π leftover is not
    a sector — fall through to meridians / default 2π/3 so
    MakeFillet still sees real rims. A π default would put
    opposite meridians on one plane and collapse leftover
    identity.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    try:
        axis = tuple(float(c) for c in classified['axis'])
        center = tuple(float(c) for c in classified['center'])
    except (KeyError, TypeError, ValueError):
        return None
    if len(axis) != 3 or len(center) != 3:
        return None
    import math
    ax_len = math.sqrt(sum(c * c for c in axis))
    if ax_len <= 1e-12:
        return None
    axis = tuple(c / ax_len for c in axis)
    try:
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.BRepTools import breptools
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
    except ImportError:
        return None
    two_pi = 2.0 * math.pi
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        try:
            attrs = occ_face_attrs(face)
        except Exception:
            continue
        if attrs.get('kind') != 'torus':
            continue
        try:
            umin, umax, _vmin, _vmax = breptools.UVBounds(face)
            angle = abs(float(umax) - float(umin))
        except Exception:
            continue
        if angle > two_pi + 0.25:
            angle = math.fmod(angle, two_pi)
        if angle < 0.05 or angle > two_pi - 0.05:
            continue
        # A π leftover puts meridians on one plane; skip so
        # the 2π/3 default keeps opposite-cap leftovers
        # distinct.
        if abs(angle - math.pi) < 0.05:
            continue
        x_dir = None
        try:
            geom = BRep_Tool.Surface(face)
            mid_v = 0.5 * (float(_vmin) + float(_vmax))
            pnt = geom.Value(float(umin), mid_v)
            radial = (
                pnt.X() - center[0],
                pnt.Y() - center[1],
                pnt.Z() - center[2],
            )
            along = sum(radial[i] * axis[i] for i in range(3))
            x = tuple(radial[i] - along * axis[i] for i in range(3))
            x_len = math.sqrt(sum(c * c for c in x))
            if x_len > 1e-12:
                x_dir = tuple(c / x_len for c in x)
        except Exception:
            x_dir = None
        if x_dir is None:
            x_dir = _any_perp3(axis)
        if x_dir is None:
            continue
        return angle, x_dir
    return None


def _torus_meridian_span(classified, solid):
    """``(angle_rad, x_dir)`` from two meridian caps, or ``None``.

    A torus-sector leftover has planar meridians that contain
    the axis. The angle between those plane normals is the
    authored span. A π pair puts opposite caps on one
    infinite plane — construction and the default stay at
    2π/3 so those leftovers stay distinct. ``x_dir`` sits
    in the first meridian so ``MakeTorus`` starts on that
    station. Missing wraps or fewer than two meridians
    return ``None``. STEP plane stations are allowed
    ~0.5 mm / ~3° of noise.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    try:
        axis = tuple(float(c) for c in classified['axis'])
        center = tuple(float(c) for c in classified['center'])
    except (KeyError, TypeError, ValueError):
        return None
    if len(axis) != 3 or len(center) != 3:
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
        loc = attrs.get('point')
        normal = attrs.get('normal')
        if loc is None or normal is None:
            continue
        try:
            pt = tuple(float(c) for c in loc)
            nrm = tuple(float(c) for c in normal)
        except (TypeError, ValueError):
            continue
        if len(pt) != 3 or len(nrm) != 3:
            continue
        n_len = math.sqrt(sum(c * c for c in nrm))
        if n_len <= 1e-12:
            continue
        nrm = tuple(c / n_len for c in nrm)
        if abs(sum(nrm[i] * axis[i] for i in range(3))) > 0.05:
            continue
        dist = abs(sum((pt[i] - center[i]) * nrm[i] for i in range(3)))
        if dist > 0.5:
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
        # reconstruction collapses leftover identity.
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


def _classify_offset_torus_face(face):
    """Torus attrs of an Offset / BSpline leftover face, or ``None``.

    Cylinder leftovers stay on the #922 path. A canonic torus
    face that is not an Offset / BSpline wrap is left alone.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_revolution_handle_as_analytic,
        _offset_torus_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_revolution_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'torus':
        return found
    found = _offset_torus_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'torus':
        return found
    if not _stored_is_unsafe_offset_or_bspline(stored):
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is not None and attrs.get('kind') == 'torus':
        return attrs
    return None


def _canonicalize_offset_torus_faces(solid):
    """Swap Offset(Torus) leftovers for MakeTorus before MakeFillet.

    Wave 146 laptop ``9a813254``: ``MakeFillet.Add`` segfaulted
    on Offset(BSpline) rims because ``Surface()`` already
    classified as torus and the leftover was left in place.
    Never feed that rim to MakeFillet. Cylinder leftovers
    stay on the #922 ``MakeCylinder`` path. Five-analytic
    plane / cylinder leftovers are left alone.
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
        found = _classify_offset_torus_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    replacement = _torus_solid_equivalent_to_offset_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _classify_offset_sphere_face(face):
    """Sphere attrs of an Offset / BSpline leftover face, or ``None``.

    Torus leftovers stay on the #931 path. Cylinder leftovers
    stay on the #922 path. A canonic sphere face that is not
    an Offset / BSpline wrap is left alone.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_revolution_handle_as_analytic,
        _offset_sphere_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_revolution_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'sphere':
        return found
    found = _offset_sphere_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'sphere':
        return found
    if not _stored_is_unsafe_offset_or_bspline(stored):
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is not None and attrs.get('kind') == 'sphere':
        return attrs
    return None


def _canonicalize_offset_sphere_faces(solid):
    """Swap Offset(Sphere) wall leftovers for MakeSphere before MakeFillet.

    Wave 147: ``MakeFillet.Add`` on Offset(BSpline) rims is the
    same class as Wave 146 laptop ``9a813254``. ``Surface()``
    may already classify as sphere and the leftover was left
    in place.     Never feed that rim to MakeFillet. Swap the
    Offset(Sphere) leftover for a fresh ``MakeSphere``
    of the leftover meridian frame (not leftover wires —
    laptop ``e7b5d2a9`` ``MakeFillet.Add`` segfault; not
    sew of leftover planes — laptop ``89aa40f0`` refused
    the sewn rims). leave plane leftovers alone in
    identity — laptop ``3df00848`` whole-solid
    ``MakeSphere`` of the wrong frame dropped
    ``Housing.plane_0`` and confused
    ``Housing.plane_1`` among 3 faces. Torus leftovers stay
    on the #931 ``MakeTorus`` path. Cylinder leftovers stay
    on the #922 ``MakeCylinder`` path. Five-analytic plane /
    cylinder leftovers are left alone.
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
        found = _classify_offset_sphere_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    replacement = _sphere_solid_equivalent_to_offset_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _sphere_solid_equivalent_to_offset_leftover(classified, solid):
    """Fillet-safe ``MakeSphere`` whose meridians are the leftover planes.

    ``UpdateFace`` of a STEP-read Offset(Sphere) leftover keeps the
    leftover's p-curves; MakeFillet.Add then fails the same way
    Wave 146 laptop ``9a813254`` failed on Offset(Torus). A
    fresh canonic sphere of the same centre / radius is
    fillet-safe. Identity still matches the imported
    ``Housing.offset_N`` via the classified analytic.
    A torus / cylinder / cone / plane leftover returns
    ``None`` so those paths stay first-class. #931 / #922
    fillet because the *whole* solid is a fresh primitive.
    Recover the meridian frame from the leftover planes so
    the new caps are the same infinite planes (leave plane leftovers alone
    in identity). Laptop ``3df00848`` used
    the wrong frame and dropped ``Housing.plane_0``. Laptop
    ``e7b5d2a9`` leftover-wire rebuild segfaulted Add.
    Laptop ``89aa40f0`` sew of leftover planes kept identity
    but MakeFillet refused the sewn rims. Do not
    collapse distinct opposite-cap leftovers into one
    identity (same as #931 / #922 / #896 opposite slabs).
    Never fall through to UpdateFace.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'sphere':
        return None
    try:
        center = tuple(float(c) for c in classified['center'])
        radius = float(classified['radius'])
    except (KeyError, TypeError, ValueError):
        return None
    if radius <= 0.0 or len(center) != 3:
        return None
    return _replace_offset_sphere_wall_keeping_planes(solid)


def _replace_offset_sphere_wall_keeping_planes(solid):
    """Fresh ``MakeSphere`` of the leftover frame — fillet-safe rims.

    Laptop ``e7b5d2a9``: rebuild-on-leftover-wire / ReShape still
    handed Offset(BSpline) rims to ``MakeFillet.Add`` and
    segfaulted. Laptop ``89aa40f0``: sew of a fresh wall onto
    leftover meridians kept ``Housing.plane_*`` but MakeFillet
    refused the sewn rims (0.8 mm wall / 0.6 mm cap). #931 /
    #922 fillet because the whole solid is a fresh primitive.
    Recover the wedge from the leftover meridians and return
    that ``MakeSphere`` — same infinite planes, fresh
    sphere∩plane edges. Never rebuild the leftover wall's
    wire. Missing wraps or a solid with no sphere leftover
    return ``None``.
    """
    if solid is None:
        return None
    classified = None
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        found = _classify_offset_sphere_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return None
    try:
        center = tuple(float(c) for c in classified['center'])
        radius = float(classified['radius'])
    except (KeyError, TypeError, ValueError):
        return None
    if radius <= 0.0 or len(center) != 3:
        return None
    planes = _sphere_leftover_plane_faces(classified, solid)
    candidates = _sphere_frame_candidates(classified, solid, planes)
    matched = None
    fallback = None
    for angle, axis, x_dir in candidates:
        fresh = _make_sphere_solid(center, radius, angle, axis, x_dir)
        if fresh is None:
            continue
        if planes:
            oriented = _orient_fresh_meridians_to_leftover(fresh, planes)
            if oriented is not None:
                fresh = oriented
        if fallback is None:
            fallback = fresh
        if not planes or _sphere_fresh_meridians_match_leftover(
                fresh, planes):
            matched = fresh
            break
    chosen = matched if matched is not None else fallback
    # Fillet-safe even if a STEP-noisy plane misses the match.
    return _sphere_same_parameter(chosen)


def _sphere_leftover_plane_faces(classified, solid):
    """Original meridian plane faces through the sphere centre.

    These are the planar caps that must still bind after the
    wall swap (``Housing.plane_0`` / ``plane_1``). A plane
    that does not contain the centre is not a meridian.
    """
    if solid is None or not isinstance(classified, dict):
        return []
    try:
        center = tuple(float(c) for c in classified['center'])
    except (KeyError, TypeError, ValueError):
        return []
    if len(center) != 3:
        return []
    import math
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
    except ImportError:
        return []
    faces = []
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
        normal = attrs.get('normal')
        if loc is None or normal is None:
            continue
        try:
            pt = tuple(float(c) for c in loc)
            nrm = tuple(float(c) for c in normal)
        except (TypeError, ValueError):
            continue
        if len(pt) != 3 or len(nrm) != 3:
            continue
        n_len = math.sqrt(sum(c * c for c in nrm))
        if n_len <= 1e-12:
            continue
        dist = abs(sum((pt[i] - center[i]) * (nrm[i] / n_len) for i in range(3)))
        if dist > 0.5:
            continue
        faces.append(face)
    return faces


def _sphere_axis_from_plane_faces(planes, center):
    """Polar axis as the intersection of two meridian planes, or ``None``."""
    if not planes or center is None or len(center) != 3:
        return None
    import math
    try:
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
    except ImportError:
        return None
    normals = []
    for face in planes:
        try:
            attrs = occ_face_attrs(face)
        except Exception:
            continue
        normal = attrs.get('normal') if attrs else None
        if normal is None:
            continue
        try:
            nrm = tuple(float(c) for c in normal)
        except (TypeError, ValueError):
            continue
        if len(nrm) != 3:
            continue
        n_len = math.sqrt(sum(c * c for c in nrm))
        if n_len <= 1e-12:
            continue
        normals.append(tuple(c / n_len for c in nrm))
    if len(normals) < 2:
        return None
    n0, n1 = normals[0], None
    for candidate in normals[1:]:
        if abs(abs(sum(n0[i] * candidate[i] for i in range(3))) - 1.0) > 1e-6:
            n1 = candidate
            break
    if n1 is None:
        return None
    axis = (
        n0[1] * n1[2] - n0[2] * n1[1],
        n0[2] * n1[0] - n0[0] * n1[2],
        n0[0] * n1[1] - n0[1] * n1[0],
    )
    ax_len = math.sqrt(sum(c * c for c in axis))
    if ax_len <= 1e-12:
        return None
    return tuple(c / ax_len for c in axis)


def _sphere_wall_sample_point(solid, center):
    """A 3D point on a leftover sphere wall, or ``None``."""
    points = _sphere_wall_sample_points(solid, center)
    return points[0] if points else None


def _sphere_wall_sample_points(solid, center):
    """Several 3D points on leftover sphere walls.

    Offset UV may sit on a leftover rim — a single midpoint
    then rejects the authored 2π/3 frame (laptop ``3df00848``).
    """
    if solid is None or center is None or len(center) != 3:
        return []
    try:
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.BRepTools import breptools
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
    except ImportError:
        return []
    points = []
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        try:
            attrs = occ_face_attrs(face)
        except Exception:
            continue
        if attrs.get('kind') != 'sphere':
            continue
        try:
            umin, umax, vmin, vmax = breptools.UVBounds(face)
            geom = BRep_Tool.Surface(face)
        except Exception:
            continue
        umin, umax = float(umin), float(umax)
        vmin, vmax = float(vmin), float(vmax)
        for uf, vf in (
            (0.5, 0.5),
            (0.25, 0.5), (0.75, 0.5),
            (0.5, 0.25), (0.5, 0.75),
            (0.25, 0.25), (0.75, 0.75),
        ):
            try:
                pnt = geom.Value(
                    umin + uf * (umax - umin),
                    vmin + vf * (vmax - vmin))
                points.append((pnt.X(), pnt.Y(), pnt.Z()))
            except Exception:
                continue
    return points


def _sphere_frame_from_meridians(classified, solid):
    """``(angle, axis, x_dir)`` from original meridians + wall sample.

    Prefer the original planes over leftover UV (Offset UV is
    not the authored sector — that wrong angle is the
    ``3df00848`` rematch). Try both normal signs so a STEP
    flip still recovers the wedge that contains the wall.
    A π pair is refused. Missing planes return ``None``.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    try:
        center = tuple(float(c) for c in classified['center'])
    except (KeyError, TypeError, ValueError):
        return None
    if len(center) != 3:
        return None
    import math
    try:
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
    except ImportError:
        return None
    planes = _sphere_leftover_plane_faces(classified, solid)
    if len(planes) < 2:
        return None
    normals = []
    for face in planes:
        try:
            attrs = occ_face_attrs(face)
        except Exception:
            continue
        normal = attrs.get('normal') if attrs else None
        if normal is None:
            continue
        try:
            nrm = tuple(float(c) for c in normal)
        except (TypeError, ValueError):
            continue
        if len(nrm) != 3:
            continue
        n_len = math.sqrt(sum(c * c for c in nrm))
        if n_len <= 1e-12:
            continue
        normals.append(tuple(c / n_len for c in nrm))
    if len(normals) < 2:
        return None
    n_a, n_b = normals[0], None
    for candidate in normals[1:]:
        if abs(abs(sum(n_a[i] * candidate[i] for i in range(3))) - 1.0) > 1e-6:
            n_b = candidate
            break
    if n_b is None:
        return None
    wall_pts = _sphere_wall_sample_points(solid, center)
    two_pi = 2.0 * math.pi
    authored = two_pi / 3.0
    best = None
    best_score = None
    for s0 in (1.0, -1.0):
        for s1 in (1.0, -1.0):
            n0 = tuple(s0 * c for c in n_a)
            n1 = tuple(s1 * c for c in n_b)
            axis = (
                n0[1] * n1[2] - n0[2] * n1[1],
                n0[2] * n1[0] - n0[0] * n1[2],
                n0[0] * n1[1] - n0[1] * n1[0],
            )
            ax_len = math.sqrt(sum(c * c for c in axis))
            if ax_len <= 1e-12:
                continue
            axis = tuple(c / ax_len for c in axis)
            cosine = max(-1.0, min(1.0, sum(n0[i] * n1[i] for i in range(3))))
            angle = math.acos(cosine)
            if angle <= 1e-3 or abs(angle - math.pi) < 0.05:
                continue
            x_dir = (
                axis[1] * n0[2] - axis[2] * n0[1],
                axis[2] * n0[0] - axis[0] * n0[2],
                axis[0] * n0[1] - axis[1] * n0[0],
            )
            x_len = math.sqrt(sum(c * c for c in x_dir))
            if x_len <= 1e-12:
                continue
            x_dir = tuple(c / x_len for c in x_dir)
            # Outward meridian normals of a 2π/3 wedge are π/3
            # apart; the authored span is the sign combination
            # near 2π/3. Offset UV may sit on a rim — do not
            # reject that frame (laptop ``3df00848``).
            score = abs(angle - authored)
            if wall_pts:
                y_dir = (
                    axis[1] * x_dir[2] - axis[2] * x_dir[1],
                    axis[2] * x_dir[0] - axis[0] * x_dir[2],
                    axis[0] * x_dir[1] - axis[1] * x_dir[0],
                )
                inside = 0
                az_scores = []
                for wall_pt in wall_pts:
                    radial = tuple(wall_pt[i] - center[i] for i in range(3))
                    along = sum(radial[i] * axis[i] for i in range(3))
                    radial = tuple(
                        radial[i] - along * axis[i] for i in range(3))
                    r_len = math.sqrt(sum(c * c for c in radial))
                    if r_len <= 1e-12:
                        continue
                    radial = tuple(c / r_len for c in radial)
                    az = math.atan2(
                        sum(radial[i] * y_dir[i] for i in range(3)),
                        sum(radial[i] * x_dir[i] for i in range(3)))
                    if az < 0.0:
                        az += two_pi
                    if -0.05 <= az <= angle + 0.05:
                        inside += 1
                        az_scores.append(abs(az - 0.5 * angle))
                if inside == 0:
                    score = 20.0 + score
                else:
                    mid = (sum(az_scores) / len(az_scores)
                           if az_scores else 0.0)
                    score = (mid + 0.25 * score
                             - 2.0 * inside / len(wall_pts))
            if best_score is None or score < best_score:
                best_score = score
                best = (angle, axis, x_dir)
    return best


def _sphere_frame_candidates(classified, solid, planes):
    """Meridian frames to try, leftover-recovered first.

    The leftover-plane frame is the one whose MakeSphere
    meridians stay the same infinite planes. Sign flips of
    axis / X cover STEP-reversed meridians. A default
    2π/3 with a guessed X is last — that is the 3df00848
    rematch when it ran alone.
    """
    import math
    out = []
    seen = set()

    def _add(span):
        if span is None:
            return
        angle, axis, x_dir = span
        if axis is None or x_dir is None:
            return
        key = (
            round(float(angle), 5),
            tuple(round(float(c), 6) for c in axis),
            tuple(round(float(c), 6) for c in x_dir),
        )
        if key in seen:
            return
        seen.add(key)
        out.append((float(angle), tuple(axis), tuple(x_dir)))

    def _add_with_flips(span):
        if span is None:
            return
        angle, axis, x_dir = span
        if axis is None or x_dir is None:
            return
        axis = tuple(axis)
        x_dir = tuple(x_dir)
        _add((angle, axis, x_dir))
        _add((angle, tuple(-c for c in axis), x_dir))
        _add((angle, axis, tuple(-c for c in x_dir)))
        _add((angle, tuple(-c for c in axis),
              tuple(-c for c in x_dir)))

    _add_with_flips(_sphere_frame_from_meridians(classified, solid))
    _add_with_flips(_sphere_meridian_span(classified, solid))
    _add_with_flips(_sphere_wall_uv_span(classified, solid))
    two_pi_3 = 2.0 * math.pi / 3.0
    axis = (0.0, 0.0, 1.0)
    if planes:
        recovered = _sphere_axis_from_plane_faces(
            planes,
            classified.get('center') if classified else None)
        if recovered is not None:
            axis = recovered
        try:
            from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        except ImportError:
            occ_face_attrs = None
        if occ_face_attrs is not None:
            for face in planes[:2]:
                try:
                    n0 = occ_face_attrs(face).get('normal')
                    n0 = tuple(float(c) for c in n0)
                    n_len = math.sqrt(sum(c * c for c in n0))
                    if n_len <= 1e-12:
                        continue
                    n0 = tuple(c / n_len for c in n0)
                    x_dir = (
                        axis[1] * n0[2] - axis[2] * n0[1],
                        axis[2] * n0[0] - axis[0] * n0[2],
                        axis[0] * n0[1] - axis[1] * n0[0],
                    )
                    x_len = math.sqrt(sum(c * c for c in x_dir))
                    if x_len > 1e-12:
                        _add_with_flips((
                            two_pi_3, axis,
                            tuple(c / x_len for c in x_dir)))
                except Exception:
                    continue
    # Authored MakeSphere default and its neighbors. Matching
    # leftover meridians picks the wedge whose caps bind.
    for ax, xd in (
        ((0.0, 0.0, 1.0), (1.0, 0.0, 0.0)),
        ((0.0, 0.0, 1.0), (0.0, 1.0, 0.0)),
        ((0.0, 0.0, -1.0), (1.0, 0.0, 0.0)),
        ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
        ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    ):
        _add_with_flips((two_pi_3, ax, xd))
    _add_with_flips((two_pi_3, axis, _any_perp3(axis)))
    return out


def _sphere_fresh_meridians_match_leftover(fresh, leftover_planes):
    """True when every leftover meridian is a face of ``fresh``."""
    if fresh is None or not leftover_planes:
        return False
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface
    except ImportError:
        return False
    leftover_attrs = []
    for face in leftover_planes:
        try:
            attrs = occ_face_attrs(face)
        except Exception:
            continue
        if attrs is not None and attrs.get('kind') == 'plane':
            leftover_attrs.append(attrs)
    if len(leftover_attrs) < 2:
        return False
    fresh_attrs = []
    walk = TopExp_Explorer(fresh, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        try:
            attrs = occ_face_attrs(face)
        except Exception:
            continue
        if attrs is not None and attrs.get('kind') == 'plane':
            fresh_attrs.append(attrs)
    if len(fresh_attrs) < 2:
        return False
    for left in leftover_attrs:
        if not any(_attrs_same_surface(left, right) for right in fresh_attrs):
            return False
    return True


def _sphere_planes_same_infinite(left, right):
    """True when two plane attrs are the same infinite plane.

    Sense is ignored — leftover STEP may reverse a meridian
    that ``MakeSphere`` emits the other way. Identity still
    needs the same outward sense; callers Reverse the fresh
    face when this is true and ``_attrs_same_surface`` is not.
    """
    if not isinstance(left, dict) or not isinstance(right, dict):
        return False
    if left.get('kind') != 'plane' or right.get('kind') != 'plane':
        return False
    import math
    try:
        n0 = tuple(float(c) for c in left.get('normal'))
        n1 = tuple(float(c) for c in right.get('normal'))
        p0 = tuple(float(c) for c in left.get('point'))
        p1 = tuple(float(c) for c in right.get('point'))
    except (TypeError, ValueError):
        return False
    if len(n0) != 3 or len(n1) != 3 or len(p0) != 3 or len(p1) != 3:
        return False
    l0 = math.sqrt(sum(c * c for c in n0))
    l1 = math.sqrt(sum(c * c for c in n1))
    if l0 <= 1e-12 or l1 <= 1e-12:
        return False
    n0 = tuple(c / l0 for c in n0)
    n1 = tuple(c / l1 for c in n1)
    if abs(abs(sum(n0[i] * n1[i] for i in range(3))) - 1.0) > 1e-6:
        return False
    return abs(sum((p0[i] - p1[i]) * n1[i] for i in range(3))) < 1e-3


def _orient_fresh_meridians_to_leftover(fresh, leftover_planes):
    """Reverse fresh meridians whose sense disagrees with leftover.

    ``occ_face_attrs`` honors ``TopAbs_REVERSED``. A same
    infinite plane with the opposite outward sense fails
    Housing.plane_* identity (laptop ``3df00848``). Edges
    stay ``MakeSphere`` sphere∩plane — fillet-safe, not the
    ``89aa40f0`` sewn leftover rims.
    """
    if fresh is None or not leftover_planes:
        return fresh
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface
    except ImportError:
        return fresh
    leftover_attrs = []
    for face in leftover_planes:
        try:
            attrs = occ_face_attrs(face)
        except Exception:
            continue
        if attrs is not None and attrs.get('kind') == 'plane':
            leftover_attrs.append(attrs)
    if not leftover_attrs:
        return fresh
    pairs = []
    walk = TopExp_Explorer(fresh, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        try:
            attrs = occ_face_attrs(face)
        except Exception:
            continue
        if attrs is None or attrs.get('kind') != 'plane':
            continue
        for left in leftover_attrs:
            if _attrs_same_surface(left, attrs):
                break
            if _sphere_planes_same_infinite(left, attrs):
                try:
                    pairs.append((face, face.Reversed()))
                except _OCC_STEP_ERRORS as exc:
                    logger.debug('offset_analytic fallback: %s', exc)
                break
    if not pairs:
        return fresh
    reshaped = _reshape_replaced_faces(fresh, pairs)
    return reshaped if reshaped is not None else fresh


def _sphere_same_parameter(solid):
    """``SameParameter`` on a replacement solid, or the solid as-is."""
    if solid is None:
        return None
    try:
        from OCC.Core.BRepLib import breplib
        breplib.SameParameter(solid, 1e-6, True)
    except _OCC_STEP_ERRORS as exc:
        logger.debug('offset_analytic fallback: %s', exc)
    return solid


def _first_sphere_face(solid):
    """First spherical face of a fresh ``MakeSphere``, or ``None``."""
    if solid is None:
        return None
    try:
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import GeomAbs_Sphere
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        try:
            if BRepAdaptor_Surface(face).GetType() == GeomAbs_Sphere:
                return face
        except Exception:
            continue
    return None


def _sew_fresh_wall_and_original_planes(wall, planes):
    """Sew a fresh MakeSphere wall to the leftover meridians, or ``None``.

    The wall's edges are ``MakeSphere`` topology — fillet-safe.
    The planes are the imported leftovers — identity binds.
    """
    if wall is None or not planes:
        return None
    try:
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeSolid,
            BRepBuilderAPI_Sewing,
        )
        from OCC.Core.TopAbs import TopAbs_SHELL, TopAbs_SOLID
        from OCC.Core.TopoDS import topods
    except ImportError:
        return None
    sew = BRepBuilderAPI_Sewing()
    try:
        sew.Add(wall)
        for plane in planes:
            sew.Add(plane)
        sew.Perform()
        sewed = sew.SewedShape()
    except Exception:
        return None
    if sewed is None:
        return None
    result = None
    try:
        kind = sewed.ShapeType()
        if kind == TopAbs_SOLID:
            result = topods.Solid(sewed)
        elif kind == TopAbs_SHELL:
            maker = BRepBuilderAPI_MakeSolid()
            maker.Add(topods.Shell(sewed))
            if maker.IsDone():
                result = maker.Solid()
    except Exception:
        return None
    if result is None:
        return None
    try:
        from OCC.Core.BRepLib import breplib
        breplib.SameParameter(result, 1e-6, True)
    except _OCC_STEP_ERRORS as exc:
        logger.debug('offset_analytic fallback: %s', exc)
    return result


def _sphere_canonic_geom(classified):
    """``Geom_SphericalSurface`` of the leftover, or ``None``.

    Prefer the canonic ctor (same surface ``MakeSphere``
    uses). If that wrap is missing, build ``MakeSphere`` of
    the same centre / radius and take only the spherical
    face — planar caps of that solid are discarded.
    """
    geom = _canonic_geom_from_analytic_attrs(classified)
    if geom is not None:
        return geom
    if not isinstance(classified, dict):
        return None
    try:
        center = tuple(float(c) for c in classified['center'])
        radius = float(classified['radius'])
    except (KeyError, TypeError, ValueError):
        return None
    if radius <= 0.0 or len(center) != 3:
        return None
    import math
    axis = (0.0, 0.0, 1.0)
    fresh = _make_sphere_solid(
        center, radius, 2.0 * math.pi / 3.0, axis, _any_perp3(axis))
    return _first_sphere_surface(fresh)


def _first_sphere_surface(solid):
    """Stored surface of the first spherical face, or ``None``."""
    if solid is None:
        return None
    try:
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import GeomAbs_Sphere
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        try:
            if BRepAdaptor_Surface(face).GetType() != GeomAbs_Sphere:
                continue
            return BRep_Tool.Surface(face)
        except Exception:
            continue
    return None


def _reshape_replaced_faces(solid, pairs):
    """``BRepTools_ReShape`` the wall faces, or ``None``."""
    if solid is None or not pairs:
        return None
    reshape = None
    try:
        from OCC.Core.BRepTools import BRepTools_ReShape
        reshape = BRepTools_ReShape()
    except ImportError:
        try:
            from OCC.Core.ShapeBuild import ShapeBuild_ReShape
            reshape = ShapeBuild_ReShape()
        except ImportError:
            return None
    except Exception:
        return None
    if reshape is None:
        return None
    try:
        for old, new in pairs:
            reshape.Replace(old, new)
        result = reshape.Apply(solid)
    except Exception:
        return None
    if result is None:
        return None
    try:
        if result.IsNull():
            return None
    except _OCC_STEP_ERRORS as exc:
        logger.debug('offset_analytic fallback: %s', exc)
    try:
        from OCC.Core.TopAbs import TopAbs_SOLID
        from OCC.Core.TopoDS import topods
        if result.ShapeType() == TopAbs_SOLID:
            result = topods.Solid(result)
    except _OCC_STEP_ERRORS as exc:
        logger.debug('offset_analytic fallback: %s', exc)
    try:
        from OCC.Core.BRepLib import breplib
        breplib.SameParameter(result, 1e-6, True)
    except _OCC_STEP_ERRORS as exc:
        logger.debug('offset_analytic fallback: %s', exc)
    return result


def _sew_replaced_faces_keeping_planes(solid, pairs):
    """Sew rebuilt walls with the original plane leftovers, or ``None``."""
    if solid is None or not pairs:
        return None
    try:
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeSolid,
            BRepBuilderAPI_Sewing,
        )
        from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_SHELL, TopAbs_SOLID
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return None
    sew = BRepBuilderAPI_Sewing()
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        rebuilt = None
        for old, new in pairs:
            try:
                if face.IsSame(old):
                    rebuilt = new
                    break
            except Exception:
                continue
        try:
            sew.Add(rebuilt if rebuilt is not None else face)
        except Exception:
            return None
    try:
        sew.Perform()
        sewed = sew.SewedShape()
    except Exception:
        return None
    if sewed is None:
        return None
    result = None
    try:
        kind = sewed.ShapeType()
        if kind == TopAbs_SOLID:
            result = topods.Solid(sewed)
        elif kind == TopAbs_SHELL:
            maker = BRepBuilderAPI_MakeSolid()
            maker.Add(topods.Shell(sewed))
            if maker.IsDone():
                result = maker.Solid()
    except Exception:
        return None
    if result is None:
        return None
    try:
        from OCC.Core.BRepLib import breplib
        breplib.SameParameter(result, 1e-6, True)
    except _OCC_STEP_ERRORS as exc:
        logger.debug('offset_analytic fallback: %s', exc)
    return result


def _make_sphere_solid(center, radius, angle, axis, x_dir):
    """``BRepPrimAPI_MakeSphere`` of the classified leftover, or ``None``.

    Sector construction uses a 2π/3 default so opposite
    meridians stay distinct. The spherical face is the
    fillet-safe wall. Planar caps of a matching frame
    are the same infinite planes as the leftover
    meridians (laptop ``3df00848`` used the wrong frame).
    """
    try:
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeSphere
        from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
    except ImportError:
        return None
    try:
        origin = gp_Pnt(*center)
        vz = gp_Dir(*axis) if axis is not None else gp_Dir(0.0, 0.0, 1.0)
        vx = gp_Dir(*x_dir) if x_dir is not None else None
    except Exception:
        return None
    axes = None
    if vx is not None:
        try:
            axes = gp_Ax2(origin, vz, vx)
        except TypeError:
            axes = None
        except Exception:
            axes = None
    if axes is None:
        try:
            axes = gp_Ax2(origin, vz)
        except Exception:
            axes = None
    try:
        if axes is not None:
            return BRepPrimAPI_MakeSphere(axes, float(radius), float(angle)).Solid()
    except TypeError:
        pass
    except _OCC_STEP_ERRORS as exc:
        logger.debug('offset_analytic fallback: %s', exc)
    try:
        return BRepPrimAPI_MakeSphere(origin, float(radius), float(angle)).Solid()
    except TypeError:
        pass
    except _OCC_STEP_ERRORS as exc:
        logger.debug('offset_analytic fallback: %s', exc)
    # Do not fall through to MakeSphere(R) — a full sphere has
    # no rims and drops the meridian leftovers.
    return None


def _sphere_wall_uv_span(classified, solid):
    """``(angle_rad, axis, x_dir)`` from the leftover wall UV, or ``None``.

    After STEP the meridian planes may drift; the wall's U
    period is the authored sweep. A full 2π leftover is not
    a sector — fall through to meridians / default 2π/3 so
    MakeFillet still sees real rims. A π default would put
    opposite meridians on one plane and collapse leftover
    identity.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    try:
        center = tuple(float(c) for c in classified['center'])
    except (KeyError, TypeError, ValueError):
        return None
    if len(center) != 3:
        return None
    import math
    try:
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.BRepTools import breptools
        from OCC.Core.GeomAbs import GeomAbs_Sphere
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
    except ImportError:
        return None
    two_pi = 2.0 * math.pi
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        try:
            attrs = occ_face_attrs(face)
        except Exception:
            continue
        if attrs.get('kind') != 'sphere':
            continue
        try:
            umin, umax, vmin, vmax = breptools.UVBounds(face)
            angle = abs(float(umax) - float(umin))
        except Exception:
            continue
        if angle > two_pi + 0.25:
            angle = math.fmod(angle, two_pi)
        if angle < 0.05 or angle > two_pi - 0.05:
            continue
        # A π leftover puts meridians on one plane; skip so
        # the 2π/3 default keeps opposite-cap leftovers
        # distinct.
        if abs(angle - math.pi) < 0.05:
            continue
        axis = None
        try:
            adapt = BRepAdaptor_Surface(face)
            if adapt.GetType() == GeomAbs_Sphere:
                direction = adapt.Sphere().Axis().Direction()
                axis = (direction.X(), direction.Y(), direction.Z())
        except Exception:
            axis = None
        if axis is None:
            axis = (0.0, 0.0, 1.0)
        ax_len = math.sqrt(sum(c * c for c in axis))
        if ax_len <= 1e-12:
            continue
        axis = tuple(c / ax_len for c in axis)
        x_dir = None
        try:
            geom = BRep_Tool.Surface(face)
            mid_v = 0.5 * (float(vmin) + float(vmax))
            pnt = geom.Value(float(umin), mid_v)
            radial = (
                pnt.X() - center[0],
                pnt.Y() - center[1],
                pnt.Z() - center[2],
            )
            along = sum(radial[i] * axis[i] for i in range(3))
            x = tuple(radial[i] - along * axis[i] for i in range(3))
            x_len = math.sqrt(sum(c * c for c in x))
            if x_len > 1e-12:
                x_dir = tuple(c / x_len for c in x)
        except Exception:
            x_dir = None
        if x_dir is None:
            x_dir = _any_perp3(axis)
        if x_dir is None:
            continue
        return angle, axis, x_dir
    return None


def _sphere_meridian_span(classified, solid):
    """``(angle_rad, axis, x_dir)`` from two meridian caps, or ``None``.

    A sphere-sector leftover has planar meridians that contain
    the centre. The angle between those plane normals is the
    authored span. A π pair puts opposite caps on one
    infinite plane — construction and the default stay at
    2π/3 so those leftovers stay distinct. ``axis`` is the
    intersection of the meridians; ``x_dir`` sits in the
    first meridian so ``MakeSphere`` starts on that station.
    Missing wraps or fewer than two meridians return ``None``.
    STEP plane stations are allowed ~0.5 mm / ~3° of noise.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    try:
        center = tuple(float(c) for c in classified['center'])
    except (KeyError, TypeError, ValueError):
        return None
    if len(center) != 3:
        return None
    import math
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
        loc = attrs.get('point')
        normal = attrs.get('normal')
        if loc is None or normal is None:
            continue
        try:
            pt = tuple(float(c) for c in loc)
            nrm = tuple(float(c) for c in normal)
        except (TypeError, ValueError):
            continue
        if len(pt) != 3 or len(nrm) != 3:
            continue
        n_len = math.sqrt(sum(c * c for c in nrm))
        if n_len <= 1e-12:
            continue
        nrm = tuple(c / n_len for c in nrm)
        dist = abs(sum((pt[i] - center[i]) * nrm[i] for i in range(3)))
        if dist > 0.5:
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
        # reconstruction collapses leftover identity.
        return None
    axis = (
        n0[1] * n1[2] - n0[2] * n1[1],
        n0[2] * n1[0] - n0[0] * n1[2],
        n0[0] * n1[1] - n0[1] * n1[0],
    )
    ax_len = math.sqrt(sum(c * c for c in axis))
    if ax_len <= 1e-12:
        return None
    axis = tuple(c / ax_len for c in axis)
    # x_dir sits in the first meridian (⟂ n0 and ⟂ axis).
    x_dir = (
        axis[1] * n0[2] - axis[2] * n0[1],
        axis[2] * n0[0] - axis[0] * n0[2],
        axis[0] * n0[1] - axis[1] * n0[0],
    )
    x_len = math.sqrt(sum(c * c for c in x_dir))
    if x_len <= 1e-12:
        return None
    return angle, axis, tuple(c / x_len for c in x_dir)


def _classify_offset_cone_face(face):
    """Cone attrs of an Offset / BSpline leftover face, or ``None``.

    Sphere leftovers stay on the #938 path. Torus leftovers
    stay on the #931 path. Cylinder leftovers stay on the
    #922 path. A canonic cone face that is not an Offset /
    BSpline wrap is left alone. #913 classified
    OffsetSurface of a cone; this walker is the leftover
    fillet-safe swap, not a redo of that classification.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_cone_handle_as_analytic,
        _offset_revolution_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_revolution_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'cone':
        return found
    found = _offset_cone_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'cone':
        return found
    if not _stored_is_unsafe_offset_or_bspline(stored):
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is not None and attrs.get('kind') == 'cone':
        return attrs
    return None


def _canonicalize_offset_cone_faces(solid):
    """Swap Offset(Cone) leftovers for MakeCone before MakeFillet.

    Wave 148: ``MakeFillet.Add`` on Offset(BSpline) rims is the
    same class as Wave 146 laptop ``9a813254``. ``Surface()``
    may already classify as cone and the leftover was left
    in place. Never feed that rim to MakeFillet. Swap the
    Offset(Cone) leftover for a fresh ``MakeCone`` of the
    leftover axis / half-angle / cap span / meridian frame.
    #913 classified OffsetSurface of a cone (apex slides);
    this is the leftover fillet-safe swap, not a redo.
    Sphere leftovers stay on the #938 ``MakeSphere`` path.
    Torus leftovers stay on the #931 ``MakeTorus`` path.
    Cylinder leftovers stay on the #922 ``MakeCylinder``
    path. Five-analytic plane / cylinder leftovers are
    left alone. leave plane leftovers alone in identity.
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
        found = _classify_offset_cone_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    replacement = _cone_solid_equivalent_to_offset_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _cone_solid_equivalent_to_offset_leftover(classified, solid):
    """``MakeCone`` of the slid leftover — never Offset(BSpline) rims.

    ``UpdateFace`` of a STEP-read Offset(Cone) leftover keeps the
    leftover's p-curves; MakeFillet.Add then fails the same way
    Wave 146 laptop ``9a813254`` failed on Offset(Torus). A
    fresh canonic cone of the same axis / half-angle / cap
    span is fillet-safe. Identity still matches the imported
    ``Housing.offset_N`` via the classified analytic.
    A torus / sphere / cylinder / plane leftover returns
    ``None`` so those paths stay first-class. When OCC is
    present and the leftover is a cone, prefer UV span, then
    meridian caps, then a 2π/3 default — never fall through
    to UpdateFace. A π sector puts opposite meridians on one
    infinite plane; do not collapse distinct opposite-cap leftovers
    into one identity (same as #938 / #931 / #922 / #896
    opposite slabs). #913 classified OffsetSurface of a cone;
    this swap is the leftover fillet-safe path, not a redo.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'cone':
        return None
    try:
        axis = tuple(float(c) for c in classified['axis'])
        apex = tuple(float(c) for c in classified['apex'])
        half = float(classified['half_angle'])
    except (KeyError, TypeError, ValueError):
        return None
    if len(axis) != 3 or len(apex) != 3:
        return None
    import math
    ax_len = math.sqrt(sum(c * c for c in axis))
    if ax_len <= 1e-12:
        return None
    axis = tuple(c / ax_len for c in axis)
    sine = math.sin(half)
    cosine = math.cos(half)
    # |α| ≈ 0 is a cylinder; |α| ≈ π/2 is a plane.
    # #913 / Wave 140 parked those — do not invent.
    if abs(sine) < 1e-6 or abs(cosine) < 1e-6:
        return None
    span = _cone_cap_span(classified, solid)
    if span is None:
        return None
    origin, r1, r2, height = span
    if height <= 1e-6:
        return None
    if abs(r1 - r2) <= 1e-6:
        # Degenerate frustum — a cylinder leftover stays
        # on the #922 path.
        return None
    angle_span = _cone_wall_uv_span(classified, solid)
    if angle_span is None:
        angle_span = _cone_meridian_span(classified, solid)
    if angle_span is None:
        angle_span = (2.0 * math.pi / 3.0, _any_perp3(axis))
    if angle_span is None:
        return None
    angle, x_dir = angle_span
    return _make_cone_solid(origin, axis, r1, r2, height, angle, x_dir)


def _make_cone_solid(origin, axis, r1, r2, height, angle, x_dir):
    """``BRepPrimAPI_MakeCone`` of the classified leftover, or ``None``."""
    try:
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCone
        from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
    except ImportError:
        return None
    try:
        loc = gp_Pnt(*origin)
        vz = gp_Dir(*axis)
        vx = gp_Dir(*x_dir) if x_dir is not None else None
    except Exception:
        return None
    axes = None
    if vx is not None:
        try:
            axes = gp_Ax2(loc, vz, vx)
        except TypeError:
            axes = None
    if axes is None:
        try:
            axes = gp_Ax2(loc, vz)
        except Exception:
            return None
    try:
        return BRepPrimAPI_MakeCone(
            axes, float(r1), float(r2), float(height), float(angle),
        ).Solid()
    except TypeError:
        try:
            return BRepPrimAPI_MakeCone(
                axes, float(r1), float(r2), float(height),
            ).Solid()
        except Exception:
            return None
    except Exception:
        return None


def _classify_offset_plane_face(face):
    """Plane attrs of an Offset / BSpline leftover face, or ``None``.

    Cone leftovers stay on the #944 path. Sphere leftovers
    stay on the #938 path. Torus leftovers stay on the
    #931 path. Cylinder leftovers stay on the #922 path.
    A canonic plane face that is not an Offset / BSpline
    wrap is left alone. #896 classified OffsetSurface of
    a plane; this walker is the leftover fillet-safe swap,
    not a redo of that classification. #915 classified
    Offset of an extrusion leftover plane; same.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _geom_extrusion_handle_as_analytic,
        _offset_plane_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_plane_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'plane':
        return found
    # Offset of a line-extrusion leftover whose handle
    # classified the basis as plane before the offset wrap
    # was peeled — still this leftover.
    if stored is not None:
        from kenforma.drawing.binding.occ_attrs import (
            _downcast_offset_surface,
            _offset_basis_surface,
            _offset_distance,
            _peel_trimmed_surface,
            offset_analytic_attrs,
        )
        peeled = _peel_trimmed_surface(stored)
        offset_h = _downcast_offset_surface(peeled)
        if offset_h is not None:
            basis = _offset_basis_surface(offset_h)
            extrusion = _geom_extrusion_handle_as_analytic(basis)
            if extrusion is not None and extrusion.get('kind') == 'plane':
                delta = _offset_distance(offset_h)
                if delta is not None:
                    attrs = offset_analytic_attrs(extrusion, delta)
                    if attrs is not None and attrs.get('kind') == 'plane':
                        return attrs
    if not _stored_is_unsafe_offset_or_bspline(stored):
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is not None and attrs.get('kind') == 'plane':
        return attrs
    return None


def _canonicalize_offset_plane_faces(solid):
    """Swap Offset(Plane) leftovers for MakeBox before MakeFillet.

    Wave 149: ``MakeFillet.Add`` on Offset(BSpline) rims is the
    same class as Wave 146 laptop ``9a813254``. ``Surface()``
    may already classify as plane and the leftover was left
    in place. Never feed that rim to MakeFillet. Swap the
    Offset(Plane) leftover for a fresh ``MakeBox`` of the
    leftover span. #896 classified OffsetSurface of a plane
    (point slides); this is the leftover fillet-safe swap,
    not a redo. #915 classified Offset of an extrusion
    leftover plane; same. Cone leftovers stay on the
    #944 ``MakeCone`` path. Sphere leftovers stay on the
    #938 ``MakeSphere`` path. Torus leftovers stay on the
    #931 ``MakeTorus`` path. Cylinder leftovers stay on the
    #922 ``MakeCylinder`` path. only the plane leftover
    wall is swapped. Never UpdateFace a plane leftover.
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
        found = _classify_offset_plane_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    replacement = _box_solid_equivalent_to_offset_plane_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _classify_offset_cylinder_face(face):
    """Cylinder attrs of an Offset / BSpline leftover face, or ``None``.

    Plane leftovers stay on the #947 path. Cone leftovers
    stay on the #944 path. Sphere leftovers stay on the
    #938 path. Torus leftovers stay on the #931 path.
    Revolution leftovers that classify as cylinder stay
    on this walker when the leftover is still an Offset /
    BSpline wrap; #922 still owns the first MakeCylinder
    swap of a revolution leftover. A canonic cylinder
    face that is not an Offset / BSpline wrap is left
    alone. #896 classified OffsetSurface of a cylinder;
    this walker is the leftover fillet-safe swap, not a
    redo of that classification. #915 classified Offset
    of a circle-extrusion leftover; same.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _geom_extrusion_handle_as_analytic,
        _offset_cylinder_handle_as_analytic,
        _offset_revolution_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_revolution_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'cylinder':
        return found
    found = _offset_cylinder_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'cylinder':
        return found
    # Offset of a circle-extrusion leftover whose handle
    # classified the basis as cylinder before the offset
    # wrap was peeled — still this leftover.
    if stored is not None:
        from kenforma.drawing.binding.occ_attrs import (
            _downcast_offset_surface,
            _offset_basis_surface,
            _offset_distance,
            _peel_trimmed_surface,
            offset_analytic_attrs,
        )
        peeled = _peel_trimmed_surface(stored)
        offset_h = _downcast_offset_surface(peeled)
        if offset_h is not None:
            basis = _offset_basis_surface(offset_h)
            extrusion = _geom_extrusion_handle_as_analytic(basis)
            if extrusion is not None and extrusion.get('kind') == 'cylinder':
                delta = _offset_distance(offset_h)
                if delta is not None:
                    attrs = offset_analytic_attrs(extrusion, delta)
                    if attrs is not None and attrs.get('kind') == 'cylinder':
                        return attrs
    if not _stored_is_unsafe_offset_or_bspline(stored):
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is not None and attrs.get('kind') == 'cylinder':
        return attrs
    return None


def _canonicalize_offset_cylinder_faces(solid):
    """Swap Offset(Cylinder) leftovers for MakeCylinder before MakeFillet.

    Wave 150: ``MakeFillet.Add`` on Offset(BSpline) rims is the
    same class as Wave 146 laptop ``9a813254``. ``Surface()``
    may already classify as cylinder and the leftover was left
    in place. Never feed that rim to MakeFillet. Swap the
    Offset(Cylinder) leftover for a fresh ``MakeCylinder`` of
    the leftover axis / radius / cap span. #896 classified
    OffsetSurface of a cylinder (radius grows); this is the
    leftover fillet-safe swap, not a redo. #915 classified
    Offset of a circle-extrusion leftover; same. #922 swapped
    Offset of a revolution leftover for MakeCylinder; this
    is the canonic / extrusion leftover swap, not a redo of
    that revolution path. only the cylinder leftover
    wall is swapped. Never UpdateFace a cylinder leftover.
    Plane leftovers stay on the #947 ``MakeBox`` path.
    Cone leftovers stay on the #944 ``MakeCone`` path.
    Sphere leftovers stay on the #938 ``MakeSphere`` path.
    Torus leftovers stay on the #931 ``MakeTorus`` path.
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
        found = _classify_offset_cylinder_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    replacement = _cylinder_solid_equivalent_to_offset_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _cylinder_solid_equivalent_to_offset_leftover(classified, solid):
    """``MakeCylinder`` of the grown leftover — never Offset(BSpline) rims.

    ``UpdateFace`` of a STEP-read Offset(Cylinder) leftover keeps
    the leftover's p-curves; MakeFillet.Add then fails the same
    way Wave 146 laptop ``9a813254`` failed on Offset(Torus). A
    fresh canonic cylinder of the leftover axis / radius / cap
    span is fillet-safe. Identity still matches the imported
    ``Housing.offset_N`` via the classified analytic. A torus /
    sphere / cone / plane leftover returns ``None`` so those
    paths stay first-class. When OCC is present and the leftover
    is a cylinder, recover the cap span from leftover planes —
    never fall through to UpdateFace. Opposite slab planes stay
    distinct (same as #947 / #944 / #938 / #931 / #922 / #896
    opposite slabs). #896 classified OffsetSurface of a
    cylinder; this swap is the leftover fillet-safe path, not
    a redo. #915 classified Offset of a circle-extrusion
    leftover; same. #922 swapped Offset of a revolution
    leftover; same — this is the canonic leftover, not that
    revolution path.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'cylinder':
        return None
    span = _cylinder_cap_span(classified, solid)
    if span is None:
        return None
    origin, radius, height = span
    if radius <= 1e-6 or height <= 1e-6:
        return None
    return _make_cylinder_solid(origin, classified.get('axis'), radius, height)


def _make_cylinder_solid(origin, axis, radius, height, angle=None, x_dir=None):
    """``BRepPrimAPI_MakeCylinder`` of the classified leftover, or ``None``."""
    if origin is None or axis is None or radius is None or height is None:
        return None
    try:
        loc = tuple(float(c) for c in origin)
        dir_ = tuple(float(c) for c in axis)
        r = float(radius)
        h = float(height)
    except (TypeError, ValueError):
        return None
    if len(loc) != 3 or len(dir_) != 3 or r <= 1e-6 or h <= 1e-6:
        return None
    try:
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
        from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
    except ImportError:
        return None
    axes = None
    if x_dir is not None:
        try:
            axes = gp_Ax2(gp_Pnt(*loc), gp_Dir(*dir_), gp_Dir(*x_dir))
        except Exception:
            axes = None
    if axes is None:
        try:
            axes = gp_Ax2(gp_Pnt(*loc), gp_Dir(*dir_))
        except Exception:
            return None
    try:
        if angle is not None:
            return BRepPrimAPI_MakeCylinder(
                axes, r, h, float(angle),
            ).Solid()
        return BRepPrimAPI_MakeCylinder(axes, r, h).Solid()
    except TypeError:
        try:
            return BRepPrimAPI_MakeCylinder(axes, r, h).Solid()
        except Exception:
            return None
    except Exception:
        return None


def _cylinder_cap_span(classified, solid):
    """``(origin, radius, height)`` from leftover + canonic cap planes.

    Cap stations are the leftover planes whose normals align
    with the cylinder axis. Opposite discs stay distinct
    (they are not the same infinite plane). Missing wraps
    or fewer than two caps return ``None`` so the sandbox
    can pin the refuse. Pure enough that missing OCC /
    missing solid return ``None``.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'cylinder':
        return None
    try:
        axis = tuple(float(c) for c in classified['axis'])
        point = tuple(float(c) for c in classified['point'])
        radius = float(classified['radius'])
    except (KeyError, TypeError, ValueError):
        return None
    if radius <= 0.0 or len(axis) != 3 or len(point) != 3:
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
    return origin, radius, height


def _shape_as_solid(shape):
    """Downcast a MakePrism ``Shape()`` to ``TopoDS_Solid``, or ``None``.

    ``BRepPrimAPI_MakePrism`` has ``Shape()``, not ``Solid()``
    (``MakeCylinder`` / ``MakeBox`` / ``MakeCone`` / ``MakeSphere``
    / ``MakeTorus`` are the OneAxis leftovers that expose
    ``Solid()``). A closed prism is already a solid; a shell
    or a sew compound is wrapped. ``TopoDS::Shell`` on a
    compound is the Wave 151 laptop ``Standard_TypeMismatch``.
    """
    if shape is None:
        return None
    try:
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeSolid
        from OCC.Core.TopAbs import TopAbs_COMPOUND, TopAbs_SHELL, TopAbs_SOLID
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return None
    try:
        kind = shape.ShapeType()
    except Exception:
        return None
    if kind == TopAbs_SOLID:
        try:
            return topods.Solid(shape)
        except Exception:
            return None
    if kind == TopAbs_SHELL:
        try:
            mk = BRepBuilderAPI_MakeSolid()
            mk.Add(topods.Shell(shape))
            if mk.IsDone():
                return mk.Solid()
        except Exception:
            return None
        return None
    if kind == TopAbs_COMPOUND:
        walk = TopExp_Explorer(shape, TopAbs_SOLID)
        if walk.More():
            try:
                return topods.Solid(walk.Current())
            except Exception:
                return None
        shells = TopExp_Explorer(shape, TopAbs_SHELL)
        if shells.More():
            try:
                mk = BRepBuilderAPI_MakeSolid()
                mk.Add(topods.Shell(shells.Current()))
                if mk.IsDone():
                    return mk.Solid()
            except Exception:
                return None
    return None


def _first_wire(shape):
    """First ``TopoDS_Wire`` in ``shape``, or ``None``."""
    if shape is None:
        return None
    try:
        from OCC.Core.TopAbs import TopAbs_WIRE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return None
    try:
        if shape.ShapeType() == TopAbs_WIRE:
            return topods.Wire(shape)
    except _OCC_STEP_ERRORS as exc:
        logger.debug('offset_analytic fallback: %s', exc)
    try:
        walk = TopExp_Explorer(shape, TopAbs_WIRE)
        if walk.More():
            return topods.Wire(walk.Current())
    except Exception:
        return None
    return None


def _offset_closed_wire(wire, offset_mm):
    """Offset a closed wire, or ``None``. Prefer ``BRepOffsetAPI_MakeOffset``."""
    if wire is None:
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return wire
    try:
        from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_MakeOffset
    except ImportError:
        return None
    join = None
    try:
        from OCC.Core.GeomAbs import GeomAbs_Arc
        join = GeomAbs_Arc
    except Exception:
        join = None
    mk = None
    if join is not None:
        for args in ((wire, join), (wire, join, False)):
            try:
                mk = BRepOffsetAPI_MakeOffset(*args)
                break
            except TypeError:
                continue
    if mk is None:
        try:
            mk = BRepOffsetAPI_MakeOffset(wire)
        except TypeError:
            try:
                mk = BRepOffsetAPI_MakeOffset()
                adder = getattr(mk, 'AddWire', None)
                if callable(adder):
                    adder(wire)
            except Exception:
                return None
    try:
        mk.Perform(delta)
    except Exception:
        return None
    try:
        if hasattr(mk, 'IsDone') and not mk.IsDone():
            return None
    except _OCC_STEP_ERRORS as exc:
        logger.debug('offset_analytic fallback: %s', exc)
    try:
        return _first_wire(mk.Shape())
    except Exception:
        return None


def _make_prism_solid_from_face(face, vec):
    """``MakePrism.Shape()`` downcast to a solid — never ``.Solid()``."""
    if face is None or vec is None:
        return None
    try:
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    except ImportError:
        return None
    try:
        prism = BRepPrimAPI_MakePrism(face, vec)
    except Exception:
        return None
    try:
        if hasattr(prism, 'IsDone') and not prism.IsDone():
            return None
    except _OCC_STEP_ERRORS as exc:
        logger.debug('offset_analytic fallback: %s', exc)
    try:
        shape = prism.Shape()
    except Exception:
        return None
    solid = _shape_as_solid(shape)
    if solid is not None and _shape_face_count(solid) >= 3:
        return solid
    if _shape_face_count(shape) >= 3:
        # Closed prism Shape() already carries the faces
        # (laptop ``_extruded_circle_prism`` writes Shape()
        # as-is). Prefer that over a downcast that dropped
        # them.
        return shape
    return solid


def _shape_face_count(shape):
    """How many ``TopoDS_Face`` objects ``shape`` still has."""
    if shape is None:
        return 0
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
    except ImportError:
        return 0
    n = 0
    try:
        walk = TopExp_Explorer(shape, TopAbs_FACE)
        while walk.More():
            n += 1
            walk.Next()
    except Exception:
        return 0
    return n


def _face_from_plane_wire(plane, wire):
    """Closed planar face from ``wire``, or ``None`` if MakeFace failed."""
    if wire is None:
        return None
    try:
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    except ImportError:
        return None
    try:
        if not wire.Closed():
            wire.Closed(True)
    except _OCC_STEP_ERRORS as exc:
        logger.debug('offset_analytic fallback: %s', exc)
    candidates = []
    if plane is not None:
        candidates.append((plane, wire))
    candidates.append((wire,))
    for args in candidates:
        try:
            mk = BRepBuilderAPI_MakeFace(*args)
        except TypeError:
            continue
        except Exception:
            continue
        try:
            if hasattr(mk, 'IsDone') and not mk.IsDone():
                continue
        except _OCC_STEP_ERRORS as exc:
            logger.debug('offset_analytic fallback: %s', exc)
        try:
            return mk.Face()
        except Exception:
            continue
    return None


def _make_revol_solid_from_face(face, ax1, angle):
    """``MakeRevol.Shape()`` downcast to a solid — never ``.Solid()``.

    ``BRepPrimAPI_MakeRevol`` is used the same way as
    ``BRepPrimAPI_MakePrism`` (Wave 151): ``Shape()``, not
    ``Solid()``. A closed revolve is already a solid; a
    shell is wrapped. Never UpdateFace a leftover onto
    this result.
    """
    if face is None or ax1 is None or angle is None:
        return None
    try:
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeRevol
    except ImportError:
        return None
    try:
        revol = BRepPrimAPI_MakeRevol(face, ax1, float(angle))
    except Exception:
        return None
    try:
        if hasattr(revol, 'IsDone') and not revol.IsDone():
            return None
    except _OCC_STEP_ERRORS as exc:
        logger.debug('offset_analytic fallback: %s', exc)
    try:
        shape = revol.Shape()
    except Exception:
        return None
    solid = _shape_as_solid(shape)
    if solid is not None and _shape_face_count(solid) >= 3:
        return solid
    if _shape_face_count(shape) >= 3:
        return shape
    return solid


def _box_solid_equivalent_to_offset_plane_leftover(classified, solid):
    """``MakeBox`` of the slid leftover — never Offset(BSpline) rims.

    ``UpdateFace`` of a STEP-read Offset(Plane) leftover keeps the
    leftover's p-curves; MakeFillet.Add then fails the same way
    Wave 146 laptop ``9a813254`` failed on Offset(Torus). A
    fresh canonic box of the leftover span is fillet-safe.
    Identity still matches the imported ``Housing.offset_N``
    via the classified analytic. A torus / sphere / cone /
    cylinder leftover returns ``None`` so those paths stay
    first-class. When OCC is present and the leftover is a
    plane, recover the box from leftover planes — never fall
    through to UpdateFace. Opposite slab planes stay
    distinct (same as #944 / #938 / #931 / #922 / #896
    opposite slabs). #896 classified OffsetSurface of a
    plane; this swap is the leftover fillet-safe path, not
    a redo. #915 classified Offset of an extrusion leftover
    plane; same.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'plane':
        return None
    span = _box_span_from_planes(classified, solid)
    if span is None:
        return None
    origin, dx, dy, dz = span
    if min(dx, dy, dz) <= 1e-6:
        return None
    return _make_box_solid(origin, dx, dy, dz)


def _make_box_solid(origin, dx, dy, dz):
    """``BRepPrimAPI_MakeBox`` of the classified leftover, or ``None``."""
    if origin is None or dx is None or dy is None or dz is None:
        return None
    try:
        ox, oy, oz = (float(c) for c in origin)
        sx, sy, sz = float(dx), float(dy), float(dz)
    except (TypeError, ValueError):
        return None
    if min(sx, sy, sz) <= 1e-6:
        return None
    try:
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.gp import gp_Pnt
    except ImportError:
        return None
    try:
        return BRepPrimAPI_MakeBox(
            gp_Pnt(ox, oy, oz), sx, sy, sz,
        ).Solid()
    except TypeError:
        try:
            return BRepPrimAPI_MakeBox(
                gp_Pnt(ox, oy, oz),
                gp_Pnt(ox + sx, oy + sy, oz + sz),
            ).Solid()
        except Exception:
            return None
    except Exception:
        return None


def _box_span_from_planes(classified, solid):
    """``(origin, dx, dy, dz)`` from leftover + canonic planes.

    Axis-aligned leftover boxes recover min/max stations
    along XYZ. A leftover whose planes are not three
    orthogonal pairs returns ``None`` rather than inventing
    a span. Pure enough that missing OCC / missing solid
    return ``None`` so the sandbox can pin the refuse.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'plane':
        return None
    planes = _collect_plane_attrs(solid)
    if not planes:
        return None
    return _axis_aligned_box_span(planes)


def _collect_plane_attrs(solid):
    """Plane attr dicts from every face, including Offset leftovers."""
    if solid is None:
        return None
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
    except ImportError:
        return None
    planes = []
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        attrs = None
        found = _classify_offset_plane_face(face)
        if found is not None and found.get('kind') == 'plane':
            attrs = found
        if attrs is None:
            try:
                attrs = occ_face_attrs(face)
            except Exception:
                continue
        if attrs is None or attrs.get('kind') != 'plane':
            continue
        planes.append(attrs)
    return planes


def _axis_aligned_box_span(planes):
    """``(origin, dx, dy, dz)`` from axis-aligned plane attrs, or ``None``.

    Opposite slab planes stay distinct — a pair that shares
    one infinite plane (same station) is not a box. Pure so
    the sandbox can pin the refuse without OCC.
    """
    if not planes:
        return None
    axes = (
        (1.0, 0.0, 0.0),
        (0.0, 1.0, 0.0),
        (0.0, 0.0, 1.0),
    )
    stations = ([], [], [])
    for attrs in planes:
        if not isinstance(attrs, dict) or attrs.get('kind') != 'plane':
            continue
        loc = attrs.get('point')
        normal = attrs.get('normal')
        if loc is None or normal is None:
            continue
        try:
            pt = tuple(float(c) for c in loc)
            nrm = tuple(float(c) for c in normal)
        except (TypeError, ValueError):
            continue
        if len(pt) != 3 or len(nrm) != 3:
            continue
        n_len = (nrm[0] ** 2 + nrm[1] ** 2 + nrm[2] ** 2) ** 0.5
        if n_len <= 1e-12:
            continue
        nrm = (nrm[0] / n_len, nrm[1] / n_len, nrm[2] / n_len)
        for i, axis in enumerate(axes):
            if abs(abs(sum(nrm[j] * axis[j] for j in range(3))) - 1.0) > 0.1:
                continue
            stations[i].append(sum(pt[j] * axis[j] for j in range(3)))
            break
    extents = []
    origin = []
    for values in stations:
        if len(values) < 2:
            return None
        lo, hi = min(values), max(values)
        if hi - lo <= 1e-6:
            return None
        origin.append(lo)
        extents.append(hi - lo)
    return tuple(origin), extents[0], extents[1], extents[2]


def _cone_cap_span(classified, solid):
    """``(origin, r1, r2, height)`` from planes ⟂ the cone axis.

    Cap stations along the axis give the frustum. Radius at
    a station is ``|along| · tan(α)`` measured from the
    classified apex. Missing wraps or fewer than two caps
    return ``None``. STEP plane stations are allowed
    ~0.5 mm of noise.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    try:
        axis = tuple(float(c) for c in classified['axis'])
        apex = tuple(float(c) for c in classified['apex'])
        half = float(classified['half_angle'])
    except (KeyError, TypeError, ValueError):
        return None
    if len(axis) != 3 or len(apex) != 3:
        return None
    import math
    ax_len = math.sqrt(sum(c * c for c in axis))
    if ax_len <= 1e-12:
        return None
    axis = tuple(c / ax_len for c in axis)
    taper = math.tan(half)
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
        normal = attrs.get('normal')
        if loc is None or normal is None:
            continue
        try:
            pt = tuple(float(c) for c in loc)
            nrm = tuple(float(c) for c in normal)
        except (TypeError, ValueError):
            continue
        if len(pt) != 3 or len(nrm) != 3:
            continue
        n_len = math.sqrt(sum(c * c for c in nrm))
        if n_len <= 1e-12:
            continue
        nrm = tuple(c / n_len for c in nrm)
        if abs(abs(sum(nrm[i] * axis[i] for i in range(3))) - 1.0) > 0.1:
            continue
        stations.append(sum((pt[i] - apex[i]) * axis[i] for i in range(3)))
    if len(stations) < 2:
        return None
    lo, hi = min(stations), max(stations)
    height = hi - lo
    if height <= 1e-6:
        return None
    r1 = abs(lo) * taper
    r2 = abs(hi) * taper
    if r1 < 0.0 or r2 < 0.0:
        return None
    origin = tuple(apex[i] + lo * axis[i] for i in range(3))
    return origin, r1, r2, height


def _cone_wall_uv_span(classified, solid):
    """``(angle_rad, x_dir)`` from the leftover wall UV, or ``None``.

    After STEP the meridian planes may drift; the wall's U
    period is the authored sweep. A full 2π leftover is not
    a sector — fall through to meridians / default 2π/3 so
    MakeFillet still sees real rims. A π default would put
    opposite meridians on one plane and collapse leftover
    identity.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    try:
        axis = tuple(float(c) for c in classified['axis'])
        apex = tuple(float(c) for c in classified['apex'])
    except (KeyError, TypeError, ValueError):
        return None
    if len(axis) != 3 or len(apex) != 3:
        return None
    import math
    ax_len = math.sqrt(sum(c * c for c in axis))
    if ax_len <= 1e-12:
        return None
    axis = tuple(c / ax_len for c in axis)
    try:
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.BRepTools import breptools
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
    except ImportError:
        return None
    two_pi = 2.0 * math.pi
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        try:
            attrs = occ_face_attrs(face)
        except Exception:
            continue
        if attrs.get('kind') != 'cone':
            continue
        try:
            umin, umax, _vmin, _vmax = breptools.UVBounds(face)
            angle = abs(float(umax) - float(umin))
        except Exception:
            continue
        if angle > two_pi + 0.25:
            angle = math.fmod(angle, two_pi)
        if angle < 0.05 or angle > two_pi - 0.05:
            continue
        # A π leftover puts meridians on one plane; skip so
        # the 2π/3 default keeps opposite-cap leftovers
        # distinct.
        if abs(angle - math.pi) < 0.05:
            continue
        x_dir = None
        try:
            geom = BRep_Tool.Surface(face)
            mid_v = 0.5 * (float(_vmin) + float(_vmax))
            pnt = geom.Value(float(umin), mid_v)
            radial = (
                pnt.X() - apex[0],
                pnt.Y() - apex[1],
                pnt.Z() - apex[2],
            )
            along = sum(radial[i] * axis[i] for i in range(3))
            x = tuple(radial[i] - along * axis[i] for i in range(3))
            x_len = math.sqrt(sum(c * c for c in x))
            if x_len > 1e-12:
                x_dir = tuple(c / x_len for c in x)
        except Exception:
            x_dir = None
        if x_dir is None:
            x_dir = _any_perp3(axis)
        if x_dir is None:
            continue
        return angle, x_dir
    return None


def _cone_meridian_span(classified, solid):
    """``(angle_rad, x_dir)`` from two meridian caps, or ``None``.

    A cone-sector leftover has planar meridians that contain
    the axis. The angle between those plane normals is the
    authored span. A π pair puts opposite caps on one
    infinite plane — construction and the default stay at
    2π/3 so those leftovers stay distinct. ``x_dir`` sits
    in the first meridian so ``MakeCone`` starts on that
    station. Missing wraps or fewer than two meridians
    return ``None``. STEP plane stations are allowed
    ~0.5 mm / ~3° of noise.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    try:
        axis = tuple(float(c) for c in classified['axis'])
        apex = tuple(float(c) for c in classified['apex'])
    except (KeyError, TypeError, ValueError):
        return None
    if len(axis) != 3 or len(apex) != 3:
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
        loc = attrs.get('point')
        normal = attrs.get('normal')
        if loc is None or normal is None:
            continue
        try:
            pt = tuple(float(c) for c in loc)
            nrm = tuple(float(c) for c in normal)
        except (TypeError, ValueError):
            continue
        if len(pt) != 3 or len(nrm) != 3:
            continue
        n_len = math.sqrt(sum(c * c for c in nrm))
        if n_len <= 1e-12:
            continue
        nrm = tuple(c / n_len for c in nrm)
        if abs(abs(sum(nrm[i] * axis[i] for i in range(3))) - 1.0) < 0.1:
            continue
        dist = abs(sum((pt[i] - apex[i]) * nrm[i] for i in range(3)))
        if dist > 0.5:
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
        # reconstruction collapses leftover identity.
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


def _canonicalize_offset_revolution_faces(solid):
    """Replace Offset(Revolution) with the leftover #896 already fillets.

    Wave 145 laptop: MakeFillet refuses the two rims of an imported
    ``Housing.offset_0`` whose surface is still Offset of a
    ``SurfaceOfRevolution`` (3 edges at 0.8 mm, then 2 rims at
    0.4 mm after the seam drop). In-memory sew of that leftover
    fillets; the STEP-read one does not. #896 / #915 bind-and-
    fillet because ``Geom_OffsetSurface.Surface()`` is already a
    plane / cylinder. Classify the revolution leftover only —
    a five-analytic OffsetSurface is left alone. Swap a cylinder
    leftover for a fresh ``MakeCylinder`` of the same analytic
    so MakeFillet sees the same solid those slices already
    fillet. Wave 146: swap only an Offset of a torus leftover
    for a fresh ``MakeTorus`` of the same axis / radii / span;
    leave other leftovers alone.     Wave 147: swap only an Offset of a sphere leftover
    for a fresh ``MakeSphere`` of the same centre / radius;
    leave other leftovers alone. Wave 148: swap only an
    Offset of a cone leftover for a fresh ``MakeCone`` of
    the same axis / half-angle / cap span; leave other
    leftovers alone. Wave 149: swap only an Offset of a
    plane     leftover for a fresh ``MakeBox`` of the leftover
    span; leave other leftovers alone. Wave 150: swap
    only an Offset of a cylinder leftover for a fresh
    ``MakeCylinder`` of the leftover axis / radius /
    cap span; leave other leftovers alone. Missing wraps or a
    non-offset-revolution face are left alone. Returns the
    (possibly replaced) solid, or ``None`` when ``solid`` is
    missing.
    """
    if solid is None:
        return None
    from OCC.Core.BRep import BRep_Builder, BRep_Tool
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_cone_handle_as_analytic,
        _offset_cylinder_handle_as_analytic,
        _offset_plane_handle_as_analytic,
        _offset_revolution_handle_as_analytic,
        _offset_sphere_handle_as_analytic,
        _offset_torus_handle_as_analytic,
    )

    classified = None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        stored = _face_geom_surface(face)
        if stored is None:
            continue
        found = _offset_revolution_handle_as_analytic(stored)
        if found is None:
            # Wave 146: Offset of a torus leftover (canonic
            # torus basis whose Surface() is a BSpline).
            found = _offset_torus_handle_as_analytic(stored)
        if found is None:
            # Wave 147: Offset of a sphere leftover (canonic
            # sphere basis whose Surface() is a BSpline).
            found = _offset_sphere_handle_as_analytic(stored)
        if found is None:
            # Wave 148: Offset of a cone leftover (canonic
            # cone basis whose Surface() is a BSpline, or
            # Offset of a revolution intersecting-line).
            found = _offset_cone_handle_as_analytic(stored)
        if found is None:
            # Wave 149: Offset of a plane leftover (canonic
            # plane basis whose Surface() is a BSpline, or
            # Offset of a line-extrusion leftover).
            found = _offset_plane_handle_as_analytic(stored)
        if found is None:
            # Wave 150: Offset of a cylinder leftover (canonic
            # cylinder basis whose Surface() is a BSpline, or
            # Offset of a circle-extrusion leftover).
            found = _offset_cylinder_handle_as_analytic(stored)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    replacement = _cylinder_solid_equivalent_to_offset_revolution(
        classified, solid)
    if replacement is not None:
        return replacement
    replacement = _torus_solid_equivalent_to_offset_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    replacement = _sphere_solid_equivalent_to_offset_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    replacement = _cone_solid_equivalent_to_offset_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    replacement = _box_solid_equivalent_to_offset_plane_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    replacement = _cylinder_solid_equivalent_to_offset_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    if classified.get('kind') == 'torus':
        # Never UpdateFace a torus leftover — those p-curves
        # are the Wave 146 MakeFillet.Add segfault.
        return solid
    if classified.get('kind') == 'sphere':
        # Never UpdateFace a sphere leftover — same class as
        # the Wave 146 torus rims (Wave 147).
        return solid
    if classified.get('kind') == 'cone':
        # Never UpdateFace a cone leftover — same class as
        # the Wave 146 torus rims (Wave 148).
        return solid
    if classified.get('kind') == 'plane':
        # Never UpdateFace a plane leftover — same class as
        # the Wave 146 torus rims (Wave 149).
        return solid
    if classified.get('kind') == 'cylinder':
        # Never UpdateFace a cylinder leftover — same class as
        # the Wave 146 torus rims (Wave 150).
        return solid

    builder = BRep_Builder()
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        stored = _face_geom_surface(face)
        if stored is None:
            continue
        found = _offset_revolution_handle_as_analytic(stored)
        if found is None:
            found = _offset_torus_handle_as_analytic(stored)
        if found is None:
            continue
        geom = _offset_of_canonic_like_896(found, stored)
        if geom is None:
            geom = _canonic_geom_from_analytic_attrs(found)
        if geom is None:
            continue
        try:
            tol = float(BRep_Tool.Tolerance(face))
        except Exception:
            tol = 1e-6
        location = None
        try:
            location = face.Location()
        except Exception:
            location = None
        updated = False
        for candidate in (tol, 1e-6):
            try:
                if location is not None:
                    builder.UpdateFace(face, geom, location, candidate)
                else:
                    builder.UpdateFace(face, geom, candidate)
                updated = True
                break
            except TypeError:
                try:
                    builder.UpdateFace(face, geom, candidate)
                    updated = True
                    break
                except Exception:
                    continue
            except Exception:
                continue
        if not updated:
            continue
    try:
        from OCC.Core.BRepLib import breplib
        breplib.SameParameter(solid, 1e-6, True)
    except _OCC_STEP_ERRORS as exc:
        logger.debug('offset_analytic fallback: %s', exc)
    return solid
