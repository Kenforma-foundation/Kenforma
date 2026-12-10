"""
tests/test_gl_viewport.py
=========================
Tests for the GLSL SDF compiler — no Qt or OpenGL required.
The GlslSdfCompiler is pure Python and testable headlessly.
"""

import pytest
from pathlib import Path

from kenforma.ui.gl_viewport import GlslSdfCompiler


@pytest.fixture
def examples():
    return Path(__file__).parent.parent / 'examples'


@pytest.fixture
def compiler():
    return GlslSdfCompiler()


# ── Bracket ───────────────────────────────────────────────────────────────────

class TestBracketCompile:

    def test_compiles_without_error(self, compiler, examples):
        from kenforma.runner import KenformaRunner
        r = KenformaRunner().run(str(examples / 'bracket.kenforma'))
        assert r.success
        glsl = compiler.compile(r.part)
        assert isinstance(glsl, str)
        assert len(glsl) > 50

    def test_contains_sdf_scene_function(self, compiler, examples):
        from kenforma.runner import KenformaRunner
        r = KenformaRunner().run(str(examples / 'bracket.kenforma'))
        glsl = compiler.compile(r.part)
        assert 'float sdf_scene(vec3 p)' in glsl

    def test_contains_sdf_box(self, compiler, examples):
        """Extrude maps to sdf_box."""
        from kenforma.runner import KenformaRunner
        r = KenformaRunner().run(str(examples / 'bracket.kenforma'))
        glsl = compiler.compile(r.part)
        assert 'sdf_box(' in glsl

    def test_contains_sdf_cylinder(self, compiler, examples):
        """Cut extrude of circle maps to sdf_cylinder."""
        from kenforma.runner import KenformaRunner
        r = KenformaRunner().run(str(examples / 'bracket.kenforma'))
        glsl = compiler.compile(r.part)
        assert 'sdf_cylinder' in glsl   # sdf_cylinder or sdf_cylinder_z

    def test_contains_sdf_subtract(self, compiler, examples):
        """Holes are subtracted from the base."""
        from kenforma.runner import KenformaRunner
        r = KenformaRunner().run(str(examples / 'bracket.kenforma'))
        glsl = compiler.compile(r.part)
        assert 'sdf_subtract(' in glsl

    def test_four_holes_in_pattern(self, compiler, examples):
        """Pattern of 4 holes → 4 sdf_cylinder calls."""
        from kenforma.runner import KenformaRunner
        r = KenformaRunner().run(str(examples / 'bracket.kenforma'))
        glsl = compiler.compile(r.part)
        assert glsl.count('sdf_cylinder_z(') == 4

    def test_correct_box_dimensions(self, compiler, examples):
        """Bracket is 6×4×0.25in — verify SI dimensions in GLSL."""
        from kenforma.runner import KenformaRunner
        r = KenformaRunner().run(str(examples / 'bracket.kenforma'))
        glsl = compiler.compile(r.part)
        # 6in/2 = 0.0762m, 4in/2 = 0.0508m, 0.25in/2 = 0.003175m
        assert '0.076200' in glsl
        assert '0.050800' in glsl
        assert '0.003175' in glsl

    def test_hole_positions_in_pattern(self, compiler, examples):
        """Holes at 0.75, 2.25, 3.75, 5.25 in from left edge."""
        from kenforma.runner import KenformaRunner
        r = KenformaRunner().run(str(examples / 'bracket.kenforma'))
        glsl = compiler.compile(r.part)
        # First hole at x=0.75in = 0.019050m
        assert '0.019050' in glsl
        # Fourth hole at x=0.75+3*1.5 = 5.25in = 0.133350m
        assert '0.133350' in glsl

    def test_returns_last_variable(self, compiler, examples):
        """GLSL function must return the final SDF variable."""
        from kenforma.runner import KenformaRunner
        r = KenformaRunner().run(str(examples / 'bracket.kenforma'))
        glsl = compiler.compile(r.part)
        lines = [l.strip() for l in glsl.strip().split('\n')]
        last = lines[-2]   # second to last (last is '}')
        assert last.startswith('return ')


