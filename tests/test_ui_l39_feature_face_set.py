"""A feature-tree pick lights the feature's faces (l39_260, #4256 FU(b) slice 2).

Slice 1 (#4265) gave the GL widget ``set_highlight_faces``; nothing
called it, so a feature pick still showed no tint. Here
``share_tree_pick`` sends every ACTIVE named face the feature created
(``NamedFace.created_by``) in a part run. Lead 2 rulings on l39_252:
cap 16 (the widget's), assembly tints only an owning instance and
nothing when none resolves, same colour as a face pick. UXC condition:
hover stays distinct on a lit set face.

Also the #4265 review follow-ups: GPU M1 / UI FU-1 (changing instance
drops the set), UI FU-2 (part-run clear drops the set), UI FU-3
(unplaceable fallbacks go back to whole-instance), and a text pin that
the shader re-applies hover on top of a lit set face. The pixel half is
``tests/test_ui_l39_feature_face_set_display.py`` (xvfb real GL).

UXC on D4 (Lead 2): (3) a hovered lone pick gets no hover mix, pinned
on the shader branch; (1)(2) the mix formulas evaluated in Python on
both palettes' theme colours.

No Qt: the window is a bare host and the widget borrows the real
methods, as tests/test_gpu_face_highlight_set.py does.
"""

from __future__ import annotations

import re
from types import SimpleNamespace

import numpy as np
import pytest

from kenforma.gpu.face_highlight import HighlightFace, KIND_PLANE
from kenforma.ui.gl.shaders import _FRAG_TEMPLATE, _MATERIAL_PRESETS
from kenforma.ui.gl.viewport import KenformaGLViewport
from kenforma.ui.theme import PALETTE_A, PALETTE_B, default_face_albedo, emphasis_rgb
from kenforma.ui.tree_pick_selection import share_tree_pick


def _face(ident, created_by):
    return SimpleNamespace(identifier=ident, created_by=created_by)


PART_FACES = (
    _face('Block.bottom', 'Block'), _face('Block.side_0', 'Block'),
    _face('Block.top', 'Block'),
    _face('Block.top.side_0.fillet', 'TopRound'),
    _face('Block.top.side_1.fillet', 'TopRound'),
)


class _Part:
    name = 'filleted_block'

    def __init__(self, faces=PART_FACES, boom=False):
        self._faces, self._boom = faces, boom

    def named_faces(self):
        if self._boom:
            raise RuntimeError('cannot derive faces')
        return list(self._faces)


class _GL:
    """Records the calls a tree pick makes, and whether signals were blocked."""

    def __init__(self, lit=None):
        self.calls, self._blocked, self._lit = [], False, lit

    def blockSignals(self, on):
        was, self._blocked = self._blocked, bool(on)
        return was

    def set_selected_instance(self, idx):
        self.calls.append(('select', idx, self._blocked))

    def set_highlight_faces(self, idx, faces):
        self.calls.append(('faces', idx, tuple(faces), self._blocked))
        return len(faces) if self._lit is None else self._lit


def _window(gl, *, part=_Part(), assembly=None):
    w = SimpleNamespace(
        selection=None, instance_selection=None,
        _selected_instance_name='', _selected_face_identifier='',
        _last_part=part, _mate_result=SimpleNamespace(assembly=assembly),
        _statusbar=SimpleNamespace(show_message=lambda *_: None))
    w._gl = lambda: gl
    return w


# -- the caller ---------------------------------------------------------------

def test_a_part_run_feature_pick_lights_the_features_own_faces_in_order():
    gl = _GL()
    share_tree_pick(_window(gl), 'TopRound', feature=True)
    assert gl.calls == [('faces', None, (
        'Block.top.side_0.fillet', 'Block.top.side_1.fillet'), True)]
    assert gl._blocked is False


def test_another_features_faces_are_not_lit():
    gl = _GL()
    share_tree_pick(_window(gl), 'Block', feature=True)
    assert gl.calls[0][2] == ('Block.bottom', 'Block.side_0', 'Block.top')


def test_nothing_placeable_drops_the_tint_rather_than_tint_the_part():
    gl = _GL(lit=0)
    share_tree_pick(_window(gl), 'Block', feature=True)
    assert [c[0] for c in gl.calls] == ['faces', 'select']
    assert gl.calls[-1] == ('select', -1, True)


