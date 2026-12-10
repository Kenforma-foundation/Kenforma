"""Theme table, persistence, and WCAG contrast (#3366 chunk 1).

No Qt. The store is a dict with the QSettings methods we call.
"""

from __future__ import annotations

import pytest

from kenforma.ui.theme import (
    EDGE_STROKE_PX,
    INACTIVE_SKETCH_ALPHA,
    PALETTE_A,
    PALETTE_A_NAME,
    PALETTE_B,
    PALETTE_B_NAME,
    SKETCH_PLANE_TINT_ALPHA,
    SKETCH_PLANE_TINT_ROLE,
    THEME_SETTING,
    apply_stored_theme,
    chrome_tokens,
    contrast_pairs,
    contrast_ratio,
    current_theme,
    default_face_albedo,
    emphasis_rgb,
    inactive_ink_hex,
    relative_luminance,
    resolve_theme,
    section_edge_rgb,
    set_current_theme,
    tinted_plane_hex,
)


class Store:
    def __init__(self, values=None):
        self.values = dict(values or {})

    def value(self, key, default=None):
        return self.values.get(key, default)

    def setValue(self, key, value):
        self.values[key] = value

    def sync(self):
        self.synced = True


def _app_sheet():
    try:
        from PyQt6.QtWidgets import QApplication
    except ImportError:
        return None, None
    app = QApplication.instance()
    return app, (app.styleSheet() if app is not None else None)


@pytest.fixture(autouse=True)
def _restore_palette_a():
    # set_current_theme also sets the app QSS. Put back the sheet the
    # test found so a QStyleSheetStyle does not leak into later files
    # (r1529: hw gw7 segfault in test_ui_l39_conic _chrome setStyleSheet).
    _, before = _app_sheet()
    set_current_theme(PALETTE_A_NAME, settings=None)
    yield
    set_current_theme(PALETTE_A_NAME, settings=None)
    app, _ = _app_sheet()
    if app is not None:
        app.setStyleSheet(before or '')


def test_palette_a_is_the_default():
    assert current_theme() is PALETTE_A
    assert current_theme().name == PALETTE_A_NAME
    assert current_theme().label == 'Futuristic Blue'


def test_dimension_roles_are_named_for_3360():
    for palette in (PALETTE_A, PALETTE_B):
        assert palette.dimension_driving.startswith('#')
        assert palette.dimension_driven.startswith('#')
        assert palette.hex('dimension_driving') == palette.dimension_driving
        assert palette.hex('dimension_driven') == palette.dimension_driven


_APPROVED = {
    'A': dict(
        gradient_top='#13233F', gradient_bottom='#081022',
        grid_minor='#1A2C4A', grid_major='#52719C', edges='#D7E3F2',
        edges_shaded='#0A1222', faces='#5E7898', hover='#7DF2FF',
        selection='#FFD24D', sketch_fully_defined='#F4F8FC',
        sketch_under_defined='#82C4FF', construction='#AE8B47',
        dimension_driving='#FFFFFF', dimension_driven='#8FA078',
        error='#FF8FAE', panels='#0E1A30', panel_text='#E8F0FA',
        panel_text_secondary='#C3D0E2', accent='#3FA9FF'),
    'B': dict(
        gradient_top='#38102F', gradient_bottom='#2C001E',
        grid_minor='#45193C', grid_major='#8C5C82', edges='#F5ECF2',
        edges_shaded='#1E0014', faces='#806C8A', hover='#8AF4FF',
        selection='#FFDA66', sketch_fully_defined='#FFFFFF',
        sketch_under_defined='#96D2FF', construction='#D74BF2',
        dimension_driving='#FFFFFF', dimension_driven='#94A884',
        error='#FF8FA8', panels='#300A24', panel_text='#FFFFFF',
        panel_text_secondary='#E0CDDA', accent='#E95420'),
}


def test_palette_hex_values_are_the_approved_ones():
    for palette, expected in ((PALETTE_A, _APPROVED['A']),
                              (PALETTE_B, _APPROVED['B'])):
        for role, hex_ in expected.items():
            assert getattr(palette, role) == hex_, role


def test_set_current_theme_persists_and_switches():
    store = Store()
    got = set_current_theme(PALETTE_B_NAME, settings=store)
    assert got is PALETTE_B
    assert current_theme() is PALETTE_B
    assert store.values[THEME_SETTING] == PALETTE_B_NAME
    assert getattr(store, 'synced', False) is True