# ── Mount plate ───────────────────────────────────────────────────────────────

class TestMountPlateCompile:

    def test_compiles(self, compiler, examples):
        from kenforma.runner import KenformaRunner
        r = KenformaRunner().run(str(examples / 'mount_plate.kenforma'))
        assert r.success
        glsl = compiler.compile(r.part)
        assert 'float sdf_scene(vec3 p)' in glsl
        assert 'sdf_box(' in glsl

    def test_has_subtract(self, compiler, examples):
        from kenforma.runner import KenformaRunner
        r = KenformaRunner().run(str(examples / 'mount_plate.kenforma'))
        glsl = compiler.compile(r.part)
        assert 'sdf_subtract(' in glsl


# ── Assembly ──────────────────────────────────────────────────────────────────

class TestAssemblyCompile:

    def test_engine_mount_compiles(self, compiler, examples):
        from kenforma.runner import KenformaRunner
        r = KenformaRunner().run(str(examples / 'engine_mount.kenforma'))
        assert r.success and r.assembly is not None
        glsl = compiler.compile_assembly(r.assembly)
        assert 'float sdf_scene(vec3 p)' in glsl

    def test_assembly_contains_union(self, compiler, examples):
        from kenforma.runner import KenformaRunner
        r = KenformaRunner().run(str(examples / 'engine_mount.kenforma'))
        glsl = compiler.compile_assembly(r.assembly)
        assert 'sdf_union(' in glsl

    def test_assembly_has_per_part_functions(self, compiler, examples):
        """One function per distinct *shape*, since 2026-09-09.

        This asserted `sdf_part_0` and `sdf_part_1` — the per-INSTANCE
        wrappers the instance dispatch path emits, one for every instance
        whether or not two of them are the same part. Shape dispatch
        became the default when the card measured it 1.11x faster, and it
        emits `sdf_partdef_N` per distinct shape with the transform read
        from a texture. Engine mount is two instances of two different
        parts, so the count is the same here either way; what changed is
        which name carries the geometry.
        """
        from kenforma.runner import KenformaRunner
        r = KenformaRunner().run(str(examples / 'engine_mount.kenforma'))
        glsl = compiler.compile_assembly(r.assembly)
        assert 'float sdf_partdef_0(vec3 p)' in glsl
        assert 'float sdf_partdef_1(vec3 p)' in glsl

    def test_the_instance_path_still_emits_its_own_wrappers(self, compiler,
                                                            examples):
        """The A/B arm has to keep working, and it is what every number
        of record before 2026-09-09 was measured on."""
        from kenforma.runner import KenformaRunner
        from kenforma.ui.gl.compiler import set_dispatch
        r = KenformaRunner().run(str(examples / 'engine_mount.kenforma'))
        previous = set_dispatch('instance')
        try:
            glsl = compiler.compile_assembly(r.assembly)
        finally:
            set_dispatch(previous)
        assert 'float sdf_part_0(vec3 p)' in glsl
        assert 'float sdf_part_1(vec3 p)' in glsl

    def test_bolt_stack_compiles(self, compiler, examples):
        from kenforma.runner import KenformaRunner
        r = KenformaRunner().run(str(examples / 'bolt_stack.kenforma'))
        assert r.success and r.assembly is not None
        glsl = compiler.compile_assembly(r.assembly)
        assert 'sdf_scene' in glsl

    def test_angle_bracket_compiles(self, compiler, examples):
        from kenforma.runner import KenformaRunner
        r = KenformaRunner().run(str(examples / 'angle_bracket.kenforma'))
        assert r.success and r.assembly is not None
        glsl = compiler.compile_assembly(r.assembly)
        assert 'sdf_scene' in glsl


# ── Sketch resolution ─────────────────────────────────────────────────────────