@pytest.mark.parametrize('name', ['block_profile', 'NoSuchFeature'])
def test_a_feature_with_no_faces_tints_nothing(name):
    gl = _GL()
    share_tree_pick(_window(gl), name, feature=True)
    assert gl.calls == [('select', -1, True)]


def test_faces_that_cannot_be_listed_tint_nothing():
    gl = _GL()
    share_tree_pick(_window(gl, part=_Part(boom=True)), 'Block', feature=True)
    assert gl.calls == [('select', -1, True)]


def test_an_assembly_run_feature_pick_tints_nothing():
    gl = _GL()
    share_tree_pick(_window(gl, assembly=object()), 'Block', feature=True)
    assert gl.calls == [('select', -1, True)]


def test_a_widget_without_the_set_api_keeps_the_old_drop():
    gl = _GL()
    gl.set_highlight_faces = None
    share_tree_pick(_window(gl), 'Block', feature=True)
    assert gl.calls == [('select', -1, True)]


def test_an_instance_row_is_unchanged():
    gl = _GL()
    w = _window(gl, assembly=SimpleNamespace(
        instances=[SimpleNamespace(name='a'), SimpleNamespace(name='b')]))
    w._selected_instance_name = 'b'
    share_tree_pick(w, 'b', feature=False)
    assert gl.calls == [('select', 1, True)]


class _PartWithInactive(_Part):
    """``named_faces`` is ACTIVE only; ``all_named_faces`` adds a ghost."""

    def all_named_faces(self):
        return [*self._faces, _face('Block.ghost', 'Block')]


def test_an_inactive_face_of_the_feature_is_not_lit():
    # #4274 UXC LOW (M5b): only ACTIVE faces, even when the part also
    # lists inactive ones.
    gl = _GL()
    share_tree_pick(_window(gl, part=_PartWithInactive()), 'Block',
                    feature=True)
    assert gl.calls[0][2] == ('Block.bottom', 'Block.side_0', 'Block.top')


def test_an_instance_row_named_like_a_feature_lights_no_faces():
    # #4274 UI FU-1: only a FEATURE row lights a face set. An instance
    # row in a part run whose name matches a feature's created_by keeps
    # the old whole-instance path.
    gl = _GL()
    share_tree_pick(_window(gl), 'Block', feature=False)
    assert [c[0] for c in gl.calls] == ['select']


def _said(gl, *, faces, lit):
    said = []
    w = _window(gl, part=_Part(faces=faces))
    w._statusbar = SimpleNamespace(show_message=said.append)
    gl._lit = lit
    share_tree_pick(w, 'Pocket', feature=True)
    return said


_POCKET = tuple(_face(f'Block.pocket_{k}', 'Pocket') for k in range(20))


def test_a_capped_feature_says_how_many_faces_are_lit():
    # #4274 UXC LOW: 20 faces, the widget lights 16.
    said = _said(_GL(), faces=_POCKET, lit=16)
    assert said[-1] == 'Selected: Pocket (showing 16 of 20 faces)'


def test_a_wholly_lit_feature_says_only_its_name():
    said = _said(_GL(), faces=_POCKET[:3], lit=3)
    assert said == ['Selected: Pocket']


def test_a_feature_with_nothing_lit_says_only_its_name():
    said = _said(_GL(), faces=_POCKET[:3], lit=0)
    assert said == ['Selected: Pocket']


# -- the widget (#4265 review follow-ups) -------------------------------------

_BAD = 'Nope.face'


def _plane(z):
    return HighlightFace(KIND_PLANE, (0.0, 0.0, z), (0.0, 0.0, 1.0))


class _View:
    set_selected_instance = KenformaGLViewport.set_selected_instance
    set_highlight_faces = KenformaGLViewport.set_highlight_faces
    set_highlight_face = KenformaGLViewport.set_highlight_face
    clear_highlight_face = KenformaGLViewport.clear_highlight_face
    highlight_faces = KenformaGLViewport.highlight_faces
    highlight_face = KenformaGLViewport.highlight_face
    _resolve_face = KenformaGLViewport._resolve_face
    _instance_at = KenformaGLViewport._instance_at

    def __init__(self, *, instances=2, part_run=False):
        self._highlight_face = None
        self._highlight_faces = ()
        self._hover_face = None
        self._selected_instance = -1
        self._assembly_instances = [] if part_run else [
            SimpleNamespace(name=f'i{k}', transform=None)
            for k in range(instances)]
        self._part_ref = SimpleNamespace(name='p') if part_run else None
        self.updates = 0

    def _face_attrs(self, instance_idx, identifier):
        return None  # every identifier is unplaceable

    def update(self):
        self.updates += 1


