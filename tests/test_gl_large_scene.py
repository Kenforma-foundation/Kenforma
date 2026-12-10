"""Large-scene render scale and effects gate (#2764).

The gate is a pure function of instance count N and the requested
settings. These tests do not open a GL context and do not time a
1M paint.
"""

from __future__ import annotations

import inspect
import json
import sys
from datetime import date
from pathlib import Path
import pytest

from kenforma.ui.gl import viewport as viewport_mod
from kenforma.ui.gl.large_scene import (
    HISTORICAL_1M_FPS,
    HISTORICAL_1M_FPS_DATE,
    HISTORICAL_1M_FPS_MS,
    LARGE_SCENE_EFFECTS_STATUS,
    LARGE_SCENE_INSTANCE_THRESHOLD,
    LARGE_SCENE_RENDER_SCALE,
    NOT_YET_MEASURED_CARD_STATUS,
    SOFTWARE_RENDERER_CARD_STATUS,
    SOFTWARE_RENDERER_MARKERS,
    VIRTUAL_GPU_CARD_STATUS,
    VIRTUAL_GPU_MARKERS,
    EffectsSettings,
    build_1m_fps_card,
    card_refusal_status,
    effects_state_label,
    format_1m_fps_card,
    gate_scene,
    gated_effects,
    gated_shade_mask,
    is_large_scene,
    is_software_renderer,
    is_virtual_gpu,
    large_scene_status_text,
    refuses_card_proof,
    render_scale_for_instances,
    scaled_target_size,
    write_1m_fps_card,
)
from kenforma.ui.gl.shaders import (
    SHADE_ALL,
    SHADE_AO,
    SHADE_SHADOW,
    SHADE_TRANSPARENT,
)
from kenforma.ui.gl.viewport import KenformaGLViewport

from ._viewport_api import _ViewportApi

BELOW = LARGE_SCENE_INSTANCE_THRESHOLD - 1
AT = LARGE_SCENE_INSTANCE_THRESHOLD


def _view(n: int, *, shade_mask: int = SHADE_ALL, pick: bool = False):
    """Viewport methods on a plain object. No QOpenGLWidget."""
    view = _ViewportApi()
    view._shade_mask = shade_mask
    view._assembly_materials = [object()] * int(n)
    view._assembly_instances = view._assembly_materials
    view._part_ref = None
    view._pick_mode = pick
    return view


class TestThresholdConstants:
    def test_threshold_and_scale_are_named(self):
        assert LARGE_SCENE_INSTANCE_THRESHOLD == 1_000_000
        assert LARGE_SCENE_RENDER_SCALE == 0.5

    def test_boundary_is_inclusive(self):
        assert not is_large_scene(BELOW)
        assert is_large_scene(AT)
        assert is_large_scene(AT + 1)


class TestRenderScaleGate:
    def test_full_scale_just_below_threshold(self):
        assert render_scale_for_instances(BELOW) == 1.0
        assert scaled_target_size(1854, 1131, 1.0) == (1854, 1131)

    def test_half_scale_at_threshold(self):
        assert render_scale_for_instances(AT) == LARGE_SCENE_RENDER_SCALE
        assert scaled_target_size(1854, 1131, LARGE_SCENE_RENDER_SCALE) == (
            927, 565)

    def test_viewport_matches_the_pure_gate(self):
        below = _view(BELOW)
        at = _view(AT)
        assert KenformaGLViewport.effective_render_scale(below) == 1.0
        assert KenformaGLViewport.effective_render_scale(at) == 0.5
        w, h, scale = KenformaGLViewport._paint_target_size(at, 1000, 800)
        assert scale == 0.5
        assert (w, h) == (500, 400)

    def test_pick_stays_full_resolution(self):
        at = _view(AT, pick=True)
        w, h, scale = KenformaGLViewport._paint_target_size(at, 1000, 800)
        assert scale == 1.0
        assert (w, h) == (1000, 800)

    def test_selection_keeps_the_half_scale_above_threshold(self):
        at = _view(AT)
        at._selected_instance = 0
        w, h, scale = KenformaGLViewport._paint_target_size(at, 1000, 800)
        assert scale == 0.5
        assert (w, h) == (500, 400)

    @pytest.mark.parametrize('flag', KenformaGLViewport.READBACK_SCALE_FLAGS)
    def test_each_readback_flag_forces_scale_1_above_threshold(self, flag):
        at = _view(AT)
        setattr(at, flag, True)
        w, h, scale = KenformaGLViewport._paint_target_size(at, 1000, 800)
        assert scale == 1.0
        assert (w, h) == (1000, 800)


