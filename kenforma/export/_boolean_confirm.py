"""Inclusion Common confirm: AABB clip, then Common.

``FeatureEvaluator`` mixes this in. Cheap True still skips Common
for an inconclusive probe. One or more smaller operands take
the cheap skip only when added volume is conserved
(``V(result) − V(base)`` vs ``Σ(V(copy) − V(copy ∩ base))``
within ``_FUSE_VOLUME_GATE_REL``). Copies that share volume are
fused once and compared as a group, so sibling overlap does
not double-count. A mismatch does not refuse here: it skips
cheap samples and falls back to Common, which still uses the
5 % retained-volume floor (#3430 / KR-A B1, Lead 2). A failed
group Fuse, group-vs-base Common, or per-copy cap Common is
the same mismatch (#3463 / KR-A B1): dense AABB-axis samples
miss a 1.5 mm off-line slot and accepted up to 64.6 % loss
on that path. Cheap False/None calls
``_inclusion_retained_volume``. Clip the result to the operand
AddOptimal AABB when that box does not already contain the
result. A clip whose volume is already under ``drop_tol`` cannot
contain the operand — that volume is an upper bound, so the
second Common is skipped. Otherwise fall through to Common of
the (clipped) result and the operand.

There is no face-product drop. A valid fuse is never refused
because a heuristic said so. ``_inclusion_common_heavy`` is
a face-product predicate (``> 200``). It does not refuse.
A heavy pair may skip Common only when
``_heavy_cheap_accept`` holds: COM IN the result, COM OUT
of the pre-fuse base, every operand vertex IN or ON the
result, interior and face-inset samples IN the result,
and the operand AABB inside the result. Otherwise the
cheap path falls through to Common. Vertex+COM+AABB is
not inclusion: a skin patch that touches no vertex still
reaches Common.

A vertex that is already a vertex of the result is ON.
``_heavy_cheap_accept`` looks those up in the result
vertex-key set (same 1e-6 mm rounding as
``_compute_raw_vertices``) and only classifies the rest.
That is not a COM-only accept: unmatched vertices still
have to classify IN or ON.

``_fuse_tool_overlap`` is keyed to the hub (volume, COM,
AABB) at the one-tool seed fuse. Unique-growth skip of
per-clone inclusion fires only when that recorded hub is
rotationally symmetric about the pattern axis, so copies
share the seed overlap. The pattern fuse's largest
operand is hub+seed; skip then also requires its volume
to be hub plus unique seed. A stale record, a different
hub, or an offset hub falls back to the per-blade check.
Arithmetic ``growth ≥ Σ(V − overlap)`` alone is not a
proof.
"""

from __future__ import annotations

import math


#: Pad (mm) on the operand AddOptimal box used to clip the
#: result before inclusion Common. Larger than bbox slack so
#: a tight box does not shave the operand; small versus any
#: real drop. The 5 % retained-volume floor is unchanged.
_FUSE_CLIP_PAD_MM = 0.05

#: Face-product mark. Not a refuse. A 144-face pattern-of-pattern
#: fuse times a 3-face pipe is over this; hub+4 guided blades
#: is 19×3 and is not. Restoring ``return 0.0`` when heavy is
#: the old drop-cap mutant.
_FUSE_INCLUSION_COMMON_FACE_CAP = 200

#: Inclusive linspace count along each operand AABB axis through
#: the COM. Used on the 1-operand cheap-True branch (a concave
#: groove). Spacing is span/(N-1): on a 25 mm blade that is
#: 25/15 = 1.67 mm, which is 6.7 % of the span, not under the
#: 5 % retained-volume floor. A 1.5 mm (6 %) slot between
#: samples is invisible to these lines. Two or more copies use
#: the volume-conservation gate; a failed group or per-copy
#: cap probe is Common-only (#3463 / KR-A B1), not this
#: sample net.
_DENSE_INCLUSION_AXIS_COUNT = 16