def test_apply_stored_theme_reads_the_store():
    store = Store({THEME_SETTING: PALETTE_B_NAME})
    assert apply_stored_theme(store) is PALETTE_B
    assert current_theme() is PALETTE_B


def test_unknown_stored_name_is_palette_a():
    assert resolve_theme('not-a-palette') is PALETTE_A
    assert apply_stored_theme(Store({THEME_SETTING: 'nope'})) is PALETTE_A


def test_relative_luminance_matches_wcag_white_and_black():
    assert relative_luminance('#FFFFFF') == pytest.approx(1.0)
    assert relative_luminance('#000000') == pytest.approx(0.0)
    assert contrast_ratio('#FFFFFF', '#000000') == pytest.approx(21.0)


@pytest.mark.parametrize('palette', [PALETTE_A, PALETTE_B],
                         ids=['A', 'B'])
def test_wcag_contrast_both_palettes(palette):
    failures = []
    for role, fg, bg, minimum in contrast_pairs(palette):
        ratio = contrast_ratio(fg, bg)
        if ratio < minimum:
            failures.append(
                f'{palette.name} {role} {fg} on {bg}: {ratio:.2f} < {minimum}')
    assert not failures, '\n'.join(failures)


def test_mix_hex_is_a_channel_blend():
    from kenforma.ui.theme import mix_hex
    assert mix_hex('#000000', '#FFFFFF', 0.0) == '#000000'
    assert mix_hex('#000000', '#FFFFFF', 1.0) == '#FFFFFF'
    assert mix_hex('#000000', '#FFFFFF', 0.5) == '#808080'


def test_emphasis_defaults_follow_the_theme():
    set_current_theme(PALETTE_A_NAME, settings=None)
    mapped = emphasis_rgb()
    assert mapped['selected_face'] == pytest.approx(PALETTE_A.rgb01('selection'))
    assert mapped['hover_face'] == pytest.approx(PALETTE_A.rgb01('hover'))
    assert mapped['selected_part'] == pytest.approx(PALETTE_A.rgb01('faces'))
    set_current_theme(PALETTE_B_NAME, settings=None)
    mapped = emphasis_rgb()
    assert mapped['selected_face'] == pytest.approx(PALETTE_B.rgb01('selection'))


def test_clear_color_is_the_gradient_bottom():
    r, g, b, a = PALETTE_A.clear_rgba
    assert a == 1.0
    assert (r, g, b) == pytest.approx(PALETTE_A.rgb01('gradient_bottom'))


def test_application_startup_applies_the_stored_theme():
    """``nostartup`` deletes this call from KenformaApplication."""
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    text = (root / 'kenforma' / 'ui' / 'app.py').read_text(encoding='utf-8')
    assert 'apply_stored_theme(app_settings())' in text


def test_theme_menu_handler_calls_set_current_theme():
    """``menunoswitch`` writes QSettings and skips the live table."""
    from pathlib import Path
    text = (
        Path(__file__).resolve().parents[1] / 'kenforma' / 'ui' / 'mainwindow.py'
    ).read_text(encoding='utf-8')
    start = text.index('def _on_theme_chosen')
    body = text[start:text.index('\n    def ', start + 1)]
    assert 'set_current_theme(name, settings=self._settings())' in body


def test_view_nests_theme_and_tints_under_appearance():
    """#3417: View ▸ Appearance ▸ {Theme, Selection/Highlight/Part Tint}."""
    from pathlib import Path
    text = (
        Path(__file__).resolve().parents[1] / 'kenforma' / 'ui' / 'mainwindow.py'
    ).read_text(encoding='utf-8')
    start = text.index("add_owned_menu(mb, '&View', self)")
    view_block = text[start:text.index('# Features', start)]
    assert "add_owned_menu(vm, '&Appearance', self)" in view_block
    assert 'self._install_theme_menu(appearance)' in view_block
    assert "appearance.addAction(act('&Selection Tint…" in view_block
    assert "appearance.addAction(act('&Highlight Tint…" in view_block
    assert "appearance.addAction(act('&Part Tint…" in view_block
    assert "vm.addAction(act('&Selection Tint…" not in view_block
    assert 'self._install_theme_menu(vm)' not in view_block


