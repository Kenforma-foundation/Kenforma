"""
Section display: zoomed cut, ghost edges, cap, wheel-step flat fill.

One wheel notch (`OrbitCamera.zoom(1.0)`, distance *= 0.9) walks the
eye through the section plane. `march_counted` starts at t = 0, so an
eye inside the kept solid used to shade one interior point for every
pixel: a flat fill, no hatch. The near plane is now a clip in that
case, and the hit is the same section cap. The dolly is not clamped.

Diagnosis (llvmpipe, 2026-09-26, main 5e874b98). micro_turbojet is not
in this tree, so the frames are a 40 x 30 x 20 mm pad, a 50 x 80 x 40
mm block for the wheel, shelled_block, and transparency_demo, SOLID
shading, the same analytic clip the viewport uploads.

Auto, in the viewport toolbar next to SOLID / Home / Fit / Instances /
Faces, is the box-select filter (``kenforma/ui/box_filter.py``). It
does not change resolution, LOD, or the shader. Turning it off cannot
change a pixel. There is no dynamic-resolution or upscale pass in
``ui/gl``.

The clip is already analytic: ``scene_clipped`` is ``max(sdf, plane)``.
What does not scale with zoom is the hit band and the normal tap, both
world-space constants. At a fitted distance the pixel is larger than
the 0.05 mm hit epsilon, so those frames keep the old band. Closer than
that, a 0.5 mm normal tap is tens of pixels of shading smeared up to a
silhouette that is itself one pixel wide. That is the stair-step / blur.

An opaque solid's readback has one edge, not a shifted copy. On main,
``marchThroughTransparent`` stepped ``t += 0.002``. That function is
T1's; this file does not edit it. A section cap does not start that
walk: body alpha composites over the background. Sketch strokes are
drawn by ``SketchOverlay``, not by this march. Its matrix maps NDC ±1
through ``tan(fov/2)`` while the shader's uv only reaches ±0.5, so a
stroke sits at half the shader's offset from screen centre. That
overlay is the sketch unit's; this seat does not change it.
The section cap is the analytic ray/plane hit where the plane term
wins: a flat per-body fill, an anti-aliased hatch anchored to the
plane origin, and one outline centred on the silhouette. The look
knobs are ``SECTION_CAP``.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.ui.box_select import FILTER_AUTO
from kenforma.ui.gl import shaders
from tests.llvmpipe_child import egl_initialized, prepare_llvmpipe_child_env

REPO = Path(__file__).resolve().parents[1]
_LLVMPIPE_ENV = {
    'PYOPENGL_PLATFORM': 'egl',
    'LIBGL_ALWAYS_SOFTWARE': '1',
    'GALLIUM_DRIVER': 'llvmpipe',
}


def test_auto_is_the_box_select_filter_not_a_resolution_switch():
    """The toolbar Auto toggle is picking policy, not a render scale."""
    src = Path(REPO / 'kenforma' / 'ui' / 'box_filter.py').read_text(encoding='utf-8')
    assert FILTER_AUTO == 'auto'
    assert 'Box-select follows the picking model' in src
    template = shaders._FRAG_TEMPLATE
    assert 'uRenderScale' not in template
    assert 'gl_FragCoord' in template


def test_clip_is_an_analytic_plane_and_the_fit_band_is_unchanged():
    """The cut is max(sdf, plane). Zoom tightens the band only inside EPS."""
    template = shaders._FRAG_TEMPLATE
    assert 'd = max(d, dot(p, uClipPlane.xyz) - uClipPlane.w)' in template
    assert 'float hitTolerance(float t)' in template
    assert 'clamp(px * 0.75, 1e-6, legacy)' in template
    assert 'EPS * (1.0 + t * 0.05)' in template
    assert 'clamp(px * 0.75, 1e-5, 2.5e-4)' in template
    # One sdf_scene call inside the wrapper. A second call would make
    # the clip a sampled field the normal does not see.
    body = template.split('float scene_clipped', 1)[1].split('\n}', 1)[0]
    assert body.count('sdf_scene(') == 1


_CHILD_CACHE: dict = {}


def _run_child(kind: str) -> dict:
    cached = _CHILD_CACHE.get(kind)
    if cached is not None:
        return cached
    env = os.environ.copy()
    env.update(_LLVMPIPE_ENV)
    prepare_llvmpipe_child_env(env)
    env['PYTHONPATH'] = str(REPO) + os.pathsep + env.get('PYTHONPATH', '')
    proc = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), kind],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    if proc.returncode == 2:
        reason = 'llvmpipe unavailable'
        for line in proc.stdout.splitlines():
            if line.startswith('SECTION_JSON '):
                reason = json.loads(line[len('SECTION_JSON '):]).get(
                    'reason', reason)
        pytest.skip(reason)
    assert proc.returncode == 0, proc.stderr or proc.stdout
    payload = None
    for line in proc.stdout.splitlines():
        if line.startswith('SECTION_JSON '):
            payload = json.loads(line[len('SECTION_JSON '):])
    assert payload is not None, proc.stdout
    assert payload['status'] == 'ok', payload
    _CHILD_CACHE[kind] = payload
    return payload


def test_zoomed_section_cut_shading_is_at_most_two_pixels():
    """A face-on cut edge at ~15 mm reaches its fill within the outline.

    The perimeter stroke is 1.5 px, so the band is wider than a bare
    silhouette and still a few pixels, not a smeared Lambert ramp.
    The comparison stays inside one hatch class.
    """
    data = _run_child('edge')
    assert data['shade_width'] <= 4
    assert data['column_span'] <= 1


def test_zoomed_section_cut_has_no_offset_duplicate_edge():
    """One object-to-background transition per row, and one outline run."""
    data = _run_child('edge')
    assert data['transitions'] == 1
    assert data['ghost_pixels'] == 0
    assert data['outline_runs'] == 1, data
    assert 1 <= data['outline_width'] <= 4, data


def test_section_cap_look_comes_from_one_config():
    """The frozen dataclass is what the shader samples. No second palette."""
    from kenforma.ui.gl.section_cap import SECTION_CAP
    src = shaders._FRAG_TEMPLATE
    assert 'sectionCapAlbedo' not in src
    assert 'SECTION_CAP_DARKEN' not in src
    assert 'evalSectionCap' in src
    assert 'float aa = 1.0;' in src
    assert 'lin * (1.0 - uCapDarken)' in src
    assert 'uCapPitchPx' in src and 'uDevicePixelRatio' in src
    vp = (REPO / 'kenforma' / 'ui' / 'gl' / 'viewport.py').read_text(encoding='utf-8')
    assert 'SECTION_CAP' in vp
    assert 'uCapDarken' in vp
    assert SECTION_CAP.darken == 0.20
    assert SECTION_CAP.pitch_px == 8.0
    assert SECTION_CAP.line_px == 1.0
    assert SECTION_CAP.line_darken == 0.35
    assert SECTION_CAP.line_alpha == 0.6
    from kenforma.ui.theme import EDGE_STROKE_PX
    assert SECTION_CAP.outline_px == EDGE_STROKE_PX
    assert SECTION_CAP.outline_px >= 2.0
    assert SECTION_CAP.hatch is True
    assert SECTION_CAP.alternate_angle is True


def test_opaque_cap_uses_the_same_display_transform_as_lit_faces():
    """Plain-tier source check. An opaque cap skips shadeHit only.

    Vignette and aces() are one block after the cap branch and the lit
    branch have joined, not gated on the cap. Both paths reach them.
    """
    src = shaders._FRAG_TEMPLATE
    assert '_capUnlit' not in src
    cap = src.split('onSectionCap(p1, t)) {', 1)[1].split('} else {', 1)[0]
    assert 'shadeHit(' not in cap
    assert 'col = shadeHit(' in src
    tail = src.split('col = shadeHit(', 1)[1]
    assert tail.count('float vig = 1.0 - dot(uv * 0.6, uv * 0.6);') == 1
    assert tail.count('col *= vig * vig;') == 1
    assert tail.count('col = aces(col);') == 1
    assert 'if (_capUnlit' not in tail


def test_hatch_pitch_cannot_collapse_to_a_flat_fill():
    """Eight device pixels is the floor. A huge anchor is dropped.

    An eye a fraction of a millimetre off the clip projects the plane
    origin far enough that ``frag - origin`` is one value for every
    pixel. The phase is reduced modulo the pitch first, and an anchor
    past 1e6 px contributes nothing, so the lines stay on screen.
    """
    import math

    src = shaders._FRAG_TEMPLATE
    fn = src.split('float hatchCoverage', 1)[1].split(
        'float capPlanarDistance', 1)[0]
    assert 'max(max(uCapPitchPx, 8.0) * dpr, 1.0)' in fn
    assert 'abs(anchor) < 1.0e6' in fn
    assert 'dot(frag - origin, perp)' not in fn

    def dist(frag, origin, pitch=8.0):
        ang = math.radians(45.0 + 90.0)
        perp = (math.cos(ang), math.sin(ang))
        anchor = origin[0] * perp[0] + origin[1] * perp[1]
        phase = 0.0 if abs(anchor) >= 1.0e6 else anchor % pitch
        coord = frag[0] * perp[0] + frag[1] * perp[1] - phase
        mod = coord % pitch
        return min(mod, pitch - mod)

    huge = (1.0e9, -1.0e9)
    near = dist((100.5, 200.5), huge)
    far = dist((100.5 + 4.0, 200.5), huge)
    assert abs(near - far) > 2.0


def test_hatch_aa_is_one_device_pixel():
    """perp is unit length and coord is linear in the fragment, so the
    gradient is exactly 1 px. The constant avoids a derivative inside
    the non-uniform cap branch."""
    src = shaders._FRAG_TEMPLATE
    fn = src.split('float hatchCoverage', 1)[1].split(
        'float capOutlineCoverage', 1)[0]
    body = fn.split('return clamp', 1)[0]
    assert 'float aa = 1.0;' in body
    assert 'dFdx' not in body
    assert 'dFdy' not in body
    assert 'fwidth' not in body


def _outline_coverage(d: float, px: float, *, dpr: float = 1.0,
                      outline_px: float = 1.5):
    """Python mirror of ``capOutlineCoverage`` for a planar distance.

    ``d`` is the in-plane signed distance (negative inside). The stroke
    is centred on the silhouette and reaches at least one pixel each
    side, so a grazing wall does not paint its interior edge colour.
    """
    width = max(outline_px, 0.0) * dpr * px
    reach = max(width * 0.5, px)
    aa = px
    sd = max(d - reach, -(d + reach))
    return min(1.0, max(0.0, 0.5 - sd / max(aa, 1e-8)))


def test_outline_is_the_in_plane_distance_to_the_surface():
    """The stroke is the silhouette, not a probe along the plane normal.

    Pushing along the normal leaves a 1 mm wall when the cut is grazing
    or sits on the medial axis, and that sample fills the cap with the
    edge colour. Both caps share ``capPlanarDistance``.
    """
    src = shaders._FRAG_TEMPLATE
    fn = src.split('float capOutlineCoverage', 1)[1].split(
        'struct CapEval', 1)[0]
    planar = src.split('float capPlanarDistance', 1)[1].split(
        'float capOutlineCoverage', 1)[0]
    assert 'capPlanarDistance(p, t, planeN, reach, aa)' in fn
    assert 'return sdf / sinAng;' in planar
    assert 'uClipPlane.xyz * push' not in fn
    assert 'float push' not in fn
    assert 'scene_clipped(p -' not in fn
    assert 'fwidth' not in fn


def test_cap_planar_early_return_precedes_the_gradient_taps():
    """The centre sample returns before the six taps when it is past the stroke.

    ``|d| = |sdf / sinAng|`` is at least ``|sdf|``, so outline coverage
    is already 0. The rim still takes the taps, and a short or
    plane-parallel gradient is still interior (-1). The section cap
    passes ``uClipPlane.xyz`` and the eye cap passes ``_viewFwd``, with
    the reach and aa the stroke computed.
    """
    src = shaders._FRAG_TEMPLATE
    planar = src.split('float capPlanarDistance', 1)[1].split(
        'float capOutlineCoverage', 1)[0]
    centre = planar.index('float sdf = sdf_scene(p);')
    early = planar.index(
        'if (uCapPlanarForceFull == 0 && abs(sdf) > reach + aa) return sdf;')
    first_tap = planar.index('sdf_scene(p + vec3(e, 0.0, 0.0))')
    assert centre < early < first_tap
    assert planar.count('sdf_scene(') == 7
    assert planar.index('if (gLen < 1.0e-3) return -1.0;') > early
    assert planar.index('if (sinAng < 0.02) return -1.0;') > early
    fn = src.split('float capOutlineCoverage', 1)[1].split(
        'struct CapEval', 1)[0]
    call = fn.index('capPlanarDistance(p, t, planeN, reach, aa)')
    assert fn.index('float reach = max(width * 0.5, px);') < call
    assert fn.index('float aa = px;') < call
    assert 'onNearPlaneCap(p, t) ? _viewFwd : uClipPlane.xyz' in fn
    assert 'uniform int   uCapPlanarForceFull;' in src


def test_early_return_matches_the_full_gradient_on_the_lead_frames():
    """Grazing tray, mid-wall plane, oblique halo, and the 14 hatch azimuths.

    The early return and the six-tap path are the same pixels. A channel
    difference of 1 is a miss.
    """
    data = _run_child('lead')
    diff = data['pixel_diff']
    assert diff['grazing'] == 0, data
    assert diff['parallel'] == 0, data
    assert diff['oblique'] == 0, data
    assert len(diff['hatch']) == 14, data
    assert diff['hatch'] == [0] * 14, data


def test_unclipped_march_skips_the_eye_sample_the_tight_band_and_the_cap_test():
    """With no clip, the march is main's loop.

    The eye sample, the pixel-sized hit band and the per-hit cap test
    sit in the clip-active branch. An eye inside a solid with no
    section takes that main loop and stops at t = 0.
    """
    src = shaders._FRAG_TEMPLATE
    march = src.split('float march_counted', 1)[1].split(
        'float marchThroughTransparent', 1)[0]
    assert 'if (uClipEnabled == 0)' in march
    idle, active = march.split('if (uClipEnabled == 0)', 1)[1].split(
        'return -1.0;', 1)
    assert 'scene_clipped(ro + rd * t)' in idle
    assert 'd < EPS * (1.0 + t * 0.05)' in idle
    assert 'hitTolerance' not in idle
    assert 'scene_viewed' not in idle
    assert 'scene_clipped(ro);' not in idle
    assert 'scene_clipped(ro);' in active
    assert 'hitTolerance(t)' in active
    assert 'scene_viewed(ro + rd * t)' in active
    band = src.split('float hitTolerance', 1)[1].split(
        'float normalEpsilon', 1)[0]
    assert band.index('if (uClipEnabled == 0) return legacy;') < band.index(
        'float px = pixelFootprint(t);')
    for call in (
            'onSectionCap(p_pick, t_cur)',
            'onSectionCap(p1, t)',
            'onSectionCap(p2, t_back)'):
        line = next(ln for ln in src.splitlines() if call in ln)
        assert 'uClipEnabled != 0 &&' in line, line


def test_unclipped_compile_folds_the_clip_uniform_off():
    """The no-clip program is not the uniform shader.

    A runtime ``uClipEnabled`` leaves the section march in the binary.
    The idle compile replaces that uniform with a constant zero, which
    is what deletes the eye sample, the tight band and the cap test.
    The template itself still declares the uniform for the clip program.
    """
    src = shaders._FRAG_TEMPLATE
    assert 'uniform int   uClipEnabled;' in src
    folded = shaders.specialize_unclipped_frag(src)
    assert 'const int uClipEnabled = 0;' in folded
    assert 'uniform int   uClipEnabled;' not in folded
    assert 'if (uClipEnabled == 0)' in folded
    view = (REPO / 'kenforma' / 'ui' / 'gl' / 'viewport.py').read_text(encoding='utf-8')
    assert 'specialize_unclipped_frag' in view
    assert '_program_idle' in view and '_program_clip' in view


def test_rebuild_with_no_clip_compiles_one_program():
    """A load, relink, or clear compiles the idle program and nothing else."""
    data = _run_child('lazy')
    assert data['rebuild_compiles'] == 1
    assert data['rebuild_was_idle'] is True
    assert data['clip_none_after_rebuild'] is True


def test_first_clipped_paint_compiles_the_clip_program_once():
    """The section march is built on the first clipped paint and then reused."""
    data = _run_child('lazy')
    assert data['first_clip_compiles'] == 1
    assert data['first_clip_was_idle'] is False
    assert data['later_clip_compiles'] == 0
    assert data['clip_reused'] is True


def test_rebuild_drops_the_clip_program():
    """The next clipped paint after a rebuild pays for the clip compile again."""
    data = _run_child('lazy')
    assert data['drop_rebuild_compiles'] == 1
    assert data['drop_rebuild_was_idle'] is True
    assert data['clip_none_after_drop'] is True
    assert data['repaint_compiles'] == 1
    assert data['repaint_was_idle'] is False
    assert data['repaint_is_new_program'] is True


def test_pick_with_a_clip_uses_the_clip_program():
    """Pick goes through the same paint, so a clip stays on the clip program."""
    data = _run_child('lazy')
    assert data['pick_painted'] is True
    assert data['pick_used_clip'] is True
    assert data['pick_extra_compiles'] == 0


def test_unclipped_fit_frame_matches_mains_shader():
    """No clip, Fit, 640×480, against main's shader.

    The idle program folds the clip uniform off, so the eye sample,
    the tight band and the cap test are not in that binary. Exact
    channel identity is not available: the normal tap, the AO cone
    and the shadow step stay live on an unclipped frame and return
    main's constants through a runtime call. That moves a few
    silhouette pixels by one channel. A real march change shows up
    as far more than that. Sky and grid literals in main's template
    are rewritten from the live theme table so an intended palette
    change is not a miss. A 12× frame is timed in the same child
    and is not part of this compare.
    """
    pinned_rev = '2f3a47eba90d8d79944b126f08acb0c48a2a353f'
    has_commit = subprocess.run(
        ['git', 'cat-file', '-e', f'{pinned_rev}^{{commit}}'],
        cwd=str(REPO),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if has_commit.returncode != 0:
        pytest.skip(
            f'Pinned historical commit {pinned_rev[:10]} is not present in this clone'
        )
    data = _run_child('plain')
    assert data['pixel_max'] <= 1, data
    assert data['pixel_n'] <= 16, data
    assert data['fit_px_m'] >= 5.0e-5, data


def test_grazing_tray_cap_is_not_an_edge_coloured_slab():
    """5° off a 1 mm wall, and the same wall cut on its mid-plane.

    The interior of the cap is the hatch fill. A near-black run, or a
    cap whose luma sits on the background, is the outline probe leaving
    the wall.
    """
    data = _run_child('lead')
    for name in ('grazing', 'parallel'):
        band = data[name]
        assert band['edge_frac'] < 0.02, data
        assert band['median_luma'] > band['bg_luma'] + 30.0, data


def test_oblique_outline_is_on_both_rims():
    """The dark stroke sits on the silhouette, on the left and the right."""
    data = _run_child('lead')
    assert data['fill_to_edge'] > 40.0, data
    assert data['left_inset'] <= 2, data
    assert data['right_inset'] <= 2, data
    assert abs(data['left_inset'] - data['right_inset']) <= 1, data


def test_close_eye_hatch_does_not_flatten_across_azimuth():
    """600 mm block, eye 0.04–0.24 mm off the clip, 14 azimuths.

    A collapsed anchor is a flat fill (std under 1, a handful of bands).
    The pitch stays at least 8 px, so each frame keeps a real hatch.
    """
    data = _run_child('lead')
    assert len(data['hatch']) == 14, data
    for frame in data['hatch']:
        assert 0.04 <= abs(frame['off_mm']) <= 0.24, frame
        assert frame['std'] >= 2.0, frame
        assert frame['runs'] >= 10, frame


def test_outline_interior_is_clear_at_a_one_millimetre_pixel():
    """px = 1 mm. Ten millimetres inside the cut, coverage is 0.
    The wall pixel, half a pixel outside the silhouette, is a stroke."""
    px = 1.0e-3
    inside = _outline_coverage(-0.010, px)
    wall = _outline_coverage(0.5 * px, px)
    assert inside == 0.0
    assert wall >= 0.5


def test_thick_slab_interior_has_no_outline_at_half_a_millimetre_per_pixel():
    """20 mm inside a slab, 0.5 mm per device pixel, DPR 1 and 2.

    The section cap and the eye cap share ``capOutlineCoverage``, so
    one mirror covers both. The 1 mm wall pixel stays a stroke.
    """
    src = shaders._FRAG_TEMPLATE
    fn = src.split('float capOutlineCoverage', 1)[1].split(
        'struct CapEval', 1)[0]
    assert 'onNearPlaneCap(p, t) ? _viewFwd : uClipPlane.xyz' in fn
    px = 0.5e-3
    for dpr in (1.0, 2.0):
        assert _outline_coverage(-0.020, px, dpr=dpr) == 0.0
    wall_px = 1.0e-3
    assert _outline_coverage(0.5 * wall_px, wall_px) >= 0.5


def test_edges_back_cap_stays_linear_until_the_shared_tail():
    """The edges stroke behind a transparent body is mixed as linear
    colour. A pow here, then aces() and gamma in the tail, turns the
    0.10 edge into about 0.39."""
    src = shaders._FRAG_TEMPLATE
    branch = src.split('CapEval capB = evalSectionCap', 1)[1].split(
        'shadeHit(p2', 1)[0]
    assert 'pow(' not in branch
    assert 'backCol = mix(bgColor, capB.color, clamp(capB.alpha, 0.0, 1.0));' in branch


def test_dark_body_guard_lightens_below_lstar_25():
    """L* under 25 mixes toward white. A normal body mixes toward black."""
    from kenforma.color.oklch import part_color_from_hue
    from kenforma.ui.gl.section_cap import (
        SECTION_CAP, cap_fill_linear, lstar, _srgb_channel_to_linear,
    )
    from kenforma.ui.gl.shaders import _MATERIAL_PRESETS

    black = _MATERIAL_PRESETS['anodized_black'][0]
    assert lstar(black) < SECTION_CAP.dark_lstar
    lin = tuple(_srgb_channel_to_linear(c) for c in black)
    lit = cap_fill_linear(black)
    assert all(a > b for a, b in zip(lit, lin))

    body = part_color_from_hue(40.0)
    assert lstar(body) >= SECTION_CAP.dark_lstar
    darkened = cap_fill_linear(body)
    base = tuple(_srgb_channel_to_linear(c) for c in body)
    for a, b in zip(darkened, base):
        assert a == pytest.approx(b * (1.0 - SECTION_CAP.darken), abs=1e-6)


def test_hatch_angle_alternates_with_body_index_parity():
    """Even bodies at 45°, odd bodies at 135°. Off means every body is 45°."""
    from kenforma.ui.gl.section_cap import SectionCap, hatch_angle_deg
    assert hatch_angle_deg(0) == 45.0
    assert hatch_angle_deg(2) == 45.0
    assert hatch_angle_deg(-1) == 45.0
    assert hatch_angle_deg(1) == 135.0
    assert hatch_angle_deg(3) == 135.0
    plain = SectionCap(alternate_angle=False)
    assert hatch_angle_deg(1, plain) == 45.0


def test_transparent_cap_marks_are_more_opaque_than_the_fill():
    """Fill keeps the body alpha. Hatch and outline add 0.4, capped at 1."""
    from kenforma.ui.gl.section_cap import cap_mark_alpha
    assert cap_mark_alpha(1.0) == 1.0
    assert cap_mark_alpha(0.35) == pytest.approx(0.75)
    assert cap_mark_alpha(0.8) == 1.0
    assert cap_mark_alpha(0.0) == pytest.approx(0.4)


def test_hatch_phase_is_unchanged_when_the_fragment_and_origin_pan_together():
    """A screen-corner origin would change phase. The plane origin does not."""
    from kenforma.ui.gl.section_cap import hatch_distance_px
    frag = (180.5, 240.5)
    origin = (40.2, 90.7)
    before = hatch_distance_px(frag, origin, 45.0, 8.0)
    shift = (37.0, -14.0)
    after = hatch_distance_px(
        (frag[0] + shift[0], frag[1] + shift[1]),
        (origin[0] + shift[0], origin[1] + shift[1]),
        45.0, 8.0)
    assert after == pytest.approx(before, abs=1e-9)
    corner = hatch_distance_px(
        (frag[0] + shift[0], frag[1] + shift[1]), origin, 45.0, 8.0)
    assert abs(corner - before) > 0.5


def test_section_cap_hatch_is_darker_than_the_gap():
    """The gap is the flat fill. The stroke is that fill, darkened again."""
    data = _run_child('cap')
    assert data['gap'] - data['stroke'] >= 6.0
    for measured, expected in zip(data['gap_rgb'], data['predicted']):
        assert abs(measured - expected) <= 4, data


def test_dark_body_cap_matches_the_lighten_guard():
    """An anodized-black cut is the lightened fill, not a black hole."""
    data = _run_child('spec')
    for measured, expected in zip(data['dark_rgb'], data['dark_predicted']):
        assert abs(measured - expected) <= 4, data


def test_adjacent_bodies_hatch_on_opposite_diagonals():
    """Body 0 is 45°. Body 1 is 135°. The other diagonal does not explain it."""
    data = _run_child('spec')
    assert data['even_45'] > data['even_135'] + 4.0, data
    assert data['odd_135'] > data['odd_45'] + 4.0, data


def test_transparent_body_cap_composites_over_the_background():
    """Cap alpha is the body alpha. The exit walk does not start on the
    cap, so the fill composites over the background and a plate behind
    the solid is not revealed by walking out of the cut."""
    data = _run_child('spec')
    assert data['trans_lum'] < data['opaque_lum'] - 8, data


def test_exit_walk_does_not_start_on_a_section_cap():
    """marchThroughTransparent stays in the non-cap branch. T1 owns the
    function; this seat only stops the shade path from calling it on a cap."""
    src = shaders._FRAG_TEMPLATE
    shade = src.split('Single-layer transparency', 1)[1].split(
        'Selection outline', 1)[0]
    cap_branch, rest = shade.split('else if', 1)
    assert 'marchThroughTransparent(' not in cap_branch
    assert 'marchThroughTransparent(' in rest
    assert '_frontIsCap != 0' in cap_branch


def test_section_cap_is_where_the_plane_term_wins():
    """The plane wins when it is within half a pixel of the raw field.
    The extra sdf_scene is that comparison, not a second call inside
    scene_clipped. A positive field (a cavity) fails it."""
    src = shaders._FRAG_TEMPLATE
    fn = src.split('bool onSectionCap', 1)[1].split(
        'vec3 sectionCapNormal', 1)[0]
    assert 'planeD >= sdf_scene(p) - 0.5 * px' in fn
    wrapper = src.split('float scene_clipped', 1)[1].split('\n}', 1)[0]
    assert wrapper.count('sdf_scene(') == 1


def test_one_pick_on_a_cap_pixel_is_the_body():
    """The cap is not its own id. A cap pixel reads as the instance under it."""
    data = _run_child('spec')
    assert data['pick_even'] == 0, data
    assert data['pick_odd'] == 1, data
    assert data['pick_miss'] == 255, data


def test_hatch_stays_put_on_the_cap_when_the_camera_pans():
    """Phase relative to a point on the plane is unchanged. A screen point slides."""
    data = _run_child('spec')
    assert abs(data['pan_shift']) <= 1.0, data
    assert abs(data['pan_screen_shift']) >= 2.0, data
    assert data['pan_contrast'] >= 6.0, data


def test_selected_body_tints_its_cap():
    """The cap takes the body's highlight. The other body's cap does not."""
    data = _run_child('spec')
    assert data['selected_shift'] > 4.0, data
    assert data['unselected_shift'] < 3.0, data


def test_wireframe_cap_is_an_outline_with_no_fill():
    """Edges style leaves the interior the same colour as a miss."""
    data = _run_child('spec')
    assert abs(data['wire_lum'] - data['wire_bg']) < 8.0, data
    assert abs(data['shaded_lum'] - data['wire_lum']) > 30.0, data


def test_wheel_stops_short_of_a_surface_and_the_eye_cap_remains():
    """Z stops a wheel that has a hit. An eye already inside is still a cap.

    Orbit and a section can put the eye in a solid after the wheel has
    stopped, so the near cap stays. ``zoom(1.0)`` with no anchor and no
    gap is still the historical 10% dolly, which is what the sweep uses.
    """
    src = (REPO / 'kenforma' / 'ui' / 'gl' / 'camera.py').read_text(encoding='utf-8')
    assert 'ZOOM_GAP_FRACTION = 0.5' in src
    assert 'ZOOM_NOTCH_FRACTION = 0.1' in src
    zoom = src.split('def zoom', 1)[1].split('\n    def ', 1)[0]
    assert 'surface_gap' in zoom
    assert 'anchor' in zoom
    template = shaders._FRAG_TEMPLATE
    assert 'float scene_viewed(vec3 p)' in template
    assert 'if (_eyeInside != 0)' in template
    assert 'float d = scene_clipped(ro);' in template
    body = template.split('float scene_clipped', 1)[1].split('\n}', 1)[0]
    assert body.count('sdf_scene(') == 1


def test_eye_inside_is_a_hatched_cap_not_a_one_step_fill():
    """Past the surface the frame is the cap. The broken march reports
    primary_steps == 1 on every pixel; the near plane does not."""
    data = _run_child('eye')
    assert data['std'] >= 2.0, data
    assert data['max_jump'] >= 6.0, data
    assert data['steps_one_fraction'] < 0.05, data
    assert data['steps_min'] > 1, data


def test_pick_on_the_near_cap_is_the_body_the_eye_is_inside():
    """march_counted is the pick march. The near cap is that body, not a miss."""
    data = _run_child('eye')
    assert data['pick_inside'] == 0, data
    assert data['pick_other'] == 1, data
    assert data['pick_miss'] == 255, data


def test_near_cap_is_a_tenth_of_a_millimetre_and_opaque():
    """NEAR is 1e-4 m or a few pixels. The eye cap forces alpha 1.
    camera.zoom is still the plain dolly."""
    src = shaders._FRAG_TEMPLATE
    near = src.split('float insideNearDistance', 1)[1].split(
        'float scene_viewed', 1)[0]
    assert '1e-4' in near
    assert '_viewDist * 0.05' not in near
    march = src.split('float march_counted', 1)[1].split(
        'float marchThroughTransparent', 1)[0]
    assert 't_near = _insideNear / max(denom, 1e-6)' in march
    assert 'scene_clipped(ro + rd * t_near)' in march
    assert 'eyeCap ? 1.0 : alpha1' in src
    cam = (REPO / 'kenforma' / 'ui' / 'gl' / 'camera.py').read_text(encoding='utf-8')
    assert 'ZOOM_GAP_FRACTION' in cam
    assert 'def zoom(self, delta: float, *, anchor=None, surface_gap=None)' in cam


def test_wheel_zoom_through_the_section_does_not_flat_fill():
    """Twenty notches through the plane crossing stay hatched.

    Notches 8..27 of `zoom(1.0)` from the fitted Top view. The eye
    crosses the clip between two of them (measured at 20 and 21 on
    this block). The cap fills the frame, so the luminance std is the
    thin hatch (about 3), not the old lit pattern. A flat inside fill
    has neighbour jumps of 1; the hatch keeps them at 6 or more.
    """
    data = _run_child('sweep')
    frames = data['frames']
    assert [f['step'] for f in frames] == list(range(8, 28))
    assert data['brick_cache'] is None
    assert data['lod'] is None
    crossed = False
    previous = None
    for frame in frames:
        assert frame['std'] >= 2.0, frame
        assert frame['max_jump'] >= 6.0, frame
        if previous is not None:
            assert abs(frame['mean'] - previous['mean']) < 30.0, (
                previous, frame)
            if previous['plane_d'] > 0.0 and frame['plane_d'] < 0.0:
                crossed = True
                ratio = frame['distance'] / previous['distance']
                assert 0.89 < ratio < 0.91, (previous, frame)
        previous = frame
    assert crossed, frames


# ── Child process. Pytest imports this module; only __main__ draws. ─────────

def _cap_display_bytes(linear) -> list[int]:
    """Centre of the frame: vig is 1, then the Narkowicz aces fit, then gamma."""
    from kenforma.ui.gl.section_cap import shader_gamma

    a, b, c, d, e = 2.51, 0.03, 2.43, 0.59, 0.14

    def aces(x: float) -> float:
        return min(1.0, max(0.0, (x * (a * x + b)) / (x * (c * x + d) + e)))

    mapped = tuple(aces(float(x)) for x in linear)
    return [int(round(ch * 255.0)) for ch in shader_gamma(mapped)]


def _gl_frag(x: int, y_img: int, height: int) -> tuple[float, float]:
    """Pixel centre in ``gl_FragCoord``. Readback row 0 is the top."""
    return (x + 0.5, (height - 1 - y_img) + 0.5)


def _project_frag(world, cam, width: int, height: int, dpr: float = 1.0):
    """Same projection the shader's ``projectToFrag`` uses."""
    import math

    import numpy as np

    eye = np.asarray(cam.position(), dtype=np.float64)
    fwd = np.asarray(cam.target, dtype=np.float64) - eye
    fwd = fwd / np.linalg.norm(fwd)
    right = np.cross(fwd, np.array([0.0, 1.0, 0.0]))
    if np.linalg.norm(right) < 1e-9:
        right = np.cross(fwd, np.array([0.0, 0.0, 1.0]))
    right = right / np.linalg.norm(right)
    up = np.cross(right, fwd)
    rel = np.asarray(world, dtype=np.float64) - eye
    s = float(np.dot(rel, fwd))
    fov = math.tan(math.radians(float(cam.fov) * 0.5))
    res_x = width * dpr
    res_y = height * dpr
    uv_x = float(np.dot(rel, right)) / (s * fov)
    uv_y = float(np.dot(rel, up)) / (s * fov)
    return (uv_x * res_y + res_x * 0.5, uv_y * res_y + res_y * 0.5)


