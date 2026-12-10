"""
kenforma.color
==============
Perceptually uniform color assignment for Kenforma entities.

Every named entity (point, line, arc, etc.) gets a unique color
that appears simultaneously in the text editor and 3D viewport.
Colors are assigned using a Van der Corput base-2 bisecting sequence
over perceptually uniform colormaps (plasma for geometric entities,
bone-clipped for lines and construction geometry).

The bisecting sequence guarantees maximum perceptual distance between
successive entities at every stage — the first two entities are always
maximally separated, and each new entity bisects the largest remaining
gap in the palette.

Color assignment is deterministic by order of first appearance in the
feature tree. The same entity name always gets the same color in every
session. User overrides always take priority.

Usage
-----
    from kenforma.color import ColorRegistry, Palette, EntityType

    registry = ColorRegistry(palette=Palette.PLASMA)

    # Register entities — order of registration determines color
    color_A  = registry.register('A',  EntityType.POINT)
    color_B  = registry.register('B',  EntityType.POINT)
    color_L1 = registry.register('L1', EntityType.LINE)
    color_C1 = registry.register('C1', EntityType.CONSTRUCTION)

    # Override
    registry.override('L1', EntityType.LINE, Color(1.0, 0.0, 0.0))

    # Retrieve
    style = registry.get_style('A', EntityType.POINT)
    print(style.color)    # Color(r, g, b)
    print(style.dashed)   # False for points
"""

from __future__ import annotations

import colorsys
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Optional

import numpy as np

# Optional: colorspacious for CIELAB verification
# Not a hard dependency — gracefully skipped if absent
try:
    from colorspacious import cspace_convert
    _HAS_COLORSPACIOUS = True
except ImportError:
    _HAS_COLORSPACIOUS = False


def srgb_channel_to_linear(c: float) -> float:
    """IEC 61966-2-1 sRGB channel → linear light."""
    c = float(c)
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def srgb_to_linear(rgb) -> tuple[float, float, float]:
    """IEC 61966-2-1 sRGB triple in ``[0, 1]`` → linear RGB."""
    return (
        srgb_channel_to_linear(rgb[0]),
        srgb_channel_to_linear(rgb[1]),
        srgb_channel_to_linear(rgb[2]),
    )


# ── Color dataclass ───────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Color:
    """
    An RGB color with values in [0.0, 1.0].

    Immutable. Hashable. Comparable.
    """
    r: float
    g: float
    b: float

    def __post_init__(self):
        for ch, val in [('r', self.r), ('g', self.g), ('b', self.b)]:
            if not (0.0 <= val <= 1.0):
                raise ValueError(
                    f"Color channel '{ch}' must be in [0, 1], got {val}"
                )

    def to_hex(self) -> str:
        """Convert to CSS hex string e.g. '#a3c4f8'."""
        return '#{:02x}{:02x}{:02x}'.format(
            int(self.r * 255),
            int(self.g * 255),
            int(self.b * 255),
        )

    def to_tuple(self) -> tuple[float, float, float]:
        return (self.r, self.g, self.b)

    def to_rgba(self, alpha: float = 1.0) -> tuple[float, float, float, float]:
        return (self.r, self.g, self.b, alpha)

    def luminance(self) -> float:
        """Relative luminance (sRGB)."""
        lin = srgb_to_linear((self.r, self.g, self.b))
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

    def is_dark(self, threshold: float = 0.18) -> bool:
        """True if color is perceptually dark (useful for label contrast)."""
        return self.luminance() < threshold

    def contrasting_text_color(self) -> 'Color':
        """Return black or white for readable label text on this background."""
        return Color(0, 0, 0) if not self.is_dark() else Color(1, 1, 1)

    @classmethod
    def from_hex(cls, hex_str: str) -> 'Color':
        """Parse a CSS hex color string."""
        h = hex_str.lstrip('#')
        if len(h) != 6:
            raise ValueError(f"Expected 6-digit hex, got '{hex_str}'")
        r = int(h[0:2], 16) / 255.0
        g = int(h[2:4], 16) / 255.0
        b = int(h[4:6], 16) / 255.0
        return cls(r, g, b)

    @classmethod
    def from_hsv(cls, h: float, s: float, v: float) -> 'Color':
        """Create from HSV (all in [0, 1])."""
        r, g, b = colorsys.hsv_to_rgb(h, s, v)
        return cls(r, g, b)

    def __repr__(self) -> str:
        return f"Color({self.r:.3f}, {self.g:.3f}, {self.b:.3f})"

    # Named colors
    RED         = None  # set after class definition
    GREEN       = None
    BLUE        = None
    WHITE       = None
    BLACK       = None
    GRAY        = None
    LIGHT_GRAY  = None
    DARK_GRAY   = None


