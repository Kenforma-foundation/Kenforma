"""
tests/test_shell_builds.py
==========================
A shell hollows the current solid, names inner/outer, and exports.

``shell`` has left ``UNBUILT_FEATURE_KINDS``. The evaluator runs
``BRepOffsetAPI_MakeThickSolid`` with an empty opening list to
offset every face inward, then cuts that inner body out of the
solid; the propagator names ``.inner`` / ``.outer`` and keeps the
host faces that survive; the GLSL compiler onions the current
field (``sdf_subtract(d, d + t)``) so a box and a cylinder both
show the cavity.

What is in this slice
---------------------
* ``Part.shell(thickness, openings=…, face_thickness=…)`` on the
  current solid. Uniform offset by default; omit openings for a
  closed hollow, or pass named faces so the cavity opens through
  them. A non-empty ``face_thickness`` map overrides the wall on
  remaining faces. The maker is ``BRepOffset_MakeOffset``.
* Faces named ``<Skin>.inner`` and ``<Skin>.outer``. Existing
  host names stay where those faces survive; opened faces
  are ``REMOVED``.
* The viewport onions a closed shell, or punches a box /
  cylinder face when openings name those faces (matched by
  binder normal, not a ``.top`` / ``.bottom`` suffix). A
  non-empty ``face_thickness`` map insets a known box seed per
  side, or a Z-cylinder's caps, by plane normal. An open shell after
  ``Part.draft`` intersects that inset with each recorded
  plane (G1). A later pad, fillet, hole, or boolean between
  the seed and the shell drops the inset seed (G2); the
  convex-radius refusal stays. An opening the planes cannot
  express, or an outward draft, falls back to the closed
  onion and records ``_viewport_omissions`` (G5, internal).

What is not
-----------
* Openings on a seed this compiler never drew — those take
  the G5 closed onion and name the feature.
* A seed this compiler never drew still has no cavity — the
  onion applies to the current field, not to a reconstructed
  B-rep.
* The four booleans. Decision 9 (booleans export with a
  warning) is untouched; those kinds stay in
  ``UNBUILT_FEATURE_KINDS``. ``loft`` stays built.
"""

from __future__ import annotations

import inspect
from pathlib import Path

import pytest

from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm
from kenforma.ui.gl.compiler import GlslSdfCompiler

REPO_ROOT = Path(__file__).resolve().parent.parent

#: 10 mm cube, 1 mm wall. Outer 1000 mm³ minus inner 8³ = 488 mm³.
_BOX_MM = 10.0
_WALL_MM = 1.0
_HOLLOW_MM3 = (_BOX_MM ** 3) - ((_BOX_MM - 2.0 * _WALL_MM) ** 3)


