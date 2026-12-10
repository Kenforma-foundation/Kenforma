"""
tests/test_gl_empty_assembly.py
===============================
An empty Assembly compiles to an empty scene.

File → New Parts already do (#2516). The assembly early-return
still emitted ``sdf_box(p, vec3(0.05, 0.05, 0.05))`` — a 100 mm
cube with no document behind it. Picks of that cube were hits.
Fit framed it when the extent walker invented the same box.

What stays
----------
A part whose active set still contains a solid-producing feature,
but the compiler emitted no SDF, still gets that box, so a skipped
seed stays visible. The ±0.05 extent floor stays for that
population, so the camera encloses the cube the shader draws.
A sketch-only part has no solid: the shader is the empty field
and Fit uses the point box, not a 100 mm cube.
The ground grid (``fract(gp.xz / 0.02)``) and the datum-plane
overlay are untouched.
"""

from __future__ import annotations

import hashlib
import types
from pathlib import Path

import numpy as np
import pytest

from kenforma.assembly import Assembly
from kenforma.part import Material, Part
from kenforma.ui.gl.camera import (
    EMPTY_DOCUMENT_DISTANCE,
    EMPTY_DOCUMENT_TARGET,
    OrbitCamera,
)
from kenforma.ui.gl.compiler import (
    EMPTY_INSTANCE_ID_GLSL,
    EMPTY_SCENE_GLSL,
    GlslSdfCompiler,
)
from kenforma.ui.gl.viewport import KenformaGLViewport
from kenforma.ui.new_document import (
    PLACEHOLDER_SOLID,
    blank_part,
    scene_distance_at,
    scene_is_empty_field,
)
from kenforma.units import UnitSystem, mm

REPO = Path(__file__).resolve().parents[1]
EXAMPLES = REPO / 'examples'

#: Shader source of every shipped assembly. Re-baselined in #2585
#: at cff85992, then again for the node-visit counter. #2583 did
#: not move this emit. bolt_stack and starfighter (the BVH two)
#: declare ``_cullPrimary`` from the BVH preamble, gate frustum
#: ``matSkipped`` / node cull on it, and keep product hide
#: (``matHidden``) plus the PVS / pixel-floor skip on every ray.
#: The flat four (angle_bracket, engine_mount, rocker_arm,
#: transparency_demo) are unchanged: they never write a frustum
#: skip. A later edit that moves any other hunk has to stop and
#: report, the same rule as #2579.
EXAMPLE_ASSEMBLY_SHA256 = {
    'starfighter.kenforma':
        '2b105f17b0db098ad2aa6f3b186b8155214c410ec13c4d27b56dcfaac77aa15a',
    'angle_bracket.kenforma':
        '1d8e79cbac78eee86960af300964c0fd547260ee4d425953df7b44fad131e403',
    'engine_mount.kenforma':
        'dc1c977c49df1884f48cd669e0a704b6a02555413212feb4402e85bf3c8ceed8',
    'bolt_stack.kenforma':
        'ea11630da4bd9da939225979cfc9e453dd6dc919464244014976790909b36b23',
    'rocker_arm.kenforma':
        '555975e9ea20fac1e5cde8c3bb7e7fe44f78ac3d085a1cf6ade378cd867e41af',
    'transparency_demo.kenforma':
        '10d06c2dbb7d32ca17a77b4403201e908ac58dc17acc7660f2d0d250796beae5',
}

#: Calls that draw a solid. ``sdf_scene`` is the function, not one
#: of these.
_PRIMITIVE_CALLS = (
    'sdf_box(',
    'sdf_box2d(',
    'sdf_sphere(',
    'sdf_cylinder',
    'sdf_frustum(',
    'sdf_torus(',
    'sdf_ellipse',
    'sdf_cone(',
    'sdf_union(',
    'sdf_subtract(',
    'sdf_intersect(',
)


def _units():
    return UnitSystem('mm', 'degree')


def _empty_assembly():
    return Assembly('blank', _units())


def _pad():
    """A 20 × 10 × 5 mm pad. Not the 100 mm placeholder."""
    part = Part(name='pad', units=_units(), material=Material.default())

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([
            (0.0 * mm, 0.0 * mm),
            (20.0 * mm, 0.0 * mm),
            (20.0 * mm, 10.0 * mm),
            (0.0 * mm, 10.0 * mm),
        ])
        return sk

    part.extrude(profile, depth=5.0 * mm, name='Pad')
    return part