class TestEffectsGate:
    def test_requested_settings_pass_below_threshold(self):
        on = gated_effects(BELOW, EffectsSettings(True, True))
        assert on.soft_shadows and on.ambient_occlusion
        off = gated_effects(BELOW, EffectsSettings(False, False))
        assert not off.soft_shadows and not off.ambient_occlusion

    def test_shadows_and_ao_off_at_threshold(self):
        gated = gated_effects(AT, EffectsSettings(True, True))
        assert gated == EffectsSettings(False, False)
        assert gated_shade_mask(AT, SHADE_ALL) == SHADE_TRANSPARENT
        assert gated_shade_mask(BELOW, SHADE_ALL) == SHADE_ALL

    def test_other_shade_bits_stay(self):
        requested = SHADE_SHADOW | SHADE_AO | SHADE_TRANSPARENT
        assert gated_shade_mask(AT, requested) == SHADE_TRANSPARENT
        assert gated_shade_mask(BELOW, SHADE_SHADOW) == SHADE_SHADOW

    def test_status_text_is_plain(self):
        assert large_scene_status_text(BELOW) == ''
        text = large_scene_status_text(AT)
        assert text == LARGE_SCENE_EFFECTS_STATUS
        assert 'effects reduced' in text.lower()
        assert 'very large' in text.lower()

    def test_viewport_uploads_the_gated_mask(self):
        below = _view(BELOW)
        at = _view(AT)
        assert KenformaGLViewport.effective_shade_mask(below) == SHADE_ALL
        assert KenformaGLViewport.effective_shade_mask(at) == SHADE_TRANSPARENT
        assert KenformaGLViewport.large_scene_status_text(below) == ''
        assert (KenformaGLViewport.large_scene_status_text(at)
                == LARGE_SCENE_EFFECTS_STATUS)

    def test_gate_scene_is_a_function_of_n_only(self):
        below = gate_scene(BELOW)
        at = gate_scene(AT)
        assert below.render_scale == 1.0
        assert not below.effects_reduced
        assert at.render_scale == 0.5
        assert at.effects_reduced
        assert not at.soft_shadows and not at.ambient_occlusion
        assert effects_state_label(
            EffectsSettings(at.soft_shadows, at.ambient_occlusion)
        ) == 'reduced'


