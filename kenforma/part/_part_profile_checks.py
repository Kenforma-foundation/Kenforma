"""Profile, path, and entry-plane validation helpers extracted from Part."""

from __future__ import annotations

import pint


class PartProfileChecksMixin:
    """Profile, path, and entry-plane validation helpers extracted from Part."""

    def _require_profile(self, sketch, *, _method: str, _arg_name: str):
        """Reject a sketch nothing can be swept from.

        Two refusals, one rule: **a feature must not name faces that its
        solid will not have.**

        *Nothing at all.* A sketch holding only points and constraints has
        no boundary, so the feature built from it produces no geometry —
        but it still registered its named faces, so the registry described
        faces that no solid has. examples/spur_gear.kenforma shipped that
        way: its ``key_profile`` places and constrains four corner points
        and never joins them, and ``KeyCut`` contributed two names and no
        keyway (docs/face-binding-status.md section 4, "Empty sketches").

        *Nothing a builder reads.* A boundary made only of free curves
        is the same failure wearing a profile. Measured on the tree before
        this guard: all four curve constructors, revolved or extruded,
        give **volume 0.0, zero OCC faces and an empty shader with no
        warning**, while the registry still names ``Body.lateral``. The
        API offered four curve constructors that could not make a solid,
        and said nothing. A closed loop of arcs is a profile now, the
        same as a closed loop of lines.
        ``examples/starfighter_fuselage.kenforma`` already carries the
        workaround in a comment: sample the curve into a polyline of
        chords, which is what its ogive nose does.

        Sound rather than complete, deliberately. It refuses only what is
        *provably* unbuildable — a sketch whose boundary is only free
        curves. A closed loop of arcs is a profile, the same as a closed
        loop of lines. It does not check topology, so a single open
        ``sk.line`` or a single open arc still reaches the builders;
        closing that needs loop analysis, not a kind test, and a guard
        that guesses at topology would refuse valid profiles.

        Failing here, where the author can see which sketch is at fault,
        is the whole point — the alternative is a part that builds,
        exports and draws while quietly missing a feature.

        A closed points-form curve, and a mixed line-and-spline loop,
        are profiles: the exporter builds one B-spline edge per
        points-form curve. An open spline plus lines is kept only when
        :func:`kenforma.sketch._spline_loop.walk_closed_spline_loop`
        reports one cycle; a stray line raises. A points curve beside
        another closed loop still raises rather than dropping either
        loop. Any other non-construction boundary entity left beside
        that loop — a slot of lines and arcs, leftover arcs, an extra
        open spline, or a stray line — is the same refusal. Callable
        curve forms stay refused.
        """
        if sketch is None:
            return sketch

        from kenforma.sketch._catmull import (
            callable_boundary_message, extra_spline_geometry_message,
            multi_loop_message, open_points_boundary_message, points_to_si,
            stray_spline_line_message, validate_points_curve,
        )
        from kenforma.sketch._spline_loop import (
            consumed_spline_profile_ids, has_closed_loop_besides_points_curves,
            leftover_boundary_records, leftover_is_other_closed_loop,
            profile_open_spline_line_edges, profile_curves,
            walk_closed_spline_loop,
        )

        points, callables = profile_curves(sketch)
        for curve in points:
            scale = curve._length_to_si(1.0)
            validate_points_curve(
                points_to_si(curve._points, scale),
                curve._closed, curve._name,
            )

        name = getattr(sketch, 'name', '?')
        other_loop = has_closed_loop_besides_points_curves(sketch)
        closed_points = [curve for curve in points if curve._closed]
        # A closed spline beside another closed loop (a polyline, a
        # circle, an ellipse, a closed line cycle, or a second closed
        # spline) is refused. An open points curve beside one of those
        # loops is the same refusal: the loop must not silently drop
        # the spline. One open spline plus lines that are not themselves
        # a cycle is a single mixed loop and is kept.
        if (len(closed_points) > 1) or (points and other_loop):
            curve = closed_points[0] if closed_points else points[0]
            raise ValueError(multi_loop_message(
                _method, _arg_name, name, curve._name,
            ))

        def _refuse_unconsumed(curve, consumed_ids):
            leftover = leftover_boundary_records(sketch, consumed_ids)
            if not leftover:
                return
            if leftover_is_other_closed_loop(leftover):
                raise ValueError(multi_loop_message(
                    _method, _arg_name, name, curve._name,
                ))
            raise ValueError(extra_spline_geometry_message(
                _method, _arg_name, name, curve._name,
            ))

        if closed_points:
            _refuse_unconsumed(
                closed_points[0],
                consumed_spline_profile_ids(
                    sketch, closed_curve=closed_points[0]),
            )
            return sketch
        if points:
            if getattr(sketch, '_lines', None):
                edges = profile_open_spline_line_edges(sketch, points)
                walked = walk_closed_spline_loop(edges)
                if walked is None:
                    raise ValueError(stray_spline_line_message(
                        _method, _arg_name, name, points[0]._name,
                    ))
                _refuse_unconsumed(
                    points[0],
                    consumed_spline_profile_ids(sketch, walked=walked),
                )
                return sketch
            if _method == 'Part.loft':
                from kenforma.sketch._spline_loop import two_open_spline_loop
                found = two_open_spline_loop(sketch)
                if found is not None:
                    _opened, walked = found
                    _refuse_unconsumed(
                        points[0],
                        consumed_spline_profile_ids(sketch, walked=walked),
                    )
                    return sketch
            raise ValueError(open_points_boundary_message(
                _method, _arg_name, name, points[0]._name,
            ))

        texts = getattr(sketch, '_texts', None) or {}
        if any(
            (not getattr(item, 'construction', False))
            and getattr(item, 'profile_loops', None)
            for item in texts.values()
        ):
            return sketch

        if any(getattr(sketch, coll, None) for coll in
               self._BUILDABLE_COLLECTIONS if coll != '_texts'):
            return sketch

        if callables:
            forms = sorted({curve._form for curve in callables})
            form = forms[0] if len(forms) == 1 else ' and '.join(
                f"'{item}'" for item in forms)
            raise ValueError(callable_boundary_message(
                _method, _arg_name, name, form,
            ))

        present = [word for coll, word in self._UNBUILDABLE_COLLECTIONS.items()
                   if getattr(sketch, coll, None)]
        if present:
            raise ValueError(
                f"{_method}({_arg_name}=...) got sketch '{name}', whose "
                f"boundary is only {' and '.join(sorted(present))} "
                f"geometry. Neither the solid modeller nor the shader "
                f"compiler reads a free curve: kenforma.export.step's "
                f"_sketch_to_face takes a closed loop of lines and arcs, "
                f"a polyline, a circle, an ellipse, or nested and "
                f"disjoint combinations of those, and the GLSL compiler "
                f"reads sk._polylines. This feature would produce no "
                f"geometry while still naming faces that no solid has. "
                f"Sample it into a polyline of chords instead — "
                f"examples/starfighter_fuselage.kenforma does exactly "
                f"that for its ogive nose."
            )

        # Every Sketch carries at least its origin point, so the count is
        # never zero and the useful thing to say is what is *missing*.
        n_points = len(getattr(sketch, '_points', None) or {})
        raise ValueError(
            f"{_method}({_arg_name}=...) got sketch "
            f"'{name}', which has no profile to "
            f"sweep: {n_points} point(s) and no line, polyline, circle, "
            f"arc, ellipse or curve joining them. A feature built from it "
            f"would produce no geometry while still naming faces that no "
            f"solid has."
        )

    def refuse_spline_on_wrap(self, sketch):
        """Refuse a ``curve_points`` spline on a wrapped section.

        T5's ``wrap_section`` is not on this tree. When it lands it
        calls this before building on-surface edges. A points-form
        spline raises ``ValueError`` until the spline-wrap follow-up.
        A sketch with no profile spline is returned unchanged.
        """
        from kenforma.sketch._catmull import wrap_spline_message
        from kenforma.sketch._spline_loop import profile_curves

        if sketch is None:
            return sketch
        points, _callables = profile_curves(sketch)
        if not points:
            return sketch
        raise ValueError(wrap_spline_message(
            getattr(sketch, 'name', '?'), points[0]._name,
        ))

    def _require_path(self, sketch, *, _method: str, _arg_name: str):
        """Reject a sketch that is not an open guide / spine.

        A loft guide and a sweep spine are paths: a line, a chain of
        lines, a polyline, an arc, or an open mix of lines and arcs.
        A circle or ellipse is a loft section, not a path. An empty
        sketch would name a guide the solid will not follow.
        """
        if sketch is None:
            raise TypeError(
                f"{_method}({_arg_name}=...) needs a Sketch, a sketch "
                f"function, or a sketch name."
            )
        from kenforma.sketch._spline_loop import construction_entity_ids

        name = getattr(sketch, 'name', '?')
        skip = construction_entity_ids(sketch)
        has_path = any(
            any(id(ent) not in skip
                for ent in (getattr(sketch, coll, None) or {}).values())
            for coll in self._PATH_COLLECTIONS
        )
        real_profile = [
            ent
            for coll in self._PROFILE_ONLY_COLLECTIONS
            for ent in (getattr(sketch, coll, None) or {}).values()
            if id(ent) not in skip
        ]
        if has_path and not real_profile:
            return sketch
        if real_profile:
            offender = real_profile[0]
            ent_name = (
                getattr(offender, 'name', None)
                or getattr(offender, '_name', None)
                or type(offender).__name__
            )
            raise ValueError(
                f"{_method}({_arg_name}=...) got sketch '{name}', "
                f"which contains closed circle or ellipse '{ent_name}'. "
                f"A loft guide or sweep spine is an open curve, not a section."
            )
        n_points = len(getattr(sketch, '_points', None) or {})
        raise ValueError(
            f"{_method}({_arg_name}=...) got sketch '{name}', which "
            f"has no path: {n_points} point(s) and no line, polyline "
            f"or arc. An empty guide or spine is refused."
        )

    def _require_entry_plane(self, plane, *, _method: str, _what: str):
        """Reject a missing ``plane=`` on a helper that cuts into a face.

        These helpers remove material from the named face *inward*, along
        that plane's negative normal. They used to default to
        ``self.XY_plane``, which is the wrong face for the ordinary part —
        one extruded +Z from the XY plane has its material entirely on the
        *positive* side, so the tool travelled away from the body and the
        feature removed nothing at all, silently. That is what left
        examples/tapped_flange.kenforma exporting as a plain disc for
        months. The entry face is now the caller's to name. To enter
        from the opposite side, pass ``direction='+Z'`` or
        ``offset_plane(..., flip=True)``.
        """
        if plane is None:
            raise TypeError(
                f"{_method}(plane=...) is required: name the face {_what}. "
                f"Material is removed from that face inward, along the "
                f"plane's negative normal, so part.XY_plane on a part "
                f"extruded +Z from it aims the tool away from the body and "
                f"removes nothing. For a slab built up from the XY plane, "
                f"the face you want is "
                f"part.offset_plane(part.XY_plane, offset=THICKNESS). "
                f"To enter from the opposite side, pass direction='+Z' "
                f"or offset_plane(..., flip=True)."
            )
        return plane

    def _entry_cut_direction(self, plane, direction=None) -> str:
        """World-axis string the face-cutting helpers pass to cut_extrude.

        Default ``'-Z'`` is ``cut_extrude``'s default: along the plane's
        negative normal. ``offset_plane(..., flip=True)`` or an explicit
        ``direction=`` aims the tool the other way so a face whose
        natural normal points away from the body can still be entered.
        An explicit ``direction=`` wins over ``flip``.
        """
        if direction is not None:
            if not isinstance(direction, str) or not direction.strip():
                raise TypeError(
                    "direction= must be a cut_extrude direction string "
                    "(e.g. '+Z' or '-Z')."
                )
            return direction.strip()
        if getattr(plane, 'flipped', False):
            return '+Z'
        return '-Z'

    def _extract_center(self, center, *, _method: str = '?') -> tuple[float, float]:
        """Extract ``center`` 2-tuple as ambient floats.

        Accepts:
          - ``None`` → (0.0, 0.0) at the part axis (the default)
          - ``(qx, qy)`` — tuple of pint Quantities (length-dimensional)
          - ``[qx, qy]`` — same with list
          - ``(x, y) * inch`` — pint Quantity of shape (2,)
        """
        # Default — at the part axis.
        if center is None:
            return 0.0, 0.0

        # Whole-tuple Quantity (form `(x, y) * inch` produces shape-(2,) Quantity)
        if isinstance(center, pint.Quantity):
            mag = center.magnitude
            unit = center.units
            x_amb = float((float(mag[0]) * unit).to(self._units.length).magnitude)
            y_amb = float((float(mag[1]) * unit).to(self._units.length).magnitude)
            return x_amb, y_amb

        # Tuple/list — each component must be a Quantity
        cx_raw, cy_raw = center[0], center[1]

        def _comp(v, comp_name):
            if not isinstance(v, pint.Quantity):
                raise TypeError(
                    f"{_method}(center=({comp_name},...)) requires a length "
                    f"Quantity (e.g. 1.0 * inch), got {type(v).__name__}."
                )
            return float(v.to(self._units.length).magnitude)

        return _comp(cx_raw, 'cx'), _comp(cy_raw, 'cy')
