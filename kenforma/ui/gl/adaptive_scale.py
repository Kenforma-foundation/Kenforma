"""Adaptive interactive render-scale controller.

Dense-part paint used to flip a fixed 0.5 scale whenever a
castle-class SDF moved. Simple parts never entered that gate, and
busy parts always dropped to half resolution.

This controller is the replacement: interactive scale is driven by
an EMA of measured frame times. A part that paints inside the target
stays at 1.0. A slow part steps down through a quantized ladder and
never below a configurable floor. Idle restores 1.0.

The class is pure — no GL context, no Qt. The viewport feeds it
timer-query milliseconds tagged with the rung they were painted
at. CPU submit time is not a step-down signal: without a GPU
timer it under-reads a GPU-bound frame (~2 ms) and would never
be trusted to drop. The controller then stays at 1.0.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from statistics import median


#: 60 fps. Step down only when the EMA sits above this.
DEFAULT_TARGET_FRAME_MS = 1000.0 / 60.0

#: Softest interactive scale. Below this the blit looks blurry.
DEFAULT_SCALE_FLOOR = 0.65

#: Quantized ladder. Values below the live floor are dropped, and
#: the floor itself is always a rung so a custom setting still stops.
DEFAULT_SCALE_STEPS = (1.0, 0.85, 0.75, 0.65)

#: Weight on the newest sample. Tracks a gesture without chasing
#: a single spike.
DEFAULT_EMA_ALPHA = 0.35

#: Drop when EMA > target × this. Rise when EMA < target × this.
#: The gap is the hysteresis so a 16–17 ms sequence does not
#: oscillate between rungs.
DROP_RATIO = 1.20
RISE_RATIO = 0.80

#: Consecutive same-direction EMA decisions required before a
#: step. About 8 frames / ~250 ms at 30 fps. One rung per dwell;
#: the EMA is not cleared, so a single sample cannot decide.
DWELL_FRAMES = 8

#: Fallback when k has not been measured around a cut.
#: ``cost = base × scale² × k``. Restore lighting only after
#: a dwell of frames whose effects-on estimate ``ema / k``
#: is under ``target_ms``. k is the median of per-sample
#: (after / before) unit-cost ratios over the dwell, rolled
#: while the cut holds. A 0.9× restore band would block the
#: 22 ms / k=1.0 settle at 0.85 (~15.9 ms); the dwell is
#: the hysteresis instead. k is kept across restores inside
#: one gesture and cleared on ``begin`` / ``idle``.
EFFECTS_ON_COST_RATIO = 0.5

#: QSettings keys. Camel-case, like ``namedFacesVisible``.
TARGET_FRAME_MS_KEY = 'interactionTargetMs'
SCALE_FLOOR_KEY = 'interactionScaleFloor'
#: Preferences checkbox. On by default. Off pins the scale at 1.0.
INTERACTION_SCALE_ENABLED_KEY = 'adaptiveInteractionScale'
DEFAULT_INTERACTION_SCALE_ENABLED = True

#: Accepted range for a stored target (ms) and floor (scale).
#: Floor lower bound is the old fixed 0.5 so a stored value cannot
#: go mushier than that worst case.
_TARGET_MS_RANGE = (5.0, 100.0)
_FLOOR_RANGE = (0.5, 1.0)


def clamp_scale_floor(value: float,
                      default: float = DEFAULT_SCALE_FLOOR) -> float:
    """Keep ``value`` inside :data:`_FLOOR_RANGE`."""
    return _clamp_float(value, default, *_FLOOR_RANGE)


def clamp_target_ms(value: float,
                    default: float = DEFAULT_TARGET_FRAME_MS) -> float:
    """Keep ``value`` inside :data:`_TARGET_MS_RANGE`."""
    return _clamp_float(value, default, *_TARGET_MS_RANGE)


def coerce_interaction_scale_enabled(
        value, default: bool = DEFAULT_INTERACTION_SCALE_ENABLED) -> bool:
    """QSettings may hand back a bool, 0/1, or the ini strings.

    ``bool('false')`` is True, so a user who turned the switch
    off would come back on the next launch if the string were
    cast directly.
    """
    if value is None:
        return bool(default)
    if isinstance(value, str):
        return value.strip().lower() not in ('false', '0', '')
    return bool(value)


def _clamp_float(value, default: float, lo: float, hi: float) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return float(default)
    if parsed != parsed:  # NaN
        return float(default)
    if parsed < lo:
        return float(lo)
    if parsed > hi:
        return float(hi)
    return parsed


def allowed_scale_steps(
        floor: float,
        steps: tuple[float, ...] = DEFAULT_SCALE_STEPS) -> tuple[float, ...]:
    """Descending rungs at or above ``floor``, including the floor."""
    low = clamp_scale_floor(floor)
    found = {1.0, low}
    for step in steps:
        value = float(step)
        if value >= low - 1e-12:
            found.add(value)
    return tuple(sorted(found, reverse=True))


def load_interaction_scale_settings(store=None) -> tuple[float, float]:
    """``(target_ms, scale_floor)`` from ``store``, or the defaults.

    ``store`` is a QSettings-like object with ``value``. Missing,
    empty, or unparseable keys keep the defaults. Tests pass a
    dict-backed stand-in so they never open the machine store.
    """
    target = DEFAULT_TARGET_FRAME_MS
    floor = DEFAULT_SCALE_FLOOR
    if store is None:
        return target, floor
    getter = getattr(store, 'value', None)
    if not callable(getter):
        return target, floor
    target = clamp_target_ms(getter(TARGET_FRAME_MS_KEY, target), target)
    floor = clamp_scale_floor(getter(SCALE_FLOOR_KEY, floor), floor)
    return target, floor


def load_interaction_scale_enabled(store=None) -> bool:
    """Preferences switch. Missing or junk is on (the default)."""
    enabled = DEFAULT_INTERACTION_SCALE_ENABLED
    if store is None:
        return enabled
    getter = getattr(store, 'value', None)
    if not callable(getter):
        return enabled
    return coerce_interaction_scale_enabled(
        getter(INTERACTION_SCALE_ENABLED_KEY, enabled), enabled)


#: Last ``(target_ms, scale_floor, enabled)`` keyed by
#: ``settings_identity``. Plain Python — never a QSettings wrapper.
#:
#: The one in-process invalidating writer is
#: ``PreferencesDialog.save()``. Any other writer of
#: ``interactionTargetMs`` / ``interactionScaleFloor`` /
#: ``adaptiveInteractionScale`` must call
#: :func:`invalidate_interaction_scale_settings_cache` after
#: ``setValue``. Another process editing the ini stays stale
#: until restart.
_SETTINGS_CACHE: tuple[float, float, bool] | None = None
_SETTINGS_CACHE_ID: tuple[str, str, str] | None = None


def invalidate_interaction_scale_settings_cache() -> None:
    """Drop the cached target / floor / enabled triple."""
    global _SETTINGS_CACHE, _SETTINGS_CACHE_ID
    _SETTINGS_CACHE = None
    _SETTINGS_CACHE_ID = None


def cached_interaction_scale_settings(store=None) -> tuple[float, float, bool]:
    """``(target_ms, scale_floor, enabled)`` for ``store``.

    The same organisation / application / path reuses the last
    Python triple so ten windows do not reread the ini. A store
    with no ``fileName`` (test stand-ins) always rereads and does
    not write the cache. ``store is None`` is the defaults.
    """
    global _SETTINGS_CACHE, _SETTINGS_CACHE_ID
    ident = None
    if store is not None:
        try:
            from kenforma.ui.settings import settings_identity
            ident = settings_identity(store)
        except ImportError:
            ident = None
    if (ident is not None
            and ident == _SETTINGS_CACHE_ID
            and _SETTINGS_CACHE is not None):
        return _SETTINGS_CACHE
    target, floor = load_interaction_scale_settings(store)
    enabled = load_interaction_scale_enabled(store)
    values = (target, floor, enabled)
    if ident is not None:
        _SETTINGS_CACHE = values
        _SETTINGS_CACHE_ID = ident
    return values


def apply_interaction_scale_settings(host, store=None):
    """Push stored target / floor / enabled onto ``host``'s controller.

    ``host`` is the GL viewport. A missing controller is created.
    Returns the live controller.
    """
    target, floor, enabled = cached_interaction_scale_settings(store)
    ctrl = getattr(host, '_adaptive_scale', None)
    if not isinstance(ctrl, InteractionScaleController):
        ctrl = InteractionScaleController(
            target_ms=target, scale_floor=floor, enabled=enabled)
        try:
            host._adaptive_scale = ctrl
        except (AttributeError, RuntimeError, TypeError):
            pass
        return ctrl
    ctrl.target_ms = target
    ctrl.scale_floor = floor
    ctrl.enabled = enabled
    return ctrl


@dataclass
class InteractionScaleController:
    """EMA + quantized steps + hysteresis for one viewport.

    ``begin`` starts a gesture at 1.0, or one rung above
    ``remembered`` when the caller kept the last scale for this
    document. ``observe`` consumes one frame time in milliseconds.
    ``idle`` restores 1.0 and returns the last interacting scale
    so the viewport can remember it. ``enabled`` False pins
    every read at 1.0 (Preferences off switch).
    """

    target_ms: float = DEFAULT_TARGET_FRAME_MS
    scale_floor: float = DEFAULT_SCALE_FLOOR
    steps: tuple[float, ...] = DEFAULT_SCALE_STEPS
    ema_alpha: float = DEFAULT_EMA_ALPHA
    drop_ratio: float = DROP_RATIO
    rise_ratio: float = RISE_RATIO
    dwell_frames: int = DWELL_FRAMES
    enabled: bool = DEFAULT_INTERACTION_SCALE_ENABLED
    effects_on_cost_ratio: float = EFFECTS_ON_COST_RATIO
    _scale: float = field(default=1.0, init=False, repr=False)
    _ema_ms: float | None = field(default=None, init=False, repr=False)
    _active: bool = field(default=False, init=False, repr=False)
    _epoch: int = field(default=0, init=False, repr=False)
    _rung_samples: int = field(default=0, init=False, repr=False)
    _pending_dir: int = field(default=0, init=False, repr=False)
    _pending_count: int = field(default=0, init=False, repr=False)
    _effects_reduced: bool = field(default=False, init=False, repr=False)
    _effects_ratio_measured: float | None = field(
        default=None, init=False, repr=False)
    _recent_units: deque[float] = field(
        default_factory=deque, init=False, repr=False)
    _before_units: list[float] = field(
        default_factory=list, init=False, repr=False)
    _after_units: deque[float] = field(
        default_factory=deque, init=False, repr=False)
    _restore_pending: int = field(default=0, init=False, repr=False)
    _overlay_cut: bool = field(default=False, init=False, repr=False)
    _overlay_armed: bool = field(default=False, init=False, repr=False)
    _overlay_pending: int = field(default=0, init=False, repr=False)
    _last_effects_on: bool = field(default=True, init=False, repr=False)

    @property
    def scale(self) -> float:
        """Current paint scale. Idle, disabled, and a fresh controller are 1.0."""
        if not self._active or not self.enabled:
            return 1.0
        return float(self._scale)

    @property
    def ema_ms(self) -> float | None:
        """Smoothed frame time, or None before the first sample."""
        return self._ema_ms

    @property
    def over_target(self) -> bool:
        """Latched lighting cut, independent of the rung dwell.

        Turns on after a drop-band dwell. Stays on until idle or
        ``begin``, unless ``ema / k`` stays under ``target_ms``
        for a restore dwell. ``k`` is the rolling median of
        per-sample unit-cost ratios across the dwell; unmeasured
        falls back to :attr:`effects_on_cost_ratio` (default 0.5).
        A rise dwell that walks the scale ladder does not restore
        shadows/AO by itself, so a 22 ms / 0.5-cost loop cannot
        pulse lighting every 10–12 frames.
        """
        if not self._active or not self.enabled:
            return False
        return bool(self._effects_reduced)

    @property
    def overlay_over_target(self) -> bool:
        """Selected-state lighting cut, dwelled like the unselected restore."""
        if not self._active or not self.enabled:
            return False
        return bool(self._overlay_cut)

    @property
    def interacting(self) -> bool:
        return self._active

    @property
    def epoch(self) -> int:
        """Gesture generation. In-flight samples from an older one drop."""
        return int(self._epoch)

    def begin(self, remembered: float | None = None) -> float:
        """Start a gesture. ``remembered`` is the last scale for this doc.

        The first interacting rung is one step above ``remembered``
        on the live ladder, so a gesture that ended at 0.85 starts
        at 1.0 and one that ended at the floor starts at the next
        rung up. A missing memory, a disabled controller, or a
        remembered 1.0 all start at 1.0.
        """
        self._active = True
        self._epoch += 1
        self._ema_ms = None
        self._effects_reduced = False
        self._reset_effects_measure()
        self._reset_dwell()
        if not self.enabled or remembered is None:
            self._scale = 1.0
        else:
            self._scale = self._nudge(self._snap(float(remembered)), +1)
        return self.scale

    def idle(self) -> float:
        """Restore 1.0. Returns the last interacting scale for memory."""
        last = float(self._scale) if self._active else 1.0
        self._active = False
        self._scale = 1.0
        self._ema_ms = None
        self._effects_reduced = False
        self._reset_effects_measure()
        self._reset_dwell()
        return last

    def observe(self, frame_ms: float, *,
                rendered_scale: float | None = None,
                epoch: int | None = None,
                hold_scale: bool = False,
                effects_on: bool | None = None,
                painted_scale: float | None = None) -> float:
        """Fold one tagged frame time into the EMA and maybe step.

        ``rendered_scale`` / ``epoch`` tag the sample with the rung
        and gesture it was painted under. A late timer-query whose
        tag is not the live rung is discarded and does not move
        the EMA. ``hold_scale`` still updates the EMA and the
        selected-state latch but does not walk the ladder.
        ``effects_on`` is whether that frame painted with
        shadows/AO: those samples are not divided by k and do
        not enter the rolling-k window. The EMA is never cleared
        on a step: dwell (:data:`DWELL_FRAMES` consecutive
        same-direction decisions) is what stops a single sample
        from walking the ladder.
        """
        if not self._active or not self.enabled:
            return 1.0
        if epoch is not None and int(epoch) != self._epoch:
            return self.scale
        if (rendered_scale is not None
                and abs(float(rendered_scale) - float(self._scale)) > 1e-6):
            return self.scale
        try:
            sample = float(frame_ms)
        except (TypeError, ValueError):
            return self.scale
        if sample != sample or sample < 0.0:
            return self.scale
        painted_effects_on = (
            bool(effects_on) if effects_on is not None
            else not self._effects_reduced)
        self._last_effects_on = painted_effects_on
        alpha = float(self.ema_alpha)
        if self._ema_ms is None:
            self._ema_ms = sample
        else:
            self._ema_ms = alpha * sample + (1.0 - alpha) * self._ema_ms
        direction = self._direction(self._ema_ms)
        if direction == 0 or direction != self._pending_dir:
            self._pending_dir = direction
            self._pending_count = 0 if direction == 0 else 1
        else:
            self._pending_count += 1
        self._rung_samples += 1
        dwell = max(1, int(self.dwell_frames))
        self._push_unit_cost(sample)
        self._update_effects_latch(direction, dwell, painted_effects_on)
        if hold_scale and painted_scale is not None:
            self._update_overlay_latch(float(painted_scale), dwell)
        if (not hold_scale
                and not painted_effects_on
                and self._effects_reduced):
            self._roll_measured_effects_ratio(dwell)
        if (not hold_scale
                and direction != 0
                and self._pending_count >= dwell
                and self._rung_samples >= dwell):
            nxt = self._nudge(self._scale, direction)
            if nxt != self._scale:
                self._scale = nxt
                self._reset_dwell()
        return self.scale

    def effects_fit_at(self, painted_scale: float) -> bool:
        """True when effects-on at ``painted_scale`` still clears the target.

        ``ema / ctrl.scale² × painted² / k`` is the effects-on
        cost at the painted scale when the EMA is effects-off.
        An effects-on sample is not divided by k (it already
        includes lighting). Uses measured k or the 0.5 fallback.
        """
        ema = self._ema_ms
        if ema is None:
            return True
        held = float(self._scale)
        painted = float(painted_scale)
        if held <= 0.0:
            return True
        estimate = (float(ema) / (held * held)) * (painted * painted)
        if not self._last_effects_on:
            estimate /= self._effects_on_ratio()
        return estimate < float(self.target_ms)

    def arm_overlay(self, painted_scale: float) -> bool:
        """Seed the selected-state cut once, when a selection appears.

        Continues an unselected latch if that cost still misses
        the target; otherwise starts on and dwells to a cut.
        """
        if not self._overlay_armed:
            want_cut = not self.effects_fit_at(painted_scale)
            self._overlay_cut = bool(self._effects_reduced) and want_cut
            self._overlay_armed = True
            self._overlay_pending = 0
        return self.overlay_over_target

    def disarm_overlay(self) -> None:
        """Hand the selected cut back to the unselected latch.

        While selected, ``_overlay_cut`` can be on even though
        ``_effects_reduced`` never latched — the held-rung EMA
        sits under the drop band after rescale. On the
        held-to-unheld transition, seed ``_effects_reduced``
        from that overlay cut when the effects-on estimate at
        the held rung still misses, and reset the rise dwell
        so a full pending-rise does not walk the ladder on
        the first unselected frame.
        """
        if self._overlay_armed:
            if (self._overlay_cut
                    and not self.effects_fit_at(float(self._scale))):
                self._effects_reduced = True
                self._restore_pending = 0
            self._reset_dwell()
        self._overlay_armed = False
        self._overlay_cut = False
        self._overlay_pending = 0

    def _update_effects_latch(self, direction: int, dwell: int,
                              effects_on: bool) -> None:
        """Cut shadows/AO on a drop dwell; restore only if cheap enough.

        The rung dwell may still walk scale up or down. Effects do
        not follow that walk. ``ema / k`` is the effects-on cost
        when the sample was painted effects-off; an effects-on
        sample is not divided by k. Restore only after a dwell
        of frames under ``target_ms``. ``k`` is kept across
        restores in this gesture.
        """
        if not self._effects_reduced:
            if direction == -1 and self._pending_count >= dwell:
                self._before_units = list(self._recent_units)
                self._after_units.clear()
                self._restore_pending = 0
                self._effects_reduced = True
            return
        ema = self._ema_ms
        if ema is None:
            return
        estimate = float(ema)
        if not effects_on:
            estimate /= self._effects_on_ratio()
        # A rise that is only cheap because effects are off
        # must not restore lighting — that is the 22 ms / k=0.5
        # pulse. Restore at 1.0, or while the rung is holding,
        # and only after a dwell under the target.
        can_restore = (
            estimate < float(self.target_ms)
            and (direction != 1 or float(self._scale) >= 1.0 - 1e-12))
        if can_restore:
            self._restore_pending += 1
            if self._restore_pending >= dwell:
                self._effects_reduced = False
                self._after_units.clear()
                self._restore_pending = 0
        else:
            self._restore_pending = 0

    def _update_overlay_latch(self, painted_scale: float, dwell: int) -> None:
        """Dwell the selected cut the same 8 frames as unselected restore."""
        self.arm_overlay(painted_scale)
        want_cut = not self.effects_fit_at(painted_scale)
        if want_cut == self._overlay_cut:
            self._overlay_pending = 0
            return
        self._overlay_pending += 1
        if self._overlay_pending >= max(1, int(dwell)):
            self._overlay_cut = want_cut
            self._overlay_pending = 0

    def _push_unit_cost(self, sample: float) -> None:
        scale = float(self._scale)
        if scale <= 0.0:
            return
        unit = float(sample) / (scale * scale)
        cap = max(1, int(self.dwell_frames))
        self._recent_units.append(unit)
        while len(self._recent_units) > cap:
            self._recent_units.popleft()

    def _roll_measured_effects_ratio(self, dwell: int) -> None:
        """Median of per-sample after/before unit ratios over the dwell."""
        if not self._recent_units:
            return
        self._after_units.append(self._recent_units[-1])
        cap = max(1, int(dwell))
        while len(self._after_units) > cap:
            self._after_units.popleft()
        if len(self._after_units) < cap or not self._before_units:
            return
        ratios = []
        befores = self._before_units
        for index, after in enumerate(self._after_units):
            before = befores[index % len(befores)]
            if before <= 0.0 or after <= 0.0:
                continue
            ratio = float(after) / float(before)
            if ratio == ratio and ratio > 0.0:
                ratios.append(ratio)
        if not ratios:
            return
        measured = float(median(ratios))
        if measured != measured or measured <= 0.0:
            return
        self._effects_ratio_measured = min(1.0, measured)

    def _effects_on_ratio(self) -> float:
        measured = self._effects_ratio_measured
        if measured is not None and measured == measured and measured > 0.0:
            return min(1.0, float(measured))
        try:
            ratio = float(self.effects_on_cost_ratio)
        except (TypeError, ValueError):
            ratio = EFFECTS_ON_COST_RATIO
        if ratio != ratio or ratio <= 0.0:
            return EFFECTS_ON_COST_RATIO
        return ratio

    def _reset_effects_measure(self) -> None:
        self._effects_ratio_measured = None
        self._recent_units.clear()
        self._before_units = []
        self._after_units.clear()
        self._restore_pending = 0
        self._overlay_cut = False
        self._overlay_armed = False
        self._overlay_pending = 0
        self._last_effects_on = True

    def _reset_dwell(self) -> None:
        self._rung_samples = 0
        self._pending_dir = 0
        self._pending_count = 0

    def _allowed(self) -> tuple[float, ...]:
        return allowed_scale_steps(self.scale_floor, self.steps)

    def _snap(self, value: float) -> float:
        allowed = self._allowed()
        return min(allowed, key=lambda rung: abs(rung - value))

    def _direction(self, ema: float) -> int:
        """``-1`` drop, ``+1`` rise, ``0`` hold."""
        target = float(self.target_ms)
        if ema > target * float(self.drop_ratio):
            return -1
        if ema < target * float(self.rise_ratio):
            return 1
        return 0

    def _nudge(self, current: float, direction: int) -> float:
        """Move one rung. Dwell already decided this is allowed."""
        allowed = self._allowed()
        current = min(allowed, key=lambda rung: abs(rung - current))
        index = allowed.index(current)
        nxt = index - int(direction)
        if 0 <= nxt < len(allowed):
            return allowed[nxt]
        return current
