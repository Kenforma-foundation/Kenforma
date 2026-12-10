"""
kenforma.drawing.view._hidden_line
==================================
Hidden-line projection: wraps ``HLRBRep_Algo`` from pythonocc and
emits a ``HiddenLineData`` bundle that downstream code (the SVG
backend, ``View.endpoint``) consumes.

This module is Phase D2 Commit 3's technical core. It lifts Spike 2
(``spikes/drawings/hidden_line_projection.py``) into production and
adds the named-face → projected-edge binding.

Face binding (R1 resolution — see also Commit 3.5 + 3.6)
--------------------------------------------------------
The OCCT documentation advertises per-source-shape overloads of
``HLRBRep_HLRToShape``'s category methods (``VCompound(S)`` etc.)
that should return only the projected edges produced by source-3D-
shape ``S``. **Empirically in pythonocc 7.9.3, those overloads are
wrapped but no-op** — they return null/empty for every input face,
as ``spikes/drawings/diagnose_face_binding.py`` confirms.

So we use **coordinate matching in 2D projection space** instead:

1. Run HLR once on the faces-bearing content of the compound (in
   ``_run_hlr``), grab the projector handle along with the result.
   Free wires, edges and vertices — STEP construction curve sets —
   are dropped first so they do not become drawing edges.
2. Pair each ``TopoDS_Face`` in the compound with its ``NamedFace``
   by matching predicted geometry against the face's actual surface
   (``_build_face_index``, which delegates to
   ``kenforma.drawing.binding``).
3. For each face, compute its **2D projected bounding box** by
   transforming the 3D bbox corners through the same projector OCC
   used for HLR. Cache (named_face, xmin, ymin, xmax, ymax, cx, cy)
   tuples (``_project_face_bboxes``).
4. For each output polyline (from the no-arg category methods, which
   work fine), compute its 2D midpoint and bin into the face whose
   bbox contains it. Ties go to the face whose 2D bbox center is
   closest to the polyline midpoint (``_bin_polyline_to_face``).

Edges that don't bind end up in the category lists without face
binding — the rendered drawing stays complete, only the symbolic
ref is missing.

OCC dependency
--------------
OCC is imported lazily at function entry, not at module load. This
keeps ``kenforma.drawing.view`` importable in environments without
pythonocc-core (CI, AI-agent sandboxes, etc.) — only the HLR call
itself fails, with a clear "install pythonocc" message.

Named edges
-----------
``NamedEdge`` doesn't yet exist in the geometry package (Phase D1
shipped only ``NamedFace``). ``edge_endpoints`` is therefore an empty
dict; D3 or a later commit can populate it when named edges arrive.

See ``docs/phase-d2-drawings-design.md`` §HiddenLineData + Risk R1.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from kenforma.geometry.face import NamedFace
    from kenforma.part import Part

logger = logging.getLogger(__name__)


#: How far a sample may sit off the circle HLR named before the curve
#: identity is discarded. Generous next to the 1e-7 mm OCC works to, and
#: far tighter than the 0.023 mm chord error the identity exists to
#: remove — it is a guard against a *wrong* curve, not a fitting
#: tolerance.
_CURVE_IDENTITY_TOLERANCE_MM: float = 1e-6

#: Parameter span, radians, at or above which a circular edge counts as
#: closed rather than as an arc.
_FULL_TURN: float = 2.0 * math.pi
_FULL_CIRCLE_TOLERANCE_RAD: float = 1e-9


# ── Public types ──────────────────────────────────────────────────────────────

#: A single point in projected 2D coordinates (millimeters, in the
#: view's local frame — not yet sheet-positioned).
Point2D = tuple   # (float, float). Plain tuple keeps it cheap.

#: A polyline: ordered list of Point2Ds. Closed polylines repeat the
#: first point at the end.
Polyline = list   # list[Point2D]


@dataclass(frozen=True)
class ProjectedCurve:
    """What a polyline was sampled *from*, when it was something exact.

    Why this exists
    ---------------
    HLR hands back real curves and this module used to throw the type
    away, keeping only the samples. For SVG, PDF and LaTeX that costs
    nothing — a 32-gon at sheet scale is a circle to the eye. For DXF it
    is the difference between a drill cycle and 32 straight moves:
    measured on ``bracket.kendraw``, a ⌀9.525 hole came out as a regular
    32-gon inscribed in the true circle, **0.02293 mm** of chord sagitta
    against a ±0.025 dimensioned tolerance
    (``docs/phase-d6-dxf-design.md`` §4).

    ``None`` is a real answer. HLR returns a B-spline for a hole seen
    edge-on, and there is no circle to recover; a consumer falls back to
    the samples, which is what every backend does today.

    Angles are **degrees, counter-clockwise, in sheet coordinates**, and
    are derived from the sampled points rather than from the OCC
    circle's own frame. That is deliberate. The circle's frame is
    whatever OCC gave it and need not be the sheet's, so a frame-derived
    angle has to be reasoned into sheet handedness by hand — which is
    exactly what produced two wrong view-frame tables in one day
    (``docs/drawings-view-convention.md``) and, separately, a projector
    aimed from behind the part. Points do not have that problem: they
    are already in sheet coordinates by the time the angle is taken.
    """

    #: ``'line'``, ``'circle'`` (full), ``'arc'``, ``'ellipse'``,
    #: or ``'spline'``. Hyperbola and parabola stay ``None`` — R2013
    #: does not invent an ellipse for them.
    kind: str

    #: ``'line'``: the two endpoints, sheet mm.
    start: Optional[tuple] = None
    end:   Optional[tuple] = None

    #: ``'circle'`` and ``'arc'``: centre in sheet mm, radius in mm.
    #: ``'ellipse'`` also uses ``center``.
    center: Optional[tuple] = None
    radius: Optional[float] = None

    #: ``'arc'`` only: degrees CCW in sheet coordinates, sweeping from
    #: ``start_angle`` to ``end_angle``. A full circle carries neither.
    start_angle: Optional[float] = None
    end_angle:   Optional[float] = None

    #: ``'ellipse'``: major-axis vector from the centre, sheet mm, and
    #: ``ratio`` = minor/major. Start/end parameters (radians) when
    #: the projection is a partial ellipse; a full ellipse leaves them
    #: unset.
    major_axis: Optional[tuple] = None
    ratio: Optional[float] = None
    start_param: Optional[float] = None
    end_param: Optional[float] = None

    #: ``'spline'``: OCC B-spline in sheet millimetres. Knots are the
    #: expanded DXF vector (multiplicities already applied).
    control_points: Optional[tuple] = None
    knots: Optional[tuple] = None
    weights: Optional[tuple] = None
    degree: Optional[int] = None
    periodic: bool = False


class ProjectedPolyline(list):
    """The sampled points, carrying what they were sampled from.

    A ``list`` subclass rather than a new type, so that every existing
    consumer keeps working untouched: iteration, indexing, ``len``,
    slicing and ``== [(x, y), ...]`` all behave exactly as before, and
    the five category lists on :class:`HiddenLineData` are still lists
    of point sequences. The curve rides along as an attribute for the
    one consumer that wants it.

    A slice or a copy is a plain ``list`` and loses ``curve``. That is
    the safe direction to degrade: a consumer that lost the curve falls
    back to the samples and draws the same picture, slightly coarser.
    """

    __slots__ = ('curve',)

    def __init__(self, points=(), curve: Optional[ProjectedCurve] = None):
        super().__init__(points)
        self.curve = curve


@dataclass
class HiddenLineData:
    """Output of running HLR on a part projected along an axis.

    Five edge categories per Y14.2:
      - ``visible_sharp``    — visible C0 edges (the dominant case)
      - ``visible_smooth``   — visible G1 (tangent) edges, e.g. cylinder
                               meets cone smoothly
      - ``visible_outline``  — visible silhouettes (cylinder edge-on)
      - ``hidden_sharp``     — hidden C0 edges, and hidden silhouettes
                               (OCC ``OutLineHCompound``). A through-hole
                               seen from the side has two generators;
                               one is usually the cylinder seam (C0) and
                               the other is a hidden outline. Both draw
                               as the same Y14.2 hidden line.
      - ``hidden_smooth``    — hidden G1 edges

    Spike 2 collected ten categories (the five above plus visible/hidden
    curves, isolines, and a separate hidden-outline bucket). Curves and
    isolines are rendering-helper categories that don't belong on
    engineering drawings, so production drops them. Hidden outlines are
    not a sixth style: they merge into ``hidden_sharp``. Y14.2 has no
    hidden-silhouette linetype — a hidden outline is the same thin dash
    as a hidden C0 edge — while a visible silhouette stays the visible
    outline weight.

    Bookkeeping for ``View.endpoint``:
      - ``face_to_polylines`` — every projected polyline that came from
        a given NamedFace. Used to compute centroids, bounding-box
        corners, etc. when annotations refer to a face.
      - ``face_to_occ_face`` — every assigned name, including alongside
        roles (``.wall`` and ``.bore`` share a cylinder). ViewCircle
        looks up the name the annotation asked for; the invert used
        for polyline binning keeps only one.
      - ``edge_endpoints`` — placeholder for named-edge endpoints; empty
        in D2 since NamedEdge doesn't exist yet. D3 fills this in.
      - ``bbox`` — (xmin, ymin, xmax, ymax) over every visible polyline,
        useful for the backend's auto-fit and for sanity-checking that
        HLR produced non-degenerate output.
    """

    visible_sharp:   list = field(default_factory=list)
    visible_smooth:  list = field(default_factory=list)
    visible_outline: list = field(default_factory=list)
    hidden_sharp:    list = field(default_factory=list)
    hidden_smooth:   list = field(default_factory=list)

    face_to_polylines: dict = field(default_factory=dict)
    face_to_occ_face:  dict = field(default_factory=dict)
    edge_endpoints:    dict = field(default_factory=dict)

    bbox: Optional[tuple] = None     # (xmin, ymin, xmax, ymax) over all visible

    #: Long-break symbols (thin zigzag / straight) in display-local mm.
    break_marks: list = field(default_factory=list)
    #: Short-break symbols (freehand) in display-local mm.
    break_marks_short: list = field(default_factory=list)
    #: Crop cut-edge in display-local mm. Empty when the view is not cropped.
    crop_outline: list = field(default_factory=list)

    # ── Convenience ──────────────────────────────────────────────────────────

    def all_visible(self) -> list:
        """All visible polylines across the three visible categories."""
        return self.visible_sharp + self.visible_smooth + self.visible_outline

    def all_hidden(self) -> list:
        """All hidden polylines."""
        return self.hidden_sharp + self.hidden_smooth

    def n_polylines(self) -> int:
        """Total polyline count across all five categories. Useful for
        the export warning ('rendered N edges in M ms') and for tests."""
        return (
            len(self.visible_sharp)
            + len(self.visible_smooth)
            + len(self.visible_outline)
            + len(self.hidden_sharp)
            + len(self.hidden_smooth)
        )

    def recompute_bbox(self) -> None:
        """Recompute ``self.bbox`` from the current visible polylines.

        The HLR pipeline computes bbox once at construction time, so
        production code rarely needs this. Tests that construct a
        ``HiddenLineData`` manually call this to populate bbox after
        setting up the polyline lists.
        """
        self.bbox = _bbox_of_visible(self)

    def polylines_for_face(self, face: 'NamedFace') -> list:
        """Every projected polyline that belongs to ``face``.

        Returns an empty list if the face contributed no visible
        projected geometry — common for faces facing away from the
        camera that have no silhouette edge.
        """
        return list(self.face_to_polylines.get(face, []))


# ── HLR pipeline ──────────────────────────────────────────────────────────────

# Edge sampling resolution. Spike 2 used 32; the value carries over
# unchanged. The full backend's deflection-based adaptive sampling is
# D3 work.
EDGE_SAMPLES = 32


def project_part(
    part: 'Part',
    look_dir: tuple,
    *,
    edge_samples: int = EDGE_SAMPLES,
    x_direction: Optional[tuple] = None,
) -> HiddenLineData:
    """Project ``part`` along ``look_dir`` and return ``HiddenLineData``.

    Parameters
    ----------
    part
        A ``Part`` with a valid feature tree. Internally evaluated via
        ``FeatureEvaluator(part).evaluate()`` — same pipeline as the
        STEP exporter, so a part that exports to STEP correctly will
        project here correctly.
    look_dir
        Unit vector (x, y, z) — the direction the viewer is looking AT
        the part. OCC projects to the plane perpendicular to this.
    edge_samples
        Parametric samples per output edge. 32 is enough for
        screen-readable polylines on the parts we've shipped; D3 will
        switch to deflection-based adaptive sampling.

    Returns
    -------
    HiddenLineData
        Five edge categories + the named-face binding map.

    Raises
    ------
    HLRUnavailableError
        pythonocc-core is not installed.
    HLRError
        The HLR computation failed (bad input shape, OCC numerical
        problem, etc.).
    """
    if not _occ_available():
        raise HLRUnavailableError(
            'pythonocc-core is required for HLR projection.\n'
            'Install with: conda install -c conda-forge pythonocc-core'
        )

    # A bar on a sketch, or every solid suppressed, is an empty
    # view. Ask before the evaluator so that rebuild is not built
    # and then discarded. ``has_active_solid`` is the same check
    # export, clash and the viewport use.
    from kenforma.part.active import has_active_solid
    if not has_active_solid(part):
        return HiddenLineData()

    # ── Evaluate the part to its OCC compound ───────────────────────────────
    from kenforma.export.step import FeatureEvaluator
    evaluator = FeatureEvaluator(part, posed=False)
    try:
        compound, shapes = evaluator.evaluate()
    except Exception as e:
        raise HLRError(
            f'Feature evaluation failed for part {part.name!r}: {e}'
        ) from e

    # Fallback: a solid kind was active and the evaluator still
    # produced nothing. That is an empty view, not an HLR failure.
    if not shapes:
        return HiddenLineData()

    return _project_compound(
        part, compound, look_dir,
        edge_samples=edge_samples, x_direction=x_direction)


def _project_compound(
    part: 'Part',
    compound,
    look_dir: tuple,
    *,
    edge_samples: int = EDGE_SAMPLES,
    x_direction: Optional[tuple] = None,
) -> HiddenLineData:
    """Run HLR on a pre-evaluated (or pre-clipped) OCC compound.

    Extracted from ``project_part`` so callers that need to transform
    the compound between feature-evaluation and HLR (notably
    ``SectionView``, which clips the compound to a half-space) can
    interpose without duplicating the face-binding / extract / bind
    machinery.

    ``part`` is still needed because ``_index_faces`` consults
    the part's face_registry to pair OCC faces with NamedFaces.
    """
    # ── Pair each OCC face with its NamedFace (attribute matching) ──────────
    # Invert pairs are one name per OCC face (polyline binning).
    # ``assignments`` keeps every name that owns the surface — a role
    # sitting alongside a geometric name (``.bore`` / ``.wall``) would
    # otherwise vanish from ``face_to_occ_face`` and ViewCircle would
    # skip a hole callout that asked for the geometric name.
    face_pairs, assignments = _index_faces(part, compound)

    # ── Run HLR (returns hlr_to_shape + projector for the binder) ──────────
    # Face identity stays on the original compound. HLR sees only
    # solids / free shells / free faces so imported construction
    # wireframe does not become drawing edges or inflate the view box.
    hlr_to_shape, projector = _run_hlr(
        _faces_only_compound(compound), look_dir, x_direction=x_direction)

    # ── Extract polylines and bind to faces by 2D coordinate matching ──────
    # See ``_extract_and_bind`` docstring for the strategy and the
    # rationale (pythonocc 7.9.3's per-source HLRBRep_HLRToShape
    # overloads are wrapped but no-op; coordinate matching is robust).
    return _extract_and_bind(
        hlr_to_shape,
        face_pairs=face_pairs,
        projector=projector,
        edge_samples=edge_samples,
        look_dir=look_dir,
        assignments=assignments,
    )


def _faces_only_compound(compound):
    """Solids, free shells and free faces; drop free wires / edges / vertices.

    Drawing-view HLR must not project the free construction geometry
    STEP files often carry as an invisible ``GEOMETRIC_CURVE_SET``.
    ``_index_faces`` still reads the original compound so face
    identity and binding do not move.

    When the input already holds no free wire, edge or vertex, the
    same object is returned so a native part's HLR input is unchanged.
    A compound that is only free curves (no solid, shell or face)
    also returns the original — an empty HLR input is worse than
    projecting the curves.
    """
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.TopAbs import (
        TopAbs_FACE,
        TopAbs_SHELL,
        TopAbs_SOLID,
    )
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import TopoDS_Compound, topods

    if not _has_free_wire_edge_or_vertex(compound):
        return compound

    builder = BRep_Builder()
    filtered = TopoDS_Compound()
    builder.MakeCompound(filtered)

    solids = TopExp_Explorer(compound, TopAbs_SOLID)
    while solids.More():
        builder.Add(filtered, topods.Solid(solids.Current()))
        solids.Next()

    shells = TopExp_Explorer(compound, TopAbs_SHELL, TopAbs_SOLID)
    while shells.More():
        builder.Add(filtered, topods.Shell(shells.Current()))
        shells.Next()

    faces = TopExp_Explorer(compound, TopAbs_FACE, TopAbs_SHELL)
    while faces.More():
        builder.Add(filtered, topods.Face(faces.Current()))
        faces.Next()

    if not _has_solid_shell_or_face(filtered):
        return compound
    return filtered


def _has_solid_shell_or_face(compound) -> bool:
    """True when ``compound`` holds a solid, a shell or a face."""
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_SHELL, TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer

    if TopExp_Explorer(compound, TopAbs_SOLID).More():
        return True
    if TopExp_Explorer(compound, TopAbs_SHELL).More():
        return True
    if TopExp_Explorer(compound, TopAbs_FACE).More():
        return True
    return False


def _has_free_wire_edge_or_vertex(compound) -> bool:
    """True when ``compound`` holds a wire, edge or vertex outside a face."""
    from OCC.Core.TopAbs import (
        TopAbs_EDGE,
        TopAbs_FACE,
        TopAbs_VERTEX,
        TopAbs_WIRE,
    )
    from OCC.Core.TopExp import TopExp_Explorer

    if TopExp_Explorer(compound, TopAbs_WIRE, TopAbs_FACE).More():
        return True
    if TopExp_Explorer(compound, TopAbs_EDGE, TopAbs_WIRE).More():
        return True
    if TopExp_Explorer(compound, TopAbs_VERTEX, TopAbs_EDGE).More():
        return True
    return False


# ── OCC availability gate ────────────────────────────────────────────────────

def _occ_available() -> bool:
    """True if pythonocc-core is importable."""
    try:
        import OCC.Core  # noqa: F401
        return True
    except ImportError:
        return False


class HLRUnavailableError(RuntimeError):
    """pythonocc-core is required but not installed."""


class HLRError(RuntimeError):
    """HLR computation failed for a reason other than missing OCC."""


# ── Face indexing ─────────────────────────────────────────────────────────────

def _build_face_index(part: 'Part', compound) -> list:
    """Pair every TopoDS_Face in the compound with its NamedFace.

    Returns a list of (occ_face, named_face) tuples in compound-traversal
    order — **one name per OCC face**, the invert polyline binning
    uses. Call ``_index_faces`` when ViewCircle needs every name that
    owns the surface (``.wall`` and ``.bore`` share one cylinder).
    """
    pairs, _assignments = _index_faces(part, compound)
    return pairs


def invert_face_assignments(assignments: dict, occ_faces: list) -> list:
    """One NamedFace per OCC face, first claimant in assignment order.

    ``assign_matches_multi`` shares a surface across a geometric name
    and its alongside role. Polyline binning still wants a single
    owner, so the invert keeps whoever appears first. That is
    ``.bore`` before ``.wall``: ``active_faces()`` sorts by identifier
    and ``'Clearance.bore' < 'Clearance.wall'``.

    Compare with ``IsSame``, not ``is``. Explorer faces and the
    wrappers ``identity_import_assignments`` collected are distinct
    Python objects for one ``TopoDS_Face`` — ``is`` left every
    imported plane anonymous on the laptop OCC run.
    """
    from kenforma.geometry.step_import import same_occ_face

    result = []
    for of in occ_faces:
        matched_nf = None
        for nf, winners in assignments.items():
            if any(same_occ_face(winner, of) for winner in winners):
                matched_nf = nf
                break
        result.append((of, matched_nf))
    return result


def occ_faces_by_assigned_name(assignments: dict) -> dict:
    """Every assigned NamedFace → its representative OCC face.

    The invert used by polyline binning drops alongside aliases.
    ViewCircle looks up the name the annotation asked for, so both
    ``Clearance.wall`` and ``Clearance.bore`` have to be here.
    """
    out = {}
    for named_face, winners in assignments.items():
        if winners:
            out.setdefault(named_face, winners[0])
    return out


def alongside_bound_value(mapping: dict, named_face):
    """The value stored under a role / geometric sibling.

    HoleCallout binds ``{name}.wall``. The invert used to keep only
    ``{name}.bore`` (it sorts first). Same cylinder; same view. A
    stem match on the identifier recovers it without re-running the
    matcher. Refuses when more than one sibling is bound — that is
    two surfaces, not a role pair.

    Works on any NamedFace-keyed map: ``face_to_occ_face`` for
    ViewCircle, ``face_to_polylines`` for ``endpoint``.
    """
    ident = getattr(named_face, 'identifier', None)
    if not ident or '.' not in ident:
        return None
    stem = ident.rsplit('.', 1)[0]
    hits = []
    for nf, value in mapping.items():
        other = getattr(nf, 'identifier', '')
        if other != ident and other.rsplit('.', 1)[0] == stem:
            hits.append(value)
    if len(hits) == 1:
        return hits[0]
    return None


def alongside_bound_occ_face(face_to_occ_face: dict, named_face):
    """The OCC face stored under a role / geometric sibling.

    See ``alongside_bound_value``. ViewCircle uses this on
    ``face_to_occ_face``; ``endpoint`` uses the same helper on
    ``face_to_polylines``.
    """
    return alongside_bound_value(face_to_occ_face, named_face)


def hole_bore_role(named_face) -> bool:
    """True for ``{feature}.wall`` / ``{feature}.bore``.

    Both hidden generators of a side-view through-hole bind to that
    role, not the planar face whose 2D bbox they fall inside
    (Andrew 2026-10-24, #3488 r4).
    """
    ident = getattr(named_face, 'identifier', '') or ''
    if '.' not in ident:
        return False
    return ident.rsplit('.', 1)[-1] in ('wall', 'bore')


def _index_faces(part: 'Part', compound, *, posed: bool = False) -> tuple:
    """``(invert_pairs, assignments)`` for one compound.

    Invert pairs are one name per OCC face, in traversal order.
    ``assignments`` is ``{NamedFace: (occ_face, ...)}`` from
    ``assign_matches_multi`` — every name that owns the surface.

    NamedFaces that don't bind (a through-cut floor, a polyline side
    the matcher cannot yet derive) are omitted from ``assignments``
    and appear as ``None`` in the invert. Parts without a face
    registry get all-None invert pairs and an empty assignment dict.
    """
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopoDS import topods
    from kenforma.drawing.binding import expected_attrs, assign_matches_multi
    from kenforma.drawing.binding.occ_attrs import (
        occ_face_attrs,
        seam_split_groups,
    )
    from kenforma.drawing.binding.solid_probe import refine_cut_floors

    occ_faces = []
    explorer = TopExp_Explorer(compound, TopAbs_FACE)
    while explorer.More():
        occ_faces.append(topods.Face(explorer.Current()))
        explorer.Next()

    registry = getattr(part, '_face_registry', None)
    if registry is None or not hasattr(registry, 'active_faces'):
        return [(f, None) for f in occ_faces], {}

    named_faces = list(registry.active_faces())
    if not named_faces:
        return [(f, None) for f in occ_faces], {}

    # S1 identity: imported faces pair by the naming sort, not by a
    # scored feature-tree guess. Predicted and actual are the same
    # measured surface. Do this first so those names never enter the
    # matcher and inflate the audit percentage.
    from kenforma.geometry.step_import import identity_import_assignments
    identity = identity_import_assignments(
        part, compound, occ_faces=occ_faces)
    native_named = [nf for nf in named_faces if nf not in identity]

    if not native_named:
        return invert_face_assignments(identity, occ_faces), identity

    # Derive expected attrs per NamedFace; extract actual attrs per OCC face.
    #
    # The predictor works from the feature tree alone and so cannot tell
    # whether a cut broke out of its material — it has a cheap
    # sufficient test and misses an over-piercing cut or a revolved
    # host. We have the compound here, so the floors get the complete
    # test: ``refine_cut_floors`` reclassifies the ones with nothing
    # behind them, which stops 23 faces that do not exist from
    # competing for ones that do.
    #
    # A posed compound is bound in the part-local frame (inverse pose,
    # then ``Modified`` back onto ``compound``) so every key stays
    # unposed. Lead 2 Option B.
    if posed:
        from kenforma.export.step import _match_on_unposed_then_map
        assignments = _match_on_unposed_then_map(
            part, compound, native_named, refine=refine_cut_floors)
        assignments.update(identity)
        return invert_face_assignments(assignments, occ_faces), assignments

    nf_with_exp = refine_cut_floors(
        [(nf, expected_attrs(nf, part)) for nf in native_named], compound)
    occ_with_attrs = [(of, occ_face_attrs(of)) for of in occ_faces]

    # A boolean can leave one surface as several faces — a keyway splits
    # a bore at the cylinder's seam. Both pieces are the bore, so both
    # carry its name: the multi form is what keeps the second piece's
    # projected polylines from going anonymous, which would drop half
    # the outline of any face a dimension or a frame anchors to.
    groups = seam_split_groups(occ_faces)

    # Score + assign. Returns {NamedFace: (OCC face, ...)} for confident
    # winners, representative first.
    assignments = assign_matches_multi(nf_with_exp, occ_with_attrs,
                                       groups=groups)
    assignments.update(identity)
    return invert_face_assignments(assignments, occ_faces), assignments


# ── HLR call ──────────────────────────────────────────────────────────────────

#: Which way is up on the sheet, per look direction, as world vectors.
#:
#: This table *is* the project's view convention written out. The
#: convention is ``PROJECTION_DIRECTIONS``: front looks along +Y, from
#: −Y, so the part's front faces **−Y** (Andrew, 2026-09-27). Z is up —
#: ``examples/bracket.kenforma`` sketches in XY and extrudes its
#: thickness in Z.
#:
#: The keys are look directions, not view names. The four horizontal
#: looks still take +Z as up; only which name owns each look changed
#: (the 2026-09-07 map rotated 180° about Z). The ±Z rows are the
#: ones that move: looking along Z there is no +Z left to be up, so
#: the part's front takes over. From above it points **down** the page,
#: because Y14.3 puts the top view above the front view with the
#: part's front edge nearest it; from below, up the page. Front is
#: now −Y, so those two up-vectors are +Y from above and −Y from below.
#: Getting them backwards is what makes a top view mirror.
VIEW_UP: dict = {
    (0.0, 1.0, 0.0):  (0.0, 0.0, 1.0),      # front
    (0.0, -1.0, 0.0): (0.0, 0.0, 1.0),      # back
    (0.0, 0.0, -1.0): (0.0, 1.0, 0.0),      # top
    (0.0, 0.0, 1.0):  (0.0, -1.0, 0.0),     # bottom
    (-1.0, 0.0, 0.0): (0.0, 0.0, 1.0),      # right
    (1.0, 0.0, 0.0):  (0.0, 0.0, 1.0),      # left
}


#: A component this close to 0 or to ±1, after the look is normalised,
#: is on that axis. A computed normal such as
#: ``(1e-17, 0, -0.9999999999999999)`` is the top row, not a new view.
_AXIS_SNAP = 1e-9


def _table_up(look: tuple):
    """The ``VIEW_UP`` row for ``look``, or None if it is not one.

    The look is normalised and components within ``_AXIS_SNAP`` of 0
    or ±1 are snapped onto the axis first, so a non-unit or float-noisy
    look hits the same row as the named view. The cross in
    ``screen_right`` still uses the caller's vector, so a look of
    ``(0, 0, 2)`` keeps a screen-right of ``(2, 0, 0)``.
    """
    raw = tuple(float(c) for c in look)
    length = math.sqrt(sum(c * c for c in raw))
    if length == 0.0:
        return None
    key = []
    for component in raw:
        unit = component / length
        if abs(unit) <= _AXIS_SNAP:
            key.append(0.0)
        elif abs(abs(unit) - 1.0) <= _AXIS_SNAP:
            key.append(1.0 if unit > 0.0 else -1.0)
        else:
            key.append(unit)
    return VIEW_UP.get(tuple(key))


def screen_right(look_dir: tuple) -> tuple:
    """The world direction that runs left-to-right across the sheet.

    ``gp_Ax2``'s two-argument form picks this itself, and what it picked
    was not the drafting frame: no two canonical views shared a screen
    axis, so a feature's position in one view carried to nowhere in the
    next and **no multi-view sheet could be laid out at all**. See
    ``docs/drawing-view-frame-2026-09-07.md``.

    ``d × u``, from the look direction and ``VIEW_UP``. A direction not
    in the table — ``look_dir=`` is public API and keeps its world
    meaning — gets the general camera rule: world +Z is up, except
    along Z where it cannot be, and there the part's front stands in
    as above. That ±Z fallback is the table's own up: +Y from above
    (``lz < 0``) and −Y from below (``lz > 0``). A near-axis look is
    snapped onto the row before the lookup, so it is not drawn 180°
    from the named view.
    """
    look = tuple(float(c) for c in look_dir)
    up = _table_up(look)
    if up is None:
        lx, ly, lz = look
        along_z = abs(lx) <= _AXIS_SNAP and abs(ly) <= _AXIS_SNAP
        # Same up as the top and bottom rows. lz > 0 is below.
        up = ((0.0, -1.0 if lz > 0.0 else 1.0, 0.0)
              if along_z else (0.0, 0.0, 1.0))
    return (look[1] * up[2] - look[2] * up[1],
            look[2] * up[0] - look[0] * up[2],
            look[0] * up[1] - look[1] * up[0])


def projector_for(look_dir: tuple, x_direction: Optional[tuple] = None):
    """The one ``HLRAlgo_Projector`` for a look direction.

    Every 3D→2D step in a view has to use the same frame or the parts of
    one drawing disagree with each other. Four places used to spell this
    out — HLR itself, ``OrthographicView._resolve_edge_point``'s
    NamedEdge fallback, ``_resolve_circle``, and ``SectionView``'s
    hatching — and two of them carried a comment saying they were
    "matching the one used by HLR", which was the intent and not
    something the code enforced.

    They agreed only because all four called the same constructor with
    the same argument, so any change to the frame would have moved one
    and left three behind. That is not hypothetical: it was measured on
    a spike that pinned the screen frame, and it put a back-facing
    face's fallback region 90° from the same face's polyline region and
    would have filled a section view's outline with hatching at a
    different angle to it.

    The main direction is **-look_dir, not look_dir**, and that is the
    whole of the fix in ``docs/drawings-view-convention.md``
    §"Which side each view shows". ``HLRAlgo_Projector`` puts the eye on
    the **+ side** of its frame's main direction and hides what that eye
    cannot see, so
    handing it ``look_dir`` stood the camera behind the part: every view
    showed the far side, and a boss proud on +Z read as a hidden line in
    the top view. Measured by
    ``tests/test_drawing_view_side.py::TestEachViewShowsItsOwnSide``.

    ``gp_Ax2``'s main direction is also what makes the frame
    right-handed about it, so this is the same handedness error
    ``docs/drawing-view-frame-2026-09-07.md`` §1 found in the 2D image
    and patched downstream by negating y. Fixing it at the source
    settles both: the frame is now right-handed about **-look**, which
    §1 states is what a sheet frame is, and ``_to_sheet`` has nothing
    left to undo.

    **The point transform is unchanged**, measured: the raw y coming out
    of the projector flips sign and the flip ``_to_sheet`` used to apply
    to it is gone, so ``_project_point`` returns what it always did, to
    the signed zero. What moves is which edges HLR calls visible and
    which hidden — and, where that changes, where it splits an edge at an
    occlusion boundary. A part symmetric about the view plane (``bracket``
    seen from ``top``) comes out identical polyline for polyline; one that
    is not (``coffee_mug``, ``pipe_reducer``) keeps its drawn shape and
    swaps solid for dashed.
    """
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCC.Core.HLRAlgo import HLRAlgo_Projector

    eye_side = tuple(-float(c) for c in look_dir)
    # ``x_direction`` is the sheet's +X in world coordinates. The
    # default is ``screen_right``, which is the frame every principal
    # view already uses. An auxiliary view passes the direction that
    # keeps the fold line unrotated on the sheet.
    if x_direction is None:
        x_dir = screen_right(look_dir)
    else:
        x_dir = tuple(float(c) for c in x_direction)
    return HLRAlgo_Projector(
        gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(*eye_side),
               gp_Dir(*x_dir)))


def _run_hlr(compound, look_dir: tuple, x_direction: Optional[tuple] = None):
    """Run ``HLRBRep_Algo`` on ``compound`` projecting along ``look_dir``.

    Returns ``(hlr_to_shape, projector)`` — the HLR result, plus the
    projector used. The projector is needed downstream by
    ``_extract_and_bind`` so it can compute 2D bboxes for each input
    face (the coordinate-matching binding strategy projects face
    bbox corners through this same projector).
    """
    from OCC.Core.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape

    projector = projector_for(look_dir, x_direction=x_direction)

    algo = HLRBRep_Algo()
    algo.Add(compound)
    algo.Projector(projector)
    algo.Update()
    algo.Hide()

    return HLRBRep_HLRToShape(algo), projector


# ── Edge extraction + face-binding ────────────────────────────────────────────

# OCC category → our category. We collapse the ten OCC categories
# (visible/hidden × sharp/smooth/curve/outline/iso) into five drawing
# styles, dropping curves and isolines. Hidden silhouettes
# (OutLineHCompound) use the hidden-sharp style: same thin dash as a
# hidden C0 edge. Dropping them left one generator of a side-view hole
# undrawn (QA1 F3 / #3471).
_OCC_CATEGORIES = [
    ('visible_sharp',   'VCompound'),
    ('visible_smooth',  'Rg1LineVCompound'),
    ('visible_outline', 'OutLineVCompound'),
    ('hidden_sharp',    'HCompound'),
    ('hidden_sharp',    'OutLineHCompound'),
    ('hidden_smooth',   'Rg1LineHCompound'),
]


def _extract_and_bind(
    hlr_to_shape,
    *,
    face_pairs: list,
    projector,
    edge_samples: int,
    look_dir: tuple,
    assignments: dict = None,
) -> HiddenLineData:
    """Pull each edge category and bind polylines to NamedFaces.

    Strategy: **coordinate matching in 2D projection space.**

    Background: ``HLRBRep_HLRToShape`` documents per-source-shape
    overloads (``VCompound(S)``, etc.) that should return only the
    projected edges from source-3D-shape ``S``. Empirically (pythonocc
    7.9.3, OCCT 7.9), those overloads are wrapped but no-op — they
    return null/empty for every input face. The Spike
    ``diagnose_face_binding.py`` confirms: 50 successful calls across
    every category × every face, all returning zero edges. So we can't
    rely on OCC for face provenance.

    Instead:

    1. Pre-compute each input face's **2D projected bounding box** by
       projecting its 3D bbox corners through the same projector OCC
       used during HLR (``HLRAlgo_Projector.Transform(gp_Pnt) → gp_Pnt``,
       where the X and Y of the result are the 2D projection).
    2. For each output polyline, compute its 2D midpoint.
    3. Bin the polyline into the face whose 2D bbox contains the midpoint.
    4. Ties (overlapping face bboxes — common): pick the face whose
       2D bbox **center** is closest to the polyline midpoint.

    Failure modes that fall through to "unbound":
      - Polyline midpoint outside every 2D face bbox (shouldn't happen
        for a well-projected solid, but possible with degenerate or
        sliver-thin faces).
      - Face has degenerate (zero-area) 2D bbox after projection
        (face was perpendicular to ``look_dir`` and projects to a line).

    Edges that don't bind end up in the category lists without face
    binding — the rendered drawing stays complete, only the symbolic
    refs are missing.

    The HLR calculation itself ran once in ``_run_hlr``. This function
    just reads the result and does cheap 2D box-containment checks.
    """
    data = HiddenLineData()

    # Record OCC face for every bound NamedFace — used by ViewCircle
    # (and any future annotation that needs cylinder/cone/sphere
    # attributes for a named face). The invert pairs are one name per
    # OCC face, which is what polyline binning wants. Assignments keep
    # the alongside aliases (``.wall`` and ``.bore`` share a cylinder);
    # without them HoleCallout.of's ``.wall`` lookup misses in a top
    # view even though the matcher bound the surface.
    if assignments:
        data.face_to_occ_face.update(occ_faces_by_assigned_name(assignments))
    for occ_face, named_face in face_pairs:
        if named_face is not None and named_face not in data.face_to_occ_face:
            data.face_to_occ_face[named_face] = occ_face

    # ── Step 1: project each face's 3D bbox to a 2D bbox ───────────────────
    # Pass look_dir so the projector can record per-face camera-facing
    # status (used as a tiebreaker when two faces have the same 2D bbox).
    face_2d_bboxes = _project_face_bboxes(face_pairs, projector, look_dir)

    # ── Step 2: pull every polyline from each category (no-arg form) ───────
    seen: set = set()
    for our_name, occ_method in _OCC_CATEGORIES:
        exclude = None
        if occ_method == _OUTLINE_VISIBLE:
            exclude = data.visible_sharp
        elif occ_method == _OUTLINE_HIDDEN:
            exclude = data.hidden_sharp
        polylines = _polylines_for_category(
            hlr_to_shape, occ_method, edge_samples,
            projector=projector,
            exclude_polylines=exclude,
        )
        # Categories starting with 'visible_' prefer camera-facing faces.
        # 'hidden_' prefer camera-away faces.
        prefer_facing = our_name.startswith('visible_')
        for pl in polylines:
            key = _polyline_key(pl)
            if key in seen:
                continue
            seen.add(key)
            getattr(data, our_name).append(pl)

            # Step 3+4: bin into a NamedFace by 2D midpoint.
            # Both hidden-sharp sources of a hole cylinder (seam
            # HCompound and silhouette OutLineHCompound) prefer
            # .wall/.bore over the planar face they fall inside
            # (Andrew 2026-10-24, #3488 r4).
            named_face = _bin_polyline_to_face(
                pl, face_2d_bboxes, prefer_facing=prefer_facing,
                prefer_hole_bore=(occ_method in (
                    'HCompound', 'OutLineHCompound')),
            )
            # We use setdefault so None is a valid key — polylines from
            # OCC faces that the matcher couldn't bind (Y-min limitations
            # for sweep laterals, polyline sides) still get stored so the
            # dict is non-empty for those parts. None entries are invisible
            # to user code: view.endpoint(named_face) only looks up actual
            # NamedFaces, so .get(None) is never called from user code.
            data.face_to_polylines.setdefault(named_face, []).append(pl)

    data.recompute_bbox()
    return data


def _project_face_bboxes(face_pairs: list, projector, look_dir=None) -> list:
    """For each (occ_face, named_face), compute the face's 2D bbox after
    projecting its 3D bbox corners through ``projector``.

    Returns a list of ``(named_face, xmin, ymin, xmax, ymax, cx, cy,
    faces_camera, axis_2d)`` tuples for faces that have a valid
    (non-degenerate) projection. ``axis_2d`` is the projected
    cylinder-axis unit vector for a ``.wall`` / ``.bore``, else None. The ``named_face`` slot may be None for OCC faces that
    the attribute matcher couldn't bind (Y-min limitations, currently
    sweep laterals and polyline-side faces). The polyline allocator
    still bins polylines onto those faces — they just don't show up
    in ``view.endpoint(named_face)`` lookups because their key is None.

    ``faces_camera`` is True if the face's outward normal points toward
    the camera (dot with -look_dir > 0). The polyline binner uses this
    as a tiebreaker when two faces have the same 2D bbox: visible
    polylines prefer camera-facing faces, hidden polylines prefer
    away-facing ones. This disambiguates top vs bottom faces of a slab
    where both project to the same XY rectangle. If ``look_dir`` is
    None, ``faces_camera`` is True for every face (tiebreaker no-ops,
    preserves prior behavior). Currently only planar faces have a
    well-defined facing direction; non-planar faces default to True.

    Why bbox corners instead of meshing the face: cheap, no
    tessellation needed, and accurate enough for the binning task —
    we just need to know which face's projected silhouette a given
    polyline lies inside.
    """
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.gp import gp_Pnt
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane

    bboxes = []
    for occ_face, named_face in face_pairs:
        try:
            bnd = Bnd_Box()
            brepbndlib.Add(occ_face, bnd)
            if bnd.IsVoid():
                continue
            x0, y0, z0, x1, y1, z1 = bnd.Get()
        except Exception:
            continue

        # Project all 8 corners of the 3D bbox, take the 2D extent.
        corners_3d = [
            (x0, y0, z0), (x1, y0, z0), (x0, y1, z0), (x1, y1, z0),
            (x0, y0, z1), (x1, y0, z1), (x0, y1, z1), (x1, y1, z1),
        ]
        xs_2d, ys_2d = [], []
        for cx, cy, cz in corners_3d:
            try:
                p3 = gp_Pnt(cx, cy, cz)
                # HLRAlgo_Projector.Transform mutates a passed point; the
                # safer overload Project(gp_Pnt) returns the 2D point on
                # the projection plane. The wrapper signature in
                # pythonocc 7.9 takes a gp_Pnt and gp_Pnt2d out-arg;
                # fall back through alternatives.
                p2x, p2y = _project_point(projector, p3)
            except Exception:
                continue
            xs_2d.append(p2x)
            ys_2d.append(p2y)
        if not xs_2d:
            continue
        xmin, xmax = min(xs_2d), max(xs_2d)
        ymin, ymax = min(ys_2d), max(ys_2d)
        # Skip degenerate 2D bboxes (face projected to a line or point) —
        # they can't reliably bin anything.
        if (xmax - xmin) < 1e-6 and (ymax - ymin) < 1e-6:
            continue
        cx_2d = (xmin + xmax) / 2.0
        cy_2d = (ymin + ymax) / 2.0

        # Compute faces_camera flag — does this face point toward the camera?
        # For planar faces: dot(face_normal, -look_dir) > 0.
        # For non-planar faces (cylinders, cones, etc.) the "facing"
        # concept is shape-dependent; default to True so non-planar
        # faces aren't disadvantaged in the binner.
        #
        # CRITICAL: BRepAdaptor_Surface.Plane().Axis().Direction() returns
        # the surface's intrinsic normal, NOT the face's outward normal.
        # The face's orientation (TopAbs_FORWARD vs TopAbs_REVERSED)
        # indicates whether to flip. Both the top and bottom of a slab
        # share the same intrinsic +Z normal direction but one is
        # REVERSED — flipping gives the actual outward direction.
        faces_camera = True
        axis_2d = None
        if look_dir is not None or hole_bore_role(named_face):
            try:
                surf = BRepAdaptor_Surface(occ_face)
                kind = surf.GetType()
                if look_dir is not None and kind == GeomAbs_Plane:
                    from OCC.Core.TopAbs import TopAbs_REVERSED
                    n = surf.Plane().Axis().Direction()
                    nx, ny, nz = n.X(), n.Y(), n.Z()
                    if occ_face.Orientation() == TopAbs_REVERSED:
                        nx, ny, nz = -nx, -ny, -nz
                    lx, ly, lz = look_dir
                    # Camera looks ALONG look_dir; outward-facing means
                    # face normal has positive component opposite to look_dir.
                    dot = -(nx * lx + ny * ly + nz * lz)
                    faces_camera = (dot > 0)
                if hole_bore_role(named_face) and kind == GeomAbs_Cylinder:
                    ax = surf.Cylinder().Axis()
                    loc, d = ax.Location(), ax.Direction()
                    p0 = _project_point(
                        projector, gp_Pnt(loc.X(), loc.Y(), loc.Z()))
                    p1 = _project_point(
                        projector,
                        gp_Pnt(loc.X() + d.X(), loc.Y() + d.Y(),
                               loc.Z() + d.Z()))
                    vx, vy = p1[0] - p0[0], p1[1] - p0[1]
                    nrm = math.hypot(vx, vy)
                    if nrm > 1e-9:
                        axis_2d = (vx / nrm, vy / nrm)
            except Exception:
                pass

        bboxes.append((
            named_face, xmin, ymin, xmax, ymax, cx_2d, cy_2d,
            faces_camera, axis_2d,
        ))
    return bboxes


def _to_sheet(x: float, y: float) -> tuple:
    """Turn the projector's 2D coordinates into sheet coordinates.

    **Now the identity, and it is kept as a named function on purpose.**

    ``gp_Ax2`` is right-handed about its main direction. A sheet frame is
    right-handed about the vector pointing out of the page at the reader,
    ``−look``. ``docs/drawing-view-frame-2026-09-07.md`` found those two
    differ by a reflection — every view came out as a mirror image of the
    view it named — and fixed it *here*, by negating y.

    That was the right correction applied one layer too far downstream.
    The frame ``projector_for`` builds is now right-handed about ``−look``
    itself, so the reflection never happens and there is nothing to undo:
    the raw y coming out of the projector flipped sign, and this function
    stopped flipping it. **The sheet coordinates a point maps to are the
    same either way** — ``tests/test_drawing_view_frame.py`` pins the
    frame and did not move. What the same change also fixed, and could
    not be fixed from here, is that OCC was hiding the wrong side of the
    part: see ``projector_for`` and ``docs/drawings-view-convention.md``.

    Kept rather than inlined because it is the *one* place 2D
    coordinates become sheet coordinates, called at each of the sites
    they are born, and a future frame change wants that seam to still
    exist.
    """
    return (x, y)


def _to_sheet_vec(x: float, y: float) -> tuple:
    """Linear part of :func:`_to_sheet`, for directions and major axes."""
    origin = _to_sheet(0.0, 0.0)
    tip = _to_sheet(x, y)
    return (tip[0] - origin[0], tip[1] - origin[1])


def _project_point(projector, p3) -> tuple:
    """Project a 3D ``gp_Pnt`` to 2D via the HLR projector.

    ``HLRAlgo_Projector`` exposes several projection APIs across OCCT
    versions and pythonocc bindings. We try the most reliable form
    first and fall through gracefully.

    Raises ``RuntimeError`` if no path succeeds — coordinate matching
    falls back to "unbound" for the face and the rendered drawing
    still completes.
    """
    from OCC.Core.gp import gp_Pnt

    # Form 1: Transform(gp_Pnt) — mutates the passed point in place.
    # Documented in OCCT 7.x: "Apply the projection to a 3D point —
    # the X and Y coords of the result are the 2D projection, Z is depth."
    try:
        tmp = gp_Pnt(p3.X(), p3.Y(), p3.Z())
        projector.Transform(tmp)
        return _to_sheet(tmp.X(), tmp.Y())
    except Exception:
        pass

    # Form 2: Project(gp_Pnt) — returns the 2D projection as a new gp_Pnt.
    try:
        result = projector.Project(p3)
        return _to_sheet(result.X(), result.Y())
    except Exception:
        pass

    # Form 3: get the transformation matrix and apply it manually.
    # HLRAlgo_Projector::Transformation() returns a gp_Trsf.
    try:
        trsf = projector.Transformation()
        tmp = gp_Pnt(p3.X(), p3.Y(), p3.Z())
        tmp.Transform(trsf)
        return _to_sheet(tmp.X(), tmp.Y())
    except Exception:
        pass

    raise RuntimeError(
        'HLRAlgo_Projector: no projection API path worked. '
        'Tried Transform(gp_Pnt), Project(gp_Pnt), and Transformation().'
    )


def _bin_polyline_to_face(polyline: list, face_bboxes: list, *,
                            prefer_facing: bool = True,
                            prefer_hole_bore: bool = False):
    """Return the NamedFace whose 2D bbox best contains the polyline midpoint.

    Four-tier matching:
      1. Containment: every face whose bbox contains the midpoint.
      2. Primary tiebreaker: ``faces_camera`` matches ``prefer_facing``.
         Visible polylines prefer faces pointing toward the camera;
         hidden polylines prefer faces pointing away. Disambiguates
         top vs bottom of a slab (both project to the same 2D bbox).
      3. Secondary tiebreaker: smaller 2D bbox area wins. A smaller
         containing bbox is the more specific match — e.g. a hole face
         inside a larger plate face contains a point both faces overlap
         on, and we want the hole.
      4. Tertiary tiebreaker: closest 2D bbox center to the midpoint.
      5. If no bbox contains the midpoint, return None (unbound).

    ``prefer_hole_bore`` (hidden hole generators): a ``.wall`` /
    ``.bore`` that contains the midpoint wins over a planar face,
    even when facing would pick the plane. Applies to the seam
    (``HCompound``) and the silhouette (``OutLineHCompound``).

    A small tolerance (0.1 mm) expansion handles polylines that lie
    on the edge of a face's bbox.
    """
    if not polyline:
        return None
    mx, my = _polyline_midpoint(polyline)
    eps = 0.1   # mm — tolerance for "on the bbox boundary"

    containing = []
    for entry in face_bboxes:
        # 7-tuple / 8-tuple / 9-tuple (axis_2d) for safety.
        axis_2d = None
        if len(entry) >= 9:
            (named_face, xmin, ymin, xmax, ymax, cx, cy,
             faces_camera, axis_2d) = entry[:9]
        elif len(entry) == 8:
            named_face, xmin, ymin, xmax, ymax, cx, cy, faces_camera = entry
        else:
            named_face, xmin, ymin, xmax, ymax, cx, cy = entry
            faces_camera = True
        if (xmin - eps) <= mx <= (xmax + eps) and \
           (ymin - eps) <= my <= (ymax + eps):
            area = (xmax - xmin) * (ymax - ymin)
            d2 = (mx - cx) ** 2 + (my - cy) ** 2
            # Primary sort key: facing-match (0 = match, 1 = mismatch)
            facing_penalty = 0 if (faces_camera == prefer_facing) else 1
            containing.append(
                (facing_penalty, area, d2, named_face, axis_2d))
    if not containing:
        return None
    if prefer_hole_bore:
        hole_hits = [
            t for t in containing
            if hole_bore_role(t[3])
            and _polyline_is_hole_generator(polyline, t[4])
        ]
        if hole_hits:
            hole_hits.sort(key=lambda t: (t[1], t[2]))
            return hole_hits[0][3]
    containing.sort(key=lambda t: (t[0], t[1], t[2]))
    return containing[0][3]


def _polyline_is_hole_generator(polyline, axis_2d) -> bool:
    """True if ``polyline`` is elongated along the hole's projected axis.

    Side-view generators (seam and silhouette) are long and thin
    along the axis. A circular rim in a section is elongated
    *across* the axis and stays on the planar floor it bounds.
    """
    if axis_2d is None or len(polyline) < 2:
        return False
    xs = [p[0] for p in polyline]
    ys = [p[1] for p in polyline]
    dx, dy = max(xs) - min(xs), max(ys) - min(ys)
    long, short = max(dx, dy), min(dx, dy)
    if long < 1e-6 or long < 2.0 * max(short, 1e-9):
        return False
    poly_vert = dy >= dx
    axis_vert = abs(axis_2d[1]) >= abs(axis_2d[0])
    return poly_vert == axis_vert


def _polyline_midpoint(polyline: list) -> tuple:
    """The middle point of a polyline by sample-index, not arc length.
    Cheap; for our binning purposes the index midpoint is fine since
    polylines are sampled uniformly (32 samples per HLR edge)."""
    n = len(polyline)
    if n == 0:
        return (0.0, 0.0)
    mid = polyline[n // 2]
    return (mid[0], mid[1])


#: HLR silhouette extractors. The 2D no-arg methods
#: (``OutLineVCompound`` / ``OutLineHCompound``) omit generators that
#: exist only as 3D result edges (``In3d=True``) on OCCT 7.9 and 8.0.
_OUTLINE_VISIBLE = 'OutLineVCompound'
_OUTLINE_HIDDEN = 'OutLineHCompound'


def _shape_is_null(shape) -> bool:
    """True when ``shape`` is missing or an OCC null."""
    if shape is None:
        return True
    try:
        return bool(shape.IsNull())
    except Exception:
        return True


def _n_edges(compound) -> int:
    """How many edges ``compound`` holds, or 0 if it cannot be walked."""
    if _shape_is_null(compound):
        return 0
    try:
        from OCC.Core.TopAbs import TopAbs_EDGE
        from OCC.Core.TopExp import TopExp_Explorer

        count = 0
        explorer = TopExp_Explorer(compound, TopAbs_EDGE)
        while explorer.More():
            count += 1
            explorer.Next()
        return count
    except Exception:
        return 0


def _call_category_compound(hlr_to_shape, occ_method: str):
    """The no-arg HLR category compound, or None.

    Logs at warning if the method is missing or raises. A missing
    silhouette category must not abort the view: the rest of the
    drawing is still usable, and a hard fail would hide the part
    behind one OCC API break. The log is how the next break is seen.
    """
    fn = getattr(hlr_to_shape, occ_method, None)
    if fn is None:
        logger.warning(
            'HLR category %s is not on this pythonocc HLRBRep_HLRToShape',
            occ_method,
        )
        return None
    try:
        compound = fn()
    except Exception:
        logger.warning(
            'HLR category %s failed on this pythonocc/OCCT; '
            'drawing this view without those edges',
            occ_method,
            exc_info=True,
        )
        return None
    if _shape_is_null(compound):
        return None
    return compound


def _ensure_3d_curves(compound) -> None:
    """Write 3D curves onto HLR 2D edges that only have a pcurve.

    Outline (and some sharp) HLR edges often have no ``BRep_Tool.Curve``.
    ``BRepAdaptor_Curve`` still works on this pythonocc, but a wrapper
    that requires a 3D curve drops every such edge. ``BuildCurves3d``
    on the result compound is the OCCT-documented repair. Failures
    stay soft: discretisation still tries the adaptor and the 3D
    outline fallback.
    """
    if _shape_is_null(compound):
        return
    try:
        from OCC.Core.BRepLib import breplib

        breplib.BuildCurves3d(compound)
    except Exception:
        logger.warning(
            'BRepLib.BuildCurves3d failed on an HLR result compound',
            exc_info=True,
        )


def _outline_3d_compound(hlr_to_shape, *, visible: bool):
    """Silhouette edges from ``CompoundOfEdges(..., In3d=True)``.

    ``OutLineVCompound3d`` is the visible form. There is no
    ``OutLineHCompound3d``; hidden uses ``CompoundOfEdges`` directly.
    """
    if visible:
        fn = getattr(hlr_to_shape, 'OutLineVCompound3d', None)
        if callable(fn):
            try:
                compound = fn()
            except Exception:
                logger.warning(
                    'HLR category OutLineVCompound3d failed on this '
                    'pythonocc/OCCT; trying CompoundOfEdges(In3d=True)',
                    exc_info=True,
                )
            else:
                if not _shape_is_null(compound):
                    return compound
    compound_of_edges = getattr(hlr_to_shape, 'CompoundOfEdges', None)
    if not callable(compound_of_edges):
        return None
    try:
        from OCC.Core.HLRBRep import HLRBRep_TypeOfResultingEdge

        compound = compound_of_edges(
            HLRBRep_TypeOfResultingEdge.HLRBRep_OutLine,
            visible,
            True,
        )
    except Exception:
        logger.warning(
            'HLR CompoundOfEdges(OutLine, visible=%s, In3d=True) failed '
            'on this pythonocc/OCCT',
            visible,
            exc_info=True,
        )
        return None
    if _shape_is_null(compound):
        return None
    return compound


def _polylines_for_category(hlr_to_shape, occ_method: str, edge_samples: int,
                            projector=None, exclude_polylines=None) -> list:
    """Polylines from one HLRBRep_HLRToShape category method.

    Returns every polyline in the category, regardless of source face.

    When a silhouette category's 2D compound is empty (or every edge
    fails to convert), the 3D result (``In3d=True``) is projected
    through ``projector``. ``OutLineVCompound3d`` can include
    end-circle edges that already sit in ``VCompound``; the 3D
    fallback drops any polyline that matches ``exclude_polylines``
    (visible: ``visible_sharp``; hidden: ``hidden_sharp``). A working
    2D path is left unchanged so existing drawings do not move.
    """
    polylines = []
    seen: set = set()
    exclude_keys = set()
    skipped_exclude = 0
    for pl in exclude_polylines or ():
        exclude_keys.update(_undirected_polyline_keys(pl))

    def _add(compound, *, in3d: bool) -> int:
        nonlocal skipped_exclude
        added = 0
        for pl in _compound_to_polylines(
            compound, edge_samples,
            projector=projector if in3d else None,
        ):
            key = _polyline_key(pl)
            if key in seen:
                continue
            if in3d and exclude_keys and (
                    _undirected_polyline_keys(pl) & exclude_keys):
                skipped_exclude += 1
                continue
            seen.add(key)
            polylines.append(pl)
            added += 1
        return added

    compound = _call_category_compound(hlr_to_shape, occ_method)
    n_2d = _n_edges(compound)
    converted_2d = 0
    if compound is not None:
        converted_2d = _add(compound, in3d=False)
        if n_2d and converted_2d == 0:
            # 2D HLR edges with no 3D curve: write curves and retry
            # once before giving up on this compound.
            _ensure_3d_curves(compound)
            converted_2d = _add(compound, in3d=False)
        if n_2d and converted_2d == 0:
            logger.warning(
                'HLR category %s had %d edge(s) but none converted to '
                'polylines',
                occ_method, n_2d,
            )

    # 3D silhouettes only when the 2D outline path produced nothing.
    # A working 2D path must keep its polylines (and its DXF bytes);
    # 3D is the recovery for empty OutLineV/H on OCCT 7.9 / 8.0 (#3972).
    if (
        occ_method in (_OUTLINE_VISIBLE, _OUTLINE_HIDDEN)
        and projector is not None
        and converted_2d == 0
    ):
        outline_3d = _outline_3d_compound(
            hlr_to_shape, visible=(occ_method == _OUTLINE_VISIBLE),
        )
        n_3d = _n_edges(outline_3d)
        converted_3d = 0
        if outline_3d is not None:
            converted_3d = _add(outline_3d, in3d=True)
        if n_3d and converted_3d == 0 and skipped_exclude == 0:
            logger.warning(
                'HLR 3D silhouette category %s had %d edge(s) but none '
                'converted to polylines',
                occ_method, n_3d,
            )

    return polylines


def _compound_to_polylines(compound, edge_samples: int,
                           projector=None) -> list:
    """Discretize every edge in ``compound`` into a polyline. Returns
    a list of polylines.

    ``projector`` set means the edges are world-space 3D (HLR
    ``In3d=True``) and each sample is projected. Unset means 2D HLR
    edges whose X,Y are already sheet millimetres.
    """
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopoDS import topods

    if _shape_is_null(compound):
        return []
    polylines = []
    explorer = TopExp_Explorer(compound, TopAbs_EDGE)
    while explorer.More():
        edge = topods.Edge(explorer.Current())
        pts = _edge_to_polyline(edge, edge_samples, projector=projector)
        if pts:
            polylines.append(pts)
        explorer.Next()
    return polylines


def _polyline_key(polyline: list) -> tuple:
    """Deduplication key for a polyline. Rounds to 4 decimal places
    (~0.0001 mm tolerance) so floating-point noise in the per-face vs
    global sweep doesn't produce false negatives."""
    if not polyline:
        return ()
    x0, y0 = polyline[0]
    xn, yn = polyline[-1]
    return (
        round(x0, 4), round(y0, 4),
        round(xn, 4), round(yn, 4),
        len(polyline),
    )


