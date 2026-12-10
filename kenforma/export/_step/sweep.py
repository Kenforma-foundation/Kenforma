"""Pipe-shell, miter, and frustum sweep helpers."""

from __future__ import annotations

from kenforma.export._step.errors import FeatureBuildError


def _sharp_polyline_legs(wire):
    """Straight legs of an open wire that turns a sharp corner, or None.

    pythonocc 7.9 and 8.0.1 ``MakePipeShell`` in the default
    Transformed transition keep only the first leg of a polyline
    with a real corner. A single line, a tangent arc, and a
    line-arc chain whose joints stay parallel return None so the
    caller keeps the Frenet pipe. Collinear stations are not a
    corner.
    """
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.BRepTools import BRepTools_WireExplorer
    from OCC.Core.GeomAbs import GeomAbs_Line
    from OCC.Core.gp import gp_Pnt, gp_Vec

    legs = []
    tangents = []
    explorer = BRepTools_WireExplorer(wire)
    while explorer.More():
        curve = BRepAdaptor_Curve(explorer.Current())
        if curve.GetType() != GeomAbs_Line:
            return None
        p0 = curve.Value(curve.FirstParameter())
        p1 = curve.Value(curve.LastParameter())
        start = gp_Pnt(p0.X(), p0.Y(), p0.Z())
        end = gp_Pnt(p1.X(), p1.Y(), p1.Z())
        tangent = gp_Vec(start, end)
        if tangent.Magnitude() <= 1e-9:
            explorer.Next()
            continue
        tangent.Normalize()
        legs.append((start, end))
        tangents.append(tangent)
        explorer.Next()
    if len(legs) < 2:
        return None
    # About one degree. A drafted joint still miters; a tangent
    # elbow (dot ~ 1) does not.
    for prev, nxt in zip(tangents, tangents[1:]):
        if prev.Dot(nxt) < 0.9998:
            return legs
    return None


def _make_pipe_shell(
    spine,
    profiles,
    *,
    frame,
    contact_mode,
    curvilinear_equivalence,
    with_contact,
    with_correction,
):
    """Shared ``BRepOffsetAPI_MakePipeShell`` helper.

    Added by T4; T6 extends. One definition in this file. T4 calls
    it on both loft guide paths and passes ``with_correction=False``.
    ``with_correction`` is required and has no default. ``frame`` is
    ``True`` (Frenet), ``False`` (CorrectedFrenet), a ``gp_Dir``, or
    a guide wire used with ``contact_mode`` and
    ``curvilinear_equivalence``.
    """
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell

    maker = BRepOffsetAPI_MakePipeShell(spine)
    if frame is False:
        maker.SetMode(False)
    elif frame is True:
        maker.SetMode(True)
    elif getattr(frame, 'XYZ', None) is not None or type(frame).__name__ == 'gp_Dir':
        maker.SetMode(frame)
    else:
        maker.SetMode(frame, bool(curvilinear_equivalence), contact_mode)
    for wire in profiles:
        maker.Add(wire, bool(with_contact), bool(with_correction))
    maker.Build()
    if not maker.IsDone():
        raise RuntimeError('BRepOffsetAPI_MakePipeShell was not done')
    if hasattr(maker, 'MakeSolid'):
        made = maker.MakeSolid()
        if made is False:
            raise RuntimeError(
                'BRepOffsetAPI_MakePipeShell MakeSolid failed')
    return maker.Shape()


def _pipe_shell(spine_wire, profiles, *, miter: bool):
    """``MakePipeShell`` solid. ``miter`` uses a right-corner transition.

    Contact stays off and correction stays on: contact would park
    the path on the circle's edge, and correction turns a coplanar
    circle perpendicular to the tangent. A sharp polyline without
    the right-corner transition sweeps only its first leg on
    pythonocc 7.9 and 8.0.1.
    """
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_RightCorner
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell

    maker = BRepOffsetAPI_MakePipeShell(spine_wire)
    maker.SetMode(True)
    if miter:
        maker.SetTransitionMode(BRepBuilderAPI_RightCorner)
    for wire in profiles:
        maker.Add(wire, False, True)
    maker.Build()
    if not maker.IsDone():
        raise RuntimeError('BRepOffsetAPI_MakePipeShell was not done')
    if hasattr(maker, 'MakeSolid'):
        maker.MakeSolid()
    return maker.Shape()