def box(*, shelled: bool) -> Part:
    """A 10 mm cube on XY, optionally hollowed by 1 mm."""
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='shell_probe', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                     (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
        return sk

    part.extrude(outline, depth=10 * mm, name='Boss')
    if shelled:
        part.shell(1 * mm, name='Skin')
    return part


def names(part: Part) -> list[str]:
    return sorted(f.identifier for f in part._face_registry.all_faces())


def cylinder(*, shelled: bool, wall=None) -> Part:
    """A 10 mm-radius, 10 mm-tall disc on XY, optionally hollowed."""
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='circle_shell', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        o = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(o, radius=10 * mm, name='outer')
        return sk

    part.extrude(disc, depth=10 * mm, name='Boss')
    if shelled:
        part.shell(wall if wall is not None else 1 * mm, name='Skin')
    return part


# ── The set is one definition, read by both sides ────────────────────────────


class TestTheUnbuiltKindsAreOneDefinition:

    def test_shell_is_not_in_it(self):
        assert 'shell' not in UNBUILT_FEATURE_KINDS

    def test_loft_stays_out_of_it(self):
        """Shipping a shell must not put loft back."""
        assert 'loft' not in UNBUILT_FEATURE_KINDS

    def test_smooth_union_stays_in_it(self):
        """Union / difference / intersection now build."""
        assert {'smooth_union'} <= UNBUILT_FEATURE_KINDS
        assert not ({'union', 'difference', 'intersection'}
                    & UNBUILT_FEATURE_KINDS)

    def test_the_evaluator_handles_shell_before_the_stub_branch(self):
        from kenforma.features import get_feature
        from kenforma.geometry.format_spec import step_export_source
        source = step_export_source()
        assert 'plugin_spec.occ_eval' in source
        assert get_feature('shell').occ_eval == 'kenforma.features.shell:eval_shell'
        assert 'def _shell(' in source
        assert 'BRepOffset_MakeOffset' in source
        assert 'MakeThickSolid' in source
        assert 'SetOffsetOnFace' in source
        chain = source.split('def _refuse_mixed_shell_tangent_chain', 1)[1]
        chain = chain.split('def _refuse_mixed_shell_concave_blend', 1)[0]
        assert 'if not override_faces:' in chain
        assert chain.index('if not override_faces:') < chain.index(
            'breplib.EncodeRegularity')
        assert 'BRepBuilderAPI_Copy' in chain

    def test_every_kind_in_it_is_one_the_evaluator_skips(self):
        handled_earlier = {
            'extrude', 'cut_extrude', 'revolve', 'sweep',
            'pattern_linear', 'pattern_circular', 'mirror',
            'fillet', 'chamfer', 'loft', 'shell', 'draft', 'rib',
            'thicken', 'offset_face', 'delete_face',
        }
        assert not (UNBUILT_FEATURE_KINDS & handled_earlier)


# ── API, no OpenCASCADE ──────────────────────────────────────────────────────


class TestPartShell:

    def test_it_registers_the_feature(self):
        part = box(shelled=True)
        node = part._feature_index['Skin']
        assert node.kind == 'shell'
        assert node.params['thickness_si'] == pytest.approx(0.001, rel=1e-9)
        assert 'face_thickness' not in node.params

    def test_a_bare_float_is_refused(self):
        part = box(shelled=False)
        with pytest.raises(TypeError, match='Quantity'):
            part.shell(1.0, name='Nope')

    def test_a_zero_thickness_is_refused(self):
        part = box(shelled=False)
        with pytest.raises(ValueError, match='positive'):
            part.shell(0 * mm, name='Nope')

    def test_a_negative_thickness_is_refused(self):
        part = box(shelled=False)
        with pytest.raises(ValueError, match='positive'):
            part.shell(-1 * mm, name='Nope')

    def test_openings_are_stored_as_identifiers(self):
        part = box(shelled=False)
        node = part.shell(1 * mm, openings='Boss.top', name='Tray')
        assert node.params['openings'] == ['Boss.top']
        assert part._face_registry.get('Boss.top').status.name == 'REMOVED'

    def test_an_unknown_opening_raises_now(self):
        part = box(shelled=False)
        with pytest.raises(KeyError):
            part.shell(1 * mm, openings='NoSuch.top', name='Nope')

    def test_an_open_top_is_not_a_closed_void(self):
        """GLSL and the registry treat the opened face as gone."""
        part = box(shelled=False)
        part.shell(1 * mm, openings='Boss.top', name='Tray')
        from kenforma.ui.gl.compiler import GlslSdfCompiler
        glsl = GlslSdfCompiler().compile(part)
        assert 'sdf_subtract' in glsl
        assert part._face_registry.get('Boss.top').status.name == 'REMOVED'
        assert 'Tray.inner' in names(part)

    def test_the_evaluator_can_bind_an_opening_this_shell_removed(self):
        """OCC `_shell` must see the face this feature itself opened.

        Propagation marks the opening REMOVED at authoring. The
        ACTIVE-only ``named_face`` path is correct for a later
        fillet; it is wrong for resolving this shell's own openings.
        """
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        part = box(shelled=False)
        node = part.shell(1 * mm, openings='Boss.top', name='Tray')
        named = FeatureEvaluator(part)._shell_opening_face(node, 'Boss.top')
        assert named.identifier == 'Boss.top'
        assert named.status.name == 'REMOVED'
        assert named.provenance[-1] == 'Tray'

        other = type('_Other', (), {'name': 'Other', 'kind': 'shell'})()
        with pytest.raises(FeatureBuildError, match='not an active face'):
            FeatureEvaluator(part)._shell_opening_face(other, 'Boss.top')

        with pytest.raises(FeatureBuildError, match='not a face'):
            FeatureEvaluator(part)._shell_opening_face(node, 'NoSuch.top')


# ── Naming, no OpenCASCADE ───────────────────────────────────────────────────


class TestAShellNamesItsFaces:

    def test_inner_and_outer_are_named(self):
        got = names(box(shelled=True))
        assert 'Skin.inner' in got
        assert 'Skin.outer' in got

    def test_the_host_faces_survive(self):
        """A shell does not replace Boss.top with Skin.outer."""
        got = names(box(shelled=True))
        assert 'Boss.top' in got
        assert 'Boss.bottom' in got
        assert any(n.startswith('Boss.side_') for n in got)

    def test_the_new_names_resolve(self):
        part = box(shelled=True)
        assert part.named_face('Skin.inner').identifier == 'Skin.inner'
        assert part.named_face('Skin.outer').identifier == 'Skin.outer'
        assert part.named_face('Boss.top').identifier == 'Boss.top'

    def test_the_unbuilt_pin_is_inverted(self):
        """The old miss ('shell' / 'does not build') is the defect
        this file exists to invert."""
        part = box(shelled=True)
        face = part.named_face('Skin.inner')
        assert face.identifier == 'Skin.inner'
        with pytest.raises(KeyError) as caught:
            part.named_face('Skin.anything')
        message = str(caught.value)
        assert 'does not build' not in message

    def test_the_box_alone_names_no_shell_faces(self):
        got = names(box(shelled=False))
        assert 'Skin.inner' not in got
        assert 'Skin.outer' not in got


# ── Viewport ─────────────────────────────────────────────────────────────────


class TestTheViewportDrawsTheCavity:

    def test_a_box_shell_changes_the_emitted_scene(self):
        compiler = GlslSdfCompiler()
        baseline = compiler.compile(box(shelled=False))
        emitted = compiler.compile(box(shelled=True))
        assert emitted != baseline
        assert 'sdf_subtract' in emitted
        # The 10 mm cube is a polygon walk, not the sdf_box fast path.
        # What the shell adds is the onion of that field, not a second box.
        assert '+ 0.001000' in emitted

    def test_the_field_is_negative_in_the_wall_and_positive_in_the_cavity(self):
        """The isosurface, not just the string. Mid-wall is inside
        the hollow solid; the cube centre is the cavity."""
        from kenforma.gpu.glsl_eval import compile_part_field
        import numpy as np

        field = compile_part_field(box(shelled=True))
        wall = field(np.array([[0.0005, 0.005, 0.005]]))
        cavity = field(np.array([[0.005, 0.005, 0.005]]))
        outside = field(np.array([[0.05, 0.05, 0.05]]))
        assert wall[0] < 0.0
        assert cavity[0] > 0.0
        assert outside[0] > 0.0

    def test_a_circle_shell_changes_the_emitted_scene(self):
        """The old miss: a cylinder built in STEP and stayed solid
        in the shader. The onion has to reach that seed too."""
        compiler = GlslSdfCompiler()
        baseline = compiler.compile(cylinder(shelled=False))
        emitted = compiler.compile(cylinder(shelled=True))
        assert emitted != baseline
        assert 'sdf_subtract' in emitted
        assert 'sdf_cylinder_z' in emitted

    def test_the_cylinder_field_is_negative_in_the_wall_and_positive_in_the_cavity(self):
        """Lateral mid-wall and the bottom cap are inside the hollow
        solid; the axis at mid-height is the cavity."""
        from kenforma.gpu.glsl_eval import compile_part_field
        import numpy as np

        field = compile_part_field(cylinder(shelled=True))
        lateral = field(np.array([[0.0095, 0.0, 0.005]]))
        cap = field(np.array([[0.0, 0.0, 0.0005]]))
        cavity = field(np.array([[0.0, 0.0, 0.005]]))
        outside = field(np.array([[0.05, 0.0, 0.005]]))
        assert lateral[0] < 0.0
        assert cap[0] < 0.0
        assert cavity[0] > 0.0
        assert outside[0] > 0.0

    def test_a_box_without_a_shell_stays_solid(self):
        """The onion is a shell op, not a rewrite of every extrude."""
        from kenforma.gpu.glsl_eval import compile_part_field
        import numpy as np

        emitted = GlslSdfCompiler().compile(box(shelled=False))
        assert 'sdf_subtract' not in emitted
        field = compile_part_field(box(shelled=False))
        centre = field(np.array([[0.005, 0.005, 0.005]]))
        outside = field(np.array([[0.05, 0.05, 0.05]]))
        assert centre[0] < 0.0
        assert outside[0] > 0.0

    def test_a_cylinder_without_a_shell_stays_solid(self):
        from kenforma.gpu.glsl_eval import compile_part_field
        import numpy as np

        emitted = GlslSdfCompiler().compile(cylinder(shelled=False))
        assert 'sdf_subtract' not in emitted
        field = compile_part_field(cylinder(shelled=False))
        axis = field(np.array([[0.0, 0.0, 0.005]]))
        outside = field(np.array([[0.05, 0.0, 0.005]]))
        assert axis[0] < 0.0
        assert outside[0] > 0.0

    def test_a_shell_with_no_body_does_not_invent_one(self):
        """STEP refuses a shell with no solid. The viewport must not
        grow a cavity the B-rep will not have.

        The featureless part is the empty field. A shell node that
        emits no SDF keeps the skipped-seed placeholder, not a cavity.
        """
        empty = Part(units=UnitSystem(length=mm, angle=degree),
                     name='empty_shell', material=Material.aluminum())
        baseline = GlslSdfCompiler().compile(empty)
        assert 'float d1 = 1e9;' in baseline
        empty.shell(1 * mm, name='Skin')
        emitted = GlslSdfCompiler().compile(empty)
        assert 'sdf_subtract' not in emitted
        assert 'sdf_box' in emitted
        assert emitted != baseline

    def test_a_wall_thicker_than_the_solid_is_refused(self):
        """STEP and the viewport both refuse; the error panel sees it."""
        from kenforma.export.step import FeatureBuildError

        part = box(shelled=False)
        part.shell(20 * mm, name='TooThick')
        with pytest.raises(FeatureBuildError, match='TooThick') as caught:
            GlslSdfCompiler().compile(part)
        assert 'thicker than the solid' in str(caught.value)

    def test_a_filleted_cube_that_is_also_too_thick_uses_curvature(self):
        """#3126 viewport half: both conditions, curvature sentence."""
        from kenforma.export.step import FeatureBuildError
        from kenforma.geometry._propagation import (
            format_shell_curvature_error,
        )

        part = box(shelled=False)
        part.fillet(part.named_face('Boss.top'), radius=1 * mm, name='TopRound')
        part.shell(20 * mm, name='Skin')
        expected = format_shell_curvature_error(
            'Skin', 0.020, 0.001, 'Boss.top.fillet')
        with pytest.raises(FeatureBuildError) as caught:
            GlslSdfCompiler().compile(part)
        assert str(caught.value) == expected
        assert 'thicker than the solid' not in str(caught.value)

    def test_a_wall_past_a_cylinder_radius_is_refused(self):
        from kenforma.export.step import FeatureBuildError
        from kenforma.geometry._propagation import (
            format_shell_curvature_error,
        )

        part = _r5_h20_cylinder()
        part.shell(6 * mm, openings='Boss.top', name='Skin')
        with pytest.raises(FeatureBuildError) as caught:
            GlslSdfCompiler().compile(part)
        assert str(caught.value) == format_shell_curvature_error(
            'Skin', 0.006, 0.005, 'Boss.lateral')

    def test_shell_is_listed_as_emitted(self):
        import kenforma.ui.gl.compiler as compiler
        doc = compiler.__doc__ or ''
        after = doc.split('Feature kinds this compiler emits', 1)[1]
        emit = after.split('Feature kinds this compiler skips', 1)[0]
        assert 'shell' in emit
        assert 'onion' in emit or 'd + t' in emit


def _sdf_scene(part: Part) -> str:
    src = GlslSdfCompiler().compile(part)
    return src[src.find('float sdf_scene'):]


class TestPerFaceViewportField:
    """G3: box / Z-cylinder ``face_thickness``. Uniform GLSL is unchanged."""

    def test_uniform_closed_box_glsl_is_byte_identical(self):
        scene = _sdf_scene(box(shelled=True))
        assert scene == (
            'float sdf_scene(vec3 p) {\n'
            '    float d1 = _poly1(p.xy);\n'
            '    float d2 = length(max(vec2(d1, abs(p.z - 0.005000) - 0.005000), 0.0))'
            ' + min(max(d1, abs(p.z - 0.005000) - 0.005000), 0.0);\n'
            '    float d3 = d2 + 0.001000;\n'
            '    float d4 = sdf_subtract(d2, d3);\n'
            '    return d4;\n'
            '}\n'
        )

    def test_uniform_open_box_glsl_is_byte_identical(self):
        part = box(shelled=False)
        part.shell(1 * mm, openings='Boss.top', name='Tray')
        scene = _sdf_scene(part)
        assert scene == (
            'float sdf_scene(vec3 p) {\n'
            '    float d1 = _poly1(p.xy);\n'
            '    float d2 = length(max(vec2(d1, abs(p.z - 0.005000) - 0.005000), 0.0))'
            ' + min(max(d1, abs(p.z - 0.005000) - 0.005000), 0.0);\n'
            '    float d3 = sdf_box(p - vec3(0.005000, 0.005000, 0.006000), '
            'vec3(0.004000, 0.004000, 0.005000));\n'
            '    float d4 = sdf_subtract(d2, d3);\n'
            '    return d4;\n'
            '}\n'
        )

    def test_uniform_closed_cylinder_glsl_is_byte_identical(self):
        scene = _sdf_scene(cylinder(shelled=True))
        assert scene == (
            'float sdf_scene(vec3 p) {\n'
            '    float d1 = sdf_cylinder_z(p - vec3(0.000000, 0.000000, 0.005000), '
            '0.010000, 0.010000);\n'
            '    float d2 = d1 + 0.001000;\n'
            '    float d3 = sdf_subtract(d1, d2);\n'
            '    return d3;\n'
            '}\n'
        )

    def test_uniform_open_cylinder_glsl_is_byte_identical(self):
        part = cylinder(shelled=False)
        part.shell(1 * mm, openings='Boss.top', name='Tray')
        scene = _sdf_scene(part)
        assert scene == (
            'float sdf_scene(vec3 p) {\n'
            '    float d1 = sdf_cylinder_z(p - vec3(0.000000, 0.000000, 0.005000), '
            '0.010000, 0.010000);\n'
            '    float d2 = sdf_cylinder_z(p - vec3(0.000000, 0.000000, 0.006000), '
            '0.009000, 0.010000);\n'
            '    float d3 = sdf_subtract(d1, d2);\n'
            '    return d3;\n'
            '}\n'
        )

    def test_bottom_override_reads_wall_at_2mm_and_cavity_at_4mm(self):
        from kenforma.gpu.glsl_eval import compile_part_field
        import numpy as np

        part = box(shelled=False)
        part.shell(
            1 * mm, openings='Boss.top',
            face_thickness={'Boss.bottom': 3 * mm}, name='Skin')
        field = compile_part_field(part)
        wall = field(np.array([[0.005, 0.005, 0.002]]))
        cavity = field(np.array([[0.005, 0.005, 0.004]]))
        open_top = field(np.array([[0.005, 0.005, 0.0095]]))
        assert wall[0] < 0.0
        assert cavity[0] > 0.0
        assert open_top[0] > 0.0

    def test_one_side_override_reads_per_side(self):
        from kenforma.geometry.face_frame import named_face_frame
        from kenforma.gpu.glsl_eval import compile_part_field
        import numpy as np

        part = box(shelled=False)
        part.shell(
            1 * mm, openings='Boss.top',
            face_thickness={'Boss.side_0': 3 * mm}, name='Skin')
        frame = named_face_frame(part, 'Boss.side_0')
        assert frame is not None and frame.normal is not None
        centre = np.array([0.005, 0.005, 0.005])
        normal = np.array(frame.normal, dtype=float)
        field = compile_part_field(part)
        # 2 mm inward from the overridden face is wall; 2 mm inward
        # from the opposite face is cavity (that wall stays 1 mm).
        wall = field((centre + normal * 0.003).reshape(1, 3))
        opposite = field((centre - normal * 0.003).reshape(1, 3))
        assert wall[0] < 0.0
        assert opposite[0] > 0.0

    def test_closed_box_bottom_override_is_not_a_symmetric_onion(self):
        from kenforma.gpu.glsl_eval import compile_part_field
        import numpy as np

        part = box(shelled=False)
        part.shell(
            1 * mm, face_thickness={'Boss.bottom': 3 * mm}, name='Skin')
        field = compile_part_field(part)
        wall = field(np.array([[0.005, 0.005, 0.002]]))
        cavity = field(np.array([[0.005, 0.005, 0.004]]))
        top_wall = field(np.array([[0.005, 0.005, 0.0095]]))
        assert wall[0] < 0.0
        assert cavity[0] > 0.0
        assert top_wall[0] < 0.0
        scene = _sdf_scene(part)
        assert 'd2 + 0.001000' not in scene
        assert 'sdf_box(p - vec3(' in scene

    def test_cylinder_bottom_cap_takes_its_own_thickness(self):
        from kenforma.gpu.glsl_eval import compile_part_field
        import numpy as np

        part = cylinder(shelled=False)
        part.shell(
            1 * mm, openings='Boss.top',
            face_thickness={'Boss.bottom': 3 * mm}, name='Skin')
        field = compile_part_field(part)
        wall = field(np.array([[0.0, 0.0, 0.002]]))
        cavity = field(np.array([[0.0, 0.0, 0.004]]))
        # Mid-height at r = 8 mm is cavity only if the lateral stays 1 mm.
        off_axis = field(np.array([[0.008, 0.0, 0.005]]))
        assert wall[0] < 0.0
        assert cavity[0] > 0.0
        assert off_axis[0] > 0.0

    def test_open_cylinder_bottom_wall_is_t_not_t_over_two(self):
        """#3100: r = 0 stays solid just above t/2 and just below t."""
        from kenforma.gpu.glsl_eval import compile_part_field
        import numpy as np

        part = cylinder(shelled=False)
        part.shell(1 * mm, openings='Boss.top', name='Tray')
        field = compile_part_field(part)
        above_half = field(np.array([[0.0, 0.0, 0.0006]]))
        below_t = field(np.array([[0.0, 0.0, 0.0009]]))
        above_t = field(np.array([[0.0, 0.0, 0.0011]]))
        assert above_half[0] < 0.0
        assert below_t[0] < 0.0
        assert above_t[0] > 0.0

    def test_a_lateral_override_keeps_the_uniform_onion(self):
        """Cylinder lateral is not a chunk-1 plane; OCC still builds it."""
        part = cylinder(shelled=False)
        part.shell(
            1 * mm, face_thickness={'Boss.lateral': 2 * mm}, name='Skin')
        scene = _sdf_scene(part)
        assert 'd1 + 0.001000' in scene
        assert scene.count('sdf_cylinder_z') == 1

    def test_a_boss_on_the_box_keeps_the_onion(self):
        """GPU C1: a second pad stale-seeds the box; do not inset it."""
        part = box(shelled=False)

        @part.sketch(part.plane_from_face('Boss.top'), name='pad')
        def pad(sk):
            sk.polyline([
                (2 * mm, 2 * mm), (8 * mm, 2 * mm),
                (8 * mm, 8 * mm), (2 * mm, 8 * mm),
            ])
            return sk

        part.extrude(pad, depth=4 * mm, name='Pad')
        part.shell(
            1 * mm, face_thickness={'Boss.bottom': 3 * mm}, name='Skin')
        scene = _sdf_scene(part)
        assert '+ 0.001000' in scene
        assert 'sdf_box(p - vec3(' not in scene

    def test_a_pocket_on_the_box_keeps_the_onion(self):
        """Kernel B1: cut_extrude leaves a stale box seed; do not inset it."""
        part = box(shelled=False)

        @part.sketch(part.plane_from_face('Boss.top'), name='pocket')
        def pocket(sk):
            o = sk.point(5 * mm, 5 * mm, name='O')
            sk.circle(o, radius=2 * mm, name='hole')
            return sk

        part.cut_extrude(pocket, depth=4 * mm, name='Pocket')
        part.shell(
            1 * mm, face_thickness={'Boss.bottom': 3 * mm}, name='Skin')
        scene = _sdf_scene(part)
        assert '+ 0.001000' in scene
        assert 'sdf_box(p - vec3(' not in scene

    def test_an_override_thicker_than_the_solid_is_refused(self):
        from kenforma.export.step import FeatureBuildError

        part = box(shelled=False)
        part.shell(
            1 * mm, face_thickness={'Boss.bottom': 20 * mm}, name='Skin')
        with pytest.raises(FeatureBuildError, match='thicker than the solid'):
            GlslSdfCompiler().compile(part)

    def test_an_open_shell_after_a_boss_keeps_the_onion(self):
        """#3099: open path stays gated on seed['var'] == current_var."""
        part = box(shelled=False)

        @part.sketch(part.plane_from_face('Boss.top'), name='pad')
        def pad(sk):
            sk.polyline([
                (2 * mm, 2 * mm), (8 * mm, 2 * mm),
                (8 * mm, 8 * mm), (2 * mm, 8 * mm),
            ])
            return sk

        part.extrude(pad, depth=4 * mm, name='Pad')
        part.shell(1 * mm, openings='Pad.top', name='Skin')
        scene = _sdf_scene(part)
        assert '+ 0.001000' in scene
        assert 'sdf_box(p - vec3(' not in scene

    def test_an_open_shell_after_a_pocket_keeps_the_onion(self):
        """#3099: a pocket stale-seeds the box; do not punch the opening."""
        part = box(shelled=False)

        @part.sketch(part.plane_from_face('Boss.top'), name='pocket')
        def pocket(sk):
            o = sk.point(5 * mm, 5 * mm, name='O')
            sk.circle(o, radius=2 * mm, name='hole')
            return sk

        part.cut_extrude(pocket, depth=4 * mm, name='Pocket')
        part.shell(1 * mm, openings='Boss.top', name='Skin')
        scene = _sdf_scene(part)
        assert '+ 0.001000' in scene
        assert 'sdf_box(p - vec3(' not in scene


class TestOpenShellByFaceNormal:
    """#3099: openings follow binder normals, not a .top / .bottom suffix."""

    @staticmethod
    def _opening_frame(part, ident):
        from kenforma.drawing.binding import expected_attrs

        face = part._face_registry.find(ident)
        assert face is not None
        return expected_attrs(face, part)

    def test_minus_z_extrude_opens_the_minus_z_face(self):
        from kenforma.gpu.glsl_eval import compile_part_field
        import numpy as np

        part = Part(units=UnitSystem(length=mm, angle=degree),
                    name='minus_z_shell', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (10 * mm, 0 * mm),
                (10 * mm, 10 * mm), (0 * mm, 10 * mm),
            ])
            return sk

        part.extrude(outline, depth=10 * mm, direction='-Z', name='Boss')
        opened = self._opening_frame(part, 'Boss.top')
        assert opened['normal'][2] == pytest.approx(-1.0)
        part.shell(1 * mm, openings='Boss.top', name='Skin')
        field = compile_part_field(part)
        assert field._viewport_omissions == ()
        # .top is z = −10 mm. Just inside that face is cavity; the
        # +Z profile plane keeps a t = 1 mm wall.
        open_face = field(np.array([[0.005, 0.005, -0.0099]]))
        mid_wall = field(np.array([[0.005, 0.005, -0.0005]]))
        past_wall = field(np.array([[0.005, 0.005, -0.002]]))
        assert open_face[0] > 0.0
        assert mid_wall[0] < 0.0
        assert past_wall[0] > 0.0

    def test_xz_box_opens_the_plus_y_face(self):
        from kenforma.gpu.glsl_eval import compile_part_field
        import numpy as np

        part = Part(units=UnitSystem(length=mm, angle=degree),
                    name='xz_shell', material=Material.aluminum())

        @part.sketch(part.XZ_plane, name='outline')
        def outline(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (10 * mm, 0 * mm),
                (10 * mm, 10 * mm), (0 * mm, 10 * mm),
            ])
            return sk

        part.extrude(outline, depth=10 * mm, name='Boss')
        opened = self._opening_frame(part, 'Boss.top')
        assert opened['normal'][1] == pytest.approx(1.0)
        part.shell(1 * mm, openings='Boss.top', name='Skin')
        field = compile_part_field(part)
        assert field._viewport_omissions == ()
        open_face = field(np.array([[0.005, 0.0099, 0.005]]))
        mid_wall = field(np.array([[0.005, 0.0005, 0.005]]))
        past_wall = field(np.array([[0.005, 0.002, 0.005]]))
        closed_z = field(np.array([[0.005, 0.005, 0.0095]]))
        assert open_face[0] > 0.0
        assert mid_wall[0] < 0.0
        assert past_wall[0] > 0.0
        assert closed_z[0] < 0.0

    def test_yz_box_opens_the_plus_x_face(self):
        """QA2 N1: YZ seed opening follows the binder normal (+X)."""
        from kenforma.gpu.glsl_eval import compile_part_field
        import numpy as np

        part = Part(units=UnitSystem(length=mm, angle=degree),
                    name='yz_shell', material=Material.aluminum())

        @part.sketch(part.YZ_plane, name='outline')
        def outline(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (10 * mm, 0 * mm),
                (10 * mm, 10 * mm), (0 * mm, 10 * mm),
            ])
            return sk

        part.extrude(outline, depth=10 * mm, name='Boss')
        opened = self._opening_frame(part, 'Boss.top')
        assert opened['normal'][0] == pytest.approx(1.0)
        part.shell(1 * mm, openings='Boss.top', name='Skin')
        field = compile_part_field(part)
        assert field._viewport_omissions == ()
        open_face = field(np.array([[0.0099, 0.005, 0.005]]))
        mid_wall = field(np.array([[0.0005, 0.005, 0.005]]))
        past_wall = field(np.array([[0.002, 0.005, 0.005]]))
        closed_z = field(np.array([[0.005, 0.005, 0.0095]]))
        assert open_face[0] > 0.0
        assert mid_wall[0] < 0.0
        assert past_wall[0] > 0.0
        assert closed_z[0] < 0.0