def _undirected_polyline_keys(polyline: list) -> set:
    """``_polyline_key`` both ways: 3D fallback edges can reverse."""
    if not polyline:
        return {()}
    return {_polyline_key(polyline), _polyline_key(list(reversed(polyline)))}


# ── Edge discretization ───────────────────────────────────────────────────────

#: Kinds R12 / KF1DWG emit as native entities. A named ellipse or
#: spline is still an approximation on those backends — they draw the
#: samples. R2013 passes :data:`R2013_EXACT_KINDS`.
R12_EXACT_KINDS = frozenset({'line', 'circle', 'arc'})
R2013_EXACT_KINDS = frozenset({'line', 'circle', 'arc', 'ellipse', 'spline'})


def approximated_polylines(data: HiddenLineData, *,
                           exact_kinds=R12_EXACT_KINDS) -> list:
    """Every polyline in ``data`` that is an approximation of a curve.

    A polyline whose :class:`ProjectedCurve` is ``None`` and which has
    more than two points came from a curve HLR could not name — a
    B-spline, in practice — so all that reached the sheet is samples of
    it. On SVG, PDF or LaTeX that is invisible. On DXF it is a run of
    straight segments where the part has a curve, and
    ``docs/phase-d6-dxf-design.md`` §4 measured what that costs against
    a dimensioned tolerance.

    Two points with no curve is not an approximation: it is a straight
    run, and two points is all a straight run needs.

    **Nor is a run of collinear points**, however many of them there
    are, and that is not a nicety — it is the commonest case in any
    view that shows a hole edge-on. A circle viewed along its own plane
    projects to a *line segment*; HLR cannot name it a circle in that
    projection, so it comes back as samples, and every one of those
    samples lies exactly on the segment. The error the DXF gate exists
    to refuse — §4 of ``docs/phase-d6-dxf-design.md`` measured a 32-gon
    standing 0.02293 mm inside its circle, against tolerances of
    ±0.025 — is *zero* here. Emitting such a run as a `LWPOLYLINE` of
    collinear vertices is not an approximation of anything.

    Measured on the sheets that ship, 2026-09-08: ``coffee_mug`` 14
    flagged of which 12 collinear, ``starfighter_wing`` 20 of which 18.
    Both are still refused — each keeps two genuinely curved runs — but
    the counts their refusals quoted were mostly straight lines, and
    ``bracket_gdt``, once it gained a front view, was refused for 16
    runs of which **none** was curved at all.

    The tolerance is numeric rather than dimensional on purpose: a
    shallow arc is a real approximation no matter how shallow, so this
    must catch only runs that are degenerate to floating-point noise,
    not runs that are nearly straight. ``COLLINEAR_TOLERANCE_MM`` is a
    thousandth of a micron; the collinear runs above measure below
    1e-9 mm and the curved ones are five orders of magnitude out.

    Used by ``Drawing.release`` to decide whether a DXF of this sheet is
    exact enough to be a controlled document. Here rather than in
    ``document.py`` because what counts as an approximation is a fact
    about projection, and this is where projection is.
    """
    out = []
    for category in ('visible_sharp', 'visible_smooth', 'visible_outline',
                     'hidden_sharp', 'hidden_smooth'):
        for polyline in getattr(data, category, None) or ():
            curve = getattr(polyline, 'curve', None)
            kind = getattr(curve, 'kind', None) if curve is not None else None
            if kind in exact_kinds:
                continue
            if len(polyline) > 2 and not _is_collinear(polyline):
                out.append(polyline)
    return out


