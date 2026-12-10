"""Adaptive interactive render-scale controller.

Pure: no GL context, no Qt, no castle file. The viewport feeds
this class measured frame times; these tests drive it directly.
"""

from __future__ import annotations

import random

import pytest

from kenforma.ui.gl.adaptive_scale import (
    DEFAULT_INTERACTION_SCALE_ENABLED,
    DEFAULT_SCALE_FLOOR,
    DEFAULT_SCALE_STEPS,
    DEFAULT_TARGET_FRAME_MS,
    DROP_RATIO,
    DWELL_FRAMES,
    EFFECTS_ON_COST_RATIO,
    INTERACTION_SCALE_ENABLED_KEY,
    RISE_RATIO,
    SCALE_FLOOR_KEY,
    TARGET_FRAME_MS_KEY,
    InteractionScaleController,
    allowed_scale_steps,
    apply_interaction_scale_settings,
    cached_interaction_scale_settings,
    clamp_scale_floor,
    clamp_target_ms,
    coerce_interaction_scale_enabled,
    load_interaction_scale_enabled,
    load_interaction_scale_settings,
)


TARGET = DEFAULT_TARGET_FRAME_MS
FLOOR = DEFAULT_SCALE_FLOOR
SLOW = 40.0
FAST = 8.0
# Inside the hysteresis band: above rise, below drop.
BORDERLINE = (
    TARGET * 0.95,
    TARGET * 1.10,
    TARGET * 0.98,
    TARGET * 1.08,
    TARGET * 1.02,
    TARGET * 0.92,
)


class Store:
    """Enough of QSettings for the helpers."""

    def __init__(self, values=None):
        self.values = dict(values or {})

    def value(self, key, default=None):
        return self.values.get(key, default)

    def setValue(self, key, value):
        self.values[key] = value


def _drive(ctrl, samples, **observe_kw):
    scales = []
    for sample in samples:
        scales.append(ctrl.observe(sample, **observe_kw))
    return scales


def _hold_slow(ctrl, rungs: int = 3):
    """Enough slow samples to walk ``rungs`` dwells toward the floor."""
    return _drive(ctrl, [SLOW] * (DWELL_FRAMES * int(rungs)))


class TestConstants:
    def test_defaults_are_sixty_fps_and_soft_floor(self):
        assert TARGET == pytest.approx(1000.0 / 60.0)
        assert FLOOR == 0.65
        assert DEFAULT_SCALE_STEPS == (1.0, 0.85, 0.75, 0.65)
        assert DWELL_FRAMES == 8
        assert DROP_RATIO > 1.0
        assert RISE_RATIO < 1.0
        assert RISE_RATIO < DROP_RATIO
        assert DEFAULT_INTERACTION_SCALE_ENABLED is True
        assert INTERACTION_SCALE_ENABLED_KEY == 'adaptiveInteractionScale'
        assert EFFECTS_ON_COST_RATIO == 0.5

    def test_allowed_steps_include_a_custom_floor(self):
        assert allowed_scale_steps(0.65) == (1.0, 0.85, 0.75, 0.65)
        assert allowed_scale_steps(0.70) == (1.0, 0.85, 0.75, 0.70)
        assert allowed_scale_steps(0.90) == (1.0, 0.90)
        assert allowed_scale_steps(1.0) == (1.0,)

    def test_clamp_rejects_junk(self):
        assert clamp_scale_floor('nope') == FLOOR
        assert clamp_scale_floor(float('nan')) == FLOOR
        assert clamp_scale_floor(0.01) == 0.5
        assert clamp_target_ms(-4) == 5.0
        assert clamp_target_ms(400) == 100.0