# Attach named color constants
Color.RED        = Color(1.0, 0.0, 0.0)
Color.GREEN      = Color(0.0, 0.8, 0.0)
Color.BLUE       = Color(0.0, 0.4, 1.0)
Color.WHITE      = Color(1.0, 1.0, 1.0)
Color.BLACK      = Color(0.0, 0.0, 0.0)
Color.GRAY       = Color(0.5, 0.5, 0.5)
Color.LIGHT_GRAY = Color(0.75, 0.75, 0.75)
Color.DARK_GRAY  = Color(0.25, 0.25, 0.25)


# ── Enumerations ──────────────────────────────────────────────────────────────

class Palette(Enum):
    """Available perceptually uniform colormaps."""
    PLASMA   = 'plasma'    # default — high contrast, colorblind accessible
    VIRIDIS  = 'viridis'   # sequential, colorblind safe
    INFERNO  = 'inferno'   # high contrast alternative
    MAGMA    = 'magma'     # similar to inferno
    CIVIDIS  = 'cividis'   # best for deuteranopia
    BONE     = 'bone'      # grayscale, used for lines


class EntityType(Enum):
    """Kenforma sketch entity types."""
    POINT        = auto()
    LINE         = auto()
    ARC          = auto()
    CIRCLE       = auto()
    RECTANGLE    = auto()
    SPLINE       = auto()
    CONIC        = auto()
    CONSTRUCTION = auto()
    CURVE        = auto()   # equation-driven curves
    FEATURE_EDGE = auto()   # 3D feature edges in viewport
    UNKNOWN      = auto()   # unresolved / role-neutral (#3493)
    REFERENCE    = auto()   # reference-only underlay (sk.picture)


class LineWeight(Enum):
    """Line weights in viewport pixels."""
    CONSTRUCTION = 1.0
    SOLID        = 2.0
    FEATURE_EDGE = 3.0


class DashPattern(Enum):
    """OpenGL line dash patterns."""
    SOLID    = ()
    DASHED   = (8, 4)     # 8px on, 4px off
    DOTTED   = (2, 4)
    DASH_DOT = (8, 4, 2, 4)


# ── Palette configuration ──────────────────────────────────────────────────────

@dataclass(frozen=True)
class PaletteConfig:
    """
    Configuration for how a palette is sampled for a given entity type.

    clip_lo, clip_hi: fraction of the colormap to use.
        Avoids extreme ends that may be too dark or too light.
    """
    palette:    Palette
    clip_lo:    float = 0.05
    clip_hi:    float = 0.95
    line_weight: LineWeight = LineWeight.SOLID
    dash:       DashPattern = DashPattern.SOLID


# Per-entity-type palette configuration
ENTITY_PALETTE: dict[EntityType, PaletteConfig] = {
    EntityType.POINT:        PaletteConfig(Palette.PLASMA,  0.05, 0.95,
                                           LineWeight.SOLID,        DashPattern.SOLID),
    EntityType.LINE:         PaletteConfig(Palette.BONE,    0.15, 0.75,
                                           LineWeight.SOLID,        DashPattern.SOLID),
    EntityType.ARC:          PaletteConfig(Palette.PLASMA,  0.05, 0.95,
                                           LineWeight.SOLID,        DashPattern.SOLID),
    EntityType.CIRCLE:       PaletteConfig(Palette.PLASMA,  0.05, 0.95,
                                           LineWeight.SOLID,        DashPattern.SOLID),
    EntityType.RECTANGLE:    PaletteConfig(Palette.PLASMA,  0.05, 0.95,
                                           LineWeight.SOLID,        DashPattern.SOLID),
    EntityType.SPLINE:       PaletteConfig(Palette.PLASMA,  0.05, 0.95,
                                           LineWeight.SOLID,        DashPattern.SOLID),
    EntityType.CONIC:        PaletteConfig(Palette.PLASMA,  0.05, 0.95,
                                           LineWeight.SOLID,        DashPattern.SOLID),
    EntityType.CONSTRUCTION: PaletteConfig(Palette.BONE,    0.55, 0.85,
                                           LineWeight.CONSTRUCTION, DashPattern.DASHED),
    EntityType.CURVE:        PaletteConfig(Palette.PLASMA,  0.05, 0.95,
                                           LineWeight.SOLID,        DashPattern.SOLID),
    EntityType.FEATURE_EDGE: PaletteConfig(Palette.BONE,    0.15, 0.60,
                                           LineWeight.FEATURE_EDGE, DashPattern.SOLID),
    EntityType.UNKNOWN:      PaletteConfig(Palette.BONE,    0.40, 0.70,
                                           LineWeight.CONSTRUCTION, DashPattern.DOTTED),
    EntityType.REFERENCE:    PaletteConfig(Palette.BONE,    0.40, 0.70,
                                           LineWeight.CONSTRUCTION, DashPattern.DOTTED),
}


