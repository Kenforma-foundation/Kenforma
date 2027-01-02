"""Whole-face rounding, seam, fillet/chamfer, shell, and draft SDF emitters for GlslSdfCompiler."""

from __future__ import annotations

import math

# Symbols bound by kenforma.ui.gl.compiler via _bind_host(globals()) after class
# creation (avoids circular imports when importing this mixin directly).
_HOST_SYMBOLS: tuple[str, ...] = (
    'GlslSdfCompiler',
    'PROFILE_SKETCH_KINDS',
    '_collapse_open_stations',
    '_extrude_along_normal',
    '_profile_lines',
    '_radii_along_path',
    '_reflect_through',
    '_rib_fill_polygon_uv',
    '_rib_profile_uv',
    '_segment_orthonormal',
    '_shared_contour_message',
    '_sketch_feature_for',
    '_spine_closed_entities',
    '_spine_path_entities',
    '_spine_xy_to_world',
    '_tilted_mirror_query',
    'axis_aligned_rectangle',
    'blind_cut_span',
    'countersink_frustum_placement',
    'loft_sdf_phrase',
    'open_line_chain',
)

GlslSdfCompiler: object = None
PROFILE_SKETCH_KINDS: object = None
_collapse_open_stations: object = None
_extrude_along_normal: object = None
_profile_lines: object = None
_radii_along_path: object = None
_reflect_through: object = None
_rib_fill_polygon_uv: object = None
_rib_profile_uv: object = None
_segment_orthonormal: object = None
_shared_contour_message: object = None
_sketch_feature_for: object = None
_spine_closed_entities: object = None
_spine_path_entities: object = None
_spine_xy_to_world: object = None
_tilted_mirror_query: object = None
axis_aligned_rectangle: object = None
blind_cut_span: object = None
countersink_frustum_placement: object = None
loft_sdf_phrase: object = None
open_line_chain: object = None


def _bind_host(host_ns: dict[str, object]) -> None:
    """Populate host-module globals once the host module finishes loading."""
    ns = globals()
    for _name in _HOST_SYMBOLS:
        if _name in host_ns:
            ns[_name] = host_ns[_name]


class _CompilerRoundingMixin:
    """Whole-face rounding, seam, fillet/chamfer, shell, and draft SDF emitters for GlslSdfCompiler."""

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