class TestDraftedViewportField:
    """G1/G2: open shell after an inward draft. Spec G6 samples."""

    @staticmethod
    def _field_and_planes(part):
        from kenforma.gpu.glsl_eval import compile_field
        import numpy as np

        compiler = GlslSdfCompiler()
        glsl = compiler.compile(part)
        field = compile_field(glsl)
        field.last_undrawn = list(getattr(compiler, 'last_undrawn', []) or [])
        field._viewport_omissions = tuple(
            getattr(compiler, '_viewport_omissions', ()) or ())
        planes = list(getattr(compiler, '_last_draft_planes', []) or [])
        return field, planes, np

    @staticmethod
    def _outer_just_below_top(normal, offset, np, *, z=0.019, mid=0.010):
        n = np.array(normal, dtype=float)
        n = n / np.linalg.norm(n)
        if abs(n[0]) >= abs(n[1]):
            x = (offset - n[1] * mid - n[2] * z) / n[0]
            return np.array([x, mid, z]), n
        y = (offset - n[0] * mid - n[2] * z) / n[1]
        return np.array([mid, y, z]), n

    @staticmethod
    def _zero_along(field, origin, direction, lo, hi, *, enter_solid):
        for _ in range(40):
            mid = 0.5 * (lo + hi)
            inside = field((origin + mid * direction).reshape(1, 3))[0] < 0.0
            if enter_solid:
                if inside:
                    hi = mid
                else:
                    lo = mid
            elif inside:
                lo = mid
            else:
                hi = mid
        return 0.5 * (lo + hi)

    def test_open_drafted_wall_is_wall_at_half_t_and_cavity_at_1_5_t(self):
        part = _drafted_box(5.0, wall_mm=1.0, size_mm=20.0, open_top=True)
        field, planes, np = self._field_and_planes(part)
        assert len(planes) == 4
        t = 0.001
        for normal, offset, ident in planes:
            outer, n = self._outer_just_below_top(normal, offset, np)
            inward = -n
            wall = field((outer + 0.5 * t * inward).reshape(1, 3))
            cavity = field((outer + 1.5 * t * inward).reshape(1, 3))
            assert wall[0] < 0.0, ident
            assert cavity[0] > 0.0, ident
            outer_s = self._zero_along(
                field, outer, inward, -0.5 * t, 0.5 * t, enter_solid=True)
            inner_s = self._zero_along(
                field, outer, inward, 0.5 * t, 1.5 * t, enter_solid=False)
            assert abs(inner_s - outer_s - t) < 1e-7, ident

    def test_a_sample_between_the_drafted_and_vertical_inner_is_wall(self):
        """The axis-aligned inset reads this point as cavity."""
        part = _drafted_box(5.0, wall_mm=1.0, size_mm=20.0, open_top=True)
        field, planes, np = self._field_and_planes(part)
        normal, offset, _ident = planes[0]
        outer, n = self._outer_just_below_top(normal, offset, np)
        # 0.4 t inward of the drafted outer: wall after G1. The old
        # vertical inset at this height sits outside the taper, so
        # that same point is cavity without the plane shift.
        sample = outer - 0.0004 * n
        assert field(sample.reshape(1, 3))[0] < 0.0
        scene = _sdf_scene(part)
        assert any(
            'dot(p, vec3' in line and '+ 0.001000' in line
            for line in scene.splitlines())

    def test_inner_bottom_is_wall_at_half_t_and_cavity_at_1_5_t(self):
        from kenforma.gpu.glsl_eval import compile_part_field
        import numpy as np

        part = _drafted_box(5.0, wall_mm=1.0, size_mm=20.0, open_top=True)
        field = compile_part_field(part)
        wall = field(np.array([[0.010, 0.010, 0.0005]]))
        cavity = field(np.array([[0.010, 0.010, 0.0015]]))
        assert wall[0] < 0.0
        assert cavity[0] > 0.0

    def test_bottom_override_on_a_drafted_box_reads_3_mm(self):
        from kenforma.gpu.glsl_eval import compile_part_field
        import numpy as np

        part = _drafted_box(
            5.0, wall_mm=1.0, size_mm=20.0, open_top=True,
            face_thickness={'Boss.bottom': 3 * mm})
        field = compile_part_field(part)
        wall = field(np.array([[0.010, 0.010, 0.002]]))
        cavity = field(np.array([[0.010, 0.010, 0.004]]))
        assert wall[0] < 0.0
        assert cavity[0] > 0.0

    def test_a_drafted_side_override_reads_2_mm(self):
        """G3 / Kernel B3: a drafted plane uses its own t_face."""
        part = _drafted_box(
            5.0, wall_mm=1.0, size_mm=20.0, open_top=True,
            face_thickness={'Boss.side_0': 2 * mm})
        field, planes, np = self._field_and_planes(part)
        side0 = next(p for p in planes if p[2] == 'Boss.side_0')
        other = next(p for p in planes if p[2] != 'Boss.side_0')
        t_side, t_other = 0.002, 0.001
        outer, n = self._outer_just_below_top(side0[0], side0[1], np)
        inward = -n
        wall = field((outer + 0.0015 * inward).reshape(1, 3))
        cavity = field((outer + 0.0025 * inward).reshape(1, 3))
        assert wall[0] < 0.0
        assert cavity[0] > 0.0
        outer_s = self._zero_along(
            field, outer, inward, -0.5 * t_side, 0.5 * t_side,
            enter_solid=True)
        inner_s = self._zero_along(
            field, outer, inward, 0.5 * t_side, 1.5 * t_side,
            enter_solid=False)
        assert abs(inner_s - outer_s - t_side) < 1e-7
        other_pt, other_n = self._outer_just_below_top(
            other[0], other[1], np)
        other_in = -other_n
        other_outer = self._zero_along(
            field, other_pt, other_in, -0.5 * t_other, 0.5 * t_other,
            enter_solid=True)
        other_inner = self._zero_along(
            field, other_pt, other_in, 0.5 * t_other, 1.5 * t_other,
            enter_solid=False)
        assert abs(other_inner - other_outer - t_other) < 1e-7

    def test_a_pocket_between_draft_and_shell_keeps_the_onion(self):
        """G2: a cut between the seed and the shell drops the drafted inset."""
        part = Part(units=UnitSystem(length=mm, angle=degree),
                    name='g2_pocket', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (20 * mm, 0 * mm),
                (20 * mm, 20 * mm), (0 * mm, 20 * mm),
            ])
            return sk

        part.extrude(outline, depth=20 * mm, name='Boss')
        part.draft(
            [f'Boss.side_{i}' for i in range(4)],
            5 * degree, direction='+Z', neutral='Boss.bottom', name='Taper')

        @part.sketch(part.plane_from_face('Boss.top'), name='pocket')
        def pocket(sk):
            o = sk.point(10 * mm, 10 * mm, name='O')
            sk.circle(o, radius=3 * mm, name='hole')
            return sk

        part.cut_extrude(pocket, depth=8 * mm, name='Pocket')
        part.shell(1 * mm, openings='Boss.top', name='Skin')
        scene = _sdf_scene(part)
        assert '+ 0.001000' in scene
        assert 'sdf_box(p - vec3(' not in scene

    def test_a_fillet_between_draft_and_shell_keeps_the_onion(self):
        """G2: a fillet after the draft is not a stale drafted inset."""
        part = Part(units=UnitSystem(length=mm, angle=degree),
                    name='g2_fillet', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (20 * mm, 0 * mm),
                (20 * mm, 20 * mm), (0 * mm, 20 * mm),
            ])
            return sk

        part.extrude(outline, depth=20 * mm, name='Boss')
        part.draft(
            [f'Boss.side_{i}' for i in range(4)],
            5 * degree, direction='+Z', neutral='Boss.bottom', name='Taper')
        part.fillet(part.named_face('Boss.top'), radius=2 * mm, name='TopRound')
        part.shell(1 * mm, openings='Boss.top', name='Skin')
        scene = _sdf_scene(part)
        assert '+ 0.001000' in scene
        assert 'sdf_box(p - vec3(' not in scene

    def test_an_ellipse_pad_after_draft_keeps_the_onion(self):
        """GPU C1: ellipse does not overwrite the seed; do not inset it."""
        part = box(shelled=False)
        part.draft(
            [f'Boss.side_{i}' for i in range(4)],
            5 * degree, direction='+Z', neutral='Boss.bottom', name='Taper')

        @part.sketch(part.plane_from_face('Boss.top'), name='oval')
        def oval(sk):
            o = sk.point(5 * mm, 5 * mm, name='C')
            sk.ellipse(o, 3 * mm, 2 * mm, name='e')
            return sk

        part.extrude(oval, depth=4 * mm, name='Pad')
        part.shell(1 * mm, openings='Pad.top', name='Skin')
        scene = _sdf_scene(part)
        assert '+ 0.001000' in scene
        assert 'sdf_box(p - vec3(' not in scene

    def test_a_draft_after_an_ellipse_pad_keeps_the_onion(self):
        """GPU C1: draft on a union must not reuse the box seed."""
        part = box(shelled=False)

        @part.sketch(part.plane_from_face('Boss.top'), name='oval')
        def oval(sk):
            o = sk.point(5 * mm, 5 * mm, name='C')
            sk.ellipse(o, 3 * mm, 2 * mm, name='e')
            return sk

        part.extrude(oval, depth=4 * mm, name='Pad')
        part.draft(
            [f'Boss.side_{i}' for i in range(4)],
            5 * degree, direction='+Z', neutral='Boss.bottom', name='Taper')
        part.shell(1 * mm, openings='Pad.top', name='Skin')
        scene = _sdf_scene(part)
        assert '+ 0.001000' in scene
        assert 'sdf_box(p - vec3(' not in scene

    def test_a_triangle_pad_after_draft_keeps_the_onion(self):
        """G2 / Kernel B1: a non-seed pad must not reuse the drafted inset."""
        part = box(shelled=False)
        part.draft(
            [f'Boss.side_{i}' for i in range(4)],
            5 * degree, direction='+Z', neutral='Boss.bottom', name='Taper')

        @part.sketch(part.plane_from_face('Boss.top'), name='tri')
        def tri(sk):
            sk.polyline([
                (1 * mm, 1 * mm), (8 * mm, 1 * mm), (4.5 * mm, 7 * mm),
            ])
            return sk

        part.extrude(tri, depth=4 * mm, name='Pad')
        part.shell(1 * mm, openings='Boss.top', name='Skin')
        scene = _sdf_scene(part)
        assert 'sdf_box(p - vec3(' not in scene
        assert not any(
            'dot(p, vec3' in line and '+ 0.001000' in line
            for line in scene.splitlines())

    def test_a_pocket_does_not_drop_the_curvature_refusal(self):
        """G4 / Kernel B2: G2 clear must not drop the convex-radius record."""
        from kenforma.export.step import FeatureBuildError
        from kenforma.geometry._propagation import (
            format_shell_curvature_error,
        )

        part = _r5_h20_cylinder()

        @part.sketch(part.plane_from_face('Boss.top'), name='pocket')
        def pocket(sk):
            o = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(o, radius=1 * mm, name='hole')
            return sk

        part.cut_extrude(pocket, depth=4 * mm, name='Pocket')
        part.shell(6 * mm, openings='Boss.top', name='Skin')
        with pytest.raises(FeatureBuildError) as caught:
            GlslSdfCompiler().compile(part)
        assert str(caught.value) == format_shell_curvature_error(
            'Skin', 0.006, 0.005, 'Boss.lateral')

    def test_a_fillet_does_not_drop_the_curvature_refusal(self):
        """G4 / Kernel B2: a fillet after the seed still refuses 6 mm on r5."""
        from kenforma.export.step import FeatureBuildError
        from kenforma.geometry._propagation import (
            format_shell_curvature_error,
        )

        part = _r5_h20_cylinder()
        part.fillet(part.named_face('Boss.top'), radius=1 * mm, name='TopRound')
        part.shell(6 * mm, openings='Boss.top', name='Skin')
        with pytest.raises(FeatureBuildError) as caught:
            GlslSdfCompiler().compile(part)
        assert str(caught.value) == format_shell_curvature_error(
            'Skin', 0.006, 0.001, 'Boss.top.fillet')

    def test_a_pocket_does_not_drop_the_too_thick_refusal(self):
        """G4 / Kernel B2: box + pocket + 20 mm still refuses."""
        from kenforma.export.step import FeatureBuildError

        part = box(shelled=False)

        @part.sketch(part.plane_from_face('Boss.top'), name='pocket')
        def pocket(sk):
            o = sk.point(5 * mm, 5 * mm, name='O')
            sk.circle(o, radius=1 * mm, name='hole')
            return sk

        part.cut_extrude(pocket, depth=2 * mm, name='Pocket')
        part.shell(20 * mm, name='TooThick')
        with pytest.raises(FeatureBuildError, match='thicker than the solid'):
            GlslSdfCompiler().compile(part)

    def test_two_overrides_on_the_same_normal_are_refused(self):
        """GPU N3 / Kernel N2: same-normal conflict is a G5 onion, not a raise."""
        from kenforma.geometry.face_frame import named_face_frame

        part = box(shelled=False)

        @part.sketch(part.plane_from_face('Boss.top'), name='pad')
        def pad(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (10 * mm, 0 * mm),
                (10 * mm, 10 * mm), (0 * mm, 10 * mm),
            ])
            return sk

        part.extrude(pad, depth=4 * mm, name='Pad')
        frames = {}
        for face in part._face_registry.all_faces():
            ident = face.identifier
            try:
                frame = named_face_frame(part, ident)
            except Exception:
                continue
            if frame is None or not frame.is_plane or frame.normal is None:
                continue
            frames[ident] = frame
        pair = None
        ids = list(frames)
        for i, a in enumerate(ids):
            na = frames[a].normal
            for b in ids[i + 1:]:
                nb = frames[b].normal
                dot = na[0] * nb[0] + na[1] * nb[1] + na[2] * nb[2]
                if dot >= 1.0 - 1e-6:
                    pair = (a, b)
                    break
            if pair is not None:
                break
        assert pair is not None
        overrides = {pair[0]: 0.001, pair[1]: 0.003}
        assert GlslSdfCompiler()._shell_override_planes(
            part, overrides) is None