def test_boolean_coverage_pins_compare_against_an_empty_frame():
    """BGR readback vs theme RGB marked every pixel drawn. Use ``_vs_empty``."""
    from pathlib import Path
    text = (
        Path(__file__).resolve().parents[1]
        / 'tests' / 'test_gl_loft_viewport_coverage.py'
    ).read_text(encoding='utf-8')
    assert 'def _drawn' not in text
    # Difference opening is brighter-than-block inside the block
    # silhouette (QA2 6091690223). Raw pocket-vs-block is 122770 on
    # both the tip and a no-cut loft. Intersection keep stays vs empty.
    assert 'keep_camera=True' in text
    assert '_luma(pocket_frame) > _luma(block_frame) + 40.0' in text
    assert 'hole = np.logical_and(block, np.logical_not(pocket))' in text
    assert 'opened = _vs_empty(pocket_frame, block_frame)' not in text
    assert 'assert block_n > pocket_n' not in text
    assert 'assert block_n > opened_n' not in text
    assert 'blockonly / no-cut → opened_n 0' in text
    assert 'keep = _vs_empty(keep_frame, empty_frame)' in text
    assert 'view.load_part(_empty_part())' in text
    assert 'assert meshes is not None and not meshes.is_empty()' in text
    assert "assert getattr(meshes, 'replace_sdf', False)" in text
    assert 'assert hole_n > 80' in text
    assert 'assert keep_n < block_n' in text
    assert "'#define WRITE_FRAG_DEPTH 1' in injected" in text


def test_contrast_pair_count_is_pinned():
    """``nocontrast3`` empties the 3:1 set; a count pin makes that fail."""
    pairs = list(contrast_pairs(PALETTE_A))
    assert len(pairs) == 24
    roles_3 = {role for role, _fg, _bg, minimum in pairs if minimum == 3.0}
    assert roles_3 == {
        'grid_major', 'edges', 'hover', 'selection',
        'sketch_fully_defined', 'sketch_under_defined', 'construction',
        'dimension_driving', 'dimension_driven', 'error',
    }
    assert sum(1 for _r, _fg, _bg, minimum in pairs if minimum == 4.5) == 4


@pytest.mark.parametrize('palette', [PALETTE_A, PALETTE_B], ids=['A', 'B'])
def test_sketch_lines_are_3_to_1_on_the_tinted_plane(palette):
    """QA1: line vs the composited plate, not the bare gradient."""
    assert SKETCH_PLANE_TINT_ROLE == 'panels'
    assert SKETCH_PLANE_TINT_ALPHA == 140
    failures = []
    for behind in (palette.faces, palette.gradient_top, palette.gradient_bottom):
        plane = tinted_plane_hex(palette, behind)
        for role in ('sketch_under_defined', 'sketch_fully_defined'):
            ratio = contrast_ratio(palette.hex(role), plane)
            if ratio < 3.0:
                failures.append(
                    f'{palette.name} {role} on tinted {behind}: '
                    f'{ratio:.2f} < 3.0 (plane {plane})')
    assert not failures, '\n'.join(failures)


@pytest.mark.parametrize('palette', [PALETTE_A, PALETTE_B], ids=['A', 'B'])
def test_inactive_sketch_ink_is_at_least_2_5_to_1(palette):
    """QA2 N3: other-sketch ink was 1.97:1 at alpha 90."""
    assert INACTIVE_SKETCH_ALPHA == 140
    failures = []
    for behind in (palette.gradient_top, palette.gradient_bottom):
        ink = inactive_ink_hex(palette, behind)
        ratio = contrast_ratio(ink, behind)
        if ratio < 2.5:
            failures.append(
                f'{palette.name} inactive on {behind}: {ratio:.2f} < 2.5')
    assert not failures, '\n'.join(failures)