class TestSettings:
    def test_missing_store_is_the_default(self):
        assert load_interaction_scale_settings(None) == (TARGET, FLOOR)
        assert load_interaction_scale_settings(Store()) == (TARGET, FLOOR)

    def test_store_overrides_are_clamped(self):
        store = Store({
            TARGET_FRAME_MS_KEY: '20',
            SCALE_FLOOR_KEY: '0.7',
        })
        assert load_interaction_scale_settings(store) == (20.0, 0.7)
        bad = Store({
            TARGET_FRAME_MS_KEY: 'nope',
            SCALE_FLOOR_KEY: '0.05',
        })
        target, floor = load_interaction_scale_settings(bad)
        assert target == pytest.approx(TARGET)
        assert floor == 0.5

    def test_apply_writes_the_live_controller(self):
        host = type('Host', (), {})()
        store = Store({
            TARGET_FRAME_MS_KEY: 20.0,
            SCALE_FLOOR_KEY: 0.7,
        })
        ctrl = apply_interaction_scale_settings(host, store)
        assert host._adaptive_scale is ctrl
        assert ctrl.target_ms == 20.0
        assert ctrl.scale_floor == 0.7
        apply_interaction_scale_settings(host, Store({
            TARGET_FRAME_MS_KEY: 16.7,
            SCALE_FLOOR_KEY: 0.65,
        }))
        assert host._adaptive_scale is ctrl
        assert ctrl.target_ms == pytest.approx(16.7)
        assert ctrl.scale_floor == 0.65
        assert ctrl.enabled is True

    def test_off_switch_defaults_on_and_reads_false(self):
        assert load_interaction_scale_enabled(None) is True
        assert load_interaction_scale_enabled(Store()) is True
        assert coerce_interaction_scale_enabled('false') is False
        assert coerce_interaction_scale_enabled('0') is False
        assert coerce_interaction_scale_enabled(False) is False
        store = Store({INTERACTION_SCALE_ENABLED_KEY: 'false'})
        assert load_interaction_scale_enabled(store) is False
        host = type('Host', (), {})()
        ctrl = apply_interaction_scale_settings(host, store)
        assert ctrl.enabled is False
        apply_interaction_scale_settings(host, Store())
        assert host._adaptive_scale is ctrl
        assert ctrl.enabled is True

    def test_settings_cache_avoids_a_second_store_read(self):
        reads = []

        class Counting(Store):
            def value(self, key, default=None):
                reads.append(key)
                return super().value(key, default)

            def fileName(self):
                return '/tmp/kenforma-settings-cache.ini'

            def organizationName(self):
                return 'Kenforma'

            def applicationName(self):
                return 'Kenforma'

        from kenforma.ui.gl import adaptive_scale as scale_mod
        scale_mod.invalidate_interaction_scale_settings_cache()
        store = Counting({INTERACTION_SCALE_ENABLED_KEY: False})
        first = cached_interaction_scale_settings(store)
        assert first[2] is False
        assert reads
        reads.clear()
        again = cached_interaction_scale_settings(Counting())
        assert again == first
        assert reads == []
        scale_mod.invalidate_interaction_scale_settings_cache()

    def test_stand_in_store_does_not_write_the_process_cache(self):
        from kenforma.ui.gl import adaptive_scale as scale_mod
        scale_mod.invalidate_interaction_scale_settings_cache()
        store = Store({INTERACTION_SCALE_ENABLED_KEY: False})
        first = cached_interaction_scale_settings(store)
        assert first[2] is False
        defaults = cached_interaction_scale_settings(None)
        assert defaults[2] is True
        scale_mod.invalidate_interaction_scale_settings_cache()