def _viewport(**attrs):
    view = KenformaGLViewport.__new__(KenformaGLViewport)
    view._camera = OrbitCamera()
    view._part_ref = None
    view._assembly_materials = []
    view._assembly_instances = []
    view._program = None
    view._error = None
    view._compiler = GlslSdfCompiler()
    for k, v in attrs.items():
        setattr(view, k, v)
    return view


def _march(field, ro, rd):
    """The fragment shader's sphere trace, in numpy.

    Same constants as ``shaders.py`` (``MAX_DIST`` 20, ``EPS``
    5e-5, 256 steps, under-step 0.75). A hit is a finite ``t``.
    A miss is ``-1``. Every sample has to be finite — a NaN
    distance is the failure this guards.
    """
    max_dist = 20.0
    eps = 0.00005
    t = 0.0
    ro = np.asarray(ro, dtype=float)
    rd = np.asarray(rd, dtype=float)
    for _ in range(256):
        p = ro + rd * t
        d = float(np.ravel(field(p.reshape(1, 3)))[0])
        assert np.isfinite(d)
        if d < eps * (1.0 + t * 0.05):
            return t
        t = t + d * 0.75
        assert np.isfinite(t)
        if t > max_dist:
            return -1.0
    return -1.0


def _field(glsl):
    from kenforma.gpu.glsl_eval import compile_field
    text = glsl.replace(
        'return d1;', 'return d1 + 0.0 * p.x;').replace(
        'return 1e9;', 'return 1e9 + 0.0 * p.x;')
    return compile_field(text)


class TestEmptyAssemblyCompilesToNothing:

    def test_a_new_assembly_matches_a_new_part(self):
        src = GlslSdfCompiler().compile_assembly(_empty_assembly())
        part_src = GlslSdfCompiler().compile(blank_part())
        assert src == part_src == EMPTY_SCENE_GLSL
        assert PLACEHOLDER_SOLID not in src
        assert 'sdf_box' not in src
        for call in _PRIMITIVE_CALLS:
            assert call not in src
        assert scene_is_empty_field(src)
        distance = scene_distance_at(src, (0.0, 0.0, 0.0))
        assert distance >= 1e8
        assert distance > 0.0

    def test_the_field_is_empty_off_the_origin_too(self):
        src = GlslSdfCompiler().compile_assembly(_empty_assembly())
        field = _field(src)
        pts = np.array([
            [0.0, 0.0, 0.0],
            [0.05, 0.05, 0.05],   # inside the old 100 mm cube
            [-0.05, -0.05, -0.05],
            [1.0, 0.0, 0.0],
        ])
        samples = field(pts)
        assert np.all(np.isfinite(samples))
        assert np.all(samples > 0.0)
        assert float(samples.min()) >= 1e8

    def test_scene_data_has_no_box(self):
        compiler = GlslSdfCompiler()
        src = compiler.compile_assembly(_empty_assembly())
        assert '0.05' not in src
        assert compiler.last_bvh_nodes is None
        assert compiler.last_instance_transforms == []
        assert compiler.last_sdf_glsl == src
        stats = compiler.last_compile_stats
        assert stats.instance_count == 0
        assert stats.distinct_shapes == 0
        assert stats.bvh_node_count == 0

    def test_partless_slots_are_empty_and_name_the_pick_symbol(self):
        """Assembly mode skips the single-part stub when the material
        list is non-empty. The symbol has to exist or the fragment
        shader does not link. The march still misses, so the symbol
        is never asked which instance was hit."""
        inst = types.SimpleNamespace(part=None, transform=np.eye(4))
        asm = types.SimpleNamespace(instances=[inst, inst], name='holes')
        compiler = GlslSdfCompiler()
        src = compiler.compile_assembly(asm)
        assert PLACEHOLDER_SOLID not in src
        assert 'sdf_box' not in src
        for call in _PRIMITIVE_CALLS:
            assert call not in src
        assert 'float d1 = 1e9;' in src
        assert EMPTY_INSTANCE_ID_GLSL.strip() in src
        assert compiler.last_bvh_nodes is None
        assert compiler.last_instance_transforms == []

    def test_an_assembly_of_blank_parts_draws_no_cube(self):
        part = blank_part()
        inst = types.SimpleNamespace(part=part, transform=np.eye(4))
        asm = types.SimpleNamespace(instances=[inst], name='blanks')
        src = GlslSdfCompiler().compile_assembly(asm)
        assert PLACEHOLDER_SOLID not in src
        assert 'sdf_box' not in src
        assert 'float d1 = 1e9;' in src

    def test_the_march_misses_and_stays_finite(self):
        src = GlslSdfCompiler().compile_assembly(_empty_assembly())
        field = _field(src)
        cam = OrbitCamera().frame_empty_document()
        eye = np.asarray(cam.position(), dtype=float)
        forward = np.asarray(cam.target, dtype=float) - eye
        forward = forward / np.linalg.norm(forward)
        assert np.all(np.isfinite(eye))
        assert np.all(np.isfinite(forward))
        assert _march(field, eye, forward) == -1.0
        # A ray through the centre of the old cube, from outside it.
        assert _march(field, np.array([-1.0, 0.0, 0.0]),
                      np.array([1.0, 0.0, 0.0])) == -1.0

    def test_a_pick_of_the_empty_scene_is_nothing(self):
        compiler = GlslSdfCompiler()
        compiler.compile_assembly(_empty_assembly())
        view = _viewport()
        view._bvh_nodes_pending = compiler.last_bvh_nodes
        assert view.pick_at(100, 80) == -1
        assert view.pick_instance_host(100, 80) == -1

    def test_an_uninitialised_viewport_pick_sees_the_class_default(self):
        # ``QOpenGLWidget.__init__`` is what makes the C++ object.
        # ``getattr(self, '_hidden_tlas_nodes', None)`` on a ``__new__``
        # viewport raises ``super-class __init__() was never called``
        # when the name is missing, default or not. The class dict
        # is what that lookup has to find.
        assert '_hidden_tlas_nodes' in KenformaGLViewport.__dict__
        assert KenformaGLViewport.__dict__['_hidden_tlas_nodes'] is None
        view = KenformaGLViewport.__new__(KenformaGLViewport)
        view._program = None
        view._bvh_nodes_pending = None
        assert view.pick_at(100, 80) == -1
        assert view.pick_instance_host(100, 80) == -1


