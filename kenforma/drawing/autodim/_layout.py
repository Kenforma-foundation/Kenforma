"""
kenforma.drawing.autodim._layout
================================
Layout pass: takes the DimensionIntents emitted by ``diametral_rule``,
``linear_rule``, ``baseline_rule`` and ``pattern_position_rule``,
refines their suggested positions (sheet-bounds clamping, baseline
stacking, footprint-based collision resolution), and returns an
assembled Python snippet the user can paste into their ``.kendraw``.

D4.2.e shipped the first two refinements. The collision pass below is
the item every D4 commit deferred as "real layout-pass collision
detection is still TODO": the per-rule ``_compute_*_pos`` heuristics
place each dimension in isolation, so as soon as several dimensions
share a view their extension lines, dimension lines and value text
land on top of each other.

Two passes, in order:

1. **Heuristic pass** (D4.2.e). Spreads a baseline chain's intents so
   they don't print as identical coordinates, then clamps every
   position into the sheet.
2. **Collision pass** (this commit). Computes each intent's real
   footprint — from the same geometry helpers the annotation classes
   render from — and moves overlapping dimensions apart
   deterministically: parallel linear dimensions stack outward from
   the part in Y14.5 order (smallest span nearest the part), baseline
   chains stack outside them, and circular leaders take the first
   direction that keeps them off the dimension ladders.

The collision pass is best-effort by construction. Resolving an
intent's footprint means resolving its named faces through the view,
which needs OCC and can legitimately fail (a face that projects
edge-on has no point to anchor to). Any intent whose anchors don't
resolve keeps the placement the heuristic pass gave it, so autodim
degrades to its previous behaviour rather than failing.

The optional LLM polish that used to refine this list further was
removed before the public release (2026-09-26). Placement stays the
deterministic layout.

Public entry point: ``autodim_drawing(drawing, part, ...)``. The
``kenforma autodim`` CLI command in ``_runner.py`` calls this.
"""

from __future__ import annotations

import logging
import math
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from kenforma.drawing.document import Drawing
    from kenforma.part import Part


#: Margin from sheet edge for auto-dim text positions, in mm.
#: A dimension's value text shouldn't sit closer than this to the
#: sheet's edge. Y14.1 §4.5 recommends 10 mm minimum margins on
#: A-D size sheets; we use 15 mm for comfort.
_SHEET_MARGIN_MM: float = 15.0

#: Vertical spacing between successive baseline dimensions in a
#: stack. Smaller than BaselineDimension's BASELINE_LEVEL_STEP_MM
#: (the renderer's own stacking) because here we're only adjusting
#: ``suggested_pos`` for visual clarity in the intent list, not
#: actually placing the rendered dim lines.
_BASELINE_STACK_STEP_MM: float = 10.0


def autodim_drawing(
    drawing: 'Drawing',
    part: 'Part',
    *,
    drawing_var: str = 'd',
    part_var:    str = 'part',
    view_var_map: Optional[dict] = None,
) -> tuple:
    """Run all four deterministic rules + layout passes.

    Parameters
    ----------
    drawing, part
        The user's Drawing and Part from their .kendraw.
    drawing_var, part_var
        Variable names from the user's .kendraw source. Default 'd'
        and 'part' match the convention in examples/.
    view_var_map
        ``{id(view): variable_name}`` populated by the CLI's
        namespace introspection. Without it, view names default to
        ``view_0``/``view_1``.

    Returns
    -------
    (intents, notes)
        Same shape as a single rule's output, but with all rules'
        intents concatenated and their ``suggested_pos`` fields
        refined by the layout passes.

    Pipeline
    --------
    1. Build the FeatureCatalog from the part.
    2. Run diametral_rule, linear_rule, baseline_rule,
       pattern_position_rule.
    3. Concatenate intents and notes.
    4. Refine baseline-chain positions (level-aware stacking).
    5. Clamp every suggested_pos to sheet bounds with margin.
    6. Resolve footprint collisions between intents sharing a view.
    7. Regenerate each intent's suggested_code to reflect the final
       suggested_pos (so the printed snippet matches).
    """
    from kenforma.drawing.autodim import (
        build_feature_catalog,
        diametral_rule,
        linear_rule,
        baseline_rule,
        pattern_position_rule,
    )

    catalog = build_feature_catalog(part)
    from kenforma.drawing.autodim._hole_callout import hole_callout_plan
    callouts = hole_callout_plan(
        part, drawing, drawing_var=drawing_var, view_var_map=view_var_map,
        catalog=catalog)

    all_intents: list = []
    all_notes:   list = []
    for rule in (diametral_rule, linear_rule, baseline_rule, pattern_position_rule):
        kwargs = dict(
            catalog=catalog,
            drawing=drawing,
            drawing_var=drawing_var,
            part_var=part_var,
            view_var_map=view_var_map,
        )
        if rule is diametral_rule:
            kwargs['skip_faces'] = callouts.skip_faces
        intents, notes = rule(**kwargs)
        all_intents.extend(intents)
        all_notes.extend(notes)
    all_intents.extend(callouts.intents)

    sheet = drawing.sheet
    sheet_w = sheet.width_mm
    sheet_h = sheet.height_mm

    refined: list = []
    # Track baseline-chain depth per view so successive baseline
    # intents on the same view stack vertically.
    baseline_chain_depth: dict = {}

    for intent in all_intents:
        new_pos = intent.suggested_pos

        # ── Baseline-chain stacking ────────────────────────────────────
        # Baseline dims in a chain all share a view; give each
        # successive one a small vertical (or horizontal) offset so
        # they don't display as exactly-overlapping points in the
        # intent list output.
        if intent.kind == 'baseline':
            depth = baseline_chain_depth.get(intent.view_name, 0)
            # X-axis baselines stack downward (Y decreases); Y-axis
            # baselines stack leftward (X decreases). Heuristic
            # based on the first character of the rationale; the
            # rule itself doesn't expose axis directly on intent.
            if 'X-axis' in intent.rationale:
                new_pos = (new_pos[0], new_pos[1] - depth * _BASELINE_STACK_STEP_MM)
            elif 'Y-axis' in intent.rationale:
                new_pos = (new_pos[0] - depth * _BASELINE_STACK_STEP_MM, new_pos[1])
            baseline_chain_depth[intent.view_name] = depth + 1

        # ── Sheet-bounds clamping ──────────────────────────────────────
        clamped = _clamp_to_sheet(new_pos, sheet_w, sheet_h)

        # ── Regenerate suggested_code if pos changed ───────────────────
        if clamped == intent.suggested_pos:
            refined.append(intent)
        else:
            # Rebuild the snippet with the new pos. The rule modules
            # have the code-emit helpers; we re-invoke them with the
            # clamped position. For consistency we copy all other
            # fields verbatim.
            new_code = _regenerate_snippet(intent, clamped)
            refined.append(_replace_pos(intent, clamped, new_code))

    # ── Collision pass ─────────────────────────────────────────────────
    refined = resolve_collisions(
        refined,
        drawing=drawing,
        part=part,
        view_var_map=view_var_map,
        sheet_w=sheet_w,
        sheet_h=sheet_h,
    )

    return refined, all_notes