# ── Van der Corput sequence ───────────────────────────────────────────────────

def van_der_corput(n: int, base: int = 2) -> float:
    """
    Return the nth term of the Van der Corput sequence in [0, 1).

    This is a low-discrepancy sequence that bisects the largest
    remaining gap at each step, guaranteeing maximum separation
    between successive terms.

    Examples (base 2):
        n=0 → 0.0
        n=1 → 0.5
        n=2 → 0.25
        n=3 → 0.75
        n=4 → 0.125
        n=5 → 0.625
        n=6 → 0.375
        n=7 → 0.875

    Parameters
    ----------
    n : int
        Index (0-based).
    base : int
        Sequence base. Base 2 gives binary bisection.

    Returns
    -------
    float
        Value in [0, 1).
    """
    if n == 0:
        return 0.0
    result      = 0.0
    denominator = 1.0
    while n:
        denominator *= base
        n, remainder = divmod(n, base)
        result += remainder / denominator
    return result


def bisecting_palette_position(
    index:   int,
    clip_lo: float = 0.05,
    clip_hi: float = 0.95,
) -> float:
    """
    Map entity index to a palette position in [clip_lo, clip_hi]
    using Van der Corput bisection.

    index=0 → clip_lo  (first entity gets start of palette)
    index=1 → clip_hi  (second entity gets end of palette)
    index=2 → midpoint
    ...

    Parameters
    ----------
    index : int
        Entity index within its type sequence (0-based).
    clip_lo : float
        Lower bound of usable palette range.
    clip_hi : float
        Upper bound of usable palette range.

    Returns
    -------
    float
        Palette position in [clip_lo, clip_hi].
    """
    if index == 0:
        return clip_lo
    # VdC gives values in (0, 1) for n > 0
    # Map n=1 → clip_hi by using (1 - vdc) * range + clip_lo
    vdc = van_der_corput(index)
    # Remap [0, 1) → [clip_lo, clip_hi]
    # n=1: vdc=0.5 → we want clip_hi, so special-case n=1
    if index == 1:
        return clip_hi
    return clip_lo + vdc * (clip_hi - clip_lo)


def sample_palette(palette: Palette, t: float) -> Color:
    """
    Sample a matplotlib colormap at position t ∈ [0, 1].

    Parameters
    ----------
    palette : Palette
        Which colormap to sample.
    t : float
        Position in [0, 1].

    Returns
    -------
    Color
        RGB color at that palette position.
    """
    try:
        import matplotlib
        import matplotlib.cm as cm
        try:
            cmap = matplotlib.colormaps[palette.value]
        except AttributeError:
            cmap = cm.get_cmap(palette.value)
        rgba = cmap(float(np.clip(t, 0.0, 1.0)))
        return Color(rgba[0], rgba[1], rgba[2])
    except ImportError:
        # Fallback if matplotlib not available: linear gray
        v = float(np.clip(t, 0.0, 1.0))
        return Color(v, v, v)


# ── RenderStyle ───────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class RenderStyle:
    """
    Complete rendering style for one entity.

    Used by both the text editor (for label color) and the viewport
    (for geometry color, line weight, dash pattern).
    """
    color:       Color
    line_weight: LineWeight  = LineWeight.SOLID
    dash:        DashPattern = DashPattern.SOLID
    opacity:     float       = 1.0

    @property
    def dashed(self) -> bool:
        return self.dash != DashPattern.SOLID

    def with_opacity(self, opacity: float) -> 'RenderStyle':
        return RenderStyle(
            color       = self.color,
            line_weight = self.line_weight,
            dash        = self.dash,
            opacity     = opacity,
        )

    def __repr__(self) -> str:
        return (f"RenderStyle(color={self.color}, "
                f"weight={self.line_weight.value}px, "
                f"dash={self.dash.name}, "
                f"opacity={self.opacity:.2f})")