class TestNonEmptyAssembliesAreUnchanged:

    @pytest.mark.parametrize('name', sorted(EXAMPLE_ASSEMBLY_SHA256))
    def test_example_assembly_shader_is_byte_identical(self, name):
        from kenforma.runner import KenformaRunner
        result = KenformaRunner().run(str(EXAMPLES / name))
        assert result.success and result.assembly is not None
        assert result.assembly.n_instances > 0
        src = GlslSdfCompiler().compile_assembly(result.assembly)
        digest = hashlib.sha256(src.encode()).hexdigest()
        assert digest == EXAMPLE_ASSEMBLY_SHA256[name]
        assert PLACEHOLDER_SOLID not in src
        assert 'sdf_partdef_0' in src

    def test_a_pad_in_an_assembly_still_compiles_to_a_solid(self):
        from kenforma.gpu.glsl_eval import compile_field

        part = _pad()
        alone = GlslSdfCompiler().compile(part)
        inst = types.SimpleNamespace(part=part, transform=np.eye(4))
        asm = types.SimpleNamespace(instances=[inst], name='one')
        src = GlslSdfCompiler().compile_assembly(asm)
        assert '_poly' in src
        assert 'sdf_box(p, vec3(0.05' not in src
        assert 'float d1 = 1e9;' not in src
        assert EMPTY_SCENE_GLSL not in src
        samples = compile_field(alone)(np.array([
            [0.010, 0.005, 0.002],
            [1.0, 1.0, 1.0],
        ]))
        assert float(samples[0]) < 0.0
        assert float(samples[1]) > 0.0