class TestSoftwareRendererCard:
    def test_markers(self):
        assert is_software_renderer('llvmpipe (LLVM 15.0.7, 256 bits)')
        assert is_software_renderer('Google SwiftShader')
        assert is_software_renderer('Mesa softpipe')
        assert is_software_renderer('Mesa Software Rasterizer')
        assert not is_software_renderer('')
        assert not is_software_renderer(None)
        assert not is_software_renderer('NVIDIA GeForce RTX 4090')
        assert not is_software_renderer('Mesa Intel(R) UHD Graphics')

    def test_software_cannot_be_written_as_proof(self, tmp_path: Path):
        card = build_1m_fps_card(
            instance_count=AT,
            renderer='llvmpipe (LLVM 19, 256 bits)',
            driver='OpenGL 4.5 (Compatibility Profile) Mesa',
            head_sha='abc123',
            when=date(2026, 9, 28),
            ms_per_frame=12.0,
            fps=83.3,
            proof=True)
        assert card['status'] == SOFTWARE_RENDERER_CARD_STATUS
        assert card['proof'] is False
        assert card['ms_per_frame'] is None
        assert card['fps'] is None
        assert card['n'] == AT
        assert card['render_scale'] == 0.5
        assert card['effects'] == 'reduced'
        assert card['historical_ms_per_frame'] == HISTORICAL_1M_FPS_MS
        assert card['historical_fps'] == HISTORICAL_1M_FPS
        assert card['historical_date'] == HISTORICAL_1M_FPS_DATE
        dest = tmp_path / 'card.json'
        written = write_1m_fps_card(dest, {
            **card,
            'proof': True,
            'ms_per_frame': 12.0,
            'fps': 83.3,
            'status': 'measured',
        })
        assert written['status'] == SOFTWARE_RENDERER_CARD_STATUS
        assert written['proof'] is False
        on_disk = json.loads(dest.read_text(encoding='utf-8'))
        assert on_disk['status'] == SOFTWARE_RENDERER_CARD_STATUS
        assert on_disk['fps'] is None

    def test_hardware_without_a_median_stays_unmeasured(self):
        card = build_1m_fps_card(
            instance_count=AT,
            renderer='NVIDIA GeForce RTX 4090',
            driver='575.64',
            head_sha='deadbeef',
            when=date(2026, 9, 28))
        assert card['status'] == NOT_YET_MEASURED_CARD_STATUS
        assert card['proof'] is False
        assert card['ms_per_frame'] is None
        assert card['gpu'] == 'NVIDIA GeForce RTX 4090'
        assert '4090' in card['hardware']
        text = format_1m_fps_card(card)
        assert 'not yet measured' in text
        assert '1M-fps card' in text
        assert str(AT) in text
        assert '0.5' in text
        assert 'reduced' in text

    @pytest.mark.parametrize(
        'marker',
        SOFTWARE_RENDERER_MARKERS + VIRTUAL_GPU_MARKERS + ('',))
    def test_each_refusal_marker_and_empty_string_refuse_a_proof(self, marker):
        renderer = '' if marker == '' else f'Acme {marker} adapter'
        card = build_1m_fps_card(
            instance_count=AT,
            renderer=renderer,
            driver='',
            head_sha='abc',
            when=date(2026, 9, 28),
            ms_per_frame=12.0,
            fps=83.3,
            proof=True)
        assert refuses_card_proof(renderer)
        assert card['proof'] is False
        assert card['ms_per_frame'] is None
        assert card['fps'] is None
        assert card['status'] == card_refusal_status(renderer)
        if marker == '':
            assert card['hardware'] == ''
            assert card['status'] == NOT_YET_MEASURED_CARD_STATUS
        elif marker in VIRTUAL_GPU_MARKERS:
            assert card['status'] == VIRTUAL_GPU_CARD_STATUS
            assert is_virtual_gpu(renderer)
        else:
            assert card['status'] == SOFTWARE_RENDERER_CARD_STATUS
            assert is_software_renderer(renderer)

    def test_empty_renderer_does_not_fall_back_to_platform(self):
        card = build_1m_fps_card(
            instance_count=AT,
            renderer='',
            proof=True,
            ms_per_frame=10.0,
            fps=100.0)
        assert card['proof'] is False
        assert card['hardware'] == ''
        assert 'Linux' not in card['hardware']


class _FakeScaleGL:
    """Stand-in GL for the scale-target alloc / release paths."""

    FRAMEBUFFER = 36160
    FRAMEBUFFER_BINDING = 36006
    FRAMEBUFFER_COMPLETE = 36053
    FRAMEBUFFER_INCOMPLETE = 36054
    TEXTURE_2D = 3553
    RGBA8 = 32856
    RGBA = 6408
    UNSIGNED_BYTE = 5121
    LINEAR = 9729
    CLAMP_TO_EDGE = 33071
    COLOR_ATTACHMENT0 = 36064
    TEXTURE_MIN_FILTER = 10241
    TEXTURE_MAG_FILTER = 10240
    TEXTURE_WRAP_S = 10242
    TEXTURE_WRAP_T = 10243

    def __init__(self, *, complete=True, fail_at=None, widget_fbo=7):
        self.complete = complete
        self.fail_at = fail_at
        self.bound = int(widget_fbo)
        self.widget_fbo = int(widget_fbo)
        self.deleted_fbos = []
        self.deleted_texs = []
        self.binds = []
        self.next_tex = 100
        self.next_fbo = 200

    def glGetIntegerv(self, enum):
        return self.bound

    def glGenTextures(self, n):
        if self.fail_at == 'tex':
            raise RuntimeError('no tex')
        self.next_tex += 1
        return self.next_tex

    def glGenFramebuffers(self, n):
        if self.fail_at == 'fbo':
            raise RuntimeError('no fbo')
        self.next_fbo += 1
        return self.next_fbo

    def glBindTexture(self, *a):
        if self.fail_at == 'bind_tex':
            raise RuntimeError('bind tex failed')

    def glTexImage2D(self, *a):
        if self.fail_at == 'image':
            raise RuntimeError('no image')

    def glTexParameteri(self, *a):
        pass

    def glBindFramebuffer(self, target, name):
        self.bound = int(name)
        self.binds.append(int(name))

    def glFramebufferTexture2D(self, *a):
        pass

    def glCheckFramebufferStatus(self, target):
        if self.fail_at == 'status':
            raise RuntimeError('status failed')
        return (self.FRAMEBUFFER_COMPLETE if self.complete
                else self.FRAMEBUFFER_INCOMPLETE)

    def glDeleteFramebuffers(self, n, names):
        self.deleted_fbos.extend(int(x) for x in names)
        if self.bound in [int(x) for x in names]:
            self.bound = 0

    def glDeleteTextures(self, n, names):
        self.deleted_texs.extend(int(x) for x in names)