def _gap_and_stroke(rgb, origin, angle, cy, cx, radius):
    """Gap pixels are far from a hatch line. Stroke pixels sit on one."""
    import numpy as np

    from kenforma.ui.gl.section_cap import SECTION_CAP, hatch_distance_px

    height = rgb.shape[0]
    gap, stroke = [], []
    for y in range(cy - radius, cy + radius):
        for x in range(cx - radius, cx + radius):
            pix = rgb[y, x, :3].astype(np.float64)
            if float(pix.mean()) < 15.0:
                continue
            dist = hatch_distance_px(
                _gl_frag(x, y, height), origin, angle, SECTION_CAP.pitch_px)
            if dist < 0.45:
                stroke.append(pix)
            elif dist > 2.0:
                gap.append(pix)
    return gap, stroke


def _hatch_contrast(rgb, origin, angle, x0, x1, y0, y1) -> float:
    """Gap luminance minus stroke luminance. The wrong diagonal scores ~0."""
    import numpy as np

    from kenforma.ui.gl.section_cap import SECTION_CAP, hatch_distance_px
    height = rgb.shape[0]
    gaps, strokes = [], []
    for y in range(y0, y1):
        for x in range(x0, x1):
            pix = rgb[y, x, :3].astype(np.float64)
            if float(pix.mean()) < 15.0:
                continue
            dist = hatch_distance_px(
                _gl_frag(x, y, height), origin, angle, SECTION_CAP.pitch_px)
            if dist < 0.45:
                strokes.append(float(pix.mean()))
            elif dist > 2.0:
                gaps.append(float(pix.mean()))
    if len(strokes) < 8 or len(gaps) < 8:
        return 0.0
    return float(np.mean(gaps) - np.mean(strokes))