# ── Helpers ───────────────────────────────────────────────────────────────────

def _clamp_to_sheet(pos: tuple, sheet_w: float, sheet_h: float) -> tuple:
    """Clamp ``pos`` to ``[margin, sheet_dim - margin]`` on each axis."""
    x = max(_SHEET_MARGIN_MM, min(pos[0], sheet_w - _SHEET_MARGIN_MM))
    y = max(_SHEET_MARGIN_MM, min(pos[1], sheet_h - _SHEET_MARGIN_MM))
    return (x, y)


def _replace_pos(intent, new_pos: tuple, new_code: str):
    """Build a fresh ``DimensionIntent`` with an updated pos and code.

    DimensionIntent is frozen, so we construct a new instance rather
    than mutating in place.
    """
    from kenforma.drawing.autodim import DimensionIntent
    return DimensionIntent(
        kind=intent.kind,
        feature_refs=intent.feature_refs,
        view_name=intent.view_name,
        priority=intent.priority,
        suggested_pos=new_pos,
        rationale=intent.rationale,
        suggested_code=new_code,
    )


def _regenerate_snippet(intent, new_pos: tuple) -> str:
    """Re-emit the suggested_code with the clamped pos.

    Quick implementation: rewrite the pos line in the existing
    suggested_code via string match. The code format is stable enough
    (rules always emit ``    pos=(X.XXX, Y.YYY),``) that this is
    robust. A future refactor could route code generation through
    a single helper, but for D4.2.e this is the contained fix.
    """
    lines = intent.suggested_code.split('\n')
    for i, line in enumerate(lines):
        if line.lstrip().startswith('pos=('):
            indent = line[: len(line) - len(line.lstrip())]
            lines[i] = f'{indent}pos=({new_pos[0]:.3f}, {new_pos[1]:.3f}),'
            break
    return '\n'.join(lines)


def _regenerate_baseline_snippet(intent, base_offset: float) -> str:
    """Re-emit a BaselineDimension snippet with an explicit ``base_offset``.

    A baseline dimension has no ``pos``: the renderer places its
    dimension line at ``base_offset + level * BASELINE_LEVEL_STEP_MM``
    from the datum origin (see ``annotation.ordinate``). So moving a
    baseline chain out of a collision means rewriting ``base_offset``,
    not ``pos``. ``baseline_rule`` emits no ``base_offset`` line (the
    class default of 15 mm applies), so the first rewrite inserts one
    just above the ``level=`` line and later ones replace it in place.
    """
    lines = intent.suggested_code.split('\n')
    for i, line in enumerate(lines):
        stripped = line.lstrip()
        if stripped.startswith('base_offset='):
            indent = line[: len(line) - len(stripped)]
            lines[i] = f'{indent}base_offset={base_offset:.3f},'
            return '\n'.join(lines)
    # No base_offset yet: insert one. `level=` is the conventional
    # neighbour, but a single-level position dimension omits it, so
    # fall back to `axis=`, which every BaselineDimension snippet has.
    for anchor in ('level=', 'axis='):
        for i, line in enumerate(lines):
            stripped = line.lstrip()
            if stripped.startswith(anchor):
                indent = line[: len(line) - len(stripped)]
                lines.insert(i, f'{indent}base_offset={base_offset:.3f},')
                return '\n'.join(lines)
    return intent.suggested_code


# ── Footprint geometry ────────────────────────────────────────────────────────
#
# The layout pass needs to know how much sheet a dimension actually
# covers before it is rendered. Rather than guess, every footprint here
# is computed from the SAME geometry helpers the annotation classes
# render from — ``dimension._compute_geometry`` for linear dimensions,
# ``ordinate.compute_baseline_geometry`` for baseline stacks, and
# ``radial._compute_leader_geometry`` for circular ones. If a
# renderer's geometry changes, these footprints follow it.
#
# A footprint is a small set of axis-aligned rectangles, one per drawn
# element: each extension line, the dimension line or leader, and the
# value-text box. An AABB over-estimates a diagonal line's coverage,
# which is the safe direction to be wrong in — the pass may separate
# two dimensions that would just barely have cleared, but it never
# reports an overlapping pair as clear.

#: Minimum gap between two dimensions' footprints, in mm. Y14.5 §1.7.2
#: asks for visible separation between adjacent dimension elements
#: without fixing a number; 2 mm reads as a clear gap at 1:1 on a
#: B-size sheet.
_FOOTPRINT_CLEARANCE_MM: float = 2.0

#: Perpendicular distance from the part outline to the FIRST
#: (innermost) dimension line in a stack. Y14.5 §1.7.2 recommends at
#: least 10 mm (0.4 in) from the outline; 12 mm leaves room for the
#: innermost dimension's value text without crowding the view.
_FIRST_DIM_LINE_OFFSET_MM: float = 12.0

#: Perpendicular spacing between successive parallel dimension lines.
#: Matches BASELINE_LEVEL_STEP_MM so a linear stack and a baseline
#: stack on the same view read as one uniform ladder, per Y14.5
#: §1.7.2's "uniform spacing" requirement.
_DIM_LINE_STACK_STEP_MM: float = 10.0

#: Average glyph advance as a fraction of the font size, for the
#: sans-serif face the SVG backend asks for. Digits and the ± glyph in
#: a dimension value run 0.5-0.6 em; 0.62 keeps the estimated text box
#: a little wider than the real one.
_TEXT_ADVANCE_RATIO: float = 0.62

#: Characters allowed for the tolerance suffix (" ±0.025") when
#: estimating a value-text width from the nominal distance alone. The
#: exact suffix depends on the Tolerance object, which the layout pass
#: does not construct.
_TOLERANCE_TEXT_CHARS: int = 8

#: Half-width given to a drawn line when it becomes a rectangle. The
#: dimension-line stroke is 0.25 mm; 0.35 mm covers the stroke plus
#: the arrowhead half-width at the ends.
_LINE_HALF_WIDTH_MM: float = 0.35

#: Candidate directions for a circular dimension's leader, in degrees
#: from +X, tried in this order so the result is stable. Diagonals
#: first: they keep the leader clear of the horizontal and vertical
#: dimension ladders, which run along the axis directions.
_LEADER_ANGLES_DEG: tuple = (45.0, 135.0, 225.0, 315.0,
                             0.0, 90.0, 180.0, 270.0)

#: Leader reaches to try at each angle, measured from the circle's
#: centre in mm. Short leaders first — Y14.5 keeps a callout near its
#: feature.
_LEADER_REACHES_MM: tuple = (18.0, 30.0, 45.0)

#: Room a baseline chain needs beyond its outermost dimension line:
#: the extension-line overshoot plus the value text above it. Used to
#: keep a chain inside the sheet margin.
_CHAIN_HEADROOM_MM: float = 10.0


