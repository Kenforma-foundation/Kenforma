"""FeatureEvaluator and sketch/profile reconstruction helpers."""

from __future__ import annotations

import warnings
from pathlib import Path
from typing import TYPE_CHECKING

from kenforma.export import _loft_guides
from kenforma.export._boolean_confirm import BooleanConfirm
from kenforma.export._imported_boolean import ImportedBoolean
from kenforma.export._loft_rail_gap import LoftRailGap
from kenforma.export._pattern_boolean import run_boolean_op

from kenforma.export._step.config import _parse_axis_string
from kenforma.export._step.errors import BOOLEAN_STEP_WARN_KINDS, BooleanBuildError, ExportUnavailableError, FeatureBuildError, RebuildCancelledError, SweepNoVolume, SweepProfileFarFromPath, SweepProfileHasHole, SweepProfileNotClosed, SweepSelfIntersection, _BOOLEAN_FUZZY_TOLERANCE_MM, _HEAL_MAX_TOLERANCE_MM, _NATIVE_BOOLEAN_ALGO, _as_boolean_tools, _boolean_build_error_message, _classify_imported_boolean_reason
from kenforma.export._step.fillet_chamfer import _STRIPE_STATUS, _align_two_radius_to_first_vertex, _chamfer_fault_size, _chamfer_mode, _drop_periodic_seam_edges, _fillet_sets_are_edges, _refuse_two_radius_if_not_planar, _refuse_two_radius_if_unfit, _two_radius_brepcheck_sentence, _two_radius_build_fail_sentence, _two_radius_closed_sentence, _two_radius_edge_is_closed, _two_radius_one_edge_sentence, _two_radius_tangent_sentence, _two_radius_two_faces_sentence, _unit_vec, chamfer_reference_face
from kenforma.export._step.fillet_variable import fillet_contour_index, fillet_contour_n_edges
from kenforma.export._step.occ_util import _CUT_VOLUME_EPS_MM3, _FUSE_BBOX_TOL_MM, _FUSE_INCLUSION_TOL_MM, _FUSE_MESH_DEFLECTION_MM, _FuseCallCache, _occ_available, _planar_ruled_polygon, _transform_points_mm, _translate_shape
from kenforma.export._step.offset_analytic import _canonicalize_offset_cone_faces, _canonicalize_offset_cylinder_faces, _canonicalize_offset_plane_faces, _canonicalize_offset_revolution_faces, _canonicalize_offset_sphere_faces, _canonicalize_offset_torus_faces
from kenforma.export._step.offset_conic import _canonicalize_offset_extruded_ellipse_faces, _canonicalize_offset_extruded_hyperbola_faces, _canonicalize_offset_extruded_parabola_faces, _canonicalize_offset_revolved_ellipse_faces, _canonicalize_offset_revolved_hyperbola_faces, _canonicalize_offset_revolved_parabola_faces
from kenforma.export._step.offset_quadric import _canonicalize_boolean_difference_faces, _canonicalize_boolean_intersection_faces, _canonicalize_boolean_union_faces, _canonicalize_offset_ellipsoid_faces, _canonicalize_offset_elliptic_cone_faces, _canonicalize_offset_elliptic_cylinder_faces, _canonicalize_offset_elliptic_paraboloid_faces, _canonicalize_offset_hyperbolic_cone_faces, _canonicalize_offset_hyperbolic_cylinder_faces, _canonicalize_offset_hyperbolic_paraboloid_faces, _canonicalize_offset_hyperboloid_faces, _canonicalize_offset_nested_offset_faces, _canonicalize_offset_nested_offset_other_faces, _canonicalize_offset_other_faces, _canonicalize_offset_parabolic_cone_faces, _canonicalize_offset_parabolic_cylinder_faces, _canonicalize_offset_paraboloid_faces
from kenforma.export._step.offset_spline import _canonicalize_offset_bezier_surface_faces, _canonicalize_offset_bspline_surface_faces, _canonicalize_offset_canal_faces, _canonicalize_offset_extruded_bezier_faces, _canonicalize_offset_extruded_bspline_faces, _canonicalize_offset_loft_faces, _canonicalize_offset_pipe_faces, _canonicalize_offset_revolved_bezier_faces, _canonicalize_offset_revolved_bspline_faces
from kenforma.export._step.pmi import _encode_g1_on_tangent_edges
from kenforma.export._step.sweep import _frustum_chain, _make_pipe_shell, _pipe_shell, _sharp_polyline_legs
from kenforma.export._step import step_attr
from kenforma.part._derived_sketch import PROFILE_SKETCH_KINDS

if TYPE_CHECKING:
    from kenforma.part import Part


def style_spline_step_export_refusal(name: str) -> str:
    """Exact STEP refusal for a style spline. OCC B-spline export is later."""
    return f"Style spline {name} can't be exported to STEP yet."


def refuse_style_spline_step_export_on_part(part) -> None:
    """Raise at the STEP write only — evaluate() still builds the solid."""
    for feature in getattr(part, '_features', ()) or ():
        if getattr(feature, 'kind', None) != 'sketch':
            continue
        sk = (getattr(feature, 'params', None) or {}).get('sketch')
        if sk is None:
            continue
        for spline in (getattr(sk, '_style_splines', None) or {}).values():
            raise FeatureBuildError(
                style_spline_step_export_refusal(spline.name)
            )


def countersink_cone_or_refuse(params, *, name: str = 'countersink'):
    """``(r_large, r_small, depth, angle_deg)`` or ``FeatureBuildError``.

    Reads the #656 viewport stamps. A missing or degenerate cone is a
    refuse, not the large-end cylinder that used to stand in. Pure
    Python — no OCC — so the refuse path is testable without the kernel.
    """
    from kenforma.hole import countersink_export_cone

    try:
        return countersink_export_cone(params)
    except ValueError as exc:
        raise FeatureBuildError(f"'{name}': {exc}") from exc


def _chain_lines_into_open_path(lines) -> 'list | None':
    """Chain SketchLine entities into an open path.

    Two degree-1 endpoints, every other vertex degree 2, one component.
    A single line is the two-point path. A closed loop (every vertex
    degree 2) is not a guide — that is a loft section.
    """
    if not lines:
        return None
    if len(lines) == 1:
        try:
            return [lines[0].start, lines[0].end]
        except AttributeError:
            return None

    adjacency: dict[int, list[tuple[object, object]]] = {}
    points_by_id: dict[int, object] = {}
    for ln in lines:
        try:
            a, b = ln.start, ln.end
        except AttributeError:
            return None
        adjacency.setdefault(id(a), []).append((ln, b))
        adjacency.setdefault(id(b), []).append((ln, a))
        points_by_id[id(a)] = a
        points_by_id[id(b)] = b

    ends = [pid for pid, neigh in adjacency.items() if len(neigh) == 1]
    if len(ends) != 2:
        return None
    if any(len(neigh) > 2 for neigh in adjacency.values()):
        return None

    start_id = ends[0]
    current_point = points_by_id[start_id]
    current_line, next_point = adjacency[start_id][0]
    ordered = [current_point]
    visited = {id(current_line)}
    current_point = next_point

    while True:
        ordered.append(current_point)
        neighbors = adjacency[id(current_point)]
        nxt = None
        nxt_pt = None
        for ln, other in neighbors:
            if id(ln) in visited:
                continue
            nxt = ln
            nxt_pt = other
            break
        if nxt is None:
            return ordered if len(visited) == len(lines) else None
        visited.add(id(nxt))
        current_line = nxt
        current_point = nxt_pt
        if len(visited) > len(lines):
            return None


def _chain_lines_by_xy(lines, *, tol_m=1e-9):
    """Open chain of sketch lines by XY within ``tol_m`` metres.

    A closed loop (every vertex degree 2) is ``None``. Distinct
    endpoints that sit on the same coordinate still join.
    """
    if not lines:
        return None
    edges = []
    for ln in lines:
        try:
            p0 = (float(ln.start.x), float(ln.start.y), 0.0)
            p1 = (float(ln.end.x), float(ln.end.y), 0.0)
        except AttributeError:
            return None
        edges.append((p0, p1, ln))
    chained = _chain_mixed_open_edges(edges, tol=tol_m)
    if chained is None:
        return None
    return [edge[0] for edge in chained] + [chained[-1][1]]


def _chain_mixed_open_edges(edges, *, tol=1e-4):
    """Order ``(p0, p1, payload)`` edges into one open chain.

    Endpoints match in millimetres within ``tol``. Two degree-1
    ends, every other vertex degree 2, one component. Returns
    oriented ``(p0, p1, payload)`` tuples (``p1`` of one is ``p0``
    of the next), or ``None``. Used by a sweep spine that mixes
    straight legs with circular elbows — the rectangular
    expansion-loop path.
    """
    if not edges:
        return None

    def _key(pt):
        return (round(float(pt[0]) / tol) * tol,
                round(float(pt[1]) / tol) * tol,
                round(float(pt[2]) / tol) * tol)

    adjacency = {}
    for idx, (p0, p1, payload) in enumerate(edges):
        k0, k1 = _key(p0), _key(p1)
        if k0 == k1:
            return None
        adjacency.setdefault(k0, []).append((idx, 0, k1, p0, p1, payload))
        adjacency.setdefault(k1, []).append((idx, 1, k0, p1, p0, payload))

    ends = [k for k, neigh in adjacency.items() if len(neigh) == 1]
    if len(ends) != 2:
        return None
    if any(len(neigh) > 2 for neigh in adjacency.values()):
        return None

    # Deterministic start so Loop.bottom / Loop.top do not
    # flip when the same open path is listed in another order.
    start = min(ends)
    idx, _end, _other, p0, p1, payload = adjacency[start][0]
    ordered = [(p0, p1, payload)]
    visited = {idx}
    current = _key(p1)

    while True:
        nxt = None
        for cand in adjacency[current]:
            if cand[0] in visited:
                continue
            nxt = cand
            break
        if nxt is None:
            return ordered if len(visited) == len(edges) else None
        idx, _end, _other, p0, p1, payload = nxt
        ordered.append((p0, p1, payload))
        visited.add(idx)
        current = _key(p1)
        if len(visited) > len(edges):
            return None


# ── Feature evaluator ─────────────────────────────────────────────────────────

#: Cone pcurve samples. Each sample's parameter is the segment's own
#: ``t``, not OCC's default parameterisation. Seventeen samples clear
#: the pcurve gate by about 5%; this count is 33.
CONE_PCURVE_SAMPLES = 33


def _chart_uv_mm(surface, radius_m, half_angle, s_m, z_m):
    """``(u, v)`` on the OCC cylinder or cone. ``v`` is millimetres."""
    import math
    if surface == 'cone':
        radial = float(radius_m) + float(z_m) * math.tan(float(half_angle))
        return (float(s_m) / radial,
                (float(z_m) * 1000.0) / math.cos(float(half_angle)))
    return float(s_m) / float(radius_m), float(z_m) * 1000.0


def _interpolate_pcurve(surface, radius_m, half_angle, s0, z0, s1, z1):
    """``Geom2d`` curve through 33 chart samples at the segment parameter.

    Parameters go to the constructor. ``Load(parameters)`` is not an
    overload on pythonocc 7.9 or 8.0.1. Tangents are not passed; if
    they ever are, ``Load`` must use ``Scale=False``.
    """
    from OCC.Core.Geom2dAPI import Geom2dAPI_Interpolate
    from OCC.Core.TColStd import TColStd_HArray1OfReal
    from OCC.Core.TColgp import TColgp_HArray1OfPnt2d
    from OCC.Core.gp import gp_Pnt2d

    count = CONE_PCURVE_SAMPLES
    points = TColgp_HArray1OfPnt2d(1, count)
    parameters = TColStd_HArray1OfReal(1, count)
    for index in range(count):
        t = index / (count - 1)
        s = s0 + t * (s1 - s0)
        z = z0 + t * (z1 - z0)
        u, v = _chart_uv_mm(surface, radius_m, half_angle, s, z)
        points.SetValue(index + 1, gp_Pnt2d(u, v))
        parameters.SetValue(index + 1, t)
    interp = Geom2dAPI_Interpolate(points, parameters, False, 1e-9)
    interp.Perform()
    return interp.Curve()


def _occ_surface_d0(surface, u, v):
    """Point on ``surface`` at ``(u, v)``. pythonocc may return it."""
    from OCC.Core.gp import gp_Pnt
    try:
        point = surface.D0(u, v)
        if point is not None and hasattr(point, 'X'):
            return point
    except TypeError:
        pass
    point = gp_Pnt()
    surface.D0(u, v, point)
    return point


def cone_pcurve_chart_error_mm(radius_m, half_angle, s0, z0, s1, z1, *,
                               axis=(0.0, 0.0, 1.0),
                               origin=(0.0, 0.0, 0.0),
                               samples=65) -> float:
    """``max |S(c2(t)) − chart(t)|`` in millimetres.

    This is the pcurve, evaluated through the cone. It is not the
    3D curve ``BuildCurves3d`` writes onto the edge.
    """
    import math

    from OCC.Core.Geom import Geom_ConicalSurface
    from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pnt

    from kenforma.geometry.datum_plane import angle0_basis
    from kenforma.geometry.wrap_sketch import chart_point

    u0, _v0, a = angle0_basis(axis)
    ax3 = gp_Ax3(gp_Pnt(*(c * 1000.0 for c in origin)), gp_Dir(*a), gp_Dir(*u0))
    surface = Geom_ConicalSurface(ax3, float(half_angle), float(radius_m) * 1000.0)
    curve = _interpolate_pcurve('cone', radius_m, half_angle, s0, z0, s1, z1)
    worst = 0.0
    steps = max(int(samples), 2)
    for index in range(steps):
        t = index / (steps - 1)
        uv = curve.Value(t)
        point = _occ_surface_d0(surface, uv.X(), uv.Y())
        s = s0 + t * (s1 - s0)
        z = z0 + t * (z1 - z0)
        chart = chart_point(
            surface='cone', radius=radius_m, half_angle=half_angle,
            axis=a, origin=origin, s=s, z=z)
        worst = max(worst, math.dist(
            (point.X(), point.Y(), point.Z()),
            (chart[0] * 1000.0, chart[1] * 1000.0, chart[2] * 1000.0)))
    return worst


def _points_coplanar(points, tol: float = 1e-9) -> bool:
    """True when every point lies within ``tol`` metres of one plane."""
    import math

    if len(points) < 4:
        return True
    origin = points[0]

    def sub(a, b):
        return (a[0] - b[0], a[1] - b[1], a[2] - b[2])

    normal = None
    for index in range(1, len(points) - 1):
        left = sub(points[index], origin)
        right = sub(points[index + 1], origin)
        cross = (
            left[1] * right[2] - left[2] * right[1],
            left[2] * right[0] - left[0] * right[2],
            left[0] * right[1] - left[1] * right[0],
        )
        length = math.sqrt(sum(component * component for component in cross))
        if length > 1e-12:
            normal = tuple(component / length for component in cross)
            break
    if normal is None:
        return True
    for point in points:
        delta = sub(point, origin)
        if abs(sum(axis * component for axis, component in zip(normal, delta))) > tol:
            return False
    return True


_MULTIBODY_UNION_NEEDS_ONE = (
    "'{name}': {kind} needs one solid; the body is a "
    "multi-body union (merge=False). Use merge=True."
)
_MULTIBODY_BODY_OP_NEEDS_ONE = (
    "'{name}': {kind} needs one solid; the body is a "
    "multi-body {source}."
)



def _consumed_edge_sentence(name, ident) -> str:
    """A selected edge that is no longer an edge on the solid."""
    return (
        f"'{name}': {ident!r} is not an edge on the solid now. "
        f"Fillet a different edge, or apply this fillet before any "
        f"other fillet or chamfer on the same edge."
    )


class FeatureEvaluator(ImportedBoolean, BooleanConfirm, LoftRailGap):
    """
    Walks the Part feature tree and builds OCC B-rep shapes.

    Strategy
    --------
    Maintains a single accumulator `_current_solid` that is mutated by
    each feature in order. This mirrors the SDF emitter's pattern of
    threading a `current_var` through the feature list:

        for each feature:
            extrude       → fuse new prism into current_solid
            revolve       → fuse new revolve into current_solid
            loft          → fuse ThruSections solid into current_solid
            boundary      → fuse boundary-boss solid into current_solid
            shell         → hollow current_solid (inward offset; openings
                            remove named faces so the cavity opens)
            draft         → tilt named faces about the pull / neutral
                            plane (BRepOffsetAPI_DraftAngle)
            cut_extrude   → cut prism out of current_solid
                            (hole_role='countersink' → MakeCone from
                            the #656 viewport stamps, not the large-end
                            cylinder; incomplete stamps refuse)
            cut_revolve   → cut revolve out of current_solid
                            (registered as kind='revolve' with hollow=True)
            cut_loft      → cut loft out of current_solid
                            (registered as kind='loft' with hollow=True)

    Sketches are not features in their own right — they're consumed by
    the next non-sketch feature that references them by name. The
    sketch's plane (XY / XZ / YZ + plane_offset) determines how 2D
    sketch coordinates map to 3D world coordinates.

    Plane → world mapping
    ─────────────────────
        XY plane @ offset: (x, y) → (x, y, offset)
        XZ plane @ offset: (x, y) → (x, offset, y)   (sketch-Y → world-Z)
        YZ plane @ offset: (x, y) → (offset, x, y)   (sketch-X → world-Y)

    These match the conventions used by gl_viewport.py's emitter, so
    SDF preview and STEP export agree on geometry.

    Sketch → Wire support
    ─────────────────────
        polyline (closed)  → polygon wire from `points_si`
        circle             → circular edge from center + radius
        line/arc           → not yet supported (warning)
        ellipse            → not yet supported (warning)
        curve              → not yet supported (warning)

    Limitations (Round 1)
    ─────────────────────
    - ``union`` / ``difference`` / ``intersection`` run on the
      cached seed solids of their named operands (two or more for
      union and Difference; exactly two for Intersection) and the
      result replaces the accumulator. A Difference may name an
      imported (S1) body: the Cut uses the stored import shape
      and the export is the subtracted solid, not the pre-boolean
      import.
      Union or Intersection of an import, a cut used as a body,
      a missing seed, an empty result, and ``smooth_union``
      raise rather than writing a stub. ``merge=False`` keeps
      the operand solids in a compound (no Fuse; overlap is
      not removed). A later single-solid feature on that
      compound raises rather than fusing it. The first
      feature in the tree must still be additive so those
      seeds exist.
    - cut_extrude depth pierces along the sketch plane normal; the
      "through-cut" 1.4× over-piercing the SDF emitter does is not
      replicated — exact `depth_si` is used. Caller must size depth
      to actually pierce the material if a through-cut is desired.
    - Mirror reflects a cached seed (or a flattened pattern of one)
      through a principal XY/XZ/YZ plane, including an offset of
      that plane. A face used as a plane, or a seed that builds no
      shape, raises rather than exporting a part without the feature.
    - Loft builds a solid through two or more closed section wires
      (polyline, circle, ellipse, or closed line loop). Offset /
      non-coaxial centres are the same ThruSections path — an
      eccentric reducer is two circles, not a new maker. Optional
      named guide sketches are attached only when this OCC wrap
      exposes a ThruSections guide method; otherwise a loft with
      ``guides=`` raises rather than exporting an unguided solid.
      A ring, a single section, an empty guide, and a missing
      sketch raise rather than exporting a part without the loft.
    - Shell hollows the current solid with a uniform inward offset.
      Named faces in ``params['openings']`` are the closing faces
      OCC removes so the cavity opens; an empty list is a closed
      hollow solid (offset + cut). A closed offset that comes back
      as a shell is promoted with ``ShapeFix_Solid.SolidFromShell``;
      an open shell raises rather than being wrapped.
    """

    def __init__(
        self,
        part: 'Part',
        *,
        posed: bool = True,
        track_history: bool = False,
        should_cancel=None,
        subdag_cache=None,
        batch_cuts: bool = True,
        boolean_healing: bool = True,
        tess_cache=None,
        persistent_cache=None,
    ):
        self._part = part
        self._posed = posed
        self._track_history = bool(track_history)
        self._should_cancel = should_cancel
        self._batch_cuts = bool(batch_cuts)
        self._boolean_healing = bool(boolean_healing)
        self._boolean_healing_events: list[dict] = []
        self._last_boolean_healing_count = 0
        self._last_batched_cut_count = 0
        self._last_persistent_cache_hit = False
        self._last_tess_result = None
        if tess_cache is True:
            from kenforma.geometry.incremental_tess_cache import IncrementalTessCache
            self._tess_cache = IncrementalTessCache()
        elif tess_cache not in (None, False):
            self._tess_cache = tess_cache
        else:
            self._tess_cache = None
        if isinstance(persistent_cache, (str, Path)):
            from kenforma.geometry.persistent_brep_cache import PersistentBRepDiskCache
            self._persistent_cache = PersistentBRepDiskCache(persistent_cache)
        elif persistent_cache not in (None, False):
            self._persistent_cache = persistent_cache
        else:
            self._persistent_cache = None
        if subdag_cache is True:
            from kenforma.geometry.subdag_cache import default_subdag_cache
            self._subdag_cache = default_subdag_cache()
        elif subdag_cache not in (None, False):
            self._subdag_cache = subdag_cache
        else:
            self._subdag_cache = None
        self._last_subdag_resume_index = -1
        self._lineage = None
        self._active_node = None
        self._warnings: list[str] = []
        self._sketches_by_name: dict = {}        # name → (Sketch, plane_obj)
        self._path_by_name: dict = {}            # helix / polyline_path name → node
        self._last_orientation_samples = ()
        # S1: imported bodies stay off the Fuse / Common
        # accumulator and are compounded in at the end. A
        # public boolean that names an import Cuts / Fuses /
        # Commons that stored shape and drops it from the list
        # so the pre-boolean body is not compounded onto the
        # result. A fillet, chamfer, cut, shell, draft,
        # cut_revolve, or cut_sweep of a named imported face
        # still edits the imported shape in place (not this
        # accumulator).
        self._imported_shapes: list = []
        # index → boolean feature name that consumed that slot
        self._imported_consumed_by: dict = {}
        # index → union / difference / intersection
        self._imported_consumed_kind: dict = {}
        # Continuity that actually built, keyed by loft name. Never
        # written back onto ``node.params`` (a C0 recovery must not
        # rewrite the author's C1 request).
        self._loft_built_continuity: dict = {}
        # Set by a merge=False union; cleared by every later feature.
        # O(1) per feature so the evaluate walk stays O(n).
        self._multibody_union = False
        # Kind that left more than one body: 'union' or a B15 op.
        self._multibody_source = None
        # Named solids for B15 body ops. Reset each evaluate().
        self._body_shapes: dict = {}
        # Creating-feature solids for lip_groove IsSame / IsPartner.
        self._body_history = {}
        self._part_has_lip_groove = None
        self._part_has_body_op = None

    @property
    def lineage(self):
        """Return a read-only :class:`FaceLineageMap` when ``track_history=True``."""
        if self._lineage is None:
            return None
        return self._lineage.snapshot()

    @property
    def boolean_healing_events(self) -> tuple[dict, ...]:
        """Return progressive boolean healing telemetry recorded in the last evaluate()."""
        return tuple(self._boolean_healing_events)

    def evaluate(self, *, stop_after=None, use_cache=True, should_cancel=None):
        """
        Walk the feature tree and return (compound, [solids]).

        ``kenforma.geometry.brep_cache`` may wrap this method for the
        process. Do not mesh or boolean the returned compound in
        place; that module owns the cache contract.

        The compound contains the final solid (post-booleans). The
        list is provided for callers that want to enumerate per-feature
        bodies, but in Round 1 it always contains a single fused solid.

        ``stop_after`` is a feature name: walk through that node and
        return, without treating later features as part of this
        result. Rib pre-write validation uses it so only the new rib
        is refused.

        ``use_cache=False`` skips the on-disk whole-part entry and
        feature checkpoints (load and store). A part with
        ``lip_groove`` always walks cold so A and B are identified
        by IsSame / IsPartner of the creating solids. A part with
        any body op (``move_body``, ``delete_body``, ``split``,
        ``intersect``, ``derived``) also walks cold, and does not
        seed or resume a frozen prefix, so ``_body_shapes`` is
        rebuilt by apply rather than left empty.
        """
        # A second evaluate() on this object must not return a shape
        # cached for a position the tree no longer means. Callers
        # build a fresh evaluator today; the reset makes reuse match
        # a new one. The cache key itself is unchanged.
        self._seed_shapes = {}
        self._imported_shapes = []
        self._imported_consumed_by = {}
        self._imported_consumed_kind = {}
        self._loft_built_continuity = {}
        self._sketches_by_name = {}
        self._loft_wire_sample_cache = {}
        self._fuse_tool_overlap = None
        self._multibody_union = False
        self._multibody_source = None
        self._body_shapes = {}
        self._surface_bodies = {}
        self._body_history = {}
        self._part_has_lip_groove = None
        self._part_has_body_op = None
        self._last_subdag_resume_index = -1
        self._last_batched_cut_count = 0
        self._boolean_healing_events = []
        self._last_boolean_healing_count = 0
        self._last_persistent_cache_hit = False
        cancel_cb = should_cancel if should_cancel is not None else self._should_cancel
        if cancel_cb is not None and cancel_cb():
            raise RebuildCancelledError('Part rebuild cancelled before start.')
        if cancel_cb is not None:
            use_cache = False
        if self._track_history:
            from kenforma.export._step.history import FaceLineageTracker
            self._lineage = FaceLineageTracker()
        else:
            self._lineage = None
        if not step_attr('_occ_available', _occ_available)():
            raise ExportUnavailableError(
                "pythonocc-core is required for STEP export.\n"
                "Install with: conda install -c conda-forge pythonocc-core"
            )

        from kenforma.geometry.disk_cache import (
            checkpoints_enabled,
            drop_pending_checkpoints,
            flush_pending_checkpoints,
            load_evaluated,
            load_latest_checkpoint,
            store_checkpoint,
            store_evaluated,
        )
        from kenforma.geometry.fastening import part_has_lip_groove
        from kenforma.part._derived_sketch import sync_derived_sketches
        from kenforma.part.multibody import part_has_body_op

        # Live link: re-copy before cache lookup so a dangling
        # derived_from cannot return a stale solid, and a source
        # edit is the profile that is hashed and built.
        sync_derived_sketches(self._part)
        if (part_has_lip_groove(self) or part_has_body_op(self)
                or self._track_history):
            use_cache = False
        if use_cache:
            if checkpoints_enabled():
                flush_pending_checkpoints()
            else:
                drop_pending_checkpoints()
            if stop_after is None and self._subdag_cache is None:
                cached = load_evaluated(self)
                if cached is not None:
                    return cached
        else:
            drop_pending_checkpoints()

        from OCC.Core.BRep import BRep_Builder
        from OCC.Core.TopoDS import TopoDS_Compound

        from kenforma.part.active import (
            active_feature_nodes, skipped_dependents,
        )
        from kenforma.part.feature_names import occurrence_of

        # Sketch lookup stays over the whole tree. The viewport
        # compiler's sketch_map does the same: resolving a name is
        # not emitting a solid. The apply loop below is the rebuild.
        self._path_by_name = {}
        for f in self._part._features:
            if f.kind in PROFILE_SKETCH_KINDS:
                sk = f.params.get('sketch')
                plane_obj = f.params.get('plane_obj')
                if sk is not None:
                    self._sketches_by_name[sk.name] = (sk, plane_obj)
                # Also index by the FeatureNode name in case feature.params
                # references the feature name rather than the sketch name
                self._sketches_by_name[f.name] = (sk, plane_obj)
            elif f.kind in ('helix', 'polyline_path', 'sketch_3d'):
                self._path_by_name[f.name] = f

        # Hash once per evaluate, and only when checkpoints can run.
        # A GeometryHashError (NaN radius, a 3-tuple _points_si, a
        # callable curve) must not replace the apply-loop refusal —
        # skip the checkpoint and let evaluate raise FeatureBuildError.
        prefix_hashes = None
        stop_index = None
        if stop_after is not None:
            for node in self._part._features:
                if getattr(node, 'name', None) == stop_after:
                    stop_index = occurrence_of(self._part, node)
                    break
            if stop_index is None:
                raise FeatureBuildError(
                    f"stop_after {stop_after!r} does not name a feature."
                )
        # stop_after is a prefix walk. A later full-model checkpoint
        # must not resume past that node (Pad would otherwise include
        # Pocket). Probe only prefixes at or before stop_index. An
        # unknown name raises above so this walk never restores the
        # full-model checkpoint.
        subdag_active = bool(use_cache and self._subdag_cache is not None)
        persistent_active = bool(
            use_cache and stop_after is None and self._persistent_cache is not None
        )
        if use_cache and (checkpoints_enabled() or subdag_active or persistent_active):
            try:
                from kenforma.geometry.subdag_cache import compute_prefix_digests
                prefix_hashes = compute_prefix_digests(self._part)
            except Exception:
                prefix_hashes = None
        persistent_key = None
        if persistent_active and prefix_hashes is not None:
            persistent_key = self._persistent_cache_key(prefix_hashes)
            restored_persistent = self._load_persistent_brep(persistent_key)
            if restored_persistent is not None:
                self._last_persistent_cache_hit = True
                return restored_persistent

        # One list, the viewport's list. Suppression, the rollback
        # bar and an inactive source chain are decided in
        # active_feature_nodes, not here. Always append: the in-process
        # reuse wrapper records only this call's slice, and a reused
        # evaluator may already hold the same skip text. Emit the
        # current skip set first, then extend prefix apply warnings
        # so a resume cannot double or stale-copy skip lines.
        for node, why in skipped_dependents(self._part):
            self._warnings.append(
                f"Feature '{node.name}' (kind={node.kind}) skipped: {why}"
            )

        current_solid = None
        resume_after = -1
        freeze_through = None
        freeze_hook = getattr(self._part, '_freeze_through_index', None)
        if callable(freeze_hook):
            freeze_through = freeze_hook()
        if subdag_active and prefix_hashes is not None:
            subdag_hit = self._subdag_cache.find_longest_prefix(
                prefix_hashes, through_at_most=stop_index,
            )
            if subdag_hit is not None:
                hit_idx, ckpt = subdag_hit
                if stop_index is None or hit_idx <= stop_index:
                    resume_after = hit_idx
                    self._last_subdag_resume_index = hit_idx
                    current_solid = self._subdag_cache.restore_shape(ckpt)
                    self._warnings.extend(ckpt.warnings)
        if prefix_hashes is not None and resume_after < 0 and checkpoints_enabled():
            restored = load_latest_checkpoint(
                self, prefix_hashes=prefix_hashes,
                through_at_most=stop_index,
            )
            if restored is not None:
                resume_after, current_solid, prefix_warnings = restored
                if stop_index is not None and resume_after > stop_index:
                    # through_at_most should already cap the probe.
                    # Discard a later prefix rather than emit a
                    # full-model solid for an earlier stop_after.
                    resume_after = -1
                    current_solid = None
                else:
                    self._warnings.extend(prefix_warnings)
        # freeze_through and occurrence_of both count raw _features
        # positions (suppressed nodes keep their slots). Seed the
        # frozen prefix only when this walk includes the bar.
        # stop_after, rollback_to, and stop_before (the last solid
        # before a sketch, passed as stop_after) that fall before
        # the bar must rebuild from the start so later frozen
        # features are excluded. Storing a truncated prefix would
        # poison a later full evaluate.
        rollback_index = getattr(self._part, '_rollback_index', None)
        freeze_prefix_in_walk = (
            freeze_through is not None
            and (stop_index is None or stop_index >= freeze_through)
            and (rollback_index is None or rollback_index >= freeze_through)
        )
        copy_frozen = getattr(self._part, '_copy_frozen_solid', None)
        frozen_solid = (
            copy_frozen()
            if freeze_prefix_in_walk and callable(copy_frozen)
            else None
        )
        # Fail closed: a warned, refused, or ERROR-marked prefix
        # feature must not publish a reusable frozen solid, and a
        # truncated stop_after/rollback walk that fails at or before
        # the bar must still drop a stale frozen entry. Seed and
        # store stay behind freeze_prefix_in_walk; invalidation does
        # not. Equality at freeze_through is not enough if evaluate
        # continued after a prefix warning, or if a checkpoint
        # resume skipped the failed feature.
        prefix_failed = False
        if freeze_through is not None:
            broken_hook = getattr(self._part, '_broken_feature_before', None)
            if callable(broken_hook) and broken_hook(freeze_through) is not None:
                prefix_failed = True
                drop = getattr(self._part, '_invalidate_frozen_cache', None)
                if callable(drop):
                    drop()
                frozen_solid = None
        if (
            freeze_prefix_in_walk
            and frozen_solid is not None
            and not prefix_failed
            and getattr(self._part, '_frozen_geometry_ready', False)
            and resume_after < freeze_through
            and not part_has_body_op(self)
        ):
            current_solid = frozen_solid
            resume_after = freeze_through

        _SKIP_EVAL_KINDS = (
            'sketch', 'wrapped_section', 'helix', 'polyline_path',
            'sketch_3d',
            'reference_axis', 'reference_point', 'coordinate_system',
            'derived_sketch',
        )
        batch_cuts_ok = (
            self._batch_cuts
            and not self._track_history
            and self._subdag_cache is None
            and not (use_cache and checkpoints_enabled())
            and freeze_through is None
            and cancel_cb is None
        )
        if batch_cuts_ok:
            from kenforma.export._step.batch_cut import (
                execute_batch_cut,
                plan_cut_extrude_batches,
            )
            active_eval_nodes = [
                n for n in active_feature_nodes(self._part)
                if n.kind not in _SKIP_EVAL_KINDS
            ]
            node_groups = plan_cut_extrude_batches(
                active_eval_nodes,
                self._sketches_by_name,
                stop_after=stop_after,
            )
        else:
            node_groups = [[n] for n in active_feature_nodes(self._part)]

        stop_hit = False
        for group in node_groups:
            if (
                batch_cuts_ok
                and len(group) >= 2
                and current_solid is not None
                and not self._multibody_union
                and not self._imported_shapes
                and all(
                    (occurrence_of(self._part, n) is None)
                    or (occurrence_of(self._part, n) > resume_after)
                    for n in group
                )
            ):
                batched_solid, used_batch = execute_batch_cut(
                    self, current_solid, group,
                )
                if used_batch:
                    current_solid = batched_solid
                    self._last_batched_cut_count += len(group)
                    for n in group:
                        self._note_applied_feature(n)
                        if stop_after is not None and n.name == stop_after:
                            stop_hit = True
                            break
                    if stop_hit:
                        break
                    continue

            for node in group:
                if cancel_cb is not None and cancel_cb():
                    raise RebuildCancelledError(
                        f"Rebuild cancelled before feature '{node.name}' ({node.kind}).",
                        feature=node.name,
                    )
                if node.kind in _SKIP_EVAL_KINDS:
                    continue   # consumed lazily by referencing features

                index = occurrence_of(self._part, node)
                if index is not None and index <= resume_after:
                    # Replay the O(n) tracker for the restored prefix so
                    # a resume after merge=False still refuses follow-ons.
                    self._note_applied_feature(node)
                    if stop_after is not None and node.name == stop_after:
                        stop_hit = True
                        break
                    continue

                try:
                    # expected_attrs applies drafts that are already on
                    # the solid. The in-flight feature is not — a draft
                    # of Boss.lateral must still match the cylinder, not
                    # the cone Taper has not built yet.
                    self._part._building_feature = node.name
                    current_solid = self._apply_feature(node, current_solid)
                    store_frozen = getattr(self._part, '_store_frozen_solid', None)
                    if (
                        freeze_prefix_in_walk
                        and callable(store_frozen)
                        and not prefix_failed
                        and index is not None
                        and index == freeze_through
                        and current_solid is not None
                    ):
                        store_frozen(current_solid)
                except FeatureBuildError:
                    # Deliberately NOT swallowed. A feature raises this only
                    # when skipping it would produce a wrong solid rather
                    # than an incomplete one, so warning and continuing would
                    # hand the caller a part that looks finished and is not.
                    # See the class docstring and K1's question 2.
                    if (
                        index is not None
                        and freeze_through is not None
                        and index <= freeze_through
                    ):
                        drop = getattr(
                            self._part, '_invalidate_frozen_cache', None)
                        if callable(drop):
                            drop()
                    raise
                except Exception as e:
                    # Deliberately broad: OCC/PythonOCC raises a wide variety
                    # of exception types (Standard_DomainError, Standard_Failure,
                    # RuntimeError, etc.) that aren't all importable from a
                    # consistent location. Per-feature failure is the correct
                    # granularity — surface it as a warning and continue with
                    # the next feature rather than aborting the whole export.
                    if (
                        index is not None
                        and freeze_through is not None
                        and index <= freeze_through
                    ):
                        prefix_failed = True
                        drop = getattr(
                            self._part, '_invalidate_frozen_cache', None)
                        if callable(drop):
                            drop()
                    self._warnings.append(
                        f"Feature '{node.name}' (kind={node.kind}): {e}"
                    )
                finally:
                    self._part._building_feature = None
                if (
                    subdag_active
                    and index is not None
                    and prefix_hashes is not None
                    and not prefix_failed
                    and current_solid is not None
                    and not self._imported_shapes
                    and not self._surface_bodies
                    and index < len(prefix_hashes)
                ):
                    self._subdag_cache.store(
                        prefix_hashes[index],
                        current_solid,
                        feature_index=index,
                        feature_name=node.name,
                        warnings=tuple(self._warnings),
                    )
                if (
                    use_cache
                    and index is not None
                    and prefix_hashes is not None
                    and not prefix_failed
                    and checkpoints_enabled()
                ):
                    store_checkpoint(
                        self, current_solid, through=index,
                        prefix_hashes=prefix_hashes,
                    )
                if stop_after is not None and node.name == stop_after:
                    stop_hit = True
                    break
            if stop_hit:
                break

        from kenforma.export._step.surfaces import attach_surface_bodies
        current_solid = attach_surface_bodies(self, current_solid)
        current_solid = self._attach_imported_bodies(current_solid)

        builder = BRep_Builder()
        compound = TopoDS_Compound()
        builder.MakeCompound(compound)

        shapes = []
        if current_solid is not None:
            # HLR classifies an edge as smooth only when the B-rep
            # says the meeting faces are at least G1. MakeCone /
            # MakeCylinder junctions (pipe_reducer) and fillet rails
            # are geometrically tangent but OCC leaves them C0 unless
            # asked. Encode here so every consumer — STEP, drawings
            # HLR, a binder that reads the same compound — sees it.
            # Per-face labels and geometric tolerances are STEP 4e.
            _encode_g1_on_tangent_edges(current_solid)
            # Pose is applied here once. This module does not call
            # part.bbox_si() (now posed); part-local boxes stay on
            # _unposed_bbox_si / the feature walk.
            current_solid = self._apply_part_pose(current_solid)
            builder.Add(compound, current_solid)
            shapes.append(current_solid)

        if stop_after is None and use_cache and not prefix_failed and self._subdag_cache is None:
            store_evaluated(self, compound, shapes)
        if (
            persistent_key is not None
            and current_solid is not None
            and not prefix_failed
        ):
            self._store_persistent_brep(persistent_key, current_solid)
        return compound, shapes

    def _persistent_cache_key(self, prefix_hashes) -> str:
        """Compute canonical SHA-256 key for ``PersistentBRepDiskCache``."""
        from kenforma.geometry.persistent_brep_cache import compute_cache_key
        return compute_cache_key(
            'evaluator_brep_v1',
            {
                'part': getattr(self._part, 'name', ''),
                'posed': bool(self._posed),
                'prefixes': list(prefix_hashes),
            },
        )

    def _load_persistent_brep(self, key: str):
        """Restore a cached solid from ``PersistentBRepDiskCache`` if present."""
        import os
        import tempfile

        try:
            hit = self._persistent_cache.get_bytes(key)
            if hit is None:
                return None
            payload, meta = hit
            from OCC.Core.BRep import BRep_Builder
            from OCC.Core.TopoDS import TopoDS_Compound, TopoDS_Shape
            from kenforma.geometry.disk_cache import _bintools

            fd, tmp_path = tempfile.mkstemp(prefix='.kf_pbrep_', suffix='.brep')
            try:
                with os.fdopen(fd, 'wb') as f:
                    f.write(payload)
                shape = TopoDS_Shape()
                if not _bintools().Read(shape, tmp_path):
                    return None
            finally:
                if os.path.exists(tmp_path):
                    os.unlink(tmp_path)
            builder = BRep_Builder()
            compound = TopoDS_Compound()
            builder.MakeCompound(compound)
            builder.Add(compound, shape)
            for w in meta.get('warnings', ()):
                self._warnings.append(str(w))
            return compound, [shape]
        except Exception:
            return None

    def _store_persistent_brep(self, key: str, solid) -> None:
        """Persist a built OCC solid into ``PersistentBRepDiskCache``."""
        import os
        import tempfile

        try:
            from kenforma.geometry.disk_cache import _bintools

            fd, tmp_path = tempfile.mkstemp(prefix='.kf_pbrep_', suffix='.brep')
            os.close(fd)
            try:
                tools = _bintools()
                try:
                    from OCC.Core.BinTools import BinTools_FormatVersion_CURRENT
                    ok = tools.Write(
                        solid, tmp_path, False, False,
                        BinTools_FormatVersion_CURRENT,
                    )
                except TypeError:
                    ok = tools.Write(solid, tmp_path)
                if not ok:
                    return
                with open(tmp_path, 'rb') as f:
                    payload = f.read()
            finally:
                if os.path.exists(tmp_path):
                    os.unlink(tmp_path)
            self._persistent_cache.put_bytes(
                key,
                payload,
                metadata={
                    'part': getattr(self._part, 'name', ''),
                    'warnings': list(self._warnings),
                },
            )
        except Exception:
            return

    def tessellate_solid_incremental(
        self,
        solid,
        *,
        linear_deflection_mm: float = 0.1,
        angular_deflection_rad: float = 0.2,
    ):
        """Tessellate *solid* per-face through :class:`IncrementalTessCache`.

        Unchanged faces reuse cached triangle buffers by content hash; only
        modified or added faces run OCC ``BRepMesh_IncrementalMesh``.
        """
        import numpy as np
        from OCC.Core.Bnd import Bnd_Box
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.BRepBndLib import brepbndlib
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.BRepMesh import BRepMesh_IncrementalMesh
        from OCC.Core.GProp import GProp_GProps
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopLoc import TopLoc_Location
        from OCC.Core.TopoDS import topods

        from kenforma.geometry.incremental_tess_cache import (
            FaceMeshBuffer,
            FaceTessSpec,
            IncrementalTessCache,
        )

        if self._tess_cache is None:
            self._tess_cache = IncrementalTessCache()

        specs = []
        faces_by_id = {}
        exp = TopExp_Explorer(solid, TopAbs_FACE)
        idx = 0
        while exp.More():
            face = topods.Face(exp.Current())
            surf = BRepAdaptor_Surface(face)
            stype = str(surf.GetType())
            sp = GProp_GProps()
            brepgprop.SurfaceProperties(face, sp)
            area = round(float(sp.Mass()), 5)
            com = sp.CentreOfMass()
            bb = Bnd_Box()
            brepbndlib.AddOptimal(face, bb, False, False)
            x0, y0, z0, x1, y1, z1 = bb.Get()
            fid = f'face_{idx}'
            faces_by_id[fid] = face
            specs.append(
                FaceTessSpec(
                    face_id=fid,
                    surface_type=stype,
                    geometry_signature={
                        'area': area,
                        'com': [round(float(com.X()), 4), round(float(com.Y()), 4), round(float(com.Z()), 4)],
                        'bbox': [round(float(v), 4) for v in (x0, y0, z0, x1, y1, z1)],
                    },
                    linear_deflection_mm=linear_deflection_mm,
                    angular_deflection_rad=angular_deflection_rad,
                )
            )
            idx += 1
            exp.Next()

        def _tessellate_face(spec: FaceTessSpec, content_hash: str) -> FaceMeshBuffer:
            face = faces_by_id[spec.face_id]
            BRepMesh_IncrementalMesh(
                face,
                spec.linear_deflection_mm,
                False,
                spec.angular_deflection_rad,
                False,
            )
            loc = TopLoc_Location()
            tri = BRep_Tool.Triangulation(face, loc)
            if tri is None or tri.NbNodes() == 0 or tri.NbTriangles() == 0:
                empty_v = np.zeros((0, 3), dtype=np.float32)
                empty_i = np.zeros((0, 3), dtype=np.uint32)
                return FaceMeshBuffer(spec.face_id, content_hash, empty_v, empty_i, empty_v)
            trsf = loc.Transformation()
            n_nodes = tri.NbNodes()
            verts = np.empty((n_nodes, 3), dtype=np.float32)
            for i in range(1, n_nodes + 1):
                p = tri.Node(i).Transformed(trsf)
                verts[i - 1] = (p.X(), p.Y(), p.Z())
            n_tris = tri.NbTriangles()
            indices = np.empty((n_tris, 3), dtype=np.uint32)
            for i in range(1, n_tris + 1):
                n1, n2, n3 = tri.Triangle(i).Get()
                indices[i - 1] = (n1 - 1, n2 - 1, n3 - 1)
            norms = np.zeros_like(verts)
            v0 = verts[indices[:, 0]]
            v1 = verts[indices[:, 1]]
            v2 = verts[indices[:, 2]]
            fn = np.cross(v1 - v0, v2 - v0)
            np.add.at(norms, indices[:, 0], fn)
            np.add.at(norms, indices[:, 1], fn)
            np.add.at(norms, indices[:, 2], fn)
            lens = np.linalg.norm(norms, axis=1, keepdims=True)
            norms = np.divide(norms, np.maximum(lens, 1e-12), dtype=np.float32)
            return FaceMeshBuffer(spec.face_id, content_hash, verts, indices, norms)

        combined = self._tess_cache.rebuild_mesh(specs, _tessellate_face)
        self._last_tess_result = combined
        return combined

    def _apply_part_pose(self, solid):
        """Apply ``Part._pose`` in millimetres. Skip identity / unposed."""
        if solid is None or not getattr(self, '_posed', True):
            return solid
        import numpy as np
        pose = getattr(self._part, '_pose', None)
        if pose is None:
            return solid
        from kenforma.part import require_rigid_pose
        T = require_rigid_pose(pose)
        if np.array_equal(T, np.eye(4)):
            return solid
        from kenforma.geometry.located import locate_shape, gp_trsf_from_si_matrix

        # Deep copy: posed STEP labels, PMI and reimported vertices
        # must match the unposed twin. copy=False leaves a location,
        # writes ITEM_DEFINED_TRANSFORMATION, and drops face names.
        return locate_shape(solid, gp_trsf_from_si_matrix(T), copy=True)

    # ── Feature dispatch ─────────────────────────────────────────────────────

    def _apply_feature(self, node, current_solid):
        """Dispatch a feature node and return the updated current_solid.

        A merge=False union leaves a compound. Every later feature
        is refused here — one guard, not a hand list — so an
        additive extrude / revolve / sweep / loft cannot silently
        ``_fuse`` the bodies, and a cut or hollow cannot treat
        overlap as defined.
        """
        self._require_not_multibody_union(node)
        # Tick only when this node actually builds. A frozen-prefix
        # resume or a restored checkpoint skips _apply_feature, so
        # those counts stay at checkpoint-miss / unfrozen rebuilds.
        tick = getattr(self._part, '_tick_rebuild', None)
        if callable(tick):
            tick(node)
        prev_node = self._active_node
        self._active_node = node
        try:
            result = self._apply_feature_kind(node, current_solid)
        finally:
            self._active_node = prev_node
        if node.kind not in (
            'move_body', 'delete_body', 'split', 'intersect', 'derived',
        ):
            from kenforma.geometry.multibody import sync_body_map
            sync_body_map(self, node, result)
        self._note_applied_feature(node)
        from kenforma.geometry.fastening import track_creating_solids
        track_creating_solids(self, node, current_solid, result)
        return result

    def _note_applied_feature(self, node) -> None:
        """Record whether the accumulator is a multi-body compound.

        One assignment per feature (O(n) for the walk). Every kind
        resets the flag; ``union`` with ``merge is False`` and a
        B15 body op that leaves more than one named solid set it.
        Sketches never call this — the evaluate loop skips them.
        """
        params = node.params or {}
        from kenforma.part.multibody import BODY_OP_KINDS
        if node.kind == 'union' and params.get('merge') is False:
            self._multibody_union = True
            self._multibody_source = 'union'
            return
        if node.kind in BODY_OP_KINDS:
            n = len(getattr(self, '_body_shapes', {}) or {})
            self._multibody_union = n > 1
            self._multibody_source = node.kind if n > 1 else None
            return
        self._multibody_union = False
        self._multibody_source = None

    def _require_not_multibody_union(self, node) -> None:
        """Refuse any follow-on feature after a multi-body accumulator."""
        if not self._multibody_union:
            return
        from kenforma.part.multibody import BODY_OP_KINDS
        if node.kind in BODY_OP_KINDS:
            return
        source = getattr(self, '_multibody_source', None) or 'union'
        if source == 'union':
            raise FeatureBuildError(
                _MULTIBODY_UNION_NEEDS_ONE.format(
                    name=node.name, kind=node.kind)
            )
        raise FeatureBuildError(
            _MULTIBODY_BODY_OP_NEEDS_ONE.format(
                name=node.name, kind=node.kind, source=source)
        )

    def _apply_feature_kind(self, node, current_solid):
        """Dispatch a feature node and return the updated current_solid."""
        ft = node.kind
        params = node.params or {}

        from kenforma.features.registry import get_feature, resolve_hook
        plugin_spec = get_feature(ft)
        if plugin_spec is not None and plugin_spec.occ_eval:
            return resolve_hook(plugin_spec.occ_eval)(
                self, node, params, current_solid)

        # All solid feature kinds (extrude, cut_extrude, revolve, sweep,
        # loft, thread, fillet, chamfer, booleans, patterns, surfaces, ...)
        # are dispatched via ``@register_feature`` plugins in ``kenforma/features/``.

        # ── Kinds kenforma does not build ────────────────────────────────
        #
        # Decision 9's warn-and-write stub is revoked (2026-09-20).
        # ``union`` / ``difference`` / ``intersection`` are handled
        # above and build. ``smooth_union`` (and any later unbuilt
        # kind) reaches this branch and raises: a skipped boolean
        # would export a different solid than the one the author
        # asked for. The list is still ``UNBUILT_FEATURE_KINDS`` so
        # the naming side reads the same set this branch tests.
        from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
        # BOOLEAN_STEP_WARN_KINDS is empty: Decision 9 warn-and-write
        # is revoked. Remaining unbuilt kinds refuse.
        _ = BOOLEAN_STEP_WARN_KINDS
        if ft in UNBUILT_FEATURE_KINDS:
            raise FeatureBuildError(
                f"'{node.name}': kenforma does not build a {ft!r} feature "
                f"yet, so the exported solid would be missing it entirely. "
                f"This refuses rather than exporting a part without a "
                f"feature its author asked for. Remove '{node.name}', or "
                f"build the shape another way, until {ft!r} is "
                f"implemented."
            )

        self._warnings.append(f"Unknown feature kind '{ft}' — skipped.")
        return current_solid

    def _apply_import_step(self, node, current_solid):
        """Load the foreign body; do not fuse it into the native solid.

        Subsequent native cuts on a mixed part operate on
        ``current_solid`` only. A fillet, chamfer, import-only
        ``cut_extrude``, import-only ``shell``, import-only
        ``cut_revolve``, import-only ``cut_sweep``, or draft
        of a named imported face edits this stored shape in
        place. A public Difference that names the import Cuts
        it and consumes the stored shape so the walk does not
        compound the pre-boolean body onto the result. Union
        and Intersection of an import still refuse. Otherwise
        the imported shape is compounded in after the tree
        walk.
        """
        from kenforma.geometry.step_import import (
            StepContentChangedWarning,
            StepImportError,
            read_step_for_node,
        )

        try:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter('always', StepContentChangedWarning)
                shape, _n_roots, _path, _digest = read_step_for_node(
                    self._part, node)
                for item in caught:
                    if issubclass(item.category, StepContentChangedWarning):
                        self._warnings.append(str(item.message))
        except StepImportError as exc:
            raise FeatureBuildError(
                f"'{node.name}': {exc}"
            ) from exc
        self._imported_shapes.append(shape)
        return current_solid

    def _apply_import_iges(self, node, current_solid):
        """Load the foreign IGES body; do not fuse it into the native solid."""
        from kenforma.geometry.iges_import import (
            IgesImportError,
            IgesImportWarning,
            read_iges_for_node,
        )

        try:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter('always', IgesImportWarning)
                result = read_iges_for_node(self._part, node)
                for item in caught:
                    if issubclass(item.category, IgesImportWarning):
                        self._warnings.append(str(item.message))
                for message in result.warnings:
                    if message not in self._warnings:
                        self._warnings.append(message)
        except IgesImportError as exc:
            raise FeatureBuildError(
                f"'{node.name}': {exc}"
            ) from exc
        self._imported_shapes.append(result.shape)
        return current_solid

    def _attach_imported_bodies(self, current_solid):
        """Compound imported bodies onto the native accumulator.

        A compound, never a fuse: fusing would split imported faces
        and the geometric sort would renumber them. A fillet,
        chamfer, import-only cut, import-only shell, import-only
        cut_revolve, import-only cut_sweep, or draft of a named
        imported face already edited ``_imported_shapes``;
        compounding still does not fuse. A public boolean that
        used an import as an operand sets that slot to ``None``
        so this attach does not put the pre-boolean body back.
        """
        remaining = [shape for shape in self._imported_shapes
                     if shape is not None]
        if not remaining:
            return current_solid
        imported = (remaining[0] if len(remaining) == 1
                    else self._compound_shapes(remaining))
        if current_solid is None:
            return imported
        return self._compound_shapes([current_solid, imported])

    def _cut_imported_bodies(self, node, tool, *, refuse_miss=False):
        """Subtract ``tool`` from every imported body (import-only cut).

        Imported solids stay off the native accumulator. A
        ``cut_extrude``, hollow ``revolve`` (``cut_revolve``),
        hollow ``sweep`` (``cut_sweep``), or hollow ``loft``
        (``cut_loft``) that arrives before any native solid
        edits ``_imported_shapes`` in place — the same slot a
        fillet or chamfer writes. Decision 9 compounding is
        unchanged.

        ``refuse_miss=True`` is the cut_loft contract: a tool
        that does not intersect the imported body raises,
        matching the native-accumulator path. Other import-only
        cuts still warn.
        """
        for index, shape in enumerate(self._imported_shapes):
            if shape is None:
                self._refuse_consumed_import(node, index)
            cut = self._cut(shape, tool)
            if refuse_miss:
                self._refuse_if_cut_loft_empty_or_miss(node, shape, cut)
            else:
                self._warn_if_cut_removed_nothing(node, shape, cut)
            self._imported_shapes[index] = cut
        return None

    def _shell_imported_bodies(self, node, params):
        """Hollow every imported body (import-only shell).

        Imported solids stay off the native accumulator. A
        ``shell`` that arrives before any native solid edits
        ``_imported_shapes`` in place — the same slot a fillet,
        chamfer, or import-only cut writes. Decision 9
        compounding is unchanged. A wall that does not fit, or
        an opening that is not on the imported solid, raises
        rather than inventing a hollow.
        """
        for index, shape in enumerate(self._imported_shapes):
            if shape is None:
                self._refuse_consumed_import(node, index)
            self._imported_shapes[index] = self._hollow_solid(
                node, params, shape)
        return None

    def _draft_targets_import(self, params) -> bool:
        """True when this draft names at least one imported face."""
        imported, _native = self._draft_face_partition(params)
        return bool(imported)

    def _draft_face_partition(self, params):
        """Split draft selectors into ``(imported, native)`` identifiers."""
        from kenforma.geometry.rounding_select import draft_face_ids
        from kenforma.geometry.step_import import node_is_import_step

        imported, native = [], []
        for ident in draft_face_ids(params or {}):
            try:
                named = self._part.named_face(ident)
            except Exception:
                native.append(ident)
                continue
            created_by = getattr(named, 'created_by', None)
            if created_by and node_is_import_step(self._part, created_by):
                imported.append(ident)
            else:
                native.append(ident)
        return imported, native

    def _draft_imported_bodies(self, node, params, current_solid):
        """Tilt named faces on the imported body they belong to.

        Imported solids stay off the native accumulator. A draft
        of ``Imported.plane_N`` edits ``_imported_shapes`` in
        place — the same slot a fillet, chamfer, cut, or shell
        writes. Decision 9 compounding is unchanged. Mixed
        imported + native selectors in one draft raise rather
        than tapering the wrong solid.
        """
        imported, native = self._draft_face_partition(params)
        if imported and native:
            raise FeatureBuildError(
                f"'{node.name}': a draft cannot mix imported faces "
                f"{imported} with native faces {native} in one "
                f"feature. Draft the imported body and the native "
                f"solid as separate features."
            )
        indexes = []
        for ident in imported:
            index, _shape = self._imported_solid_for_rounding(
                node, {'selector': ident, 'selector_kind': 'face',
                       'whole_face': True})
            if index not in indexes:
                indexes.append(index)
        if not indexes:
            raise FeatureBuildError(
                f"'{node.name}': a draft names imported faces but "
                f"no matching foreign body is in the tree at this "
                f"point."
            )
        for index in indexes:
            self._imported_shapes[index] = self._taper_solid(
                node, params, self._imported_shapes[index])
        return current_solid

    @staticmethod
    def _compound_shapes(shapes):
        """Compound two or more solids. None or a single operand raises.

        A missing child is refused rather than dropped. A one-shape
        call is refused rather than returned as-is — callers that
        have zero or one body handle that themselves.
        """
        if (not shapes
                or any(shape is None for shape in shapes)
                or len(shapes) < 2):
            raise FeatureBuildError(
                "compound needs two or more solids; a None or single "
                "operand is refused rather than silently dropped."
            )
        from OCC.Core.BRep import BRep_Builder
        from OCC.Core.TopoDS import TopoDS_Compound

        builder = BRep_Builder()
        compound = TopoDS_Compound()
        builder.MakeCompound(compound)
        for shape in shapes:
            builder.Add(compound, shape)
        return compound

    def _compound_union(self, node, shapes):
        """Keep operand solids separate. No Fuse; overlap is not removed.

        Volume is the sum of the operand volumes. STEP writes one
        solid per operand. This must never call ``_fuse``.
        """
        result = self._compound_shapes(shapes)
        self._require_boolean_solid(node, result)
        return result

    # ── Fillets and chamfers (Phase K1) ──────────────────────────────────────
    #
    # K1's outline, §3a: *"The work is not the call, it is the failure
    # handling."* Every path out of this method that is not a rounded
    # solid raises ``FeatureBuildError``, which ``evaluate`` re-raises
    # rather than turning into a warning — Andrew's ruling on question 2.
    # A ``return current_solid`` anywhere below would be the quiet skip
    # the whole feature was designed not to do.

    def _apply_rounding(self, node, params, current_solid):
        """Round or chamfer the selected edges of one named face.

        Whole-face still means every edge of that face. Named-edge
        selectors pick a subset. Both forms share this path so the
        B-rep and the SDF viewport stay on one feature kind.

        The face is bound **against ``current_solid``**, the accumulator
        as it stands at this point in the feature list — deliberately
        not through ``NamedFace.edges`` or ``_matched_occ_faces``, which
        walk back to the Part and evaluate it whole. Calling those from
        here would re-enter ``evaluate`` on a feature list that contains
        this very node. It would also be answering about the *finished*
        part, when what a fillet needs is the solid as it exists before
        the fillet is applied.

        Every escape is a ``FeatureBuildError``, **including one this
        code did not anticipate**. That backstop is not defensive
        habit; it is the lesson of writing this method. A plain
        ``AttributeError`` in the edge walk — a pythonocc map exposing
        ``Size()`` where the C++ has ``Extent()`` — was caught by
        ``evaluate``'s broad ``except Exception``, reported as a
        warning, and produced a part whose fillet had silently not
        happened: same volume, same face count, no error. That is
        precisely the outcome question 2 forbids, arriving through a
        typo rather than through a design decision. So the ruling is
        enforced here, where a rounding failure is *known* to matter,
        rather than relying on every future line in this path to raise
        the right class.
        """
        try:
            result = self._rounding(node, params, current_solid)
        except FeatureBuildError:
            raise
        except Exception as exc:
            raise FeatureBuildError(
                f"'{node.name}' ({node.kind}) failed unexpectedly: "
                f"{type(exc).__name__}: {exc}. Raised as a build error "
                f"rather than a warning because a rounding that does not "
                f"happen must never pass for one that did."
            ) from exc
        return result

    def _rounding(self, node, params, current_solid):
        """The body of :meth:`_apply_rounding`, minus the backstop."""
        from kenforma.geometry.rounding_select import (
            rounding_edge_ids, rounding_face_id,
        )

        ft = node.kind
        selector = params.get('selector') or '?'
        size_si = params.get(
            'radius_si' if ft == 'fillet' else 'distance_si')
        size_mm = float(size_si or 0.0) * 1000.0

        imported_index = None
        solid = current_solid
        if self._rounding_targets_import(params):
            imported_index, solid = self._imported_solid_for_rounding(
                node, params)

        if solid is None:
            raise FeatureBuildError(
                f"'{node.name}' ({ft} on {selector!r}) has nothing to work "
                f"on: no solid exists at this point in the feature list. "
                f"Rounding reshapes an existing solid, it cannot create "
                f"one — move the {ft} after the feature that builds the "
                f"body."
            )

        if params.get('fillet_kind') == 'full_round':
            from kenforma.export._step.fillet_parity import build_full_round
            result = build_full_round(self, node, params, solid)
            if imported_index is not None:
                self._imported_shapes[imported_index] = result
                return current_solid
            return result
        if params.get('fillet_kind') == 'faces':
            from kenforma.export._step.fillet_parity import build_face_fillet
            result = build_face_fillet(self, node, params, solid)
            if imported_index is not None:
                self._imported_shapes[imported_index] = result
                return current_solid
            return result
        if params.get('chamfer_kind') == 'vertex':
            from kenforma.export._step.fillet_parity import build_vertex_chamfer
            result = build_vertex_chamfer(self, node, params, solid)
            if imported_index is not None:
                self._imported_shapes[imported_index] = result
                return current_solid
            return result

        if params.get('whole_face') or params.get('selector_kind') == 'face':
            named = self._rounding_target_face(node, ft, selector)
            # Wave 145 / Wave 140 / Wave 146 OffsetSurface lesson:
            # a MakeFace leftover over a full period sews u=0 to
            # u=2π into a seam that bounds the wall twice.
            # MakeFillet then sees 3 edges (two rims + the seam)
            # and refuses Offset(Revolution) / Offset(Torus) at
            # ordinary radii. Encode G1 and drop that seam so
            # only real corners are rounded. Native laterals are
            # unchanged (imported_index is None). Rewrite
            # Offset(Revolution) / Offset of a torus leftover /
            # Offset of a sphere leftover / Offset of a cone
            # leftover / Offset of a plane leftover / Offset
            # of a cylinder leftover / Offset of an
            # extruded-ellipse leftover / Offset of a
            # revolved-ellipse leftover / Offset of an
            # extruded-hyperbola leftover / Offset of a
            # revolved-hyperbola leftover / Offset of an
            # extruded-parabola leftover / Offset of a
            # revolved-parabola leftover *before*
            # matching so the edges we hand MakeFillet already
            # bound the canonic face — #896 / #915 fillet
            # because Surface() is already canonic; this
            # leftover is not. Wave 146 swaps only the torus
            # leftover for a fresh analytic of the same axis /
            # radii / span. Wave 147 swaps only the sphere
            # leftover for a fresh MakeSphere of the same
            # centre / radius. Wave 148 swaps only the cone leftover
            # for a fresh MakeCone of the same axis / half-angle /
            # cap span. Wave 149 swaps only the plane leftover
            # for a fresh MakeBox of the leftover span. Wave
            # 150 swaps only the cylinder leftover for a
            # fresh MakeCylinder of the leftover axis /
            # radius / cap span. Wave 151 swaps only the
            # extruded-ellipse leftover for a fresh
            # MakePrism of the leftover OffsetCurve. Wave
            # 152 swaps only the revolved-ellipse leftover
            # for a fresh MakeRevol of the leftover
            # OffsetCurve. Wave 153 swaps only the
            # extruded-hyperbola leftover for a fresh
            # MakePrism of the leftover OffsetCurve plus
            # a closing chord. Wave 154 swaps only the
            # revolved-hyperbola leftover for a fresh
            # MakeRevol of the leftover OffsetCurve plus
            # a closing chord. Wave 155 swaps only the
            # extruded-parabola leftover for a fresh
            # MakePrism of the leftover OffsetCurve plus
            # a closing chord. Wave 156 swaps only the
            # revolved-parabola leftover for a fresh
            # MakeRevol of the leftover OffsetCurve plus
            # a closing chord.
            if imported_index is not None:
                rewritten = _canonicalize_offset_revolution_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 146 laptop 9a813254: Surface() of
                # Offset(Torus) may already be the grown torus,
                # so the revolution rewrite used to leave the
                # leftover in place and MakeFillet.Add segfaulted
                # on the Offset(BSpline) rims. Swap that leftover
                # for a fresh MakeTorus before matching edges.
                rewritten = _canonicalize_offset_torus_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 147: Surface() of Offset(Sphere) may
                # already be the grown sphere, so the torus /
                # revolution rewrite leaves the leftover in
                # place. Swap the leftover for a fresh
                # MakeSphere of the same centre / radius /
                # meridian frame before matching edges
                # (leftover wires segfaulted Add at e7b5d2a9;
                # sew of leftover planes refused the rims at
                # 89aa40f0). Meridians recovered from the
                # leftover planes are the same infinite
                # planes, so Housing.plane_* still binds
                # (3df00848 used the wrong frame). Other
                # leftovers stay first-class.
                rewritten = _canonicalize_offset_sphere_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 148: Surface() of Offset(Cone) may
                # already be the slid cone, so the sphere /
                # torus / revolution rewrite leaves the
                # leftover in place. Swap the leftover for a
                # fresh MakeCone of the same axis / half-angle
                # / cap span / meridian frame before matching
                # edges. #913 classified OffsetSurface of a
                # cone; this is the leftover fillet-safe swap,
                # not a redo. Other leftovers stay first-class.
                rewritten = _canonicalize_offset_cone_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 149: Surface() of Offset(Plane) may
                # already be the slid plane, so the cone /
                # sphere / torus / revolution rewrite leaves
                # the leftover in place. Swap the leftover
                # for a fresh MakeBox of the leftover span
                # before matching edges. #896 classified
                # OffsetSurface of a plane; #915 classified
                # Offset of an extrusion leftover plane;
                # this is the leftover fillet-safe swap,
                # not a redo. Cone / sphere / torus /
                # cylinder leftovers stay first-class.
                rewritten = _canonicalize_offset_plane_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 150: Surface() of Offset(Cylinder) may
                # already be the grown cylinder, so the plane /
                # cone / sphere / torus / revolution rewrite
                # leaves the leftover in place. Swap the
                # leftover for a fresh MakeCylinder of the
                # leftover axis / radius / cap span before
                # matching edges. #896 classified
                # OffsetSurface of a cylinder; #915 classified
                # Offset of a circle-extrusion leftover; #922
                # swapped Offset of a revolution leftover for
                # MakeCylinder; this is the leftover
                # fillet-safe swap, not a redo. Plane / cone /
                # sphere / torus leftovers stay first-class.
                rewritten = _canonicalize_offset_cylinder_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 151: Surface() of Offset(Extrusion
                # of an ellipse) is not a five-analytic,
                # so the cylinder / plane / cone / sphere
                # / torus / revolution rewrite leaves the
                # leftover in place. Swap the leftover for
                # a fresh MakePrism of the leftover
                # OffsetCurve before matching edges. Do
                # not invent grown major / minor. Five-
                # analytic leftovers stay first-class.
                rewritten = _canonicalize_offset_extruded_ellipse_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 152: Surface() of Offset(Revolution
                # of an ellipse) is not a five-analytic,
                # so the cylinder / plane / cone / sphere
                # / torus / revolution / extruded-ellipse
                # rewrite leaves the leftover in place.
                # Swap the leftover for a fresh MakeRevol
                # of the leftover OffsetCurve before
                # matching edges. Do not invent grown
                # major / minor. Five-analytic leftovers
                # and the Wave 151 extruded-ellipse
                # leftover stay first-class.
                rewritten = _canonicalize_offset_revolved_ellipse_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 153: Surface() of Offset(Extrusion
                # of a hyperbola) is not a five-analytic
                # or an ellipse leftover, so the cylinder
                # / plane / cone / sphere / torus /
                # revolution / ellipse rewrite leaves the
                # leftover in place. Swap the leftover for
                # a fresh MakePrism of the leftover
                # OffsetCurve plus a closing chord before
                # matching edges. Do not invent grown
                # major / minor. Five-analytic leftovers
                # and the Wave 151 / 152 ellipse leftovers
                # stay first-class.
                rewritten = _canonicalize_offset_extruded_hyperbola_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 154: Surface() of Offset(Revolution
                # of a hyperbola) is not a five-analytic
                # or an ellipse leftover or an extruded-
                # hyperbola leftover, so the cylinder /
                # plane / cone / sphere / torus /
                # revolution / ellipse / extruded-
                # hyperbola rewrite leaves the leftover
                # in place. Swap the leftover for a
                # fresh MakeRevol of the leftover
                # OffsetCurve plus a closing chord
                # before matching edges. Do not invent
                # grown major / minor. Five-analytic
                # leftovers and the Wave 151 / 152
                # ellipse leftovers and the Wave 153
                # extruded-hyperbola leftover stay
                # first-class.
                rewritten = _canonicalize_offset_revolved_hyperbola_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 155: Surface() of Offset(Extrusion
                # of a parabola) is not a five-analytic
                # or an ellipse leftover or a hyperbola
                # leftover, so the cylinder / plane /
                # cone / sphere / torus / revolution /
                # ellipse / hyperbola rewrite leaves the
                # leftover in place. Swap the leftover
                # for a fresh MakePrism of the leftover
                # OffsetCurve plus a closing chord
                # before matching edges. Do not invent
                # a grown focal. Five-analytic leftovers
                # and the Wave 151 / 152 ellipse leftovers
                # and the Wave 153 / 154 hyperbola leftovers
                # stay first-class.
                rewritten = _canonicalize_offset_extruded_parabola_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 156: Surface() of Offset(Revolution
                # of a parabola) is not a five-analytic
                # or an ellipse leftover or a hyperbola
                # leftover or an extruded-parabola leftover,
                # so the cylinder / plane / cone / sphere /
                # torus / revolution / ellipse / hyperbola /
                # extruded-parabola rewrite leaves the leftover
                # in place. Swap the leftover for a
                # fresh MakeRevol of the leftover
                # OffsetCurve plus a closing chord
                # before matching edges. Do not invent
                # a grown focal. Five-analytic leftovers
                # and the Wave 151 / 152 ellipse leftovers
                # and the Wave 153 / 154 hyperbola leftovers
                # and the Wave 155 extruded-parabola leftover
                # stay first-class.
                rewritten = _canonicalize_offset_revolved_parabola_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 157: Surface() of Offset(Extrusion
                # of a bezier) is not a five-analytic
                # or an ellipse leftover or a hyperbola
                # leftover or a parabola leftover, so the
                # cylinder / plane / cone / sphere /
                # torus / revolution / ellipse / hyperbola /
                # parabola rewrite leaves the leftover
                # in place. Swap the leftover for a
                # fresh MakePrism of the leftover
                # OffsetCurve plus a closing chord
                # before matching edges. Do not invent
                # grown poles. Five-analytic leftovers
                # and the Wave 151 / 152 ellipse leftovers
                # and the Wave 153 / 154 hyperbola leftovers
                # and the Wave 155 / 156 parabola leftovers
                # stay first-class.
                rewritten = _canonicalize_offset_extruded_bezier_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 158: Surface() of Offset(Revolution
                # of a bezier) is not a five-analytic
                # or an ellipse leftover or a hyperbola
                # leftover or a parabola leftover or an
                # extruded-bezier leftover, so the
                # cylinder / plane / cone / sphere /
                # torus / revolution / ellipse / hyperbola /
                # parabola / extruded-bezier rewrite leaves
                # the leftover in place. Swap only an
                # Offset leftover for a fresh MakeRevol
                # of the leftover OffsetCurve plus a
                # closing chord. Do not rebuild an
                # offset-0 leftover whose basis STEP
                # stored as a single-span BSpline —
                # Wave 158 laptop ``b0a1ff41`` lost
                # Housing.plane_0 when that swap
                # replaced the authored meridians.
                # Honesty stays in occ_face_attrs.
                # Do not invent grown poles.
                # Five-analytic leftovers and the Wave
                # 151 / 152 ellipse leftovers and the
                # Wave 153 / 154 hyperbola leftovers
                # and the Wave 155 / 156 parabola leftovers
                # and the Wave 157 extruded-bezier leftover
                # stay first-class.
                rewritten = _canonicalize_offset_revolved_bezier_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 159: Surface() of Offset(Extrusion
                # of a multi-span bspline) is not a
                # five-analytic or an ellipse leftover
                # or a hyperbola leftover or a parabola
                # leftover or a bezier leftover, so the
                # cylinder / plane / cone / sphere /
                # torus / revolution / ellipse /
                # hyperbola / parabola / bezier rewrite
                # leaves the leftover in place. Swap
                # only an Offset leftover for a fresh
                # MakePrism of the leftover OffsetCurve
                # plus a closing chord. Do not rebuild
                # an offset-0 leftover — Wave 158
                # laptop ``b0a1ff41`` lost
                # Housing.plane_0 when that swap
                # replaced authored meridians. Honesty
                # stays in occ_face_attrs. Do not
                # invent grown poles / knots. A
                # single-span BSpline of the same poles
                # is the Wave 157 / 158 bezier leftover.
                # Five-analytic leftovers and the Wave
                # 151 / 152 ellipse leftovers and the
                # Wave 153 / 154 hyperbola leftovers
                # and the Wave 155 / 156 parabola leftovers
                # and the Wave 157 / 158 bezier leftovers
                # stay first-class.
                rewritten = _canonicalize_offset_extruded_bspline_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 160: Surface() of Offset(Revolution
                # of a multi-span bspline) is not a
                # five-analytic or an ellipse leftover
                # or a hyperbola leftover or a parabola
                # leftover or a bezier leftover or an
                # extruded-bspline leftover, so the
                # cylinder / plane / cone / sphere /
                # torus / revolution / ellipse /
                # hyperbola / parabola / bezier /
                # extruded-bspline rewrite leaves the
                # leftover in place. Swap only an
                # Offset leftover for a fresh MakeRevol
                # of the leftover OffsetCurve plus a
                # closing chord. Do not rebuild an
                # offset-0 leftover — Wave 158 laptop
                # ``b0a1ff41`` lost Housing.plane_0
                # when that swap replaced authored
                # meridians. Honesty stays in
                # occ_face_attrs. Do not invent grown
                # poles / knots. A single-span BSpline
                # of the same poles is the Wave 157 /
                # 158 bezier leftover. Five-analytic
                # leftovers and the Wave 151 / 152
                # ellipse leftovers and the Wave 153 /
                # 154 hyperbola leftovers and the Wave
                # 155 / 156 parabola leftovers and the
                # Wave 157 / 158 bezier leftovers and
                # the Wave 159 extruded-bspline leftover
                # stay first-class.
                rewritten = _canonicalize_offset_revolved_bspline_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 161: Surface() of Offset(BezierSurface)
                # is not a five-analytic or an ellipse leftover
                # or a hyperbola leftover or a parabola leftover
                # or a bezier leftover or a bspline leftover, so
                # the cylinder / plane / cone / sphere / torus /
                # revolution / ellipse / hyperbola / parabola /
                # bezier / bspline rewrite leaves the leftover
                # in place. Do **not** rebuild an offset-0
                # leftover — Wave 158 laptop ``b0a1ff41`` lost
                # Housing.plane_0 when that swap replaced
                # authored meridians. Honesty stays in
                # occ_face_attrs. Do not invent grown poles.
                # A single-span BSplineSurface of the same
                # poles is this leftover. A planar patch is
                # the Wave 149 leftover. A ruled extrusion
                # is the Wave 157 leftover. Five-analytic
                # leftovers and the Wave 151–160 curve
                # leftovers stay first-class. Never
                # UpdateFace a BezierSurface leftover.
                rewritten = _canonicalize_offset_bezier_surface_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 163: Surface() of Offset(canal) is not a
                # five-analytic or a curve leftover or a
                # BezierSurface leftover, so those rewrites
                # leave the leftover in place. Do **not**
                # rebuild an offset-0 leftover — Wave 158
                # laptop ``b0a1ff41`` lost Housing.plane_0.
                # Honesty stays in occ_face_attrs. Do not
                # invent grown minor radii. A canal BSpline
                # is this leftover, not Wave 162. An
                # equal-radius arc is the torus leftover.
                # Never UpdateFace a canal leftover.
                rewritten = _canonicalize_offset_canal_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 164: Surface() of Offset(pipe) is not a
                # five-analytic or a curve leftover or a
                # BezierSurface leftover or a canal leftover,
                # so those rewrites leave the leftover in
                # place. Do **not** rebuild an offset-0
                # leftover — Wave 158 laptop ``b0a1ff41``
                # lost Housing.plane_0. Honesty stays in
                # occ_face_attrs. Do not invent grown minor
                # radii. A pipe BSpline is this leftover,
                # not Wave 162. A circular spine is the
                # canal leftover. Never UpdateFace a pipe
                # leftover.
                rewritten = _canonicalize_offset_pipe_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 165: Surface() of Offset(loft) is not a
                # five-analytic or a curve leftover or a
                # BezierSurface leftover or a canal leftover
                # or a pipe leftover, so those rewrites
                # leave the leftover in place. Do **not**
                # rebuild an offset-0 leftover — Wave 158
                # laptop ``b0a1ff41`` lost Housing.plane_0.
                # Honesty stays in occ_face_attrs. Do not
                # invent grown loft sections. A loft BSpline
                # is this leftover, not Wave 162. Circular
                # sections stay on the pipe / canal leftover.
                # Never UpdateFace a loft leftover.
                rewritten = _canonicalize_offset_loft_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 166: Surface() of Offset∘Offset of a
                # five-analytic leftover may already be the
                # grown canonic, so Wave 146–150 would invent
                # a grown-radius swap. Do **not** rebuild an
                # offset-0 leftover — Wave 158 laptop
                # ``b0a1ff41`` lost Housing.plane_0. Honesty
                # stays in occ_face_attrs. Do not invent
                # grown radii. A single Offset wrap stays
                # on Wave 140–150. Never UpdateFace a
                # nested Offset leftover.
                rewritten = _canonicalize_offset_nested_offset_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 167: Surface() of Offset(hyperboloid)
                # is not a five-analytic or a curve leftover
                # or a loft leftover or a nested Offset
                # leftover, so those rewrites leave the
                # leftover in place. Do **not** rebuild an
                # offset-0 leftover — Wave 158 laptop
                # ``b0a1ff41`` lost Housing.plane_0. Honesty
                # stays in occ_face_attrs. Do not invent a
                # grown throat. A cylinder / cone
                # line-revolution stays first-class. A
                # revolved-hyperbola curve stays on #978.
                # Never UpdateFace a hyperboloid leftover.
                rewritten = _canonicalize_offset_hyperboloid_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 168: Surface() of Offset(paraboloid)
                # is not a five-analytic or a curve leftover
                # or a loft leftover or a nested Offset
                # leftover or a hyperboloid leftover, so
                # those rewrites leave the leftover in
                # place. Do **not** rebuild an offset-0
                # leftover — Wave 158 laptop ``b0a1ff41``
                # lost Housing.plane_0. Honesty stays in
                # occ_face_attrs. Do not invent a grown
                # focal. An off-axis parabola stays on
                # #993. Never UpdateFace a paraboloid
                # leftover.
                rewritten = _canonicalize_offset_paraboloid_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 169: Surface() of Offset(ellipsoid)
                # is not a five-analytic or a curve leftover
                # or a loft leftover or a nested Offset
                # leftover or a hyperboloid leftover or a
                # paraboloid leftover, so those rewrites
                # leave the leftover in place. Do **not**
                # rebuild an offset-0 leftover — Wave 158
                # laptop ``b0a1ff41`` lost Housing.plane_0.
                # Honesty stays in occ_face_attrs. Do not
                # invent grown major / minor. An off-axis
                # ellipse stays on #967. Never UpdateFace
                # an ellipsoid leftover.
                rewritten = _canonicalize_offset_ellipsoid_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 170: Surface() of Offset(hyperbolic
                # paraboloid) is not a five-analytic or a
                # curve leftover or a loft leftover or a
                # nested Offset leftover or a hyperboloid
                # leftover or a paraboloid leftover or an
                # ellipsoid leftover or a bezier dish, so
                # those rewrites leave the leftover in
                # place. Do **not** rebuild an offset-0
                # leftover — Wave 158 laptop ``b0a1ff41``
                # lost Housing.plane_0. Honesty stays in
                # occ_face_attrs. Do not invent grown
                # poles. A degree-2 dish stays on #1022.
                # Never UpdateFace a hyperbolic-paraboloid
                # leftover.
                rewritten = _canonicalize_offset_hyperbolic_paraboloid_faces(
                    solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 171: Surface() of Offset(elliptic
                # paraboloid) is not a five-analytic or a
                # curve leftover or a loft leftover or a
                # nested Offset leftover or a hyperboloid
                # leftover or a revolution paraboloid
                # leftover or an ellipsoid leftover or a
                # bilinear saddle or a bezier dish, so
                # those rewrites leave the leftover in
                # place. Do **not** rebuild an offset-0
                # leftover — Wave 158 laptop ``b0a1ff41``
                # lost Housing.plane_0. Honesty stays in
                # occ_face_attrs. Do not invent grown
                # poles. A bilinear saddle stays on #1077.
                # A revolution paraboloid stays on #1065.
                # Never UpdateFace an elliptic-paraboloid
                # leftover.
                rewritten = _canonicalize_offset_elliptic_paraboloid_faces(
                    solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 172: Surface() of Offset(elliptic
                # cone) is not a five-analytic or a
                # curve leftover or a loft leftover or a
                # nested Offset leftover or an elliptic
                # paraboloid leftover or a bezier dish,
                # so those rewrites leave the leftover
                # in place. Do **not** rebuild an
                # offset-0 leftover — Wave 158 laptop
                # ``b0a1ff41`` lost Housing.plane_0.
                # Honesty stays in occ_face_attrs. Do not
                # invent grown poles / semi-axes. A
                # circular cone stays on #944 / #913.
                # Never UpdateFace an elliptic-cone
                # leftover.
                rewritten = _canonicalize_offset_elliptic_cone_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 173: Surface() of Offset(elliptic
                # cylinder) is not a five-analytic or a
                # curve leftover or a loft leftover or a
                # nested Offset leftover or a hyperboloid
                # leftover or a revolution paraboloid
                # leftover or an ellipsoid leftover or a
                # bilinear saddle or an elliptic
                # paraboloid or an elliptic cone or a
                # bezier dish, so those rewrites leave
                # the leftover in place. Do **not**
                # rebuild an offset-0 leftover — Wave 158
                # laptop ``b0a1ff41`` lost Housing.plane_0.
                # Honesty stays in occ_face_attrs. Do not
                # invent grown poles / semi-axes. A
                # circular cylinder stays on #956. A
                # concurrent-ruling elliptic cone stays
                # on #1089. Never UpdateFace an
                # elliptic-cylinder leftover.
                rewritten = _canonicalize_offset_elliptic_cylinder_faces(
                    solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 174: Surface() of Offset(hyperbolic
                # cylinder) is not a five-analytic or a
                # curve leftover or an elliptic-cylinder
                # leftover or a bezier dish, so those
                # rewrites leave the leftover in place.
                # Do **not** rebuild an offset-0 leftover
                # — Wave 158 laptop ``b0a1ff41`` lost
                # Housing.plane_0. Honesty stays in
                # occ_face_attrs. Do not invent grown
                # poles / semi-axes. A circular cylinder
                # stays on #956. A flattened elliptic
                # cylinder stays on #1094. Never
                # UpdateFace a hyperbolic-cylinder
                # leftover.
                rewritten = _canonicalize_offset_hyperbolic_cylinder_faces(
                    solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 175: Surface() of Offset(parabolic
                # cylinder) is not a five-analytic or a
                # curve leftover or an elliptic-cylinder
                # leftover or a hyperbolic-cylinder
                # leftover or a bezier dish, so those
                # rewrites leave the leftover in place.
                # Do **not** rebuild an offset-0 leftover
                # — Wave 158 laptop ``b0a1ff41`` lost
                # Housing.plane_0. Honesty stays in
                # occ_face_attrs. Do not invent grown
                # poles / semi-axes. A circular cylinder
                # stays on #956. A flattened elliptic
                # cylinder stays on #1094. An opened
                # hyperbolic cylinder stays on #1100.
                # Never UpdateFace a parabolic-cylinder
                # leftover.
                rewritten = _canonicalize_offset_parabolic_cylinder_faces(
                    solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 176: Surface() of Offset(hyperbolic
                # cone) is not a five-analytic or a
                # curve leftover or a parabolic-cylinder
                # leftover or a bezier dish, so those
                # rewrites leave the leftover in place.
                # Do **not** rebuild an offset-0 leftover
                # — Wave 158 laptop ``b0a1ff41`` lost
                # Housing.plane_0. Honesty stays in
                # occ_face_attrs. Do not invent grown
                # poles / semi-axes. A circular cone
                # stays on #944 / #913. A flattened
                # elliptic cone stays on #1089. Never
                # UpdateFace a hyperbolic-cone leftover.
                rewritten = _canonicalize_offset_hyperbolic_cone_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 177: Surface() of Offset(parabolic
                # cone) is not a five-analytic or a
                # curve leftover or a hyperbolic-cone
                # leftover or a bezier dish, so those
                # rewrites leave the leftover in place.
                # Do **not** rebuild an offset-0 leftover
                # — Wave 158 laptop ``b0a1ff41`` lost
                # Housing.plane_0. Honesty stays in
                # occ_face_attrs. Do not invent grown
                # poles / semi-axes. A circular cone
                # stays on #944 / #913. A flattened
                # elliptic cone stays on #1089. An
                # opened hyperbolic cone stays on #1113.
                # Never UpdateFace a parabolic-cone
                # leftover.
                rewritten = _canonicalize_offset_parabolic_cone_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 162: Surface() of Offset(BSplineSurface)
                # is not a five-analytic or an ellipse leftover
                # or a hyperbola leftover or a parabola leftover
                # or a bezier leftover or a curve-bspline leftover
                # or a BezierSurface leftover, so the cylinder /
                # plane / cone / sphere / torus / revolution /
                # ellipse / hyperbola / parabola / bezier /
                # bspline rewrite leaves the leftover in place.
                # Do **not** rebuild an offset-0 leftover —
                # Wave 158 laptop ``b0a1ff41`` lost
                # Housing.plane_0 when that swap replaced
                # authored meridians. Honesty stays in
                # occ_face_attrs. Do not invent grown poles /
                # knots. A single-span BSplineSurface of the
                # same poles is the Wave 161 leftover. A
                # planar patch is the Wave 149 leftover. A
                # ruled extrusion is the Wave 159 leftover.
                # Five-analytic leftovers and the Wave
                # 151–161 leftovers stay first-class. Never
                # UpdateFace a BSplineSurface leftover.
                rewritten = _canonicalize_offset_bspline_surface_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 178: Surface() of Offset(other) is
                # not a five-analytic or a named leftover,
                # so those rewrites leave the leftover in
                # place. Do **not** rebuild an offset-0
                # leftover — Wave 158 laptop ``b0a1ff41``
                # lost Housing.plane_0. Honesty stays in
                # occ_face_attrs. Do not invent an
                # analytic kind. Canal / pipe stay
                # first-class. Never UpdateFace an other
                # leftover.
                rewritten = _canonicalize_offset_other_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Nested Offset of an other leftover, any
                # depth >= 2. One peel loop
                # (``_nested_offset_chain`` via
                # ``_offset_nested_offset_other_handle_as_analytic``).
                # A single Offset of other stays on Wave 178.
                # Do **not** rebuild an offset-0 leftover —
                # Wave 158 laptop ``b0a1ff41`` lost
                # Housing.plane_0. Honesty stays in
                # occ_face_attrs. Do not invent an
                # analytic kind. Canal / pipe stay
                # first-class. Never UpdateFace a nested
                # Offset-of-other leftover.
                rewritten = _canonicalize_offset_nested_offset_other_faces(
                    solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                # Wave 209: leftover remnant after Union /
                # Difference / Intersection. Offset-of-other
                # stays on Wave 178–357. Do **not** rebuild
                # an authored leftover — Wave 158 laptop
                # ``b0a1ff41`` lost Housing.plane_0.
                # Honesty stays in occ_face_attrs. Do not
                # invent an analytic kind. Canal / pipe stay
                # first-class. Never UpdateFace a boolean
                # leftover. DualBrep/CADFS parked.
                rewritten = _canonicalize_boolean_union_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                rewritten = _canonicalize_boolean_difference_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                rewritten = _canonicalize_boolean_intersection_faces(solid)
                if rewritten is not None:
                    solid = rewritten
                    self._imported_shapes[imported_index] = solid
                _encode_g1_on_tangent_edges(solid)
            occ_faces = self._matched_faces_on(solid, named, node, ft)
            edges = self._unique_edges_of(occ_faces)
            if imported_index is not None:
                edges = _drop_periodic_seam_edges(solid, edges)
        else:
            face_id = rounding_face_id(params) or selector
            named = self._rounding_target_face(node, ft, face_id)
            occ_faces = self._matched_faces_on(solid, named, node, ft)
            edges = self._edges_for_named_selectors(
                node, ft, occ_faces, rounding_edge_ids(params))

        if not edges:
            raise FeatureBuildError(
                f"'{node.name}': {selector!r} bounds no edges on the solid "
                f"as it stands, so there is nothing to {ft}."
            )

        result = self._build_rounding(
            node, ft, selector, solid, edges, size_mm,
            params=params, occ_faces=occ_faces)
        if imported_index is not None:
            self._imported_shapes[imported_index] = result
            return current_solid
        return result

    def _rounding_targets_import(self, params) -> bool:
        """True when this rounding selector names an imported face."""
        from kenforma.geometry.rounding_select import rounding_face_id
        from kenforma.geometry.step_import import node_is_import_step

        face_id = rounding_face_id(params or {})
        if not face_id:
            return False
        try:
            named = self._part.named_face(face_id)
        except Exception:
            return False
        created_by = getattr(named, 'created_by', None)
        return bool(created_by and node_is_import_step(self._part, created_by))

    def _imported_solid_for_rounding(self, node, params):
        """``(index, shape)`` of the imported body this rounding edits."""
        from kenforma.geometry.rounding_select import rounding_face_id
        from kenforma.geometry.step_import import imported_feature_nodes

        face_id = rounding_face_id(params or {}) or (params or {}).get(
            'selector') or '?'
        try:
            named = self._part.named_face(face_id)
        except Exception as exc:
            raise FeatureBuildError(
                f"'{node.name}' asks to {node.kind} {face_id!r}, which "
                f"is not an active imported face: {exc}."
            ) from exc
        created_by = getattr(named, 'created_by', None)
        nodes = imported_feature_nodes(self._part)
        for index, imported in enumerate(nodes):
            if imported.name != created_by:
                continue
            if index >= len(self._imported_shapes):
                raise FeatureBuildError(
                    f"'{node.name}' ({node.kind} on {face_id!r}) has "
                    f"nothing to work on: imported body {created_by!r} "
                    f"has not been read yet. Move the {node.kind} after "
                    f"the import."
                )
            shape = self._imported_shapes[index]
            if shape is None:
                self._refuse_consumed_import(
                    node, index, face_id=face_id, feat_name=created_by)
            return index, shape
        raise FeatureBuildError(
            f"'{node.name}' ({node.kind} on {face_id!r}) names an "
            f"imported face but no matching foreign body is in the "
            f"tree at this point."
        )

    def _rounding_target_face(self, node, ft, selector):
        """The NamedFace a rounding selector names, or a build error.

        ``Part.named_face`` raises ``KeyError`` for an unknown name and
        ``FaceNotActiveError`` for one that was split, removed, absorbed
        or merged. Both are re-raised as ``FeatureBuildError`` rather
        than allowed to propagate: ``evaluate``'s broad ``except
        Exception`` would otherwise catch them and turn a fillet on a
        face that no longer exists into a warning and an unrounded part
        — the exact behaviour question 2 ruled out.
        """
        try:
            return self._part.named_face(selector)
        except Exception as exc:
            raise FeatureBuildError(
                f"'{node.name}' asks to {ft} {selector!r}, which is not an "
                f"active face on this part: {exc}. A face that was split "
                f"or consumed by a later feature cannot be rounded — round "
                f"it before that feature, or name the face that replaced it."
            ) from exc

    def _shell_opening_face(self, node, selector):
        """The NamedFace a shell opening names, or a build error.

        Openings are marked ``REMOVED`` at authoring time by this same
        shell, so the cavity is gone from the finished registry.
        ``named_face`` is ACTIVE-only — correct for a later fillet —
        and would refuse the face this feature itself opened. Look
        the identifier up on the registry and accept a face whose
        last provenance entry is this node. A miss, or a face
        removed or absorbed by anyone else, is still a build error.
        """
        from kenforma.geometry import FaceStatus

        registry = getattr(self._part, '_face_registry', None)
        named = registry.find(selector) if registry is not None else None
        if named is None:
            reason = self._part._unresolved_face_reason(selector)
            raise FeatureBuildError(
                f"'{node.name}' asks to shell {selector!r}, which is "
                f"not a face on this part: {reason}"
            )
        if named.status is FaceStatus.ACTIVE:
            return named
        if (named.status is FaceStatus.REMOVED
                and named.provenance
                and named.provenance[-1] == node.name):
            return named
        try:
            self._part.named_face(named.identifier)
        except Exception as exc:
            raise FeatureBuildError(
                f"'{node.name}' asks to shell {selector!r}, which is "
                f"not an active face on this part: {exc}. A face "
                f"removed or absorbed by another feature cannot be "
                f"an opening."
            ) from exc
        return named

    def _matched_faces_on(self, solid, named, node, ft):
        """Bind ``named`` to face(s) of ``solid``, or raise.

        Uses the drawing binder's own matcher, so a fillet and a drawing
        dimension anchored to the same name are talking about the same
        surface. ``assign_matches_multi`` answers with the *whole*
        surface: a bore split in two by a keyway is one name and two OCC
        faces, and rounding only the representative would round half a
        bore.
        """
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods

        from kenforma.drawing.binding import (
            assign_matches_multi, expected_attrs,
        )
        from kenforma.drawing.binding.occ_attrs import (
            occ_face_attrs, seam_split_groups,
        )
        from kenforma.geometry.step_import import (
            identity_import_assignments,
            node_is_import_step,
        )

        created_by = getattr(named, 'created_by', None)
        if created_by and node_is_import_step(self._part, created_by):
            assigned = identity_import_assignments(
                self._part, compound=solid).get(named)
            if assigned:
                return list(assigned)

        faces = []
        explorer = TopExp_Explorer(solid, TopAbs_FACE)
        while explorer.More():
            faces.append(topods.Face(explorer.Current()))
            explorer.Next()

        if not faces:
            raise FeatureBuildError(
                f"'{node.name}': the solid has no faces to {ft}."
            )

        expected = expected_attrs(named, self._part)
        matched = assign_matches_multi(
            [(named, expected)],
            [(f, occ_face_attrs(f)) for f in faces],
            groups=seam_split_groups(faces),
        )

        found = matched.get(named)
        if not found:
            # The matcher declines rather than guesses — either nothing
            # scored well enough, or two candidates were too close to
            # tell apart. Both mean we do not know which face was meant,
            # and rounding the wrong one is worse than not rounding.
            raise FeatureBuildError(
                f"'{node.name}': could not identify {named.identifier!r} "
                f"among the {len(faces)} faces of the solid at this point "
                f"in the build, so there is no way to know which edges to "
                f"{ft}. The face is named by the registry but the matcher "
                f"either found nothing close enough or could not choose "
                f"between two equally good candidates."
            )
        return found

    @staticmethod
    def _unique_edges_of(occ_faces) -> list:
        """Every distinct edge bounding the given faces.

        Deduplicated, and that matters twice over. A cylinder's wire
        traverses its seam edge forward *and* reversed, and two faces of
        one split surface share the edge they were split along — so a
        naive walk hands the same edge to ``MakeFillet`` more than once.
        ``TopTools_IndexedMapOfShape`` compares with ``IsSame``, which
        ignores orientation, so both duplicates collapse.
        """
        from OCC.Core.TopAbs import TopAbs_EDGE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        unique = TopTools_IndexedMapOfShape()
        for occ_face in occ_faces:
            explorer = TopExp_Explorer(occ_face, TopAbs_EDGE)
            while explorer.More():
                unique.Add(explorer.Current())
                explorer.Next()

        return [topods.Edge(unique.FindKey(i))
                for i in range(1, unique.Size() + 1)]

    def _edges_for_named_selectors(self, node, ft, occ_faces, edge_ids):
        """Pick OCC edges by ``<face>.edge_<N>`` on ``occ_faces``.

        Uses the same ``edge_sort_key`` ``NamedFace.edges`` uses, so
        the index stored in the feature is the index the author would
        get from ``part.named_edge`` on this solid.
        """
        from kenforma.geometry.face import edge_sort_key
        from kenforma.geometry.rounding_select import parse_edge_identifier

        raw = self._unique_edges_of(occ_faces)
        try:
            ordered = sorted(raw, key=edge_sort_key)
        except Exception:
            ordered = list(raw)

        picked = []
        seen = set()
        for ident in edge_ids:
            parsed = parse_edge_identifier(ident)
            if parsed is None:
                raise FeatureBuildError(
                    f"'{node.name}': {ident!r} is not an edge identifier "
                    f"of the form '<face>.edge_<N>', so there is no way "
                    f"to know which edge to {ft}."
                )
            _face, index = parsed
            if index < 0 or index >= len(ordered):
                raise FeatureBuildError(
                    f"'{node.name}': {ident!r} is out of range — "
                    f"{_face!r} has {len(ordered)} edges on the solid "
                    f"as it stands (edge_0 to edge_{max(len(ordered)-1, 0)})."
                )
            edge = ordered[index]
            key = id(edge)
            if key in seen:
                continue
            seen.add(key)
            picked.append(edge)
        return picked

    def _build_rounding(self, node, ft, selector, solid, edges, size_mm,
                        *, params=None, occ_faces=None):
        """Run OCC's builder and turn every way it fails into a sentence.

        ``MakeFillet`` fails on ordinary user error — a radius larger
        than the shorter neighbouring face is the classic — and says so
        only as ``IsDone()`` false or a ``StdFail_NotDone`` with no
        detail. §3a: each needs a message naming the face and the size,
        which is what the caller can act on.

        Equal-distance chamfer still calls ``Add(distance, edge)``.
        Distance-distance and distance-angle pass the named face.
        Several fillet radii check ``Contour`` before each set's
        ``Add``. ``tangent_chain=False`` is the contour readback, not
        the kernel prediction. ``True`` checks that prediction against
        the same readback. The omitted key does not.
        """
        from OCC.Core.BRepFilletAPI import (
            BRepFilletAPI_MakeChamfer, BRepFilletAPI_MakeFillet,
        )

        from kenforma.export._step.rounding_guard import (
            crash_sentence, edges_touch_freeform, invalid_sentence,
            probe_key, remembered_crash_signal,
        )

        params = params or node.params or {}
        if ft == 'fillet_variable':
            from kenforma.export._step.fillet_variable import (
                build_variable_radius_fillet,
            )
            return build_variable_radius_fillet(
                node, selector, solid, edges, params, occ_faces=occ_faces)
        radius_end_si = params.get('radius_end_si') if ft == 'fillet' else None
        if radius_end_si is not None:
            return self._build_two_radius_fillet(
                node, selector, solid, edges, size_mm,
                float(radius_end_si) * 1000.0)

        builder = (BRepFilletAPI_MakeFillet(solid) if ft == 'fillet'
                   else BRepFilletAPI_MakeChamfer(solid))
        size_word = 'radius' if ft == 'fillet' else 'distance'
        mode = _chamfer_mode(params) if ft == 'chamfer' else None

        try:
            from kenforma.geometry.rounding_select import rounding_edge_ids
            sets_are_edges = _fillet_sets_are_edges(params)
            named_edges = bool(
                sets_are_edges and (
                    params.get('sets') or rounding_edge_ids(params)))
            if ft == 'chamfer' and mode != 'equal-distance':
                self._add_chamfer_edges(
                    builder, node, solid, edges, params, occ_faces, mode)
            elif ft == 'fillet' and named_edges and (
                    params.get('sets') or 'tangent_chain' in params):
                self._add_fillet_sets(
                    builder, node, solid, edges, params, occ_faces)
            else:
                for edge in edges:
                    builder.Add(size_mm, edge)
            if edges_touch_freeform(solid, edges):
                crashed = remembered_crash_signal(
                    builder, probe_key(solid, edges, ft, size_mm,
                                       shape=(mode, params)))
                if crashed is not None:
                    at = (f"{size_word} {size_mm:g} mm" if ft == 'fillet'
                          else _chamfer_fault_size(params, mode, size_mm))
                    raise FeatureBuildError(
                        crash_sentence(node.name, ft, len(edges), selector,
                                       at, crashed),
                        feature=node.name, mode=mode)
            builder.Build()
        except FeatureBuildError:
            raise
        except Exception as exc:
            at = (f"{size_word} {size_mm:g} mm" if ft == 'fillet'
                  else _chamfer_fault_size(params, mode, size_mm))
            raise FeatureBuildError(
                f"'{node.name}': OpenCASCADE refused to {ft} the "
                f"{len(edges)} edges of {selector!r} at {at} — "
                f"{type(exc).__name__}: {exc}. The usual "
                f"cause is a {size_word} larger than the shorter of the two "
                f"faces meeting at an edge, or neighbouring rounds whose "
                f"surfaces would run into each other.",
                feature=node.name, mode=mode,
            ) from exc

        if not builder.IsDone():
            if ft == 'fillet':
                self._raise_fillet_fault(
                    builder, node, params, occ_faces, selector, size_mm,
                    len(edges))
            implied = None
            if mode == 'distance-angle':
                implied = (params.get('distance_si') or 0.0) * 1000.0 * (
                    __import__('math').tan(params.get('angle_rad') or 0.0))
            detail = ''
            if implied is not None:
                detail = (
                    f" The implied setback is {implied:g} mm "
                    f"(distance·tan(angle))."
                )
            at = (f"{size_word} {size_mm:g} mm" if ft == 'fillet'
                  else _chamfer_fault_size(params, mode, size_mm))
            raise FeatureBuildError(
                f"'{node.name}': OpenCASCADE could not {ft} the "
                f"{len(edges)} edges of {selector!r} at {at}, and reports "
                f"no reason beyond failure. "
                f"Try a smaller {size_word}: the usual cause is one larger "
                f"than the shorter of the two faces meeting at an edge, or "
                f"neighbouring rounds whose surfaces would intersect."
                f"{detail}",
                feature=node.name, mode=mode, values=implied,
            )

        shape = builder.Shape()
        if shape is None or shape.IsNull():
            raise FeatureBuildError(
                f"'{node.name}': the {ft} of {selector!r} reported success "
                f"but produced an empty shape.",
                feature=node.name, mode=mode,
            )
        if not self._shape_is_valid(shape) and self._shape_is_valid(solid):
            at = (f"{size_word} {size_mm:g} mm" if ft == 'fillet'
                  else _chamfer_fault_size(params, mode, size_mm))
            raise FeatureBuildError(
                invalid_sentence(node.name, ft, len(edges), selector, at),
                feature=node.name, mode=mode,
            )
        if self._lineage is not None:
            self._lineage.advance_rounding(
                builder, node, solid, edges, shape, selector=selector
            )
        return shape

    def _add_chamfer_edges(self, builder, node, solid, edges, params,
                           occ_faces, mode):
        """Put ``distance`` on the named face and the other setback opposite.

        ``Add(d1, d2, E, F)`` and ``AddDA(d1, angle, E, F)`` put ``d1``
        on ``F``. ``F`` is the named face. ``flip`` passes the other
        face, which swaps the setbacks. ``d2`` is ``distance2`` or
        ``distance·tan(angle)``.
        """
        d1 = float(params.get('distance_si') or 0.0) * 1000.0
        if mode == 'distance-distance':
            d2 = float(params['distance2_si']) * 1000.0
        else:
            import math
            d2 = d1 * math.tan(float(params['angle_rad']))
        named = list(occ_faces or [])
        edge_ids = list(params.get('selectors') or ())
        for index, edge in enumerate(edges):
            label = edge_ids[index] if index < len(edge_ids) else '?'
            face = chamfer_reference_face(
                solid, edge, named, feature=node.name, edge_id=label,
                flip=bool(params.get('flip')))
            if mode == 'distance-angle':
                builder.AddDA(d1, float(params['angle_rad']), edge, face)
            else:
                builder.Add(d1, d2, edge, face)

    def _add_fillet_sets(self, builder, node, solid, edges, params,
                         occ_faces):
        from kenforma.geometry.rounding_select import (
            g1_chain, rounding_edge_ids,
        )

        catalog = self._edge_catalog(occ_faces, params)
        by_id = {ident: edge for ident, edge in catalog}
        groups = params.get('sets')
        if not groups:
            radius = float(params.get('radius_si') or 0.0)
            groups = [{
                'radius_si': radius,
                'edges': list(rounding_edge_ids(params)),
            }]
        selected_ids = []
        owned = []
        for group_index, group in enumerate(groups):
            idents = list(group.get('edges') or ())
            for ident in idents:
                edge = by_id.get(ident)
                if edge is None:
                    continue
                try:
                    contour = int(builder.Contour(edge))
                except Exception:
                    contour = 0
                if not contour:
                    continue
                previous = None
                for prev_index, prev_radius, prev_ids in owned:
                    for prev in prev_ids:
                        other = by_id.get(prev)
                        if other is None:
                            continue
                        try:
                            other_contour = int(builder.Contour(other))
                        except Exception:
                            continue
                        if other_contour == contour:
                            previous = (prev_index, prev_radius, prev)
                            break
                    if previous is not None:
                        break
                if previous is None:
                    continue
                prev_index, prev_radius, prev_id = previous
                prev_mm = float(prev_radius or 0.0) * 1000.0
                this_mm = float(group.get('radius_si') or 0.0) * 1000.0
                raise FeatureBuildError(
                    f"'{node.name}' puts {prev_id} "
                    f"(set {prev_index}, {prev_mm:g} mm) and {ident} "
                    f"(set {group_index}, {this_mm:g} mm) on one contour.",
                    feature=node.name,
                    edge_ids=(prev_id, ident),
                    sets=(prev_index, group_index),
                    values=(prev_radius, group.get('radius_si')),
                )
            radius_mm = float(group.get('radius_si') or 0.0) * 1000.0
            added = []
            seen_in_set = set()
            for ident in idents:
                if ident in seen_in_set:
                    continue
                seen_in_set.add(ident)
                edge = by_id.get(ident)
                if edge is None:
                    continue
                builder.Add(radius_mm, edge)
                added.append(ident)
                selected_ids.append(ident)
            owned.append((
                group_index, group.get('radius_si'), tuple(added)))
        chain = params.get('tangent_chain', None)
        if chain is None:
            return
        records = self._chain_records(solid, catalog)
        if chain is False:
            self._refuse_extra_contour(
                builder, node, selected_ids, by_id, catalog)
            return
        predicted = g1_chain(selected_ids, records)
        self._refuse_prediction_mismatch(
            builder, node, predicted, selected_ids, by_id, catalog)

    def _edge_catalog(self, occ_faces, params):
        """``(identifier, edge)`` in the face's edge order.

        The index is the same one ``_edges_for_named_selectors`` reads.
        This does not change that helper.
        """
        from kenforma.geometry.face import edge_sort_key
        from kenforma.geometry.rounding_select import rounding_face_id

        raw = self._unique_edges_of(occ_faces or [])
        try:
            ordered = sorted(raw, key=edge_sort_key)
        except Exception:
            ordered = list(raw)
        face_id = rounding_face_id(params) or 'face'
        return [
            (f'{face_id}.edge_{index}', edge)
            for index, edge in enumerate(ordered)
        ]

    def _chain_records(self, solid, catalog):
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
        from OCC.Core.gp import gp_Pnt, gp_Vec

        named = self._named_catalog(catalog)
        kept = _drop_periodic_seam_edges(solid, [edge for _ident, edge in named])

        def _is_seam(edge):
            return not any(edge.IsSame(item) for item in kept)

        records = []
        for ident, edge in named:
            if BRep_Tool.Degenerated(edge) or _is_seam(edge):
                records.append({
                    'key': ident, 'skip': True,
                    'p0': (0, 0, 0), 'p1': (0, 0, 0),
                    't0': (1, 0, 0), 't1': (1, 0, 0),
                })
                continue
            curve = BRepAdaptor_Curve(edge)
            start = gp_Pnt()
            end = gp_Pnt()
            t_start = gp_Vec()
            t_end = gp_Vec()
            curve.D1(curve.FirstParameter(), start, t_start)
            curve.D1(curve.LastParameter(), end, t_end)
            records.append({
                'key': ident,
                'p0': (start.X(), start.Y(), start.Z()),
                'p1': (end.X(), end.Y(), end.Z()),
                't0': _unit_vec(t_start),
                't1': _unit_vec(t_end),
            })
        return records

    def _named_catalog(self, catalog):
        """Yield ``(edge id, edge)`` once the face half is known.

        ``_edge_catalog`` stores the sort index. Callers that already
        resolved ids keep a map beside it. This helper returns the
        catalog unchanged when keys are already identifiers.
        """
        return list(catalog)

    def _refuse_extra_contour(self, builder, node, selected_ids, by_id,
                              catalog):
        selected = [by_id[ident] for ident in selected_ids if ident in by_id]
        face_pairs = [(ident, edge) for ident, edge in by_id.items()]
        for ident in selected_ids:
            edge = by_id.get(ident)
            if edge is None:
                continue
            count = fillet_contour_n_edges(builder, edge)
            if count < 1:
                raise FeatureBuildError(
                    _consumed_edge_sentence(node.name, ident),
                    feature=node.name, edge_ids=(ident,))
            contour = fillet_contour_index(builder, edge)
            extras = []
            for index in range(1, count + 1):
                other = builder.Edge(contour, index)
                if any(other.IsSame(kept) for kept in selected):
                    continue
                label = ident
                for candidate, occ in face_pairs:
                    if other.IsSame(occ):
                        label = candidate
                        break
                extras.append(label)
            if extras:
                raise FeatureBuildError(
                    f"'{node.name}' asked for {ident} alone and "
                    f"OpenCASCADE chained {extras}.",
                    feature=node.name, seed=ident, extra_edges=tuple(extras),
                )

    def _refuse_prediction_mismatch(self, builder, node, predicted,
                                    selected_ids, by_id, catalog):
        predicted_set = set(predicted)
        seen = []
        for ident in selected_ids:
            edge = by_id.get(ident)
            if edge is None:
                continue
            count = fillet_contour_n_edges(builder, edge)
            if count < 1:
                raise FeatureBuildError(
                    _consumed_edge_sentence(node.name, ident),
                    feature=node.name, edge_ids=(ident,))
            contour = fillet_contour_index(builder, edge)
            for index in range(1, count + 1):
                other = builder.Edge(contour, index)
                label = None
                for candidate, occ in by_id.items():
                    if other.IsSame(occ):
                        label = candidate
                        break
                if label is None:
                    label = f'edge@{index}'
                if label not in seen:
                    seen.append(label)
        for label in list(predicted) + seen:
            if label in predicted_set and label in seen:
                continue
            raise FeatureBuildError(
                f"'{node.name}' predicted a different chain than "
                f"OpenCASCADE at {label}.",
                feature=node.name, edge_ids=(label,),
            )

    def _raise_fillet_fault(self, builder, node, params, occ_faces,
                            selector, size_mm, n_edges):
        statuses = []
        edge_ids = []
        catalog = {
            ident: edge for ident, edge in self._edge_catalog(occ_faces, params)
        }
        try:
            count = int(builder.NbFaultyContours())
        except Exception:
            count = 0
        for index in range(1, count + 1):
            try:
                contour = builder.FaultyContour(index)
                status = int(builder.StripeStatus(contour))
            except Exception:
                continue
            statuses.append(status)
            try:
                contour_edges = int(builder.NbEdges(contour))
            except Exception:
                contour_edges = 0
            for edge_index in range(1, contour_edges + 1):
                try:
                    faulty = builder.Edge(contour, edge_index)
                except Exception:
                    continue
                for ident, occ in catalog.items():
                    if faulty.IsSame(occ) and ident not in edge_ids:
                        edge_ids.append(ident)
                        break
        if not statuses:
            return
        status = statuses[0]
        status_name = _STRIPE_STATUS.get(status, f'StripeStatus {status}')
        listed = ', '.join(edge_ids) if edge_ids else 'the contour'
        radius_mm = float(size_mm or 0.0)
        raise FeatureBuildError(
            f"'{node.name}': OpenCASCADE could not fillet the "
            f"{n_edges} edges of {selector!r} at radius "
            f"{radius_mm:g} mm, and reports no reason beyond failure. "
            f"Try a smaller radius: the usual cause is one larger "
            f"than the shorter of the two faces meeting at an edge, or "
            f"neighbouring rounds whose surfaces would intersect. "
            f"Faulty contour: {listed} at {radius_mm:g} mm, "
            f"StripeStatus {status_name}.",
            feature=node.name,
            stripe_status=status,
            edge_ids=tuple(edge_ids),
            values=params.get('radius_si'),
        )

    def _build_two_radius_fillet(
            self, node, selector, solid, edges, r_start_mm, r_end_mm):
        """OCC's S-shaped ``Add(R1, R2, E)`` law on one named edge.

        Sentences print the stored ends ``r_start`` / ``r_end`` and the
        lex-min start point, never the OCC-aligned ``R1`` / ``R2``.
        Refusal order: closed edge (before ``Add``), then ``Add``, then
        tangent chain, then two adjacent faces, then face-fit, then
        ``Build``, then exception / ``IsDone``, then ``BRepCheck``.
        """
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.BRepFilletAPI import BRepFilletAPI_MakeFillet
        from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
        from OCC.Core.TopExp import topexp
        from OCC.Core.TopTools import TopTools_IndexedDataMapOfShapeListOfShape

        import math

        name = node.name
        if len(edges) != 1:
            edge = edges[0] if edges else None
            raise FeatureBuildError(
                _two_radius_one_edge_sentence(
                    name, r_start_mm, r_end_mm, selector, edge))
        if not math.isfinite(r_end_mm) or r_end_mm <= 0.0:
            raise FeatureBuildError(
                _two_radius_build_fail_sentence(
                    name, r_start_mm, r_end_mm, selector, edges[0],
                    'the stored end radius must be a finite positive length'))
        for edge in edges:
            if _two_radius_edge_is_closed(edge):
                raise FeatureBuildError(
                    _two_radius_closed_sentence(
                        name, r_start_mm, r_end_mm, selector, edge))

        builder = BRepFilletAPI_MakeFillet(solid)
        aligned = []
        try:
            for edge in edges:
                r1_mm, r2_mm = _align_two_radius_to_first_vertex(
                    edge, r_start_mm, r_end_mm)
                builder.Add(r1_mm, r2_mm, edge)
                aligned.append((edge, r1_mm, r2_mm))
        except FeatureBuildError:
            raise
        except Exception as exc:
            raise FeatureBuildError(
                _two_radius_build_fail_sentence(
                    name, r_start_mm, r_end_mm, selector, edges[0],
                    f'{type(exc).__name__}: {exc}')
            ) from exc

        for edge, r1_mm, r2_mm in aligned:
            n_contour = fillet_contour_n_edges(builder, edge)
            if n_contour < 1:
                raise FeatureBuildError(
                    _consumed_edge_sentence(name, selector),
                    feature=name)
            if n_contour > 1:
                raise FeatureBuildError(
                    _two_radius_tangent_sentence(
                        name, r_start_mm, r_end_mm, selector, edge))

        ancestors = TopTools_IndexedDataMapOfShapeListOfShape()
        topexp.MapShapesAndAncestors(
            solid, TopAbs_EDGE, TopAbs_FACE, ancestors)
        for edge, r1_mm, r2_mm in aligned:
            faces = ancestors.FindFromKey(edge)
            if faces.Size() != 2:
                raise FeatureBuildError(
                    _two_radius_two_faces_sentence(
                        name, r_start_mm, r_end_mm, selector, edge))
            face_a, face_b = faces.First(), faces.Last()
            _refuse_two_radius_if_not_planar(
                name, r_start_mm, r_end_mm, selector, edge, face_a, face_b)
            step_attr(
                '_refuse_two_radius_if_unfit',
                _refuse_two_radius_if_unfit,
            )(
                name, r_start_mm, r_end_mm, selector, edge,
                face_a, face_b, r1_mm, r2_mm)

        try:
            builder.Build()
        except Exception as exc:
            raise FeatureBuildError(
                _two_radius_build_fail_sentence(
                    name, r_start_mm, r_end_mm, selector, edges[0],
                    f'{type(exc).__name__}: {exc}')
            ) from exc

        if not builder.IsDone():
            raise FeatureBuildError(
                _two_radius_build_fail_sentence(
                    name, r_start_mm, r_end_mm, selector, edges[0],
                    'it reports no reason beyond failure'))

        shape = builder.Shape()
        if shape is None or shape.IsNull():
            raise FeatureBuildError(
                _two_radius_build_fail_sentence(
                    name, r_start_mm, r_end_mm, selector, edges[0],
                    'it reports no reason beyond failure'))
        try:
            valid = bool(BRepCheck_Analyzer(shape).IsValid())
        except Exception as exc:
            raise FeatureBuildError(
                _two_radius_build_fail_sentence(
                    name, r_start_mm, r_end_mm, selector, edges[0],
                    f'{type(exc).__name__}: {exc}')
            ) from exc
        if not valid:
            raise FeatureBuildError(
                _two_radius_brepcheck_sentence(
                    name, r_start_mm, r_end_mm, selector, edges[0]))
        return shape


    # ── Seed-shape cache (for pattern propagation) ───────────────────────────
    #
    # Patterns need the seed feature's shape in isolation (the standalone
    # extrude/revolve/sweep result), not the accumulator state after the
    # seed has been fused or cut. The evaluator caches each per-feature
    # shape here as the feature is evaluated, so the pattern dispatch can
    # look it up by name and clone it per instance.

    def _seed_occurrence(self, feature_name: str, node=None):
        """Cache key for one feature occurrence.

        The key is the feature's position in ``_features``. A repeated
        name therefore does not overwrite an earlier seed. A unique
        name still resolves to that one feature, so the shape placed
        under the key is the shape the name lookup has always found.
        ``node`` is the occurrence being cached or read; omitted, the
        name is resolved. A repeated bare name is the first
        occurrence (the build-path rule); it does not raise. Callers
        that have the node pass it, so a pattern of a later
        same-named seed still reads that seed.
        """
        from kenforma.part.feature_names import occurrence_of, resolve_feature

        if node is None:
            node = resolve_feature(self._part, feature_name)
        if node is None:
            return ('name', feature_name)
        index = occurrence_of(self._part, node)
        if index is None:
            return ('name', getattr(node, 'name', feature_name))
        return index

    def _cache_seed_shape(self, feature_name: str, shape, additive: bool,
                          node=None) -> None:
        """Record a feature's standalone shape + whether it's additive.

        Called by every feature dispatch path that produces a shape.
        Lazy-initializes the cache on first call. The cache is keyed
        by occurrence (see :meth:`_seed_occurrence`), not by name.
        """
        cache = getattr(self, '_seed_shapes', None)
        if cache is None:
            cache = {}
            self._seed_shapes = cache
        cache[self._seed_occurrence(feature_name, node)] = (shape, additive)
        if additive:
            from kenforma.geometry.fastening import note_creating_solid
            note_creating_solid(self, feature_name, shape, node=node)

    def _lookup_seed(self, feature_name: str, node=None) -> 'tuple | None':
        """Look up a cached seed shape; returns (shape, additive) or None."""
        cache = getattr(self, '_seed_shapes', None)
        if cache is None:
            return None
        return cache.get(self._seed_occurrence(feature_name, node))

    # ── Patterning a pattern ─────────────────────────────────────────────────

    def _apply_transform(self, shape, trsf, *, copy=False):
        """One ``gp_Trsf`` applied to a shape.

        ``copy=False`` shares the underlying B-rep and only changes
        the location — the pattern path, which is a direct isometry.
        A mirror is an opposite isometry; ``copy=True`` keeps the
        cached seed unmoved so a later pattern of that mirror still
        has the original reflection to clone.
        """
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform

        op = BRepBuilderAPI_Transform(shape, trsf, copy)
        if not op.IsDone():
            raise RuntimeError('pattern instance transform failed')
        if self._lineage is not None:
            self._lineage.propagate_transform(op, shape)
        return op.Shape()

    def _own_placements(self, node, params):
        """Every ``gp_Trsf`` **this** pattern contributes, identity first.

        One entry per instance the pattern's own parameters call for,
        the first being the identity for the seed. Reads the same
        conditions the propagator does, so the two cannot disagree about
        how many instances there are.
        """
        from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec

        from kenforma.geometry._propagation import (
            circular_pattern_angles, linear_pattern_extent,
        )

        out = [gp_Trsf()]                      # identity — the seed

        if node.kind in ('pattern_curve', 'pattern_sketch', 'pattern_fill'):
            return self._driven_placements(node)

        if node.kind == 'pattern_linear':
            count, count_2 = linear_pattern_extent(params)
            if count * count_2 <= 1:
                return out
            step_1 = float(params.get('spacing_si') or 0.0) * 1000.0
            step_2 = float(params.get('spacing_2_si') or 0.0) * 1000.0
            d1 = (_parse_axis_string(params.get('direction', '+X'))
                  if count > 1 else (0.0, 0.0, 0.0))
            d2 = (_parse_axis_string(params.get('direction_2'))
                  if count_2 > 1 else (0.0, 0.0, 0.0))
            for j in range(count_2):
                for i in range(count):
                    if i == 0 and j == 0:
                        continue
                    trsf = gp_Trsf()
                    trsf.SetTranslation(gp_Vec(
                        i * step_1 * d1[0] + j * step_2 * d2[0],
                        i * step_1 * d1[1] + j * step_2 * d2[1],
                        i * step_1 * d1[2] + j * step_2 * d2[2]))
                    out.append(trsf)
            return out

        angles = circular_pattern_angles(params)
        if not angles:
            return out
        if params.get('axis_dir') is not None:
            ax, ay, az = _parse_axis_string(params.get('axis_dir'))
            pt = params.get('axis_point') or (0.0, 0.0, 0.0)
        else:
            ax, ay, az = _parse_axis_string(params.get('axis', 'Z'))
            pt = (0.0, 0.0, 0.0)
        axis = gp_Ax1(
            gp_Pnt(float(pt[0]) * 1000.0,
                   float(pt[1]) * 1000.0,
                   float(pt[2]) * 1000.0),
            gp_Dir(ax, ay, az),
        )
        for _i, theta in angles:
            trsf = gp_Trsf()
            trsf.SetRotation(axis, theta)
            out.append(trsf)
        return out

    def _flatten_pattern(self, node):
        """``(seed_shape, additive, placements)`` for a pattern node.

        **Flattened to the primitive, not stacked on a cached compound**,
        and the choice is the substantive one here.

        A pattern of a pattern used to warn *"seed feature has no cached
        shape — pattern skipped"* and build nothing, because
        ``_cache_seed_shape`` is called only from the extrude, revolve,
        sweep and loft branches. Five shipped parts asked for a 2x2 bolt
        pattern and got two holes
        (``docs/pattern-mirror-audit-2026-09-09.md``).

        The obvious repair — have a pattern cache what *it* built and let
        the outer one clone that — reproduces the defect on the building
        side. A pattern's own contribution is instances 1..n-1; its seed
        belongs to the feature underneath. Cloning that contribution
        gives the outer pattern the (i, j>0) instances and never the
        (i, 0) column, which is exactly the hole the naming side was
        missing too.

        So this walks *down* to the primitive instead, and composes the
        transforms on the way back up. The built set becomes the full
        cross product of every level's instances applied to one primitive
        seed — which is precisely what the identifiers compose to,
        ``BoltPattern.instance_i.RowPattern.instance_j.Cut1``, with
        ``(0, 0)`` the bare seed. Naming and building are then the same
        product of the same factors rather than two constructions that
        have to be argued equal.

        It also keeps the shape cache honest: it still holds only what it
        is documented to hold, one standalone shape per primitive
        feature. Nothing has to decide what a pattern's "shape" is.

        Raises ``FeatureBuildError`` naming the feature when the chain
        does not end at a buildable primitive.
        """
        from kenforma.part.feature_names import resolve_feature

        chain = []
        seen = set()
        current = node
        from kenforma.geometry.pattern_driven import PATTERN_CHAIN_KINDS

        while current is not None and current.kind in PATTERN_CHAIN_KINDS:
            if id(current) in seen:
                raise FeatureBuildError(
                    f"'{node.name}': the pattern chain through "
                    f"'{current.name}' is circular, so it has no seed to "
                    f"build from.")
            seen.add(id(current))
            chain.append(current)
            feat_name = (current.params or {}).get('feature')
            # A unique name resolves to that one feature. A repeated
            # name resolves to the child this pattern was given — the
            # occurrence, not whichever feature last used the name.
            current = (resolve_feature(self._part, feat_name, owner=current)
                       if feat_name else None)

        if current is None:
            raise FeatureBuildError(
                f"'{node.name}': its seed chain names "
                f"{(chain[-1].params or {}).get('feature')!r}, which is not "
                f"a feature in this part, so there is nothing to pattern.")

        seed = self._lookup_seed(current.name, node=current)
        if seed is None:
            raise FeatureBuildError(
                f"'{node.name}': its seed resolves to '{current.name}' "
                f"(kind={current.kind}), which builds no shape, so the "
                f"pattern would place {current.kind!r} instances that are "
                f"not there. A pattern of something kenforma does not "
                f"build is refused rather than silently skipped — half a "
                f"bolt circle exported without complaint is the failure "
                f"this replaces.")

        from OCC.Core.gp import gp_Trsf

        seed_shape, additive = seed
        placements = [gp_Trsf()]                # identity — the seed
        for pattern in reversed(chain):
            own = self._own_placements(pattern, pattern.params or {})
            placements = [outer.Multiplied(inner)
                          for outer in own for inner in placements]
        return seed_shape, additive, placements

    # ── Pattern propagation ──────────────────────────────────────────────────

    def _apply_pattern_linear(self, node, params, current_solid):
        """Build the linear pattern by placing the primitive seed at
        every instance the pattern calls for and fusing/cutting each into
        the accumulator.

        Two-axis patterns (direction_2 / spacing_2 / count_2) and
        patterns *of patterns* are both handled by
        :meth:`_flatten_pattern`, which composes every level's instances
        into one placement list over the primitive seed. Instance (0, 0)
        is the seed itself, already in ``current_solid`` from the earlier
        feature dispatch, so it is skipped here.

        The extent conditions are ``linear_pattern_extent``'s, read
        rather than restated — the third of the three places that used to
        work them out independently, closed for the same reason the
        other two were.

        Additive copies share :meth:`_apply_pattern_copies` with the
        circular path: one multi-tool Fuse (parallel+OBB), pairwise
        fallback on failure or an invalid result.
        """
        seed_shape, additive, placements = self._flatten_pattern(node)
        return self._apply_pattern_copies(
            seed_shape, additive, placements, current_solid)

    def _apply_pattern_circular(self, node, params, current_solid):
        """Build the circular pattern by placing the primitive seed at
        every instance and fusing/cutting each into the accumulator.

        ``angle_rad`` is the *total* sweep in kenforma's API and the
        per-instance step is ``circular_pattern_step``'s — the shared
        definition, because the drawings binder needs the same answer to
        predict where an instance is and used to compute a different one
        for a partial sweep. ``skip`` is ``circular_pattern_skips``', for
        the same reason. Both are read in :meth:`_own_placements`, so a
        nested pattern gets the same answers a top-level one does.

        For ``symmetric=True`` the sweep should be centred on the seed;
        that is not modelled yet and passes through, as before.

        Additive copies share :meth:`_apply_pattern_copies` with the
        linear path: one multi-tool Fuse (parallel+OBB), pairwise
        fallback on failure or an invalid result.
        """
        seed_shape, additive, placements = self._flatten_pattern(node)
        return self._apply_pattern_copies(
            seed_shape, additive, placements, current_solid)

    def _apply_pattern_driven(self, node, params, current_solid):
        """Curve / sketch / fill pattern: flatten then fuse or cut copies."""
        seed_shape, additive, placements = self._flatten_pattern(node)
        return self._apply_pattern_copies(
            seed_shape, additive, placements, current_solid)

    def _driven_placements(self, node):
        """``gp_Trsf`` list for a curve / sketch / fill pattern."""
        from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec

        from kenforma.export._step.errors import FeatureBuildError
        from kenforma.geometry.pattern_driven import driven_pattern_placements

        try:
            specs = driven_pattern_placements(self._part, node)
        except ValueError as exc:
            raise FeatureBuildError(str(exc)) from exc
        out = []
        for spec in specs:
            trsf = gp_Trsf()
            dx, dy, dz = spec.translation_si
            if spec.axis is not None and abs(spec.angle) > 1e-15:
                origin = spec.origin_si
                rot = gp_Trsf()
                rot.SetRotation(
                    gp_Ax1(
                        gp_Pnt(origin[0] * 1000.0,
                               origin[1] * 1000.0,
                               origin[2] * 1000.0),
                        gp_Dir(*spec.axis),
                    ),
                    spec.angle,
                )
                trans = gp_Trsf()
                trans.SetTranslation(gp_Vec(
                    dx * 1000.0, dy * 1000.0, dz * 1000.0))
                trsf = trans.Multiplied(rot)
            else:
                trsf.SetTranslation(gp_Vec(
                    dx * 1000.0, dy * 1000.0, dz * 1000.0))
            out.append(trsf)
        if not out:
            out = [gp_Trsf()]
        return out

    def _apply_pattern_copies(self, seed_shape, additive, placements,
                              current_solid):
        """Place every non-seed instance and fuse or cut it into the solid.

        ``copy=True``: a boolean still has to intersect each
        instance. Shared TShape is not proven safe under BOPAlgo.
        Display and STEP assembly export use ``copy=False``.
        #2668: ``_face_geom_surface`` once applied the location twice
        (θ read as 2θ); it now applies it once. This path does not
        fix a new 2θ bug. ``occ_face_attrs`` keys the composed
        location so six located vanes are six cache stations.
        Boolean inputs stay deep copies.

        Additive copies whose cheap AABBs are pairwise disjoint
        fuse among themselves first, then one union with the
        current solid (hub + seed). That hub union keeps only
        the volume floor and ceiling; inclusion is per clone
        (Common of the wheel and the ring hangs). Overlapping
        copies stay on one ``_fuse_many`` of the current solid
        plus every clone. Each of those fuses is one multi-tool
        ``BRepAlgoAPI_Fuse`` (``SetRunParallel`` / ``SetUseOBB`` /
        ``SetNonDestructive``, history on). Cut copies use one
        multi-tool ``BRepAlgoAPI_Cut`` when the tool AABBs are
        pairwise disjoint. Failure or a ``BRepCheck``-invalid
        result falls back to pairwise ``_fuse_parallel`` or one
        ``_cut`` per instance. See
        :mod:`kenforma.export._pattern_boolean`.
        """
        from kenforma.export._pattern_boolean import (
            cut_pattern_copies,
            tool_aabbs_pairwise_disjoint,
        )

        clone_trsfs = placements[1:]
        clones = [
            self._apply_transform(seed_shape, trsf, copy=True)
            for trsf in clone_trsfs
        ]
        if additive:
            previous = getattr(self, '_fuse_copy_placements', None)
            try:
                if not clones:
                    return current_solid
                if len(clones) == 1:
                    self._fuse_copy_placements = None
                    return self._fuse(current_solid, clones[0])
                if tool_aabbs_pairwise_disjoint(clones):
                    self._fuse_copy_placements = clone_trsfs[1:]
                    ring = self._fuse_many(clones[0], clones[1:])
                    self._fuse_copy_placements = None
                    fused = self._native_boolean(
                        'fuse', current_solid, ring, inclusion=False)
                    self._validate_boolean_result(
                        'fuse', fused, current_solid, *clones,
                        placements=clone_trsfs)
                    return fused
                self._fuse_copy_placements = clone_trsfs
                return self._fuse_many(current_solid, clones)
            finally:
                self._fuse_copy_placements = previous
        return cut_pattern_copies(self, current_solid, clones)

    # ── Mirror ───────────────────────────────────────────────────────────────

    def _mirror_trsf(self, params):
        """``gp_Trsf`` reflecting through the feature's plane.

        A principal plane, an offset of one, or a stored frame (a
        datum or face plane at any angle). Origin is SI metres on the
        node and millimetres in OCC, the same conversion the pattern
        path uses for spacing.
        """
        from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf

        from kenforma.geometry._propagation import mirror_plane_frame

        try:
            origin_si, normal = mirror_plane_frame(params)
        except ValueError as exc:
            raise FeatureBuildError(
                f"mirror plane is not a principal XY/XZ/YZ plane "
                f"({exc}). A face used as a plane is not built in "
                f"this slice — name a reference plane, or an "
                f"offset of one."
            ) from exc

        origin = tuple(float(c) * 1000.0 for c in origin_si)
        trsf = gp_Trsf()
        trsf.SetMirror(gp_Ax2(gp_Pnt(*origin), gp_Dir(*normal)))
        return trsf

    def _seed_placements(self, seed_node, feature_name):
        """``(seed_shape, additive, placements)`` for a mirror's seed.

        A pattern seed is flattened the same way a nested pattern is,
        so a mirror of a hole row reflects every instance including
        the seed. A primitive seed is the cached standalone shape
        with the identity placement. A seed that builds no shape
        raises rather than reflecting nothing.
        """
        from OCC.Core.gp import gp_Trsf

        from kenforma.geometry.pattern_driven import PATTERN_CHAIN_KINDS

        if seed_node is not None and seed_node.kind in PATTERN_CHAIN_KINDS:
            return self._flatten_pattern(seed_node)

        seed = self._lookup_seed(feature_name, node=seed_node)
        if seed is None:
            kind = seed_node.kind if seed_node is not None else 'missing'
            return None, None, kind
        seed_shape, additive = seed
        return seed_shape, additive, [gp_Trsf()]

    def _apply_mirror(self, node, params, current_solid):
        """Reflect the seed through a principal plane and fuse or cut.

        The mirrored copies are cached as this feature's own seed so a
        later pattern of the mirror has a shape to place — the same
        cache contract extrude / revolve / sweep / loft already keep.
        """
        feat_name = params.get('feature')
        if not feat_name:
            raise FeatureBuildError(
                f"'{node.name}': a mirror has no feature to copy, so "
                f"there is nothing to build."
            )

        from kenforma.part.feature_names import resolve_feature

        seed_node = resolve_feature(self._part, feat_name, owner=node)
        seed_shape, additive, placements = self._seed_placements(
            seed_node, feat_name)
        if seed_shape is None:
            kind = placements
            raise FeatureBuildError(
                f"'{node.name}': its seed {feat_name!r} "
                f"(kind={kind}) builds no shape, so the mirror would "
                f"place a {kind!r} that is not there. A mirror of "
                f"something kenforma does not build is refused rather "
                f"than silently skipped."
            )

        try:
            reflect = self._mirror_trsf(params)
        except FeatureBuildError as exc:
            raise FeatureBuildError(f"'{node.name}': {exc}") from exc

        mirrored = None
        for placement in placements:
            clone = self._apply_transform(
                seed_shape, reflect.Multiplied(placement), copy=True)
            mirrored = (clone if mirrored is None
                        else self._fuse(mirrored, clone))
            current_solid = (self._fuse(current_solid, clone) if additive
                             else self._cut(current_solid, clone))

        if mirrored is not None:
            self._cache_seed_shape(node.name, mirrored, additive=additive, node=node)
        return current_solid

    # ── Boolean helpers ──────────────────────────────────────────────────────

    def _apply_boolean(self, node, current_solid):
        """Fuse / Cut / Common the named operand seed solids.

        Sequential extrudes already fuse into ``current_solid``. A
        public boolean names *those seeds*, not the accumulator, so
        ``difference(A, B)`` is A − B even though the walk has already
        unioned A and B. The result replaces the accumulator and is
        cached as this feature's own seed so a later boolean or
        pattern can reuse it.

        Decision 9's warn-and-write stub is revoked: a missing seed,
        a cut used as a body, fewer than two operands, an OCC
        failure, or a result with no solid volume raises
        :class:`FeatureBuildError` rather than writing the solid as
        it stood before the op. ``merge=False`` compounds the
        operand seeds with no Fuse — volume is the operand sum;
        overlap is not removed. A Difference whose seed is that
        compound raises rather than cutting it. Union, Difference,
        and Intersection of an imported (S1) body use the stored
        import shape. A boolean of an import that fails (BOPAlgo
        error, ``BRepCheck``-invalid, no solid, or a
        volume-inconsistent result) raises
        :class:`BooleanBuildError` after one ``SetFuzzyValue(1e-6)``
        retry. Volume bounds run inside each imported attempt so a
        failure is ``invalid_result`` and the retry applies.
        """
        from kenforma.geometry._propagation import boolean_operand_names

        params = node.params or {}
        names = boolean_operand_names(node)
        from kenforma.part.active import active_feature_nodes
        active_ids = {id(item) for item in active_feature_nodes(self._part)}
        if len(names) < 2:
            raise FeatureBuildError(
                f"'{node.name}': a {node.kind} needs at least two solid "
                f"operands, and this feature names {len(names)}. This "
                f"refuses rather than inventing a body or skipping the "
                f"op."
            )
        if node.kind == 'intersection' and len(names) != 2:
            raise FeatureBuildError(
                f"'{node.name}': {node.kind} takes exactly two solid "
                f"operands, and this feature names {len(names)}."
            )

        shapes = []
        imported_indices = []
        for feat_name in names:
            from kenforma.part.feature_names import resolve_feature

            seed_node = resolve_feature(self._part, feat_name, owner=node)
            # A union that still has two bodies leaves the suppressed
            # one out. The active walk already recorded the omit.
            # Difference and intersection are not in this loop when
            # an operand is inactive: the walk skipped them.
            if seed_node is not None and id(seed_node) not in active_ids:
                continue
            if (seed_node is not None
                    and seed_node.kind == 'union'
                    and (seed_node.params or {}).get('merge') is False
                    and not (node.kind == 'union'
                             and params.get('merge') is False)):
                # Difference, intersection, and merge=True union
                # cannot take the compound as a seed. A later
                # merge=False union is still a follow-on and is
                # refused by the central guard; this pin is the
                # operand path.
                raise FeatureBuildError(
                    _MULTIBODY_UNION_NEEDS_ONE.format(
                        name=node.name, kind=node.kind)
                )
            if seed_node is not None and seed_node.kind == 'import_step':
                index, imported_shape = self._imported_operand_shape(
                    node, feat_name, seed_node)
                self._require_imported_operand_solid(
                    node, feat_name, imported_shape)
                shapes.append(imported_shape)
                imported_indices.append(index)
                continue
            seed_shape, additive, placements = self._seed_placements(
                seed_node, feat_name)
            if seed_shape is None:
                kind = placements
                raise FeatureBuildError(
                    f"'{node.name}': operand {feat_name!r} "
                    f"(kind={kind}) builds no solid, so the {node.kind} "
                    f"would operate on a {kind!r} that is not there. "
                    f"This refuses rather than skipping the boolean."
                )
            if additive is False:
                raise FeatureBuildError(
                    f"'{node.name}': operand {feat_name!r} is a cut, "
                    f"not a solid body. {node.kind} takes solids; use "
                    f"cut_extrude / cut_revolve / cut_sweep to subtract "
                    f"a profile, or pass two additive features."
                )
            combined = None
            for placement in placements:
                clone = self._apply_transform(
                    seed_shape, placement, copy=True)
                combined = (clone if combined is None
                            else self._fuse(combined, clone))
            shapes.append(combined)

        if node.kind == 'union' and len(shapes) < 2:
            raise FeatureBuildError(
                f"'{node.name}': a union needs at least two solid "
                f"operands that are still active, and {len(shapes)} "
                f"remain. This refuses rather than inventing a body."
            )
        if node.kind == 'intersection' and len(shapes) != 2:
            raise FeatureBuildError(
                f"'{node.name}': {node.kind} takes exactly two solid "
                f"operands, and {len(shapes)} are still active."
            )
        if node.kind == 'difference' and len(shapes) < 2:
            raise FeatureBuildError(
                f"'{node.name}': a difference needs a base and at "
                f"least one tool that are still active, and "
                f"{len(shapes)} remain. This refuses rather than "
                f"inventing a body."
            )

        if node.kind == 'union' and params.get('merge') is False:
            result = self._compound_union(node, shapes)
        elif imported_indices:
            result = self._boolean_imported_operands(node, names, shapes)
        else:
            try:
                if node.kind == 'union':
                    result = shapes[0]
                    for extra in shapes[1:]:
                        result = self._fuse(result, extra)
                elif node.kind == 'difference':
                    result = shapes[0]
                    for tool_shape in shapes[1:]:
                        result = self._cut(result, tool_shape)
                else:
                    result = self._common(shapes[0], shapes[1])
            except FeatureBuildError:
                raise
            except Exception as exc:
                raise FeatureBuildError(
                    f"'{node.name}': {node.kind} failed: "
                    f"{type(exc).__name__}: {exc}. Raised as a build "
                    f"error rather than a warning because a boolean that "
                    f"does not happen must never pass for one that did."
                ) from exc
            self._require_boolean_solid(node, result)
        self._cache_seed_shape(node.name, result, additive=True, node=node)
        if imported_indices:
            self._consume_imported_operands(
                imported_indices, node.name, kind=node.kind)
        return result

    def _imported_operand_shape(self, node, feat_name, seed_node):
        """``(index, shape)`` of an imported boolean operand.

        Union, Difference, and Intersection all look the stored
        import up here. The stored shape is the live import — a
        prior fillet, chamfer, or import-only cut already edited
        it in place, the same slot S1 native-ops write.
        """
        from kenforma.geometry.step_import import imported_feature_nodes

        nodes = imported_feature_nodes(self._part)
        want = getattr(seed_node, 'name', None)
        for index, imported in enumerate(nodes):
            if imported.name != want:
                continue
            if index >= len(self._imported_shapes):
                raise FeatureBuildError(
                    f"'{node.name}': operand {feat_name!r} is an imported "
                    f"body that has not been read yet. Move the "
                    f"{node.kind} after the import."
                )
            shape = self._imported_shapes[index]
            if shape is None:
                self._refuse_consumed_import(
                    node, index, feat_name=feat_name)
            return index, shape
        raise FeatureBuildError(
            f"'{node.name}': operand {feat_name!r} is an imported "
            f"body but no matching foreign solid is in the tree at "
            f"this point."
        )

    def _require_imported_operand_solid(self, node, feat_name, shape) -> None:
        """Refuse an imported operand that is a shell, not a solid.

        A public boolean promises a solid. A closed or open shell
        can still report a VolumeProperties mass and one or more
        faces, so ``_require_boolean_solid`` would let it through.
        Import-only ``cut_extrude`` on a shell import is unchanged
        (existing S1 behaviour, not this guard).
        """
        if self._imported_shape_solid_count(shape) < 1:
            raise FeatureBuildError(
                f"'{node.name}': operand {feat_name!r} is an imported "
                f"shell, not a solid. {node.kind} needs a solid body. "
                f"This refuses rather than writing a shelled part."
            )

    @staticmethod
    def _imported_shape_solid_count(shape) -> int:
        """How many ``TopAbs_SOLID`` children ``shape`` carries."""
        if shape is None:
            return 0
        try:
            if shape.IsNull():
                return 0
        except Exception:
            return 0
        from OCC.Core.TopAbs import TopAbs_SOLID
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        seen = TopTools_IndexedMapOfShape()
        walk = TopExp_Explorer(shape, TopAbs_SOLID)
        while walk.More():
            seen.Add(walk.Current())
            walk.Next()
        return int(seen.Size())

    def _refuse_consumed_import(self, node, index, *,
                                face_id=None, feat_name=None) -> None:
        """Raise: this slot was already used by a public boolean."""
        from kenforma.geometry.step_import import imported_feature_nodes

        by = self._imported_consumed_by.get(index)
        kind = self._imported_consumed_kind.get(index, 'difference')
        who = feat_name
        if who is None:
            nodes = imported_feature_nodes(self._part)
            if 0 <= index < len(nodes):
                who = nodes[index].name
        who = who or 'import'
        extra = f' ({face_id})' if face_id else ''
        if by:
            raise FeatureBuildError(
                f"'{node.name}': {kind} {by!r} consumed the import "
                f"{who!r}{extra}. Name that {kind}, not the import."
            )
        raise FeatureBuildError(
            f"'{node.name}': a {kind} consumed the import "
            f"{who!r}{extra}. Name that {kind}, not the import."
        )

    def _consume_imported_operands(self, indices, by_name: str,
                                   kind: str = 'difference') -> None:
        """Drop imported operands a public boolean already used.

        The boolean result replaces the accumulator. Leaving the
        pre-boolean foreign solid in ``_imported_shapes`` would
        compound it back on at the end of the walk — the export
        would be the imported body plus the boolean, not the
        boolean. Slots stay so later imports keep their index.
        Later import-only helpers that read a consumed slot refuse
        rather than silently skipping it.
        """
        for index in indices:
            if 0 <= index < len(self._imported_shapes):
                self._imported_shapes[index] = None
                self._imported_consumed_by[index] = by_name
                self._imported_consumed_kind[index] = kind

    def _require_boolean_solid(self, node, shape) -> None:
        """Refuse an empty or faceless boolean result.

        OCC Common of disjoint solids is done and empty. Fuse / Cut
        can also return a shape whose volume is noise. Either would
        export as a successful STEP of a different part.
        """
        if shape is None:
            raise FeatureBuildError(
                f"'{node.name}': {node.kind} produced no shape."
            )
        try:
            if shape.IsNull():
                raise FeatureBuildError(
                    f"'{node.name}': {node.kind} produced a null shape."
                )
        except FeatureBuildError:
            raise
        except Exception:
            pass

        volume = self._solid_volume(shape)
        if volume <= _CUT_VOLUME_EPS_MM3:
            raise FeatureBuildError(
                f"'{node.name}': {node.kind} produced no solid volume "
                f"({volume:.6f} mm3). The operands do not overlap, or "
                f"the operation is empty. This refuses rather than "
                f"exporting an empty part."
            )

        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        seen = TopTools_IndexedMapOfShape()
        walk = TopExp_Explorer(shape, TopAbs_FACE)
        while walk.More():
            seen.Add(walk.Current())
            walk.Next()
        if seen.Size() < 1:
            raise FeatureBuildError(
                f"'{node.name}': {node.kind} produced a shape with no "
                f"faces, so there is no B-rep to export."
            )

    def _boolean_imported_operands(self, node, names, shapes):
        """Fuse / Cut / Common when at least one operand is imported.

        First ``Build`` is exact. A failure retries once at
        :data:`_BOOLEAN_FUZZY_TOLERANCE_MM`. A valid fuzzy solid is
        kept and recorded on ``self._warnings``. A second failure
        raises :class:`BooleanBuildError` (chained from the retry
        cause) and writes no STEP. Multi-solid imports are
        self-fused to true material first.
        """
        shapes = self._prepare_imported_boolean_shapes(node, names, shapes)
        result, failure, first_error, first_warns = (
            self._try_imported_boolean(node.kind, shapes))
        if failure is None:
            self._warnings.extend(first_warns)
            return result
        result, failure, retry_error, retry_warns = (
            self._try_imported_boolean(
                node.kind, shapes, fuzzy=_BOOLEAN_FUZZY_TOLERANCE_MM))
        if failure is None:
            # Only the kept attempt. Discarded first-attempt
            # HasWarnings must not appear on a successful export.
            self._warnings.extend(retry_warns)
            self._warnings.append(
                f"'{node.name}': {node.kind} of imported operands "
                f"built only with SetFuzzyValue("
                f"{_BOOLEAN_FUZZY_TOLERANCE_MM}) mm"
            )
            return result
        reason = _classify_imported_boolean_reason(shapes, failure)
        if first_error is not None and retry_error is not None:
            if getattr(retry_error, '__cause__', None) is None:
                try:
                    retry_error.__cause__ = first_error
                except TypeError:
                    pass
        cause = retry_error if retry_error is not None else first_error
        raise BooleanBuildError(
            _boolean_build_error_message(
                node.name, node.kind, names, reason),
            op=node.kind,
            operands=names,
            reason=reason,
            first_error=first_error,
            retry_error=retry_error,
        ) from cause

    def _try_imported_boolean(self, kind, shapes, fuzzy=None):
        """``(shape, None, None)`` or ``(None, reason, cause)``.

        BOPAlgo errors, a ``BRepCheck``-invalid result, a result
        with no solid, and (for Difference) the cut volume bounds
        are failures. A result larger than the base, or one that
        removed more than the tool, is ``invalid_result`` so the
        fuzzy retry runs. The cause is the OCC exception or a
        ``RuntimeError`` that names the check. A warning on a
        valid solid with volume is not — the 15a through-cut can
        warn on coplanar caps and still write the subtracted solid.

        Union, Difference, and Intersection of an import all run
        here: the same retry + ``BooleanBuildError`` path.

        Difference takes N tools: the Cut takes every shape in
        ``shapes[1:]`` (a list, including length 1, or any
        iterable of tools) and the volume bounds use the summed
        tool volume. Union volume bounds use the largest operand
        and the sum; Intersection cannot exceed the smaller
        operand.

        The fourth value is this attempt's ``HasWarnings`` lines.
        The caller keeps them only when this attempt is the one
        that is exported.
        """
        attempt_warnings = []
        try:
            if kind == 'union':
                result = shapes[0]
                for extra in shapes[1:]:
                    result = self._boolean_op(
                        'union', result, extra, fuzzy,
                        warnings=attempt_warnings)
            elif kind == 'difference':
                result = self._boolean_op(
                    'difference', shapes[0], shapes[1:], fuzzy,
                    warnings=attempt_warnings)
            else:
                result = self._boolean_op(
                    'intersection', shapes[0], shapes[1], fuzzy,
                    warnings=attempt_warnings)
        except FeatureBuildError:
            raise
        except Exception as exc:
            return None, 'invalid_result', exc, attempt_warnings

        if result is None:
            return None, 'empty_result', RuntimeError(
                f'BRepAlgoAPI {kind} returned no shape'), attempt_warnings
        try:
            if result.IsNull():
                return None, 'empty_result', RuntimeError(
                    f'BRepAlgoAPI {kind} returned a null shape'), attempt_warnings
        except Exception as exc:
            return None, 'invalid_result', exc, attempt_warnings
        if not self._shape_is_valid(result):
            return None, 'invalid_result', RuntimeError(
                f'BRepAlgoAPI {kind} produced a BRepCheck-invalid result'
            ), attempt_warnings
        volume = self._solid_volume(result)
        if volume < 0.0:
            return None, 'invalid_result', RuntimeError(
                f'BRepAlgoAPI {kind} produced a negative volume'
            ), attempt_warnings
        if volume <= _CUT_VOLUME_EPS_MM3:
            return None, 'empty_result', RuntimeError(
                f'BRepAlgoAPI {kind} produced no solid volume'
            ), attempt_warnings
        if self._imported_shape_solid_count(result) < 1:
            return None, 'empty_result', RuntimeError(
                f'BRepAlgoAPI {kind} produced no solid'), attempt_warnings
        vol_fail = self._imported_boolean_volume_failure(
            kind, volume, shapes)
        if vol_fail is not None:
            return None, 'invalid_result', vol_fail, attempt_warnings
        return result, None, None, attempt_warnings

    def _imported_cut_volume_failure(self, kind, volume, base, tools):
        """``RuntimeError`` when an imported Cut fails the #2867 bounds.

        ``tools`` is the tool sequence. The over-removal bound uses
        the summed tool volume so a multi-tool imported Difference
        is not false-refused when each tool alone would look too
        large.         The sum is loose when tools overlap each other or
        extend outside the base: it detects gross over-removal, not
        exact removal. One tool keeps the #3223 message byte-identical.
        ``tools`` may be a list / tuple (including ``shapes[1:]``
        of length 1), any other iterable, or a single shape.

        Same two inequalities as ``_validate_boolean_volumes`` for
        ``cut``, except the native path's overshoot slack is
        ``max(tol, 1e-6·|V_base|)`` for GProp noise on a
        flange-sized solid. Raised as ``invalid_result`` so the
        imported retry path applies. Native cuts still refuse via
        ``_validate_boolean_result`` / ``FeatureBuildError``.
        """
        tools = _as_boolean_tools(tools)
        v_base = self._solid_volume(base)
        v_tools = sum(self._solid_volume(t) for t in tools)
        tol = self._boolean_volume_tol(volume, v_base, v_tools)
        if volume > v_base + tol:
            return RuntimeError(
                f'BRepAlgoAPI {kind} volume {volume:.3f} mm3 is larger '
                f'than the base {v_base:.3f} mm3. The operation is '
                f'volume-inconsistent.'
            )
        if volume + tol < v_base - v_tools:
            if len(tools) == 1:
                tool_phrase = f'the tool {v_tools:.3f} mm3'
            else:
                tool_phrase = f'the {len(tools)} tools {v_tools:.3f} mm3'
            return RuntimeError(
                f'BRepAlgoAPI {kind} volume {volume:.3f} mm3 removed '
                f'more than {tool_phrase} from the '
                f'base {v_base:.3f} mm3. The operation is '
                f'volume-inconsistent.'
            )
        return None

    _boolean_op = staticmethod(run_boolean_op)

    def _boolean_feature_prefix(self) -> str:
        """``'{name}': `` for the in-flight feature, or empty."""
        name = getattr(self._part, '_building_feature', None)
        if name:
            return f"'{name}': "
        return ''

    def _refuse_boolean(self, message: str) -> None:
        """Raise :class:`FeatureBuildError` naming the in-flight feature."""
        raise FeatureBuildError(f"{self._boolean_feature_prefix()}{message}")

    @staticmethod
    def _boolean_volume_tol(*volumes: float) -> float:
        """Absolute mm³ slack for a volume-consistency compare.

        ``_CUT_VOLUME_EPS_MM3`` is the floor. A large operand also
        gets a relative 1e-9 of its scale so OCC's volume integral
        on a flange-sized solid is not a false refuse.
        """
        scale = max((abs(v) for v in volumes), default=0.0)
        return max(_CUT_VOLUME_EPS_MM3, 1e-9 * scale)

    @staticmethod
    def _raw_common(a, b):
        """Common without validating — used only to test inclusion."""
        if a is None or b is None:
            return None
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common

        try:
            op = BRepAlgoAPI_Common(a, b)
            setter = getattr(op, 'SetNonDestructive', None)
            if callable(setter):
                setter(True)
            op.Build()
            if not op.IsDone():
                return None
            shape = op.Shape()
        except Exception:
            return None
        if shape is None:
            return None
        try:
            if shape.IsNull():
                return None
        except Exception:
            return None
        return shape

    def _validate_boolean_result(
            self, op_name, result, *operands, inclusion=True,
            placements=None, valid=None) -> None:
        """Refuse an invalid or volume-inconsistent boolean solid.

        ``valid`` is the BRepCheck the caller already ran. ``True``
        skips a second ``BRepCheck_Analyzer``. ``False`` refuses.
        ``None`` (the default) runs the analyzer here.

        ``evaluate`` would otherwise swallow a ``RuntimeError`` from
        ``IsDone`` and keep the previous accumulator — a loft that
        overshoots its end section then fuses with a box can silently
        return that box. BRepCheck plus a volume check against the
        operands raise :class:`FeatureBuildError` instead.

        Fuse cannot shrink below the largest operand or invent
        material past the sum. Smaller operands are checked for
        drop when the result did not grow by the sum of those
        volumes — a contained vane is still checked, and a
        disjoint add that grew by every tool is not. Growth from
        sibling tools does not excuse a dropped copy: three
        disjoint tools of volume V with a result that grew by 2V
        still get a per-operand check. The largest operand is
        never Common'd with the result (that intersection is the
        result, and the operand cannot have been dropped once
        the volume floor held — the Common is wasted cost).
        Inclusion is a cheap solid classifier on interior sample
        points, every raw operand vertex IN or ON the result, a
        refuse-only triangulation of a copy of the operand, and
        the operand AddOptimal AABB inside the result's. Mesh
        runs before box-accept so a ThruSections mid-station
        bulge (x=6) is cheap-False. Common then refuses that
        bulge (retains ~6 of 8 mm³). A guided loft (pipe-shell)
        mesh node can classify OUT of a BRepCheck-valid fuse
        whose Common still retains the full operand — cheap
        False is not a refuse; Common decides. Cheap True still
        skips Common.

        A ``_fuse_many`` fold keeps only the volume floor and
        ceiling on each pairwise call (``inclusion=False``) and
        runs one per-operand inclusion pass after the fold
        against the final solid (``base, *live``). Cut cannot
        grow the base or remove more than the summed tools.
        Common cannot exceed the smaller operand.
        """
        if result is None:
            self._refuse_boolean(
                f"boolean {op_name} produced no shape."
            )
        try:
            if result.IsNull():
                self._refuse_boolean(
                    f"boolean {op_name} produced a null shape."
                )
        except FeatureBuildError:
            raise
        except Exception:
            self._refuse_boolean(
                f"boolean {op_name} produced a shape that cannot be read."
            )

        if valid is False or (
                valid is None and not self._shape_is_valid(result)):
            self._refuse_boolean(
                f"boolean {op_name} produced an invalid solid "
                f"(BRepCheck_Analyzer reports it invalid). This refuses "
                f"rather than exporting a silently broken boolean."
            )

        live = [op for op in operands if op is not None]
        cache = _FuseCallCache(
            tools=live[1:] if placements is not None else None,
            placements=placements,
        )
        previous_cache = getattr(self, '_fuse_call_cache', None)
        self._fuse_call_cache = cache
        try:
            self._validate_boolean_volumes(
                op_name, result, live, inclusion=inclusion)
        finally:
            cache.clear()
            self._fuse_call_cache = previous_cache

    def _validate_boolean_volumes(
            self, op_name, result, live, *, inclusion=True) -> None:
        """Volume floor/ceiling, then optional per-operand inclusion.

        The Common fallback treats a retained volume within 5 % of
        the operand (or ``_boolean_volume_tol``, whichever is
        larger) as kept. OCC Common on a shared face routinely
        loses a couple of percent to boolean vertex tolerance;
        5 % sits above that noise and below a real dropped
        sibling (the 8 mm³ tool next to a 1000 mm³ body, or the
        24 % loft bulge). A failed Common probe is not reported
        as a drop — the probe itself did not run.
        """
        volumes = [self._cached_solid_volume(op) for op in live]
        v_result = self._cached_solid_volume(result)
        if not volumes:
            return
        tol = self._boolean_volume_tol(v_result, *volumes)

        if op_name == 'fuse':
            largest = max(volumes)
            total = sum(volumes)
            if v_result + tol < largest:
                self._refuse_boolean(
                    f"boolean fuse volume {v_result:.3f} mm3 is smaller "
                    f"than its largest operand {largest:.3f} mm3. The "
                    f"operation is volume-inconsistent and refuses "
                    f"rather than exporting a silently shortened solid."
                )
            if v_result > total + tol:
                self._refuse_boolean(
                    f"boolean fuse volume {v_result:.3f} mm3 exceeds "
                    f"the sum of its operands {total:.3f} mm3. The "
                    f"operation is volume-inconsistent."
                )
            if not inclusion:
                return
            # Skip the largest operand: Common(result, largest) is
            # the result (or a no-op) whenever the fuse held.
            # Skip the rest only when growth covers every smaller
            # operand. Per-operand "grew by this volume" is wrong
            # with siblings: two kept disjoint tools look like
            # they paid for a third that was dropped.
            largest_i = volumes.index(largest)
            smaller_vols = [
                vol for i, vol in enumerate(volumes)
                if i != largest_i and vol > tol
            ]
            growth = v_result - largest
            if self._fuse_growth_covers(
                    growth, smaller_vols, tol, hub=live[largest_i]):
                return
            conserved = self._pattern_copy_volume_conserved(
                result, live, volumes, largest_i, v_result, tol)
            if conserved is True:
                return
            # False: Common only. None: cheap then Common (dense).
            skip_cheap = conserved is False
            use_dense = conserved is None
            classifier = None if skip_cheap else self._solid_classifier(result)
            result_box = None if skip_cheap else self._bbox_corners_mm(result)
            for i, (operand, vol) in enumerate(zip(live, volumes)):
                if i == largest_i or vol <= tol:
                    continue
                if skip_cheap:
                    included = False
                else:
                    included = self._operand_inside_result(
                        result, operand,
                        classifier=classifier, result_box=result_box,
                        dense=use_dense, base=live[largest_i])
                if included is True:
                    continue
                drop_tol = max(tol, 0.05 * vol)
                retained = self._inclusion_retained_volume(
                    result, operand, vol=vol, drop_tol=drop_tol)
                if retained is None:
                    self._refuse_failed_inclusion_probe(vol, v_result)
                if retained + drop_tol < vol:
                    self._refuse_dropped_operand(vol, v_result)
            return

        if op_name == 'cut':
            v_base = volumes[0]
            v_tool = sum(volumes[1:])
            if v_result > v_base + tol:
                self._refuse_boolean(
                    f"boolean cut volume {v_result:.3f} mm3 is larger "
                    f"than the base {v_base:.3f} mm3. The operation "
                    f"is volume-inconsistent."
                )
            # A miss (result ≈ base) is a warning on the cut path,
            # not a refuse. Removing more than the tool's volume is.
            # 1e-6·|V| is OCC GProp noise on a flange-sized solid
            # (the 10-station index hole overshoots the prism by
            # ~0.008 mm³ on a 16e3 mm³ disk). A multi-tool pattern
            # Cut sums the tools, same as the imported Difference
            # bound. One tool keeps the existing message.
            overshoot_tol = max(tol, 1e-6 * abs(v_base))
            if v_result + overshoot_tol < v_base - v_tool:
                if len(volumes) <= 2:
                    tool_phrase = f'the tool {v_tool:.3f} mm3'
                else:
                    tool_phrase = (
                        f'the {len(volumes) - 1} tools {v_tool:.3f} mm3')
                self._refuse_boolean(
                    f"boolean cut volume {v_result:.3f} mm3 removed "
                    f"more than {tool_phrase} from the "
                    f"base {v_base:.3f} mm3. The operation is "
                    f"volume-inconsistent."
                )
            return

        if op_name == 'common':
            smallest = min(volumes)
            if v_result > smallest + tol:
                self._refuse_boolean(
                    f"boolean common volume {v_result:.3f} mm3 exceeds "
                    f"the smaller operand {smallest:.3f} mm3. The "
                    f"operation is volume-inconsistent."
                )

    def _refuse_dropped_operand(self, vol: float, v_result: float) -> None:
        """The fuse-drop refusal. Message is the existing product text."""
        self._refuse_boolean(
            f"boolean fuse silently dropped an operand "
            f"({vol:.3f} mm3 not in the result "
            f"{v_result:.3f} mm3). The operands do not "
            f"share a valid solid, or a prior feature "
            f"overshot its end section."
        )

    def _refuse_failed_inclusion_probe(
            self, vol: float, v_result: float) -> None:
        """Refuse when the inclusion Common probe itself failed."""
        self._refuse_boolean(
            f"boolean fuse inclusion Common probe failed for an "
            f"operand ({vol:.3f} mm3); the result {v_result:.3f} mm3 "
            f"cannot be confirmed to retain it."
        )

    def _cached_solid_volume(self, shape) -> float:
        """``_solid_volume`` with the per-call cache, or the static path."""
        cache = getattr(self, '_fuse_call_cache', None)
        if cache is None:
            return self._solid_volume(shape)
        payload = cache.get(shape)
        if payload is not None and 'volume' in payload:
            return payload['volume']
        rel = cache.relative_trsf(shape)
        if rel is not None and cache.tools:
            volume = self._cached_solid_volume(cache.tools[0])
            cache.put(shape, volume=volume)
            return volume
        volume, com = self._volume_com(shape)
        cache.put(shape, volume=volume, com=com)
        return volume

    def _volume_com(self, shape):
        """``(volume_mm3, (cx, cy, cz) or None)`` from VolumeProperties."""
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        try:
            props = GProp_GProps()
            brepgprop.VolumeProperties(shape, props)
            com = props.CentreOfMass()
            return (
                float(props.Mass()),
                (float(com.X()), float(com.Y()), float(com.Z())),
            )
        except Exception:
            return 0.0, None

    def _cached_points(self, shape, field, compute):
        """Return cached point list ``field``, or compute / rigid-reuse it.

        ``compute(shape)`` builds the list when this shape is the
        first instance or is not in a patterned family.
        """
        cache = getattr(self, '_fuse_call_cache', None)
        if cache is None:
            return compute(shape)
        payload = cache.get(shape)
        if payload is not None and field in payload:
            return payload[field]
        rel = cache.relative_trsf(shape)
        if rel is not None and cache.tools:
            seed_points = self._cached_points(
                cache.tools[0], field, compute)
            points = _transform_points_mm(seed_points, rel)
            cache.put(shape, **{field: points})
            return points
        points = compute(shape)
        cache.put(shape, **{field: points})
        return points

    def _operand_inside_result(
            self, result, operand, *, classifier=None, result_box=None,
            dense=True, base=None):
        """Cheap inclusion: ``True`` / ``False`` / ``None`` (inconclusive).

        Sample points that classify as IN on the operand are classified
        against the result. Any OUT is cheap-False; Common then
        decides retained volume. ON / UNKNOWN / no interior sample
        also leaves Common to decide. All-IN on the pulled samples is
        not enough: every raw
        operand vertex must classify IN or ON the result, and the
        operand AddOptimal box must sit inside the result's (tight vs
        tight, ``_FUSE_BBOX_TOL_MM``) so a contained lofted blade does
        not fall back to Common. A copy of the operand is then meshed
        (deflection ``_FUSE_MESH_DEFLECTION_MM``); any OUT node
        refuses. Mesh never accepts. When the box test fails, Common
        decides. When the box sits inside and mesh has no OUT node,
        ``dense=True`` (the 1-operand groove) runs AABB-axis samples.
        Two or more copies skip this cheap path unless added volume
        is conserved; a mismatch falls back to Common (#3430).
        Cheap OUT is not a refuse: Common decides retained volume.

        A ThruSections loft can hide a mid-station bulge: end-section
        vertices stay ON and the tight AABB still sits inside, while
        Common retains only ~6 of 8 mm³ (QA B1, operand at x=6).
        Mesh-on-Copy is the refuse for that case.

        A heavy pair is cheap True only when ``_heavy_cheap_accept``
        holds (COM IN result, COM OUT of the pre-fuse ``base``,
        vertices IN/ON, interior and face-inset samples IN, AABB
        inside). Inconclusive with a known ``base`` falls through
        to Common, not the light sample path.
        """
        if classifier is None:
            classifier = self._solid_classifier(result)
        if classifier is None:
            return None
        if self._inclusion_common_heavy(result, operand):
            accepted = self._heavy_cheap_accept(
                result, operand, classifier=classifier,
                result_box=result_box, base=base)
            if accepted is not None:
                return accepted
            if base is not None:
                return None
        points = self._interior_sample_points(operand)
        if not points:
            return None
        if classifier is None:
            classifier = self._solid_classifier(result)
        if classifier is None:
            return None
        states = self._classify_points(
            result, points, classifier=classifier)
        if any(state == 'out' for state in states):
            return False
        if any(state != 'in' for state in states):
            return None
        vertices = self._raw_vertices(operand)
        if not vertices:
            return None
        vertex_states = self._classify_points(
            result, vertices, classifier=classifier)
        if any(state not in ('in', 'on') for state in vertex_states):
            return None
        if result_box is None:
            result_box = self._bbox_corners_mm(result)
        box_inside = self._bbox_inside(
            self._bbox_corners_mm(operand), result_box)
        mesh_points = self._operand_mesh_points(operand)
        if mesh_points:
            mesh_states = self._classify_points(
                result, mesh_points, classifier=classifier)
            if any(state == 'out' for state in mesh_states):
                return False
        if not box_inside:
            return None
        if dense:
            axis_pts = self._dense_interior_sample_points(operand)
            if axis_pts:
                dense_states = self._classify_points(
                    result, axis_pts, classifier=classifier)
                if any(state == 'out' for state in dense_states):
                    return False
                if any(state != 'in' for state in dense_states):
                    return None
        return True

    def _raw_vertices(self, shape):
        """Distinct vertex coordinates on ``shape``, millimetres."""
        return self._cached_points(
            shape, 'vertices', self._compute_raw_vertices)

    def _compute_raw_vertices(self, shape):
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.TopAbs import TopAbs_VERTEX
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods

        points = []
        seen = set()
        try:
            explorer = TopExp_Explorer(shape, TopAbs_VERTEX)
            while explorer.More():
                pnt = BRep_Tool.Pnt(topods.Vertex(explorer.Current()))
                explorer.Next()
                key = (round(pnt.X(), 6), round(pnt.Y(), 6), round(pnt.Z(), 6))
                if key in seen:
                    continue
                seen.add(key)
                points.append((float(pnt.X()), float(pnt.Y()), float(pnt.Z())))
        except Exception:
            return []
        return points

    def _operand_mesh_points(self, shape):
        """Distinct triangulation nodes on a copy of ``shape``, millimetres.

        ``BRepBuilderAPI_Copy(shape, True, False)`` then
        ``BRepMesh_IncrementalMesh`` with ``_FUSE_MESH_DEFLECTION_MM``.
        The copy is meshed so the operand's faces keep no
        triangulation. Nodes lie on the trimmed face. Empty when
        meshing fails or the shape has no faces. Any OUT node
        refuses; this method does not accept. Patterned copies
        reuse the first instance's nodes via the per-call cache.
        """
        return self._cached_points(
            shape, 'mesh', self._compute_operand_mesh_points)

    def _compute_operand_mesh_points(self, shape):
        """Mesh a Copy of ``shape``. Never writes onto ``shape``."""
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Copy
        from OCC.Core.BRepMesh import BRepMesh_IncrementalMesh
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopLoc import TopLoc_Location
        from OCC.Core.TopoDS import topods

        try:
            copy = BRepBuilderAPI_Copy(shape, True, False).Shape()
            BRepMesh_IncrementalMesh(copy, _FUSE_MESH_DEFLECTION_MM)
        except Exception:
            return []
        points = []
        seen = set()
        try:
            walk = TopExp_Explorer(copy, TopAbs_FACE)
            while walk.More():
                face = topods.Face(walk.Current())
                walk.Next()
                location = TopLoc_Location()
                triangulation = BRep_Tool.Triangulation(face, location)
                if triangulation is None:
                    continue
                transform = location.Transformation()
                identity = location.IsIdentity()
                for index in range(1, triangulation.NbNodes() + 1):
                    pnt = triangulation.Node(index)
                    if not identity:
                        pnt.Transform(transform)
                    key = (
                        round(pnt.X(), 5),
                        round(pnt.Y(), 5),
                        round(pnt.Z(), 5),
                    )
                    if key in seen:
                        continue
                    seen.add(key)
                    points.append(
                        (float(pnt.X()), float(pnt.Y()), float(pnt.Z())))
        except Exception:
            return []
        return points

    def _solid_classifier(self, solid):
        """One ``BRepClass3d_SolidClassifier`` on ``solid``, or ``None``."""
        from OCC.Core.BRepClass3d import BRepClass3d_SolidClassifier

        try:
            return BRepClass3d_SolidClassifier(solid)
        except Exception:
            return None

    def _bbox_corners_mm(self, shape, *, optimal=True):
        """``(xmin, ymin, zmin, xmax, ymax, zmax)`` or ``None``.

        Default is tight: ``brepbndlib.AddOptimal(shape, box, False,
        False)`` (no triangulation, no shape-tolerance gap). ``Add``
        on an unmeshed B-spline uses the control-point hull; a loose
        operand box against a tight result box sent every lofted
        blade through Common. Pass ``optimal=False`` for that hull.
        """
        cache = getattr(self, '_fuse_call_cache', None)
        if optimal and cache is not None:
            payload = cache.get(shape)
            if payload is not None and 'bbox' in payload:
                return payload['bbox']
        from OCC.Core.Bnd import Bnd_Box
        from OCC.Core.BRepBndLib import brepbndlib

        try:
            box = Bnd_Box()
            if optimal:
                brepbndlib.AddOptimal(shape, box, False, False)
            else:
                brepbndlib.Add(shape, box)
            if box.IsVoid():
                corners = None
            else:
                corners = box.Get()
        except Exception:
            corners = None
        if optimal and cache is not None:
            cache.put(shape, bbox=corners)
        return corners

    def _bbox_inside(self, inner, outer):
        """True when ``inner``'s AABB sits inside ``outer``'s."""
        if inner is None or outer is None:
            return False
        ix0, iy0, iz0, ix1, iy1, iz1 = inner
        ox0, oy0, oz0, ox1, oy1, oz1 = outer
        eps = _FUSE_BBOX_TOL_MM
        return (
            ix0 >= ox0 - eps and iy0 >= oy0 - eps and iz0 >= oz0 - eps
            and ix1 <= ox1 + eps and iy1 <= oy1 + eps and iz1 <= oz1 + eps
        )

    def _interior_sample_points(self, shape):
        """Points that classify as IN on ``shape``, or empty."""
        return self._cached_points(
            shape, 'samples', self._compute_interior_sample_points)

    def _compute_interior_sample_points(self, shape):
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.TopAbs import TopAbs_VERTEX
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods

        cache = getattr(self, '_fuse_call_cache', None)
        com = None
        if cache is not None:
            payload = cache.get(shape)
            if payload is not None:
                com = payload.get('com')
        if com is None:
            volume, com = self._volume_com(shape)
            if cache is not None:
                cache.put(shape, volume=volume, com=com)
        if com is None:
            return []
        cx, cy, cz = com

        candidates = [(cx, cy, cz)]
        seen = set()
        try:
            explorer = TopExp_Explorer(shape, TopAbs_VERTEX)
            while explorer.More() and len(candidates) < 9:
                pnt = BRep_Tool.Pnt(topods.Vertex(explorer.Current()))
                explorer.Next()
                key = (round(pnt.X(), 6), round(pnt.Y(), 6), round(pnt.Z(), 6))
                if key in seen:
                    continue
                seen.add(key)
                candidates.append((
                    pnt.X() + 0.2 * (cx - pnt.X()),
                    pnt.Y() + 0.2 * (cy - pnt.Y()),
                    pnt.Z() + 0.2 * (cz - pnt.Z()),
                ))
        except Exception:
            pass

        states = self._classify_points(shape, candidates)
        return [
            point for point, state in zip(candidates, states)
            if state == 'in'
        ]

    def _classify_points(self, solid, points, *, classifier=None):
        """``'in'`` / ``'out'`` / ``'on'`` / ``'unknown'`` per point."""
        from OCC.Core.BRepClass3d import BRepClass3d_SolidClassifier
        from OCC.Core.TopAbs import TopAbs_IN, TopAbs_ON, TopAbs_OUT
        from OCC.Core.gp import gp_Pnt

        if classifier is None:
            try:
                classifier = BRepClass3d_SolidClassifier(solid)
            except Exception:
                return ['unknown'] * len(points)
        states = []
        for point in points:
            try:
                classifier.Perform(
                    gp_Pnt(float(point[0]), float(point[1]), float(point[2])),
                    _FUSE_INCLUSION_TOL_MM,
                )
                state = classifier.State()
            except Exception:
                states.append('unknown')
                continue
            if state == TopAbs_IN:
                states.append('in')
            elif state == TopAbs_OUT:
                states.append('out')
            elif state == TopAbs_ON:
                states.append('on')
            else:
                states.append('unknown')
        return states

    def _copy_brep_solid(self, shape):
        """Deep copy. Heal never writes onto the input TShapes."""
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Copy

        return BRepBuilderAPI_Copy(shape, True, False).Shape()

    def _heal_brep_solid(self, shape):
        """``SameParameter`` then ``ShapeFix`` on a *copy* of ``shape``.

        Pattern copies share the seed (``copy=False``) and the #3260
        cache holds the same TShapes. Mutating the boolean result
        would rewrite those operands. The copy is the only shape
        that receives tolerances. ``SetMaxTolerance`` is
        :data:`_HEAL_MAX_TOLERANCE_MM` (1e-4 mm). A missing
        ``breplib`` binding raises; ``SameParameter`` failing on a
        bad copy falls through to ShapeFix.
        """
        if shape is None:
            return shape
        try:
            if shape.IsNull():
                return shape
        except Exception:
            return shape
        try:
            work = self._copy_brep_solid(shape)
        except Exception:
            return shape
        if work is None:
            return shape
        try:
            if work.IsNull():
                return shape
        except Exception:
            return shape
        from OCC.Core.BRepLib import breplib
        try:
            breplib.SameParameter(work, 1e-6, True)
        except RuntimeError:
            pass
        try:
            from OCC.Core.ShapeFix import ShapeFix_Shape
            fixer = ShapeFix_Shape(work)
            fixer.SetPrecision(1e-6)
            fixer.SetMaxTolerance(_HEAL_MAX_TOLERANCE_MM)
            fixer.Perform()
            fixed = fixer.Shape()
        except Exception:
            return work
        if fixed is None:
            return work
        try:
            if fixed.IsNull():
                return work
        except Exception:
            return work
        return fixed

    def _native_boolean_refuse(self, refuse, exact_report):
        """Generic refuse plus the exact-op BOPAlgo report (never blank)."""
        report = (exact_report or '').strip() or 'exact Build finished'
        return f'{refuse}: {report}'

    def _warn_boolean_recovery(self, op_name, *, used_fuzzy, healed):
        """One warning per recovery. Names ``recovery=fuzzy`` / ``heal-only``."""
        prefix = self._boolean_feature_prefix()
        if used_fuzzy:
            recovery = 'fuzzy'
            detail = f"SetFuzzyValue({_BOOLEAN_FUZZY_TOLERANCE_MM}) mm"
        elif healed:
            recovery = 'heal-only'
            detail = 'ShapeFix on a copy'
        else:
            return
        self._warnings.append(
            f"{prefix}boolean {op_name} recovered via recovery={recovery} "
            f"({detail})"
        )

    def _cut_removed_enough(self, v_base, v_result) -> bool:
        """True when the cut took more than the relative floor."""
        removed = v_base - v_result
        return removed > max(1e-9 * abs(v_base), _CUT_VOLUME_EPS_MM3)

    def _require_cut_removed_volume(self, base, result, exact_report):
        """A recovered cut that misses the body is a refuse, not a warn."""
        v_base = self._solid_volume(base)
        v_result = self._solid_volume(result)
        if self._cut_removed_enough(v_base, v_result):
            return
        report = (exact_report or '').strip() or 'exact Build finished'
        self._refuse_boolean(
            f"boolean cut removed no material after retry "
            f"(volume unchanged at {v_result:.3f} mm3). Exact op: {report}"
        )

    def _native_boolean(
            self, op_name, a, b, *, parallel=False, inclusion=True,
            use_obb=False):
        """Exact native boolean, then heal a copy / fuzzy on failure.

        ``HasErrors`` / not-``IsDone`` on the exact op (the report
        is kept) and a BRepCheck-invalid result both trigger one
        retry at :data:`_BOOLEAN_FUZZY_TOLERANCE_MM`. Heal runs on
        a copy only. A volume-inconsistent *cut* also retries.
        Fuse dropped-operand refusals (#2812) stay exact. After
        any recovery a cut must remove volume and a fuse must
        keep its operands; otherwise refuse with the exact-op
        report. The green path is one BRepCheck, passed into
        ``_validate_boolean_result``. ``use_obb`` is ``SetUseOBB``
        on this op (multi-tool pattern copies). Pairwise fuse and
        an ordinary cut leave it off.
        """
        algo = _NATIVE_BOOLEAN_ALGO[op_name]
        refuse = {
            'fuse': 'BRepAlgoAPI_Fuse failed',
            'cut': 'BRepAlgoAPI_Cut failed',
            'common': 'BRepAlgoAPI_Common failed',
        }[op_name]
        used_fuzzy = False
        healed = False
        exact_notes = []
        exact_report = ''
        result = None
        result_valid = None
        op_capture = [] if self._lineage is not None else None
        op_kwargs = {'op_out': op_capture} if op_capture is not None else {}
        try:
            result = self._boolean_op(
                algo, a, b, parallel=parallel, use_obb=use_obb,
                report_out=exact_notes, **op_kwargs)
        except Exception as exc:
            exact_report = str(exc).strip() or (
                exact_notes[0] if exact_notes else 'exact Build raised')
            result = None
        else:
            exact_report = (
                exact_notes[0] if exact_notes else 'exact Build finished')
        if result is not None:
            result_valid = self._shape_is_valid(result)
            if not result_valid:
                result = self._heal_brep_solid(result)
                healed = True
                result_valid = self._shape_is_valid(result)
        if result is None or not result_valid:
            used_fuzzy = True
            if op_capture is not None:
                op_capture.clear()
            try:
                result = self._boolean_op(
                    algo, a, b,
                    fuzzy=_BOOLEAN_FUZZY_TOLERANCE_MM,
                    parallel=parallel, use_obb=use_obb, **op_kwargs)
                result_valid = (
                    False if result is None
                    else self._shape_is_valid(result))
                if result is not None and not result_valid:
                    result = self._heal_brep_solid(result)
                    healed = True
                    result_valid = self._shape_is_valid(result)
            except Exception as exc:
                if not exact_report:
                    exact_report = str(exc)
        if (
            (result is None or not result_valid)
            and self._boolean_healing
            and not isinstance(b, (list, tuple))
        ):
            try:
                from kenforma.geometry.boolean_healing import execute_healed_boolean

                healed_res = execute_healed_boolean(op_name, a, b)
                if healed_res.success and healed_res.shape is not None:
                    result = healed_res.shape
                    result_valid = True
                    used_fuzzy = True
                    healed = True
                    self._last_boolean_healing_count += 1
                    self._boolean_healing_events.append({
                        'op': op_name,
                        'attempts': healed_res.attempts,
                        'fuzzy_used_mm': healed_res.fuzzy_used_mm,
                        'unified_faces_before': healed_res.unified_faces_before,
                        'unified_faces_after': healed_res.unified_faces_after,
                    })
            except Exception as exc:
                if not exact_report:
                    exact_report = str(exc)
        if result is None:
            self._refuse_boolean(
                self._native_boolean_refuse(refuse, exact_report))
        operands = (a, *_as_boolean_tools(b))
        recovered = used_fuzzy or healed
        try:
            self._validate_boolean_result(
                op_name, result, *operands, inclusion=inclusion,
                valid=result_valid)
        except FeatureBuildError as exc:
            if (
                used_fuzzy
                or op_name != 'cut'
                or 'volume-inconsistent' not in str(exc)
            ):
                if exact_report and 'Exact op:' not in str(exc):
                    raise FeatureBuildError(
                        f'{exc} Exact op: {exact_report}') from exc
                raise
            used_fuzzy = True
            recovered = True
            if op_capture is not None:
                op_capture.clear()
            try:
                result = self._boolean_op(
                    algo, a, b,
                    fuzzy=_BOOLEAN_FUZZY_TOLERANCE_MM,
                    parallel=parallel, use_obb=use_obb, **op_kwargs)
                result_valid = (
                    False if result is None
                    else self._shape_is_valid(result))
                if result is not None and not result_valid:
                    result = self._heal_brep_solid(result)
                    healed = True
                    result_valid = self._shape_is_valid(result)
            except Exception:
                raise FeatureBuildError(
                    f'{exc} Exact op: {exact_report}') from exc
            if result is None:
                raise FeatureBuildError(
                    f'{exc} Exact op: {exact_report}') from exc
            self._validate_boolean_result(
                op_name, result, *operands, inclusion=inclusion,
                valid=result_valid)
        if recovered:
            if op_name == 'cut':
                self._require_cut_removed_volume(a, result, exact_report)
            elif (
                op_name == 'fuse' and not inclusion
                and not self._inclusion_common_heavy(result, b)
            ):
                self._validate_boolean_result(
                    'fuse', result, *operands, inclusion=True,
                    valid=True)
            self._warn_boolean_recovery(
                op_name, used_fuzzy=used_fuzzy, healed=healed)
        if (self._lineage is not None and op_capture
                and self._active_node is not None):
            self._lineage.advance(
                op_capture[-1],
                self._active_node,
                result,
                operand_shapes=operands,
            )
        return result

    def _fuse_parallel(self, base, new):
        """Pairwise Fuse with ``SetRunParallel(True)``. Pattern copies only.

        Empty constructor + one argument + one tool is the same
        boolean as ``_fuse``, with parallelism on this op only.
        Process-wide ``BOPAlgo_Options.SetParallelMode`` is not used.
        Heal / fuzzy retry is the shared ``_native_boolean`` path.
        """
        if new is None:
            return base
        if base is None:
            return new
        inclusion = getattr(self, '_fuse_pairwise_inclusion', True)
        return self._native_boolean(
            'fuse', base, new, parallel=True, inclusion=inclusion)

    def _fuse_many(self, base, tools):
        """One multi-tool Fuse, pairwise ``_fuse_parallel`` on fallback.

        The product path is :func:`kenforma.export._pattern_boolean.fuse_pattern_copies`:
        one ``BRepAlgoAPI_Fuse`` with every live tool, parallel+OBB,
        then the post-fold inclusion check on ``base, *live``. Build
        failure or an invalid result falls back to the pairwise
        fold (``SetRunParallel`` on each op). Pairwise calls keep
        only the volume floor and ceiling; the fold then checks
        every tool so a skipped copy cannot hide behind sibling
        growth. The sequential baseline is ``_fuse`` (no
        ``SetRunParallel``). Pattern placements, when set by
        ``_apply_pattern_copies``, ride on ``_fuse_copy_placements``.
        """
        from kenforma.export._pattern_boolean import fuse_pattern_copies

        return fuse_pattern_copies(self, base, tools)

    def _fuse(self, base, new):
        """Union — if base is None, the new solid seeds the accumulator."""
        if new is None:
            return base
        if base is None:
            return new
        return self._native_boolean('fuse', base, new)

    def _cut_tool_is_missing(self, tool) -> bool:
        """True for a null, empty, or face-less cut tool."""
        if tool is None:
            return True
        try:
            if tool.IsNull():
                return True
        except Exception:
            return True
        from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_SHELL, TopAbs_SOLID
        from OCC.Core.TopExp import TopExp_Explorer

        for kind in (TopAbs_SOLID, TopAbs_SHELL, TopAbs_FACE):
            if TopExp_Explorer(tool, kind).More():
                return False
        return True

    def _cut(self, base, tool):
        """Subtract — base must already exist.

        Heal / fuzzy retry is the shared ``_native_boolean`` path.
        An empty or null tool refuses before the op: the cut must
        remove volume. No SimplifyResult / UnifySameDomain.
        """
        if base is None:
            return base
        if self._cut_tool_is_missing(tool):
            self._refuse_boolean(
                "boolean cut has no tool (empty or null). "
                "The cut must remove volume."
            )
        return self._native_boolean('cut', base, tool)

    def _common(self, a, b):
        """Intersection of two solids (Kernel #1373 product path).

        Wave 209 leftover identity uses the same Common primitive
        and refuses rather than inventing a solid when the op
        fails or an operand is missing.
        """
        if a is None or b is None:
            return None
        return self._native_boolean('common', a, b)

    def _intersect(self, a, b):
        """Alias of ``_common`` for leftover identity compose."""
        return self._common(a, b)

    @staticmethod
    def _solid_volume(shape) -> float:
        """Signed volume in mm³, or 0.0 for anything unmeasurable.

        ``GProp_GProps.Mass`` after ``VolumeProperties`` is signed: a
        reversed / inside-out solid is negative. Do not ``abs()`` it —
        the imported-boolean path treats ``volume < 0`` as
        ``invalid_result``.
        """
        if shape is None:
            return 0.0
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        try:
            props = GProp_GProps()
            brepgprop.VolumeProperties(shape, props)
            return float(props.Mass())
        except Exception:                    # pragma: no cover - defensive
            return 0.0

    def _refuse_if_cut_loft_empty_or_miss(self, node, before, after) -> None:
        """Refuse a hollow loft that misses the body or leaves nothing.

        ``cut_revolve`` / ``cut_extrude`` warn when the tool never
        reaches the solid. A cut loft that misses, or that consumes
        the whole body, is a refuse — the brief is empty-result /
        no-intersection, and a quietly uncut (or empty) export is
        the wrong solid.
        """
        volume_before = self._solid_volume(before)
        volume_after = self._solid_volume(after)
        if after is None or volume_after <= _CUT_VOLUME_EPS_MM3:
            raise FeatureBuildError(
                f"'{node.name}': cut_loft produced no solid volume "
                f"({volume_after:.6f} mm3). The loft consumed the "
                f"body, or the operation is empty. This refuses "
                f"rather than exporting an empty part."
            )
        if volume_before <= 0.0:
            return
        if volume_before - volume_after > _CUT_VOLUME_EPS_MM3:
            return
        raise FeatureBuildError(
            f"'{node.name}': cut_loft does not intersect the body "
            f"— the loft tool misses the solid (volume unchanged "
            f"at {volume_after:.6f} mm3). This refuses rather than "
            f"exporting an uncut part."
        )

    def _warn_if_cut_removed_nothing(self, node, before, after) -> None:
        """Warn when a cut took no material off the accumulator.

        A cut tool authored so it never reaches the material leaves the
        solid's volume unchanged, and the boolean still imprints the
        tool's footprint on whatever face it grazes — so the part looks
        subtly wrong rather than obviously wrong, and the named faces the
        cut declares have nothing to bind to. spur_gear's tooth gaps are
        the shipped example: sketched on the XY plane and cut along -Z
        while the blank extrudes +Z, so every one of the 24 tools sits
        entirely below the gear.

        Silence here is what let that ship. The check costs one volume
        computation per cut and is worth it.
        """
        volume_before = self._solid_volume(before)
        volume_after = self._solid_volume(after)
        if volume_before <= 0.0:
            return
        if volume_before - volume_after > _CUT_VOLUME_EPS_MM3:
            return
        self._warnings.append(
            f"Feature {node.name!r} (kind={node.kind}) removed no material: "
            f"the solid's volume is unchanged at {volume_after:.3f} mm3. Its "
            f"cut tool does not reach the body — check the sketch plane, the "
            f"cut direction and the depth."
        )

    # ── Sketch resolution ────────────────────────────────────────────────────

    def _resolve_sketch(self, params):
        """Look up the Sketch + ReferencePlane referenced by a feature."""
        ref = params.get('sketch')
        if ref is None:
            return None, None
        if isinstance(ref, str):
            return self._sketches_by_name.get(ref, (None, None))
        # A Sketch object (older code paths) — find its registered plane
        for f in self._part._features:
            if f.kind in PROFILE_SKETCH_KINDS and f.params.get('sketch') is ref:
                return ref, f.params.get('plane_obj')
        return ref, None

    @staticmethod
    def _project_to_3d(plane_obj, x_2d, y_2d):
        """
        Map a 2D sketch coordinate (in metres) to a 3D world point in
        millimetres given the sketch's plane and offset.

        Conventions match gl_viewport.py and
        :func:`kenforma.geometry.sketch_frame.sketch_plane_frame`:
            XY @ off → (x, y, off)
            XZ @ off → (x, off, y)
            YZ @ off → (off, x, y)

        A ``ReferencePlane`` built from a named face carries its own
        frame (origin on the face). That placement is the authority;
        reconstructing from the plane name and offset would put
        sketch (0, 0) at the world-origin projection instead.

        OCC works in mm internally — STEP file units are also written
        as MM, so we scale here once and stay in mm for the rest of
        the export pipeline.
        """
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.sketch._base import SketchPlane

        frame = sketch_plane_frame(plane_obj) if plane_obj is not None else None
        if frame is not None:
            o, ax, ay = frame.origin, frame.ax_x, frame.ax_y
            return (
                (o[0] + x_2d * ax[0] + y_2d * ay[0]) * 1000.0,
                (o[1] + x_2d * ax[1] + y_2d * ay[1]) * 1000.0,
                (o[2] + x_2d * ax[2] + y_2d * ay[2]) * 1000.0,
            )

        offset = float(getattr(plane_obj, 'offset', 0.0)) if plane_obj else 0.0
        plane = getattr(plane_obj, 'plane', SketchPlane.XY) if plane_obj else SketchPlane.XY
        x_mm = x_2d * 1000.0
        y_mm = y_2d * 1000.0
        o_mm = offset * 1000.0
        if plane == SketchPlane.XZ:
            return (x_mm, o_mm, y_mm)
        if plane == SketchPlane.YZ:
            return (o_mm, x_mm, y_mm)
        return (x_mm, y_mm, o_mm)   # XY default

    @staticmethod
    def _plane_normal(plane_obj):
        """
        Unit normal for the sketch's plane in world coordinates.
        Used to define the prism direction for extrudes.
        """
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.sketch._base import SketchPlane

        frame = sketch_plane_frame(plane_obj) if plane_obj is not None else None
        if frame is not None:
            return frame.normal
        plane = getattr(plane_obj, 'plane', SketchPlane.XY) if plane_obj else SketchPlane.XY
        if plane == SketchPlane.XZ:
            return (0.0, 1.0, 0.0)
        if plane == SketchPlane.YZ:
            return (1.0, 0.0, 0.0)
        return (0.0, 0.0, 1.0)

    # ── Sketch → OCC face ────────────────────────────────────────────────────

    @staticmethod
    def _circular_wire(center_mm, normal, radius_mm):
        """A closed circular wire, in mm, on the plane through
        ``center_mm`` with the given normal."""
        from OCC.Core.gp import gp_Pnt, gp_Circ, gp_Ax2, gp_Dir
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeWire,
        )

        ax = gp_Ax2(gp_Pnt(*center_mm), gp_Dir(*normal))
        edge = BRepBuilderAPI_MakeEdge(gp_Circ(ax, radius_mm))
        if not edge.IsDone():
            raise RuntimeError(
                f"BRepBuilderAPI_MakeEdge (circle r={radius_mm:.4f}mm) failed")
        wire = BRepBuilderAPI_MakeWire(edge.Edge())
        if not wire.IsDone():
            raise RuntimeError(
                f"BRepBuilderAPI_MakeWire (circle r={radius_mm:.4f}mm) failed")
        return wire.Wire()

    def _elliptical_wire(self, ellipse, plane_obj):
        """A closed elliptical wire, in mm, for a ``SketchEllipse``.

        The entity gives a centre, two semi-axes and a rotation of the
        major axis from the sketch's +X. Those lift into world space
        through the same projection every other profile uses: the centre
        by projecting it, and the major-axis direction by projecting a
        point one unit along it and subtracting.

        ``gp_Elips`` requires major >= minor and takes the major axis as
        its frame's X direction. kenforma's ``semi_major`` and
        ``semi_minor`` are just the names the author gave them and are
        not always in that order — spur_gear's gap profile has
        ``semi_major`` 1.571 mm against ``semi_minor`` 3.25 mm — so when
        they come in swapped the axes are exchanged and the rotation
        turned a quarter turn, which describes the same ellipse in the
        form OCC accepts.
        """
        import math

        from OCC.Core.gp import gp_Pnt, gp_Dir, gp_Ax2, gp_Elips
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeWire,
        )

        a_mm = float(ellipse.semi_major) * 1000.0
        b_mm = float(ellipse.semi_minor) * 1000.0
        angle = float(ellipse.angle_rad)
        if b_mm > a_mm:
            a_mm, b_mm = b_mm, a_mm
            angle += math.pi / 2.0
        if b_mm <= 0.0 or a_mm <= 0.0:
            raise RuntimeError(
                f"ellipse {getattr(ellipse, 'name', '?')!r} has a "
                f"non-positive axis ({a_mm:.4f} x {b_mm:.4f} mm)")

        cx2, cy2 = float(ellipse.center.x), float(ellipse.center.y)
        center = self._project_to_3d(plane_obj, cx2, cy2)
        # One metre along the major axis in sketch coordinates, projected
        # and de-translated: the world direction of that axis, without
        # this module needing its own copy of the plane's axis table.
        along = self._project_to_3d(plane_obj,
                                    cx2 + math.cos(angle),
                                    cy2 + math.sin(angle))
        major_dir = tuple(p - c for p, c in zip(along, center))

        ax = gp_Ax2(gp_Pnt(*center),
                    gp_Dir(*self._plane_normal(plane_obj)),
                    gp_Dir(*major_dir))
        edge = BRepBuilderAPI_MakeEdge(gp_Elips(ax, a_mm, b_mm))
        if not edge.IsDone():
            raise RuntimeError(
                f"BRepBuilderAPI_MakeEdge (ellipse {a_mm:.4f} x {b_mm:.4f} mm) "
                f"failed")
        wire = BRepBuilderAPI_MakeWire(edge.Edge())
        if not wire.IsDone():
            raise RuntimeError(
                f"BRepBuilderAPI_MakeWire (ellipse {a_mm:.4f} x {b_mm:.4f} mm) "
                f"failed")
        return wire.Wire()

    def _conic_geom(self, seg, plane_obj):
        """Rational quadratic ``Geom_BSplineCurve`` for a conic segment.

        Poles are start / apex / end in millimetres. The middle weight
        is ``rho / (1 - rho)``. Clamped knots ``0, 1`` at multiplicity 3.
        """
        from OCC.Core.Geom import Geom_BSplineCurve
        from OCC.Core.TColgp import TColgp_Array1OfPnt
        from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
        from OCC.Core.gp import gp_Pnt

        from kenforma.sketch._conic import conic_weight

        _k, x0, y0, x1, y1, ax, ay, rho = seg
        poles_mm = [
            self._project_to_3d(plane_obj, float(x0), float(y0)),
            self._project_to_3d(plane_obj, float(ax), float(ay)),
            self._project_to_3d(plane_obj, float(x1), float(y1)),
        ]
        arr = TColgp_Array1OfPnt(1, 3)
        for i, xyz in enumerate(poles_mm, 1):
            arr.SetValue(i, gp_Pnt(*xyz))
        warr = TColStd_Array1OfReal(1, 3)
        weight = float(conic_weight(rho))
        warr.SetValue(1, 1.0)
        warr.SetValue(2, weight)
        warr.SetValue(3, 1.0)
        karr = TColStd_Array1OfReal(1, 2)
        karr.SetValue(1, 0.0)
        karr.SetValue(2, 1.0)
        marr = TColStd_Array1OfInteger(1, 2)
        marr.SetValue(1, 3)
        marr.SetValue(2, 3)
        return Geom_BSplineCurve(arr, warr, karr, marr, 2, False)

    def _parabola_edge_args(self, seg, plane_obj):
        """``(Geom_Parabola, u0, u1)`` in millimetres for ``MakeEdge``.

        OCC parameterises ``P(U) = V + (U²/(4f)) X + U Y``. ``U`` is
        the sketch-plane height of the vertex frame, scaled to mm.
        """
        from OCC.Core.Geom import Geom_Parabola
        from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Parab

        from kenforma.sketch._conic import parabola_frame, parabola_parameter

        _k, x0, y0, x1, y1, fx, fy, vx, vy = seg
        focus = (float(fx), float(fy))
        vertex = (float(vx), float(vy))
        frame = parabola_frame(focus, vertex)
        if frame is None:
            raise RuntimeError('parabola focus and vertex coincide')
        (ux, uy), _normal, focal = frame
        vertex_mm = self._project_to_3d(plane_obj, vertex[0], vertex[1])
        along = self._project_to_3d(plane_obj, vertex[0] + ux, vertex[1] + uy)
        xdir = tuple(p - c for p, c in zip(along, vertex_mm))
        axes = gp_Ax2(
            gp_Pnt(*vertex_mm),
            gp_Dir(*self._sketch_axis_normal(plane_obj)),
            gp_Dir(*xdir),
        )
        focal_mm = float(focal) * 1000.0
        try:
            curve = Geom_Parabola(axes, focal_mm)
        except TypeError:
            curve = Geom_Parabola(gp_Parab(axes, focal_mm))
        u0 = parabola_parameter(focus, vertex, (float(x0), float(y0)))
        u1 = parabola_parameter(focus, vertex, (float(x1), float(y1)))
        if u0 is None or u1 is None:
            raise RuntimeError('parabola trim points have no parameter')
        return curve, float(u0) * 1000.0, float(u1) * 1000.0

    def _sketch_axis_normal(self, plane_obj):
        """Unit normal ``ax_x × ax_y`` of the projected sketch frame.

        XZ is left-handed versus ``_plane_normal`` (+Y): sketch-x ×
        sketch-y is −Y. ``Geom_Parabola`` takes ``YDir = N × XDir``, so
        this cross is the axis normal. Using ``_plane_normal`` mirrors
        the edge on XZ.
        """
        from kenforma.geometry.sketch_frame import sketch_plane_frame

        frame = sketch_plane_frame(plane_obj) if plane_obj is not None else None
        if frame is not None:
            ax, ay = frame.ax_x, frame.ax_y
        else:
            origin = self._project_to_3d(plane_obj, 0.0, 0.0)
            px = self._project_to_3d(plane_obj, 1.0, 0.0)
            py = self._project_to_3d(plane_obj, 0.0, 1.0)
            ax = (px[0] - origin[0], px[1] - origin[1], px[2] - origin[2])
            ay = (py[0] - origin[0], py[1] - origin[1], py[2] - origin[2])
        return (
            float(ax[1] * ay[2] - ax[2] * ay[1]),
            float(ax[2] * ay[0] - ax[0] * ay[2]),
            float(ax[0] * ay[1] - ax[1] * ay[0]),
        )

    #: OCC millimetres matching ``StepExportConfig.precision`` (1e-6 m).
    _PARABOLA_END_TOL_MM = 1e-3

    def _make_parabola_edge(self, seg, plane_obj, label):
        """Oriented ``TopoDS_Edge`` whose ends match the sketch points.

        Start and end are checked on the current focus/vertex parabola
        (always, not only at authoring) at ``point_on_parabola``'s
        default 1e-6 m — OCC's vertex/edge tolerance and the
        solver's max metre-scaled residual. A just-converged solve
        (~1e-8 RMS) is not refused here. ``u0 > u1`` is swapped and
        the edge reversed so OCC does not silently flip orientation;
        ``FirstVertex`` / ``LastVertex`` then use ``cumOri=True`` so
        the reversed edge reports the geometric start and end.
        """
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
        from OCC.Core.TopExp import topexp
        from OCC.Core.TopoDS import topods

        from kenforma.sketch._conic import point_on_parabola

        _k, x0, y0, x1, y1, fx, fy, vx, vy = seg
        focus = (float(fx), float(fy))
        vertex = (float(vx), float(vy))
        start = (float(x0), float(y0))
        end = (float(x1), float(y1))
        if not point_on_parabola(focus, vertex, start):
            raise FeatureBuildError(
                f"loop {label!r}: start is not on the parabola "
                f"defined by focus and vertex.")
        if not point_on_parabola(focus, vertex, end):
            raise FeatureBuildError(
                f"loop {label!r}: end is not on the parabola "
                f"defined by focus and vertex.")
        curve, u0, u1 = self._parabola_edge_args(seg, plane_obj)
        reversed_trim = u0 > u1
        if reversed_trim:
            u0, u1 = u1, u0
        maker = BRepBuilderAPI_MakeEdge(curve, u0, u1)
        if not maker.IsDone():
            raise RuntimeError(
                f"BRepBuilderAPI_MakeEdge failed for {label!r}")
        built = maker.Edge()
        if reversed_trim:
            built = topods.Edge(built.Reversed())
        want0 = self._project_to_3d(plane_obj, start[0], start[1])
        want1 = self._project_to_3d(plane_obj, end[0], end[1])
        first = BRep_Tool.Pnt(topexp.FirstVertex(built, True))
        last = BRep_Tool.Pnt(topexp.LastVertex(built, True))
        tol = self._PARABOLA_END_TOL_MM

        def _dist(point, xyz):
            return ((point.X() - xyz[0]) ** 2
                    + (point.Y() - xyz[1]) ** 2
                    + (point.Z() - xyz[2]) ** 2) ** 0.5

        if (_dist(first, want0) > tol) or (_dist(last, want1) > tol):
            raise FeatureBuildError(
                f"loop {label!r}: parabola edge end does not match "
                f"the sketch point.")
        return built

    @staticmethod
    def _copy_gp_pnt(point):
        """Copy a ``gp_Pnt`` while its owner is still alive."""
        from OCC.Core.gp import gp_Pnt

        return gp_Pnt(float(point.X()), float(point.Y()), float(point.Z()))

    def _bspline_geom_from_nodes(self, points_si, closed, plane_obj):
        """One ``Geom_BSplineCurve`` from Barry–Goldman poles and ``k/n`` knots.

        A closed curve is periodic: ``3n`` poles, distinct knots
        ``k/n`` at multiplicity 3. An open curve is clamped: end
        multiplicity 4 (degree+1) and ``3(n-1)+1`` poles, interior
        knots at ``k/(n-1)`` of multiplicity 3.
        """
        from OCC.Core.Geom import Geom_BSplineCurve
        from OCC.Core.TColgp import TColgp_Array1OfPnt
        from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
        from OCC.Core.gp import gp_Pnt

        from kenforma.sketch._catmull import (
            bezier_spans, periodic_knot_vector, periodic_poles,
        )

        pts = [tuple(float(c) for c in row[:2]) for row in points_si]
        n = len(pts)
        if n < 2:
            raise FeatureBuildError(
                "a points-form B-spline needs at least two nodes"
            )
        if closed:
            poles_si = periodic_poles(pts, closed=True)
            flat = [float(k) for k in periodic_knot_vector(n)]
            knots = []
            mults = []
            index = 0
            while index < len(flat):
                knots.append(flat[index])
                count = 1
                while (index + count < len(flat)
                       and flat[index + count] == flat[index]):
                    count += 1
                mults.append(count)
                index += count
            periodic = True
        else:
            spans = bezier_spans(pts, closed=False)
            poles_si = []
            for b0, b1, b2, _b3 in spans:
                poles_si.extend((b0, b1, b2))
            poles_si.append(spans[-1][3])
            if n == 2:
                knots = [0.0, 1.0]
                mults = [4, 4]
            else:
                knots = [float(k) / float(n - 1) for k in range(n)]
                mults = [4] + [3] * (n - 2) + [4]
            periodic = False
        poles_mm = [
            self._project_to_3d(plane_obj, float(p[0]), float(p[1]))
            for p in poles_si
        ]
        arr = TColgp_Array1OfPnt(1, len(poles_mm))
        for i, xyz in enumerate(poles_mm, 1):
            arr.SetValue(i, gp_Pnt(*xyz))
        karr = TColStd_Array1OfReal(1, len(knots))
        for i, knot in enumerate(knots, 1):
            karr.SetValue(i, float(knot))
        marr = TColStd_Array1OfInteger(1, len(mults))
        for i, mult in enumerate(mults, 1):
            marr.SetValue(i, int(mult))
        return Geom_BSplineCurve(arr, karr, marr, 3, periodic)

    def _vertex_at_xy(self, plane_obj, xy, cache):
        """Shared ``TopoDS_Vertex`` at a sketch-space metre point."""
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
        from OCC.Core.gp import gp_Pnt

        key = (round(float(xy[0]) / 1e-7), round(float(xy[1]) / 1e-7))
        found = cache.get(key)
        if found is not None:
            return found
        xyz = self._project_to_3d(plane_obj, float(xy[0]), float(xy[1]))
        vertex = BRepBuilderAPI_MakeVertex(gp_Pnt(*xyz)).Vertex()
        cache[key] = vertex
        return vertex

    def _closed_bspline_wire(self, points_si, plane_obj):
        """One periodic B-spline edge whose only vertex is ``points[0]``."""
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire

        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.TopExp import topexp

        geom = self._bspline_geom_from_nodes(points_si, True, plane_obj)
        cache = {}
        vertex = self._vertex_at_xy(plane_obj, points_si[0], cache)
        edge = BRepBuilderAPI_MakeEdge(geom, vertex, vertex)
        if not edge.IsDone():
            edge = BRepBuilderAPI_MakeEdge(geom)
        if not edge.IsDone():
            raise FeatureBuildError(
                "BRepBuilderAPI_MakeEdge failed for a periodic B-spline"
            )
        built = edge.Edge()
        first = topexp.FirstVertex(built)
        last = topexp.LastVertex(built)
        at = self._copy_gp_pnt(BRep_Tool.Pnt(first))
        _ = last
        expected = self._project_to_3d(
            plane_obj, float(points_si[0][0]), float(points_si[0][1]))
        if ((at.X() - expected[0]) ** 2
                + (at.Y() - expected[1]) ** 2
                + (at.Z() - expected[2]) ** 2) ** 0.5 > 1e-4:
            raise FeatureBuildError(
                "a closed B-spline edge must have its vertex at points[0]"
            )
        wire = BRepBuilderAPI_MakeWire(built)
        if not wire.IsDone():
            raise FeatureBuildError(
                "BRepBuilderAPI_MakeWire failed for a periodic B-spline"
            )
        return wire.Wire()

    def _bspline_geom_from_bezier_span(self, b0, b1, b2, b3, plane_obj):
        """Degree-3 clamped ``Geom_BSplineCurve`` for one Catmull span."""
        from OCC.Core.Geom import Geom_BSplineCurve
        from OCC.Core.TColgp import TColgp_Array1OfPnt
        from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
        from OCC.Core.gp import gp_Pnt

        poles_mm = [
            self._project_to_3d(plane_obj, float(p[0]), float(p[1]))
            for p in (b0, b1, b2, b3)
        ]
        arr = TColgp_Array1OfPnt(1, 4)
        for i, xyz in enumerate(poles_mm, 1):
            arr.SetValue(i, gp_Pnt(*xyz))
        karr = TColStd_Array1OfReal(1, 2)
        karr.SetValue(1, 0.0)
        karr.SetValue(2, 1.0)
        marr = TColStd_Array1OfInteger(1, 2)
        marr.SetValue(1, 4)
        marr.SetValue(2, 4)
        return Geom_BSplineCurve(arr, karr, marr, 3, False)

    def _style_spline_bspline_geom(self, poles_si, degree, plane_obj):
        """Clamped uniform ``Geom_BSplineCurve`` matching the kernel evaluator."""
        from OCC.Core.Geom import Geom_BSplineCurve
        from OCC.Core.TColgp import TColgp_Array1OfPnt
        from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
        from OCC.Core.gp import gp_Pnt

        from kenforma.sketch._style_spline import unique_knots_and_multiplicities

        poles_mm = [
            self._project_to_3d(plane_obj, float(p[0]), float(p[1]))
            for p in poles_si
        ]
        arr = TColgp_Array1OfPnt(1, len(poles_mm))
        for i, xyz in enumerate(poles_mm, 1):
            arr.SetValue(i, gp_Pnt(*xyz))
        knots, mults = unique_knots_and_multiplicities(
            len(poles_si), int(degree),
        )
        karr = TColStd_Array1OfReal(1, len(knots))
        for i, knot in enumerate(knots, 1):
            karr.SetValue(i, float(knot))
        marr = TColStd_Array1OfInteger(1, len(mults))
        for i, mult in enumerate(mults, 1):
            marr.SetValue(i, int(mult))
        return Geom_BSplineCurve(arr, karr, marr, int(degree), False)

    def _piecewise_closed_bspline_wire(self, points_si, plane_obj):
        """Closed wire of one open B-spline edge per Catmull span.

        A single periodic edge has one vertex. ThruSections cannot pair
        that with an N-vertex polygon, and the mixed solid fails
        ``BRepCheck_Analyzer``. One edge per corresponded node gives
        matching vertices.
        """
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire

        from kenforma.sketch._catmull import bezier_spans

        nodes = [tuple(float(c) for c in row[:2]) for row in points_si]
        if len(nodes) < 3:
            raise FeatureBuildError(
                "a closed piecewise B-spline loft section needs at least "
                "three nodes"
            )
        cache = {}
        maker = BRepBuilderAPI_MakeWire()
        for index, (b0, b1, b2, b3) in enumerate(bezier_spans(nodes, True)):
            start = nodes[index]
            end = nodes[(index + 1) % len(nodes)]
            geom = self._bspline_geom_from_bezier_span(
                b0, b1, b2, b3, plane_obj)
            v0 = self._vertex_at_xy(plane_obj, start, cache)
            v1 = self._vertex_at_xy(plane_obj, end, cache)
            edge = BRepBuilderAPI_MakeEdge(geom, v0, v1)
            if not edge.IsDone():
                raise FeatureBuildError(
                    "BRepBuilderAPI_MakeEdge failed for a piecewise "
                    "B-spline loft span"
                )
            maker.Add(edge.Edge())
        if not maker.IsDone():
            raise FeatureBuildError(
                "BRepBuilderAPI_MakeWire failed for a piecewise "
                "B-spline loft section"
            )
        return maker.Wire()

    def _open_bspline_edge(self, points_si, plane_obj, start_xy, end_xy, cache):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge

        geom = self._bspline_geom_from_nodes(points_si, False, plane_obj)
        v0 = self._vertex_at_xy(plane_obj, start_xy, cache)
        v1 = self._vertex_at_xy(plane_obj, end_xy, cache)
        edge = BRepBuilderAPI_MakeEdge(geom, v0, v1)
        if not edge.IsDone():
            raise FeatureBuildError(
                "BRepBuilderAPI_MakeEdge failed for an open B-spline"
            )
        return edge.Edge()

    def _mixed_spline_wire(self, sk, plane_obj, points_curves):
        """Line edges on the spline end vertices, one closed wire."""
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire

        from kenforma.sketch._catmull import points_to_si
        from kenforma.sketch._spline_loop import (
            profile_open_spline_line_edges, walk_closed_spline_loop,
        )

        edges = profile_open_spline_line_edges(sk, points_curves)
        walked = walk_closed_spline_loop(edges)
        if walked is None:
            return None
        curves_by_name = {curve._name: curve for curve in points_curves}
        cache = {}
        maker = BRepBuilderAPI_MakeWire()
        for name in walked.edge_names:
            curve = curves_by_name.get(name)
            if curve is not None:
                scale = curve._length_to_si(1.0)
                pts = points_to_si(curve._points, scale)
                start = walked.vertices[('spline', name, 'start')]
                end = walked.vertices[('spline', name, 'end')]
                maker.Add(self._open_bspline_edge(
                    pts, plane_obj, start, end, cache))
                continue
            start = walked.vertices[('line', name, 'start')]
            end = walked.vertices[('line', name, 'end')]
            edge = BRepBuilderAPI_MakeEdge(
                self._vertex_at_xy(plane_obj, start, cache),
                self._vertex_at_xy(plane_obj, end, cache),
            )
            if not edge.IsDone():
                raise FeatureBuildError(
                    f"BRepBuilderAPI_MakeEdge failed for line {name!r}"
                )
            maker.Add(edge.Edge())
        if not maker.IsDone():
            raise FeatureBuildError(
                "BRepBuilderAPI_MakeWire failed for a mixed spline loop"
            )
        return maker.Wire()

    def _polygon_wire_from_nodes(self, points_si, plane_obj):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
        from OCC.Core.gp import gp_Pnt

        poly = BRepBuilderAPI_MakePolygon()
        for x, y in points_si:
            xyz = self._project_to_3d(plane_obj, float(x), float(y))
            poly.Add(gp_Pnt(*xyz))
        poly.Close()
        if not poly.IsDone():
            raise FeatureBuildError(
                "BRepBuilderAPI_MakePolygon failed for a corresponded section"
            )
        return poly.Wire()

    def _checked_profile_face(self, wire, feature, sketch_name, label):
        """``MakeFace`` then ``BRepCheck_Analyzer``. Degenerate faces raise."""
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

        maker = BRepBuilderAPI_MakeFace(wire)
        if not maker.IsDone():
            raise FeatureBuildError(
                f"'{feature}': sketch {sketch_name!r} profile {label!r} "
                f"did not build a face."
            )
        face = maker.Face()
        area = self._face_area_mm2(face)
        if area <= 1e-9 or not self._shape_is_valid(face):
            raise FeatureBuildError(
                f"'{feature}': sketch {sketch_name!r} profile {label!r} "
                f"failed BRepCheck_Analyzer (area {area:.6g} mm²)."
            )
        return face

    def _points_curve_face(self, points_si, closed, plane_obj, *,
                           feature, sketch_name, label):
        """Build and check a face from a node list. Used by OCC tests."""
        if closed:
            wire = self._closed_bspline_wire(points_si, plane_obj)
        else:
            raise FeatureBuildError(
                f"'{feature}': sketch {sketch_name!r} profile {label!r} "
                f"is an open curve with no closing lines."
            )
        return self._checked_profile_face(wire, feature, sketch_name, label)

    def _refuse_unconsumed_spline_entities(self, sk, node, consumed_ids):
        """Defence in depth: leftover profile entities must not drop."""
        from kenforma.sketch._spline_loop import (
            leftover_boundary_records, leftover_is_other_closed_loop,
        )

        leftover = leftover_boundary_records(sk, consumed_ids)
        if not leftover:
            return
        feature = getattr(node, 'name', None) or getattr(sk, 'name', '?')
        label = getattr(sk, 'name', '?')
        collections = {collection for collection, _entity in leftover}
        if leftover_is_other_closed_loop(leftover) and (
                collections & {'_arcs', '_circles', '_ellipses'}):
            raise FeatureBuildError(
                f"'{feature}': sketch {label!r} is a profile with "
                f"a hole. A loft or sweep of the outer wire alone "
                f"would drop the hole."
            )
        if leftover_is_other_closed_loop(leftover):
            raise FeatureBuildError(
                f"'{feature}': sketch {label!r} has more than one "
                f"outer profile. A loft section or sweep profile is "
                f"one closed wire."
            )
        raise FeatureBuildError(
            f"'{feature}': sketch {label!r} has extra profile "
            f"geometry that this spline face does not consume. "
            f"Remove the extra entities or join them into one loop."
        )

    def _spline_profile_face(self, sk, plane_obj, node=None):
        """Curve branch of ``_sketch_to_face``, or ``None``.

        One closed ``curve_points`` is a periodic edge. An open spline
        plus lines that ``walk_closed_spline_loop`` reports as one
        cycle is a mixed wire. Construction curves are not profile
        edges. Multi-loop sketches are refused at authoring. Any
        leftover non-construction entity is refused here as well.
        """
        from kenforma.sketch._catmull import points_to_si
        from kenforma.sketch._spline_loop import (
            consumed_spline_profile_ids, profile_curves,
            profile_open_spline_line_edges, walk_closed_spline_loop,
        )

        feature = getattr(node, 'name', None) or getattr(sk, 'name', '?')
        sketch_name = getattr(sk, 'name', '?') or '?'
        points, _callables = profile_curves(sk)
        if not points:
            return None
        closed = [curve for curve in points if curve._closed]
        if closed:
            self._refuse_unconsumed_spline_entities(
                sk, node,
                consumed_spline_profile_ids(sk, closed_curve=closed[0]),
            )
            curve = closed[0]
            scale = curve._length_to_si(1.0)
            pts = points_to_si(curve._points, scale)
            return self._points_curve_face(
                pts, True, plane_obj,
                feature=feature, sketch_name=sketch_name, label=curve._name,
            )
        if not getattr(sk, '_lines', None):
            from kenforma.sketch._spline_loop import two_open_spline_loop
            found = two_open_spline_loop(sk)
            if found is None:
                return None
            _opened, walked = found
            self._refuse_unconsumed_spline_entities(
                sk, node,
                consumed_spline_profile_ids(sk, walked=walked),
            )
            wire = self._mixed_spline_wire(sk, plane_obj, points)
            if wire is None:
                return None
            return self._checked_profile_face(
                wire, feature, sketch_name, points[0]._name,
            )
        edges = profile_open_spline_line_edges(sk, points)
        walked = walk_closed_spline_loop(edges)
        if walked is None:
            return None
        self._refuse_unconsumed_spline_entities(
            sk, node,
            consumed_spline_profile_ids(sk, walked=walked),
        )
        wire = self._mixed_spline_wire(sk, plane_obj, points)
        if wire is None:
            return None
        return self._checked_profile_face(
            wire, feature, sketch_name, points[0]._name,
        )

    def _sketch_to_face(self, sk, plane_obj, node=None):
        """Build planar OCC face(s) from every closed loop in a sketch.

        A points-form curve is the first branch: one periodic B-spline
        edge, or a mixed line-and-spline wire whose line edges share
        the spline end vertices. Loops otherwise are line/arc chains,
        full circles, ellipses and closed polylines. Nesting is by
        containment: the outermost loop is an outer boundary, a loop
        inside it is a hole, and a loop inside a hole is an island
        (its own face), by even-odd depth. Disjoint outer profiles
        are separate faces. One face comes back as a ``TopoDS_Face``.
        Several faces come back as a compound, which
        ``BRepPrimAPI_MakePrism`` and ``MakeRevol`` sweep together.

        A loop that crosses or overlaps another, including a circle
        tangent to another loop, or a line/arc chain that does not
        close, raises ``FeatureBuildError`` naming those loops and the
        feature. A second closed loop beside a spline is refused at
        authoring rather than classified. Continuing would export a
        different solid, so the evaluator does not turn that into a
        warning.

        Containment is not a bounding box and not a walk of wire
        vertices. A closed circle, ellipse, or B-spline is one edge
        with a single vertex, so that walk collapses. Crossing is the
        wire-to-wire distance from ``BRepExtrema_DistShapeShape``:
        at or below 1e-5 mm the wires touch or cross. Only a pair
        with a real gap is then nested. The smaller wire is sampled
        on the curve, at a quarter, a half and three quarters of each
        edge's parameter range, and those points are classified with
        ``BRepClass_FaceClassifier`` on the larger face. Inside is a
        hole or an island, by even-odd depth.

        An open curve beside a real profile stays a reference. A
        closed curve is refused before any face is built.
        """
        from kenforma.export.sketch_loops import (
            ClassifiedFace,
            closed_profile_loops,
            nest_loops,
        )

        feature = getattr(node, 'name', None) or getattr(sk, 'name', '?')
        sketch_name = getattr(sk, 'name', '?') or '?'
        spline_face = self._spline_profile_face(sk, plane_obj, node)
        if spline_face is not None:
            return spline_face
        loops = closed_profile_loops(sk, feature=feature)
        if len(loops) == 1:
            groups = (ClassifiedFace(outer=loops[0], holes=()),)
        else:
            built = {}
            for loop in loops:
                wire = self._occ_wire(loop, plane_obj)
                built[id(loop)] = (
                    wire,
                    self._occ_face_from_wire(wire, loop.label),
                )

            def relate(left, right, built=built):
                return self._containment_by_classifier(left, right, built)

            groups = nest_loops(
                loops, feature=feature, sketch_name=sketch_name,
                relate=relate)
        faces = [
            self._occ_face_for_group(
                group, plane_obj, feature, sketch_name)
            for group in groups
        ]
        if len(faces) == 1:
            return faces[0]
        return self._compound_of_faces(faces)

    def _containment_by_classifier(self, left, right, built):
        """``a_inside_b``, ``b_inside_a``, ``disjoint`` or ``intersect``.

        The decision is ``_relate_wires``. A wire-to-wire distance at
        or below tolerance is an intersection before any point is
        classified, so a closed spline that crosses between the
        sample parameters is still a crossing. Curve samples of the
        smaller wire on the larger face decide containment only when
        the wires have a gap.
        """
        from kenforma.export.sketch_loops import loops_touch

        if loops_touch(left, right):
            return 'intersect'
        wire_a, face_a = built[id(left)]
        wire_b, face_b = built[id(right)]
        return self._relate_wires(wire_a, face_a, wire_b, face_b)

    def _relate_wires(self, wire_a, face_a, wire_b, face_b):
        """Containment of two built wires, without using their vertices.

        A closed circle, ellipse, or B-spline has one vertex, so a
        vertex test cannot see a crossing. ``BRepExtrema`` distance
        is that test, and it runs before the samples. The samples
        then say which wire is inside the other. Three parameters
        per edge are not enough to notice a spline that leaves a
        circle between them; a distance of zero does.
        """
        if self._wires_meet(wire_a, wire_b):
            return 'intersect'
        area_a = self._face_area_mm2(face_a)
        area_b = self._face_area_mm2(face_b)
        if area_a <= area_b:
            smaller, larger, contained = wire_a, face_b, 'a_inside_b'
        else:
            smaller, larger, contained = wire_b, face_a, 'b_inside_a'
        state = self._wire_against_face(smaller, larger)
        if state == 'in':
            return contained
        if state == 'intersect':
            return 'intersect'
        return 'disjoint'

    def _wire_against_face(self, wire, face) -> str:
        """``in``, ``out`` or ``intersect`` for ``wire`` against ``face``."""
        saw_in = False
        saw_out = False
        for point in self._curve_samples(wire):
            where = self._classify_point3d(face, point)
            if where in ('on', 'unknown'):
                return 'intersect'
            if where == 'in':
                saw_in = True
            elif where == 'out':
                saw_out = True
        if saw_in and saw_out:
            return 'intersect'
        if saw_in:
            return 'in'
        return 'out'

    @staticmethod
    def _wires_meet(wire_a, wire_b) -> bool:
        """True when the wires touch or cross.

        ``BRepExtrema_DistShapeShape`` measures the gap. Distance at
        or below 1e-5 mm — the same tolerance as
        ``BRepClass_FaceClassifier`` — is a touch or a crossing, and
        the caller raises the named overlap error. A closed spline
        can cross a circle between the three sample parameters and
        still have every sample inside; the distance is zero there.
        A failed extrema is not treated as a gap.
        """
        from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape

        extrema = BRepExtrema_DistShapeShape(wire_a, wire_b)
        extrema.Perform()
        if not extrema.IsDone() or extrema.NbSolution() == 0:
            return True
        return float(extrema.Value()) <= 1e-5

    @staticmethod
    def _curve_samples(wire):
        """Points on each edge at 1/4, 1/2 and 3/4 of its parameter.

        The endpoints are one vertex on a closed circle, ellipse, or
        B-spline, so they are not the sample. The mid-parameter point
        is on the curve and is not that vertex.
        """
        from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
        from OCC.Core.TopAbs import TopAbs_EDGE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods

        points = []
        explorer = TopExp_Explorer(wire, TopAbs_EDGE)
        while explorer.More():
            curve = BRepAdaptor_Curve(topods.Edge(explorer.Current()))
            first = curve.FirstParameter()
            last = curve.LastParameter()
            span = last - first
            for frac in (0.25, 0.5, 0.75):
                points.append(curve.Value(first + span * frac))
            explorer.Next()
        return points

    @staticmethod
    def _face_area_mm2(face) -> float:
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        props = GProp_GProps()
        brepgprop.SurfaceProperties(face, props)
        return abs(float(props.Mass()))

    @staticmethod
    def _classify_point3d(face, point) -> str:
        """``in``, ``out``, ``on`` or ``unknown`` for a millimetre point.

        The tolerance is 1e-5 mm: a hole that clears its wall is
        inside, and a point that sits on the wire is on it.
        """
        from OCC.Core.BRepClass import BRepClass_FaceClassifier
        from OCC.Core.TopAbs import TopAbs_IN, TopAbs_ON, TopAbs_OUT

        classifier = BRepClass_FaceClassifier()
        classifier.Perform(face, point, 1e-5)
        state = classifier.State()
        if state == TopAbs_IN:
            return 'in'
        if state == TopAbs_ON:
            return 'on'
        if state == TopAbs_OUT:
            return 'out'
        return 'unknown'

    def _occ_face_for_group(self, group, plane_obj, feature, sketch_name):
        """One ``TopoDS_Face`` for an outer loop and its holes.

        A plain loop keeps the wire orientation the author drew, which
        is what a single polyline, circle, ellipse or line loop used
        to build. A holed face is oriented from the wires themselves,
        each one against the plane normal. A circle is built
        counter-clockwise about that normal. A polygon follows the
        projected sketch order, which is the opposite sense on the XZ
        plane. Judging both from the 2D signed area, or flipping every
        hole together, leaves one of them wound the wrong way, and the
        face comes out invalid. Each wire is reversed on its own:
        the outer counter-clockwise about the normal, each hole the
        other way. ``BRepCheck_Analyzer`` has to accept that face, and
        the face area has to match the sketch area. A miss raises
        ``FeatureBuildError`` rather than a ``RuntimeError`` the
        evaluator would turn into a warning and a missing solid.
        """
        from kenforma.export.sketch_loops import loop_abs_area_m2

        if not group.holes:
            return self._occ_face_from_wire(
                self._occ_wire(group.outer, plane_obj),
                group.outer.label,
            )

        expected_mm2 = (
            loop_abs_area_m2(group.outer)
            - sum(loop_abs_area_m2(hole) for hole in group.holes)
        ) * 1.0e6
        try:
            face = self._occ_holed_face(group, plane_obj)
        except FeatureBuildError:
            raise
        except Exception as exc:
            detail = f'{type(exc).__name__}: {exc}'
            face = None
        else:
            detail = (
                'the face area did not match the sketch, or '
                'BRepCheck_Analyzer rejected the face'
            )
        if face is not None and (
                self._face_area_matches(face, expected_mm2)
                and self._shape_is_valid(face)):
            return face
        raise FeatureBuildError(
            f"'{feature}': sketch {sketch_name!r} profile "
            f"{group.outer.label!r} with {len(group.holes)} hole(s) "
            f"did not build a valid face: {detail}"
        )

    def _occ_holed_face(self, group, plane_obj):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

        normal = self._plane_normal(plane_obj)
        outer = self._occ_wire(group.outer, plane_obj)
        if not self._wire_ccw_about(outer, normal):
            outer = outer.Reversed()
        maker = BRepBuilderAPI_MakeFace(outer)
        if not maker.IsDone():
            raise FeatureBuildError(
                f"BRepBuilderAPI_MakeFace failed for {group.outer.label!r}"
            )
        for hole in group.holes:
            wire = self._occ_wire(hole, plane_obj)
            # A hole runs against the outer, so a wire that is already
            # counter-clockwise about the plane normal is reversed.
            if self._wire_ccw_about(wire, normal):
                wire = wire.Reversed()
            maker.Add(wire)
            if not maker.IsDone():
                raise FeatureBuildError(
                    f"BRepBuilderAPI_MakeFace failed adding hole "
                    f"{hole.label!r}"
                )
        return maker.Face()

    @staticmethod
    def _wire_ccw_about(wire, normal) -> bool:
        """True when ``wire`` turns counter-clockwise about ``normal``.

        The sign is the Newell area of samples on the wire, dotted
        with the plane normal. A circle built on that normal and a
        polygon projected onto XZ do not share a 2D winding, so the
        3D wire is what decides the reverse.
        """
        from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
        from OCC.Core.TopAbs import TopAbs_EDGE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods

        points = []
        explorer = TopExp_Explorer(wire, TopAbs_EDGE)
        while explorer.More():
            curve = BRepAdaptor_Curve(topods.Edge(explorer.Current()))
            first = curve.FirstParameter()
            span = curve.LastParameter() - first
            for frac in (0.0, 0.25, 0.5, 0.75):
                point = curve.Value(first + span * frac)
                points.append((point.X(), point.Y(), point.Z()))
            explorer.Next()
        if len(points) < 3:
            return True
        nx = ny = nz = 0.0
        for index, point in enumerate(points):
            nxt = points[(index + 1) % len(points)]
            nx += (point[1] - nxt[1]) * (point[2] + nxt[2])
            ny += (point[2] - nxt[2]) * (point[0] + nxt[0])
            nz += (point[0] - nxt[0]) * (point[1] + nxt[1])
        return (nx * normal[0] + ny * normal[1] + nz * normal[2]) > 0.0

    @staticmethod
    def _shape_is_valid(shape) -> bool:
        """True when ``BRepCheck_Analyzer`` accepts ``shape``.

        A hole wired the same way as the outer boundary fails this
        check. The builder reverses those wires before the face is
        returned.
        """
        from OCC.Core.BRepCheck import BRepCheck_Analyzer

        try:
            return bool(BRepCheck_Analyzer(shape).IsValid())
        except Exception:
            return False

    @staticmethod
    def _face_area_matches(face, expected_mm2) -> bool:
        """True when the built face has the sketch's area, in mm².

        A hole wired the wrong way round comes back as the outer disc
        (or as outer-plus-hole). That misses by the hole's own area,
        which is far more than a tenth of a percent.
        """
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        props = GProp_GProps()
        brepgprop.SurfaceProperties(face, props)
        actual = abs(float(props.Mass()))
        tol = max(1e-2, abs(expected_mm2) * 1e-3)
        return abs(actual - abs(expected_mm2)) <= tol

    def _occ_face_from_wire(self, wire, label):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

        face = BRepBuilderAPI_MakeFace(wire)
        if not face.IsDone():
            raise RuntimeError(
                f"BRepBuilderAPI_MakeFace failed for {label!r}"
            )
        return face.Face()

    def _occ_wire(self, loop, plane_obj):
        """Closed wire for one loop, in millimetres, on ``plane_obj``."""
        import math

        from OCC.Core.gp import gp_Pnt
        from OCC.Core.GC import GC_MakeArcOfCircle
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakePolygon,
            BRepBuilderAPI_MakeWire,
        )

        if loop.kind == 'circle':
            cx, cy, radius = loop.circle
            center = self._project_to_3d(plane_obj, cx, cy)
            normal = self._plane_normal(plane_obj)
            return self._circular_wire(center, normal, radius * 1000.0)

        if loop.kind == 'ellipse':
            from types import SimpleNamespace
            cx, cy, semi_a, semi_b, ang = loop.ellipse
            ellipse = SimpleNamespace(
                semi_major=semi_a,
                semi_minor=semi_b,
                angle_rad=ang,
                center=SimpleNamespace(x=cx, y=cy),
                name=loop.label,
            )
            return self._elliptical_wire(ellipse, plane_obj)

        if loop.kind == 'polygon':
            poly = BRepBuilderAPI_MakePolygon()
            for seg in loop.segments:
                wx, wy, wz = self._project_to_3d(
                    plane_obj, float(seg[1]), float(seg[2]))
                poly.Add(gp_Pnt(wx, wy, wz))
            poly.Close()
            if not poly.IsDone():
                raise RuntimeError(
                    f"BRepBuilderAPI_MakePolygon failed for {loop.label!r}"
                )
            return poly.Wire()

        maker = BRepBuilderAPI_MakeWire()
        for seg in loop.segments:
            kind = seg[0]
            if kind == 'line':
                p0 = self._project_to_3d(plane_obj, float(seg[1]), float(seg[2]))
                p1 = self._project_to_3d(plane_obj, float(seg[3]), float(seg[4]))
                edge = BRepBuilderAPI_MakeEdge(gp_Pnt(*p0), gp_Pnt(*p1))
            elif kind == 'arc':
                _k, cx, cy, radius, start, sweep = seg
                if abs(sweep) >= 2.0 * math.pi - 1e-6:
                    center = self._project_to_3d(plane_obj, cx, cy)
                    normal = self._plane_normal(plane_obj)
                    wire = self._circular_wire(
                        center, normal, radius * 1000.0)
                    if sweep < 0.0:
                        wire = wire.Reversed()
                    maker.Add(wire)
                    continue
                def _at(angle, cx=cx, cy=cy, radius=radius):
                    return self._project_to_3d(
                        plane_obj,
                        cx + radius * math.cos(angle),
                        cy + radius * math.sin(angle),
                    )
                curve = GC_MakeArcOfCircle(
                    gp_Pnt(*_at(start)),
                    gp_Pnt(*_at(start + 0.5 * sweep)),
                    gp_Pnt(*_at(start + sweep)),
                )
                if not curve.IsDone():
                    raise RuntimeError(
                        f"GC_MakeArcOfCircle failed for {loop.label!r}"
                    )
                edge = BRepBuilderAPI_MakeEdge(curve.Value())
            elif kind == 'conic':
                edge = BRepBuilderAPI_MakeEdge(
                    self._conic_geom(seg, plane_obj))
            elif kind == 'parabola':
                maker.Add(self._make_parabola_edge(seg, plane_obj, loop.label))
                continue
            elif kind == 'style_spline':
                _k, poles, degree, forward = seg
                pts = list(poles)
                if not forward:
                    pts = list(reversed(pts))
                geom = self._style_spline_bspline_geom(
                    pts, int(degree), plane_obj,
                )
                edge = BRepBuilderAPI_MakeEdge(geom)
            else:
                raise RuntimeError(
                    f"loop {loop.label!r} has an unexpected segment {kind!r}"
                )
            if not edge.IsDone():
                raise RuntimeError(
                    f"BRepBuilderAPI_MakeEdge failed for {loop.label!r}"
                )
            maker.Add(edge.Edge())
        if not maker.IsDone():
            raise RuntimeError(
                f"BRepBuilderAPI_MakeWire failed for {loop.label!r}"
            )
        return maker.Wire()

    def _compound_of_faces(self, faces):
        from OCC.Core.BRep import BRep_Builder
        from OCC.Core.TopoDS import TopoDS_Compound

        builder = BRep_Builder()
        compound = TopoDS_Compound()
        builder.MakeCompound(compound)
        for face in faces:
            builder.Add(compound, face)
        return compound

    def _profile_outer_wire(self, face, node, sk):
        """The one wire of a plain profile.

        Loft and sweep consume a single wire. A hole or a second outer
        profile must not be dropped on the floor: the outer wire alone
        would be a different solid, which is the failure this refuses.
        """
        from OCC.Core.BRepTools import breptools
        from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_WIRE
        from OCC.Core.TopExp import TopExp_Explorer

        label = getattr(sk, 'name', '?')
        if face is None or face.ShapeType() != TopAbs_FACE:
            raise FeatureBuildError(
                f"'{node.name}': sketch {label!r} has more than one "
                f"outer profile. A loft section or sweep profile is "
                f"one closed wire."
            )
        n_wires = 0
        explorer = TopExp_Explorer(face, TopAbs_WIRE)
        while explorer.More():
            n_wires += 1
            explorer.Next()
        if n_wires != 1:
            raise FeatureBuildError(
                f"'{node.name}': sketch {label!r} is a profile with "
                f"a hole. A loft or sweep of the outer wire alone "
                f"would drop the hole."
            )
        wire = breptools.OuterWire(face)
        if wire is None or wire.IsNull():
            raise FeatureBuildError(
                f"'{node.name}': sketch {label!r} produced no outer "
                f"wire, so there is no section to loft or sweep."
            )
        return wire

    # ── Feature builders ─────────────────────────────────────────────────────

    def _extrude(self, node, params):
        """Build a prism solid from the referenced sketch.

        The prism is extruded from the sketch's plane in the direction
        specified by ``params['direction']`` (e.g. ``'+Z'`` for an
        outward extrude, ``'-Z'`` for a cut going through the host).

        Historical bug — fixed Phase D3 A1 investigation:
        Before, this method ignored ``params['direction']`` and always
        extruded in the plane's outward normal direction. For a
        cut_extrude with ``direction='-Z'`` on a sketch sitting at the
        top of the host (e.g. bracket's bolt-hole sketch on
        ``offset_plane(XY_plane, offset=THICK)``), this produced a cut
        tool **above** the host instead of through it. The boolean op
        then produced degenerate "lid stub" topology with no
        cylindrical walls, and named-face binding for ``Cut1.wall``
        had nothing to match against.

        The fix flips the prism vector when the direction string is
        anti-parallel to the plane's outward normal. For directions
        perpendicular to the plane normal (e.g. extrude '+X' from an
        XY-plane sketch — unusual but legal), we emit a warning and
        fall back to the plane normal; D3+ would add proper off-axis
        extrude support.

        ``symmetric=True`` spans ``±depth/2`` about the sketch plane,
        the same rule ``Part.cut_extrude`` documents and the GPU
        compiler already emits for a cut. ``BRepPrimAPI_MakePrism``
        starts at the face, so the face is shifted back by half the
        depth along the extrusion direction and the prism still sweeps
        the full depth. The shift uses ``_prism_sign``, so a reversed
        direction and the plane-normal fallback both centre on the
        axis the prism actually travels. Pads and cuts share this
        method. ``up_to`` (through-all, next, or a face) together with
        ``symmetric`` is refused: a finite depth centred on the plane
        is not a span to both terminations. ``draft`` and ``thin`` on
        an ``extrude`` node are not applied here — a later ``draft``
        feature tapers the solid this method returns. A
        ``cut_extrude`` with ``thin`` / ``draft`` builds that tool
        here so the subtract matches the authored wall and taper.
        """
        from kenforma.geometry.wrap_sketch import WrapLoftError
        self._backstop_wrapped(node, params, WrapLoftError)
        from OCC.Core.gp import gp_Vec
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism

        sk, plane_obj = self._resolve_sketch(params)
        if sk is None:
            raise RuntimeError(f"Sketch '{params.get('sketch')}' not found")

        if params.get('symmetric') and params.get('up_to') not in (None, ''):
            up_to = params.get('up_to')
            raise FeatureBuildError(
                f"'{node.name}': symmetric=True with up_to="
                f"{up_to!r} is not built. A symmetric extrude "
                f"spans ±depth/2 about the sketch plane. "
                f"Through-all and up-to would have to run both "
                f"ways out to the termination, and this evaluator "
                f"does not. Pass a depth and leave up_to unset, "
                f"or drop symmetric."
            )

        depth = params.get('depth_si')
        if depth is None or depth <= 0:
            raise RuntimeError("Extrude depth missing or non-positive")

        if (getattr(node, 'kind', None) == 'cut_extrude'
                and (params.get('thin') or params.get('draft_si'))):
            return self._extrude_cut_thin_draft(
                node, params, sk, plane_obj, depth)

        face = self._sketch_to_face(sk, plane_obj, node)
        nx, ny, nz = self._plane_normal(plane_obj)
        depth_mm = depth * 1000.0
        sign = self._prism_sign(node, params, nx, ny, nz)
        from kenforma.geometry._propagation import extrude_face_shift_mm
        shift, depth_mm = extrude_face_shift_mm(
            params, (nx, ny, nz), sign, depth_mm)
        if any(shift):
            face = _translate_shape(face, *shift)

        prism_vec = gp_Vec(
            nx * depth_mm * sign,
            ny * depth_mm * sign,
            nz * depth_mm * sign,
        )
        prism = BRepPrimAPI_MakePrism(face, prism_vec)
        if not prism.IsDone():
            raise RuntimeError("BRepPrimAPI_MakePrism failed")
        solid = prism.Shape()
        if self._lineage is not None:
            self._lineage.register_prism_seed(
                node,
                prism,
                face,
                solid,
                is_cut=(getattr(node, 'kind', None) == 'cut_extrude'),
            )
        return solid

    def _extrude_cut_thin_draft(self, node, params, sk, plane_obj, depth):
        """Thin-wall and/or drafted cut tool for ``cut_extrude``.

        ``Part.extrude`` still stores ``thin`` / ``draft`` without
        applying them. Only a cut that asked for a wall or a taper
        comes through here, so an ordinary solid cut stays on
        ``MakePrism``.
        """
        from kenforma.geometry._propagation import extrude_face_shift_mm
        from kenforma.part._cut_extrude import (
            CUT_EXTRUDE_DRAFT_COLLAPSE,
            CUT_EXTRUDE_MULTI_LOOP,
            CUT_EXTRUDE_THIN_DRAFT_NEEDS_CLOSED,
            CUT_EXTRUDE_THIN_GE_HALF_WIDTH,
            cut_extrude_profiles,
            draft_offset_si,
            thin_profiles,
        )

        profiles = cut_extrude_profiles(sk)
        if len(profiles) > 1:
            raise FeatureBuildError(CUT_EXTRUDE_MULTI_LOOP)
        profile = profiles[0] if profiles else None
        if profile is None:
            raise FeatureBuildError(CUT_EXTRUDE_THIN_DRAFT_NEEDS_CLOSED)
        if profile[0] == 'open' and not (
                params.get('thin') and params.get('thickness_si')):
            raise FeatureBuildError(CUT_EXTRUDE_THIN_DRAFT_NEEDS_CLOSED)
        thin_si = params.get('thickness_si') if params.get('thin') else None
        thin_dir = str(params.get('thin_dir') or 'inward')
        draft_si = params.get('draft_si')
        draft_dir = str(params.get('draft_dir') or 'outward')
        try:
            outer, inner = thin_profiles(profile, thin_si, thin_dir)
            far_delta = draft_offset_si(depth, draft_si, draft_dir)
        except ValueError as exc:
            raise FeatureBuildError(str(exc)) from exc

        nx, ny, nz = self._plane_normal(plane_obj)
        depth_mm = float(depth) * 1000.0
        sign = self._prism_sign(node, params, nx, ny, nz)
        shift, depth_mm = extrude_face_shift_mm(
            params, (nx, ny, nz), sign, depth_mm)
        sweep = (
            nx * depth_mm * sign,
            ny * depth_mm * sign,
            nz * depth_mm * sign,
        )
        try:
            tool = self._prism_or_frustum(
                node, outer, plane_obj, sweep, far_delta)
            if inner is not None:
                core = self._prism_or_frustum(
                    node, inner, plane_obj, sweep, far_delta)
                tool = self._cut(tool, core)
        except ValueError as exc:
            msg = str(exc)
            if msg in (
                CUT_EXTRUDE_THIN_GE_HALF_WIDTH,
                CUT_EXTRUDE_DRAFT_COLLAPSE,
                CUT_EXTRUDE_MULTI_LOOP,
                CUT_EXTRUDE_THIN_DRAFT_NEEDS_CLOSED,
            ):
                raise FeatureBuildError(msg) from exc
            raise
        if tool is None:
            raise FeatureBuildError(
                f"'{node.name}': thin/draft cut tool failed to build."
            )
        if any(shift):
            tool = _translate_shape(tool, *shift)
        return tool

    def _prism_or_frustum(self, node, profile, plane_obj, sweep, far_delta_si):
        """Prism of ``profile``, or a ruled frustum when ``far_delta_si``."""
        from kenforma.part._cut_extrude import _offset_profile
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
        from OCC.Core.gp import gp_Vec

        start = self._profile_to_face(profile, plane_obj, node)
        if abs(float(far_delta_si)) <= 1e-16:
            prism = BRepPrimAPI_MakePrism(start, gp_Vec(*sweep))
            if not prism.IsDone():
                raise RuntimeError("BRepPrimAPI_MakePrism failed")
            return prism.Shape()
        try:
            far = _offset_profile(profile, far_delta_si)
        except ValueError as exc:
            from kenforma.part._cut_extrude import (
                CUT_EXTRUDE_DRAFT_COLLAPSE,
                CUT_EXTRUDE_THIN_GE_HALF_WIDTH,
            )
            if str(exc) == CUT_EXTRUDE_THIN_GE_HALF_WIDTH:
                raise FeatureBuildError(CUT_EXTRUDE_DRAFT_COLLAPSE) from exc
            raise
        start_wire = self._profile_to_wire(profile, plane_obj, node)
        end_wire = _translate_shape(
            self._profile_to_wire(far, plane_obj, node), *sweep)
        return self._ruled_frustum(node, start_wire, end_wire)

    def _ruled_frustum(self, node, start_wire, end_wire):
        from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_ThruSections

        maker = BRepOffsetAPI_ThruSections(True, True)
        maker.AddWire(start_wire)
        maker.AddWire(end_wire)
        maker.Build()
        if not maker.IsDone():
            raise FeatureBuildError(
                f"'{node.name}': drafted cut tool failed to build."
            )
        shape = maker.Shape()
        if shape is None or shape.IsNull():
            raise FeatureBuildError(
                f"'{node.name}': drafted cut tool failed to build."
            )
        return shape

    def _profile_to_wire(self, profile, plane_obj, node):
        kind = profile[0]
        if kind == 'circle':
            _k, cx, cy, radius = profile
            center = self._project_to_3d(plane_obj, cx, cy)
            normal = self._plane_normal(plane_obj)
            return self._circular_wire(center, normal, radius * 1000.0)
        if kind == 'ellipse':
            from types import SimpleNamespace

            _k, cx, cy, semi_a, semi_b, ang = profile
            ellipse = SimpleNamespace(
                semi_major=semi_a,
                semi_minor=semi_b,
                angle_rad=ang,
                center=SimpleNamespace(x=cx, y=cy),
                name=getattr(node, 'name', 'ellipse'),
            )
            return self._elliptical_wire(ellipse, plane_obj)
        if kind == 'polygon':
            return self._polygon_wire(profile[1], plane_obj, closed=True)
        from kenforma.part._cut_extrude import (
            CUT_EXTRUDE_THIN_DRAFT_NEEDS_CLOSED,
        )
        raise FeatureBuildError(CUT_EXTRUDE_THIN_DRAFT_NEEDS_CLOSED)

    def _profile_to_face(self, profile, plane_obj, node):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

        wire = self._profile_to_wire(profile, plane_obj, node)
        face = BRepBuilderAPI_MakeFace(wire)
        if not face.IsDone():
            raise RuntimeError(
                f"BRepBuilderAPI_MakeFace failed for {node.name!r}"
            )
        return face.Face()

    def _polygon_wire(self, pts_si, plane_obj, *, closed: bool = True):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
        from OCC.Core.gp import gp_Pnt

        maker = BRepBuilderAPI_MakePolygon()
        for x, y in pts_si:
            maker.Add(gp_Pnt(*self._project_to_3d(plane_obj, x, y)))
        if closed:
            maker.Close()
        if not maker.IsDone():
            raise RuntimeError("BRepBuilderAPI_MakePolygon failed")
        return maker.Wire()

    def _prism_sign(self, node, params, nx, ny, nz) -> float:
        """``+1`` along +normal, ``-1`` along -normal.

        Same rule ``_extrude`` and the countersink cone use, so a
        ``-Z`` cut from a top face still travels into the host.
        """
        direction_str = params.get('direction', '+Z')
        try:
            dir_vec = _parse_axis_string(direction_str)
        except ValueError:
            dir_vec = None
        if dir_vec is None:
            return 1.0
        dot = nx * dir_vec[0] + ny * dir_vec[1] + nz * dir_vec[2]
        if dot > 0.5:
            return 1.0
        if dot < -0.5:
            return -1.0
        # Direction is roughly perpendicular to plane normal —
        # non-axial extrude. Not yet supported; warn and use
        # +normal so something gets built.
        self._warnings.append(
            f"Feature {node.name!r} requested direction "
            f"{direction_str!r} but the sketch plane's normal is "
            f"({nx:+.2f}, {ny:+.2f}, {nz:+.2f}); non-axial extrudes "
            f"are not yet supported. Falling back to plane normal."
        )
        return 1.0

    def _countersink_cone(self, node, params):
        """Truncated cone matching the #656 viewport stamps.

        A countersink is still ``cut_extrude`` of the large-end
        circle in the tree. After #656 the viewport is
        ``sdf_frustum`` from ``hole_countersink_*``. Exporting that
        circle as a cylinder would be a different solid. Incomplete
        stamps raise ``FeatureBuildError`` rather than that cylinder.
        """
        r_large, r_small, depth, _angle = countersink_cone_or_refuse(
            params, name=node.name)

        sk, plane_obj = self._resolve_sketch(params)
        if sk is None:
            raise FeatureBuildError(
                f"'{node.name}': countersink cone has no sketch "
                f"{params.get('sketch')!r} to place its axis."
            )
        circles = list(getattr(sk, '_circles', {}).values())
        if len(circles) != 1:
            raise FeatureBuildError(
                f"'{node.name}': countersink cone needs exactly one "
                f"circle to place the axis; sketch "
                f"{getattr(sk, 'name', '?')!r} has {len(circles)}."
            )
        circ = circles[0]
        cx2, cy2 = float(circ.center.x), float(circ.center.y)
        wx, wy, wz = self._project_to_3d(plane_obj, cx2, cy2)
        nx, ny, nz = self._plane_normal(plane_obj)
        sign = self._prism_sign(node, params, nx, ny, nz)

        from OCC.Core.gp import gp_Pnt, gp_Dir, gp_Ax2
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCone

        ax = gp_Ax2(
            gp_Pnt(wx, wy, wz),
            gp_Dir(nx * sign, ny * sign, nz * sign),
        )
        r1_mm = r_large * 1000.0
        r2_mm = r_small * 1000.0
        h_mm = depth * 1000.0
        try:
            shape = BRepPrimAPI_MakeCone(ax, r1_mm, r2_mm, h_mm).Shape()
        except Exception as exc:
            raise FeatureBuildError(
                f"'{node.name}': BRepPrimAPI_MakeCone (countersink) "
                f"failed: r1={r1_mm:.4f}mm, r2={r2_mm:.4f}mm, "
                f"h={h_mm:.4f}mm — {type(exc).__name__}: {exc}"
            ) from exc
        if shape is None or shape.IsNull():
            raise FeatureBuildError(
                f"'{node.name}': BRepPrimAPI_MakeCone (countersink) "
                f"produced a null shape (r1={r1_mm:.4f}, r2={r2_mm:.4f}, "
                f"h={h_mm:.4f})."
            )
        return shape

    def _revolve(self, node, params):
        """Build a revolve solid from the referenced sketch.

        Two-direction (``angle2_rad`` or ``angle2_deg``) rotates the
        face back by ``angle2`` and sweeps the total ``angle +
        angle2``. Thin (``thin_si``) revolves the profile and an
        inward offset and subtracts, so the wall thickness is the
        authored thin.
        """
        from kenforma.geometry._propagation import (
            _revolve_angle2_rad,
            revolve_sweep_angle_rad,
        )
        from kenforma.geometry.wrap_sketch import WrapLoftError
        self._backstop_wrapped(node, params, WrapLoftError)
        from OCC.Core.gp import gp_Pnt, gp_Dir, gp_Ax1
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeRevol

        sk, plane_obj = self._resolve_sketch(params)
        if sk is None:
            raise RuntimeError(f"Sketch '{params.get('sketch')}' not found")

        face = self._sketch_to_face(sk, plane_obj, node)

        axis_pt  = params.get('axis_point', [0.0, 0.0, 0.0])
        axis_dir = params.get('axis_dir',   [0.0, 0.0, 1.0])
        angle    = revolve_sweep_angle_rad(params)
        if angle is None:
            angle = 2 * 3.141592653589793
        angle2 = _revolve_angle2_rad(params) or 0.0

        ax = gp_Ax1(
            gp_Pnt(
                float(axis_pt[0]) * 1000.0,
                float(axis_pt[1]) * 1000.0,
                float(axis_pt[2]) * 1000.0,
            ),
            gp_Dir(float(axis_dir[0]), float(axis_dir[1]), float(axis_dir[2])),
        )
        if angle2:
            from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
            from OCC.Core.gp import gp_Trsf
            trsf = gp_Trsf()
            trsf.SetRotation(ax, -float(angle2))
            face = BRepBuilderAPI_Transform(face, trsf, True).Shape()
        thin_si = params.get('thin_si')
        if thin_si is not None:
            try:
                wall = float(thin_si)
            except (TypeError, ValueError):
                wall = 0.0
            if wall > 0.0:
                inner_face = self._thin_revolve_inner_face(
                    sk, plane_obj, node, wall)
                if angle2:
                    inner_face = BRepBuilderAPI_Transform(
                        inner_face, trsf, True).Shape()
                outer = BRepPrimAPI_MakeRevol(face, ax, float(angle))
                inner = BRepPrimAPI_MakeRevol(inner_face, ax, float(angle))
                if not outer.IsDone() or not inner.IsDone():
                    raise RuntimeError("BRepPrimAPI_MakeRevol failed")
                return self._cut(outer.Shape(), inner.Shape())
        revol = BRepPrimAPI_MakeRevol(face, ax, float(angle))
        if not revol.IsDone():
            raise RuntimeError("BRepPrimAPI_MakeRevol failed")
        return revol.Shape()

    def _thin_revolve_inner_face(self, sk, plane_obj, node, thin_si):
        """Planar face of the inward-offset thin-revolve profile."""
        from kenforma.geometry._propagation import offset_closed_polyline
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeFace,
            BRepBuilderAPI_MakePolygon,
        )
        from OCC.Core.gp import gp_Pnt

        polylines = list(getattr(sk, '_polylines', {}).values())
        if not polylines:
            raise FeatureBuildError(
                f"'{node.name}': a thin revolve needs a closed polyline "
                f"profile to offset."
            )
        points = list(getattr(polylines[0], 'points_si', ()) or ())
        inner = offset_closed_polyline(points, float(thin_si))
        if len(inner) < 3:
            raise FeatureBuildError(
                f"'{node.name}': thin offset of the revolve profile "
                f"did not produce a closed section."
            )
        poly = BRepBuilderAPI_MakePolygon()
        for x, y in inner:
            wx, wy, wz = self._project_to_3d(plane_obj, float(x), float(y))
            poly.Add(gp_Pnt(wx, wy, wz))
        poly.Close()
        if not poly.IsDone():
            raise RuntimeError(
                "BRepBuilderAPI_MakePolygon failed for thin revolve offset"
            )
        face = BRepBuilderAPI_MakeFace(poly.Wire())
        if not face.IsDone():
            raise RuntimeError(
                "BRepBuilderAPI_MakeFace failed for thin revolve offset"
            )
        return face.Face()

    def _sweep(self, node, params):
        """Build a sweep solid: frustum on +Z, or a pipe along ``spine``.

        Without ``params['spine']`` this is the straight concentric
        reducer: cone or cylinder from ``r_start`` / ``r_end`` /
        ``length_si`` at ``z_offset``. The start-circle centre
        supplies XY so an offset bore sits on that circle, not
        the world origin (origin-centred sketches stay put).
        With a spine sketch the start (and optional end) circle
        is ``MakePipeShell`` along that open wire.

        For ``cut_sweep`` (kind ``'sweep'`` with ``hollow=True``),
        the same shape is produced and the caller cuts it from
        the accumulator — including an import-only body via
        ``_cut_imported_bodies``.
        """
        from kenforma.geometry.sweep_path import is_general_sweep
        from kenforma.geometry.wrap_sketch import WrapLoftError
        self._backstop_wrapped(node, params, WrapLoftError)
        if is_general_sweep(params):
            return self._sweep_general(node, params)
        if params.get('spine'):
            return self._sweep_along_spine(node, params)

        from OCC.Core.gp import gp_Pnt, gp_Dir, gp_Ax2
        from OCC.Core.BRepPrimAPI import (
            BRepPrimAPI_MakeCone,
            BRepPrimAPI_MakeCylinder,
        )

        r_start_si = params.get('r_start')
        r_end_si   = params.get('r_end')
        length_si  = params.get('length_si')
        z_offset_si = params.get('z_offset', 0.0)

        if r_start_si is None or r_end_si is None or length_si is None:
            raise RuntimeError(
                f"sweep feature missing r_start, r_end, or length_si "
                f"(got r_start={r_start_si}, r_end={r_end_si}, "
                f"length_si={length_si})"
            )

        # Convert SI metres to OCC mm
        r_start_mm = float(r_start_si)  * 1000.0
        r_end_mm   = float(r_end_si)    * 1000.0
        length_mm  = float(length_si)   * 1000.0
        z_off_mm   = float(z_offset_si) * 1000.0

        if r_start_mm <= 0.0 or r_end_mm <= 0.0:
            raise RuntimeError(
                f"sweep radii must be positive (got {r_start_mm}, {r_end_mm} mm)"
            )
        if length_mm <= 0.0:
            raise RuntimeError(
                f"sweep length must be positive (got {length_mm} mm)"
            )

        # Local axis frame: XY from the start circle (origin if
        # the sketch is concentric or missing), Z from z_offset.
        bx, by = 0.0, 0.0
        start_name = params.get('sketch_start')
        if start_name:
            sk, plane_obj = self._sketches_by_name.get(
                start_name, (None, None))
            circles = list(getattr(sk, '_circles', {}).values()) if sk else []
            if circles:
                circ = circles[0]
                wx, wy, _wz = self._project_to_3d(
                    plane_obj,
                    float(circ.center.x),
                    float(circ.center.y),
                )
                bx, by = float(wx), float(wy)
        base = gp_Pnt(bx, by, z_off_mm)
        ax = gp_Ax2(base, gp_Dir(0.0, 0.0, 1.0))

        # Cylinder for equal radii (cleaner B-rep); cone for tapers.
        # Note on the IsDone() trap: BRepPrimAPI_MakeCone and
        # BRepPrimAPI_MakeCylinder inherit IsDone() from
        # BRepBuilderAPI_MakeShape but don't reliably set it to True
        # right after construction. The canonical pythonocc pattern is
        # to call .Shape() directly and let it raise on geometry
        # problems. (Trying to gate on IsDone() incorrectly reported
        # "MakeCone/Cylinder failed" on all four pipe_reducer sweeps in
        # Andrew's first run, even though the geometry was valid.)
        try:
            if abs(r_start_mm - r_end_mm) < 1e-9:
                maker = BRepPrimAPI_MakeCylinder(ax, r_start_mm, length_mm)
            else:
                maker = BRepPrimAPI_MakeCone(ax, r_start_mm, r_end_mm, length_mm)
            shape = maker.Shape()
        except Exception as e:
            kind = 'Cylinder' if abs(r_start_mm - r_end_mm) < 1e-9 else 'Cone'
            raise RuntimeError(
                f"BRepPrimAPI_Make{kind} (sweep) failed: "
                f"r_start={r_start_mm:.4f}mm, r_end={r_end_mm:.4f}mm, "
                f"length={length_mm:.4f}mm, z_offset={z_off_mm:.4f}mm — "
                f"underlying error: {type(e).__name__}: {e}"
            ) from e

        if shape is None or shape.IsNull():
            raise RuntimeError(
                f"BRepPrimAPI sweep produced a null shape "
                f"(r_start={r_start_mm:.4f}, r_end={r_end_mm:.4f}, "
                f"length={length_mm:.4f}, z_offset={z_off_mm:.4f})"
            )
        return shape

    def _sweep_along_spine(self, node, params):
        """Circular section(s) swept along a named spine wire.

        ``BRepOffsetAPI_MakePipeShell`` with Frenet mode
        (``SetMode(True)``). The circle is added with contact off
        and correction on. Contact would translate an already-centred
        profile until the path start sat on the profile edge, one
        tube radius off the sketched path. Correction turns a circle
        that lies in the path's plane until it is perpendicular to
        the tangent; without it that circle exports a solid of no
        volume. One circle is a constant pipe; two different radii
        are a taper along the path. An empty or missing spine raises.
        A solid with no volume raises rather than being exported.
        A circle whose centre is more than 1e-6 m from the spine
        wire warns. A Frenet pipe-shell keeps that section where
        it was sketched. A sharp taper is a frustum chain along
        the spine, so the section is placed on the spine.
        """
        from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell

        spine_name = params.get('spine')
        sk, plane_obj = self._sketches_by_name.get(
            spine_name, (None, None))
        if sk is None:
            raise FeatureBuildError(
                f"'{node.name}': spine {spine_name!r} is not a "
                f"sketch in this part, so there is no path to sweep."
            )
        spine_wire = self._open_wire(sk, plane_obj, node, role='spine')

        start_name = params.get('sketch_start')
        end_name = params.get('sketch_end')
        profiles = []
        centres_mm = []
        radii_mm = []
        for sketch_name in (start_name, end_name):
            if not sketch_name:
                continue
            psk, pplane = self._sketches_by_name.get(
                sketch_name, (None, None))
            if psk is None:
                raise FeatureBuildError(
                    f"'{node.name}': section {sketch_name!r} is not a "
                    f"sketch in this part, so there is no profile to "
                    f"sweep."
                )
            circles = list(getattr(psk, '_circles', {}).values())
            if len(circles) != 1:
                raise FeatureBuildError(
                    f"'{node.name}': sketch {getattr(psk, 'name', '?')!r} "
                    f"must contain exactly one circle to sweep along "
                    f"a spine."
                )
            circ = circles[0]
            # Sketch radius is SI metres; this builder works in mm.
            radii_mm.append(float(circ.radius) * 1000.0)
            centres_mm.append(self._project_to_3d(
                pplane,
                float(circ.center.x),
                float(circ.center.y),
            ))
            try:
                face = self._sketch_to_face(psk, pplane, node)
            except FeatureBuildError:
                raise
            except Exception as exc:
                raise FeatureBuildError(
                    f"'{node.name}': sweep profile "
                    f"{getattr(psk, 'name', '?')!r} has no circle "
                    f"this builder can read ({exc})."
                ) from exc
            wire = self._profile_outer_wire(face, node, psk)
            profiles.append(wire)
            if start_name == end_name:
                radii_mm = radii_mm[:1]
                break

        if not profiles:
            raise FeatureBuildError(
                f"'{node.name}': a sweep along a spine needs a "
                f"circular profile."
            )

        # Distance to the spine wire, not to the path start: a
        # circle at the sketch origin is on the wire when the wire
        # passes through the origin, even if the path begins elsewhere.
        # 1e-6 m, in the millimetres this builder works in.
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
        from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape
        from OCC.Core.gp import gp_Pnt

        off_spine_mm = 1e-3
        off_spine_gaps = []
        for centre in centres_mm:
            try:
                vertex = BRepBuilderAPI_MakeVertex(
                    gp_Pnt(float(centre[0]), float(centre[1]),
                           float(centre[2]))
                ).Vertex()
                extrema = BRepExtrema_DistShapeShape(spine_wire, vertex)
                extrema.Perform()
                if not extrema.IsDone() or extrema.NbSolution() == 0:
                    continue
                gap_mm = max(0.0, float(extrema.Value()))
            except Exception:
                continue
            if gap_mm > off_spine_mm:
                off_spine_gaps.append(gap_mm)

        # pythonocc 7.9 and 8.0.1 MakePipeShell, in the default
        # Transformed transition, sweeps only the first straight
        # leg of a sharp polyline. A second profile on that same
        # call is not done at all (the expansion-loop bore).
        # Equal radii are one constant section — the second
        # circle is the same pipe — so it is dropped and the
        # single-profile sweep, which does finish, is used.
        # A sharp taper is built leg by leg as cones: the
        # pipe-shell taper comes back as BSplines, and the
        # binder names those laterals as cones. Those cones
        # sit on the spine, not at an off-spine sketch.
        if (len(profiles) == 2 and len(radii_mm) == 2
                and abs(radii_mm[0] - radii_mm[1]) <= 1e-4):
            profiles = profiles[:1]
            radii_mm = radii_mm[:1]
        sharp_legs = _sharp_polyline_legs(spine_wire)
        use_frusta = bool(sharp_legs) and len(profiles) == 2
        if use_frusta:
            placement = 'The section is placed on the spine.'
        else:
            placement = 'The section stays where it was sketched.'
        for gap_mm in off_spine_gaps:
            self._warnings.append(
                f"'{node.name}': the circle centre is "
                f"{gap_mm:.4g} mm off the spine. {placement}"
            )
        try:
            if use_frusta:
                shape = _frustum_chain(sharp_legs, radii_mm[0], radii_mm[1])
            else:
                shape = _pipe_shell(
                    spine_wire, profiles, miter=sharp_legs is not None)
        except FeatureBuildError as exc:
            msg = str(exc)
            if msg.startswith(f"'{node.name}'"):
                raise
            raise FeatureBuildError(f"'{node.name}': {msg}") from exc
        except Exception as exc:
            raise FeatureBuildError(
                f"'{node.name}': sweep along spine {spine_name!r} "
                f"failed ({type(exc).__name__}: {exc}). The spine "
                f"may not be a single open curve, or the profile "
                f"may not be a circle. This refuses rather than "
                f"exporting a part without the sweep its author "
                f"asked for."
            ) from exc

        if shape is None or shape.IsNull():
            raise FeatureBuildError(
                f"'{node.name}': sweep along spine {spine_name!r} "
                f"produced no solid."
            )
        if self._solid_volume(shape) <= 0.0:
            raise FeatureBuildError(
                f"'{node.name}': sweep along spine {spine_name!r} "
                f"produced a solid with no volume. This refuses "
                f"rather than exporting an empty solid."
            )
        return shape

    def _sweep_general(self, node, params):
        """General MakePipeShell sweep: helix, polyline, or a non-circle section.

        Calls ``pipe_shell_plan`` / ``pipe_shell_builder`` with both
        Add flags explicit. The circle block does not come through here.
        """
        from kenforma.geometry.sweep_path import (
            PROFILE_DISTANCE_LIMIT_M,
            TWIST_MULTI_EDGE,
            far_from_path_message,
            has_hole_message,
            no_volume_reason,
            not_closed_message,
            pipe_shell_plan,
            profile_has_circle,
            section_correction,
            self_intersection_message,
        )

        try:
            path_kind, spine, path_node = self._general_sweep_spine(node, params)
            start_name = params.get('sketch_start')
            end_name = params.get('sketch_end')
            guide_names = list(params.get('guides') or [])
            thin_si = params.get('thin_si')
            psk, pplane, face, wire = self._general_sweep_profile(
                node, start_name, allow_open=thin_si is not None)
            if end_name and end_name != start_name:
                self._general_sweep_profile(
                    node, end_name, allow_open=thin_si is not None)
            section = face if face is not None else wire
            if section is not None:
                self._refuse_profile_far_from_path(node, spine, section)
            start_sk, _ = self._sketches_by_name.get(start_name, (None, None))
            end_sk, _ = self._sketches_by_name.get(
                end_name or start_name, (None, None))
            circle = bool(
                start_sk is not None
                and end_sk is not None
                and profile_has_circle(start_sk, path_kind)
                and profile_has_circle(end_sk, path_kind)
            )
            twist = params.get('twist_rad') is not None or params.get(
                'twist_law') is not None
            scale = params.get('scale')
            scale_kind = None
            if scale is not None:
                scale_kind = 'samples' if len(scale) > 2 else 'linear'
            plan = pipe_shell_plan(
                path_kind,
                profile_has_circle=circle,
                orientation=params.get('orientation'),
                binormal=params.get('binormal'),
                twist=twist,
                scale=scale_kind,
                guides=bool(guide_names),
                thin=thin_si is not None,
            )
            if plan.legacy is not None:
                raise FeatureBuildError(
                    f"'{node.name}': a general sweep reached the "
                    f"legacy {plan.legacy} plan."
                )
            correction = plan.add_correction
            if correction is None:
                correction = plan.law_correction
            if correction is None:
                correction = section_correction(plan.base_frame or 'frenet')
            n_edges = self._wire_edge_count(spine)
            if twist and n_edges > 1:
                raise FeatureBuildError(TWIST_MULTI_EDGE)
            if len(guide_names) > 1:
                from kenforma.geometry.sweep_path import GUIDE_TOO_MANY
                raise FeatureBuildError(
                    GUIDE_TOO_MANY.format(name=node.name, n=len(guide_names)))
            if guide_names and n_edges > 1:
                from kenforma.geometry.sweep_path import GUIDE_MULTI_EDGE
                raise FeatureBuildError(
                    GUIDE_MULTI_EDGE.format(name=node.name))
            aux = None
            if plan.frame == 'aux' and n_edges <= 1 and not guide_names:
                aux = self._twist_auxiliary_wire(
                    spine, params, plan.base_frame or 'frenet')
            guide_wire = None
            if guide_names:
                guide_wire = self._sweep_guide_wire(node, guide_names[0])
            inner_wire = None
            if thin_si is not None:
                wire, inner_wire = self._thin_sweep_wires(
                    node, params, wire, face, psk, pplane)
            shape = self._make_pipe_shell(
                spine, wire, plan, params, node,
                aux=aux, correction=correction, scale=scale,
                guide=guide_wire,
            )
            if inner_wire is not None:
                inner = self._make_pipe_shell(
                    spine, inner_wire, plan, params, node,
                    aux=aux, correction=correction, scale=scale,
                    guide=guide_wire,
                )
                shape = self._cut(shape, inner)
        except (
            SweepProfileNotClosed, SweepProfileFarFromPath,
            SweepSelfIntersection, SweepProfileHasHole, SweepNoVolume,
            FeatureBuildError,
        ):
            raise
        except Exception as exc:
            # pythonocc-core 8.0.1 raises RuntimeError; Standard_Failure
            # is not a BaseException and cannot be caught.
            raise FeatureBuildError(
                f"'{node.name}': sweep failed "
                f"({type(exc).__name__}: {exc})."
            ) from exc

        solid_ok = True
        if hasattr(shape, 'IsNull') and shape.IsNull():
            solid_ok = False
        volume = self._solid_volume(shape) if solid_ok else float('nan')
        refused = no_volume_reason(node.name, volume)
        if refused:
            raise SweepNoVolume(refused)
        self._refuse_self_intersecting_sweep(node, shape)
        if face is None:
            face = self._face_from_closed_wire(wire, node)
        self._orientation_postcheck(node, params, face, spine)
        return shape

    def _general_sweep_spine(self, node, params):
        """``(path_kind, spine_wire, path_node)`` for a general sweep."""
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeWire,
        )
        from OCC.Core.gp import gp_Pnt

        path_name = params.get('path_feature')
        if path_name:
            path_node = self._path_by_name.get(path_name)
            if path_node is None:
                raise FeatureBuildError(
                    f"'{node.name}': path {path_name!r} is not a "
                    f"helix, polyline path, or 3D sketch in this part."
                )
            if path_node.kind == 'helix':
                helix = self._helix_wire_from_params(path_node.params or {})
                from OCC.Core.TopAbs import TopAbs_EDGE
                if helix.ShapeType() == TopAbs_EDGE:
                    helix = BRepBuilderAPI_MakeWire(helix).Wire()
                return (
                    'helix',
                    helix,
                    path_node,
                )
            if path_node.kind == 'sketch_3d':
                sketch = (path_node.params or {}).get('sketch')
                if sketch is None:
                    raise FeatureBuildError(
                        f"'{node.name}': 3D sketch {path_name!r} "
                        f"has no path."
                    )
                points = sketch.path_points_si()
                return (
                    'polyline',
                    self._polyline_wire_from_params({'points_si': points}),
                    path_node,
                )
            return (
                'polyline',
                self._polyline_wire_from_params(path_node.params or {}),
                path_node,
            )
        spine_name = params.get('spine')
        if spine_name:
            sk, plane_obj = self._sketches_by_name.get(
                spine_name, (None, None))
            if sk is None:
                raise FeatureBuildError(
                    f"'{node.name}': spine {spine_name!r} is not a "
                    f"sketch in this part, so there is no path to sweep."
                )
            return (
                'sketch',
                self._open_wire(sk, plane_obj, node, role='spine'),
                None,
            )
        length_si = params.get('length_si')
        if length_si is None:
            raise FeatureBuildError(
                f"'{node.name}': a general sweep needs a path or a length."
            )
        z_off = float(params.get('z_offset') or 0.0) * 1000.0
        length_mm = float(length_si) * 1000.0
        edge = BRepBuilderAPI_MakeEdge(
            gp_Pnt(0.0, 0.0, z_off),
            gp_Pnt(0.0, 0.0, z_off + length_mm),
        ).Edge()
        return 'straight', BRepBuilderAPI_MakeWire(edge).Wire(), None

    def _general_sweep_profile(self, node, sketch_name, *, allow_open=False):
        """Profile face and outer wire. Raises the item-6 classes."""
        from OCC.Core.BRepTools import breptools
        from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_WIRE
        from OCC.Core.TopExp import TopExp_Explorer

        from kenforma.geometry.sweep_path import (
            has_hole_message, not_closed_message,
        )

        if not sketch_name:
            raise SweepProfileNotClosed(not_closed_message(node.name))
        psk, pplane = self._sketches_by_name.get(sketch_name, (None, None))
        if psk is None:
            raise FeatureBuildError(
                f"'{node.name}': section {sketch_name!r} is not a "
                f"sketch in this part, so there is no profile to sweep."
            )
        if allow_open and self._sketch_is_open_thin_profile(psk):
            return psk, pplane, None, self._open_wire(
                psk, pplane, node, role='profile')
        try:
            face = self._sketch_to_face(psk, pplane, node)
        except FeatureBuildError:
            raise SweepProfileNotClosed(not_closed_message(node.name))
        except Exception as exc:
            raise SweepProfileNotClosed(not_closed_message(node.name)) from exc
        if face is None or face.ShapeType() != TopAbs_FACE:
            raise SweepProfileNotClosed(not_closed_message(node.name))
        n_wires = 0
        explorer = TopExp_Explorer(face, TopAbs_WIRE)
        while explorer.More():
            n_wires += 1
            explorer.Next()
        if n_wires > 1:
            raise SweepProfileHasHole(has_hole_message(node.name))
        if n_wires < 1:
            raise SweepProfileNotClosed(not_closed_message(node.name))
        wire = breptools.OuterWire(face)
        if wire is None or wire.IsNull():
            raise SweepProfileNotClosed(not_closed_message(node.name))
        return psk, pplane, face, wire

    def _face_from_closed_wire(self, wire, node):
        """Face of a closed thin-strip wire. Refuses if the face cannot be built."""
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
        from OCC.Core.TopAbs import TopAbs_FACE

        from kenforma.geometry.sweep_path import THIN_FACE

        refused = FeatureBuildError(THIN_FACE.format(name=node.name))
        if wire is None or wire.IsNull():
            raise refused
        maker = BRepBuilderAPI_MakeFace(wire, True)
        if not maker.IsDone():
            raise refused
        face = maker.Face()
        if face is None or face.IsNull() or face.ShapeType() != TopAbs_FACE:
            raise refused
        return face

    def _refuse_profile_far_from_path(self, node, spine, face):
        from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape
        from OCC.Core.BRepTools import BRepTools_WireExplorer
        from OCC.Core.TopAbs import TopAbs_EDGE
        from OCC.Core.TopExp import topexp
        from OCC.Core.TopoDS import topods

        from kenforma.geometry.sweep_path import (
            PROFILE_DISTANCE_LIMIT_M, far_from_path_message,
        )

        try:
            # pythonocc-core 8.0.1 wraps FirstVertex for Edge only.
            if spine.ShapeType() == TopAbs_EDGE:
                vertex = topexp.FirstVertex(topods.Edge(spine))
            else:
                explorer = BRepTools_WireExplorer(spine)
                vertex = explorer.CurrentVertex()
            extrema = BRepExtrema_DistShapeShape(vertex, face)
            extrema.Perform()
            if not extrema.IsDone() or extrema.NbSolution() == 0:
                raise SweepProfileFarFromPath(far_from_path_message(node.name))
            gap_m = max(0.0, float(extrema.Value()) / 1000.0)
        except SweepProfileFarFromPath:
            raise
        except Exception as exc:
            raise SweepProfileFarFromPath(
                far_from_path_message(node.name)) from exc
        if gap_m > PROFILE_DISTANCE_LIMIT_M:
            raise SweepProfileFarFromPath(far_from_path_message(node.name))

    def _refuse_self_intersecting_sweep(self, node, shape):
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Check

        from kenforma.geometry.sweep_path import self_intersection_message

        check = BRepAlgoAPI_Check(shape)
        if hasattr(check, 'Perform'):
            check.Perform()
        if not check.IsValid():
            raise SweepSelfIntersection(self_intersection_message(node.name))

    def _orientation_postcheck(self, node, params, face, spine):
        """O2: sample the section at most four times and check the law.

        The sample angles are ``orientation_postcheck_samples`` (tilt
        axis, opposite, and ±90°). At each sample the profile-face
        normal must be defined. A profile in the path's plane
        (``|n · T_start|`` under ``ORIENTATION_DEGENERATE_DOT``) is
        refused. A finite tilt is not: the spec's XZ helix volume is
        ``area · cos γ · L`` with no bound on ``γ``.
        """
        import math

        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.BRepLProp import BRepLProp_SLProps
        from OCC.Core.TopAbs import TopAbs_REVERSED

        from kenforma.geometry.sweep_path import (
            ORIENTATION_DEGENERATE_DOT,
            ORIENTATION_MISMATCH,
            orientation_postcheck_samples,
        )

        tilt = float((params or {}).get('tilt_axis_deg') or 0.0)
        samples = orientation_postcheck_samples(tilt)
        self._last_orientation_samples = samples
        expected = self._spine_start_tangent(spine)
        if expected is None or face is None:
            raise FeatureBuildError(ORIENTATION_MISMATCH.format(name=node.name))
        surface = BRepAdaptor_Surface(face, True)
        umin, umax = surface.FirstUParameter(), surface.LastUParameter()
        vmin, vmax = surface.FirstVParameter(), surface.LastVParameter()
        mid_u = 0.5 * (umin + umax)
        mid_v = 0.5 * (vmin + vmax)
        du = 0.25 * (umax - umin)
        dv = 0.25 * (vmax - vmin)
        for angle in samples:
            rad = math.radians(angle)
            u = mid_u + du * math.cos(rad)
            v = mid_v + dv * math.sin(rad)
            sl = BRepLProp_SLProps(surface, u, v, 1, 1e-6)
            if not sl.IsNormalDefined():
                raise FeatureBuildError(
                    ORIENTATION_MISMATCH.format(name=node.name))
            normal = sl.Normal()
            direction = (normal.X(), normal.Y(), normal.Z())
            if face.Orientation() == TopAbs_REVERSED:
                direction = tuple(-component for component in direction)
            length = math.hypot(*direction)
            if length < 1e-12:
                raise FeatureBuildError(
                    ORIENTATION_MISMATCH.format(name=node.name))
            hat = tuple(component / length for component in direction)
            if abs(sum(hat[i] * expected[i] for i in range(3))) < (
                    ORIENTATION_DEGENERATE_DOT):
                raise FeatureBuildError(
                    ORIENTATION_MISMATCH.format(name=node.name))
        return samples

    def _spine_start_tangent(self, spine):
        """Unit tangent of ``spine`` at the start of the first edge.

        ``BRepAdaptor_Curve.FirstParameter`` is the geometric start.
        A ``REVERSED`` first edge starts at ``LastParameter`` and
        travels against the geometric tangent, so that parameter is
        used and the tangent is flipped.
        """
        import math

        from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
        from OCC.Core.BRepLProp import BRepLProp_CLProps
        from OCC.Core.BRepTools import BRepTools_WireExplorer
        from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_REVERSED
        from OCC.Core.TopoDS import topods

        if spine is None:
            return None
        if spine.ShapeType() == TopAbs_EDGE:
            edge = topods.Edge(spine)
        else:
            explorer = BRepTools_WireExplorer(spine)
            if not explorer.More():
                return None
            edge = explorer.Current()
        curve = BRepAdaptor_Curve(edge)
        reversed_edge = edge.Orientation() == TopAbs_REVERSED
        param = (
            curve.LastParameter() if reversed_edge
            else curve.FirstParameter()
        )
        sl = BRepLProp_CLProps(curve, param, 1, 1e-6)
        if not sl.IsTangentDefined():
            return None
        from OCC.Core.gp import gp_Dir
        tangent = gp_Dir()
        sl.Tangent(tangent)
        direction = (float(tangent.X()), float(tangent.Y()), float(tangent.Z()))
        if reversed_edge:
            direction = tuple(-component for component in direction)
        length = math.hypot(*direction)
        if length < 1e-12:
            return None
        return tuple(component / length for component in direction)

    def _helix_wire_from_params(self, params):
        """Cylinder or cone UV helix edge, then ``BuildCurve3d(1e-7, C2, 14)``.

        Returns the helix edge. ``TopExp.LastVertex`` on that edge is
        the path end. The spine caller wraps it as a wire for
        MakePipeShell. pythonocc-core 8.0.1 takes
        ``Geom_ConicalSurface(Ax3, Ang, Radius)``.
        """
        import math

        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
        from OCC.Core.BRepLib import breplib
        from OCC.Core.GCE2d import GCE2d_MakeSegment
        from OCC.Core.Geom import Geom_ConicalSurface, Geom_CylindricalSurface
        from OCC.Core.GeomAbs import GeomAbs_C2
        from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pnt, gp_Pnt2d

        from kenforma.geometry.sweep_path import (
            BUILD_CURVE3D_MAX_DEGREE, BUILD_CURVE3D_TOLERANCE,
        )

        radius = float(params['radius_si']) * 1000.0
        pitch = float(params['pitch_si']) * 1000.0
        turns = float(params['turns'])
        hand = params.get('hand') or 'right'
        end_radius = params.get('end_radius_si')
        sign = 1.0 if hand == 'right' else -1.0
        theta = sign * 2.0 * math.pi * turns
        axis = gp_Ax3(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
        if end_radius is None:
            surface = Geom_CylindricalSurface(axis, radius)
            v_end = pitch * turns
        else:
            radius1 = float(end_radius) * 1000.0
            height = pitch * turns
            semi = math.atan((radius1 - radius) / height)
            surface = Geom_ConicalSurface(axis, semi, radius)
            v_end = math.hypot(height, radius1 - radius)
        segment = GCE2d_MakeSegment(
            gp_Pnt2d(0.0, 0.0), gp_Pnt2d(theta, v_end)).Value()
        edge = BRepBuilderAPI_MakeEdge(segment, surface).Edge()
        breplib.BuildCurve3d(
            edge, BUILD_CURVE3D_TOLERANCE, GeomAbs_C2,
            BUILD_CURVE3D_MAX_DEGREE)
        return edge

    def _polyline_wire_from_params(self, params):
        """Open ``MakePolygon`` through the stored SI points, in mm.

        A path from ``Part.pipe_run`` also stores ``bend_radius_si``;
        its corners become tangent ``GC_MakeArcOfCircle`` bends.
        """
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
        from OCC.Core.gp import gp_Pnt

        if params.get('bend_radius_si'):
            return self._filleted_polyline_wire(params)
        polygon = BRepBuilderAPI_MakePolygon()
        for point in params.get('points_si') or ():
            polygon.Add(gp_Pnt(
                float(point[0]) * 1000.0,
                float(point[1]) * 1000.0,
                float(point[2]) * 1000.0,
            ))
        if not polygon.IsDone():
            raise FeatureBuildError('polyline path did not make a wire')
        return polygon.Wire()

    @staticmethod
    def _filleted_polyline_wire(params):
        """G1 wire of straight legs and arc bends, in mm (pipe_run)."""
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire,
        )
        from OCC.Core.GC import GC_MakeArcOfCircle
        from OCC.Core.gp import gp_Pnt

        from kenforma.routing.weldment import RouteError, fillet_route

        def pnt(p):
            return gp_Pnt(p[0] * 1000.0, p[1] * 1000.0, p[2] * 1000.0)

        try:
            segments = fillet_route(
                params.get('points_si') or (), params['bend_radius_si'])
        except RouteError as exc:
            raise FeatureBuildError(f'pipe run path: {exc}') from exc
        wire = BRepBuilderAPI_MakeWire()
        for seg in segments:
            if seg.kind == 'arc':
                maker = GC_MakeArcOfCircle(
                    pnt(seg.start), pnt(seg.mid), pnt(seg.end))
                if not maker.IsDone():
                    raise FeatureBuildError(
                        'pipe run path: GC_MakeArcOfCircle was not done')
                edge = BRepBuilderAPI_MakeEdge(maker.Value())
            else:
                edge = BRepBuilderAPI_MakeEdge(pnt(seg.start), pnt(seg.end))
            if not edge.IsDone():
                raise FeatureBuildError('pipe run path: an edge failed')
            wire.Add(edge.Edge())
        if not wire.IsDone():
            raise FeatureBuildError('pipe run path did not make a wire')
        return wire.Wire()

    @staticmethod
    def _wire_edge_count(spine):
        from OCC.Core.TopAbs import TopAbs_EDGE
        from OCC.Core.TopExp import TopExp_Explorer

        count = 0
        explorer = TopExp_Explorer(spine, TopAbs_EDGE)
        while explorer.More():
            count += 1
            explorer.Next()
        return count

    def _twist_auxiliary_wire(self, spine, params, base_frame):
        """33-sample auxiliary spine, 3 mm off the base frame."""
        import math

        from OCC.Core.BRepAdaptor import BRepAdaptor_CompCurve
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeWire,
        )
        from OCC.Core.GCPnts import GCPnts_AbscissaPoint
        from OCC.Core.GeomAPI import GeomAPI_Interpolate
        from OCC.Core.TColgp import TColgp_HArray1OfPnt
        from OCC.Core.gp import gp_Pnt

        from kenforma.geometry.sweep_path import SAMPLE_COUNT

        curve = BRepAdaptor_CompCurve(spine)
        length = GCPnts_AbscissaPoint.Length(curve)
        if length <= 0.0:
            raise FeatureBuildError('sweep path has no length')
        twist_rad = params.get('twist_rad')
        twist_law = params.get('twist_law')
        last = SAMPLE_COUNT - 1
        points = TColgp_HArray1OfPnt(1, SAMPLE_COUNT)
        for index in range(SAMPLE_COUNT):
            fraction = index / last
            if twist_law is not None:
                angle = float(twist_law[index])
            elif twist_rad is not None:
                angle = float(twist_rad) * fraction
            else:
                angle = 0.0
            station = GCPnts_AbscissaPoint(
                curve, length * fraction, curve.FirstParameter())
            param = station.Parameter()
            point = curve.Value(param)
            tangent = curve.DN(param, 1)
            tx, ty, tz = tangent.X(), tangent.Y(), tangent.Z()
            tlen = math.hypot(tx, ty, tz)
            if tlen <= 0.0:
                raise FeatureBuildError('sweep path tangent vanished')
            tangent_hat = (tx / tlen, ty / tlen, tz / tlen)
            if base_frame == 'binormal':
                stored = params.get('binormal') or (0.0, 0.0, 1.0)
                up = self._perp_to_tangent(tangent_hat, stored)
            else:
                try:
                    d2 = curve.DN(param, 2)
                    up = (d2.X(), d2.Y(), d2.Z())
                    if math.hypot(*up) < 1e-12:
                        up = self._perp_to_tangent(
                            tangent_hat, (0.0, 0.0, 1.0))
                    else:
                        proj = (
                            up[0] * tangent_hat[0]
                            + up[1] * tangent_hat[1]
                            + up[2] * tangent_hat[2]
                        )
                        up = (
                            up[0] - proj * tangent_hat[0],
                            up[1] - proj * tangent_hat[1],
                            up[2] - proj * tangent_hat[2],
                        )
                except Exception:
                    up = self._perp_to_tangent(tangent_hat, (0.0, 0.0, 1.0))
            ulen = math.hypot(*up)
            if ulen <= 0.0:
                up = self._perp_to_tangent(tangent_hat, (0.0, 0.0, 1.0))
                ulen = math.hypot(*up)
            up = (up[0] / ulen, up[1] / ulen, up[2] / ulen)
            side = (
                tangent_hat[1] * up[2] - tangent_hat[2] * up[1],
                tangent_hat[2] * up[0] - tangent_hat[0] * up[2],
                tangent_hat[0] * up[1] - tangent_hat[1] * up[0],
            )
            direction = (
                math.cos(angle) * up[0] + math.sin(angle) * side[0],
                math.cos(angle) * up[1] + math.sin(angle) * side[1],
                math.cos(angle) * up[2] + math.sin(angle) * side[2],
            )
            points.SetValue(index + 1, gp_Pnt(
                point.X() + 3.0 * direction[0],
                point.Y() + 3.0 * direction[1],
                point.Z() + 3.0 * direction[2],
            ))
        interpolate = GeomAPI_Interpolate(points, False, 1e-7)
        interpolate.Perform()
        edge = BRepBuilderAPI_MakeEdge(interpolate.Curve()).Edge()
        return BRepBuilderAPI_MakeWire(edge).Wire()

    @staticmethod
    def _perp_to_tangent(tangent, hint):
        hx, hy, hz = (
            float(hint[0]), float(hint[1]), float(hint[2]),
        )
        cross = (
            hy * tangent[2] - hz * tangent[1],
            hz * tangent[0] - hx * tangent[2],
            hx * tangent[1] - hy * tangent[0],
        )
        if (cross[0] * cross[0] + cross[1] * cross[1]
                + cross[2] * cross[2]) < 1e-18:
            hx, hy, hz = (1.0, 0.0, 0.0)
            cross = (
                hy * tangent[2] - hz * tangent[1],
                hz * tangent[0] - hx * tangent[2],
                hx * tangent[1] - hy * tangent[0],
            )
        return cross

    def _make_pipe_shell(self, spine, profile, plan, params, node, *,
                         aux=None, correction, scale=None, guide=None):
        """One MakePipeShell. Both Add / SetLaw flags are explicit."""
        from kenforma.geometry.sweep_path import (
            GUIDE_MULTI_EDGE, TWIST_MULTI_EDGE, not_closed_message,
            pipe_shell_builder,
        )

        frame = plan.frame
        # pythonocc-core 8.0.1 cannot pair SetMode(aux) with a
        # multi-edge RightCorner spine (TopoDS_UnCompatibleShapes).
        # Twist on many edges is refused, not silently dropped.
        if frame == 'aux' and aux is None and guide is None:
            raise FeatureBuildError(TWIST_MULTI_EDGE)

        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_RightCorner
        from OCC.Core.BRepFill import BRepFill_ContactOnBorder, BRepFill_NoContact
        from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell
        from OCC.Core.Law import Law_Interpol, Law_Linear
        from OCC.Core.TColgp import TColgp_Array1OfPnt2d
        from OCC.Core.gp import gp_Dir, gp_Pnt2d

        maker = BRepOffsetAPI_MakePipeShell(spine)
        n_edges = self._wire_edge_count(spine)
        if guide is not None and n_edges > 1:
            raise FeatureBuildError(GUIDE_MULTI_EDGE.format(name=node.name))
        if frame == 'aux' and n_edges > 1:
            raise FeatureBuildError(TWIST_MULTI_EDGE)
        if guide is not None:
            maker.SetMode(guide, True, BRepFill_ContactOnBorder)
        elif frame == 'aux':
            maker.SetMode(aux, False, BRepFill_NoContact)
        elif frame == 'corrected_frenet':
            maker.SetMode(False)
        elif frame == 'binormal':
            axis = params.get('binormal') or (0.0, 0.0, 1.0)
            maker.SetMode(gp_Dir(
                float(axis[0]), float(axis[1]), float(axis[2])))
        else:
            maker.SetMode(True)
        if plan.transition == 'right_corner' or n_edges > 1:
            maker.SetTransitionMode(BRepBuilderAPI_RightCorner)
        if scale is not None and plan.scale_law is not None:
            if plan.scale_law == 'Law_Linear' and len(scale) == 2:
                law = Law_Linear()
                law.Set(0.0, float(scale[0]), 1.0, float(scale[1]))
            else:
                law = Law_Interpol()
                samples = TColgp_Array1OfPnt2d(1, len(scale))
                last = max(len(scale) - 1, 1)
                for index, value in enumerate(scale):
                    samples.SetValue(
                        index + 1,
                        gp_Pnt2d(index / last, float(value)),
                    )
                law.Set(samples)
            contact, flag = pipe_shell_builder(
                contact=False, correction=bool(correction))
            maker.SetLaw(profile, law, contact, flag)
        else:
            contact, flag = pipe_shell_builder(
                contact=False, correction=bool(correction))
            maker.Add(profile, contact, flag)
        maker.Build()
        if not maker.IsDone():
            raise FeatureBuildError('BRepOffsetAPI_MakePipeShell was not done')
        if not maker.MakeSolid():
            raise SweepProfileNotClosed(not_closed_message(node.name))
        return maker.Shape()

    @staticmethod
    def _sketch_is_open_thin_profile(sk) -> bool:
        if getattr(sk, '_circles', None) or getattr(sk, '_ellipses', None):
            return False
        from kenforma.geometry.sweep_path import _construction_entity_ids
        skip = _construction_entity_ids(sk)
        polys = [
            poly for poly in (getattr(sk, '_polylines', None) or {}).values()
            if id(poly) not in skip
        ]
        lines = [
            ln for ln in (getattr(sk, '_lines', None) or {}).values()
            if id(ln) not in skip
        ]
        if lines and not polys:
            if _chain_lines_into_open_path(lines) is not None:
                return True
            return _chain_lines_by_xy(lines) is not None
        if len(polys) == 1 and getattr(polys[0], 'closed', True) is False:
            return True
        return False

    def _sweep_guide_wire(self, node, guide_name):
        gsk, gplane = self._sketches_by_name.get(guide_name, (None, None))
        if gsk is None:
            raise FeatureBuildError(
                f"'{node.name}': guide {guide_name!r} is not a "
                f"sketch in this part, so there is no guide curve."
            )
        return self._open_wire(gsk, gplane, node, role='guide')

    def _thin_sweep_wires(self, node, params, wire, face, psk, pplane):
        """``(outer_wire, inner_wire_or_None)`` for a thin sweep section.

        Private to this evaluator — #3617 / #3620 have not merged a
        shared thin helper.
        """
        from kenforma.export._step.offset_analytic import _offset_closed_wire
        from kenforma.geometry.sweep_path import THIN_TOO_THICK

        thin_si = float(params['thin_si'])
        thin_dir = params.get('thin_dir') or 'both'
        thin_mm = thin_si * 1000.0
        shown = f'{thin_si * 1000.0:g} mm'
        if face is None:
            return self._thin_open_strip_wire(
                node, psk, pplane, thin_mm, thin_dir), None
        if thin_dir == 'inside':
            inward, outward = thin_mm, 0.0
        elif thin_dir == 'outside':
            inward, outward = 0.0, thin_mm
        else:
            inward = outward = thin_mm * 0.5
        outer = wire
        if outward:
            off = _offset_closed_wire(wire, outward)
            if off is None:
                raise FeatureBuildError(
                    THIN_TOO_THICK.format(name=node.name, t=shown))
            outer = off
        inner = None
        if inward:
            off = _offset_closed_wire(wire, -inward)
            if off is None:
                raise FeatureBuildError(
                    THIN_TOO_THICK.format(name=node.name, t=shown))
            inner = off
        return outer, inner

    def _thin_open_strip_wire(self, node, sk, plane_obj, thin_mm, thin_dir):
        """Closed strip around an open profile, from a 2D offset."""
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
        from OCC.Core.gp import gp_Pnt
        from kenforma.geometry.sweep_path import (
            THIN_SHARP_CORNER, THIN_TOO_THICK, _construction_entity_ids,
        )

        skip = _construction_entity_ids(sk)
        xy = []
        polylines = [
            poly for poly in (getattr(sk, '_polylines', {}) or {}).values()
            if id(poly) not in skip
        ]
        lines = [
            ln for ln in (getattr(sk, '_lines', {}) or {}).values()
            if id(ln) not in skip
        ]
        if polylines:
            xy = [
                (float(x) * 1000.0, float(y) * 1000.0)
                for x, y in (polylines[0].points_si or ())
            ]
        elif lines:
            ordered = _chain_lines_into_open_path(lines)
            if ordered is None:
                raise FeatureBuildError(
                    f"'{node.name}': open thin profile is not a "
                    f"single path."
                )
            xy = [
                (float(pt.x) * 1000.0, float(pt.y) * 1000.0)
                for pt in ordered
            ]
        if len(xy) < 2:
            raise FeatureBuildError(
                THIN_TOO_THICK.format(
                    name=node.name, t=f'{thin_mm:g} mm'))
        if thin_dir == 'both':
            plus = self._offset_open_xy(xy, thin_mm * 0.5)
            minus = self._offset_open_xy(xy, -thin_mm * 0.5)
            if plus is None or minus is None:
                raise FeatureBuildError(
                    THIN_SHARP_CORNER.format(name=node.name))
            ring = plus + list(reversed(minus))
        else:
            sign = -1.0 if thin_dir == 'inside' else 1.0
            off = self._offset_open_xy(xy, sign * thin_mm)
            if off is None:
                raise FeatureBuildError(
                    THIN_SHARP_CORNER.format(name=node.name))
            ring = list(xy) + list(reversed(off))
        poly = BRepBuilderAPI_MakePolygon()
        for x2, y2 in ring:
            wx, wy, wz = self._project_to_3d(plane_obj, x2 / 1000.0, y2 / 1000.0)
            # `_project_to_3d` takes sketch SI metres and returns mm.
            poly.Add(gp_Pnt(wx, wy, wz))
        if ring:
            x2, y2 = ring[0]
            wx, wy, wz = self._project_to_3d(plane_obj, x2 / 1000.0, y2 / 1000.0)
            poly.Add(gp_Pnt(wx, wy, wz))
            poly.Close()
        if not poly.IsDone():
            raise FeatureBuildError(
                THIN_TOO_THICK.format(
                    name=node.name, t=f'{thin_mm:g} mm'))
        return poly.Wire()

    @staticmethod
    def _offset_open_xy(pts, dist):
        """Left-hand mitred offset of an open 2-D polyline.

        Interior vertices use the mitre length ``dist / cos(θ/2)``
        along the unit bisector so the wall stays thickness ``|dist|``.
        A corner sharper than a 10× mitre (or a fold-back) returns
        ``None`` so the caller can refuse.
        """
        import math

        if len(pts) < 2:
            return None

        def _unit(dx, dy):
            length = math.hypot(dx, dy)
            if length <= 1e-15:
                return None
            return (dx / length, dy / length)

        def _left(tx, ty):
            return (-ty, tx)

        out = []
        last = len(pts) - 1
        for index, point in enumerate(pts):
            if index == 0:
                tang = _unit(pts[1][0] - point[0], pts[1][1] - point[1])
                if tang is None:
                    return None
                nx, ny = _left(*tang)
                out.append((point[0] + nx * dist, point[1] + ny * dist))
                continue
            if index == last:
                tang = _unit(
                    point[0] - pts[index - 1][0],
                    point[1] - pts[index - 1][1],
                )
                if tang is None:
                    return None
                nx, ny = _left(*tang)
                out.append((point[0] + nx * dist, point[1] + ny * dist))
                continue
            t1 = _unit(
                point[0] - pts[index - 1][0],
                point[1] - pts[index - 1][1],
            )
            t2 = _unit(
                pts[index + 1][0] - point[0],
                pts[index + 1][1] - point[1],
            )
            if t1 is None or t2 is None:
                return None
            n1 = _left(*t1)
            n2 = _left(*t2)
            denom = 1.0 + n1[0] * n2[0] + n1[1] * n2[1]
            nx = n1[0] + n2[0]
            ny = n1[1] + n2[1]
            if abs(denom) <= 1e-6:
                return None
            if math.hypot(nx, ny) / abs(denom) > 10.0:
                return None
            out.append((
                point[0] + nx / denom * dist,
                point[1] + ny / denom * dist,
            ))
        return out

    def _open_wire(self, sk, plane_obj, node, *, role: str):
        """Open OCC wire for a loft guide or sweep spine, in mm.

        Accepts a single line, an open chain of lines, a polyline
        (used without forcing Close), a single arc, or an open mix
        of lines and arcs (straight legs + circular elbows). A
        circle or an empty sketch is refused — those are sections,
        not paths.
        """
        from OCC.Core.gp import gp_Pnt
        from OCC.Core.GC import GC_MakeArcOfCircle
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeWire,
            BRepBuilderAPI_MakePolygon,
        )

        from kenforma.geometry.sweep_path import _construction_entity_ids

        label = getattr(sk, 'name', '?')
        skip = _construction_entity_ids(sk)
        circles = [
            c for c in (getattr(sk, '_circles', {}) or {}).values()
            if id(c) not in skip
        ]
        ellipses = [
            e for e in (getattr(sk, '_ellipses', {}) or {}).values()
            if id(e) not in skip
        ]
        if circles or ellipses:
            offender = (circles or ellipses)[0]
            ent_name = (
                getattr(offender, 'name', None)
                or getattr(offender, '_name', None)
                or type(offender).__name__
            )
            raise FeatureBuildError(
                f"'{node.name}': sketch {label!r} contains closed circle "
                f"or ellipse {ent_name!r}; a {role} is an open curve, "
                f"not a section."
            )
        arcs = [
            arc for arc in (getattr(sk, '_arcs', {}) or {}).values()
            if id(arc) not in skip
        ]
        polylines = [
            poly for poly in (getattr(sk, '_polylines', {}) or {}).values()
            if id(poly) not in skip
        ]
        lines = [
            ln for ln in (getattr(sk, '_lines', {}) or {}).values()
            if id(ln) not in skip
        ]

        if len(arcs) == 1 and not polylines and not lines:
            arc = arcs[0]
            start = arc.start_point
            mid = arc.point_at(0.5)
            end = arc.end_point
            p1 = self._project_to_3d(plane_obj, float(start.x), float(start.y))
            p2 = self._project_to_3d(plane_obj, float(mid.x), float(mid.y))
            p3 = self._project_to_3d(plane_obj, float(end.x), float(end.y))
            try:
                maker = GC_MakeArcOfCircle(
                    gp_Pnt(*p1), gp_Pnt(*p2), gp_Pnt(*p3))
                if not maker.IsDone():
                    raise RuntimeError('GC_MakeArcOfCircle was not done')
                edge = BRepBuilderAPI_MakeEdge(maker.Value())
                if not edge.IsDone():
                    raise RuntimeError('BRepBuilderAPI_MakeEdge (arc) failed')
                wire = BRepBuilderAPI_MakeWire(edge.Edge())
                if not wire.IsDone():
                    raise RuntimeError('BRepBuilderAPI_MakeWire (arc) failed')
                return wire.Wire()
            except FeatureBuildError:
                raise
            except Exception as exc:
                raise FeatureBuildError(
                    f"'{node.name}': {role} {label!r} arc could not "
                    f"be built ({type(exc).__name__}: {exc})."
                ) from exc

        if polylines and not arcs:
            pts = list(polylines[0].points_si)
            if len(pts) < 2:
                raise FeatureBuildError(
                    f"'{node.name}': {role} {label!r} polyline has "
                    f"fewer than two points, so there is no path."
                )
            poly = BRepBuilderAPI_MakePolygon()
            for x2, y2 in pts:
                wx, wy, wz = self._project_to_3d(
                    plane_obj, float(x2), float(y2))
                poly.Add(gp_Pnt(wx, wy, wz))
            if not poly.IsDone():
                raise FeatureBuildError(
                    f"'{node.name}': {role} {label!r} polyline could "
                    f"not be built."
                )
            return poly.Wire()

        if lines and not arcs:
            ordered = _chain_lines_into_open_path(lines)
            if ordered is None:
                raise FeatureBuildError(
                    f"'{node.name}': {role} {label!r} lines do not "
                    f"form a single open path. A closed loop is a "
                    f"section, not a {role}."
                )
            poly = BRepBuilderAPI_MakePolygon()
            for sk_pt in ordered:
                wx, wy, wz = self._project_to_3d(
                    plane_obj, float(sk_pt.x), float(sk_pt.y))
                poly.Add(gp_Pnt(wx, wy, wz))
            if not poly.IsDone():
                raise FeatureBuildError(
                    f"'{node.name}': {role} {label!r} line path "
                    f"could not be built."
                )
            return poly.Wire()

        if lines and arcs and not polylines:
            mixed = []
            for ln in lines:
                p0 = self._project_to_3d(
                    plane_obj, float(ln.start.x), float(ln.start.y))
                p1 = self._project_to_3d(
                    plane_obj, float(ln.end.x), float(ln.end.y))
                mixed.append((p0, p1, ('line', p0, p1)))
            for arc in arcs:
                start = arc.start_point
                mid = arc.point_at(0.5)
                end = arc.end_point
                p0 = self._project_to_3d(
                    plane_obj, float(start.x), float(start.y))
                p_mid = self._project_to_3d(
                    plane_obj, float(mid.x), float(mid.y))
                p1 = self._project_to_3d(
                    plane_obj, float(end.x), float(end.y))
                mixed.append((p0, p1, ('arc', p0, p_mid, p1)))
            ordered = _chain_mixed_open_edges(mixed)
            if ordered is None:
                raise FeatureBuildError(
                    f"'{node.name}': {role} {label!r} lines and "
                    f"arcs do not form a single open path. A "
                    f"closed loop is a section, not a {role}."
                )
            try:
                wire = BRepBuilderAPI_MakeWire()
                for _p0, _p1, payload in ordered:
                    kind = payload[0]
                    if kind == 'line':
                        _, a, b = payload
                        edge = BRepBuilderAPI_MakeEdge(
                            gp_Pnt(*a), gp_Pnt(*b))
                    else:
                        _, a, mid, b = payload
                        maker = GC_MakeArcOfCircle(
                            gp_Pnt(*a), gp_Pnt(*mid), gp_Pnt(*b))
                        if not maker.IsDone():
                            raise RuntimeError(
                                'GC_MakeArcOfCircle was not done')
                        edge = BRepBuilderAPI_MakeEdge(maker.Value())
                    if not edge.IsDone():
                        raise RuntimeError(
                            'BRepBuilderAPI_MakeEdge (mixed) failed')
                    wire.Add(edge.Edge())
                if not wire.IsDone():
                    raise RuntimeError(
                        'BRepBuilderAPI_MakeWire (mixed) failed')
                return wire.Wire()
            except FeatureBuildError:
                raise
            except Exception as exc:
                raise FeatureBuildError(
                    f"'{node.name}': {role} {label!r} mixed "
                    f"line+arc path could not be built "
                    f"({type(exc).__name__}: {exc})."
                ) from exc

        present = sorted(
            attr[1:] for attr in ('_polylines', '_circles', '_ellipses',
                                  '_lines', '_arcs', '_conics',
                                  '_parabolas', '_curves')
            if getattr(sk, attr, None)
        )
        raise FeatureBuildError(
            f"'{node.name}': sketch {label!r} has no {role} this "
            f"exporter can build: it holds "
            f"{', '.join(present) if present else 'no entities'}, "
            f"and only a line, an open line chain, a polyline, "
            f"an arc, or an open mix of lines and arcs is "
            f"supported."
        )

    def _loft_wire(self, sk, plane_obj, node):
        """Outer wire of a loft section, in mm.

        Reuses :meth:`_sketch_to_face` so the profiles a loft accepts
        are exactly the profiles an extrude already builds. A ring
        (two concentric circles) is refused: ThruSections of the
        outer wire alone would be a solid disc, and naming
        ``.lateral_inner`` for a face that is not there is the
        defect this file exists to stop.
        """
        circles = list(getattr(sk, '_circles', {}).values())
        if len(circles) > 1:
            raise FeatureBuildError(
                f"'{node.name}': sketch {getattr(sk, 'name', '?')!r} "
                f"has {len(circles)} circles; a loft of a ring (or of "
                f"two disjoint discs) is not in this slice. Use one "
                f"closed profile per section."
            )
        try:
            face = self._sketch_to_face(sk, plane_obj, node)
        except FeatureBuildError:
            raise
        except Exception as exc:
            raise FeatureBuildError(
                f"'{node.name}': sketch {getattr(sk, 'name', '?')!r} "
                f"has no profile this loft can build ({exc})."
            ) from exc
        return self._profile_outer_wire(face, node, sk)

    def _loft_section_is_bare(self, sk, *, kind):
        """True when the section holds only the corresponded entity.

        The polygon and spline branches rebuild a wire from nodes
        alone. Any other buildable entity (a hole, a second loop,
        leftover lines or arcs) must go through ``_loft_wire``.
        Construction geometry is not buildable.
        """
        from kenforma.sketch._spline_loop import (
            construction_entity_ids, leftover_boundary_records, profile_curves,
        )

        skip = construction_entity_ids(sk)
        points, callables = profile_curves(sk)
        if callables:
            return False

        def _live(collection):
            return [
                entity
                for entity in (getattr(sk, collection, None) or {}).values()
                if id(entity) not in skip
            ]

        if kind == 'spline':
            closed = [curve for curve in points if curve._closed]
            if len(closed) != 1 or len(points) != 1:
                return False
            leftover = leftover_boundary_records(sk, {id(closed[0])})
            return not leftover
        if kind == 'two_spline':
            from kenforma.sketch._spline_loop import two_open_spline_loop
            return two_open_spline_loop(sk) is not None
        if kind == 'polygon':
            if points:
                return False
            polylines = _live('_polylines')
            if len(polylines) != 1:
                return False
            leftover = leftover_boundary_records(sk, {id(polylines[0])})
            return not leftover
        if kind == 'circle':
            if points or _live('_polylines'):
                return False
            circles = _live('_circles')
            if len(circles) != 1:
                return False
            leftover = leftover_boundary_records(sk, {id(circles[0])})
            return not leftover
        if kind == 'ellipse':
            if points or _live('_polylines'):
                return False
            ellipses = _live('_ellipses')
            if len(ellipses) != 1:
                return False
            leftover = leftover_boundary_records(sk, {id(ellipses[0])})
            return not leftover
        return False

    def _loft_section_nodes(self, sk, plane_obj):
        """``('vertices', nodes_2d, nodes_3d)``, ``('analytic', profile)``, or None."""
        from kenforma.sketch._catmull import points_to_si
        from kenforma.sketch._spline_loop import (
            construction_entity_ids, profile_curves,
        )
        from kenforma.sketch.profile_correspondence import (
            CircleProfile, EllipseProfile,
        )

        skip = construction_entity_ids(sk)
        points, _callables = profile_curves(sk)
        closed = [curve for curve in points if curve._closed]
        if self._loft_section_is_bare(sk, kind='two_spline'):
            from kenforma.sketch._spline_loop import two_open_spline_nodes_si
            sides_2d = two_open_spline_nodes_si(sk)
            if sides_2d is not None:
                sides_3d = tuple(
                    [self._project_to_3d(plane_obj, float(x), float(y))
                     for x, y in side]
                    for side in sides_2d
                )
                return 'two_spline', sides_2d, sides_3d
        if len(closed) == 1 and self._loft_section_is_bare(sk, kind='spline'):
            scale = closed[0]._length_to_si(1.0)
            nodes_2d = [
                (float(x), float(y))
                for x, y in points_to_si(closed[0]._points, scale)
            ]
            nodes_3d = [
                self._project_to_3d(plane_obj, x, y) for x, y in nodes_2d
            ]
            return 'spline', nodes_2d, nodes_3d
        polylines = [
            poly for poly in (getattr(sk, '_polylines', None) or {}).values()
            if id(poly) not in skip
        ]
        if len(polylines) == 1 and self._loft_section_is_bare(sk, kind='polygon'):
            raw = list(polylines[0]._points_si or ())
            if any(len(pt) != 2 for pt in raw):
                raise FeatureBuildError(
                    f"sketch {getattr(sk, 'name', '?')!r}: _points_si must "
                    f"be 2-D sketch coordinates, not a 3-tuple."
                )
            nodes_2d = [(float(x), float(y)) for x, y in raw]
            if len(nodes_2d) >= 3:
                nodes_3d = [
                    self._project_to_3d(plane_obj, x, y) for x, y in nodes_2d
                ]
                return 'polygon', nodes_2d, nodes_3d
        circles = [
            circle for circle in (getattr(sk, '_circles', None) or {}).values()
            if id(circle) not in skip
        ]
        if len(circles) == 1 and self._loft_section_is_bare(sk, kind='circle'):
            circle = circles[0]
            cx, cy = float(circle._center._x_si), float(circle._center._y_si)
            centre = self._project_to_3d(plane_obj, cx, cy)
            return 'analytic', CircleProfile(
                centre=centre,
                normal=self._plane_normal(plane_obj),
                radius=float(circle._radius_si) * 1000.0,
            )
        ellipses = [
            ellipse for ellipse in (getattr(sk, '_ellipses', None) or {}).values()
            if id(ellipse) not in skip
        ]
        if len(ellipses) == 1 and self._loft_section_is_bare(sk, kind='ellipse'):
            ellipse = ellipses[0]
            cx, cy = float(ellipse._center._x_si), float(ellipse._center._y_si)
            centre = self._project_to_3d(plane_obj, cx, cy)
            return 'analytic', EllipseProfile(
                centre=centre,
                normal=self._plane_normal(plane_obj),
                major=float(ellipse._semi_major) * 1000.0,
                minor=float(ellipse._semi_minor) * 1000.0,
                rotation=float(ellipse._angle_rad),
            )
        return None

    @staticmethod
    def _loft_pairing_ms(section, reference):
        """Mean-square vertex distance after subtracting each centroid.

        A cyclic roll is a better loft pairing only when this drops.
        Cambered airfoils keep the authored trailing-edge seam; a
        cycled square rolls back onto the reference corners.
        """
        n = len(section)
        if n == 0 or n != len(reference):
            return float('inf')
        cs = tuple(sum(point[i] for point in section) / n for i in range(3))
        cr = tuple(
            sum(point[i] for point in reference) / n for i in range(3))
        acc = 0.0
        for a, b in zip(section, reference):
            dx = (a[0] - cs[0]) - (b[0] - cr[0])
            dy = (a[1] - cs[1]) - (b[1] - cr[1])
            dz = (a[2] - cs[2]) - (b[2] - cr[2])
            acc += dx * dx + dy * dy + dz * dz
        return acc / n

    def _correspond_loft_sections(self, extracted):
        """Rewrite vertex lists. Analytic sections keep their authored wires.

        Winding first (``section_winding``), then ``centroid_shift`` on
        the aligned tuple. The first polygon keeps its authored order.
        Circle and ellipse seams do not move. A polar restart that
        worsens pairing is not applied (cambered airfoil TE).
        """
        from kenforma.sketch.profile_correspondence import (
            centroid_shift, deterministic_start_point, section_winding,
        )

        if extracted and any(
                item is not None and item[0] == 'two_spline'
                for item in extracted):
            return [None] * len(extracted)
        if not extracted or any(item is None for item in extracted):
            for item in extracted or ():
                if item is None:
                    continue
                kind = item[0]
                if kind == 'analytic':
                    deterministic_start_point(item[1])
                else:
                    deterministic_start_point(
                        tuple((x / 1000.0, y / 1000.0, z / 1000.0)
                              for x, y, z in item[2]))
            return [None] * len(extracted or ())
        kinds = [item[0] for item in extracted]
        if all(kind == 'analytic' for kind in kinds):
            for item in extracted:
                deterministic_start_point(item[1])
            return [None] * len(extracted)
        if any(kind == 'analytic' for kind in kinds):
            for item in extracted:
                if item[0] == 'analytic':
                    deterministic_start_point(item[1])
                else:
                    deterministic_start_point(
                        tuple((x / 1000.0, y / 1000.0, z / 1000.0)
                              for x, y, z in item[2]))
            return [None] * len(extracted)

        def _to_si(nodes_3d):
            return tuple(
                (x / 1000.0, y / 1000.0, z / 1000.0) for x, y, z in nodes_3d)

        def _apply_aligned(nodes_2d, nodes_3d, aligned):
            authored = _to_si(nodes_3d)
            if tuple(aligned) == authored:
                return list(nodes_2d), list(nodes_3d)
            rest_2d = [nodes_2d[0]] + list(reversed(nodes_2d[1:]))
            rest_3d = [nodes_3d[0]] + list(reversed(nodes_3d[1:]))
            return rest_2d, rest_3d

        first_kind, first_2d, first_3d = extracted[0]
        deterministic_start_point(_to_si(first_3d))
        prev_2d, prev_3d = list(first_2d), list(first_3d)
        rewritten = [(first_kind, prev_2d)]
        for kind, nodes_2d, nodes_3d in extracted[1:]:
            prev_si = _to_si(prev_3d)
            nodes_si = _to_si(nodes_3d)
            deterministic_start_point(nodes_si)
            aligned, did_reverse = section_winding(nodes_si, prev_si)
            working_2d, working_3d = list(nodes_2d), list(nodes_3d)
            if did_reverse:
                working_2d, working_3d = _apply_aligned(
                    working_2d, working_3d, aligned)
            shift = centroid_shift(aligned, prev_si)
            if shift is not None:
                k = int(shift) % len(working_2d)
                rolled_2d = working_2d[k:] + working_2d[:k]
                rolled_3d = working_3d[k:] + working_3d[:k]
                if (self._loft_pairing_ms(rolled_3d, prev_3d)
                        < self._loft_pairing_ms(working_3d, prev_3d)):
                    working_2d, working_3d = rolled_2d, rolled_3d
            rewritten.append((kind, list(working_2d)))
            prev_2d, prev_3d = list(working_2d), list(working_3d)
        return rewritten

    def _wire_from_corresponded(
        self, sk, plane_obj, node, rewrite, *, piecewise_spline=False,
    ):
        kind, nodes_2d = rewrite
        if kind == 'spline':
            if piecewise_spline:
                wire = self._piecewise_closed_bspline_wire(nodes_2d, plane_obj)
            else:
                wire = self._closed_bspline_wire(nodes_2d, plane_obj)
            face = self._checked_profile_face(
                wire, node.name, getattr(sk, 'name', '?'), 'spline',
            )
            return self._profile_outer_wire(face, node, sk)
        wire = self._polygon_wire_from_nodes(nodes_2d, plane_obj)
        face = self._occ_face_from_wire(wire, getattr(sk, 'name', '?'))
        return self._profile_outer_wire(face, node, sk)

    # pythonocc-core 7.9.3 / OCCT 7.9 ThruSections wrap. Official
    # stubs expose AddWire / AddVertex / Wires only — no AddGuide.
    # GeomFill_Gordon is not in this wrap. MakePipeShell
    # SetMode(AuxiliarySpine=) orients a sweep; it is not a loft rail.
    _THRU_SECTIONS_GUIDE_ATTRS = ('AddGuide', 'SetGuide', 'AddRail')

    @classmethod
    def _thru_sections_guide_callable(cls, maker):
        """Callable guide-curve method on this ThruSections wrap, or None."""
        for name in cls._THRU_SECTIONS_GUIDE_ATTRS:
            cand = getattr(maker, name, None)
            if callable(cand):
                return cand
        return None

    @staticmethod
    def _make_pipe_shell_available():
        """True when this wrap can construct ``BRepOffsetAPI_MakePipeShell``."""
        try:
            from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell
        except ImportError:
            return False
        return BRepOffsetAPI_MakePipeShell is not None

    def _thru_sections_attach_guides(self, maker, guides, node):
        """Attach guide wires if this OCC wrap exposes the method.

        A literal AddGuide instance call is an AttributeError on the
        laptop (pythonocc-core 7.9.3). Probe the wrap; refuse when
        none of the known names is callable, rather than exporting
        an unguided loft the author did not ask for.
        """
        if not guides:
            return
        add_guide = self._thru_sections_guide_callable(maker)
        if add_guide is None:
            raise FeatureBuildError(
                f"'{node.name}': this OpenCASCADE wrap has no "
                f"ThruSections guide-curve method, so a loft with "
                f"guides cannot be built. Remove guides= from "
                f"'{node.name}'."
            )
        for guide in guides:
            add_guide(guide)

    def _wrapped_feature(self, name):
        """The ``wrapped_section`` feature named ``name``, or ``None``."""
        if not isinstance(name, str):
            return None
        for feature in self._part._features:
            if feature.name == name and feature.kind == 'wrapped_section':
                return feature
        return None

    @staticmethod
    def _wrapped_profile_verb(node) -> str:
        kind = getattr(node, 'kind', '')
        hollow = bool((getattr(node, 'params', None) or {}).get('hollow'))
        if kind == 'cut_extrude':
            return 'cut_extrude'
        if kind == 'revolve':
            return 'cut_revolve' if hollow else 'revolve'
        if kind == 'sweep':
            return 'cut_sweep' if hollow else 'sweep'
        if kind == 'loft':
            return 'cut_loft' if hollow else 'loft'
        return 'extrude'

    def _backstop_wrapped(self, node, params, error_cls):
        """Item 8 sentence if a wrapped section reaches a planar builder."""
        from kenforma.geometry.wrap_sketch import planar_refusal

        verb = self._wrapped_profile_verb(node)
        for key in ('sketch', 'sketch_start', 'sketch_end'):
            feature = self._wrapped_feature((params or {}).get(key))
            if feature is None:
                continue
            sketch_name = (feature.params or {}).get('sketch') or feature.name
            raise error_cls(planar_refusal(node.name, sketch_name, verb))

    def _section_from_feature(self, feature):
        from kenforma.geometry.wrap_sketch import WrappedSection

        params = feature.params or {}
        return WrappedSection(
            name=feature.name,
            sketch_name=params.get('sketch') or '',
            surface=params.get('surface') or 'cylinder',
            radius=float(params.get('radius') or 0.0),
            half_angle=params.get('half_angle'),
            axis=tuple(params.get('axis') or (0.0, 0.0, 1.0)),
            origin=tuple(params.get('origin') or (0.0, 0.0, 0.0)),
            carrier=params.get('carrier'),
        )

    def _backstop_wrapped_loft(self, node, params, error_cls):
        """Repeat the Part loft refusals if a wrapped section is built."""
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.geometry.wrap_sketch import (
            guides_refusal,
            lift_planar,
            profile_kind_refusal,
            profile_vertices,
            vertex_count_refusal,
            winding_refusal,
            windings_oppose,
            world_points_of_section,
        )

        if params.get('guides'):
            raise error_cls(guides_refusal(node.name))
        worlds = []
        labels = []
        counts = []
        for name in list(params.get('sketches') or []):
            feature = self._wrapped_feature(name)
            if feature is not None:
                section = self._section_from_feature(feature)
                sketch, _plane = self._sketches_by_name.get(
                    section.sketch_name, (None, None))
                uv = profile_vertices(sketch)
                if uv is None:
                    raise error_cls(
                        profile_kind_refusal(node.name, section.sketch_name),
                        code='profile_kind')
                worlds.append(world_points_of_section(section, sketch))
                labels.append(section.sketch_name)
                counts.append(len(uv))
                continue
            sketch, plane = self._sketches_by_name.get(name, (None, None))
            uv = profile_vertices(sketch)
            labels.append(getattr(sketch, 'name', name))
            counts.append(0 if uv is None else len(uv))
            frame = sketch_plane_frame(plane) if plane is not None else None
            if frame is None or uv is None:
                worlds.append(None)
            else:
                worlds.append(lift_planar(frame, uv))
        for index in range(len(counts) - 1):
            if counts[index] != counts[index + 1]:
                raise error_cls(
                    vertex_count_refusal(
                        node.name, counts[index], counts[index + 1],
                        labels[index], labels[index + 1]),
                    code='vertex_count')
        for index in range(len(worlds) - 1):
            left, right = worlds[index], worlds[index + 1]
            if left and right and windings_oppose(left, right):
                raise error_cls(
                    winding_refusal(
                        node.name, labels[index], labels[index + 1]),
                    code='winding')

    def _wrapped_occ_surface(self, section):
        from OCC.Core.Geom import Geom_ConicalSurface, Geom_CylindricalSurface
        from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pnt

        from kenforma.geometry.datum_plane import angle0_basis

        u0, _v0, axis = angle0_basis(section.axis)
        ax3 = gp_Ax3(
            gp_Pnt(*(component * 1000.0 for component in section.origin)),
            gp_Dir(*axis),
            gp_Dir(*u0),
        )
        radius_mm = float(section.radius) * 1000.0
        if section.surface == 'cone':
            return Geom_ConicalSurface(ax3, float(section.half_angle), radius_mm)
        return Geom_CylindricalSurface(ax3, radius_mm)

    def _chart_edge(self, surface_geom, section, s0, z0, s1, z1):
        """One surface edge, then ``BuildCurves3d(edge, 1e-7)``."""
        import math

        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
        from OCC.Core.BRepLib import breplib

        if section.surface == 'cone' and (z1 - z0) != 0.0:
            curve = _interpolate_pcurve(
                'cone', section.radius, section.half_angle,
                s0, z0, s1, z1)
            maker = BRepBuilderAPI_MakeEdge(curve, surface_geom, 0.0, 1.0)
        else:
            from OCC.Core.Geom2d import Geom2d_Line, Geom2d_TrimmedCurve
            from OCC.Core.gp import gp_Dir2d, gp_Pnt2d

            u0, v0 = _chart_uv_mm(
                section.surface, section.radius, section.half_angle, s0, z0)
            u1, v1 = _chart_uv_mm(
                section.surface, section.radius, section.half_angle, s1, z1)
            du, dv = u1 - u0, v1 - v0
            length = math.hypot(du, dv)
            if length < 1e-15:
                return None
            line = Geom2d_Line(gp_Pnt2d(u0, v0), gp_Dir2d(du, dv))
            trimmed = Geom2d_TrimmedCurve(line, 0.0, length)
            maker = BRepBuilderAPI_MakeEdge(
                trimmed, surface_geom, 0.0, length)
        if not maker.IsDone():
            raise RuntimeError('chart edge was not done')
        edge = maker.Edge()
        breplib.BuildCurves3d(edge, 1e-7)
        return edge

    def _wrapped_wire(self, section, uv):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeWire

        surface = self._wrapped_occ_surface(section)
        maker = BRepBuilderAPI_MakeWire()
        count = len(uv)
        for index, start in enumerate(uv):
            end = uv[(index + 1) % count]
            edge = self._chart_edge(
                surface, section, start[0], start[1], end[0], end[1])
            if edge is not None:
                maker.Add(edge)
        if not maker.IsDone():
            raise RuntimeError('wrapped section wire was not done')
        return maker.Wire(), surface

    def _cap_face(self, wire, surface, planar: bool):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

        if planar or surface is None:
            maker = BRepBuilderAPI_MakeFace(wire)
        else:
            maker = BRepBuilderAPI_MakeFace(surface, wire)
        if not maker.IsDone():
            raise RuntimeError('wrapped loft cap was not done')
        return maker.Face()

    def _solid_from_sew(self, shape):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeSolid
        from OCC.Core.TopAbs import TopAbs_SHELL, TopAbs_SOLID
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods

        if shape is None or shape.IsNull():
            return None

        def collected(kind):
            found = []
            explorer = TopExp_Explorer(shape, kind)
            while explorer.More():
                current = explorer.Current()
                if kind == TopAbs_SOLID:
                    found.append(topods.Solid(current))
                else:
                    found.append(topods.Shell(current))
                explorer.Next()
            return found

        solids = collected(TopAbs_SOLID)
        if len(solids) == 1:
            return solids[0]
        if len(solids) > 1:
            return None
        shells = collected(TopAbs_SHELL)
        if len(shells) != 1:
            return None
        maker = BRepBuilderAPI_MakeSolid(shells[0])
        if not maker.IsDone():
            return None
        return maker.Solid()

    def _sew_wrapped_solid(self, shell, caps, node, error_cls):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Sewing
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.BRepLib import breplib

        sew = BRepBuilderAPI_Sewing(1e-6)
        sew.Add(shell)
        for cap in caps:
            sew.Add(cap)
        sew.Perform()
        solid = self._solid_from_sew(sew.SewedShape())
        if solid is None:
            raise error_cls(
                f"'{node.name}': wrapped loft did not sew into one valid solid.")
        try:
            breplib.OrientClosedSolid(solid)
        except Exception:
            pass
        if not BRepCheck_Analyzer(solid).IsValid():
            raise error_cls(
                f"'{node.name}': wrapped loft did not sew into one valid solid.")
        return solid

    def _loft_wrapped(self, node, params, error_cls):
        """Construction C: open ``ThruSections``, surface caps, sew."""
        from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_ThruSections

        from kenforma.geometry.wrap_sketch import (
            profile_vertices,
            world_points_of_section,
        )

        try:
            built = []
            for name in list(params.get('sketches') or []):
                feature = self._wrapped_feature(name)
                if feature is not None:
                    section = self._section_from_feature(feature)
                    sketch, _plane = self._sketches_by_name.get(
                        section.sketch_name, (None, None))
                    uv = profile_vertices(sketch)
                    wire, surface = self._wrapped_wire(section, uv)
                    world = world_points_of_section(section, sketch) or []
                    built.append((wire, surface, _points_coplanar(world)))
                else:
                    sketch, plane = self._sketches_by_name.get(
                        name, (None, None))
                    built.append((self._loft_wire(sketch, plane, node), None, True))
            ruled = len(built) == 2
            maker = BRepOffsetAPI_ThruSections(False, ruled)
            maker.CheckCompatibility(False)
            for wire, _surface, _planar in built:
                maker.AddWire(wire)
            maker.Build()
            if not maker.IsDone():
                raise RuntimeError('BRepOffsetAPI_ThruSections was not done')
            shell = maker.Shape()
            caps = [
                self._cap_face(wire, surface, planar)
                for wire, surface, planar in (built[0], built[-1])
            ]
            return self._sew_wrapped_solid(shell, caps, node, error_cls)
        except error_cls:
            raise
        except FeatureBuildError:
            raise
        except Exception as exc:
            raise error_cls(
                f"'{node.name}': wrapped loft did not sew into one valid solid."
            ) from exc

    @staticmethod
    def _fmt_measured(value, limit) -> str:
        """Shortest round-trip that still distinguishes ``value`` from ``limit``."""
        if value == limit:
            return format(value, '.16g')
        for prec in range(1, 17):
            text = format(value, f'.{prec}g')
            try:
                parsed = float(text)
            except ValueError:
                continue
            if (parsed <= limit) == (value <= limit) and parsed != limit:
                return text
        return format(value, '.16g')

    def _loft_maker_not_done(self, node, params, exc=None):
        import OCC
        guides = list(params.get('guides') or [])
        extra = f', guide={guides[0]!r}' if guides else ''
        detail = f'{type(exc).__name__}: {exc}' if exc is not None else ''
        if detail:
            extra = f'{extra}; {detail}' if extra else f'; {detail}'
        message = (
            f"'{node.name}': loft was not done (pythonocc {OCC.VERSION}, "
            f"smoothing={params.get('smooth')}, "
            f"continuity={params.get('continuity')}, "
            f"max_degree={params.get('max_degree')}{extra})."
        )
        if exc is None:
            raise FeatureBuildError(message)
        raise FeatureBuildError(message) from exc

    def _loft_correspondence_sentence(self, node, names, reason):
        listed = ', '.join(str(name) for name in names)
        return (
            f"'{node.name}': loft correspondence could not be resolved "
            f"({reason}) for sections {listed}."
        )

    def _shape_distance_mm(self, shape_a, shape_b):
        from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape

        extrema = BRepExtrema_DistShapeShape(shape_a, shape_b)
        extrema.Perform()
        if not extrema.IsDone() or extrema.NbSolution() == 0:
            return float('inf')
        return max(0.0, float(extrema.Value()))

    def _point_to_shape_mm(self, point_mm, shape):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
        from OCC.Core.gp import gp_Pnt

        vertex = BRepBuilderAPI_MakeVertex(
            gp_Pnt(float(point_mm[0]), float(point_mm[1]), float(point_mm[2]))
        ).Vertex()
        return self._shape_distance_mm(vertex, shape)

    def _sample_wire_mm(self, wire, count):
        from OCC.Core.BRepAdaptor import BRepAdaptor_CompCurve

        curve = BRepAdaptor_CompCurve(wire)
        first = float(curve.FirstParameter())
        last = float(curve.LastParameter())
        if count <= 1:
            pnt = curve.Value(first)
            return [(float(pnt.X()), float(pnt.Y()), float(pnt.Z()))]
        points = []
        span = last - first
        for i in range(count):
            pnt = curve.Value(first + span * i / (count - 1))
            points.append((float(pnt.X()), float(pnt.Y()), float(pnt.Z())))
        return points

    _LOFT_PRE_LIMIT_MM = 1e-4
    _LOFT_POST_LIMIT_MM = 0.05
    _LOFT_GAP_EPS = 1e-9

    def _gap_exceeds_limit(self, gap, limit):
        return gap > limit * (1.0 + self._LOFT_GAP_EPS)

    def _loft_solid_skin(self, shape):
        """Outer shell (or face compound). Interior points are not distance 0."""
        from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_SHELL
        from OCC.Core.TopExp import TopExp_Explorer

        try:
            shells = TopExp_Explorer(shape, TopAbs_SHELL)
            if shells.More():
                return shells.Current()
            from OCC.Core.BRep import BRep_Builder
            from OCC.Core.TopoDS import TopoDS_Compound

            builder = BRep_Builder()
            compound = TopoDS_Compound()
            builder.MakeCompound(compound)
            faces = TopExp_Explorer(shape, TopAbs_FACE)
            n = 0
            while faces.More():
                builder.Add(compound, faces.Current())
                n += 1
                faces.Next()
            if n:
                return compound
        except Exception:
            pass
        return shape

    @staticmethod
    def _loft_shape_is_solid(shape):
        """True when ``shape`` is a solid or contains one. No BRepCheck."""
        try:
            from OCC.Core.TopAbs import TopAbs_SOLID
            from OCC.Core.TopExp import TopExp_Explorer

            if shape.ShapeType() == TopAbs_SOLID:
                return True
            return bool(TopExp_Explorer(shape, TopAbs_SOLID).More())
        except Exception:
            return False

    def _loft_positive_orientation(self, shape):
        """Flip a negative-volume loft so the gate sees a forward solid.

        ThruSections of a bent stack can emit a BRepCheck-valid solid
        whose signed GProp mass is negative. ``shape.Reversed()`` flips
        the sign. A null or zero-volume shape is left for the gate.
        """
        if shape is None or getattr(shape, 'IsNull', lambda: True)():
            return shape
        if self._solid_volume(shape) < 0.0:
            return shape.Reversed()
        return shape

    def _require_loft_result_valid(self, node, shape):
        """One BRepCheck, closed shells, and a forward positive-volume solid.

        Called once per loft, at ``_apply_feature``. ``BRep_Tool.IsClosed``
        counts free edges modulo 2; BRepCheck is the non-manifold guard.
        Stored ``Closed()`` flags are not consulted. A reversed or
        negative-volume solid is refused even when BRepCheck is valid.
        """
        if shape is None or getattr(shape, 'IsNull', lambda: True)():
            raise FeatureBuildError(
                f"'{node.name}': loft contributed no solid."
            )
        if not self._loft_shape_is_solid(shape):
            raise FeatureBuildError(
                f"'{node.name}': loft contributed no solid."
            )
        try:
            from OCC.Core.BRepCheck import BRepCheck_Analyzer
            valid = BRepCheck_Analyzer(shape).IsValid()
        except Exception:
            valid = False
        if not valid:
            raise FeatureBuildError(
                f"'{node.name}': loft is not a valid solid."
            )
        try:
            from OCC.Core.BRep import BRep_Tool
            from OCC.Core.TopAbs import TopAbs_SHELL
            from OCC.Core.TopExp import TopExp_Explorer

            shells = TopExp_Explorer(shape, TopAbs_SHELL)
            found = False
            while shells.More():
                found = True
                shell = shells.Current()
                if not bool(BRep_Tool.IsClosed(shell)):
                    raise FeatureBuildError(
                        f"'{node.name}': loft is not closed."
                    )
                shells.Next()
            if not found:
                raise FeatureBuildError(
                    f"'{node.name}': loft is not closed."
                )
        except FeatureBuildError:
            raise
        except Exception:
            raise FeatureBuildError(
                f"'{node.name}': loft is not closed."
            ) from None
        # Signed GProp mass is the orientation check. A sewn or
        # ThruSections solid often carries TopAbs_REVERSED while the
        # volume is still positive; shape.Reversed() flips the sign.
        volume = self._solid_volume(shape)
        if volume <= 0.0:
            raise FeatureBuildError(
                f"'{node.name}': loft is reversed."
            )

    def _require_guided_loft_valid(self, node, shape):
        """BRepCheck, closure, and solid-type on the guided post-check."""
        self._require_loft_result_valid(node, shape)

    def _circle_centre_mm(self, extracted_item, sk, plane_obj):
        if extracted_item is not None and extracted_item[0] == 'analytic':
            profile = extracted_item[1]
            return tuple(float(c) for c in profile.centre)
        circles = list(getattr(sk, '_circles', {}).values())
        if len(circles) != 1:
            return None
        circle = circles[0]
        return self._project_to_3d(
            plane_obj,
            float(circle._center._x_si),
            float(circle._center._y_si),
        )

    def _circle_radius_mm(self, extracted_item, sk):
        if extracted_item is not None and extracted_item[0] == 'analytic':
            return float(extracted_item[1].radius)
        circles = list(getattr(sk, '_circles', {}).values())
        if len(circles) != 1:
            return None
        return float(circles[0]._radius_si) * 1000.0

    def _loft_guide_precheck(self, node, sections, extracted, wires, guide, guide_name):
        limit = self._LOFT_PRE_LIMIT_MM
        samples = self._sample_wire_mm(guide, 2)
        for end, (sk, _plane), wire in (
                (samples[0], sections[0], wires[0]),
                (samples[-1], sections[-1], wires[-1])):
            gap = self._point_to_shape_mm(end, wire)
            if self._gap_exceeds_limit(gap, limit):
                raise FeatureBuildError(
                    f"'{node.name}': guide '{guide_name}' does not touch "
                    f"section '{sk.name}' (distance {self._fmt_measured(gap, limit)} mm, "
                    f"limit 1e-4 mm)."
                )
        for (sk, plane_obj), item, wire in zip(sections, extracted, wires):
            if item is not None and item[0] == 'analytic':
                gap = self._shape_distance_mm(wire, guide)
            elif item is not None and item[0] == 'two_spline':
                nodes_3d = [pt for side in item[2] for pt in side]
                gap = min(self._point_to_shape_mm(pt, guide) for pt in nodes_3d)
            elif item is not None:
                _kind, _nodes_2d, nodes_3d = item
                gap = min(self._point_to_shape_mm(pt, guide) for pt in nodes_3d)
            else:
                gap = self._shape_distance_mm(wire, guide)
            if self._gap_exceeds_limit(gap, limit):
                raise FeatureBuildError(
                    f"'{node.name}': guide '{guide_name}' does not touch "
                    f"section '{sk.name}' (distance {self._fmt_measured(gap, limit)} mm, "
                    f"limit 1e-4 mm)."
                )

    def _tilted_circle_samples_mm(self, centre, normal, radius, spine_dir):
        import math

        nx, ny, nz = (float(c) for c in normal)
        sx, sy, sz = (float(c) for c in spine_dir)
        tilt = (
            ny * sz - nz * sy,
            nz * sx - nx * sz,
            nx * sy - ny * sx,
        )
        length = math.sqrt(tilt[0] ** 2 + tilt[1] ** 2 + tilt[2] ** 2)
        if length < 1e-15:
            if abs(nx) < 0.9:
                other = (1.0, 0.0, 0.0)
            else:
                other = (0.0, 1.0, 0.0)
            tilt = (
                ny * other[2] - nz * other[1],
                nz * other[0] - nx * other[2],
                nx * other[1] - ny * other[0],
            )
            length = math.sqrt(tilt[0] ** 2 + tilt[1] ** 2 + tilt[2] ** 2)
        if length < 1e-15:
            return []
        t_hat = (tilt[0] / length, tilt[1] / length, tilt[2] / length)
        perp = (
            ny * t_hat[2] - nz * t_hat[1],
            nz * t_hat[0] - nx * t_hat[2],
            nx * t_hat[1] - ny * t_hat[0],
        )
        plen = math.sqrt(perp[0] ** 2 + perp[1] ** 2 + perp[2] ** 2)
        if plen < 1e-15:
            return []
        p_hat = (perp[0] / plen, perp[1] / plen, perp[2] / plen)
        cx, cy, cz = (float(c) for c in centre)
        r = float(radius)
        return [
            (cx + r * t_hat[0], cy + r * t_hat[1], cz + r * t_hat[2]),
            (cx - r * t_hat[0], cy - r * t_hat[1], cz - r * t_hat[2]),
            (cx + r * p_hat[0], cy + r * p_hat[1], cz + r * p_hat[2]),
            (cx - r * p_hat[0], cy - r * p_hat[1], cz - r * p_hat[2]),
        ]

    def _spine_dir_mm(self, centres):
        if len(centres) < 2:
            return (0.0, 0.0, 1.0)
        dx = centres[-1][0] - centres[0][0]
        dy = centres[-1][1] - centres[0][1]
        dz = centres[-1][2] - centres[0][2]
        return (dx, dy, dz)

    def _solid_volume_mm3(self, shape):
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        props = GProp_GProps()
        brepgprop.VolumeProperties(shape, props)
        return float(props.Mass())

    def _loft_guide_postcheck(
        self, node, shape, sections, extracted, wires, guide, *, polygon,
    ):
        if shape is None or shape.IsNull():
            raise FeatureBuildError(
                f"'{node.name}': loft guide produced non-positive volume "
                f"(0 mm^3)."
            )
        volume = self._solid_volume_mm3(shape)
        if volume <= 0.0:
            raise FeatureBuildError(
                f"'{node.name}': loft guide produced non-positive volume "
                f"({self._fmt_measured(volume, 0.0)} mm^3)."
            )
        limit = self._LOFT_POST_LIMIT_MM
        skin = self._loft_solid_skin(shape)
        farthest = 0.0
        for point in self._sample_wire_mm(guide, 21):
            farthest = max(farthest, self._point_to_shape_mm(point, skin))
        if polygon:
            for item in extracted:
                if item is None or item[0] == 'analytic':
                    continue
                for point in item[2]:
                    farthest = max(farthest, self._point_to_shape_mm(point, skin))
        else:
            centres = []
            for (sk, plane_obj), item in zip(sections, extracted):
                centre = self._circle_centre_mm(item, sk, plane_obj)
                if centre is not None:
                    centres.append(centre)
            spine_dir = self._spine_dir_mm(centres)
            for (sk, plane_obj), item in zip(sections, extracted):
                centre = self._circle_centre_mm(item, sk, plane_obj)
                radius = self._circle_radius_mm(item, sk)
                if centre is None or radius is None:
                    continue
                normal = self._plane_normal(plane_obj)
                for point in self._tilted_circle_samples_mm(
                        centre, normal, radius, spine_dir):
                    farthest = max(farthest, self._point_to_shape_mm(point, skin))
        if self._gap_exceeds_limit(farthest, limit):
            raise FeatureBuildError(
                f"'{node.name}': loft guide is off the solid "
                f"(max distance {self._fmt_measured(farthest, limit)} mm, "
                f"limit 0.05 mm)."
            )

    def _polyline_through_centres(self, centres):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
        from OCC.Core.gp import gp_Pnt

        poly = BRepBuilderAPI_MakePolygon()
        for centre in centres:
            poly.Add(gp_Pnt(float(centre[0]), float(centre[1]), float(centre[2])))
        if not poly.IsDone():
            raise RuntimeError('loft circle spine was not done')
        return poly.Wire()

    def _loft_section_kind(self, item, sk):
        if item is not None:
            if item[0] == 'analytic':
                return type(item[1]).__name__.replace('Profile', '').lower()
            return item[0]
        if list(getattr(sk, '_circles', {}).values()):
            return 'circle'
        if list(getattr(sk, '_ellipses', {}).values()):
            return 'ellipse'
        return 'polygon'

    def _apply_thru_smoothing(self, maker, params):
        continuity = params.get('continuity')
        max_degree = params.get('max_degree')
        parametrisation = params.get('parametrisation')
        if params.get('smooth'):
            maker.SetSmoothing(True)
        if continuity is not None:
            from OCC.Core.GeomAbs import GeomAbs_C0, GeomAbs_C1, GeomAbs_C2
            maker.SetContinuity({
                'C0': GeomAbs_C0, 'C1': GeomAbs_C1, 'C2': GeomAbs_C2,
            }[continuity])
        if max_degree is not None:
            maker.SetMaxDegree(int(max_degree))
        if parametrisation is not None and not params.get('smooth'):
            from OCC.Core.Approx import (
                Approx_Centripetal, Approx_ChordLength, Approx_IsoParametric,
            )
            maker.SetParType({
                'iso': Approx_IsoParametric,
                'chord': Approx_ChordLength,
                'centripetal': Approx_Centripetal,
            }[parametrisation])

    def _thru_sections_solid(self, wires, ruled, params, compat):
        """One ``BRepOffsetAPI_ThruSections`` solid, or raise."""
        from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_ThruSections

        maker = BRepOffsetAPI_ThruSections(True, ruled)
        maker.CheckCompatibility(compat)
        self._apply_thru_smoothing(maker, params)
        for wire in wires:
            maker.AddWire(wire)
        maker.Build()
        if not maker.IsDone():
            raise RuntimeError('BRepOffsetAPI_ThruSections was not done')
        return maker.Shape()

    def _record_loft_continuity(self, node, params, continuity):
        """Record the continuity that actually built on the evaluator.

        Never writes ``params`` or ``node.params``. A C0 recovery
        must not rewrite the author's C1 request: a second build
        still tries C1 and warns again, and save/UI stay C1.
        """
        name = getattr(node, 'name', None) or ''
        self._loft_built_continuity[name] = continuity

    def _finish_unguided_loft(
            self, node, shape, wires, ruled, params, compat):
        """Heal only when BRepCheck fails; C1 that stays invalid retries C0.

        The green path returns the ThruSections solid untouched. A
        tenth impeller station inside the back disk can emit an
        UnorientableShape C1 interpolant: heal a copy, then C0 on
        the same stations. One warning per recovery. Built
        continuity is recorded on the evaluator only.
        """
        if shape is not None and self._shape_is_valid(shape):
            return shape
        if shape is not None:
            healed = self._heal_brep_solid(shape)
            if self._shape_is_valid(healed):
                self._warnings.append(
                    f"'{node.name}': loft recovered via recovery=heal-only "
                    f"(ShapeFix on a copy)"
                )
                return healed
            shape = healed
        if params.get('continuity') != 'C1':
            return shape
        c0 = dict(params)
        c0['continuity'] = 'C0'
        shape = self._thru_sections_solid(wires, ruled, c0, compat)
        if shape is not None and not self._shape_is_valid(shape):
            shape = self._heal_brep_solid(shape)
        if shape is not None and self._shape_is_valid(shape):
            self._record_loft_continuity(node, params, 'C0')
            self._warnings.append(
                f"'{node.name}': loft recovered via recovery=C0 "
                f"after C1 was invalid"
            )
        return shape

    def _loft_needs_compatibility(self, extracted):
        kinds = []
        counts = []
        raw_kinds = []
        for item in extracted:
            if item is None:
                return False
            raw_kinds.append(item[0])
            if item[0] == 'analytic':
                kinds.append('analytic')
            else:
                kinds.append('vertices')
                counts.append(len(item[2]))
        if 'spline' in raw_kinds and 'polygon' in raw_kinds:
            return True
        if 'analytic' in kinds and 'vertices' in kinds:
            return True
        return len(set(counts)) > 1 if counts else False

    _LOFT_MULTI_GUIDE_LIMIT_MM = 1e-3
    _LOFT_UNION_RAIL_VERTICES = True
    _LOFT_DENSIFY_CURVED_GUIDES = True
    _LOFT_GUIDE_SAGITTA_MM = 5e-4
    _LOFT_MAX_STATIONS = 384
    _polyline_arc_length_ts = _loft_guides.polyline_arc_length_ts
    _wire_vertex_ts = _loft_guides.wire_vertex_ts
    _densify_curved_wire_ts = _loft_guides.densify_curved_wire_ts
    _two_guide_station_ts = _loft_guides.two_guide_station_ts
    _sample_wire_at_t_mm = _loft_guides.sample_wire_at_t_mm
    # OCC N1: 4–8 (u, v) samples inside each station band. 6 hits the
    # between-station crossing in (0.740, 0.779) on band 7–8.
    _BAND_SUBSAMPLES = 6
    # Case B: pairwise section overlap on the built ThruSections
    # stations only (Lead 2 6069215683). Sub-samples stay on the
    # in-band 2-D check; they sit off the ruled skin.
    _SKIN_FOLD_GUARD = True
    _SKIN_FOLD_PLANE_EPS_MM = 1e-7
    _SKIN_CROSS_GUARD = True
    _SKIN_CROSS_SAMPLES = 4

    def _wire_from_nodes_3d(self, nodes_3d):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
        from OCC.Core.gp import gp_Pnt

        if len(nodes_3d) < 3:
            raise RuntimeError('intermediate loft section has fewer than 3 nodes')
        poly = BRepBuilderAPI_MakePolygon()
        for x, y, z in nodes_3d:
            poly.Add(gp_Pnt(float(x), float(y), float(z)))
        poly.Close()
        if not poly.IsDone():
            raise RuntimeError('intermediate loft section was not done')
        return poly.Wire()

    @staticmethod
    def _vec_sub(a, b):
        return (a[0] - b[0], a[1] - b[1], a[2] - b[2])

    @staticmethod
    def _vec_add(*pts):
        x = y = z = 0.0
        for pt in pts:
            x += pt[0]
            y += pt[1]
            z += pt[2]
        return (x, y, z)

    @staticmethod
    def _vec_scale(v, s):
        return (v[0] * s, v[1] * s, v[2] * s)

    @staticmethod
    def _vec_dot(a, b):
        return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]

    @staticmethod
    def _vec_cross(a, b):
        return (
            a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0],
        )

    @staticmethod
    def _vec_len(v):
        return (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]) ** 0.5

    @staticmethod
    def _vec_unit(v):
        length = FeatureEvaluator._vec_len(v)
        if length < 1e-12:
            return None
        return FeatureEvaluator._vec_scale(v, 1.0 / length)

    @staticmethod
    def _align_vec(vec, ref):
        if FeatureEvaluator._vec_dot(vec, ref) < 0.0:
            return FeatureEvaluator._vec_scale(vec, -1.0)
        return vec

    def _sample_wire_tangent_at_t(self, wire, t):
        """Unit tangent at arc-length fraction ``t``, toward ``t=1``."""
        t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else float(t))
        dt = 1e-4
        if t <= dt:
            a = self._sample_wire_at_t_mm(wire, 0.0)
            b = self._sample_wire_at_t_mm(wire, dt)
        elif t >= 1.0 - dt:
            a = self._sample_wire_at_t_mm(wire, 1.0 - dt)
            b = self._sample_wire_at_t_mm(wire, 1.0)
        else:
            a = self._sample_wire_at_t_mm(wire, t - dt)
            b = self._sample_wire_at_t_mm(wire, t + dt)
        return self._vec_unit(self._vec_sub(b, a)) or (0.0, 0.0, 0.0)

    def _rail_mean_normal(self, le_t, te_t, chord):
        """Mean of LE and TE rail tangents with the chord removed."""
        le_u = self._vec_unit(le_t)
        te_u = self._vec_unit(te_t)
        if le_u is None and te_u is None:
            return None
        if le_u is None:
            mean = te_u
        elif te_u is None:
            mean = le_u
        else:
            mean = self._vec_unit(self._vec_add(le_u, self._align_vec(te_u, le_u))) or le_u
        chord_u = self._vec_unit(chord)
        if chord_u is None:
            return mean
        return self._vec_unit(self._vec_sub(
            mean, self._vec_scale(chord_u, self._vec_dot(mean, chord_u))))

    def _guided_end_plane_normals(
        self, node, hub_plane, shroud_plane, guides, guide_names,
        hub_name, shroud_name, h0, h1, s0, s1,
    ):
        """User hub/shroud plane normals, signed to the rail-derived ends.

        Returns each end as-is after rail signing. A turn of 90° or
        more is refused (issue #3332) rather than silently flipping
        the shroud (Kernel B1b / KR-A B1).
        """
        n_hub = self._plane_normal(hub_plane)
        n_shroud = self._plane_normal(shroud_plane)
        n_rail_0 = self._rail_mean_normal(
            self._sample_wire_tangent_at_t(guides[0], 0.0),
            self._sample_wire_tangent_at_t(guides[1], 0.0),
            self._vec_sub(h1, h0),
        )
        n_rail_1 = self._rail_mean_normal(
            self._sample_wire_tangent_at_t(guides[0], 1.0),
            self._sample_wire_tangent_at_t(guides[1], 1.0),
            self._vec_sub(s1, s0),
        )
        a, b = guide_names[0], guide_names[1]
        if n_rail_0 is None or n_rail_1 is None:
            raise FeatureBuildError(
                f"'{node.name}': guides '{a}' and '{b}' run along "
                f"the chord at a section, so the section side is "
                f"undefined."
            )
        n_hub = self._align_vec(n_hub, n_rail_0)
        n_shroud = self._align_vec(n_shroud, n_rail_1)
        if self._vec_dot(n_hub, n_shroud) <= 0.0:
            raise FeatureBuildError(
                self._loft_guides_turn_message(
                    node.name, hub_name, shroud_name)
            )
        return n_hub, n_shroud

    @staticmethod
    def _loft_guides_turn_message(name, hub, shroud):
        return (
            f"'{name}': the guides turn 90° or more between "
            f"'{hub}' and '{shroud}'; a two-guide loft needs less "
            f"(issue #3332)."
        )

    def _chord_frame(self, origin, target, span, *, node, a='', b='', k=0):
        """Origin, unit x (along chord), y, z, and chord length in mm.

        ``y = unit(span × x)`` is one reference for the whole loft, so
        a chord that passes 64° elevation does not flip v and w.
        """
        chord = self._vec_sub(target, origin)
        length = self._vec_len(chord)
        if length < 1e-12:
            raise FeatureBuildError(
                f"'{node.name}': guides '{a}' and '{b}' meet at "
                f"station {k} of {self._multi_guide_station_count()}, "
                f"so the chord between them is zero."
            )
        x_hat = self._vec_scale(chord, 1.0 / length)
        y_raw = self._vec_cross(span, x_hat)
        y_len = self._vec_len(y_raw)
        if y_len < 1e-6:
            raise FeatureBuildError(
                f"'{node.name}': the chord between guides '{a}' and "
                f"'{b}' is parallel to the span at station {k}."
            )
        y_hat = self._vec_scale(y_raw, 1.0 / y_len)
        z_hat = self._vec_cross(x_hat, y_hat)
        z_len = self._vec_len(z_hat)
        if z_len < 1e-12:
            raise FeatureBuildError(
                f"'{node.name}': the chord between guides '{a}' and "
                f"'{b}' is parallel to the span at station {k}."
            )
        z_hat = self._vec_scale(z_hat, 1.0 / z_len)
        return origin, x_hat, y_hat, z_hat, length

    def _coords_in_chord_frame(self, point, origin, x_hat, y_hat, z_hat, length):
        delta = self._vec_sub(point, origin)
        return (
            self._vec_dot(delta, x_hat) / length,
            self._vec_dot(delta, y_hat),
            self._vec_dot(delta, z_hat),
        )

    def _from_chord_frame(self, uvw, origin, x_hat, y_hat, z_hat, length):
        u, v, w = uvw
        return self._vec_add(
            origin,
            self._vec_scale(x_hat, u * length),
            self._vec_scale(y_hat, v),
            self._vec_scale(z_hat, w),
        )

    def _two_guide_blend_at_t(
        self, node, t, guides, a, b, hub_uvw, shroud_uvw,
        n_hub, n_shroud, prev, k, hub_name, shroud_name, *,
        check_turn,
    ):
        """Station polygon at arc-length fraction ``t`` in (xy mm, 3-D, z)."""
        rails = [self._sample_wire_at_t_mm(g, t) for g in guides]
        span = self._vec_unit(self._vec_add(
            self._vec_scale(n_hub, 1.0 - t),
            self._vec_scale(n_shroud, t),
        ))
        if check_turn and (span is None or self._vec_dot(span, prev) <= 0.0):
            raise FeatureBuildError(
                self._loft_guides_turn_message(node.name, hub_name, shroud_name)
            )
        if span is None:
            span = prev
        rf = self._chord_frame(
            rails[0], rails[1], span, node=node, a=a, b=b, k=k)
        pts = []
        xy = []
        for uh, us in zip(hub_uvw, shroud_uvw):
            uvw = (
                (1.0 - t) * uh[0] + t * us[0],
                (1.0 - t) * uh[1] + t * us[1],
                (1.0 - t) * uh[2] + t * us[2],
            )
            pts.append(self._from_chord_frame(uvw, *rf))
            xy.append((uvw[0] * rf[4], uvw[1]))
        return xy, pts, rf[3]

    def _rewrite_nodes_3d(self, rewrite, plane_obj):
        _kind, nodes_2d = rewrite
        return [
            self._project_to_3d(plane_obj, float(x), float(y))
            for x, y in nodes_2d
        ]

    def _guide_vertex_index(self, nodes_3d, guide):
        best_i = 0
        best = float('inf')
        for index, point in enumerate(nodes_3d):
            gap = self._point_to_shape_mm(point, guide)
            if gap < best:
                best = gap
                best_i = index
        return best_i, best

    def _multi_guide_loft_solid(
        self, node, params, sections, extracted, rewritten,
        wires, guides, guide_names,
    ):
        """Ruled ThruSections through rail-mapped intermediate sections.

        Two polygon sections, or two open ``curve_points`` per section
        meeting at the LE/TE rail vertices. Stations come from
        ``_two_guide_station_ts``; spline sides are re-interpolated so
        ThruSections sees two edges (~22 faces). Ruled and C0. N == 1
        stays on ``_guided_loft_solid``.
        """
        from kenforma.part import Part as _Part

        if len(guides) > 2:
            raise FeatureBuildError(
                _Part._loft_too_many_guides_message(node.name, len(guides))
            )
        if any(params.get(key) not in (None, False) for key in (
                'smooth', 'continuity', 'max_degree', 'parametrisation')):
            raise FeatureBuildError(
                f"'{node.name}': a loft with 2 guides is ruled and "
                f"C0; unset smooth, continuity, max_degree, and "
                f"parametrisation (issue #3332)."
            )
        if len(set(guide_names)) != len(guide_names):
            dup = next(
                name for name in guide_names if guide_names.count(name) > 1)
            raise FeatureBuildError(
                f"'{node.name}': guide '{dup}' is listed more than once."
            )
        if len(wires) != 2:
            raise FeatureBuildError(
                f"'{node.name}': a loft with {len(guides)} guides "
                f"needs two sections, got {len(wires)}."
            )
        self._loft_wire_sample_cache = {}
        for guide, guide_name in zip(guides, guide_names):
            self._loft_guide_precheck(
                node, sections, extracted, wires, guide, guide_name)
        try:
            ts = self._two_guide_station_ts(guides)
        except ValueError as exc:
            raise FeatureBuildError(f"'{node.name}': {exc}") from exc
        self._refuse_crossing_guides(node, guides, guide_names, ts)

        kinds = [
            self._loft_section_kind(item, sk)
            for (sk, _plane), item in zip(sections, extracted)
        ]
        if all(kind == 'two_spline' for kind in kinds):
            return self._multi_guide_spline_loft(
                node, params, sections, extracted, guides, guide_names, ts)
        if any(kind == 'two_spline' for kind in kinds):
            spline = next(
                sk.name for (sk, _plane), kind in zip(sections, kinds)
                if kind == 'two_spline')
            raise FeatureBuildError(
                f"'{node.name}': a loft with 2 guides needs "
                f"polygon sections; section '{spline}' is a "
                f"spline (issue #3332)."
            )
        for (sk, _plane), item, rewrite in zip(sections, extracted, rewritten):
            kind = self._loft_section_kind(item, sk)
            if kind != 'polygon':
                raise FeatureBuildError(
                    f"'{node.name}': a loft with 2 guides needs "
                    f"polygon sections; section '{sk.name}' is a "
                    f"{kind} (issue #3332)."
                )
            if rewrite is None:
                raise FeatureBuildError(
                    f"'{node.name}': a loft with 2 guides needs "
                    f"single-polyline sections; '{sk.name}' is not "
                    f"one (issue #3332)."
                )
        hub_nodes = self._rewrite_nodes_3d(rewritten[0], sections[0][1])
        shroud_nodes = self._rewrite_nodes_3d(rewritten[-1], sections[-1][1])
        if len(hub_nodes) != len(shroud_nodes) or len(hub_nodes) < 3:
            raise FeatureBuildError(
                f"'{node.name}': loft guides need matching vertex "
                f"counts on '{sections[0][0].name}' and "
                f"'{sections[-1][0].name}'."
            )

        hub_idx = []
        shroud_idx = []
        hub_owner = {}
        shroud_owner = {}
        for guide, guide_name in zip(guides, guide_names):
            hi, _hg = self._guide_vertex_index(hub_nodes, guide)
            si, _sg = self._guide_vertex_index(shroud_nodes, guide)
            if hi in hub_owner or si in shroud_owner:
                other = hub_owner.get(hi, shroud_owner.get(si))
                raise FeatureBuildError(
                    f"'{node.name}': guides '{other}' and '{guide_name}' "
                    f"meet a section at the same vertex."
                )
            hub_owner[hi] = guide_name
            shroud_owner[si] = guide_name
            hub_idx.append(hi)
            shroud_idx.append(si)

        a, b = guide_names[0], guide_names[1]
        n_int = len(ts) - 2
        h0, h1 = hub_nodes[hub_idx[0]], hub_nodes[hub_idx[1]]
        s0, s1 = shroud_nodes[shroud_idx[0]], shroud_nodes[shroud_idx[1]]
        # KR-A 5455014418: station plane contains chord LE→TE. Normal is
        # the linear blend of the user hub/shroud planes (picked blend,
        # not refuse). Rail-mean(LE′,TE′) minus chord orients the ends
        # and B1 (no flip); it does not tilt intermediate stations, so
        # parallel end planes stay parallel. Never centroid/area/thick.
        n_hub, n_shroud = self._guided_end_plane_normals(
            node, sections[0][1], sections[-1][1], guides, guide_names,
            sections[0][0].name, sections[-1][0].name, h0, h1, s0, s1)
        hf = self._chord_frame(h0, h1, n_hub, node=node, a=a, b=b, k=0)
        sf = self._chord_frame(
            s0, s1, n_shroud, node=node, a=a, b=b, k=n_int + 1)
        hub_uvw = [
            self._coords_in_chord_frame(pt, *hf) for pt in hub_nodes]
        shroud_uvw = [
            self._coords_in_chord_frame(pt, *sf) for pt in shroud_nodes]
        hub_xy = [(uh[0] * hf[4], uh[1]) for uh in hub_uvw]
        hub_area = self._refuse_crossing_station(node, 0, hub_xy, None)
        hub_sign = 1.0 if hub_area > 0.0 else -1.0
        extra = []
        prev = hf[3]
        stations_3d = [hub_nodes]
        hub_name = sections[0][0].name
        shroud_name = sections[-1][0].name
        n_sub = self._BAND_SUBSAMPLES
        # Integer stations first so Case A still names station 2,
        # not a band-1-2 sample that may already cross.
        for step, t in enumerate(ts[1:], start=1):
            xy, pts, z_hat = self._two_guide_blend_at_t(
                node, t, guides, a, b, hub_uvw, shroud_uvw,
                n_hub, n_shroud, prev, step, hub_name, shroud_name,
                check_turn=True)
            prev = z_hat
            self._refuse_crossing_station(node, step, xy, hub_sign)
            stations_3d.append(pts)
            if step <= n_int:
                extra.append(self._wire_from_nodes_3d(pts))
        stations_3d[-1] = shroud_nodes
        if n_sub > 0:
            for step in range(1, n_int + 2):
                t0 = ts[step - 1]
                t1 = ts[step]
                for sample in range(1, n_sub + 1):
                    t_s = t0 + (t1 - t0) * sample / (n_sub + 1)
                    xy_s, _pts_s, _z_s = self._two_guide_blend_at_t(
                        node, t_s, guides, a, b, hub_uvw, shroud_uvw,
                        n_hub, n_shroud, prev, step - 1, hub_name,
                        shroud_name, check_turn=False)
                    self._refuse_crossing_station(
                        node, step - 1, xy_s, hub_sign, band_hi=step)
        self._refuse_folding_skin_bands(node, stations_3d)
        self._refuse_skin_self_crossing(node, stations_3d)

        all_wires = (
            [self._wire_from_nodes_3d(hub_nodes)]
            + extra
            + [self._wire_from_nodes_3d(shroud_nodes)]
        )
        compat = self._loft_needs_compatibility(extracted)
        ruled_params = {
            key: value for key, value in params.items()
            if key not in (
                'smooth', 'continuity', 'max_degree', 'parametrisation')
        }
        shape = self._thru_sections_solid(
            all_wires, True, ruled_params, compat)
        shape = self._loft_positive_orientation(shape)
        self._multi_guide_postcheck(node, shape, guides, guide_names, ts)
        return shape

    def _multi_guide_spline_loft(
        self, node, params, sections, extracted, guides, guide_names,
        station_ts=None,
    ):
        """Ruled ThruSections of two-open-spline sections (issue #3332)."""
        from kenforma.export._loft_skin import (
            orient_side_le_te, sample_two_spline_ring,
            wire_from_two_splines_3d)
        hub_name, shroud_name = sections[0][0].name, sections[-1][0].name
        a, b = guide_names[0], guide_names[1]
        hub_le, hub_te = self._spline_rail_junctions(
            node, extracted[0][2], guides, guide_names, hub_name)
        shroud_le, shroud_te = self._spline_rail_junctions(
            node, extracted[-1][2], guides, guide_names, shroud_name)
        hub_or = [orient_side_le_te(s, hub_le, hub_te) for s in extracted[0][2]]
        shroud_or = [
            orient_side_le_te(s, shroud_le, shroud_te)
            for s in extracted[-1][2]]
        ts = (station_ts if station_ts is not None
              else self._two_guide_station_ts(guides))
        n_int = len(ts) - 2
        n_hub, n_shroud = self._guided_end_plane_normals(
            node, sections[0][1], sections[-1][1], guides, guide_names,
            hub_name, shroud_name, hub_le, hub_te, shroud_le, shroud_te)
        hf = self._chord_frame(
            hub_le, hub_te, n_hub, node=node, a=a, b=b, k=0)
        sf = self._chord_frame(
            shroud_le, shroud_te, n_shroud, node=node, a=a, b=b, k=n_int + 1)
        hub_u, hub_l, shroud_u, shroud_l = self._pair_spline_sides(
            node, hub_or, shroud_or, hf, sf, hub_name, shroud_name)
        def frame_pts(pts, fr):
            return [self._coords_in_chord_frame(pt, *fr) for pt in pts]
        hub_uvw_u, hub_uvw_l = frame_pts(hub_u, hf), frame_pts(hub_l, hf)
        shroud_uvw_u, shroud_uvw_l = (
            frame_pts(shroud_u, sf), frame_pts(shroud_l, sf))
        hub_ring = hub_u + list(reversed(hub_l[1:-1]))
        hub_xy = [(uh[0] * hf[4], uh[1]) for uh in frame_pts(hub_ring, hf)]
        hub_sign = 1.0 if self._refuse_crossing_station(
            node, 0, hub_xy, None) > 0.0 else -1.0
        extra, prev = [], hf[3]
        stations_3d, ns = [hub_ring], self._SKIN_CROSS_SAMPLES
        stations_skin = [sample_two_spline_ring(hub_u, hub_l, ns)]
        for step, t in enumerate(ts[1:], start=1):
            xy_u, pts_u, prev = self._two_guide_blend_at_t(
                node, t, guides, a, b, hub_uvw_u, shroud_uvw_u,
                n_hub, n_shroud, prev, step, hub_name, shroud_name,
                check_turn=True)
            xy_l, pts_l, _z = self._two_guide_blend_at_t(
                node, t, guides, a, b, hub_uvw_l, shroud_uvw_l,
                n_hub, n_shroud, prev, step, hub_name, shroud_name,
                check_turn=False)
            pts_l = [pts_u[0]] + list(pts_l[1:-1]) + [pts_u[-1]]
            self._refuse_crossing_station(
                node, step, xy_u + list(reversed(xy_l[1:-1])), hub_sign)
            stations_3d.append(pts_u + list(reversed(pts_l[1:-1])))
            stations_skin.append(sample_two_spline_ring(pts_u, pts_l, ns))
            if step <= n_int:
                extra.append(wire_from_two_splines_3d(pts_u, pts_l))
        stations_3d[-1] = shroud_u + list(reversed(shroud_l[1:-1]))
        stations_skin[-1] = sample_two_spline_ring(shroud_u, shroud_l, ns)
        self._refuse_folding_skin_bands(node, stations_3d)
        self._refuse_skin_self_crossing(node, stations_skin)
        skip = ('smooth', 'continuity', 'max_degree', 'parametrisation')
        shape = self._loft_positive_orientation(self._thru_sections_solid(
            [wire_from_two_splines_3d(hub_u, hub_l)] + extra
            + [wire_from_two_splines_3d(shroud_u, shroud_l)],
            True, {k: v for k, v in params.items() if k not in skip},
            self._loft_needs_compatibility(extracted)))
        self._multi_guide_postcheck(node, shape, guides, guide_names, ts)
        return shape

    def _spline_rail_junctions(
            self, node, sides, guides, guide_names, section_name):
        from kenforma.part import Part as _Part
        junctions = [sides[0][0], sides[0][-1]]
        interiors = [pt for side in sides for pt in side[1:-1]]
        picked, owners = [], {}
        msg = _Part._loft_spline_le_te_message(node.name, section_name)
        for guide, guide_name in zip(guides, guide_names):
            gaps = [self._point_to_shape_mm(pt, guide) for pt in junctions]
            best = min(range(len(junctions)), key=lambda i: gaps[i])
            nearer = interiors and min(
                self._point_to_shape_mm(pt, guide)
                for pt in interiors) + 1e-12 < gaps[best]
            if gaps[best] > self._LOFT_PRE_LIMIT_MM or nearer:
                raise FeatureBuildError(msg)
            if best in owners:
                raise FeatureBuildError(
                    f"'{node.name}': guides '{owners[best]}' and "
                    f"'{guide_name}' meet a section at the same vertex.")
            owners[best] = guide_name
            picked.append(junctions[best])
        return picked[0], picked[1]

    def _pair_spline_sides(
            self, node, hub_sides, shroud_sides, hf, sf,
            hub_name, shroud_name):
        def _mean_v(side, frame):
            return sum(self._coords_in_chord_frame(pt, *frame)[1]
                       for pt in side) / float(len(side))

        hi = sorted(range(2), key=lambda i: _mean_v(hub_sides[i], hf))
        si = sorted(range(2), key=lambda i: _mean_v(shroud_sides[i], sf))
        hub_low, hub_up = hub_sides[hi[0]], hub_sides[hi[1]]
        shroud_low, shroud_up = shroud_sides[si[0]], shroud_sides[si[1]]
        if (len(hub_low) != len(shroud_low) or len(hub_up) != len(shroud_up)
                or min(len(hub_low), len(hub_up)) < 2):
            raise FeatureBuildError(
                f"'{node.name}': loft guides need matching vertex "
                f"counts on '{hub_name}' and '{shroud_name}'.")
        return hub_up, hub_low, shroud_up, shroud_low

    def _wire_polyline_mm(self, wire):
        from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.BRepTools import BRepTools_WireExplorer
        from OCC.Core.GeomAbs import GeomAbs_Line
        from OCC.Core.TopExp import topexp

        pts = []
        curved = False
        first = True
        exp = BRepTools_WireExplorer(wire)
        while exp.More():
            edge = exp.Current()
            if BRepAdaptor_Curve(edge).GetType() != GeomAbs_Line:
                curved = True
            p1 = BRep_Tool.Pnt(topexp.FirstVertex(edge))
            p2 = BRep_Tool.Pnt(topexp.LastVertex(edge))
            a = (float(p1.X()), float(p1.Y()), float(p1.Z()))
            b = (float(p2.X()), float(p2.Y()), float(p2.Z()))
            if first:
                pts.append(a)
                first = False
            pts.append(b)
            exp.Next()
        return pts, curved

    def _refuse_crossing_guides(self, node, guides, guide_names, station_ts=None):
        """Refuse a chord that vanishes or rotates more than 90°.

        A 90°+ chord rotation is the same inside-out winding as a
        crossing pair, so it uses that sentence.
        """
        a, b = guide_names[0], guide_names[1]
        ts = (station_ts if station_ts is not None
              else self._two_guide_station_ts(guides))
        n_mid = max(1, len(ts) - 2)
        for step, t in enumerate(ts[1:-1], start=1):
            p0 = self._sample_wire_at_t_mm(guides[0], t)
            p1 = self._sample_wire_at_t_mm(guides[1], t)
            if self._vec_len(self._vec_sub(p1, p0)) < 1e-9:
                raise FeatureBuildError(
                    f"'{node.name}': guides '{a}' and '{b}' meet at "
                    f"station {step} of {n_mid}, so the chord "
                    f"between them is zero."
                )
        first = None
        for i in range(101):
            t = i / 100.0
            p0 = self._sample_wire_at_t_mm(guides[0], t)
            chord = self._vec_sub(
                self._sample_wire_at_t_mm(guides[1], t), p0)
            length = self._vec_len(chord)
            if length < 1e-9:
                if 0 < i < 100:
                    raise FeatureBuildError(
                        f"'{node.name}': guides '{a}' and '{b}' "
                        f"cross between the sections, so the loft "
                        f"would turn inside out."
                    )
                continue
            hat = self._vec_scale(chord, 1.0 / length)
            if first is None:
                first = hat
            elif self._vec_dot(first, hat) < 0.0:
                raise FeatureBuildError(
                    f"'{node.name}': guides '{a}' and '{b}' "
                    f"cross between the sections, so the loft "
                    f"would turn inside out."
                )

    _LOFT_EMPTY_VOLUME_FRAC = 1e-6
    _STATION_AREA_FLOOR_MM2 = 1e-6

    @staticmethod
    def _station_xy_signed_area_mm2(pts):
        area = 0.0
        count = len(pts)
        for i in range(count):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % count]
            area += x0 * y1 - x1 * y0
        return 0.5 * area

    @staticmethod
    def _station_xy_crossing_edges(pts):
        """First non-adjacent crossing pair ``(i, j)``, or ``None``."""
        count = len(pts)
        if count < 4:
            return None

        def _orient(p, q, r):
            return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

        def _on_seg(p, q, r):
            return (
                min(p[0], r[0]) <= q[0] <= max(p[0], r[0])
                and min(p[1], r[1]) <= q[1] <= max(p[1], r[1])
            )

        def _cross(a, b, c, d):
            o1 = _orient(a, b, c)
            o2 = _orient(a, b, d)
            o3 = _orient(c, d, a)
            o4 = _orient(c, d, b)
            if ((o1 > 0) != (o2 > 0)) and ((o3 > 0) != (o4 > 0)):
                return True
            if o1 == 0.0 and _on_seg(a, c, b):
                return True
            if o2 == 0.0 and _on_seg(a, d, b):
                return True
            if o3 == 0.0 and _on_seg(c, a, d):
                return True
            if o4 == 0.0 and _on_seg(c, b, d):
                return True
            return False

        for i in range(count):
            a = pts[i]
            b = pts[(i + 1) % count]
            for j in range(i + 2, count):
                if i == 0 and j == count - 1:
                    continue
                if _cross(a, b, pts[j], pts[(j + 1) % count]):
                    return (i, j)
        return None

    def _refuse_crossing_station(self, node, k, pts, hub_sign, band_hi=None):
        """Caps, intermediates, and in-band samples: simple, same-sign, above floor.

        Floor ``_STATION_AREA_FLOOR_MM2`` is 1e-6 mm²: a 0.01 mm × 40 mm
        blade section is 0.4 mm² and Case A stays above 36 mm², so the
        floor only trips a collapsed line. A large opposite-sign area
        uses the winding clause (OCC N2), not the collapsed sentence.
        ``band_hi`` marks an OCC N1 in-band sample: the crossing
        sentence names the band, not a station.
        """
        area = self._station_xy_signed_area_mm2(pts)
        pair = self._station_xy_crossing_edges(pts)
        if pair is not None:
            i, j = pair
            if band_hi is None:
                where = (
                    f"station {k} of the two-guide loft crosses itself"
                )
            else:
                where = (
                    f"band {k}-{band_hi} of the two-guide loft "
                    f"crosses itself"
                )
            raise FeatureBuildError(
                f"'{node.name}': {where} (edges {i} and {j}); "
                f"a two-guide loft must not self-intersect "
                f"(issue #3332)."
            )
        collapsed = abs(area) < self._STATION_AREA_FLOOR_MM2
        flipped = hub_sign is not None and area * hub_sign <= 0.0
        if collapsed:
            raise FeatureBuildError(
                f"'{node.name}': station {k} of the two-guide loft "
                f"has collapsed area; a two-guide loft must not "
                f"self-intersect (issue #3332)."
            )
        if flipped:
            raise FeatureBuildError(
                f"'{node.name}': station {k} of the two-guide loft "
                f"reverses the hub's winding; a two-guide loft must "
                f"not self-intersect (issue #3332)."
            )
        return area

    @staticmethod
    def _polygon_newell_normal(pts):
        nx = ny = nz = 0.0
        count = len(pts)
        for i in range(count):
            a = pts[i]
            b = pts[(i + 1) % count]
            nx += (a[1] - b[1]) * (a[2] + b[2])
            ny += (a[2] - b[2]) * (a[0] + b[0])
            nz += (a[0] - b[0]) * (a[1] + b[1])
        return FeatureEvaluator._vec_unit((nx, ny, nz))

    @staticmethod
    def _pts_aabb(pts):
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        zs = [p[2] for p in pts]
        return (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs))

    @staticmethod
    def _aabb_overlap(a, b):
        return not (
            a[3] < b[0] or b[3] < a[0]
            or a[4] < b[1] or b[4] < a[1]
            or a[5] < b[2] or b[5] < a[2]
        )

    @staticmethod
    def _orient_xy(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    @staticmethod
    def _on_seg_xy(p, q, r):
        return (
            min(p[0], r[0]) <= q[0] <= max(p[0], r[0])
            and min(p[1], r[1]) <= q[1] <= max(p[1], r[1])
        )

    @classmethod
    def _segments_intersect_xy(cls, a, b, c, d):
        o1 = cls._orient_xy(a, b, c)
        o2 = cls._orient_xy(a, b, d)
        o3 = cls._orient_xy(c, d, a)
        o4 = cls._orient_xy(c, d, b)
        if ((o1 > 0) != (o2 > 0)) and ((o3 > 0) != (o4 > 0)):
            return True
        if o1 == 0.0 and cls._on_seg_xy(a, c, b):
            return True
        if o2 == 0.0 and cls._on_seg_xy(a, d, b):
            return True
        if o3 == 0.0 and cls._on_seg_xy(c, a, d):
            return True
        if o4 == 0.0 and cls._on_seg_xy(c, b, d):
            return True
        return False

    @classmethod
    def _point_in_polygon_xy(cls, pt, poly):
        """True if ``pt`` is inside or on the boundary of ``poly``."""
        count = len(poly)
        for i in range(count):
            a = poly[i]
            b = poly[(i + 1) % count]
            if cls._orient_xy(a, b, pt) == 0.0 and cls._on_seg_xy(a, pt, b):
                return True
        inside = False
        x, y = pt
        for i in range(count):
            x0, y0 = poly[i]
            x1, y1 = poly[(i + 1) % count]
            if (y0 > y) != (y1 > y):
                xing = (x1 - x0) * (y - y0) / (y1 - y0) + x0
                if x < xing:
                    inside = not inside
        return inside

    def _plane_basis_xy(self, origin, normal):
        x_hat = None
        if abs(normal[0]) < 0.9:
            x_hat = self._vec_unit(self._vec_cross(normal, (1.0, 0.0, 0.0)))
        if x_hat is None:
            x_hat = self._vec_unit(self._vec_cross(normal, (0.0, 1.0, 0.0)))
        if x_hat is None:
            x_hat = self._vec_unit(self._vec_cross(normal, (0.0, 0.0, 1.0)))
        if x_hat is None:
            return None
        y_hat = self._vec_unit(self._vec_cross(normal, x_hat))
        if y_hat is None:
            return None

        def _to_xy(point):
            delta = self._vec_sub(point, origin)
            return (self._vec_dot(delta, x_hat), self._vec_dot(delta, y_hat))

        return _to_xy

    def _polygon_plane_segments(self, pts, origin, normal):
        """Segments of planar ``pts`` that lie on the given plane."""
        eps = self._SKIN_FOLD_PLANE_EPS_MM
        dists = [
            self._vec_dot(self._vec_sub(pt, origin), normal) for pt in pts]
        if all(abs(d) <= eps for d in dists):
            return None  # coplanar: caller does 2-D overlap
        if all(d > eps for d in dists) or all(d < -eps for d in dists):
            return []
        hits = []
        count = len(pts)
        for i in range(count):
            d0 = dists[i]
            d1 = dists[(i + 1) % count]
            p0 = pts[i]
            p1 = pts[(i + 1) % count]
            on0 = abs(d0) <= eps
            on1 = abs(d1) <= eps
            if on0:
                hits.append(p0)
            if on0 or on1:
                continue
            if (d0 > 0.0) != (d1 > 0.0):
                t = d0 / (d0 - d1)
                hits.append(self._vec_add(
                    p0, self._vec_scale(self._vec_sub(p1, p0), t)))
        unique = []
        for hit in hits:
            if any(self._vec_len(self._vec_sub(hit, seen)) <= eps
                   for seen in unique):
                continue
            unique.append(hit)
        if len(unique) < 2:
            return []
        direction = self._vec_sub(unique[1], unique[0])
        if self._vec_len(direction) < eps:
            axis = self._vec_cross(normal, (1.0, 0.0, 0.0))
            if self._vec_len(axis) < 1e-12:
                axis = self._vec_cross(normal, (0.0, 1.0, 0.0))
            direction = axis
        keyed = sorted(
            unique,
            key=lambda p: self._vec_dot(self._vec_sub(p, unique[0]), direction))
        segments = []
        for i in range(0, len(keyed) - 1, 2):
            segments.append((keyed[i], keyed[i + 1]))
        if len(keyed) >= 2 and len(keyed) % 2 == 1:
            segments.append((keyed[-2], keyed[-1]))
        return segments

    def _segment_hits_polygon_in_plane(self, seg, poly, origin, normal):
        to_xy = self._plane_basis_xy(origin, normal)
        if to_xy is None:
            return False
        poly_xy = [to_xy(p) for p in poly]
        a = to_xy(seg[0])
        b = to_xy(seg[1])
        count = len(poly_xy)
        for i in range(count):
            if self._segments_intersect_xy(
                    a, b, poly_xy[i], poly_xy[(i + 1) % count]):
                return True
        return (
            self._point_in_polygon_xy(a, poly_xy)
            or self._point_in_polygon_xy(b, poly_xy)
        )

    def _polygons_overlap_in_plane(self, a_pts, b_pts, origin, normal):
        to_xy = self._plane_basis_xy(origin, normal)
        if to_xy is None:
            return False
        a_xy = [to_xy(p) for p in a_pts]
        b_xy = [to_xy(p) for p in b_pts]
        na, nb = len(a_xy), len(b_xy)
        for i in range(na):
            a0, a1 = a_xy[i], a_xy[(i + 1) % na]
            for j in range(nb):
                if self._segments_intersect_xy(
                        a0, a1, b_xy[j], b_xy[(j + 1) % nb]):
                    return True
        return any(self._point_in_polygon_xy(p, b_xy) for p in a_xy) or any(
            self._point_in_polygon_xy(p, a_xy) for p in b_xy)

    def _section_polygons_intersect(self, a_pts, b_pts):
        """True when planar built-station ``a`` intersects ``b``."""
        if len(a_pts) < 3 or len(b_pts) < 3:
            return False
        if not self._aabb_overlap(self._pts_aabb(a_pts), self._pts_aabb(b_pts)):
            return False
        n_a = self._polygon_newell_normal(a_pts)
        n_b = self._polygon_newell_normal(b_pts)
        if n_a is None or n_b is None:
            return False
        origin_a = a_pts[0]
        segs = self._polygon_plane_segments(b_pts, origin_a, n_a)
        if segs is None:
            return self._polygons_overlap_in_plane(
                a_pts, b_pts, origin_a, n_a)
        if any(self._segment_hits_polygon_in_plane(
                seg, a_pts, origin_a, n_a) for seg in segs):
            return True
        origin_b = b_pts[0]
        segs_rev = self._polygon_plane_segments(a_pts, origin_b, n_b)
        if segs_rev is None:
            return self._polygons_overlap_in_plane(
                a_pts, b_pts, origin_b, n_b)
        return any(self._segment_hits_polygon_in_plane(
            seg, b_pts, origin_b, n_b) for seg in segs_rev)

    def _refuse_folding_skin_bands(self, node, stations_3d):
        """Refuse overlapping built stations (section-overlap rule).

        Pairwise on the ThruSections stations only: intersect polygon
        j with the plane of polygon i and test the segment against i.
        Adjacent pairs catch bowtie bands at an off-centre knee (N3);
        non-adjacent pairs catch inner-side overlap. The 60 in-band
        samples are not in this pass (Lead 2 6069215683).
        """
        if not self._SKIN_FOLD_GUARD:
            return
        for i in range(len(stations_3d)):
            for j in range(i + 1, len(stations_3d)):
                if self._section_polygons_intersect(
                        stations_3d[i], stations_3d[j]):
                    raise FeatureBuildError(
                        f"'{node.name}': band {i}-{j} of the "
                        f"two-guide loft folds between stations; a "
                        f"two-guide loft must not self-intersect "
                        f"(issue #3332)."
                    )

    @staticmethod
    def _skin_self_crossing_message(name, k1, k2):
        return (
            f"'{name}': the two-guide loft skin crosses itself "
            f"between stations {k1} and {k2}; a two-guide loft must "
            f"not self-intersect (issue #3332).")

    def _refuse_skin_self_crossing(self, node, stations_3d):
        if not self._SKIN_CROSS_GUARD:
            return
        from kenforma.export._loft_skin import first_ruled_skin_crossing
        hit = first_ruled_skin_crossing(stations_3d)
        if hit is None:
            return
        raise FeatureBuildError(
            self._skin_self_crossing_message(node.name, *hit))

    def _multi_guide_postcheck(
            self, node, shape, guides, guide_names, station_ts=None):
        """Rails on the skin, plus a real solid (not a folded sliver).

        ``BRepAlgoAPI_Check`` is not used here: constructor +
        ``Perform()`` made blade ``evaluate()`` 26.6× slower on this
        VM (#3337). Station self-crossing, in-band (u, v) samples,
        and the Case B pairwise station-overlap check run before ThruSections.
        ``BRepCheck_Analyzer`` here is a named postcheck backstop;
        ``_require_loft_result_valid`` still runs its own Analyzer
        at ``_apply_feature``. Volume below
        ``_LOFT_EMPTY_VOLUME_FRAC`` (1e-6) of the AABB is the
        near-empty fold that ``volume <= 0`` used to miss.
        """
        if shape is None or shape.IsNull():
            raise FeatureBuildError(
                f"'{node.name}': loft guide produced non-positive volume "
                f"(0 mm^3)."
            )
        if not self._shape_is_valid(shape):
            raise FeatureBuildError(
                f"'{node.name}': the two-guide loft postcheck reports "
                f"an invalid solid (BRepCheck_Analyzer)."
            )
        volume = self._solid_volume_mm3(shape)
        if volume <= 0.0:
            raise FeatureBuildError(
                f"'{node.name}': loft guide produced non-positive volume "
                f"({self._fmt_measured(volume, 0.0)} mm^3)."
            )
        corners = self._bbox_corners_mm(shape)
        if corners is not None:
            x0, y0, z0, x1, y1, z1 = corners
            bbox_vol = max(0.0, (x1 - x0) * (y1 - y0) * (z1 - z0))
            if bbox_vol > 0.0 and volume < (
                    self._LOFT_EMPTY_VOLUME_FRAC * bbox_vol):
                raise FeatureBuildError(
                    f"'{node.name}': loft guide produced near-zero "
                    f"volume ({self._fmt_measured(volume, 0.0)} mm^3) "
                    f"relative to its bounding box."
                )
        limit = self._LOFT_MULTI_GUIDE_LIMIT_MM
        skin = self._loft_solid_skin(shape)
        rail = _loft_guides.skin_edge_compound(skin)
        ts = (station_ts if station_ts is not None
              else self._two_guide_station_ts(guides))
        for guide, guide_name in zip(guides, guide_names):
            farthest = 0.0
            verts, _curved = self._wire_polyline_mm(guide)
            samples = list(verts)
            for t in ts:
                samples.append(self._sample_wire_at_t_mm(guide, t))
            for t0, t1 in zip(ts, ts[1:]):
                samples.append(self._sample_wire_at_t_mm(guide, 0.5 * (t0 + t1)))
            for i in range(101):
                samples.append(self._sample_wire_at_t_mm(guide, i / 100.0))
            for point in samples:
                farthest = max(farthest, self._point_to_shape_mm(point, rail))
            if self._gap_exceeds_limit(farthest, limit):
                raise FeatureBuildError(
                    _loft_guides.rail_off_solid_message(
                        node.name, guide_name,
                        self._fmt_measured(farthest, limit),
                        self._LOFT_MAX_STATIONS if getattr(
                            self, '_loft_stations_truncated', False)
                        else None))

    def _guided_loft_solid(
        self, node, params, sections, extracted, wires, guide, guide_name,
    ):
        from OCC.Core.BRepFill import BRepFill_ContactOnBorder

        kinds = [
            self._loft_section_kind(item, sk)
            for (sk, _plane), item in zip(sections, extracted)
        ]
        all_circles = all(kind == 'circle' for kind in kinds)
        all_polygons = all(kind == 'polygon' for kind in kinds)
        mixed_spline_polygon = (
            all(kind == 'polygon' or kind == 'spline' for kind in kinds)
            and any(kind == 'spline' for kind in kinds)
            and any(kind == 'polygon' for kind in kinds)
        )
        if all_circles:
            centres = []
            for (sk, plane_obj), item in zip(sections, extracted):
                centre = self._circle_centre_mm(item, sk, plane_obj)
                if centre is None:
                    raise FeatureBuildError(
                        f"'{node.name}': loft guide circle path needs a "
                        f"circle centre on '{sk.name}'."
                    )
                centres.append(centre)
            spine = self._polyline_through_centres(centres)
            try:
                shape = step_attr('_make_pipe_shell', _make_pipe_shell)(
                    spine,
                    wires,
                    frame=guide,
                    contact_mode=BRepFill_ContactOnBorder,
                    curvilinear_equivalence=True,
                    with_contact=False,
                    with_correction=False,
                )
            except FeatureBuildError:
                raise
            except Exception as exc:
                self._loft_maker_not_done(node, params, exc)
            self._loft_guide_postcheck(
                node, shape, sections, extracted, wires, guide, polygon=False)
            return shape
        if all_polygons or mixed_spline_polygon:
            try:
                shape = step_attr('_make_pipe_shell', _make_pipe_shell)(
                    guide,
                    wires,
                    frame=False,
                    contact_mode=None,
                    curvilinear_equivalence=None,
                    with_contact=False,
                    with_correction=False,
                )
            except FeatureBuildError:
                raise
            except Exception as exc:
                self._loft_maker_not_done(node, params, exc)
            self._loft_guide_postcheck(
                node, shape, sections, extracted, wires, guide, polygon=True)
            return shape
        kind = next(
            (k for k in kinds if k not in ('circle', 'polygon')),
            'mixed',
        )
        raise FeatureBuildError(
            f"'{node.name}': loft guide cannot follow {kind} sections."
        )

    def _apply_loft_connectors(
        self, node, params, sections, extracted, rewritten, wires, *,
        mixed_spline_polygon,
    ):
        """Rotate / split section starts so connector points pair up."""
        connectors = list(params.get('connectors') or [])
        if not connectors:
            return rewritten, wires
        nsec = len(sections)
        seams = []
        extras = [[] for _ in range(nsec)]
        for index, conn in enumerate(connectors):
            if not isinstance(conn, (list, tuple)) or len(conn) != nsec:
                raise FeatureBuildError(
                    f"loft connector needs one point per profile "
                    f"({0 if not isinstance(conn, (list, tuple)) else len(conn)}"
                    f" given, {nsec} profiles)."
                )
            for i in range(nsec):
                xy = (float(conn[i][0]), float(conn[i][1]))
                if index == 0:
                    seams.append(xy)
                else:
                    extras[i].append(xy)
        prepared = []
        for i, ((sk, plane_obj), rewrite, item) in enumerate(
                zip(sections, rewritten, extracted)):
            if rewrite is not None:
                kind, nodes_2d = rewrite
                nodes = self._nodes_with_connector_seams(
                    list(nodes_2d), seams[i], extras[i])
                prepared.append(('nodes', kind, nodes, sk, plane_obj))
            elif item is not None and item[0] == 'analytic':
                wire = self._analytic_wire_with_seam(
                    item[1], sk, plane_obj, seams[i])
                prepared.append(('wire', wire))
            else:
                nodes = self._section_nodes_2d(sk)
                if nodes:
                    nodes = self._nodes_with_connector_seams(
                        nodes, seams[i], extras[i])
                    prepared.append(('nodes', 'polygon', nodes, sk, plane_obj))
                else:
                    wire = self._circle_wire_from_sketch_seam(
                        sk, plane_obj, seams[i])
                    prepared.append(('wire', wire if wire is not None else wires[i]))
        node_items = [
            (i, item) for i, item in enumerate(prepared) if item[0] == 'nodes'
        ]
        if node_items:
            target = max(len(item[2]) for _i, item in node_items)
            for i, item in node_items:
                _tag, kind, nodes, sk, plane_obj = item
                if len(nodes) < target:
                    nodes = self._insert_nodes_to_count(nodes, target)
                prepared[i] = ('nodes', kind, nodes, sk, plane_obj)
        new_rewritten = []
        new_wires = []
        for item in prepared:
            if item[0] == 'nodes':
                _tag, kind, nodes, sk, plane_obj = item
                new_rewritten.append((kind, nodes))
                new_wires.append(self._wire_from_corresponded(
                    sk, plane_obj, node, (kind, nodes),
                    piecewise_spline=mixed_spline_polygon,
                ))
            else:
                new_rewritten.append(None)
                new_wires.append(item[1])
        return new_rewritten, new_wires

    @staticmethod
    def _nodes_with_connector_seams(nodes, seam, extras):
        nodes = [(float(x), float(y)) for x, y in nodes]
        for extra in extras:
            nodes = FeatureEvaluator._insert_xy_on_polyline(nodes, extra)
        nodes = FeatureEvaluator._insert_xy_on_polyline(nodes, seam)
        k = FeatureEvaluator._nearest_vertex_index(nodes, seam)
        return nodes[k:] + nodes[:k]

    @staticmethod
    def _insert_xy_on_polyline(nodes, xy, tol=1e-6):
        if FeatureEvaluator._nearest_vertex_dist(nodes, xy) <= tol:
            return nodes
        n = len(nodes)
        if n < 2:
            return list(nodes) + [tuple(xy)]
        best_i, best_d = 0, float('inf')
        for i in range(n):
            d = FeatureEvaluator._xy_seg_dist_2d(
                xy, nodes[i], nodes[(i + 1) % n])
            if d < best_d:
                best_i, best_d = i, d
        return nodes[:best_i + 1] + [tuple(xy)] + nodes[best_i + 1:]

    @staticmethod
    def _insert_nodes_to_count(nodes, target):
        import math

        nodes = [(float(x), float(y)) for x, y in nodes]
        while len(nodes) < target:
            n = len(nodes)
            best_i, best_len = 0, -1.0
            for i in range(n):
                a, b = nodes[i], nodes[(i + 1) % n]
                length = math.hypot(b[0] - a[0], b[1] - a[1])
                if length > best_len:
                    best_i, best_len = i, length
            nxt = nodes[(best_i + 1) % n]
            mid = (
                (nodes[best_i][0] + nxt[0]) * 0.5,
                (nodes[best_i][1] + nxt[1]) * 0.5,
            )
            nodes = nodes[:best_i + 1] + [mid] + nodes[best_i + 1:]
        return nodes

    @staticmethod
    def _nearest_vertex_index(nodes, xy):
        import math

        best_i, best_d = 0, float('inf')
        for i, (x, y) in enumerate(nodes):
            d = math.hypot(x - xy[0], y - xy[1])
            if d < best_d:
                best_i, best_d = i, d
        return best_i

    @staticmethod
    def _nearest_vertex_dist(nodes, xy):
        import math

        if not nodes:
            return float('inf')
        return min(math.hypot(x - xy[0], y - xy[1]) for x, y in nodes)

    @staticmethod
    def _xy_seg_dist_2d(pt, a, b):
        import math

        ax, ay = a
        bx, by = b
        px, py = pt
        vx, vy = bx - ax, by - ay
        span = vx * vx + vy * vy
        if span <= 0.0:
            return math.hypot(px - ax, py - ay)
        t = ((px - ax) * vx + (py - ay) * vy) / span
        t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
        return math.hypot(px - (ax + t * vx), py - (ay + t * vy))

    def _section_nodes_2d(self, sk):
        from kenforma.sketch._spline_loop import construction_entity_ids

        skip = construction_entity_ids(sk)
        polylines = [
            poly for poly in (getattr(sk, '_polylines', None) or {}).values()
            if id(poly) not in skip
        ]
        if len(polylines) == 1:
            raw = list(polylines[0]._points_si or ())
            return [(float(x), float(y)) for x, y in raw]
        return []

    def _analytic_wire_with_seam(self, profile, sk, plane_obj, seam_xy):
        from kenforma.sketch.profile_correspondence import CircleProfile

        if isinstance(profile, CircleProfile):
            return self._circle_wire_seam_mm(
                profile.centre, profile.normal, profile.radius,
                self._project_to_3d(plane_obj, seam_xy[0], seam_xy[1]),
            )
        return self._circle_wire_from_sketch_seam(sk, plane_obj, seam_xy)

    def _circle_wire_from_sketch_seam(self, sk, plane_obj, seam_xy):
        circles = list(getattr(sk, '_circles', {}).values())
        if len(circles) != 1:
            return None
        circle = circles[0]
        centre = self._project_to_3d(
            plane_obj,
            float(circle._center._x_si),
            float(circle._center._y_si),
        )
        radius_mm = float(circle._radius_si) * 1000.0
        seam = self._project_to_3d(plane_obj, seam_xy[0], seam_xy[1])
        return self._circle_wire_seam_mm(
            centre, self._plane_normal(plane_obj), radius_mm, seam)

    @staticmethod
    def _circle_wire_seam_mm(centre, normal, radius_mm, seam_mm):
        import math

        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire,
        )
        from OCC.Core.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

        dx = seam_mm[0] - centre[0]
        dy = seam_mm[1] - centre[1]
        dz = seam_mm[2] - centre[2]
        if math.hypot(dx, dy, dz) <= 1e-12:
            dx, dy, dz = 1.0, 0.0, 0.0
        ax2 = gp_Ax2(
            gp_Pnt(float(centre[0]), float(centre[1]), float(centre[2])),
            gp_Dir(float(normal[0]), float(normal[1]), float(normal[2])),
            gp_Dir(dx, dy, dz),
        )
        edge = BRepBuilderAPI_MakeEdge(gp_Circ(ax2, float(radius_mm)))
        if not edge.IsDone():
            raise FeatureBuildError(
                'BRepBuilderAPI_MakeEdge failed for a connector seam'
            )
        wire = BRepBuilderAPI_MakeWire(edge.Edge())
        if not wire.IsDone():
            raise FeatureBuildError(
                'BRepBuilderAPI_MakeWire failed for a connector seam'
            )
        return wire.Wire()

    def _loft_centerline_solid(self, node, params, wires, centerline_name):
        """MakePipeShell along ``centerline`` with every section added."""
        from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell

        if not isinstance(centerline_name, str):
            raise FeatureBuildError(
                f"'{node.name}': centerline {centerline_name!r} is "
                f"not a sketch name."
            )
        sk, plane_obj = self._sketches_by_name.get(
            centerline_name, (None, None))
        if sk is None:
            raise FeatureBuildError(
                f"'{node.name}': centerline {centerline_name!r} is "
                f"not a sketch in this part, so there is no curve "
                f"to loft along."
            )
        spine = self._open_wire(sk, plane_obj, node, role='centerline')
        maker = BRepOffsetAPI_MakePipeShell(spine)
        for wire in wires:
            maker.Add(wire, False, True)
        try:
            maker.Build()
            if not maker.IsDone():
                raise RuntimeError(
                    'BRepOffsetAPI_MakePipeShell was not done')
            if hasattr(maker, 'MakeSolid'):
                made = maker.MakeSolid()
                if made is False:
                    raise RuntimeError(
                        'BRepOffsetAPI_MakePipeShell MakeSolid failed')
            shape = maker.Shape()
        except FeatureBuildError:
            raise
        except Exception as exc:
            self._loft_maker_not_done(node, params, exc)
        if shape is None or shape.IsNull():
            raise FeatureBuildError(
                f"'{node.name}': loft through {len(wires)} sections "
                f"produced no solid."
            )
        return shape

    def _loft(self, node, params):
        """Solid through two or more closed section wires.

        Unguided lofts use ``BRepOffsetAPI_ThruSections``. One guide
        uses ``_make_pipe_shell``: ``ContactOnBorder`` for all-circle
        sections, CorrectedFrenet for polygons and mixed
        spline/polygon. Exactly two guides resample the blend along
        the rails and loft those stations with ruled ThruSections
        (this wrap has no AddGuide; a smooth ThruSections is one
        global approximation and cannot hold a C0 rail knee). The
        two-guide solid is ruled and C0 spanwise (about 200 lateral
        faces on the on-station test blade). Closed single-spline
        sections stay refused. Every result is gated once by
        ``_require_loft_result_valid`` at ``_apply_feature``. A maker
        that does not finish raises rather than exporting a fake
        solid.
        """
        names = list(params.get('sketches') or [])
        if any(self._wrapped_feature(name) is not None for name in names):
            from kenforma.geometry.wrap_sketch import WrapLoftError
            self._backstop_wrapped_loft(node, params, WrapLoftError)
            return self._loft_wrapped(node, params, WrapLoftError)

        from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_ThruSections
        if len(names) < 2:
            raise FeatureBuildError(
                f"'{node.name}': a loft needs at least two sections, "
                f"got {len(names)}. Remove '{node.name}', or add "
                f"another profile, until there is something to loft "
                f"through."
            )

        from kenforma.sketch.profile_correspondence import CorrespondenceError

        sections = []
        extracted = []
        for sketch_name in names:
            sk, plane_obj = self._sketches_by_name.get(
                sketch_name, (None, None))
            if sk is None:
                raise FeatureBuildError(
                    f"'{node.name}': section {sketch_name!r} is not a "
                    f"sketch in this part, so there is no profile to "
                    f"loft through."
                )
            sections.append((sk, plane_obj))
            extracted.append(self._loft_section_nodes(sk, plane_obj))
        try:
            rewritten = self._correspond_loft_sections(extracted)
        except CorrespondenceError as exc:
            raise FeatureBuildError(
                self._loft_correspondence_sentence(node, names, str(exc))
            ) from exc

        # #2887: mixed spline/polygon is built on both the guided and
        # unguided paths via the piecewise wire. Spline-only lofts
        # whose sections have unequal node counts stay refused here,
        # before ``if guides:``, with the pinned sentence.
        mixed_spline_polygon = False
        corresponded = [item for item in rewritten if item is not None]
        if corresponded:
            kinds = [item[0] for item in corresponded]
            counts = [
                len(item[1]) for item in corresponded
                if item[0] in ('spline', 'polygon')
            ]
            mixed_spline_polygon = (
                any(kind == 'spline' for kind in kinds)
                and any(kind == 'polygon' for kind in kinds)
            )
            spline_only = (
                any(kind == 'spline' for kind in kinds)
                and not any(kind == 'polygon' for kind in kinds)
            )
            if spline_only and len(set(counts)) > 1:
                raise FeatureBuildError(
                    f"'{node.name}': spline lofts with unequal node "
                    f"counts need T4 vertex correspondence."
                )

        wires = []
        for (sk, plane_obj), rewrite in zip(sections, rewritten):
            if rewrite is not None:
                wires.append(self._wire_from_corresponded(
                    sk, plane_obj, node, rewrite,
                    piecewise_spline=mixed_spline_polygon,
                ))
            else:
                wires.append(self._loft_wire(sk, plane_obj, node))

        from kenforma.part import Part as _Part

        guide_names = _Part._flatten_loft_guides(params.get('guides'))
        guides = []
        for sketch_name in guide_names:
            if not isinstance(sketch_name, str):
                raise FeatureBuildError(
                    f"'{node.name}': guide {sketch_name!r} is not a "
                    f"sketch name."
                )
            sk, plane_obj = self._sketches_by_name.get(
                sketch_name, (None, None))
            if sk is None:
                raise FeatureBuildError(
                    f"'{node.name}': guide {sketch_name!r} is not a "
                    f"sketch in this part, so there is no curve to "
                    f"loft along."
                )
            guides.append(self._open_wire(
                sk, plane_obj, node, role='guide'))

        connectors = params.get('connectors')
        centerline_name = params.get('centerline')
        if connectors and guide_names:
            raise FeatureBuildError(
                f"loft {node.name}: connectors and guides together "
                f"are not supported yet."
            )
        if centerline_name and guide_names:
            raise FeatureBuildError(
                f"loft {node.name}: centerline and guides together "
                f"are not supported yet."
            )
        if connectors:
            rewritten, wires = self._apply_loft_connectors(
                node, params, sections, extracted, rewritten, wires,
                mixed_spline_polygon=mixed_spline_polygon,
            )
        if centerline_name:
            return self._loft_centerline_solid(
                node, params, wires, centerline_name)

        if guides:
            if len(guides) >= 2:
                try:
                    shape = self._retry_multi_guide_on_rail_gap(
                        lambda: self._multi_guide_loft_solid(
                            node, params, sections, extracted, rewritten,
                            wires, guides, guide_names,
                        ))
                except FeatureBuildError:
                    raise
                except Exception as exc:
                    self._loft_maker_not_done(node, params, exc)
                if shape is None or shape.IsNull():
                    raise FeatureBuildError(
                        f"'{node.name}': loft through {len(wires)} "
                        f"sections produced no solid."
                    )
                return shape
            pipe_ok = self._make_pipe_shell_available()
            add_guide = self._thru_sections_guide_callable(
                BRepOffsetAPI_ThruSections)
            if not pipe_ok and add_guide is None:
                import OCC
                raise FeatureBuildError(
                    f"'{node.name}': this OpenCASCADE wrap "
                    f"(pythonocc {OCC.VERSION}) has no "
                    f"BRepOffsetAPI_MakePipeShell and no AddGuide, "
                    f"so a loft with guides cannot be built."
                )
            try:
                self._loft_guide_precheck(
                    node, sections, extracted, wires, guides[0],
                    guide_names[0])
                if pipe_ok:
                    shape = self._guided_loft_solid(
                        node, params, sections, extracted, wires,
                        guides[0], guide_names[0],
                    )
                else:
                    maker = BRepOffsetAPI_ThruSections(True, False)
                    maker.CheckCompatibility(
                        self._loft_needs_compatibility(extracted))
                    for wire in wires:
                        maker.AddWire(wire)
                    self._thru_sections_attach_guides(maker, guides, node)
                    maker.Build()
                    if not maker.IsDone():
                        raise RuntimeError(
                            'BRepOffsetAPI_ThruSections was not done')
                    shape = maker.Shape()
                    self._loft_guide_postcheck(
                        node, shape, sections, extracted, wires,
                        guides[0], polygon=False)
            except FeatureBuildError:
                raise
            except Exception as exc:
                self._loft_maker_not_done(node, params, exc)
            if shape is None or shape.IsNull():
                raise FeatureBuildError(
                    f"'{node.name}': loft through {len(wires)} sections "
                    f"produced no solid."
                )
            return shape

        ruled = len(wires) == 2 and not params.get('smooth')
        optioned = bool(
            params.get('smooth')
            or params.get('continuity')
            or params.get('max_degree')
            or params.get('parametrisation')
        )
        # ThruSections of two polygons emits degree-1 BSpline sides
        # even when the generators are straight and coplanar (7.9 and
        # 8.0.1), so ``Duct.side_N`` never classifies as a plane.
        # A sewn solid of the two caps and one planar quad per edge
        # is the same ruled loft and binds. Only all-line sections
        # whose sewn result is a closed valid solid take this path.
        if ruled and not optioned:
            planar = _planar_ruled_polygon(wires)
            if planar is not None:
                return planar
        compat = self._loft_needs_compatibility(extracted)
        try:
            shape = self._thru_sections_solid(wires, ruled, params, compat)
            shape = self._finish_unguided_loft(
                node, shape, wires, ruled, params, compat)
        except FeatureBuildError:
            raise
        except Exception as exc:
            if optioned or params.get('smooth'):
                self._loft_maker_not_done(node, params, exc)
            raise FeatureBuildError(
                f"'{node.name}': loft through {len(wires)} sections "
                f"failed ({type(exc).__name__}: {exc}). The sections "
                f"may not be closed, or their vertices may not "
                "correspond. This refuses rather than exporting a "
                "part without the loft its author asked for."
            ) from exc

        if shape is None or shape.IsNull():
            raise FeatureBuildError(
                f"'{node.name}': loft through {len(wires)} sections "
                f"produced no solid."
            )
        return shape

    def _shell(self, node, params, current_solid):
        """Hollow the current solid with an inward offset.

        ``BRepOffset_MakeOffset.MakeThickSolid`` takes the opening-face
        list from ``params['openings']`` and per-face walls from
        ``params['face_thickness']``. An empty opening list offsets
        every face; on a closed solid that offset is the inner body,
        not a hollow one, so the cavity is the original minus that
        inner. A non-empty list removes those faces and the maker's
        own shape is the open hollow solid — the extra cut would
        close it again. A missing solid, a non-positive thickness,
        an unknown opening, a mixed G1-tangent chain, a wall past a
        convex radius, or an offset that does not fit inside the
        body raises rather than exporting a part without the shell
        its author asked for. Import-only shell is dispatched above
        via ``_shell_imported_bodies``.
        """
        return self._hollow_solid(node, params, current_solid)

    def _hollow_solid(self, node, params, solid):
        """Run ``BRepOffset_MakeOffset.MakeThickSolid`` on one solid.

        Arguments match today's ``MakeThickSolidByJoin`` on a uniform
        shell (Skin, Intersection=False, SelfInter=False, GeomAbs_Arc,
        RemoveIntEdges=False, Tol 1e-3 mm). Per-face walls use
        ``SetOffsetOnFace``. The closed path still promotes a
        ``TopoDS_Shell`` through ``_solid_from_closed_shell`` and wraps
        the cut in ``FeatureBuildError``.
        """
        from kenforma.geometry.rounding_select import (
            shell_face_thickness, shell_opening_ids,
        )
        from OCC.Core.BRepOffset import BRepOffset_MakeOffset, BRepOffset_Skin
        from OCC.Core.GeomAbs import GeomAbs_Arc

        if solid is None or solid.IsNull():
            raise FeatureBuildError(
                f"'{node.name}': a shell needs a solid to hollow, "
                f"and this part has none yet. Add a body first, or "
                f"remove '{node.name}'."
            )

        import math

        try:
            thickness_si = float(params.get('thickness_si'))
        except (TypeError, ValueError):
            thickness_si = 0.0
        if not math.isfinite(thickness_si) or thickness_si <= 0.0:
            raise FeatureBuildError(
                f"'{node.name}': shell thickness must be positive, "
                f"got {params.get('thickness_si')!r}."
            )
        thickness_mm = thickness_si * 1000.0
        override_si = shell_face_thickness(params)
        override_mm = {}
        for ident, value in override_si.items():
            try:
                value_si = float(value)
            except (TypeError, ValueError):
                value_si = float('nan')
            if not math.isfinite(value_si) or value_si <= 0.0:
                raise FeatureBuildError(
                    f"'{node.name}': face_thickness={ident!r} needs a "
                    f"positive finite wall, got {value!r}."
                )
            override_mm[ident] = value_si * 1000.0

        opening_ids = shell_opening_ids(params)
        opening_faces = []
        for ident in opening_ids:
            named = self._shell_opening_face(node, ident)
            for occ_face in self._matched_faces_on(
                    solid, named, node, 'shell'):
                opening_faces.append(occ_face)

        override_faces = {}
        for ident, value_mm in override_mm.items():
            named = self._shell_override_face(node, ident)
            matched = self._matched_faces_on(solid, named, node, 'shell')
            if not matched:
                raise FeatureBuildError(
                    f"'{node.name}' asks for a wall on {ident!r}, "
                    f"which is not an active face on this part."
                )
            for occ_face in matched:
                override_faces[occ_face] = (ident, value_mm)

        vol_before = self._solid_volume(solid)
        face_ids = {}
        if override_faces:
            face_ids = self._shell_face_identifiers(solid, node)
            self._refuse_mixed_shell_tangent_chain(
                node, solid, opening_faces, override_faces, face_ids,
                thickness_mm)
            self._refuse_mixed_shell_concave_blend(
                node, solid, opening_faces, override_faces, face_ids,
                thickness_mm)
        # Curvature first, then thicker-than-solid — the viewport
        # compiler's order. A filleted cube that also fails clearance
        # must raise the same sentence on both paths (#3126).
        self._refuse_if_shell_past_convex_radius(
            node, solid, opening_faces, thickness_mm, override_faces,
            face_ids)
        self._refuse_if_shell_thicker_than_solid(
            node, solid, opening_faces, thickness_mm, vol_before,
            override_faces=override_faces)

        try:
            maker = BRepOffset_MakeOffset()
            maker.Initialize(
                solid, -thickness_mm, 1.0e-3, BRepOffset_Skin,
                False, False, GeomAbs_Arc, False, False)
            for occ_face in opening_faces:
                maker.AddFace(occ_face)
            for occ_face, (_ident, value_mm) in override_faces.items():
                maker.SetOffsetOnFace(occ_face, -value_mm)
            maker.MakeThickSolid()
            if not maker.IsDone():
                raise RuntimeError(
                    'BRepOffset_MakeOffset.MakeThickSolid was not done')
            shape = maker.Shape()
        except FeatureBuildError:
            raise
        except Exception as exc:
            raise FeatureBuildError(
                f"'{node.name}': inward offset of {thickness_mm:.4f} mm "
                f"failed ({type(exc).__name__}: {exc}). The wall may "
                f"be thicker than the solid, or an opening face may "
                f"not sit on the solid as it stands. This refuses "
                f"rather than exporting a part without the shell its "
                f"author asked for."
            ) from exc

        if shape is None or shape.IsNull():
            raise FeatureBuildError(
                f"'{node.name}': inward offset of {thickness_mm:.4f} mm "
                f"produced no solid."
            )

        if opening_ids:
            self._refuse_if_shell_did_not_hollow(
                node, solid, shape, thickness_mm, vol_before)
            self._refuse_if_shell_count_wrong(node, shape, openings=True)
            return shape

        # MakeThickSolid of a closed filleted box returns the
        # inward offset as a TopoDS_Shell. BRepAlgoAPI_Cut refuses a
        # shell tool, so a closed shell becomes a solid first. An
        # open shell is refused here and is never wrapped.
        # The cut itself raises a bare RuntimeError when it is not
        # done. That sits outside the offset handler above, and
        # evaluate() would warn and keep the unhollowed solid.
        # Name it as a build error instead.
        shape = self._solid_from_closed_shell(node, shape)
        try:
            hollow = self._cut(solid, shape)
        except FeatureBuildError:
            raise
        except Exception as exc:
            raise FeatureBuildError(
                f"'{node.name}': cutting the inward offset out of the "
                f"solid failed ({type(exc).__name__}: {exc}). This "
                f"refuses rather than exporting a part without the "
                f"shell its author asked for."
            ) from exc
        if hollow is None or hollow.IsNull():
            raise FeatureBuildError(
                f"'{node.name}': cutting the inward offset out of the "
                f"solid produced no hollow body."
            )
        self._refuse_if_shell_did_not_hollow(
            node, solid, hollow, thickness_mm, vol_before)
        self._refuse_if_shell_count_wrong(node, hollow, openings=False)
        return hollow

    def _solid_from_closed_shell(self, node, shape):
        """Promote a closed offset shell to a solid. Leave a solid alone.

        ``ShapeFix_Solid.SolidFromShell`` runs only after
        ``BRepCheck_Shell.Closed`` reports the shell closed and no
        non-degenerated edge is free. A zero-length edge
        (``BRep_Tool.Degenerated``) is not an opening: a box with all
        twelve edges filleted leaves those on the inward offset and
        is still closed. An open shell raises ``FeatureBuildError``
        naming which check failed. The solid must then pass
        ``BRepCheck_Analyzer``, carry a shell ``Orientation`` of
        ``BRepCheck_NoError``, and have positive GProp volume.
        """
        from OCC.Core.BRepCheck import (
            BRepCheck_Analyzer,
            BRepCheck_NoError,
            BRepCheck_Shell,
        )
        from OCC.Core.ShapeFix import ShapeFix_Solid
        from OCC.Core.TopAbs import TopAbs_SHELL, TopAbs_SOLID
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods

        if shape is None or shape.IsNull():
            return shape
        if shape.ShapeType() != TopAbs_SHELL:
            return shape

        shell = topods.Shell(shape)
        closed = int(BRepCheck_Shell(shell).Closed(False))
        free_edges = self._free_edge_count(shell)
        closed_ok = closed == int(BRepCheck_NoError)
        if not closed_ok or free_edges:
            reasons = []
            if not closed_ok:
                reasons.append(
                    f"BRepCheck_Shell.Closed status {closed} "
                    f"(a closed shell reports {int(BRepCheck_NoError)})"
                )
            if free_edges:
                noun = 'edge' if free_edges == 1 else 'edges'
                reasons.append(
                    f"{free_edges} free {noun} "
                    f"(each meets fewer than two faces)"
                )
            detail = '; '.join(reasons)
            raise FeatureBuildError(
                f"'{node.name}': inward offset is an open shell "
                f"({detail}). An open shell is not wrapped into a solid."
            )

        try:
            fixer = ShapeFix_Solid()
            fixer.SetCreateOpenSolidMode(False)
            solid = fixer.SolidFromShell(shell)
        except FeatureBuildError:
            raise
        except Exception as exc:
            raise FeatureBuildError(
                f"'{node.name}': inward offset is a closed shell, but "
                f"ShapeFix_Solid.SolidFromShell failed "
                f"({type(exc).__name__}: {exc})."
            ) from exc
        if solid is None or solid.IsNull() or solid.ShapeType() != TopAbs_SOLID:
            raise FeatureBuildError(
                f"'{node.name}': inward offset is a closed shell, but "
                f"ShapeFix_Solid.SolidFromShell produced no solid."
            )

        volume = self._solid_volume(solid)
        if volume < 0.0:
            solid.Reverse()
            volume = self._solid_volume(solid)

        if not BRepCheck_Analyzer(solid).IsValid():
            raise FeatureBuildError(
                f"'{node.name}': ShapeFix_Solid.SolidFromShell produced "
                f"a solid that BRepCheck_Analyzer reports invalid."
            )
        walk = TopExp_Explorer(solid, TopAbs_SHELL)
        if not walk.More():
            raise FeatureBuildError(
                f"'{node.name}': ShapeFix_Solid.SolidFromShell produced "
                f"a solid with no shell to orient."
            )
        oriented = BRepCheck_Shell(topods.Shell(walk.Current())).Orientation(False)
        if int(oriented) != int(BRepCheck_NoError):
            raise FeatureBuildError(
                f"'{node.name}': ShapeFix_Solid.SolidFromShell produced "
                f"a solid whose shell is not correctly oriented "
                f"(BRepCheck_Shell orientation status {int(oriented)})."
            )
        if volume <= 0.0:
            raise FeatureBuildError(
                f"'{node.name}': ShapeFix_Solid.SolidFromShell produced "
                f"a solid whose volume is {volume:.4f} mm³, which is "
                f"not positive."
            )
        return solid

    @staticmethod
    def _free_edge_count(shell) -> int:
        """Non-degenerated edges that meet fewer than two faces.

        ``BRep_Tool.Degenerated`` marks a zero-length edge. Counting
        those as free made a closed all-edges fillet look open
        (``BRepCheck_Shell.Closed`` was already ``NoError``).
        """
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
        from OCC.Core.TopExp import topexp
        from OCC.Core.TopoDS import topods
        from OCC.Core.TopTools import TopTools_IndexedDataMapOfShapeListOfShape

        ancestors = TopTools_IndexedDataMapOfShapeListOfShape()
        topexp.MapShapesAndAncestors(
            shell, TopAbs_EDGE, TopAbs_FACE, ancestors)
        free = 0
        for index in range(1, ancestors.Size() + 1):
            edge = topods.Edge(ancestors.FindKey(index))
            if BRep_Tool.Degenerated(edge):
                continue
            if ancestors.FindFromIndex(index).Size() < 2:
                free += 1
        return free

    def _shell_override_face(self, node, selector):
        """The NamedFace a per-face wall names, or a build error.

        An override must be active at build. A face an upstream edit
        removed is not silently given the default.
        """
        try:
            return self._part.named_face(selector)
        except Exception as exc:
            raise FeatureBuildError(
                f"'{node.name}' asks for a wall on {selector!r}, "
                f"which is not an active face on this part: {exc}."
            ) from exc

    def _shell_face_identifiers(self, solid, node):
        """OCC face → registry identifier for faces this matcher can name."""
        from kenforma.geometry.step_import import iter_faces

        registry = getattr(self._part, '_face_registry', None)
        if registry is None:
            return {}
        named = []
        for face in getattr(registry, 'all_faces', lambda: ())():
            status = getattr(face, 'status', None)
            name = getattr(status, 'name', None)
            if name is not None and name != 'ACTIVE':
                continue
            named.append(face)
        out = {}
        for occ_face in iter_faces(solid):
            for candidate in named:
                try:
                    matched = self._matched_faces_on(
                        solid, candidate, node, 'shell')
                except FeatureBuildError:
                    continue
                except Exception:
                    continue
                if any(occ_face.IsSame(item) for item in matched):
                    out[occ_face] = candidate.identifier
                    break
        return out

    def _shell_face_thickness_mm(
            self, occ_face, default_mm, override_faces) -> float:
        for stored, (_ident, value_mm) in override_faces.items():
            if occ_face.IsSame(stored):
                return float(value_mm)
        return float(default_mm)

    def _refuse_mixed_shell_tangent_chain(
            self, node, solid, opening_faces, override_faces, face_ids,
            default_mm) -> None:
        """Refuse mixed thicknesses on a G1-tangent chain.

        After ``BRepLib.EncodeRegularity(shape, 1e-6)``, an edge is G1
        when ``BRep_Tool.Continuity`` is not ``GeomAbs_C0``.
        Uniform shells skip this check. When it runs,
        ``EncodeRegularity`` writes those flags onto a
        ``BRepBuilderAPI_Copy`` of ``solid``, not onto
        ``current_solid``.
        """
        from kenforma.geometry.step_import import iter_faces, same_occ_face
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Copy
        from OCC.Core.BRepLib import breplib
        from OCC.Core.GeomAbs import GeomAbs_C0
        from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
        from OCC.Core.TopExp import topexp
        from OCC.Core.TopoDS import topods
        from OCC.Core.TopTools import TopTools_IndexedDataMapOfShapeListOfShape

        if not override_faces:
            return
        probe = BRepBuilderAPI_Copy(solid).Shape()
        breplib.EncodeRegularity(probe, 1.0e-6)
        original_faces = list(iter_faces(solid))
        probe_faces = list(iter_faces(probe))
        to_original = {
            id(copied): orig
            for copied, orig in zip(probe_faces, original_faces)
        }

        def original_of(face):
            return to_original.get(id(face), face)

        remaining = [
            face for face in probe_faces
            if not any(
                same_occ_face(original_of(face), opened)
                for opened in opening_faces)
        ]
        parent = {id(face): face for face in remaining}

        def find(face):
            key = id(face)
            while id(parent[key]) != key:
                parent[key] = parent[id(parent[key])]
                key = id(parent[key])
            return parent[key]

        def union(a, b):
            ra, rb = find(a), find(b)
            if id(ra) != id(rb):
                parent[id(ra)] = rb

        ancestors = TopTools_IndexedDataMapOfShapeListOfShape()
        topexp.MapShapesAndAncestors(
            probe, TopAbs_EDGE, TopAbs_FACE, ancestors)
        for index in range(1, ancestors.Size() + 1):
            edge = topods.Edge(ancestors.FindKey(index))
            faces = ancestors.FindFromIndex(index)
            if faces.Size() != 2:
                continue
            f1 = topods.Face(faces.First())
            f2 = topods.Face(faces.Last())
            if id(f1) not in parent or id(f2) not in parent:
                # Remaining-face list uses different Python wrappers.
                left = next((f for f in remaining if f.IsSame(f1)), None)
                right = next((f for f in remaining if f.IsSame(f2)), None)
                if left is None or right is None:
                    continue
                f1, f2 = left, right
            try:
                continuity = BRep_Tool.Continuity(edge, f1, f2)
            except Exception:
                continue
            if int(continuity) == int(GeomAbs_C0):
                continue
            union(f1, f2)

        groups = {}
        for face in remaining:
            root = id(find(face))
            groups.setdefault(root, []).append(face)
        for faces in groups.values():
            if len(faces) < 2:
                continue
            named = []
            values = []
            for face in faces:
                orig = original_of(face)
                value = self._shell_face_thickness_mm(
                    orig, default_mm, override_faces)
                ident = self._shell_curvature_face_name(
                    orig, face_ids, override_faces, node)
                named.append(ident)
                values.append(value)
            if len(set(values)) < 2:
                continue
            raise FeatureBuildError(
                f"'{node.name}': face_thickness mixes values on the "
                f"G1-tangent chain {', '.join(named)}."
            )

    def _refuse_mixed_shell_concave_blend(
            self, node, solid, opening_faces, override_faces, face_ids,
            default_mm) -> None:
        """Refuse mixed walls across a concave remaining edge.

        ``GeomAbs_Arc`` builds a tube at a concave edge from one
        ancestor's offset. Two different walls have no well-defined
        blend radius, so this refuses rather than guessing.
        """
        from kenforma.geometry.step_import import iter_faces, same_occ_face
        from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
        from OCC.Core.TopExp import topexp
        from OCC.Core.TopoDS import topods
        from OCC.Core.TopTools import TopTools_IndexedDataMapOfShapeListOfShape

        if not override_faces:
            return
        remaining = [
            face for face in iter_faces(solid)
            if not any(same_occ_face(face, opened) for opened in opening_faces)
        ]
        ancestors = TopTools_IndexedDataMapOfShapeListOfShape()
        topexp.MapShapesAndAncestors(
            solid, TopAbs_EDGE, TopAbs_FACE, ancestors)
        for index in range(1, ancestors.Size() + 1):
            edge = topods.Edge(ancestors.FindKey(index))
            faces = ancestors.FindFromIndex(index)
            if faces.Size() != 2:
                continue
            f1 = topods.Face(faces.First())
            f2 = topods.Face(faces.Last())
            left = next((f for f in remaining if f.IsSame(f1)), None)
            right = next((f for f in remaining if f.IsSame(f2)), None)
            if left is None or right is None:
                continue
            w1 = self._shell_face_thickness_mm(
                left, default_mm, override_faces)
            w2 = self._shell_face_thickness_mm(
                right, default_mm, override_faces)
            if abs(w1 - w2) <= 1e-9:
                continue
            n1 = self._outward_face_normal_at_edge(left, edge)
            n2 = self._outward_face_normal_at_edge(right, edge)
            a = self._shell_curvature_face_name(
                left, face_ids, override_faces, node)
            b = self._shell_curvature_face_name(
                right, face_ids, override_faces, node)
            if n1 is None or n2 is None:
                raise FeatureBuildError(
                    f"'{node.name}': face_thickness mixes values on the "
                    f"edge between {a} and {b}, and the face normal at "
                    f"the edge midpoint could not be computed."
                )
            if not self._edge_is_concave_on_solid(solid, edge, n1, n2):
                continue
            raise FeatureBuildError(
                f"'{node.name}': face_thickness mixes values on the "
                f"concave edge between {a} and {b}."
            )

    def _edge_is_concave_on_solid(self, solid, edge, n1, n2) -> bool:
        """True when the material occupies more than 180° at ``edge``.

        Four quadrant samples in the plane of the outward normals
        at the edge midpoint: one inside is a convex corner; three
        inside is a concave notch. That is the edge where
        ``GeomAbs_Arc`` would build a tube from a single offset.
        """
        from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
        from OCC.Core.BRepClass3d import BRepClass3d_SolidClassifier
        from OCC.Core.TopAbs import TopAbs_IN
        from OCC.Core.gp import gp_Pnt

        try:
            curve = BRepAdaptor_Curve(edge)
            mid = 0.5 * (curve.FirstParameter() + curve.LastParameter())
            point = curve.Value(mid)
        except Exception:
            return False
        px, py, pz = point.X(), point.Y(), point.Z()
        eps = 1.0e-3
        inside = 0
        classifier = BRepClass3d_SolidClassifier(solid)
        for s1, s2 in ((1.0, 1.0), (1.0, -1.0), (-1.0, 1.0), (-1.0, -1.0)):
            probe = gp_Pnt(
                px + eps * (s1 * n1[0] + s2 * n2[0]),
                py + eps * (s1 * n1[1] + s2 * n2[1]),
                pz + eps * (s1 * n1[2] + s2 * n2[2]),
            )
            try:
                classifier.Perform(probe, 1.0e-6)
            except Exception:
                continue
            if classifier.State() == TopAbs_IN:
                inside += 1
        return inside >= 3

    @staticmethod
    def _outward_face_normal_at_edge(face, edge):
        """Outward unit normal of ``face`` at the midpoint of ``edge``.

        Uses the edge pcurve UV when the edge lies on the face,
        else projects the midpoint onto the surface. The surface
        normal is flipped when the face is ``TopAbs_REVERSED``.
        """
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
        from OCC.Core.BRepLProp import BRepLProp_SLProps
        from OCC.Core.GeomAPI import GeomAPI_ProjectPointOnSurf
        from OCC.Core.TopAbs import TopAbs_REVERSED

        u = v = None
        try:
            pcurve, first, last = BRep_Tool.CurveOnSurface(edge, face)
            if pcurve is not None:
                mid = 0.5 * (float(first) + float(last))
                uv = pcurve.Value(mid)
                u, v = float(uv.X()), float(uv.Y())
        except Exception:
            u = v = None
        if u is None:
            try:
                curve = BRepAdaptor_Curve(edge)
                mid = 0.5 * (curve.FirstParameter() + curve.LastParameter())
                point = curve.Value(mid)
                projected = GeomAPI_ProjectPointOnSurf(
                    point, BRep_Tool.Surface(face))
                if projected.NbPoints() < 1:
                    return None
                u, v = projected.LowerDistanceParameters()
            except Exception:
                return None
        try:
            props = BRepLProp_SLProps(
                BRepAdaptor_Surface(face, True), u, v, 1, 1.0e-6)
            if not props.IsNormalDefined():
                return None
            normal = props.Normal()
            if face.Orientation() == TopAbs_REVERSED:
                normal.Reverse()
        except Exception:
            return None
        length = (normal.X() ** 2 + normal.Y() ** 2 + normal.Z() ** 2) ** 0.5
        if length < 1e-15:
            return None
        return (normal.X() / length, normal.Y() / length, normal.Z() / length)

    def _refuse_if_shell_past_convex_radius(
            self, node, solid, opening_faces, default_mm, override_faces,
            face_ids) -> None:
        """Refuse a wall that is not less than a face's convex radius."""
        from kenforma.geometry._propagation import (
            _SHELL_CURVATURE_TOL_SI, format_shell_curvature_error,
        )
        from kenforma.geometry.step_import import iter_faces, same_occ_face

        if not face_ids:
            face_ids = self._shell_face_identifiers(solid, node)
        tol_mm = float(_SHELL_CURVATURE_TOL_SI) * 1000.0
        best = None
        for face in iter_faces(solid):
            if any(same_occ_face(face, opened) for opened in opening_faces):
                continue
            radius_mm = self._convex_principal_radius_mm(face)
            if radius_mm is None:
                continue
            thickness_mm = self._shell_face_thickness_mm(
                face, default_mm, override_faces)
            if radius_mm > thickness_mm + tol_mm:
                continue
            ident = self._shell_curvature_face_name(
                face, face_ids, override_faces, node,
                radius_si=radius_mm / 1000.0)
            if (best is None or radius_mm < best[0]
                    or (radius_mm == best[0] and ident < best[1])):
                best = (radius_mm, ident, thickness_mm)
        if best is None:
            return
        radius_mm, ident, thickness_mm = best
        raise FeatureBuildError(
            format_shell_curvature_error(
                node.name, thickness_mm / 1000.0,
                radius_mm / 1000.0, ident)
        )

    def _shell_curvature_face_name(
            self, face, face_ids, override_faces, node, radius_si=None) -> str:
        """Shared curvature face name (OCC and the viewport)."""
        from kenforma.geometry._propagation import shell_curvature_face_label
        from kenforma.geometry.step_import import surface_kind_name

        ident = face_ids.get(face)
        if ident is None:
            for stored, (name, _mm) in override_faces.items():
                if face.IsSame(stored):
                    ident = name
                    break
        kind = surface_kind_name(face)
        owner = self._shell_face_owner_name(face, node)
        return shell_curvature_face_label(
            ident, surface_kind=kind, owner_name=owner,
            part=getattr(self, '_part', None), shell_node=node,
            radius_si=radius_si,
        )

    def _shell_face_owner_name(self, face, node):
        """Owning feature for an unmatched face: registry, else tree order."""
        registry = getattr(self._part, '_face_registry', None)
        if registry is not None:
            kind_owners = []
            for named in getattr(registry, 'all_faces', lambda: ())():
                created = getattr(named, 'created_by', None)
                ident = getattr(named, 'identifier', '') or ''
                if created and (ident.endswith('.fillet')
                                or ident.endswith('.chamfer')
                                or 'torus' in ident
                                or ident.endswith('.lateral')):
                    if created not in kind_owners:
                        kind_owners.append(created)
            if len(kind_owners) == 1:
                return kind_owners[0]
        features = list(getattr(self._part, '_features', None) or ())
        owner = None
        for feature in features:
            if feature is node or getattr(feature, 'name', None) == getattr(
                    node, 'name', None):
                break
            if getattr(feature, 'kind', None) in (
                    'fillet', 'chamfer', 'revolve', 'extrude'):
                owner = getattr(feature, 'name', None)
        return owner

    def _analytic_face_is_convex(self, face, surf, kind) -> bool:
        """True when the curvature centre lies inside the material.

        Compare the outward face normal (surface normal, flipped when
        the face is reversed) with the direction to the curvature
        centre. A hole wall or inside fillet points toward that
        centre and is concave.
        """
        from OCC.Core.BRepLProp import BRepLProp_SLProps
        from OCC.Core.GeomAbs import (
            GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Sphere,
        )
        from OCC.Core.gp import gp_Lin, gp_Pnt
        from OCC.Core.TopAbs import TopAbs_REVERSED

        def closest_on_axis(axis, point):
            loc = axis.Location()
            direction = axis.Direction()
            t = (
                (point.X() - loc.X()) * direction.X()
                + (point.Y() - loc.Y()) * direction.Y()
                + (point.Z() - loc.Z()) * direction.Z()
            )
            return gp_Pnt(
                loc.X() + t * direction.X(),
                loc.Y() + t * direction.Y(),
                loc.Z() + t * direction.Z(),
            )

        if kind == GeomAbs_Cylinder:
            axis = gp_Lin(surf.Cylinder().Axis())

            def centre_at(point, _axis=axis):
                return closest_on_axis(_axis, point)
        elif kind == GeomAbs_Sphere:
            loc = surf.Sphere().Location()

            def centre_at(point, _loc=loc):
                return _loc
        elif kind == GeomAbs_Cone:
            axis = gp_Lin(surf.Cone().Axis())

            def centre_at(point, _axis=axis):
                return closest_on_axis(_axis, point)
        else:
            return False

        umin, umax = surf.FirstUParameter(), surf.LastUParameter()
        vmin, vmax = surf.FirstVParameter(), surf.LastVParameter()
        reversed_face = face.Orientation() == TopAbs_REVERSED
        saw_convex = False
        saw_sample = False
        for i in range(7):
            u = umin + (umax - umin) * i / 6.0
            for j in range(7):
                v = vmin + (vmax - vmin) * j / 6.0
                try:
                    props = BRepLProp_SLProps(surf, u, v, 1, 1.0e-6)
                except Exception:
                    continue
                if not props.IsNormalDefined():
                    continue
                try:
                    point = surf.Value(u, v)
                    normal = props.Normal()
                except Exception:
                    continue
                if reversed_face:
                    normal.Reverse()
                try:
                    centre = centre_at(point)
                except Exception:
                    continue
                to_x = centre.X() - point.X()
                to_y = centre.Y() - point.Y()
                to_z = centre.Z() - point.Z()
                length = (to_x * to_x + to_y * to_y + to_z * to_z) ** 0.5
                if length < 1e-15:
                    continue
                saw_sample = True
                # Outward normal away from the centre → convex.
                if (normal.X() * to_x + normal.Y() * to_y
                        + normal.Z() * to_z) < -1e-12:
                    saw_convex = True
                    break
            if saw_convex:
                break
        return saw_convex if saw_sample else False

    def _convex_principal_radius_mm(self, face):
        """Smallest convex principal radius of ``face``, or None.

        Convex means the centre of curvature lies inside the material.
        A concave principal radius does not refuse. Skip samples where
        curvature is undefined. Analytic cylinder / sphere / cone
        radii apply only when the outward face normal points away
        from the curvature centre (a hole wall or inside fillet is
        never capped). A general B-spline is a 7×7 UV sample, not
        the exact minimum radius on a narrow variable blend.
        """
        import math

        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.BRepLProp import BRepLProp_SLProps
        from OCC.Core.GeomAbs import (
            GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Sphere, GeomAbs_Torus,
        )
        from OCC.Core.gp import gp_Lin
        from OCC.Core.TopAbs import TopAbs_REVERSED

        try:
            surf = BRepAdaptor_Surface(face)
        except Exception:
            return None
        kind = surf.GetType()
        if kind == GeomAbs_Cylinder:
            if not self._analytic_face_is_convex(face, surf, kind):
                return None
            return float(surf.Cylinder().Radius())
        if kind == GeomAbs_Sphere:
            if not self._analytic_face_is_convex(face, surf, kind):
                return None
            return float(surf.Sphere().Radius())
        if kind == GeomAbs_Cone:
            if not self._analytic_face_is_convex(face, surf, kind):
                return None
            cone = surf.Cone()
            semi = abs(float(cone.SemiAngle()))
            cos_a = math.cos(semi)
            if cos_a <= 1e-15:
                return 0.0
            axis = gp_Lin(cone.Axis())
            umin, umax = surf.FirstUParameter(), surf.LastUParameter()
            vmin, vmax = surf.FirstVParameter(), surf.LastVParameter()
            radii = []
            for i in range(7):
                u = umin + (umax - umin) * i / 6.0
                for j in range(7):
                    v = vmin + (vmax - vmin) * j / 6.0
                    try:
                        point = surf.Value(u, v)
                        dist = float(axis.Distance(point))
                    except Exception:
                        continue
                    radii.append(dist / cos_a)
            if not radii:
                return 0.0
            return min(radii)
        # Torus and everything else: UV grid, both principals, convex only.
        umin, umax = surf.FirstUParameter(), surf.LastUParameter()
        vmin, vmax = surf.FirstVParameter(), surf.LastVParameter()
        reversed_face = face.Orientation() == TopAbs_REVERSED
        convex = []
        for i in range(7):
            u = umin + (umax - umin) * i / 6.0
            for j in range(7):
                v = vmin + (vmax - vmin) * j / 6.0
                try:
                    props = BRepLProp_SLProps(surf, u, v, 2, 1.0e-6)
                except Exception:
                    continue
                if not props.IsCurvatureDefined():
                    continue
                try:
                    k1 = float(props.MaxCurvature())
                    k2 = float(props.MinCurvature())
                except Exception:
                    continue
                for kappa in (k1, k2):
                    signed = -kappa if reversed_face else kappa
                    # Outward normal: a convex wall (cylinder, outer
                    # torus) has the centre of curvature inside the
                    # material, opposite that normal, so signed
                    # curvature is negative.
                    if signed >= -1e-12:
                        continue
                    radius = 1.0 / abs(kappa)
                    convex.append(radius)
        if kind == GeomAbs_Torus and not convex:
            return None
        if not convex:
            return None
        return min(convex)

    def _refuse_if_shell_count_wrong(self, node, result, *, openings: bool
                                     ) -> None:
        """Open shells have one shell; a closed hollow has two.

        Relative to a simply-connected input. A solid that already
        has an internal void (an earlier closed shell, or an import)
        is out of scope: the extra shell would fail this count.
        """
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.TopAbs import TopAbs_SHELL
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        if not BRepCheck_Analyzer(result).IsValid():
            raise FeatureBuildError(
                f"'{node.name}': the hollowed solid is not valid "
                f"(BRepCheck_Analyzer)."
            )
        seen = TopTools_IndexedMapOfShape()
        walk = TopExp_Explorer(result, TopAbs_SHELL)
        while walk.More():
            seen.Add(walk.Current())
            walk.Next()
        expected = 1 if openings else 2
        if seen.Size() == expected:
            return
        raise FeatureBuildError(
            f"'{node.name}': hollowed solid has {seen.Size()} shell(s); "
            f"expected {expected}."
        )

    def _refuse_if_shell_thicker_than_solid(
            self, node, solid, openings, thickness_mm, vol_before,
            override_faces=None) -> None:
        """Refuse a wall that cannot fit, before trusting OCC.

        On pythonocc-core 7.9.3, ``MakeThickSolidByJoin`` of a 6 mm
        wall through a 5 mm open slab returns ``IsDone`` with the
        original 1000 mm³ / 6-face solid unchanged. That is not a
        hollow. Measure remaining-face inward clearance and refuse
        when that face's own wall is thicker than the solid. Two
        facing remaining planes with material between them also
        refuse when the sum of their walls is not less than the
        clearance, but only when ``face_thickness`` is set — a
        uniform shell keeps main's behaviour (a 4 mm slot with a
        2 mm wall still builds).
        """
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import iter_faces, same_occ_face

        override_faces = override_faces or {}
        opening_faces = list(openings or ())
        remaining = []
        for face in iter_faces(solid):
            if any(same_occ_face(face, opened) for opened in opening_faces):
                continue
            remaining.append(face)
        worst = None
        for face in remaining:
            clearance = self._plane_inward_clearance_mm(solid, face)
            if clearance is None:
                continue
            wall = self._shell_face_thickness_mm(
                face, thickness_mm, override_faces)
            if wall >= clearance - 1e-6:
                if worst is None or clearance < worst[0]:
                    worst = (clearance, wall, None)
        pair = None
        if override_faces:
            pair = self._opposing_shell_walls_overflow_mm(
                remaining, thickness_mm, override_faces, occ_face_attrs)
        if pair is not None:
            fit, w1, w2 = pair
            raise FeatureBuildError(
                f"'{node.name}': inward offsets of {w1:.4f} mm and "
                f"{w2:.4f} mm exceed the {fit:.4f} mm remaining-face "
                f"clearance (volume {vol_before:.4f} mm³). This "
                f"refuses rather than exporting an unhollowed part."
            )
        if worst is None:
            return
        fit, wall, _unused = worst
        raise FeatureBuildError(
            f"'{node.name}': inward offset of {wall:.4f} mm "
            f"is thicker than the solid (remaining-face clearance "
            f"{fit:.4f} mm; volume {vol_before:.4f} mm³). This "
            f"refuses rather than exporting an unhollowed part."
        )

    def _opposing_shell_walls_overflow_mm(
            self, remaining, default_mm, override_faces, occ_face_attrs):
        """``(clearance, w1, w2)`` when two facing walls cannot both fit.

        Only planes with material between them (``(pb − pa) · na < 0``
        for outward ``na``). Faces across a slot or a gap offset
        away from each other and are not paired.
        """
        planes = []
        for face in remaining:
            try:
                attrs = occ_face_attrs(face)
            except Exception:
                continue
            if attrs.get('kind') != 'plane':
                continue
            normal = attrs.get('normal')
            point = attrs.get('point')
            if normal is None or point is None:
                continue
            wall = self._shell_face_thickness_mm(
                face, default_mm, override_faces)
            planes.append((face, point, normal, wall))
        worst = None
        for i, (_a, pa, na, wa) in enumerate(planes):
            for _b, pb, nb, wb in planes[i + 1:]:
                dot = na[0] * nb[0] + na[1] * nb[1] + na[2] * nb[2]
                if dot > -0.999:
                    continue
                length = (na[0] ** 2 + na[1] ** 2 + na[2] ** 2) ** 0.5
                if length < 1e-15:
                    continue
                span = (
                    (pb[0] - pa[0]) * na[0]
                    + (pb[1] - pa[1]) * na[1]
                    + (pb[2] - pa[2]) * na[2]
                ) / length
                if span >= -1e-9:
                    continue
                gap = abs(span)
                if wa + wb < gap - 1e-6:
                    continue
                if worst is None or gap < worst[0]:
                    worst = (gap, wa, wb)
        return worst

    @staticmethod
    def _plane_inward_clearance_mm(solid, face):
        """AABB extent of ``solid`` inward from a planar face, or None.

        For a convex box this is the distance to the opposite side.
        Non-planes return None so the volume post-check decides.
        """
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from OCC.Core.Bnd import Bnd_Box
        from OCC.Core.BRepBndLib import brepbndlib

        try:
            attrs = occ_face_attrs(face)
        except Exception:
            return None
        if attrs.get('kind') != 'plane':
            return None
        normal = attrs.get('normal')
        point = attrs.get('point')
        if normal is None or point is None:
            return None
        box = Bnd_Box()
        brepbndlib.Add(solid, box)
        if box.IsVoid():
            return None
        x0, y0, z0, x1, y1, z1 = box.Get()
        clearance = 0.0
        for x in (x0, x1):
            for y in (y0, y1):
                for z in (z0, z1):
                    inward = -(
                        (x - point[0]) * normal[0]
                        + (y - point[1]) * normal[1]
                        + (z - point[2]) * normal[2]
                    )
                    if inward > clearance:
                        clearance = inward
        return clearance

    def _refuse_if_shell_did_not_hollow(
            self, node, solid, result, thickness_mm, vol_before) -> None:
        """Refuse when OCC returned the original solid (or no cavity).

        Measured on 7.9.3: a too-thick open ``MakeThickSolidByJoin``
        is ``IsDone`` and valid, volume unchanged. That is a fake
        hollow — refuse it. ``thickness_mm`` is the message only; the
        check is ``vol_after < vol_before - 1e-3``, so a per-face
        shell does not need the override map here.
        """
        vol_after = self._solid_volume(result)
        if vol_after > 0.0 and vol_after < vol_before - 1e-3:
            return
        raise FeatureBuildError(
            f"'{node.name}': inward offset of {thickness_mm:.4f} mm "
            f"did not hollow the solid (volume {vol_after:.4f} mm³ "
            f"vs {vol_before:.4f} mm³ before). The wall may be "
            f"thicker than the solid. This refuses rather than "
            f"exporting an unhollowed part."
        )

    def _draft(self, node, params, current_solid):
        """Tilt named faces with ``BRepOffsetAPI_DraftAngle``.

        Faces come from ``params['faces']`` and bind the same way a
        fillet does (``_matched_faces_on``). The pull direction is
        ``params['direction']``; the neutral plane is a named face,
        a principal XY/XZ/YZ plane, or the origin plane perpendicular
        to the pull. A missing solid, an unknown face, or an OCC
        refusal raises rather than exporting a part without the draft
        its author asked for. Import-only draft is dispatched above
        via ``_draft_imported_bodies``.
        """
        return self._taper_solid(node, params, current_solid)

    def _taper_solid(self, node, params, solid):
        """Run ``BRepOffsetAPI_DraftAngle`` on one solid, native or imported."""
        from kenforma.geometry.rounding_select import (
            draft_face_ids, draft_pull_direction,
        )
        from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_DraftAngle
        from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

        if solid is None or solid.IsNull():
            raise FeatureBuildError(
                f"'{node.name}': a draft needs a solid to taper, "
                f"and this part has none yet. Add a body first, or "
                f"remove '{node.name}'."
            )

        face_ids = draft_face_ids(params)
        if not face_ids:
            raise FeatureBuildError(
                f"'{node.name}': a draft needs at least one named "
                f"face to tilt."
            )

        try:
            angle_si = float(params.get('angle_si'))
        except (TypeError, ValueError):
            angle_si = 0.0
        if abs(angle_si) < 1e-12:
            raise FeatureBuildError(
                f"'{node.name}': draft angle must be non-zero, "
                f"got {params.get('angle_si')!r}."
            )
        import math
        if abs(angle_si) >= math.pi / 2.0:
            raise FeatureBuildError(
                f"'{node.name}': draft angle must be inside ±90 "
                f"degrees, got {params.get('angle_si')!r}."
            )

        try:
            pull = draft_pull_direction(params)
        except ValueError as exc:
            raise FeatureBuildError(
                f"'{node.name}': {exc}."
            ) from exc

        direction = gp_Dir(float(pull[0]), float(pull[1]), float(pull[2]))
        origin_si, normal = self._draft_neutral_plane(node, params, pull)
        origin_mm = tuple(float(c) * 1000.0 for c in origin_si)
        neutral = gp_Pln(
            gp_Pnt(float(origin_mm[0]), float(origin_mm[1]),
                   float(origin_mm[2])),
            gp_Dir(float(normal[0]), float(normal[1]), float(normal[2])),
        )

        occ_faces = []
        for ident in face_ids:
            named = self._draft_target_face(node, ident)
            occ_faces.extend(self._matched_faces_on(
                solid, named, node, 'draft'))

        vol_before = self._solid_volume(solid)
        try:
            maker = BRepOffsetAPI_DraftAngle(solid)
            for occ_face in occ_faces:
                maker.Add(occ_face, direction, float(angle_si), neutral)
                if hasattr(maker, 'AddDone') and not maker.AddDone():
                    raise RuntimeError(
                        'BRepOffsetAPI_DraftAngle.Add was not done')
            maker.Build()
            if not maker.IsDone():
                raise RuntimeError(
                    'BRepOffsetAPI_DraftAngle was not done')
            shape = maker.Shape()
        except FeatureBuildError:
            raise
        except Exception as exc:
            raise FeatureBuildError(
                f"'{node.name}': OpenCASCADE refused to draft "
                f"{len(face_ids)} face(s) at {angle_si * 180.0 / math.pi:g}° "
                f"({type(exc).__name__}: {exc}). The usual cause is a "
                f"face parallel to the pull, or a taper that would "
                f"invert a face. This refuses rather than exporting a "
                f"part without the draft its author asked for."
            ) from exc

        if shape is None or shape.IsNull():
            raise FeatureBuildError(
                f"'{node.name}': draft of {len(face_ids)} face(s) "
                f"produced no solid."
            )
        vol_after = self._solid_volume(shape)
        if vol_after <= 0.0 or abs(vol_after - vol_before) < 1e-3:
            raise FeatureBuildError(
                f"'{node.name}': draft of {len(face_ids)} face(s) "
                f"did not taper the solid (volume {vol_after:.4f} mm³ "
                f"vs {vol_before:.4f} mm³ before). The usual cause is "
                f"a face parallel to the pull. This refuses rather "
                f"than exporting a part without the draft its author "
                f"asked for."
            )
        return shape

    def _draft_target_face(self, node, selector):
        """The NamedFace a draft names, or a build error."""
        try:
            return self._part.named_face(selector)
        except Exception as exc:
            raise FeatureBuildError(
                f"'{node.name}' asks to draft {selector!r}, which is "
                f"not an active face on this part: {exc}."
            ) from exc

    def _draft_neutral_plane(self, node, params, pull):
        """``(origin_si, normal)`` for the draft's neutral plane."""
        from kenforma.geometry.face_frame import named_face_frame
        from kenforma.geometry.rounding_select import draft_neutral_origin_si

        params = params or {}
        ident = params.get('neutral')
        if isinstance(ident, str) and ident:
            frame = named_face_frame(self._part, ident)
            if frame is None or not getattr(frame, 'is_plane', False):
                raise FeatureBuildError(
                    f"'{node.name}': neutral {ident!r} is not a "
                    f"planar face a draft can hinge on."
                )
            return (tuple(float(c) for c in frame.point),
                    tuple(float(c) for c in frame.normal))

        kind = params.get('neutral_kind')
        origin = draft_neutral_origin_si(params, self._part)
        if kind == 'XY':
            return origin, (0.0, 0.0, 1.0)
        if kind == 'XZ':
            return origin, (0.0, 1.0, 0.0)
        if kind == 'YZ':
            return origin, (1.0, 0.0, 0.0)
        return origin, pull

    @property
    def warnings(self) -> list[str]:
        return self._warnings