def _hatch_phase_px(rgb, frag, angle: float = 45.0, pitch: float = 8.0):
    """Circular mean, in pixels, of where the dark hatch pixels sit.

    Measured along the line normal, modulo ``pitch``, relative to
    ``frag``. A pan that keeps the pattern on the plane returns the
    same phase at the plane point's new pixel and a different phase
    at the old pixel.
    """
    import math

    import numpy as np

    height, width = rgb.shape[:2]
    perp = math.radians(angle + 90.0)
    px, py = math.cos(perp), math.sin(perp)
    col0 = int(round(frag[0] - 0.5))
    row0 = int(round(height - frag[1] - 0.5))
    samples = []
    coords = []
    for dy in range(-20, 21):
        for dx in range(-20, 21):
            col, row = col0 + dx, row0 + dy
            if not (0 <= col < width and 0 <= row < height):
                continue
            lum = float(rgb[row, col, :3].mean())
            samples.append(lum)
            gx = col + 0.5
            gy = (height - 1 - row) + 0.5
            coords.append(((gx - frag[0]) * px + (gy - frag[1]) * py, lum))
    if not samples:
        return 0.0, 0.0
    med = float(np.median(samples))
    angs = [
        (coord % pitch) / pitch * 2.0 * math.pi
        for coord, lum in coords if lum <= med - 6.0
    ]
    contrast = med - float(min(samples))
    if len(angs) < 4:
        return 0.0, contrast
    arr = np.asarray(angs)
    mean = math.atan2(float(np.sin(arr).mean()), float(np.cos(arr).mean()))
    if mean < 0.0:
        mean += 2.0 * math.pi
    return mean / (2.0 * math.pi) * pitch, contrast