def test_m1_selecting_another_instance_drops_the_set():
    v = _View()
    a, b = _plane(0.001), _plane(0.002)
    assert v.set_highlight_faces(0, [a, b]) == 2
    v.set_selected_instance(1)
    assert v.highlight_faces() == ()
    assert v.highlight_face() is None


def test_m1_reselecting_the_same_instance_keeps_the_set():
    v = _View()
    a = _plane(0.001)
    v.set_highlight_faces(0, [a])
    v.set_selected_instance(0)
    assert v.highlight_faces() == (a,)


def test_fu2_part_run_clear_drops_the_set_and_deselects():
    v = _View(part_run=True)
    v.set_highlight_faces(None, [_plane(0.001)])
    assert v._selected_instance == 0
    v.clear_highlight_face()
    assert v.highlight_faces() == ()
    assert v._selected_instance == -1


def test_fu2_part_run_clear_with_nothing_selected_still_drops_the_set():
    v = _View(part_run=True)
    v._highlight_faces = (_plane(0.001),)
    before = v.updates
    v.clear_highlight_face()
    assert v.highlight_faces() == ()
    assert v.updates == before + 1


def test_fu3_an_unplaceable_set_after_one_face_falls_back_to_whole_instance():
    v = _View()
    assert v.set_highlight_face(1, _plane(0.001)) is True
    assert v.set_highlight_faces(1, [_BAD]) == 0
    assert v.highlight_face() is None
    assert v.highlight_faces() == ()
    assert v._selected_instance == 1


def test_fu3_an_unplaceable_face_over_a_lit_set_falls_back_to_whole_instance():
    v = _View()
    v.set_highlight_faces(1, [_plane(0.001), _plane(0.002)])
    assert v.set_highlight_face(1, _BAD) is False
    assert v.highlight_faces() == ()
    assert v.highlight_face() is None
    assert v._selected_instance == 1


# -- the shader: hover stays distinct on a lit set face (UXC) ------------------

def _opaque_emphasis() -> str:
    start = _FRAG_TEMPLATE.index('// Level 3: pre-selection.')
    end = _FRAG_TEMPLATE.index('// Display transform, shared with lit faces.')
    return _FRAG_TEMPLATE[start:end]


def _glsl_mix(x, y, a):
    return x * (1.0 - a) + y * a


_GATE = re.compile(
    r'if \(uHighlightSetCount > 0 && onSelected\s+'
    r'&& onHoveredFace\(p1\) && onHighlightedFace\(p1\)\) \{')


def test_hover_is_reapplied_after_the_selection_on_a_lit_set_face():
    block = _opaque_emphasis()
    sel = block.index('} else if (onSelected) {')
    m = _GATE.search(block)
    assert m is not None, 'no hover re-apply on a lit set face'
    body = block[m.end():].split('}')[0]
    assert re.search(r'col \+= uHoverFaceColor \* rim \* [\d.]+;', body), (
        'the re-apply is not rim-weighted (#4274 UXC F1)')
    assert re.search(
        r'col = mix\(col, col \* [\d.]+ \+ uHoverFaceColor \* [\d.]+, '
        r'[\d.]+\);', body)
    assert m.start() > sel, 'the re-apply must follow the selection tint'


def test_the_reapply_is_the_level3_hover_mix_plus_a_rim_term():
    """D4 (ruled on #4274): the same Level-3 mix as unselected hover, so
    hover reads the same on and off a set; the rim term is extra."""
    params = _opaque_mix_params()
    assert params['d4'] == params['hover']
    assert params['d4_rim'] > 0


def test_the_reapply_is_gated_on_the_selected_instance():
    """#4274 GPU L1: the set and hover tests are world-space distances,
    so without ``onSelected`` a flush face of another instance within
    ``uHighlightTol`` of a set face would be re-mixed."""
    assert _GATE.search(_opaque_emphasis()) is not None


def test_hover_runs_once_before_and_once_after_the_selection():
    block = _opaque_emphasis()
    first = block.index('if (onHoveredFace(p1)) {')
    assert first < block.index('} else if (onSelected) {')
    hover_mix = r'col = mix\(col, col \* [\d.]+ \+ uHoverFaceColor'
    assert len(re.findall(hover_mix, block)) == 2