def polyline_sagitta(polyline) -> float:
    """How far this run of samples departs from the curve it stands for,
    in mm — its **worst** chord, not its average one.

    Each consecutive triple of samples defines a circle. Its radius
    ``R`` is the local curvature the samples imply, and a chord ``c``
    subtending it stands ``c²/(8R)`` off the arc at the midpoint. That
    number is the error a DXF introduces by drawing the chord instead of
    the curve: material the part has and the released geometry does not.

    **The worst chord and not the mean, and the two differ enough to
    matter.** ``docs/phase-d6-dxf-design.md`` §4 quotes 0.000955 mm for
    ``sae_manifold``'s R1/8 edge break, from a *mean* chord of
    0.15570 mm on a 3.175 mm radius. Measured here the same run's worst
    triple gives **0.002184 mm**, 2.3× that. A gate protects a machinist
    from the worst point on the part, not the average one, so this takes
    the maximum — and a reader comparing the two numbers should know
    they are answers to different questions rather than a disagreement.

    Returns 0.0 for a run with no measurable curvature: fewer than three
    points, or triples too near collinear for a circumradius to mean
    anything. Those are handled by ``approximated_polylines``, which
    never passes one here.
    """
    points = list(polyline)
    worst = 0.0
    for a, b, c in zip(points, points[1:], points[2:]):
        ab = math.hypot(b[0] - a[0], b[1] - a[1])
        bc = math.hypot(c[0] - b[0], c[1] - b[1])
        ca = math.hypot(c[0] - a[0], c[1] - a[1])
        # Twice the triangle's area, by the cross product. Zero means
        # the three samples are collinear and imply no curvature.
        area2 = abs((b[0] - a[0]) * (c[1] - a[1])
                    - (c[0] - a[0]) * (b[1] - a[1]))
        if area2 < _CIRCUMRADIUS_DEGENERATE_AREA:
            continue
        radius = ab * bc * ca / (2.0 * area2)
        chord = max(ab, bc)
        worst = max(worst, chord * chord / (8.0 * radius))
    return worst