def _keep_half_space(shape, origin, keep_dir):
    """``shape ∩`` the half-space that contains ``origin + keep_dir``.

    The reference point is 1 m along ``keep_dir`` so the half-space
    is well defined for any part this builder will see. Used to cut
    a frustum at a miter plane without importing the drawing clip.
    """
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeHalfSpace
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    mag = keep_dir.Magnitude()
    if mag <= 1e-12:
        return shape
    nx = keep_dir.X() / mag
    ny = keep_dir.Y() / mag
    nz = keep_dir.Z() / mag
    ox, oy, oz = origin.X(), origin.Y(), origin.Z()
    plane = gp_Pln(gp_Pnt(ox, oy, oz), gp_Dir(nx, ny, nz))
    face = BRepBuilderAPI_MakeFace(plane).Face()
    ref = gp_Pnt(ox + 1000.0 * nx, oy + 1000.0 * ny, oz + 1000.0 * nz)
    half = BRepPrimAPI_MakeHalfSpace(face, ref)
    if not half.IsDone():
        raise RuntimeError('MakeHalfSpace failed on a sharp-taper miter')
    common = BRepAlgoAPI_Common(shape, half.Solid())
    common.Build()
    if not common.IsDone():
        raise RuntimeError('half-space clip failed on a sharp-taper miter')
    return common.Shape()


def _miter_extension_mm(r_joint: float, n_miter, extend_dir, rate: float) -> float:
    """Axis length past a joint so the cone reaches the miter plane.

    ``n_miter`` is the bisector of the two spine tangents.
    ``extend_dir`` points from the joint along the axis into the
    extra length. A cylinder needs ``r · tan(φ/2)``. A cone that
    opens toward the joint needs more; one that closes needs less.
    Over-extending is safe — the half-space cut trims it. A
    hairpin (φ → 180°) is capped.
    """
    import math

    n_mag = n_miter.Magnitude()
    e_mag = extend_dir.Magnitude()
    if n_mag <= 1e-9 or e_mag <= 1e-9:
        return 0.0
    cos_a = abs(n_miter.Dot(extend_dir)) / (n_mag * e_mag)
    cos_a = max(1e-9, min(1.0, cos_a))
    sin_a = math.sqrt(max(0.0, 1.0 - cos_a * cos_a))
    if sin_a <= 1e-12:
        return 0.0
    denom = cos_a - float(rate) * sin_a
    if denom <= 1e-6:
        extra = 8.0 * max(abs(r_joint), 1.0)
    else:
        extra = abs(r_joint) * sin_a / denom
    return min(max(extra * 1.15, 0.0), 20.0 * max(abs(r_joint), 1.0))


def _frustum_piece(start, direction, length, r0, r1):
    """Cone or cylinder along ``direction`` from ``start``, length ``length``."""
    from OCC.Core.BRepPrimAPI import (
        BRepPrimAPI_MakeCone,
        BRepPrimAPI_MakeCylinder,
    )
    from OCC.Core.gp import gp_Ax2, gp_Dir

    if length <= 1e-9:
        return None
    axis = gp_Ax2(
        start, gp_Dir(direction.X(), direction.Y(), direction.Z()))
    r0 = max(float(r0), 1e-9)
    r1 = max(float(r1), 1e-9)
    if abs(r0 - r1) <= 1e-9:
        return BRepPrimAPI_MakeCylinder(axis, r0, length).Shape()
    return BRepPrimAPI_MakeCone(axis, r0, r1, length).Shape()


def _miter_min_leg_mm(r_far: float, deflection_rad: float) -> float:
    """Shortest adjoining leg that still clears the bisector.

    ``radius * tan(theta/2)``. A shorter leg lets the bisector
    cut through the far cap and the extended cone stick out.
    """
    import math

    return abs(float(r_far)) * math.tan(0.5 * float(deflection_rad))


def _raise_if_tight_miter_corners(lengths, radii, unit_tangents):
    """Refuse a sharp taper whose miter would cut a far cap.

    ``lengths[i]`` is the length of leg *i*. ``radii`` has one
    entry per vertex (``len(legs) + 1``). ``unit_tangents[i]``
    is the unit direction of leg *i* as ``(x, y, z)``.

    For each corner ``i`` (between legs ``i`` and ``i + 1``),
    the incoming far radius is ``radii[i]`` and the outgoing
    far radius is ``radii[i + 2]``. Raises
    :class:`FeatureBuildError` naming the corner index and the
    minimum leg length ``radius*tan(theta/2)`` when either
    adjoining leg is shorter than that. Equality still builds:
    the bisector just kisses the far cap.
    """
    import math

    n_corners = len(lengths) - 1
    for i in range(n_corners):
        t0 = unit_tangents[i]
        t1 = unit_tangents[i + 1]
        dot = t0[0] * t1[0] + t0[1] * t1[1] + t0[2] * t1[2]
        phi = math.acos(max(-1.0, min(1.0, float(dot))))
        if phi <= 1e-12:
            continue
        for r_far, length in (
            (radii[i], lengths[i]),
            (radii[i + 2], lengths[i + 1]),
        ):
            min_leg = _miter_min_leg_mm(r_far, phi)
            if float(length) + 1e-9 < min_leg:
                raise FeatureBuildError(
                    f"Corner {i} is too tight: the minimum leg "
                    f"length is {min_leg:.6g} mm (radius*tan(theta/2))."
                )


