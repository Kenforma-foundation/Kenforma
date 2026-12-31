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


class GlslSdfCompiler:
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

    # ── Whole-face rounding (Phase K1 step 5) ────────────────────────────────
    #
    # Design and the measurements behind it:
    # ``docs/phase-k1-step5-sdf-design.md``. The one-line version, because
    # the wrong version is written down in three other places: a whole-face
    # rounding is **not** round-by-offset. ``fillet('Box.top', r)`` rounds
    # four of a box's twelve edges; ``sdRoundBox`` rounds all twelve, removes
    # 2.47x the material, and puts 103 of 20,000 sampled points on the wrong
    # side of the surface. What is exact is a two-argument rounded
    # intersection at the seam between the named face and its neighbours,
    # which is what ``_rounded_extrude_ops`` emits.
    #
    # A rounding is emitted **at its host extrude**, not at its own place in
    # the feature list, because ``compile`` unions each feature into an
    # accumulator and by the time the rounding node is reached the host's
    # individual face constraints are gone. ``_roundings_by_host`` is the
    # pre-pass that pairs them up, and it is also where every refusal lives.

    def _emit_rib(self, feature, part, sketch_map, ops, preamble, nv,
                  current_var):
        """Union an oriented prism that stands in for the rib solid."""
        from kenforma.geometry.sketch_frame import sketch_frame_for_node
        from kenforma.part.rib import (
            VIEWPORT_PREVIEW_UNAVAILABLE,
            body_boxes_uv_for_rib, rib_viewport_preview_blocked,
            thickness_offsets_mm,
        )

        if rib_viewport_preview_blocked(part, feature):
            self._append_undrawn(
                feature.name, 'rib', VIEWPORT_PREVIEW_UNAVAILABLE)
            return current_var
        params = getattr(feature, 'params', None) or {}
        sk = self._resolve_sketch(params.get('sketch'), sketch_map)
        pts = _rib_profile_uv(sk)
        if pts is None or len(pts) < 2:
            self._append_undrawn(
                feature.name, 'rib',
                'rib profile is not a line or open polyline')
            return current_var
        sketch_node = _sketch_feature_for(part, sk)
        frame = sketch_frame_for_node(sketch_node)
        if frame is None:
            self._append_undrawn(
                feature.name, 'rib',
                'rib sketch plane is not a principal plane')
            return current_var
        thickness_si = float(params.get('thickness_si') or 0.0)
        if thickness_si <= 0.0:
            self._append_undrawn(
                feature.name, 'rib', 'rib thickness is missing')
            return current_var
        side = str(params.get('thickness_side') or 'midplane')
        direction = str(params.get('direction') or 'parallel')
        flip = bool(params.get('flip'))
        fill_flip = bool(params.get('fill_flip'))
        t_neg_mm, t_pos_mm = thickness_offsets_mm(
            thickness_si * 1000.0, side, flip)
        t_neg = t_neg_mm * 0.001
        t_pos = t_pos_mm * 0.001
        if direction == 'normal':
            self._append_undrawn(
                feature.name, 'rib', VIEWPORT_PREVIEW_UNAVAILABLE)
            return current_var
        boxes = body_boxes_uv_for_rib(part, feature, frame)
        poly = _rib_fill_polygon_uv(
            pts, body_boxes_uv=boxes, fill_flip=fill_flip)
        prism_params = {'depth_1_si': t_pos, 'depth_2_si': t_neg}
        depth = t_neg + t_pos
        if poly is None:
            self._append_undrawn(
                feature.name, 'rib',
                'rib profile cannot form a fill polygon')
            return current_var
        seed, current_var = self._emit_oriented_prism(
            poly, frame, depth, None, ops, preamble, nv, current_var,
            params=prism_params)
        self._seed_var[feature.name] = seed
        return current_var

    def _emit_oriented_prism(self, profile_pts, frame, depth, direction,
                             ops, preamble, nv, current_var, params=None):
        """Extrude ``profile_pts`` along ``frame.normal`` in local UVW."""
        ox, oy, oz = (float(c) for c in frame.origin)
        xx, xy, xz = (float(c) for c in frame.ax_x)
        yx, yy, yz = (float(c) for c in frame.ax_y)
        nx, ny, nz = (float(c) for c in frame.normal)
        sign = _extrude_along_normal(direction, frame.normal)
        w0, w1 = self._two_sided_w_span(params, sign, depth)
        half = abs(w1 - w0) * 0.5
        cz = 0.5 * (w0 + w1)
        q = nv()
        origin = f'vec3({ox:.6f}, {oy:.6f}, {oz:.6f})'
        ops.append(
            f'    vec3 {q} = vec3('
            f'dot(p - {origin}, vec3({xx:.6f}, {xy:.6f}, {xz:.6f})), '
            f'dot(p - {origin}, vec3({yx:.6f}, {yy:.6f}, {yz:.6f})), '
            f'dot(p - {origin}, vec3({nx:.6f}, {ny:.6f}, {nz:.6f})));'
        )
        v = nv()
        rect = axis_aligned_rectangle(profile_pts)
        if rect is not None:
            rcx, rcy, rhw, rhh = rect
            ops.append(
                f'    float {v} = sdf_box({q} - vec3({rcx:.6f}, '
                f'{rcy:.6f}, {cz:.6f}), vec3({rhw:.6f}, {rhh:.6f}, '
                f'{half:.6f}));'
            )
        else:
            n = len(profile_pts)
            fn_name = f'_poly{q}'
            poly_lines = [f'float {fn_name}(vec2 q) {{']
            a0 = profile_pts[0]
            poly_lines.append(
                f'    float d = dot(q - vec2({a0[0]:.6f},{a0[1]:.6f}), '
                f'q - vec2({a0[0]:.6f},{a0[1]:.6f}));')
            poly_lines.append('    float s = 1.0;')
            for ei in range(n):
                a = profile_pts[ei]
                b = profile_pts[(ei + 1) % n]
                poly_lines.append(
                    f'    _sdPolygonEdge(q, vec2({a[0]:.6f},{a[1]:.6f}), '
                    f'vec2({b[0]:.6f},{b[1]:.6f}), d, s);')
            poly_lines.append('    return s * sqrt(d);')
            poly_lines.append('}')
            preamble.append('\n'.join(poly_lines))
            ops.append(f'    float {v} = {fn_name}({q}.xy);')
            v2 = nv()
            ops.append(
                f'    float {v2} = length(max(vec2({v}, abs({q}.z - {cz:.6f}) '
                f'- {half:.6f}), 0.0))'
                f' + min(max({v}, abs({q}.z - {cz:.6f}) - {half:.6f}), 0.0);'
            )
            v = v2
        if current_var == 'NONE':
            return v, v
        u = nv()
        ops.append(f'    float {u} = sdf_union({current_var}, {v});')
        return v, u

    def _emit_oriented_cylinder(self, circle, frame, depth, direction,
                                ops, preamble, nv, current_var, params=None):
        """Extrude a closed circle along ``frame.normal`` in local UVW."""
        cx, cy, radius = (float(c) for c in circle)
        ox, oy, oz = (float(c) for c in frame.origin)
        xx, xy, xz = (float(c) for c in frame.ax_x)
        yx, yy, yz = (float(c) for c in frame.ax_y)
        nx, ny, nz = (float(c) for c in frame.normal)
        sign = _extrude_along_normal(direction, frame.normal)
        w0, w1 = self._two_sided_w_span(params, sign, depth)
        cz = 0.5 * (w0 + w1)
        depth = abs(w1 - w0)
        q = nv()
        origin = f'vec3({ox:.6f}, {oy:.6f}, {oz:.6f})'
        ops.append(
            f'    vec3 {q} = vec3('
            f'dot(p - {origin}, vec3({xx:.6f}, {xy:.6f}, {xz:.6f})), '
            f'dot(p - {origin}, vec3({yx:.6f}, {yy:.6f}, {yz:.6f})), '
            f'dot(p - {origin}, vec3({nx:.6f}, {ny:.6f}, {nz:.6f})));'
        )
        v = nv()
        ops.append(
            f'    float {v} = sdf_cylinder_z('
            f'{q} - vec3({cx:.6f}, {cy:.6f}, {cz:.6f}), '
            f'{radius:.6f}, {float(depth):.6f});'
        )
        if current_var == 'NONE':
            return v, v
        u = nv()
        ops.append(f'    float {u} = sdf_union({current_var}, {v});')
        return v, u

    @staticmethod
    def _sketch_plane_frame_of(part, sk):
        """Return ``SketchPlaneFrame`` for ``sk`` (or ``None`` if unavailable)."""
        from kenforma.geometry.sketch_frame import (
            placed_sketch_frame, sketch_plane_frame,
        )
        feature = next((sf for sf in part.features
                        if sf.kind in PROFILE_SKETCH_KINDS
                        and sf.params.get('sketch') is sk), None)
        if feature is None:
            return None
        plane_obj = feature.params.get('plane_obj')
        if plane_obj is not None:
            frame = placed_sketch_frame(plane_obj) or sketch_plane_frame(plane_obj)
            if frame is not None:
                return frame
        name = feature.params.get('plane', 'XY') or 'XY'
        return sketch_plane_frame(name.replace('_plane', '').upper())

    @staticmethod
    def _sketch_plane_of(part, sk) -> str:
        """``'XY'`` / ``'XZ'`` / ``'YZ'`` for a sketch, defaulting to XY.

        The same derivation the polyline emitter does inline: prefer the
        ``SketchPlane`` enum on ``plane_obj``, because that survives
        ``offset_plane()`` auto-naming a fresh ``'Plane_1'``, and fall
        back to the plane string.
        """
        feature = next((sf for sf in part.features
                        if sf.kind in PROFILE_SKETCH_KINDS
                        and sf.params.get('sketch') is sk), None)
        if feature is None:
            return 'XY'
        plane_obj  = feature.params.get('plane_obj')
        plane_enum = getattr(plane_obj, 'plane', None) if plane_obj else None
        if plane_enum is not None and hasattr(plane_enum, 'value'):
            return plane_enum.value
        name = feature.params.get('plane', 'XY') or 'XY'
        return name.replace('_plane', '').upper()

    #: Faces this emitter can place exactly. ``side_<i>`` is deferred, not
    #: because the operator does not work — the design doc measures it
    #: working — but because ``side_<i>`` is ordered by geometry through
    #: ``_resolve_sketch_n_sides`` while the polygon emitter below walks the
    #: polyline in write order. Wiring it means proving those agree; getting
    #: it wrong rounds a different face than the B-rep, silently.
    ROUNDABLE_FACES = ('top', 'bottom')

    def _refuse_chamfer_angle(self, node) -> None:
        """``FeatureBuildError`` unless ``angle_rad`` is inside (0°, 90°).

        The same open interval as ``Part.chamfer``. 0° and 90° make the
        other setback 0 or infinite, and the shader divides by it.
        """
        from kenforma.export.step import FeatureBuildError

        params = getattr(node, 'params', None) or {}
        if params.get('angle_rad') is None:
            return
        angle = float(params['angle_rad'])
        if math.isfinite(angle) and 0.0 < angle < math.pi / 2.0:
            return
        raise FeatureBuildError(
            f"'{node.name}': angle must be inside (0°, 90°)."
        )

    def _note_rounding_undrawn(self, node, reason: str) -> None:
        """One ``last_undrawn`` row. ``reason`` is the reason code."""
        self._append_undrawn(node.name, node.kind, reason)

    def _variable_fillet_omit_reason(self, node) -> str:
        """Multi-point rail is a BSpline; the viewport stays sharp."""
        return (
            f"'{node.name}': the viewport can only draw a constant-radius "
            f"fillet, and this feature is a multi-point variable-radius "
            f"fillet. The B-rep still builds; drawing a constant radius "
            f"would disagree with the solid."
        )

    def _two_radius_omit_reason(self, node) -> str:
        """Spec §4 sentence: host stays sharp; the B-rep still builds."""
        params = getattr(node, 'params', None) or {}
        r_start = float(params.get('radius_si') or 0.0) * 1000.0
        r_end = float(params.get('radius_end_si') or 0.0) * 1000.0
        return (
            f"'{node.name}': the viewport can only draw a constant-radius "
            f"fillet, and this feature is a two-radius fillet from "
            f"{r_start:g} mm to {r_end:g} mm. The B-rep still builds; "
            f"drawing a constant radius would disagree with the solid."
        )

    def _rounding_size_si(self, node, size_si):
        params = node.params or {}
        values = []
        if size_si:
            values.append(float(size_si))
        for key in ('distance_si', 'distance2_si', 'radius_si'):
            if params.get(key):
                values.append(float(params[key]))
        if params.get('angle_rad') is not None and params.get('distance_si'):
            values.append(float(params['distance_si']) * math.tan(
                float(params['angle_rad'])))
        for group in params.get('sets') or ():
            values.append(float(group.get('radius_si') or 0.0))
        return max(values) if values else 0.0

    def _place_lateral_edge(self, part, params):
        """``(cap, {side})`` when every edge is that cap edge of one side."""
        from kenforma.geometry.rounding_select import (
            lateral_cap_edge, parse_edge_identifier, rounding_edge_ids,
            rounding_face_id,
        )
        face_id = rounding_face_id(params)
        if not face_id or '.side_' not in face_id:
            return None
        roles = []
        for ident in rounding_edge_ids(params):
            parsed = parse_edge_identifier(ident)
            if parsed is None:
                return None
            role = lateral_cap_edge(part, parsed[0], parsed[1])
            if role is None:
                return None
            roles.append(role)
        if not roles:
            return None
        caps = {role[0] for role in roles}
        sides = {role[1] for role in roles}
        if len(caps) != 1:
            return None
        return next(iter(caps)), sides

    def _contour_conflict(self, part, node, params, suffix):
        """``FeatureBuildError`` for C6 or an explicit False chain, else None."""
        from kenforma.export.step import FeatureBuildError
        from kenforma.geometry._propagation import _outline_points
        from kenforma.geometry.rounding_select import (
            edge_index_to_side, parse_edge_identifier, profile_cap_chain,
            rounding_edge_ids, rounding_face_id,
        )
        face_id = rounding_face_id(params)
        if not face_id:
            return None
        from kenforma.part.feature_names import (
            lookup_face_source, split_selector,
        )
        host_name, _rest = split_selector(face_id)
        host = lookup_face_source(part, host_name)
        points = _outline_points(host, part) if host is not None else None

        def sides_of(idents):
            found = []
            for ident in idents:
                parsed = parse_edge_identifier(ident)
                if parsed is None:
                    return None
                side = edge_index_to_side(part, parsed[0], parsed[1])
                if side is None:
                    return None
                found.append(side)
            return found

        sets = params.get('sets') or ()
        if node.kind == 'fillet' and len(sets) >= 2 and points:
            chains = []
            mapped = True
            for group_index, group in enumerate(sets):
                edges = tuple(group.get('edges') or ())
                selected = sides_of(edges)
                if selected is None:
                    mapped = False
                    break
                chain = profile_cap_chain(points, selected) or selected
                chains.append((
                    set(chain), float(group['radius_si']), edges,
                    group_index, selected,
                ))
            if mapped:
                for index, left in enumerate(chains):
                    for right in chains[index + 1:]:
                        shared = left[0] & right[0]
                        if not shared:
                            continue
                        return FeatureBuildError(
                            _shared_contour_message(
                                node.name, left, right, shared),
                            feature=node.name,
                            edge_ids=left[2] + right[2],
                            values=(left[1], right[1]),
                            sets=(left[2], right[2]),
                        )
        if params.get('tangent_chain') is False and points:
            selected = sides_of(rounding_edge_ids(params))
            if selected:
                chain = profile_cap_chain(points, selected) or selected
                extra = [side for side in chain if side not in selected]
                if extra:
                    return FeatureBuildError(
                        f"'{node.name}' keeps the chain off, and the "
                        f"contour is larger than the selection.",
                        feature=node.name,
                        seed=rounding_edge_ids(params)[:1] or None,
                        extra_edges=tuple(extra),
                    )
        return None

    def _chamfer_depth_si(self, node, default_size):
        """Setback on the vertical face, in metres.

        Same convention as ``Part.chamfer`` and ``Add(d1, d2, E, F)``:
        ``d1`` lies on the named face and ``d2`` on the other.
        ``flip`` and a named lateral face each swap once, so the depth
        check uses ``d1`` only after that swap. The reach test still
        uses the larger setback. An angle outside (0°, 90°) raises
        before the tangent is taken.
        """
        self._refuse_chamfer_angle(node)
        params = node.params or {}
        d1 = float(params.get('distance_si') or default_size or 0.0)
        if params.get('distance2_si') is not None:
            d2 = float(params['distance2_si'])
        elif params.get('angle_rad') is not None:
            d2 = d1 * math.tan(float(params['angle_rad']))
        else:
            d2 = d1
        lateral = node.name in getattr(self, '_named_face_is_lateral', ())
        if bool(lateral) != bool(params.get('flip')):
            return d1
        return d2

    def _chain_radii(self, part, params, sides):
        """Drawn sides, and each side's own set radius.

        Each set grows by its own ``profile_cap_chain``. A side listed
        in a set keeps that set's radius whichever set is written
        first. A side reached only by the chain takes the radius of
        the set that reached it.
        """
        from kenforma.geometry._propagation import _outline_points
        from kenforma.geometry.rounding_select import (
            edge_index_to_side, parse_edge_identifier, profile_cap_chain,
            rounding_face_id,
        )
        from kenforma.part.feature_names import (
            lookup_face_source, split_selector,
        )
        face_id = rounding_face_id(params)
        host = None
        if face_id:
            host_name, _rest = split_selector(face_id)
            host = lookup_face_source(part, host_name)
        points = _outline_points(host, part) if host is not None else None
        grow = params.get('tangent_chain') is not False and points
        sets = params.get('sets') or ()
        if not sets:
            drawn = set(sides)
            if grow:
                chain = profile_cap_chain(points, list(sides))
                if chain:
                    drawn = set(chain)
            return drawn, {}
        listed = {}
        grown = []
        for group in sets:
            selected = []
            radius = float(group.get('radius_si') or 0.0)
            for ident in group.get('edges') or ():
                parsed = parse_edge_identifier(ident)
                if parsed is None:
                    continue
                side = edge_index_to_side(part, parsed[0], parsed[1])
                if side is None:
                    continue
                selected.append(side)
                listed[side] = radius
            if grow and selected:
                chain = profile_cap_chain(points, selected) or selected
            else:
                chain = selected
            grown.append((set(chain), radius))
        radii = dict(listed)
        for chain, radius in grown:
            for side in chain:
                if side not in listed:
                    radii.setdefault(side, radius)
        return set(radii) or set(sides), radii

    def _side_radius(self, node, side, default):
        mapped = getattr(self, '_rounding_side_radii', {}).get(node.name)
        if mapped and side in mapped:
            return float(mapped[side])
        params = node.params or {}
        sets = params.get('sets')
        if not sets:
            return default
        from kenforma.geometry.rounding_select import (
            edge_index_to_side, parse_edge_identifier,
        )
        part = getattr(self, '_part_for_rounding', None)
        for group in sets:
            for ident in group.get('edges') or ():
                parsed = parse_edge_identifier(ident)
                if parsed is None or part is None:
                    continue
                if edge_index_to_side(part, parsed[0], parsed[1]) == side:
                    return float(group['radius_si'])
        return default

    def _chamfer_terms(self, node, named_expr, other_expr, default_size):
        from kenforma.export.step import FeatureBuildError

        self._refuse_chamfer_angle(node)
        params = node.params or {}
        d1 = float(params.get('distance_si') or default_size)
        if params.get('distance2_si') is not None:
            d2 = float(params['distance2_si'])
        elif params.get('angle_rad') is not None:
            d2 = d1 * math.tan(float(params['angle_rad']))
        else:
            d2 = d1
        if not (math.isfinite(d1) and d1 > 0.0
                and math.isfinite(d2) and d2 > 0.0):
            raise FeatureBuildError(
                f"'{node.name}': chamfer setbacks must be finite and "
                f"greater than 0."
            )
        lateral = node.name in getattr(self, '_named_face_is_lateral', ())
        # Each of flip and a named lateral face swaps once. Both swap twice.
        if bool(lateral) != bool(params.get('flip')):
            named_expr, other_expr = other_expr, named_expr
        return named_expr, other_expr, d1, d2

    def _roundings_by_host(self, part, active, sketch_map=None):
        """Pair each rounding node with the extrude it rounds.

        Returns ``{face_stem(host): (node, suffix, size_si, sides)}``.
        The key is the host's face stem (``Rib``, or ``Rib.occ_2``),
        the same string the emit loop looks up. Keying by
        ``host.name`` would round every Rib for ``Rib.top`` and none
        for ``Rib.occ_2.top``.
        ``sides`` is ``None`` for a whole-face rounding, or a frozenset
        of write-order profile-side indices for a named-edge rounding.

        A rounding this emitter cannot express on a readable host is a
        ``last_undrawn`` row (name, kind, reason code), and the sharp
        host is still drawn. When the host itself is unreadable and
        there is no rounding, nothing is emitted and the extrude
        notice is the only record. A rounding on that unreadable host
        raises ``FeatureBuildError`` (the bounding-box refusal; no
        ``sdf_box``). ``FeatureBuildError`` also stays for the cases
        OCC refuses: two radii on one contour, a side setback at least
        the extrude depth, a fillet at least the cylinder radius, an
        explicit ``tangent_chain=False`` whose chain is larger than
        the selection, and a chamfer angle outside (0°, 90°).
        """
        from kenforma.export.step import FeatureBuildError
        from kenforma.geometry.rounding_select import (
            rounding_face_id, selected_side_indices,
        )
        from kenforma.part.feature_names import (
            face_stem, lookup_face_source, split_selector,
        )

        by_host = {}
        self._part_for_rounding = part
        self._named_face_is_lateral = set()
        self._rounding_side_radii = {}
        order = [f for f in active if f.kind not in PROFILE_SKETCH_KINDS]
        for position, node in enumerate(order):
            if node.kind not in ('fillet', 'fillet_variable', 'chamfer'):
                continue
            if node.kind == 'chamfer':
                self._refuse_chamfer_angle(node)
            params   = node.params or {}
            if node.kind == 'fillet_variable':
                self._note_rounding_undrawn(
                    node, self._variable_fillet_omit_reason(node))
                continue
            if params.get('fillet_kind') or params.get('chamfer_kind'):
                self._note_rounding_undrawn(node, 'sw_parity')
                continue
            if node.kind == 'fillet' and params.get('radius_end_si') is not None:
                self._note_rounding_undrawn(
                    node, self._two_radius_omit_reason(node))
                continue
            size_si  = params.get('radius_si' if node.kind == 'fillet'
                                  else 'distance_si')
            face_id  = rounding_face_id(params)
            selector = face_id or params.get('selector') or '?'
            sides    = selected_side_indices(part, params)
            named_lateral = False
            host_name, suffix = split_selector(str(selector))
            if suffix not in self.ROUNDABLE_FACES:
                placed = self._place_lateral_edge(part, params)
                if placed is not None:
                    suffix, sides = placed
                    named_lateral = True
            if sides is not None and not sides and not named_lateral:
                self._note_rounding_undrawn(node, 'empty_sides')
                continue

            host = lookup_face_source(part, host_name)
            if not suffix or host is None or host.kind != 'extrude':
                self._note_rounding_undrawn(node, 'unplaced')
                continue
            if suffix not in self.ROUNDABLE_FACES:
                self._note_rounding_undrawn(node, 'lateral_face')
                continue
            host_key = face_stem(host)
            if host_key in by_host:
                self._note_rounding_undrawn(node, 'second_rounding')
                continue
            try:
                host_pos = order.index(host)
            except ValueError:
                host_pos = None
            if host_pos is None or host_pos > position:
                self._note_rounding_undrawn(node, 'host_after_rounding')
                continue
            size_for_reach = self._rounding_size_si(node, size_si)
            blocker = self._rounding_blocker(
                part, node, host, order[host_pos + 1:position], suffix,
                float(size_for_reach or 0.0), sketch_map)
            if blocker is not None:
                self._note_rounding_undrawn(node, 'seam')
                continue
            conflict = self._contour_conflict(part, node, params, suffix)
            if conflict is not None:
                raise conflict
            if named_lateral:
                self._named_face_is_lateral.add(node.name)
            if sides and params.get('tangent_chain') is not False:
                drawn, radii = self._chain_radii(part, params, sides)
                sides = drawn
                if radii:
                    self._rounding_side_radii[node.name] = radii
            by_host[host_key] = (
                node, suffix, float(size_for_reach or 0.0),
                None if sides is None else frozenset(sides),
            )
        return by_host

    # ── does an intervening feature reach the seam being rounded? ────────
    #
    # This rule used to be adjacency: a rounding had to IMMEDIATELY follow
    # its host. That contradicted Andrew's own "fillets are last" rule,
    # which build_order.py enforces from the other side -- and on the
    # bracket, where Boss1 is followed by Cut1 and HolePattern, no
    # position satisfied both and no example part could carry a fillet at
    # all (the kernel seat's #331).
    #
    # Adjacency was protecting against one real case: the viewport
    # applies a rounding to the host's own primitive and unions
    # everything else on afterwards, so it rounds first and cuts second
    # where the kernel cuts first and rounds second. Those two disagree
    # exactly where the cut meets the seam -- and nowhere else. So the
    # test is that, and not position. The extent and the clearance test
    # live in kenforma.geometry.rounding_reach; build_order.py calls the
    # same helpers for a feature written after the rounding.

    def _rounding_blocker(self, part, node, host, between, suffix, size_si,
                          sketch_map):
        """The first feature in ``between`` that reaches the rounded seam,
        as ``(name, why)``, or None if the rounding is safe where it is.

        Conservative by construction: a feature this cannot bound is
        treated as reaching the seam. Being wrong in that direction costs
        a refusal with a reason; being wrong the other way ships a
        viewport that disagrees with the STEP file it exports from the
        same tree, which is the thing this whole pre-pass exists to
        prevent.
        """
        from kenforma.geometry.rounding_reach import first_seam_blocker
        return first_seam_blocker(
            part, node, host, between, suffix, size_si, sketch_map)

    def _feature_extent(self, part, f, sketch_map):
        """``(xmin, ymin, xmax, ymax, zmin, zmax)`` in the part's frame,
        or None for a feature whose reach this cannot establish.

        Shared with the build-order checker. See
        ``kenforma.geometry.rounding_reach.feature_extent``.
        """
        from kenforma.geometry.rounding_reach import feature_extent
        return feature_extent(part, f, sketch_map)

    def _loft_xy_profile(self, sk):
        """``('circle', cx, cy, r)`` or ``('box', cx, cy, hw, hh)``, else None.

        The two seeds this compiler can redraw exactly (or, for the
        box, with an isosurface-correct interpolated ``sdf_box2d``).
        A polygon that is not an axis-aligned rectangle, an ellipse,
        or a sketch on XZ/YZ is left to the B-rep.
        """
        circles = list(getattr(sk, '_circles', {}).values())
        polylines = list(getattr(sk, '_polylines', {}).values())
        lines = _profile_lines(sk)   # construction is not a section (#3174)
        ellipses = list(getattr(sk, '_ellipses', {}).values())
        if ellipses or lines:
            return None
        if len(circles) == 1 and not polylines:
            circ = circles[0]
            return ('circle', float(circ.center.x), float(circ.center.y),
                    float(circ.radius))
        if len(polylines) != 1 or circles:
            return None
        rect = axis_aligned_rectangle(list(polylines[0].points_si))
        if rect is None:
            return None
        cx, cy, hw, hh = rect
        return ('box', float(cx), float(cy), float(hw), float(hh))

    def _loft_section_offset(self, part, sk, sketch_name):
        """Sketch-plane offset in SI metres, or 0 if the sketch is missing."""
        for sf in part.features:
            if sf.kind not in PROFILE_SKETCH_KINDS:
                continue
            if ((sf.params or {}).get('sketch') is sk
                    or sf.name == sketch_name):
                return float((sf.params or {}).get('plane_offset', 0.0))
        return 0.0

    @staticmethod
    def _two_sided_plane_and_depth(params, plane_z, sign, depth):
        """Rewrite a two-sided ``depth_1`` / ``depth_2`` as one throw.

        The solid runs ``[plane − sign·depth_2, plane + sign·depth_1]``.
        Returning the shifted plane and the summed length lets every
        existing ``cz = plane + sign·depth/2`` site stay correct.
        """
        from kenforma.geometry._propagation import two_sided_depths_si
        pair = two_sided_depths_si(params)
        if pair is None:
            return float(plane_z), float(depth or 0.0)
        d1, d2 = pair
        return float(plane_z) - float(sign) * d2, d1 + d2

    @staticmethod
    def _two_sided_w_span(params, sign, depth):
        """Local-W ends of an extrude from the sketch plane at W=0."""
        from kenforma.geometry._propagation import two_sided_depths_si
        pair = two_sided_depths_si(params)
        if pair is None:
            return 0.0, float(sign) * float(depth or 0.0)
        d1, d2 = pair
        return -float(sign) * d2, float(sign) * d1

    def _emit_countersink_cone(
        self, feature, circ, depth, plane_offset, sign, cut_plane,
        symmetric, ops, nv, current_var,
    ):
        """``sdf_frustum`` for a Hole Wizard countersink, or None.

        The kernel still registers ``cut_extrude`` of the large-end
        circle (no new boolean). Cone angle / inner diameter on
        ``feature.params`` are what make the viewport a real 82°/90°
        cone; STEP ``MakeCone`` reads the same stamps.
        """
        if symmetric or current_var == 'NONE':
            return None
        if feature.params.get('hole_role') != 'countersink':
            return None
        r_large = float(circ.radius)
        bore_si = feature.params.get('hole_diameter_si')
        if bore_si is None:
            return None
        r_small = float(bore_si) * 0.5
        angle = feature.params.get('hole_countersink_angle_deg')
        if angle is None:
            return None
        cone_depth = feature.params.get('hole_countersink_depth_si', depth)
        placed = countersink_frustum_placement(
            plane_offset=plane_offset,
            depth=float(cone_depth),
            sign=sign,
            r_large=r_large,
            r_small=r_small,
            angle_deg=float(angle),
        )
        if placed is None:
            return None
        z_off, r1, r2, h = placed
        cx = float(circ.center.x)
        cy = float(circ.center.y)
        if cut_plane == 'XZ':
            # Sketch (x, y) → world (X, Z); cut travels along Y.
            expr = (
                f"sdf_frustum("
                f"vec3(p.x - {cx:.6f}, p.z - {cy:.6f}, p.y - {z_off:.6f}), "
                f"{r1:.6f}, {r2:.6f}, {h:.6f})"
            )
        elif cut_plane == 'YZ':
            # Sketch (x, y) → world (Y, Z); cut travels along X.
            expr = (
                f"sdf_frustum("
                f"vec3(p.y - {cx:.6f}, p.z - {cy:.6f}, p.x - {z_off:.6f}), "
                f"{r1:.6f}, {r2:.6f}, {h:.6f})"
            )
        else:
            expr = (
                f"sdf_frustum("
                f"p - vec3({cx:.6f}, {cy:.6f}, {z_off:.6f}), "
                f"{r1:.6f}, {r2:.6f}, {h:.6f})"
            )
        if self._paint_box_for(feature) is not None:
            return self._emit_guarded_subtract(
                ops, nv, current_var, expr, feature)
        v = nv()
        ops.append(f"    float {v} = {expr};")
        merged = nv()
        ops.append(f"    float {merged} = sdf_subtract({current_var}, {v});")
        return merged

    def _emit_sweep_spine(self, node, part, sketch_map, ops, nv, current_var):
        """Union a circular-profile pipe the STEP solid also has.

        Seeds, on XY / XZ / YZ:

        * one circular-arc spine, sweep ≤ 180° — ``sdf_torus``
          clipped to the two half-planes of the arc;
        * a line, an open line chain, or a polyline — one
          oriented ``sdf_frustum`` per segment, radius
          interpolated by path length (#1491);
        * an open mix of lines and arcs — those same frustum
          segments unioned with a clipped torus per elbow
          (the rectangular expansion-loop path).

        Anything else is left out of the shader — a straight +Z
        frustum would be a lie.
        """
        seed = self._sweep_torus_seed(node, part, sketch_map)
        if seed is not None:
            return self._emit_sweep_torus_field(
                seed, node, ops, nv, current_var)
        pipe = self._sweep_pipe_seed(node, part, sketch_map)
        if pipe is not None:
            return self._emit_sweep_pipe_field(
                pipe, node, ops, nv, current_var)
        mixed = self._sweep_mixed_seed(node, part, sketch_map)
        if mixed is None:
            why = self._sweep_spine_undrawn_reason(node, part, sketch_map)
            if why:
                self.last_undrawn.append((node.name, 'sweep', why))
            return current_var
        return self._emit_sweep_mixed_field(
            mixed, node, ops, nv, current_var)

    def _sweep_spine_undrawn_reason(self, node, part, sketch_map):
        """Explain why a sweep spine could not be drawn in the viewport (#4672)."""
        spine_name = (node.params or {}).get('spine')
        sk = self._resolve_sketch(spine_name, sketch_map)
        if sk is None:
            return None
        lines, arcs, polylines = _spine_path_entities(sk)
        if arcs:
            return None
        if polylines and lines:
            return 'a polyline cannot be mixed with separate lines on a sweep spine'
        if lines:
            _pts, why = open_line_chain(sk)
            return why
        return None

    def _emit_sweep_torus_field(self, seed, node, ops, nv, current_var):
        v = self._emit_torus_sector_var(seed, ops, nv)
        return self._combine_sweep_field(node, ops, nv, current_var, v)

    @staticmethod
    def _emit_torus_sector_var(seed, ops, nv):
        """Emit a clipped ``sdf_torus`` into a new GLSL temp."""
        cx, cy, cz, R, r, perm, nx0, ny0, nx1, ny1 = seed
        v = nv()
        # sdf_torus is a tube about Y; permute world → that frame.
        if perm == 'Y':
            p_expr = f"p - vec3({cx:.6f}, {cy:.6f}, {cz:.6f})"
            a_expr = f"(p - vec3({cx:.6f}, {cy:.6f}, {cz:.6f})).xz"
        elif perm == 'Z':
            p_expr = (
                f"vec3(p.x - {cx:.6f}, p.z - {cz:.6f}, p.y - {cy:.6f})"
            )
            a_expr = f"(p - vec3({cx:.6f}, {cy:.6f}, {cz:.6f})).xy"
        else:
            p_expr = (
                f"vec3(p.y - {cy:.6f}, p.x - {cx:.6f}, p.z - {cz:.6f})"
            )
            a_expr = f"(p - vec3({cx:.6f}, {cy:.6f}, {cz:.6f})).yz"
        ops.append(
            f"    float {v} = sdf_torus({p_expr}, {R:.6f}, {r:.6f});"
        )
        ops.append(
            f"    {v} = max({v}, {nx0:.6f} * {a_expr}.x "
            f"+ {ny0:.6f} * {a_expr}.y);"
        )
        ops.append(
            f"    {v} = max({v}, {nx1:.6f} * {a_expr}.x "
            f"+ {ny1:.6f} * {a_expr}.y);"
        )
        return v

    def _emit_sweep_pipe_field(self, pipe, node, ops, nv, current_var):
        """Union oriented frustums along a line / polyline spine."""
        stations, radii = pipe
        segs = []
        for a, b, r1, r2 in zip(
                stations, stations[1:], radii, radii[1:]):
            expr = self._oriented_frustum_glsl(a, b, r1, r2)
            if expr is None:
                continue
            segs.append(expr)
        if not segs:
            return current_var
        v = nv()
        ops.append(f"    float {v} = {segs[0]};")
        for expr in segs[1:]:
            nxt = nv()
            ops.append(f"    float {nxt} = {expr};")
            merged = nv()
            ops.append(f"    float {merged} = sdf_union({v}, {nxt});")
            v = merged
        return self._combine_sweep_field(node, ops, nv, current_var, v)

    def _emit_sweep_mixed_field(self, mixed, node, ops, nv, current_var):
        """Union line frustums with clipped torus elbows."""
        segments, seeds = mixed
        pieces = []
        for a, b, r1, r2 in segments:
            expr = self._oriented_frustum_glsl(a, b, r1, r2)
            if expr is None:
                continue
            v = nv()
            ops.append(f"    float {v} = {expr};")
            pieces.append(v)
        for seed in seeds:
            pieces.append(self._emit_torus_sector_var(seed, ops, nv))
        if not pieces:
            return current_var
        v = pieces[0]
        for other in pieces[1:]:
            merged = nv()
            ops.append(f"    float {merged} = sdf_union({v}, {other});")
            v = merged
        return self._combine_sweep_field(node, ops, nv, current_var, v)

    @staticmethod
    def _combine_sweep_field(node, ops, nv, current_var, v):
        hollow = bool((node.params or {}).get('hollow', False))
        if hollow:
            if current_var == 'NONE':
                return current_var
            sv = nv()
            ops.append(f"    float {sv} = sdf_subtract({current_var}, {v});")
            return sv
        if current_var == 'NONE':
            return v
        uv = nv()
        ops.append(f"    float {uv} = sdf_union({current_var}, {v});")
        return uv

    @staticmethod
    def _oriented_frustum_glsl(a, b, r1, r2):
        """``sdf_frustum`` of a circular section along ``a→b``, or None."""
        frame = _segment_orthonormal(a, b)
        if frame is None:
            return None
        x_axis, y_axis, z_axis, h = frame
        ax, ay, az = a
        xx, xy, xz = x_axis
        yx, yy, yz = y_axis
        zx, zy, zz = z_axis
        origin = f'vec3({ax:.6f}, {ay:.6f}, {az:.6f})'
        return (
            f"sdf_frustum(vec3("
            f"dot(p - {origin}, vec3({xx:.6f}, {xy:.6f}, {xz:.6f})), "
            f"dot(p - {origin}, vec3({yx:.6f}, {yy:.6f}, {yz:.6f})), "
            f"dot(p - {origin}, vec3({zx:.6f}, {zy:.6f}, {zz:.6f}))), "
            f"{r1:.6f}, {r2:.6f}, {h:.6f})"
        )

    def _sweep_torus_seed(self, node, part, sketch_map):
        """``(cx, cy, cz, R, r, perm, nx0, ny0, nx1, ny1)`` or None.

        ``perm`` is the torus axis (``'X'`` / ``'Y'`` / ``'Z'``).
        The two 2-D normals clip the major circle to the arc wedge
        (sweep ≤ π).
        """
        params = node.params or {}
        r = params.get('r_start')
        r_end = params.get('r_end', r)
        if r is None or r_end is None:
            return None
        if abs(float(r) - float(r_end)) > 1e-9:
            return None
        r = float(r)
        if r <= 0.0:
            return None
        spine_name = params.get('spine')
        sk = self._resolve_sketch(spine_name, sketch_map)
        if sk is None:
            return None
        lines, arcs, polylines = _spine_path_entities(sk)
        circles, ellipses = _spine_closed_entities(sk)
        if len(arcs) != 1:
            return None
        if lines or polylines or circles or ellipses:
            return None
        plane = self._sketch_plane_of(part, sk)
        off = self._loft_section_offset(part, sk, spine_name)
        return self._arc_to_torus_seed(arcs[0], r, plane, off)

    def _sweep_mixed_seed(self, node, part, sketch_map):
        """``(line_segments, torus_seeds)`` for a line+arc spine, or None.

        Each line is an oriented frustum; each arc is the same
        clipped torus the single-arc seed already emits. A
        polyline mixed in, a missing circle, or a taper whose
        elbows cannot stay a torus is left out.
        """
        params = node.params or {}
        r_start = params.get('r_start')
        r_end = params.get('r_end', r_start)
        if r_start is None or r_end is None:
            return None
        r_start, r_end = float(r_start), float(r_end)
        if r_start <= 0.0 or r_end <= 0.0:
            return None
        if abs(r_start - r_end) > 1e-9:
            return None
        spine_name = params.get('spine')
        sk = self._resolve_sketch(spine_name, sketch_map)
        if sk is None:
            return None
        lines, arcs, polylines = _spine_path_entities(sk)
        circles, ellipses = _spine_closed_entities(sk)
        if polylines or circles or ellipses:
            return None
        if not lines or not arcs:
            return None
        plane = self._sketch_plane_of(part, sk)
        if plane not in ('XY', 'XZ', 'YZ'):
            return None
        off = self._loft_section_offset(part, sk, spine_name)
        seeds = []
        for arc in arcs:
            seed = self._arc_to_torus_seed(arc, r_start, plane, off)
            if seed is None:
                return None
            seeds.append(seed)
        segments = []
        for ln in lines:
            a = _spine_xy_to_world(
                plane, off, float(ln.start.x), float(ln.start.y))
            b = _spine_xy_to_world(
                plane, off, float(ln.end.x), float(ln.end.y))
            segments.append((a, b, r_start, r_end))
        if not segments:
            return None
        return segments, seeds

    @staticmethod
    def _arc_to_torus_seed(arc, r, plane, off):
        """Clipped-torus seed for one circular-arc elbow, or None."""
        sweep = float(arc.sweep_angle)
        if abs(sweep) < 1e-9 or abs(sweep) > math.pi + 1e-9:
            return None
        R = float(arc.radius)
        if R <= r:
            return None
        ax = float(arc.center.x)
        ay = float(arc.center.y)
        if plane == 'XZ':
            cx, cy, cz = ax, off, ay
            perm = 'Y'
        elif plane == 'YZ':
            cx, cy, cz = off, ax, ay
            perm = 'X'
        else:
            cx, cy, cz = ax, ay, off
            perm = 'Z'
        start = float(arc.start_angle)
        end = start + sweep
        sign = 1.0 if sweep > 0.0 else -1.0
        nx0 = math.sin(start) * sign
        ny0 = -math.cos(start) * sign
        nx1 = -math.sin(end) * sign
        ny1 = math.cos(end) * sign
        return (cx, cy, cz, R, r, perm, nx0, ny0, nx1, ny1)

    def _sweep_pipe_seed(self, node, part, sketch_map):
        """``(stations_xyz, radii)`` for a line / polyline spine, or None.

        Stations are world-space SI metres on XY / XZ / YZ. Radii are
        one per station, linearly interpolated by path length from
        ``r_start`` to ``r_end`` — the same interpolation the STEP
        pipe laterals use. A closed loop or a mixed sketch is left
        out rather than drawing a +Z frustum that is not the solid.
        """
        params = node.params or {}
        r_start = params.get('r_start')
        r_end = params.get('r_end', r_start)
        if r_start is None or r_end is None:
            return None
        r_start, r_end = float(r_start), float(r_end)
        if r_start <= 0.0 or r_end <= 0.0:
            return None
        spine_name = params.get('spine')
        sk = self._resolve_sketch(spine_name, sketch_map)
        if sk is None:
            return None
        plane = self._sketch_plane_of(part, sk)
        if plane not in ('XY', 'XZ', 'YZ'):
            return None
        pts2 = self._sweep_spine_stations_2d(sk)
        if pts2 is None or len(pts2) < 2:
            return None
        off = self._loft_section_offset(part, sk, spine_name)
        stations = [
            _spine_xy_to_world(plane, off, float(x), float(y))
            for x, y in pts2
        ]
        radii = _radii_along_path(stations, r_start, r_end)
        if radii is None:
            return None
        return stations, radii

    @staticmethod
    def _sweep_spine_stations_2d(sk):
        """Open 2-D stations of a line, line-chain, or polyline spine.

        A mixed sketch (lines and a polyline, or an arc) is None —
        that is not one path this emitter can name. A closed line
        loop is a section, not a spine.
        """
        lines, arcs, polylines = _spine_path_entities(sk)
        circles, ellipses = _spine_closed_entities(sk)
        if arcs or circles or ellipses:
            return None
        if polylines and lines:
            return None
        if polylines:
            if len(polylines) != 1:
                return None
            pts = [tuple(p) for p in polylines[0].points_si]
            return _collapse_open_stations(pts)
        if lines:
            pts, _why = open_line_chain(sk)
            return pts
        return None

    def _loft_is_analytic(self, node, part, sketch_map) -> bool:
        """The two-section XY circle / rectangle seed kept as written."""
        if (node.params or {}).get('guides'):
            return False
        names = list((node.params or {}).get('sketches') or [])
        if len(names) != 2:
            return False
        profiles = []
        offsets = []
        for name in names:
            sk = self._resolve_sketch(name, sketch_map)
            if sk is None or self._sketch_plane_of(part, sk) != 'XY':
                return False
            profile = self._loft_xy_profile(sk)
            if profile is None:
                return False
            profiles.append(profile)
            offsets.append(self._loft_section_offset(part, sk, name))
        if profiles[0][0] != profiles[1][0]:
            return False
        return abs(offsets[1] - offsets[0]) >= 1e-12

    def _bind_seed_expr(self, preamble, name, expr, *, cut=False,
                        wide=False, prefix='seed'):
        from kenforma.ui.gl.loft_sdf import glsl_name
        fn = glsl_name(name, prefix)
        preamble.append(
            f'float {fn}(vec3 p) {{\n    return {expr};\n}}')
        self._seed_fn[name] = fn
        self._seed_points.setdefault(name, [])
        self._seed_kappa.setdefault(name, 0.0)
        self._seed_wide[name] = wide
        self._seed_box.setdefault(name, None)
        if cut:
            self._seed_cut.add(name)
        return fn

    def _bind_seed_body(self, preamble, name, lines, ret, *, cut=False,
                        wide=False, prefix='sdf_loft'):
        from kenforma.ui.gl.loft_sdf import glsl_name
        fn = glsl_name(name, prefix)
        body = '\n'.join(lines)
        preamble.append(
            f'float {fn}(vec3 p) {{\n{body}\n    return {ret};\n}}')
        self._seed_fn[name] = fn
        self._seed_points.setdefault(name, [])
        self._seed_kappa.setdefault(name, 0.0)
        self._seed_wide[name] = wide
        self._seed_box.setdefault(name, None)
        if cut:
            self._seed_cut.add(name)
        return fn

    def _remember_analytic_loft(self, node, sections):
        pts = []
        for z, profile in sections:
            if profile[0] == 'circle':
                _k, cx, cy, r = profile
                for t in range(8):
                    ang = t * math.pi / 4.0
                    pts.append((
                        cx + r * math.cos(ang),
                        cy + r * math.sin(ang), z))
            else:
                _k, cx, cy, hw, hh = profile
                for dx in (-hw, hw):
                    for dy in (-hh, hh):
                        pts.append((cx + dx, cy + dy, z))
        self._seed_points[node.name] = pts
        self._seed_kappa[node.name] = 0.0
        self._seed_wide[node.name] = False
        if pts:
            xs, ys, zs = zip(*pts)
            margin = 5e-5
            self._seed_box[node.name] = (
                (min(xs) - margin, min(ys) - margin, min(zs) - margin),
                (max(xs) + margin, max(ys) + margin, max(zs) + margin),
            )

    def _emit_loft(self, node, part, sketch_map, ops, preamble, nv, current_var):
        """Union a loft, or subtract it when ``hollow`` (cut_loft).

        XY circle and rectangle pairs stay analytic.
        """
        if not self._loft_is_analytic(node, part, sketch_map):
            from kenforma.ui.gl.loft_sdf import emit_loft
            return emit_loft(
                self, node, part, ops, preamble, nv, current_var)
        return self._emit_loft_analytic(
            node, part, sketch_map, ops, preamble, nv, current_var)

    def _emit_loft_analytic(self, node, part, sketch_map, ops, preamble, nv,
                            current_var):
        """Union a two-section XY loft the STEP solid also has.

        Vertical slice: two coaxial circles (``sdf_frustum``), two
        offset / eccentric circles (interpolated centre + radius),
        or two axis-aligned rectangles (interpolated ``sdf_box2d``)
        on parallel XY planes, including an ``offset_plane``.
        Anything else is left out of the shader — the B-rep still
        builds it; the viewport just will not draw that seed until
        this emitter grows the matching primitive. A coaxial
        frustum is never emitted for offset centres: that field
        would be the concentric reducer, not the solid
        ThruSections builds.
        """
        names = list((node.params or {}).get('sketches') or [])
        if loft_sdf_phrase(part, node) is not None:
            return current_var
        if (node.params or {}).get('guides'):
            # Guided ThruSections is not the unguided frustum / box.
            return current_var
        if len(names) != 2:
            return current_var

        sections = []
        for name in names:
            sk = self._resolve_sketch(name, sketch_map)
            if sk is None or self._sketch_plane_of(part, sk) != 'XY':
                return current_var
            profile = self._loft_xy_profile(sk)
            if profile is None:
                return current_var
            z = self._loft_section_offset(part, sk, name)
            sections.append((z, profile))

        (z0, p0), (z1, p1) = sections
        if p0[0] != p1[0]:
            return current_var
        if abs(z1 - z0) < 1e-12:
            return current_var
        if z1 < z0:
            (z0, p0), (z1, p1) = (z1, p1), (z0, p0)

        self._remember_analytic_loft(node, [(z0, p0), (z1, p1)])
        v = nv()
        h = z1 - z0
        mid = 0.5 * (z0 + z1)
        half = 0.5 * h
        if p0[0] == 'circle':
            _kind0, cx0, cy0, r0 = p0
            _kind1, cx1, cy1, r1 = p1
            if abs(cx0 - cx1) <= 1e-9 and abs(cy0 - cy1) <= 1e-9:
                ops.append(
                    f"    float {v} = sdf_frustum("
                    f"p - vec3({cx0:.6f}, {cy0:.6f}, {z0:.6f}), "
                    f"{r0:.6f}, {r1:.6f}, {h:.6f});"
                )
                self._bind_seed_expr(
                    preamble, node.name,
                    f"sdf_frustum(p - vec3({cx0:.6f}, {cy0:.6f}, {z0:.6f}), "
                    f"{r0:.6f}, {r1:.6f}, {h:.6f})",
                    cut=bool((node.params or {}).get('hollow')),
                    prefix='sdf_loft')
            else:
                # Ruled ThruSections of two parallel circles is the
                # linear blend of centre and radius. sdf_frustum
                # about one axis is the concentric reducer. The
                # extrusion formula is not 1-Lipschitz while the
                # centre/radius move; divide by the bound so the
                # zero set stays and brick_grid occupancy stays
                # sound. |Δc|/h + |Δr|/h is the extra |∂d/∂z|.
                dc = math.hypot(cx1 - cx0, cy1 - cy0)
                lip = 1.0 + (dc + abs(r1 - r0)) / h
                ops.append(
                    f"    float {v}_t = clamp((p.z - {z0:.6f}) / {h:.6f}, "
                    f"0.0, 1.0);"
                )
                ops.append(
                    f"    float {v}_cx = mix({cx0:.6f}, {cx1:.6f}, {v}_t);"
                )
                ops.append(
                    f"    float {v}_cy = mix({cy0:.6f}, {cy1:.6f}, {v}_t);"
                )
                ops.append(
                    f"    float {v}_r = mix({r0:.6f}, {r1:.6f}, {v}_t);"
                )
                ops.append(
                    f"    float {v}_d2 = length(p.xy - vec2({v}_cx, {v}_cy)) "
                    f"- {v}_r;"
                )
                ops.append(
                    f"    float {v}_dz = abs(p.z - {mid:.6f}) - {half:.6f};"
                )
                ops.append(
                    f"    float {v} = (length(max(vec2({v}_d2, {v}_dz), 0.0))"
                    f" + min(max({v}_d2, {v}_dz), 0.0)) / {lip:.6f};"
                )
                self._bind_seed_body(preamble, node.name, [
                    f"    float t = clamp((p.z - {z0:.6f}) / {h:.6f}, 0.0, 1.0);",
                    f"    float cx = mix({cx0:.6f}, {cx1:.6f}, t);",
                    f"    float cy = mix({cy0:.6f}, {cy1:.6f}, t);",
                    f"    float r = mix({r0:.6f}, {r1:.6f}, t);",
                    "    float d2 = length(p.xy - vec2(cx, cy)) - r;",
                    f"    float dz = abs(p.z - {mid:.6f}) - {half:.6f};",
                    f"    float out = (length(max(vec2(d2, dz), 0.0))"
                    f" + min(max(d2, dz), 0.0)) / {lip:.6f};",
                ], 'out',
                   cut=bool((node.params or {}).get('hollow')),
                   prefix='sdf_loft')
        else:
            _kind0, cx0, cy0, hw0, hh0 = p0
            _kind1, cx1, cy1, hw1, hh1 = p1
            ops.append(
                f"    float {v}_t = clamp((p.z - {z0:.6f}) / {h:.6f}, "
                f"0.0, 1.0);"
            )
            ops.append(
                f"    float {v}_hx = mix({hw0:.6f}, {hw1:.6f}, {v}_t);"
            )
            ops.append(
                f"    float {v}_hy = mix({hh0:.6f}, {hh1:.6f}, {v}_t);"
            )
            ops.append(
                f"    float {v}_cx = mix({cx0:.6f}, {cx1:.6f}, {v}_t);"
            )
            ops.append(
                f"    float {v}_cy = mix({cy0:.6f}, {cy1:.6f}, {v}_t);"
            )
            ops.append(
                f"    float {v}_d2 = sdf_box2d("
                f"p.xy - vec2({v}_cx, {v}_cy), vec2({v}_hx, {v}_hy));"
            )
            ops.append(
                f"    float {v}_dz = abs(p.z - {mid:.6f}) - {half:.6f};"
            )
            ops.append(
                f"    float {v} = length(max(vec2({v}_d2, {v}_dz), 0.0))"
                f" + min(max({v}_d2, {v}_dz), 0.0);"
            )
            self._bind_seed_body(preamble, node.name, [
                f"    float t = clamp((p.z - {z0:.6f}) / {h:.6f}, 0.0, 1.0);",
                f"    float hx = mix({hw0:.6f}, {hw1:.6f}, t);",
                f"    float hy = mix({hh0:.6f}, {hh1:.6f}, t);",
                f"    float cx = mix({cx0:.6f}, {cx1:.6f}, t);",
                f"    float cy = mix({cy0:.6f}, {cy1:.6f}, t);",
                "    float d2 = sdf_box2d(p.xy - vec2(cx, cy), vec2(hx, hy));",
                f"    float dz = abs(p.z - {mid:.6f}) - {half:.6f};",
                "    float out = length(max(vec2(d2, dz), 0.0))"
                " + min(max(d2, dz), 0.0);",
            ], 'out',
               cut=bool((node.params or {}).get('hollow')),
               prefix='sdf_loft')

        self._seed_var[node.name] = v
        hollow = bool((node.params or {}).get('hollow'))
        if hollow:
            if current_var == 'NONE':
                # A refused cut (no body) must not draw the tool as a solid.
                self._append_undrawn(
                    node.name, 'loft', 'cut_loft needs a solid to cut')
                return current_var
            uv = nv()
            ops.append(f"    float {uv} = sdf_subtract({current_var}, {v});")
            return uv
        if current_var == 'NONE':
            return v
        uv = nv()
        ops.append(f"    float {uv} = sdf_union({current_var}, {v});")
        return uv

    def _emit_boolean(self, node, feature_sdf, ops, preamble, nv, current_var):
        """Replace the running field with Fuse / Cut / Common of seeds.

        Sequential extrudes already ``sdf_union`` into ``current_var``.
        A public boolean names those seeds, so difference is
        ``sdf_subtract(A, B)``, not ``sdf_subtract(A ∪ B, B)``.
        Operands this compiler never emitted are left alone — a
        documented slice, same as a loft this shader cannot redraw.
        """
        from kenforma.geometry._propagation import boolean_operand_names

        names = boolean_operand_names(node)
        vars_ = [feature_sdf.get(name) for name in names]
        if not names or any(var is None for var in vars_):
            return current_var

        if node.kind == 'union':
            result = vars_[0]
            for other in vars_[1:]:
                merged = nv()
                ops.append(f"    float {merged} = sdf_union({result}, {other});")
                result = merged
        elif node.kind == 'difference':
            result = vars_[0]
            for other in vars_[1:]:
                merged = nv()
                ops.append(
                    f"    float {merged} = sdf_subtract({result}, {other});")
                result = merged
        else:
            result = nv()
            ops.append(
                f"    float {result} = sdf_intersect({vars_[0]}, {vars_[1]});"
            )
        feature_sdf[node.name] = result
        if names and all(n in self._seed_fn for n in names):
            op = {
                'union': 'sdf_union',
                'difference': 'sdf_subtract',
                'intersection': 'sdf_intersect',
            }[node.kind]
            expr = f'{self._seed_fn[names[0]]}(p)'
            for other in names[1:]:
                expr = f'{op}({expr}, {self._seed_fn[other]}(p))'
            self._bind_seed_expr(
                preamble, node.name, expr, prefix='seed', wide=False)
            pts = []
            kappa = 0.0
            for n in names:
                pts.extend(self._seed_points.get(n) or [])
                kappa = max(kappa, float(self._seed_kappa.get(n) or 0.0))
            self._seed_points[node.name] = pts
            self._seed_kappa[node.name] = kappa
        return result

    def record_viewport_omit(
            self, feature_name, kind='shell',
            reason='the viewport draws a closed uniform wall; STEP is exact',
    ) -> None:
        """Name a feature the viewport cannot express (U4 G5).

        Appends the feature name to ``_viewport_omissions`` (internal;
        not public API — ``compile_part_field`` copies the tuple onto
        ``field._viewport_omissions``) and records the same event on
        ``last_undrawn`` (U3's channel).
        """
        if not feature_name:
            return
        omissions = getattr(self, '_viewport_omissions', None)
        if omissions is None:
            self._viewport_omissions = []
            omissions = self._viewport_omissions
        name = str(feature_name)
        if name not in omissions:
            omissions.append(name)
        self._append_undrawn(name, kind, reason)

    def _record_convex_radius(self, face, radius) -> None:
        """Keep a convex radius across a G2 seed clear (spec N1)."""
        try:
            radius = float(radius)
        except (TypeError, ValueError):
            return
        if radius < 0.0:
            return
        records = getattr(self, '_shell_convex_radii', None)
        if records is None:
            self._shell_convex_radii = []
            records = self._shell_convex_radii
        records.append({'face': str(face or 'unnamed'), 'radius': radius})

    def _fillet_convex_face_name(self, node, part) -> str:
        """The fillet face the curvature sentence should name."""
        from kenforma.geometry._propagation import shell_curvature_face_label

        return shell_curvature_face_label(node=node)

    def _two_named_faces_convex(self, part, face_a, face_b):
        """True when two planar faces meet on the convex side of the solid."""
        from kenforma.geometry.face_frame import named_face_frame

        try:
            frame_a = named_face_frame(part, face_a)
            frame_b = named_face_frame(part, face_b)
        except Exception:
            return None
        if frame_a is None or frame_b is None:
            return None
        if not getattr(frame_a, 'is_plane', False) or not getattr(
                frame_b, 'is_plane', False):
            return None
        n1, p1 = frame_a.normal, frame_a.point
        n2, p2 = frame_b.normal, frame_b.point
        if n1 is None or n2 is None or p1 is None or p2 is None:
            return None
        eps = 1e-6
        inside_a = (
            p1[0] - n1[0] * eps, p1[1] - n1[1] * eps, p1[2] - n1[2] * eps)
        side = (
            n2[0] * (inside_a[0] - p2[0])
            + n2[1] * (inside_a[1] - p2[1])
            + n2[2] * (inside_a[2] - p2[2]))
        return side < 0.0

    def _fillet_edges_are_convex(self, node, part):
        """True / False when every stored edge is known; else ``None``."""
        from kenforma.geometry.rounding_select import (
            predicted_fillet_edge_faces, rounding_edge_ids, rounding_face_id,
        )

        if part is None:
            return None
        params = node.params or {}
        edges = rounding_edge_ids(params)
        if edges:
            for edge in edges:
                pair = predicted_fillet_edge_faces(part, edge)
                if pair is None:
                    return None
                flag = self._two_named_faces_convex(part, pair[0], pair[1])
                if flag is None:
                    return None
                if not flag:
                    return False
            return True
        face_id = rounding_face_id(params) or params.get('selector')
        if isinstance(face_id, str) and '.' in face_id:
            suffix = face_id.rsplit('.', 1)[-1]
            if suffix in ('top', 'bottom'):
                return True
        return None

    def _record_fillet_convex_radius(self, node, part) -> None:
        """Record a convex fillet. Unknown or concave edges record nothing."""
        from kenforma.geometry.rounding_select import rounding_face_id
        from kenforma.part.feature_names import lookup_face_source

        try:
            radius = float((node.params or {}).get('radius_si') or 0.0)
        except (TypeError, ValueError):
            return
        if radius <= 0.0:
            return
        params = node.params or {}
        if params.get('radius_end_si') is not None:
            return
        if part is not None:
            features = list(getattr(part, '_features', None) or ())
            node_i = next(
                (i for i, feat in enumerate(features) if feat is node), None)
            if node_i is None:
                node_i = next(
                    (i for i, feat in enumerate(features)
                     if getattr(feat, 'name', None) == getattr(
                         node, 'name', None)),
                    None,
                )
            if node_i is not None and any(
                    getattr(feat, 'kind', None) == 'shell'
                    for feat in features[:node_i]):
                return
        selector = rounding_face_id(params) or params.get('selector')
        if isinstance(selector, str) and '.' in selector and part is not None:
            source = lookup_face_source(part, selector.rpartition('.')[0])
            if source is not None and getattr(source, 'kind', None) in (
                    'cut_extrude', 'hole'):
                return
        if self._fillet_edges_are_convex(node, part) is not True:
            return
        self._record_convex_radius(
            self._fillet_convex_face_name(node, part), radius)

    def _refuse_shell_curvature(self, node) -> None:
        """G4: raise on the tightest recorded convex radius that fails.

        Opening faces are skipped, matching OCC's
        ``same_occ_face(face, opened)`` filter. Equal radii tie-break
        on the lex-smallest face label.
        """
        from kenforma.export.step import FeatureBuildError
        from kenforma.geometry._propagation import (
            _SHELL_CURVATURE_TOL_SI, format_shell_curvature_error,
        )
        from kenforma.geometry.rounding_select import (
            shell_face_thickness, shell_opening_ids,
        )

        params = node.params or {}
        try:
            default = float(params.get('thickness_si') or 0.0)
        except (TypeError, ValueError):
            return
        if default <= 0.0:
            return
        overrides = shell_face_thickness(params)
        openings = set(shell_opening_ids(params))
        best = None
        for rec in getattr(self, '_shell_convex_radii', ()) or ():
            ident = rec.get('face') or 'unnamed'
            if ident in openings:
                continue
            try:
                radius = float(rec.get('radius'))
            except (TypeError, ValueError):
                continue
            thickness = (
                float(overrides[ident]) if ident in overrides else default)
            if radius > thickness + _SHELL_CURVATURE_TOL_SI:
                continue
            if (best is None or radius < best[0]
                    or (radius == best[0] and ident < best[1])):
                best = (radius, ident, thickness)
        if best is None:
            return
        radius, ident, thickness = best
        raise FeatureBuildError(
            format_shell_curvature_error(
                node.name, thickness, radius, ident)
        )

    def _draft_is_outward(self, seed) -> bool:
        """True when a recorded draft expands past the seed AABB (GPU N1).

        Inward: the tilted plane cuts the seed, so some AABB corner
        has positive plane SDF. Outward: every AABB corner is on or
        inside the plane (the taper left the box). Far-side corners
        are inside for both signs and are not the signal. Any one
        outward plane makes the whole shell take the closed onion
        (mixed inward/outward drafts).
        """
        draft = getattr(self, '_last_draft_planes', None) or []
        if not draft or seed is None or seed.get('kind') != 'box':
            return False
        cx, cy, cz = seed['center']
        hx, hy, hz = seed['half']
        corners = [
            (cx + sx * hx, cy + sy * hy, cz + sz * hz)
            for sx in (-1.0, 1.0)
            for sy in (-1.0, 1.0)
            for sz in (-1.0, 1.0)
        ]
        for normal, offset, _ident in draft:
            nx, ny, nz = (float(c) for c in normal)
            sdfs = [
                nx * px + ny * py + nz * pz - float(offset)
                for px, py, pz in corners
            ]
            if max(sdfs) <= 1e-9 and min(sdfs) < -1e-9:
                return True
        return False

    def _emit_shell(self, node, ops, nv, current_var, part=None):
        """Hollow the current field the way ``Part.shell`` hollows the solid.

        Closed (no openings): the inward onion ``sdf_subtract(d, d + t)``.
        With openings on a box or Z-cylinder face of the current seed:
        the inner solid is inset on every side except those faces, so
        the cavity opens. Opening faces are matched by binder normal
        (the same prediction ``named_face_frame`` uses), not by a
        ``.top`` / ``.bottom`` suffix — a ``-Z`` extrude's ``.top`` is
        the −Z face, and an XZ / YZ box opens along Y or X. A
        non-empty ``face_thickness`` map on a known box or Z-cylinder
        seed uses per-side insets (G3), matched the same way, on both
        the open and closed path. Drafted planes recorded by
        ``_emit_draft`` shift that inset inward along each wall (G1).
        Those planes and the inset seed count only when every feature
        between the seed and the shell is a draft (G2); a later pad,
        pocket, or fillet drops them. A separate refusal seed, reset
        only at the start of ``compile``, keeps the thicker-than-solid
        and convex-radius refusals (G4) after that drop. The open /
        per-face inset itself stays gated on
        ``seed['var'] == current_var``. An opening the planes cannot
        express, or an outward draft whose AABB inset would clip the
        cavity, falls back to the closed onion and records G5 on
        ``_viewport_omissions``. A wall thicker than the seed inradius,
        or a convex radius, raises ``FeatureBuildError`` so the error
        panel sees the same refusal sentence as OCC. This compiler
        runs convex-radius before thicker-than-solid. That order is
        the viewport pin; OCC's maker order is the kernel path.
        """
        from kenforma.geometry.rounding_select import (
            shell_face_thickness, shell_opening_ids,
        )

        if current_var == 'NONE':
            return current_var
        try:
            thickness = float((node.params or {}).get('thickness_si') or 0.0)
        except (TypeError, ValueError):
            return current_var
        if thickness <= 0.0:
            return current_var

        openings = shell_opening_ids(node.params or {})
        overrides = shell_face_thickness(node.params or {})
        opened = self._shell_opening_normals(openings, part)
        seed = getattr(self, '_last_shell_seed', None)
        # Per-face / drafted / open insets run only when the seed *is*
        # the current field (GPU C1 / #3096 / #3099). ``_emit_draft``
        # advances ``seed['var']`` through each intersect so a draft
        # on that seed stays current; an ellipse pad or other non-seed
        # extrude leaves a stale var and keeps the onion.
        seed_is_current = (
            seed is not None and seed.get('var') == current_var)
        # Too-thick uses the G4 refusal seed, or the live seed only
        # when it is current — never a stale ``_last_shell_seed``.
        refusal = getattr(self, '_last_shell_refusal_seed', None)
        if refusal is None and seed_is_current:
            refusal = seed
        self._refuse_shell_curvature(node)
        if refusal is not None:
            self._refuse_glsl_shell_too_thick(node, refusal, thickness)
        outward = seed_is_current and self._draft_is_outward(seed)
        specialized = None
        if seed_is_current and not outward:
            if overrides:
                specialized = self._emit_per_face_seed_shell(
                    ops, nv, current_var, thickness, seed, opened,
                    part=part, overrides=overrides, node=node)
            if specialized is None and opened:
                specialized = self._emit_open_shell(
                    ops, nv, current_var, thickness, seed, opened,
                    part=part, overrides=overrides, node=node)
        if specialized is not None:
            return specialized
        if openings or overrides:
            self.record_viewport_omit(getattr(node, 'name', ''))

        inner = nv()
        ops.append(f"    float {inner} = {current_var} + {thickness:.6f};")
        merged = nv()
        ops.append(
            f"    float {merged} = sdf_subtract({current_var}, {inner});"
        )
        return merged

    #: Plane-normal match for a ``face_thickness`` override (G3) and
    #: for opening faces resolved by binder normal (#3099).
    _SHELL_FACE_NORMAL_TOL = 1e-6
    #: Axis-aligned seed faces an open / per-face inset can punch.
    _SHELL_BOX_AXES = (
        (-1.0, 0.0, 0.0), (1.0, 0.0, 0.0),
        (0.0, -1.0, 0.0), (0.0, 1.0, 0.0),
        (0.0, 0.0, -1.0), (0.0, 0.0, 1.0),
    )
    _SHELL_CYL_AXES = (
        (0.0, 0.0, -1.0), (0.0, 0.0, 1.0),
    )

    @staticmethod
    def _shell_unit_normal(fn):
        if fn is None:
            return None
        nx, ny, nz = float(fn[0]), float(fn[1]), float(fn[2])
        nlen = (nx * nx + ny * ny + nz * nz) ** 0.5
        if nlen < 1e-15:
            return None
        return (nx / nlen, ny / nlen, nz / nlen)

    def _shell_named_face_normal(self, part, ident):
        """Unit outward normal of a named planar face, or ``None``.

        Openings are REMOVED by the shell itself, so
        ``named_face_frame`` raises. ``expected_attrs`` still has the
        plane — the same binder prediction overrides use.
        """
        from kenforma.drawing.binding import expected_attrs
        from kenforma.geometry.face_frame import named_face_frame
        from kenforma.geometry.registry import FaceNotActiveError

        if part is None or not isinstance(ident, str):
            return None
        try:
            frame = named_face_frame(part, ident)
        except FaceNotActiveError:
            registry = getattr(part, '_face_registry', None)
            face = None if registry is None else registry.find(ident)
            if face is None:
                return None
            attrs = expected_attrs(face, part)
            if attrs.get('kind') != 'plane':
                return None
            return self._shell_unit_normal(attrs.get('normal'))
        except Exception:
            return None
        if frame is None or not getattr(frame, 'is_plane', False):
            return None
        return self._shell_unit_normal(getattr(frame, 'normal', None))

    def _shell_opening_normals(self, opening_ids, part):
        """Unit outward normals of opening faces, or empty if any fail."""
        if not opening_ids:
            return ()
        normals = []
        for ident in opening_ids:
            normal = self._shell_named_face_normal(part, ident)
            if normal is None:
                return ()
            normals.append(normal)
        return tuple(normals)

    def _shell_normal_matches(self, normals, face_normal):
        """True when an opening / override normal matches ``face_normal``."""
        if not normals:
            return False
        want = self._shell_unit_normal(face_normal)
        if want is None:
            return False
        tol = self._SHELL_FACE_NORMAL_TOL
        wx, wy, wz = want
        for fn in normals:
            if float(fn[0]) * wx + float(fn[1]) * wy + float(fn[2]) * wz >= (
                    1.0 - tol):
                return True
        return False

    def _shell_openings_on_axes(self, openings, axes) -> bool:
        """True when every opening is one of ``axes`` (or there are none)."""
        if not openings:
            return True
        return all(
            any(self._shell_normal_matches((normal,), axis) for axis in axes)
            for normal in openings)

    def _shell_wall_or_opening(self, planes, default, normal, openings):
        """``-default`` when ``normal`` is an opening, else the override."""
        if self._shell_normal_matches(openings, normal):
            return -float(default)
        return self._shell_thickness_for_normal(planes, default, normal)

    def _emit_open_shell(self, ops, nv, current_var, thickness, seed, caps,
                         part=None, overrides=None, node=None):
        """Open onion of a box or Z-cylinder seed, punched by face normal.

        Inner depth and offset match the per-face path (G3 / #3100): an
        open Z-cylinder's bottom wall is ``t``, not ``t/2``. Drafted
        planes recorded on the seed (G1) stay intersected into the
        inset so the inner walls stay parallel to the outer draft.
        """
        kind = seed.get('kind')
        t = float(thickness)
        planes = None
        if overrides:
            planes = self._shell_override_planes(
                part, overrides, node=node) or []
        if kind == 'box':
            if not self._shell_openings_on_axes(caps, self._SHELL_BOX_AXES):
                return None
            cx, cy, cz = seed['center']
            hx, hy, hz = seed['half']
            t_nx = self._shell_wall_or_opening(
                planes, t, (-1.0, 0.0, 0.0), caps)
            t_px = self._shell_wall_or_opening(
                planes, t, (1.0, 0.0, 0.0), caps)
            t_ny = self._shell_wall_or_opening(
                planes, t, (0.0, -1.0, 0.0), caps)
            t_py = self._shell_wall_or_opening(
                planes, t, (0.0, 1.0, 0.0), caps)
            t_nz = self._shell_wall_or_opening(
                planes, t, (0.0, 0.0, -1.0), caps)
            t_pz = self._shell_wall_or_opening(
                planes, t, (0.0, 0.0, 1.0), caps)
            x0, x1 = cx - hx + t_nx, cx + hx - t_px
            y0, y1 = cy - hy + t_ny, cy + hy - t_py
            z0, z1 = cz - hz + t_nz, cz + hz - t_pz
            ihx, ihy, ihz = (x1 - x0) / 2.0, (y1 - y0) / 2.0, (z1 - z0) / 2.0
            if ihx <= 0.0 or ihy <= 0.0 or ihz <= 0.0:
                return current_var
            icx, icy, icz = (x0 + x1) / 2.0, (y0 + y1) / 2.0, (z0 + z1) / 2.0
            inner = nv()
            ops.append(
                f"    float {inner} = sdf_box("
                f"p - vec3({icx:.6f}, {icy:.6f}, {icz:.6f}), "
                f"vec3({ihx:.6f}, {ihy:.6f}, {ihz:.6f}));"
            )
            inner = self._apply_draft_shell_planes(
                ops, nv, inner, t, part=part, overrides=overrides,
                node=node, planes=planes)
            merged = nv()
            ops.append(
                f"    float {merged} = sdf_subtract({current_var}, {inner});"
            )
            return merged

        if kind == 'cylinder':
            if not self._shell_openings_on_axes(caps, self._SHELL_CYL_AXES):
                return None
            cx, cy, cz = seed['cx'], seed['cy'], seed['cz']
            radius = seed['radius']
            depth = seed['depth']
            if radius <= t:
                return current_var
            t_nz = self._shell_wall_or_opening(
                planes, t, (0.0, 0.0, -1.0), caps)
            t_pz = self._shell_wall_or_opening(
                planes, t, (0.0, 0.0, 1.0), caps)
            ir = radius - t
            z0, z1 = cz - depth / 2.0 + t_nz, cz + depth / 2.0 - t_pz
            idepth = z1 - z0
            if ir <= 0.0 or idepth <= 0.0:
                return current_var
            icz = (z0 + z1) / 2.0
            inner = nv()
            ops.append(
                f"    float {inner} = sdf_cylinder_z("
                f"p - vec3({cx:.6f}, {cy:.6f}, {icz:.6f}), "
                f"{ir:.6f}, {idepth:.6f});"
            )
            inner = self._apply_draft_shell_planes(
                ops, nv, inner, t, part=part, overrides=overrides,
                node=node, planes=planes)
            merged = nv()
            ops.append(
                f"    float {merged} = sdf_subtract({current_var}, {inner});"
            )
            return merged
        return None

    def _shell_override_planes(self, part, overrides, node=None):
        """``[(unit normal, thickness_si), ...]`` or ``None`` if any fail.

        One ``named_face_frame`` pass per compile (N2). Two different
        thicknesses on the same normal return ``None`` (G5 onion).
        """
        from kenforma.geometry.face_frame import named_face_frame

        if not overrides or part is None:
            return None
        planes = []
        tol = self._SHELL_FACE_NORMAL_TOL
        for ident, value in overrides.items():
            try:
                frame = named_face_frame(part, ident)
            except Exception:
                return None
            if frame is None or not getattr(frame, 'is_plane', False):
                return None
            fn = getattr(frame, 'normal', None)
            if fn is None:
                return None
            nx, ny, nz = float(fn[0]), float(fn[1]), float(fn[2])
            nlen = (nx * nx + ny * ny + nz * nz) ** 0.5
            if nlen < 1e-15:
                return None
            normal = (nx / nlen, ny / nlen, nz / nlen)
            thickness = float(value)
            for existing, existing_t in planes:
                dot = (existing[0] * normal[0]
                       + existing[1] * normal[1]
                       + existing[2] * normal[2])
                if dot >= 1.0 - tol and abs(existing_t - thickness) > 1e-12:
                    return None
            planes.append((normal, thickness))
        return planes

    def _shell_thickness_for_normal(self, planes, default, normal):
        """Override whose stored normal matches ``normal``.

        Directional: ``+X`` does not also take a ``-X`` override.
        """
        if not planes or normal is None:
            return float(default)
        nx, ny, nz = (float(c) for c in normal)
        nlen = (nx * nx + ny * ny + nz * nz) ** 0.5
        if nlen < 1e-15:
            return float(default)
        nx, ny, nz = nx / nlen, ny / nlen, nz / nlen
        tol = self._SHELL_FACE_NORMAL_TOL
        for fn, value in planes:
            dot = float(fn[0]) * nx + float(fn[1]) * ny + float(fn[2]) * nz
            if dot >= 1.0 - tol:
                return float(value)
        return float(default)

    def _chunk1_shell_overrides_expressable(self, seed, planes) -> bool:
        """True when every override is a seed side/cap or a draft plane."""
        if seed is None or not planes:
            return False
        kind = seed.get('kind')
        if kind not in ('box', 'cylinder'):
            return False
        tol = self._SHELL_FACE_NORMAL_TOL
        draft = getattr(self, '_last_draft_planes', None) or []
        for fn, _value in planes:
            ax = abs(float(fn[0])), abs(float(fn[1])), abs(float(fn[2]))
            aligned = (
                ax[0] >= 1.0 - tol or ax[1] >= 1.0 - tol or ax[2] >= 1.0 - tol)
            if aligned and (kind != 'cylinder' or ax[2] >= 1.0 - tol):
                continue
            matched = False
            for dn, _offset, _ident in draft:
                dot = (float(fn[0]) * float(dn[0])
                       + float(fn[1]) * float(dn[1])
                       + float(fn[2]) * float(dn[2]))
                if dot >= 1.0 - tol:
                    matched = True
                    break
            if not matched:
                return False
        return True

    def _apply_draft_shell_planes(
            self, ops, nv, inner, thickness, part=None, overrides=None,
            node=None, planes=None):
        """Intersect ``inner`` with each recorded draft plane + ``t_face`` (G1).

        ``planes`` is the already-resolved override map (N2). A second
        ``named_face_frame`` pass runs only when the caller has none.
        """
        draft = getattr(self, '_last_draft_planes', None) or []
        if not draft:
            return inner
        overrides = overrides or {}
        if planes is None and overrides:
            planes = self._shell_override_planes(
                part, overrides, node=node) or []
        elif planes is None:
            planes = []
        t = float(thickness)
        for normal, offset, ident in draft:
            if ident in overrides:
                t_face = float(overrides[ident])
            else:
                t_face = self._shell_thickness_for_normal(planes, t, normal)
            nx, ny, nz = (float(c) for c in normal)
            shifted = nv()
            ops.append(
                f"    float {shifted} = dot(p, vec3("
                f"{nx:.6f}, {ny:.6f}, {nz:.6f}))"
                f" - {float(offset):.6f} + {t_face:.6f};"
            )
            merged = nv()
            ops.append(
                f"    float {merged} = sdf_intersect({inner}, {shifted});"
            )
            inner = merged
        return inner

    def _emit_per_face_seed_shell(
            self, ops, nv, current_var, thickness, seed, caps,
            part=None, overrides=None, node=None):
        """Per-side inset of a recorded box or Z-cylinder (G3).

        Centre and half-extents are computed per axis. Opening faces
        matched by binder normal punch through by the default wall so
        the cavity opens. Returns ``None`` when an override is not a
        box side, Z-cap, or recorded draft plane, or when an opening
        is not a seed face. A wall that collapses the inner solid
        raises the same thicker-than-the-solid refusal as the uniform
        path (N1).
        """
        overrides = overrides or {}
        planes = self._shell_override_planes(part, overrides, node=node)
        if not self._chunk1_shell_overrides_expressable(seed, planes):
            return None
        kind = seed.get('kind')
        t = float(thickness)
        name = getattr(node, 'name', None) or 'Skin'
        if kind == 'box':
            if not self._shell_openings_on_axes(caps, self._SHELL_BOX_AXES):
                return None
            cx, cy, cz = seed['center']
            hx, hy, hz = seed['half']
            t_nx = self._shell_wall_or_opening(
                planes, t, (-1.0, 0.0, 0.0), caps)
            t_px = self._shell_wall_or_opening(
                planes, t, (1.0, 0.0, 0.0), caps)
            t_ny = self._shell_wall_or_opening(
                planes, t, (0.0, -1.0, 0.0), caps)
            t_py = self._shell_wall_or_opening(
                planes, t, (0.0, 1.0, 0.0), caps)
            t_nz = self._shell_wall_or_opening(
                planes, t, (0.0, 0.0, -1.0), caps)
            t_pz = self._shell_wall_or_opening(
                planes, t, (0.0, 0.0, 1.0), caps)
            x0, x1 = cx - hx + t_nx, cx + hx - t_px
            y0, y1 = cy - hy + t_ny, cy + hy - t_py
            z0, z1 = cz - hz + t_nz, cz + hz - t_pz
            ihx, ihy, ihz = (x1 - x0) / 2.0, (y1 - y0) / 2.0, (z1 - z0) / 2.0
            if ihx <= 0.0 or ihy <= 0.0 or ihz <= 0.0:
                wall = max(t_nx, t_px, t_ny, t_py, t_nz, t_pz, t)
                self._raise_shell_thicker_than_solid(name, wall)
            icx, icy, icz = (x0 + x1) / 2.0, (y0 + y1) / 2.0, (z0 + z1) / 2.0
            inner = nv()
            ops.append(
                f"    float {inner} = sdf_box("
                f"p - vec3({icx:.6f}, {icy:.6f}, {icz:.6f}), "
                f"vec3({ihx:.6f}, {ihy:.6f}, {ihz:.6f}));"
            )
        elif kind == 'cylinder':
            if not self._shell_openings_on_axes(caps, self._SHELL_CYL_AXES):
                return None
            cx, cy, cz = seed['cx'], seed['cy'], seed['cz']
            radius = seed['radius']
            depth = seed['depth']
            t_nz = self._shell_wall_or_opening(
                planes, t, (0.0, 0.0, -1.0), caps)
            t_pz = self._shell_wall_or_opening(
                planes, t, (0.0, 0.0, 1.0), caps)
            ir = radius - t
            z0, z1 = cz - depth / 2.0 + t_nz, cz + depth / 2.0 - t_pz
            idepth = z1 - z0
            if ir <= 0.0 or idepth <= 0.0:
                wall = max(t, t_nz, t_pz)
                self._raise_shell_thicker_than_solid(name, wall)
            icz = (z0 + z1) / 2.0
            inner = nv()
            ops.append(
                f"    float {inner} = sdf_cylinder_z("
                f"p - vec3({cx:.6f}, {cy:.6f}, {icz:.6f}), "
                f"{ir:.6f}, {idepth:.6f});"
            )
        else:
            return None
        inner = self._apply_draft_shell_planes(
            ops, nv, inner, t, part=part, overrides=overrides, node=node,
            planes=planes)
        merged = nv()
        ops.append(
            f"    float {merged} = sdf_subtract({current_var}, {inner});"
        )
        return merged

    @staticmethod
    def _raise_shell_thicker_than_solid(name, thickness) -> None:
        from kenforma.export.step import FeatureBuildError

        t = float(thickness)
        raise FeatureBuildError(
            f"'{name}': inward offset of {t * 1000.0:.4f} mm "
            f"is thicker than the solid. This refuses rather "
            f"than exporting an unhollowed part."
        )

    @staticmethod
    def _refuse_glsl_shell_too_thick(node, seed, thickness) -> None:
        """Raise the OCC shell refusal so the error panel sees it."""
        t = float(thickness)
        kind = seed.get('kind')
        name = getattr(node, 'name', None) or 'Skin'
        if kind == 'cylinder':
            # Convex radius is recorded on the seed (``Boss.lateral``)
            # and any later fillet; ``_refuse_shell_curvature`` names
            # the tightest face. This path only checks the height.
            depth = float(seed['depth'])
            if t >= depth - 1e-15:
                GlslSdfCompiler._raise_shell_thicker_than_solid(name, t)
            return
        if kind == 'box':
            hx, hy, hz = seed['half']
            if t >= min(float(hx), float(hy), float(hz)) - 1e-15:
                GlslSdfCompiler._raise_shell_thicker_than_solid(name, t)

    def _emit_draft(self, node, part, ops, nv, current_var):
        """Tilt named planar faces the way ``Part.draft`` tilts the solid.

        Each predicted plane is rotated about its hinge with the
        neutral plane and intersected into the current field. A face
        this binder cannot predict, or one parallel to the pull, is
        skipped — STEP still drafts what OCC can. A tree that never
        produced a field is left as it was.
        """
        from kenforma.geometry.face_frame import named_face_frame
        from kenforma.geometry.rounding_select import (
            draft_face_ids, draft_neutral_origin_si, draft_pull_direction,
            drafted_plane,
        )

        if current_var == 'NONE':
            return current_var
        params = node.params or {}
        try:
            angle = float(params.get('angle_si') or 0.0)
        except (TypeError, ValueError):
            return current_var
        if abs(angle) < 1e-12:
            return current_var
        try:
            pull = draft_pull_direction(params)
        except ValueError:
            return current_var

        hinge_origin = draft_neutral_origin_si(params, part)
        seed = getattr(self, '_last_shell_seed', None)
        seed_cur = (
            seed is not None and seed.get('var') == current_var)
        for ident in draft_face_ids(params):
            try:
                frame = named_face_frame(part, ident)
            except Exception:
                continue
            if frame is None or not getattr(frame, 'is_plane', False):
                continue
            if frame.normal is None:
                continue
            tilted = drafted_plane(
                frame.point, frame.normal, pull, angle, hinge_origin)
            if tilted is None:
                continue
            normal, hinge = tilted
            offset = (normal[0] * hinge[0]
                      + normal[1] * hinge[1]
                      + normal[2] * hinge[2])
            plane = nv()
            ops.append(
                f"    float {plane} = dot(p, vec3("
                f"{normal[0]:.6f}, {normal[1]:.6f}, {normal[2]:.6f}))"
                f" - {offset:.6f};"
            )
            merged = nv()
            ops.append(
                f"    float {merged} = sdf_intersect({current_var}, {plane});"
            )
            current_var = merged
            if not seed_cur:
                continue
            seed['var'] = merged
            recorded = getattr(self, '_last_draft_planes', None)
            if recorded is None:
                self._last_draft_planes = []
                recorded = self._last_draft_planes
            recorded.append((
                (float(normal[0]), float(normal[1]), float(normal[2])),
                float(offset),
                ident,
            ))
        return current_var

    #: Seeds the new pattern arm evaluates at the instance transform.
    #: A pattern of a pattern stays on the historical extrude walk,
    #: which already draws the hole copies and leaves example shaders
    #: byte-identical.
    _PATTERN_SEED_KINDS = frozenset({
        'loft', 'revolve', 'sweep', 'rib', 'mirror',
        'union', 'difference', 'intersection',
        'shell', 'draft', 'thicken', 'offset_face', 'delete_face',
        'move_face', 'rotate_face', 'wrap',
        'import_step', 'import_iges',
    })

    def _pattern_seed_is_general(self, node, feature_map) -> bool:
        ref = (node.params or {}).get('feature')
        seed = feature_map.get(ref) if isinstance(ref, str) else ref
        return seed is not None and seed.kind in self._PATTERN_SEED_KINDS

    def _emit_mirror(self, node, part, feature_map, sketch_map, ops, preamble,
                     nv, current_var):
        """Union or subtract a reflected copy of the seed extrude.

        Vertical slice: an ``extrude`` / ``cut_extrude`` whose profile
        is a circle or an axis-aligned box, reflected through a
        principal plane, or through a tilted datum / face plane by
        reflecting the query point (an SDF is unchanged by a
        reflection). Anything else is left out of the shader —
        the B-rep still builds it; the viewport just will not draw
        that seed until this emitter grows the matching primitive.
        """
        from kenforma.geometry._propagation import (
            mirror_plane_frame, mirror_plane_spec, reflect_point,
        )

        tilted = None
        try:
            plane_kind, offset_si = mirror_plane_spec(node.params or {})
        except ValueError:
            try:
                tilted = mirror_plane_frame(node.params or {})
            except ValueError:
                return current_var
            plane_kind, offset_si = None, 0.0

        feat_ref = (node.params or {}).get('feature')
        seed = feature_map.get(feat_ref) if isinstance(feat_ref, str) else feat_ref
        if seed is None:
            return current_var
        if seed.kind not in ('extrude', 'cut_extrude'):
            return self._emit_mirror_of_seed(
                node, seed, plane_kind, offset_si, ops, preamble, nv,
                current_var, tilted=tilted)

        sk = self._resolve_sketch((seed.params or {}).get('sketch'), sketch_map)
        if sk is None:
            return current_var

        plane_z = 0.0
        sk_ref = (seed.params or {}).get('sketch')
        sk_name = sk_ref if isinstance(sk_ref, str) else ''
        for sf in part.features:
            if sf.kind in PROFILE_SKETCH_KINDS and (
                    (sf.params or {}).get('sketch') is sk or sf.name == sk_name):
                plane_z = float((sf.params or {}).get('plane_offset', 0.0))
                break

        depth = float((seed.params or {}).get('depth_si') or 0.01)
        ext_dir = (seed.params or {}).get('direction', '+Z')
        ext_sign = -1.0 if str(ext_dir).startswith('-') else 1.0
        plane_z, depth = self._two_sided_plane_and_depth(
            seed.params, plane_z, ext_sign, depth)
        subtract = seed.kind == 'cut_extrude'
        if subtract:
            cz, depth = blind_cut_span(
                plane_z, depth, ext_sign, bool((seed.params or {}).get('symmetric')))
        elif (seed.params or {}).get('symmetric'):
            cz = plane_z
        else:
            cz = plane_z + ext_sign * depth / 2.0

        emitted = False
        mirror_exprs = []
        for circ in getattr(sk, '_circles', {}).values():
            centre = (float(circ.center.x), float(circ.center.y), cz)
            if tilted is None:
                rx, ry, rz = reflect_point(centre, plane_kind, offset_si)
                query = f"p - vec3({rx:.6f}, {ry:.6f}, {rz:.6f})"
            else:
                query = _tilted_mirror_query(tilted, centre)
            v = nv()
            expr = (
                f"sdf_cylinder_z({query}, "
                f"{float(circ.radius):.6f}, {depth:.6f})"
            )
            ops.append(f"    float {v} = {expr};")
            mirror_exprs.append(expr)
            merged = nv()
            op = 'sdf_subtract' if subtract else 'sdf_union'
            ops.append(f"    float {merged} = {op}({current_var}, {v});")
            current_var = merged
            emitted = True

        if emitted:
            expr = mirror_exprs[0]
            for extra in mirror_exprs[1:]:
                expr = f'sdf_union({expr}, {extra})'
            self._bind_seed_expr(
                preamble, node.name, expr, cut=subtract,
                prefix='seed', wide=True)
            return current_var

        xs, ys = [], []
        for pt in getattr(sk, '_points', {}).values():
            if getattr(pt, 'name', '') != 'origin':
                xs.append(float(pt.x))
                ys.append(float(pt.y))
        for pl in getattr(sk, '_polylines', {}).values():
            xmin, ymin, xmax, ymax = pl.bounding_box_si()
            xs += [xmin, xmax]
            ys += [ymin, ymax]
        for ln in getattr(sk, '_lines', {}).values():
            xs += [float(ln.start.x), float(ln.end.x)]
            ys += [float(ln.start.y), float(ln.end.y)]
        if not xs or not ys:
            return current_var

        w = max(xs) - min(xs)
        h = max(ys) - min(ys)
        if w <= 1e-12 or h <= 1e-12:
            return current_var
        cx = min(xs) + w / 2.0
        cy = min(ys) + h / 2.0
        if tilted is None:
            rx, ry, rz = reflect_point((cx, cy, cz), plane_kind, offset_si)
            query = f"p - vec3({rx:.6f}, {ry:.6f}, {rz:.6f})"
        else:
            query = _tilted_mirror_query(tilted, (cx, cy, cz))
        v = nv()
        ops.append(
            f"    float {v} = sdf_box("
            f"{query}, "
            f"vec3({w / 2.0:.6f}, {h / 2.0:.6f}, {depth / 2.0:.6f}));"
        )
        merged = nv()
        op = 'sdf_subtract' if subtract else 'sdf_union'
        ops.append(f"    float {merged} = {op}({current_var}, {v});")
        self._bind_seed_expr(
            preamble, node.name,
            f"sdf_box({query}, "
            f"vec3({w / 2.0:.6f}, {h / 2.0:.6f}, {depth / 2.0:.6f}))",
            cut=subtract, prefix='seed', wide=True)
        return merged

    def _emit_mirror_of_seed(self, node, seed, plane_kind, offset_si, ops,
                             preamble, nv, current_var, tilted=None):
        """One reflected call of a seed function, recorded for patterns.

        ``tilted`` is ``(origin_si, unit_normal)`` for a plane that is
        not XY / XZ / YZ; ``plane_kind`` is then ignored.
        """
        fn = self._seed_fn.get(seed.name)
        if not fn:
            self.last_undrawn.append((
                node.name, 'mirror',
                f'{seed.name} ({seed.kind}) has no emitted field'))
            return current_var
        twice = 2.0 * float(offset_si)
        if tilted is not None:
            reflected = _tilted_mirror_query(tilted)
        elif plane_kind == 'YZ':
            reflected = f'vec3({twice:.6f} - p.x, p.y, p.z)'
        elif plane_kind == 'XZ':
            reflected = f'vec3(p.x, {twice:.6f} - p.y, p.z)'
        else:
            reflected = f'vec3(p.x, p.y, {twice:.6f} - p.z)'
        cut = seed.name in self._seed_cut
        seed_fn = self._bind_seed_expr(
            preamble, node.name, f'{fn}({reflected})',
            cut=cut, prefix='seed')
        reflected_pts = []
        for x, y, z in self._seed_points.get(seed.name) or []:
            if tilted is not None:
                reflected_pts.append(_reflect_through(tilted, (x, y, z)))
            elif plane_kind == 'YZ':
                reflected_pts.append((twice - x, y, z))
            elif plane_kind == 'XZ':
                reflected_pts.append((x, twice - y, z))
            else:
                reflected_pts.append((x, y, twice - z))
        self._seed_points[node.name] = reflected_pts
        self._seed_kappa[node.name] = float(
            self._seed_kappa.get(seed.name) or 0.0)
        v = nv()
        ops.append(f'    float {v} = {seed_fn}(p);')
        self._seed_var[node.name] = v
        if current_var == 'NONE':
            return v
        merged = nv()
        op = 'sdf_subtract' if cut else 'sdf_union'
        ops.append(f'    float {merged} = {op}({current_var}, {v});')
        return merged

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
        return self.compile(
            part, orbit_vertices=orbit_vertices, force_rebuild=force_rebuild,
        )

    def compile(self, part: 'Part', orbit_vertices=None, *,
                force_rebuild: bool = False) -> str:
        """Return GLSL sdf_scene(vec3 p) for the part's feature tree.

        ``orbit_vertices`` decimates loft polylines to that many
        stations' vertices (the orbit program). The idle program
        leaves it unset and keeps every vertex.
        """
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

        final_glsl = self._with_curvature_overlay(
            self._with_draft_overlay(glsl, part), part)
        if part_cache_key is not None:
            save_sdf_cache_entry(part_cache_key, {
                'glsl': final_glsl,
                'last_undrawn': [[str(a), str(b), str(c)] for a, b, c in (self.last_undrawn or ())],
                'last_orbit_sagitta': float(getattr(self, 'last_orbit_sagitta', 0.0)),
                'bool_cull_on': bool(getattr(self, '_bool_cull_on', False)),
            })
        return final_glsl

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
    last_bvh_nodes = None

    #: The rows :mod:`kenforma.gpu.transform_texture` should pack for the
    #: last :meth:`compile_assembly` — one entry per instance *slot*,
    #: ``(Ri, ti, shape_index)`` or None for a slot with no part. Set on
    #: every assembly compile, in both dispatch modes, so that a mode
    #: change needs no second code path on the upload side; only the
    #: shape-dispatch shader reads the texture. Returned through the
    #: compiler for the reason :attr:`last_bvh_nodes` is: whoever
    #: compiled the scene has to upload the same transforms the emitted
    #: dispatch will index, and building them twice is how the two drift.
    last_instance_transforms = None

    #: Instance count, distinct-shape count, and CPU rebuild clocks from
    #: the last :meth:`compile_assembly` or :meth:`update_assembly`. The
    #: scale ladder needs these as numbers, not as something reconstructed
    #: from shader length. None until the first assembly compile.
    last_compile_stats = None

    #: GLSL the last compile or incremental update produced. The live
    #: path returns this unchanged on ``refit`` / ``reuse`` so the
    #: viewport can skip the shader rebuild.
    last_sdf_glsl = None

    #: Fingerprints and world transforms from the last remembered
    #: assembly, so the next :meth:`update_assembly` can classify.
    _last_keys = None
    _last_world_transforms = None
    _last_dispatch = None
    _last_child_order = None
    _last_lod_cut = None
    #: ``set_bool_cull`` / constructor mode last emit honoured. A
    #: flip must not reuse ``last_sdf_glsl``. The GL program itself
    #: is keyed on GLSL text (the SDF_SCENE slot in ``_FRAG_TEMPLATE``).
    _last_bool_cull = None

    #: Per-shape BLAS cache for a one-part solid edit: bodies indexed
    #: by ``sdf_partdef_k``, the GLSL tail after those bodies, and the
    #: fingerprint → shape-index map so an unchanged solid is reused.
    _last_blas_bodies = None
    _last_tail_glsl = None
    _last_slot_shapes = None
    _last_key_to_shape = None

    #: Loft helpers stripped out of per-part bodies and emitted once
    #: in front of the assembly shader. ``compile()`` resets its own
    #: flags, so each part would otherwise define ``loft_hermite1``,
    #: ``loft_hermite2`` and ``loft_ray`` again.
    _asm_loft_helpers = None

    def reset_assembly_state(self) -> None:
        """Drop the incremental snapshot. The next update rebuilds.

        ``load_part`` / ``clear`` call this so a later assembly cannot
        classify against a scene that is no longer on the GPU.
        """
        self.last_bvh_nodes = None
        self.last_instance_transforms = None
        self.last_compile_stats = None
        self.last_sdf_glsl = None
        self._last_keys = None
        self._last_world_transforms = None
        self._last_dispatch = None
        self._last_child_order = None
        self._last_lod_cut = None
        self._last_bool_cull = None
        self._last_blas_bodies = None
        self._last_tail_glsl = None
        self._last_slot_shapes = None
        self._last_key_to_shape = None
        self._asm_loft_helpers = None
        self._undrawn_by_key = {}

    def update_assembly(self, assembly: 'Assembly', *,
                        skip_sdf_instances=None,
                        force_rebuild: bool = False) -> str:
        """Live-path compile: reuse / refit / rebuild.

        :meth:`compile_assembly` always rebuilds — the scale suite
        times that, and a forced rebuild must stay one call. This is
        the method the viewport uses on every assembly load. A
        transform-only edit (same fingerprints, at least one instance
        moved) skips GLSL emit, refits TLAS leaf AABBs, and rebuilds
        the transform rows. A no-op load is ``reuse``. A one-part
        solid change under ``'shape'`` dispatch recompiles that
        ``sdf_partdef`` only, splices it into the last GLSL, and
        refits the TLAS. Spawn / delete / shrink of placements whose
        fingerprints are already in the last snapshot is ``refit``:
        same GLSL, new transform rows, TLAS grow / drop / SAH.

        What still forces :meth:`compile_assembly`:

        * first load (no snapshot)
        * dispatch / child-order / lod-cut flip
        * crossing :data:`kenforma.bvh.DEFAULT_LOD_MIN_INSTANCES`
          (default emit grows ``uLodCut``; spawn-refit cannot splice
          that into a small-scene shader)
        * crossing the transform-texture 2-D ceiling
          (:data:`kenforma.gpu.transform_texture.MAX_INSTANCES`;
          emit grows ``sampler2DArray``)
        * crossing the material-texture 2-D ceiling
          (:data:`kenforma.gpu.material_texture.MAX_INSTANCES`;
          fragment fetch grows ``sampler2DArray``)
        * ``'instance'`` dispatch with a move or instance-list change
          (wrappers bake slot + transform)
        * crossing the flat-union / BVH threshold, or an empty scene
        * a flat-union scene whose instance list grew or shrank
          (that emit names every slot)
        * a new unique solid that cannot be spliced (missing BLAS
          cache, a shape-table gap, ``'instance'`` dispatch)
        """
        from kenforma.gpu.hybrid_bvh import _live_key_batch
        with _live_key_batch():
            return self._update_assembly_live(
                assembly, skip_sdf_instances=skip_sdf_instances,
                force_rebuild=force_rebuild)

    def _update_assembly_live(self, assembly: 'Assembly', *,
                              skip_sdf_instances=None,
                              force_rebuild: bool = False) -> str:
        """Body of :meth:`update_assembly` inside a live-key batch."""
        from kenforma.gpu.shape_match import (
            REFIT, REBUILD, REUSE,
            classify_edits, list_update_kind,
        )

        if force_rebuild:
            return self.compile_assembly(
                assembly, skip_sdf_instances=skip_sdf_instances)

        t0 = time.perf_counter()
        keys, xforms = self._slot_fingerprints(
            assembly, skip_sdf_instances=skip_sdf_instances)

        def _live(src):
            # Reuse, refit, and a one-part splice do not rebuild the
            # prefixed list. Gather it from the fingerprint cache so a
            # deleted instance drops off and a spawned one appears.
            # ``keys`` is the tuple just hashed above; this path must
            # not call ``_live_shape_key`` again.
            self._regather_undrawn(assembly, keys)
            return src

        if not self._can_try_incremental(keys):
            from kenforma.ui.gl._sdf_glsl_cache import (
                assembly_sdf_cache_key,
                deserialize_bvh_nodes,
                deserialize_instance_transforms,
                load_sdf_cache_entry,
                save_sdf_cache_entry,
                serialize_bvh_nodes,
                serialize_instance_transforms,
            )
            asm_cache_key = assembly_sdf_cache_key(
                self, assembly, keys, xforms,
                skip_sdf_instances=skip_sdf_instances,
            )
            if asm_cache_key is not None:
                cached_asm = load_sdf_cache_entry(asm_cache_key)
                if cached_asm is not None:
                    src = str(cached_asm['glsl'])
                    self.last_sdf_glsl = src
                    self.last_undrawn = [
                        (str(r[0]), str(r[1]), str(r[2]))
                        for r in (cached_asm.get('last_undrawn') or ())
                    ]
                    self._undrawn_by_key = {
                        str(k): [(str(r[0]), str(r[1]), str(r[2])) for r in rows]
                        for k, rows in (cached_asm.get('undrawn_by_key') or {}).items()
                    }
                    self.last_instance_transforms = deserialize_instance_transforms(
                        cached_asm.get('last_instance_transforms'),
                    )
                    self.last_bvh_nodes = deserialize_bvh_nodes(
                        cached_asm.get('last_bvh_nodes'),
                    )
                    self._last_blas_bodies = (
                        list(cached_asm['blas_bodies'])
                        if cached_asm.get('blas_bodies') is not None else None
                    )
                    self._last_tail_glsl = cached_asm.get('tail_glsl')
                    self._last_slot_shapes = (
                        tuple(cached_asm['slot_shapes'])
                        if cached_asm.get('slot_shapes') is not None else None
                    )
                    self._last_key_to_shape = (
                        dict(cached_asm['key_to_shape'])
                        if cached_asm.get('key_to_shape') is not None else None
                    )
                    self._remember_snapshot(keys, xforms)
                    self._record_compile_stats(
                        instance_count=int(cached_asm.get('instance_count', 0)),
                        distinct_shapes=int(cached_asm.get('distinct_shapes', 0)),
                        bvh_node_count=len(self.last_bvh_nodes or ()),
                        sdf_chars=len(src),
                        compile_ms=_elapsed_ms(t0),
                        bvh_build_ms=0.0,
                        update=REBUILD,
                        emitted=True,
                        rebuilt_shapes=0,
                    )
                    return src
            src = self.compile_assembly(
                assembly, skip_sdf_instances=skip_sdf_instances)
            if asm_cache_key is not None:
                stats = getattr(self, 'last_compile_stats', None)
                save_sdf_cache_entry(asm_cache_key, {
                    'glsl': src,
                    'last_undrawn': [[str(a), str(b), str(c)] for a, b, c in (self.last_undrawn or ())],
                    'undrawn_by_key': {
                        str(k): [[str(a), str(b), str(c)] for a, b, c in rows]
                        for k, rows in (getattr(self, '_undrawn_by_key', None) or {}).items()
                    },
                    'last_instance_transforms': serialize_instance_transforms(
                        getattr(self, 'last_instance_transforms', None),
                    ),
                    'last_bvh_nodes': serialize_bvh_nodes(
                        getattr(self, 'last_bvh_nodes', None),
                    ),
                    'blas_bodies': getattr(self, '_last_blas_bodies', None),
                    'tail_glsl': getattr(self, '_last_tail_glsl', None),
                    'slot_shapes': (
                        list(self._last_slot_shapes)
                        if getattr(self, '_last_slot_shapes', None) is not None else None
                    ),
                    'key_to_shape': getattr(self, '_last_key_to_shape', None),
                    'instance_count': int(getattr(stats, 'instance_count', 0) if stats else 0),
                    'distinct_shapes': int(getattr(stats, 'distinct_shapes', 0) if stats else 0),
                })
            return src

        n_after = sum(1 for k in keys if k != 'empty')
        n_before = sum(1 for k in self._last_keys if k != 'empty')
        if n_after == 0:
            return self.compile_assembly(
                assembly, skip_sdf_instances=skip_sdf_instances)
        flat_after = n_after <= BVH_THRESHOLD
        flat_before = n_before <= BVH_THRESHOLD
        if flat_after != flat_before:
            return self.compile_assembly(
                assembly, skip_sdf_instances=skip_sdf_instances)
        if flat_after and len(keys) != len(self._last_keys):
            return self.compile_assembly(
                assembly, skip_sdf_instances=skip_sdf_instances)

        moved = self._moved_slots(xforms)
        kind = list_update_kind(self._last_keys, keys, moved)
        # Instance dispatch folds each transform into a wrapper.
        # A move or a list edit there is a GLSL change, not a
        # texture write.
        if dispatch() == 'instance' and kind != REUSE:
            return self.compile_assembly(
                assembly, skip_sdf_instances=skip_sdf_instances)
        if kind == REUSE:
            return _live(self._finish_reuse(t0))
        if kind == REFIT:
            if self._topology_changed(keys):
                src = self._finish_topology_refit(
                    assembly, keys, xforms, t0)
                if src is not None:
                    return _live(src)
            else:
                return _live(self._finish_refit(assembly, keys, xforms, t0))
        if kind == REBUILD:
            kinds = ()
            if len(keys) == len(self._last_keys):
                kinds = classify_edits(self._last_keys, keys, moved)
            src = self._try_partdef_rebuild(
                assembly, keys, xforms, kinds, moved, t0)
            if src is not None:
                return _live(src)
        return self.compile_assembly(assembly)

    def _bool_cull_token(self):
        """Mode the next emit would honour.

        Constructor override wins; otherwise the module global.
        Assembly reuse keys on this so ``set_bool_cull`` cannot
        serve a stale ``last_sdf_glsl``. The compiled program is
        keyed on GLSL text (the SDF_SCENE slot in ``_FRAG_TEMPLATE``);
        there is no part-hash shader cache.
        """
        if self._bool_cull is not None:
            return self._bool_cull
        return bool_cull()

    def _can_try_incremental(self, keys) -> bool:
        if self.last_sdf_glsl is None or self._last_keys is None:
            return False
        if self._bool_cull_token() != self._last_bool_cull:
            return False
        if dispatch() != self._last_dispatch:
            return False
        from kenforma.bvh import child_order as _child_order
        if _child_order() != self._last_child_order:
            return False
        if self._lod_cut_for_keys(keys) != self._last_lod_cut:
            return False
        from kenforma.gpu.transform_texture import needs_tiles as xf_needs_tiles
        from kenforma.gpu.material_texture import needs_tiles as mat_needs_tiles
        if xf_needs_tiles(len(keys)) != xf_needs_tiles(len(self._last_keys)):
            return False
        if mat_needs_tiles(len(keys)) != mat_needs_tiles(len(self._last_keys)):
            return False
        return True

    def _moved_slots(self, xforms) -> list:
        prev = self._last_world_transforms or []
        moved = []
        for i, cur in enumerate(xforms):
            before = prev[i] if i < len(prev) else None
            # A newly appended slot is a placement, not a "move" of
            # an aligned predecessor. list_update_kind ignores the
            # flag when lengths differ; same-length classify_edits
            # never sees this True-from-missing case.
            if i >= len(prev):
                moved.append(False)
            else:
                moved.append(self._transform_changed(before, cur))
        return moved

    def _topology_changed(self, keys) -> bool:
        if self._last_keys is None or len(keys) != len(self._last_keys):
            return True
        return any(
            (a == 'empty') != (b == 'empty')
            for a, b in zip(keys, self._last_keys))

    def _finish_reuse(self, t0: float) -> str:
        from kenforma.gpu.shape_match import REUSE
        src = self.last_sdf_glsl
        prev = self.last_compile_stats
        self._record_compile_stats(
            instance_count=0 if prev is None else prev.instance_count,
            distinct_shapes=0 if prev is None else prev.distinct_shapes,
            bvh_node_count=len(self.last_bvh_nodes or ()),
            sdf_chars=0 if src is None else len(src),
            compile_ms=_elapsed_ms(t0),
            bvh_build_ms=0.0,
            update=REUSE,
            emitted=False,
            rebuilt_shapes=0)
        return src

    def _finish_refit(self, assembly, keys, xforms, t0: float) -> str:
        from kenforma.bvh import refit_tlas
        from kenforma.gpu.shape_match import REFIT

        old_rows = self.last_instance_transforms or []
        prev_xforms = self._last_world_transforms or []
        new_rows = []
        leaf_bboxes = {}
        n_inst = 0
        for i, inst in enumerate(assembly_viewport_leaves(assembly)):
            T = xforms[i] if i < len(xforms) else None
            if inst.part is None or T is None:
                new_rows.append(None)
                continue
            n_inst += 1
            R = T[:3, :3]
            t = T[:3, 3]
            Ri = R.T
            ti = -Ri @ t
            shape_index = 0
            if i < len(old_rows) and old_rows[i] is not None:
                shape_index = old_rows[i][2]
            new_rows.append((Ri, ti, shape_index))
            # Only dirty leaves need a new world box. Unmoved leaves
            # keep the AABB `refit_tlas` copied, and ancestor unions
            # still see them. Recomputing `_part_world_bbox` for every
            # slot is why a 1k-bracket translation cost ~SAH time.
            prev_T = prev_xforms[i] if i < len(prev_xforms) else None
            if self._transform_changed(prev_T, T):
                leaf_bboxes[i] = self._part_world_bbox(inst.part, T)

        t_bvh = time.perf_counter()
        if self.last_bvh_nodes:
            self.last_bvh_nodes = refit_tlas(
                self.last_bvh_nodes, leaf_bboxes)
            bvh_ms = _elapsed_ms(t_bvh)
        else:
            bvh_ms = 0.0

        self.last_instance_transforms = new_rows
        self._remember_snapshot(keys, xforms)
        src = self.last_sdf_glsl
        prev = self.last_compile_stats
        self._record_compile_stats(
            instance_count=n_inst,
            distinct_shapes=0 if prev is None else prev.distinct_shapes,
            bvh_node_count=len(self.last_bvh_nodes or ()),
            sdf_chars=0 if src is None else len(src),
            compile_ms=_elapsed_ms(t0),
            bvh_build_ms=bvh_ms,
            update=REFIT,
            emitted=False,
            rebuilt_shapes=0)
        return src

    def _finish_topology_refit(self, assembly, keys, xforms, t0: float):
        """Spawn / delete / shrink: same GLSL, new TLAS + xf rows.

        Every after-fingerprint must already have a shape index from
        the last snapshot. A new solid is ``rebuild``, not this path.
        """
        from kenforma.gpu.shape_match import REFIT

        key_to_k = self._last_key_to_shape or {}
        if any(k != 'empty' and k not in key_to_k for k in keys):
            return None
        slot_shapes = tuple(
            None if k == 'empty' else key_to_k[k] for k in keys)
        dirty = self._dirty_slots(keys, xforms)
        n_inst, bvh_ms = self._apply_rows_and_tlas(
            assembly, xforms, slot_shapes, dirty)
        self._last_slot_shapes = slot_shapes
        self._remember_snapshot(keys, xforms)
        src = self.last_sdf_glsl
        prev = self.last_compile_stats
        self._record_compile_stats(
            instance_count=n_inst,
            distinct_shapes=0 if prev is None else prev.distinct_shapes,
            bvh_node_count=len(self.last_bvh_nodes or ()),
            sdf_chars=0 if src is None else len(src),
            compile_ms=_elapsed_ms(t0),
            bvh_build_ms=bvh_ms,
            update=REFIT,
            emitted=False,
            rebuilt_shapes=0)
        return src

    def _dirty_slots(self, keys, xforms) -> set:
        prev_keys = self._last_keys or ()
        prev_x = self._last_world_transforms or []
        dirty = set()
        for i, key in enumerate(keys):
            if i >= len(prev_keys) or key != prev_keys[i]:
                dirty.add(i)
                continue
            prev_T = prev_x[i] if i < len(prev_x) else None
            cur_T = xforms[i] if i < len(xforms) else None
            if self._transform_changed(prev_T, cur_T):
                dirty.add(i)
        return dirty

    def _try_partdef_rebuild(self, assembly, keys, xforms, kinds, moved,
                             t0: float):
        """Rebuild dirty ``sdf_partdef`` bodies; reuse the rest.

        Returns the spliced GLSL, or ``None`` to fall through to
        :meth:`compile_assembly` (a gap, missing cache, ``'instance'``
        dispatch, dispatch text not found). A shape-table shrink with
        no new fingerprint is ``refit`` and never reaches here.
        """
        from kenforma.gpu.shape_match import REBUILD

        if dispatch() != 'shape':
            return None
        if not self._last_blas_bodies or self._last_tail_glsl is None:
            return None
        assigned = self._assign_shape_indices(keys)
        if assigned is None:
            return None
        slot_shapes, key_to_k, n_shapes = assigned
        old_n = len(self._last_blas_bodies)
        old_key_to_k = self._last_key_to_shape or {}

        new_bodies = list(self._last_blas_bodies)
        while len(new_bodies) < n_shapes:
            new_bodies.append('')

        compiled: dict[str, str] = {}
        rebuilt = 0
        for i, inst in enumerate(assembly_viewport_leaves(assembly)):
            if inst.part is None:
                continue
            key = keys[i]
            k = slot_shapes[i]
            if k is None:
                continue
            if old_key_to_k.get(key) == k and new_bodies[k]:
                continue
            if key not in compiled:
                compiled[key] = self._compile_partdef(inst.part, k)
                rebuilt += 1
            new_bodies[k] = compiled[key]

        if any(not body for body in new_bodies):
            return None

        spliced = self._splice_partdefs(
            new_bodies, n_shapes, old_n, n_instances=len(keys))
        if spliced is None:
            return None
        src, tail = spliced

        dirty = self._dirty_slots(keys, xforms)
        if kinds:
            dirty |= {
                i for i, kind in enumerate(kinds) if kind == REBUILD
            }
        n_inst, bvh_ms = self._apply_rows_and_tlas(
            assembly, xforms, slot_shapes, dirty)

        self.last_sdf_glsl = src
        self._last_blas_bodies = new_bodies
        self._last_tail_glsl = tail
        self._last_slot_shapes = slot_shapes
        self._last_key_to_shape = dict(key_to_k)
        self._remember_snapshot(keys, xforms)
        self._record_compile_stats(
            instance_count=n_inst,
            distinct_shapes=n_shapes,
            bvh_node_count=len(self.last_bvh_nodes or ()),
            sdf_chars=len(src),
            compile_ms=_elapsed_ms(t0),
            bvh_build_ms=bvh_ms,
            update=REBUILD,
            emitted=True,
            rebuilt_shapes=rebuilt)
        return src

    def _assign_shape_indices(self, keys):
        """Map new fingerprints onto existing ``sdf_partdef`` slots.

        Unchanged keys keep their index. A new key prefers the index
        its slots just freed (in-place BLAS replace). Otherwise it
        appends. Returns ``(slot_shapes, key_to_k, n_shapes)`` or
        ``None`` when the table would shrink or grow a gap — those
        still go through :meth:`compile_assembly`.
        """
        old_key_to_k = self._last_key_to_shape or {}
        old_slot_shapes = self._last_slot_shapes or ()
        old_n = len(self._last_blas_bodies or ())

        key_to_k: dict[str, int] = {}
        for key in keys:
            if key == 'empty':
                continue
            if key in old_key_to_k:
                key_to_k[key] = old_key_to_k[key]

        occupied = set(key_to_k.values())
        freed = [k for k in range(old_n) if k not in occupied]

        next_new = old_n
        new_keys = []
        for key in keys:
            if key == 'empty' or key in key_to_k:
                continue
            if key not in new_keys:
                new_keys.append(key)

        for key in new_keys:
            preferred = []
            for i, kkey in enumerate(keys):
                if kkey != key:
                    continue
                if i < len(old_slot_shapes) and old_slot_shapes[i] is not None:
                    old_k = old_slot_shapes[i]
                    if old_k in freed and old_k not in preferred:
                        preferred.append(old_k)
            if preferred:
                k = min(preferred)
                freed.remove(k)
                key_to_k[key] = k
            else:
                key_to_k[key] = next_new
                next_new += 1

        if not key_to_k:
            return None
        n_shapes = max(key_to_k.values()) + 1
        if n_shapes < old_n:
            return None
        if set(key_to_k.values()) != set(range(n_shapes)):
            return None

        slot_shapes = []
        for key in keys:
            if key == 'empty':
                slot_shapes.append(None)
            else:
                slot_shapes.append(key_to_k[key])
        return tuple(slot_shapes), key_to_k, n_shapes

    def _compile_partdef(self, part, k: int) -> str:
        """Compile one part to a namespaced ``sdf_partdef_k`` body.

        ``compile`` resets ``last_undrawn``. The part's own list is
        cached under its fingerprint and the assembly list is restored,
        so a splice of one solid does not replace every instance's
        notice with that part's unprefixed entries.
        """
        saved = list(self.last_undrawn)
        overlay = getattr(self, 'draft_overlay', None)
        curvature = getattr(self, 'curvature_overlay', None)
        self.draft_overlay = None
        self.curvature_overlay = None
        try:
            raw = self.compile(part)
        finally:
            self.draft_overlay = overlay
            self.curvature_overlay = curvature
        self._remember_undrawn(part)
        self.last_undrawn = saved
        _text_key, body, helpers = self._namespace_partdef(raw, k)
        self._note_loft_helpers(helpers)
        return body

    def _remember_undrawn(self, part) -> None:
        """Cache this part's unprefixed undrawn list under its shape key."""
        from kenforma.gpu.hybrid_bvh import _live_shape_key
        cache = getattr(self, '_undrawn_by_key', None)
        if cache is None:
            cache = {}
            self._undrawn_by_key = cache
        cache[_live_shape_key(part)[0]] = list(self.last_undrawn)

    def _regather_undrawn(self, assembly, keys=None) -> None:
        """Prefix each slot's cached notes with the instance name.

        ``keys`` is the per-slot fingerprint tuple from
        :meth:`_slot_fingerprints` (``'empty'`` for a vacant slot),
        aligned with ``assembly.instances``. :meth:`update_assembly`
        and :meth:`compile_assembly` already hashed those, so they
        pass them in. A caller that omits them hashes via
        ``_live_shape_key``.
        Cache entries whose shape is no longer in the scene are dropped.
        """
        cache = getattr(self, '_undrawn_by_key', None)
        if cache is None:
            cache = {}
            self._undrawn_by_key = cache
        instances = list(assembly_viewport_leaves(assembly))
        if keys is None:
            from kenforma.gpu.hybrid_bvh import _live_shape_key
            resolved = []
            key_cache: dict[int, str] = {}
            for inst in instances:
                part = getattr(inst, 'part', None)
                if part is None:
                    resolved.append('empty')
                    continue
                pid = id(part)
                if pid not in key_cache:
                    key_cache[pid] = _live_shape_key(part)[0]
                resolved.append(key_cache[pid])
            keys = resolved
        live = {key for key in keys if key and key != 'empty'}
        for stale in [key for key in cache if key not in live]:
            del cache[stale]
        gathered = []
        for i, inst in enumerate(instances):
            if i >= len(keys):
                break
            key = keys[i]
            if not key or key == 'empty':
                continue
            notes = cache.get(key) or ()
            if not notes:
                continue
            prefix = getattr(inst, 'name', None) or f'instance{i}'
            for name, kind, reason in notes:
                gathered.append((f'{prefix}.{name}', kind, reason))
        self.last_undrawn = gathered

    @staticmethod
    def _namespace_partdef(raw: str, k: int) -> tuple:
        """Helper-rename ``compile()`` output as ``sdf_partdef_k``.

        Returns ``(text_key, named_body, loft_helpers)``. The text key
        is the body after the ``_polyN`` placeholder pass and before
        the per-k rename — the same share key :meth:`compile_assembly`
        uses. ``seed_`` / ``sdf_loft_`` are renamed only on the named
        body, and the loft preamble functions are removed from it so
        the assembly can emit them once.
        """
        import re as _re
        unnamed = _re.sub(r'\b_poly(\d+)\b', r'_polyPLACEHOLDER_\1', raw)
        unnamed = _re.sub(r'\b_op(\d+)\b', r'_opPLACEHOLDER_\1', unnamed)
        body = unnamed.replace('_polyPLACEHOLDER_', f'_poly_d{k}_')
        body = body.replace('_opPLACEHOLDER_', f'_op_d{k}_')
        body = body.replace(
            'float sdf_scene(vec3 p)', f'float sdf_partdef_{k}(vec3 p)')
        body, helpers = GlslSdfCompiler._strip_loft_helpers(body)
        body = _re.sub(
            r'\b(seed|sdf_loft)_(\w+)', rf'\1_d{k}_\2', body)
        return unnamed, body, helpers

    @staticmethod
    def _strip_loft_helpers(src: str) -> tuple:
        """Drop ``loft_hermite1``, ``loft_hermite2`` and ``loft_ray``.

        ``compile()`` emits them under flags that reset per part, so
        each body would define the same three functions. Calls stay;
        the assembly prepends one copy.
        """
        import re as _re
        names = []
        pieces = []
        cursor = 0
        head = _re.compile(
            r'\b(?:float|vec2)\s+'
            r'(loft_hermite1|loft_hermite2|loft_ray)\s*\(')
        for match in head.finditer(src):
            brace = src.find('{', match.end())
            if brace < 0:
                continue
            depth = 0
            end = brace
            while end < len(src):
                if src[end] == '{':
                    depth += 1
                elif src[end] == '}':
                    depth -= 1
                    if depth == 0:
                        end += 1
                        break
                end += 1
            names.append(match.group(1))
            pieces.append(src[cursor:match.start()])
            cursor = end
        pieces.append(src[cursor:])
        return ''.join(pieces), frozenset(names)

    def _note_loft_helpers(self, helpers) -> None:
        if self._asm_loft_helpers is None:
            self._asm_loft_helpers = set()
        self._asm_loft_helpers.update(helpers)

    def _loft_helper_preamble(self) -> str:
        """One copy of whichever loft helpers the parts actually call."""
        names = self._asm_loft_helpers or ()
        if not names:
            return ''
        from kenforma.ui.gl.loft_sdf import hermite_helpers, ray_helper
        chunks = []
        if 'loft_hermite1' in names or 'loft_hermite2' in names:
            chunks.append(hermite_helpers())
        if 'loft_ray' in names:
            chunks.append(ray_helper())
        return '\n'.join(chunks)

    def _join_partdefs(self, bodies, tail: str) -> str:
        """Bodies plus tail, with the loft preamble in front once."""
        src = '\n'.join(bodies) + '\n' + tail
        pre = self._loft_helper_preamble()
        if pre:
            src = pre + '\n' + src
        return src

    def _splice_partdefs(self, bodies, n_shapes: int, old_n: int,
                         n_instances: int | None = None):
        """Join cached bodies to the last tail, growing the dispatch
        chain when a new unique solid appeared."""
        tail = self._last_tail_glsl
        if n_shapes != old_n:
            old_d = self._shape_dispatch_glsl(old_n, n_instances)
            new_d = self._shape_dispatch_glsl(n_shapes, n_instances)
            if old_d not in tail:
                return None
            tail = tail.replace(old_d, new_d, 1)
        return self._join_partdefs(bodies, tail), tail

    def _apply_rows_and_refit(self, assembly, xforms, slot_shapes, dirty):
        """Rewrite transform rows; refresh the TLAS for this leaf set."""
        return self._apply_rows_and_tlas(
            assembly, xforms, slot_shapes, dirty)

    def _apply_rows_and_tlas(self, assembly, xforms, slot_shapes, dirty):
        """Rewrite transform rows; refit, grow, drop, or SAH-rebuild.

        Same leaf indices: :func:`kenforma.bvh.refit_tlas`. One new
        index: :func:`kenforma.bvh.grow_tlas`. One removed index
        (survivors keep their slots): :func:`kenforma.bvh.drop_tlas_leaf`.
        Anything else — a middle delete that renumbers — is SAH over
        boxes we already have, not a GLSL emit.
        """
        from kenforma.bvh import (
            BVHBuilder, drop_tlas_leaf, grow_tlas, refit_tlas,
        )

        old_nodes = self.last_bvh_nodes or []
        old_leaves = {
            n.part_idx: n.bbox for n in old_nodes if n.part_idx >= 0
        }
        prev_xforms = self._last_world_transforms or []

        new_rows = []
        leaf_bboxes = {}
        n_inst = 0
        for i, inst in enumerate(assembly_viewport_leaves(assembly)):
            T = xforms[i] if i < len(xforms) else None
            if inst.part is None or T is None:
                new_rows.append(None)
                continue
            n_inst += 1
            R = T[:3, :3]
            t = T[:3, 3]
            Ri = R.T
            ti = -Ri @ t
            k = 0 if slot_shapes[i] is None else slot_shapes[i]
            new_rows.append((Ri, ti, k))
            prev_T = prev_xforms[i] if i < len(prev_xforms) else None
            if (i in old_leaves
                    and i not in dirty
                    and not self._transform_changed(prev_T, T)):
                leaf_bboxes[i] = old_leaves[i]
            else:
                leaf_bboxes[i] = self._part_world_bbox(inst.part, T)

        new_idx = set(leaf_bboxes)
        old_idx = set(old_leaves)
        t_bvh = time.perf_counter()
        if not old_nodes:
            bvh_ms = 0.0
        elif new_idx == old_idx:
            self.last_bvh_nodes = refit_tlas(
                old_nodes, {i: leaf_bboxes[i] for i in dirty if i in leaf_bboxes})
            bvh_ms = _elapsed_ms(t_bvh)
        elif (len(new_idx - old_idx) == 1 and old_idx <= new_idx):
            extra = next(iter(new_idx - old_idx))
            nodes = grow_tlas(old_nodes, extra, leaf_bboxes[extra])
            other_dirty = {
                i: leaf_bboxes[i] for i in dirty
                if i != extra and i in leaf_bboxes
            }
            self.last_bvh_nodes = (
                refit_tlas(nodes, other_dirty) if other_dirty else nodes)
            bvh_ms = _elapsed_ms(t_bvh)
        elif (len(old_idx - new_idx) == 1 and new_idx <= old_idx):
            gone = next(iter(old_idx - new_idx))
            nodes = drop_tlas_leaf(old_nodes, gone)
            other_dirty = {
                i: leaf_bboxes[i] for i in dirty if i in leaf_bboxes
            }
            self.last_bvh_nodes = (
                refit_tlas(nodes, other_dirty) if other_dirty else nodes)
            bvh_ms = _elapsed_ms(t_bvh)
        else:
            self.last_bvh_nodes = BVHBuilder().build(
                [(i, bbox) for i, bbox in sorted(leaf_bboxes.items())])
            bvh_ms = _elapsed_ms(t_bvh)

        self.last_instance_transforms = new_rows
        return n_inst, bvh_ms

    @staticmethod
    def _effective_world_transform(inst):
        """The 4x4 ``compile_assembly`` actually uses for a slot.

        Prefers nested ``_world_leaf_transform``, then ``inst.transform``.
        When an unsolved instance still has ``transform == I`` and a
        non-identity ``_initial_transform``, keep the legacy fallback to
        ``_initial_transform``; once ``Assembly.solve()`` sets
        ``inst._pose_solved = True``, a solved identity transform is kept
        as-is instead of reverting to the pre-solve start pose.
        """
        world_leaf = getattr(inst, '_world_leaf_transform', None)
        if world_leaf is not None:
            T = np.array(world_leaf, dtype=float, copy=True)
        else:
            raw = getattr(inst, 'transform', None)
            init_T = getattr(inst, '_initial_transform', None)
            if raw is None:
                T = np.eye(4) if init_T is None else np.array(init_T, dtype=float, copy=True)
            else:
                T = np.array(raw, dtype=float, copy=True)
                if not getattr(inst, '_pose_solved', False) and init_T is not None:
                    eye = np.eye(4)
                    init_arr = np.array(init_T, dtype=float, copy=True)
                    if np.allclose(T, eye, atol=1e-6) and not np.allclose(init_arr, eye, atol=1e-6):
                        T = init_arr
        from kenforma.assembly.explode import apply_explode_translation
        return apply_explode_translation(
            inst, compose_part_pose(T, getattr(inst, 'part', None)))

    @staticmethod
    def _transform_changed(before, after) -> bool:
        if before is None and after is None:
            return False
        if before is None or after is None:
            return True
        return not np.allclose(before, after, atol=1e-6)

    @classmethod
    def _slot_fingerprints(cls, assembly, *, skip_sdf_instances=None):
        """Per-slot shape keys and effective world transforms."""
        from kenforma.gpu.hybrid_bvh import _live_shape_key
        skip_set = frozenset(skip_sdf_instances) if skip_sdf_instances else frozenset()
        keys = []
        xforms = []
        # A thousand instances of one Part would otherwise hash the
        # feature tree a thousand times. Mate-drag keeps the same
        # objects; cache by identity. Clones of one solid share the
        # live key (not a stuffed ``geometry_hash``).
        key_cache: dict[int, str] = {}
        for inst in assembly_viewport_leaves(assembly):
            inst_names = (
                str(getattr(inst, 'name', '')),
                str(getattr(inst, '_viewport_qual_name', '')),
            )
            if inst.part is None or (skip_set and any(n in skip_set for n in inst_names)):
                keys.append('empty')
                xforms.append(None)
            else:
                pid = id(inst.part)
                if pid not in key_cache:
                    key_cache[pid] = _live_shape_key(inst.part)[0]
                keys.append(key_cache[pid])
                xforms.append(cls._effective_world_transform(inst))
        return tuple(keys), xforms

    @staticmethod
    def _lod_cut_for_keys(keys) -> bool:
        """Whether this instance list should emit ``uLodCut``."""
        from kenforma.bvh import lod_cut_wanted
        n = sum(1 for k in keys if k != 'empty')
        return lod_cut_wanted(n)

    def _remember_snapshot(self, keys, xforms) -> None:
        from kenforma.bvh import child_order as _child_order
        self._last_keys = tuple(keys)
        self._last_world_transforms = [
            None if T is None else np.array(T, dtype=float, copy=True)
            for T in xforms
        ]
        self._last_dispatch = dispatch()
        self._last_child_order = _child_order()
        self._last_lod_cut = self._lod_cut_for_keys(keys)
        self._last_bool_cull = self._bool_cull_token()

    def compile_assembly(self, assembly: 'Assembly', *,
                         skip_sdf_instances=None) -> str:
        """
        Compile an assembly using BVH-accelerated SDF evaluation.

        For small assemblies (<= BVH_THRESHOLD parts), falls back to the
        flat union chain (faster for tiny scenes due to BVH overhead).
        For larger assemblies, uses BVH tree traversal O(log N) per step.

        One definition per *distinct* part, not per instance. Each
        instance becomes a one-line sdf_part_N() that applies its inverse
        rigid-body transform and calls the shared definition. The BVH is
        built over the instance bounding boxes in world space.

        R1 stage 1. Before this, `compile(inst.part)` ran once per
        instance and its whole output was pasted in again: the
        starfighter's 13 instances of 4 distinct parts compiled to
        25 403 chars where the distinct parts are 6 380 — a 2.69x
        duplication, and the deck's "shader overflow" exactly. The
        instances differ only by a transform, which is 3 constants.

        R1 stage 1b finished the argument. Three constants per instance
        is still per instance, and at a thousand of them the wrappers
        and the dispatch chain are 312 KB that `glCompileShader` is
        OOM-killed on before a frame exists. Under
        :func:`set_dispatch`'s ``'shape'`` mode the transform becomes a
        texture row and the chain is over distinct *shapes*, so the
        emitted scene stops growing with the instance count altogether:
        a thousand instances of one part emit 1.0004x what thirteen do.
        ``'shape'`` is the default as of 2026-09-09; ``'instance'`` stays
        reachable so the A/B can be re-run. See
        ``docs/gpu-stage1b-dispatch-2026-09-08.md``.
        """
        from kenforma.bvh import BVHBuilder, BVHGlslEmitter, AABB
        from kenforma.gpu.hybrid_bvh import _live_key_batch, _live_shape_key

        t0 = time.perf_counter()
        bvh_build_ms = 0.0
        self._asm_loft_helpers = set()

        parts_glsl    = []
        instance_data = []   # (fn_name, def_name, Ri 3x3, ti 3-vec)
        instance_bboxes = []  # world-space AABB per instance
        shape_of_def  = {}   # 'sdf_partdef_k' → k, for the shape dispatch
        slot_keys: list[str] = []
        slot_xforms: list = []

        # Distinct part definitions, keyed first by the Part object,
        # then by the live feature-tree hash (clones / pinned copies
        # of one solid), then by the compiled text. The identity key
        # catches the usual case (one Part, many PartInstances)
        # without hashing; the live key skips ``compile()`` for
        # distinct objects that are the same solid; the text key
        # still merges two Parts that emit the same field. A stuffed
        # stale ``geometry_hash`` is not a share key — see
        # ``hybrid_bvh._live_shape_key``. One live-key batch covers
        # compile share, undrawn notes, world boxes, and the snapshot
        # so clones are hashed once, not four times.
        defs_by_part: dict = {}
        defs_by_live: dict = {}
        defs_by_text: dict = {}

        skip_set = frozenset(skip_sdf_instances) if skip_sdf_instances else frozenset()
        with _live_key_batch():
            for i, inst in enumerate(assembly_viewport_leaves(assembly)):
                inst_names = (
                    str(getattr(inst, 'name', '')),
                    str(getattr(inst, '_viewport_qual_name', '')),
                )
                if inst.part is None or (skip_set and any(n in skip_set for n in inst_names)):
                    slot_keys.append('empty')
                    slot_xforms.append(None)
                    continue

                fn_name  = f'sdf_part_{i}'
                pid = id(inst.part)
                live_key, _hashed = _live_shape_key(inst.part)
                def_name = defs_by_part.get(pid)
                if def_name is None:
                    def_name = defs_by_live.get(live_key)
                    if def_name is None:
                        # Namespace the per-definition helper functions so
                        # concatenating several parts' GLSL into one shader
                        # does not produce duplicate definitions. Each
                        # part's compile() emits _poly0, _poly1, ... from
                        # zero — without renaming, two parts with polylines
                        # both define _poly0, which is a fragment shader
                        # compile error.
                        #
                        # Keyed by definition rather than by instance now:
                        # two instances of one part share the renaming
                        # because they share the definition.
                        overlay = getattr(self, 'draft_overlay', None)
                        curvature = getattr(self, 'curvature_overlay', None)
                        self.draft_overlay = None
                        self.curvature_overlay = None
                        try:
                            raw = self.compile(inst.part)
                        finally:
                            self.draft_overlay = overlay
                            self.curvature_overlay = curvature
                        self._remember_undrawn(inst.part)
                        text_key, _named, _ = self._namespace_partdef(
                            raw, 0)
                        def_name = defs_by_text.get(text_key)
                        if def_name is None:
                            k = len(defs_by_text)
                            def_name = f'sdf_partdef_{k}'
                            _text_key, body, helpers = self._namespace_partdef(
                                raw, k)
                            parts_glsl.append(body)
                            self._note_loft_helpers(helpers)
                            defs_by_text[text_key] = def_name
                            shape_of_def[def_name] = k
                        defs_by_live[live_key] = def_name
                    defs_by_part[pid] = def_name

                T = self._effective_world_transform(inst)
                slot_keys.append(live_key)
                slot_xforms.append(T)

                R  = T[:3, :3]; t = T[:3, 3]
                Ri = R.T;       ti = -Ri @ t
                instance_data.append((i, fn_name, def_name, Ri, ti))
                instance_bboxes.append((i, inst.part, T))

            self._regather_undrawn(assembly, tuple(slot_keys))
            instance_bboxes = self._world_bboxes_for_instances(instance_bboxes)

        self.last_bvh_nodes = None
        self.last_instance_transforms = self._instance_transform_rows(
            instance_data, shape_of_def)
        if not instance_data:
            # No part to draw. Same empty field as File → New — not
            # the 100 mm placeholder box. A constant 1e9 misses the
            # march (MAX_DIST is 20 m) so the shader never takes the
            # normal, which would be NaN on a flat field.
            src = EMPTY_SCENE_GLSL
            if assembly_viewport_leaves(assembly):
                src += EMPTY_INSTANCE_ID_GLSL
            self.last_sdf_glsl = src
            self._remember_snapshot(tuple(slot_keys), slot_xforms)
            self._clear_blas_cache()
            self._record_compile_stats(
                instance_count=0, distinct_shapes=0, bvh_node_count=0,
                sdf_chars=len(src), compile_ms=_elapsed_ms(t0),
                bvh_build_ms=0.0, rebuilt_shapes=0)
            return src

        shape_mode = dispatch() == 'shape'

        # How a leaf is evaluated, by instance slot. The two dispatch
        # modes differ here and nowhere else: every caller below —
        # the flat union, the flat sdf_instance_id, and the BVH
        # traversal's single dispatch — goes through this one name, so
        # the arms cannot disagree about where an instance's geometry is
        # while agreeing about which instance it is.
        def call(slot: int, fn: str) -> str:
            return f'sdf_instance({slot}, p)' if shape_mode else f'{fn}(p)'

        if shape_mode:
            # ── One branch per distinct shape, transform read as data ──
            n_slots = max(1, len(self.last_instance_transforms or []))
            wrapper_glsl = self._shape_dispatch_glsl(
                len(defs_by_text), n_slots)
        else:
            # ── Emit per-instance wrapper functions ───────────────────────────
            wrapper_lines = []
            for j, (_i, fn, def_name, Ri, ti) in enumerate(instance_data):
                c0 = f'vec3({Ri[0,0]:.6f},{Ri[1,0]:.6f},{Ri[2,0]:.6f})'
                c1 = f'vec3({Ri[0,1]:.6f},{Ri[1,1]:.6f},{Ri[2,1]:.6f})'
                c2 = f'vec3({Ri[0,2]:.6f},{Ri[1,2]:.6f},{Ri[2,2]:.6f})'
                wrapper_lines.append(
                    f'float {fn}(vec3 p) {{'
                    f' vec3 _lp = mat3({c0},{c1},{c2})*p'
                    f' + vec3({ti[0]:.6f},{ti[1]:.6f},{ti[2]:.6f});'
                    f' return {def_name}(_lp); }}'
                )
            wrapper_glsl = '\n'.join(wrapper_lines)

        # ── Choose flat union or BVH ──────────────────────────────────────────
        # sdf_instance_id is flat below the BVH threshold; above it the
        # emitter provides a pruning version. Do not build the O(N)
        # string the BVH path immediately throws away — at 100k that
        # is a megabyte of source that never ships.
        n_inst = len(instance_data)
        if n_inst <= BVH_THRESHOLD:
            # Flat union (faster for tiny assemblies)
            # Simpler flat union — chains sdf_union across all parts.
            # Bug fix: previous version unioned with _fd{j-1} (raw previous
            # part), which caused parts at index 0..N-3 to be dropped from
            # the final scene when N>=3. Now we maintain a running
            # accumulator (cur) and chain it correctly.
            flat_ops = []
            cur = None
            for j, (_i, fn, _dn, _r, _t) in enumerate(instance_data):
                dv = f'_fd{j}'
                # Original slot, not the enumerate index: a part-less
                # instance shifts the list and the material rows do not.
                # matSkipped is the material-texture predicate. A hidden
                # slot contributes 1e9 and its SDF is not the arm taken.
                flat_ops.append(
                    f'    float {dv} = matSkipped({_i}) ? 1e9 : {call(_i, fn)};')
                if cur is None:
                    cur = dv
                else:
                    flat_ops.append(f'    float _fu{j} = sdf_union({cur}, {dv});')
                    cur = f'_fu{j}'
            body  = '\n'.join(flat_ops)
            scene = f'\nfloat sdf_scene(vec3 p) {{\n{body}\n    return {cur};\n}}\n'
            # Flat below the BVH threshold. The flat id walk evaluated
            # every part's full SDF per shaded pixel, which was O(N)
            # sitting beside an O(log N) sdf_scene: the acceleration
            # was real for distance and absent for identity. Tiny
            # scenes stay on this path. The same skip guards the id,
            # or a click names a part the union did not draw.
            id_ops = []
            for j, (_i, fn, def_name, Ri, ti) in enumerate(instance_data):
                id_ops.append(
                    f'    float _di{j} = matSkipped({_i}) ? 1e9 : {call(_i, fn)};')
            # One shape for N=1 and N>1. A hidden slot's distance is
            # 1e9, which does not beat ``_best``, so the id stays -1
            # when every slot is hidden and otherwise names a drawn
            # slot. An early ``return`` inside the ``if`` is not what
            # the CPU field evaluator can run, and the old N=1 path
            # returned 0 even when that slot was the hidden one.
            min_lines = ['    float _best = 1e9; int _id = -1;']
            for j, (_i, _fn, _dn, _r, _t) in enumerate(instance_data):
                min_lines.append(
                    f'    if (_di{j} < _best) {{ _best = _di{j}; _id = {_i}; }}')
            min_lines.append('    return _id;')
            id_body = '\n'.join(id_ops) + '\n' + '\n'.join(min_lines)
            id_fn = f'\nint sdf_instance_id(vec3 p) {{\n{id_body}\n}}\n'
        else:
            # BVH-accelerated
            # Per-part body strings for BVH emitter = just call the wrapper
            # Indexed by the ORIGINAL instance index, not by position in
            # instance_data. The BVH leaves carry that index (it is what
            # instance_bboxes was built with), and _bpt is also what
            # sdf_instance_id now returns — which is what the material and
            # transparency arrays are indexed by, and those are built over
            # every instance, part-less ones included.
            #
            # The two agreed only while no instance had part=None. With
            # one, instance_data shifted down and every leaf dispatched to
            # the wrong part, or past the end of the chain to 1e9 —
            # geometry silently gone. No shipped example has a part-less
            # instance, which is why it never showed.
            n_slots     = max(i for i, *_rest in instance_data) + 1
            part_bodies = ['return 1e9;'] * n_slots
            for i, fn, _dn, _r, _t in instance_data:
                part_bodies[i] = f'return {fn}(p);'
            # R1 stage 1b. In shape mode there is nothing per-instance
            # left for the emitter to unroll: one line replaces the
            # n_slots `_bvh_i` functions and the n_slots-branch chain,
            # and `sdf_instance` above resolves the slot from data. The
            # part-less slot still returns 1e9 — from its NO_SHAPE row
            # rather than from a padded body.
            dispatch_body = 'return sdf_instance(_id, p);' if shape_mode else None
            t_bvh = time.perf_counter()
            nodes   = BVHBuilder().build(instance_bboxes)
            bvh_build_ms = _elapsed_ms(t_bvh)
            # Kept for the caller: the node table is a texture now
            # (kenforma/gpu/bvh_texture.py), so whoever compiled the
            # scene has to upload the same nodes the emitted traversal
            # will index. Returning them through the compiler keeps the
            # two from being built twice and drifting.
            self.last_bvh_nodes = nodes
            emitter = BVHGlslEmitter(nodes, part_bodies,
                                     dispatch_body=dispatch_body)
            bvh_pre, scene = emitter.emit()
            # wrapper_glsl (sdf_part_N, or the shape dispatch) must come
            # BEFORE bvh_pre — _bvh_N calls the wrappers, and _bvh_dispatch
            # calls sdf_instance.
            wrapper_glsl = wrapper_glsl + '\n' + bvh_pre
            scene = '\n' + scene + '\n'
            # ...and sdf_instance_id after the arrays bvh_pre declares.
            id_fn = emitter.emit_instance_id()

        tail = wrapper_glsl + scene + id_fn
        src = self._join_partdefs(parts_glsl, tail)
        self.last_sdf_glsl = src
        keys = tuple(slot_keys)
        self._remember_snapshot(keys, slot_xforms)
        self._remember_blas(assembly, keys, parts_glsl, tail)
        self._record_compile_stats(
            instance_count=n_inst,
            distinct_shapes=len(defs_by_text),
            bvh_node_count=len(self.last_bvh_nodes or ()),
            sdf_chars=len(src),
            compile_ms=_elapsed_ms(t0),
            bvh_build_ms=bvh_build_ms,
            rebuilt_shapes=len(defs_by_text))
        return src

    def _remember_blas(self, assembly, keys, parts_glsl, tail):
        """Snapshot BLAS bodies so the next solid edit can splice.

        Shape indices come from the transform rows the emit loop just
        wrote — the same k ``sdf_instance`` will read.
        """
        key_to_k: dict[str, int] = {}
        slot_shapes = []
        rows = self.last_instance_transforms or []
        for i, inst in enumerate(assembly_viewport_leaves(assembly)):
            if inst.part is None:
                slot_shapes.append(None)
                continue
            if i < len(rows) and rows[i] is not None:
                shape_k = rows[i][2]
            else:
                shape_k = 0
            slot_shapes.append(shape_k)
            key_to_k[keys[i]] = shape_k
        self._last_blas_bodies = list(parts_glsl)
        self._last_tail_glsl = tail
        self._last_slot_shapes = tuple(slot_shapes)
        self._last_key_to_shape = key_to_k

    def _clear_blas_cache(self) -> None:
        self._last_blas_bodies = None
        self._last_tail_glsl = None
        self._last_slot_shapes = None
        self._last_key_to_shape = None
        self._asm_loft_helpers = None

    def _record_compile_stats(self, *, instance_count, distinct_shapes,
                              bvh_node_count, sdf_chars, compile_ms,
                              bvh_build_ms, update=None, emitted=None,
                              rebuilt_shapes=None):
        from kenforma.bvh import child_order as _child_order
        from kenforma.gpu.shape_match import REBUILD
        kind = REBUILD if update is None else update
        did_emit = True if emitted is None else emitted
        if rebuilt_shapes is None:
            rebuilt_shapes = distinct_shapes if did_emit else 0
        self.last_compile_stats = AssemblyCompileStats(
            instance_count=instance_count,
            distinct_shapes=distinct_shapes,
            bvh_node_count=bvh_node_count,
            sdf_chars=sdf_chars,
            compile_ms=compile_ms,
            bvh_build_ms=bvh_build_ms,
            dispatch=dispatch(),
            child_order=_child_order(),
            update=kind,
            emitted=did_emit,
            rebuilt_shapes=rebuilt_shapes,
        )

    @staticmethod
    def _instance_transform_rows(instance_data, shape_of_def):
        """Rows for :func:`kenforma.gpu.transform_texture.pack_transforms`.

        One entry per instance *slot*, not per entry in
        ``instance_data`` — the slot is what the BVH leaves carry, what
        ``sdf_instance_id`` returns and what the material rows are
        indexed by, and a part-less instance makes those two numbers
        differ. The padding here is None, which packs to ``NO_SHAPE``, so
        such a slot contributes nothing rather than borrowing the next
        instance's shape.

        Built in both dispatch modes. It costs a list at compile time,
        and it means the viewport has one upload path rather than one
        per mode — the arrangement that let the node table and the
        traversal drift apart is exactly the one where the data is
        rebuilt somewhere else.
        """
        if not instance_data:
            return []
        n_slots = max(i for i, *_rest in instance_data) + 1
        rows = [None] * n_slots
        for i, _fn, def_name, Ri, ti in instance_data:
            rows[i] = (Ri, ti, shape_of_def[def_name])
        return rows

    @staticmethod
    def _shape_dispatch_glsl(n_shapes: int,
                             n_instances: int | None = None) -> str:
        """``sdf_instance(int, vec3)`` — the shape chain and its texture.

        The whole of R1 stage 1b's emitted change. What it replaces is
        one ``sdf_part_N`` per instance; what it emits is one branch per
        *distinct shape*, and the transform arrives as data.

        The chain is still unrolled, because GLSL 3.3 has no function
        pointers — so an assembly of a thousand genuinely different parts
        walks back into the same compile wall at the same place. Nothing
        shipped is near that (the starfighter is four), and it is written
        down here rather than discovered later.

        Written as an ``else if`` chain assigning to ``_d`` rather than
        as early returns, for one reason: ``kenforma.gpu.glsl_eval``
        refuses a ``return`` inside a branch, and that is what lets the
        two dispatch modes be compared *numerically, in the cloud tier*,
        against the same points — the check that a wrong transform would
        otherwise fail silently by putting geometry somewhere plausible.
        The chain short-circuits at run time exactly as early returns
        would, so the GPU pays nothing for it; a slot with no part
        matches no branch and keeps ``_d``'s 1e9, which is what the
        instance path's padded body returned.
        """
        from kenforma.gpu.transform_texture import transform_fetch_glsl

        lines = [transform_fetch_glsl(n_instances=n_instances),
                 'float sdf_instance(int _id, vec3 p) {',
                 '    vec3 _lp = xfRot(_id)*p + xfOffset(_id);',
                 '    int _k = xfShape(_id);',
                 '    float _d = 1e9;']
        for k in range(n_shapes):
            lead = '    if' if k == 0 else '    else if'
            lines.append(f'{lead} (_k == {k}) {{ _d = sdf_partdef_{k}(_lp); }}')
        lines.append('    return _d;')
        lines.append('}')
        return '\n'.join(lines)

    def _extrude_axis_span(self, part, feature, sk, sk_ref, depth):
        """World-axis throw of an extrude, including ``offset_plane``.

        XY extrudes along Z, XZ along Y, YZ along X. The solid pad
        emitter ignores ``symmetric`` (#2727) and draws
        ``[plane, plane + sign·d]``. A mid-plane pad is
        ``[plane − d/2, plane + d/2]``. Two-sided ``depth_1`` /
        ``depth_2`` is ``[plane − sign·d2, plane + sign·d1]``, matching
        STEP. The AABB is the union of both so the BVH leaf covers
        the field that ships and the solid that STEP builds.
        """
        depth_f = float(depth) if depth is not None else 0.0
        plane_name = self._sketch_plane_of(part, sk) if sk else 'XY'
        axis = {'XZ': 'y', 'YZ': 'x'}.get(plane_name, 'z')
        sk_name = sk_ref if isinstance(sk_ref, str) else getattr(sk, 'name', '')
        plane = self._loft_section_offset(part, sk, sk_name) if sk else 0.0
        ext_dir = str((feature.params or {}).get('direction', '+Z') or '+Z')
        sign = -1.0 if ext_dir.startswith('-') else 1.0
        params = feature.params or {}
        if params.get('depth_1_si') is not None or params.get('depth_2_si') is not None:
            plane, depth_f = self._two_sided_plane_and_depth(
                params, plane, sign, depth_f)
            ends = [plane, plane + sign * depth_f]
            return axis, min(ends), max(ends)
        ends = [plane, plane + sign * depth_f]
        if params.get('symmetric'):
            # Union with the mid-plane throw the emitter does not draw (#2727).
            half = 0.5 * depth_f
            ends.extend([plane - half, plane + half])
        return axis, min(ends), max(ends)

    @staticmethod
    def _z_emitter_profile(sk):
        """Circle, ring, or ellipse only — the Z-axis ``sdf_*_z`` host.

        Off XY those profiles are undrawn unless a fillet / chamfer
        falls through; the emitter is still ``sdf_cylinder_z`` /
        ``sdf_ellipse_z`` at ``(cx, cy, cz)`` (#3277 A3).
        """
        if sk is None:
            return False
        if (_profile_lines(sk) or getattr(sk, '_polylines', {})
                or getattr(sk, '_arcs', {}) or getattr(sk, '_curves', {})):
            return False
        return bool(getattr(sk, '_circles', {})) or bool(
            getattr(sk, '_ellipses', {}))

    @staticmethod
    def _add_axis_span(xs, ys, zs, axis, lo, hi):
        if axis == 'x':
            xs += [lo, hi]
        elif axis == 'y':
            ys += [lo, hi]
        else:
            zs += [lo, hi]

    @staticmethod
    def _add_profile_xy(xs, ys, zs, plane_name, pxs, pys):
        """Sketch (x, y) into world axes for XY / XZ / YZ."""
        if not pxs:
            return
        if plane_name == 'XZ':
            xs += pxs
            zs += pys
        elif plane_name == 'YZ':
            ys += pxs
            zs += pys
        else:
            xs += pxs
            ys += pys

    def _profile_xy_lists(self, sk):
        """Sketch-plane x/y extents, including off-centre circles."""
        pxs, pys = [], []
        for circ in getattr(sk, '_circles', {}).values():
            r = float(circ.radius)
            pxs += [float(circ.center.x) - r, float(circ.center.x) + r]
            pys += [float(circ.center.y) - r, float(circ.center.y) + r]
        for pl in getattr(sk, '_polylines', {}).values():
            xmn, ymn, xmx, ymx = pl.bounding_box_si()
            pxs += [xmn, xmx]
            pys += [ymn, ymx]
        for pt in getattr(sk, '_points', {}).values():
            if getattr(pt, 'name', '') != 'origin':
                pxs.append(float(pt.x))
                pys.append(float(pt.y))
        return pxs, pys

    def _seed_world_corners(self, plane_name, pxs, pys, axis, a0, a1):
        """Eight corners of a profile × extrude-span box, in world."""
        corners = []
        for u in (min(pxs), max(pxs)):
            for v in (min(pys), max(pys)):
                for a in (a0, a1):
                    if plane_name == 'XZ':
                        corners.append((u, a, v) if axis == 'y' else (u, 0.0, v))
                    elif plane_name == 'YZ':
                        corners.append((a, u, v) if axis == 'x' else (0.0, u, v))
                    else:
                        corners.append((u, v, a) if axis == 'z' else (u, v, 0.0))
        return corners

    def _part_local_extents(self, part):
        """Local-space AABB extents of ``part`` (no transform, no margin).

        The feature walk is independent of placement. A 100k grid of
        one solid used to repeat it per instance; compile caches this
        per shape fingerprint (after collapsing ``id(part)``) for
        the batch in :meth:`_world_bboxes_for_instances`.

        An extrude on ``offset_plane`` must use that plane's offset
        as the throw base — the same number ``compile`` already
        writes into the seed. Taking only ``[0, depth]`` clipped
        the micro-turbojet shaft's BVH leaf / brick grid at the
        longest single disk (38 mm) while the solid runs 132 mm
        (#3270). XZ / YZ use the plane normal (#3279). Off-XY
        circle / ring / ellipse hosts that still emit
        ``sdf_cylinder_z`` / ``sdf_ellipse_z`` also union that
        Z-axis box so the field is covered (#3277 A3).
        """
        xs, ys, zs = [], [], []
        sketch_map = {f.name: f.params.get('sketch')
                      for f in part.features
                      if f.kind in PROFILE_SKETCH_KINDS
                      and 'sketch' in f.params}
        from kenforma.geometry.sketch_frame import placed_sketch_frame
        for f in part.active_features:
            if f.kind in ('extrude', 'cut_extrude'):
                sk_ref = f.params.get('sketch')
                sk = sketch_map.get(sk_ref) if isinstance(sk_ref, str) else sk_ref
                depth = f.params.get('depth_si', 0.05)
                sketch_name = (sk_ref if isinstance(sk_ref, str)
                               else getattr(sk, 'name', None))
                # Ahead of principal-plane span logic (#3277): a framed
                # plane's offset is not a world-Z plane_offset.
                if _sketch_placement(part, sketch_name):
                    feature = _sketch_feature_for(part, sk_ref)
                    frame = placed_sketch_frame(
                        (feature.params or {}).get('plane_obj')
                        if feature is not None else None)
                    if frame is not None:
                        box = _sketch_uv_bbox(sk)
                        if box is not None:
                            u0, u1, v0, v1 = box
                            sign = _extrude_along_normal(
                                f.params.get('direction', '+Z'),
                                frame.normal)
                            w0, w1 = self._two_sided_w_span(
                                f.params, sign, depth)
                            for u in (u0, u1):
                                for v in (v0, v1):
                                    for w in (w0, w1):
                                        x, y, z = _frame_point(
                                            frame, u, v, w)
                                        xs.append(x)
                                        ys.append(y)
                                        zs.append(z)
                        continue
                plane_name = self._sketch_plane_of(part, sk) if sk else 'XY'
                if sk:
                    pxs, pys = self._profile_xy_lists(sk)
                    self._add_profile_xy(xs, ys, zs, plane_name, pxs, pys)
                if f.kind == 'extrude':
                    axis, lo, hi = self._extrude_axis_span(
                        part, f, sk, sk_ref, depth)
                    self._add_axis_span(xs, ys, zs, axis, lo, hi)
                    # Off-XY circle / ring / ellipse still take the
                    # Z-emitter (sdf_cylinder_z / sdf_ellipse_z) when
                    # a host rounding falls through. Union that box
                    # so the leaf covers the field, not only CAD.
                    if (plane_name != 'XY' and sk
                            and self._z_emitter_profile(sk)):
                        xs += pxs
                        ys += pys
                        self._add_axis_span(xs, ys, zs, 'z', lo, hi)
            elif f.kind == 'pattern_circular':
                # Copies of a seed around Z (or X/Y) sit outside the
                # seed's own AABB. Without this, a 4-vane hub or an
                # XZ pad ring clips the camera to the seed alone.
                feat_ref = f.params.get('feature')
                seed = next((sf for sf in part.features
                             if sf.name == feat_ref), None)
                if seed is None:
                    continue
                if seed.kind == 'loft':
                    from kenforma.ui.gl.loft_sdf import rotated_loft_aabb
                    box = rotated_loft_aabb(part, f, seed)
                    if box is not None:
                        (x0, y0, z0), (x1, y1, z1) = box
                        xs += [x0, x1]
                        ys += [y0, y1]
                        zs += [z0, z1]
                    continue
                sk_ref = (seed.params or {}).get('sketch')
                sk = sketch_map.get(sk_ref) if isinstance(sk_ref, str) else sk_ref
                if sk is None:
                    continue
                seed_name = (sk_ref if isinstance(sk_ref, str)
                             else getattr(sk, 'name', None))
                # Placed seed: the extrude branch already added the
                # eight frame corners. Copies are noticed, not drawn.
                if _sketch_placement(part, seed_name):
                    continue
                cxs, cys = self._profile_xy_lists(sk)
                if not cxs:
                    continue
                depth = float((seed.params or {}).get('depth_si') or 0.05)
                plane = self._sketch_plane_of(part, sk)
                if seed.kind == 'extrude':
                    throw_axis, a0, a1 = self._extrude_axis_span(
                        part, seed, sk, sk_ref, depth)
                else:
                    throw_axis, a0, a1 = 'z', 0.0, depth
                count = int(f.params.get('count') or 1)
                axis_name = self._pattern_axis_name(
                    f.params.get('axis'), f.params)
                from kenforma.geometry._propagation import circular_pattern_axis
                resolved = circular_pattern_axis(f.params)
                ox, oy, oz = (
                    resolved[0] if resolved is not None
                    else (0.0, 0.0, 0.0))
                axis_dir = resolved[1] if resolved is not None else None
                # Seed box in world (profile × throw), then rotate.
                corners = self._seed_world_corners(
                    plane, cxs, cys, throw_axis, a0, a1)
                step = (2.0 * math.pi / count) if count else 0.0
                for i in range(count):
                    ang = step * i
                    ca, sa = math.cos(ang), math.sin(ang)
                    for x, y, z in corners:
                        px, py, pz = x - ox, y - oy, z - oz
                        if axis_name == 'CUSTOM' and axis_dir is not None:
                            ux, uy, uz = axis_dir
                            mag = (ux * ux + uy * uy + uz * uz) ** 0.5
                            if mag < 1e-15:
                                ux, uy, uz = 0.0, 0.0, 1.0
                            else:
                                ux, uy, uz = ux / mag, uy / mag, uz / mag
                            dot = px * ux + py * uy + pz * uz
                            cx = uy * pz - uz * py
                            cy = uz * px - ux * pz
                            cz = ux * py - uy * px
                            xr = ox + px * ca + cx * sa + ux * dot * (1.0 - ca)
                            yr = oy + py * ca + cy * sa + uy * dot * (1.0 - ca)
                            zr = oz + pz * ca + cz * sa + uz * dot * (1.0 - ca)
                        elif axis_name == 'Y':
                            xr, yr, zr = (
                                ox + ca * px + sa * pz, y,
                                oz + -sa * px + ca * pz)
                        elif axis_name == 'X':
                            xr, yr, zr = (
                                x, oy + ca * py - sa * pz,
                                oz + sa * py + ca * pz)
                        else:
                            xr, yr, zr = (
                                ox + ca * px - sa * py,
                                oy + sa * px + ca * py, z)
                        xs.append(xr)
                        ys.append(yr)
                        zs.append(zr)
            elif f.kind == 'sweep':
                r = max(f.params.get('r_start', 0.05), f.params.get('r_end', 0.05))
                has_spine = bool((f.params or {}).get('spine'))
                seed = self._sweep_torus_seed(f, part, sketch_map) if has_spine else None
                pipe = None if seed is not None or not has_spine else (
                    self._sweep_pipe_seed(f, part, sketch_map))
                mixed = None if seed is not None or pipe is not None or not has_spine else (
                    self._sweep_mixed_seed(f, part, sketch_map))
                if seed is not None:
                    cx, cy, cz, R, rr, perm, *_ = seed
                    extent = R + rr
                    if perm == 'Z':
                        xs += [cx - extent, cx + extent]
                        ys += [cy - extent, cy + extent]
                        zs += [cz - rr, cz + rr]
                    elif perm == 'Y':
                        xs += [cx - extent, cx + extent]
                        ys += [cy - rr, cy + rr]
                        zs += [cz - extent, cz + extent]
                    else:
                        xs += [cx - rr, cx + rr]
                        ys += [cy - extent, cy + extent]
                        zs += [cz - extent, cz + extent]
                elif pipe is not None:
                    stations, radii = pipe
                    for (px, py, pz), rr in zip(stations, radii):
                        xs += [px - rr, px + rr]
                        ys += [py - rr, py + rr]
                        zs += [pz - rr, pz + rr]
                elif mixed is not None:
                    segments, seeds = mixed
                    for a, b, r1, r2 in segments:
                        rr = max(r1, r2)
                        for px, py, pz in (a, b):
                            xs += [px - rr, px + rr]
                            ys += [py - rr, py + rr]
                            zs += [pz - rr, pz + rr]
                    for tseed in seeds:
                        cx, cy, cz, R, rr, perm, *_ = tseed
                        extent = R + rr
                        if perm == 'Z':
                            xs += [cx - extent, cx + extent]
                            ys += [cy - extent, cy + extent]
                            zs += [cz - rr, cz + rr]
                        elif perm == 'Y':
                            xs += [cx - extent, cx + extent]
                            ys += [cy - rr, cy + rr]
                            zs += [cz - extent, cz + extent]
                        else:
                            xs += [cx - rr, cx + rr]
                            ys += [cy - extent, cy + extent]
                            zs += [cz - extent, cz + extent]
                else:
                    xs += [-r, r]; ys += [-r, r]
                    zs += [0.0, f.params.get('length_si', 0.05)]
                    spine_name = (f.params or {}).get('spine')
                    if spine_name:
                        sk = sketch_map.get(spine_name)
                        if sk is not None:
                            for pt in getattr(sk, '_points', {}).values():
                                xs.append(float(pt.x) + r)
                                xs.append(float(pt.x) - r)
                                ys.append(float(pt.y) + r)
                                ys.append(float(pt.y) - r)
                            zs += [-r, r]
            elif f.kind == 'loft':
                from kenforma.ui.gl.loft_sdf import (
                    MARCH_BAND_M, loft_world_corners,
                )
                corners, kappa = loft_world_corners(part, f)
                margin = kappa + MARCH_BAND_M
                for x, y, z in corners:
                    xs += [x - margin, x + margin]
                    ys += [y - margin, y + margin]
                    zs += [z - margin, z + margin]
            elif f.kind == 'revolve':
                sk_ref = f.params.get('sketch')
                sk = sketch_map.get(sk_ref) if isinstance(sk_ref, str) else sk_ref
                if sk:
                    for pl in getattr(sk, '_polylines', {}).values():
                        pts = pl.points_si
                        r = max(p[0] for p in pts)
                        xs += [-r, r]; ys += [-r, r]
                        zs += [min(p[1] for p in pts), max(p[1] for p in pts)]
                    for circ in getattr(sk, '_circles', {}).values():
                        rout = abs(float(circ.center.x)) + float(circ.radius)
                        z0 = float(circ.center.y)
                        r = float(circ.radius)
                        xs += [-rout, rout]; ys += [-rout, rout]
                        zs += [z0 - r, z0 + r]
            elif f.kind == 'import_step':
                from kenforma.geometry.step_import import imported_node_bbox_si
                box = imported_node_bbox_si(part, f)
                if box is not None:
                    (x0, y0, z0), (x1, y1, z1) = box
                    xs += [x0, x1]
                    ys += [y0, y1]
                    zs += [z0, z1]
            elif f.kind == 'import_iges':
                from kenforma.geometry.iges_import import (
                    imported_iges_node_bbox_si,
                )
                box = imported_iges_node_bbox_si(part, f)
                if box is not None:
                    (x0, y0, z0), (x1, y1, z1) = box
                    xs += [x0, x1]
                    ys += [y0, y1]
                    zs += [z0, z1]

        # A featureless Part, or a rebuild with no solid, draws
        # nothing (the empty field above). The ±0.05 floor below is
        # a 100 mm × 100 mm × 50 mm box, and it used to wrap that
        # empty part too — a phantom in the BVH and in Fit. A point
        # box lets the 5 mm world margin stay finite without
        # inventing a cube.
        #
        # The floor stays when the part has an active solid the
        # walker did not measure. That is the skipped-seed
        # population, which still emits
        # ``sdf_box(p, vec3(0.05, 0.05, 0.05))`` so the seed is
        # visible; the camera and the BVH have to enclose it.
        # Same predicate as the 1e9 branch in compile:
        # featureless, or no active solid.
        from kenforma.part.active import has_active_solid
        if not xs and not ys and not zs and (
                part_is_featureless(part) or not has_active_solid(part)):
            return (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
        if not xs: xs = [-0.05, 0.05]
        if not ys: ys = [-0.05, 0.05]
        if not zs: zs = [0.0, 0.05]
        return (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))

    @staticmethod
    def _world_aabb_from_extents(extents, transform):
        """World AABB of local extents under a 4x4, plus the 10% margin."""
        from kenforma.gpu.hybrid_bvh import _world_aabb_from_extents
        return _world_aabb_from_extents(extents, transform)

    @staticmethod
    def _world_aabb_bounds_from_extents(extents, transforms):
        """Vectorized :meth:`_world_aabb_from_extents` for one solid.

        ``transforms`` is ``(N, 4, 4)``. Returns ``(mins, maxs)`` each
        ``(N, 3)`` — same 8-corner transform and 10% world margin.
        """
        from kenforma.gpu.hybrid_bvh import _world_aabb_bounds_from_extents
        return _world_aabb_bounds_from_extents(extents, transforms)

    def _world_bboxes_for_instances(self, jobs):
        """World AABBs for ``(slot, part, transform)`` rows.

        One feature walk per distinct shape fingerprint (after
        collapsing ``id(part)``), then a numpy corner transform per
        shared solid. Same boxes as calling
        :meth:`_part_world_bbox` per row.
        """
        from kenforma.gpu.hybrid_bvh import _world_boxes_for_jobs
        return _world_boxes_for_jobs(jobs, self._part_local_extents)

    def _part_world_bbox(self, part, transform):
        """Estimate world-space AABB for a part given its 4x4 transform."""
        return self._world_aabb_from_extents(
            self._part_local_extents(part), transform)


def _emit_rib_feature(compiler, feature, part, sketch_map, ops, preamble,
                      nv, current_var):
    """FeatureSpec ``sdf_emit`` entry point for ``kind='rib'``."""
    return compiler._emit_rib(
        feature, part, sketch_map, ops, preamble, nv, current_var)