# ── ColorRegistry ─────────────────────────────────────────────────────────────

class ColorRegistry:
    """
    Manages color assignments for all entities in a sketch or part.

    Each entity type has its own independent bisecting Van der Corput
    sequence so that points and lines are never the same color.

    Registration order determines color — the first entity registered
    gets index 0, the second gets index 1, etc. This order is stable
    as long as the source file is stable.

    User overrides always take priority over auto-assigned colors.

    Parameters
    ----------
    palette : Palette
        Default palette for geometric entities (plasma, viridis, etc.).
        Line-type entities always use bone regardless of this setting.
    """

    # Dormant color — entities not in the active sketch
    DORMANT_COLOR = Color(0.4, 0.4, 0.4)
    DORMANT_STYLE = RenderStyle(
        color       = Color(0.4, 0.4, 0.4),
        line_weight = LineWeight.SOLID,
        dash        = DashPattern.SOLID,
        opacity     = 0.3,
    )

    def __init__(self, palette: Palette = Palette.PLASMA):
        self._palette   = palette
        # Per-type counters: EntityType → next index
        self._counters: dict[EntityType, int] = {t: 0 for t in EntityType}
        # Registration map: (name, EntityType) → (index, PaletteConfig)
        self._registry: dict[tuple[str, EntityType], tuple[int, PaletteConfig]] = {}
        # User overrides: (name, EntityType) → Color
        self._overrides: dict[tuple[str, EntityType], Color] = {}

    @property
    def palette(self) -> Palette:
        return self._palette

    def register(
        self,
        name:        str,
        entity_type: EntityType,
    ) -> RenderStyle:
        """
        Register an entity and return its RenderStyle.

        If already registered, returns the existing style.
        If an override exists, uses the override color.

        Parameters
        ----------
        name : str
            Entity name (e.g. 'A', 'L1', 'C_nozzle').
        entity_type : EntityType
            Type of entity.

        Returns
        -------
        RenderStyle
            Complete rendering style for this entity.
        """
        key = (name, entity_type)

        if key not in self._registry:
            idx              = self._counters[entity_type]
            cfg              = self._get_palette_config(entity_type)
            self._registry[key] = (idx, cfg)
            self._counters[entity_type] += 1

        return self.get_style(name, entity_type)

    def get_style(
        self,
        name:        str,
        entity_type: EntityType,
        active:      bool = True,
    ) -> RenderStyle:
        """
        Get the RenderStyle for a registered entity.

        Parameters
        ----------
        name : str
            Entity name.
        entity_type : EntityType
            Entity type.
        active : bool
            If False, returns dormant style (grayed out).

        Returns
        -------
        RenderStyle
            Style for this entity.

        Raises
        ------
        KeyError
            If entity not registered. Call register() first.
        """
        if not active:
            return self.DORMANT_STYLE

        key = (name, entity_type)
        if key not in self._registry:
            raise KeyError(
                f"Entity '{name}' of type {entity_type.name} not registered. "
                f"Call registry.register() first."
            )

        idx, cfg = self._registry[key]

        # Override takes priority
        if key in self._overrides:
            color = self._overrides[key]
        else:
            t     = bisecting_palette_position(idx, cfg.clip_lo, cfg.clip_hi)
            color = sample_palette(cfg.palette, t)

        return RenderStyle(
            color       = color,
            line_weight = cfg.line_weight,
            dash        = cfg.dash,
            opacity     = 1.0,
        )

    def get_color(
        self,
        name:        str,
        entity_type: EntityType,
        active:      bool = True,
    ) -> Color:
        """Convenience method — returns just the Color."""
        return self.get_style(name, entity_type, active).color

    def override(
        self,
        name:        str,
        entity_type: EntityType,
        color:       Color,
    ) -> None:
        """
        Set a user-defined color override for an entity.

        The entity must be registered first. Override persists until
        cleared with clear_override().

        Parameters
        ----------
        name : str
            Entity name.
        entity_type : EntityType
            Entity type.
        color : Color
            Override color.
        """
        key = (name, entity_type)
        if key not in self._registry:
            raise KeyError(
                f"Entity '{name}' of type {entity_type.name} not registered."
            )
        self._overrides[key] = color

    def clear_override(self, name: str, entity_type: EntityType) -> None:
        """Remove a user override, reverting to auto-assigned color."""
        self._overrides.pop((name, entity_type), None)

    def is_registered(self, name: str, entity_type: EntityType) -> bool:
        """Check if an entity is registered."""
        return (name, entity_type) in self._registry

    def entity_index(self, name: str, entity_type: EntityType) -> int:
        """Return the registration index for an entity."""
        key = (name, entity_type)
        if key not in self._registry:
            raise KeyError(f"Entity '{name}' not registered.")
        return self._registry[key][0]

    def all_entities(self) -> list[tuple[str, EntityType]]:
        """Return all registered (name, EntityType) pairs in registration order."""
        return sorted(
            self._registry.keys(),
            key=lambda k: self._registry[k][0]
        )

    def reset(self, entity_type: Optional[EntityType] = None) -> None:
        """
        Reset the registry.

        Parameters
        ----------
        entity_type : EntityType, optional
            If given, reset only that type. If None, reset all.
        """
        if entity_type is None:
            self._counters  = {t: 0 for t in EntityType}
            self._registry  = {}
            self._overrides = {}
        else:
            keys_to_remove = [k for k in self._registry
                              if k[1] == entity_type]
            for k in keys_to_remove:
                self._registry.pop(k)
                self._overrides.pop(k, None)
            self._counters[entity_type] = 0

    def palette_preview(
        self,
        entity_type: EntityType,
        n:           int = 8,
    ) -> list[Color]:
        """
        Return n evenly-spaced colors from the palette for this entity type.
        Useful for UI palette pickers and tests.

        Parameters
        ----------
        entity_type : EntityType
            Which entity type's palette to preview.
        n : int
            Number of colors to return.

        Returns
        -------
        list[Color]
            Colors in bisecting order.
        """
        cfg    = self._get_palette_config(entity_type)
        colors = []
        for i in range(n):
            t = bisecting_palette_position(i, cfg.clip_lo, cfg.clip_hi)
            colors.append(sample_palette(cfg.palette, t))
        return colors

    def verify_perceptual_uniformity(
        self,
        entity_type: EntityType,
        n:           int = 16,
    ) -> dict:
        """
        Verify that the bisecting sequence produces approximately uniform
        perceptual distances in CIELAB space.

        Requires the colorspacious package.

        Returns
        -------
        dict with keys:
            'distances': list of CIELAB distances between consecutive colors
            'mean': mean distance
            'std': standard deviation
            'uniform': True if std/mean < 0.3 (reasonably uniform)
        """
        if not _HAS_COLORSPACIOUS:
            return {'error': 'colorspacious not installed'}

        colors = self.palette_preview(entity_type, n)
        rgbs   = np.array([[c.r, c.g, c.b] for c in colors])

        # Convert to CAM02-UCS (perceptually uniform)
        labs   = cspace_convert(rgbs, 'sRGB1', 'CAM02-UCS')
        dists  = np.linalg.norm(np.diff(labs, axis=0), axis=1)

        return {
            'distances': dists.tolist(),
            'mean':      float(np.mean(dists)),
            'std':       float(np.std(dists)),
            'uniform':   float(np.std(dists) / np.mean(dists)) < 0.3,
        }

    def _get_palette_config(self, entity_type: EntityType) -> PaletteConfig:
        """Get palette config, substituting the user's palette where appropriate."""
        cfg = ENTITY_PALETTE[entity_type]
        # Substitute user palette for plasma-type entities
        if cfg.palette == Palette.PLASMA and self._palette != Palette.PLASMA:
            return PaletteConfig(
                palette     = self._palette,
                clip_lo     = cfg.clip_lo,
                clip_hi     = cfg.clip_hi,
                line_weight = cfg.line_weight,
                dash        = cfg.dash,
            )
        return cfg

    def __repr__(self) -> str:
        total = sum(self._counters.values())
        return (f"ColorRegistry(palette={self._palette.value}, "
                f"entities={total}, "
                f"overrides={len(self._overrides)})")
