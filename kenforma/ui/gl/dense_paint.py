"""Dense-part cost signals and the interactive paint gate.

Large-scene lighting and render-scale cuts
(:mod:`kenforma.ui.gl.large_scene`) fire only at 1M instances.
A lone castle-class SDF is one instance, so that gate never
engages, and every sphere-trace step plus soft-shadow and AO
marches evaluate the full ``map()``.

Density (GLSL size / boolean-op count) is still measured here —
the cost object is useful for diagnostics — but interactive
scale is no longer an on/off dense-part flip. The viewport asks
:class:`kenforma.ui.gl.adaptive_scale.InteractionScaleController`
for a frame-time scale on every part, and the lighting cut in
this module follows that scale (or an over-target EMA), not the
dense flag. Feature-BVH paint is a later path.
"""

from __future__ import annotations

from dataclasses import dataclass


#: Either threshold trips castle-class. Castle tip compile is
#: ~114 KB GLSL with ~164 ``sdf_subtract`` calls. A 64-hole
#: ``dense_plate`` (9,157 chars / ~64 bools) stays below both.
DENSE_PART_GLSL_CHARS = 80_000
DENSE_PART_BOOL_OPS = 100

#: Historical fixed interactive scale. The adaptive controller
#: superseded this; the 1M large-scene gate still uses 0.5.
DENSE_PART_RENDER_SCALE = 0.5

#: Debounce after a wheel notch / programmatic camera move so a
#: burst of zoom events stays reduced, then idle restores.
DENSE_PAINT_IDLE_MS = 200

#: Status / tooltip while interaction has reduced lighting.
DENSE_PART_EFFECTS_STATUS = 'Effects reduced while navigating.'

#: Boolean CSG calls in the injected ``sdf_scene`` body. Counted
#: with the opening paren so ``sdf_intersect_sharp`` is not a
#: ``sdf_intersect`` hit.
SDF_BOOL_CALLS = (
    'sdf_subtract(',
    'sdf_union(',
    'sdf_intersect(',
    'sdf_smooth_union(',
)


@dataclass(frozen=True)
class SdfPaintCost:
    """Compile-size signal the viewport uses to decide the gate."""

    glsl_chars: int
    bool_ops: int
    subtract_ops: int
    dense: bool


def sdf_bool_op_count(glsl: str | None) -> int:
    """CSG boolean calls in ``glsl`` (the injected ``sdf_scene``)."""
    text = str(glsl or '')
    return sum(text.count(name) for name in SDF_BOOL_CALLS)


def sdf_subtract_count(glsl: str | None) -> int:
    """``sdf_subtract(`` calls. Castle's cost is almost all of these."""
    return str(glsl or '').count('sdf_subtract(')


def is_dense_sdf(
        glsl: str | None = None, *,
        glsl_chars: int | None = None,
        bool_ops: int | None = None) -> bool:
    """True when the SDF is castle-class.

    Pass the scene body, or the already-counted sizes. Either
    threshold is enough: a long comment-padded body or a short
    body with many bools both gate.
    """
    if glsl_chars is None or bool_ops is None:
        text = str(glsl or '')
        if glsl_chars is None:
            glsl_chars = len(text)
        if bool_ops is None:
            bool_ops = sdf_bool_op_count(text)
    return (
        int(glsl_chars) >= DENSE_PART_GLSL_CHARS
        or int(bool_ops) >= DENSE_PART_BOOL_OPS
    )


def sdf_paint_cost(glsl: str | None) -> SdfPaintCost:
    """Chars, bools, subtracts, and the dense flag for one body."""
    text = str(glsl or '')
    chars = len(text)
    bools = sdf_bool_op_count(text)
    subtracts = sdf_subtract_count(text)
    return SdfPaintCost(
        glsl_chars=chars,
        bool_ops=bools,
        subtract_ops=subtracts,
        dense=is_dense_sdf(glsl_chars=chars, bool_ops=bools),
    )


def gated_dense_shade_mask(
        requested_mask: int, *, interacting: bool,
        dense: bool = False, scale: float = 1.0,
        over_target: bool = False) -> int:
    """Clear soft-shadow and AO bits while a reduced interaction.

    Other bits (transparency) stay. Idle leaves the requested
    mask alone. Lighting drops only when the camera is moving
    *and* the adaptive scale is below 1.0 or the EMA is over
    the target — a fast part keeps shadows. ``dense`` is accepted
    for older callers and is not a gate. The large-scene cut is
    applied by the caller; this function does not look at N.
    """
    from kenforma.ui.gl.shaders import SHADE_AO, SHADE_SHADOW

    del dense
    mask = int(requested_mask)
    if interacting and (float(scale) < 1.0 or over_target):
        mask &= ~(SHADE_SHADOW | SHADE_AO)
    return mask


def dense_render_scale(*, interacting: bool, dense: bool = False,
                       scale: float | None = None) -> float:
    """Interactive paint scale. Density is not a gate.

    Idle is always 1.0. While moving, ``scale`` is the
    controller's current rung (default 1.0 when the caller has
    not measured a frame yet).
    """
    del dense
    if not interacting:
        return 1.0
    if scale is None:
        return 1.0
    return float(scale)


def dense_effects_status_text(
        *, interacting: bool, dense: bool = False,
        scale: float = 1.0, over_target: bool = False) -> str:
    """Tooltip sentence while lighting or scale is reduced."""
    del dense
    if interacting and (float(scale) < 1.0 or over_target):
        return DENSE_PART_EFFECTS_STATUS
    return ''