class TestShellViewportG5Fallback:
    """G5 closed-onion fallback, outward-draft guard, fillet face name.

    A box side opening is a seed face (#3099) and is no longer G5.
    A cylinder lateral opening still is.
    """

    def test_a_side_opening_punches_that_face(self):
        """#3099: a box side is a seed face; punch it by normal."""
        from kenforma.drawing.binding import expected_attrs
        from kenforma.gpu.glsl_eval import compile_part_field
        import numpy as np

        part = box(shelled=False)
        opened = part._face_registry.find('Boss.side_0')
        attrs = expected_attrs(opened, part)
        normal = np.array(attrs['normal'], dtype=float)
        point = np.array(attrs['point'], dtype=float) / 1000.0
        part.shell(1 * mm, openings='Boss.side_0', name='Skin')
        field = compile_part_field(part)
        assert field._viewport_omissions == ()
        just_inside = field((point - normal * 0.0001).reshape(1, 3))
        opposite = field((np.array([0.005, 0.005, 0.005])
                          - normal * 0.0045).reshape(1, 3))
        assert just_inside[0] > 0.0
        assert opposite[0] < 0.0
        scene = _sdf_scene(part)
        assert 'sdf_box(p - vec3(' in scene

    def test_a_cylinder_lateral_opening_records_the_closed_onion(self):
        """G5: a non-planar opening is not an inset."""
        from kenforma.gpu.glsl_eval import compile_part_field
        import numpy as np

        part = cylinder(shelled=False)
        part.shell(1 * mm, openings='Boss.lateral', name='Skin')
        field = compile_part_field(part)
        assert field._viewport_omissions == ('Skin',)
        assert (
            'Skin', 'shell',
            'the viewport draws a closed uniform wall; STEP is exact',
        ) in field.last_undrawn
        assert field(np.array([[0.0, 0.0, 0.005]]))[0] > 0.0
        scene = _sdf_scene(part)
        assert scene.count('sdf_cylinder_z') == 1
        assert '+ 0.001000' in scene

    def test_a_slanted_opening_takes_the_g5_onion(self):
        """QA2 A1: opening a drafted face is G5, not an AABB punch."""
        from kenforma.drawing.binding import expected_attrs
        from kenforma.gpu.glsl_eval import compile_part_field
        import numpy as np

        part = box(shelled=False)
        part.draft(
            'Boss.side_0', 5 * degree, direction='+Z',
            neutral='Boss.bottom', name='Taper')
        opened = part._face_registry.find('Boss.side_0')
        attrs = expected_attrs(opened, part)
        normal = np.array(attrs['normal'], dtype=float)
        normal = normal / np.linalg.norm(normal)
        axes = np.array([
            [-1.0, 0.0, 0.0], [1.0, 0.0, 0.0],
            [0.0, -1.0, 0.0], [0.0, 1.0, 0.0],
            [0.0, 0.0, -1.0], [0.0, 0.0, 1.0],
        ])
        assert float(np.max(np.abs(axes @ normal))) < 1.0 - 1e-6
        part.shell(1 * mm, openings='Boss.side_0', name='Skin')
        field = compile_part_field(part)
        assert field._viewport_omissions == ('Skin',)
        scene = _sdf_scene(part)
        assert 'sdf_box(p - vec3(' not in scene
        assert '+ 0.001000' in scene
        # Axis-aligned caps stay walls — the opening did not punch +Z/−Z.
        assert field(np.array([[0.005, 0.005, 0.0095]]))[0] < 0.0
        assert field(np.array([[0.005, 0.005, 0.0005]]))[0] < 0.0

    def test_an_inward_draft_does_not_omit_the_inset(self):
        """G10: the drafted wall is the inset, not the uniform onion."""
        part = _drafted_box(5.0, wall_mm=1.0, size_mm=20.0, open_top=True)
        field, planes, _np = TestDraftedViewportField._field_and_planes(part)
        assert planes
        assert field._viewport_omissions == ()
        scene = _sdf_scene(part)
        assert any(
            'dot(p, vec3' in line and '+ 0.001000' in line
            for line in scene.splitlines())

    def test_an_outward_draft_falls_back_to_the_onion(self):
        """GPU #3106 N1: an outward taper must not clip the cavity."""
        from kenforma.gpu.glsl_eval import compile_part_field

        part = _drafted_box(-5.0, wall_mm=1.0, size_mm=20.0, open_top=True)
        field = compile_part_field(part)
        assert field._viewport_omissions == ('Skin',)
        scene = _sdf_scene(part)
        assert 'sdf_box(p - vec3(' not in scene
        assert not any(
            'dot(p, vec3' in line and '+ 0.001000' in line
            for line in scene.splitlines())
        assert '+ 0.001000' in scene

    def test_a_bottom_override_is_not_the_default_wall(self):
        """G5 per-face: cavity at 4 mm, wall at 2 mm, no G5 omit."""
        from kenforma.gpu.glsl_eval import compile_part_field
        import numpy as np

        part = box(shelled=False)
        part.shell(
            1 * mm, openings='Boss.top',
            face_thickness={'Boss.bottom': 3 * mm}, name='Skin')
        field = compile_part_field(part)
        assert field._viewport_omissions == ()
        assert field(np.array([[0.005, 0.005, 0.002]]))[0] < 0.0
        assert field(np.array([[0.005, 0.005, 0.004]]))[0] > 0.0

    def test_compile_part_field_copies_viewport_omissions(self):
        from kenforma.gpu.glsl_eval import compile_part_field

        part = box(shelled=True)
        field = compile_part_field(part)
        assert field._viewport_omissions == ()

    def test_overrides_on_a_stale_seed_omit(self):
        """B2: pad then a bottom override draws the onion and names Skin."""
        from kenforma.gpu.glsl_eval import compile_part_field

        part = box(shelled=False)

        @part.sketch(part.plane_from_face('Boss.top'), name='pad')
        def pad(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (10 * mm, 0 * mm),
                (10 * mm, 10 * mm), (0 * mm, 10 * mm),
            ])
            return sk

        part.extrude(pad, depth=4 * mm, name='Pad')
        part.shell(
            1 * mm, face_thickness={'Boss.bottom': 3 * mm}, name='Skin')
        field = compile_part_field(part)
        assert field._viewport_omissions == ('Skin',)
        assert (
            'Skin', 'shell',
            'the viewport draws a closed uniform wall; STEP is exact',
        ) in field.last_undrawn

    def test_an_unresolvable_override_omits(self):
        """B2: a cylinder lateral override is not a seed-side inset."""
        from kenforma.gpu.glsl_eval import compile_part_field

        part = _r5_h20_cylinder()
        part.shell(
            2 * mm, face_thickness={'Boss.lateral': 1 * mm}, name='Skin')
        field = compile_part_field(part)
        assert field._viewport_omissions == ('Skin',)

    def test_a_resolvable_override_records_nothing(self):
        """Negative: a closed per-face override the planes can draw."""
        from kenforma.gpu.glsl_eval import compile_part_field

        part = box(shelled=False)
        part.shell(
            1 * mm, openings='Boss.top',
            face_thickness={'Boss.bottom': 3 * mm}, name='Skin')
        field = compile_part_field(part)
        assert field._viewport_omissions == ()

    def test_a_closed_uniform_shell_on_a_stale_seed_records_nothing(self):
        from kenforma.gpu.glsl_eval import compile_part_field

        part = box(shelled=False)

        @part.sketch(part.plane_from_face('Boss.top'), name='pad')
        def pad(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (10 * mm, 0 * mm),
                (10 * mm, 10 * mm), (0 * mm, 10 * mm),
            ])
            return sk

        part.extrude(pad, depth=4 * mm, name='Pad')
        part.shell(1 * mm, name='Skin')
        field = compile_part_field(part)
        assert field._viewport_omissions == ()


class TestViewportFilletConvexity:
    """B3 / GPU C1: record only convex edges; skip openings."""

    def test_a_concave_fillet_does_not_refuse_in_the_viewport(self):
        GlslSdfCompiler().compile(_l_block(2.0))
        GlslSdfCompiler().compile(_l_block(3.0))

    def test_a_fillet_on_a_hole_rim_does_not_refuse(self):
        part = Part(units=UnitSystem(length=mm, angle=degree),
                    name='hole_rim', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (30 * mm, 0 * mm),
                (30 * mm, 30 * mm), (0 * mm, 30 * mm),
            ], name='rim')
            return sk

        part.extrude(outline, depth=10 * mm, name='Boss')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)

        @part.sketch(top, name='bore')
        def bore(sk):
            centre = sk.point(15 * mm, 15 * mm, name='O')
            sk.circle(centre, radius=3 * mm, name='hole')
            return sk

        part.cut_extrude(bore, depth=10 * mm, name='Hole')
        part.fillet(
            'Hole.wall', radius=0.5 * mm, name='RimRound',
            later_features_ok=True)
        part.shell(3 * mm, openings='Boss.top', name='Skin')
        GlslSdfCompiler().compile(part)

    def test_a_fillet_after_the_shell_does_not_refuse(self):
        part = box(shelled=False)
        part.shell(1 * mm, name='Skin')
        part.fillet(part.named_face('Boss.top'), radius=1 * mm, name='After')
        GlslSdfCompiler().compile(part)

    def test_a_two_radius_fillet_does_not_refuse(self):
        part = box(shelled=False)
        part.fillet(
            'Boss.top.edge_0', radius=(1 * mm, 3 * mm), name='Var',
            later_features_ok=True)
        part.shell(2 * mm, name='Skin')
        GlslSdfCompiler().compile(part)

    def test_a_lateral_override_below_the_radius_builds(self):
        part = _r5_h20_cylinder()
        part.shell(
            6 * mm, face_thickness={'Boss.lateral': 4 * mm}, name='Skin')
        GlslSdfCompiler().compile(part)

    def test_an_opened_lateral_is_not_a_curvature_refusal(self):
        """C1: an opening is not the convex-radius face."""
        part = _r5_h20_cylinder()
        part.shell(5 * mm, openings='Boss.lateral', name='Skin')
        GlslSdfCompiler().compile(part)