@dataclass(frozen=True)
class Rect:
    """An axis-aligned rectangle in sheet mm, lower-left origin."""

    x0: float
    y0: float
    x1: float
    y1: float

    @staticmethod
    def around(points, pad: float = 0.0) -> 'Rect':
        """Smallest rectangle containing every point, grown by ``pad``."""
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        return Rect(min(xs) - pad, min(ys) - pad,
                    max(xs) + pad, max(ys) + pad)

    @staticmethod
    def segment(p: tuple, q: tuple,
                half_width: float = _LINE_HALF_WIDTH_MM) -> 'Rect':
        """The AABB of a drawn line segment from ``p`` to ``q``."""
        return Rect.around((p, q), pad=half_width)

    def overlaps(self, other: 'Rect', clearance: float = 0.0) -> bool:
        """True when the two rectangles come within ``clearance`` mm."""
        return not (
            self.x1 + clearance <= other.x0
            or other.x1 + clearance <= self.x0
            or self.y1 + clearance <= other.y0
            or other.y1 + clearance <= self.y0
        )


#: What a footprint rectangle is: the value text, a dimension line or
#: leader, or an extension line. The role decides whether an overlap
#: is a defect — see ``_roles_collide``.
ROLE_TEXT:      str = 'text'
ROLE_LINE:      str = 'line'
ROLE_EXTENSION: str = 'extension'


@dataclass(frozen=True)
class FootprintElement:
    """One drawn rectangle of a dimension, tagged with its role."""

    rect: Rect
    role: str


def _roles_collide(a: str, b: str) -> bool:
    """Whether an overlap between two element roles is a real defect.

    Not every overlap is a problem on an engineering drawing:

    - **Text over text** makes both values unreadable, and **text over
      a dimension line** puts a value on someone else's dimension.
      Both are defects.
    - **Dimension line over dimension line** is a defect: two parallel
      dimensions sharing a line cannot be told apart, which is exactly
      what the Y14.5 §1.7.2 ladder exists to prevent. A leader counts
      as a dimension line here.
    - **Extension lines overlap constantly and legitimately.** They run
      from the feature outward past every rung of a ladder, so the
      inner rungs' text and dimension lines necessarily cross the outer
      rungs' extension lines — that is what a dimension ladder looks
      like. Y14.5 §1.7.8 anticipates the crossings explicitly
      ("extension lines should not be broken except where they cross
      dimension lines"). Counting them would make the pass chase
      crossings it cannot remove and should not try to.

    So an extension line never triggers a collision; everything else
    overlapping anything else does.
    """
    return a != ROLE_EXTENSION and b != ROLE_EXTENSION


@dataclass(frozen=True)
class DimensionFootprint:
    """Every rectangle one rendered dimension covers on the sheet.

    ``elements`` holds one entry per drawn element — the extension
    lines, the dimension line or leader, and the value-text box — each
    tagged with its role. Two dimensions collide when a pair of their
    elements both overlap geometrically and have roles for which an
    overlap is a defect (see ``_roles_collide``).
    """

    elements: tuple

    @property
    def rects(self) -> tuple:
        """The bare rectangles, for callers that only need geometry."""
        return tuple(e.rect for e in self.elements)

    @property
    def bounds(self) -> Rect:
        """One rectangle containing the whole footprint."""
        pts = []
        for r in self.rects:
            pts.append((r.x0, r.y0))
            pts.append((r.x1, r.y1))
        return Rect.around(pts)

    def overlaps(self, other: 'DimensionFootprint',
                 clearance: float = _FOOTPRINT_CLEARANCE_MM) -> bool:
        if not self.elements or not other.elements:
            return False
        # Cheap reject on the bounds before the per-element test.
        if not self.bounds.overlaps(other.bounds, clearance):
            return False
        for a in self.elements:
            for b in other.elements:
                if not _roles_collide(a.role, b.role):
                    continue
                if a.rect.overlaps(b.rect, clearance):
                    return True
        return False


def _text_rect(centre: tuple, text_len: int, angle_deg: float) -> Rect:
    """AABB of a value-text box centred at ``centre``, rotated ``angle_deg``.

    The SVG backend anchors dimension text with ``text-anchor="middle"``
    on the baseline, so the box runs half its width either side of
    ``centre`` along the text direction and one text height above the
    baseline.
    """
    from kenforma.drawing.backend._styles import DIM_TEXT_HEIGHT

    width  = max(text_len, 1) * DIM_TEXT_HEIGHT * _TEXT_ADVANCE_RATIO
    height = DIM_TEXT_HEIGHT
    rad = math.radians(angle_deg)
    ux, uy = math.cos(rad), math.sin(rad)      # along the text
    nx, ny = -uy, ux                            # up from the baseline
    cx, cy = centre
    corners = []
    for along in (-0.5 * width, 0.5 * width):
        for up in (0.0, height):
            corners.append((cx + along * ux + up * nx,
                            cy + along * uy + up * ny))
    return Rect.around(corners)


def value_text_len(distance_mm: float, precision: int = 3) -> int:
    """Characters in a rendered dimension value, nominal + tolerance."""
    return len(f'{distance_mm:.{precision}f}') + _TOLERANCE_TEXT_CHARS


# ── Per-kind footprints, from the renderers' own geometry ─────────────────────

def footprint_linear(a: tuple, b: tuple, pos: tuple,
                     text_len: int) -> DimensionFootprint:
    """Footprint of a ``LinearDimension`` with endpoints ``a`` and ``b``
    and its value text at ``pos``.

    Delegates to ``annotation.dimension._compute_geometry`` so the
    extension lines, dimension line and text placement are exactly the
    ones the backend will draw.
    """
    from kenforma.drawing.annotation.dimension import _compute_geometry

    if math.hypot(b[0] - a[0], b[1] - a[1]) < 1e-6:
        # Coincident endpoints: the renderer draws nothing.
        return DimensionFootprint(elements=())
    geom = _compute_geometry(a=a, b=b, pos=pos)
    return DimensionFootprint(elements=(
        FootprintElement(Rect.segment(geom.ext_a_start, geom.ext_a_end),
                         ROLE_EXTENSION),
        FootprintElement(Rect.segment(geom.ext_b_start, geom.ext_b_end),
                         ROLE_EXTENSION),
        FootprintElement(Rect.segment(geom.dim_a, geom.dim_b), ROLE_LINE),
        FootprintElement(_text_rect(geom.text_pos, text_len,
                                    geom.text_angle), ROLE_TEXT),
    ))


