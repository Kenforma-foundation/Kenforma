"""
kenforma.drawing.view.detail
============================
``DetailView`` — an orthographic view of a magnified region of a Part,
specified as a 3D point + radius in the part's world coordinates.

How it works
------------
``DetailView`` extends ``OrthographicView`` and reuses the entire HLR
pipeline. The difference, as with ``SectionView``, is *what shape*
gets projected:

  - ``OrthographicView.hidden_line_data()`` projects the full compound.
  - ``DetailView.hidden_line_data()`` evaluates the part, clips the
    compound to a cylinder along the look direction, then projects.

Everything downstream — face binding, polyline extraction, ``endpoint``,
``move_to``, SVG rendering of visible/hidden edges — works without
modification. The detail view is a standalone view: it doesn't *need*
a parent view to render. It does emit its own ``DETAIL A`` caption
under the view (Y14.3 §6), the same way ``SectionView`` emits
``SECTION A-A``. If the user wants a magnification circle and
"DETAIL A" callout on a sibling view, they add a separate
``DetailCallout`` annotation (see
``kenforma/drawing/annotation/detail_callout.py``).

Symbolic-first specification (option (b) per design discussion)
---------------------------------------------------------------
``DetailView`` takes 3D part-coordinate inputs (``center_3d``,
``radius_3d``) rather than 2D parent-view coordinates. The detail's
position on the sheet survives parent-view moves and rotations, and
the same DetailView can be referenced by multiple callouts on
different parent views if that ever makes sense.

Coordinates are in mm — the kenforma drawing-pipeline convention.

Sizing
------
Detail views are typically rendered larger than the parent (``scale=2.0``
or ``4.0`` are common). The view's ``scale`` attribute is honored by
the SVG backend like any other view scale; no special detail-view
handling.
"""

from __future__ import annotations

import math
import string
from dataclasses import dataclass
from typing import Optional, TYPE_CHECKING

from kenforma.drawing.view.orthographic import OrthographicView
from kenforma.drawing.view._hidden_line import (
    HiddenLineData,
    HLRError,
    HLRUnavailableError,
    _project_compound,
    _occ_available,
)

if TYPE_CHECKING:
    from kenforma.part import Part


# ── Detail letters ────────────────────────────────────────────────────────────
#
# Letter source (parallel to SectionView, #549):
#
#   A ``DetailView.label`` **names the detail**, the way Y14.3 §6's
#   "DETAIL A" names the magnified region, not the sheet. The author
#   writes it. Two sheets of one drawing set that show the same
#   region use the same letter.
#
#   If the author leaves ``label`` unset, ``Drawing.view()`` stamps the
#   next unused letter on that sheet among DetailViews (A, B, … Z,
#   then AA). A view rendered with no drawing at all falls back to A,
#   so a lone detail still captions ``DETAIL A``.
#
#   The pool is independent of ``SectionView`` letters. ``SECTION A-A``
#   names a cutting plane and ``DETAIL A`` names a circular region;
#   they are different identifiers and routinely share a sheet.

#: View-title size, matching ``SectionView``'s ``SECTION A-A``.
DETAIL_LABEL_FONT_MM: float = 4.0

#: Gap from the projected geometry's bottom edge to the caption
#: baseline, in sheet mm. Leaves ~2 mm of air under a 4 mm capital.
DETAIL_LABEL_GAP_MM: float = 6.0


def next_detail_letter(used) -> str:
    """Next unused detail letter: A–Z, then AA, AB, … ZZ.

    Same sequence as ``next_section_letter``. I/O/Q are reserved for
    *datums* (Y14.5) and revision letters have their own exclusions
    (Y14.35); neither set applies here.
    """
    taken = {str(letter).strip().upper() for letter in used}
    for letter in string.ascii_uppercase:
        if letter not in taken:
            return letter
    for first in string.ascii_uppercase:
        for second in string.ascii_uppercase:
            pair = first + second
            if pair not in taken:
                return pair
    raise ValueError('exhausted detail letters through ZZ')


def detail_caption(letter: str) -> str:
    """View title: ``DETAIL A`` from letter ``A``."""
    return f'DETAIL {letter}'


def _clip_segment_to_circle(
    p0: tuple[float, float],
    p1: tuple[float, float],
    cx: float,
    cy: float,
    r: float,
) -> tuple[tuple[float, float], tuple[float, float]] | None:
    """Analytically clip a 2D line segment to a circle ``(cx, cy, r)``."""
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    fx, fy = p0[0] - cx, p0[1] - cy
    a = dx * dx + dy * dy
    r2 = r * r
    if a <= 1e-18:
        return (p0, p1) if (fx * fx + fy * fy) <= r2 else None
    b = 2.0 * (fx * dx + fy * dy)
    c = fx * fx + fy * fy - r2
    disc = b * b - 4.0 * a * c
    if disc < 0.0:
        return None
    sq = math.sqrt(max(disc, 0.0))
    t0 = max(0.0, (-b - sq) / (2.0 * a))
    t1 = min(1.0, (-b + sq) / (2.0 * a))
    if t0 >= t1 - 1e-12:
        return None
    return ((p0[0] + t0 * dx, p0[1] + t0 * dy), (p0[0] + t1 * dx, p0[1] + t1 * dy))


