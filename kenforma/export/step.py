"""
kenforma.export.step
====================
STEP AP214 export via pythonocc-core.

Architecture
------------
Authoring is SDF + feature tree; B-rep is only built at export time.

The export pipeline is:

    Part (feature tree)
        │
        ▼
    FeatureEvaluator  ← walks the active feature tree
        │  (evaluates each feature in order: extrude, cut, revolve, boolean…)
        ▼
    OCC BRep Shapes   ← pythonocc-core TopoDS_Shape objects
        │
        ▼
    BRep_Builder      ← assembles compound
        │
        ▼
    STEPCAFControl_Writer → .step file
        (OCAF document; G1 on tangent edges; per-face labels;
         XCAF colour on named faces that carry one;
         GeomTolerance and Part.dimensions when pmi=True)

pythonocc-core is optional; without it StepExporter raises
ExportUnavailableError with install instructions.

Patch-through
-------------
Implementation lives in ``kenforma.export._step``. Tests that
``patch('kenforma.export.step.X')`` or ``setattr`` on this module
still bind when ``X`` is one of:

    _occ_available
    _add_subshape_label
    _bind_active_faces
    _edge_length_mm
    _make_pipe_shell
    _outward_normal_at_station
    _pmi_unwrapped_errors
    _refuse_two_radius_if_unfit
    _resolved_organization

Those names are looked up at the call site via ``step_attr`` (or
an identity check on ``_pmi_unwrapped_errors``).
``geom_tolerance_available`` and ``FeatureEvaluator`` are called
from this facade, so a patch on this module binds without
``step_attr``.

ITAR note
---------
ITAR-controlled parts are never written without `allow_itar=True`.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import replace
import os
from pathlib import Path
from typing import Optional, TYPE_CHECKING
import zlib

from kenforma.export._step.errors import (
    BOOLEAN_STEP_WARN_KINDS,
    ExportUnavailableError,
    ExportError,
    ITARViolationError,
    PMIUnavailable,
    PMIUnbound,
    FeatureBuildError,
    RibBuildError,
    SweepNoVolume,
    SweepProfileNotClosed,
    SweepProfileFarFromPath,
    SweepSelfIntersection,
    SweepProfileHasHole,
    _BOOLEAN_FUZZY_TOLERANCE_MM,
    _HEAL_MAX_TOLERANCE_MM,
    _NATIVE_BOOLEAN_ALGO,
    _BOOLEAN_CONTACT_TOL_MM,
    _BOOLEAN_BUILD_ERROR_TEMPLATE,
    _BOOLEAN_BUILD_HINTS,
    BooleanBuildError,
    _unpickle_boolean_build_error,
    _boolean_build_error_message,
    _boolean_op_report,
    _boolean_op_warning_report,
    _boolean_algo_makers,
    _forward_boolean_op_warnings,
    _cause_for_pickle,
    _as_boolean_tools,
    _classify_imported_boolean_reason,
    _operand_brep_invalid,
    _imported_boolean_tangent,
    _boolean_surfaces_tangent,
    _imported_boolean_coplanar,
    _boolean_surfaces_coplanar,
    _faces_in_bounded_contact,
    _boolean_operand_surfaces,
    _dot,
    _sub,
    _length,
    _planes_coplanar,
    _cylinder_plane_tangent,
    _cylinders_tangent,
)

from kenforma.export._step.config import (
    _parse_axis_string,
    StepScheme,
    StepExportConfig,
    StepExportResult,
)

from kenforma.export._step.occ_util import (
    _occ_available,
    _CUT_VOLUME_EPS_MM3,
    _FUSE_INCLUSION_TOL_MM,
    _FUSE_BBOX_TOL_MM,
    _FUSE_MESH_DEFLECTION_MM,
    _FUSE_SHAPE_HASH_BOUND,
    _fuse_shape_hash,
    _FUSE_RIGID_SCALE_TOL,
    _FUSE_MIRROR_OR_SCALE_FORMS,
    _transform_points_mm,
    _trsf_form_code,
    _form_is_mirror_or_scale,
    _placement_is_rigid,
    _FuseCallCache,
    _translate_shape,
    _rotate_shape,
    _count_faces,
    _vertex_xyz,
    _outward_normal_at_station,
    _outward_normal_angle,
    _edge_as_oriented_in_face,
    _wire_edges_are_lines,
    _closed_valid_solid,
    _planar_ruled_polygon,
)

from kenforma.export._step.evaluator import (
    countersink_cone_or_refuse,
    _chain_lines_into_open_path,
    _chain_mixed_open_edges,
    CONE_PCURVE_SAMPLES,
    _chart_uv_mm,
    _interpolate_pcurve,
    _occ_surface_d0,
    cone_pcurve_chart_error_mm,
    _points_coplanar,
    FeatureEvaluator,
    refuse_style_spline_step_export_on_part,
)

_ORIG_FEATURE_EVALUATOR_EVALUATE = FeatureEvaluator.evaluate

from kenforma.export._step.sweep import (
    _sharp_polyline_legs,
    _make_pipe_shell,
    _pipe_shell,
    _keep_half_space,
    _miter_extension_mm,
    _frustum_piece,
    _miter_min_leg_mm,
    _raise_if_tight_miter_corners,
    _frustum_chain,
)

from kenforma.export._step.fillet_chamfer import (
    _two_adjacent_faces,
    chamfer_reference_face,
    _chamfer_mode,
    _STRIPE_STATUS,
    _chamfer_fault_size,
    _fillet_sets_are_edges,
    _unit_vec,
    _two_radius_law_start_xyz,
    _two_radius_start_text,
    _two_radius_law_of,
    _two_radius_closed_sentence,
    _two_radius_tangent_sentence,
    _two_radius_two_faces_sentence,
    _two_radius_not_planar_sentence,
    _two_radius_face_fit_sentence,
    _two_radius_brepcheck_sentence,
    _two_radius_build_fail_sentence,
    _two_radius_one_edge_sentence,
    _two_radius_edge_is_closed,
    _align_two_radius_to_first_vertex,
    _two_radius_face_is_planar,
    _refuse_two_radius_if_not_planar,
    _in_face_inward_n_cross_t,
    InFaceDirectionOutError,
    _in_face_inward_direction,
    _face_bbox_diagonal,
    _ray_edge_hit_distances,
    _ACUTE_END_RUNOFF_FRACTION,
    _END_INSET_VS_RUNOFF,
    _EDGE_END_INSET_FRACTION,
    _FACE_CLASSIFIER_TOL_MM,
    _EDGE_END_INSET_ABS_OVER_CLASSIFIER,
    _EDGE_END_INSET_ABS_MM,
    _EDGE_END_INSET_CAP_FRACTION,
    _runoff_mm,
    _IN_FACE_PROBE_FRACTION_OF_INSET,
    _ZERO_EDGE_LENGTH_MM,
    _edge_end_xyz,
    _edge_length_mm,
    _end_inset_mm,
    _end_probe_mm,
    _vertex_contains_xyz,
    _end_vertex_at_station,
    _edge_has_vertex,
    _inset_station_along_edge,
    _nearest_in_face_hit,
    _local_width_at_runoff_fraction,
    _in_face_extent_from_edge,
    _refuse_two_radius_if_unfit,
    _drop_periodic_seam_edges,
)

from kenforma.export._step.offset_analytic import (
    _offset_of_canonic_like_896,
    _rebuild_face_on_surface,
    _canonic_geom_from_analytic_attrs,
    _cylinder_solid_equivalent_to_offset_revolution,
    _torus_solid_equivalent_to_offset_leftover,
    _make_torus_solid,
    _any_perp3,
    _torus_wall_uv_span,
    _torus_meridian_span,
    _classify_offset_torus_face,
    _canonicalize_offset_torus_faces,
    _classify_offset_sphere_face,
    _canonicalize_offset_sphere_faces,
    _sphere_solid_equivalent_to_offset_leftover,
    _replace_offset_sphere_wall_keeping_planes,
    _sphere_leftover_plane_faces,
    _sphere_axis_from_plane_faces,
    _sphere_wall_sample_point,
    _sphere_wall_sample_points,
    _sphere_frame_from_meridians,
    _sphere_frame_candidates,
    _sphere_fresh_meridians_match_leftover,
    _sphere_planes_same_infinite,
    _orient_fresh_meridians_to_leftover,
    _sphere_same_parameter,
    _first_sphere_face,
    _sew_fresh_wall_and_original_planes,
    _sphere_canonic_geom,
    _first_sphere_surface,
    _reshape_replaced_faces,
    _sew_replaced_faces_keeping_planes,
    _make_sphere_solid,
    _sphere_wall_uv_span,
    _sphere_meridian_span,
    _classify_offset_cone_face,
    _canonicalize_offset_cone_faces,
    _cone_solid_equivalent_to_offset_leftover,
    _make_cone_solid,
    _classify_offset_plane_face,
    _canonicalize_offset_plane_faces,
    _classify_offset_cylinder_face,
    _canonicalize_offset_cylinder_faces,
    _cylinder_solid_equivalent_to_offset_leftover,
    _make_cylinder_solid,
    _cylinder_cap_span,
    _shape_as_solid,
    _first_wire,
    _offset_closed_wire,
    _make_prism_solid_from_face,
    _shape_face_count,
    _face_from_plane_wire,
    _make_revol_solid_from_face,
    _box_solid_equivalent_to_offset_plane_leftover,
    _make_box_solid,
    _box_span_from_planes,
    _collect_plane_attrs,
    _axis_aligned_box_span,
    _cone_cap_span,
    _cone_wall_uv_span,
    _cone_meridian_span,
    _canonicalize_offset_revolution_faces,
)

from kenforma.export._step.offset_conic import (
    _classify_offset_extruded_ellipse_face,
    _canonicalize_offset_extruded_ellipse_faces,
    _prism_solid_equivalent_to_offset_extruded_ellipse_leftover,
    _ellipse_wire,
    _offset_curve_ellipse_wire,
    _make_offset_ellipse_prism_solid,
    _extruded_ellipse_cap_span,
    _classify_offset_revolved_ellipse_face,
    _canonicalize_offset_revolved_ellipse_faces,
    _revol_solid_equivalent_to_offset_revolved_ellipse_leftover,
    _revolved_ellipse_meridian_span,
    _make_offset_ellipse_revol_solid,
    _classify_offset_extruded_hyperbola_face,
    _attach_hyperbola_u_span,
    _canonicalize_offset_extruded_hyperbola_faces,
    _prism_solid_equivalent_to_offset_extruded_hyperbola_leftover,
    _hyperbola_chord_wire,
    _offset_curve_hyperbola_wire,
    _make_offset_hyperbola_prism_solid,
    _extruded_hyperbola_cap_span,
    _classify_offset_revolved_hyperbola_face,
    _canonicalize_offset_revolved_hyperbola_faces,
    _revol_solid_equivalent_to_offset_revolved_hyperbola_leftover,
    _revolved_hyperbola_meridian_span,
    _make_offset_hyperbola_revol_solid,
    _classify_offset_extruded_parabola_face,
    _attach_parabola_u_span,
    _canonicalize_offset_extruded_parabola_faces,
    _prism_solid_equivalent_to_offset_extruded_parabola_leftover,
    _parabola_chord_wire,
    _offset_curve_parabola_wire,
    _make_offset_parabola_prism_solid,
    _extruded_parabola_cap_span,
    _classify_offset_revolved_parabola_face,
    _canonicalize_offset_revolved_parabola_faces,
    _revol_solid_equivalent_to_offset_revolved_parabola_leftover,
    _revolved_parabola_meridian_span,
    _make_offset_parabola_revol_solid,
)

from kenforma.export._step.offset_common import (
    _stored_is_unsafe_offset_or_bspline,
)

from kenforma.export._step.offset_spline import (
    _stored_extrusion_basis_is_bspline,
    _classify_offset_extruded_bezier_face,
    _attach_bezier_u_span,
    _canonicalize_offset_extruded_bezier_faces,
    _prism_solid_equivalent_to_offset_extruded_bezier_leftover,
    _bezier_from_poles,
    _bezier_chord_wire,
    _offset_curve_bezier_wire,
    _make_offset_bezier_prism_solid,
    _extruded_bezier_cap_span,
    _stored_revolution_basis_is_bspline,
    _classify_offset_revolved_bezier_face,
    _canonicalize_offset_revolved_bezier_faces,
    _revol_solid_equivalent_to_offset_revolved_bezier_leftover,
    _revolved_bezier_meridian_span,
    _make_offset_bezier_revol_solid,
    _classify_offset_extruded_bspline_face,
    _canonicalize_offset_extruded_bspline_faces,
    _prism_solid_equivalent_to_offset_extruded_bspline_leftover,
    _bspline_from_poles,
    _bspline_chord_wire,
    _offset_curve_bspline_wire,
    _make_offset_bspline_prism_solid,
    _extruded_bspline_cap_span,
    _classify_offset_revolved_bspline_face,
    _canonicalize_offset_revolved_bspline_faces,
    _revol_solid_equivalent_to_offset_revolved_bspline_leftover,
    _revolved_bspline_meridian_span,
    _make_offset_bspline_revol_solid,
    _classify_offset_bezier_surface_face,
    _canonicalize_offset_bezier_surface_faces,
    _solid_equivalent_to_offset_bezier_surface_leftover,
    _make_offset_bezier_surface_solid,
    _classify_offset_bspline_surface_face,
    _classify_offset_canal_face,
    _canonicalize_offset_canal_faces,
    _solid_equivalent_to_offset_canal_leftover,
    _make_offset_canal_solid,
    _classify_offset_pipe_face,
    _canonicalize_offset_pipe_faces,
    _solid_equivalent_to_offset_pipe_leftover,
    _make_offset_pipe_solid,
    _classify_offset_loft_face,
    _canonicalize_offset_loft_faces,
    _solid_equivalent_to_offset_loft_leftover,
    _make_offset_loft_solid,
    _canonicalize_offset_bspline_surface_faces,
    _solid_equivalent_to_offset_bspline_surface_leftover,
    _make_offset_bspline_surface_solid,
)

from kenforma.export._step.offset_quadric import (
    _classify_offset_nested_offset_face,
    _canonicalize_offset_nested_offset_faces,
    _solid_equivalent_to_offset_nested_offset_leftover,
    _make_offset_nested_offset_solid,
    _classify_offset_hyperboloid_face,
    _canonicalize_offset_hyperboloid_faces,
    _solid_equivalent_to_offset_hyperboloid_leftover,
    _make_offset_hyperboloid_solid,
    _classify_offset_paraboloid_face,
    _canonicalize_offset_paraboloid_faces,
    _solid_equivalent_to_offset_paraboloid_leftover,
    _make_offset_paraboloid_solid,
    _classify_offset_ellipsoid_face,
    _canonicalize_offset_ellipsoid_faces,
    _solid_equivalent_to_offset_ellipsoid_leftover,
    _make_offset_ellipsoid_solid,
    _classify_offset_hyperbolic_paraboloid_face,
    _canonicalize_offset_hyperbolic_paraboloid_faces,
    _solid_equivalent_to_offset_hyperbolic_paraboloid_leftover,
    _make_offset_hyperbolic_paraboloid_solid,
    _classify_offset_elliptic_paraboloid_face,
    _canonicalize_offset_elliptic_paraboloid_faces,
    _solid_equivalent_to_offset_elliptic_paraboloid_leftover,
    _make_offset_elliptic_paraboloid_solid,
    _classify_offset_elliptic_cone_face,
    _canonicalize_offset_elliptic_cone_faces,
    _solid_equivalent_to_offset_elliptic_cone_leftover,
    _make_offset_elliptic_cone_solid,
    _classify_offset_elliptic_cylinder_face,
    _canonicalize_offset_elliptic_cylinder_faces,
    _solid_equivalent_to_offset_elliptic_cylinder_leftover,
    _make_offset_elliptic_cylinder_solid,
    _classify_offset_hyperbolic_cylinder_face,
    _canonicalize_offset_hyperbolic_cylinder_faces,
    _solid_equivalent_to_offset_hyperbolic_cylinder_leftover,
    _make_offset_hyperbolic_cylinder_solid,
    _classify_offset_parabolic_cylinder_face,
    _canonicalize_offset_parabolic_cylinder_faces,
    _solid_equivalent_to_offset_parabolic_cylinder_leftover,
    _make_offset_parabolic_cylinder_solid,
    _classify_offset_hyperbolic_cone_face,
    _canonicalize_offset_hyperbolic_cone_faces,
    _solid_equivalent_to_offset_hyperbolic_cone_leftover,
    _make_offset_hyperbolic_cone_solid,
    _classify_offset_parabolic_cone_face,
    _canonicalize_offset_parabolic_cone_faces,
    _solid_equivalent_to_offset_parabolic_cone_leftover,
    _make_offset_parabolic_cone_solid,
    _classify_offset_other_face,
    _canonicalize_offset_other_faces,
    _solid_equivalent_to_offset_other_leftover,
    _make_offset_other_solid,
    _classify_offset_nested_offset_other_face,
    _canonicalize_offset_nested_offset_other_faces,
    _solid_equivalent_to_offset_nested_offset_other_leftover,
    _make_offset_nested_offset_other_solid,
    _classify_boolean_leftover_face,
    _classify_boolean_union_face,
    _classify_boolean_difference_face,
    _classify_boolean_intersection_face,
    _canonicalize_boolean_leftover_faces,
    _canonicalize_boolean_union_faces,
    _canonicalize_boolean_difference_faces,
    _canonicalize_boolean_intersection_faces,
    _solid_equivalent_to_boolean_leftover,
    _solid_equivalent_to_boolean_union_leftover,
    _solid_equivalent_to_boolean_difference_leftover,
    _solid_equivalent_to_boolean_intersection_leftover,
    _make_boolean_leftover_solid,
    _make_boolean_union_solid,
    _make_boolean_difference_solid,
    _make_boolean_intersection_solid,
)

from kenforma.export._step.pmi import (
    FACE_NAME_ATTRIBUTE,
    FACE_NAME_SEPARATOR,
    _OCC_GEOM_TOLERANCE_TYPE,
    _OCC_DIMENSION_TYPE,
    _count_g1_edges,
    _encode_g1_on_tangent_edges,
    _mark_same_radius_revolute_joins,
    _revolute_axis,
    _point_axis_distance,
    _revolute_radius_at,
    _face_normal_at_edge_mid,
    _edge_surfaces_are_g1,
    _pythonocc_version,
    _pmi_unavailable,
    _pmi_unwrapped_errors,
    geom_tolerance_available,
    dimension_available,
    presentation_available,
    draughting_available,
    datum_draughting_available,
    plus_minus_available,
    _face_label_value,
    _iter_occ_faces,
    _part_pose_trsf,
    _moved_occ_face,
    _match_on_unposed_then_map,
    _bind_active_faces,
    _label_is_null,
    _is_face_name_piece,
    split_face_names,
    join_face_names,
    _feature_name_for_export,
    _refuse_unwritable_face_name,
    _tdf_attr_type_name,
    _tdf_dump_text,
    _extended_string_text,
    _tdf_attr_string,
    _tdf_name_of,
    _tdf_comment_of,
    _set_tdf_name,
    _set_tdf_comment,
    _tdf_entry,
    _append_tdf_name,
    _append_tdf_comment,
    _add_subshape_label,
    _attach_named_face_labels,
    _quantity_color,
    _color_types,
    _set_label_color,
    _label_has_color,
    _named_face_rgb,
    _attach_named_face_colors,
    _cited_datum_letters,
    _undeclared_pmi_datum_message,
    _refuse_unwritable_pmi,
    _occ_enum,
    _set_geom_tolerance_object,
    _material_modifier_enum,
    _fill_geom_tolerance_object,
    _attach_one_datum,
    _attach_one_tolerance,
    _set_dimension_object,
    _fill_dimension_object,
    _apply_plus_minus,
    _bind_dimension_to_faces,
    _attach_one_dimension,
    _placement_for_pmi_record,
    _apply_presentation,
    _apply_draughting,
    _apply_datum_draughting,
    _draughting_shape,
    _set_presentation,
    _presentation_x_direction,
    _gp_pnt,
    _gp_dir,
    _call_gp,
    xcaf_dimension_values,
    xcaf_dimension_planes,
    xcaf_dimension_presentations,
    _attach_pmi,
)

from kenforma.export._step.writer import (
    _part_source_path,
    _resolved_organization,
    _write_header,
    _dedupe_warnings,
    _enable_subshape_names,
    _xcaf_document_with_shape,
    _step_writer_for_header,
)

if TYPE_CHECKING:
    from kenforma.part import Part

# D1 §C3 CAF key kenforma/face_name is FACE_NAME_ATTRIBUTE.



class StepExporter:
    """
    Export a Kenforma Part to a STEP file.

    Usage
    -----
        from kenforma.export import StepExporter, StepExportConfig

        exporter = StepExporter(config=StepExportConfig(author='A. Duggleby'))
        result   = exporter.export(part, '/path/to/output.step')

        if result.success:
            print(f"Written {result.file_size_bytes} bytes to {result.path}")
        else:
            for e in result.errors:
                print(f"Error: {e}")

    Parameters
    ----------
    config : StepExportConfig, optional
        Export configuration. Defaults to StepExportConfig().
    """

    def __init__(self, config: Optional[StepExportConfig] = None):
        self._config = config or StepExportConfig()

    def export(self, part: 'Part', output_path: str | Path) -> StepExportResult:
        """
        Export part to STEP file.

        Parameters
        ----------
        part : Part
            The Part to export.
        output_path : str or Path
            Destination .step file path. Parent directory must exist.

        Returns
        -------
        StepExportResult
        """
        output_path = Path(output_path)
        warnings: list[str] = []
        errors:   list[str] = []

        # ── Export-control check ──────────────────────────────────────────────
        # `Part.classification` is the public attribute the runner attaches
        # from the file's header; `_classification` is its backing store and
        # still works for a caller that sets it directly. Before the runner
        # attached anything, this read `_classification` and found nothing on
        # every real part, so the gate never fired outside its own tests.
        from kenforma.runner import Classification
        classification = getattr(part, 'classification', None)
        if classification is None:
            classification = getattr(part, '_classification', None)
        if classification in (Classification.ITAR, Classification.CLASSIFIED):
            if not self._config.allow_itar:
                raise ITARViolationError(
                    f"Part '{part.name}' is {classification.value}. "
                    f"Set allow_itar=True in StepExportConfig to override."
                )

        # ── OCC availability ──────────────────────────────────────────────────
        if not _occ_available():
            raise ExportUnavailableError(
                "pythonocc-core is required for STEP export.\n"
                "Install: conda install -c conda-forge pythonocc-core"
            )

        # D7 §5: refuse pmi=True before any document is built when the
        # wrapper cannot carry a GeomToleranceObject onto a label.
        # ITAR already ran; a controlled part never reaches here.
        if self._config.pmi and not geom_tolerance_available():
            raise _pmi_unavailable()

        # Style splines build as OCC B-spline edges. STEP write is later.
        try:
            refuse_style_spline_step_export_on_part(part)
        except FeatureBuildError as e:
            return StepExportResult(success=False, errors=[str(e)])

        # ── Fast-path content-addressed STEP output cache ─────────────────────
        step_cache_key = _step_output_cache_key(part, self._config)
        if step_cache_key is not None and step_cache_key in _STEP_OUTPUT_CACHE:
            compressed, c_shapes, c_faces, c_warnings = _STEP_OUTPUT_CACHE[step_cache_key]
            _STEP_OUTPUT_CACHE.move_to_end(step_cache_key)
            raw_step = zlib.decompress(compressed)
            output_path.write_bytes(raw_step)
            return StepExportResult(
                success=True,
                path=output_path,
                n_shapes=c_shapes,
                n_faces=c_faces,
                file_size_bytes=len(raw_step),
                warnings=list(c_warnings),
                errors=[],
            )

        # ── Evaluate feature tree → OCC shapes ───────────────────────────────
        evaluator = FeatureEvaluator(part)
        try:
            compound, shapes = evaluator.evaluate()
            warnings.extend(evaluator.warnings)
        except Exception as e:
            # Deliberately broad — OCC exception types are diverse and
            # not consistently importable. evaluator.evaluate() is the
            # outermost boundary of the OCC-touching code; surface any
            # failure as a clean error in the export result.
            return StepExportResult(
                success=False, errors=[f"Feature evaluation failed: {e}"]
            )

        warnings = _dedupe_warnings(warnings)
        n_shapes = len(shapes)
        n_faces = _count_faces(compound) if n_shapes else 0

        if n_shapes == 0:
            # An empty compound is a real failure, not a warning. The
            # generator script reports phase='export' as success based
            # on success=True; without this gate, empty STEP files
            # silently pass through and only show up downstream
            # (e.g. as Spike 2's "bbox=void"). Surface as a hard error
            # so the kenforma export pipeline catches it immediately.
            #
            # A bar parked on a sketch (or every solid suppressed) did
            # not fail to extrude. That is NoActiveSolid, not the
            # "at least one extrude succeeded" text below.
            #
            # ``warnings`` already holds ``evaluator.warnings`` — do
            # not concatenate them again (STATUS §4 item 8).
            from kenforma.part.active import (
                has_active_solid, no_active_solid_error,
            )
            if not has_active_solid(part):
                err = no_active_solid_error(part)
                return StepExportResult(
                    success=False,
                    n_shapes=0,
                    n_faces=0,
                    errors=[f'{type(err).__name__}: {err}'],
                    warnings=warnings,
                    error_kind=type(err).__name__,
                )
            return StepExportResult(
                success=False,
                n_shapes=0,
                n_faces=0,
                errors=[
                    "No shapes were produced from the feature tree. "
                    "Check that at least one extrude or revolve feature "
                    "succeeded — see the per-feature warnings list (also "
                    "in this result) for details on which features were "
                    "skipped or failed."
                ],
                warnings=warnings,
            )

        try:
            bindings = _bind_active_faces(compound, part)
        except Exception as exc:                   # noqa: BLE001
            if self._config.pmi:
                raise
            warnings.append(
                f'Named-face labels skipped: {type(exc).__name__}: {exc}')
            bindings = {}
        if self._config.pmi:
            _refuse_unwritable_pmi(part, bindings)

        # ── Write STEP ────────────────────────────────────────────────────────
        try:
            from OCC.Core.IFSelect import IFSelect_RetDone
            from OCC.Core.Interface import Interface_Static
            from OCC.Core.STEPCAFControl import STEPCAFControl_Writer

            # Construct the writer *before* setting the statics —
            # constructing one is what registers them. SetCVal before
            # that is a no-op and the file comes out AP214 anyway
            # (spikes/drawings/ap242_pmi_spike.py). pmi=True switches
            # the schema to AP242DIS after the writer exists.
            writer = STEPCAFControl_Writer()
            schema = ('AP242DIS' if self._config.pmi
                      else self._config.scheme.value)
            Interface_Static.SetCVal('write.step.schema', schema)
            Interface_Static.SetCVal('write.step.unit', 'MM')
            _enable_subshape_names()

            if hasattr(writer, 'SetNameMode'):
                writer.SetNameMode(True)
            if hasattr(writer, 'SetColorMode'):
                writer.SetColorMode(True)
            if self._config.pmi and hasattr(writer, 'SetDimTolMode'):
                writer.SetDimTolMode(True)

            part_name = getattr(part, 'name', None) or 'Kenforma Part'
            doc, face_labels = _xcaf_document_with_shape(
                compound, str(part_name), part=part, bindings=bindings)
            if self._config.pmi:
                _attach_pmi(doc, part, face_labels)
            transferred = writer.Transfer(doc)
            if transferred is False:
                return StepExportResult(
                    success=False,
                    n_shapes=n_shapes,
                    n_faces=n_faces,
                    errors=[
                        "STEPCAFControl_Writer.Transfer() refused the document"
                    ],
                    warnings=warnings,
                )

            # FILE_NAME: the part's name, the author and the
            # organisation. Set *after* Transfer, because Transfer is
            # what populates the model this header is written onto.
            _write_header(_step_writer_for_header(writer), part, self._config)

            status = writer.Write(str(output_path))
            if status != IFSelect_RetDone:
                return StepExportResult(
                    success=False,
                    n_shapes=n_shapes,
                    n_faces=n_faces,
                    errors=[
                        f"STEPCAFControl_Writer.Write() returned status {status}"
                    ],
                    warnings=warnings,
                )

        except (PMIUnavailable, PMIUnbound):
            raise
        except ExportError as e:
            # The desktop Export menu calls export_step and does not
            # catch ExportError. A feature name containing ' | '
            # must come back as success=False, not abort the Qt slot.
            return StepExportResult(
                success=False,
                n_shapes=n_shapes,
                n_faces=n_faces,
                errors=[str(e)],
                warnings=warnings,
            )
        except Exception as e:
            # Deliberately broad — OCC's STEPCAFControl_Writer can raise
            # Standard_Failure, RuntimeError, or filesystem-related errors,
            # none of which share a common importable base. Surface any
            # write failure as a clean error. PMI refusals re-raise
            # above: a swallowed PMIUnavailable would look like a
            # successful AP214 file with no tolerances.
            return StepExportResult(
                success=False,
                n_shapes=n_shapes,
                n_faces=n_faces,
                errors=[f"STEP write failed: {e}"],
                warnings=warnings,
            )

        file_size = output_path.stat().st_size if output_path.exists() else 0

        if step_cache_key is not None and output_path.exists() and file_size > 0:
            try:
                _STEP_OUTPUT_CACHE[step_cache_key] = (
                    zlib.compress(output_path.read_bytes(), level=3),
                    n_shapes,
                    n_faces,
                    tuple(warnings),
                )
                _STEP_OUTPUT_CACHE.move_to_end(step_cache_key)
                while len(_STEP_OUTPUT_CACHE) > _STEP_OUTPUT_CACHE_MAX:
                    _STEP_OUTPUT_CACHE.popitem(last=False)
            except Exception:
                pass

        return StepExportResult(
            success=True,
            path=output_path,
            n_shapes=n_shapes,
            n_faces=n_faces,
            file_size_bytes=file_size,
            warnings=warnings,
            errors=errors,
        )



# ── Convenience function ──────────────────────────────────────────────────────

_STEP_OUTPUT_CACHE: OrderedDict[str, tuple[bytes, int, int, tuple[str, ...]]] = OrderedDict()
_STEP_OUTPUT_CACHE_MAX = 16


def clear_step_output_cache() -> None:
    """Clear the in-process content-addressed STEP output cache."""
    _STEP_OUTPUT_CACHE.clear()


def _step_output_cache_key(part, config: StepExportConfig) -> Optional[str]:
    """Compute a deterministic key for caching serialized AP214 STEP bytes."""
    if os.environ.get('KENFORMA_STEP_CACHE', '1') == '0':
        return None
    if config.pmi or config.exploded or config.explode_view is not None:
        return None
    try:
        from kenforma.geometry.hashing import part_geometry_hash
        from kenforma.geometry.persistent_brep_cache import compute_cache_key
        from kenforma.export._step import pmi as _pmi_mod
        from kenforma.export._step import writer as _writer_mod

        # Skip cache if a test monkeypatched header/binding/evaluator hooks on this facade.
        if (
            _bind_active_faces is not _pmi_mod._bind_active_faces
            or _resolved_organization is not _writer_mod._resolved_organization
            or FeatureEvaluator.evaluate is not _ORIG_FEATURE_EVALUATOR_EVALUATE
        ):
            return None

        geom_hash = part_geometry_hash(part)
        face_reg = getattr(part, '_face_registry', None)
        named_faces = (
            face_reg.all_faces()
            if (face_reg is not None and hasattr(face_reg, 'all_faces'))
            else ()
        )
        colors = sorted(
            (
                str(getattr(nf, 'identifier', '')),
                str(getattr(nf, 'display_name', '')),
                repr(_pmi_mod._named_face_rgb(nf)),
            )
            for nf in named_faces
        )
        pose = getattr(part, '_pose', None)
        if pose is None:
            pose_key = None
        elif hasattr(pose, 'ravel'):
            pose_key = tuple(round(float(x), 12) for x in pose.ravel())
        else:
            pose_key = repr(pose)
        return compute_cache_key(
            'step_output_v1',
            {
                'geom_hash': geom_hash,
                'part_name': str(getattr(part, 'name', '') or ''),
                'scheme': str(config.scheme.value),
                'author': str(getattr(config, 'author', '') or ''),
                'org': str(_resolved_organization(part, config)),
                'colors': colors,
                'pose': pose_key,
            },
        )
    except Exception:
        return None


def export_step(
    part,
    path:       str | Path,
    config:     Optional[StepExportConfig] = None,
    allow_itar: bool = False,
    pmi:        bool = False,
    exploded:   bool = False,
    explode_view: Optional[str] = None,
) -> StepExportResult:
    """
    Convenience wrapper: export a Part or Assembly to a STEP file.

    An ``Assembly`` is written as an XCAF assembly: one prototype per
    unique part and a ``TopLoc_Location`` per instance (shared TShape).
    Part export is unchanged. ``pmi=True`` stays part-only; an
    assembly then writes geometry and warns.

    Parameters
    ----------
    part : Part or Assembly
    path : str or Path
        Output .step file path.
    config : StepExportConfig, optional
    allow_itar : bool
        If True, allows ITAR-controlled parts or assemblies to be exported.
    pmi : bool
        If True, write semantic geometric tolerances and
        ``Part.dimensions`` under AP242. Assembly export skips PMI.

    Returns
    -------
    StepExportResult
    """
    cfg = config if config is not None else StepExportConfig(
        allow_itar=allow_itar, pmi=pmi)
    if exploded or explode_view is not None:
        cfg = replace(cfg, exploded=exploded or cfg.exploded,
                      explode_view=explode_view or cfg.explode_view)
    from kenforma.export.step_assembly import (
        _export_assembly_step, _is_assembly,
    )
    if _is_assembly(part):
        return _export_assembly_step(part, path, cfg)
    return StepExporter(cfg).export(part, path)