def footprint_baseline(origin: tuple, feature: tuple, axis: str,
                       level: int, base_offset: float,
                       text_len: int) -> DimensionFootprint:
    """Footprint of one ``BaselineDimension`` in a stack.

    Delegates to ``annotation.ordinate.compute_baseline_geometry`` —
    the same helper ``BaselineDimension.render`` uses — so the level
    stacking and extension-line projection match the rendered result.
    """
    from kenforma.drawing.annotation.ordinate import compute_baseline_geometry

    geom = compute_baseline_geometry(
        origin=origin, feature=feature, axis=axis,
        level=level, base_offset=base_offset,
    )
    return DimensionFootprint(elements=(
        FootprintElement(Rect.segment(geom.ext_o_start, geom.ext_o_end),
                         ROLE_EXTENSION),
        FootprintElement(Rect.segment(geom.ext_f_start, geom.ext_f_end),
                         ROLE_EXTENSION),
        FootprintElement(Rect.segment(geom.dim_a, geom.dim_b), ROLE_LINE),
        # A baseline dimension line is axis-aligned, so its text always
        # reads left-to-right and the box is unrotated.
        FootprintElement(_text_rect(geom.text_pos, text_len, 0.0),
                         ROLE_TEXT),
    ))


def footprint_circular(centre: tuple, radius: float, pos: tuple,
                       text_len: int) -> DimensionFootprint:
    """Footprint of a ``RadialDimension`` / ``DiametralDimension``.

    Delegates to ``annotation.radial._compute_leader_geometry``. The
    circle itself belongs to the view, not the annotation, so only the
    leader and the value text count toward the footprint.
    """
    from kenforma.drawing.annotation.radial import _compute_leader_geometry

    geom = _compute_leader_geometry(
        centre=centre, radius=radius, text_pos=pos,
    )
    if geom is None:
        # Text sits on the centre; the renderer skips it entirely.
        return DimensionFootprint(elements=())
    return DimensionFootprint(elements=(
        # A leader counts as a dimension line: Y14.5 does not want it
        # running along or across another dimension's line.
        FootprintElement(Rect.segment(geom.leader_start, geom.leader_end),
                         ROLE_LINE),
        FootprintElement(_text_rect(geom.text_pos, text_len, 0.0),
                         ROLE_TEXT),
    ))


# ── Anchors: what a dimension attaches to, independent of its position ───────

@dataclass(frozen=True)
class DimensionAnchor:
    """Resolved sheet-mm geometry an intent is anchored to.

    Separating the anchor from the placement is what makes the
    collision pass testable without OCC: resolving the anchor needs
    the view's HLR data, but every placement decision below
    (``place_intents``) is pure arithmetic on these numbers.
    """

    view_name: str
    kind:      str                  # 'linear' | 'baseline' | 'circular'
    a:         tuple                # linear/baseline: first point; circular: centre
    b:         Optional[tuple] = None   # linear/baseline: second point
    radius:    float = 0.0          # circular only
    axis:      Optional[str] = None     # baseline only: 'x' or 'y'
    level:     int = 0              # baseline only
    text_len:  int = 12

    @property
    def span(self) -> float:
        """Measured length of the dimension, for Y14.5 stack ordering."""
        if self.b is None:
            return 0.0
        if self.kind == 'baseline':
            if self.axis == 'x':
                return abs(self.b[0] - self.a[0])
            return abs(self.b[1] - self.a[1])
        return math.hypot(self.b[0] - self.a[0], self.b[1] - self.a[1])

    @property
    def points(self) -> tuple:
        """The anchor points, for computing a view's part envelope."""
        if self.b is None:
            cx, cy = self.a
            r = self.radius
            return ((cx - r, cy - r), (cx + r, cy + r))
        return (self.a, self.b)


_AXIS_RE  = re.compile(r"axis='([xy])'")
_LEVEL_RE = re.compile(r'level=(\d+)')

#: One dimension anchor inside a generated snippet: a named face, and
#: optionally the index of one of its bounding edges. Matches both
#: ``part.named_face('F')`` and ``part.named_face('F').edges[N]``.
_ANCHOR_RE = re.compile(
    r"named_face\('([^']+)'\)(?:\.edges\[(\d+)\])?"
)


def _snippet_anchors(code: str) -> list:
    """Parse a snippet's dimension anchors, in the order they appear.

    Returns ``[(face_id, edge_index_or_None), ...]`` — one entry per
    ``named_face(...)`` reference. The snippet is what the user pastes
    and what the renderer executes, so reading the anchors back out of
    it is what keeps a footprint honest: an intent that anchors on an
    edge is measured at that edge, not at the face centroid its
    ``feature_refs`` names.
    """
    return [
        (m.group(1), int(m.group(2)) if m.group(2) is not None else None)
        for m in _ANCHOR_RE.finditer(code)
    ]


def _resolve_anchor_point(view, part, face_id: str,
                          edge_index: Optional[int]) -> tuple:
    """Resolve one parsed anchor to a sheet-mm point."""
    from kenforma.drawing.annotation.dimension import _view_point_to_sheet

    return _view_point_to_sheet(_resolve_anchor_view_point(view, part, face_id, edge_index))


def _resolve_anchor_local(view, part, face_id: str,
                          edge_index: Optional[int]) -> tuple:
    """Resolve one parsed anchor to view-local millimetres."""
    return _resolve_anchor_view_point(view, part, face_id, edge_index).resolve()


def _resolve_anchor_view_point(view, part, face_id: str, edge_index: Optional[int]):
    face = part.named_face(face_id)
    if edge_index is None:
        return view.endpoint(face, at='centroid')
    return view.endpoint(face.edges[edge_index], at='midpoint')


def _local_to_sheet(view, xy: tuple) -> tuple:
    """Map a view-local 2D point to sheet mm.

    Needed here because a circle's centre arrives as a bare local
    coordinate rather than as a ViewPoint, so there is nothing to hand
    to the ViewPoint door onto the same transform.

    This used to spell the arithmetic out, and said so: "mirrors the
    transform in ``annotation.dimension._view_point_to_sheet`` and
    ``annotation.radial._CircularDimension._resolve``". It now calls the
    one on the view, which is where D5.3 put it.

    A view with no projected geometry now raises ``UnboundFaceError``
    from ``to_sheet`` rather than a ``TypeError`` from unpacking a
    ``None`` bbox — the same named failure every other anchor path
    already produces, and one the backend's skip guard knows.
    """
    return view.to_sheet(xy)


def _views_by_name(drawing, view_var_map: Optional[dict]) -> dict:
    """Invert ``{id(view): name}`` into ``{name: view}``.

    Falls back to the rules' ``view_0``/``view_1`` naming so an intent
    written without a view_var_map still finds its view.
    """
    out: dict = {}
    views = list(getattr(drawing, 'views', []) or [])
    mapping = view_var_map or {}
    for i, v in enumerate(views):
        out.setdefault(mapping.get(id(v), f'view_{i}'), v)
    return out


