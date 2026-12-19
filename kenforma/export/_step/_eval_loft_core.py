"""Core loft and centerline-loft evaluation mixin for FeatureEvaluator."""

from __future__ import annotations

from kenforma.export._step.errors import FeatureBuildError
from kenforma.export._step.occ_util import _planar_ruled_polygon


class EvalLoftCoreMixin:
    def _loft_centerline_solid(self, node, params, wires, centerline_name):
        """MakePipeShell along ``centerline`` with every section added."""
        from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell

        if not isinstance(centerline_name, str):
            raise FeatureBuildError(
                f"'{node.name}': centerline {centerline_name!r} is "
                "not a sketch name."
            )
        sk, plane_obj = self._sketches_by_name.get(
            centerline_name, (None, None))
        if sk is None:
            raise FeatureBuildError(
                f"'{node.name}': centerline {centerline_name!r} is "
                "not a sketch in this part, so there is no curve "
                "to loft along."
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
                "produced no solid."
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
                "another profile, until there is something to loft "
                "through."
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
                    "sketch in this part, so there is no profile to "
                    "loft through."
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
                    "counts need T4 vertex correspondence."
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
                    "sketch name."
                )
            sk, plane_obj = self._sketches_by_name.get(
                sketch_name, (None, None))
            if sk is None:
                raise FeatureBuildError(
                    f"'{node.name}': guide {sketch_name!r} is not a "
                    "sketch in this part, so there is no curve to "
                    "loft along."
                )
            guides.append(self._open_wire(
                sk, plane_obj, node, role='guide'))

        connectors = params.get('connectors')
        centerline_name = params.get('centerline')
        if connectors and guide_names:
            raise FeatureBuildError(
                f"loft {node.name}: connectors and guides together "
                "are not supported yet."
            )
        if centerline_name and guide_names:
            raise FeatureBuildError(
                f"loft {node.name}: centerline and guides together "
                "are not supported yet."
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
                        "sections produced no solid."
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
                    "BRepOffsetAPI_MakePipeShell and no AddGuide, "
                    "so a loft with guides cannot be built."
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
                    "produced no solid."
                )
            return shape

        smooth_param = params.get('smooth')
        ruled = (smooth_param is False) or (len(wires) == 2 and not smooth_param)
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
        if ruled and len(wires) == 2 and not optioned:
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
                "may not be closed, or their vertices may not "
                "correspond. This refuses rather than exporting a "
                "part without the loft its author asked for."
            ) from exc

        if shape is None or shape.IsNull():
            raise FeatureBuildError(
                f"'{node.name}': loft through {len(wires)} sections "
                "produced no solid."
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

    @property
    def warnings(self) -> list[str]:
        return self._warnings