#: AABB overlap slack for sibling-copy identity (same magnitude as
#: ``_FUSE_BBOX_TOL_MM``). Overlap makes expected-added overcount.
_FUSE_ADDED_BBOX_EPS_MM = 1e-4

#: Relative |shortfall| / |V(result)| allowed before a copy
#: fuse may skip inclusion. Tighter than the 5 % Common floor so
#: a 6 % off-line slot falls back. Floor is ``_boolean_volume_tol``.
_FUSE_VOLUME_GATE_REL = 1e-6

#: Sibling Common below this (mm³) is a shared face/edge, not
#: volumetric overlap. Touching copies must still take the gate
#: (KR-A B2 / Lead 2 (a)).
_FUSE_SIBLING_VOL_EPS_MM3 = 1e-3

#: Failed group Fuse / Common, or a failed per-copy cap Common.
#: Treated as a volume mismatch so the caller skips cheap
#: samples and runs inclusion Common. ``None`` used to keep
#: Round 1 dense lines, which miss a 1.5 mm off-line slot
#: (#3463 / KR-A B1).
_FUSE_GROUP_PROBE_FAILED = float('inf')


def _confirm_face_count(shape) -> int:
    """Distinct faces on ``shape``, or 0."""
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    if shape is None or getattr(shape, 'IsNull', lambda: True)():
        return 0
    seen = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        seen.Add(walk.Current())
        walk.Next()
    return seen.Size()


def _confirm_box_solid(origin, dx, dy, dz):
    """``BRepPrimAPI_MakeBox`` of an AABB, or None."""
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


def _raw_fuse_solid(a, b):
    """``BRepAlgoAPI_Fuse`` of two shapes, or None. No validation."""
    if a is None or b is None:
        return None
    try:
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse
    except ImportError:
        return None
    try:
        op = BRepAlgoAPI_Fuse(a, b)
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


def _aabbs_overlap(a, b, eps=_FUSE_ADDED_BBOX_EPS_MM) -> bool:
    """True when two ``(xmin, ymin, zmin, xmax, ymax, zmax)`` boxes overlap."""
    if a is None or b is None:
        return True
    ax0, ay0, az0, ax1, ay1, az1 = a
    bx0, by0, bz0, bx1, by1, bz1 = b
    return not (
        ax1 < bx0 - eps or bx1 < ax0 - eps
        or ay1 < by0 - eps or by1 < ay0 - eps
        or az1 < bz0 - eps or bz1 < az0 - eps
    )