def _callout_text_len(intent, part, drawing=None) -> int:
    """Character width of the callout the snippet will letter."""
    import re

    from kenforma.drawing.annotation.hole_callout import format_hole_callout

    ref = intent.feature_refs[0] if intent.feature_refs else ''
    name = ref
    for suffix in ('.wall', '.bore'):
        if ref.endswith(suffix):
            name = ref[: -len(suffix)]
            break
    params = {}
    getter = getattr(part, 'get_feature', None)
    if callable(getter):
        node = getter(name)
        if node is not None:
            params = getattr(node, 'params', None) or {}
    match = re.search(r'\bcount=(\d+)', intent.suggested_code or '')
    count = int(match.group(1)) if match else 1
    dim_units = None
    if drawing is not None:
        from kenforma.drawing.annotation.units import effective_dim_units
        dim_units = effective_dim_units(drawing)
    try:
        if dim_units is not None:
            return len(format_hole_callout(
                params, dim_units=dim_units, count=count))
        units = 'inch' if "units='inch'" in (intent.suggested_code or '') else 'mm'
        return len(format_hole_callout(params, units=units, count=count))
    except (TypeError, ValueError):
        return 12


def _anchor_for_intent(intent, *, view, part, drawing=None) -> Optional[DimensionAnchor]:
    """Resolve one intent's anchor geometry, or None if it can't be.

    Resolution runs the view's HLR pipeline and the named-face
    binding, either of which can legitimately fail — most commonly
    because the referenced face projects edge-on in this view and so
    has no point to anchor to. A failure here is not an error: the
    intent simply keeps its heuristic placement, so the broad except
    is deliberate.
    """
    from kenforma.drawing.annotation.dimension import _view_point_to_sheet

    try:
        if intent.kind in ('diametral', 'radial', 'hole_callout'):
            circle = view.circle(part.named_face(intent.feature_refs[0]))
            (cx, cy), radius_mm = circle.resolve()
            scale = view.effective_scale
            if intent.kind == 'hole_callout':
                text_len = _callout_text_len(intent, part, drawing=drawing)
            else:
                text_len = value_text_len(2.0 * radius_mm) + 3   # '4× ⌀'
            return DimensionAnchor(
                view_name=intent.view_name,
                kind='circular',
                a=_local_to_sheet(view, (cx, cy)),
                radius=radius_mm * scale,
                text_len=text_len,
            )

        anchors = _snippet_anchors(intent.suggested_code)
        if len(anchors) < 2:
            return None
        pa = _resolve_anchor_point(view, part, *anchors[0])
        pb = _resolve_anchor_point(view, part, *anchors[1])
        text_span = None
        if getattr(view, '_breaks', None):
            to_source = getattr(view, 'to_source_local', None)
            if callable(to_source):
                la = _resolve_anchor_local(view, part, *anchors[0])
                lb = _resolve_anchor_local(view, part, *anchors[1])
                sa = to_source(la)
                sb = to_source(lb)
                text_span = math.hypot(sb[0] - sa[0], sb[1] - sa[1])

        if intent.kind == 'baseline':
            axis_m  = _AXIS_RE.search(intent.suggested_code)
            level_m = _LEVEL_RE.search(intent.suggested_code)
            kwargs = dict(
                kind='baseline',
                axis=axis_m.group(1) if axis_m else 'x',
                level=int(level_m.group(1)) if level_m else 0,
            )
        else:
            kwargs = dict(kind='linear')

        # The value-text width depends on the measured distance, which
        # is DimensionAnchor.span — so build once to measure, then
        # again with the text length filled in.
        measured = DimensionAnchor(
            view_name=intent.view_name, a=pa, b=pb, **kwargs)
        span = text_span if text_span is not None else measured.span
        return DimensionAnchor(
            view_name=intent.view_name, a=pa, b=pb,
            text_len=value_text_len(span), **kwargs)
    except Exception as exc:
        from kenforma.drawing.view.orthographic import UnknownEndpointError
        if isinstance(exc, UnknownEndpointError):
            logger.warning(
                'Suggest dimensions skipped an anchor inside a break: %s',
                exc,
            )
        return None


# ── Collision resolution ──────────────────────────────────────────────────────

def _lane_of(anchor: DimensionAnchor, pos: tuple) -> tuple:
    """Classify a linear dimension into a stacking lane.

    A lane is one side of one direction: every dimension in it has a
    parallel dimension line, so they form a ladder that must be spaced
    rather than overlapped. The direction is canonicalised into
    [0°, 180°) so that swapping a dimension's two endpoints does not
    change its lane, and the side is the sign of the current
    perpendicular offset — which is the side the rule's heuristic
    already chose to put the dimension on. Angles are bucketed to
    0.1° so floating-point grit in two nominally parallel dimensions
    doesn't split them into separate lanes.
    """
    ax, ay = anchor.a
    bx, by = anchor.b
    angle = math.degrees(math.atan2(by - ay, bx - ax)) % 180.0
    ux, uy = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    nx, ny = -uy, ux
    offset = (pos[0] - ax) * nx + (pos[1] - ay) * ny
    side = 1.0 if offset >= 0 else -1.0
    return (round(angle, 1), side)


def _lane_frame(lane: tuple) -> tuple:
    """Return ``(u, n, side)`` unit vectors for a lane key."""
    angle, side = lane
    rad = math.radians(angle)
    ux, uy = math.cos(rad), math.sin(rad)
    return ((ux, uy), (-uy, ux), side)


def resolve_collisions(
    intents: list,
    *,
    drawing,
    part,
    view_var_map: Optional[dict] = None,
    sheet_w: float,
    sheet_h: float,
) -> list:
    """Move overlapping dimensions apart, deterministically.

    Works one view at a time. Within a view:

    1. **Parallel linear dimensions** are grouped into lanes (one side
       of one direction) and stacked outward from the part envelope,
       smallest span nearest the part, at uniform spacing — Y14.5
       §1.7.2's ladder.
    2. **Baseline chains** stack outside the linear ladder on the same
       side, keeping the chain's own level spacing.
    3. **Circular leaders** take the first candidate direction whose
       footprint clears everything already placed.

    Every intent that can't be resolved (its anchors don't project in
    this view) keeps the placement it arrived with. The return value is
    a new list; input intents are never mutated.

    Determinism: intents are visited in a fixed order (sorted lane
    keys, then span then feature_refs within a lane), candidate leader
    directions are tried in a fixed order, and no dict iteration order
    reaches a placement decision. The same input always gives the same
    output.
    """
    anchors = resolve_anchors(
        intents, drawing=drawing, part=part, view_var_map=view_var_map)
    return place_intents(
        intents, anchors, sheet_w=sheet_w, sheet_h=sheet_h)


def resolve_anchors(
    intents: list,
    *,
    drawing,
    part,
    view_var_map: Optional[dict] = None,
) -> dict:
    """Resolve every intent's anchor geometry through its view.

    Returns ``{index: DimensionAnchor}``, holding only the intents
    whose named faces actually project in the view they were assigned
    to. This is the one OCC-dependent step of the layout pass; the
    placement that follows is pure arithmetic.
    """
    views = _views_by_name(drawing, view_var_map)
    if not views:
        return {}
    anchors: dict = {}
    for i, intent in enumerate(intents):
        view = views.get(intent.view_name)
        if view is None:
            continue
        anchor = _anchor_for_intent(
            intent, view=view, part=part, drawing=drawing)
        if anchor is not None:
            anchors[i] = anchor
    return anchors