#: Twice-area below which three samples imply no usable circumradius.
#: ``R = abc/2A`` runs away as A → 0, so a triple that is collinear to
#: floating-point noise would otherwise report a vast radius and a
#: meaningless sagitta. Well under the area of any triple on a real
#: sampled arc.
_CIRCUMRADIUS_DEGENERATE_AREA: float = 1e-18


#: How far a sample may sit off the chord between a run's two ends and
#: still count as being *on* it. A thousandth of a micron: far below any
#: manufacturing meaning, which is the point — this must separate a
#: degenerate run from a shallow curve, not a coarse curve from a fine
#: one. A shallow arc is still an approximation.
COLLINEAR_TOLERANCE_MM: float = 1e-6


def _is_collinear(polyline, tolerance: float = COLLINEAR_TOLERANCE_MM) -> bool:
    """True if every point of ``polyline`` lies on the chord between its
    first and last.

    Perpendicular distance to the chord rather than a fitted line: the
    chord is what a DXF would draw in its place, so the distance to it
    is exactly the error the substitution would introduce. A zero-length
    chord (a closed run) is never collinear — its points cannot all be
    on a point unless the run is degenerate in a way worth flagging.
    """
    points = list(polyline)
    (x0, y0), (x1, y1) = points[0], points[-1]
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy)
    if length == 0.0:
        return False
    return all(
        abs((px - x0) * dy - (py - y0) * dx) / length <= tolerance
        for px, py in points
    )