# -- UXC (1)(2) on the display path; (3) branch structure ----------------------
#
# #4274 UXC F1: the first pins scored pre-tonemap luma from unlit albedo
# with the kind-0 part mix. These score what reaches the screen: a lit
# base, hover, the Level-2 part mix and Level-1 face (what a set takes:
# its first face is uploaded into the selected slot, so uHighlightKind is
# not 0), the D4 re-apply, then vignette (centre and a corner), ACES and
# gamma, all read from the shader text. Colour difference is CIE76 ΔE in
# Lab. Lead 2 on E1: min ratio ≥ 0.5, max ≤ 2.5, share 1.0, condition-(2)
# gap > 0.1 ΔE, silhouette display < 0.98 in a channel, light and dark
# bases as well as the theme albedo.


def _floats(pattern, text, what):
    m = re.search(pattern, text)
    assert m, f'no {what} in the shader'
    return tuple(float(x) for x in m.groups())


_MIX = r'col = mix\(col, col \* ([\d.]+) \+ {} \* ([\d.]+), ([\d.]+)\);'


def _opaque_mix_params():
    """Every mix number the scored path uses, read from the shader text.

    A shader edit that changes a coefficient changes the score rather
    than leaving a stale formula passing.
    """
    block = _opaque_emphasis()
    level2 = block.split('// Level 2: the whole part')[1]
    face_arm = block.split('Level 1: the picked face')[1]
    m = _GATE.search(block)
    assert m, 'no D4 gate'
    d4 = block[m.end():].split('}')[0]
    aces = _FRAG_TEMPLATE.split('vec3 aces(vec3 x) {')[1].split('}')[0]
    return {
        'hover': _floats(_MIX.format('uHoverFaceColor'), block, 'hover mix'),
        'part': _floats(_MIX.format('uSelPartColor'), level2, 'Level-2 mix'),
        'rim_k': _floats(r'col \+= uSelFaceColor \* rim \* ([\d.]+);',
                         face_arm, 'Level-1 rim')[0],
        'face': _floats(_MIX.format('uSelFaceColor'), face_arm,
                        'Level-1 mix'),
        'd4_rim': _floats(r'col \+= uHoverFaceColor \* rim \* ([\d.]+);',
                          d4, 'D4 rim')[0],
        'd4': _floats(_MIX.format('uHoverFaceColor'), d4, 'D4 mix'),
        'rim_pow': _floats(r'rim = pow\(rim, ([\d.]+)\);', _FRAG_TEMPLATE,
                           'rim power')[0],
        'aces': _floats(
            r'a = ([\d.]+), b = ([\d.]+), c = ([\d.]+), d = ([\d.]+), '
            r'e = ([\d.]+);', aces, 'ACES constants'),
        'gamma': _floats(r'pow\(max\(col, 0\.0\), vec3\(1\.0 / ([\d.]+)\)\)',
                         _FRAG_TEMPLATE, 'display gamma')[0],
        'vig_k': _floats(r'dot\(uv \* ([\d.]+), uv \* ([\d.]+)\)',
                         _FRAG_TEMPLATE, 'vignette')[0],
    }


def _hover_mix(col, hover_rgb, mix3):
    k_col, k_hover, amt = mix3
    return _glsl_mix(col, col * k_col + hover_rgb * k_hover, amt)


def _select_lit_face(col, sel_part, sel_face, rim, params):
    k_col, k_part, amt = params['part']
    col = _glsl_mix(col, col * k_col + sel_part * k_part, amt)
    col = col + sel_face * rim * params['rim_k']
    k_col, k_face, amt = params['face']
    return _glsl_mix(col, col * k_col + sel_face * k_face, amt)


def _vig(uv, params):
    k = params['vig_k']
    vig = 1.0 - ((uv[0] * k) ** 2 + (uv[1] * k) ** 2)
    return vig * vig


def _display(col, params, vig=1.0):
    col = np.asarray(col, dtype=float) * vig
    a, b, c, d, e = params['aces']
    x = np.clip((col * (a * col + b)) / (col * (c * col + d) + e), 0.0, 1.0)
    return np.power(np.maximum(x, 0.0), 1.0 / params['gamma'])


_XYZ = np.array([[0.4124, 0.3576, 0.1805],
                 [0.2126, 0.7152, 0.0722],
                 [0.0193, 0.1192, 0.9505]])
_WHITE = np.array([0.95047, 1.0, 1.08883])