class TestController:
    def test_fast_sequence_stays_at_full_resolution(self):
        ctrl = InteractionScaleController()
        assert ctrl.begin() == 1.0
        scales = _drive(ctrl, [FAST] * 12)
        assert scales == [1.0] * 12
        assert ctrl.scale == 1.0
        assert ctrl.over_target is False

    def test_three_slow_frames_do_not_walk_to_the_floor(self):
        ctrl = InteractionScaleController()
        ctrl.begin()
        scales = _drive(ctrl, [SLOW] * 3)
        assert scales == [1.0, 1.0, 1.0]
        assert ctrl.scale == 1.0
        assert ctrl.over_target is False

    def test_slow_sequence_steps_down_one_rung_per_dwell(self):
        ctrl = InteractionScaleController()
        ctrl.begin()
        first = _drive(ctrl, [SLOW] * DWELL_FRAMES)
        assert first[:-1] == [1.0] * (DWELL_FRAMES - 1)
        assert first[-1] == 0.85
        second = _drive(ctrl, [SLOW] * DWELL_FRAMES)
        assert second[-1] == 0.75
        third = _drive(ctrl, [SLOW] * DWELL_FRAMES)
        assert third[-1] == FLOOR
        extra = _drive(ctrl, [SLOW] * DWELL_FRAMES)
        assert extra[-1] == FLOOR
        assert min(first + second + third + extra) == FLOOR
        assert ctrl.scale == FLOOR
        assert ctrl.over_target is True

    def test_alternating_fast_slow_does_not_flip_every_frame(self):
        ctrl = InteractionScaleController()
        ctrl.begin()
        pair = (25.0, 10.0)
        scales = []
        flags = []
        for sample in pair * 16:
            scales.append(ctrl.observe(sample))
            flags.append(ctrl.over_target)
        flips = sum(
            a != b for a, b in zip(scales, scales[1:]))
        assert flips == 0
        assert set(scales) == {1.0}
        assert set(flags) == {False}
        assert ctrl.scale == 1.0
        assert ctrl.over_target is False

    def test_custom_floor_is_the_lowest_rung(self):
        ctrl = InteractionScaleController(scale_floor=0.70)
        ctrl.begin()
        _hold_slow(ctrl, rungs=3)
        assert ctrl.scale == 0.70
        assert ctrl.scale >= 0.70

    def test_idle_restores_full_resolution(self):
        ctrl = InteractionScaleController()
        ctrl.begin()
        _hold_slow(ctrl, rungs=3)
        assert ctrl.scale == FLOOR
        last = ctrl.idle()
        assert last == FLOOR
        assert ctrl.scale == 1.0
        assert ctrl.interacting is False
        assert ctrl.over_target is False
        assert ctrl.observe(SLOW) == 1.0
        assert ctrl.scale == 1.0

    def test_begin_starts_one_rung_higher_than_remembered(self):
        ctrl = InteractionScaleController()
        assert ctrl.begin() == 1.0
        _hold_slow(ctrl, rungs=3)
        remembered = ctrl.idle()
        assert remembered == FLOOR
        # Floor 0.65 → next rung up is 0.75. A remembered 0.85
        # starts at 1.0. A remembered 1.0 stays 1.0.
        assert ctrl.begin(remembered=remembered) == 0.75
        assert ctrl.begin(remembered=0.85) == 1.0
        assert ctrl.begin(remembered=0.75) == 0.85
        assert ctrl.begin(remembered=1.0) == 1.0
        fresh = InteractionScaleController()
        assert fresh.begin(remembered=None) == 1.0

    def test_off_switch_pins_the_scale_at_one(self):
        ctrl = InteractionScaleController(enabled=False)
        assert ctrl.begin(remembered=FLOOR) == 1.0
        scales = _drive(ctrl, [SLOW] * (DWELL_FRAMES * 3))
        assert scales == [1.0] * len(scales)
        assert ctrl.scale == 1.0
        assert ctrl.over_target is False
        last = ctrl.idle()
        assert last == 1.0
        ctrl.enabled = True
        ctrl.begin()
        _hold_slow(ctrl, rungs=3)
        assert ctrl.scale == FLOOR
        ctrl.enabled = False
        assert ctrl.scale == 1.0
        assert ctrl.over_target is False

    def test_recovery_then_borderline_does_not_oscillate(self):
        ctrl = InteractionScaleController()
        ctrl.begin()
        _hold_slow(ctrl, rungs=3)
        assert ctrl.scale == FLOOR
        recovered = _drive(ctrl, [FAST] * (DWELL_FRAMES * 6))
        assert recovered[-1] == 1.0
        assert ctrl.scale == 1.0
        after = _drive(ctrl, BORDERLINE * 4)
        assert set(after) == {1.0}
        assert ctrl.scale == 1.0

    def test_borderline_from_rest_does_not_step(self):
        ctrl = InteractionScaleController()
        ctrl.begin()
        after = _drive(ctrl, BORDERLINE * 6)
        assert set(after) == {1.0}
        assert ctrl.scale == 1.0

    def test_hysteresis_holds_a_middle_rung(self):
        ctrl = InteractionScaleController()
        ctrl.begin()
        _drive(ctrl, [SLOW] * DWELL_FRAMES)
        assert ctrl.scale == 0.85
        held = _drive(ctrl, BORDERLINE * 4)
        assert set(held) == {0.85}
        assert ctrl.scale == 0.85

    def test_stale_rung_and_epoch_samples_are_discarded(self):
        ctrl = InteractionScaleController()
        ctrl.begin()
        epoch = ctrl.epoch
        _drive(ctrl, [SLOW] * DWELL_FRAMES, rendered_scale=1.0, epoch=epoch)
        assert ctrl.scale == 0.85
        # Painted at 1.0, arrives after the step: ignore.
        assert ctrl.observe(
            SLOW, rendered_scale=1.0, epoch=epoch) == 0.85
        assert ctrl.scale == 0.85
        # Previous gesture after begin(): ignore.
        ctrl.begin()
        assert ctrl.scale == 1.0
        assert ctrl.observe(
            SLOW, rendered_scale=1.0, epoch=epoch) == 1.0
        assert ctrl.scale == 1.0
        # Matching tag still counts toward the new dwell.
        live = ctrl.epoch
        _drive(ctrl, [SLOW] * DWELL_FRAMES, rendered_scale=1.0, epoch=live)
        assert ctrl.scale == 0.85

    def test_rise_dwell_does_not_restore_effects_while_adjusted_over_target(self):
        ctrl = InteractionScaleController(effects_on_cost_ratio=0.5)
        ctrl.begin()
        _drive(ctrl, [SLOW] * DWELL_FRAMES)
        assert ctrl.scale == 0.85
        assert ctrl.over_target is True
        # Rise the rung (ema under the rise band) without the
        # effects-on estimate clearing the target: 11 / 0.5 = 22 ms.
        _drive(ctrl, [11.0] * (DWELL_FRAMES * 3))
        assert ctrl.scale == 1.0
        assert ctrl.over_target is True

    def test_measured_k_of_one_at_22ms_restores_shadows(self):
        """UXC N4: 22 ms with true k=1.0 restores, not stuck at 0.85 off.

        The fixed 0.5 fallback treats ~15.9 ms at 0.85 as 31.8 ms of
        effects-on cost and keeps shadows off. Measuring k around
        the cut sees after/before ≈ 1.0 and restores.
        """
        ctrl = InteractionScaleController()
        ctrl.begin()
        effects = []
        scales = []
        for _ in range(80):
            cost = 22.0 * (float(ctrl.scale) ** 2)
            ctrl.observe(cost)
            effects.append(ctrl.over_target)
            scales.append(ctrl.scale)
        assert ctrl.scale == pytest.approx(0.85)
        assert ctrl.over_target is False
        assert True in effects
        first = effects.index(True)
        rest = effects[first:]
        assert False in rest
        off = rest.index(False)
        assert True not in rest[off:]

    def test_spike_on_cut_frame_does_not_stick_effects_off(self):
        """UXC HIGH: median k ignores one 80 ms sample on the cut frame."""
        ctrl = InteractionScaleController()
        ctrl.begin()
        _drive(ctrl, [22.0] * (DWELL_FRAMES - 1))
        assert ctrl.over_target is False
        ctrl.observe(80.0)
        assert ctrl.over_target is True
        for _ in range(80):
            ctrl.observe(22.0 * (float(ctrl.scale) ** 2))
        assert ctrl.over_target is False

    def test_jitter_at_22ms_k_half_has_bounded_state_changes(self):
        """UXC HIGH: ±25% jitter at 22 ms / k=0.5 stays bounded."""
        changes = []
        for seed in range(50):
            rng = random.Random(seed)
            ctrl = InteractionScaleController()
            ctrl.begin()
            last = (ctrl.over_target, ctrl.scale)
            n_changes = 0
            for _ in range(200):
                factor = 0.5 if ctrl.over_target else 1.0
                jitter = rng.uniform(0.75, 1.25)
                cost = 22.0 * (float(ctrl.scale) ** 2) * factor * jitter
                ctrl.observe(cost)
                now = (ctrl.over_target, ctrl.scale)
                if now != last:
                    n_changes += 1
                    last = now
            changes.append(n_changes)
        assert max(changes) <= 4

    @pytest.mark.parametrize('base_ms,k', (
        (22.0, 0.5),
        (22.0, 0.7),
        (30.0, 0.5),
        (30.0, 0.7),
    ))
    def test_modeled_cost_loop_does_not_oscillate(self, base_ms, k):
        """Closed loop: cost = base × scale² × (1 if effects on else k)."""
        ctrl = InteractionScaleController(effects_on_cost_ratio=k)
        ctrl.begin()
        effects = []
        scales = []
        for _ in range(80):
            factor = k if ctrl.over_target else 1.0
            cost = float(base_ms) * (float(ctrl.scale) ** 2) * factor
            ctrl.observe(cost)
            effects.append(ctrl.over_target)
            scales.append(ctrl.scale)
        assert len(set(effects[-24:])) == 1
        assert len(set(scales[-24:])) == 1
        if True in effects:
            first = effects.index(True)
            rest = effects[first:]
            if False in rest:
                off = rest.index(False)
                assert True not in rest[off:]