class TestSketchResolution:

    def test_resolve_sketch_by_string_name(self, compiler, examples):
        """Compiler resolves sketch names stored as strings in extrude params."""
        from kenforma.runner import KenformaRunner
        r = KenformaRunner().run(str(examples / 'bracket.kenforma'))
        # If this works without AttributeError it means string→Sketch resolved
        glsl = compiler.compile(r.part)
        assert 'NONE' not in glsl   # 'NONE' appears only if no feature was compiled

    def test_resolve_feature_by_string_name(self, compiler, examples):
        """Pattern_linear's 'feature' param is a string name — must resolve."""
        from kenforma.runner import KenformaRunner
        r = KenformaRunner().run(str(examples / 'bracket.kenforma'))
        glsl = compiler.compile(r.part)
        # 4 holes means pattern resolved the cut feature correctly
        assert glsl.count('sdf_cylinder_z(') == 4

    def test_empty_part_is_an_empty_field(self, compiler):
        """A part with no features is an empty field, not a 100 mm box.

        File → New. A feature that exists but emits no SDF still gets
        the placeholder; this part has no features.
        """
        from kenforma.part import Part, Material
        from kenforma.units import UnitSystem, inch, degree
        from kenforma.color import ColorRegistry
        units = UnitSystem(length=inch, angle=degree)
        part  = Part(name='empty', units=units,
                     material=Material.aluminum(), registry=ColorRegistry())
        glsl = compiler.compile(part)
        assert 'float d1 = 1e9;' in glsl
        assert 'sdf_box' not in glsl
        assert 'sdf_scene' in glsl


# ── Device pixel ratio ────────────────────────────────────────────────────────
#
# `width()`/`height()` are logical pixels; GL rasterises device pixels. Qt
# hands `resizeGL` device pixels for `glViewport`, and `gl_FragCoord` in the
# fragment shader is in device pixels, so `uResolution` has to be device
# pixels too. `_paint_frame` was taking it from `width()/height()`, which
# made the shader's
#
#     uv = (gl_FragCoord.xy - uResolution * 0.5) / uResolution.y
#
# span twice its range and sit off-centre at dpr 2 — the model drawn zoomed
# in and shifted on any retina or fractionally-scaled display.
#
# `pick_at` already did this arithmetic inline and correctly. That the two
# disagreed is why it survived: each looked right on its own.
#
# Tested against the real method bound to a stand-in, as elsewhere in this
# suite — nothing constructs KenformaGLViewport, because QOpenGLWidget's
# constructor aborts under QT_QPA_PLATFORM=offscreen.

from kenforma.ui.gl.viewport import KenformaGLViewport      # noqa: E402


class _Surface:
    """Just the three accessors framebuffer_size() reads."""

    framebuffer_size = KenformaGLViewport.framebuffer_size

    def __init__(self, w, h, dpr):
        self._w, self._h, self._dpr = w, h, dpr

    def width(self):              return self._w
    def height(self):             return self._h
    def devicePixelRatioF(self):  return self._dpr