class TestFilletCurvatureNamesTheFilletFace:
    """Kernel follow-up: a fillet's convex radius is not 'lateral'."""

    def test_the_sentence_names_the_fillet_face(self):
        from kenforma.export.step import FeatureBuildError
        from kenforma.geometry._propagation import (
            format_shell_curvature_error,
        )

        part = _r5_h20_cylinder()
        part.fillet(part.named_face('Boss.top'), radius=2 * mm, name='TopRound')
        part.shell(3 * mm, openings='Boss.top', name='Skin')
        with pytest.raises(FeatureBuildError) as caught:
            GlslSdfCompiler().compile(part)
        sentence = format_shell_curvature_error(
            'Skin', 0.003, 0.002, 'Boss.top.fillet')
        assert str(caught.value) == sentence
        assert 'lateral' not in str(caught.value)


@pytest.mark.occ
class TestFilletedCylinderNamesTheFilletFace:
    """OCC names the tighter fillet face, not the r5 lateral."""

    def test_a_filleted_cylinder_names_the_fillet_not_lateral(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator
        from kenforma.geometry._propagation import (
            format_shell_curvature_error,
        )

        part = _r5_h20_cylinder()
        part.fillet(part.named_face('Boss.top'), radius=2 * mm, name='TopRound')
        part.shell(6 * mm, openings='Boss.bottom', name='Skin')
        expected = format_shell_curvature_error(
            'Skin', 0.006, 0.002, 'Boss.top.fillet')
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        assert str(caught.value) == expected


@pytest.mark.occ
class TestShellCurvatureViewportOccParity:
    """B1: OCC and the viewport raise the same sentence, literal face."""

    @staticmethod
    def _occ_error(part):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        return caught.value

    @staticmethod
    def _viewport_error(part):
        from kenforma.export.step import FeatureBuildError

        with pytest.raises(FeatureBuildError) as caught:
            GlslSdfCompiler().compile(part)
        return caught.value

    def test_r5_plus_r1_fillet_at_6_mm_names_the_fillet(self):
        from kenforma.geometry._propagation import (
            format_shell_curvature_error,
        )

        part = _r5_h20_cylinder()
        part.fillet(part.named_face('Boss.top'), radius=1 * mm, name='TopRound')
        part.shell(6 * mm, openings='Boss.bottom', name='Skin')
        expected = format_shell_curvature_error(
            'Skin', 0.006, 0.001, 'Boss.top.fillet')
        assert str(self._occ_error(part)) == expected
        assert str(self._viewport_error(part)) == expected

    def test_r5_plus_r2_fillet_at_3_mm_names_the_fillet(self):
        from kenforma.geometry._propagation import (
            format_shell_curvature_error,
        )

        part = _r5_h20_cylinder()
        part.fillet(part.named_face('Boss.top'), radius=2 * mm, name='TopRound')
        part.shell(3 * mm, openings='Boss.bottom', name='Skin')
        expected = format_shell_curvature_error(
            'Skin', 0.003, 0.002, 'Boss.top.fillet')
        assert str(self._occ_error(part)) == expected
        assert str(self._viewport_error(part)) == expected

    def test_plain_r5_at_6_mm_names_boss_lateral(self):
        from kenforma.geometry._propagation import (
            format_shell_curvature_error,
        )

        part = _r5_h20_cylinder()
        part.shell(6 * mm, openings='Boss.top', name='Skin')
        expected = format_shell_curvature_error(
            'Skin', 0.006, 0.005, 'Boss.lateral')
        assert str(self._occ_error(part)) == expected
        assert str(self._viewport_error(part)) == expected

    def test_filleted_box_at_6_mm_agrees(self):
        from kenforma.geometry._propagation import (
            format_shell_curvature_error,
        )

        part = _filleted_box(6.0)
        expected = format_shell_curvature_error(
            'Skin', 0.006, 0.005, 'Boss.side_0.fillet')
        assert str(self._occ_error(part)) == expected
        assert str(self._viewport_error(part)) == expected

    def test_ten_mm_cube_plus_r1_plus_6_mm_is_thicker_than_solid(self):
        from kenforma.geometry._propagation import (
            format_shell_curvature_error,
        )

        part = box(shelled=False)
        part.fillet(part.named_face('Boss.top'), radius=1 * mm, name='TopRound')
        part.shell(6 * mm, name='Skin')
        expected = format_shell_curvature_error(
            'Skin', 0.006, 0.001, 'Boss.top.fillet')
        assert str(self._occ_error(part)) == expected
        assert str(self._viewport_error(part)) == expected

    def test_filleted_cube_that_also_fails_clearance_agrees(self):
        """#3126: both conditions; curvature sentence on both paths."""
        from kenforma.geometry._propagation import (
            format_shell_curvature_error,
        )

        part = box(shelled=False)
        part.fillet(part.named_face('Boss.top'), radius=1 * mm, name='TopRound')
        part.shell(20 * mm, name='Skin')
        expected = format_shell_curvature_error(
            'Skin', 0.020, 0.001, 'Boss.top.fillet')
        occ = str(self._occ_error(part))
        viewport = str(self._viewport_error(part))
        assert occ == expected
        assert viewport == expected
        assert occ == viewport
        assert 'thicker than the solid' not in occ


class TestHollowSolidRefusalOrder:
    """#3126: step.py matches the viewport — curvature, then clearance."""

    def test_the_two_prechecks_run_curvature_first(self):
        from kenforma.export.step import FeatureEvaluator

        hollow = inspect.getsource(FeatureEvaluator._hollow_solid)
        assert hollow.index('_refuse_if_shell_past_convex_radius') < hollow.index(
            '_refuse_if_shell_thicker_than_solid')


# ── Against the solid OpenCASCADE actually builds ────────────────────────────


@pytest.mark.occ
class TestTheNamesMatchTheSolid:
    """The assertion that cannot drift.

    A hardcoded volume would go on passing if the evaluator stopped
    hollowing. What is pinned is that the registry and the B-rep
    agree a hollow box exists — measured on both, not assumed on
    either.
    """

    def _solid(self, part):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureEvaluator

        evaluator = FeatureEvaluator(part)
        return evaluator.evaluate()[1][0], evaluator.warnings

    def _measure(self, solid):
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_SHELL, TopAbs_SOLID
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)

        def count(kind):
            seen, walk = TopTools_IndexedMapOfShape(), \
                TopExp_Explorer(solid, kind)
            while walk.More():
                seen.Add(walk.Current())
                walk.Next()
            return seen.Size()

        return props.Mass(), count(TopAbs_FACE), count(TopAbs_SOLID), \
            count(TopAbs_SHELL)

    def test_the_shell_exports(self):
        solid, warnings = self._solid(box(shelled=True))
        volume, faces, solids, shells = self._measure(solid)
        # 10 mm cube, 1 mm wall: 1000 − 512 = 488 mm³, measured
        # on the OCC solid (offset + cut of MakeThickSolid's
        # empty-opening inward offset).
        assert volume == pytest.approx(_HOLLOW_MM3, rel=1e-6)
        assert faces == 12
        assert solids == 1
        assert shells == 2
        assert not any('shell' in w.lower() for w in warnings)

    def test_the_box_alone_is_solid(self):
        solid, warnings = self._solid(box(shelled=False))
        volume, faces, solids, shells = self._measure(solid)
        assert volume == pytest.approx(1000.0, rel=1e-6)
        assert faces == 6
        assert solids == 1
        assert shells == 1
        assert warnings == []

    def test_the_host_names_survive_on_the_solid(self):
        part = box(shelled=True)
        _volume, faces, _solids, _shells = self._measure(
            self._solid(part)[0])
        got = names(part)
        assert 'Boss.top' in got
        assert 'Skin.inner' in got
        assert 'Skin.outer' in got
        assert faces == 12

    def test_an_opening_is_an_open_shell_not_a_void(self):
        part = box(shelled=False)
        part.shell(1 * mm, openings='Boss.top', name='Tray')
        solid, warnings = self._solid(part)
        volume, faces, solids, shells = self._measure(solid)
        # 10 mm cube, 1 mm wall, top open:
        # 1000 − 8²×9 = 424 mm³. One shell, not a void.
        assert volume == pytest.approx(1000.0 - 64.0 * 9.0, rel=1e-3)
        assert solids == 1
        assert shells == 1
        assert faces >= 10
        assert not any('shell' in w.lower() for w in warnings)
        assert part._face_registry.get('Boss.top').status.name == 'REMOVED'

    def test_a_shell_with_no_solid_is_refused(self):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        part = Part(units=UnitSystem(length=mm, angle=degree),
                    name='empty_shell', material=Material.aluminum())
        part.shell(1 * mm, name='Skin')
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        assert "'Skin'" in str(caught.value)
        assert 'solid' in str(caught.value)

    def test_a_wall_thicker_than_the_solid_is_refused(self):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        part = box(shelled=False)
        part.shell(20 * mm, name='TooThick')
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        assert "'TooThick'" in str(caught.value)

    def test_export_writes_the_file(self, tmp_path):
        from kenforma.export.step import export_step

        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        path = tmp_path / 'box.step'
        result = export_step(box(shelled=True), path)
        assert result.success, result.errors
        assert path.exists() and path.stat().st_size > 0
        assert not any('shell' in w.lower() for w in result.warnings)
        text = path.read_text(encoding='utf-8', errors='replace')
        # A hollow solid is a BREP_WITH_VOIDS (outer closed shell plus
        # the oriented inner void), not a void-free MANIFOLD_SOLID_BREP.
        assert 'CLOSED_SHELL' in text
        assert 'BREP_WITH_VOIDS' in text
        assert 'MANIFOLD_SOLID_BREP' not in text


class TestACircleAlsoShells:
    """STEP still hollows a cylinder; the viewport now does too."""

    def _cylinder(self):
        part = Part(units=UnitSystem(length=mm, angle=degree),
                    name='cyl_shell', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='disc')
        def disc(sk):
            o = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(o, radius=10 * mm, name='outer')
            return sk

        part.extrude(disc, depth=20 * mm, name='Boss')
        part.shell(2 * mm, name='Skin')
        return part

    def test_inner_and_outer_are_named(self):
        got = names(self._cylinder())
        assert 'Skin.inner' in got
        assert 'Skin.outer' in got
        assert 'Boss.lateral' in got

    @pytest.mark.occ
    def test_the_cylinder_is_hollow(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureEvaluator
        import math

        evaluator = FeatureEvaluator(self._cylinder())
        solid = evaluator.evaluate()[1][0]
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)
        # π r² h − π (r−t)² (h−2t)
        outer = math.pi * 10.0 ** 2 * 20.0
        inner = math.pi * 8.0 ** 2 * 16.0
        assert props.Mass() == pytest.approx(outer - inner, rel=1e-3)
        assert not any('shell' in w.lower() for w in evaluator.warnings)


# ── Closed filleted box: offset shell must become a solid ───────────────────


def _filleted_box(wall_mm=4.0, *, open_top=False):
    """20 mm cube, four vertical edges filleted at 5 mm.

    Closed by default. ``open_top=True`` opens ``Boss.top``.

    The two fillet features are the y = 0 pair and the y = 20 pair.
    One ``fillet`` call resolves every ``edge_<N>`` against a single
    face, and no one side owns all four vertical edges. On this box
    ``edge_sort_key`` numbers them:

    * ``Boss.side_0.edge_0`` (0, 0) and ``edge_3`` (20, 0)
    * ``Boss.side_2.edge_0`` (0, 20) and ``edge_3`` (20, 20)

    ``side_2`` does not meet those first two edges, so its indices
    are unchanged after the first fillet.
    """
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='fillet_shell', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                     (20 * mm, 20 * mm), (0 * mm, 20 * mm)])
        return sk

    part.extrude(outline, depth=20 * mm, name='Boss')
    part.fillet(
        ['Boss.side_0.edge_0', 'Boss.side_0.edge_3'],
        radius=5 * mm, name='RoundNear', later_features_ok=True)
    part.fillet(
        ['Boss.side_2.edge_0', 'Boss.side_2.edge_3'],
        radius=5 * mm, name='RoundFar', later_features_ok=True)
    openings = 'Boss.top' if open_top else None
    part.shell(wall_mm * mm, openings=openings, name='Skin')
    return part


