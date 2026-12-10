"""
Selection, highlight, and part tints as user settings.

Andrew's 2026-09-13 decision 3c shipped selection + highlight.
``selected_part`` was the leftover GPU slot: same store, same
defaults-are-today's-look rule, not a derived multi colour.
The helpers take the store as an argument so these tests never
touch the machine of whoever runs the suite.

No Qt: the store is a dict with the four methods QSettings has that
we call, so these tests never open a real settings file.
"""

from __future__ import annotations

import pytest

from kenforma.ui.emphasis import (
    DEFAULT_EMPHASIS_RGB,
    HIGHLIGHT_TINT,
    HIGHLIGHT_TINT_KEY,
    MAX_MULTI_SELECTED,
    PART_TINT,
    PART_TINT_KEY,
    SELECTION_TINT,
    SELECTION_TINT_KEY,
    apply_emphasis_settings,
    emphasis_rgb,
    format_rgb,
    load_emphasis_overrides,
    multi_emphasis_rgb,
    parse_rgb,
    store_emphasis_color,
)


class Store:
    """Enough of QSettings for the helpers."""

    def __init__(self, values=None):
        self.values = dict(values or {})

    def value(self, key, default=None):
        return self.values.get(key, default)

    def setValue(self, key, value):
        self.values[key] = value


class RecordingGL:
    def __init__(self):
        self.calls = []
        self.colors = {
            'selected_face': (0.40, 0.85, 1.00),
            'selected_part': (0.20, 0.40, 0.60),
            'hover_face': (0.55, 0.90, 1.00),
        }

    def set_emphasis_colors(self, **colors):
        self.calls.append(dict(colors))
        self.colors.update(colors)
        return dict(self.colors)


# ── Parsing ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('raw,rgb', [
    ('#66d9ff', (0x66 / 255.0, 0xd9 / 255.0, 1.0)),
    ('0.4,0.85,1', (0.4, 0.85, 1.0)),
    ((0.2, 0.3, 0.4), (0.2, 0.3, 0.4)),
    ('  0.1, 0.2, 0.3  ', (0.1, 0.2, 0.3)),
])
def test_parse_rgb_accepts_the_forms_we_store(raw, rgb):
    assert parse_rgb(raw) == pytest.approx(rgb)


@pytest.mark.parametrize('raw', [
    None, '', 'not-a-colour', '#gg0000', '#fff', '1,2',
    (1, 2), (1.5, 0.0, 0.0), '2,0,0',
])
def test_parse_rgb_refuses_garbage(raw):
    """A corrupt ini must not take the shader down with it."""
    assert parse_rgb(raw) is None


def test_format_rgb_round_trips_todays_defaults():
    for rgb in DEFAULT_EMPHASIS_RGB.values():
        assert parse_rgb(format_rgb(rgb)) == pytest.approx(rgb)


# ── Defaults ──────────────────────────────────────────────────────────────────

def test_the_defaults_are_todays_look():
    """Pinned against the GPU widget so the two copies cannot drift."""
    from kenforma.ui.gl.viewport import KenformaGLViewport
    shipped = KenformaGLViewport.DEFAULT_EMPHASIS_COLORS
    assert DEFAULT_EMPHASIS_RGB[SELECTION_TINT] == shipped['selected_face']
    assert DEFAULT_EMPHASIS_RGB[HIGHLIGHT_TINT] == shipped['hover_face']
    assert DEFAULT_EMPHASIS_RGB[PART_TINT] == shipped['selected_part']
    assert set(DEFAULT_EMPHASIS_RGB) == set(shipped)


def test_multi_tint_is_derived_from_the_selection_tint():
    """A box of many parts does not invent a fourth picker, and it
    does not reuse hover. Part tint is a stored setting, not this
    derived pair."""
    face = DEFAULT_EMPHASIS_RGB[SELECTION_TINT]
    hover = DEFAULT_EMPHASIS_RGB[HIGHLIGHT_TINT]
    derived = multi_emphasis_rgb(face, (0.20, 0.40, 0.60))
    assert derived['multi_face'] != pytest.approx(face)
    assert derived['multi_part'] != pytest.approx(face)
    assert derived['multi_face'] != pytest.approx(hover)
    assert derived['multi_part'] != pytest.approx(hover)
    assert derived['multi_face'] != pytest.approx(derived['multi_part'])


def test_a_custom_selection_tint_owns_the_multi_tint():
    """A house-style selection colour still owns the box."""
    red = (1.0, 0.0, 0.0)
    blue = (0.0, 0.4, 1.0)
    from_red = multi_emphasis_rgb(red, (0.20, 0.40, 0.60))
    from_blue = multi_emphasis_rgb(blue, (0.20, 0.40, 0.60))
    assert from_red['multi_face'][0] > from_blue['multi_face'][0]
    assert from_red['multi_part'][0] > from_blue['multi_part'][0]


def test_a_custom_part_tint_owns_the_multi_part_tint():
    """The stored part tint pulls the derived box colours. Not a
    fourth picker, and not hover."""
    face = DEFAULT_EMPHASIS_RGB[SELECTION_TINT]
    hover = DEFAULT_EMPHASIS_RGB[HIGHLIGHT_TINT]
    navy = DEFAULT_EMPHASIS_RGB[PART_TINT]
    red_part = (1.0, 0.0, 0.0)
    from_navy = multi_emphasis_rgb(face, navy)
    from_red = multi_emphasis_rgb(face, red_part)
    assert from_red['multi_part'][0] > from_navy['multi_part'][0]
    assert from_red['multi_face'][0] > from_navy['multi_face'][0]
    assert from_red['multi_part'] != pytest.approx(hover)
    assert from_red['multi_face'] != pytest.approx(red_part)