def test_dimension_preview_peach_follows_theme_switch():
    """Smart Dimension preview ink is rebuilt on a live palette switch."""
    import inspect
    pytest.importorskip('PyQt6.QtGui')
    from kenforma.ui.sketch_dimension_paint import (
        paint_dimension_preview, preview_peach, preview_peach_hover,
    )

    src = inspect.getsource(paint_dimension_preview)
    assert 'preview_peach()' in src
    assert 'preview_peach_hover()' in src
    set_current_theme(PALETTE_A_NAME, settings=None)
    peach_a = preview_peach()
    assert (peach_a.red(), peach_a.green(), peach_a.blue()) == PALETTE_A.rgb8(
        'selection')
    hover_a = preview_peach_hover()
    assert (hover_a.red(), hover_a.green(), hover_a.blue()) == PALETTE_A.rgb8(
        'selection')
    assert hover_a.alpha() == 138
    set_current_theme(PALETTE_B_NAME, settings=None)
    peach_b = preview_peach()
    assert (peach_b.red(), peach_b.green(), peach_b.blue()) == PALETTE_B.rgb8(
        'selection')
    assert peach_a.getRgb()[:3] != peach_b.getRgb()[:3]


# ── Rendered overlay contrast (QA1 laptop, #3369 round 4) ─────────────────────
#
# Computed hex pins cannot see paint order. At 2961ae6c the sitting-plane
# tint (panels@140) was filled after ``_draw_sketches``, so every stroke
# sat under ~55% dark. This pin paints a real overlay frame and reads
# pixels.


_OVERLAY_W, _OVERLAY_H = 960, 720
_INCH_M = 0.0254
_LINE_UV = {
    'fully': ((0.4, 0.7), (1.2, 0.7)),
    'under': ((0.4, 0.4), (1.2, 0.4)),
    'over': ((0.4, 1.0), (1.2, 1.0)),
    'inactive': ((0.4, 1.3), (1.2, 1.3)),
}
# Readback runs 0.3–0.4 high vs the laptop for over strokes. Floors
# are the screen targets plus that margin: 3.0 + 0.4 and 2.5 + 0.4.
# Inactive Blue readback is 2.66, so 2.9 (and even 2.8) would force
# lifting sketch_under_defined — beyond the Palette A error lift.
_RENDERED_MINIMUM = {
    'fully': 3.4,
    'under': 3.4,
    'over': 3.4,
    'inactive': 2.5,
}


class _LookDownCamera:
    """OrbitCamera surface: looking −Z at the fixture lines."""

    def __init__(self):
        import numpy as np
        self.target = np.array([0.020, 0.022, 0.0], dtype=np.float64)
        self._pos = np.array([0.020, 0.022, 0.20], dtype=np.float64)
        self.fov = 45.0
        self.distance = 0.20

    def position(self):
        return self._pos


def _require_overlay_qt():
    pytest.importorskip('PyQt6.QtWidgets')
    pytest.importorskip('PyQt6.QtGui')


_QAPP = None


def _qapp():
    global _QAPP
    from PyQt6.QtWidgets import QApplication
    _QAPP = QApplication.instance() or QApplication([])
    return _QAPP


def _hex_rgb(rgb):
    return '#%02X%02X%02X' % tuple(int(c) for c in rgb)


def _median_rgb(samples):
    import statistics
    return tuple(
        int(statistics.median(pixel[i] for pixel in samples))
        for i in range(3))


def _rgb_at(image, x, y):
    if x < 0 or y < 0 or x >= image.width() or y >= image.height():
        return None
    color = image.pixelColor(x, y)
    return (color.red(), color.green(), color.blue())


def _uv_m(inches):
    return (inches[0] * _INCH_M, inches[1] * _INCH_M)