@pytest.mark.occ
class TestClosedFilletedBoxShellIsASolid:
    """A closed filleted box shells to a solid, not a ``TopoDS_Shell``.

    Derivation of 5853.097 mm³, independent of this build. L = 20 mm
    cube, four vertical edges only (top and bottom stay sharp) at
    r = 5 mm, closed wall t = 4 mm.

    A square corner of side r extruded through height L is replaced
    by a quarter-cylinder, so each edge removes
    ``r² (1 − π/4) L``:

        V_outer = L³ − 4 r² (1 − π/4) L
                = 8000 − 2000 (1 − π/4)
                = 6000 + 500 π

    The inward offset shrinks the cube to L − 2t = 12 mm and the
    fillet to r − t = 1 mm, over the same height 12 mm (top and
    bottom move in by t as well):

        V_inner = 12³ − 4 (1)² (1 − π/4) 12
                = 1728 − 48 (1 − π/4)
                = 1680 + 12 π

    The wall is the difference, quarter-cylinders included and no
    corner spheres because the horizontal edges are not filleted:

        V = V_outer − V_inner = 4320 + 488 π
          = 5853.097215… mm³
          = 5853.097 mm³ when rounded to 0.001 mm³

    OCC review 5326094588 measured the same geometry on OCCT 7.9.0
    and 8.0.1: the offset body is 1717.699 mm³ (1680 + 12 π) and the
    cut is 5853.097 mm³. That probe is not this build. Tolerance is
    0.001 mm³ absolute, the rounding unit of 5853.097.
    """

    def test_closed_filleted_box_is_a_valid_solid(self):
        import math

        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureEvaluator
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_SHELL, TopAbs_SOLID
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        evaluator = FeatureEvaluator(_filleted_box())
        shape = evaluator.evaluate()[1][0]
        props = GProp_GProps()
        brepgprop.VolumeProperties(shape, props)
        volume = props.Mass()

        analytic = 4320.0 + 488.0 * math.pi
        assert analytic == pytest.approx(5853.097, abs=5e-4)

        def count(kind):
            seen = TopTools_IndexedMapOfShape()
            walk = TopExp_Explorer(shape, kind)
            while walk.More():
                seen.Add(walk.Current())
                walk.Next()
            return seen.Size()

        assert BRepCheck_Analyzer(shape).IsValid()
        assert volume > 0.0
        assert volume == pytest.approx(5853.097, abs=1e-3)
        assert volume == pytest.approx(analytic, abs=1e-4)
        assert count(TopAbs_SOLID) == 1
        assert count(TopAbs_SHELL) == 2
        assert count(TopAbs_FACE) == 20
        assert not any('shell' in w.lower() for w in evaluator.warnings)
        assert not any('Cut failed' in w for w in evaluator.warnings)

    def test_a_wall_thicker_than_the_fillet_is_feature_build_error(self):
        """6 mm exceeds the r5 fillet. The refusal is FeatureBuildError.

        This also passes on base: the offset produces no solid, and
        that path already raised FeatureBuildError. It is a guard that
        the closed path still refuses, not a regression proof of the
        shell fix.
        """
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(_filleted_box(6.0)).evaluate()
        err = caught.value
        assert type(err) is FeatureBuildError
        assert 'Skin' in str(err)
        assert '6.0000 mm' in str(err)


@pytest.mark.occ
class TestAnOpenShellIsNotWrapped:
    """An open shell stays an error. It is never passed to SolidFromShell."""

    def test_an_open_shell_raises(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Sewing
        from OCC.Core.BRepCheck import BRepCheck_NoError, BRepCheck_Shell
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_SHELL
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods

        box = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Solid()
        faces = []
        walk = TopExp_Explorer(box, TopAbs_FACE)
        while walk.More():
            faces.append(topods.Face(walk.Current()))
            walk.Next()
        # Five faces of a closed box: one face missing, so the sew
        # is an open shell. BRepCheck_Shell.Closed reports NotClosed.
        sew = BRepBuilderAPI_Sewing(1.0e-6)
        for face in faces[:5]:
            sew.Add(face)
        sew.Perform()
        shell = sew.SewedShape()
        assert shell.ShapeType() == TopAbs_SHELL
        assert int(BRepCheck_Shell(topods.Shell(shell)).Closed(False)) != int(
            BRepCheck_NoError)

        part = Part(units=UnitSystem(length=mm, angle=degree),
                    name='open_shell', material=Material.aluminum())
        node = type('Node', (), {'name': 'Skin'})()
        with pytest.raises(FeatureBuildError, match='open shell') as caught:
            FeatureEvaluator(part)._solid_from_closed_shell(node, shell)
        message = str(caught.value)
        assert 'Skin' in message
        assert 'open shell' in message
        assert 'not wrapped' in message
        # Closed() is NotClosed on this sew, so the message names that
        # check. Real boundary edges are free as well, so the count
        # is named too. A degenerated edge is not part of the count.
        status = int(BRepCheck_Shell(topods.Shell(shell)).Closed(False))
        assert f'BRepCheck_Shell.Closed status {status}' in message
        free = FeatureEvaluator._free_edge_count(topods.Shell(shell))
        assert free > 0
        assert f'{free} free edge' in message


@pytest.mark.occ
class TestAFailedClosedCutIsNamed:
    """The closed-path cut must not escape as a bare ``RuntimeError``.

    ``_cut`` raises ``RuntimeError('BRepAlgoAPI_Cut failed')`` when
    the boolean is not done. That call sits outside the offset
    handler, so ``evaluate`` used to record a warning and keep the
    unhollowed solid. The closed path wraps it as
    ``FeatureBuildError`` and names the cut.
    """

    def test_a_failed_cut_raises_feature_build_error(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        part = box(shelled=True)
        evaluator = FeatureEvaluator(part)

        def fail_cut(base, tool):
            raise RuntimeError('BRepAlgoAPI_Cut failed')

        evaluator._cut = fail_cut
        with pytest.raises(FeatureBuildError) as caught:
            evaluator.evaluate()
        err = caught.value
        assert type(err) is FeatureBuildError
        assert isinstance(err.__cause__, RuntimeError)
        assert type(err.__cause__) is RuntimeError
        message = str(err)
        assert 'Skin' in message
        assert 'cutting the inward offset' in message
        assert 'BRepAlgoAPI_Cut failed' in message
        assert not evaluator.warnings


def _all_edges_filleted_box():
    """20 mm cube, all 12 edges filleted at r = 3 mm, closed 1 mm wall.

    Vertical edges first, on the sharp box (``side_0`` and ``side_2``
    each own two). That leaves each cap with four straight edges and
    four quarter-circle fillet ends. The straight ones are
    ``edge_0``, ``edge_3``, ``edge_4`` and ``edge_7``; one fillet
    call resolves every index against a single face, so the top and
    the bottom are two features. Those indices are the cap after the
    vertical fillets, which is when the features run.
    """
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='all_fillet_shell', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                     (20 * mm, 20 * mm), (0 * mm, 20 * mm)])
        return sk

    part.extrude(outline, depth=20 * mm, name='Boss')
    part.fillet(
        ['Boss.side_0.edge_0', 'Boss.side_0.edge_3'],
        radius=3 * mm, name='VerticalNear', later_features_ok=True)
    part.fillet(
        ['Boss.side_2.edge_0', 'Boss.side_2.edge_3'],
        radius=3 * mm, name='VerticalFar', later_features_ok=True)
    straight = ('edge_0', 'edge_3', 'edge_4', 'edge_7')
    part.fillet(
        [f'Boss.top.{edge}' for edge in straight],
        radius=3 * mm, name='Top', later_features_ok=True)
    part.fillet(
        [f'Boss.bottom.{edge}' for edge in straight],
        radius=3 * mm, name='Bottom', later_features_ok=True)
    part.shell(1 * mm, name='Skin')
    return part


@pytest.mark.occ
class TestAllEdgesFilletedBoxShellIsASolid:
    """All twelve edges filleted, then a closed 1 mm wall, is a solid.

    The inward offset of this solid is a closed shell that also
    carries degenerated (zero-length) edges. ``BRepCheck_Shell.Closed``
    reports closed. Those edges are not openings, so the shell is
    promoted and the cut is a solid.

    Derivation of 1915.321471 mm³, independent of this build. L = 20 mm,
    every edge filleted at r = 3 mm, wall t = 1 mm. Along each edge the
    straight run is L − 2r: a square of side r is replaced by a
    quarter-cylinder. Each of the eight corners, where three fillets
    meet, replaces a cube of side r with a sphere octant.

        V = L³ − 12 r² (1 − π/4) (L − 2r) − 8 r³ (1 − π/6)

    Outer, r = 3:

        V_outer = 8000 − 12·9·(1 − π/4)·14 − 8·27·(1 − π/6)
                = 8000 − 1512(1 − π/4) − 216(1 − π/6)
                = 6272 + 414 π

    Inward offset t = 1 shrinks the cube to 18 mm and the fillet to
    2 mm:

        V_inner = 18³ − 12·4·(1 − π/4)·14 − 8·8·(1 − π/6)
                = 5832 − 672(1 − π/4) − 64(1 − π/6)
                = 5096 + 536 π/3

    The wall is the difference:

        V = (6272 + 414 π) − (5096 + 536 π/3)
          = 1176 + 706 π/3
          = 1915.321471… mm³

    OCC review 5326240289 measured the same cut on OCCT 7.9.0 and
    8.0.1. Tolerance is 0.001 mm³ absolute.
    """

    def test_all_twelve_edges_filleted_is_a_valid_solid(self):
        import math

        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureEvaluator
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from OCC.Core.TopAbs import TopAbs_SOLID
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        evaluator = FeatureEvaluator(_all_edges_filleted_box())
        shape = evaluator.evaluate()[1][0]
        props = GProp_GProps()
        brepgprop.VolumeProperties(shape, props)
        volume = props.Mass()

        analytic = 1176.0 + 706.0 * math.pi / 3.0
        assert analytic == pytest.approx(1915.321471, abs=1e-3)

        seen = TopTools_IndexedMapOfShape()
        walk = TopExp_Explorer(shape, TopAbs_SOLID)
        while walk.More():
            seen.Add(walk.Current())
            walk.Next()

        assert BRepCheck_Analyzer(shape).IsValid()
        assert volume > 0.0
        assert volume == pytest.approx(1915.321471, abs=1e-3)
        assert volume == pytest.approx(analytic, abs=1e-3)
        assert seen.Size() == 1
        assert not evaluator.warnings


# ── U4 first slice: per-face thickness, OCC refusals, source round-trip ──────


def _r5_h20_cylinder():
    """Radius 5 mm, height 20 mm, on XY. Used by the curvature cases."""
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='r5_cyl', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        o = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(o, radius=5 * mm, name='outer')
        return sk

    part.extrude(disc, depth=20 * mm, name='Boss')
    return part


def _drafted_box(angle_deg, *, wall_mm=2.0, size_mm=20.0, open_top=True,
                 face_thickness=None):
    """Cube, inward draft on the four sides, then an inward shell."""
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='draft_shell', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (size_mm * mm, 0 * mm),
            (size_mm * mm, size_mm * mm),
            (0 * mm, size_mm * mm),
        ])
        return sk

    part.extrude(outline, depth=size_mm * mm, name='Boss')
    part.draft(
        ['Boss.side_0', 'Boss.side_1', 'Boss.side_2', 'Boss.side_3'],
        angle=angle_deg * degree,
        direction='+Z',
        neutral='Boss.bottom',
        name='Taper',
    )
    openings = 'Boss.top' if open_top else None
    part.shell(
        wall_mm * mm, openings=openings,
        face_thickness=face_thickness, name='Skin')
    return part


class TestPartShellFaceThickness:
    """Plain refusals: opening+override, non-positive, native G1 chain."""

    def test_an_opening_cannot_carry_an_override(self):
        part = box(shelled=False)
        with pytest.raises(ValueError, match='is an opening, so it has no wall'):
            part.shell(
                1 * mm, openings='Boss.top',
                face_thickness={'Boss.top': 2 * mm}, name='Nope')

    def test_a_non_positive_override_is_refused(self):
        part = box(shelled=False)
        with pytest.raises(ValueError, match='positive'):
            part.shell(
                1 * mm, face_thickness={'Boss.bottom': 0 * mm}, name='Nope')

    def test_a_bare_float_override_is_refused(self):
        part = box(shelled=False)
        with pytest.raises(TypeError, match='Quantity'):
            part.shell(
                1 * mm, face_thickness={'Boss.bottom': 3.0}, name='Nope')

    def test_an_empty_map_is_omitted(self):
        part = box(shelled=False)
        node = part.shell(1 * mm, face_thickness={}, name='Skin')
        assert 'face_thickness' not in node.params
        assert 'openings' not in node.params

    def test_none_is_omitted(self):
        part = box(shelled=False)
        node = part.shell(1 * mm, face_thickness=None, name='Skin')
        assert 'face_thickness' not in node.params

    def test_overrides_are_stored_as_si(self):
        part = box(shelled=False)
        node = part.shell(
            1 * mm, openings='Boss.top',
            face_thickness={'Boss.bottom': 3 * mm}, name='Skin')
        assert node.params['openings'] == ['Boss.top']
        assert node.params['face_thickness'] == {'Boss.bottom': 0.003}

    def test_a_native_fillet_mixed_chain_is_refused(self):
        part = box(shelled=False)
        # Public API: one vertical edge. On this cube that is
        # Boss.side_0 ∩ Boss.side_3, a connected G1 chain.
        part.fillet(
            'Boss.side_0.edge_0',
            radius=1 * mm, name='Round', later_features_ok=True)
        with pytest.raises(ValueError, match='G1-tangent chain') as caught:
            part.shell(
                1 * mm, openings='Boss.top',
                face_thickness={'Boss.side_0': 2 * mm}, name='Nope')
        message = str(caught.value)
        assert 'Boss.side_0' in message
        assert 'Boss.side_3' in message

    def test_disconnected_fillet_chains_may_differ(self):
        part = box(shelled=False)
        # Opposite corners: side_0 ∩ side_3 and side_2 ∩ side_1.
        part.fillet(
            'Boss.side_0.edge_0',
            radius=1 * mm, name='Near', later_features_ok=True)
        part.fillet(
            'Boss.side_2.edge_3',
            radius=1 * mm, name='Far', later_features_ok=True)
        node = part.shell(
            1 * mm, openings='Boss.top',
            face_thickness={
                'Boss.side_0': 2 * mm,
                'Boss.side_3': 2 * mm,
            },
            name='Skin')
        assert node.params['face_thickness'] == {
            'Boss.side_0': 0.002, 'Boss.side_3': 0.002,
        }

    def test_a_non_finite_override_is_refused(self):
        part = box(shelled=False)
        for bad in (float('nan') * mm, float('inf') * mm):
            with pytest.raises(ValueError, match='face_thickness'):
                part.shell(
                    1 * mm, face_thickness={'Boss.bottom': bad}, name='Nope')

    def test_a_non_finite_default_thickness_is_refused(self):
        part = box(shelled=False)
        for bad in (float('nan') * mm, float('inf') * mm):
            with pytest.raises(ValueError, match='thickness='):
                part.shell(bad, name='Nope')

    def test_a_uniform_slot_authors(self):
        part = _u_channel()
        node = part.get_feature('Skin')
        assert node.params['thickness_si'] == pytest.approx(0.002)
        assert 'face_thickness' not in node.params

    def test_an_unknown_override_face_is_refused(self):
        part = box(shelled=False)
        with pytest.raises(KeyError, match='NoSuch.bottom'):
            part.shell(
                1 * mm, face_thickness={'NoSuch.bottom': 2 * mm}, name='Nope')

    def test_predicted_fillet_edge_faces_name_both_sides(self):
        from kenforma.geometry.rounding_select import (
            predicted_fillet_edge_faces,
        )

        part = box(shelled=False)
        near = predicted_fillet_edge_faces(part, 'Boss.side_0.edge_0')
        far = predicted_fillet_edge_faces(part, 'Boss.side_2.edge_3')
        assert near == ('Boss.side_0', 'Boss.side_3')
        assert far == ('Boss.side_2', 'Boss.side_1')

    def test_the_public_signature_takes_face_thickness(self):
        import inspect

        names = list(inspect.signature(Part.shell).parameters)
        assert names == ['self', 'thickness', 'openings',
                         'face_thickness', 'name']