def test_the_shader_list_cap_is_the_documented_32():
    assert MAX_MULTI_SELECTED == 32


def test_a_missing_key_is_todays_look():
    store = Store()
    assert emphasis_rgb(store, SELECTION_TINT) == \
        DEFAULT_EMPHASIS_RGB[SELECTION_TINT]
    assert emphasis_rgb(store, HIGHLIGHT_TINT) == \
        DEFAULT_EMPHASIS_RGB[HIGHLIGHT_TINT]
    assert emphasis_rgb(store, PART_TINT) == \
        DEFAULT_EMPHASIS_RGB[PART_TINT]


def test_a_missing_key_is_not_an_override():
    """So set_emphasis_colors is not called for colours nobody set."""
    assert load_emphasis_overrides(Store()) == {}


def test_no_store_at_all_is_todays_look():
    assert emphasis_rgb(None, SELECTION_TINT) == \
        DEFAULT_EMPHASIS_RGB[SELECTION_TINT]
    assert load_emphasis_overrides(None) == {}


# ── Store and apply ───────────────────────────────────────────────────────────

def test_a_stored_tint_is_read_back():
    store = Store()
    store_emphasis_color(store, SELECTION_TINT, (0.1, 0.2, 0.3))
    assert emphasis_rgb(store, SELECTION_TINT) == pytest.approx((0.1, 0.2, 0.3))
    assert SELECTION_TINT_KEY in store.values


def test_one_stored_tint_does_not_invent_the_other():
    store = Store()
    store_emphasis_color(store, HIGHLIGHT_TINT, (1.0, 0.0, 0.0))
    overrides = load_emphasis_overrides(store)
    assert set(overrides) == {HIGHLIGHT_TINT}
    assert overrides[HIGHLIGHT_TINT] == pytest.approx((1.0, 0.0, 0.0))


def test_apply_pushes_only_what_is_stored():
    store = Store()
    store_emphasis_color(store, SELECTION_TINT, (0.0, 1.0, 0.0))
    gl = RecordingGL()
    applied = apply_emphasis_settings(gl, store)
    assert list(applied) == [SELECTION_TINT]
    assert applied[SELECTION_TINT] == pytest.approx((0.0, 1.0, 0.0))
    assert len(gl.calls) == 1
    assert set(gl.calls[0]) == {SELECTION_TINT}
    assert gl.calls[0][SELECTION_TINT] == pytest.approx((0.0, 1.0, 0.0))
    assert gl.colors['hover_face'] == (0.55, 0.90, 1.00)
    assert gl.colors['selected_part'] == (0.20, 0.40, 0.60)


def test_apply_with_no_overrides_does_not_touch_the_widget():
    gl = RecordingGL()
    assert apply_emphasis_settings(gl, Store()) == {}
    assert gl.calls == []


def test_apply_with_no_store_does_not_touch_the_widget():
    gl = RecordingGL()
    assert apply_emphasis_settings(gl, None) == {}
    assert gl.calls == []


def test_a_corrupt_stored_value_falls_back_to_the_default():
    store = Store({SELECTION_TINT_KEY: 'nope', HIGHLIGHT_TINT_KEY: '0.1,0.2,0.3'})
    assert emphasis_rgb(store, SELECTION_TINT) == \
        DEFAULT_EMPHASIS_RGB[SELECTION_TINT]
    overrides = load_emphasis_overrides(store)
    assert list(overrides) == [HIGHLIGHT_TINT]
    assert overrides[HIGHLIGHT_TINT] == pytest.approx((0.1, 0.2, 0.3))


def test_a_stored_part_tint_is_read_back():
    store = Store()
    store_emphasis_color(store, PART_TINT, (0.8, 0.1, 0.2))
    assert emphasis_rgb(store, PART_TINT) == pytest.approx((0.8, 0.1, 0.2))
    assert PART_TINT_KEY in store.values


def test_one_stored_part_tint_does_not_invent_the_others():
    store = Store()
    store_emphasis_color(store, PART_TINT, (0.0, 0.0, 1.0))
    overrides = load_emphasis_overrides(store)
    assert set(overrides) == {PART_TINT}
    assert overrides[PART_TINT] == pytest.approx((0.0, 0.0, 1.0))


def test_apply_pushes_a_stored_part_tint():
    store = Store()
    store_emphasis_color(store, PART_TINT, (1.0, 0.5, 0.0))
    gl = RecordingGL()
    applied = apply_emphasis_settings(gl, store)
    assert list(applied) == [PART_TINT]
    assert applied[PART_TINT] == pytest.approx((1.0, 0.5, 0.0))
    assert set(gl.calls[0]) == {PART_TINT}
    assert gl.colors['selected_face'] == (0.40, 0.85, 1.00)
    assert gl.colors['hover_face'] == (0.55, 0.90, 1.00)


def test_a_derived_multi_tint_is_not_a_setting():
    """Multi-face / multi-part stay derived. Not a fourth picker."""
    with pytest.raises(ValueError, match='unknown emphasis tint'):
        store_emphasis_color(Store(), 'multi_face', (1, 1, 1))


def test_an_unknown_name_is_refused():
    with pytest.raises(ValueError, match='unknown emphasis tint'):
        store_emphasis_color(Store(), 'rainbow', (1, 1, 1))


def test_a_bad_rgb_is_refused_on_write():
    with pytest.raises(ValueError, match='rgb triple'):
        store_emphasis_color(Store(), SELECTION_TINT, 'red')