class _FakeQOpenGLContext:
    """Stand-in for ``QOpenGLContext.currentContext()``."""

    current = None

    @staticmethod
    def currentContext():
        return _FakeQOpenGLContext.current


class _PartStub:
    name = 'small'


class _AssemblyStub:
    name = 'small'
    instances = ()


class _CompilerStub:
    last_compile_stats = None
    last_bvh_nodes = None
    last_instance_transforms = None

    def reset_assembly_state(self):
        return None

    def compile(self, _part):
        return ''

    def update_assembly(self, _assembly):
        return ''


def _scale_view_with_target(n=AT, *, fbo=9, tex=8, size=(500, 400)):
    """Allocated scale target on a stub viewport. No QOpenGLWidget."""
    view = _view(n)
    view._scale_fbo = fbo
    view._scale_tex = tex
    view._scale_size = size
    view._scale_prev_fbo = None
    view._overlay = None
    view._compiler = _CompilerStub()
    view._camera = type('Cam', (), {
        'frame_empty_document': lambda self: None,
    })()
    view.update = lambda: None
    view._would_refit = lambda _assembly: False
    view._first_paint_lod_wanted = lambda _assembly: False
    view.sync_product_hide = lambda: False
    view.note_visibility_changed = lambda: None
    return view


def _drop_below_gate(view, how):
    """``load_part``, ``load_assembly`` or ``clear`` after doneCurrent."""
    def rebuild():
        _FakeQOpenGLContext.current = None

    view._rebuild_shader = rebuild
    if how == 'load_part':
        KenformaGLViewport.load_part(view, _PartStub(), keep_camera=True)
    elif how == 'load_assembly':
        KenformaGLViewport.load_assembly(view, _AssemblyStub())
    elif how == 'clear':
        view._assembly_materials = [object()] * BELOW
        view._assembly_instances = view._assembly_materials
        view._part_ref = None
        KenformaGLViewport.clear(view)
    else:
        raise ValueError(how)


def _install_fake_scale_gl(monkeypatch, fake):
    names = (
        'glGetIntegerv', 'glGenTextures', 'glBindTexture', 'glTexImage2D',
        'glTexParameteri', 'glGenFramebuffers', 'glBindFramebuffer',
        'glFramebufferTexture2D', 'glCheckFramebufferStatus',
        'glDeleteFramebuffers', 'glDeleteTextures',
    )
    for name in names:
        monkeypatch.setattr(
            viewport_mod, name, getattr(fake, name), raising=False)
    constants = {
        'GL_FRAMEBUFFER': fake.FRAMEBUFFER,
        'GL_FRAMEBUFFER_BINDING': fake.FRAMEBUFFER_BINDING,
        'GL_FRAMEBUFFER_COMPLETE': fake.FRAMEBUFFER_COMPLETE,
        'GL_TEXTURE_2D': fake.TEXTURE_2D,
        'GL_RGBA8': fake.RGBA8,
        'GL_RGBA': fake.RGBA,
        'GL_UNSIGNED_BYTE': fake.UNSIGNED_BYTE,
        'GL_LINEAR': fake.LINEAR,
        'GL_CLAMP_TO_EDGE': fake.CLAMP_TO_EDGE,
        'GL_COLOR_ATTACHMENT0': fake.COLOR_ATTACHMENT0,
        'GL_TEXTURE_MIN_FILTER': fake.TEXTURE_MIN_FILTER,
        'GL_TEXTURE_MAG_FILTER': fake.TEXTURE_MAG_FILTER,
        'GL_TEXTURE_WRAP_S': fake.TEXTURE_WRAP_S,
        'GL_TEXTURE_WRAP_T': fake.TEXTURE_WRAP_T,
    }
    for name, value in constants.items():
        monkeypatch.setattr(viewport_mod, name, value, raising=False)
    return fake