def _clip_polylines_to_circle(
    polylines: list,
    cx: float,
    cy: float,
    r: float,
) -> list:
    out: list = []
    for pl in polylines or ():
        if len(pl) < 2:
            continue
        cur: list[tuple[float, float]] = []
        for i in range(len(pl) - 1):
            seg = _clip_segment_to_circle(pl[i], pl[i + 1], cx, cy, r)
            if seg is None:
                if len(cur) >= 2:
                    out.append(cur)
                cur = []
            else:
                if not cur:
                    cur = [seg[0], seg[1]]
                elif math.hypot(cur[-1][0] - seg[0][0], cur[-1][1] - seg[0][1]) <= 1e-4:
                    cur.append(seg[1])
                else:
                    if len(cur) >= 2:
                        out.append(cur)
                    cur = [seg[0], seg[1]]
        if len(cur) >= 2:
            out.append(cur)
    return out


def _clip_hlr_to_circle_2d(
    full_data: HiddenLineData,
    cx: float,
    cy: float,
    radius_mm: float,
) -> HiddenLineData:
    clipped = HiddenLineData(
        visible_sharp=_clip_polylines_to_circle(full_data.visible_sharp, cx, cy, radius_mm),
        visible_smooth=_clip_polylines_to_circle(full_data.visible_smooth, cx, cy, radius_mm),
        visible_outline=_clip_polylines_to_circle(full_data.visible_outline, cx, cy, radius_mm),
        hidden_sharp=_clip_polylines_to_circle(full_data.hidden_sharp, cx, cy, radius_mm),
        hidden_smooth=_clip_polylines_to_circle(full_data.hidden_smooth, cx, cy, radius_mm),
    )
    clipped.recompute_bbox()
    return clipped


# ── DetailView ────────────────────────────────────────────────────────────────

