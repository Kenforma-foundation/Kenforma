"""Module-level numeric constants used across kenforma.

All dimensional constants live here so we have ONE source of truth.
Previously, e.g. ``0.0254`` (inch-to-metre) was hardcoded in 39
places across the codebase, despite kenforma using pint for units
in every other context. That made mm-vs-inch arithmetic prone to
typos and made it impossible to change a constant without sweeping
the codebase.
"""

# ── Length conversions ────────────────────────────────────────────────────────

# Imperial → SI
INCH_TO_METER  = 0.0254
"""Conversion: 1 inch = 0.0254 metres (defined exact since 1959)."""

FOOT_TO_METER  = 0.3048
"""Conversion: 1 foot = 12 inches = 0.3048 metres."""

# Convenience inverse — used in display/export formatters where a
# user-facing value should be shown in inches given an SI input.
METER_TO_INCH = 1.0 / INCH_TO_METER

# ── Boundary-coincidence epsilons ────────────────────────────────────────────
# These are length tolerances used when emitting cut/extrude geometry, so
# the cutter slightly overshoots the body to avoid coincident-surface
# rendering artifacts. All are in SI metres unless noted.

# Tiny epsilon (~12.7 µm). Used for face-grooves where the cut volume
# only extends a fraction of a mil beyond a body surface.
BOUNDARY_EPS_TINY_SI = 0.0005 * INCH_TO_METER     # 0.5 mil

# Standard epsilon (~1.27 mm). Used for through-cuts where the cutter
# needs to clear the body surface without coincidence ambiguity.
BOUNDARY_EPS_SI = 0.05 * INCH_TO_METER             # 50 mil

# Generous epsilon (~2.54 mm). Used when the cut path passes near
# multiple surfaces and we need extra margin.
BOUNDARY_EPS_LARGE_SI = 0.1 * INCH_TO_METER        # 100 mil

# Through-hole / through-tap clearance (1 mm). Shared by
# ``Part.hole(through=True)`` and ``Part.thread_hole(through=True)``
# so the explicit-depth path and the measured-through path cannot
# drift. The old explicit path added a fixed half inch (12.7 mm)
# and bored through thin millimetre-scale parts (#1496).
THROUGH_CLEARANCE_SI = 1e-3