def _frustum_chain(legs, r_start_mm: float, r_end_mm: float):
    """Fuse one mitered cone (or cylinder) per straight leg of a taper.

    Radius is linear in arc length, which is the half-angle the
    binder predicts (``atan(Δr / path length)`` on every leg).
    Each internal corner is cut by the spine-angle bisector so
    the outer wedge is filled and the inner overlap is gone.
    A two-profile ``MakePipeShell`` on a sharp spine is
    BRepCheck-invalid (BSpline laterals); the laterals here
    stay cones.

    Each miter leaves two exposed planar crescents where the
    incoming and outgoing cone sections differ at the bisector.
    At 90 degrees with radius 5 mm going to 3 mm, each crescent
    is 1.81 mm². The solid is two cones and four planes (two
    end caps plus two crescents), not two cones and two caps.

    A corner whose far-end radius times ``tan(theta/2)`` exceeds
    an adjoining leg length is refused: the bisector would cut
    through that far cap.
    """
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCC.Core.gp import gp_Pnt, gp_Vec

    lengths = []
    unit_tangents = []
    for start, end in legs:
        vec = gp_Vec(start, end)
        mag = vec.Magnitude()
        lengths.append(mag)
        if mag <= 1e-9:
            unit_tangents.append((0.0, 0.0, 0.0))
        else:
            unit_tangents.append((vec.X() / mag, vec.Y() / mag, vec.Z() / mag))
    total = sum(lengths)
    if total <= 1e-9:
        raise RuntimeError('sharp taper spine has no length')
    n_legs = len(legs)
    radii = [r_start_mm]
    travelled = 0.0
    for length in lengths:
        travelled += length
        radii.append(
            r_start_mm + (r_end_mm - r_start_mm) * (travelled / total))
    _raise_if_tight_miter_corners(lengths, radii, unit_tangents)

    pieces = []
    for i, ((start, end), length) in enumerate(zip(legs, lengths)):
        if length <= 1e-9:
            continue
        r0 = radii[i]
        r1 = radii[i + 1]
        direction = gp_Vec(start, end)
        direction.Normalize()
        rate = (r1 - r0) / length
        extra_start = 0.0
        extra_end = 0.0
        if i > 0:
            prev = gp_Vec(legs[i - 1][0], legs[i - 1][1])
            prev.Normalize()
            extra_start = _miter_extension_mm(
                r0, prev.Added(direction), direction.Reversed(), -rate)
        if i + 1 < n_legs:
            nxt = gp_Vec(legs[i + 1][0], legs[i + 1][1])
            nxt.Normalize()
            extra_end = _miter_extension_mm(
                r1, direction.Added(nxt), direction, rate)
        # Do not walk past an apex: MakeCone refuses a negative radius.
        if extra_start > 0.0 and rate > 1e-15:
            extra_start = min(extra_start, max(0.0, (r0 - 1e-9) / rate))
        if extra_end > 0.0 and rate < -1e-15:
            extra_end = min(extra_end, max(0.0, (r1 - 1e-9) / (-rate)))
        origin = gp_Pnt(
            start.X() - extra_start * direction.X(),
            start.Y() - extra_start * direction.Y(),
            start.Z() - extra_start * direction.Z(),
        )
        r0_ext = r0 - rate * extra_start
        r1_ext = r1 + rate * extra_end
        piece = _frustum_piece(
            origin, direction, length + extra_start + extra_end,
            r0_ext, r1_ext)
        if piece is None:
            continue
        if extra_start > 0.0:
            prev = gp_Vec(legs[i - 1][0], legs[i - 1][1])
            prev.Normalize()
            bisector = prev.Added(direction)
            piece = _keep_half_space(piece, start, bisector)
        if extra_end > 0.0:
            nxt = gp_Vec(legs[i + 1][0], legs[i + 1][1])
            nxt.Normalize()
            bisector = direction.Added(nxt)
            piece = _keep_half_space(piece, end, bisector.Reversed())
        pieces.append(piece)

    if not pieces:
        raise RuntimeError('sharp taper produced no solid')
    solid = pieces[0]
    for piece in pieces[1:]:
        fused = BRepAlgoAPI_Fuse(solid, piece)
        fused.Build()
        if not fused.IsDone():
            raise RuntimeError('BRepAlgoAPI_Fuse failed on a sharp taper')
        solid = fused.Shape()
    return solid