class TestScaleTargetLifetime:
    def test_initialize_gl_forgets_scale_names_without_deleting(self):
        src = inspect.getsource(KenformaGLViewport.initializeGL)
        assert '_forget_scale_target' in src
        assert '_release_scale_target' not in src
        forget = inspect.getsource(KenformaGLViewport._forget_scale_target)
        assert 'glDelete' not in forget
        view = _view(AT)
        view._scale_fbo = 9
        view._scale_tex = 8
        view._scale_size = (500, 400)
        view._scale_prev_fbo = 1
        KenformaGLViewport._forget_scale_target(view)
        assert view._scale_fbo is None
        assert view._scale_tex is None
        assert view._scale_size == (0, 0)
        assert view._scale_prev_fbo is None

    def test_initialize_gl_forgets_stale_names_on_reinit(self, monkeypatch):
        view = _view(AT)
        view._scale_fbo = 9
        view._scale_tex = 8
        view._scale_size = (500, 400)
        view._scale_prev_fbo = 1
        view._rebuild_shader = lambda: None
        monkeypatch.setattr(
            viewport_mod, 'glEnable', lambda *a: None, raising=False)
        monkeypatch.setattr(
            viewport_mod, 'glClearColor', lambda *a: None, raising=False)
        monkeypatch.setattr(
            viewport_mod, 'glGenVertexArrays', lambda n: 1, raising=False)
        monkeypatch.setattr(
            viewport_mod, 'GL_DEPTH_TEST', 2929, raising=False)
        # With PyQt6 installed, SketchOverlay(self) raises TypeError on the
        # _ViewportApi stand-in (not a QWidget), which initializeGL does not
        # catch. Block the import so both environments take the same
        # ImportError branch; this test is about the scale target only.
        monkeypatch.setitem(sys.modules, 'kenforma.ui.sketch_overlay', None)
        KenformaGLViewport.initializeGL(view)
        assert view._scale_fbo is None
        assert view._scale_tex is None
        assert view._scale_size == (0, 0)
        assert view._scale_prev_fbo is None

    def test_alloc_failure_restores_the_widget_framebuffer(
            self, monkeypatch):
        fake = _install_fake_scale_gl(
            monkeypatch, _FakeScaleGL(complete=False, widget_fbo=7))
        view = _view(AT)
        view._scale_fbo = None
        view._scale_tex = None
        view._scale_size = (0, 0)
        assert KenformaGLViewport._alloc_scale_target(view, 500, 400) is False
        assert view._scale_fbo is None
        assert view._scale_tex is None
        assert fake.bound == fake.widget_fbo
        assert fake.bound != 0
        assert fake.binds[-1] == fake.widget_fbo

    def test_alloc_exception_restores_the_widget_framebuffer(
            self, monkeypatch):
        fake = _install_fake_scale_gl(
            monkeypatch, _FakeScaleGL(fail_at='image', widget_fbo=11))
        view = _view(AT)
        assert KenformaGLViewport._alloc_scale_target(view, 500, 400) is False
        assert view._scale_fbo is None
        assert fake.bound == 11
        assert 0 not in fake.binds or fake.binds[-1] == 11

    def test_scale_target_released_when_count_drops_below_threshold(
            self, monkeypatch):
        fake = _install_fake_scale_gl(
            monkeypatch, _FakeScaleGL(widget_fbo=7))
        own = object()
        _FakeQOpenGLContext.current = own
        monkeypatch.setattr(
            viewport_mod, 'QOpenGLContext', _FakeQOpenGLContext)
        view = _scale_view_with_target()
        view.context = lambda: own
        KenformaGLViewport._release_scale_target_if_unused(view)
        assert view._scale_fbo == 9
        assert view._scale_tex == 8
        view._assembly_materials = [object()] * BELOW
        KenformaGLViewport._release_scale_target_if_unused(view)
        assert view._scale_fbo is None
        assert view._scale_tex is None
        assert view._scale_size == (0, 0)
        assert 9 in fake.deleted_fbos
        assert 8 in fake.deleted_texs

    @pytest.mark.parametrize('how', ('load_part', 'load_assembly', 'clear'))
    def test_scale_target_held_when_load_or_clear_has_no_context(
            self, monkeypatch, how):
        fake = _install_fake_scale_gl(
            monkeypatch, _FakeScaleGL(widget_fbo=7))
        own = object()
        _FakeQOpenGLContext.current = None
        monkeypatch.setattr(
            viewport_mod, 'QOpenGLContext', _FakeQOpenGLContext)
        view = _scale_view_with_target()
        view.context = lambda: own
        _drop_below_gate(view, how)
        assert fake.deleted_fbos == []
        assert fake.deleted_texs == []
        assert view._scale_fbo == 9
        assert view._scale_tex == 8
        assert view._scale_size == (500, 400)
        _FakeQOpenGLContext.current = own
        view.framebuffer_size = lambda: (200, 100)
        view._paint_frame_body = lambda *a, **k: None
        KenformaGLViewport._paint_frame(view)
        assert 9 in fake.deleted_fbos
        assert 8 in fake.deleted_texs
        assert view._scale_fbo is None
        assert view._scale_tex is None
        assert view._scale_size == (0, 0)

    def test_scale_target_deleted_when_own_context_is_current(
            self, monkeypatch):
        fake = _install_fake_scale_gl(
            monkeypatch, _FakeScaleGL(widget_fbo=7))
        own = object()
        _FakeQOpenGLContext.current = own
        monkeypatch.setattr(
            viewport_mod, 'QOpenGLContext', _FakeQOpenGLContext)
        view = _scale_view_with_target()
        view.context = lambda: own
        view._assembly_materials = [object()] * BELOW
        KenformaGLViewport._release_scale_target_if_unused(view)
        assert 9 in fake.deleted_fbos
        assert 8 in fake.deleted_texs
        assert view._scale_fbo is None
        assert view._scale_tex is None