def _adapt_edge(edge):
    """``(BRepAdaptor_Curve, u0, u1)`` for ``edge``, or ``(None, 0, 0)``.

    HLR 2D outline edges often have no 3D curve. The adaptor still
    reads the pcurve on this pythonocc; if it does not, ``BuildCurve3d``
    / ``BuildCurves3d`` writes one and we retry.
    """
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve

    def _try():
        curve = BRepAdaptor_Curve(edge)
        u0 = curve.FirstParameter()
        u1 = curve.LastParameter()
        if u1 <= u0:
            return None
        return curve, u0, u1

    try:
        adapted = _try()
        if adapted is not None:
            return adapted
    except Exception:
        pass
    try:
        from OCC.Core.BRepLib import breplib

        build_one = getattr(breplib, 'BuildCurve3d', None)
        if callable(build_one):
            build_one(edge)
        else:
            breplib.BuildCurves3d(edge)
        adapted = _try()
        if adapted is not None:
            return adapted
    except Exception:
        pass
    return None, 0.0, 0.0


def _edge_to_polyline(edge, n_samples: int, projector=None) -> list:
    """Sample an edge into a :class:`ProjectedPolyline` of (x, y) tuples.

    HLR output edges are 2D (the z component is depth used for
    occlusion); we drop z. Uniform parametric sampling matches Spike 2.

    When ``projector`` is set the edge is a world-space 3D silhouette
    (HLR ``In3d=True``) and each sample is projected into the same
    sheet frame as the 2D HLR result.

    The samples are what every backend draws and are unchanged. What is
    new is that the polyline also carries the *curve* it came from when
    HLR handed back an exact one — see :class:`ProjectedCurve`.
    """
    from OCC.Core.gp import gp_Pnt

    curve, u0, u1 = _adapt_edge(edge)
    if curve is None:
        return []

    pts = []
    for i in range(n_samples + 1):
        t = i / n_samples
        u = u0 + t * (u1 - u0)
        try:
            p = curve.Value(u)
            if projector is not None:
                pts.append(_project_point(
                    projector, gp_Pnt(p.X(), p.Y(), p.Z())))
            else:
                pts.append(_to_sheet(p.X(), p.Y()))
        except Exception:
            return []
    return ProjectedPolyline(pts, curve=_curve_identity(curve, pts, u0, u1))