def place_intents(
    intents: list,
    anchors: dict,
    *,
    sheet_w: float,
    sheet_h: float,
) -> list:
    """Place intents given their resolved anchors. Pure arithmetic.

    ``anchors`` maps an index in ``intents`` to its
    ``DimensionAnchor``; an index that is absent keeps the placement it
    arrived with. Split out from ``resolve_collisions`` so the layout
    decisions can be tested against hand-built anchors, with no view,
    part or OCC involved.
    """
    result = list(intents)
    if not anchors:
        return result

    by_view: dict = {}
    for i in sorted(anchors):
        by_view.setdefault(anchors[i].view_name, []).append(i)

    for view_name in sorted(by_view):
        _place_one_view(result, anchors, by_view[view_name],
                        sheet_w, sheet_h)

    return result


def baseline_chain_key(anchor: DimensionAnchor) -> tuple:
    """Identity of the baseline chain an anchor belongs to.

    Every ``BaselineDimension`` measuring from the same datum origin
    along the same axis is one chain. Chain members are exempt from
    the collision rules: per Y14.5 §1.8.15 they deliberately share the
    datum's extension line and are separated by their ``level``, so
    their footprints overlap by construction and must not be pushed
    apart.
    """
    return (anchor.view_name, anchor.axis, anchor.a)


def overlapping_pairs(
    intents: list,
    anchors: dict,
    placements: Optional[dict] = None,
) -> list:
    """Distinct dimensions whose footprints overlap, as ``[(i, j), ...]``.

    Pairs are reported only for intents sharing a view and only for
    intents whose anchors resolved. Two members of the same baseline
    chain are never reported: see ``baseline_chain_key``.

    ``placements`` optionally overrides the base_offset used for a
    baseline index; without it the offset is read back from the
    intent's snippet, which is where the layout pass wrote it.
    """
    fps = footprints_for_intents(intents, anchors, placements)
    pairs = []
    for i in sorted(fps):
        for j in sorted(fps):
            if j <= i:
                continue
            if anchors[i].view_name != anchors[j].view_name:
                continue
            if (anchors[i].kind == 'baseline'
                    and anchors[j].kind == 'baseline'
                    and baseline_chain_key(anchors[i])
                    == baseline_chain_key(anchors[j])):
                continue
            if fps[i].overlaps(fps[j]):
                pairs.append((i, j))
    return pairs


def footprints_for_intents(
    intents: list,
    anchors: dict,
    placements: Optional[dict] = None,
) -> dict:
    """``{index: DimensionFootprint}`` for every intent with an anchor."""
    placements = placements or {}
    out: dict = {}
    for i in sorted(anchors):
        anchor = anchors[i]
        intent = intents[i]
        if anchor.kind == 'circular':
            out[i] = footprint_circular(
                anchor.a, anchor.radius, intent.suggested_pos,
                anchor.text_len)
        elif anchor.kind == 'baseline':
            base_offset = placements.get(
                i, _base_offset_in(intent.suggested_code))
            out[i] = footprint_baseline(
                anchor.a, anchor.b, anchor.axis, anchor.level,
                base_offset, anchor.text_len)
        else:
            out[i] = footprint_linear(
                anchor.a, anchor.b, intent.suggested_pos, anchor.text_len)
    return out


#: ``BaselineDimension.base_offset``'s class default, used when a
#: snippet doesn't carry an explicit one.
_DEFAULT_BASE_OFFSET_MM: float = 15.0

_BASE_OFFSET_RE = re.compile(r'base_offset=([-\d.]+)')


def _base_offset_in(code: str) -> float:
    """Read a baseline snippet's base_offset, or the class default."""
    m = _BASE_OFFSET_RE.search(code)
    return float(m.group(1)) if m else _DEFAULT_BASE_OFFSET_MM