class BooleanConfirm:
    """AABB-clip for fuse inclusion Common. Never refuses on a budget."""

    #: Last one-tool fuse overlap, or None. Tuple is
    #: ``(overlap_mm3, tool_vol, hub_key)``. ``hub_key`` is the
    #: hub fingerprint (volume, COM, AABB) or None. Cleared at
    #: the start of ``evaluate``. Never reused across hubs.
    _fuse_tool_overlap = None

    def _common_volume(self, a, b):
        """Volume of Common(a, b) in mm³, or None if the probe failed."""
        common = self._raw_common(
            self._copy_brep_solid(a), self._copy_brep_solid(b))
        if common is None:
            return None
        return self._solid_volume(common)

    def _siblings_share_volume(self, smalls, boxes, small_vols) -> bool:
        """True when two copies share Common volume above the touch floor.

        AABB overlap or a shared face is not enough: a linear row of
        touching pads must still take the volume gate (Lead 2 (a)).
        A failed sibling Common is treated as overlap (inconclusive).
        """
        for i, left in enumerate(boxes):
            for j in range(i + 1, len(boxes)):
                if not _aabbs_overlap(left, boxes[j]):
                    continue
                cap = self._common_volume(smalls[i], smalls[j])
                if cap is None:
                    return True
                floor = max(
                    _FUSE_SIBLING_VOL_EPS_MM3,
                    _FUSE_VOLUME_GATE_REL * min(small_vols[i], small_vols[j]),
                )
                if cap > floor:
                    return True
        return False

    def _fuse_copy_group(self, smalls):
        """Fuse tool copies once, or None. Copies first; no inclusion."""
        if not smalls:
            return None
        try:
            union = self._copy_brep_solid(smalls[0])
        except Exception:
            return None
        if union is None:
            return None
        for op in smalls[1:]:
            try:
                nxt = self._copy_brep_solid(op)
            except Exception:
                return None
            if nxt is None:
                return None
            union = _raw_fuse_solid(union, nxt)
            if union is None:
                return None
        return union

    def _union_added_volume_shortfall(self, result, base, smalls):
        """``V(Fuse(copies)) − V(Fuse(copies) ∩ base)`` vs added.

        Lead 2 A1: overlapping copies double-count in the per-copy
        sum. One Fuse of the group, then one Common with ``base``,
        is the expected added volume. A failed group Fuse or
        Common is ``_FUSE_GROUP_PROBE_FAILED`` (a mismatch), not
        ``None``: dense AABB-axis samples miss a 1.5 mm off-line
        slot and accepted 18.4–64.6 % loss (#3463 / KR-A S1).
        """
        union = self._fuse_copy_group(smalls)
        if union is None:
            return _FUSE_GROUP_PROBE_FAILED
        union_vol = self._cached_solid_volume(union)
        cap = 0.0
        if _aabbs_overlap(
                self._bbox_corners_mm(union), self._bbox_corners_mm(base)):
            cap = self._common_volume(union, base)
            if cap is None:
                return _FUSE_GROUP_PROBE_FAILED
        expected = union_vol - cap
        actual = (
            self._cached_solid_volume(result)
            - self._cached_solid_volume(base)
        )
        return expected - actual

    def _added_volume_shortfall(self, result, base, smalls, small_vols):
        """``Σ(V(op) − V(op ∩ base)) − (V(result) − V(base))``.

        Each copy's cap is its own Common with ``base`` (KR-A B3 /
        Lead 2 (b)): reusing one cap across different tools accepted
        a 30 % loss equal to that error. AABB miss is cap 0. Sibling
        volumetric overlap uses ``_union_added_volume_shortfall``
        (Lead 2 A1); a failed group Fuse is a mismatch (#3463).
        A failed per-copy cap Common is the same mismatch
        (KR-A B1 / #3474): dense lines miss a 1.5 mm slot and
        accepted 6–64.6 % loss. Touching faces are not overlap.
        """
        boxes = [self._bbox_corners_mm(op) for op in smalls]
        if self._siblings_share_volume(smalls, boxes, small_vols):
            return self._union_added_volume_shortfall(result, base, smalls)
        base_box = self._bbox_corners_mm(base)
        expected = 0.0
        for op, vol, box in zip(smalls, small_vols, boxes):
            if not _aabbs_overlap(box, base_box):
                cap = 0.0
            else:
                cap = self._common_volume(op, base)
                if cap is None:
                    return _FUSE_GROUP_PROBE_FAILED
            expected += vol - cap
        actual = (
            self._cached_solid_volume(result)
            - self._cached_solid_volume(base)
        )
        return expected - actual

    def _pattern_copy_volume_conserved(
            self, result, live, volumes, largest_i, v_result, tol):
        """``True`` skip inclusion, ``False`` Common-only, ``None`` skip.

        One or more smaller operands. A tight match
        (``|shortfall| ≤ max(tol, _FUSE_VOLUME_GATE_REL · |V|)``)
        is the cheap skip. A proven mismatch returns ``False``
        so the caller skips cheap samples and falls back to
        Common (Lead 2 / KR-A B1, B4). A failed per-copy cap,
        group Fuse, or group-vs-base Common is a mismatch
        (#3463 / KR-A B1): Common only, not dense lines.
        Overlapping copies take the group volume gate, not a
        cheap skip without samples.
        """
        smalls = []
        small_vols = []
        for i, (op, vol) in enumerate(zip(live, volumes)):
            if i == largest_i or vol <= tol:
                continue
            smalls.append(op)
            small_vols.append(vol)
        if not smalls:
            return None
        # One extra operand whose result is the largest body (no net
        # growth) is contained or dropped in-place: cheap then
        # Common, so NGV 2-operand and the clip pins keep their
        # Common counts. A growing hub+blade that is heavy
        # (#3474 / `_heavy_cheap_accept`) must not probe Common
        # in this gate — that skip is the heavy-mesh pin. Light
        # growing 1-operand drops still take the volume gate
        # (Lead 2 (c) slot / quadrant).
        if len(smalls) == 1:
            gate0 = max(tol, _FUSE_VOLUME_GATE_REL * abs(v_result))
            if abs(v_result - volumes[largest_i]) <= gate0:
                return None
            if self._inclusion_common_heavy(result, smalls[0]):
                return None
        shortfall = self._added_volume_shortfall(
            result, live[largest_i], smalls, small_vols)
        if shortfall is None:
            return None
        gate = max(tol, _FUSE_VOLUME_GATE_REL * abs(v_result))
        return abs(shortfall) <= gate

    def _dense_interior_sample_points(self, shape):
        """Operand-IN points on the AABB axes through the COM, millimetres."""
        return self._cached_points(
            shape, 'dense_samples',
            self._compute_dense_interior_sample_points)

    def _compute_dense_interior_sample_points(self, shape):
        """Linspace each AABB axis through the COM; keep operand-IN points.

        Planar mesh is vertices only, so a through-slot or groove that
        misses the sparse COM+vertex set is invisible to cheap accept
        unless these axis samples run after ``box_inside``.
        """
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
        corners = self._bbox_corners_mm(shape)
        if corners is None:
            return []
        cx, cy, cz = com
        x0, y0, z0, x1, y1, z1 = corners
        n = _DENSE_INCLUSION_AXIS_COUNT
        if n < 2:
            return []
        candidates = []
        seen = set()
        for i in range(n):
            t = i / (n - 1)
            for point in (
                    (x0 + t * (x1 - x0), cy, cz),
                    (cx, y0 + t * (y1 - y0), cz),
                    (cx, cy, z0 + t * (z1 - z0)),
            ):
                key = (
                    round(point[0], 6),
                    round(point[1], 6),
                    round(point[2], 6),
                )
                if key in seen:
                    continue
                seen.add(key)
                candidates.append(point)
        if not candidates:
            return []
        states = self._classify_points(shape, candidates)
        return [
            point for point, state in zip(candidates, states)
            if state == 'in'
        ]

    def _bbox_box_solid(self, shape, *, pad=_FUSE_CLIP_PAD_MM):
        """Axis-aligned box solid of ``shape``'s AddOptimal AABB, or None."""
        corners = self._bbox_corners_mm(shape)
        if corners is None:
            return None
        x0, y0, z0, x1, y1, z1 = corners
        return _confirm_box_solid(
            (x0 - pad, y0 - pad, z0 - pad),
            (x1 - x0) + 2.0 * pad,
            (y1 - y0) + 2.0 * pad,
            (z1 - z0) + 2.0 * pad,
        )

    def _cached_face_count(self, shape) -> int:
        """``_confirm_face_count`` with the per-call fuse cache."""
        cache = getattr(self, '_fuse_call_cache', None)
        if cache is not None:
            payload = cache.get(shape)
            if payload is not None and 'n_faces' in payload:
                return payload['n_faces']
            rel = cache.relative_trsf(shape)
            if rel is not None and cache.tools:
                n_faces = self._cached_face_count(cache.tools[0])
                cache.put(shape, n_faces=n_faces)
                return n_faces
        n_faces = _confirm_face_count(shape)
        if cache is not None:
            cache.put(shape, n_faces=n_faces)
        return n_faces

    def _inclusion_common_heavy(self, result, operand) -> bool:
        """True when ``n_faces(result) * n_faces(operand)`` exceeds 200."""
        return (
            self._cached_face_count(result) * self._cached_face_count(operand)
            > _FUSE_INCLUSION_COMMON_FACE_CAP
        )

    def _hub_overlap_key(self, hub):
        """Fingerprint of ``hub`` for the unique-growth skip, or None.

        Volume, COM and AddOptimal AABB, each rounded to 0.001.
        A different or offset hub cannot reuse another fuse's
        overlap. Missing COM or box refuses the skip.
        """
        if hub is None:
            return None
        try:
            vol = self._cached_solid_volume(hub)
            com = self._cached_com(hub)
            box = self._bbox_corners_mm(hub)
        except Exception:
            return None
        if com is None or box is None:
            return None
        return (
            round(float(vol), 3),
            round(com[0], 3), round(com[1], 3), round(com[2], 3),
            tuple(round(float(c), 3) for c in box),
        )

    def _pattern_placements(self):
        """Copy transforms from the live fuse cache, or empty."""
        cache = getattr(self, '_fuse_call_cache', None)
        placements = getattr(cache, 'placements', None) if cache is not None else None
        return placements or ()

    def _com_invariant_under_placements(self, com, placements) -> bool:
        """True when ``com`` sits on the pattern axis of ``placements``."""
        if not com or not placements:
            return False
        try:
            from OCC.Core.gp import gp_Pnt
        except ImportError:
            return False
        origin = gp_Pnt(float(com[0]), float(com[1]), float(com[2]))
        saw_rotation = False
        for trsf in placements:
            try:
                angle = abs(float(trsf.GetRotation().GetRotationAngle()))
            except Exception:
                return False
            if angle < 1e-9:
                continue
            try:
                moved = origin.Transformed(trsf)
            except Exception:
                return False
            dist = math.hypot(
                moved.X() - origin.X(),
                moved.Y() - origin.Y(),
                moved.Z() - origin.Z(),
            )
            if dist > 0.05:
                return False
            saw_rotation = True
        return saw_rotation

    def _xy_aabb_square_about_com(self, com, box) -> bool:
        """True when the XY AABB is square and centred on ``com``."""
        if com is None or box is None or len(box) != 6:
            return False
        x0, y0, _z0, x1, y1, _z1 = (float(c) for c in box)
        span_x = x1 - x0
        span_y = y1 - y0
        cx = 0.5 * (x0 + x1)
        cy = 0.5 * (y0 + y1)
        if math.hypot(cx - float(com[0]), cy - float(com[1])) > 0.05:
            return False
        span = max(span_x, span_y, 1.0)
        return abs(span_x - span_y) <= 0.05 * span

    def _hub_copies_share_seed_overlap(self, hub) -> bool:
        """True when copies of a rooted seed share seed∩hub overlap.

        The hub COM must sit on the pattern axis (invariant under
        the copy transforms) and the XY AABB must be square and
        centred on that COM. An offset hub (KR-A B5) moves COM
        off the axis: fall back to per-clone inclusion. Missing
        placements also fall back. This is not a proof for a
        non-axisymmetric hub that happens to keep COM on the
        axis; those fall back on the square-AABB check.
        """
        placements = self._pattern_placements()
        if not placements:
            return False
        com = self._cached_com(hub)
        if com is None:
            return False
        if not self._com_invariant_under_placements(com, placements):
            return False
        return self._xy_aabb_square_about_com(com, self._bbox_corners_mm(hub))

    def _recorded_hub_copies_share_overlap(self, rec_key) -> bool:
        """Axisymmetry test from the recorded hub fingerprint.

        The pattern fuse's largest operand is hub+seed, not the
        hub. COM and AABB come from the one-tool record, not the
        live accumulator.
        """
        if not rec_key or not isinstance(rec_key, tuple) or len(rec_key) != 5:
            return False
        _vol, cx, cy, cz, box = rec_key
        placements = self._pattern_placements()
        if not self._com_invariant_under_placements((cx, cy, cz), placements):
            return False
        return self._xy_aabb_square_about_com((cx, cy, cz), box)

    def _record_fuse_tool_overlap(self, tool_vol, growth, hub=None):
        """Stash ``V(tool) − growth`` from a one-tool fuse, keyed to hub.

        Loft-then-pattern records the seed∩hub overlap here. A
        later circular copy of the same volume may reuse it so
        unique (not gross) growth can skip per-clone inclusion,
        only when ``_fuse_growth_covers`` sees the same hub key
        and a rotationally symmetric hub. Overlap is clamped at 0.
        """
        overlap = float(tool_vol) - float(growth)
        if overlap < 0.0:
            overlap = 0.0
        self._fuse_tool_overlap = (
            overlap, float(tool_vol), self._hub_overlap_key(hub),
        )

    def _fuse_growth_covers(self, growth, smaller_vols, tol, *, hub=None) -> bool:
        """True when fuse growth already pays for every smaller tool.

        Gross ``growth ≥ Σ V`` is the existing skip. Unique
        ``growth ≥ Σ(V − overlap)`` is only a skip when a prior
        one-tool fuse recorded the seed overlap keyed to that hub,
        every smaller volume matches that seed, and the recorded
        hub is rotationally symmetric about the pattern axis so
        each copy shares that overlap. The live largest operand
        may be hub+seed; then the accumulator volume must be hub
        plus unique seed. A stale record, a different hub, or an
        offset hub (KR-A B5 / QA2 A1) returns False and per-clone
        inclusion runs. Arithmetic unique-growth alone is not a
        proof: a dropped copy can still be hidden when overlap
        is overstated.
        """
        smaller = list(smaller_vols)
        if not smaller:
            return True
        if len(smaller) == 1:
            self._record_fuse_tool_overlap(smaller[0], growth, hub=hub)
        if growth + tol >= sum(smaller):
            return True
        recorded = getattr(self, '_fuse_tool_overlap', None)
        if recorded is None or len(smaller) < 2:
            return False
        if len(recorded) != 3:
            return False
        overlap, rec_vol, rec_key = recorded
        if rec_key is None or rec_vol <= 0.0:
            return False
        match_tol = max(float(tol), 1e-6 * rec_vol)
        if any(abs(vol - rec_vol) > match_tol for vol in smaller):
            return False
        live_key = self._hub_overlap_key(hub) if hub is not None else None
        if live_key == rec_key:
            if not self._hub_copies_share_seed_overlap(hub):
                return False
        else:
            # Pattern fuse: largest is hub+seed. The record is the
            # original hub. Require that hub axisymmetric about the
            # copy axis, and the accumulator volume = hub + unique seed.
            if not self._recorded_hub_copies_share_overlap(rec_key):
                return False
            try:
                live_vol = float(self._cached_solid_volume(hub))
            except Exception:
                return False
            hub_vol = float(rec_key[0])
            unique = max(rec_vol - overlap, 0.0)
            vol_tol = max(float(tol), 1e-3 * max(hub_vol, 1.0), 0.05)
            if abs(live_vol - (hub_vol + unique)) > vol_tol:
                return False
        unique_sum = sum(max(vol - overlap, 0.0) for vol in smaller)
        return growth + float(tol) >= unique_sum

    def _vertex_key_mm(self, point):
        """Same 1e-6 mm key ``_compute_raw_vertices`` uses."""
        return (round(point[0], 6), round(point[1], 6), round(point[2], 6))

    def _result_vertex_keys(self, result):
        """Rounded vertex-coordinate set of ``result``, per-call cached."""
        cache = getattr(self, '_fuse_call_cache', None)
        if cache is not None:
            payload = cache.get(result)
            if payload is not None and 'vertex_keys' in payload:
                return payload['vertex_keys']
        keys = {
            self._vertex_key_mm(point)
            for point in self._raw_vertices(result)
        }
        if cache is not None:
            cache.put(result, vertex_keys=keys)
        return keys

    def _cached_solid_classifier(self, solid):
        """``_solid_classifier`` reused for the life of the fuse cache."""
        cache = getattr(self, '_fuse_call_cache', None)
        if cache is not None:
            payload = cache.get(solid)
            if payload is not None and 'classifier' in payload:
                return payload['classifier']
        classifier = self._solid_classifier(solid)
        if cache is not None and classifier is not None:
            cache.put(solid, classifier=classifier)
        return classifier

    def _face_inset_sample_points(
            self, shape, *, inset_mm=(0.15, 0.35), cap=24):
        """Points inset from each face centroid toward COM, or empty.

        COM and vertex-inset samples sit too deep for a shallow
        skin patch that touches no vertex (KR-A B6: 5.8 % and
        14.4 % of a 500 mm³ blade). A face-centroid inset of
        0.15–0.35 mm (capped at 40 % of the way to COM) classifies
        OUT of a result that lost that skin. Samples that are not
        IN ``shape`` are dropped.
        """
        if shape is None:
            return []
        com = self._cached_com(shape)
        if com is None:
            return []
        try:
            from OCC.Core.BRepGProp import brepgprop
            from OCC.Core.GProp import GProp_GProps
            from OCC.Core.TopAbs import TopAbs_FACE
            from OCC.Core.TopExp import TopExp_Explorer
            from OCC.Core.TopoDS import topods
        except ImportError:
            return []
        depths = tuple(float(d) for d in inset_mm)
        candidates = []
        walk = TopExp_Explorer(shape, TopAbs_FACE)
        while walk.More() and len(candidates) < cap:
            face = topods.Face(walk.Current())
            walk.Next()
            props = GProp_GProps()
            try:
                brepgprop.SurfaceProperties(face, props)
            except Exception:
                continue
            if props.Mass() <= 1e-12:
                continue
            centre = props.CentreOfMass()
            fx, fy, fz = float(centre.X()), float(centre.Y()), float(centre.Z())
            dx, dy, dz = com[0] - fx, com[1] - fy, com[2] - fz
            dist = math.hypot(dx, dy, dz)
            if dist < 1e-9:
                continue
            for depth in depths:
                if len(candidates) >= cap:
                    break
                t = min(depth / dist, 0.4)
                candidates.append((fx + t * dx, fy + t * dy, fz + t * dz))
        if not candidates:
            return []
        states = self._classify_points(shape, candidates)
        return [
            point for point, state in zip(candidates, states)
            if state == 'in'
        ]

    def _heavy_cheap_accept(
            self, result, operand, *, classifier, result_box=None,
            base=None):
        """Heavy-pair shortcut: ``True`` / ``False`` / ``None``.

        ``True`` only when the operand centre of mass classifies
        IN the result, OUT of the pre-fuse base, every raw
        operand vertex is IN or ON the result, every interior
        sample and face-inset sample is IN the result, and the
        operand AddOptimal AABB sits inside the result. COM OUT
        of the result is ``False``. Any other miss is ``None``
        so the caller falls through to samples, mesh and Common.
        A COM-only IN was KR-A 5507399924 / QA2 6151182711:
        a blade that lost its tip past the COM still accepted.
        Vertex+COM+AABB without samples was KR-A B6: a skin
        patch that touched no vertex still accepted.

        A coordinate that is already a vertex of the result is
        ON that solid. Those keys are skipped. Unmatched
        vertices that classify IN or ON the kept base (the
        largest operand) are IN or ON the result; the rest
        still go through the result classifier. A lost tip
        is unmatched and OUT of the hub.
        """
        com = self._cached_com(operand)
        if com is None:
            return None
        state = self._classify_points(
            result, [com], classifier=classifier)[0]
        if state == 'out':
            return False
        if state != 'in' or base is None:
            return None
        base_clf = self._cached_solid_classifier(base)
        if base_clf is None:
            return None
        base_state = self._classify_points(
            base, [com], classifier=base_clf)[0]
        if base_state != 'out':
            return None
        vertices = self._raw_vertices(operand)
        if not vertices:
            return None
        known_on = self._result_vertex_keys(result)
        unmatched = [
            point for point in vertices
            if self._vertex_key_mm(point) not in known_on
        ]
        if unmatched:
            # The largest operand is already treated as kept
            # (volume floor). A vertex IN or ON that base is
            # therefore IN or ON the result — classify it with
            # the hub classifier already loaded for COM, not
            # the NURBS wheel. A lost tip is OUT of the hub
            # and still hits the result classifier.
            base_states = self._classify_points(
                base, unmatched, classifier=base_clf)
            still = [
                point for point, st in zip(unmatched, base_states)
                if st not in ('in', 'on')
            ]
            if still:
                vertex_states = self._classify_points(
                    result, still, classifier=classifier)
                if any(state not in ('in', 'on') for state in vertex_states):
                    return None
        samples = list(self._interior_sample_points(operand) or ())
        if not samples:
            return None
        face_samples = self._face_inset_sample_points(operand)
        if not face_samples:
            return None
        samples.extend(face_samples)
        sample_states = self._classify_points(
            result, samples, classifier=classifier)
        if any(state == 'out' for state in sample_states):
            return False
        if any(state != 'in' for state in sample_states):
            return None
        if result_box is None:
            result_box = self._bbox_corners_mm(result)
        if not self._bbox_inside(
                self._bbox_corners_mm(operand), result_box):
            return None
        return True

    def _cached_com(self, shape):
        """Centre of mass (mm), via the per-call fuse cache."""
        cache = getattr(self, '_fuse_call_cache', None)
        if cache is not None:
            payload = cache.get(shape)
            if payload is not None and 'com' in payload:
                return payload['com']
            rel = cache.relative_trsf(shape)
            if rel is not None and cache.tools:
                seed = self._cached_com(cache.tools[0])
                if seed is None:
                    return None
                from OCC.Core.gp import gp_Pnt
                pnt = gp_Pnt(seed[0], seed[1], seed[2])
                pnt.Transform(rel)
                com = (pnt.X(), pnt.Y(), pnt.Z())
                cache.put(shape, com=com)
                return com
        volume, com = self._volume_com(shape)
        if cache is not None:
            cache.put(shape, volume=volume, com=com)
        return com

    def _inclusion_retained_volume(
            self, result, operand, *, vol, drop_tol):
        """Retained mm³ of ``operand`` in ``result``, or None if the probe failed.

        Common of the operand against the result clipped to the
        operand AddOptimal AABB when that box does not already
        contain the result. A clip whose volume is already under
        ``drop_tol`` of ``vol`` cannot contain the operand — that
        volume is an upper bound, so the second Common is skipped.
        The 5 % floor itself is unchanged (``drop_tol`` is the
        caller's ``max(tol, 0.05 * vol)``). When the clip does
        not decide, fall through to Common(work, operand). A
        face-product above 200 is not a drop and does not skip
        that Common.

        Common is refuse-only here. The live fuse result and the
        operands are copied first: ``BRepAlgoAPI_Common`` without
        ``SetNonDestructive`` rewrites its arguments, and a clip
        of the live result would become the part (volute FrontRing
        on 43fb0536). Clip may only speed up a drop; it must not
        change an accepted solid. A failed clip Common is not a
        refuse — ``work`` stays the unclipped result and the
        second Common is the same probe main ran.
        """
        result = self._copy_brep_solid(result)
        operand = self._copy_brep_solid(operand)
        box = self._bbox_box_solid(operand)
        result_box = self._bbox_corners_mm(result)
        operand_box = self._bbox_corners_mm(operand)
        work = result
        # Clip only when the result AABB is not already inside the
        # operand AABB. ``_bbox_inside(inner, outer)`` is inner ⊆ outer.
        if (
            box is not None
            and result_box is not None
            and operand_box is not None
            and not self._bbox_inside(result_box, operand_box)
        ):
            clipped = self._raw_common(result, box)
            if clipped is None:
                work = result
            else:
                clip_vol = self._solid_volume(clipped)
                if clip_vol + drop_tol < vol:
                    return clip_vol
                work = clipped
        common = self._raw_common(work, operand)
        if common is None:
            return None
        return self._solid_volume(common)