def _status_stub(n):
    """``__new__`` viewport with a scene of ``n`` instances. No QWidget."""
    view = KenformaGLViewport.__new__(KenformaGLViewport)
    view._assembly_materials = [object()] * int(n)
    view._assembly_instances = view._assembly_materials
    view._part_ref = None
    return view


class TestLargeSceneStatusRefresh:
    def test_new_stub_interaction_path_tolerates_missing_qwidget_init(self):
        """Hardware 23404608: parent() on a ``__new__`` stub raised.

        The interaction path must use app_settings / defaults and
        not require QWidget ``__init__``.
        """
        view = _status_stub(BELOW)
        KenformaGLViewport._interaction_settings_store(view)
        ctrl = KenformaGLViewport._interaction_scale_controller(view)
        assert ctrl.scale == 1.0
        assert KenformaGLViewport._refresh_large_scene_status(view) == ''

    def test_new_stub_below_1m_calls_no_setter(self):
        view = _status_stub(BELOW)
        tips = []
        statuses = []
        set_tip = tips.append
        set_status = statuses.append
        view.setToolTip = set_tip
        view.setStatusTip = set_status
        assert view.setToolTip is set_tip
        assert view.setStatusTip is set_status
        text = KenformaGLViewport._refresh_large_scene_status(view)
        assert text == ''
        assert tips == []
        assert statuses == []

    def test_crossing_1m_sets_once_same_n_is_cached(self):
        # Removing the cache check (``if text == last: return``) must
        # fail this test: the second AT refresh would call the setter
        # again.
        view = _view(AT)
        tips = []
        statuses = []
        view.setToolTip = tips.append
        view.setStatusTip = statuses.append
        text = KenformaGLViewport._refresh_large_scene_status(view)
        assert text == LARGE_SCENE_EFFECTS_STATUS
        assert tips == [LARGE_SCENE_EFFECTS_STATUS]
        assert statuses == [LARGE_SCENE_EFFECTS_STATUS]
        KenformaGLViewport._refresh_large_scene_status(view)
        assert tips == [LARGE_SCENE_EFFECTS_STATUS]
        assert statuses == [LARGE_SCENE_EFFECTS_STATUS]
        view._assembly_materials = [object()] * BELOW
        view._assembly_instances = view._assembly_materials
        text = KenformaGLViewport._refresh_large_scene_status(view)
        assert text == ''
        assert tips == [LARGE_SCENE_EFFECTS_STATUS, '']
        assert statuses == [LARGE_SCENE_EFFECTS_STATUS, '']

    def test_status_chain_on_plain_object_without_bound_count(self):
        """Duck-typed host: only the three count fields. No viewport
        methods. The chain must look ``scene_instance_count`` up on
        ``KenformaGLViewport``.
        """
        class Host:
            pass

        def _plain(n):
            host = Host()
            host._assembly_materials = [object()] * int(n)
            host._assembly_instances = host._assembly_materials
            host._part_ref = None
            assert host.__dict__.keys() == {
                '_assembly_materials',
                '_assembly_instances',
                '_part_ref',
            }
            return host

        below = _plain(BELOW)
        assert KenformaGLViewport._refresh_large_scene_status(below) == ''
        at = _plain(AT)
        assert (KenformaGLViewport._refresh_large_scene_status(at)
                == LARGE_SCENE_EFFECTS_STATUS)