class TestFramebufferSize:

    def test_dpr_1_is_the_logical_size(self):
        assert _Surface(1920, 1200, 1.0).framebuffer_size() == (1920, 1200)

    def test_dpr_2_doubles_both_axes(self):
        """The case the brief names, and the one that was wrong: a retina
        display rasterises four times the pixels."""
        assert _Surface(1920, 1200, 2.0).framebuffer_size() == (3840, 2400)

    def test_a_fractional_ratio_rounds_rather_than_truncates(self):
        """125% and 150% scaling are ordinary desktop settings, and
        truncating loses a row of pixels at the edge of the viewport."""
        assert _Surface(1280, 800, 1.5).framebuffer_size() == (1920, 1200)
        assert _Surface(1001, 501, 1.25).framebuffer_size() == (1251, 626)

    def test_it_never_returns_zero(self):
        """A zero would divide by zero in the shader's uv, and a collapsed
        widget is a real state during layout."""
        assert _Surface(0, 0, 1.0).framebuffer_size() == (1, 1)
        assert _Surface(1, 1, 0.4).framebuffer_size() == (1, 1)

    def test_the_result_is_integral(self):
        w, h = _Surface(1280, 800, 1.5).framebuffer_size()
        assert isinstance(w, int) and isinstance(h, int)

    def test_paint_frame_takes_uresolution_from_it(self):
        """The fix itself: had `_paint_frame` kept calling width()/height()
        every test above would still pass while the shader stayed wrong."""
        names = KenformaGLViewport._paint_frame.__code__.co_names
        assert 'framebuffer_size' in names

    def test_the_pick_pass_uses_the_same_helper(self):
        """Picking casts the same ray as rendering. If the two derive the
        resolution differently, a click lands somewhere the user did not
        press — which is how the mismatch hid, one side being right.

        The call moved from pick_at into _read_pick_pixel when face
        picking gave pick_at a second caller, and from there into
        _read_pick_region when box-select grew a rectangle readback.
        The property is unchanged: one place the pick pass sizes
        itself."""
        assert 'framebuffer_size' in \
            KenformaGLViewport._read_pick_region.__code__.co_names
        assert 'framebuffer_size' in \
            KenformaGLViewport._read_pick_pixel.__code__.co_names

    def test_every_readback_sizes_itself_from_the_helper(self):
        """Two readbacks would be two places to get the size wrong.

        This used to assert a single glReadPixels in the whole class. R1
        stage 0 adds a second one — the debug-mode capture reads the whole
        framebuffer back — so the count is no longer the property worth
        pinning. The property always was that no readback works out its
        own extent: both go through framebuffer_size(), and any third one
        must too.

        Stage 1's leaf counter wanted a second debug capture, and got a
        shared `_capture_debug_frame` rather than a copy of the first —
        so the set below shrank by a name instead of growing by one.
        """
        readers = {
            name: fn for name, fn in vars(KenformaGLViewport).items()
            if getattr(fn, '__code__', None) is not None
            and 'glReadPixels' in fn.__code__.co_names
        }
        assert set(readers) == {'_read_pick_region', '_capture_debug_frame'}
        for name, fn in readers.items():
            assert 'framebuffer_size' in fn.__code__.co_names, name


class TestTheAssemblyCameraFits:
    """`load_assembly` called `self._part_world_bbox(...)`, which is
    GlslSdfCompiler's method and not the viewport's. Every assembly ever
    loaded raised AttributeError there, the surrounding except logged a
    warning, and the camera silently kept its default framing.

    It surfaced from `--suite assembly`: a benchmark whose camera does not
    frame the assembly measures a screenful of background, and the
    steps-per-ray histogram it produces is of empty space.
    """

    def test_the_method_belongs_to_the_compiler(self):
        from kenforma.ui.gl.compiler import GlslSdfCompiler
        assert hasattr(GlslSdfCompiler, '_part_world_bbox')
        assert not hasattr(KenformaGLViewport, '_part_world_bbox')

    def test_load_assembly_calls_it_on_the_compiler(self):
        import inspect
        src = inspect.getsource(KenformaGLViewport.load_assembly)
        assert 'compiler._part_world_bbox(' in src
        assert 'self._part_world_bbox(' not in src

    def test_the_fit_is_reached_for_a_real_assembly(self):
        """The arithmetic load_assembly does, run outside the widget: if
        this raises, the except swallows it and the camera does not move.
        Needs no GL context — only the compiler and the runner."""
        from kenforma.runner import KenformaRunner
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        result = KenformaRunner().run(
            str(Path(__file__).parent.parent / 'examples'
                / 'starfighter.kenforma'))
        assert result.assembly is not None

        compiler = GlslSdfCompiler()
        spans = []
        for inst in result.assembly.instances:
            if inst.part is None:
                continue
            t = getattr(inst, '_initial_transform', None)
            bbox = compiler._part_world_bbox(
                inst.part, t if t is not None else inst.transform)
            spans.append((bbox.min, bbox.max))

        assert spans, 'no instance produced a bbox'
        lo = [min(s[0][i] for s in spans) for i in range(3)]
        hi = [max(s[1][i] for s in spans) for i in range(3)]
        # A metre-scale assembly, not a degenerate point at the origin.
        assert all(h - lo_i > 0.1 for h, lo_i in zip(hi, lo))