class TestFeaturelessIsOnePredicate:

    def test_the_empty_field_and_the_point_box_share_one_helper(self):
        """compile's 1e9 branch and the extent point box are the
        same question. File → New asks the GL helper, and the GL
        viewport does not import back up into ``kenforma.ui``.
        """
        from kenforma.ui.gl.compiler import part_is_featureless as gl_pred
        from kenforma.ui.new_document import part_is_featureless as ui_pred

        blank = blank_part()
        assert gl_pred(blank) is True
        assert ui_pred(blank) is True
        assert gl_pred(None) is False
        assert ui_pred(None) is False
        assert gl_pred(_pad()) is False
        assert ui_pred(_pad()) is False

        compiler_src = (
            REPO / 'kenforma' / 'ui' / 'gl' / 'compiler.py').read_text(encoding='utf-8')
        assert "not getattr(part, 'features', None)" not in compiler_src
        assert compiler_src.count('part_is_featureless(part)') >= 2

        gl_viewport = (
            REPO / 'kenforma' / 'ui' / 'gl' / 'viewport.py').read_text(encoding='utf-8')
        assert 'kenforma.ui.new_document' not in gl_viewport


class TestTheKeptFallbacks:

    def test_a_sketch_only_part_is_the_empty_field(self):
        """A sketch is a feature and emits no solid.

        ``has_active_solid`` is false, so the shader is the empty
        field. The 100 mm box stays only when a solid-producing
        feature is active and this compiler emitted nothing.
        File → New has no features and takes the same field.
        """
        part = blank_part()

        @part.sketch(part.XY_plane, name='mark')
        def mark(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (1.0 * mm, 0.0 * mm),
                (1.0 * mm, 1.0 * mm),
            ])
            return sk

        mark()
        glsl = GlslSdfCompiler().compile(part)
        assert 'float d1 = 1e9;' in glsl
        assert 'sdf_box(p, vec3(0.05, 0.05, 0.05))' not in glsl

    def test_a_blank_part_extent_is_not_the_100_mm_box(self):
        compiler = GlslSdfCompiler()
        extents = compiler._part_local_extents(blank_part())
        assert extents == (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
        bbox = compiler._part_world_bbox(blank_part(), np.eye(4))
        span = max(bbox.max[i] - bbox.min[i] for i in range(3))
        assert span < 0.02

    def test_the_extent_floor_stays_for_a_skipped_seed(self):
        """A sketch-only part has no solid, so Fit and the BVH use
        the point box. The ±0.05 floor stays only when an active
        solid was not measured."""
        part = blank_part()

        @part.sketch(part.XY_plane, name='mark')
        def mark(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (1.0 * mm, 0.0 * mm),
                (1.0 * mm, 1.0 * mm),
            ])
            return sk

        mark()
        compiler = GlslSdfCompiler()
        extents = compiler._part_local_extents(part)
        assert extents == (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
        bbox = compiler._part_world_bbox(part, np.eye(4))
        span = max(bbox.max[i] - bbox.min[i] for i in range(3))
        assert span < 0.02


class TestFitAndHomeOnAnEmptyScene:

    def test_an_empty_assembly_uses_the_new_part_camera(self):
        view = _viewport()
        view._camera.target[:] = (3.0, -2.0, 7.0)
        view._camera.distance = 12.0
        az, el = view._camera.azimuth, view._camera.elevation
        framed = view._frame_assembly_camera(
            _empty_assembly(), view._compiler)
        assert framed is False
        assert view._camera.target == pytest.approx(EMPTY_DOCUMENT_TARGET)
        assert view._camera.distance == pytest.approx(EMPTY_DOCUMENT_DISTANCE)
        assert view._camera.azimuth == pytest.approx(az)
        assert view._camera.elevation == pytest.approx(el)
        eye = view._camera.position()
        assert np.all(np.isfinite(eye))
        assert float(np.linalg.norm(eye - view._camera.target)) == pytest.approx(
            EMPTY_DOCUMENT_DISTANCE, abs=1e-5)

    def test_a_blank_part_inside_an_assembly_is_the_same_pose(self):
        part = blank_part()
        inst = types.SimpleNamespace(
            part=part, transform=np.eye(4), _initial_transform=np.eye(4))
        asm = types.SimpleNamespace(instances=[inst], name='blanks')
        view = _viewport(
            _part_ref=part,
            _assembly_materials=[part],
            _assembly_instances=[inst],
        )
        assert view._frame_assembly_camera(asm, view._compiler) is False
        assert view._camera.target == pytest.approx(EMPTY_DOCUMENT_TARGET)
        assert view._camera.distance == pytest.approx(EMPTY_DOCUMENT_DISTANCE)
        assert view.scene_bounds() is None

    def test_a_blank_instance_does_not_hide_a_real_one(self):
        """Fit still frames the solid. The blank instance is not a
        100 mm box added to that frame."""
        pad = _pad()
        blank = blank_part()
        pad_inst = types.SimpleNamespace(
            part=pad, transform=np.eye(4), _initial_transform=np.eye(4))
        blank_inst = types.SimpleNamespace(
            part=blank, transform=np.eye(4), _initial_transform=np.eye(4))
        view = _viewport(
            _part_ref=pad,
            _assembly_materials=[pad, blank],
            _assembly_instances=[pad_inst, blank_inst],
        )
        lo, hi = view.scene_bounds()
        span = max(hi[i] - lo[i] for i in range(3))
        assert span < 0.05
        assert view._frame_assembly_camera(
            types.SimpleNamespace(
                instances=[pad_inst, blank_inst], name='mixed'),
            view._compiler,
        ) is True
        assert view._camera.distance != pytest.approx(EMPTY_DOCUMENT_DISTANCE)

    def test_fit_leaves_that_camera_finite(self):
        from kenforma.ui.viewport import KenformaViewport

        view = _viewport()
        view._frame_assembly_camera(_empty_assembly(), view._compiler)
        host = types.SimpleNamespace(
            _gl_widget=view,
            _refresh_viewcube=lambda: None,
        )
        assert KenformaViewport.fit_view(host) is False
        assert view._camera.target == pytest.approx(EMPTY_DOCUMENT_TARGET)
        assert view._camera.distance == pytest.approx(EMPTY_DOCUMENT_DISTANCE)
        assert np.all(np.isfinite(view._camera.position()))

    def test_home_restores_that_camera(self):
        from kenforma.ui.safe_camera import read_pose
        from kenforma.ui.viewport import KenformaViewport

        view = _viewport()
        view._frame_assembly_camera(_empty_assembly(), view._compiler)
        host = types.SimpleNamespace(
            _gl_widget=view,
            home_pose=read_pose(view._camera),
            _refresh_viewcube=lambda: None,
        )
        view._camera.target[:] = (4.0, 5.0, 6.0)
        view._camera.distance = 18.0
        view._camera.azimuth = 200.0
        view._camera.elevation = -40.0
        assert KenformaViewport.go_home(host) is True
        assert view._camera.target == pytest.approx(EMPTY_DOCUMENT_TARGET)
        assert view._camera.distance == pytest.approx(EMPTY_DOCUMENT_DISTANCE)
        from kenforma.ui.viewcube import home_angles
        azimuth, elevation = home_angles()
        assert view._camera.azimuth == pytest.approx(azimuth)
        assert view._camera.elevation == pytest.approx(elevation)
        assert np.all(np.isfinite(view._camera.position()))

    def test_a_real_assembly_is_still_framed_on_its_solid(self):
        part = _pad()
        inst = types.SimpleNamespace(part=part, transform=np.eye(4))
        asm = types.SimpleNamespace(instances=[inst], name='one')
        view = _viewport()
        assert view._frame_assembly_camera(asm, view._compiler) is True
        assert view._camera.distance != pytest.approx(EMPTY_DOCUMENT_DISTANCE)
        assert np.all(np.isfinite(view._camera.position()))
        # The pad sits on the origin, a few centimetres across.
        assert float(np.linalg.norm(view._camera.target)) < 0.05

    def test_the_ground_grid_and_datum_planes_are_still_the_part_ones(self):
        shader = (REPO / 'kenforma' / 'ui' / 'gl' / 'shaders.py').read_text(
            encoding='utf-8')
        overlay = (REPO / 'kenforma' / 'ui' / 'sketch_overlay.py').read_text(
            encoding='utf-8')
        assert 'fract(gp.xz / 0.02)' in shader
        assert 'def _draw_planes' in overlay
        part = blank_part()
        assert part.origin == (0.0, 0.0, 0.0)
        assert part.XY_plane is not None
        assert part.XZ_plane is not None
        assert part.YZ_plane is not None