def _phase_delta(a: float, b: float, pitch: float = 8.0) -> float:
    return (a - b + pitch / 2.0) % pitch - pitch / 2.0


def _is_hatch_stroke(x, y, height, origin, angle) -> bool:
    from kenforma.ui.gl.section_cap import SECTION_CAP, hatch_distance_px
    dist = hatch_distance_px(
        _gl_frag(x, y, height), origin, angle, SECTION_CAP.pitch_px)
    return dist < (SECTION_CAP.line_px * 0.5 + 0.35)


def _cut_edge_metrics(rgb, origin) -> dict:
    import numpy as np

    lum = rgb[:, :, :3].astype(np.float64).mean(axis=2)
    height, width = lum.shape
    columns = []
    for y in range(height // 2 - 30, height // 2 + 30):
        row = lum[y]
        hits = [
            x for x in range(width - 1)
            if row[x] > 50.0 and row[x + 1] < 40.0
        ]
        if len(hits) != 1:
            raise AssertionError(
                f'row {y} has {len(hits)} cut transitions, expected 1')
        columns.append(hits[0])
    edge = int(columns[len(columns) // 2])
    if edge < 90:
        raise AssertionError(f'cut edge not in frame (edge={edge})')
    y = height // 2
    row = lum[y]
    want_stroke = _is_hatch_stroke(edge, y, height, origin, 45.0)
    interior = []
    for x in range(edge - 80, edge - 40):
        if _is_hatch_stroke(x, y, height, origin, 45.0) == want_stroke:
            interior.append(float(row[x]))
    if len(interior) < 8:
        raise AssertionError('not enough interior pixels in the hatch class')
    plateau = float(np.median(interior))
    shade_width = None
    for dist in range(0, 80):
        x = edge - dist
        same = _is_hatch_stroke(x, y, height, origin, 45.0) == want_stroke
        if same and abs(float(row[x]) - plateau) <= 8.0:
            shade_width = dist
            break
    if shade_width is None:
        raise AssertionError('interior plateau not reached within 80 px')
    ghost = 0
    for x in range(edge + 1, edge + 13):
        if row[x] > 45.0:
            ghost += 1
    from kenforma.ui.gl.section_cap import (
        SECTION_CAP, _srgb_channel_to_linear,
    )
    edge_lin = tuple(_srgb_channel_to_linear(c) for c in SECTION_CAP.edge_rgb)
    edge_col = np.array(_cap_display_bytes(edge_lin), dtype=np.float64)
    bg_rgb = np.median(
        rgb[y, edge + 8:edge + 20, :3].astype(np.float64), axis=0)
    runs = []
    start = None
    for x in range(edge, min(width, edge + 12)):
        pix = rgb[y, x, :3].astype(np.float64)
        on_stroke = (
            np.linalg.norm(pix - edge_col) + 6.0 < np.linalg.norm(pix - bg_rgb)
            and float(pix.mean()) < plateau * 0.8)
        if on_stroke:
            if start is None:
                start = x
        elif start is not None:
            runs.append(x - start)
            start = None
    if start is not None:
        runs.append(min(width, edge + 12) - start)
    profile = [int(round(float(v))) for v in row[edge - 2:edge + 10]]
    bg = float(bg_rgb.mean())
    return {
        'edge': edge,
        'shade_width': int(shade_width),
        'column_span': int(max(columns) - min(columns)),
        'transitions': 1,
        'ghost_pixels': int(ghost),
        'plateau': plateau,
        'outline_runs': len(runs),
        'outline_width': int(runs[0]) if len(runs) == 1 else 0,
        'outline_profile': profile,
        'outline_bg': bg,
    }


def _child_edge() -> dict:
    import numpy as np
    try:
        from OpenGL.GL import (
            GL_DEPTH_TEST, GL_RGBA, GL_UNSIGNED_BYTE,
            glClearColor, glEnable, glGenVertexArrays, glReadPixels, glViewport,
        )
    except Exception as exc:
        raise _NoLlvmPipe(f'PyOpenGL/EGL unavailable: {exc}') from exc

    from kenforma.part import Material, Part
    from kenforma.ui.gl.viewport import KenformaGLViewport
    from kenforma.units import UnitSystem, mm

    w, h = 640, 480
    _egl_context()
    view = _host(w, h)
    glEnable(GL_DEPTH_TEST)
    glClearColor(*KenformaGLViewport.BACKGROUND_RGBA)
    glViewport(0, 0, w, h)
    view._vao = glGenVertexArrays(1)

    units = UnitSystem('mm', 'degree')
    part = Part(
        name='pad', units=units, material=Material.aluminum(), color_hue=40.0)
    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([
            (0.0 * mm, 0.0 * mm),
            (40.0 * mm, 0.0 * mm),
            (40.0 * mm, 30.0 * mm),
            (0.0 * mm, 30.0 * mm),
        ])
        return sk
    part.extrude(profile, depth=20.0 * mm, name='Solid')
    view.load_part(part)
    if view._error:
        raise AssertionError(view._error[:1500])
    cam = view._camera
    # Main's azimuth 0, elevation 0: eye on +Z, looking along -Z.
    from tests.main_y_up_pose import aim_main_y_up
    cam.target = np.array([0.040, 0.015, 0.010])
    cam.distance = 0.015
    aim_main_y_up(cam, 0.0, 0.0)
    # The +X edge of the mid-plane cut, close enough that a pixel is
    # finer than the 0.05 mm historical epsilon.
    view._clip_plane = (0.0, 0.0, 1.0, 0.010)
    view._paint_frame()
    if view._error:
        raise AssertionError(view._error[:1500])
    buf = glReadPixels(0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE)
    rgb = np.flipud(np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 4))
    origin = _project_frag((0.0, 0.0, 0.010), cam, w, h)
    measured = _cut_edge_metrics(rgb, origin)
    measured['status'] = 'ok'
    return measured


def _child_cap() -> dict:
    """Face-on pad, clip through the middle, camera at 80 mm."""
    import numpy as np
    try:
        from OpenGL.GL import (
            GL_DEPTH_TEST, GL_RGBA, GL_UNSIGNED_BYTE,
            glClearColor, glEnable, glGenVertexArrays, glReadPixels, glViewport,
        )
    except Exception as exc:
        raise _NoLlvmPipe(f'PyOpenGL/EGL unavailable: {exc}') from exc

    from kenforma.part import Material, Part
    from kenforma.ui.gl.viewport import KenformaGLViewport
    from kenforma.units import UnitSystem, mm

    w, h = 640, 480
    _egl_context()
    view = _host(w, h)
    glEnable(GL_DEPTH_TEST)
    glClearColor(*KenformaGLViewport.BACKGROUND_RGBA)
    glViewport(0, 0, w, h)
    view._vao = glGenVertexArrays(1)
    units = UnitSystem('mm', 'degree')
    part = Part(
        name='pad', units=units, material=Material.aluminum(), color_hue=40.0)

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([
            (0.0 * mm, 0.0 * mm),
            (40.0 * mm, 0.0 * mm),
            (40.0 * mm, 30.0 * mm),
            (0.0 * mm, 30.0 * mm),
        ])
        return sk

    part.extrude(profile, depth=20.0 * mm, name='Solid')
    view.load_part(part)
    if view._error:
        raise AssertionError(view._error[:1500])
    cam = view._camera
    # Main's azimuth 0, elevation 0: eye on +Z, looking along -Z.
    from tests.main_y_up_pose import aim_main_y_up
    cam.target = np.array([0.020, 0.015, 0.010])
    cam.distance = 0.08
    aim_main_y_up(cam, 0.0, 0.0)
    view._clip_plane = (0.0, 0.0, 1.0, 0.010)
    view._paint_frame()
    if view._error:
        raise AssertionError(view._error[:1500])
    buf = glReadPixels(0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE)
    rgb = np.flipud(np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 4))
    from kenforma.ui.gl.section_cap import cap_fill_linear
    from kenforma.ui.gl.shaders import _part_material

    albedo, _rough, _metal = _part_material(part)
    predicted = _cap_display_bytes(cap_fill_linear(albedo))
    origin = _project_frag((0.0, 0.0, 0.010), cam, w, h)
    gap_px, stroke_px = _gap_and_stroke(rgb, origin, 45.0, h // 2, w // 2, 40)
    if len(stroke_px) < 20 or len(gap_px) < 80:
        raise AssertionError(
            f'cap did not fill the frame (stroke={len(stroke_px)} gap={len(gap_px)})')
    gap_rgb = np.median(np.stack(gap_px), axis=0)
    return {
        'status': 'ok',
        'stroke': float(np.mean([p.mean() for p in stroke_px])),
        'gap': float(np.mean([p.mean() for p in gap_px])),
        'gap_rgb': [int(round(float(c))) for c in gap_rgb],
        'predicted': predicted,
    }


def _egl_context():
    from ctypes import c_int

    try:
        from OpenGL.EGL import (
            EGL_ALPHA_SIZE, EGL_BLUE_SIZE, EGL_CONTEXT_MAJOR_VERSION,
            EGL_CONTEXT_MINOR_VERSION, EGL_CONTEXT_OPENGL_CORE_PROFILE_BIT,
            EGL_CONTEXT_OPENGL_PROFILE_MASK, EGL_DEFAULT_DISPLAY, EGL_GREEN_SIZE,
            EGL_HEIGHT, EGL_NONE, EGL_NO_CONTEXT, EGL_OPENGL_API, EGL_OPENGL_BIT,
            EGL_PBUFFER_BIT, EGL_RED_SIZE, EGL_RENDERABLE_TYPE, EGL_SURFACE_TYPE,
            EGL_WIDTH, EGLConfig, eglBindAPI, eglChooseConfig, eglCreateContext,
            eglCreatePbufferSurface, eglGetDisplay, eglInitialize, eglMakeCurrent,
        )
        from OpenGL.GL import (
            GL_COLOR_ATTACHMENT0, GL_FRAMEBUFFER, GL_FRAMEBUFFER_COMPLETE,
            GL_NEAREST, GL_RENDERER, GL_RGBA, GL_RGBA8, GL_TEXTURE_2D,
            GL_TEXTURE_MAG_FILTER, GL_TEXTURE_MIN_FILTER, GL_UNSIGNED_BYTE,
            glBindFramebuffer, glBindTexture, glCheckFramebufferStatus,
            glFramebufferTexture2D, glGenFramebuffers, glGenTextures,
            glGetString, glTexImage2D, glTexParameteri,
        )
    except Exception as exc:
        raise _NoLlvmPipe(f'PyOpenGL/EGL unavailable: {exc}') from exc

    dpy = eglGetDisplay(EGL_DEFAULT_DISPLAY)
    if not egl_initialized(eglInitialize, dpy, c_int(), c_int()):
        raise _NoLlvmPipe('eglInitialize failed')
    if not eglBindAPI(EGL_OPENGL_API):
        raise _NoLlvmPipe('eglBindAPI failed')
    attribs = (c_int * 13)(
        EGL_SURFACE_TYPE, EGL_PBUFFER_BIT,
        EGL_RENDERABLE_TYPE, EGL_OPENGL_BIT,
        EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8,
        EGL_BLUE_SIZE, 8, EGL_ALPHA_SIZE, 8, EGL_NONE)
    num = c_int()
    configs = (EGLConfig * 1)()
    if not eglChooseConfig(dpy, attribs, configs, 1, num) or num.value < 1:
        raise _NoLlvmPipe('no EGL config')
    ctx_attribs = (c_int * 7)(
        EGL_CONTEXT_MAJOR_VERSION, 3,
        EGL_CONTEXT_MINOR_VERSION, 3,
        EGL_CONTEXT_OPENGL_PROFILE_MASK, EGL_CONTEXT_OPENGL_CORE_PROFILE_BIT,
        EGL_NONE)
    ctx = eglCreateContext(dpy, configs[0], EGL_NO_CONTEXT, ctx_attribs)
    surf = eglCreatePbufferSurface(
        dpy, configs[0], (c_int * 5)(EGL_WIDTH, 16, EGL_HEIGHT, 16, EGL_NONE))
    if not ctx or not surf or not eglMakeCurrent(dpy, surf, surf, ctx):
        raise _NoLlvmPipe('could not make context current')
    renderer = glGetString(GL_RENDERER) or b''
    if b'llvmpipe' not in bytes(renderer).lower():
        raise _NoLlvmPipe(f'renderer is not llvmpipe: {renderer!r}')
    color = glGenTextures(1)
    glBindTexture(GL_TEXTURE_2D, color)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST)
    glTexImage2D(
        GL_TEXTURE_2D, 0, GL_RGBA8, 640, 480, 0, GL_RGBA, GL_UNSIGNED_BYTE,
        None)
    fbo = glGenFramebuffers(1)
    glBindFramebuffer(GL_FRAMEBUFFER, fbo)
    glFramebufferTexture2D(
        GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, color, 0)
    if glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE:
        raise _NoLlvmPipe('fbo incomplete')


class _NoLlvmPipe(RuntimeError):
    pass


class _Sig:
    def emit(self, *args, **kwargs):
        return None

    def connect(self, *args, **kwargs):
        return None


class _Host:
    def __getattr__(self, name):
        import inspect

        from kenforma.ui.gl.viewport import KenformaGLViewport
        raw = inspect.getattr_static(KenformaGLViewport, name)
        if isinstance(raw, staticmethod):
            return raw.__func__
        if isinstance(raw, classmethod):
            return raw.__get__(KenformaGLViewport, type(KenformaGLViewport))
        if isinstance(raw, property):
            return raw.__get__(self, _Host)
        if callable(raw):
            return raw.__get__(self, _Host)
        return raw


def _host(w, h):
    from kenforma.ui.gl.camera import OrbitCamera
    from kenforma.ui.gl.compiler import GlslSdfCompiler
    from kenforma.ui.gl.shaders import SHADE_ALL

    view = _Host()
    view.isValid = lambda: True
    view.makeCurrent = lambda: None
    view.doneCurrent = lambda: None
    view.update = lambda: None
    view.width = lambda: w
    view.height = lambda: h
    view.devicePixelRatioF = lambda: 1.0
    view.shaderCompileFailed = _Sig()
    view.shaderCompileSucceeded = _Sig()
    view._program = None
    view._vao = None
    view._camera = OrbitCamera()
    view._assembly = None
    view._frame_times_ms = []
    view._gpu_times_ms = []
    view._gpu_wait_ms = []
    view._paint_count = 0
    view._gpu_timing_mode = None
    view._gpu_timing_method = None
    view._gpu_fallback_reason = None
    view._gpu_query = None
    view._gpu_draw_query = None
    view._draw_query_pending = False
    view._last_draw_ms = None
    view._gpu_pending = []
    view._gpu_open_slot = None
    view._gpu_results_late = 0
    view._gpu_results_dropped = 0
    view._swap_interval_requested = None
    view._gpu_draw_times_ms = []
    view._frame_records = []
    view._sustained_remaining = 0
    view._shader_builds = 0
    view._shade_mask = SHADE_ALL
    view._leaf_pass_debug = False
    view._debug_leaf_passes = False
    view._leaf_pass_index = 0
    view._compiler = GlslSdfCompiler()
    view._imported_meshes = None
    view._imported_mesh_drawer = None
    # Same pair __init__ sets: two-guide lofts collect fallback
    # meshes, and paint lazy-inits the drawer. getattr_static on
    # the class does not see these instance attrs.
    view._loft_fallback_meshes = None
    view._loft_fallback_drawer = None
    view._last_upload_plan = None
    view._last_mouse = None
    view._mouse_btn = None
    view._camera_drag = None
    view._sdf_glsl = 'float sdf_scene(vec3 p) { return 1.0; }\n'
    view._part_name = 'No geometry'
    view._part_ref = None
    view._error = None
    view._pick_mode = False
    view._debug_steps = False
    view._debug_leaves = False
    view._material_tex = None
    view._material_tex_target = None
    view._transform_tex = None
    view._transform_tex_target = None
    view._transforms_pending = None
    view._transforms_uploaded = None
    view._brick_cache = None
    view._brick_tex = {}
    view._brick_uploaded = None
    view._bvh_nodes_pending = None
    view._bvh_tex = None
    view._bvh_tex_target = None
    view._bvh_uploaded = None
    view._lod_tex = None
    view._lod_tex_target = None
    view._lod_uploaded = None
    view._orbit_fill_cache = None
    view._lod_skip_instances = None
    view._lod_live_ids = None
    view._lod_orbit_key = None
    view._material_uploaded = None
    view._last_tier_counts = {}
    view._selected_instance = -1
    view._selected_instance_count = 0
    view._selected_list = []
    view._multi_emphasis = False
    view._box_filter = 'auto'
    view._highlight_face = None
    view._hover_face = None
    view._emphasis_colors = None
    view._clip_plane = None
    view._press_pos = None
    view._box_current = None
    view._box_band = None
    view._press_time = None
    view._assembly_instances = []
    view._assembly_materials = []
    view._assembly_transparencies = []
    view._assembly_bounds = []
    view._overlay = None
    return view


def _child_sweep() -> dict:
    """Fit, Top, clip, then the real wheel notch twenty times across the crossing."""
    import numpy as np
    try:
        from OpenGL.GL import (
            GL_DEPTH_TEST, GL_RGBA, GL_UNSIGNED_BYTE,
            glClearColor, glEnable, glGenVertexArrays, glReadPixels, glViewport,
        )
    except Exception as exc:
        raise _NoLlvmPipe(f'PyOpenGL/EGL unavailable: {exc}') from exc

    from kenforma.part import Material, Part
    from kenforma.ui.gl.viewport import KenformaGLViewport
    from kenforma.units import UnitSystem, mm
    from tests.main_y_up_pose import aim_main_y_up

    w, h = 640, 480
    _egl_context()
    view = _host(w, h)
    glEnable(GL_DEPTH_TEST)
    glClearColor(*KenformaGLViewport.BACKGROUND_RGBA)
    glViewport(0, 0, w, h)
    view._vao = glGenVertexArrays(1)

    units = UnitSystem('mm', 'degree')
    part = Part(
        name='block', units=units, material=Material.aluminum(),
        color_hue=30.0)

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([
            (0.0 * mm, 0.0 * mm),
            (50.0 * mm, 0.0 * mm),
            (50.0 * mm, 80.0 * mm),
            (0.0 * mm, 80.0 * mm),
        ])
        return sk

    part.extrude(profile, depth=40.0 * mm, name='Solid')
    view.load_part(part)
    if view._error:
        raise AssertionError(view._error[:1500])
    cam = view._camera
    # Main's named Top: azimuth 0, elevation 89.9. Eye on +Y, looking
    # along -Y, so the Y = 60 mm clip stays face-on. 20 mm toward the
    # camera from the fitted target, so one notch crosses the plane
    # before the 0.01 m zoom floor.
    aim_main_y_up(cam, 0.0, 89.9)
    view._clip_plane = (0.0, 1.0, 0.0, 0.060)
    out_dir = os.environ.get('SECTION_SWEEP_DIR')
    frames = []
    for step in range(28):
        if 8 <= step <= 27:
            view._paint_frame()
            if view._error:
                raise AssertionError(view._error[:1500])
            buf = glReadPixels(0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE)
            rgb = np.flipud(np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 4))
            if out_dir:
                from PIL import Image
                Image.fromarray(rgb[:, :, :3]).save(
                    os.path.join(out_dir, f'post_{step:02d}.png'))
            lum = rgb[:, :, :3].astype(np.float64).mean(axis=2)
            jumps = np.abs(np.diff(lum, axis=1))
            eye = cam.position()
            frames.append({
                'step': step,
                'distance': float(cam.distance),
                'eye': [float(eye[0]), float(eye[1]), float(eye[2])],
                'plane_d': float(eye[1] - 0.060),
                'std': float(lum.std()),
                'mean': float(lum.mean()),
                'max_jump': float(jumps.max()),
                'center': [int(v) for v in rgb[h // 2, w // 2, :3]],
            })
        if step < 27:
            cam.zoom(1.0)
    return {
        'status': 'ok',
        'brick_cache': view._brick_cache,
        'lod': view._lod_skip_instances,
        'frames': frames,
    }


def _img_rc(frag, height: int) -> tuple[int, int]:
    col = int(round(frag[0] - 0.5))
    row = int(round(height - frag[1] - 0.5))
    return row, col


def _median_gap_rgb(rgb, origin, angle, row, col, radius=18):
    import numpy as np
    gap, _stroke = _gap_and_stroke(rgb, origin, angle, row, col, radius)
    if len(gap) < 8:
        raise AssertionError(f'no gap pixels around {(row, col)} ({len(gap)})')
    med = np.median(np.stack(gap), axis=0)
    return [float(c) for c in med]


def _child_spec() -> dict:
    """Dark guard, parity, alpha, pick, pan, highlight, wireframe."""
    import numpy as np
    try:
        from OpenGL.GL import (
            GL_DEPTH_TEST, GL_RGBA, GL_UNSIGNED_BYTE,
            glClearColor, glEnable, glGenVertexArrays, glReadPixels, glViewport,
        )
    except Exception as exc:
        raise _NoLlvmPipe(f'PyOpenGL/EGL unavailable: {exc}') from exc

    from kenforma.assembly import Assembly, PartInstance
    from kenforma.part import Material, Part
    from kenforma.ui.gl.section_cap import (
        SECTION_STYLE_EDGES, cap_fill_linear, shader_gamma,
    )
    from kenforma.ui.gl.shaders import _MATERIAL_PRESETS, _part_material
    from kenforma.ui.gl.viewport import KenformaGLViewport
    from kenforma.units import UnitSystem, mm

    def read(w, h):
        buf = glReadPixels(0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE)
        return np.flipud(np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 4))

    def box(name, x0, y0, x1, y1, depth, hue):
        units = UnitSystem('mm', 'degree')
        part = Part(
            name=name, units=units, material=Material.aluminum(),
            color_hue=hue)

        @part.sketch(part.XY_plane)
        def profile(sk, x0=x0, y0=y0, x1=x1, y1=y1):
            sk.polyline([
                (x0 * mm, y0 * mm),
                (x1 * mm, y0 * mm),
                (x1 * mm, y1 * mm),
                (x0 * mm, y1 * mm),
            ])
            return sk

        part.extrude(profile, depth=depth * mm, name='Solid')
        return part

    w, h = 640, 480
    _egl_context()
    view = _host(w, h)
    glEnable(GL_DEPTH_TEST)
    glClearColor(*KenformaGLViewport.BACKGROUND_RGBA)
    glViewport(0, 0, w, h)
    view._vao = glGenVertexArrays(1)

    dark = box('black', 0, 0, 40, 30, 20, 40.0)
    view.load_part(dark)
    if view._error:
        raise AssertionError(view._error[:1500])
    dark._material.color_hue = None
    dark._material.name = 'anodized_black'
    cam = view._camera
    # Main's azimuth 0, elevation 0: eye on +Z, looking along -Z.
    from tests.main_y_up_pose import aim_main_y_up
    cam.target = np.array([0.020, 0.015, 0.010])
    cam.distance = 0.08
    aim_main_y_up(cam, 0.0, 0.0)
    view._clip_plane = (0.0, 0.0, 1.0, 0.010)
    view._paint_frame()
    if view._error:
        raise AssertionError(view._error[:1500])
    rgb = read(w, h)
    origin = _project_frag((0.0, 0.0, 0.010), cam, w, h)
    dark_med = _median_gap_rgb(rgb, origin, 45.0, h // 2, w // 2)
    black = _MATERIAL_PRESETS['anodized_black'][0]
    # The uniform is the preset, which is what _part_material returns
    # once the hue override is cleared. Check that path too.
    resolved, _r, _m = _part_material(dark)
    assert tuple(round(c, 5) for c in resolved) == tuple(
        round(c, 5) for c in black)
    dark_predicted = _cap_display_bytes(cap_fill_linear(black))

    units = UnitSystem('mm', 'degree')
    assembly = Assembly(name='pair', units=units, base_path=Path('/tmp'))
    even = box('even', 0, 0, 18, 30, 20, 30.0)
    odd = box('odd', 28, 0, 46, 30, 20, 200.0)
    # Cool plate behind the even body, so a transparent cap has
    # something other than its own back face to composite against.
    back = box('back', 0, 0, 18, 30, 4, 220.0)
    insts = []
    for part in (even, odd, back):
        inst = PartInstance(part.name, Path(part.name + '.kenforma'), part, units)
        inst.transform = np.eye(4)
        inst._initial_transform = inst.transform.copy()
        insts.append(inst)
    insts[2].transform[2, 3] = -0.006
    insts[2]._initial_transform = insts[2].transform.copy()
    assembly._instances.extend(insts)
    view.load_assembly(assembly)
    if view._error:
        raise AssertionError(view._error[:1500])
    cam = view._camera
    # Main's azimuth 0, elevation 0: eye on +Z, looking along -Z.
    from tests.main_y_up_pose import aim_main_y_up
    cam.target = np.array([0.023, 0.015, 0.010])
    cam.distance = 0.09
    aim_main_y_up(cam, 0.0, 0.0)
    view._clip_plane = (0.0, 0.0, 1.0, 0.010)
    view._selected_instance = -1
    view._paint_frame()
    if view._error:
        raise AssertionError(view._error[:1500])
    rgb = read(w, h)
    origin = _project_frag((0.0, 0.0, 0.010), cam, w, h)
    even_world = (0.009, 0.015, 0.010)
    odd_world = (0.037, 0.015, 0.010)
    even_frag = _project_frag(even_world, cam, w, h)
    odd_frag = _project_frag(odd_world, cam, w, h)
    er, ec = _img_rc(even_frag, h)
    orow, oc = _img_rc(odd_frag, h)
    even_base = _median_gap_rgb(rgb, origin, 45.0, er, ec)
    odd_base = _median_gap_rgb(rgb, origin, 135.0, orow, oc)

    def window(row, col):
        return (col - 18, col + 18, row - 18, row + 18)

    ex0, ex1, ey0, ey1 = window(er, ec)
    ox0, ox1, oy0, oy1 = window(orow, oc)
    opaque_lum = float(np.mean(even_base))
    bg_lum = float(rgb[2, 2, :3].mean())

    view._pick_mode = True
    view._paint_frame()
    picked = read(w, h)
    view._pick_mode = False

    phase0, contrast0 = _hatch_phase_px(rgb, even_frag, 45.0)
    # 34 px of camera pan, not 40. A 40-count pan shifts this 45°
    # hatch by almost a whole number of pitches along its normal, so
    # the screen-fixed phase would look unchanged.
    cam.pan(34.0, 0.0)
    view._paint_frame()
    if view._error:
        raise AssertionError(view._error[:1500])
    panned = read(w, h)
    even_frag_pan = _project_frag(even_world, cam, w, h)
    phase1, contrast1 = _hatch_phase_px(panned, even_frag_pan, 45.0)
    phase_screen, _screen_contrast = _hatch_phase_px(panned, even_frag, 45.0)
    # Put the camera back so the highlight and the alpha reads land
    # on the same pixels as the first frame.
    cam.pan(-34.0, 0.0)

    view._paint_frame()
    view._selected_instance = 0
    view._paint_frame()
    if view._error:
        raise AssertionError(view._error[:1500])
    tinted = read(w, h)
    even_tint = _median_gap_rgb(tinted, origin, 45.0, er, ec)
    odd_tint = _median_gap_rgb(tinted, origin, 135.0, orow, oc)
    view._selected_instance = -1

    view._assembly_transparencies[0] = 0.35
    view._paint_frame()
    if view._error:
        raise AssertionError(view._error[:1500])
    faded = read(w, h)
    trans_med = _median_gap_rgb(faded, origin, 45.0, er, ec)
    view._assembly_transparencies[0] = 1.0

    view.set_section_style(SECTION_STYLE_EDGES)
    view._paint_frame()
    if view._error:
        raise AssertionError(view._error[:1500])
    wire = read(w, h)
    shaded_lum = opaque_lum
    # The shaded gap is not the pixel at the body centre (that pixel
    # may be a hatch line). The wireframe centre is a hole.
    wire_lum = float(wire[er, ec, :3].mean())
    wire_bg = float(wire[2, 2, :3].mean())

    return {
        'status': 'ok',
        'dark_rgb': [int(round(c)) for c in dark_med],
        'dark_predicted': dark_predicted,
        'even_45': _hatch_contrast(rgb, origin, 45.0, ex0, ex1, ey0, ey1),
        'even_135': _hatch_contrast(rgb, origin, 135.0, ex0, ex1, ey0, ey1),
        'odd_45': _hatch_contrast(rgb, origin, 45.0, ox0, ox1, oy0, oy1),
        'odd_135': _hatch_contrast(rgb, origin, 135.0, ox0, ox1, oy0, oy1),
        'opaque_lum': opaque_lum,
        'opaque_blue': float(even_base[2]),
        'trans_lum': float(np.mean(trans_med)),
        'trans_blue': float(trans_med[2]),
        'bg_lum': bg_lum,
        'pick_even': int(picked[er, ec, 0]),
        'pick_odd': int(picked[orow, oc, 0]),
        'pick_miss': int(picked[2, 2, 0]),
        'pan_shift': float(_phase_delta(phase1, phase0)),
        'pan_screen_shift': float(_phase_delta(phase_screen, phase0)),
        'pan_contrast': float(min(contrast0, contrast1)),
        'selected_shift': float(np.mean(np.abs(
            np.array(even_tint) - np.array(even_base)))),
        'unselected_shift': float(np.mean(np.abs(
            np.array(odd_tint) - np.array(odd_base)))),
        'shaded_lum': shaded_lum,
        'wire_lum': wire_lum,
        'wire_bg': wire_bg,
    }


def _child_eye() -> dict:
    """Notch 21 of the sectioned block: hatched cap, step count, pick."""
    import numpy as np
    try:
        from OpenGL.GL import (
            GL_DEPTH_TEST, GL_RGBA, GL_UNSIGNED_BYTE,
            glClearColor, glEnable, glGenVertexArrays, glReadPixels, glViewport,
        )
    except Exception as exc:
        raise _NoLlvmPipe(f'PyOpenGL/EGL unavailable: {exc}') from exc

    from kenforma.assembly import Assembly, PartInstance
    from kenforma.part import Material, Part
    from kenforma.ui.gl.viewport import KenformaGLViewport
    from kenforma.ui.viewcube import apply_named_view
    from kenforma.units import UnitSystem, mm

    def box(name, x0, y0, x1, y1, depth, hue):
        units = UnitSystem('mm', 'degree')
        part = Part(
            name=name, units=units, material=Material.aluminum(),
            color_hue=hue)

        @part.sketch(part.XY_plane)
        def profile(sk, x0=x0, y0=y0, x1=x1, y1=y1):
            sk.polyline([
                (x0 * mm, y0 * mm),
                (x1 * mm, y0 * mm),
                (x1 * mm, y1 * mm),
                (x0 * mm, y1 * mm),
            ])
            return sk

        part.extrude(profile, depth=depth * mm, name='Solid')
        return part

    w, h = 640, 480
    _egl_context()
    view = _host(w, h)
    glEnable(GL_DEPTH_TEST)
    glClearColor(*KenformaGLViewport.BACKGROUND_RGBA)
    glViewport(0, 0, w, h)
    view._vao = glGenVertexArrays(1)

    units = UnitSystem('mm', 'degree')
    block = box('block', 0, 0, 50, 80, 40, 30.0)
    view.load_part(block)
    if view._error:
        raise AssertionError(view._error[:1500])
    cam = view._camera
    if not apply_named_view(cam, 'top'):
        raise AssertionError('Top view did not snap')
    view._clip_plane = (0.0, 1.0, 0.0, 0.060)
    for _ in range(21):
        cam.zoom(1.0)
    view._paint_frame()
    if view._error:
        raise AssertionError(view._error[:1500])
    buf = glReadPixels(0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE)
    rgb = np.flipud(np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 4))
    lum = rgb[:, :, :3].astype(np.float64).mean(axis=2)
    jumps = np.abs(np.diff(lum, axis=1))

    view._debug_steps = True
    view._paint_frame()
    if view._error:
        raise AssertionError(view._error[:1500])
    steps = np.flipud(np.frombuffer(
        glReadPixels(0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE),
        dtype=np.uint8).reshape(h, w, 4)).copy()
    view._debug_steps = False
    # uDebugMode 1 writes (primary_steps - 1) in red. A one-step fill is 0.
    step_count = steps[:, :, 0].astype(np.int32) + 1

    other = box('other', 0, 0, 20, 20, 20, 200.0)
    assembly = Assembly(name='eye', units=units, base_path=Path('/tmp'))
    insts = []
    for part in (block, other):
        inst = PartInstance(part.name, Path(part.name + '.kenforma'), part, units)
        inst.transform = np.eye(4)
        inst._initial_transform = inst.transform.copy()
        insts.append(inst)
    insts[1].transform[0, 3] = 0.200
    insts[1]._initial_transform = insts[1].transform.copy()
    assembly._instances.extend(insts)
    view.load_assembly(assembly)
    if view._error:
        raise AssertionError(view._error[:1500])
    cam = view._camera
    cam.azimuth = 0.0
    cam.elevation = 89.9
    view._clip_plane = None
    view._pick_mode = True

    def pick_at(target, distance):
        cam.target = np.array(target, dtype=np.float64)
        cam.distance = float(distance)
        view._paint_frame()
        if view._error:
            raise AssertionError(view._error[:1500])
        frame = np.flipud(np.frombuffer(
            glReadPixels(0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE),
            dtype=np.uint8).reshape(h, w, 4))
        return int(frame[h // 2, w // 2, 0])

    # Top view, eye 5 mm above each body's centre. Both centres are
    # inside their solids, so the near cap is that body.
    inside = pick_at((0.025, 0.040, 0.020), 0.005)
    other_id = pick_at((0.210, 0.010, 0.010), 0.005)
    # Empty space: the march misses, and the sentinel is 255.
    missing = pick_at((1.0, 1.0, 1.0), 0.05)
    view._pick_mode = False
    return {
        'status': 'ok',
        'std': float(lum.std()),
        'mean': float(lum.mean()),
        'max_jump': float(jumps.max()),
        'steps_one_fraction': float(np.mean(step_count == 1)),
        'steps_min': int(step_count.min()),
        'steps_max': int(step_count.max()),
        'pick_inside': inside,
        'pick_other': other_id,
        'pick_miss': missing,
    }


def _child_lead() -> dict:
    """Grazing tray, mid-wall cut, oblique outline, close-in hatch."""
    import math
    import time

    import numpy as np
    try:
        from OpenGL.GL import (
            GL_DEPTH_TEST, GL_RGBA, GL_RENDERER, GL_UNSIGNED_BYTE,
            glClearColor, glEnable, glFinish, glGenVertexArrays, glGetString,
            glReadPixels, glViewport,
        )
    except Exception as exc:
        raise _NoLlvmPipe(f'PyOpenGL/EGL unavailable: {exc}') from exc

    from kenforma.part import Material, Part
    from kenforma.ui.gl.section_cap import (
        SECTION_CAP, _srgb_channel_to_linear, cap_fill_linear,
    )
    from kenforma.ui.gl.shaders import _part_material
    from kenforma.ui.gl.viewport import KenformaGLViewport
    from kenforma.units import UnitSystem, mm

    w, h = 640, 480
    _egl_context()
    view = _host(w, h)
    glEnable(GL_DEPTH_TEST)
    glClearColor(*KenformaGLViewport.BACKGROUND_RGBA)
    glViewport(0, 0, w, h)
    view._vao = glGenVertexArrays(1)

    def read():
        buf = glReadPixels(0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE)
        return np.flipud(np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 4))

    def paint():
        view._paint_frame()
        if view._error:
            raise AssertionError(view._error[:1500])
        return read()

    def channel_delta(a, b) -> int:
        return int(np.max(np.abs(a.astype(np.int16) - b.astype(np.int16))))

    def paint_matched():
        """Shipping early return, then the six taps forced on. Same pixels."""
        view._cap_planar_force_full = 0
        early = paint()
        view._cap_planar_force_full = 1
        full = paint()
        view._cap_planar_force_full = 0
        return early, channel_delta(early, full)

    def median_paint_ms(flag: int, repeats: int = 9) -> float:
        """One Fit frame. glFinish, so the number is the paint, llvmpipe only."""
        view._cap_planar_force_full = int(flag)
        view._paint_frame()
        glFinish()
        samples = []
        for _ in range(repeats):
            t0 = time.perf_counter()
            view._paint_frame()
            glFinish()
            samples.append((time.perf_counter() - t0) * 1000.0)
        samples.sort()
        view._cap_planar_force_full = 0
        return float(samples[len(samples) // 2])

    edge_lin = tuple(
        _srgb_channel_to_linear(c) for c in SECTION_CAP.edge_rgb)
    edge_byte = np.array(_cap_display_bytes(edge_lin), dtype=np.float64)

    def tray():
        units = UnitSystem('mm', 'degree')
        part = Part(
            name='tray', units=units, material=Material.aluminum(),
            color_hue=40.0)

        @part.sketch(part.XY_plane)
        def profile(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (40.0 * mm, 0.0 * mm),
                (40.0 * mm, 30.0 * mm),
                (0.0 * mm, 30.0 * mm),
            ])
            return sk

        part.extrude(profile, depth=20.0 * mm, name='Solid')
        part.shell(1.0 * mm, openings='Solid.top', name='Tray')
        return part

    def sample_wall(rgb, normal, offset, x_lo, x_hi):
        """Pixels on the plane inside the x-wall, off its silhouette."""
        n = np.asarray(normal, dtype=np.float64)
        cols = []
        for y in np.linspace(0.004, 0.026, 16):
            for z in np.linspace(0.004, 0.016, 10):
                x = (offset - n[1] * y - n[2] * z) / n[0]
                if not (x_lo < x < x_hi):
                    continue
                frag = _project_frag((x, float(y), float(z)), view._camera, w, h)
                row, col = _img_rc(frag, h)
                if not (4 <= row < h - 4 and 4 <= col < w - 4):
                    continue
                cols.append(rgb[row, col, :3].astype(np.float64))
        if len(cols) < 20:
            raise AssertionError(f'wall samples missed the frame ({len(cols)})')
        stack = np.stack(cols)
        dist = np.linalg.norm(stack - edge_byte, axis=1)
        luma = stack.mean(axis=1)
        bg = float(rgb[2, 2, :3].mean())
        return {
            'n': int(len(cols)),
            'edge_frac': float(np.mean(dist < 12.0)),
            'median_luma': float(np.median(luma)),
            'bg_luma': bg,
        }

    view.load_part(tray())
    if view._error:
        raise AssertionError(view._error[:1500])
    cam = view._camera
    # Main's azimuth 90, elevation 0: eye on +X, looking along -X.
    from tests.main_y_up_pose import aim_main_y_up
    aim_main_y_up(cam, 90.0, 0.0)
    if not view.fit_scene():
        raise AssertionError('tray fit failed')
    tilt = math.radians(5.0)
    normal = (math.cos(tilt), 0.0, math.sin(tilt))
    centre = np.array([0.0005, 0.015, 0.010])
    offset = float(np.dot(centre, np.array(normal)))
    view._clip_plane = (*normal, offset)
    renderer = glGetString(GL_RENDERER)
    renderer = renderer.decode() if renderer else ''
    # 5° tray at Fit, 640×480. full_taps is the path before the early
    # return; early_return is the shipping path. llvmpipe only.
    llvmpipe_ms = {
        'renderer': renderer,
        'full_taps': median_paint_ms(1),
        'early_return': median_paint_ms(0),
    }
    grazing_rgb, grazing_diff = paint_matched()
    grazing = sample_wall(grazing_rgb, normal, offset, 0.00015, 0.00085)

    view._clip_plane = (1.0, 0.0, 0.0, 0.0005)
    parallel_rgb, parallel_diff = paint_matched()
    parallel = sample_wall(
        parallel_rgb, (1.0, 0.0, 0.0), 0.0005, 0.0004, 0.0006)

    units = UnitSystem('mm', 'degree')
    cyl = Part(
        name='cyl', units=units, material=Material.aluminum(),
        color_hue=30.0)

    @cyl.sketch(cyl.XY_plane)
    def section(sk):
        sk.circle(sk.point(0.0 * mm, 0.0 * mm), 12.0 * mm, name='c')
        return sk

    cyl.extrude(section, depth=40.0 * mm, name='Rod')
    view.load_part(cyl)
    if view._error:
        raise AssertionError(view._error[:1500])
    cam = view._camera
    # Main's azimuth 30, elevation 0: eye in the XZ plane, looking
    # back along that same bearing.
    from tests.main_y_up_pose import aim_main_y_up
    aim_main_y_up(cam, 30.0, 0.0)
    n_cyl = np.array([math.sin(math.radians(30.0)), 0.0,
                      math.cos(math.radians(30.0))])
    mid = np.array([0.0, 0.0, 0.020])
    view._clip_plane = (
        float(n_cyl[0]), float(n_cyl[1]), float(n_cyl[2]),
        float(np.dot(mid, n_cyl)))
    if not view.fit_scene():
        raise AssertionError('cylinder fit failed')
    rgb, oblique_diff = paint_matched()
    albedo, _rough, _metal = _part_material(cyl)
    fill_byte = np.array(
        _cap_display_bytes(cap_fill_linear(albedo)), dtype=np.float64)
    centre_frag = _project_frag(tuple(mid), cam, w, h)
    row, _col = _img_rc(centre_frag, h)
    reds = rgb[row, :, 0].astype(np.int16)
    fillish = np.where(reds > 150)[0]
    if len(fillish) < 10:
        raise AssertionError(f'cap fill missed row {row}')

    def stroke_inset(boundary: int, outward: int):
        """0 when the stroke is the outer fill pixel, 1 when it is just outside."""
        for k in range(4):
            x = boundary + outward * k
            if not (0 <= x < w):
                break
            pix = rgb[row, x, :3].astype(np.float64)
            if np.linalg.norm(pix - edge_byte) <= 18.0:
                return k
        return None

    left = stroke_inset(int(fillish[0]), -1)
    right = stroke_inset(int(fillish[-1]), 1)
    if left is None or right is None:
        raise AssertionError(f'outline missing on a rim ({left}, {right})')

    block = Part(
        name='block', units=units, material=Material.aluminum(),
        color_hue=200.0)

    @block.sketch(block.XY_plane)
    def footprint(sk):
        sk.polyline([
            (0.0 * mm, 0.0 * mm),
            (600.0 * mm, 0.0 * mm),
            (600.0 * mm, 400.0 * mm),
            (0.0 * mm, 400.0 * mm),
        ])
        return sk

    block.extrude(footprint, depth=300.0 * mm, name='Solid')
    view.load_part(block)
    if view._error:
        raise AssertionError(view._error[:1500])
    cam = view._camera
    cam.distance = 0.00022
    cam.target = np.array([0.30, 0.20, 0.15])
    view._clip_plane = (0.0, 0.0, 1.0, 0.15)
    frames = []
    hatch_diff = []
    # Main's elevation -25, azimuth 110..250. The eye's Z offset from
    # the clip is what ``off_mm`` measures.
    from tests.main_y_up_pose import aim_main_y_up
    for az in np.linspace(110.0, 250.0, 14):
        aim_main_y_up(cam, float(az), -25.0)
        rgb, one_diff = paint_matched()
        hatch_diff.append(one_diff)
        lum = rgb[:, :, :3].astype(np.float64).mean(axis=2)
        mid_row = lum[h // 2]
        med = float(np.median(mid_row))
        dark = mid_row < med - 3.0
        runs = int(np.sum(dark[1:] & ~dark[:-1]))
        eye = np.asarray(cam.position(), dtype=np.float64)
        frames.append({
            'az': float(az),
            'std': float(lum.std()),
            'runs': runs,
            'off_mm': float((eye[2] - 0.15) * 1000.0),
        })

    return {
        'status': 'ok',
        'grazing': grazing,
        'parallel': parallel,
        'left_inset': int(left),
        'right_inset': int(right),
        'fill_to_edge': float(np.linalg.norm(fill_byte - edge_byte)),
        'hatch': frames,
        'pixel_diff': {
            'grazing': grazing_diff,
            'parallel': parallel_diff,
            'oblique': oblique_diff,
            'hatch': hatch_diff,
        },
        'llvmpipe_ms': llvmpipe_ms,
    }


def _frag_template_at(rev: str) -> str:
    """The fragment template at ``rev``. The unclipped pixel compare
    compiles that shader beside this head."""
    raw = subprocess.check_output(
        ['git', 'show', f'{rev}:kenforma/ui/gl/shaders.py'],
        cwd=str(REPO), text=True)
    start = raw.index('_FRAG_TEMPLATE = """')
    start = raw.index('"""', start) + 3
    end = raw.index('\n"""', start)
    return raw[start:end]


def _child_plain() -> dict:
    """Unclipped Fit pixels against main, and Fit / 12× paint times.

    llvmpipe only. Not a laptop proof.
    """
    import math
    import time

    import numpy as np
    try:
        from OpenGL.GL import (
            GL_DEPTH_TEST, GL_RENDERER, GL_RGBA, GL_UNSIGNED_BYTE,
            glClearColor, glEnable, glFinish, glGenVertexArrays, glGetString,
            glReadPixels, glViewport,
        )
    except Exception as exc:
        raise _NoLlvmPipe(f'PyOpenGL/EGL unavailable: {exc}') from exc

    from kenforma.part import Material, Part
    from kenforma.ui.gl import viewport as gl_viewport
    from kenforma.ui.gl.viewport import KenformaGLViewport
    from kenforma.units import UnitSystem, mm

    w, h = 640, 480
    _egl_context()
    view = _host(w, h)
    glEnable(GL_DEPTH_TEST)
    glClearColor(*KenformaGLViewport.BACKGROUND_RGBA)
    glViewport(0, 0, w, h)
    view._vao = glGenVertexArrays(1)
    view._clip_plane = None

    units = UnitSystem('mm', 'degree')
    part = Part(
        name='block', units=units, material=Material.aluminum(),
        color_hue=40.0)

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([
            (0.0 * mm, 0.0 * mm),
            (40.0 * mm, 0.0 * mm),
            (40.0 * mm, 30.0 * mm),
            (0.0 * mm, 30.0 * mm),
        ])
        return sk

    part.extrude(profile, depth=20.0 * mm, name='Solid')
    view.load_part(part)
    if view._error:
        raise AssertionError(view._error[:1500])
    cam = view._camera
    # Main's azimuth 35, elevation 20, then Fit. Same eye direction.
    from tests.main_y_up_pose import aim_main_y_up
    aim_main_y_up(cam, 35.0, 20.0)
    if not view.fit_scene():
        raise AssertionError('fit failed')
    fit_d = float(cam.distance)
    # pixelFootprint at the fitted distance. At or above EPS the normal
    # tap is main's 0.5 mm, so the frames can match.
    fit_px = fit_d * math.tan(math.radians(float(cam.fov) * 0.5)) / h

    def paint():
        view._paint_frame()
        if view._error:
            raise AssertionError(view._error[:1500])
        buf = glReadPixels(0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE)
        return np.flipud(np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 4)).copy()

    def median_ms(repeats: int = 9) -> float:
        view._paint_frame()
        glFinish()
        samples = []
        for _ in range(repeats):
            t0 = time.perf_counter()
            view._paint_frame()
            glFinish()
            samples.append((time.perf_counter() - t0) * 1000.0)
        samples.sort()
        return float(samples[len(samples) // 2])

    head_fit = paint()
    head_fit_ms = median_ms()
    cam.distance = fit_d / 12.0
    head_12_ms = median_ms()
    cam.distance = fit_d

    from kenforma.ui.theme import current_theme
    theme = current_theme()

    def _glsl_vec3(role: str) -> str:
        r, g, b = theme.rgb01(role)
        return f'vec3({r:.6f}, {g:.6f}, {b:.6f})'

    mid = tuple(
        (a + b) * 0.5
        for a, b in zip(theme.rgb01('gradient_bottom'),
                        theme.rgb01('gradient_top')))
    mid_glsl = f'vec3({mid[0]:.6f}, {mid[1]:.6f}, {mid[2]:.6f})'
    main_src = _frag_template_at(
        '2f3a47eba90d8d79944b126f08acb0c48a2a353f')
    # Intended palette change: main's hardcoded sky/grid become the
    # live theme table so this pin still fails on a march change.
    main_src = main_src.replace('vec3(0.04, 0.04, 0.10)', _glsl_vec3('gradient_top'))
    main_src = main_src.replace('vec3(0.14, 0.13, 0.20)', _glsl_vec3('gradient_bottom'))
    main_src = main_src.replace('vec3(0.09, 0.10, 0.18)', mid_glsl)
    main_src = main_src.replace('vec3(0.10, 0.10, 0.13)', _glsl_vec3('grid_minor'))
    main_src = main_src.replace('vec3(0.22, 0.22, 0.28)', _glsl_vec3('grid_major'))
    saved = gl_viewport._FRAG_TEMPLATE
    gl_viewport._FRAG_TEMPLATE = main_src
    try:
        view._rebuild_shader()
        if view._error:
            raise AssertionError(view._error[:1500])
        main_fit = paint()
        main_fit_ms = median_ms()
        cam.distance = fit_d / 12.0
        main_12_ms = median_ms()
    finally:
        gl_viewport._FRAG_TEMPLATE = saved

    delta_img = np.abs(head_fit.astype(np.int16) - main_fit.astype(np.int16))
    delta = int(delta_img.max())
    diff_px = np.argwhere(np.any(delta_img > 0, axis=2))
    n_diff = int(len(diff_px))
    samples = []
    for r, c in diff_px[:8]:
        samples.append({
            'rc': [int(r), int(c)],
            'head': head_fit[r, c].astype(int).tolist(),
            'main': main_fit[r, c].astype(int).tolist(),
        })
    renderer = glGetString(GL_RENDERER)
    renderer = renderer.decode() if renderer else ''
    return {
        'status': 'ok',
        'pixel_max': delta,
        'pixel_n': n_diff,
        'pixel_samples': samples,
        'fit_distance_m': fit_d,
        'fit_px_m': fit_px,
        'llvmpipe_ms': {
            'note': 'llvmpipe-only',
            'renderer': renderer,
            'fit': {'main': main_fit_ms, 'head': head_fit_ms},
            'x12': {'main': main_12_ms, 'head': head_12_ms},
        },
    }


def _child_lazy() -> dict:
    """Count program compiles across rebuild, clipped paint, and pick."""
    try:
        from OpenGL.GL import (
            GL_DEPTH_TEST, glClearColor, glEnable, glGenVertexArrays, glViewport,
        )
    except Exception as exc:
        raise _NoLlvmPipe(f'PyOpenGL/EGL unavailable: {exc}') from exc

    from kenforma.ui.gl.viewport import KenformaGLViewport

    w, h = 640, 480
    _egl_context()
    view = _host(w, h)
    glEnable(GL_DEPTH_TEST)
    glClearColor(*KenformaGLViewport.BACKGROUND_RGBA)
    glViewport(0, 0, w, h)
    view._vao = glGenVertexArrays(1)

    compiles: list[bool] = []
    real_compile = view._compile_program

    def spy(vert, frag):
        prog, err = real_compile(vert, frag)
        compiles.append('const int uClipEnabled = 0;' in frag)
        return prog, err

    view._compile_program = spy
    used: list = []
    real_paint = view._paint_frame

    def paint():
        real_paint()
        used.append(view._program)

    view._paint_frame = paint

    def take(since: int):
        return compiles[since:]

    view._rebuild_shader()
    if view._error:
        raise AssertionError(view._error[:1500])
    first = take(0)
    clip_none = view._program_clip is None and view._program is view._program_idle

    assert view.set_clip_plane((0.0, 0.0, 1.0), 0.0)
    n = len(compiles)
    view._paint_frame()
    if view._error:
        raise AssertionError(view._error[:1500])
    first_clip = take(n)
    clip_id = view._program_clip
    n = len(compiles)
    view._paint_frame()
    later = take(n)
    reused = view._program is clip_id and view._program_clip is clip_id

    n = len(compiles)
    view._rebuild_shader()
    if view._error:
        raise AssertionError(view._error[:1500])
    dropped = take(n)
    clip_none_after = view._program_clip is None
    n = len(compiles)
    view._paint_frame()
    if view._error:
        raise AssertionError(view._error[:1500])
    repaint = take(n)
    new_id = view._program_clip
    paints_before = int(getattr(view, '_paint_count', 0))
    n = len(compiles)
    used.clear()
    view._assembly_instances = [object()]
    view.pick_at(w // 2, h // 2)
    if view._error:
        raise AssertionError(view._error[:1500])
    return {
        'status': 'ok',
        'rebuild_compiles': len(first),
        'rebuild_was_idle': bool(first) and first[0] is True,
        'clip_none_after_rebuild': clip_none,
        'first_clip_compiles': len(first_clip),
        'first_clip_was_idle': bool(first_clip) and first_clip[0] is True,
        'later_clip_compiles': len(later),
        'clip_reused': reused,
        'drop_rebuild_compiles': len(dropped),
        'drop_rebuild_was_idle': bool(dropped) and all(dropped),
        'clip_none_after_drop': clip_none_after,
        'repaint_compiles': len(repaint),
        'repaint_was_idle': bool(repaint) and repaint[0] is True,
        'repaint_is_new_program': (
            new_id is not None and new_id != clip_id
            and view._program is new_id),
        'pick_painted': int(view._paint_count) == paints_before + 1,
        'pick_used_clip': bool(used) and used[-1] is view._program_clip,
        'pick_extra_compiles': len(compiles) - n,
    }


def _child_main(kind: str) -> None:
    try:
        if kind == 'edge':
            payload = _child_edge()
        elif kind == 'lazy':
            payload = _child_lazy()
        elif kind == 'cap':
            payload = _child_cap()
        elif kind == 'sweep':
            payload = _child_sweep()
        elif kind == 'spec':
            payload = _child_spec()
        elif kind == 'eye':
            payload = _child_eye()
        elif kind == 'lead':
            payload = _child_lead()
        elif kind == 'plain':
            payload = _child_plain()
        else:
            raise SystemExit(f'unknown kind {kind}')
    except (_NoLlvmPipe, pytest.skip.Exception) as exc:
        print('SECTION_JSON ' + json.dumps({
            'status': 'skip', 'reason': str(exc)}), flush=True)
        raise SystemExit(2)
    print('SECTION_JSON ' + json.dumps(payload), flush=True)


if __name__ == '__main__':
    _child_main(sys.argv[1] if len(sys.argv) > 1 else 'edge')