def _place_one_view(result: list, anchors: dict, idxs: list,
                    sheet_w: float, sheet_h: float) -> None:
    """Place every resolvable intent on one view. Mutates ``result``."""
    # The part envelope: the area the dimensioned features occupy on
    # the sheet. Dimension ladders start outside it.
    envelope = Rect.around(
        [p for i in idxs for p in anchors[i].points]
    )
    env_centre = (0.5 * (envelope.x0 + envelope.x1),
                  0.5 * (envelope.y0 + envelope.y1))

    placed: list = []

    linear_idxs   = [i for i in idxs if anchors[i].kind == 'linear']
    baseline_idxs = [i for i in idxs if anchors[i].kind == 'baseline']
    circular_idxs = [i for i in idxs if anchors[i].kind == 'circular']

    # ── 1. Linear ladders ─────────────────────────────────────────────
    lanes: dict = {}
    for i in linear_idxs:
        lane = _lane_of(anchors[i], result[i].suggested_pos)
        lanes.setdefault(lane, []).append(i)

    # How far each lane has been built out, as a perpendicular
    # coordinate measured from the envelope centre. Baselines continue
    # the same ladder, so this is shared between steps 1 and 2.
    lane_extent: dict = {}

    for lane in sorted(lanes):
        members = sorted(
            lanes[lane],
            key=lambda i: (round(anchors[i].span, 6), anchors[i].a,
                           tuple(result[i].feature_refs)),
        )
        _, n, side = _lane_frame(lane)
        base = _envelope_extent(envelope, env_centre, n, side) \
            + _FIRST_DIM_LINE_OFFSET_MM

        # A lane with one dimension that already sits clear is left
        # exactly where it is — the pass exists to fix collisions, not
        # to churn positions the rules got right. A lane with two or
        # more parallel dimensions is always laddered, because Y14.5
        # §1.7.2 wants them uniformly spaced and ordered whether or
        # not they happen to touch.
        if len(members) == 1:
            only = members[0]
            anchor = anchors[only]
            fp = footprint_linear(
                anchor.a, anchor.b, result[only].suggested_pos,
                anchor.text_len)
            if _is_clear(fp, placed) and _within_sheet(fp, sheet_w, sheet_h):
                placed.append(fp)
                lane_extent[lane] = _perp_of(
                    result[only].suggested_pos, env_centre, n) * side
                continue

        target = base
        for i in members:
            anchor = anchors[i]

            def build(offset, anchor=anchor):
                p = _clamp_to_sheet(
                    _pos_for_perp(anchor, env_centre, n, side * offset),
                    sheet_w, sheet_h)
                return footprint_linear(
                    anchor.a, anchor.b, p, anchor.text_len)

            target, fp = _push_clear(
                build, target, _DIM_LINE_STACK_STEP_MM, placed)
            pos = _clamp_to_sheet(
                _pos_for_perp(anchor, env_centre, n, side * target),
                sheet_w, sheet_h)
            _apply_pos(result, i, pos)
            placed.append(fp)
            target += _DIM_LINE_STACK_STEP_MM
        lane_extent[lane] = target - _DIM_LINE_STACK_STEP_MM

    # ── 2. Baseline chains, outside the linear ladder ─────────────────
    # A chain is placed as a unit: its members share the datum
    # extension line by construction (Y14.5 §1.8.15), so they are
    # never separated from each other, and the union of their
    # footprints is what later dimensions have to clear.
    chains: dict = {}
    for i in baseline_idxs:
        chains.setdefault(baseline_chain_key(anchors[i]), []).append(i)

    for key in sorted(chains, key=lambda k: (k[1] or '', k[2])):
        members = sorted(chains[key], key=lambda i: anchors[i].level)
        axis = key[1]
        chain_rects: list = []
        # A baseline dimension line offsets along +Y for an X-axis
        # measurement and +X for a Y-axis one (annotation.ordinate).
        # The lane key has to name that same direction in the frame
        # `_lane_frame` uses, where the perpendicular of a canonical
        # direction u is (-u.y, u.x): for a vertical dimension
        # (angle 90) that perpendicular points along -X, so reaching
        # +X is side -1, not +1. Getting this sign wrong puts a
        # baseline chain in a different lane from the parallel linear
        # dimensions it is supposed to stack outside of.
        n = (0.0, 1.0) if axis == 'x' else (1.0, 0.0)
        lane = (0.0, 1.0) if axis == 'x' else (90.0, -1.0)
        outer = lane_extent.get(lane)
        floor = _envelope_extent(envelope, env_centre, n, 1.0) \
            + _FIRST_DIM_LINE_OFFSET_MM
        # Whatever else happens, a chain sits outside everything
        # already laddered in its lane. This is the one constraint the
        # sheet cap below may not override: two dimensions sharing a
        # line are unreadable, while one reaching past the margin is
        # merely badly placed.
        keep_out = (outer + _DIM_LINE_STACK_STEP_MM) \
            if outer is not None else None
        if keep_out is not None:
            floor = max(floor, keep_out)

        # Otherwise pull the chain in so it stays on the sheet. A
        # baseline dimension has no pos to clamp — its position comes
        # entirely from base_offset and level — so the cap has to
        # happen here.
        top_level = max(anchors[i].level for i in members)
        capped = (_sheet_headroom(env_centre, n, sheet_w, sheet_h)
                  - _CHAIN_HEADROOM_MM
                  - top_level * _DIM_LINE_STACK_STEP_MM)
        floor = min(floor, capped)
        if keep_out is not None:
            floor = max(floor, keep_out)

        # Push the whole chain out together until every member clears
        # what is already placed — the chain moves as a unit, so its
        # own members' overlaps don't count (they share the datum
        # extension line by design).
        def build_chain(floor_value):
            elements = []
            for i in members:
                anchor = anchors[i]
                origin_perp = ((anchor.a[0] - env_centre[0]) * n[0]
                               + (anchor.a[1] - env_centre[1]) * n[1])
                fp = footprint_baseline(
                    anchor.a, anchor.b, axis, anchor.level,
                    floor_value - origin_perp, anchor.text_len)
                elements.extend(fp.elements)
            return DimensionFootprint(elements=tuple(elements))

        # Preferred side first, then the mirror. A view can simply run
        # out of sheet on one side — the bracket's top view has its
        # hole chain and a position dim competing for the same strip
        # above the part — and BaselineDimension takes a negative
        # base_offset to put the dimension line on the other side of
        # its datum, so the mirror is a placement the renderer already
        # supports rather than a special case.
        mirror = -(_envelope_extent(envelope, env_centre, n, -1.0)
                   + _FIRST_DIM_LINE_OFFSET_MM)
        candidates = [(floor, _DIM_LINE_STACK_STEP_MM),
                      (mirror, -_DIM_LINE_STACK_STEP_MM)]
        chosen = None
        for start, step in candidates:
            value, fp = _push_clear(build_chain, start, step, placed)
            if _is_clear(fp, placed) and _within_sheet(fp, sheet_w, sheet_h):
                chosen = (value, fp)
                break
            if chosen is None:
                chosen = (value, fp)      # best effort so far
        floor, chain_fp = chosen

        for i in members:
            anchor = anchors[i]
            origin_perp = ((anchor.a[0] - env_centre[0]) * n[0]
                           + (anchor.a[1] - env_centre[1]) * n[1])
            # compute_baseline_geometry adds level * STEP itself, so
            # base_offset only has to lift the chain's level 0.
            base_offset = floor - origin_perp
            fp = footprint_baseline(
                anchor.a, anchor.b, axis, anchor.level,
                base_offset, anchor.text_len)
            _apply_baseline(result, i, base_offset, fp)
            chain_rects.extend(fp.elements)
        # The chain enters `placed` once, as one composite region.
        placed.append(DimensionFootprint(elements=tuple(chain_rects)))
        lane_extent[lane] = floor + \
            (max(anchors[i].level for i in members)) * _DIM_LINE_STACK_STEP_MM

    # ── 3. Circular leaders, into whatever space is left ──────────────
    for i in sorted(circular_idxs,
                    key=lambda i: (anchors[i].a, tuple(result[i].feature_refs))):
        anchor = anchors[i]
        current = result[i].suggested_pos
        current_fp = footprint_circular(
            anchor.a, anchor.radius, current, anchor.text_len)
        if _is_clear(current_fp, placed) and _within_sheet(
                current_fp, sheet_w, sheet_h):
            # Already clear — leave it exactly where it is.
            placed.append(current_fp)
            continue

        best_pos, best_fp = None, None
        for reach in _LEADER_REACHES_MM:
            for angle in _LEADER_ANGLES_DEG:
                rad = math.radians(angle)
                cand = (anchor.a[0] + (anchor.radius + reach) * math.cos(rad),
                        anchor.a[1] + (anchor.radius + reach) * math.sin(rad))
                cand = _clamp_to_sheet(cand, sheet_w, sheet_h)
                fp = footprint_circular(
                    anchor.a, anchor.radius, cand, anchor.text_len)
                if _is_clear(fp, placed) and _within_sheet(
                        fp, sheet_w, sheet_h):
                    best_pos, best_fp = cand, fp
                    break
            if best_pos is not None:
                break

        if best_pos is None:
            # Nothing is clear; keep the arriving placement rather than
            # inventing a worse one.
            placed.append(current_fp)
            continue
        _apply_pos(result, i, best_pos)
        placed.append(best_fp)


# ── Placement helpers ─────────────────────────────────────────────────────────

def _envelope_extent(envelope: Rect, centre: tuple,
                     n: tuple, side: float) -> float:
    """How far the envelope reaches from ``centre`` along ``side * n``."""
    corners = ((envelope.x0, envelope.y0), (envelope.x0, envelope.y1),
               (envelope.x1, envelope.y0), (envelope.x1, envelope.y1))
    return max(
        side * ((cx - centre[0]) * n[0] + (cy - centre[1]) * n[1])
        for cx, cy in corners
    )


