"""
tests/test_render_examples.py
=============================
CLI and example discovery for ``scripts/render_examples.py``.

Rendering needs a real GL context (the grabFramebuffer path). These
tests stay on the plain CPU tier: they parse flags, resolve names under
``examples/``, and refuse to open a widget. A live paint is skipped
unless PyOpenGL and a non-offscreen Qt platform are present, and even
then it is not run here — the dispatch job on kf-runner-gpu2 is the
picture check.
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / 'scripts' / 'render_examples.py'


def _load():
    spec = importlib.util.spec_from_file_location('render_examples', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope='module')
def script():
    return _load()


def _gl_available() -> bool:
    plat = (os.environ.get('QT_QPA_PLATFORM') or '').strip().lower()
    if plat in ('offscreen', 'minimal', 'vnc', 'linuxfb'):
        return False
    try:
        from kenforma.ui.gl import _GL_AVAILABLE
    except ImportError:
        return False
    return bool(_GL_AVAILABLE)


# ── discovery / CLI, always CPU-safe ─────────────────────────────────────────

def test_the_script_is_there():
    assert SCRIPT.is_file()


def test_default_examples_are_shipped(script):
    assert script.DEFAULT_EXAMPLES == (
        'bracket', 'b165_flange', 'lifting_eye', 'turbopump_impeller')
    assert isinstance(script.DEFAULT_EXAMPLES, tuple)
    assert isinstance(script.DEFAULT_SECTIONS, tuple)
    assert isinstance(script.DEFAULT_DRAWINGS, tuple)
    for name in script.DEFAULT_EXAMPLES + script.DEFAULT_SECTIONS:
        path = script.example_path(name)
        assert path is not None, name
        assert path.is_file(), path
    for name in script.DEFAULT_DRAWINGS:
        assert (REPO / 'drawings' / f'{name}.kendraw').is_file(), name
    assert 'sae_manifold' in script.DEFAULT_SECTIONS
    assert 'bracket_gdt' in script.DEFAULT_DRAWINGS


def test_discover_examples_includes_defaults_and_directories(script):
    found = script.discover_examples()
    assert 'bracket' in found
    assert 'lifting_eye' in found
    assert 'micro_turbojet' in found
    assert found['micro_turbojet'] == (
        REPO / 'examples' / 'micro_turbojet' / 'micro_turbojet.kenforma')
    assert found['bracket'] == REPO / 'examples' / 'bracket.kenforma'


def test_parse_resolution(script):
    assert script.parse_resolution('1920x1080') == (1920, 1080)
    assert script.parse_resolution('1920×1080') == (1920, 1080)
    with pytest.raises(ValueError):
        script.parse_resolution('1080')
    with pytest.raises(ValueError):
        script.parse_resolution('0x1080')


def test_parse_names_drops_blanks_and_duplicates(script):
    assert script.parse_names('bracket, lifting_eye, bracket') == [
        'bracket', 'lifting_eye']
    assert script.parse_names('') == []
    assert script.parse_names('  ') == []


def test_unknown_example_names_the_miss(script):
    with pytest.raises(SystemExit) as raised:
        script.resolve_examples('no_such_part')
    message = str(raised.value)
    assert 'no_such_part' in message
    assert 'bracket' in message


def test_list_prints_discovered_names(script, capsys):
    assert script.main(['--list']) == 0
    names = capsys.readouterr().out.splitlines()
    assert 'bracket' in names
    assert 'lifting_eye' in names
    assert 'micro_turbojet' in names
    assert names == sorted(names)


def test_dry_run_plans_heroes_section_and_sheet(script, tmp_path, capsys):
    rc = script.main([
        '--dry-run', '--out', str(tmp_path),
        '--resolution', '1920x1080',
    ])
    assert rc == 0
    lines = capsys.readouterr().out.splitlines()
    stems = [Path(line).name for line in lines]
    assert stems[:4] == [
        'bracket.png',
        'b165_flange.png',
        'lifting_eye.png',
        'turbopump_impeller.png',
    ]
    assert 'sae_manifold_section.png' in stems
    assert 'bracket_sheet.png' in stems
    assert 'bracket_gdt_sheet.png' in stems
    assert 'lifting_eye_fem.png' not in stems
    assert not any(tmp_path.glob('*.png'))


def test_hero_list_is_independent_of_section_and_drawings(script, tmp_path, capsys):
    """A new showcase part is one tuple append; section/drawings stay put."""
    rc = script.main([
        '--dry-run', '--out', str(tmp_path), '--examples', 'bracket',
    ])
    assert rc == 0
    stems = [Path(line).name for line in capsys.readouterr().out.splitlines()]
    assert stems[0] == 'bracket.png'
    assert 'b165_flange.png' not in stems
    assert 'sae_manifold_section.png' in stems
    assert 'bracket_sheet.png' in stems
    assert 'bracket_gdt_sheet.png' in stems


def test_cli_rejects_a_bad_resolution(script, capsys):
    assert script.main(['--dry-run', '--resolution', 'wide']) == 2
    assert 'WxH' in capsys.readouterr().err


def test_help_mentions_grabframebuffer(script):
    text = SCRIPT.read_text(encoding='utf-8')
    assert 'grabFramebuffer' in text
    assert 'matplotlib' in text
    parser = script.build_parser()
    help_text = parser.format_help()
    assert '--examples' in help_text
    assert '--resolution' in help_text


@pytest.mark.skipif(not _gl_available(), reason='no OpenGL display')
def test_gl_probe_is_present_when_the_stack_is(script):
    """The script is a GL renderer; skip the probe on offscreen CI."""
    from kenforma.ui.gl import _GL_AVAILABLE
    assert _GL_AVAILABLE is True
    assert callable(script.render_hero)


def test_import_does_not_need_qt(script):
    assert not hasattr(script, 'QApplication')
    assert script.DEFAULT_RESOLUTION == '1920x1080'
    assert script.DEFAULT_SECTIONS == ('sae_manifold',)
    assert script.DEFAULT_DRAWINGS == ('bracket', 'bracket_gdt')
    assert script.DEFAULT_FEM_PLOTS == ()


def test_paint_call_resolves_to_the_studio_patch(script):
    """viewport.py looks up the class method; an instance attr never runs."""
    class Viewport:
        def _set_theme_uniforms(self, ul):
            return 'stock'

    view = Viewport()
    view._set_theme_uniforms = lambda ul: 'instance'
    assert Viewport._set_theme_uniforms(view, None) == 'stock'

    original = script.install_studio_theme(Viewport)
    try:
        assert Viewport._set_theme_uniforms is script._studio_theme_uniforms
        assert Viewport._set_theme_uniforms is not view._set_theme_uniforms
    finally:
        Viewport._set_theme_uniforms = original
    assert Viewport._set_theme_uniforms is not script._studio_theme_uniforms
    assert Viewport._set_theme_uniforms(view, None) == 'stock'


def test_render_hero_patches_the_class_under_try_finally(script):
    text = SCRIPT.read_text(encoding='utf-8')
    assert 'install_studio_theme(KenformaGLViewport)' in text
    assert 'view._set_theme_uniforms =' not in text
    assert 'KenformaGLViewport._set_theme_uniforms = original_theme' in text
    hero = text.split('def render_hero', 1)[1].split('def render_drawing_sheet', 1)[0]
    assert 'try:' in hero and 'finally:' in hero


def test_grab_size_is_widget_times_dpr(script):
    class Image:
        def __init__(self, width, height):
            self._width, self._height = width, height

        def width(self):
            return self._width

        def height(self):
            return self._height

    class View:
        def __init__(self, dpr):
            self._dpr = dpr

        def devicePixelRatioF(self):
            return self._dpr

    script._assert_grab_size(Image(3840, 2160), View(1.0), 3840, 2160)
    script._assert_grab_size(Image(3840, 2160), View(2.0), 1920, 1080)
    with pytest.raises(SystemExit, match='clamped'):
        script._assert_grab_size(Image(1920, 1080), View(1.0), 3840, 2160)


def test_widget_size_is_capped_by_max_viewport_dims(script):
    assert script._capped_widget_size(
        3840, 2160, (16384, 16384), 1.0) == (3840, 2160)
    assert script._capped_widget_size(
        3840, 2160, (2048, 2048), 1.0) == (2048, 2048)
    assert script._capped_widget_size(
        3840, 2160, (4096, 4096), 2.0) == (2048, 2048)


@pytest.mark.skipif(not _gl_available(), reason='no OpenGL display')
def test_studio_floor_below_the_horizon_has_no_grid_lines(script):
    """Ground below the horizon is a cyc, not graph paper."""
    import numpy as np
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, degree, mm

    part = Part(
        name='empty',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )
    cls, original = script.install_default_studio_theme()
    try:
        try:
            app, view = script._open_view(part, 320, 180)
        except SystemExit as exc:
            pytest.skip(str(exc))
        try:
            rgb = script._grab_rgb(view, app)
        finally:
            view.close()
            app.processEvents()
    finally:
        cls._set_theme_uniforms = original
    height, width, _ = rgb.shape
    band = rgb[int(height * 0.78):int(height * 0.96),
               int(width * 0.20):int(width * 0.80), :]
    lum = band.astype(np.float32).mean(axis=2)
    contrast = float(np.abs(np.diff(lum, axis=1)).max())
    assert contrast < 8.0, contrast