def _ellipse_dxf_point(centre, major_axis, ratio, t):
    """DXF ELLIPSE point: CCW about +Z from ``major_axis``."""
    mx, my = major_axis
    nx, ny = -my * ratio, mx * ratio
    c, s = math.cos(t), math.sin(t)
    return (centre[0] + mx * c + nx * s, centre[1] + my * c + ny * s)


def _ellipse_params_match(centre, major_axis, ratio, start, end, pts) -> bool:
    """True when DXF start/end sit on ``pts[0]`` and ``pts[-1]``."""
    p0 = _ellipse_dxf_point(centre, major_axis, ratio, start)
    p1 = _ellipse_dxf_point(centre, major_axis, ratio, end)
    tol = _CURVE_IDENTITY_TOLERANCE_MM
    return (
        math.hypot(p0[0] - pts[0][0], p0[1] - pts[0][1]) <= tol
        and math.hypot(p1[0] - pts[-1][0], p1[1] - pts[-1][1]) <= tol
    )


def _ellipse_indirect(ell, major_axis) -> bool:
    """True when the OCC frame is left-handed in the sheet (Z of Ax2 < 0)."""
    try:
        z = float(ell.Position().Direction().Z())
    except Exception:
        z = 0.0
    if z < 0.0:
        return True
    try:
        ydir = ell.YAxis().Direction()
        minor_r = float(ell.MinorRadius())
        yvec = _to_sheet_vec(float(ydir.X()) * minor_r, float(ydir.Y()) * minor_r)
    except Exception:
        return False
    return (major_axis[0] * yvec[1] - major_axis[1] * yvec[0]) < 0.0


