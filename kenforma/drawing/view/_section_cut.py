"""
kenforma.drawing.view._section_cut
==================================
OCC-heavy section-cut helpers — used by ``SectionView`` to produce a
half-space-clipped compound for HLR projection and to identify which
faces of the result came from the cutting plane (for hatching).

Coordinate convention: **millimetres throughout**
-------------------------------------------------
All ``plane_point`` and ``plane_normal`` parameters in this module are
in millimetres in the part's world coordinates. This matches:

  - the OCC compound returned by ``FeatureEvaluator.evaluate()``,
    which is mm-internal by design (see ``kenforma/export/step.py``
    around line 739 — "OCC works in mm internally")
  - the drawing pipeline as a whole (SVG output, view positions,
    ``ViewPoint`` resolution, NamedEdge geometry — all mm)

This is **intentionally inconsistent** with ``Part.bbox_si()`` which
returns SI metres. The rule across kenforma is:

  - geometry kernel internals (Part feature tree, pint quantities):
    SI metres
  - OCC compound boundary and everything downstream of it (drawing,
    SVG, ViewPoint, NamedEdge, SectionView): millimetres

For users coming from ``bbox_si``, multiply by 1000 when constructing
section-view cutting planes. For users writing literal coordinates,
just write mm directly.

Pipeline
--------
1. ``clip_compound_to_half_space(compound, plane_point, plane_normal)``
   builds an OCC half-space solid behind the cutting plane (relative
   to ``plane_normal``) and intersects the compound with it via
   ``BRepAlgoAPI_Common``. Returns the clipped TopoDS_Shape.

2. ``identify_cut_faces(clipped, plane_point, plane_normal)`` walks the
   clipped shape's faces and returns those that are planar with normal
   collinear to ``plane_normal`` AND lying on the cutting plane
   (within tolerance). These are the cut surfaces that the SectionView
   hatches.

3. ``cut_face_outline_3d(face)`` returns the face's outer-wire polyline
   in 3D — in millimetres, matching the compound it came from.

Robustness
----------
- The cut-face identification is plane-coincidence-based, not
  OCC-modification-tracking-based. This is deliberate: ``BRepAlgoAPI_Common``'s
  ``Modified()`` / ``Generated()`` tracking is fragile across pythonocc
  versions, while plane geometry is forever. The trade-off is that any
  face coincident with the cutting plane is identified as a cut face
  whether or not there is material behind it.

  **The coffee mug's second cut face — settled 2026-09-09, and the
  answer is not in this file.** Section the shipped coffee mug at
  ``y=0`` and ``identify_cut_faces`` returns two faces: the
  3244.05 mm² cross-section, and a 214.08 mm² disc over the handle's
  finger hole. The hole is an inner wire of the first face and
  ``cut_face_hole_outlines_3d`` hands it to the hatcher, which leaves it
  unhatched — and then the disc fills it back in, so the mug renders
  with a hatched finger hole.

  This read for two sessions as a defect in the rule above, because the
  obvious test for a spurious cut face — is there material immediately
  behind it, which ``BRepClass3d_SolidClassifier`` answers directly —
  says the disc is genuine. Measured behind the disc's own interior
  point at 0.01, 0.1, 0.5, 2.0 and 5.0 mm: ``IN``, all five.

  **The classifier is right and this file is right: the mug's finger
  hole is blind.** Probing the hole's own axis ``(57.15, y, 50.80)``
  through the evaluated solid, material runs from ``y = -5.08`` to
  ``y = 0`` and the void from ``y = 0`` to ``y = +5.08``. The handle
  slab is 10.16 mm thick and centred on ``y = 0``, so exactly the +Y
  half of the bore was cut. Confirmed by volume: cutting a
  full-thickness bore on the same axis out of the evaluated part removes
  a further **1087.55 mm³**, which is ``π·r²·t/2`` to the digit.

  So the disc is the flat bottom of a blind bore that terminates on the
  cutting plane. Two faces coincident with ``y=0``, both with material
  behind them, is the correct answer for the solid it was given.

  **Where the defect actually is:** ``examples/coffee_mug.kenforma``
  asks for ``cut_extrude(..., symmetric=True)`` and
  ``Part.cut_extrude``'s docstring promises ``±depth/2`` about the
  sketch plane, but ``FeatureEvaluator._extrude``
  (``kenforma/export/step.py``) never reads ``params['symmetric']`` — it
  builds one prism from the sketch plane along ``+normal`` for the whole
  depth. ``kenforma/ui/gl/compiler.py`` *does* honour the flag, so the
  GPU view of this part and its B-rep disagree. Kernel/OCC seats' call,
  not this file's; nothing here should be changed to compensate for it.

  Two traps, both hit while getting this wrong, and both still worth the
  warning. The first: the section's 2D coordinates are projected, and
  the projection flips x — probing ``x = -57.15`` from a view polyline
  against a solid whose handle is at ``x = +57.15`` reports ``OUT`` and
  looks like a confirmed defect. The second: a centroid is not an
  interior point. The real cut face's centroid is
  ``(26.75, 0.00, 43.26)``, in the mug's cavity, and the material behind
  *it* is ``OUT`` — so a centroid-based version of the material-behind
  rule would drop the genuine cut face and keep the disc, exactly
  backwards.

  The ``hatch_enabled=False`` override remains the escape until the
  part is fixed.

- The half-space solid is built using ``BRepPrimAPI_MakeHalfSpace`` with
  a reference point that's *behind* the cutting plane relative to the
  plane normal. Empirically (verified in this codebase's tests against
  pythonocc 7.9.3), OCC's half-space convention is: **the solid lies
  on the side of the face that CONTAINS the reference point**. The
  earlier reading of the docs ("side that does NOT contain") was
  inverted. So to keep material on the -normal side of the cutting
  plane (the "remove the near half" interpretation when the normal
  points toward the viewer), the reference point goes along the
  *negative* normal direction.

OCC is imported lazily at function entry, not at module load, so this
module imports cleanly in sandbox/no-OCC environments. Callers should
gate their OCC paths on ``_occ_available()`` from ``_hidden_line``.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    pass


# ── Tolerances ────────────────────────────────────────────────────────────────

#: Two unit vectors are "collinear" if their dot product magnitude is
#: within this of 1.0. Tight enough to reject perpendicular faces,
#: loose enough to absorb OCC's floating-point noise from a boolean cut.
_COLLINEAR_DOT_TOL: float = 1.0 - 1e-4

#: A point is "on the cutting plane" if its signed distance to the
#: plane is within this tolerance, in mm. The clipped compound's cut
#: faces sit *exactly* on the plane geometrically, but the boolean
#: operation introduces small numerical drift.
_ON_PLANE_TOL_MM: float = 1e-3

#: Half-space reference-point offset along the plane normal, in mm. We
#: place the reference point well past any reasonable part dimension
#: (1 metre) so the half-space construction succeeds for any part the
#: user might supply.
_HALF_SPACE_REF_OFFSET_MM: float = 1000.0


# ── Public API ────────────────────────────────────────────────────────────────

def clip_compound_to_half_space(compound, plane_point: tuple, plane_normal: tuple):
    """Return ``compound ∩ half_space`` where the half-space is everything
    on the **opposite side** of the cutting plane from ``plane_normal``.

    Parameters
    ----------
    compound
        A ``TopoDS_Shape`` (typically the ``TopoDS_Compound`` from
        ``FeatureEvaluator.evaluate()``).
    plane_point
        A point ``(x, y, z)`` on the cutting plane, in **millimetres**
        (NOT metres — see module docstring on the mm-throughout
        convention). For a 40 mm block centred at the origin, the
        cutting-plane y-coordinate at the centre is 20.0, not 0.020.
    plane_normal
        Unit vector ``(nx, ny, nz)`` perpendicular to the cutting plane,
        pointing toward the viewer. Material on this side of the plane
        is REMOVED; material on the opposite side is KEPT. (Magnitude is
        normalized; non-unit vectors are accepted.)

    Returns
    -------
    TopoDS_Shape
        The clipped shape. Usually a ``TopoDS_Compound`` or
        ``TopoDS_Solid`` depending on the source geometry.

    Raises
    ------
    SectionCutError
        Half-space construction or boolean intersection failed.
    """
    from OCC.Core.gp import gp_Pnt, gp_Dir, gp_Pln, gp_Ax3
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeHalfSpace
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common

    px, py, pz = plane_point
    nx, ny, nz = plane_normal

    # Normalize the plane normal — caller's responsibility but we defend
    # against the common "passed a non-unit direction" mistake.
    n_mag = math.sqrt(nx * nx + ny * ny + nz * nz)
    if n_mag < 1e-12:
        raise SectionCutError(
            f'plane_normal is zero-length: {plane_normal}. Provide a '
            f'unit vector (or any non-zero vector — we normalize).'
        )
    nx, ny, nz = nx / n_mag, ny / n_mag, nz / n_mag

    # Build the planar face that bounds the half-space. ``gp_Pln`` takes
    # a coordinate system (origin + Z axis + X axis); we let OCC pick X
    # by giving only origin + normal.
    pln = gp_Pln(gp_Pnt(px, py, pz), gp_Dir(nx, ny, nz))
    face_builder = BRepBuilderAPI_MakeFace(pln)
    if not face_builder.IsDone():
        raise SectionCutError(
            'failed to build cutting-plane face from '
            f'plane_point={plane_point}, plane_normal={plane_normal}'
        )
    plane_face = face_builder.Face()

    # Reference point for the half-space. Empirically OCC keeps the
    # side of the cutting plane that CONTAINS the reference point. To
    # honor the user-facing semantics ("material on +normal side is
    # REMOVED, -normal side is KEPT"), we place the reference point
    # along the *negative* normal direction.
    #
    # Offset is in mm (matching the compound). 1000 mm = 1 m, well past
    # any reasonable part dimension, so the half-space construction
    # succeeds for any part the user might supply.
    ref_x = px - nx * _HALF_SPACE_REF_OFFSET_MM
    ref_y = py - ny * _HALF_SPACE_REF_OFFSET_MM
    ref_z = pz - nz * _HALF_SPACE_REF_OFFSET_MM
    ref_pnt = gp_Pnt(ref_x, ref_y, ref_z)

    half_space_builder = BRepPrimAPI_MakeHalfSpace(plane_face, ref_pnt)
    if not half_space_builder.IsDone():
        raise SectionCutError(
            'failed to build half-space from cutting plane'
        )
    half_space = half_space_builder.Solid()

    # Intersect compound with half-space. The boolean can widen the
    # tolerances of its inputs. A cached solid is read-only and shared,
    # so the cut runs on a copy.
    from kenforma.geometry.brep_cache import copy_solid
    compound = copy_solid(compound)
    common = BRepAlgoAPI_Common(compound, half_space)
    common.Build()
    if not common.IsDone():
        raise SectionCutError(
            'BRepAlgoAPI_Common failed on compound ∩ half_space'
        )
    return common.Shape()


def identify_cut_faces(clipped, plane_point: tuple, plane_normal: tuple) -> list:
    """Return every face of ``clipped`` that lies on the cutting plane.

    Walks every TopoDS_Face in ``clipped``; keeps faces whose surface
    is planar AND whose plane is coincident with the cutting plane
    (parallel normals + lying-on-plane test on a sample point).

    Parameters
    ----------
    clipped
        The result of ``clip_compound_to_half_space``.
    plane_point, plane_normal
        Same as the cutting plane passed to the clip. Used to test
        each face's plane for coincidence.

    Returns
    -------
    list of TopoDS_Face
        Faces lying on the cutting plane. Empty if no faces match
        (degenerate or pathological input).
    """
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopoDS import topods
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Plane

    px, py, pz = plane_point
    nx, ny, nz = plane_normal
    n_mag = math.sqrt(nx * nx + ny * ny + nz * nz)
    if n_mag < 1e-12:
        return []
    nx, ny, nz = nx / n_mag, ny / n_mag, nz / n_mag

    cut_faces = []
    explorer = TopExp_Explorer(clipped, TopAbs_FACE)
    while explorer.More():
        face = topods.Face(explorer.Current())
        explorer.Next()

        surf = BRepAdaptor_Surface(face)
        if surf.GetType() != GeomAbs_Plane:
            continue

        gp_plane = surf.Plane()
        axis_dir = gp_plane.Axis().Direction()
        face_nx, face_ny, face_nz = axis_dir.X(), axis_dir.Y(), axis_dir.Z()

        # Collinearity of normals (allowing either orientation — a face
        # can be drawn pointing either way).
        dot = abs(face_nx * nx + face_ny * ny + face_nz * nz)
        if dot < _COLLINEAR_DOT_TOL:
            continue

        # Plane-coincidence: distance from cutting-plane point to face
        # plane. With parallel normals, this is the perpendicular
        # distance of plane_point from the face's plane.
        loc = gp_plane.Location()
        # Vector from face's plane point to the cutting-plane point,
        # projected onto the face normal.
        dx = px - loc.X()
        dy = py - loc.Y()
        dz = pz - loc.Z()
        signed_dist = dx * face_nx + dy * face_ny + dz * face_nz
        # Both plane_point and loc are in mm (the OCC compound is
        # mm-internal — see module docstring). signed_dist is therefore
        # already in mm; compare directly against the mm tolerance.
        if abs(signed_dist) > _ON_PLANE_TOL_MM:
            continue

        cut_faces.append(face)

    return cut_faces


def cut_face_outline_3d(face, *, samples_per_edge: int = 32) -> list:
    """Return the face's outer-wire polyline in 3D as a list of
    ``(x, y, z)`` points in **millimetres** (the OCC compound's native
    unit; see module docstring).

    Walks the face's outer wire's edges in order; samples each edge at
    ``samples_per_edge`` parametric positions; concatenates. The
    resulting polyline is closed (last point == first point).

    Used by ``SectionView`` to project the cut-face boundary through
    the HLR projector into 2D for hatching. The hatching generator
    accepts an implicitly-closed polygon, so the trailing closing
    vertex is harmless.

    Two things about the walk, both measured rather than assumed
    ------------------------------------------------------------
    Concatenating per-edge sample runs only produces a connected
    polyline if the runs arrive in *wire* order and each is sampled
    from the end the wire arrives at. Neither is free:

    * ``BRepTools_WireExplorer`` walks a wire in connection order.
      ``TopExp_Explorer`` — which this used until 2026-09-09 — yields a
      wire's edges in *topological* order, which coincides with wire
      order for simple faces and silently does not for others.
    * An edge carries an orientation *within* the wire. A ``REVERSED``
      edge has to be sampled from its high parameter down, or its run
      starts where the previous one should have ended.

    Measured on the shipped coffee mug, whose cut face is the boolean
    union of a bore and a handle slab: in a 384-point outline the
    longest segment was **118.17 mm** against a 2.13 mm median with
    ``TopExp_Explorer``, still **94.67 mm** with the wire explorer but no
    orientation handling, and **3.28 mm** with both. A block's cut face
    shows none of this — one convex loop whose edges come back in wire
    order either way — which is why the extent-based test above passed
    throughout.

    The failure is not cosmetic and does not raise: a disconnected
    outline closes across whatever lies between its loose ends, and the
    hatching generator fills what it is handed. The mug sectioned with
    the old walk hatched its own cavity.

    Holes
    -----
    This walks the *outer* wire only. A hole enclosed by a cut face is
    an inner wire and comes from ``cut_face_hole_outlines_3d`` below;
    both reach the hatching generator, which leaves the holes unhatched.
    """
    from OCC.Core.BRepTools import breptools

    return _wire_polyline_3d(breptools.OuterWire(face), samples_per_edge)


def cut_face_hole_outlines_3d(face, *, samples_per_edge: int = 32) -> list:
    """The face's *inner* wires, one polyline each, in millimetres.

    A cut face is not always a simple loop. Section a bracket through
    its web and the bolt holes are inner wires of the resulting face;
    section the shipped coffee mug and the handle's finger hole is one.
    They bound air, so the hatching generator has to be told about them
    — left out, the sheet hatches them and says the part is solid there.

    Returned separately from ``cut_face_outline_3d`` rather than
    appended to it: the two mean different things to the hatcher, and a
    caller that wants only the boundary (the release gate's curve check,
    say) should not have to work out which loop is which.
    """
    from OCC.Core.TopAbs import TopAbs_WIRE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.BRepTools import breptools

    outer = breptools.OuterWire(face)
    holes: list = []
    explorer = TopExp_Explorer(face, TopAbs_WIRE)
    while explorer.More():
        wire = topods.Wire(explorer.Current())
        explorer.Next()
        if wire.IsSame(outer):
            continue
        polyline = _wire_polyline_3d(wire, samples_per_edge)
        if polyline:
            holes.append(polyline)
    return holes


def _wire_polyline_3d(wire, samples_per_edge: int) -> list:
    """One wire, walked in connection order, as sampled 3D points.

    Shared by the outer and inner walks so the ordering and orientation
    care documented above is written once. ``TopExp_Explorer`` is the
    right tool for finding *which* wires a face has and the wrong one
    for walking the edges of any of them.
    """
    from OCC.Core.TopAbs import TopAbs_REVERSED
    from OCC.Core.BRepTools import BRepTools_WireExplorer
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve

    points: list = []
    explorer = BRepTools_WireExplorer(wire)
    while explorer.More():
        edge = explorer.Current()
        explorer.Next()

        curve = BRepAdaptor_Curve(edge)
        u_lo = curve.FirstParameter()
        u_hi = curve.LastParameter()

        # Sample the edge at samples_per_edge equally-spaced parameters.
        # We use samples_per_edge-1 internal divisions so the endpoints
        # are included.
        n = max(2, samples_per_edge)
        parameters = [u_lo + (i / (n - 1)) * (u_hi - u_lo) for i in range(n)]
        if edge.Orientation() == TopAbs_REVERSED:
            parameters.reverse()
        for u in parameters:
            pnt = curve.Value(u)
            points.append((pnt.X(), pnt.Y(), pnt.Z()))

    return points


# ── Errors ────────────────────────────────────────────────────────────────────

class SectionCutError(RuntimeError):
    """The OCC half-space intersection or cut-face identification failed.

    Wrapped around OCC's internal errors with a kenforma-side message
    so callers don't have to introspect raw OCC types.
    """
