"""
kenforma.drawing.view._detail_clip
==================================
OCC-heavy detail-view clip helper — used by ``DetailView`` to produce
a cylinder-clipped compound for HLR projection. The clipped compound
is "what the user sees inside the 2D detail circle on the parent
view": everything in a 3D cylinder along the look direction.

Why a cylinder, not a sphere
----------------------------
The natural interpretation of "magnify this circular region of the
parent view" is "show me the part as projected through that 2D circle
along the parent's look direction." Geometrically that's a 3D cylinder
along ``look_dir`` with the circle as its cross-section.

A sphere would crop features near its poles (a feature at the "back"
of the sphere, projected through the front, gets cut off at the
sphere's silhouette, not the cylinder's). The cylinder gives a
consistent magnified region regardless of depth.

Coordinate convention: **millimetres throughout**
-------------------------------------------------
Matches the rest of the drawing pipeline (see the explainer in
``_section_cut.py``'s module docstring). All length inputs in mm;
the OCC compound is mm; OCC ``gp_Pnt`` literals are mm.

Cylinder length
---------------
The cylinder must be long enough to cover the part's depth along the
look direction. We size it by the caller-provided ``half_length_mm``,
defaulting to a large value (10× a typical part). The user can pass
the part's bbox extent if they want a tighter clip, but for HLR
purposes "longer than the part" is fine — HLR doesn't care about
material outside the camera frustum.

OCC is imported lazily at function entry, not at module load, so this
module imports cleanly in sandbox/no-OCC environments. Callers should
gate their OCC paths on ``_occ_available()`` from ``_hidden_line``.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    pass


# ── Constants ─────────────────────────────────────────────────────────────────

#: Default half-length of the clipping cylinder along the axis, in mm.
#: 1000 mm = 1 m, well past any reasonable part dimension. Callers
#: that want a tighter clip can override.
_DEFAULT_HALF_LENGTH_MM: float = 1000.0


# ── Public API ────────────────────────────────────────────────────────────────

def clip_compound_to_cylinder(
    compound,
    axis_point: tuple,
    axis_dir: tuple,
    radius_mm: float,
    *,
    half_length_mm: float = _DEFAULT_HALF_LENGTH_MM,
):
    """Return ``compound ∩ cylinder`` where the cylinder is centred at
    ``axis_point`` with axis ``axis_dir`` and given radius.

    The cylinder is finite: it extends ``half_length_mm`` in both
    directions from ``axis_point`` along ``axis_dir`` (total length
    ``2 × half_length_mm``). For typical detail views this is plenty.

    Parameters
    ----------
    compound
        A ``TopoDS_Shape`` — typically the ``TopoDS_Compound`` from
        ``FeatureEvaluator.evaluate()``.
    axis_point
        A point on the cylinder's axis, in **millimetres** in part
        world coordinates. Conceptually this is the centre of the 3D
        region of interest. For a detail view this is the 3D point
        the user wants to magnify.
    axis_dir
        Unit vector ``(dx, dy, dz)`` for the cylinder axis. Typically
        the parent view's look_dir (so the cylinder "looks the same
        direction" as the parent projection). Magnitude is normalized
        internally; non-unit vectors are accepted.
    radius_mm
        Cylinder radius in mm. The detail view will show everything
        within this radius of the axis (in the cross-section plane).
    half_length_mm
        Half-length of the cylinder along its axis, in mm. Default
        1000 mm.

    Returns
    -------
    TopoDS_Shape
        The clipped shape.

    Raises
    ------
    DetailClipError
        Cylinder construction or boolean intersection failed.
    ValueError
        Zero or negative radius, or zero-length axis_dir.
    """
    if radius_mm <= 0:
        raise ValueError(f'radius_mm must be positive, got {radius_mm}')

    from OCC.Core.gp import gp_Pnt, gp_Dir, gp_Ax2
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common

    px, py, pz = axis_point
    dx, dy, dz = axis_dir
    n_mag = math.sqrt(dx * dx + dy * dy + dz * dz)
    if n_mag < 1e-12:
        raise ValueError(f'axis_dir is zero-length: {axis_dir}')
    dx, dy, dz = dx / n_mag, dy / n_mag, dz / n_mag

    # Build the cylinder's local coordinate system. ``gp_Ax2`` is
    # (origin, Z-axis-direction, [X-axis-direction]). We supply origin
    # + Z-axis; OCC picks a perpendicular X internally.
    #
    # OCC's MakeCylinder builds a cylinder that extends in +Z of the
    # local frame by ``height``. To get a cylinder centred at
    # ``axis_point``, shift the local origin by half_length_mm in the
    # -axis_dir direction.
    base_x = px - dx * half_length_mm
    base_y = py - dy * half_length_mm
    base_z = pz - dz * half_length_mm
    ax2 = gp_Ax2(gp_Pnt(base_x, base_y, base_z), gp_Dir(dx, dy, dz))

    cylinder_builder = BRepPrimAPI_MakeCylinder(
        ax2, radius_mm, 2.0 * half_length_mm,
    )
    cylinder_builder.Build()
    if not cylinder_builder.IsDone():
        raise DetailClipError(
            f'failed to build clipping cylinder at axis_point={axis_point}, '
            f'axis_dir={axis_dir}, radius={radius_mm}'
        )
    cylinder = cylinder_builder.Shape()

    # Intersect compound with cylinder. The boolean can widen the
    # tolerances of its inputs. A cached solid is read-only and shared,
    # so the clip runs on a copy. Same rule as the section cut.
    from kenforma.geometry.brep_cache import copy_solid
    compound = copy_solid(compound)
    common = BRepAlgoAPI_Common(compound, cylinder)
    common.Build()
    if not common.IsDone():
        raise DetailClipError(
            'BRepAlgoAPI_Common failed on compound ∩ cylinder'
        )
    return common.Shape()


# ── Errors ────────────────────────────────────────────────────────────────────

class DetailClipError(RuntimeError):
    """The OCC cylinder construction or boolean intersection failed.

    Wrapped around OCC's internal errors with a kenforma-side message
    so callers don't have to introspect raw OCC types.
    """