def _pick_ellipse_params(centre, major_axis, ratio, u0, u1, pts, indirect):
    """DXF start/end that match the samples, or ``None``.

    DXF ELLIPSE runs counter-clockwise about +Z. An indirect OCC axis
    (``z = -1``) parameterizes the other way, so the first try is
    ``(2π − end, 2π − start)``. The other flip and the unflipped pair
    are tried if that pair's endpoints miss ``pts``.
    """
    two_pi = _FULL_TURN
    candidates = []
    if indirect:
        candidates.append((two_pi - u1, two_pi - u0))
        candidates.append((two_pi - u0, two_pi - u1))
    candidates.append((float(u0), float(u1)))
    if not indirect:
        candidates.append((two_pi - u1, two_pi - u0))
        candidates.append((two_pi - u0, two_pi - u1))
    for start, end in candidates:
        if _ellipse_params_match(centre, major_axis, ratio, start, end, pts):
            return start, end
    return None


def _ellipse_identity(adaptor, pts: list, u0: float, u1: float):
    """Sheet-mm ellipse from the HLR adaptor, or ``None``."""
    try:
        ell = adaptor.Ellipse()
        loc = ell.Location()
        centre = _to_sheet(loc.X(), loc.Y())
        major_r = float(ell.MajorRadius())
        minor_r = float(ell.MinorRadius())
        xdir = ell.XAxis().Direction()
    except Exception:
        return None
    if not (major_r > 0.0 and minor_r > 0.0):
        return None
    major_axis = _to_sheet_vec(float(xdir.X()) * major_r,
                               float(xdir.Y()) * major_r)
    ratio = minor_r / major_r
    worst = _ellipse_sample_error(centre, major_axis, ratio, pts)
    if worst is None or worst > _CURVE_IDENTITY_TOLERANCE_MM:
        return None
    start_param = end_param = None
    if abs(u1 - u0) < _FULL_TURN - _FULL_CIRCLE_TOLERANCE_RAD:
        picked = _pick_ellipse_params(
            centre, major_axis, ratio, float(u0), float(u1), pts,
            _ellipse_indirect(ell, major_axis),
        )
        if picked is None:
            return None
        start_param, end_param = picked
    return ProjectedCurve(
        kind='ellipse',
        center=centre,
        major_axis=major_axis,
        ratio=ratio,
        start_param=start_param,
        end_param=end_param,
    )