class TestViewportShadeMask:
    def _selected_view(self):
        from kenforma.ui.gl.shaders import SHADE_ALL
        from tests._viewport_api import _ViewportApi

        view = _ViewportApi()
        view._shade_mask = SHADE_ALL
        view._dense_paint_interacting = True
        view._assembly_materials = [object()]
        view._assembly_instances = view._assembly_materials
        view._part_ref = object()
        view._adaptive_scale = InteractionScaleController()
        view._adaptive_scale.begin()
        view._selected_instance = -1
        view._updates = 0
        view.update = lambda: setattr(view, '_updates', view._updates + 1)
        return view

    def test_fast_selected_orbit_keeps_shadows(self):
        """F2: cut first, then select cheap frames — blank status, full shadows.

        On badd6222 selected frames were dropped and the status
        stayed ``Effects reduced while navigating.``
        """
        from kenforma.ui.gl.dense_paint import DENSE_PART_EFFECTS_STATUS
        from kenforma.ui.gl.shaders import SHADE_ALL, SHADE_TRANSPARENT
        from kenforma.ui.gl.viewport import KenformaGLViewport

        view = self._selected_view()
        for _ in range(DWELL_FRAMES):
            KenformaGLViewport._note_interaction_frame(view, 22.0)
        assert KenformaGLViewport.effective_shade_mask(view) == SHADE_TRANSPARENT
        assert KenformaGLViewport.large_scene_status_text(view) == (
            DENSE_PART_EFFECTS_STATUS)
        view._selected_instance = 0
        # 8 ms settles at 16.0 vs target 16.67 with the 0.5
        # fallback; 6 ms leaves a real restore margin.
        for _ in range(40):
            KenformaGLViewport._note_interaction_frame(view, 6.0)
        assert KenformaGLViewport._has_selection_overlay(view) is True
        assert KenformaGLViewport.effective_shade_mask(view) == SHADE_ALL
        assert KenformaGLViewport.large_scene_status_text(view) == ''
        assert KenformaGLViewport.large_scene_status_text(view) != (
            DENSE_PART_EFFECTS_STATUS)

    def test_selected_midband_cost_changes_mask_at_most_once(self):
        """F1: kT < c < T with mask-dependent cost does not flicker."""
        from kenforma.ui.gl.shaders import SHADE_ALL
        from kenforma.ui.gl.viewport import KenformaGLViewport

        view = self._selected_view()
        for _ in range(DWELL_FRAMES):
            KenformaGLViewport._note_interaction_frame(view, 22.0)
        view._selected_instance = 0
        masks = []
        for _ in range(80):
            mask = KenformaGLViewport.effective_shade_mask(view)
            masks.append(mask)
            cost = 14.0 * (1.0 if mask == SHADE_ALL else 0.5)
            KenformaGLViewport._note_interaction_frame(view, cost)
        changes = sum(a != b for a, b in zip(masks, masks[1:]))
        assert changes <= 1

    def test_remembered_floor_selected_native_cuts_without_flicker(self):
        """UXC residual: remembered 0.65, 30 ms native, k=0.5 cuts ~frame 8."""
        from kenforma.ui.gl.shaders import SHADE_ALL, SHADE_TRANSPARENT
        from kenforma.ui.gl.viewport import KenformaGLViewport

        view = self._selected_view()
        view._adaptive_scale.begin(remembered=FLOOR)
        view._selected_instance = 0
        masks = []
        for _ in range(80):
            mask = KenformaGLViewport.effective_shade_mask(view)
            masks.append(mask)
            cost = 30.0 * (1.0 if mask == SHADE_ALL else 0.5)
            KenformaGLViewport._note_interaction_frame(view, cost)
        assert SHADE_TRANSPARENT in masks[:DWELL_FRAMES + 2]
        changes = sum(a != b for a, b in zip(masks, masks[1:]))
        assert changes <= 1
        assert masks[-1] == SHADE_TRANSPARENT
        assert KenformaGLViewport.large_scene_status_text(view)

    def test_deselect_after_held_rung_cut_does_not_paint_over_target(self):
        """UXC MEDIUM: deselect after a held-rung cut keeps the cut.

        Remembered 0.65, 30 ms native, k=0.5. Selected for
        frames 30–79, then released. On a2bcd361 the unselected
        latch stayed off, so frames 81–92 painted 0.85 with
        shadows on at ~21.7 ms (3 toggles).
        """
        from kenforma.ui.gl.viewport import KenformaGLViewport

        view = self._selected_view()
        ctrl = KenformaGLViewport._interaction_scale_controller(view)
        ctrl.begin(remembered=FLOOR)
        cuts = []
        over_after = []
        view._selected_instance = -1
        for frame in range(120):
            if frame == 30:
                view._selected_instance = 0
            elif frame == 80:
                view._selected_instance = -1
            KenformaGLViewport.effective_shade_mask(view)
            selected = KenformaGLViewport._has_selection_overlay(view)
            cut = (ctrl.overlay_over_target if selected
                   else ctrl.over_target)
            cuts.append(cut)
            factor = 0.5 if cut else 1.0
            if selected:
                cost = 30.0 * factor
            else:
                cost = 30.0 * (float(ctrl.scale) ** 2) * factor
            if frame >= 80:
                over_after.append((cut, cost))
            KenformaGLViewport._note_interaction_frame(view, cost)
        changes = sum(a != b for a, b in zip(cuts, cuts[1:]))
        assert changes <= 1
        for cut, cost in over_after:
            assert cut or cost < TARGET
        assert cuts[-1] is True
        assert ctrl.over_target is True

    def test_slow_selected_orbit_keeps_the_cut(self):
        """UXC N5: 40 ms / k=0.5 selected orbit keeps the lighting cut."""
        from kenforma.ui.gl.dense_paint import DENSE_PART_EFFECTS_STATUS
        from kenforma.ui.gl.shaders import SHADE_ALL, SHADE_TRANSPARENT
        from kenforma.ui.gl.viewport import KenformaGLViewport

        view = self._selected_view()
        view._selected_instance = 0
        ctrl = KenformaGLViewport._interaction_scale_controller(view)
        for _ in range(80):
            factor = 0.5 if ctrl.over_target else 1.0
            KenformaGLViewport._note_interaction_frame(view, 40.0 * factor)
        assert KenformaGLViewport._has_selection_overlay(view) is True
        assert ctrl.over_target is True
        assert KenformaGLViewport.effective_shade_mask(view) == SHADE_TRANSPARENT
        assert KenformaGLViewport.large_scene_status_text(view) == (
            DENSE_PART_EFFECTS_STATUS)
        assert KenformaGLViewport.effective_shade_mask(view) != SHADE_ALL
