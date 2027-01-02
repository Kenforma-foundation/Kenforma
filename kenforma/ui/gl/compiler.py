"""
kenforma.ui.gl.compiler
=======================
GLSL SDF compiler.

Walks a Part's feature tree (or an Assembly's instances) and emits a
GLSL ``map(vec3 p) → float`` function representing the signed-distance
field of the scene. The fragment shader template in ``shaders.py``
includes this generated function and ray-marches against it.

Pipeline:
    Part.features  →  GlslSdfCompiler  →  GLSL map() source
                                             ↓
                                  string-substituted into _FRAG_TEMPLATE
                                             ↓
                                  compiled by KenformaGLViewport

The string-substitution templating between this module and shaders.py
is documented as fragile in the kenforma audit (Tier 4 work).

Feature kinds this compiler emits
---------------------------------
  extrude, cut_extrude   → sdf_box / extruded sketch profile, subtracted
                           for the cut. A ``hole_role='countersink'``
                           circle cut with cone metadata emits
                           ``sdf_frustum`` (truncated 82°/90° cone)
                           instead of a shallow cylinder.
  revolve, cut_revolve   → torus / cylinder / lathed profile. ``cut_revolve``
                           registers as kind ``'revolve'`` with
                           ``hollow=True``; one branch serves both.
                           A circular section (``sk.circle``, no
                           polyline) emits ``sdf_torus`` about the
                           revolve axis — the solid MakeRevol
                           builds — rather than the 100 mm
                           placeholder box (#1492). A polyline
                           stays the lathed walk / optional
                           cylinder box.
  sweep, cut_sweep       → frustum on a straight +Z spine. Same
                           arrangement: ``cut_sweep`` is kind
                           ``'sweep'`` with ``hollow=True``. A circular
                           arc spine + circular profile emits a torus
                           sector (``sdf_torus`` clipped to the arc);
                           a line, open line-chain, or polyline spine
                           emits oriented ``sdf_frustum`` segments
                           (radius interpolated by path length when
                           the ends differ). An open mix of lines and
                           arcs (straight legs + circular elbows)
                           unions those seeds. Any other spine is left
                           out of the shader rather than drawing the
                           straight +Z frustum (#1491)
  loft                   → a cubic in the station coordinate for
                           closed polylines, circles, ellipses and
                           closed line-loops on XY, XZ or YZ,
                           including an offset plane. Two coaxial XY
                           circles stay ``sdf_frustum``; an offset /
                           eccentric pair stays the interpolated
                           circles; two axis-aligned XY rectangles
                           stay interpolated ``sdf_box2d``. One
                           Lipschitz scale covers every span. Named
                           guides are a viewport notice — the
                           unguided field would not be the solid
                           ThruSections builds
  shell                  → inward onion of the current field
                           (``sdf_subtract(d, d + t)``). Uniform wall
                           stays that onion. A non-empty
                           ``face_thickness`` map insets a known box
                           seed per side, or a Z-cylinder's caps, by
                           matching ``named_face_frame`` normals.
                           Named opening faces punch the cavity through
                           a box or cylinder face of the current seed,
                           matched by ``named_face_frame`` / binder
                           normal, not by a ``.top`` / ``.bottom`` suffix.
                           Drafted walls (G1) record each tilted plane
                           and intersect the open inset with
                           ``dot(p, n) - offset + t_face``. A fillet,
                           hole, or boolean between the seed and the
                           shell drops that seed (G2). A tree that
                           never produced a field is left as it was
  draft                  → tilt named planar faces about the pull /
                           neutral hinge (``sdf_intersect`` with the
                           rotated half-space). A cap parallel to the
                           pull, or a non-planar face, is left as it
                           was — STEP still drafts what OCC can.
                           ``draft_overlay`` (a ``DraftReport``) is
                           not a feature: when set, ``compile``
                           appends ``draft_overlay_albedo`` so the
                           viewport can colour faces as positive /
                           negative / requires-draft / straddle.
                           ``curvature_overlay`` (a
                           ``CurvatureReport``) is the same opt-in
                           for curvature; it is mutually exclusive
                           with ``draft_overlay``. Off, the emitted
                           scene is unchanged
  pattern_linear         → loop unroll in GLSL. A loft or other
                           cached seed calls one seed function at
                           each translated query
  pattern_circular       → loop unroll in GLSL. Circles and ellipses
                           on XY keep the existing centre-rotate
                           primitives. A polyline, a point/line
                           rectangle, or a circle on XZ/YZ is the
                           same seed evaluated at an inverse-rotated
                           query so the copies rotate with the axis
                           instead of drawing the seed alone (#1490).
                           A loft seed is one function, folded by
                           sector: copies k−1, k and k+1, and the
                           distance to the omitted wedge's boundary
                           rays. A full sweep of three or fewer copies
                           has no omit term
  mirror                 → coordinate reflection of the seed extrude
                           (circle or axis-aligned box) about a
                           principal XY/XZ/YZ plane, including offset
  fillet, chamfer        → emitted with the extrude they round, by the
                           ``_roundings_by_host`` pre-pass, not at their
                           own place in the list
  union, difference,
  intersection           → sdf_union / sdf_subtract / sdf_intersect of
                           the operand seeds this compiler already
                           emitted (extrude box / cylinder / polygon).
                           The boolean *replaces* the running field so
                           a difference is A − B, not (A ∪ B) − B.
                           Only trusted ``cut_extrude`` subtracts
                           (same boxes and pad as ``feature_bvh``)
                           wrap in an AABB guard when
                           :func:`bool_cull` is on — default auto at
                           65 publishing leaves. Trusted extrude
                           unions stay open. Untrusted kinds stay
                           unguarded.

Feature kinds this compiler skips
---------------------------------
``import_step`` — S1 view-only. The imported body is tessellated and
drawn as a triangle overlay (``kenforma.ui.gl.imported_mesh``). This
compiler emits an empty field (``1e9``) when the import is the only
solid, rather than the 50 mm placeholder box. The ray-marcher is
left alone. A featureless Part (File → New) is the same empty
field — not a 100 mm ``sdf_box``. An empty Assembly (no instances,
or none of them carrying a part) compiles to that same field.
A part whose active set still contains a solid-producing feature,
but this compiler emitted no seed, still gets the 100 mm box, so
a skipped seed stays visible. A rebuild with no solid — only
sketches and datums, or everything suppressed or past the bar —
is the empty field.

Everything in :data:`kenforma.geometry._propagation.UNBUILT_FEATURE_KINDS`
— ``smooth_union`` —
reaches :meth:`GlslSdfCompiler.compile`, matches no branch, and is
**silently skipped**: the emitted GLSL is byte-identical to the
same part with that feature absent.

``mirror``, ``loft``, ``shell``, ``draft``, ``rib``, ``union``,
``difference`` and ``intersection`` are no longer in that set:
the evaluator builds them. This compiler emits the matching
seed for the kinds it can redraw so the viewport and the STEP
solid agree. ``rib`` is an oriented prism of the filled
profile (a live preview of the clip is a follow-up).
Seeds this emitter cannot redraw (a loft with guides, a
loft whose sections are not one simple profile on one
principal family, a sweep whose spine is not a circular arc,
a line, a line chain, or a polyline, a nested pattern, a
draft of a cylinder, a boolean whose operands were never
emitted) are named on ``last_undrawn`` when they are a loft
or a pattern of a cached seed, and otherwise left out of the
shader — a documented slice, not a quiet skip of a kind that
builds nothing. Offset (non-coaxial) circle sections emit the
interpolated-circle seed, not the coaxial frustum — that
frustum would be a different solid. ``shell`` onions the
field that is already there; ``draft`` intersects planar
faces it can predict. ``thicken``, ``offset_face``,
``delete_face``, and ``wrap`` build in the evaluator; this
compiler records them through :meth:`record_viewport_omit`
with the published undrawn sentence until a seed exists.

The remaining unbuilt kinds stay skipped on purpose. A tracer that
drew a boolean the B-rep does not have would put the viewport and
the STEP export in disagreement about what the part *is*.
``tests/test_gl_compiler_unbuilt_kinds.py`` still pins that skip
against ``UNBUILT_FEATURE_KINDS`` itself.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Optional, TYPE_CHECKING

import numpy as np

from kenforma.part._derived_sketch import PROFILE_SKETCH_KINDS
from kenforma.ui.gl._compiler_cut_helpers import (
    blind_cut_span,
    circle_extrude_glsl,
    extend_cut_revolve_axis_pts,
)

if TYPE_CHECKING:
    from kenforma.part     import Part
    from kenforma.assembly import Assembly


def _rodrigues_inverse_glsl(qname, ca, sa, origin, direction) -> str:
    """GLSL: ``qname = origin + R(-θ, direction) * (p - origin)``."""
    ux, uy, uz = (float(direction[0]), float(direction[1]),
                  float(direction[2]))
    mag = (ux * ux + uy * uy + uz * uz) ** 0.5
    if mag < 1e-15:
        ux, uy, uz = 0.0, 0.0, 1.0
    else:
        ux, uy, uz = ux / mag, uy / mag, uz / mag
    ox, oy, oz = (float(origin[0]), float(origin[1]), float(origin[2]))
    c, s = f'{ca:.6f}', f'{sa:.6f}'
    return (
        f'    vec3 {qname}_v = p - vec3({ox:.6f}, {oy:.6f}, {oz:.6f});\n'
        f'    float {qname}_dot = {ux:.6f}*{qname}_v.x + {uy:.6f}*{qname}_v.y '
        f'+ {uz:.6f}*{qname}_v.z;\n'
        f'    vec3 {qname}_cr = vec3('
        f'{uy:.6f}*{qname}_v.z - {uz:.6f}*{qname}_v.y, '
        f'{uz:.6f}*{qname}_v.x - {ux:.6f}*{qname}_v.z, '
        f'{ux:.6f}*{qname}_v.y - {uy:.6f}*{qname}_v.x);\n'
        f'    vec3 {qname} = vec3({ox:.6f}, {oy:.6f}, {oz:.6f}) + '
        f'{qname}_v * {c} - {qname}_cr * {s} + '
        f'vec3({ux:.6f}, {uy:.6f}, {uz:.6f}) * {qname}_dot * (1.0 - {c});'
    )


# ── Reading a profile spelled as separate lines ──────────────────────────────
#
# A rectangle drawn as four constrained `sk.line` calls and the same
# rectangle drawn as one `sk.polyline` are the same profile, and the
# emitter used to treat them as different things: the polyline became the
# polygon it is, and the line chain became *the bounding box of its
# sketch*. For a rectangle those happen to coincide, which is why nothing
# looked wrong -- but the emitter could not know they coincided, so it
# refused to round a line-chain host at all (`FeatureBuildError`, "as the
# bounding box of its sketch"). The kernel seat measured that in #383 as
# the blocker on filleting `bracket`, and re-spelling the flagship
# example was rejected because `sk.polyline` has no segments for
# `sk.length` to constrain and the two draggable dimensions would be
# lost.
#
# So the emitter reads the chain instead. Nothing about the sketch API
# changes. A profile this emitter cannot read is left undrawn
# (``last_undrawn``, no ``sdf_box``). A rounding on that unreadable
# profile still raises the bounding-box ``FeatureBuildError`` — no box
# is emitted. A rounding the viewport cannot express on a readable host
# is a ``last_undrawn`` notice, and the host is drawn sharp.

#: How close two endpoints must be to count as the same vertex, relative
#: to the chain's own bounding box, with an absolute floor.
#:
#: Relative because a solved sketch closes to the solver's tolerance and
#: not to the bit, and the same absolute slack is generous on a 6" plate
#: and tight on a 1.6 mm tooth gap -- the same argument that moved the
#: ellipse epsilon to `1e-5*a*b` (docs/gpu-ellipse-sign-2026-09-08.md).
CHAIN_TOL_REL = 1e-9
CHAIN_TOL_ABS_M = 1e-12

#: Axial overshoot past a countersink entry face, along the cone taper.
#: Same 0.5 mm the cylinder path uses, but only *outward* so the taper
#: inside the part stays the chart cone (ISO 90° / UN 82°).
COUNTERSINK_ENTRY_EPS_M = 5.0e-4

#: What :meth:`GlslSdfCompiler.compile` emits for a featureless Part,
#: and what :meth:`GlslSdfCompiler.compile_assembly` emits when no
#: instance has a part. ``1e9`` is outside the ray marcher's
#: ``MAX_DIST`` (20 m), so the march misses in one step and never
#: calls ``calcNormal``. A constant field's tetrahedron normal is
#: the zero vector, and ``normalize`` of that is NaN — which is why
#: the empty scene must miss rather than sit on a surface. ``p`` is
#: unused on purpose; File → New already ships this text.
EMPTY_SCENE_GLSL = (
    '\n\nfloat sdf_scene(vec3 p) {\n'
    '    float d1 = 1e9;\n'
    '    return d1;\n'
    '}\n'
)

#: Assembly mode does not inject the single-part stub when the
#: material list is non-empty. Part-less slots still need the symbol:
#: the fragment shader names ``sdf_instance_id`` whenever
#: ``uNumInstances > 0``. A miss returns before it is called.
EMPTY_INSTANCE_ID_GLSL = (
    '\nint sdf_instance_id(vec3 p) { return 0; }\n'
)


def _reflect_through(plane, point) -> tuple:
    """``point`` reflected through ``plane = (origin, unit_normal)``."""
    origin, normal = plane
    twice = 2.0 * sum((c - o) * n for c, o, n in zip(point, origin, normal))
    return tuple(c - twice * n for c, n in zip(point, normal))


def _tilted_mirror_query(plane, centre=None) -> str:
    """GLSL for ``p`` reflected through a tilted mirror plane.

    ``plane`` is ``(origin_si, unit_normal)``. With ``centre`` the
    primitive's own centre is subtracted, so ``sdf_box(query, h)``
    is the seed's box seen from the mirror side.
    """
    origin, normal = plane
    d = sum(o * n for o, n in zip(origin, normal))
    n = f"vec3({normal[0]:.9f}, {normal[1]:.9f}, {normal[2]:.9f})"
    query = f"(p - 2.0 * (dot(p, {n}) - {d:.9f}) * {n})"
    if centre is None:
        return query
    cx, cy, cz = centre
    return f"{query} - vec3({cx:.6f}, {cy:.6f}, {cz:.6f})"


def part_is_featureless(part) -> bool:
    """True when ``part`` has no feature-tree nodes.

    Origin and the three datum planes are not features. An
    import-only body has features and is not this. File → New,
    :meth:`GlslSdfCompiler.compile`'s empty field, and
    :meth:`GlslSdfCompiler._part_local_extents`' point box all
    ask this, so the shader and the bounds cannot disagree
    about an empty Part. ``None`` is not a featureless Part;
    a missing instance is a different question.
    """
    if part is None:
        return False
    count = getattr(part, 'n_features', None)
    if count is None:
        features = getattr(part, 'features', None)
        count = len(features) if features is not None else 0
    return int(count) == 0


def _part_has_placed_sketch(part) -> bool:
    """True when any sketch plane carries a placement tag."""
    try:
        features = getattr(part, 'features', None) or ()
    except (AttributeError, TypeError):
        return False
    for feature in features:
        if getattr(feature, 'kind', None) not in PROFILE_SKETCH_KINDS:
            continue
        plane = (getattr(feature, 'params', None) or {}).get('plane_obj')
        if getattr(plane, 'placement', None):
            return True
    return False


def part_fit_aabb(part):
    """AABB Home / Fit frames for a loaded part.

    A placement-tagged sketch uses the compiler world box — the
    eight frame corners plus the 10 % + 5 mm march margin
    :meth:`GlslSdfCompiler._part_world_bbox` already applies —
    because ``Part.bbox_si()`` is a tight UV-square prism and iso
    Fit of that box clips the far TBoss corners (laptop: world z
    lo −0.0172 past compiler zmin −0.0159). Principal-plane parts
    stay on ``bbox_si`` so XY Fit pins keep their box.
    """
    if part is None:
        raise AttributeError('part')
    if _part_has_placed_sketch(part):
        pose = getattr(part, '_pose', None)
        if pose is None:
            transform = np.eye(4, dtype=float)
        else:
            transform = np.asarray(pose, dtype=float)
        box = GlslSdfCompiler()._part_world_bbox(part, transform)
        return ((float(box.min[0]), float(box.min[1]), float(box.min[2])),
                (float(box.max[0]), float(box.max[1]), float(box.max[2])))
    return part.bbox_si()


def countersink_frustum_placement(
    *,
    plane_offset: float,
    depth: float,
    sign: float,
    r_large: float,
    r_small: float,
    angle_deg: float,
    entry_eps: float = COUNTERSINK_ENTRY_EPS_M,
):
    """``(z_off, r1, r2, h)`` for ``sdf_frustum`` along the cut axis.

    ``sdf_frustum`` has ``r1`` at local z=0 and ``r2`` at local z=h.
    A ``-Z`` cut puts the small end (bore) at the bottom; a ``+Z`` cut
    puts the large end (entry, extended outward) at the bottom. None
    when the numbers cannot make a truncated cone.
    """
    if depth <= 1e-12 or r_large <= r_small + 1e-12:
        return None
    half = math.radians((angle_deg or 90.0) / 2.0)
    tan_half = math.tan(half) if half > 1e-9 else 1.0
    r_entry = r_large + max(entry_eps, 0.0) * tan_half
    if sign < 0.0:
        return (plane_offset - depth, r_small, r_entry, depth + entry_eps)
    return (plane_offset - entry_eps, r_entry, r_small, depth + entry_eps)


def _chain_tol(points) -> float:
    if not points:
        return CHAIN_TOL_ABS_M
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    extent = max(max(xs) - min(xs), max(ys) - min(ys))
    return max(CHAIN_TOL_REL * extent, CHAIN_TOL_ABS_M)


def _profile_lines(sk):
    """``sk.line`` entities that are not construction geometry.

    Reuses :func:`kenforma.sketch._spline_loop.construction_entity_ids`,
    the same flag the feature evaluator uses when it builds a profile.
    The wrapper stays in ``sk._lines``; construction is not a profile
    edge.
    """
    from kenforma.sketch._spline_loop import construction_entity_ids
    skip = construction_entity_ids(sk)
    return [ln for ln in getattr(sk, '_lines', {}).values()
            if id(ln) not in skip]


def _spine_closed_entities(sk):
    """Non-construction ``(circles, ellipses)`` of a spine sketch (#4671)."""
    from kenforma.sketch._spline_loop import construction_entity_ids
    skip = construction_entity_ids(sk)
    circles = [
        c for c in (getattr(sk, '_circles', None) or {}).values()
        if id(c) not in skip
    ]
    ellipses = [
        e for e in (getattr(sk, '_ellipses', None) or {}).values()
        if id(e) not in skip
    ]
    return circles, ellipses


def _spine_path_entities(sk):
    """``(lines, arcs, polylines)`` of a spine sketch, construction skipped.

    Same rule as the STEP ``_open_wire``: construction lines, arcs
    and polylines are not path edges, so the shader follows the
    path the solid follows. Circles and ellipses are not filtered
    here; the STEP build refuses any of them on a spine.
    """
    from kenforma.sketch._spline_loop import construction_entity_ids
    skip = construction_entity_ids(sk)

    def keep(attr):
        return [e for e in (getattr(sk, attr, None) or {}).values()
                if id(e) not in skip]

    return keep('_lines'), keep('_arcs'), keep('_polylines')


def closed_line_chain(sk):
    """Order a sketch's ``sk.line`` entities into one closed loop.

    Returns ``(points, None)`` with the loop's vertices in walk order and
    no repeat of the first point, or ``(None, reason)`` naming what is
    wrong in words a message can use.

    Construction geometry is omitted — a touching centerline is not a
    profile edge, matching the kernel. Matched on endpoint *position*
    rather than on ``SketchPoint`` identity: two coincident points
    constrained together are the same vertex to the geometry even
    though they are two objects, and the solver leaves them equal only
    to its own tolerance.
    """
    lines = _profile_lines(sk)
    if not lines:
        return None, 'the sketch has no lines'
    if len(lines) < 3:
        return None, (f'{len(lines)} line(s) cannot close a profile; '
                      f'three is the fewest that can')

    ends = [((ln.start.x, ln.start.y), (ln.end.x, ln.end.y)) for ln in lines]
    tol = _chain_tol([p for pair in ends for p in pair])

    # Vertex ids by position, within tolerance. Quadratic in the number
    # of endpoints, which is at most twice the number of lines -- eight
    # for the case this exists for.
    verts = []

    def vid(p):
        for i, q in enumerate(verts):
            if abs(p[0] - q[0]) <= tol and abs(p[1] - q[1]) <= tol:
                return i
        verts.append(p)
        return len(verts) - 1

    edges = [(vid(a), vid(b)) for a, b in ends]

    if len(verts) != len(lines):
        return None, (f'{len(lines)} lines meet at {len(verts)} distinct '
                      f'points, so they do not form one simple loop')

    adj = {}
    for idx, (a, b) in enumerate(edges):
        if a == b:
            return None, 'a line starts and ends at the same point'
        adj.setdefault(a, []).append((b, idx))
        adj.setdefault(b, []).append((a, idx))

    for v, neighbours in adj.items():
        if len(neighbours) != 2:
            return None, (f'a corner has {len(neighbours)} line(s) meeting '
                          f'at it, not 2, so the outline is open or branches')

    # Walk the loop.
    start = edges[0][0]
    order, used, current, previous_edge = [start], set(), start, None
    while True:
        step = next(((nxt, idx) for nxt, idx in adj[current]
                     if idx != previous_edge and idx not in used), None)
        if step is None:
            break
        nxt, idx = step
        used.add(idx)
        previous_edge = idx
        current = nxt
        if current == start:
            break
        order.append(current)

    if len(used) != len(lines) or current != start:
        return None, ('the lines form more than one loop, so which is the '
                      'profile is not decidable here')

    points = [verts[i] for i in order]
    hit = _self_intersection(points, tol)
    if hit is not None:
        return None, f'the outline crosses itself between {hit[0]} and {hit[1]}'
    return points, None


_NESTED_LOOP = (
    'the viewport draws one closed outline per extrude '
    'until nested-loop support lands'
)


def extrude_profile_unreadable(sk, plane_name, chain_reason):
    """Why this extrude profile must not be drawn, or None when it is exact.

    ``chain_reason`` is the refusal from :func:`closed_line_chain` when
    lines are the whole profile, and None when that chain closed or
    lines are not the whole profile.

    None means an existing single-outline path draws the profile
    exactly: one polyline on any plane; one closed line chain on any
    plane (including the rectangle fast path); one circle on XY; two
    concentric circles on XY (centre distance at most 1e-9 m); one
    ellipse on XY. ``sdf_ellipse_z`` does not read the plane, so an
    ellipse off XY is not exact.
    """
    lines = _profile_lines(sk)
    polylines = list(getattr(sk, '_polylines', {}).values())
    circles = list(getattr(sk, '_circles', {}).values())
    arcs = list(getattr(sk, '_arcs', {}).values())
    ellipses = list(getattr(sk, '_ellipses', {}).values())
    curves = list(getattr(sk, '_curves', {}).values())
    plane = (plane_name or 'XY').replace('_plane', '').upper()
    name = getattr(sk, 'name', None) or 'sketch'

    def outline(desc):
        return f"sketch '{name}' has {desc}; {_NESTED_LOOP}"

    n_l, n_p, n_c = len(lines), len(polylines), len(circles)
    n_a, n_e, n_k = len(arcs), len(ellipses), len(curves)

    if n_l and (n_c or n_a or n_e or n_p or n_k):
        return outline('lines mixed with circles or arcs')

    if n_l:
        if chain_reason:
            return outline(f'an open line outline ({chain_reason})')
        return None

    if n_p:
        if n_p != 1:
            return outline(f'{n_p} polylines')
        if n_c and not n_a and not n_e and not n_k:
            noun = 'circle' if n_c == 1 else 'circles'
            return outline(f'a polyline plus {n_c} {noun}')
        if n_e and n_c:
            return outline('an ellipse plus circles')
        if n_e or n_a or n_k:
            return outline('a polyline plus other curves')
        return None

    if n_e:
        if n_c:
            return outline('an ellipse plus circles')
        if n_e != 1 or n_a or n_k:
            if n_e != 1:
                return outline(f'{n_e} ellipses')
            return outline('an ellipse mixed with arcs or curves')
        if plane == 'XY':
            return None
        return (
            f"ellipse profile on the {plane} plane; the viewport draws "
            f"ellipse extrudes on XY only until nested-loop support lands"
        )

    if n_c and not n_a and not n_k:
        if n_c >= 3:
            return outline(f'{n_c} circles')
        if n_c == 2:
            c0, c1 = circles
            dist = math.hypot(
                float(c0.center.x) - float(c1.center.x),
                float(c0.center.y) - float(c1.center.y),
            )
            if dist > 1e-9:
                return outline('2 circles that are not concentric')
            r0, r1 = float(c0.radius), float(c1.radius)
            ri, ro = (r0, r1) if r0 <= r1 else (r1, r0)
            if ri <= 0.0:
                return outline(
                    'an annulus whose inner radius is not positive')
            if not ri < ro:
                return outline(
                    'an annulus whose inner and outer radii are equal')
            if plane == 'XY':
                return None
        else:
            if plane in ('XY', 'XZ', 'YZ'):
                return None
        return (
            f"circle profile on the {plane} plane; the viewport draws "
            f"circle extrudes on XY only until nested-loop support lands"
        )

    if n_c:
        return outline('circles mixed with arcs or curves')
    if n_a or n_k:
        return outline('arcs or curves and no closed outline')
    return outline('no closed outline')


def cut_profile_notice(sk, plane_name, cut_unread):
    """Why a cut is only partly the profile, or None when the tools are it.

    An outline mixed with circles still subtracts every circle. The
    notice keeps the extrude reason and says only those circles were
    cut. An ellipse off XY is still emitted as ``sdf_ellipse_z``; the
    notice names that plane. Circles alone, and an ellipse on XY, are
    the tools this cut already draws, so they stay silent.
    """
    if not cut_unread:
        return None
    plane = (plane_name or 'XY').replace('_plane', '').upper()
    ell = bool(getattr(sk, '_ellipses', {}))
    circles = bool(getattr(sk, '_circles', {}))
    lines = bool(_profile_lines(sk))
    polys = bool(getattr(sk, '_polylines', {}))
    if ell and plane != 'XY':
        return cut_unread
    if circles and (lines or polys) and not ell:
        return f'{cut_unread}; only the circles were cut'
    if circles or ell:
        return None
    return cut_unread


def _unreadable_rounding_refuses(sk, plane_name, rounding, profile_pts):
    """True when the caller must not take the no-field continue.

    An ellipse, a readable XY ring, and an off-XY circle fall through
    so the emitter can draw the sharp host and record the rounding on
    ``last_undrawn``. A refused annulus (``ri <= 0``, ``ri == ro``,
    not concentric, or off-XY) does not: a fillet or chamfer on it
    used to emit a zero-thickness tube or a disk (#3272 / KR-A B1).
    A profile with no exact primitive also falls through: a rounding
    on it raises the bounding-box ``FeatureBuildError`` and emits no
    ``sdf_box``. ``False`` means emit nothing for that extrude —
    several circles, several polylines, or any unreadable profile
    that has no rounding — and record the extrude on ``last_undrawn``.
    """
    if rounding is None:
        return False
    has_lines = bool(_profile_lines(sk))
    has_ellipses = bool(getattr(sk, '_ellipses', {}))
    circles = list(getattr(sk, '_circles', {}).values())
    plane = (plane_name or 'XY').replace('_plane', '').upper()
    if profile_pts is not None:
        return False
    if has_ellipses and not has_lines:
        return True
    if len(circles) == 2 and not has_lines:
        return extrude_profile_unreadable(sk, plane_name, None) is None
    if circles and not has_lines:
        _node, _suffix, r_size, r_sides = rounding
        if r_sides is not None:
            return True
        if plane != 'XY':
            return True
        if float(r_size) >= float(circles[0].radius):
            return True
        return False
    return True


def open_line_chain(sk):
    """Order a sketch's ``sk.line`` entities into one open path.

    Returns ``(points, None)`` with vertices in walk order, or
    ``(None, reason)``. A single line is two points. A closed
    loop is refused — that is a section, not a sweep spine.
    Matched on endpoint position, same tolerance as
    :func:`closed_line_chain`.
    """
    lines = _profile_lines(sk)
    if not lines:
        return None, 'the sketch has no lines'

    ends = [((ln.start.x, ln.start.y), (ln.end.x, ln.end.y)) for ln in lines]
    tol = _chain_tol([p for pair in ends for p in pair])
    verts = []

    def vid(p):
        for i, q in enumerate(verts):
            if abs(p[0] - q[0]) <= tol and abs(p[1] - q[1]) <= tol:
                return i
        verts.append(p)
        return len(verts) - 1

    edges = [(vid(a), vid(b)) for a, b in ends]
    adj = {}
    for idx, (a, b) in enumerate(edges):
        if a == b:
            return None, 'a line starts and ends at the same point'
        adj.setdefault(a, []).append((b, idx))
        adj.setdefault(b, []).append((a, idx))

    if any(len(neigh) > 2 for neigh in adj.values()):
        return None, 'the outline branches'
    end_verts = [v for v, neigh in adj.items() if len(neigh) == 1]
    if len(end_verts) == 0:
        return None, ('the lines form a closed loop, so they are a '
                      'section, not a spine')
    if len(end_verts) != 2:
        return None, 'the lines do not form a single open path'

    start = end_verts[0]
    order, used, current, previous_edge = [start], set(), start, None
    while True:
        step = next(((nxt, idx) for nxt, idx in adj[current]
                     if idx != previous_edge and idx not in used), None)
        if step is None:
            break
        nxt, idx = step
        used.add(idx)
        previous_edge = idx
        current = nxt
        order.append(current)

    if len(used) != len(lines):
        return None, 'the lines form more than one path'
    return [verts[i] for i in order], None


def _collapse_open_stations(pts):
    """Drop consecutive duplicates; keep an explicit open polyline."""
    if not pts:
        return None
    cleaned = [pts[0]]
    for p in pts[1:]:
        if math.hypot(p[0] - cleaned[-1][0], p[1] - cleaned[-1][1]) > 1e-12:
            cleaned.append(p)
    return cleaned if len(cleaned) >= 2 else None


def _spine_xy_to_world(plane, off, x, y):
    """Sketch ``(x, y)`` plus plane offset → world SI metres.

    Same convention as the torus seed and
    :func:`kenforma.geometry.sketch_frame.sketch_plane_frame`:
    XY @ off → (x, y, off); XZ @ off → (x, off, y); YZ @ off → (off, x, y).
    """
    if plane == 'XZ':
        return (x, off, y)
    if plane == 'YZ':
        return (off, x, y)
    return (x, y, off)


def _segment_orthonormal(a, b):
    """``((xx,xy,xz), (yx,yy,yz), (zx,zy,zz), length)`` along ``a→b``.

    Local +Z is the segment. Used so ``sdf_frustum`` (which lives on
    +Z from the origin) can follow an arbitrary spine chord.
    """
    dx, dy, dz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    h = math.sqrt(dx * dx + dy * dy + dz * dz)
    if h < 1e-12:
        return None
    zx, zy, zz = dx / h, dy / h, dz / h
    if abs(zx) < 0.9:
        hx, hy, hz = 1.0, 0.0, 0.0
    else:
        hx, hy, hz = 0.0, 1.0, 0.0
    xx = hy * zz - hz * zy
    xy = hz * zx - hx * zz
    xz = hx * zy - hy * zx
    xl = math.sqrt(xx * xx + xy * xy + xz * xz)
    xx, xy, xz = xx / xl, xy / xl, xz / xl
    yx = zy * xz - zz * xy
    yy = zz * xx - zx * xz
    yz = zx * xy - zy * xx
    return (xx, xy, xz), (yx, yy, yz), (zx, zy, zz), h


def _radii_along_path(stations, r_start, r_end):
    """One radius per station, interpolated by chord length."""
    if len(stations) < 2:
        return None
    lengths = []
    for a, b in zip(stations, stations[1:]):
        dx, dy, dz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        lengths.append(math.sqrt(dx * dx + dy * dy + dz * dz))
    total = sum(lengths)
    if total < 1e-12:
        return None
    radii = [float(r_start)]
    acc = 0.0
    for length in lengths:
        acc += length
        t = acc / total
        radii.append(float(r_start) + (float(r_end) - float(r_start)) * t)
    return radii


def _segments_properly_cross(a, b, c, d, tol) -> bool:
    """Do segments ``ab`` and ``cd`` cross at an interior point?

    Orientation signs, with a tolerance so a vertex sitting exactly on
    another edge is not read as a crossing by float noise alone.
    """
    def cross(o, p, q):
        return ((p[0] - o[0]) * (q[1] - o[1])
                - (p[1] - o[1]) * (q[0] - o[0]))

    scale = max(tol, 1e-30)
    d1, d2 = cross(c, d, a), cross(c, d, b)
    d3, d4 = cross(a, b, c), cross(a, b, d)
    if abs(d1) <= scale or abs(d2) <= scale \
            or abs(d3) <= scale or abs(d4) <= scale:
        return False                       # touching, not crossing
    return (d1 > 0) != (d2 > 0) and (d3 > 0) != (d4 > 0)


def _self_intersection(points, tol):
    """The first crossing pair of non-adjacent edges, or None."""
    n = len(points)
    for i in range(n):
        a, b = points[i], points[(i + 1) % n]
        for j in range(i + 1, n):
            if j == i or (j + 1) % n == i or (i + 1) % n == j:
                continue               # adjacent edges share a vertex
            c, d = points[j], points[(j + 1) % n]
            if _segments_properly_cross(a, b, c, d, tol):
                return (i, j)
    return None


def axis_aligned_rectangle(points):
    """``(cx, cy, half_w, half_h)`` if these four vertices are an
    axis-aligned rectangle, else None.

    Worth its own branch because ``sdf_box`` is *exact* for one, where
    the polygon walk costs four ``_sdPolygonEdge`` calls on every step of
    every ray for the same field. `docs/STATUS.md` records profile
    complexity as the viewport's dominant cost.
    """
    if points is None or len(points) != 4:
        return None
    xs = sorted({round(p[0], 12) for p in points})
    ys = sorted({round(p[1], 12) for p in points})
    if len(xs) != 2 or len(ys) != 2:
        return None
    tol = _chain_tol(points)
    corners = {(round(x, 12), round(y, 12)) for x in xs for y in ys}
    if {(round(p[0], 12), round(p[1], 12)) for p in points} != corners:
        return None
    w, h = xs[1] - xs[0], ys[1] - ys[0]
    if w <= tol or h <= tol:
        return None
    return (xs[0] + w / 2, ys[0] + h / 2, w / 2, h / 2)


# ── How a revolved rectangle is drawn ───────────────────────────────────────

#: A ``revolve`` emits its profile as an unrolled polygon walk in the
#: meridian ``(r, z)`` half-plane — one ``_sdPolygonEdge`` call per
#: profile edge, on every step of every ray. For an **axis-aligned
#: rectangle** that walk is computing a 2-D box, and a 2-D box is four
#: subtractions and a length.
#:
#: 14 of the 24 revolve profiles in ``examples/`` are axis-aligned
#: rectangles, every one of them a full 2*pi revolution:
#:
#:     solid (the profile reaches the axis)   6
#:     tube  (it stands off the axis)         8
#:
#: and three of them — ``starfighter_fuselage.Socket``,
#: ``starfighter_engine.Intake``, ``starfighter_cannon.MuzzleBore`` —
#: are on three of the four part definitions in the scene every
#: frame-time number of record is measured on. That is what makes this
#: worth an A/B where the extrude-side version of the same idea
#: (:data:`_rect_path`, #396's follow-up) was worth little.
#:
#: **Why it is exact.** A surface of revolution's 3-D distance is the
#: 2-D distance in the meridian plane wherever ``r > 0``, which is
#: everywhere the profile is. For a **tube** the box is the profile and
#: the field is unchanged to float noise. For a **solid** the authored
#: rectangle has an edge lying *on* the axis, which is not a surface;
#: the polygon walk measures to it anyway and so returns a distance
#: smaller than the truth near the axis, inside the solid. The box drops
#: that edge — one-sided in ``r`` — so it returns the true distance
#: there. Both are valid sphere-tracing bounds and the box is the
#: tighter one; outside the solid the two agree exactly, which is where
#: a primary ray spends its steps.
#:
#: **``'polygon'`` is the default and nothing in the app sets this.**
#: The arms exist so ``run_render_benchmark.py --ab revolve-rect`` can
#: put a ratio on it.
REVOLVE_RECT_MODES = ('polygon', 'box')

_revolve_rect = 'polygon'


def revolve_rect() -> str:
    """How a revolved axis-aligned rectangle is drawn. Read at emit
    time, not import time — the same contract as :func:`dispatch`."""
    return _revolve_rect


def set_revolve_rect(mode: str) -> str:
    """Override :func:`revolve_rect`, returning the previous value.

    A benchmark and test knob. Nothing in the shipping path calls it and
    the default is the shipped behaviour.
    """
    global _revolve_rect
    if mode not in REVOLVE_RECT_MODES:
        raise ValueError(
            f'revolve rect mode {mode!r} is not one of {REVOLVE_RECT_MODES}')
    previous = _revolve_rect
    _revolve_rect = mode
    return previous


#: Below this, in metres, a revolve profile's inner radius is *on* the
#: axis and the solid it sweeps is a cylinder rather than a tube. One
#: micron: tight enough that a real 1 um wall is still a tube, loose
#: enough to absorb a profile authored in inches and converted.
REVOLVE_AXIS_EPS_M = 1.0e-6


def _resolve_revolve_axis(axis_name, axis_point, axis_dir):
    """Return ``(origin_3, unit_dir_3)`` in SI metres for a revolve feature."""
    ap = tuple(float(c) for c in (axis_point or (0.0, 0.0, 0.0)))
    if axis_dir is not None:
        dx, dy, dz = float(axis_dir[0]), float(axis_dir[1]), float(axis_dir[2])
    else:
        tok = str(axis_name or 'Z').strip().upper()
        table = {
            'X': (1.0, 0.0, 0.0), '+X': (1.0, 0.0, 0.0), '-X': (-1.0, 0.0, 0.0),
            'Y': (0.0, 1.0, 0.0), '+Y': (0.0, 1.0, 0.0), '-Y': (0.0, -1.0, 0.0),
            'Z': (0.0, 0.0, 1.0), '+Z': (0.0, 0.0, 1.0), '-Z': (0.0, 0.0, -1.0),
        }
        dx, dy, dz = table.get(tok, (0.0, 0.0, 1.0))
    n = math.sqrt(dx * dx + dy * dy + dz * dz) or 1.0
    return ap, (dx / n, dy / n, dz / n)


def _sketch_pt_to_revolve_rz(u: float, v: float, plane_frame, axis_origin, axis_dir) -> tuple[float, float]:
    """Map 2D sketch point ``(u, v)`` (SI metres) to revolve meridian ``(r, z)``.

    Lifts ``(u, v)`` to 3D via ``plane_frame`` (origin + u*ax_x + v*ax_y) and
    projects ``P - axis_origin`` onto unit ``axis_dir``.
    """
    if plane_frame is None:
        return (abs(float(u)), float(v))
    ox, oy, oz = plane_frame.origin
    ux, uy, uz = plane_frame.ax_x
    vx, vy, vz = plane_frame.ax_y
    px = ox + u * ux + v * vx
    py = oy + u * uy + v * vy
    pz = oz + u * uz + v * vz
    dx = px - axis_origin[0]
    dy = py - axis_origin[1]
    dz = pz - axis_origin[2]
    ax, ay, az = axis_dir
    z = dx * ax + dy * ay + dz * az
    rx = dx - z * ax
    ry = dy - z * ay
    rz = dz - z * az
    r = math.sqrt(rx * rx + ry * ry + rz * rz)
    return (r, z)


def _revolve_circle_seed(sk, plane_frame=None, axis_origin=None, axis_dir=None):
    """``(R, z0, r)`` for a single circular revolve section, or None.

    Maps the circle centre into the revolve meridian ``(r, z)`` frame via
    :func:`_sketch_pt_to_revolve_rz` when ``plane_frame`` is supplied so
    ``XZ_plane + axis='X'`` (and other sketch-u axes) do not swap radial
    and axial coordinates.
    """
    if sk is None:
        return None
    circles = list(getattr(sk, '_circles', {}).values())
    if len(circles) != 1:
        return None
    if (getattr(sk, '_polylines', None)
            or _profile_lines(sk)
            or getattr(sk, '_ellipses', None)
            or getattr(sk, '_arcs', None)):
        return None
    circ = circles[0]
    r = float(circ.radius)
    if r <= 0.0:
        return None
    R, z0 = _sketch_pt_to_revolve_rz(
        float(circ.center.x), float(circ.center.y),
        plane_frame, axis_origin or (0.0, 0.0, 0.0), axis_dir or (0.0, 0.0, 1.0),
    )
    return (R, z0, r)


def _revolve_rz_expr(axis_name, axis_point, axis_dir):
    """GLSL ``vec2(r, z)`` for a query point about the revolve axis."""
    ap = axis_point
    ad = axis_dir
    if axis_name == 'Z' and ap == [0, 0, 0]:
        return 'vec2(length(p.xy), p.z)'
    if axis_name == 'X' and ap == [0, 0, 0]:
        return 'vec2(length(p.yz), p.x)'
    if axis_name == 'Y' and ap == [0, 0, 0]:
        return 'vec2(length(p.xz), p.y)'
    Qx, Qy, Qz = ap
    Dx, Dy, Dz = ad
    return (
        f'vec2('
        f'length(p - (vec3({Qx:.6f},{Qy:.6f},{Qz:.6f}) + '
        f'dot(p - vec3({Qx:.6f},{Qy:.6f},{Qz:.6f}), '
        f'vec3({Dx:.6f},{Dy:.6f},{Dz:.6f})) * '
        f'vec3({Dx:.6f},{Dy:.6f},{Dz:.6f}))), '
        f'dot(p - vec3({Qx:.6f},{Qy:.6f},{Qz:.6f}), '
        f'vec3({Dx:.6f},{Dy:.6f},{Dz:.6f}))'
        f')'
    )


def _revolve_circle_field_glsl(R, z0, r, axis_name, axis_point, axis_dir):
    """GLSL expression for a revolved circle.

    Principal axes through the origin emit ``sdf_torus`` (the
    advertised primitive; tube about Y, world permuted into that
    frame). A custom or offset axis uses the lathed circle in
    ``(r, z)`` — the same field, the only form that reaches a
    CUSTOM axis.
    """
    ap = axis_point
    if axis_name == 'Z' and ap == [0, 0, 0]:
        return (
            f'sdf_torus(vec3(p.x, p.z - {z0:.6f}, p.y), '
            f'{R:.6f}, {r:.6f})')
    if axis_name == 'X' and ap == [0, 0, 0]:
        return (
            f'sdf_torus(vec3(p.y, p.x - {z0:.6f}, p.z), '
            f'{R:.6f}, {r:.6f})')
    if axis_name == 'Y' and ap == [0, 0, 0]:
        return (
            f'sdf_torus(vec3(p.x, p.y - {z0:.6f}, p.z), '
            f'{R:.6f}, {r:.6f})')
    rz = _revolve_rz_expr(axis_name, axis_point, axis_dir)
    return f'(length({rz} - vec2({R:.6f}, {z0:.6f})) - {r:.6f})'


# ── Which profiles reach the sdf_box fast path ───────────────────────────────

#: ``axis_aligned_rectangle`` above turns a four-corner rectangle into
#: one ``sdf_box``, where the polygon walk costs four ``_sdPolygonEdge``
#: calls on every step of every ray for exactly the same field. #396
#: took that path for a **closed line chain on an XY sketch** only,
#: because that was the case it already reached through the bounding
#: box and could therefore be proved not to change any emitted shader.
#:
#: Both of those restrictions leave the rest of the win on the table.
#: What that win is, counted by the feature that *consumes* each
#: polyline rather than by scanning sketches — the box path lives in the
#: extrude branch, so a rectangle a revolve consumes sweeps a cylinder
#: and can never take it:
#:
#:     consumed by revolve      24 polylines, 14 of them rectangles
#:     consumed by extrude      11 polylines,  6 of them rectangles
#:     consumed by cut_extrude   1 polyline,   0
#:
#: So six profiles, on five parts: ``coffee_mug.Handle`` (YZ),
#: ``gusset_weldment.Base`` (XY) and ``.Web`` (XZ),
#: ``sae_manifold.Block`` (XY), ``starfighter_fuselage.RootPad`` (XZ),
#: ``transparency_inner.Vane0`` (XY). On the starfighter — the scene
#: every frame-time number of record is measured on — that is one
#: profile of four part definitions, and it is on **XZ**, so lifting the
#: polyline restriction without the plane one buys that scene nothing.
#:
#: ``'all'`` lifts both restrictions: a single ``sk.polyline`` is read as
#: the rectangle it is, and XZ and YZ sketches emit the box with their
#: own axes swizzled the way the general polygon branch below already
#: does. The field is identical either way — an axis-aligned box is
#: ``sdf_box`` exactly — so this is a cost change, not a fidelity one,
#: and ``tests/test_gpu_rect_path.py`` pins the two arms agreeing
#: numerically through ``glsl_eval``.
#:
#: **``'chain-xy'`` is the default and nothing in the app sets this.**
#: The arms exist so ``run_render_benchmark.py --ab rect-path`` can put a
#: ratio on it; llvmpipe has been wrong in sign three times and this one
#: changes the shipped frame, so it waits for the card.
RECT_PATH_MODES = ('chain-xy', 'all')

_rect_path = 'chain-xy'


def rect_path() -> str:
    """Which profiles reach the ``sdf_box`` fast path. Read at emit
    time, not import time — the same contract as :func:`dispatch`."""
    return _rect_path


def set_rect_path(mode: str) -> str:
    """Override :func:`rect_path`, returning the previous value.

    A benchmark and test knob, like :func:`set_dispatch`. Nothing in the
    shipping path calls it and the default is the shipped behaviour.
    """
    global _rect_path
    if mode not in RECT_PATH_MODES:
        raise ValueError(
            f'rect path mode {mode!r} is not one of {RECT_PATH_MODES}')
    previous = _rect_path
    _rect_path = mode
    return previous


#: Paint-field AABB guards around trusted ``cut_extrude`` subtracts
#: only. Trusted extrude unions stay open. ``'auto'`` (the default)
#: turns them on at ``FEATURE_BVH_MIN_LEAVES`` (65). Below that the
#: emitted GLSL is byte-identical to an ``'off'`` compile.
#: ``'on'`` / ``'off'`` are the test knobs.
BOOL_CULL_MODES = ('auto', 'on', 'off')

_bool_cull = 'auto'


def bool_cull() -> str:
    """``'auto'``, ``'on'``, or ``'off'``. Read at compile time."""
    return _bool_cull


def set_bool_cull(mode: str) -> str:
    """Override :func:`bool_cull`, returning the previous value.

    Nothing in the shipping path calls this. The viewport constructs
    ``GlslSdfCompiler()`` and keeps the auto default.
    """
    global _bool_cull
    if mode not in BOOL_CULL_MODES:
        raise ValueError(
            f'bool-cull mode {mode!r} is not one of {BOOL_CULL_MODES}')
    previous = _bool_cull
    _bool_cull = mode
    return previous


# ── How an assembly dispatches to its instances (R1 stage 1b) ────────────────

#: ``'instance'`` ships: one ``sdf_part_N`` wrapper per instance, each
#: holding its inverse transform as folded constants, and a dispatch
#: chain with one branch per instance. Both grow with the instance count
#: while the geometry does not, and at a thousand instances the 312 KB
#: that produces is OOM-killed inside ``glCompileShader``
#: (``docs/gpu-1000-instance-compile-2026-09-08.md``).
#:
#: ``'shape'`` is R1 stage 1b: the transform moves into a texture
#: (:mod:`kenforma.gpu.transform_texture`) and the chain is over
#: *distinct shapes*. The starfighter's thirteen branches become four; a
#: thousand instances of one part become one, and the scene shader stops
#: growing with the instance count.
#:
#: **'shape' is the default as of 2026-09-09**, on the card's answer.
#: The change trades a constant the driver folds for a matrix multiply
#: and a texture fetch, and whether that is worth paying at thirteen
#: instances was never a question a software rasteriser could settle:
#: llvmpipe measured shape **1.15x slower** (3 495.7 -> 4 004.6 ms).
#:
#: Andrew's RTX PRO 2000, starfighter at 1854x1131, timer_query, n=120,
#: gpu ms median:
#:
#:     instance   159.1 ms
#:     shape      143.8 ms      1.11x FASTER, 7.0 fps
#:
#: Opposite in sign to llvmpipe, which is why the pair was emitted rather
#: than argued about. ``'instance'`` stays reachable through
#: :func:`set_dispatch` so the A/B can be re-run, and because it is what
#: every number of record before this date was measured on.
_dispatch = 'shape'

#: The modes :func:`set_dispatch` accepts.
DISPATCH_MODES = ('instance', 'shape')


def dispatch() -> str:
    """Which dispatch mode is selected. Read at emit time, not import
    time — the same contract as :func:`kenforma.bvh.exact_k`."""
    return _dispatch


def set_dispatch(mode: str) -> str:
    """Override :func:`dispatch`, returning the previous value.

    A benchmark and test knob. Only
    ``scripts/run_render_benchmark.py --dispatch`` and the tests set it;
    nothing in the shipping path does, and the default is the shipped
    behaviour.
    """
    global _dispatch
    if mode not in DISPATCH_MODES:
        raise ValueError(
            f'dispatch mode {mode!r} is not one of {DISPATCH_MODES}')
    previous = _dispatch
    _dispatch = mode
    return previous


# ── GLSL SDF compiler ─────────────────────────────────────────────────────────

#: Assemblies with this many parts or fewer emit a flat union. Above
#: it the TLAS is a texture-walked BVH whose GLSL does not name the
#: instance count, so spawn / delete can keep that emit.
BVH_THRESHOLD = 4


def _elapsed_ms(t0: float) -> float:
    return (time.perf_counter() - t0) * 1000.0


#: Reason on the shared Not-drawn label when a placement-tagged
#: plane is left out of the walk. The compiler emits ``1e9`` for that
#: feature, so the viewport draws nothing. Export STEP
#: (``FeatureEvaluator``) builds the solid. The widget is
#: ``undrawnNotice``.
ANGLED_PLANE_SDF = (
    "the viewport can't draw features on an angled datum plane yet; "
    "Export STEP builds the solid"
)
#: Reason when a loft contains a wrapped section, mixed or not.
#: The viewport draws nothing. Export STEP builds the solid.
WRAPPED_SECTION_LOFT_SDF = (
    "the viewport can't draw a loft of wrapped sections yet; "
    "Export STEP builds the solid"
)


def _notice_features(part):
    from kenforma.part.active import active_feature_nodes

    if getattr(part, '_features', None) is not None:
        return active_feature_nodes(part)
    return list(getattr(part, 'features', ()) or ())


def _feature_named(part, name):
    if not isinstance(name, str):
        return None
    for feature in getattr(part, 'features', ()) or ():
        if feature.name == name:
            return feature
    return None


def _sketch_placement(part, sketch_name):
    """Placement tag of the sketch plane, or ``None`` when untagged."""
    if not isinstance(sketch_name, str):
        return None
    for feature in getattr(part, 'features', ()) or ():
        if getattr(feature, 'kind', None) not in PROFILE_SKETCH_KINDS:
            continue
        params = feature.params or {}
        sketch = params.get('sketch')
        if (feature.name != sketch_name
                and getattr(sketch, 'name', None) != sketch_name):
            continue
        return getattr(params.get('plane_obj'), 'placement', None)
    return None


def loft_sdf_phrase(part, node):
    """Notice phrase for a loft the SDF compiler must not shade.

    A wrapped section wins over an angled planar section in the same
    loft, including a mix of one planar end and wrapped stations.
    """
    names = list((getattr(node, 'params', None) or {}).get('sketches') or [])
    angled = False
    for name in names:
        feature = _feature_named(part, name)
        if feature is not None and feature.kind == 'wrapped_section':
            return WRAPPED_SECTION_LOFT_SDF
        if _sketch_placement(part, name):
            angled = True
    if angled:
        return ANGLED_PLANE_SDF
    return None


def _profile_is_placed(part, node) -> bool:
    params = getattr(node, 'params', None) or {}
    keys = ('sketch_start', 'sketch_end') if node.kind == 'sweep' else ('sketch',)
    return any(_sketch_placement(part, params.get(key)) for key in keys)


def _oriented_circle_uv(sk):
    """``(cx, cy, r)`` for one closed circle or a full-sweep arc.

    Mixed lines / polylines / ellipses stay ``None`` so the shared
    emit gate still notices those. A lone 360° arc is the same pad
    as ``sk.circle``.
    """
    if sk is None:
        return None
    if (_profile_lines(sk) or getattr(sk, '_polylines', {})
            or getattr(sk, '_ellipses', {})):
        return None
    circles = list(getattr(sk, '_circles', {}).values())
    arcs = list(getattr(sk, '_arcs', {}).values())
    if len(circles) == 1 and not arcs:
        circ = circles[0]
        return (float(circ.center.x), float(circ.center.y), float(circ.radius))
    if len(arcs) == 1 and not circles:
        arc = arcs[0]
        if abs(abs(float(arc.sweep_angle)) - 2.0 * math.pi) > 1e-6:
            return None
        return (float(arc.center.x), float(arc.center.y), float(arc.radius))
    return None


def _rib_profile_uv(sk):
    """Open-path vertices in sketch UV, or ``None``."""
    from kenforma.part.rib import _sketch_profile_uv

    pts = _sketch_profile_uv(sk)
    if pts is not None:
        return pts
    if sk is None:
        return None
    from kenforma.geometry.sweep_path import _construction_entity_ids
    skip = _construction_entity_ids(sk)
    arcs = [
        arc for arc in (getattr(sk, '_arcs', None) or {}).values()
        if id(arc) not in skip
    ]
    if len(arcs) == 1:
        arc = arcs[0]
        start = arc.start_point
        mid = arc.point_at(0.5)
        end = arc.end_point
        return [
            (float(start.x), float(start.y)),
            (float(mid.x), float(mid.y)),
            (float(end.x), float(end.y)),
        ]
    return None


def _rib_fill_polygon_uv(pts, body_boxes_uv=None, fill_flip: bool = False):
    """Closed UV polygon the viewport extrudes for a parallel rib.

    Fill uses the kernel rule in
    :func:`kenforma.part.rib.rib_fill_polygon_uv`, including
    ``fill_flip``. Thickness-side ``flip`` is applied by
    :func:`kenforma.part.rib.thickness_offsets_mm`, not here.
    """
    from kenforma.part.rib import rib_fill_polygon_uv
    return rib_fill_polygon_uv(
        pts, body_boxes_uv=body_boxes_uv, fill_flip=fill_flip)


def _thicken_open_uv(pts, t_neg: float, t_pos: float):
    """Offset an open UV chain into a closed strip."""
    if pts is None or len(pts) < 2:
        return None
    (x0, y0), (x1, y1) = pts[0], pts[-1]
    dx, dy = x1 - x0, y1 - y0
    length = (dx * dx + dy * dy) ** 0.5
    if length <= 1e-15:
        return None
    nx, ny = -dy / length, dx / length
    left = [(x + nx * t_pos, y + ny * t_pos) for x, y in pts]
    right = [(x - nx * t_neg, y - ny * t_neg) for x, y in reversed(pts)]
    return left + right


def _oriented_profile_pts(sk):
    """Closed polyline or line-chain vertices, or ``None``.

    Lines plus an arc, ellipse, or circle are not a placeable profile.
    A lone closed circle / full-sweep arc is :func:`_oriented_circle_uv`.
    """
    if sk is None:
        return None
    has_lines = bool(_profile_lines(sk))
    has_polylines = bool(getattr(sk, '_polylines', {}))
    has_circles = bool(getattr(sk, '_circles', {}))
    has_ellipses = bool(getattr(sk, '_ellipses', {}))
    has_arcs = bool(getattr(sk, '_arcs', {}))
    mixed = has_circles or has_ellipses or has_arcs
    if has_polylines and not has_lines and not mixed:
        return [tuple(pt) for pt in list(sk._polylines.values())[0].points_si]
    if has_lines and not has_polylines and not mixed:
        pts, _why = closed_line_chain(sk)
        return pts
    return None


def _sketch_feature_for(part, sk_or_name):
    name = sk_or_name
    if not isinstance(name, str):
        name = getattr(sk_or_name, 'name', None)
    for feature in getattr(part, 'features', ()) or ():
        if getattr(feature, 'kind', None) not in PROFILE_SKETCH_KINDS:
            continue
        params = feature.params or {}
        sketch = params.get('sketch')
        if feature.name == name or sketch is sk_or_name:
            return feature
        if name and getattr(sketch, 'name', None) == name:
            return feature
    return None


def _frame_point(frame, u, v, w):
    """World point ``o + u·x̂ + v·ŷ + w·n̂`` on a sketch frame."""
    origin, ax_x, ax_y, normal = (
        frame.origin, frame.ax_x, frame.ax_y, frame.normal)
    return (
        origin[0] + u * ax_x[0] + v * ax_y[0] + w * normal[0],
        origin[1] + u * ax_x[1] + v * ax_y[1] + w * normal[1],
        origin[2] + u * ax_x[2] + v * ax_y[2] + w * normal[2],
    )


def _sketch_uv_bbox(sk):
    """Axis-aligned profile box in sketch u/v, or ``None``."""
    if sk is None:
        return None
    us, vs = [], []
    for circ in getattr(sk, '_circles', {}).values():
        radius = float(circ.radius)
        us += [circ.center.x - radius, circ.center.x + radius]
        vs += [circ.center.y - radius, circ.center.y + radius]
    for arc in getattr(sk, '_arcs', {}).values():
        radius = float(arc.radius)
        us += [arc.center.x - radius, arc.center.x + radius]
        vs += [arc.center.y - radius, arc.center.y + radius]
    for polyline in getattr(sk, '_polylines', {}).values():
        xmin, ymin, xmax, ymax = polyline.bounding_box_si()
        us += [xmin, xmax]
        vs += [ymin, ymax]
    for point in getattr(sk, '_points', {}).values():
        if getattr(point, 'name', '') != 'origin':
            us.append(float(point.x))
            vs.append(float(point.y))
    if not us or not vs:
        return None
    return (min(us), max(us), min(vs), max(vs))


def _oriented_extrude_spec(part, node):
    """``(frame, pts, circle)`` when a placed extrude can emit, else ``None``.

    ``pts`` is a closed polyline; ``circle`` is ``(cx, cy, r)`` in
    sketch UV. Exactly one of the two is set.
    """
    if getattr(node, 'kind', None) != 'extrude':
        return None
    params = getattr(node, 'params', None) or {}
    sketch_ref = params.get('sketch')
    sketch_name = (sketch_ref if isinstance(sketch_ref, str)
                   else getattr(sketch_ref, 'name', None))
    if not _sketch_placement(part, sketch_name):
        return None
    feature = _sketch_feature_for(part, sketch_ref)
    if feature is None:
        return None
    from kenforma.geometry.sketch_frame import placed_sketch_frame

    frame = placed_sketch_frame((feature.params or {}).get('plane_obj'))
    if frame is None:
        return None
    sketch = (feature.params or {}).get('sketch')
    circle = _oriented_circle_uv(sketch)
    if circle is not None:
        return frame, None, circle
    pts = _oriented_profile_pts(sketch)
    if pts is None or len(pts) < 3:
        return None
    return frame, pts, None


def _oriented_extrude_ready(part, node) -> bool:
    """True when a placement-tagged extrude can emit an oriented prism."""
    return _oriented_extrude_spec(part, node) is not None


def _extrude_along_normal(direction, normal) -> float:
    """``+1`` along +n, ``-1`` along −n. Off-axis falls back to ``+1``."""
    from kenforma.geometry._propagation import _prism_sign

    sign = _prism_sign(direction, normal)
    return 1.0 if sign is None else float(sign)


def _pattern_seed_feature(part, node):
    feat_ref = (getattr(node, 'params', None) or {}).get('feature')
    if isinstance(feat_ref, str):
        return _feature_named(part, feat_ref)
    return feat_ref


def sdf_notice_rows(part) -> list:
    """``(feature name, phrase)`` for solids left out of the SDF."""
    from kenforma.geometry.sweep_path import is_general_sweep, sweep_notice

    rows = []
    for feature in _notice_features(part):
        kind = getattr(feature, 'kind', None)
        if kind == 'loft':
            phrase = loft_sdf_phrase(part, feature)
            if phrase:
                rows.append((feature.name, phrase))
        elif kind == 'sweep' and is_general_sweep(
                getattr(feature, 'params', None) or {}):
            rows.append((feature.name, sweep_notice(feature.name)))
        elif kind in ('extrude', 'cut_extrude', 'revolve', 'sweep'):
            if kind == 'extrude' and _oriented_extrude_ready(part, feature):
                continue
            if _profile_is_placed(part, feature):
                rows.append((feature.name, ANGLED_PLANE_SDF))
        elif kind in ('pattern_circular', 'mirror'):
            seed = _pattern_seed_feature(part, feature)
            if seed is not None and _profile_is_placed(part, seed):
                rows.append((feature.name, ANGLED_PLANE_SDF))
    return rows


@dataclass(frozen=True)
class AssemblyCompileStats:
    """What the last :meth:`GlslSdfCompiler.compile_assembly` produced.

    The scale ladder (1k → 10k → 100k → 1M) needs instance count and
    CPU rebuild cost as first-class numbers. Frame time still needs the
    laptop; this is the half that runs anywhere.

    ``bvh_build_ms`` is the SAH build only on a rebuild, or the
    leaf-and-ancestor walk on a refit. ``compile_ms`` is the whole
    call. A scene below the BVH threshold leaves ``bvh_node_count``
    at 0 and ``bvh_build_ms`` at 0.0.

    ``update`` is the Bauer/Li kind this call honoured: ``rebuild``
    emits GLSL; ``refit`` / ``reuse`` skip emit. ``emitted`` is the
    boolean the viewport uses to skip ``_rebuild_shader``.
    ``rebuilt_shapes`` is how many ``sdf_partdef`` bodies this call
    compiled: all of them on ``compile_assembly``, one (or a few)
    dirty BLAS on an incremental solid edit, zero on refit / reuse.
    """
    instance_count: int
    distinct_shapes: int
    bvh_node_count: int
    sdf_chars: int
    compile_ms: float
    bvh_build_ms: float
    dispatch: str
    child_order: str
    update: str
    emitted: bool
    rebuilt_shapes: int


def _shared_contour_message(name, left, right, shared):
    """Same sentence as ``FeatureEvaluator._add_fillet_sets``.

    Equal radii use it too. The old wording said ``two radii`` even
    when both sets carried the same radius.
    """
    def edge_on(group):
        edges, sides = group[2], group[4]
        for ident, side in zip(edges, sides):
            if side in shared:
                return ident
        return edges[0] if edges else '?'

    def millimetres(radius_si):
        return f'{float(radius_si) * 1000.0:g}'

    left_edge = edge_on(left)
    right_edge = edge_on(right)
    return (
        f"'{name}' puts {left_edge} "
        f"(set {left[3]}, {millimetres(left[1])} mm) and {right_edge} "
        f"(set {right[3]}, {millimetres(right[1])} mm) on one contour."
    )


def compose_part_pose(transform, part) -> np.ndarray:
    """``T @ T_part_pose``, skipping the multiply when the pose is identity.

    The single place a world transform absorbs a part pose. Viewport
    bounds, face pick, and ``_effective_world_transform`` all call this.
    """
    if transform is None:
        T = np.eye(4, dtype=float)
    else:
        T = np.asarray(transform, dtype=float)
    if part is None:
        return T
    pose = getattr(part, '_pose', None)
    if pose is None:
        return T
    P = np.asarray(pose, dtype=float)
    if np.array_equal(P, np.eye(4)):
        return T
    return T @ P


def assembly_viewport_leaves(assembly):
    """Return all active leaf instances for viewport compilation and framing.

    Fast path: when ``assembly`` has no nested ``subassemblies``, returns
    ``assembly.instances`` directly (zero overhead on flat 10k/1M scenes).
    When nested subassemblies exist, collects visible non-suppressed leaf
    instances across the full hierarchy and stamps ``_viewport_qual_name``.
    """
    if not getattr(assembly, 'subassemblies', None):
        return getattr(assembly, 'instances', ()) or ()

    direct_ids = {id(i) for i in (getattr(assembly, 'instances', ()) or ())}
    leaves = []

    def _walk(asm, prefix: str = '') -> None:
        for inst in getattr(asm, 'instances', ()) or ():
            if bool(getattr(inst, 'suppressed', False)):
                continue
            raw = str(getattr(inst, 'name', '') or '')
            qual = f'{prefix}.{raw}' if (prefix and raw and not raw.startswith(f'{prefix}.')) else (raw or prefix)
            try:
                inst._viewport_qual_name = qual
            except Exception:
                pass
            if id(inst) not in direct_ids and getattr(inst, 'transform', None) is not None:
                try:
                    inst._world_leaf_transform = np.array(inst.transform, dtype=float, copy=True)
                except Exception:
                    pass
            leaves.append(inst)
        for nested in getattr(asm, 'subassemblies', ()) or ():
            if bool(getattr(nested, 'suppressed', False)):
                continue
            child = getattr(nested, 'assembly', None)
            if child is None:
                continue
            sname = str(getattr(nested, 'name', '') or '')
            nxt = f'{prefix}.{sname}' if (prefix and sname and not sname.startswith(f'{prefix}.')) else (sname or prefix)
            _walk(child, nxt)

    _walk(assembly)
    return leaves


def instance_world_transform(inst) -> np.ndarray:
    """``(_initial_transform or transform) @ part.pose``.

    Flat assembly instances keep ``_initial_transform`` priority (so mate solves
    do not walk the camera). Nested subassembly leaves carry their composed
    world matrix in ``_world_leaf_transform``.
    """
    from kenforma.assembly.explode import apply_explode_translation
    world_leaf = getattr(inst, '_world_leaf_transform', None)
    if world_leaf is not None:
        T = world_leaf
    else:
        initial = getattr(inst, '_initial_transform', None)
        T = initial if initial is not None else getattr(inst, 'transform', None)
    return apply_explode_translation(
        inst, compose_part_pose(T, getattr(inst, 'part', None)))


def wrap_sdf_scene_with_part_pose(glsl: str) -> str:
    """Multiply world ``p`` by ``uPartPoseInv`` before the unposed tree.

    Part documents only. ``compile_assembly`` keeps the unposed
    ``sdf_partdef`` and composes ``T_instance @ T_part_pose`` into the
    instance inverse. A body-session drag uploads ``inv(T_pending)``
    into the uniform without a recompile. The uniform defaults to
    identity so an un-uploaded program still draws at I.
    """
    if 'uPartPoseInv' in glsl:
        return glsl
    signature = 'float sdf_scene(vec3 p)'
    renamed = glsl.replace(signature, 'float sdf_scene_unposed(vec3 p)', 1)
    if renamed == glsl:
        import warnings
        warnings.warn(
            'wrap_sdf_scene_with_part_pose: no sdf_scene signature; '
            'left the shader unwrapped',
            stacklevel=2,
        )
        return glsl
    return (
        'uniform mat4 uPartPoseInv = mat4(1.0);\n'
        + renamed
        + '\nfloat sdf_scene(vec3 p) {\n'
          '    return sdf_scene_unposed((uPartPoseInv * vec4(p, 1.0)).xyz);\n'
          '}\n'
    )


from kenforma.ui.gl._compiler_rounding_mixin import _CompilerRoundingMixin
from kenforma.ui.gl._compiler_assembly_mixin import _CompilerAssemblyMixin


class GlslSdfCompiler(_CompilerRoundingMixin, _CompilerAssemblyMixin):
    """
    Compiles a Part's feature tree into a GLSL sdf_scene(vec3 p) function.

    Sketch params in extrude/cut_extrude are stored as string names
    (the name of the sketch feature). This compiler builds a lookup map
    from sketch feature names → Sketch objects, and feature names →
    FeatureNode objects, then resolves references during compilation.
    """

    def __init__(self, bool_cull=None, *, occ_fallback: bool = False) -> None:
        # ``_roundings_by_host`` is also a probe, called before
        # ``compile`` has run. A named lateral cap edge does
        # ``_named_face_is_lateral.add``, so both sets exist here.
        self._named_face_is_lateral = set()
        self._rounding_side_radii = {}
        self._occ_fallback = bool(occ_fallback)
        self.last_occ_fallback_mesh = None
        # None reads :func:`bool_cull` (default ``'auto'``). True /
        # ``'on'`` force guards; False / ``'off'`` force the main
        # emit. ``_paint_boxes`` is filled per ``compile``.
        self._bool_cull = bool_cull
        self._bool_cull_on = False
        self._paint_boxes: dict = {}
        # Read-only draft-analysis overlay. None keeps compile()
        # byte-identical. A DraftReport appends colour-class GLSL.
        self.draft_overlay = None
        self.last_draft_overlay = None
        # Read-only curvature overlay. Mutually exclusive with
        # draft_overlay: setting one to a report clears the other.
        self.curvature_overlay = None
        self.last_curvature_overlay = None

    def _build_maps(self, part):
        """Build sketch_map and feature_map from part.features.

        Re-copies derived-sketch entities in place so the live link
        matches evaluate(). A missing or cyclic ``derived_from`` is
        fail-closed: the feature is recorded, omitted from
        ``sketch_map``, and compile continues so the viewport keeps
        working instead of raising ``FeatureBuildError``.
        """
        from kenforma.part._derived_sketch import sync_derived_sketches

        failures = sync_derived_sketches(part, fail_closed=True)
        self._derived_sync_failures = [
            (feature.name, getattr(feature, 'kind', 'derived_sketch'), str(exc))
            for feature, exc in failures
        ]
        self._derived_sync_failed_names = {
            feature.name for feature, _exc in failures
        }
        sketch_map  = {}   # feature_name → Sketch object
        feature_map = {}   # feature_name → FeatureNode
        failed = self._derived_sync_failed_names
        for f in part.features:
            feature_map[f.name] = f
            if f.kind in PROFILE_SKETCH_KINDS and 'sketch' in f.params:
                if f.name in failed:
                    continue
                sketch_map[f.name] = f.params['sketch']
        return sketch_map, feature_map

    def _resolve_sketch(self, ref, sketch_map):
        """Resolve sketch ref — either a string name or a Sketch object."""
        if ref is None:
            return None
        if isinstance(ref, str):
            return sketch_map.get(ref)
        return ref  # already a Sketch object


    # ── Circular-pattern seed copies (#1490) ─────────────────────────────────
    #
    # The historical unroll only rotated circle / ellipse centres in XY
    # and emitted ``sdf_cylinder_z`` / ``sdf_ellipse_z``. A polyline
    # slot, a point-rectangle, or a circle sketched on XZ/YZ already
    # drew the seed (extrude / cut_extrude) and then did nothing, so
    # the patterned instances never appeared. Inverse-rotating the
    # query point and re-evaluating the same primitive is the one
    # transform that keeps a Y-axis hole a Y-axis hole after a Z
    # turn, and that rotates a rectangle instead of translating its
    # AABB.

    @staticmethod
    def _pattern_axis_name(axis_param, params=None) -> str:
        """``'X'`` / ``'Y'`` / ``'Z'`` / ``'CUSTOM'`` from axis params.

        A unit principal axis (including sign) stays X/Y/Z. A tilted
        ``axis_dir`` is ``CUSTOM`` — it is not snapped to the nearest
        principal and does not drop sign.
        """
        from kenforma.geometry._propagation import circular_pattern_axis
        from kenforma.export.step import _parse_axis_string

        resolved = circular_pattern_axis(params) if params else None
        if resolved is not None:
            x, y, z = resolved[1]
        else:
            try:
                x, y, z = _parse_axis_string(
                    axis_param if axis_param is not None else 'Z')
            except (TypeError, ValueError):
                return 'Z'
        if abs(abs(x) - 1.0) <= 1e-7 and abs(y) <= 1e-7 and abs(z) <= 1e-7:
            return 'X'
        if abs(abs(y) - 1.0) <= 1e-7 and abs(x) <= 1e-7 and abs(z) <= 1e-7:
            return 'Y'
        if abs(abs(z) - 1.0) <= 1e-7 and abs(x) <= 1e-7 and abs(y) <= 1e-7:
            return 'Z'
        return 'CUSTOM'

    @staticmethod
    def _inverse_rotate_query(qname, axis, ca, sa, origin=None,
                              direction=None) -> str:
        """GLSL assigning ``qname = origin + R_axis(-θ) * (p - origin)``."""
        ox, oy, oz = origin or (0.0, 0.0, 0.0)
        if direction is not None:
            dx, dy, dz = (float(direction[0]), float(direction[1]),
                          float(direction[2]))
            if axis == 'X' and dx < 0.0:
                sa = -sa
            elif axis == 'Y' and dy < 0.0:
                sa = -sa
            elif axis == 'Z' and dz < 0.0:
                sa = -sa
        if axis == 'CUSTOM':
            return _rodrigues_inverse_glsl(qname, ca, sa, (ox, oy, oz),
                                           direction or (0.0, 0.0, 1.0))
        c, s, ms = f'{ca:.6f}', f'{sa:.6f}', f'{-sa:.6f}'
        if ox == 0.0 and oy == 0.0 and oz == 0.0:
            if axis == 'Y':
                return (
                    f'    vec3 {qname} = vec3({c}*p.x - {s}*p.z, p.y, '
                    f'{s}*p.x + {c}*p.z);'
                )
            if axis == 'X':
                return (
                    f'    vec3 {qname} = vec3(p.x, {c}*p.y + {s}*p.z, '
                    f'{ms}*p.y + {c}*p.z);'
                )
            return (
                f'    vec3 {qname} = vec3({c}*p.x + {s}*p.y, '
                f'{ms}*p.x + {c}*p.y, p.z);'
            )
        oxl, oyl, ozl = f'{ox:.6f}', f'{oy:.6f}', f'{oz:.6f}'
        if axis == 'Y':
            return (
                f'    vec3 {qname} = vec3('
                f'{oxl} + {c}*(p.x - {oxl}) - {s}*(p.z - {ozl}), p.y, '
                f'{ozl} + {s}*(p.x - {oxl}) + {c}*(p.z - {ozl}));'
            )
        if axis == 'X':
            return (
                f'    vec3 {qname} = vec3(p.x, '
                f'{oyl} + {c}*(p.y - {oyl}) + {s}*(p.z - {ozl}), '
                f'{ozl} + {ms}*(p.y - {oyl}) + {c}*(p.z - {ozl}));'
            )
        return (
            f'    vec3 {qname} = vec3('
            f'{oxl} + {c}*(p.x - {oxl}) + {s}*(p.y - {oyl}), '
            f'{oyl} + {ms}*(p.x - {oxl}) + {c}*(p.y - {oyl}), p.z);'
        )

    @staticmethod
    def _sketch_polyline_pts(sk):
        """First polyline's vertices, or None when the sketch is not one."""
        if _profile_lines(sk) or not getattr(sk, '_polylines', {}):
            return None
        return [tuple(pt) for pt in list(sk._polylines.values())[0].points_si]

    @staticmethod
    def _sketch_line_chain_pts(sk):
        """Closed ``sk.line`` loop, or None."""
        if (getattr(sk, '_polylines', {}) or getattr(sk, '_circles', {})
                or getattr(sk, '_ellipses', {}) or getattr(sk, '_arcs', {})):
            return None
        if not _profile_lines(sk):
            return None
        pts, _why = closed_line_chain(sk)
        return pts

    @staticmethod
    def _sketch_point_box(sk):
        """``(cx, cy, half_w, half_h)`` of named points, or None."""
        pts = [pt for pt in getattr(sk, '_points', {}).values()
               if getattr(pt, 'name', '') != 'origin']
        if not pts:
            return None
        xs = [float(pt.x) for pt in pts]
        ys = [float(pt.y) for pt in pts]
        w = max(xs) - min(xs)
        h = max(ys) - min(ys)
        if w <= 1e-6 or h <= 1e-6:
            return None
        return (min(xs) + w / 2.0, min(ys) + h / 2.0, w / 2.0, h / 2.0)

    @staticmethod
    def _append_polygon_fn(preamble, fn_name, pts):
        """A ``_polyN(vec2)`` helper for ``pts`` in sketch coordinates."""
        n = len(pts)
        lines = [f'float {fn_name}(vec2 q) {{']
        lines.append(
            f'    float d = dot(q - vec2({pts[0][0]:.6f},{pts[0][1]:.6f}), '
            f'q - vec2({pts[0][0]:.6f},{pts[0][1]:.6f}));'
        )
        lines.append('    float s = 1.0;')
        for ei in range(n):
            a = pts[ei]
            b = pts[(ei + 1) % n]
            lines.append(
                f'    _sdPolygonEdge(q, vec2({a[0]:.6f},{a[1]:.6f}), '
                f'vec2({b[0]:.6f},{b[1]:.6f}), d, s);'
            )
        lines.append('    return s * sqrt(d);')
        lines.append('}')
        preamble.append('\n'.join(lines))

    def _emit_polygon_prism(self, query, pts, plane, cz, h, ops, preamble, nv,
                            *, fn_name=None):
        """Extruded polygon at ``query``, matching the extrude-path prism."""
        v0 = nv()
        if fn_name is None:
            fn_name = f'_poly{v0[1:]}'
            self._append_polygon_fn(preamble, fn_name, pts)
        swizzle = {'XZ': 'xz', 'YZ': 'yz'}.get(plane, 'xy')
        axis = {'XZ': 'y', 'YZ': 'x'}.get(plane, 'z')
        ops.append(f'    float {v0} = {fn_name}({query}.{swizzle});')
        v2 = nv()
        half = h / 2.0
        ops.append(
            f'    float {v2} = length(max(vec2({v0}, abs({query}.{axis} - '
            f'{cz:.6f}) - {half:.6f}), 0.0))'
            f' + min(max({v0}, abs({query}.{axis} - {cz:.6f}) - '
            f'{half:.6f}), 0.0);'
        )
        return v2

    def _emit_circle_at(self, query, circ, plane, cz, h, ops, nv):
        """One circle cut/extrude at ``query``, plane-aware like cut_extrude."""
        v = nv()
        r = float(circ.radius)
        cx, cy = float(circ.center.x), float(circ.center.y)
        if plane == 'XZ':
            ops.append(
                f'    float {v} = sdf_cylinder('
                f'{query} - vec3({cx:.6f}, {cz:.6f}, {cy:.6f}), '
                f'{r:.6f}, {h:.6f});'
            )
        elif plane == 'YZ':
            tag = v[1:]
            ops.append(
                f'    vec3 _q{tag} = {query} - vec3({cz:.6f}, '
                f'{cx:.6f}, {cy:.6f});'
            )
            ops.append(
                f'    vec2 _d{tag} = abs(vec2(length(_q{tag}.yz), _q{tag}.x))'
                f' - vec2({r:.6f}, {h * 0.5:.6f});'
            )
            ops.append(
                f'    float {v} = min(max(_d{tag}.x, _d{tag}.y), 0.0)'
                f' + length(max(_d{tag}, 0.0));'
            )
        else:
            ops.append(
                f'    float {v} = sdf_cylinder_z('
                f'{query} - vec3({cx:.6f}, {cy:.6f}, {cz:.6f}), '
                f'{r:.6f}, {h:.6f});'
            )
        return v

    def _merge_pattern_instance(self, ops, nv, current_var, inst, is_cut):
        merged = nv()
        op = 'sdf_subtract' if is_cut else 'sdf_union'
        ops.append(f'    float {merged} = {op}({current_var}, {inst});')
        return merged

    def _resolve_bool_cull(self, part, n_leaves=None) -> bool:
        """True when this compile should emit AABB guards."""
        mode = self._bool_cull
        if mode is None:
            mode = bool_cull()
        if mode is True or mode == 'on':
            return True
        if mode is False or mode == 'off':
            return False
        from kenforma.gpu.feature_bvh import (
            FEATURE_BVH_MIN_LEAVES, publishing_leaf_count,
        )
        if n_leaves is None:
            n_leaves = publishing_leaf_count(part)
        return int(n_leaves) >= FEATURE_BVH_MIN_LEAVES

    def _paint_box_for(self, node):
        """``(cx, cy, cz, hx, hy, hz)`` or None when this op stays open."""
        if not self._bool_cull_on:
            return None
        name = getattr(node, 'name', None)
        if not name:
            return None
        return self._paint_boxes.get(name)

    def _emit_guarded_subtract(self, ops, nv, current_var, operand_expr, node):
        """``sdf_subtract`` skipped when the sample is outside the tool box.

        ``sdf_box`` of the padded trusted AABB is a lower bound on the
        operand. When that bound exceeds ``abs(current)``,
        ``max(current, -operand)`` is ``current``. The ternary keeps
        the combine as one assignment so the orbit-sweep def-use walk
        still sees ``sdf_subtract``.
        """
        box = self._paint_box_for(node)
        if box is None:
            raise RuntimeError('guarded subtract without a paint box')
        cx, cy, cz, hx, hy, hz = box
        box_d = nv()
        merged = nv()
        ops.append(
            f'    float {box_d} = sdf_box(p - vec3({cx:.6f}, {cy:.6f}, '
            f'{cz:.6f}), vec3({hx:.6f}, {hy:.6f}, {hz:.6f}));'
        )
        ops.append(
            f'    float {merged} = ({box_d} <= abs({current_var})) ? '
            f'sdf_subtract({current_var}, {operand_expr}) : {current_var};'
        )
        return merged

    def _polygon_prism_call(self, preamble, nv, pts, plane, cz, h,
                            *, fn_name=None):
        """Preamble helper for a guarded polygon prism. Returns ``fn(p)``."""
        tag = nv()
        poly_name = fn_name or f'_poly{tag[1:]}'
        if fn_name is None:
            self._append_polygon_fn(preamble, poly_name, pts)
        op_name = f'_op{tag[1:]}'
        swizzle = {'XZ': 'xz', 'YZ': 'yz'}.get(plane, 'xy')
        axis = {'XZ': 'y', 'YZ': 'x'}.get(plane, 'z')
        half = h / 2.0
        preamble.append(
            f'float {op_name}(vec3 p) {{\n'
            f'    float d = {poly_name}(p.{swizzle});\n'
            f'    return length(max(vec2(d, abs(p.{axis} - {cz:.6f}) - '
            f'{half:.6f}), 0.0))'
            f' + min(max(d, abs(p.{axis} - {cz:.6f}) - {half:.6f}), 0.0);\n'
            f'}}'
        )
        return f'{op_name}(p)'

    def _yz_cylinder_call(self, preamble, nv, circ, cz, h):
        """Preamble helper for a guarded YZ-plane cylinder cut."""
        tag = nv()
        op_name = f'_op{tag[1:]}'
        r = float(circ.radius)
        cx, cy = float(circ.center.x), float(circ.center.y)
        preamble.append(
            f'float {op_name}(vec3 p) {{\n'
            f'    vec3 q = p - vec3({cz:.6f}, {cx:.6f}, {cy:.6f});\n'
            f'    vec2 d = abs(vec2(length(q.yz), q.x))'
            f' - vec2({r:.6f}, {h * 0.5:.6f});\n'
            f'    return min(max(d.x, d.y), 0.0) + length(max(d, 0.0));\n'
            f'}}'
        )
        return f'{op_name}(p)'

    def _emit_pattern_circular(self, f, part, feature_map, sketch_map,
                               ops, preamble, nv, current_var):
        """Unroll every seed type ``pattern_circular`` can copy."""
        from kenforma.geometry._propagation import (
            circular_pattern_skips, circular_pattern_step,
        )

        count = int(f.params.get('count', 1))
        feat_ref = f.params.get('feature')
        pat_f = feature_map.get(feat_ref) if isinstance(feat_ref, str) else feat_ref
        if pat_f is None:
            return current_var
        if pat_f.kind in self._PATTERN_SEED_KINDS:
            from kenforma.ui.gl.loft_sdf import emit_circular
            return emit_circular(
                self, f, pat_f, ops, nv, current_var, preamble)
        if pat_f.kind not in ('extrude', 'cut_extrude'):
            return current_var
        is_cut = pat_f.kind == 'cut_extrude'
        sk_pat = self._resolve_sketch(pat_f.params.get('sketch'), sketch_map)
        dep_pat = float(pat_f.params.get('depth_si', 0.01) or 0.01)
        if sk_pat is None:
            return current_var

        step_rad = circular_pattern_step(f.params)
        if step_rad == 0.0:
            # Same fallback the historical unroll used when the shared
            # helper would leave the seed alone (count < 2, no sweep).
            total_rad = float(f.params.get('angle_rad', 2 * math.pi))
            step_rad = total_rad / count if count else 0.0
        skipped = circular_pattern_skips(f.params)
        axis_name = self._pattern_axis_name(f.params.get('axis'), f.params)
        from kenforma.geometry._propagation import (
            _pattern_axis_uv, circular_pattern_axis,
        )
        resolved = circular_pattern_axis(f.params)
        axis_origin = resolved[0] if resolved is not None else (0.0, 0.0, 0.0)
        axis_dir = resolved[1] if resolved is not None else None
        pat_plane = self._sketch_plane_of(part, sk_pat)

        pat_plane_z = 0.0
        pat_sk_name = (pat_f.params.get('sketch')
                       if isinstance(pat_f.params.get('sketch'), str) else '')
        for _sf2 in part.features:
            if _sf2.kind in PROFILE_SKETCH_KINDS:
                _sk2 = _sf2.params.get('sketch')
                if _sk2 is sk_pat or _sf2.name == pat_sk_name:
                    pat_plane_z = float(_sf2.params.get('plane_offset', 0.0))
                    break
        pat_dir = pat_f.params.get('direction', '-Z' if is_cut else '+Z')
        pat_sign = -1.0 if str(pat_dir).startswith('-') else +1.0
        pat_plane_z, dep_pat = self._two_sided_plane_and_depth(
            pat_f.params, pat_plane_z, pat_sign, dep_pat)
        pat_sym = bool(pat_f.params.get('symmetric', False))
        if is_cut:
            pat_target_cz, pat_h = blind_cut_span(
                pat_plane_z, dep_pat, pat_sign, pat_sym)
        else:
            pat_target_cz = (
                pat_plane_z if pat_sym
                else pat_plane_z + pat_sign * (dep_pat / 2.0)
            )
            pat_h = dep_pat

        circles = list(getattr(sk_pat, '_circles', {}).values())
        ellipses = list(getattr(sk_pat, '_ellipses', {}).values())
        polyline_pts = self._sketch_polyline_pts(sk_pat)
        chain_pts = self._sketch_line_chain_pts(sk_pat)
        point_box = self._sketch_point_box(sk_pat)
        xy_radial = pat_plane not in ('XZ', 'YZ')

        # A cut of a line-chain / named-point rectangle is the AABB box
        # cut_extrude already emitted. Copies must be that box, rotated,
        # not a new polygon walk of the same corners.
        profile_pts = polyline_pts
        if profile_pts is None and not is_cut:
            profile_pts = chain_pts
        use_box = (
            profile_pts is None
            and point_box is not None
            and not circles
            and not ellipses
        )

        poly_fn = None
        if profile_pts is not None:
            # One helper for every copy. The points are the seed's;
            # only the query rotates.
            tag = nv()
            poly_fn = f'_poly{tag[1:]}'
            self._append_polygon_fn(preamble, poly_fn, profile_pts)

        for i in range(1, count):
            if i in skipped:
                continue
            ang_i = step_rad * i
            ca, sa = math.cos(ang_i), math.sin(ang_i)

            if xy_radial:
                ox, oy = _pattern_axis_uv(f.params, f, part)
                for circ in circles:
                    cx0, cy0 = circ.center.x, circ.center.y
                    cxi = ox + ca * (cx0 - ox) - sa * (cy0 - oy)
                    cyi = oy + sa * (cx0 - ox) + ca * (cy0 - oy)
                    v = nv()
                    ops.append(
                        f'    float {v} = sdf_cylinder_z('
                        f'p - vec3({cxi:.6f}, {cyi:.6f}, {pat_target_cz:.6f}), '
                        f'{circ.radius:.6f}, {pat_h:.6f});'
                    )
                    current_var = self._merge_pattern_instance(
                        ops, nv, current_var, v, is_cut)
                for ell in ellipses:
                    cx0, cy0 = ell.center.x, ell.center.y
                    cxi = ox + ca * (cx0 - ox) - sa * (cy0 - oy)
                    cyi = oy + sa * (cx0 - ox) + ca * (cy0 - oy)
                    ang_ell = ell.angle_rad + ang_i
                    v = nv()
                    ops.append(
                        f'    float {v} = sdf_ellipse_z('
                        f'p - vec3({cxi:.6f}, {cyi:.6f}, {pat_target_cz:.6f}), '
                        f'{ell.semi_major:.6f}, {ell.semi_minor:.6f}, '
                        f'{ang_ell:.6f}, {pat_h:.6f});'
                    )
                    current_var = self._merge_pattern_instance(
                        ops, nv, current_var, v, is_cut)

            need_query = (
                (not xy_radial and (circles or ellipses))
                or profile_pts is not None
                or use_box
            )
            if not need_query:
                continue

            q = f'_q{nv()[1:]}'
            # ``nv()`` already incremented; reuse the index in the name.
            ops.append(self._inverse_rotate_query(
                q, axis_name, ca, sa, origin=axis_origin,
                direction=axis_dir))

            if not xy_radial:
                for circ in circles:
                    inst = self._emit_circle_at(
                        q, circ, pat_plane, pat_target_cz, pat_h, ops, nv)
                    current_var = self._merge_pattern_instance(
                        ops, nv, current_var, inst, is_cut)
                for ell in ellipses:
                    inst = nv()
                    ops.append(
                        f'    float {inst} = sdf_ellipse_z('
                        f'{q} - vec3({ell.center.x:.6f}, {ell.center.y:.6f}, '
                        f'{pat_target_cz:.6f}), '
                        f'{ell.semi_major:.6f}, {ell.semi_minor:.6f}, '
                        f'{ell.angle_rad:.6f}, {pat_h:.6f});'
                    )
                    current_var = self._merge_pattern_instance(
                        ops, nv, current_var, inst, is_cut)

            if profile_pts is not None:
                inst = self._emit_polygon_prism(
                    q, profile_pts, pat_plane, pat_target_cz, pat_h,
                    ops, preamble, nv, fn_name=poly_fn)
                current_var = self._merge_pattern_instance(
                    ops, nv, current_var, inst, is_cut)
            elif use_box:
                rcx, rcy, rhw, rhh = point_box
                inst = nv()
                ops.append(
                    f'    float {inst} = sdf_box('
                    f'{q} - vec3({rcx:.6f}, {rcy:.6f}, {pat_target_cz:.6f}), '
                    f'vec3({rhw:.6f}, {rhh:.6f}, {pat_h * 0.5:.6f}));'
                )
                current_var = self._merge_pattern_instance(
                    ops, nv, current_var, inst, is_cut)

        return current_var

    def _depth_refusal(self, node, size_si, depth):
        """``FeatureBuildError`` when the setback consumes the extrude.

        OCC refuses this solid too. A viewport-only limit does not.
        """
        from kenforma.export.step import FeatureBuildError

        if node.kind == 'chamfer':
            depth_size = self._chamfer_depth_si(node, size_si)
        else:
            depth_size = float(size_si or 0.0)
        if depth_size < depth:
            return None
        return FeatureBuildError(
            f"'{node.name}': {depth_size * 1000.0:g} mm is at least the "
            f"extrude's own depth of {depth * 1000.0:g} mm, so there is "
            f"no room to roll a ball of that size along the edge. Use a "
            f"smaller size — OpenCASCADE refuses this too, so both tiers "
            f"fail on it rather than one drawing something."
        )

    def _omit_host_rounding(self, node, size_si, depth, reason) -> None:
        """Record a rounding on a readable host the shader cannot round.

        The caller still emits the sharp host. A size at or above the
        depth still raises, because OCC refuses that solid.
        """
        refusal = self._depth_refusal(node, size_si, depth)
        if refusal is not None:
            raise refusal
        self._note_rounding_undrawn(node, reason)

    def _rounded_extrude_ops(self, node, suffix, size_si, *, var,
                             lateral_expr, axis, z_near, z_far, depth,
                             sides=None, profile_pts=None, swizzle='xy'):
        """GLSL for one extrude with one of its cap faces rounded.

        ``lateral_expr`` is the profile's own field — the polygon or the
        circle, exact and with its own sharp edges intact. ``z_near`` is
        the profile plane (``.bottom``) and ``z_far`` the far end
        (``.top``), which follow the *binder's* definition
        (``_extrude_attrs``) rather than world Z: a ``direction='-Z'``
        extrude has its ``.top`` below its ``.bottom``.

        ``sides`` is ``None`` for whole-face (every profile edge against
        the cap). A frozenset of write-order indices rounds only those
        seams, via a half-plane construction that is exact on a convex
        profile. Selecting every side uses the whole-face path.

        Only the named seam is rounded. The other cap is intersected
        sharply, with the exact two-constraint form rather than ``max``,
        because ``max`` underestimates in the wedge outside a convex
        corner and that is where the far cap's own edges are.

        **That final ``sdf_intersect_sharp`` is exact only because the
        rounded seam and the far cap never overlap**, and what guarantees
        that is the ``size_si >= depth`` refusal below. The exact
        two-constraint form assumes its two surfaces meet at a right
        angle; a rounding whose arc reached the far cap would put a
        curved surface against that plane instead, and the formula would
        quietly stop being exact. So that refusal is load-bearing for the
        *field's correctness*, not only for parity with what OpenCASCADE
        will accept — which is how its own message reads, and is the
        weaker of the two reasons. Raised by seat 4 on #283.
        """
        refusal = self._depth_refusal(node, size_si, depth)
        if refusal is not None:
            raise refusal

        sign = 1.0 if z_far >= z_near else -1.0
        # Outward signed distance to each cap plane, in the extrude's own
        # sense: positive outside the material.
        rounded_cap = f'({sign:.1f} * (p.{axis} - {z_far:.6f}))'
        sharp_cap   = f'({-sign:.1f} * (p.{axis} - {z_near:.6f}))'
        if suffix == 'bottom':
            rounded_cap, sharp_cap = sharp_cap, rounded_cap

        op = ('sdf_round_intersect' if node.kind == 'fillet'
              else 'sdf_chamfer_intersect')
        n_pts = len(profile_pts) if profile_pts is not None else 0
        has_sets = bool((node.params or {}).get('sets'))
        if (sides is not None and profile_pts is not None
                and (has_sets or sides != frozenset(range(n_pts)))):
            return self._rounded_selected_sides(
                node, var, op, size_si, rounded_cap, sharp_cap,
                sides, profile_pts, swizzle)

        seam = f'{var}_seam'
        if op == 'sdf_chamfer_intersect':
            named, other, d1, d2 = self._chamfer_terms(
                node, rounded_cap, lateral_expr, size_si)
            seam_line = (
                f"    float {seam} = {op}({named}, {other}, "
                f"{d1:.9e}, {d2:.9e});"
            )
        else:
            seam_line = (
                f"    float {seam} = {op}({lateral_expr}, {rounded_cap}, "
                f"{size_si:.6f});"
            )
        return [
            seam_line,
            f"    float {var} = sdf_intersect_sharp({seam}, {sharp_cap});",
        ]

    def _rounded_selected_sides(self, node, var, op, size_si,
                                rounded_cap, sharp_cap, sides,
                                profile_pts, swizzle):
        """Round a subset of a convex profile's cap seams."""
        from kenforma.export.step import FeatureBuildError

        n = len(profile_pts)
        if n < 3:
            raise FeatureBuildError(
                f"'{node.name}': a named-edge {node.kind} needs a "
                f"polygonal cap, and this profile has {n} vertices."
            )
        area = 0.0
        for i in range(n):
            x0, y0 = profile_pts[i]
            x1, y1 = profile_pts[(i + 1) % n]
            area += float(x0) * float(y1) - float(x1) * float(y0)
        # CCW (area > 0): outward is (ey, -ex). CW: the opposite.
        outward = 1.0 if area >= 0.0 else -1.0

        # Convex: ``max`` of the planes is 1-Lipschitz. Chaining
        # ``sdf_intersect_sharp`` is exact only for one perpendicular
        # pair — after the first join the accumulator is not a plane,
        # and the next sharp join reads ~√2 on a tray with two seams.
        lines = [
            f"    float {var}_acc = max({sharp_cap}, {rounded_cap});"
        ]
        for i in range(n):
            ax, ay = float(profile_pts[i][0]), float(profile_pts[i][1])
            bx, by = (float(profile_pts[(i + 1) % n][0]),
                      float(profile_pts[(i + 1) % n][1]))
            ex, ey = bx - ax, by - ay
            length = (ex * ex + ey * ey) ** 0.5
            if length <= 0.0:
                raise FeatureBuildError(
                    f"'{node.name}': profile side {i} has no length, "
                    f"so there is no edge to {node.kind}."
                )
            nx = outward * ey / length
            ny = outward * (-ex) / length
            hp = (f'(dot(p.{swizzle} - vec2({ax:.6f}, {ay:.6f}), '
                  f'vec2({nx:.6f}, {ny:.6f})))')
            side = f'{var}_s{i}'
            lines.append(f"    float {side} = {hp};")
            lines.append(f"    {var}_acc = max({var}_acc, {side});")
            if i in sides:
                rounded = f'{var}_r{i}'
                if op == 'sdf_chamfer_intersect':
                    named, other, d1, d2 = self._chamfer_terms(
                        node, rounded_cap, side, size_si)
                    lines.append(
                        f"    float {rounded} = {op}({named}, {other}, "
                        f"{d1:.9e}, {d2:.9e});"
                    )
                else:
                    radius = self._side_radius(node, i, size_si)
                    lines.append(
                        f"    float {rounded} = {op}({side}, {rounded_cap}, "
                        f"{radius:.6f});"
                    )
                lines.append(
                    f"    {var}_acc = max({var}_acc, {rounded});"
                )
        lines.append(f"    float {var} = {var}_acc;")
        return lines

    def _append_undrawn(self, name, kind, reason) -> None:
        """Record one skipped feature, once.

        ``_roundings_by_host`` can run before ``compile`` has created
        the list (a forward-reference probe). Start it then.
        """
        undrawn = getattr(self, 'last_undrawn', None)
        if undrawn is None:
            undrawn = []
            self.last_undrawn = undrawn
        if any(item[0] == name and item[1] == kind for item in undrawn):
            return
        undrawn.append((name, kind, reason))

    def _undrawn_seed_name(self, node, feature_map):
        """The seed's name when that feature was left undrawn, else None."""
        feat_ref = (node.params or {}).get('feature')
        seed = (feature_map.get(feat_ref)
                if isinstance(feat_ref, str) else feat_ref)
        if seed is None:
            return None
        if any(item[0] == seed.name for item in self.last_undrawn):
            return seed.name
        return None

    def _set_shell_seed(self, seed):
        """Record the inset seed and the G4 refusal seed (Kernel B2)."""
        self._last_draft_planes = []
        self._last_shell_seed = seed
        self._last_shell_refusal_seed = dict(seed)
        if seed.get('kind') == 'cylinder':
            face = seed.get('lateral_face') or 'lateral'
            self._record_convex_radius(face, seed.get('radius'))

    def _reset_shell_g2(self):
        """Drop inset seed and draft planes (G2). Convex-radius stays."""
        self._last_shell_seed = None
        self._last_draft_planes = []

    def update_part(self, part: 'Part', *, orbit_vertices=None,
                    force_rebuild: bool = False) -> str:
        """Cache-aware entry point for part SDF GLSL compilation."""
        from kenforma.ui.gl._sdf_glsl_cache import (
            load_sdf_cache_entry,
            part_sdf_cache_key,
            save_sdf_cache_entry,
        )
        part_cache_key = (
            None if force_rebuild
            else part_sdf_cache_key(self, part, orbit_vertices=orbit_vertices)
        )
        if part_cache_key is not None:
            cached_part = load_sdf_cache_entry(part_cache_key)
            if cached_part is not None:
                self.last_undrawn = [
                    (str(r[0]), str(r[1]), str(r[2]))
                    for r in (cached_part.get('last_undrawn') or ())
                ]
                self.last_orbit_sagitta = float(cached_part.get('last_orbit_sagitta', 0.0))
                self._bool_cull_on = bool(cached_part.get('bool_cull_on', False))
                self.last_draft_overlay = None
                self.last_curvature_overlay = None
                return str(cached_part['glsl'])

        final_glsl = self.compile(part, orbit_vertices=orbit_vertices)
        if part_cache_key is not None:
            save_sdf_cache_entry(part_cache_key, {
                'glsl': final_glsl,
                'last_undrawn': [[str(a), str(b), str(c)] for a, b, c in (self.last_undrawn or ())],
                'last_orbit_sagitta': float(getattr(self, 'last_orbit_sagitta', 0.0)),
                'bool_cull_on': bool(getattr(self, '_bool_cull_on', False)),
            })
        return final_glsl

    def compile(self, part: 'Part', orbit_vertices=None) -> str:
        """Return GLSL sdf_scene(vec3 p) for the part's feature tree.

        ``orbit_vertices`` decimates loft polylines to that many
        stations' vertices (the orbit program). The idle program
        leaves it unset and keeps every vertex.
        """
        sketch_map, feature_map = self._build_maps(part)

        ops         = []
        preamble    = []   # GLSL helper functions emitted BEFORE sdf_scene()
        current_var = 'NONE'
        var_idx     = [0]
        feature_sdf = {}   # feature name → primitive SDF var (pre-union)
        self._reset_shell_g2()
        self._last_shell_refusal_seed = None
        self._shell_convex_radii = []
        self._viewport_omissions = []
        self._named_face_is_lateral = set()
        self._rounding_side_radii = {}
        self.last_undrawn = []
        # One-shot: a refused run sets this so "… built …" is not
        # recorded for those face-ops. Consumed here so a later
        # successful compile is not stuck skipping.
        skip_omits = frozenset(
            getattr(self, 'skip_viewport_omit_names', None) or ())
        self.skip_viewport_omit_names = frozenset()
        self.last_orbit_sagitta = 0.0
        self._orbit_vertices = orbit_vertices
        self._seed_fn = {}
        self._seed_var = {}
        self._seed_cut = set()
        self._seed_points = {}
        self._seed_kappa = {}
        self._seed_wide = {}
        self._seed_box = {}
        self._seed_L = {}
        self._loft_helpers = False
        self._loft_ray = False
        self._bool_cull_on = False
        self._paint_boxes = {}

        def nv():
            var_idx[0] += 1
            return f'd{var_idx[0]}'

        # Build plane offset map: sketch_name → Z offset in SI
        # Used so extrudes on different planes get correct Z positions
        _plane_offset_map = {}   # sketch_feature_name → plane_offset_si
        for f in part.features:
            if f.kind in PROFILE_SKETCH_KINDS:
                _plane_offset_map[f.name] = float(f.params.get('plane_offset', 0.0))

        # Same list as the B-rep. A stand-in with no ``_features``
        # (UI wiring fakes) keeps the list it already filtered.
        from kenforma.part.active import active_feature_nodes
        from kenforma.part.face_ops import VIEWPORT_UNAVAILABLE_BY_KIND
        from kenforma.part.feature_names import face_stem
        if getattr(part, '_features', None) is not None:
            active = active_feature_nodes(part)
        else:
            active = getattr(part, 'active_features', part.features)

        # Phase K1 step 5. Pair every rounding with the extrude it rounds
        # before emitting anything, because a rounding is emitted at its
        # host rather than at its own place in the list. This call is also
        # where a rounding the viewport cannot place exactly is refused —
        # see _roundings_by_host.
        roundings = self._roundings_by_host(part, active, sketch_map)

        # Feature-BVH paint boxes: trusted extrude / cut_extrude AABBs,
        # same trust rules and pad as kenforma.gpu.feature_bvh. Only
        # cut_extrude subtracts wrap; extrude unions stay open. Off
        # below FEATURE_BVH_MIN_LEAVES so small parts stay
        # byte-identical. Reuse ``active`` so we do not pay a second
        # publishing walk (castle codegen budget is +50 ms on the
        # 130 ms VM number).
        from kenforma.gpu.feature_bvh import trusted_paint_boxes_si
        active_leaves = [
            node for node in active
            if getattr(node, 'kind', None) not in PROFILE_SKETCH_KINDS
        ]
        self._bool_cull_on = self._resolve_bool_cull(
            part, n_leaves=len(active_leaves))
        if self._bool_cull_on:
            self._paint_boxes = trusted_paint_boxes_si(
                part, leaves=active_leaves)
        else:
            self._paint_boxes = {}

        _extrude_z_offset = 0.0   # running Z for same-plane stacked extrudes
        _last_plane = None         # detect plane changes to reset accumulator
        for name, phrase in sdf_notice_rows(part):
            feature = _feature_named(part, name)
            kind = getattr(feature, 'kind', None) or 'feature'
            self.last_undrawn.append((name, kind, phrase))
        for name, kind, reason in getattr(self, '_derived_sync_failures', ()) or ():
            self._append_undrawn(name, kind, reason)
        noticed = {item[0] for item in self.last_undrawn}
        failed_derived = getattr(self, '_derived_sync_failed_names', None) or set()
        for f in active:
            if f.kind == 'fillet':
                # Convex-radius stays across the G2 clear (spec N1).
                self._record_fillet_convex_radius(f, part)
            if f.kind not in (*PROFILE_SKETCH_KINDS, 'draft', 'shell'):
                # G2: only drafts may sit between the seed and the shell.
                # A later pad, pocket, or undrawn fillet drops the inset
                # (Kernel B1). Rectangle/circle extrudes rewrite the seed
                # in their own branch after this reset.
                self._reset_shell_g2()
            if f.name in noticed:
                continue
            sketch_ref = (f.params or {}).get('sketch')
            if isinstance(sketch_ref, str) and sketch_ref in failed_derived:
                reason = next(
                    (row[2] for row in self.last_undrawn
                     if row[0] == sketch_ref),
                    f"derived_from {sketch_ref!r} does not resolve",
                )
                self._append_undrawn(f.name, f.kind, reason)
                noticed.add(f.name)
                continue

            # ── Fillet / chamfer ──────────────────────────────────────────────
            #
            # Emitted with the host extrude below, so there is nothing to do
            # here. Reaching this node at all means the pre-pass accepted it.
            if f.kind in ('fillet', 'fillet_variable', 'chamfer'):
                continue

            # ── Self-registering feature plugins ─────────────────────────────
            from kenforma.features.registry import get_feature, resolve_hook
            plugin_spec = get_feature(f.kind)
            if plugin_spec is not None and plugin_spec.sdf_emit:
                current_var = resolve_hook(plugin_spec.sdf_emit)(
                    self, f, part, sketch_map, ops, preamble, nv, current_var)
                if f.name in self._seed_var:
                    feature_sdf[f.name] = self._seed_var[f.name]
                continue

            # ── Extrude ───────────────────────────────────────────────────────
            if f.kind == 'extrude':
                sk    = self._resolve_sketch(f.params.get('sketch'), sketch_map)
                depth = f.params.get('depth_si', 0.01)
                if sk is None:
                    continue

                if _profile_is_placed(part, f):
                    spec = _oriented_extrude_spec(part, f)
                    if spec is None:
                        self._append_undrawn(
                            f.name, 'extrude', ANGLED_PLANE_SDF)
                        continue
                    placed_frame, profile_pts, circle = spec
                    rounding = roundings.get(face_stem(f))
                    if rounding is not None:
                        node, _suffix, size_si, _sides = rounding
                        self._omit_host_rounding(
                            node, size_si, depth, 'placed_host')
                    if circle is not None:
                        prim, current_var = self._emit_oriented_cylinder(
                            circle, placed_frame, depth,
                            f.params.get('direction', '+Z'),
                            ops, preamble, nv, current_var, f.params)
                    else:
                        prim, current_var = self._emit_oriented_prism(
                            profile_pts, placed_frame, depth,
                            f.params.get('direction', '+Z'),
                            ops, preamble, nv, current_var, f.params)
                    feature_sdf[f.name] = prim
                    continue

                # Z base = sketch's plane offset (not accumulated from prior extrudes)
                # This ensures vanes on XY plane (offset=0) don't stack on top of disk
                sk_ref_name = f.params.get('sketch') if isinstance(f.params.get('sketch'), str) else getattr(sk, 'name', '')
                # Find which sketch feature this extrude references
                plane_z = 0.0
                for _sf in part.features:
                    if _sf.kind in PROFILE_SKETCH_KINDS:
                        _sk_obj = _sf.params.get('sketch')
                        if _sk_obj is sk or _sf.name == sk_ref_name:
                            plane_z = float(_sf.params.get('plane_offset', 0.0))
                            break
                z_offset = plane_z

                # Collect bounding box from points AND circles
                pts = [pt for pt in sk._points.values() if pt.name != 'origin']
                xs  = [pt.x for pt in pts]
                ys  = [pt.y for pt in pts]
                for circ in sk._circles.values():
                    xs += [circ.center.x - circ.radius, circ.center.x + circ.radius]
                    ys += [circ.center.y - circ.radius, circ.center.y + circ.radius]
                for pl in getattr(sk, '_polylines', {}).values():
                    xmin, ymin, xmax, ymax = pl.bounding_box_si()
                    xs += [xmin, xmax]
                    ys += [ymin, ymax]

                if not xs or not ys:
                    continue

                # Honor the extrude direction. Previously the compiler
                # always treated extrudes as going in +<axis> from the
                # sketch plane, which silently broke any extrude with
                # a '-' direction (e.g. flange disc sketched on +Z end
                # face with direction='-Z' to extrude inward — bug
                # produced a flange at z > plane_offset rather than
                # z < plane_offset). The cut_extrude path already reads
                # direction correctly; this brings extrude into line.
                ext_dir = f.params.get('direction', '+Z')
                ext_sign = -1.0 if ext_dir.startswith('-') else 1.0
                z_offset, depth = self._two_sided_plane_and_depth(
                    f.params, z_offset, ext_sign, depth)
                cz = z_offset + ext_sign * depth / 2   # stack extrudes in Z (signed)

                # Emit the right SDF primitive
                has_lines     = bool(_profile_lines(sk))
                has_ellipses  = bool(getattr(sk, '_ellipses', {}))
                has_polylines = bool(getattr(sk, '_polylines', {}))
                circles       = list(sk._circles.values())

                # A profile spelled as separate `sk.line` calls is the
                # same profile as the polyline of the same corners, and
                # is read as one here rather than falling through to the
                # sketch's bounding box. Only when lines are the *whole*
                # sketch: lines mixed with a circle or an arc is a shape
                # this does not claim to read. That profile is left
                # undrawn. A readable host whose rounding cannot be
                # expressed is drawn sharp, and the rounding is named
                # on ``last_undrawn``.
                chain_pts = chain_reason = None
                if (has_lines and not has_polylines and not has_ellipses
                        and not circles and not getattr(sk, '_arcs', {})):
                    chain_pts, chain_reason = closed_line_chain(sk)

                # One list of vertices, whichever spelling produced it,
                # so the two cannot drift apart.
                profile_pts = from_chain = None
                if has_polylines and not has_lines:
                    profile_pts = [tuple(pt) for pt in
                                   list(sk._polylines.values())[0].points_si]
                    from_chain = False
                elif chain_pts is not None:
                    profile_pts = chain_pts
                    from_chain = True

                # Phase K1 step 5: does a rounding name a face of this
                # extrude? The cap planes follow the binder's definition —
                # .bottom is the profile plane, .top the far end along the
                # extrude direction — so a '-Z' extrude has .top the lower
                # of the two, and `sign` inside _rounded_extrude_ops sorts
                # the outward normals out from that rather than from world Z.
                rounding = roundings.get(face_stem(f))
                z_near   = z_offset
                z_far    = z_offset + ext_sign * depth

                plane_for_read = self._sketch_plane_of(part, sk)
                unread = extrude_profile_unreadable(
                    sk, plane_for_read, chain_reason)
                if unread is not None and not _unreadable_rounding_refuses(
                        sk, plane_for_read, rounding, profile_pts):
                    self._append_undrawn(f.name, 'extrude', unread)
                    continue

                v = nv()

                if profile_pts is not None:
                    # Closed profile → unrolled polygon SDF, or sdf_box
                    # where the emitter can see it is a rectangle.
                    # Supports XY, XZ, and YZ planes.
                    pts  = profile_pts
                    n    = len(pts)

                    # Determine which plane this sketch is on. Prefer the
                    # SketchPlane enum stored on plane_obj — that survives
                    # offset_plane() which auto-generates a fresh name like
                    # 'Plane_1'. Fall back to parsing the name string.
                    sk_feature = next(
                        (sf for sf in part.features
                         if sf.kind in PROFILE_SKETCH_KINDS
                         and sf.params.get('sketch') is sk), None
                    )
                    plane_obj = sk_feature.params.get('plane_obj') if sk_feature else None
                    plane_enum = getattr(plane_obj, 'plane', None) if plane_obj else None
                    if plane_enum is not None and hasattr(plane_enum, 'value'):
                        plane_name = plane_enum.value   # 'XY' | 'XZ' | 'YZ'
                    else:
                        plane_name = sk_feature.params.get('plane', 'XY') if sk_feature else 'XY'
                        plane_name = plane_name.replace('_plane', '').upper() if plane_name else 'XY'

                    # An axis-aligned rectangle is exactly `sdf_box`, and
                    # the polygon walk costs four `_sdPolygonEdge` calls
                    # on every step of every ray to compute the same
                    # field. Taken for a line chain on XY, which reached
                    # the bounding box before #396 and so emits exactly
                    # what it already emitted -- with the difference that
                    # the emitter now *knows* the box is the profile and
                    # can round it.
                    #
                    # A single `sk.polyline` is the same profile spelled
                    # differently, and an XZ or YZ sketch is the same box
                    # with its axes permuted, so the same reasoning
                    # applies to both. Neither is taken by default:
                    # unlike the line chain, both *change* an emitted
                    # shader, so `set_rect_path('all')` holds them until
                    # `--ab rect-path` has a card number.
                    #
                    # What it is worth, measured by consuming feature
                    # rather than by counting sketches: six extrude
                    # profiles in `examples/`, on five parts, three XY,
                    # two XZ, one YZ. The other 28 axis-aligned
                    # rectangle polylines are *revolve* profiles, where a
                    # rectangle sweeps a cylinder or an annulus and this
                    # path would be wrong rather than faster. The
                    # starfighter's one is `RootPad`, on XZ — so the
                    # swizzle is what buys that scene anything, and the
                    # polyline half alone buys it nothing.
                    wide_rect = rect_path() == 'all'
                    rect = (axis_aligned_rectangle(pts)
                            if (from_chain or wide_rect) else None)
                    if rect is not None and (plane_name == 'XY' or wide_rect):
                        rcx, rcy, rhw, rhh = rect
                        # The profile's own two axes, and the one it is
                        # extruded along, exactly as the general polygon
                        # branch below swizzles them: an XZ sketch draws
                        # in (x, z) and runs along y, a YZ one in (y, z)
                        # and runs along x. Written as a permutation of
                        # the three components rather than three copies
                        # of the emitter, because the box is the same box
                        # and only its axes move.
                        swizzle = {'XZ': 'xz', 'YZ': 'yz'}.get(plane_name,
                                                               'xy')
                        axis = {'XZ': 'y', 'YZ': 'x'}.get(plane_name, 'z')
                        centre = {
                            'xy': (rcx, rcy, cz),
                            'xz': (rcx, cz, rcy),
                            'yz': (cz, rcx, rcy),
                        }[swizzle]
                        half = {
                            'xy': (rhw, rhh, depth / 2),
                            'xz': (rhw, depth / 2, rhh),
                            'yz': (depth / 2, rhw, rhh),
                        }[swizzle]
                        if rounding is not None:
                            r_node, r_suffix, r_size, r_sides = rounding
                            rect_pts = (
                                (rcx - rhw, rcy - rhh),
                                (rcx + rhw, rcy - rhh),
                                (rcx + rhw, rcy + rhh),
                                (rcx - rhw, rcy + rhh),
                            )
                            ops.extend(self._rounded_extrude_ops(
                                r_node, r_suffix, r_size, var=v,
                                lateral_expr=(
                                    f'sdf_box2d(p.{swizzle} - '
                                    f'vec2({rcx:.6f}, {rcy:.6f}), '
                                    f'vec2({rhw:.6f}, {rhh:.6f}))'),
                                axis=axis, z_near=z_near, z_far=z_far,
                                depth=depth, sides=r_sides,
                                profile_pts=rect_pts, swizzle=swizzle))
                        else:
                            ops.append(
                                f"    float {v} = sdf_box("
                                f"p - vec3({centre[0]:.6f}, "
                                f"{centre[1]:.6f}, {centre[2]:.6f}), "
                                f"vec3({half[0]:.6f}, {half[1]:.6f}, "
                                f"{half[2]:.6f}));"
                            )
                        self._set_shell_seed({
                            'kind': 'box',
                            'center': centre,
                            'half': half,
                            'var': v,
                        })
                        feature_sdf[f.name] = v
                        if current_var == 'NONE':
                            current_var = v
                        else:
                            u = nv()
                            ops.append(f"    float {u} = sdf_union("
                                       f"{current_var}, {v});")
                            current_var = u
                        _extrude_z_offset += depth
                        continue

                    # Generate the polygon SDF function (no centering offset —
                    # polygon points are in world SI coordinates, matching p directly)
                    fn_name = f'_poly{var_idx[0]}'
                    poly_lines = [f'float {fn_name}(vec2 q) {{']
                    poly_lines.append(f'    float d = dot(q - vec2({pts[0][0]:.6f},{pts[0][1]:.6f}), q - vec2({pts[0][0]:.6f},{pts[0][1]:.6f}));')
                    poly_lines.append( '    float s = 1.0;')
                    for ei in range(n):
                        a = pts[ei]; b = pts[(ei+1) % n]
                        poly_lines.append(f'    _sdPolygonEdge(q, vec2({a[0]:.6f},{a[1]:.6f}), vec2({b[0]:.6f},{b[1]:.6f}), d, s);')
                    poly_lines.append( '    return s * sqrt(d);')
                    poly_lines.append( '}')
                    preamble.append('\n'.join(poly_lines))

                    if rounding is not None:
                        # K1 step 5. The polygon field goes in as the lateral
                        # constraint with its own edges intact; only the seam
                        # against the named cap is rounded.
                        swizzle = {'XZ': 'xz', 'YZ': 'yz'}.get(plane_name, 'xy')
                        axis    = {'XZ': 'y',  'YZ': 'x'}.get(plane_name, 'z')
                        r_node, r_suffix, r_size, r_sides = rounding
                        ops.extend(self._rounded_extrude_ops(
                            r_node, r_suffix, r_size, var=v,
                            lateral_expr=f'{fn_name}(p.{swizzle})',
                            axis=axis, z_near=z_near, z_far=z_far,
                            depth=depth, sides=r_sides,
                            profile_pts=pts, swizzle=swizzle))
                    elif plane_name == 'XZ':
                        # XZ plane: polygon uses (x,z) coords, extrude along Y
                        # cz here is the Y-axis center of the extrude
                        ops.append(f"    float {v} = {fn_name}(p.xz);")
                        v2 = nv()
                        ops.append(
                            f"    float {v2} = length(max(vec2({v}, abs(p.y - {cz:.6f}) - {depth/2:.6f}), 0.0))"
                            f" + min(max({v}, abs(p.y - {cz:.6f}) - {depth/2:.6f}), 0.0);"
                        )
                        v = v2
                    elif plane_name == 'YZ':
                        # YZ plane: polygon uses (y,z) coords, extrude along X
                        ops.append(f"    float {v} = {fn_name}(p.yz);")
                        v2 = nv()
                        ops.append(
                            f"    float {v2} = length(max(vec2({v}, abs(p.x - {cz:.6f}) - {depth/2:.6f}), 0.0))"
                            f" + min(max({v}, abs(p.x - {cz:.6f}) - {depth/2:.6f}), 0.0);"
                        )
                        v = v2
                    else:
                        # XY plane (default): polygon uses (x,y), extrude along Z
                        ops.append(f"    float {v} = {fn_name}(p.xy);")
                        v2 = nv()
                        ops.append(
                            f"    float {v2} = length(max(vec2({v}, abs(p.z - {cz:.6f}) - {depth/2:.6f}), 0.0))"
                            f" + min(max({v}, abs(p.z - {cz:.6f}) - {depth/2:.6f}), 0.0);"
                        )
                        v = v2
                    rect_shell = axis_aligned_rectangle(pts)
                    if rect_shell is not None:
                        rcx, rcy, rhw, rhh = rect_shell
                        swizzle = {'XZ': 'xz', 'YZ': 'yz'}.get(
                            plane_name, 'xy')
                        centre = {
                            'xy': (rcx, rcy, cz),
                            'xz': (rcx, cz, rcy),
                            'yz': (cz, rcx, rcy),
                        }[swizzle]
                        half = {
                            'xy': (rhw, rhh, depth / 2.0),
                            'xz': (rhw, depth / 2.0, rhh),
                            'yz': (depth / 2.0, rhw, rhh),
                        }[swizzle]
                        self._set_shell_seed({
                            'kind': 'box',
                            'center': centre,
                            'half': half,
                            'var': v,
                        })
                elif has_ellipses and not has_lines:
                    # Ellipse sketch → sdf_ellipse_z. OCC builds the
                    # rounding; the viewport draws the host sharp.
                    if rounding is not None:
                        self._omit_host_rounding(
                            rounding[0], rounding[2], depth, 'ellipse')
                    ell = list(sk._ellipses.values())[0]
                    ops.append(
                        f"    float {v} = sdf_ellipse_z("
                        f"p - vec3({ell.center.x:.6f}, {ell.center.y:.6f}, {cz:.6f}), "
                        f"{ell.semi_major:.6f}, {ell.semi_minor:.6f}, "
                        f"{ell.angle_rad:.6f}, {depth:.6f});"
                    )
                elif len(circles) == 2 and not has_lines:
                    # Two concentric circles → annular ring.
                    # A 2-D annulus (abs(r − r_mid) − r_half) extruded
                    # with the same slab as the polygon prism. Subtracting
                    # two finite cylinders made the bore field
                    # |z − nearest cap| (#3272): each cap filled the hole.
                    if rounding is not None:
                        self._omit_host_rounding(
                            rounding[0], rounding[2], depth, 'annulus')
                    c_outer = max(circles, key=lambda c: c.radius)
                    c_inner = min(circles, key=lambda c: c.radius)
                    r_mid = 0.5 * (c_outer.radius + c_inner.radius)
                    r_half = 0.5 * (c_outer.radius - c_inner.radius)
                    # +Z pad throw. depth is positive here; a negative
                    # depth is out of scope (same as the old
                    # sdf_cylinder_z path; not #2727 symmetric).
                    half = depth / 2.0
                    ops.append(
                        f"    float {v} = abs(length(p.xy - vec2("
                        f"{c_outer.center.x:.6f}, {c_outer.center.y:.6f}))"
                        f" - {r_mid:.6f}) - {r_half:.6f};"
                    )
                    v2 = nv()
                    ops.append(
                        f"    float {v2} = length(max(vec2({v}, "
                        f"abs(p.z - {cz:.6f}) - {half:.6f}), 0.0))"
                        f" + min(max({v}, abs(p.z - {cz:.6f}) - "
                        f"{half:.6f}), 0.0);"
                    )
                    v = v2
                elif circles and not has_lines:
                    # Single circle sketch → cylinder on XY (Z), XZ (Y), or YZ (X)
                    circ = circles[0]
                    circ_plane = self._sketch_plane_of(part, sk)
                    if rounding is not None:
                        from kenforma.export.step import FeatureBuildError
                        r_node, r_suffix, r_size, r_sides = rounding
                        if r_sides is not None:
                            raise FeatureBuildError(
                                f"'{r_node.name}': a circular extrude's "
                                f"cap is one closed rim, not a polygonal "
                                f"edge list, so a named-edge {r_node.kind} "
                                f"cannot be placed in the viewport. Pass "
                                f"the whole face."
                            )
                        if r_size >= circ.radius:
                            raise FeatureBuildError(
                                f"'{r_node.name}': {r_size * 1000.0:g} mm is "
                                f"at least the cylinder's own radius of "
                                f"{circ.radius * 1000.0:g} mm, so the "
                                f"rounding would consume the face it is "
                                f"rounding. Use a smaller size."
                            )
                        if circ_plane != 'XY':
                            self._omit_host_rounding(
                                r_node, r_size, depth, 'off_xy')
                        else:
                            ops.extend(self._rounded_extrude_ops(
                                r_node, r_suffix, r_size, var=v,
                                lateral_expr=(
                                    f'(length(p.xy - vec2({circ.center.x:.6f}, '
                                    f'{circ.center.y:.6f})) - {circ.radius:.6f})'),
                                axis='z', z_near=z_near, z_far=z_far,
                                depth=depth))
                    if rounding is None or circ_plane != 'XY':
                        cyl_call = circle_extrude_glsl(
                            circ, circ_plane, cz, depth,
                            lambda c, cn, d: self._yz_cylinder_call(
                                preamble, nv, c, cn, d),
                        )
                        ops.append(f"    float {v} = {cyl_call};")
                    if circ_plane == 'XY':
                        self._set_shell_seed({
                            'kind': 'cylinder',
                            'cx': float(circ.center.x),
                            'cy': float(circ.center.y),
                            'cz': float(cz),
                            'radius': float(circ.radius),
                            'depth': float(depth),
                            'var': v,
                            'lateral_face': f'{face_stem(f)}.lateral',
                        })
                else:
                    # A profile this emitter cannot read. A rounding
                    # still raises the bounding-box refusal; otherwise
                    # the feature is undrawn rather than an sdf_box.
                    if rounding is not None:
                        # This branch is the bounding box of a sketch the
                        # emitter could not read, not the part. Rounding it
                        # would round the box's edges and look plausible,
                        # which is the worst of the failure modes available.
                        from kenforma.export.step import FeatureBuildError
                        # Say which shape defeated the reader when there
                        # is one to name. A chain of `sk.line` calls is
                        # read now, so reaching here with a reason means
                        # the outline is open, branches, or crosses
                        # itself -- and "draw it as a polyline" is not
                        # the fix for any of those.
                        why = (f' The outline is drawn as separate lines '
                               f'and {chain_reason}.' if chain_reason
                               and _profile_lines(sk) else '')
                        raise FeatureBuildError(
                            f"'{rounding[0].name}': the viewport draws "
                            f"{f.name!r} as the bounding box of its sketch, "
                            f"not as the profile itself, so a rounding on it "
                            f"would round the box's edges rather than the "
                            f"part's.{why} Draw the profile as one closed "
                            f"outline -- a single sk.circle, a single "
                            f"sk.polyline, or a closed chain of sk.line "
                            f"calls -- and the rounding becomes exact."
                        )
                    # The box used to stand in for a profile this emitter
                    # cannot read. It is a wrong shape, so it is not drawn.
                    self._append_undrawn(
                        f.name, 'extrude',
                        unread if unread is not None else (
                            f"sketch '{getattr(sk, 'name', 'sketch')}' has "
                            f"no closed outline; {_NESTED_LOOP}"
                        ),
                    )
                    continue

                # Union with existing solid (not just replace)
                feature_sdf[f.name] = v
                if current_var == 'NONE':
                    current_var = v
                else:
                    u = nv()
                    ops.append(f"    float {u} = sdf_union({current_var}, {v});")
                    current_var = u
                # Advance Z offset for next extrude
                _extrude_z_offset += depth

            # ── Cut extrude ───────────────────────────────────────────────────
            elif f.kind == 'cut_extrude' and current_var != 'NONE':
                sk    = self._resolve_sketch(f.params.get('sketch'), sketch_map)
                depth = f.params.get('depth_si', 0.01)
                if sk is None:
                    continue

                # Determine the cut sketch's plane and offset. The cut starts
                # at the plane offset and extrudes `depth` along the plane's
                # normal — this is the geometric definition. Prior versions
                # tried to auto-pierce by walking back to find an extrude
                # body's Z-range, but that ignored the cut's own offset and
                # didn't handle revolve bodies at all (silent no-op).
                cut_sk_feature = next(
                    (sf for sf in part.features
                     if sf.kind in PROFILE_SKETCH_KINDS
                     and sf.params.get('sketch') is sk), None
                )
                cut_plane_obj  = cut_sk_feature.params.get('plane_obj') if cut_sk_feature else None
                cut_plane_enum = getattr(cut_plane_obj, 'plane', None) if cut_plane_obj else None
                if cut_plane_enum is not None and hasattr(cut_plane_enum, 'value'):
                    cut_plane = cut_plane_enum.value   # 'XY' | 'XZ' | 'YZ'
                else:
                    _pn = cut_sk_feature.params.get('plane', 'XY') if cut_sk_feature else 'XY'
                    cut_plane = (_pn.replace('_plane', '').upper() if _pn else 'XY')
                plane_offset = float(
                    cut_sk_feature.params.get('plane_offset', 0.0)
                ) if cut_sk_feature else 0.0

                # Direction: only the leading sign matters. The cut extrudes
                # along the plane's natural normal — for XY sketches that's Z,
                # for XZ that's Y, for YZ that's X. Users write '-Z' / '+Z' for
                # XY plane sketches by convention; the matching sign convention
                # is identical for the other planes since each plane has only
                # one normal.
                direction = f.params.get('direction', '-Z')
                sign = -1.0 if direction.startswith('-') else +1.0
                symmetric = bool(f.params.get('symmetric', False))
                # No-op unless the cut node carries depth_1_si /
                # depth_2_si. Part.cut_extrude has no those kwargs;
                # a patterned two-sided extrude seed does.
                plane_offset, depth = self._two_sided_plane_and_depth(
                    f.params, plane_offset, sign, depth)

                # Cut center & height along normal: extend only the entry face
                # by a tiny scaled epsilon so blind cut floors stay exact (#226).
                cz_cut, h_cut = blind_cut_span(
                    plane_offset, depth, sign, symmetric)

                # Same readability test as extrude. Circle cuts below are
                # already plane-aware and subtract every circle, so a
                # reason here does not skip them. It does skip the
                # bounding-box and first-polyline fallbacks further down.
                _cut_lines = bool(_profile_lines(sk))
                _cut_polys = bool(getattr(sk, '_polylines', {}))
                _cut_ell = bool(getattr(sk, '_ellipses', {}))
                _cut_arcs = bool(getattr(sk, '_arcs', {}))
                _cut_circles = list(sk._circles.values())
                cut_chain_reason = None
                _cut_chain = None
                if (_cut_lines and not _cut_polys and not _cut_ell
                        and not _cut_circles and not _cut_arcs):
                    _cut_chain, cut_chain_reason = closed_line_chain(sk)
                cut_unread = extrude_profile_unreadable(
                    sk, cut_plane, cut_chain_reason)

                # Ellipse sketch → sdf_ellipse_z cut (e.g. tooth gaps)
                # NOTE: ellipse cuts are still Z-axis only.
                for ell in getattr(sk, '_ellipses', {}).values():
                    v = nv()
                    ops.append(
                        f"    float {v} = sdf_ellipse_z("
                        f"p - vec3({ell.center.x:.6f}, {ell.center.y:.6f}, {cz_cut:.6f}), "
                        f"{ell.semi_major:.6f}, {ell.semi_minor:.6f}, "
                        f"{ell.angle_rad:.6f}, {h_cut:.6f});"
                    )
                    merged = nv()
                    ops.append(f"    float {merged} = sdf_subtract({current_var}, {v});")
                    current_var = merged

                # Circle cuts: plane-aware. The 2D circle sits in the sketch
                # plane; the cut depth runs along the plane's normal axis.
                #   XY sketch → cylinder along Z, centered at z=offset+sign*depth/2
                #   XZ sketch → cylinder along Y, centered at y=offset+sign*depth/2
                #   YZ sketch → cylinder along X, centered at x=offset+sign*depth/2
                # When symmetric=True, the center sits ON the plane offset and
                # the cylinder spans ±depth/2.
                # Apply same boundary epsilon as XY path (h_cut already inflated
                # above) — see the comment block by `_BOUNDARY_EPS`.
                _depth_eps = h_cut
                for circ in sk._circles.values():
                    coned = self._emit_countersink_cone(
                        f, circ, depth, plane_offset, sign, cut_plane,
                        symmetric, ops, nv, current_var)
                    if coned is not None:
                        current_var = coned
                        continue
                    if cut_plane == 'XZ':
                        cy_cut = cz_cut
                        cyl_expr = (
                            f"sdf_cylinder("
                            f"p - vec3({circ.center.x:.6f}, {cy_cut:.6f}, {circ.center.y:.6f}), "
                            f"{circ.radius:.6f}, {_depth_eps:.6f})"
                        )
                    elif cut_plane == 'YZ':
                        cx_cut_x = cz_cut
                        cyl_expr = None
                    else:
                        cyl_expr = (
                            f"sdf_cylinder_z("
                            f"p - vec3({circ.center.x:.6f}, {circ.center.y:.6f}, {cz_cut:.6f}), "
                            f"{circ.radius:.6f}, {h_cut:.6f})"
                        )
                    if (self._paint_box_for(f) is not None
                            and (cyl_expr is not None or cut_plane == 'YZ')):
                        if cyl_expr is None:
                            cyl_expr = self._yz_cylinder_call(
                                preamble, nv, circ, cx_cut_x, _depth_eps)
                        current_var = self._emit_guarded_subtract(
                            ops, nv, current_var, cyl_expr, f)
                        continue
                    v = nv()
                    if cut_plane == 'XZ':
                        ops.append(f"    float {v} = {cyl_expr};")
                    elif cut_plane == 'YZ':
                        ops.append(
                            f"    vec3 _q{v[1:]} = p - vec3({cx_cut_x:.6f}, "
                            f"{circ.center.x:.6f}, {circ.center.y:.6f});"
                        )
                        ops.append(
                            f"    vec2 _d{v[1:]} = abs(vec2(length(_q{v[1:]}.yz), _q{v[1:]}.x))"
                            f" - vec2({circ.radius:.6f}, {_depth_eps * 0.5:.6f});"
                        )
                        ops.append(
                            f"    float {v} = min(max(_d{v[1:]}.x, _d{v[1:]}.y), 0.0)"
                            f" + length(max(_d{v[1:]}, 0.0));"
                        )
                    else:
                        ops.append(f"    float {v} = {cyl_expr};")
                    merged = nv()
                    ops.append(f"    float {merged} = sdf_subtract({current_var}, {v});")
                    current_var = merged
                # A closed line chain that is not an axis-aligned
                # rectangle is the polygon, not the point bounding box.
                # The rectangle stays the box: that box is the profile.
                chain_prism = False
                if (_cut_chain is not None
                        and axis_aligned_rectangle(_cut_chain) is None):
                    if self._paint_box_for(f) is not None:
                        expr = self._polygon_prism_call(
                            preamble, nv, _cut_chain, cut_plane, cz_cut, h_cut)
                        current_var = self._emit_guarded_subtract(
                            ops, nv, current_var, expr, f)
                    else:
                        inst = self._emit_polygon_prism(
                            'p', _cut_chain, cut_plane, cz_cut, h_cut,
                            ops, preamble, nv)
                        current_var = self._merge_pattern_instance(
                            ops, nv, current_var, inst, True)
                    chain_prism = True
                # A single sk.polyline (no circles / ellipses / lines) is
                # the same profile the extrude path already reads. Without
                # this a polyline slot cut drew nothing, so a circular
                # pattern of one had no seed and no copies (#1490).
                if (not sk._circles and not getattr(sk, '_ellipses', {})
                        and not _profile_lines(sk)
                        and cut_unread is None):
                    pl_pts = self._sketch_polyline_pts(sk)
                    if pl_pts:
                        if self._paint_box_for(f) is not None:
                            expr = self._polygon_prism_call(
                                preamble, nv, pl_pts, cut_plane, cz_cut, h_cut)
                            current_var = self._emit_guarded_subtract(
                                ops, nv, current_var, expr, f)
                        else:
                            inst = self._emit_polygon_prism(
                                'p', pl_pts, cut_plane, cz_cut, h_cut,
                                ops, preamble, nv)
                            current_var = self._merge_pattern_instance(
                                ops, nv, current_var, inst, True)
                # Rectangular sketch (no circles) → box cut. Not when
                # the profile is one the extrude helper refuses, and not
                # when the closed chain was already emitted as a polygon:
                # that box is the sketch bounds, not the profile.
                pts = [pt for pt in sk._points.values() if pt.name != 'origin']
                if (pts and not sk._circles and not chain_prism
                        and cut_unread is None):
                    xs2 = [pt.x for pt in pts]
                    ys2 = [pt.y for pt in pts]
                    w2  = max(xs2) - min(xs2)
                    h2  = max(ys2) - min(ys2)
                    cx2 = min(xs2) + w2 / 2
                    cy2 = min(ys2) + h2 / 2
                    if w2 > 1e-6 and h2 > 1e-6:
                        box_expr = (
                            f"sdf_box("
                            f"p - vec3({cx2:.6f}, {cy2:.6f}, {cz_cut:.6f}), "
                            f"vec3({w2/2:.6f}, {h2/2:.6f}, {h_cut * 0.5:.6f}))"
                        )
                        if self._paint_box_for(f) is not None:
                            current_var = self._emit_guarded_subtract(
                                ops, nv, current_var, box_expr, f)
                        else:
                            v  = nv()
                            ops.append(f"    float {v} = {box_expr};")
                            merged = nv()
                            ops.append(f"    float {merged} = sdf_subtract({current_var}, {v});")
                            current_var = merged
                cut_notice = cut_profile_notice(sk, cut_plane, cut_unread)
                if cut_notice:
                    self._append_undrawn(f.name, 'cut_extrude', cut_notice)

            # ── Pattern linear ────────────────────────────────────────────────
            elif f.kind == 'pattern_linear':
                seed_name = self._undrawn_seed_name(f, feature_map)
                if seed_name is not None:
                    self._append_undrawn(
                        f.name, f.kind, f'seed {seed_name} is not drawn')
                    continue
                if (current_var == 'NONE'
                        and not self._pattern_seed_is_general(
                            f, feature_map)):
                    continue
                direction = f.params.get('direction', '+X')
                spacing   = f.params.get('spacing_si', 0.0)
                count     = int(f.params.get('count', 1))
                dir_map   = {
                    '+X': (1,0,0), '-X': (-1,0,0),
                    '+Y': (0,1,0), '-Y': (0,-1,0),
                    '+Z': (0,0,1), '-Z': (0,0,-1),
                }
                dx, dy, dz = dir_map.get(direction, (1,0,0))

                # Resolve referenced cut feature (stored as string name)
                feat_ref = f.params.get('feature')
                cut_f    = feature_map.get(feat_ref) if isinstance(feat_ref, str) else feat_ref

                for i in range(1, count):
                    ox = dx * spacing * i
                    oy = dy * spacing * i
                    oz = dz * spacing * i
                    if cut_f is None:
                        continue
                    if cut_f.kind in self._PATTERN_SEED_KINDS:
                        from kenforma.ui.gl.loft_sdf import emit_linear
                        current_var = emit_linear(
                            self, f, cut_f, ops, nv, current_var)
                        break
                    if cut_f.kind not in ('extrude', 'cut_extrude'):
                        continue
                    sk2  = self._resolve_sketch(cut_f.params.get('sketch'), sketch_map)
                    dep2 = cut_f.params.get('depth_si', 0.01)
                    if sk2 is None:
                        continue
                    for circ in sk2._circles.values():
                        v  = nv()
                        # Use cut's own plane_offset for Z, not first extrude's depth.
                        # Honor the cut's direction and symmetric flag along its plane normal.
                        cut2_plane_z = 0.0
                        cut2_sk_name = cut_f.params.get('sketch') if isinstance(cut_f.params.get('sketch'), str) else ''
                        for _sf3 in part.features:
                            if _sf3.kind in PROFILE_SKETCH_KINDS:
                                if _sf3.params.get('sketch') is sk2 or _sf3.name == cut2_sk_name:
                                    cut2_plane_z = float(_sf3.params.get('plane_offset', 0.0))
                                    break
                        cut2_dir = cut_f.params.get('direction', '-Z')
                        cut2_sign = -1.0 if cut2_dir.startswith('-') else +1.0
                        cut2_plane_z, dep2 = self._two_sided_plane_and_depth(
                            cut_f.params, cut2_plane_z, cut2_sign, dep2)
                        cut2_sym  = bool(cut_f.params.get('symmetric', False))
                        if cut_f.kind == 'cut_extrude':
                            cz2_base, _dep2_eps = blind_cut_span(
                                cut2_plane_z, dep2, cut2_sign, cut2_sym)
                            cz2 = cz2_base + oz
                        else:
                            cz2 = (
                                cut2_plane_z + oz if cut2_sym
                                else cut2_plane_z + cut2_sign * (dep2 / 2.0) + oz
                            )
                            _dep2_eps = dep2
                        ops.append(
                            f"    float {v} = sdf_cylinder_z("
                            f"p - vec3({circ.center.x+ox:.6f}, "
                            f"{circ.center.y+oy:.6f}, {cz2:.6f}), "
                            f"{circ.radius:.6f}, {_dep2_eps:.6f});"
                        )
                        merged = nv()
                        ops.append(f"    float {merged} = sdf_subtract({current_var}, {v});")
                        current_var = merged

            # ── Circular pattern ───────────────────────────────────────────
            # ── Revolve / Cut-Revolve ─────────────────────────────────────────
            elif f.kind == 'revolve':
                sk_ref = f.params.get('sketch')
                sk = sketch_map.get(sk_ref) if isinstance(sk_ref, str) else sk_ref
                if sk is None:
                    continue
                polylines = list(getattr(sk, '_polylines', {}).values())
                hollow = f.params.get('hollow', False)
                axis_name  = f.params.get('axis', 'Z')
                axis_point = f.params.get('axis_point', [0.0, 0.0, 0.0])
                axis_dir   = f.params.get('axis_dir',   [0.0, 0.0, 1.0])
                rz_expr = _revolve_rz_expr(axis_name, axis_point, axis_dir)
                plane_frame = self._sketch_plane_frame_of(part, sk)
                rev_origin, rev_dir = _resolve_revolve_axis(
                    axis_name, f.params.get('axis_point'), f.params.get('axis_dir'))

                # A circular section is a torus (or a sphere when the
                # centre sits on the axis). The walk below only reads
                # polylines, so a lone sk.circle used to fall through
                # to the 100 mm placeholder box (#1492).
                circ = (
                    _revolve_circle_seed(sk, plane_frame, rev_origin, rev_dir)
                    if not polylines else None
                )
                if circ is not None:
                    R, z0, r = circ
                    v = nv()
                    expr = _revolve_circle_field_glsl(
                        R, z0, r, axis_name, axis_point, axis_dir)
                    ops.append(f"    float {v} = {expr};")
                    self._bind_seed_expr(
                        preamble, f.name, expr, cut=bool(hollow),
                        prefix='seed', wide=True)
                    if not hollow:
                        feature_sdf[f.name] = v
                    if hollow:
                        if current_var == 'NONE':
                            current_var = v
                        else:
                            sv = nv()
                            ops.append(
                                f"    float {sv} = sdf_subtract("
                                f"{current_var}, {v});")
                            current_var = sv
                    else:
                        if current_var == 'NONE':
                            current_var = v
                        else:
                            uv = nv()
                            ops.append(
                                f"    float {uv} = sdf_union("
                                f"{current_var}, {v});")
                            current_var = uv
                    continue
                raw_pts = None
                undrawn_reason = None
                has_other_curves = bool(
                    getattr(sk, '_arcs', None)
                    or getattr(sk, '_ellipses', None)
                    or getattr(sk, '_circles', None)
                    or getattr(sk, '_splines', None)
                    or getattr(sk, '_style_splines', None)
                )
                if polylines:
                    if len(polylines) > 1 or has_other_curves or _profile_lines(sk):
                        undrawn_reason = (
                            f"sketch '{sk.name}' has multiple or mixed revolve "
                            f"profiles; using B-Rep fallback"
                        )
                    else:
                        raw_pts = polylines[0].points_si
                else:
                    if has_other_curves:
                        undrawn_reason = (
                            f"sketch '{sk.name}' has mixed or curved revolve "
                            f"entities (arcs/ellipses/splines); using B-Rep fallback"
                        )
                    else:
                        chain_pts, chain_why = closed_line_chain(sk)
                        if chain_pts is not None:
                            raw_pts = chain_pts
                        else:
                            undrawn_reason = (
                                f"sketch '{sk.name}' revolve profile cannot be "
                                f"emitted as SDF ({chain_why})"
                            )
                if raw_pts is None:
                    if undrawn_reason is not None:
                        self.last_undrawn.append((
                            f.name,
                            'cut_revolve' if hollow else 'revolve',
                            undrawn_reason,
                        ))
                    continue
                pts = [
                    _sketch_pt_to_revolve_rz(u, v, plane_frame, rev_origin, rev_dir)
                    for (u, v) in raw_pts
                ]

                # An axis-aligned rectangle revolved a full turn is a 2-D
                # box in the meridian (r, z) plane, and the polygon walk
                # below is four `_sdPolygonEdge` calls computing exactly
                # that. See :data:`_revolve_rect` for why it is exact and
                # what it is worth. Off by default; the arm is measured
                # through `--ab revolve-rect`.
                #
                # Only a full revolution: a partial one has two cap
                # planes the profile does not describe, and the emitter
                # does not draw them today either — that is a separate
                # gap, not this branch's to close silently.
                rect_box = None
                if revolve_rect() == 'box':
                    full_turn = abs(float(f.params.get(
                        'angle_rad', 2.0 * math.pi)) - 2.0 * math.pi) < 1e-9
                    rect = axis_aligned_rectangle(pts) if full_turn else None
                    if rect is not None:
                        r_c, z_c, r_half, z_half = rect
                        # `reaches_axis` is why the two cases differ: the
                        # profile's inner edge then lies on the axis and
                        # is not a surface, so the radial term is
                        # one-sided and the field comes back *tighter*
                        # than the walk's, never looser.
                        reaches_axis = (r_c - r_half) <= REVOLVE_AXIS_EPS_M
                        rect_box = (r_c, z_c, r_half, z_half, reaches_axis)

                if hollow and rect_box is None:
                    pts = extend_cut_revolve_axis_pts(pts)
                n   = len(pts)

                # Emit polygon SDF for the 2D profile
                fn_name    = f'_poly{var_idx[0]}'
                poly_lines = [f'float {fn_name}(vec2 q) {{']
                poly_lines.append(
                    f'    float d = dot(q - vec2({pts[0][0]:.6f},{pts[0][1]:.6f}),'
                    f' q - vec2({pts[0][0]:.6f},{pts[0][1]:.6f}));'
                )
                poly_lines.append('    float s = 1.0;')
                for ei in range(n):
                    a = pts[ei]; b = pts[(ei+1) % n]
                    poly_lines.append(
                        f'    _sdPolygonEdge(q,'
                        f' vec2({a[0]:.6f},{a[1]:.6f}),'
                        f' vec2({b[0]:.6f},{b[1]:.6f}), d, s);'
                    )
                poly_lines.append('    return s * sqrt(d);')
                poly_lines.append('}')
                if rect_box is None:
                    preamble.append('\n'.join(poly_lines))

                v = nv()
                if rect_box is None:
                    ops.append(f"    float {v} = {fn_name}({rz_expr});")
                else:
                    # The same box, whatever the axis: `rz_expr` has
                    # already reduced the point to (r, z), so one form
                    # covers Z, X, Y and the general-axis case rather
                    # than four copies of a cylinder primitive — and it
                    # is the only one that reaches a CUSTOM axis at all,
                    # which is where starfighter_fuselage's Socket is.
                    r_c, z_c, r_half, z_half, reaches_axis = rect_box
                    q = f'_rz{v[1:]}'
                    d = f'_rd{v[1:]}'
                    radial = (f'{q}.x - {r_c + r_half:.6f}' if reaches_axis
                              else f'abs({q}.x - {r_c:.6f}) - {r_half:.6f}')
                    ops.append(f"    vec2 {q} = {rz_expr};")
                    ops.append(
                        f"    vec2 {d} = vec2({radial}, "
                        f"abs({q}.y - {z_c:.6f}) - {z_half:.6f});")
                    ops.append(
                        f"    float {v} = min(max({d}.x, {d}.y), 0.0)"
                        f" + length(max({d}, 0.0));")

                if not hollow:
                    feature_sdf[f.name] = v
                if hollow:
                    if current_var == 'NONE':
                        current_var = v
                    else:
                        sv = nv()
                        ops.append(f"    float {sv} = sdf_subtract({current_var}, {v});")
                        current_var = sv
                else:
                    if current_var == 'NONE':
                        current_var = v
                    else:
                        uv = nv()
                        ops.append(f"    float {uv} = sdf_union({current_var}, {v});")
                        current_var = uv

            # ── Sweep (frustum / concentric reducer) ──────────────────────────
            elif f.kind == 'sweep':
                if (f.params or {}).get('spine'):
                    current_var = self._emit_sweep_spine(
                        f, part, sketch_map, ops, nv, current_var)
                    continue
                r1     = f.params['r_start']
                r2     = f.params['r_end']
                h      = f.params['length_si']
                z_off  = f.params.get('z_offset', 0.0)
                hollow = f.params.get('hollow', False)
                # sdf_frustum: bottom at p.z=0, top at p.z=h.
                # Shift p so z_off maps to frustum bottom (not center).
                v = nv()
                sweep_expr = (
                    f"sdf_frustum(p - vec3(0.0, 0.0, {z_off:.6f}), "
                    f"{r1:.6f}, {r2:.6f}, {h:.6f})"
                )
                if not (f.params or {}).get('spine'):
                    self._bind_seed_expr(
                        preamble, f.name, sweep_expr, cut=bool(hollow),
                        prefix='seed', wide=True)
                if hollow:
                    ops.append(
                        f"    float {v} = {sweep_expr};"
                    )
                    sv = nv()
                    ops.append(f"    float {sv} = sdf_subtract({current_var}, {v});")
                    current_var = sv
                else:
                    ops.append(
                        f"    float {v} = sdf_frustum(p - vec3(0.0, 0.0, {z_off:.6f}), "
                        f"{r1:.6f}, {r2:.6f}, {h:.6f});"
                    )
                    feature_sdf[f.name] = v
                    if current_var == 'NONE':
                        current_var = v
                    else:
                        uv = nv()
                        ops.append(f"    float {uv} = sdf_union({current_var}, {v});")
                        current_var = uv

            elif f.kind == 'pattern_circular':
                seed_name = self._undrawn_seed_name(f, feature_map)
                if seed_name is not None:
                    self._append_undrawn(
                        f.name, f.kind, f'seed {seed_name} is not drawn')
                    continue
                if (current_var == 'NONE'
                        and not self._pattern_seed_is_general(
                            f, feature_map)):
                    continue
                current_var = self._emit_pattern_circular(
                    f, part, feature_map, sketch_map,
                    ops, preamble, nv, current_var)

            elif f.kind == 'mirror':
                seed_name = self._undrawn_seed_name(f, feature_map)
                if seed_name is not None:
                    self._append_undrawn(
                        f.name, f.kind, f'seed {seed_name} is not drawn')
                    continue
                if current_var == 'NONE':
                    continue
                current_var = self._emit_mirror(
                    f, part, feature_map, sketch_map, ops, preamble, nv,
                    current_var)

            elif f.kind == 'loft':
                current_var = self._emit_loft(
                    f, part, sketch_map, ops, preamble, nv, current_var)
                if f.name in self._seed_var:
                    feature_sdf[f.name] = self._seed_var[f.name]

            elif f.kind == 'shell':
                current_var = self._emit_shell(f, ops, nv, current_var, part)

            elif f.kind == 'draft':
                current_var = self._emit_draft(
                    f, part, ops, nv, current_var)

            elif f.kind in VIEWPORT_UNAVAILABLE_BY_KIND:
                # A refused / failed build must not get the
                # "… built; viewport preview unavailable" sentence.
                if f.name not in skip_omits:
                    self.record_viewport_omit(
                        f.name, f.kind,
                        VIEWPORT_UNAVAILABLE_BY_KIND[f.kind])

            elif f.kind in ('union', 'difference', 'intersection'):
                current_var = self._emit_boolean(
                    f, feature_sdf, ops, preamble, nv, current_var)

        if current_var == 'NONE':
            from kenforma.geometry.step_import import imported_feature_nodes
            from kenforma.part.active import has_active_solid
            # File → New has no features. Same empty field as an
            # import-only body — not the 100 mm placeholder box.
            # A solid-producing feature this compiler did not emit
            # still gets that box, so a skipped seed stays visible.
            # No active solid (suppressed, past the bar, or only a
            # sketch) is empty space. ``has_active_solid`` is the
            # shared predicate, including a bar parked on a sketch.
            # A placement-tagged plane or a wrapped loft is not shaded
            # as the nearest principal-axis stand-in, and it is not
            # the 100 mm placeholder either. ``last_undrawn`` names it.
            unshaded_kinds = (
                'sketch', 'wrapped_section', 'fillet', 'fillet_variable',
                'chamfer',
                'helix', 'polyline_path', 'sketch_3d',
                'reference_axis', 'reference_point', 'coordinate_system',
                'derived_sketch',
            )
            solids = [node for node in active if node.kind not in unshaded_kinds]
            only_unshaded = bool(solids) and all(
                node.name in noticed for node in solids)
            if (imported_feature_nodes(part)
                    or part_is_featureless(part)
                    or not has_active_solid(part)
                    or only_unshaded
                    or self.last_undrawn):
                ops.append("    float d1 = 1e9;")
            else:
                ops.append("    float d1 = sdf_box(p, vec3(0.05, 0.05, 0.05));")
            current_var = 'd1'

        body = "\n".join(ops)
        pre  = "\n".join(preamble)
        glsl = f"""
{pre}
float sdf_scene(vec3 p) {{
{body}
    return {current_var};
}}
"""
        self.last_occ_fallback_mesh = None
        if getattr(self, '_occ_fallback', False):
            from kenforma.ui.gl._occ_mesh_fallback import resolve_part_occ_fallback

            occ_mesh, remaining_undrawn = resolve_part_occ_fallback(
                part, self.last_undrawn)
            if occ_mesh is not None:
                self.last_occ_fallback_mesh = occ_mesh
                self.last_undrawn = remaining_undrawn

        return self._with_curvature_overlay(
            self._with_draft_overlay(glsl, part), part)

    def _with_draft_overlay(self, glsl: str, part) -> str:
        """Append the draft-analysis colour overlay, or return ``glsl``.

        Armed by :attr:`draft_overlay` (a ``DraftReport``). Off is a
        no-op so existing compiler tests stay byte-identical. The
        emitted ``draft_overlay_albedo`` is what the fragment
        template calls from ``shadeHit``.
        """
        report = getattr(self, 'draft_overlay', None)
        self.last_draft_overlay = None
        if report is None:
            return glsl
        from kenforma.analysis.draft import DraftReport, overlay_glsl
        if not isinstance(report, DraftReport):
            return glsl
        self.last_draft_overlay = report
        extra = overlay_glsl(report, part)
        if not extra:
            return glsl
        return glsl.rstrip() + '\n\n' + extra

    def _with_curvature_overlay(self, glsl: str, part) -> str:
        """Append the curvature-analysis colour overlay, or return ``glsl``.

        Armed by :attr:`curvature_overlay` (a ``CurvatureReport``). Off
        is a no-op so existing compiler tests stay byte-identical. The
        emitted ``curvature_overlay_albedo`` is wrapped as
        ``draft_overlay_albedo`` so the fragment template's existing
        tint line colours the hit.
        """
        report = getattr(self, 'curvature_overlay', None)
        self.last_curvature_overlay = None
        if report is None:
            return glsl
        from kenforma.analysis.curvature import CurvatureReport, overlay_glsl
        if not isinstance(report, CurvatureReport):
            return glsl
        self.last_curvature_overlay = report
        extra = overlay_glsl(report, part)
        if not extra:
            return glsl
        return glsl.rstrip() + '\n\n' + extra

    @property
    def draft_overlay(self):
        return getattr(self, '_draft_overlay', None)

    @draft_overlay.setter
    def draft_overlay(self, value) -> None:
        self._draft_overlay = value
        if value is not None:
            self._curvature_overlay = None

    @property
    def curvature_overlay(self):
        return getattr(self, '_curvature_overlay', None)

    @curvature_overlay.setter
    def curvature_overlay(self, value) -> None:
        self._curvature_overlay = value
        if value is not None:
            self._draft_overlay = None

    #: The BVH nodes the last :meth:`compile_assembly` emitted a
    #: traversal over, or None for a scene below ``BVH_THRESHOLD`` that
    #: used the flat union instead. The viewport uploads these.


def _emit_rib_feature(compiler, feature, part, sketch_map, ops, preamble,
                      nv, current_var):
    """FeatureSpec ``sdf_emit`` entry point for ``kind='rib'``."""
    return compiler._emit_rib(
        feature, part, sketch_map, ops, preamble, nv, current_var)


import kenforma.ui.gl._compiler_rounding_mixin as __compiler_rounding_mixin
__compiler_rounding_mixin._bind_host(globals())
import kenforma.ui.gl._compiler_assembly_mixin as __compiler_assembly_mixin
__compiler_assembly_mixin._bind_host(globals())