def _ellipse_sample_error(centre, major_axis, ratio, pts):
    """Worst sheet-mm departure of ``pts`` from the ellipse, or None."""
    mx, my = major_axis
    a = math.hypot(mx, my)
    if a <= 0.0 or ratio <= 0.0:
        return None
    ux, uy = mx / a, my / a
    vx, vy = -uy, ux
    b = a * ratio
    worst = 0.0
    for x, y in pts:
        dx, dy = x - centre[0], y - centre[1]
        local_x = dx * ux + dy * uy
        local_y = dx * vx + dy * vy
        implied = math.hypot(local_x / a, local_y / b)
        worst = max(worst, abs(implied - 1.0) * a)
    return worst


def _copy_bspline(bspline):
    """A writable copy of the adaptor's B-spline handle."""
    copied = bspline.Copy()
    try:
        from OCC.Core.Geom import Geom_BSplineCurve
        typed = Geom_BSplineCurve.DownCast(copied)
        if typed is not None:
            return typed
    except Exception:
        pass
    return copied


def _spline_sample_error(curve, pts, u0: float, u1: float):
    """Worst sheet-mm departure of ``pts`` from ``curve``, or None."""
    try:
        first = float(curve.FirstParameter())
        last = float(curve.LastParameter())
    except Exception:
        first, last = float(u0), float(u1)
    if abs(first - u0) <= 1e-9 and abs(last - u1) <= 1e-9:
        lo, hi = float(u0), float(u1)
    else:
        lo, hi = first, last
    n = len(pts)
    if n < 2 or hi <= lo:
        return None
    worst = 0.0
    try:
        for i, (x, y) in enumerate(pts):
            t = i / (n - 1)
            p = curve.Value(lo + t * (hi - lo))
            sx, sy = _to_sheet(p.X(), p.Y())
            worst = max(worst, math.hypot(sx - x, sy - y))
    except Exception:
        return None
    return worst


def _trim_bspline(curve, u0: float, u1: float):
    """``Segment(u0, u1)`` so the exported poles are the edge, not the parent.

    A non-periodic full-span copy is already that edge. A periodic one
    is not: OCC ``SetNotPeriodic`` alone unwraps poles and leaves an
    unclamped knot vector whose first pole is a parent control point,
    not ``Value(u0)``. ``Segment`` first (then ``SetNotPeriodic`` on
    the copy) clamps the knots and puts the first pole on the edge
    start. ``SetNotPeriodic`` can remap parameters, so the sample
    guard runs on the result of this trim.
    """
    if u1 <= u0:
        return None
    try:
        first = float(curve.FirstParameter())
        last = float(curve.LastParameter())
    except Exception:
        first, last = float(u0), float(u1)
    full = (abs(first - u0) <= 1e-9 and abs(last - u1) <= 1e-9)
    periodic = False
    try:
        periodic = bool(curve.IsPeriodic())
    except Exception:
        periodic = False
    if full and not periodic:
        return curve
    try:
        curve.Segment(float(u0), float(u1))
        return curve
    except Exception:
        if not periodic:
            return None
        try:
            curve.SetNotPeriodic()
            curve.Segment(float(u0), float(u1))
            return curve
        except Exception:
            return None


def _spline_identity(adaptor, pts: list, u0: float, u1: float):
    """Sheet-mm B-spline from the HLR adaptor, or ``None``.

    Hyperbola and parabola never reach here. A Bezier is converted
    through the adaptor's ``BSpline()`` handle when OCC provides one.

    ``adaptor.BSpline()`` is the parent curve. The edge is a trim of
    that curve, so the copy is ``Segment``-ed to ``u0..u1`` before
    poles and knots are exported. A periodic copy is ``Segment``-ed
    even when the edge is the full period, then ``SetNotPeriodic``,
    so the DXF knot vector is clamped and poles+degree+1.
    """
    try:
        bspline = adaptor.BSpline()
    except Exception:
        bspline = None
    if bspline is None:
        return None
    try:
        curve = _copy_bspline(bspline)
        trimmed = _trim_bspline(curve, float(u0), float(u1))
        if trimmed is None:
            return None
        worst = _spline_sample_error(trimmed, pts, float(u0), float(u1))
        if worst is None or worst > _CURVE_IDENTITY_TOLERANCE_MM:
            return None
        if trimmed.IsPeriodic():
            trimmed.SetNotPeriodic()
        n_poles = int(trimmed.NbPoles())
        n_knots = int(trimmed.NbKnots())
        degree = int(trimmed.Degree())
        poles = []
        for index in range(1, n_poles + 1):
            pole = trimmed.Pole(index)
            poles.append(_to_sheet(pole.X(), pole.Y()))
        knots = []
        for index in range(1, n_knots + 1):
            value = float(trimmed.Knot(index))
            mult = int(trimmed.Multiplicity(index))
            knots.extend([value] * max(mult, 0))
        weights = None
        if trimmed.IsRational():
            weights = tuple(
                float(trimmed.Weight(index))
                for index in range(1, n_poles + 1)
            )
    except Exception:
        return None
    if len(poles) < 2 or degree < 1 or len(knots) != len(poles) + degree + 1:
        return None
    return ProjectedCurve(
        kind='spline',
        control_points=tuple(poles),
        knots=tuple(knots),
        weights=weights,
        degree=degree,
        periodic=False,
    )


def _curve_identity(adaptor, pts: list, u0: float, u1: float):
    """The exact curve behind ``pts``, or ``None`` if there isn't one.

    Lines, circles, circular arcs, ellipses and B-splines are
    recovered. A hyperbola or parabola reads as ``None`` rather than
    being approximated into an ellipse: a *wrong* circle or ellipse
    in a DXF is a hole drilled in the wrong place, which is worse
    than the 32-gon it would replace. HLR returns a B-spline for a
    hole seen edge-on; that spline is named, not fitted to a circle.
    """
    from OCC.Core import GeomAbs

    if len(pts) < 2:
        return None

    try:
        kind = adaptor.GetType()
    except Exception:
        return None

    if kind == GeomAbs.GeomAbs_Line:
        return ProjectedCurve(kind='line', start=pts[0], end=pts[-1])

    if kind == GeomAbs.GeomAbs_Ellipse:
        return _ellipse_identity(adaptor, pts, u0, u1)

    if kind in (GeomAbs.GeomAbs_BSplineCurve, GeomAbs.GeomAbs_BezierCurve):
        return _spline_identity(adaptor, pts, u0, u1)

    if kind != GeomAbs.GeomAbs_Circle:
        return None

    try:
        circ = adaptor.Circle()
        centre = _to_sheet(circ.Location().X(), circ.Location().Y())
        radius = float(circ.Radius())
    except Exception:
        return None

    if not (radius > 0.0):
        return None

    # A projection that is not square-on turns a circle into an ellipse,
    # and OCC says so by returning GeomAbs_Ellipse — so reaching here
    # means the samples really do lie on this circle. Checked anyway,
    # because a curve identity that is wrong is worse than none: it is
    # the one thing a consumer will trust over the points.
    worst = max(abs(math.hypot(x - centre[0], y - centre[1]) - radius)
                for x, y in pts)
    if worst > _CURVE_IDENTITY_TOLERANCE_MM:
        return None

    if abs(u1 - u0) >= _FULL_TURN - _FULL_CIRCLE_TOLERANCE_RAD:
        return ProjectedCurve(kind='circle', center=centre, radius=radius)

    start, end = _arc_angles(centre, pts)
    if start is None:
        return None
    return ProjectedCurve(kind='arc', center=centre, radius=radius,
                          start_angle=start, end_angle=end)


def _arc_angles(centre: tuple, pts: list):
    """``(start, end)`` in degrees CCW in sheet coordinates.

    Taken from the sampled points, never from the circle's own frame. A
    frame-derived angle needs the handedness argument got right by hand
    from a comment, which is how two wrong view-frame tables happened in
    one day. The points arrive already in sheet coordinates, so no
    handedness reasoning stands between them and an angle — and that
    held through the 2026-09-09 frame change, which moved the sign of
    the raw y and left every sampled point where it was.

    Which of the two possible sweeps is the arc is decided by a sample
    from its middle: whichever direction passes through it is the one
    the arc goes.
    """
    def angle(p):
        return math.degrees(math.atan2(p[1] - centre[1], p[0] - centre[0]))

    first, last = angle(pts[0]), angle(pts[-1])
    middle = angle(pts[len(pts) // 2])

    def sweeps_through(a, b, m):
        """True if going CCW from ``a`` to ``b`` passes ``m``."""
        span = (b - a) % 360.0
        offset = (m - a) % 360.0
        return offset <= span

    if sweeps_through(first, last, middle):
        return first, last
    if sweeps_through(last, first, middle):
        return last, first
    return None, None


# ── Bounding box ──────────────────────────────────────────────────────────────

def _bbox_of_visible(data: HiddenLineData) -> Optional[tuple]:
    """(xmin, ymin, xmax, ymax) over every visible polyline, or None if empty.

    Visible only — the backend uses this to fit the view to the sheet,
    and hidden edges that extend beyond the visible silhouette would
    artificially inflate the box.
    """
    points = []
    for polyline in data.all_visible():
        points.extend(polyline)
    if not points:
        return None
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return (min(xs), min(ys), max(xs), max(ys))