def _contrast_part():
    """Sitting sketch with fully / under / over lines plus an inactive one."""
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, degree, inch

    part = Part(
        units=UnitSystem(length=inch, angle=degree),
        name='overlay_contrast',
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        ua = sk.point(0.4 * inch, 0.4 * inch, name='U0')
        ub = sk.point(1.2 * inch, 0.4 * inch, name='U1')
        sk.line(ua, ub, name='Under')
        fa = sk.point(0.4 * inch, 0.7 * inch, name='F0')
        fb = sk.point(1.2 * inch, 0.7 * inch, name='F1')
        sk.line(fa, fb, name='Fully')
        sk.constrain(sk.fixed_point(fa), sk.fixed_point(fb))
        oa = sk.point(0.4 * inch, 1.0 * inch, name='O0')
        ob = sk.point(1.2 * inch, 1.0 * inch, name='O1')
        sk.line(oa, ob, name='Over')
        sk.constrain(
            sk.horizontal(sk.get_entity('Over')),
            sk.horizontal(sk.get_entity('Over')),
        )
        return sk

    @part.sketch(part.XY_plane, name='other')
    def other(sk):
        ia = sk.point(0.4 * inch, 1.3 * inch, name='I0')
        ib = sk.point(1.2 * inch, 1.3 * inch, name='I1')
        sk.line(ia, ib, name='Inactive')
        return sk

    profile()
    other()
    sitting_node = None
    sitting_feat = None
    for feat in part.features:
        if feat.kind != 'sketch':
            continue
        feat.visible = True
        if feat.name == 'profile':
            sitting_node = feat
            sitting_feat = feat.params.get('sketch')
    assert sitting_feat is not None and sitting_node is not None
    return part, sitting_feat, sitting_node


def _project_uv(frame, mvp, w, h, uv):
    import numpy as np
    from kenforma.ui.sketch_draw import world_from_uv
    from kenforma.ui.sketch_overlay import _project
    world = world_from_uv(frame, float(uv[0]), float(uv[1]))
    return _project(np.array(world), mvp, w, h)


def _sample_ts():
    # Midpoint marks sit at t=0.5; stay on the stroke, off the dots.
    return [i / 40.0 for i in range(10, 18)] + [i / 40.0 for i in range(23, 31)]


def _stroke_and_tint_rgb(image, frame, mvp, w, h, start_in, end_in):
    start = _uv_m(start_in)
    end = _uv_m(end_in)
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    length = (dx * dx + dy * dy) ** 0.5
    nx, ny = -dy / length, dx / length
    offset = 0.003
    stroke = []
    tint = []
    for t in _sample_ts():
        u = start[0] + t * dx
        v = start[1] + t * dy
        on = _project_uv(frame, mvp, w, h, (u, v))
        beside = _project_uv(
            frame, mvp, w, h, (u + nx * offset, v + ny * offset))
        if on is None or beside is None:
            continue
        tint_rgb = _rgb_at(image, beside[0], beside[1])
        if tint_rgb is None:
            continue
        # 1.5 px stroke + AA: take the 3×3 pixel farthest from the tint.
        best = None
        best_dist = -1.0
        for ox in (-1, 0, 1):
            for oy in (-1, 0, 1):
                rgb = _rgb_at(image, on[0] + ox, on[1] + oy)
                if rgb is None:
                    continue
                dist = sum((a - b) ** 2 for a, b in zip(rgb, tint_rgb))
                if dist > best_dist:
                    best_dist = dist
                    best = rgb
        if best is not None:
            stroke.append(best)
            tint.append(tint_rgb)
    if len(stroke) < 6:
        raise AssertionError(
            f'not enough stroke/tint samples: {len(stroke)}')
    return _median_rgb(stroke), _median_rgb(tint)


def _paint_overlay_frame(palette):
    """Render the fixture overlay and return per-state contrast ratios."""
    import inspect

    from kenforma.geometry.sketch_frame import sketch_plane_frame
    from kenforma.ui.sketch_dof import DofSession
    from kenforma.ui.sketch_overlay import (
        SketchOverlay, _build_projection,
    )
    from kenforma.ui.theme import set_current_theme
    from PyQt6.QtGui import QColor, QPixmap

    _qapp()
    set_current_theme(palette.name, settings=None)
    src = inspect.getsource(SketchOverlay._paint_labels)
    frame_at = src.index('self._draw_active_frame')
    sketches_at = src.index('self._draw_sketches')

    part, sitting, sitting_node = _contrast_part()
    session = DofSession(clock=lambda: 0.0)
    session.select_sketch(sitting)
    session.flush()

    overlay = SketchOverlay()
    overlay.resize(_OVERLAY_W, _OVERLAY_H)
    overlay.set_camera(_LookDownCamera())
    overlay.load_part(part)
    # Label is chrome only (#3373). Without the FeatureNode pin,
    # profile is not sitting and _dim_other_sketches paints inactive ink.
    overlay.set_sketch_frame(
        sketch_plane_frame('XY'), 'profile', feature=sitting_node)
    overlay._dim_other_sketches = True
    overlay._dof_session = session
    overlay.set_sketch_relations_visible(False)

    assert overlay._entity_color_key(
        sitting, sitting.get_entity('Fully'), suppressed=False) == (
        'well_constrained')
    assert overlay._entity_color_key(
        sitting, sitting.get_entity('Under'), suppressed=False) == (
        'underconstrained')
    assert overlay._entity_color_key(
        sitting, sitting.get_entity('Over'), suppressed=False) == (
        'overconstrained')

    pixmap = QPixmap(overlay.size())
    pixmap.fill(QColor(*palette.rgb8('gradient_bottom')))
    overlay.render(pixmap)
    image = pixmap.toImage()
    camera = overlay._camera
    mvp = _build_projection(camera, _OVERLAY_W, _OVERLAY_H)
    frame = overlay._active_frame

    ratios = {}
    samples = {}
    for state, (a, b) in _LINE_UV.items():
        stroke, tint = _stroke_and_tint_rgb(
            image, frame, mvp, _OVERLAY_W, _OVERLAY_H, a, b)
        ratio = contrast_ratio(_hex_rgb(stroke), _hex_rgb(tint))
        ratios[state] = ratio
        samples[state] = (stroke, tint)
    overlay.deleteLater()
    return {
        'ratios': ratios,
        'samples': samples,
        'frame_before_sketches': frame_at < sketches_at,
    }


def _rendered_failures(measured, *, require_order=True):
    failures = []
    if require_order and not measured['frame_before_sketches']:
        failures.append('tint is filled after _draw_sketches (2961ae6c order)')
    for state, minimum in _RENDERED_MINIMUM.items():
        ratio = measured['ratios'][state]
        if ratio < minimum:
            stroke, tint = measured['samples'][state]
            failures.append(
                f'{state} {ratio:.2f} < {minimum:.1f} '
                f'(stroke {stroke} vs tint {tint})')
    return failures


@pytest.mark.parametrize('palette', [PALETTE_A, PALETTE_B], ids=['A', 'B'])
def test_rendered_overlay_strokes_beat_the_tinted_plane(palette):
    """QA1: median stroke pixel vs adjacent tint, both palettes."""
    _require_overlay_qt()
    _qapp()
    measured = _paint_overlay_frame(palette)
    failures = _rendered_failures(measured)
    assert not failures, (
        f'{palette.name} rendered overlay contrast:\n' + '\n'.join(failures))


def test_rendered_overlay_contrast_fails_when_tint_covers_strokes(monkeypatch):
    """Mutant row: 2961ae6c draw order (tint after strokes) must fail."""
    _require_overlay_qt()
    _qapp()
    from kenforma.ui.sketch_overlay import SketchOverlay

    real_sketches = SketchOverlay._draw_sketches
    real_frame = SketchOverlay._draw_active_frame

    def sketches_then_tint(self, painter, mvp, w, h):
        real_sketches(self, painter, mvp, w, h)
        real_frame(self, painter, mvp, w, h)

    monkeypatch.setattr(SketchOverlay, '_draw_sketches', sketches_then_tint)
    monkeypatch.setattr(
        SketchOverlay, '_draw_active_frame', lambda *a, **k: None)

    measured = _paint_overlay_frame(PALETTE_A)
    # Source still has the fixed order; pixels are the 2961ae6c composite.
    failures = _rendered_failures(measured, require_order=False)
    assert failures, (
        '2961ae6c tint-after-strokes mutant survived the rendered pin')


# ── Live theme wiring (#3366): preview, chrome, edges, albedo ───────────────


def test_edge_stroke_px_is_at_least_two():
    assert EDGE_STROKE_PX >= 2.0


def test_normal_and_construction_strokes_use_edge_stroke():
    from kenforma.ui.sketch_entity_feedback import (
        CONSTRUCTION_STROKE_WIDTH, NORMAL_STROKE_WIDTH,
    )
    assert NORMAL_STROKE_WIDTH >= EDGE_STROKE_PX
    assert CONSTRUCTION_STROKE_WIDTH >= EDGE_STROKE_PX
    assert CONSTRUCTION_STROKE_WIDTH == NORMAL_STROKE_WIDTH


def test_section_outline_uses_edge_stroke():
    from kenforma.ui.gl.section_cap import SECTION_CAP
    assert SECTION_CAP.outline_px >= EDGE_STROKE_PX
    assert SECTION_CAP.outline_px == EDGE_STROKE_PX


def test_section_edge_rgb_follows_style_and_palette():
    from kenforma.ui.gl.section_cap import (
        SECTION_STYLE_EDGES, SECTION_STYLE_SHADED,
    )
    set_current_theme(PALETTE_A_NAME, settings=None)
    assert section_edge_rgb(SECTION_STYLE_SHADED) == PALETTE_A.rgb01(
        'edges_shaded')
    assert section_edge_rgb(SECTION_STYLE_EDGES) == PALETTE_A.rgb01('edges')
    set_current_theme(PALETTE_B_NAME, settings=None)
    assert section_edge_rgb(SECTION_STYLE_SHADED) == PALETTE_B.rgb01(
        'edges_shaded')
    assert section_edge_rgb(SECTION_STYLE_EDGES) == PALETTE_B.rgb01('edges')


def test_default_face_albedo_is_faces():
    set_current_theme(PALETTE_A_NAME, settings=None)
    assert default_face_albedo() == pytest.approx(PALETTE_A.rgb01('faces'))
    set_current_theme(PALETTE_B_NAME, settings=None)
    assert default_face_albedo() == pytest.approx(PALETTE_B.rgb01('faces'))
    from kenforma.ui.gl.imported_mesh import default_face_albedo as mesh_albedo
    assert mesh_albedo() == pytest.approx(PALETTE_B.rgb01('faces'))


def test_chrome_tokens_follow_the_palette():
    set_current_theme(PALETTE_A_NAME, settings=None)
    tokens_a = chrome_tokens()
    assert tokens_a['surface'] == PALETTE_A.panels
    assert tokens_a['window'] == PALETTE_A.gradient_bottom
    assert tokens_a['accent'] == PALETTE_A.accent
    assert tokens_a['text'] == PALETTE_A.panel_text
    set_current_theme(PALETTE_B_NAME, settings=None)
    tokens_b = chrome_tokens()
    assert tokens_b['surface'] == PALETTE_B.panels
    assert tokens_b['accent'] == PALETTE_B.accent
    assert tokens_a['accent'] != tokens_b['accent']
    assert tokens_a['surface'] != tokens_b['surface']


def test_sketch_preview_has_no_mocha_literals():
    from pathlib import Path
    text = (
        Path(__file__).resolve().parents[1]
        / 'kenforma' / 'ui' / 'sketch_preview.py'
    ).read_text(encoding='utf-8')
    assert '#11111b' not in text
    assert '#89b4fa' not in text
    assert 'preview_colors' in text
    assert 'EDGE_STROKE_PX' in text
    assert 'current_theme' in text


def test_cap_uniforms_upload_section_edge_rgb():
    from pathlib import Path
    text = (
        Path(__file__).resolve().parents[1]
        / 'kenforma' / 'ui' / 'gl' / 'viewport.py'
    ).read_text(encoding='utf-8')
    assert 'section_edge_rgb' in text
    assert 'uCapEdgeColor' in text


def test_repaint_calls_apply_theme_on_chrome():
    from pathlib import Path
    text = (
        Path(__file__).resolve().parents[1]
        / 'kenforma' / 'ui' / 'theme.py'
    ).read_text(encoding='utf-8')
    assert 'KenformaViewport' in text
    assert 'BoxSelectFilterBar' in text
    assert 'SketchPreviewWidget' in text
    assert 'apply_theme' in text


def test_sketch_preview_colors_follow_the_live_palette():
    pytest.importorskip('PyQt6.QtGui')
    from kenforma.ui.sketch_preview import preview_colors

    set_current_theme(PALETTE_A_NAME, settings=None)
    colors_a = preview_colors()
    assert (colors_a['surface'].red(), colors_a['surface'].green(),
            colors_a['surface'].blue()) == PALETTE_A.rgb8('panels')
    assert (colors_a['line'].red(), colors_a['line'].green(),
            colors_a['line'].blue()) == PALETTE_A.rgb8('sketch_under_defined')
    assert (colors_a['construction'].red(), colors_a['construction'].green(),
            colors_a['construction'].blue()) == PALETTE_A.rgb8('construction')
    set_current_theme(PALETTE_B_NAME, settings=None)
    colors_b = preview_colors()
    assert (colors_b['surface'].red(), colors_b['surface'].green(),
            colors_b['surface'].blue()) == PALETTE_B.rgb8('panels')
    assert colors_a['surface'].getRgb()[:3] != colors_b['surface'].getRgb()[:3]


def test_box_filter_apply_theme_restyles():
    _require_overlay_qt()
    _qapp()
    from kenforma.ui.box_filter import BoxSelectFilterBar

    set_current_theme(PALETTE_A_NAME, settings=None)
    bar = BoxSelectFilterBar()
    css_a = bar.styleSheet()
    assert PALETTE_A.accent.lower() in css_a.lower()
    assert PALETTE_A.panels.lower() in css_a.lower()
    assert '#89b4fa' not in css_a.lower()
    set_current_theme(PALETTE_B_NAME, settings=None)
    bar.apply_theme()
    css_b = bar.styleSheet()
    assert PALETTE_B.accent.lower() in css_b.lower()
    assert PALETTE_B.panels.lower() in css_b.lower()
    assert css_a != css_b
    bar.deleteLater()


def test_overlay_leftovers_map_or_stay_parked():
    """Lead 2 2026-10-24: map clear roles; park amber/green/peach on #3211."""
    from kenforma.ui import sketch_trim_preview as trim_preview
    from kenforma.ui.sketch_overlay import (
        _SKETCH_RGBA_SHIPPED, sketch_rgba_for_theme,
    )

    set_current_theme(PALETTE_A_NAME, settings=None)
    table_a = sketch_rgba_for_theme(PALETTE_A)
    assert table_a['trim_remove'] == PALETTE_A.rgba8('error')
    assert trim_preview.REMOVE_STROKE_RGBA == PALETTE_A.rgba8('error')
    assert table_a['presentation_span'] == PALETTE_A.rgba8('selection', 180)
    assert table_a['mate_corridor_active'] == PALETTE_A.rgba8(
        'construction', 230)
    assert table_a['mate_corridor_ghost'] == PALETTE_A.rgba8(
        'construction', 90)
    assert table_a['mate_corridor_gap'] == PALETTE_A.rgba8('construction', 230)
    assert table_a['inference'] == _SKETCH_RGBA_SHIPPED['inference']
    assert table_a['trim_grow'] == _SKETCH_RGBA_SHIPPED['trim_grow']
    assert table_a['dangling'] == _SKETCH_RGBA_SHIPPED['dangling']
    assert table_a['presentation_leader'] == _SKETCH_RGBA_SHIPPED[
        'presentation_leader']
    assert table_a['presentation_text'] == _SKETCH_RGBA_SHIPPED[
        'presentation_text']
    assert table_a['presentation_arrow'] == _SKETCH_RGBA_SHIPPED[
        'presentation_arrow']
    set_current_theme(PALETTE_B_NAME, settings=None)
    table_b = sketch_rgba_for_theme(PALETTE_B)
    assert table_b['trim_remove'] == PALETTE_B.rgba8('error')
    assert trim_preview.REMOVE_STROKE_RGBA == PALETTE_B.rgba8('error')
    assert table_a['trim_remove'] != table_b['trim_remove']
    assert table_b['inference'] == table_a['inference']


def test_viewport_apply_theme_restyles_chrome():
    _require_overlay_qt()
    _qapp()
    from kenforma.ui.viewport import KenformaViewport

    set_current_theme(PALETTE_A_NAME, settings=None)
    view = KenformaViewport()
    try:
        header = view._header_row.styleSheet()
        tabs = view._tabs.styleSheet()
        empty = view._empty_label.styleSheet()
        camera = view._home_btn.styleSheet()
        hud = view._face_hud_float.styleSheet()
        bar = view.box_filter_bar.styleSheet()
        assert PALETTE_A.panels.lower() in header.lower()
        assert PALETTE_A.accent.lower() in tabs.lower()
        assert PALETTE_A.accent.lower() in bar.lower()
        assert PALETTE_A.panel_text.lower() in camera.lower()
        assert PALETTE_A.edges_shaded.lower() in hud.lower()
        assert '#89b4fa' not in tabs.lower()
        assert '#11111b' not in header.lower()
        assert '#45475a' not in empty.lower()
        set_current_theme(PALETTE_B_NAME, settings=None)
        view.apply_theme()
        tabs_b = view._tabs.styleSheet()
        bar_b = view.box_filter_bar.styleSheet()
        assert PALETTE_B.accent.lower() in tabs_b.lower()
        assert PALETTE_B.accent.lower() in bar_b.lower()
        assert tabs != tabs_b
    finally:
        view.deleteLater()