@dataclass
class DetailView(OrthographicView):
    """An orthographic projection of a magnified region of a Part.

    Parameters
    ----------
    part
        The Part to magnify. Inherited from ``OrthographicView``.
    projection
        Standard view name (``'front'``, ``'top'``, etc.) — same as
        ``OrthographicView``. Determines the camera direction; the
        clipping cylinder runs along this direction.
    center_3d
        The 3D point at the centre of the magnified region, in **mm**
        in part world coordinates. Same unit convention as
        ``SectionView.cutting_plane_point``: NOT metres, NOT pint —
        plain mm. See ``_section_cut.py``'s module docstring for the
        rationale (the OCC compound is mm-internal; the drawing
        pipeline is mm-throughout).
    radius_3d
        Radius of the magnified region in mm. The detail view will
        show every part feature within this radius of the axis (where
        the axis passes through ``center_3d`` parallel to the look
        direction).
    scale
        View scale. Detail views are typically rendered larger than
        their parent — ``2.0``, ``4.0``, ``10.0`` are common. Inherited
        from ``OrthographicView``; defaults to ``None`` (= inherit
        from the drawing's sheet scale, which is typically 1:1).
    label
        Detail identifying letter (``'A'``, ``'B'``, …). Names the
        magnified region, not the sheet: two views of the same region
        share a letter. ``None`` (the default) means "assign the next
        unused letter when this view is registered on a ``Drawing``";
        a view that is never registered still captions as A.
    """

    # Magnification region. ``radius_3d`` has no sensible default; the
    # ctor validates that it was set explicitly.
    center_3d: tuple = (0.0, 0.0, 0.0)
    radius_3d: float = 0.0    # required — see __post_init__

    # Detail identifying letter. None = not yet named; see
    # ``resolved_letter``. Author-supplied values are normalised in
    # ``__post_init__``.
    label: Optional[str] = None

    def __post_init__(self):
        # Defer to OrthographicView's validation.
        super().__post_init__()

        # radius_3d must be positive — we use 0.0 as the "not set"
        # sentinel since dataclasses require defaults.
        if self.radius_3d <= 0:
            raise ValueError(
                f'DetailView requires radius_3d > 0, got {self.radius_3d}. '
                f'Set the magnification radius in mm at construction.'
            )

        if self.label is not None:
            letter = str(self.label).strip().upper()
            if not letter or not letter.isalpha():
                raise ValueError(
                    f'DetailView.label must be letters (A, B, AA, …), '
                    f'got {self.label!r}'
                )
            self.label = letter

    # ── HLR override ─────────────────────────────────────────────────────────

    def hidden_line_data(self) -> HiddenLineData:
        """Project the cylinder-clipped compound and return ``HiddenLineData``.

        Cached after the first call.

        Pipeline:
          1. Evaluate the part to its OCC compound.
          2. ``clip_compound_to_cylinder`` along the look direction.
          3. Project the clipped compound via ``_project_compound``.
        """
        if self._hidden_line_data is not None:
            return self._hidden_line_data

        if not _occ_available():
            raise HLRUnavailableError(
                'pythonocc-core is required for DetailView projection.\n'
                'Install with: conda install -c conda-forge pythonocc-core'
            )

        from kenforma.export.step import FeatureEvaluator
        from kenforma.drawing.view._detail_clip import clip_compound_to_cylinder

        evaluator = FeatureEvaluator(self.part, posed=False)
        try:
            compound, _shapes = evaluator.evaluate()
        except Exception as e:
            raise HLRError(
                f'Feature evaluation failed for part '
                f'{self.part.name!r}: {e}'
            ) from e

        # Clip to the magnification cylinder. If 3D boolean clipping fails or
        # produces empty visible HLR (e.g. tangent bores/fillets), fall back to
        # projecting the unclipped part and analytically clipping its 2D HLR
        # polylines to the detail circle so the detail view never renders blank.
        projected = None
        try:
            clipped = clip_compound_to_cylinder(
                compound,
                axis_point=self.center_3d,
                axis_dir=self.effective_look_dir,
                radius_mm=self.radius_3d,
            )
            projected = _project_compound(
                self.part, clipped, self.effective_look_dir,
            )
        except Exception:
            projected = None

        has_visible = (
            projected is not None
            and projected.bbox is not None
            and bool(
                projected.visible_sharp
                or projected.visible_smooth
                or projected.visible_outline
            )
        )
        if not has_visible:
            full_hlr = _project_compound(
                self.part, compound, self.effective_look_dir,
            )
            cx_2d, cy_2d = self._project_center_3d_2d()
            fallback = _clip_hlr_to_circle_2d(
                full_hlr, cx_2d, cy_2d, float(self.radius_3d),
            )
            if fallback.bbox is not None:
                projected = fallback
            elif projected is None:
                projected = fallback

        return self._store_projected(projected)

    def _project_center_3d_2d(self) -> tuple[float, float]:
        """Project ``center_3d`` into this view's 2D HLR plane."""
        from OCC.Core.gp import gp_Pnt
        from kenforma.drawing.view._hidden_line import _make_projector, _project_point
        proj = _make_projector(self.effective_look_dir)
        px, py, pz = self.center_3d
        return _project_point(proj, gp_Pnt(float(px), float(py), float(pz)))

    # ── Detail label (DETAIL A) ──────────────────────────────────────────────

    def resolved_letter(self) -> str:
        """The letter that lands on the sheet.

        Author-supplied ``label`` wins. ``Drawing.view()`` stamps the
        next free letter when the author left it unset. A view that
        was never registered still has to caption something, and A
        is the conventional first detail.
        """
        return self.label if self.label else 'A'

    def caption(self) -> str:
        """``DETAIL A`` (or ``DETAIL B``, …) from ``resolved_letter``."""
        return detail_caption(self.resolved_letter())

    def scale_caption(self) -> str | None:
        """``SCALE 4:1`` when this view is not at the sheet scale."""
        from kenforma.drawing.layout.lead_rulings import view_scale_caption
        return view_scale_caption(self)

    def label_sheet_xy(self) -> Optional[tuple]:
        """Sheet-mm position of the caption baseline centre.

        Centered under the projected geometry, ``DETAIL_LABEL_GAP_MM``
        below the bbox's bottom edge. ``None`` when the view has no
        geometry to sit under — the same case ``render_view`` already
        bails on.
        """
        data = self.hidden_line_data()
        if data.bbox is None:
            return None
        xmin, ymin, xmax, _ymax = data.bbox
        sx, sy = self.to_sheet(((xmin + xmax) / 2.0, ymin))
        return (sx, sy - DETAIL_LABEL_GAP_MM)

    def label_draw_args(self) -> Optional[tuple]:
        """``(sheet_x, sheet_y, caption, font_mm)`` for the four backends.

        Geometry lives here so SVG / PDF / LaTeX / DXF cannot drift on
        the string or the placement. Each backend only emits.
        """
        xy = self.label_sheet_xy()
        if xy is None:
            return None
        return (xy[0], xy[1], self.caption(), DETAIL_LABEL_FONT_MM)