def _lab(rgb):
    xyz = (_XYZ @ np.power(rgb, 2.2)) / _WHITE
    eps = (6.0 / 29.0) ** 3
    f = np.where(xyz > eps, np.cbrt(xyz),
                 xyz / (3.0 * (6.0 / 29.0) ** 2) + 4.0 / 29.0)
    return np.array([116.0 * f[1] - 16.0, 500.0 * (f[0] - f[1]),
                     200.0 * (f[1] - f[2])])


def _delta_e(x, y, params, vig=1.0):
    return float(np.linalg.norm(
        _lab(_display(x, params, vig)) - _lab(_display(y, params, vig))))


#: n·v from face-on to silhouette, headlight (N·L = n·v); 0.2 is in it.
_DOTS = np.round(np.linspace(1.0, 0.0, 21), 6)
_CENTRE_UV = (0.0, 0.0)
# Square viewport corner: uv = (gl_FragCoord - res/2) / res.y.
_CORNER_UV = (0.5, 0.5)


def _base_albedos(theme):
    return (
        ('theme', np.array(default_face_albedo(theme), dtype=float)),
        ('nylon', np.array(_MATERIAL_PRESETS['nylon'][0], dtype=float)),
        ('anodized_black',
         np.array(_MATERIAL_PRESETS['anodized_black'][0], dtype=float)),
    )


def _uvs():
    return (('centre', _CENTRE_UV), ('corner', _CORNER_UV))


def _lit_path(theme, params, *, albedo, dot):
    colors = emphasis_rgb(theme)
    hover = np.array(colors['hover_face'], dtype=float)
    sel_face = np.array(colors['selected_face'], dtype=float)
    sel_part = np.array(colors['selected_part'], dtype=float)
    rim = (1.0 - abs(dot)) ** params['rim_pow']
    base = albedo * (0.22 + 1.15 * max(dot, 0.0))
    unsel = _hover_mix(base, hover, params['hover'])
    unhovered = _select_lit_face(base, sel_part, sel_face, rim, params)
    hovered = _select_lit_face(
        _hover_mix(base, hover, params['hover']),
        sel_part, sel_face, rim, params)
    hovered = hovered + hover * rim * params['d4_rim']
    hovered = _hover_mix(hovered, hover, params['d4'])
    return base, unsel, unhovered, hovered


def _display_rows(theme, params, *, albedo=None, uv=_CENTRE_UV):
    """Per incidence: unselected-hover ΔE, on-set hover ΔE, and the
    hovered and un-hovered set faces' ΔE from the plain lit face.

    The lit base is a Lambert stand-in for ``shadeHit``
    (``albedo * (0.22 + 1.15 N·L)``), as #4274 UXC used.
    """
    if albedo is None:
        albedo = np.array(default_face_albedo(theme), dtype=float)
    vig = _vig(uv, params)
    rows = []
    for dot in _DOTS:
        base, unsel, unhovered, hovered = _lit_path(
            theme, params, albedo=albedo, dot=dot)
        rows.append((_delta_e(unsel, base, params, vig),
                     _delta_e(hovered, unhovered, params, vig),
                     _delta_e(hovered, base, params, vig),
                     _delta_e(unhovered, base, params, vig)))
    return np.array(rows)


def _hovered_display_rgb(theme, params, *, albedo, uv, dot):
    _base, _unsel, _unhovered, hovered = _lit_path(
        theme, params, albedo=albedo, dot=dot)
    return _display(hovered, params, _vig(uv, params))


def test_uxc3_a_hovered_lone_pick_gets_no_hover_mix():
    """Condition (3): a single picked face is not re-tinted as hover.

    Hover runs first; selection paints on top so a lone pick reads as
    the selected face. The re-apply after selection is gated on
    ``uHighlightSetCount > 0``, which a single pick does not set.
    """
    block = _opaque_emphasis()
    sel = block.index('} else if (onSelected) {')
    after = block[sel:]
    m = _GATE.search(after)
    assert m is not None
    hover_after = [h.start() for h in re.finditer(r'uHoverFaceColor', after)]
    assert hover_after and all(pos > m.start() for pos in hover_after)
    # The lone-pick path is the uHighlightKind arm, which has no hover mix.
    kind_arm = after[:m.start()]
    assert 'uHoverFaceColor' not in kind_arm
    assert 'uHighlightKind == 0' in kind_arm


@pytest.mark.parametrize('theme', [PALETTE_A, PALETTE_B],
                         ids=('futuristic_blue', 'ubuntu_purple'))