class TestShellSourceRoundTrip:
    """The .kenforma file is the save format. Reload keeps the map."""

    _SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='tray',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def outline(sk):
    sk.polyline([
        (0 * mm, 0 * mm),
        (10 * mm, 0 * mm),
        (10 * mm, 10 * mm),
        (0 * mm, 10 * mm),
    ], name='rim')
    return sk

part.extrude(outline, depth=10 * mm, name='Boss')
part.shell(
    1 * mm, openings='Boss.top',
    face_thickness={'Boss.bottom': 3 * mm},
    name='Skin',
)
"""

    def _write(self, tmp_path):
        path = tmp_path / 'tray.kenforma'
        path.write_text(self._SOURCE, encoding='utf-8')
        return path

    def test_runner_reloads_the_override_map(self, tmp_path):
        from kenforma.runner import KenformaRunner

        path = self._write(tmp_path)
        first = KenformaRunner().run(str(path))
        assert first.success, first.errors
        node = first.part.get_feature('Skin')
        assert node.kind == 'shell'
        assert node.params['thickness_si'] == pytest.approx(0.001, rel=1e-9)
        assert node.params['openings'] == ['Boss.top']
        assert node.params['face_thickness'] == {'Boss.bottom': 0.003}

        second = KenformaRunner().run(str(path))
        assert second.success, second.errors
        again = second.part.get_feature('Skin')
        assert again.params == node.params

    @pytest.mark.occ
    def test_reloaded_volume_is_552(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureEvaluator
        from kenforma.runner import KenformaRunner
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        path = self._write(tmp_path)
        result = KenformaRunner().run(str(path))
        assert result.success, result.errors
        solid = FeatureEvaluator(result.part).evaluate()[1][0]
        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)
        assert props.Mass() == pytest.approx(552.000, rel=1e-9)


class TestUniformCurvedShellKeepsMainIdentity:
    """Uniform curved shells stay the main ``f84e14a0`` tree.

    Geometry hash is the feature tree (no OCC). The three bodies
    Lead named: filleted box closed, filleted box open, r5
    cylinder at 4 mm. ``face_thickness`` is omitted, so the hash
    is what main would write. OCC then pins the volumes main
    already measures, and that STEP export writes a file.
    """

    _FILLETED_CLOSED = (
        'sha256:ac4c76a05642af0175dd700a30375ccd9ca1cdb13df2ecdb3726b9976703df66'
    )
    _FILLETED_OPEN = (
        'sha256:082320d14d92545392f3ebc2fea5540cef4cb0b97e5bfaed6f12f1c6cf5172b1'
    )
    _R5_OPEN_4MM = (
        'sha256:4eea527c80d2335a09defbe72d64aa159ed176c437aad764f9f2f02d2c7b2c80'
    )

    def _pin(self, part, digest):
        from kenforma.geometry import part_geometry_hash

        assert 'face_thickness' not in part._feature_index['Skin'].params
        assert part_geometry_hash(part) == digest

    def test_closed_filleted_box_hash(self):
        self._pin(_filleted_box(4.0), self._FILLETED_CLOSED)

    def test_open_filleted_box_hash(self):
        self._pin(_filleted_box(4.0, open_top=True), self._FILLETED_OPEN)

    def test_r5_cylinder_4_mm_hash(self):
        part = _r5_h20_cylinder()
        part.shell(4 * mm, openings='Boss.top', name='Skin')
        self._pin(part, self._R5_OPEN_4MM)

    @staticmethod
    def _blanked_step(part, tmp_path, name):
        import re
        from kenforma.export.step import export_step

        path = tmp_path / f'{name}.step'
        written = export_step(part, path)
        assert written.success, written.errors
        data = path.read_bytes()
        return re.sub(
            br'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}', b'TIMESTAMP', data)

    @pytest.mark.occ
    def test_closed_filleted_box_step_matches_main_volume(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureEvaluator
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        part = _filleted_box(4.0)
        self._pin(part, self._FILLETED_CLOSED)
        solid = FeatureEvaluator(part).evaluate()[1][0]
        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)
        assert props.Mass() == pytest.approx(5853.097, abs=1e-3)
        data = self._blanked_step(part, tmp_path, 'closed')
        assert b'CLOSED_SHELL' in data

    @pytest.mark.occ
    def test_open_filleted_box_step_is_one_shell(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureEvaluator
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.TopAbs import TopAbs_SHELL
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        part = _filleted_box(4.0, open_top=True)
        self._pin(part, self._FILLETED_OPEN)
        solid = FeatureEvaluator(part).evaluate()[1][0]
        assert BRepCheck_Analyzer(solid).IsValid()
        seen = TopTools_IndexedMapOfShape()
        walk = TopExp_Explorer(solid, TopAbs_SHELL)
        while walk.More():
            seen.Add(walk.Current())
            walk.Next()
        assert seen.Size() == 1
        data = self._blanked_step(part, tmp_path, 'open')
        assert data.startswith(b'ISO-10303-21;')

    @pytest.mark.occ
    def test_r5_cylinder_4_mm_step_matches_main_volume(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureEvaluator
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        part = _r5_h20_cylinder()
        part.shell(4 * mm, openings='Boss.top', name='Skin')
        self._pin(part, self._R5_OPEN_4MM)
        solid = FeatureEvaluator(part).evaluate()[1][0]
        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)
        assert props.Mass() == pytest.approx(1520.531, abs=1e-3)
        data = self._blanked_step(part, tmp_path, 'r5')
        assert data.startswith(b'ISO-10303-21;')


class TestShellFaceThicknessHelper:
    def test_empty_params_are_an_empty_map(self):
        from kenforma.geometry.rounding_select import (
            shell_face_thickness, thickness_for_shell_face,
        )

        assert shell_face_thickness({}) == {}
        assert shell_face_thickness({'thickness_si': 0.001}) == {}
        assert thickness_for_shell_face(
            {'thickness_si': 0.001}, 'Boss.bottom', 0.001) == 0.001

    def test_it_reads_stored_si(self):
        from kenforma.geometry.rounding_select import (
            shell_face_thickness, thickness_for_shell_face,
        )

        params = {'face_thickness': {'Boss.bottom': 0.003}}
        assert shell_face_thickness(params) == {'Boss.bottom': 0.003}
        assert thickness_for_shell_face(
            params, 'Boss.bottom', 0.001) == 0.003


class TestCurvatureSentence:
    def test_the_formatter_is_the_fixed_sentence(self):
        from kenforma.geometry._propagation import (
            _SHELL_CURVATURE_TOL_SI, format_shell_curvature_error,
        )

        assert _SHELL_CURVATURE_TOL_SI == 1e-9
        assert format_shell_curvature_error(
            'Skin', 0.006, 0.005, 'Boss.lateral') == (
            "'Skin': thickness 6.0000 mm is not less than "
            "the 5.0000 mm convex radius of face Boss.lateral."
        )


@pytest.mark.occ
class TestPerFaceThicknessOnTheSolid:
    """10 mm cube, top open, default 1 mm, bottom 3 mm: 552.000 mm³."""

    def _part(self):
        part = box(shelled=False)
        part.shell(
            1 * mm, openings='Boss.top',
            face_thickness={'Boss.bottom': 3 * mm}, name='Skin')
        return part

    def _solid(self, part):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureEvaluator

        return FeatureEvaluator(part).evaluate()[1][0]

    def test_the_per_face_cube_is_552(self):
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_SHELL, TopAbs_SOLID
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        solid = self._solid(self._part())
        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)

        def count(kind):
            seen = TopTools_IndexedMapOfShape()
            walk = TopExp_Explorer(solid, kind)
            while walk.More():
                seen.Add(walk.Current())
                walk.Next()
            return seen.Size()

        assert props.Mass() == pytest.approx(552.000, rel=1e-9)
        assert count(TopAbs_FACE) == 11
        assert count(TopAbs_SHELL) == 1
        assert count(TopAbs_SOLID) == 1

    def test_the_walls_are_3_mm_and_1_mm(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import iter_faces
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
        from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape
        from OCC.Core.gp import gp_Pnt

        solid = self._solid(self._part())
        bottoms = []
        x_sides = []
        for face in iter_faces(solid):
            attrs = occ_face_attrs(face)
            if attrs.get('kind') != 'plane':
                continue
            normal = attrs['normal']
            point = attrs['point']
            if abs(abs(normal[2]) - 1.0) <= 1e-9:
                bottoms.append((face, point, normal))
            elif abs(abs(normal[0]) - 1.0) <= 1e-9:
                x_sides.append((face, point, normal))

        def dist(point, face):
            vtx = BRepBuilderAPI_MakeVertex(gp_Pnt(*point)).Vertex()
            probe = BRepExtrema_DistShapeShape(vtx, face)
            probe.Perform()
            return probe.Value()

        # Outer bottom z=0 (n ≈ -Z); inner bottom z=3 (n ≈ +Z). The
        # leftover top-rim plane at z=10 is not a wall.
        outer_b = min(
            (row for row in bottoms if row[2][2] < 0.0),
            key=lambda row: row[1][2])
        inner_b = min(
            (row for row in bottoms if row[2][2] > 0.0 and row[1][2] < 8.0),
            key=lambda row: abs(row[1][2] - 3.0))
        mid = (5.0, 5.0, outer_b[1][2])
        assert dist(mid, inner_b[0]) == pytest.approx(3.0, abs=1e-6)

        outer_s = min(x_sides, key=lambda row: row[1][0])
        inner_s = min(
            (row for row in x_sides if row is not outer_s),
            key=lambda row: abs(row[1][0] - 1.0))
        mid_s = (outer_s[1][0], 5.0, 5.0)
        assert dist(mid_s, inner_s[0]) == pytest.approx(1.0, abs=1e-6)


def _l_block_plain(*, wall_mm=1.0, face_thickness=None, open_top=True):
    """20×20 L, 10 mm notch and height, no fillet. Notch faces meet concave."""
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='l_block_plain', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (20 * mm, 0 * mm),
            (20 * mm, 10 * mm),
            (10 * mm, 10 * mm),
            (10 * mm, 20 * mm),
            (0 * mm, 20 * mm),
        ], name='L')
        return sk

    part.extrude(outline, depth=10 * mm, name='Boss')
    openings = 'Boss.top' if open_top else None
    part.shell(
        wall_mm * mm, openings=openings,
        face_thickness=face_thickness, name='Skin')
    return part


@pytest.mark.occ
class TestConcaveMixedWallIsRefused:
    """B1: mixed walls on the L-notch, where GeomAbs_Arc would blend."""

    def test_an_overridden_notch_face_raises(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        part = _l_block_plain(
            wall_mm=1.0,
            face_thickness={'Boss.side_2': 3 * mm},
            open_top=True)
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        message = str(caught.value)
        assert 'concave edge between' in message
        assert 'Boss.side_2' in message
        assert 'Boss.side_3' in message
        assert 'Skin' in message


def _boss_on_plate():
    """20×20×5 plate, r3 boss on Pad.top, mixed walls at the foot."""
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='boss_plate', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='plate')
    def plate(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (20 * mm, 0 * mm),
            (20 * mm, 20 * mm),
            (0 * mm, 20 * mm),
        ], name='outline')
        return sk

    pad = part.extrude(plate, depth=5 * mm, name='Pad')

    @part.sketch(part.plane_from_face('Pad.top'), name='boss')
    def boss(sk):
        origin = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(origin, radius=3 * mm, name='outer')
        return sk

    stem = part.extrude(boss, depth=8 * mm, name='Boss')
    part.union(pad, stem, name='Joined')
    part.shell(
        1 * mm, face_thickness={'Boss.lateral': 2 * mm}, name='Skin')
    return part


@pytest.mark.occ
class TestBossOnPlateMixedWallIsRefused:
    """r3 boss on a 20×20×5 plate: 2 mm lateral vs 1 mm default."""

    def test_the_boss_foot_raises(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        part = _boss_on_plate()
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        message = str(caught.value)
        assert 'concave edge between' in message
        assert 'Boss.lateral' in message
        assert 'Pad.top' in message
        assert 'Skin' in message


@pytest.mark.occ
class TestOpposingWallsMustFitTogether:
    """S1: facing walls add; 6+6 on 10 mm refuses, 4+4 builds."""

    def _open_cube(self, overrides):
        part = box(shelled=False)
        part.shell(
            1 * mm, openings='Boss.top',
            face_thickness=overrides, name='Skin')
        return part

    def test_six_and_six_across_10_mm_raises(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        part = self._open_cube({
            'Boss.side_0': 6 * mm,
            'Boss.side_2': 6 * mm,
        })
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        message = str(caught.value)
        assert '6.0000 mm and 6.0000 mm' in message
        assert '10.0000 mm remaining-face clearance' in message

    def test_four_and_four_across_10_mm_builds(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureEvaluator
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from OCC.Core.TopAbs import TopAbs_SHELL
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        part = self._open_cube({
            'Boss.side_0': 4 * mm,
            'Boss.side_2': 4 * mm,
        })
        solid = FeatureEvaluator(part).evaluate()[1][0]
        assert BRepCheck_Analyzer(solid).IsValid()
        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)
        # 10³ − (8 × 2 × 9) = 856: 1 mm on X, 4 mm on Y, top open.
        assert props.Mass() == pytest.approx(856.000, rel=1e-9)
        seen = TopTools_IndexedMapOfShape()
        walk = TopExp_Explorer(solid, TopAbs_SHELL)
        while walk.More():
            seen.Add(walk.Current())
            walk.Next()
        assert seen.Size() == 1


def _u_channel():
    """16×12 U, 4 mm slot, 6 mm arms and bottom, 10 mm extrude, top open.

    A uniform 2 mm wall on the 4 mm slot is 2+2 ≥ 4. Main builds
    it: the slot faces offset away from each other.
    """
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='u_channel', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (16 * mm, 0 * mm),
            (16 * mm, 12 * mm),
            (10 * mm, 12 * mm),
            (10 * mm, 6 * mm),
            (6 * mm, 6 * mm),
            (6 * mm, 12 * mm),
            (0 * mm, 12 * mm),
        ], name='U')
        return sk

    part.extrude(outline, depth=10 * mm, name='Boss')
    part.shell(2 * mm, openings='Boss.top', name='Skin')
    return part


@pytest.mark.occ
class TestUniformSlotStillBuilds:
    """B3: a 4 mm slot with a uniform 2 mm wall is not 2+2 ≥ 4."""

    def test_the_u_channel_builds(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureEvaluator
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from OCC.Core.TopAbs import TopAbs_SHELL
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        part = _u_channel()
        solid = FeatureEvaluator(part).evaluate()[1][0]
        assert BRepCheck_Analyzer(solid).IsValid()
        import math

        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)
        # Solid 16×12×10 − 4×6×10 = 1680. A 2 mm top-open
        # shell with mitred inner corners is 1296. GeomAbs_Arc
        # rounds the cavity at the two reflex slot corners
        # (10,6) and (6,6): each adds a (4 − π) mm² sliver
        # over the 8 mm cavity height, so
        # 1296 − 2·8·(4 − π) = 1232 + 16π = 1282.265… mm³.
        analytic = 1232.0 + 16.0 * math.pi
        assert analytic == pytest.approx(1282.265, abs=5e-4)
        assert props.Mass() == pytest.approx(analytic, rel=1e-9)
        seen = TopTools_IndexedMapOfShape()
        walk = TopExp_Explorer(solid, TopAbs_SHELL)
        while walk.More():
            seen.Add(walk.Current())
            walk.Next()
        assert seen.Size() == 1


@pytest.mark.occ
class TestFilletedBoxMixedChainIsRefused:
    """20 mm box, r5 vertical fillets, top open, side override 3 mm."""

    def test_a_mixed_tangent_chain_raises(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        part = Part(units=UnitSystem(length=mm, angle=degree),
                    name='fillet_mixed', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                         (20 * mm, 20 * mm), (0 * mm, 20 * mm)])
            return sk

        part.extrude(outline, depth=20 * mm, name='Boss')
        part.fillet(
            ['Boss.side_0.edge_0', 'Boss.side_0.edge_3'],
            radius=5 * mm, name='RoundNear', later_features_ok=True)
        part.fillet(
            ['Boss.side_2.edge_0', 'Boss.side_2.edge_3'],
            radius=5 * mm, name='RoundFar', later_features_ok=True)
        # Authoring now sees the neighbours of those fillets. Plant
        # the override so this test is _hollow_solid, not Part.shell.
        part.shell(2 * mm, openings='Boss.top', name='Skin')
        part.get_feature('Skin').params['face_thickness'] = {
            'Boss.side_1': 0.003,
        }
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        message = str(caught.value)
        assert 'face_thickness mixes values on the G1-tangent chain' in message
        for name in ('Boss.side_0', 'Boss.side_1', 'Boss.side_2', 'Boss.side_3'):
            assert name in message
        assert 'unnamed' not in message


@pytest.mark.occ
class TestDraftedWallsStayDrafted:
    """5° and 10°, top open, wall 2 mm: parallel normals, 2.000000 mm."""

    @pytest.mark.parametrize('angle_deg', [5.0, 10.0])
    def test_inner_walls_match_the_draft(self, angle_deg):
        import math

        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import iter_faces
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
        from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape
        from OCC.Core.gp import gp_Pnt

        part = _drafted_box(angle_deg, wall_mm=2.0, size_mm=20.0)
        solid = FeatureEvaluator(part).evaluate()[1][0]
        sides = []
        for face in iter_faces(solid):
            attrs = occ_face_attrs(face)
            if attrs.get('kind') != 'plane':
                continue
            normal = attrs['normal']
            if abs(normal[2]) > 0.9:
                continue
            sides.append((face, normal, attrs['point']))

        def unit(vec):
            length = math.sqrt(sum(c * c for c in vec))
            return tuple(c / length for c in vec)

        def angle_between(a, b):
            dot = sum(x * y for x, y in zip(a, b))
            dot = max(-1.0, min(1.0, dot))
            return min(math.acos(dot), math.acos(-dot))

        def side_key(normal, point):
            if abs(normal[0]) >= abs(normal[1]):
                return 'x', 1 if point[0] > 10.0 else -1
            return 'y', 1 if point[1] > 10.0 else -1

        groups = {}
        for face, normal, point in sides:
            groups.setdefault(side_key(normal, point), []).append(
                (face, normal, point))

        pairs = []
        centre = (10.0, 10.0, 10.0)
        for rows in groups.values():
            assert len(rows) == 2
            rows = sorted(
                rows,
                key=lambda row: sum((row[2][k] - centre[k]) ** 2
                                    for k in range(3)),
                reverse=True)
            outer, inner = rows[0], rows[1]
            assert angle_between(unit(outer[1]), unit(inner[1])) <= 1e-9
            pairs.append((outer[0], outer[1], inner[0]))

        assert len(pairs) == 4
        for outer, _normal, inner in pairs:
            surf = BRepAdaptor_Surface(outer)
            umin, umax = surf.FirstUParameter(), surf.LastUParameter()
            vmin, vmax = surf.FirstVParameter(), surf.LastVParameter()
            samples = []
            for i in range(1, 12):
                for j in range(1, 12):
                    u = umin + (umax - umin) * i / 12.0
                    v = vmin + (vmax - vmin) * j / 12.0
                    point = surf.Value(u, v)
                    samples.append((point.X(), point.Y(), point.Z(), i, j))
            zs = [p[2] for p in samples]
            z0, z1 = min(zs), max(zs)
            span = max(z1 - z0, 1e-9)
            interior = [
                p for p in samples
                if 3 <= p[3] <= 9 and 3 <= p[4] <= 9]
            for frac in (0.125, 0.875):
                target = z0 + frac * span
                point = min(interior, key=lambda p: abs(p[2] - target))
                vtx = BRepBuilderAPI_MakeVertex(
                    gp_Pnt(point[0], point[1], point[2])).Vertex()
                probe = BRepExtrema_DistShapeShape(vtx, inner)
                probe.Perform()
                assert probe.Value() == pytest.approx(2.0, abs=1e-6)


@pytest.mark.occ
class TestThicknessPastConvexRadius:
    """r5 h20 cylinder: 6 / 5.0 / 5.1 refuse; 4 mm builds at 1520.531."""

    def _evaluate(self, openings, wall_mm):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureEvaluator

        part = _r5_h20_cylinder()
        part.shell(wall_mm * mm, openings=openings, name='Skin')
        return FeatureEvaluator(part).evaluate()

    def _raises(self, openings, wall_mm, radius_mm=5.0):
        from kenforma.export.step import FeatureBuildError
        from kenforma.geometry._propagation import (
            format_shell_curvature_error,
        )

        with pytest.raises(FeatureBuildError) as caught:
            self._evaluate(openings, wall_mm)
        sentence = format_shell_curvature_error(
            'Skin', wall_mm / 1000.0, radius_mm / 1000.0, 'Boss.lateral')
        assert str(caught.value) == sentence
        return caught.value

    def test_closed_6_mm_raises(self):
        self._raises(None, 6.0)

    def test_open_6_mm_raises(self):
        self._raises('Boss.top', 6.0)

    def test_open_5_mm_equality_raises(self):
        self._raises('Boss.top', 5.0)

    def test_open_5_1_mm_raises(self):
        self._raises('Boss.top', 5.1)

    def test_open_4_mm_builds(self):
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from OCC.Core.TopAbs import TopAbs_SHELL
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        solid = self._evaluate('Boss.top', 4.0)[1][0]
        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)
        seen = TopTools_IndexedMapOfShape()
        walk = TopExp_Explorer(solid, TopAbs_SHELL)
        while walk.More():
            seen.Add(walk.Current())
            walk.Next()
        assert props.Mass() == pytest.approx(1520.531, abs=1e-3)
        assert seen.Size() == 1


def _l_block(wall_mm, *, open_top=True):
    """20×20 L, 10 mm notch and height, concave r1 vertical fillet."""
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='l_block', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (20 * mm, 0 * mm),
            (20 * mm, 10 * mm),
            (10 * mm, 10 * mm),
            (10 * mm, 20 * mm),
            (0 * mm, 20 * mm),
        ], name='L')
        return sk

    part.extrude(outline, depth=10 * mm, name='Boss')
    part.fillet('Boss.side_2.edge_0', radius=1 * mm, name='Inside',
                later_features_ok=True)
    openings = 'Boss.top' if open_top else None
    part.shell(wall_mm * mm, openings=openings, name='Skin')
    return part


def _through_hole_box(wall_mm, *, openings=None):
    """30×30×10 box, r3 through-hole, then a uniform shell."""
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='hole_box', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (30 * mm, 0 * mm),
            (30 * mm, 30 * mm),
            (0 * mm, 30 * mm),
        ], name='rim')
        return sk

    part.extrude(outline, depth=10 * mm, name='Boss')
    top = part.offset_plane(part.XY_plane, offset=10 * mm)

    @part.sketch(top, name='bore')
    def bore(sk):
        centre = sk.point(15 * mm, 15 * mm, name='O')
        sk.circle(centre, radius=3 * mm, name='hole')
        return sk

    part.cut_extrude(bore, depth=10 * mm, name='Hole')
    part.shell(wall_mm * mm, openings=openings, name='Skin')
    return part


def _sphere_r5():
    """Radius-5 mm sphere: a meridian semicircle closed on the axis."""
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='sphere_shell', material=Material.aluminum())

    @part.sketch(part.XZ_plane, name='section')
    def section(sk):
        centre = sk.point(0 * mm, 0 * mm, name='C')
        south = sk.point(0 * mm, -5 * mm, name='S')
        north = sk.point(0 * mm, 5 * mm, name='N')
        sk.arc(centre, 5 * mm, -90 * degree, 180 * degree, name='hemi')
        sk.line(north, south, name='diameter')
        return sk

    part.revolve(section, name='Ball')
    return part


def _shell_volume(part):
    from kenforma.export.step import FeatureEvaluator
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    _shape, solids = FeatureEvaluator(part).evaluate()
    props = GProp_GProps()
    brepgprop.VolumeProperties(solids[0], props)
    return props.Mass()


@pytest.mark.occ
class TestConcaveFilletAndHoleAreNotCapped:
    """Uniform shells that main already built: concave faces are free."""

    def test_the_l_block_concave_fillet_matches_main(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        open_2 = _shell_volume(_l_block(2.0))
        open_3 = _shell_volume(_l_block(3.0))
        assert open_2 == pytest.approx(1738.695, abs=1e-3)
        assert open_3 == pytest.approx(2306.111, abs=1e-3)

    def test_the_through_hole_box_matches_main(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        open_3 = _shell_volume(_through_hole_box(3.0, openings='Boss.top'))
        open_4 = _shell_volume(_through_hole_box(4.0, openings='Boss.top'))
        closed_4 = _shell_volume(_through_hole_box(4.0))
        assert open_3 == pytest.approx(5476.938, abs=1e-3)
        assert open_4 == pytest.approx(6736.885, abs=1e-3)
        assert closed_4 == pytest.approx(8057.133, abs=1e-3)


@pytest.mark.occ
class TestConvexSphereStillRefuses:
    """The convex cap still fires; the sentence is the shared formatter."""

    def test_a_sphere_past_the_radius_raises_the_exact_sentence(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator
        from kenforma.geometry._propagation import (
            format_shell_curvature_error,
        )

        part = _sphere_r5()
        part.shell(6 * mm, name='Skin')
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        message = str(caught.value)
        assert 'is not less than' in message
        assert 'unnamed' not in message
        assert message.startswith("'Skin': thickness 6.0000 mm")
        face = message.rsplit(' face ', 1)[-1].rstrip('.')
        assert face
        assert message == format_shell_curvature_error(
            'Skin', 0.006, 0.005, face)


@pytest.mark.occ
class TestCurvatureRefusalNamesTheFace:
    """A fillet / torus without a matcher id is still named."""

    def test_a_convex_fillet_refusal_does_not_say_unnamed(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator
        from kenforma.geometry._propagation import (
            format_shell_curvature_error,
        )

        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(_filleted_box(6.0)).evaluate()
        assert str(caught.value) == format_shell_curvature_error(
            'Skin', 0.006, 0.005, 'Boss.side_0.fillet')