def _sheet_headroom(centre: tuple, n: tuple,
                    sheet_w: float, sheet_h: float) -> float:
    """Distance from ``centre`` to the sheet margin along ``+n``."""
    limit = float('inf')
    if n[0] > 0:
        limit = min(limit, (sheet_w - _SHEET_MARGIN_MM) - centre[0])
    elif n[0] < 0:
        limit = min(limit, centre[0] - _SHEET_MARGIN_MM)
    if n[1] > 0:
        limit = min(limit, (sheet_h - _SHEET_MARGIN_MM) - centre[1])
    elif n[1] < 0:
        limit = min(limit, centre[1] - _SHEET_MARGIN_MM)
    return limit


def _perp_of(pos: tuple, centre: tuple, n: tuple) -> float:
    """Perpendicular coordinate of ``pos`` from ``centre`` along ``n``."""
    return (pos[0] - centre[0]) * n[0] + (pos[1] - centre[1]) * n[1]


def _pos_for_perp(anchor: DimensionAnchor, centre: tuple, n: tuple,
                  target_perp: float) -> tuple:
    """Text position that puts the dimension line at ``target_perp``.

    ``target_perp`` is a perpendicular coordinate measured from
    ``centre`` along ``n``. ``_compute_geometry`` derives the dimension
    line's offset from the text position, so we shift the AB midpoint
    perpendicular by the difference.
    """
    mid = (0.5 * (anchor.a[0] + anchor.b[0]),
           0.5 * (anchor.a[1] + anchor.b[1]))
    mid_perp = ((mid[0] - centre[0]) * n[0] + (mid[1] - centre[1]) * n[1])
    delta = target_perp - mid_perp
    return (mid[0] + delta * n[0], mid[1] + delta * n[1])


def _is_clear(fp: DimensionFootprint, placed: list) -> bool:
    """True when ``fp`` overlaps nothing already placed."""
    return not any(fp.overlaps(other) for other in placed)


#: How many extra rungs of clearance to try before giving up on
#: separating a dimension from what is already placed.
_MAX_PUSH_STEPS: int = 12


def _push_clear(build, start: float, step: float, placed: list) -> tuple:
    """Push a dimension outward until its footprint clears ``placed``.

    ``build(offset)`` returns the footprint the dimension would have at
    that perpendicular offset. Uniform spacing is the starting point,
    but it is not always enough: a value text box is drawn unrotated
    and centred on its dimension line, so a long value on a vertical
    dimension reaches much further sideways than the nominal rung
    spacing. Stepping out until the real footprint clears is what makes
    the ladder correct rather than merely evenly spaced.

    Returns ``(offset, footprint)`` — the first clear position, or the
    starting one if nothing within ``_MAX_PUSH_STEPS`` clears, so a
    crowded view degrades to "evenly spaced" rather than looping.
    """
    offset = start
    for _ in range(_MAX_PUSH_STEPS):
        fp = build(offset)
        if _is_clear(fp, placed):
            return offset, fp
        offset += step
    return start, build(start)


def _within_sheet(fp: DimensionFootprint, sheet_w: float,
                  sheet_h: float) -> bool:
    """True when the whole footprint sits inside the sheet margins."""
    if not fp.rects:
        return True
    b = fp.bounds
    return (b.x0 >= _SHEET_MARGIN_MM and b.y0 >= _SHEET_MARGIN_MM
            and b.x1 <= sheet_w - _SHEET_MARGIN_MM
            and b.y1 <= sheet_h - _SHEET_MARGIN_MM)


def _apply_pos(result: list, i: int, pos: tuple) -> None:
    """Rewrite one intent's suggested_pos and snippet in place."""
    intent = result[i]
    if pos == intent.suggested_pos:
        return
    result[i] = _replace_pos(intent, pos, _regenerate_snippet(intent, pos))


def _apply_baseline(result: list, i: int, base_offset: float,
                    fp: DimensionFootprint) -> None:
    """Rewrite one baseline intent's base_offset, snippet and pos.

    A baseline dimension has no ``pos`` of its own; ``suggested_pos``
    is reported to the user as where the value text will land, so it
    is set from the same geometry the footprint came from.
    """
    intent = result[i]
    # The text box is the last rect in a baseline footprint.
    text_rect = next(e.rect for e in fp.elements if e.role == ROLE_TEXT)
    text_pos = (0.5 * (text_rect.x0 + text_rect.x1), text_rect.y0)
    result[i] = _replace_pos(
        intent, text_pos, _regenerate_baseline_snippet(intent, base_offset))


# ── Output assembly ───────────────────────────────────────────────────────────

def format_autodim_output(
    intents: list,
    notes:   list,
    *,
    kendraw_path: Optional[str] = None,
) -> str:
    """Format the assembled auto-dim output as a single string for
    stdout. Mirrors what the CLI prints.

    The output has three blocks:
      1. Header (file path, summary counts)
      2. Suggested imports (so the user can copy-paste both blocks)
      3. Per-intent suggested_code blocks (grouped by kind)
      4. Notes section (info + warning messages)
    """
    lines: list = []
    if kendraw_path:
        lines.append(f'# Auto-dim suggestions for {kendraw_path}')
    else:
        lines.append('# Auto-dim suggestions')

    # Summary line.
    by_kind: dict = {}
    for i in intents:
        by_kind.setdefault(i.kind, []).append(i)
    summary_parts = [
        f'{len(by_kind.get(k, []))} {k}'
        for k in ('diametral', 'linear', 'baseline')
        if by_kind.get(k)
    ]
    summary = ', '.join(summary_parts) if summary_parts else 'no dimensions'
    lines.append(f'# {summary} + {len(notes)} note{"s" if len(notes) != 1 else ""}')
    lines.append('')

    # ── Imports block ──────────────────────────────────────────────────
    # Only include imports for kinds actually used.
    import_names = []
    if by_kind.get('diametral'):
        import_names.append('DiametralDimension')
    if by_kind.get('linear'):
        import_names.append('LinearDimension')
    if by_kind.get('baseline'):
        import_names.append('BaselineDimension')
    if import_names:
        import_names.append('BilateralTol')   # always needed if any dims
        lines.append(
            '# Add these to your .kendraw imports if not already present:'
        )
        lines.append(
            'from kenforma.drawing.annotation import (\n'
            + ',\n'.join(f'    {name}' for name in import_names)
            + ',\n)'
        )
        lines.append('')

    # ── Per-intent blocks ──────────────────────────────────────────────
    # Order: diametral first (often the most identifying), then linear,
    # then baseline chains.
    for kind in ('diametral', 'linear', 'baseline'):
        group = by_kind.get(kind, [])
        if not group:
            continue
        lines.append(f'# ── {kind.capitalize()} dimensions '
                     f'({len(group)}) ────────────────────────────')
        for intent in group:
            lines.append(intent.suggested_code)
            lines.append('')

    # ── Notes section ──────────────────────────────────────────────────
    if notes:
        lines.append('# ── Notes ────────────────────────────────────────')
        for note in notes:
            # Wrap long messages for readability.
            prefix = f'# [{note.severity}]'
            lines.append(f'{prefix} {note.message}')
        lines.append('')

    return '\n'.join(lines)