def test_uxc1_on_set_hover_reaches_half_unselected_hover_on_screen(theme):
    """Condition (1) after vignette + ACES + gamma, face-on to silhouette.

    At every incidence (grazing included) the on-set hover's ΔE is at
    least half the unselected hover's there, and every sampled pixel
    clears that floor. Lead 2 / UXC on #4277 revised (a): the 2.5 cap
    on the ratio is unreachable with (c); pin instead that on-set
    hover ΔE stays below the selection ΔE at every sample, and that
    the measured max ratio stays ≤ 6.0 as a regression guard. STOP if
    either palette, either base, or either vignette point misses.
    """
    params = _opaque_mix_params()
    for albedo_name, albedo in _base_albedos(theme):
        for uv_name, uv in _uvs():
            tag = f'{theme.label} {albedo_name} {uv_name}'
            rows = _display_rows(theme, params, albedo=albedo, uv=uv)
            unsel, onset, sel = rows[:, 0], rows[:, 1], rows[:, 3]
            assert np.all(unsel > 0), tag
            ratios = onset / unsel
            share = float(np.mean(ratios >= 0.50))
            worst = int(np.argmin(ratios))
            best = int(np.argmax(ratios))
            lo, hi = float(ratios[worst]), float(ratios[best])
            assert share >= 1.0, f'{tag}: {share:.0%} of pixels clear 50%'
            assert lo >= 0.50, (
                f'{tag}: on-set hover ΔE {onset[worst]:.3f} is '
                f'{lo:.3f} of unselected hover {unsel[worst]:.3f} '
                f'at n·v {_DOTS[worst]}, need ≥50% (max {hi:.3f} at '
                f'n·v {_DOTS[best]})')
            assert hi <= 6.0, (
                f'{tag}: on-set/plain ΔE ratio peaks at {hi:.3f} at '
                f'n·v {_DOTS[best]}, regression guard is ≤6.0')
            drowned = onset >= sel
            assert np.all(onset < sel), (
                f'{tag}: on-set hover ΔE not below selection ΔE at '
                f'n·v {_DOTS[drowned]} '
                f'(onset {onset[drowned]}, sel {sel[drowned]})')


@pytest.mark.parametrize('theme', [PALETTE_A, PALETTE_B],
                         ids=('futuristic_blue', 'ubuntu_purple'))
def test_uxc1_the_grazing_samples_are_scored(theme):
    # UXC measured the failure near N·L 0.2; keep it in the sweep.
    assert 0.2 in _DOTS and 0.0 in _DOTS
    rows = _display_rows(theme, _opaque_mix_params())
    at = int(np.where(_DOTS == 0.2)[0][0])
    assert rows[at, 1] >= 0.5 * rows[at, 0]


@pytest.mark.parametrize('theme', [PALETTE_A, PALETTE_B],
                         ids=('futuristic_blue', 'ubuntu_purple'))
def test_uxc1_hovered_silhouette_stays_below_white(theme):
    """Lead 2 on E1(b): the hovered rim must not clip to white."""
    params = _opaque_mix_params()
    for albedo_name, albedo in _base_albedos(theme):
        for uv_name, uv in _uvs():
            rgb = _hovered_display_rgb(
                theme, params, albedo=albedo, uv=uv, dot=0.0)
            assert float(np.min(rgb)) < 0.98, (
                f'{theme.label} {albedo_name} {uv_name}: silhouette '
                f'display {rgb} clips to white')


@pytest.mark.parametrize('theme', [PALETTE_A, PALETTE_B],
                         ids=('futuristic_blue', 'ubuntu_purple'))
def test_uxc2_hovered_set_face_still_reads_as_selected_on_screen(theme):
    """Condition (2): on screen, a hovered set face is farther (ΔE)
    from the plain lit face than the un-hovered selected face, by
    more than 0.1 (Lead 2: so rim factor 1.6 fails on purpose)."""
    params = _opaque_mix_params()
    for albedo_name, albedo in _base_albedos(theme):
        for uv_name, uv in _uvs():
            tag = f'{theme.label} {albedo_name} {uv_name}'
            rows = _display_rows(theme, params, albedo=albedo, uv=uv)
            d_hover, d_sel = rows[:, 2], rows[:, 3]
            gap = d_hover - d_sel
            assert np.all(gap > 0.1), (
                f'{tag}: hovered set face not >0.1 ΔE farther from '
                f'base than the selected face at n·v '
                f'{_DOTS[gap <= 0.1]}')
