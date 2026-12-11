"""Face edge-rounding helper extracted from Part._round_edges_of_face."""

from __future__ import annotations

from kenforma.part._part_models import FeatureNode

def round_edges_of_face(self, face, *, size, name, kind,
                         size_arg, size_key, prefix, method,
                         later_features_ok: bool = False,
                         sets=None, tangent_chain=None,
                         distance2=None, angle=None, flip=False,
                         call_frame=None):
    """Shared body of :meth:`fillet` and :meth:`chamfer`.

    The two differ only in the node kind, the name of their size
    argument and the auto-name prefix, so the validation — which is
    the part with the failure modes — is written once.

    The face (or the face half of each edge identifier) is
    resolved **now**, at authoring time, so a typo is an error
    where the author can see it rather than a surprise at export.
    What is *stored* is still the identifier string: resolving the
    edges eagerly would bake in whatever the current tier could
    see, which is the failure the outline warns about.
    """
    import math

    from kenforma.export.step import FeatureBuildError
    from kenforma.geometry.edge import NamedEdge
    from kenforma.geometry.face import NamedFace
    from kenforma.geometry.rounding_select import (
        identifier_of, is_edge_identifier, parse_edge_identifier,
    )
    from kenforma.part.flex import refuse_face_op_after_flex

    refuse_face_op_after_flex(self, kind)

    def _refuse_line():
        from kenforma.geometry.rounding_select import authoring_call_lineno
        return authoring_call_lineno(call_frame, kind)

    angle_rad = None
    distance2_si = None
    if kind == 'chamfer':
        if distance2 is not None and angle is not None:
            raise TypeError(
                f"{method} takes distance2= or angle=, not both."
            )
        if angle is not None:
            angle_rad = self._to_si_angle(
                angle, _arg_name='angle', _method=method)
            if not (0.0 < angle_rad < math.pi / 2.0):
                raise ValueError(
                    f"{method}(angle=...) must be inside (0°, 90°), "
                    f"got {angle}."
                )
        if distance2 is not None and size is None:
            raise TypeError(
                f"{method} requires distance= together with distance2=."
            )
        if angle is not None and size is None:
            raise TypeError(
                f"{method} requires distance= together with angle=."
            )
        if distance2 is not None:
            distance2_si = self._to_si_length(
                distance2, _arg_name='distance2', _method=method)
            if not math.isfinite(distance2_si) or distance2_si <= 0.0:
                raise ValueError(
                    f"{method}(distance2=...) must be positive, "
                    f"got {distance2}."
                )
        if flip and distance2 is None and angle is None:
            raise TypeError(
                f"{method}(flip=True) needs distance2= or angle=. "
                f"Equal distance has no second side to flip."
            )

    if sets is not None:
        if kind == 'fillet' and self._fillet_radius_is_law(size):
            raise TypeError(
                "Part.fillet cannot combine a two-radius pair "
                "(radius=(r0, r1)) with sets="
            )
        if face is not None or size is not None:
            raise TypeError(
                f"{method} takes a whole face or sets=, not both "
                f"in one call."
            )
        if kind != 'fillet':
            raise TypeError(
                f"{method} has one mode and no sets=."
            )
        if not isinstance(sets, (list, tuple)) or not sets:
            raise TypeError(
                f"{method}(sets=...) needs a non-empty list of "
                f"(radius, edges) pairs."
            )

    set_groups = None
    if sets is not None:
        set_groups = []
        for group in sets:
            if (not isinstance(group, (list, tuple)) or len(group) != 2
                    or isinstance(group, str)):
                raise TypeError(
                    f"{method}(sets=...) needs (radius, edges) pairs."
                )
            radius, edges = group
            if kind == 'fillet' and self._fillet_radius_is_law(radius):
                raise TypeError(
                    "Part.fillet cannot put a two-radius pair inside "
                    "sets=; a two-radius pair applies to one named edge"
                )
            if isinstance(edges, str) or not isinstance(
                    edges, (list, tuple)) or not edges:
                raise TypeError(
                    f"{method}(sets=...) needs a non-empty edge list "
                    f"in each set."
                )
            radius_si = self._to_si_length(
                radius, _arg_name='radius', _method=method)
            if not math.isfinite(radius_si) or radius_si <= 0.0:
                raise ValueError(
                    f"{method}(sets=...) radii must be positive, "
                    f"got {radius}."
                )
            set_groups.append((radius_si, list(edges)))
    else:
        set_groups = None

    if set_groups is None:
        items = (list(face)
                 if isinstance(face, (list, tuple, set))
                 else [face])
        if not items:
            raise TypeError(
                f"{method} needs a named face, a named edge, or a "
                f"non-empty list of named edges."
            )
    else:
        items = [item for _radius, group in set_groups for item in group]

    raw_edge_faces = []
    for item in items:
        raw_ident = item if isinstance(item, str) else None
        if raw_ident is None:
            continue
        if is_edge_identifier(raw_ident):
            face_name, _index = parse_edge_identifier(raw_ident)
            if face_name not in raw_edge_faces:
                raw_edge_faces.append(face_name)
    if len(raw_edge_faces) > 1:
        subject = name or f'{kind.title()} at line {_refuse_line()}'
        raise FeatureBuildError(
            f"{subject} names more than one face: "
            f"{', '.join(raw_edge_faces)}.",
            faces=tuple(raw_edge_faces),
            feature=name,
        )

    edge_ids = []
    face_ids = []
    for item in items:
        if isinstance(item, (list, tuple, set)):
            raise TypeError(
                f"{method} takes faces or edges, not a nested "
                f"collection of {len(item)}."
            )
        if isinstance(item, NamedEdge):
            ident = item.identifier
        elif isinstance(item, NamedFace):
            ident = item.identifier
        elif isinstance(item, str):
            ident = item
        else:
            try:
                ident = identifier_of(item)
            except TypeError:
                raise TypeError(
                    f"{method} requires a NamedFace, a NamedEdge, "
                    f"or an identifier string, got "
                    f"{type(item).__name__}."
                ) from None

        if is_edge_identifier(ident):
            face_name, _index = parse_edge_identifier(ident)
            named = self.named_face(face_name)
            # Fillet and chamfer of Imported.* are the S1
            # native-op rounding slice. This helper is only
            # those two kinds; cut_extrude, shell, draft,
            # cut_revolve, and cut_sweep are allowed elsewhere.
            edge_ids.append(f'{named.identifier}.edge_{_index}')
        else:
            named = self.named_face(ident)
            face_ids.append(named.identifier)

    if edge_ids and face_ids:
        raise TypeError(
            f"{method} takes a face *or* named edges, not both in "
            f"one call. Whole-face rounds every edge of one face; "
            f"pass the face alone, or pass only edge identifiers."
        )
    if len(face_ids) > 1:
        raise TypeError(
            f"{method} takes one face, not a collection of "
            f"{len(face_ids)}. Whole-face rounds every edge of a "
            f"single named face; call it once per face, or pass "
            f"named edges to select a subset."
        )

    radius_end_si = None
    if (
        kind == 'fillet'
        and set_groups is None
        and self._fillet_radius_is_law(size)
    ):
        if tangent_chain is not None:
            raise TypeError(
                "Part.fillet cannot combine a two-radius pair "
                "(radius=(r0, r1)) with tangent_chain="
            )
        size_si, radius_end_si = self._parse_fillet_two_radius(size)
        if face_ids:
            raise TypeError(
                "Part.fillet(radius=...) a two-radius fillet is a "
                "named-edge fillet, not a whole-face fillet"
            )
        unique_preview = []
        seen_preview = set()
        for ident in edge_ids:
            if ident not in seen_preview:
                seen_preview.add(ident)
                unique_preview.append(ident)
        if len(unique_preview) != 1:
            raise TypeError(
                "Part.fillet(radius=...) a two-radius pair applies "
                "to one named edge"
            )
    elif set_groups is None:
        if size is None:
            raise TypeError(
                f"{method} requires {size_arg}=, e.g. "
                f"{size_arg}=2.0 * mm."
            )
        size_si = self._to_si_length(
            size, _arg_name=size_arg, _method=method)
        if not math.isfinite(size_si):
            raise ValueError(
                f"{method}({size_arg}=...) must be a finite length"
            )
        if size_si <= 0.0:
            raise ValueError(
                f"{method}({size_arg}=...) must be positive, got {size}."
            )
    else:
        size_si = None
        # Re-slice the resolved edge ids back onto each set. The
        # resolver appended them in set order.
        resolved_sets = []
        offset = 0
        for radius_si, raw in set_groups:
            count = len(raw)
            resolved_sets.append(
                (radius_si, edge_ids[offset:offset + count]))
            offset += count
        set_groups = resolved_sets

    if edge_ids:
        faces_named = []
        for ident in edge_ids:
            parsed = parse_edge_identifier(ident)
            if parsed is None:
                continue
            if parsed[0] not in faces_named:
                faces_named.append(parsed[0])
        if len(faces_named) > 1:
            subject = name or f'{kind.title()} at line {_refuse_line()}'
            raise FeatureBuildError(
                f"{subject} names more than one face: "
                f"{', '.join(faces_named)}.",
                faces=tuple(faces_named),
                feature=name,
            )

    if face_ids:
        params = {
            'selector':      face_ids[0],
            'selector_kind': 'face',
            'whole_face':    True,
        }
        if size_si is not None:
            params[size_key] = size_si
        elif set_groups is not None and not edge_ids:
            # A face written inside sets= keeps that set and its
            # radius. It is still the whole face; it is not a
            # fillet with the radius dropped.
            stored = []
            for radius_si, raw in set_groups:
                stored.append({
                    'radius_si': radius_si,
                    'edges': [face_ids[0]] * len(raw) or [face_ids[0]],
                })
            params['sets'] = stored
            if len(stored) == 1:
                params['radius_si'] = stored[0]['radius_si']
    else:
        unique = []
        seen = set()
        for ident in edge_ids:
            if ident not in seen:
                seen.add(ident)
                unique.append(ident)
        params = {
            'selector':      unique[0],
            'selectors':     unique,
            'selector_kind': 'edge' if len(unique) == 1 else 'edges',
            'whole_face':    False,
        }
        if size_si is not None:
            params[size_key] = size_si
        if set_groups is not None:
            params['sets'] = [
                {'radius_si': radius_si, 'edges': list(group)}
                for radius_si, group in set_groups
            ]
    if radius_end_si is not None:
        params['radius_end_si'] = radius_end_si
    if later_features_ok:
        params['later_features_ok'] = True
    if tangent_chain is not None:
        params['tangent_chain'] = bool(tangent_chain)
    if distance2_si is not None:
        params['distance2_si'] = distance2_si
    if angle_rad is not None:
        params['angle_rad'] = angle_rad
    if flip:
        params['flip'] = True

    node = FeatureNode(
        name   = name or self._auto_name(prefix),
        kind   = kind,
        params = params,
    )
    return self._register_feature(node)
