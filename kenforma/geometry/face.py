"""
kenforma.geometry.face
======================
``FaceStatus`` enum and ``NamedFace`` dataclass.

A ``NamedFace`` is a stable, symbolic name for a face on a Part's
B-rep. Faces persist in the registry even after they vanish from the
B-rep — a stale reference returns a precise diagnostic ("this face was
REMOVED by feature 'cut_extrude_3'") rather than a confusing 'face not
found'.

See ``docs/phase-d1-named-faces-design.md`` for the design rationale.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    # Avoid a cycle at import time; the registry imports NamedFace.
    from kenforma.geometry.registry import FaceRegistry

#: Registry cache value when ``FeatureEvaluator.evaluate`` already
#: failed for this part. Distinct from ``None`` (not tried yet) so a
#: later named face does not rebuild the same failing solid.
_OCC_COMPOUND_FAILED = object()


# ── FaceStatus ────────────────────────────────────────────────────────────────

class FaceStatus(Enum):
    """What's happened to a named face since it was created.

    Faces stay in the registry even after they vanish from the B-rep
    boundary, so a user reference can get a precise diagnostic rather
    than a confusing 'face not found.'

    States
    ------
    ACTIVE
        Present on the current B-rep boundary. The common case.

    REMOVED
        Cut clean away by a subsequent feature. No surviving piece on
        the B-rep boundary; the identifier persists for diagnostics.

    INTERIOR
        Welded inside a boolean union (or absorbed by an overlapping
        feature). Still exists as an internal face of the OCC B-rep
        but is no longer on the boundary; not selectable as a drawing
        face.

    **There were five states.** ``SPLIT`` and ``MERGED`` were the other
    two, and they were retired in 2026-09-09 because nothing ever
    assigned them. The design they belonged to — a cut face becoming a
    parent with ``<face>.split_N`` children — was replaced during D1
    itself by the model that shipped: **one name owns several OCC
    faces**, grouped by ``assign_matches_multi`` (PR #54) and enumerated
    across by ``NamedFace.edges`` (PR #57). That model is the better
    one, and it is why a drawing that dimensioned ``mounting`` before a
    cut still dimensions it after.

    What was left behind was four accessors that could only ever answer
    the same thing. Measured across all 888 faces of every shipped
    example before removing them: zero with a parent, zero children,
    zero descendants, zero needing an alias.
    """
    ACTIVE   = 'active'
    REMOVED  = 'removed'
    INTERIOR = 'interior'


def coerce_face_rgb(color) -> tuple[float, float, float]:
    """Normalise a face colour to an ``(r, g, b)`` triple in ``[0, 1]``.

    Accepts a ``kenforma.color.Color`` (anything with ``to_tuple``),
    a 6-digit hex string, or a 3-sequence of numbers. Presentation
    only — STEP CAF reads this; the geometry hash does not.
    """
    if isinstance(color, str):
        from kenforma.color import Color
        color = Color.from_hex(color)
    if hasattr(color, 'to_tuple'):
        rgb = color.to_tuple()
    else:
        try:
            rgb = tuple(float(channel) for channel in color)
        except TypeError as exc:
            raise TypeError(
                f'face colour must be Color, hex, or (r, g, b); '
                f'got {type(color)!r}'
            ) from exc
    if len(rgb) != 3:
        raise ValueError(
            f'face colour needs 3 channels, got {len(rgb)}')
    for index, value in enumerate(rgb):
        if not 0.0 <= value <= 1.0:
            raise ValueError(
                f'face colour channel {index} must be in [0, 1], '
                f'got {value}')
    return rgb


# ── Name pattern helpers ──────────────────────────────────────────────────────
#
# Two checks — one for propagator-generated identifiers (which users
# may NOT register as aliases), one for valid user aliases (letters,
# digits, underscores; must start with a letter; no dots).
#
# The reserved check is a whitelist of feature-kind prefixes followed
# by ``_<N>`` and an optional dotted tail. Using a whitelist instead
# of a regex like ``[a-z_]+_\d+`` because the regex form would also
# match user-intended aliases like ``bolt_bore_1`` or ``gasket_seat_3``,
# which is too restrictive on the alias side.
#
# Adding a new feature kind requires adding it to this set. That's
# the correct behavior: a new feature kind introduces new reserved
# identifiers, which previously-valid aliases could newly collide
# with — so the check has to know about every kind explicitly.

_RESERVED_FEATURE_KINDS: frozenset[str] = frozenset({
    # Sketch + reference
    'sketch',
    # Additive features
    'extrude', 'revolve', 'sweep', 'rib', 'boundary',
    'mounting_boss',
    # Subtractive features
    'cut_extrude', 'cut_revolve', 'cut_sweep', 'vent',
    # Patterns + mirrors
    'pattern_linear', 'pattern_circular',
    'pattern_curve', 'pattern_sketch', 'pattern_fill',
    'mirror',
    # Booleans
    'boolean_union', 'boolean_cut', 'boolean_intersect',
    # Rounding
    'fillet', 'fillet_variable', 'chamfer',
    'thicken', 'offset_face', 'delete_face', 'move_face',
    'rotate_face', 'wrap',
    'move_body', 'delete_body', 'split', 'intersect', 'derived',
    'surface_extrude', 'surface_revolve', 'surface_offset',
    'planar_surface', 'surface_trim', 'surface_extend', 'knit',
    'replace_face',
    'snap_hook', 'lip_groove',
    # Threads
    'thread', 'thread_hole', 'thread_bolt',
    # O-rings
    'oring_groove', 'oring_groove_radial',
    # Standards-based
    'sae_port', 'flange',
    # Foreign body (S1 STEP / IGES)
    'import_step',
    'import_iges',
    # Flex (bend / twist / taper / stretch)
    'flex',
})


# Compiled once at import. Matches:
#   <kind>_<digits>            e.g. extrude_0
#   <kind>_<digits>.<tail>     e.g. extrude_0.top, cut_extrude_3.wall_2
#   <kind>_<digits>.<tail>.<tail>...
# where each <tail> segment is alphanumeric + ``_`` + optional
# parenthesized comma-separated content. The parenthesised form was the
# retired MERGED identifier's; the pattern keeps accepting it so an
# alias that would have collided with one is still refused.

_TAIL_SEGMENT_PATTERN = r'[a-zA-Z_0-9()\,\.]+'

_RESERVED_IDENTIFIER_RE = re.compile(
    r'^(?P<kind>[a-z][a-z_]*)_(?P<n>\d+)(?:\.(?P<tail>' + _TAIL_SEGMENT_PATTERN + r'))?$'
)

_VALID_ALIAS_RE = re.compile(
    r'^[a-zA-Z][a-zA-Z0-9_]*$'
)


def is_reserved_identifier(s: str) -> bool:
    """True if ``s`` looks like a propagator-generated identifier.

    An identifier is reserved iff it starts with one of the known
    feature kinds (e.g. ``extrude``, ``cut_extrude``, ``pattern_circular``)
    followed by ``_<N>`` and optionally a dotted suffix.

    Aliases must NOT match this pattern; the registry refuses to
    accept such aliases.

    Examples that match (reserved):
        - ``extrude_0``
        - ``cut_extrude_3.wall_2``
        - ``pattern_circular_5.instance_2.extrude_0.top.split_0``

    Examples that don't match (not reserved — could be aliases):
        - ``mounting_face``       (``mounting`` is not a feature kind)
        - ``bolt_bore_1``          (``bolt_bore`` is not a feature kind)
        - ``gasket_seat_3``        (``gasket_seat`` is not a feature kind)
        - ``A``                    (single letter)
        - ``top``                  (no digit suffix)
    """
    m = _RESERVED_IDENTIFIER_RE.match(s)
    if m is None:
        return False
    kind = m.group('kind')
    return kind in _RESERVED_FEATURE_KINDS


def is_valid_alias(s: str) -> bool:
    """True if ``s`` is a syntactically valid user alias.

    Aliases must:
      - start with a letter (uppercase or lowercase)
      - contain only letters, digits, and underscores
      - contain NO dots (dots are reserved for identifier suffixes)
      - not match the reserved identifier pattern (no ``extrude_N``,
        ``cut_extrude_N``, etc.)

    Validity alone isn't sufficient — the alias must also not
    already be in use on another face. That check happens in
    ``FaceRegistry.set_alias``.
    """
    if not _VALID_ALIAS_RE.match(s):
        return False
    return not is_reserved_identifier(s)


# ── Edge numbering ───────────────────────────────────────────────────────────

#: Decimal places a 3D point is rounded to before it enters an edge
#: key — three of a millimetre, i.e. 1 µm. Coarse enough to absorb
#: floating-point noise, fine enough that no two distinct edges of a
#: real part round together.
EDGE_KEY_PLACES = 3


def edge_geom_key(occ_edge) -> tuple:
    """An OCC edge's ``(start, midpoint, end)``, each rounded to 1 µm.

    Start alone will not do — a vertex is shared by every edge meeting
    there — so the midpoint and end come too. Used for two things:
    telling whether two pieces of one split surface hold the same
    boundary edge in common, and (through :func:`edge_sort_key`)
    deciding what ``edge_<N>`` numbers.
    """
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve

    curve = BRepAdaptor_Curve(occ_edge)
    u0, u1 = curve.FirstParameter(), curve.LastParameter()

    def point(u):
        pt = curve.Value(u)
        return (round(pt.X(), EDGE_KEY_PLACES),
                round(pt.Y(), EDGE_KEY_PLACES),
                round(pt.Z(), EDGE_KEY_PLACES))

    return point(u0), point((u0 + u1) / 2.0), point(u1)


def edge_sort_key(occ_edge) -> tuple:
    """What ``<face>.edge_<N>`` is numbered by: :func:`edge_geom_key`
    with the two endpoints ordered so traversal direction drops out.

    This used to be the **start point alone**, and the GPU seat measured
    what that cost (#433,
    `docs/gpu-edge-pick-route2-2026-09-09.md` §1): every edge meeting
    another at a vertex shares that key with it, so **621 of 788**
    shipped faces tied — all 142 cylinders, all 192 cones. Python's sort
    is stable, so a tie fell through to ``TopExp_Explorer`` order, and
    on four faces in five ``edge_<N>``'s index came from OCC's traversal
    rather than from the rule the docstring named. Nothing outside OCC
    reproduces a traversal, so the number was neither derivable nor,
    for most faces, the thing it was documented to be.

    **Ordering the endpoints is not cosmetic.** Measured over
    ``examples/``, it changes the order on **551 of the 1,134** faces
    that carry edges. Which way round OCC walked an edge is a fact
    about how the solid was built, not about the face's boundary.

    Ties that remain are between two traversals of one curve — a
    cylinder's seam, both copies of which ``NamedFace.edges`` keeps
    deliberately — so which of them takes index N is not observable.
    ``tests/test_gpu_edge_numbering_occ.py`` pins that no two
    *different* curves ever tie.
    """
    start, middle, end = edge_geom_key(occ_edge)
    if end < start:
        start, end = end, start
    return start, middle, end


def _union_same_side_operands(part, identifier: str, partner_id: str) -> bool:
    """True when ``identifier`` and ``partner_id`` are caps of union operands.

    Same-side partner grouping is for that explicit pair: OCC left
    two coplanar caps and the matcher gap-gates both. A name that
    only shares a plane with many other faces is not that pair.
    """
    this = identifier.rsplit('.', 1)[0]
    other = partner_id.rsplit('.', 1)[0]
    if not this or not other or this == other:
        return False
    from kenforma.geometry._propagation import boolean_operand_names
    for feat in getattr(part, '_features', ()) or ():
        if getattr(feat, 'kind', None) != 'union':
            continue
        names = set(boolean_operand_names(feat))
        if this in names and other in names:
            return True
    return False


# ── NamedFace ─────────────────────────────────────────────────────────────────

@dataclass
class NamedFace:
    """A face identifier with status, provenance, and lookup helpers.

    A ``NamedFace`` is owned by a ``FaceRegistry`` (one registry per
    Part). The registry sets ``_registry`` after adding the face so
    that ``edges``, ``set_alias`` and the frame helpers can reach the
    registry — and through ``_registry._part``, the Part's OCC compound
    — without callers passing either around.

    *(That sentence used to name ``children``, ``descendants`` and
    ``ancestors``. Those went with the SPLIT/MERGED model in #346;
    ``tests/test_d1_doc_matches_the_tree.py`` asserts they are absent,
    so the promise here outlived the methods by one PR.)*

    Fields
    ------
    identifier : str
        The feature-relative truth, e.g. ``extrude_0.top``,
        ``cut_extrude_3.wall_0``, ``pattern_circular_5.instance_2.top``.
        Stable across part edits as long as the underlying feature
        survives.

    status : FaceStatus
        ACTIVE on creation. Transitions to REMOVED or INTERIOR as later
        features touch this face.

    created_by : str
        The feature name that originally CREATED this face — not the
        feature that later touched it. See B3 in the design doc.

    alias : Optional[str]
        Human-friendly name if set (e.g. ``mounting_face``). Falls back
        to ``identifier`` for display via ``display_name``.

    provenance : list[str]
        Chain of feature names that have touched this face since
        creation. Defaults to ``[created_by]``. Used for debugging
        propagation and for diagnostic messages on stale references.

    color : Optional[tuple[float, float, float]]
        RGB in ``[0, 1]`` this face carries into STEP CAF via the
        XCAF ColorTool. ``None`` (the default) leaves the face
        unstyled. Presentation only — the geometry hash does not
        move. The registry owns the colour the same way it owns
        aliases, so a later feature rebuild keeps it.

    _registry : Optional[FaceRegistry]
        Back-reference set by ``FaceRegistry.add()``. Not part of the
        public API; excluded from ``repr``.
    """

    identifier: str
    status:     FaceStatus
    created_by: str
    alias:      Optional[str]        = None
    provenance: list[str]            = field(default_factory=list)
    color:      Optional[tuple[float, float, float]] = field(
        default=None, compare=False)
    _registry:  Optional['FaceRegistry'] = field(default=None, repr=False, compare=False)
    # Lazy cache for the .edges property. Populated on first access.
    # Excluded from comparison so two NamedFaces with the same identifier
    # are still equal regardless of whether edges have been resolved.
    _cached_edges: Optional[list] = field(default=None, repr=False, compare=False)

    def __post_init__(self):
        # Default provenance to [created_by] if not provided.
        # Empty-by-default is the dataclass behavior; we patch here so
        # callers don't have to remember.
        if not self.provenance:
            self.provenance = [self.created_by]

    # ── Identity ──────────────────────────────────────────────────────────────
    #
    # NamedFace identity is its ``identifier`` — the feature-relative
    # truth that stays stable across part edits. Two NamedFaces with the
    # same identifier ARE the same face semantically, even if other
    # fields (alias, status, provenance) have evolved.
    #
    # We override the dataclass-synthesized ``__eq__`` (which compared
    # every field) to match this semantic, and add ``__hash__`` so
    # NamedFaces can be dict keys and set elements. The drawing module's
    # ``HiddenLineData.face_to_polylines`` relies on this — projected
    # polylines are keyed by the NamedFace they came from.

    def __eq__(self, other) -> bool:
        if not isinstance(other, NamedFace):
            return NotImplemented
        return self.identifier == other.identifier

    def __hash__(self) -> int:
        return hash(self.identifier)

    # ── Convenience properties ────────────────────────────────────────────────

    @property
    def display_name(self) -> str:
        """Alias if set, else the identifier. What the UI shows."""
        return self.alias if self.alias else self.identifier

    @property
    def part(self):
        """The ``Part`` this face belongs to, or None.

        A face reaches its part through its registry, and three places
        needed that walk before this property existed — ``edges``,
        ``_matched_occ_faces`` and ``datum._part_of`` — each writing
        ``self._registry._part`` with its own None guard. None here
        means a face from a standalone ``FaceRegistry``, which is a real
        case (the registry is testable on its own) rather than an error;
        what to *say* about it differs per caller, so the message stays
        with the caller and only the walk lives here.
        """
        registry = getattr(self, '_registry', None)
        return getattr(registry, '_part', None) if registry is not None else None

    # ── Edges (Phase D3 Thread A2) ────────────────────────────────────────────

    @property
    def edges(self) -> list:
        """Return the NamedEdges bounding this face, in stable order.

        Lazy: on first access, walks ``self._registry._part`` to build
        the OCC compound (or reuse a cached one), finds the OCC face
        that matches this NamedFace via the attribute matcher, enumerates
        the OCC face's edges, and wraps each in a ``NamedEdge``.

        Order is **lexicographic by the (start, midpoint, end) triple**
        (each rounded to 1 µm to absorb floating-point noise), with the
        two endpoints ordered so the direction OCC traversed the edge in
        does not enter the key. Stable across part edits as long as the
        face's edge set doesn't change. Identifier convention is
        ``<face_identifier>.edge_<N>`` where N is the position in the
        sorted order.

        The start point alone used to be the key, and it tied on four
        shipped faces in five — every cylinder and every cone — so the
        index fell through to ``TopExp_Explorer`` order and this
        paragraph was not true of most faces. See ``_resolve_edges``.

        Returns an empty list if:
          - the registry has no part back-reference (registry used
            standalone for testing)
          - the part can't be evaluated to a compound (OCC missing,
            evaluation error)
          - the attribute matcher couldn't bind this NamedFace to an
            OCC face (Y-min limitations on ``.lateral`` etc.)

        Cached on the NamedFace after first computation. Mutating the
        underlying part after a cache hit returns stale results — but
        Parts are built once and read many times, so this is fine for
        normal use.
        """
        if self._cached_edges is not None:
            return list(self._cached_edges)

        edges_list = self._resolve_edges()
        self._cached_edges = edges_list
        return list(edges_list)

    def edges_unavailable_reason(self) -> Optional[str]:
        """Why :attr:`edges` is empty, or ``None`` if it is not empty.

        :attr:`edges` returns ``[]`` for four different situations, and
        deliberately so — every caller before now wanted to degrade
        rather than crash. But three of them mean *"this face's edges
        could not be enumerated"* and only the fourth means *"this face
        has no edges"*, and a caller that confuses the two is wrong in
        the worst available way: on the kernel's own tier, which has no
        OpenCASCADE, every face reports zero edges and a feature built
        from them comes out empty **and silent**.

        That is the failure K1's outline names — a ``.kenforma`` that
        fillets ``Boss1.top.edges`` building a zero-edge fillet on CI and
        a real one on a laptop. ``Part.named_edge`` asks here rather than
        guessing, so the difference surfaces as an exception naming the
        cause instead of as an absence.

        Returns a reason phrase suitable for dropping into an error
        message. Cheap: it repeats only the guard checks, never the edge
        walk.
        """
        if self._registry is None or self._registry._part is None:
            return ('the face registry has no part back-reference, so '
                    'there is nothing to enumerate edges on')

        try:
            import OCC.Core.TopExp  # noqa: F401
        except ImportError:
            return ('OpenCASCADE is not available in this environment, so '
                    'edges cannot be enumerated — the same part will '
                    'report edges on a tier that has it')

        if not self.occ_faces():
            return (f'the face binder could not match {self.identifier!r} '
                    f'to any face on the built solid, so its edges cannot '
                    f'be enumerated')

        if not self.edges:
            return f'{self.identifier!r} bounds no edges on the built solid'

        return None

    def occ_face(self):
        """The OCC ``TopoDS_Face`` this NamedFace binds to, or None.

        Public name for the binder walk. Pattern-instance callers go
        through :meth:`kenforma.geometry.pattern_ref.InstanceRef.occ_face`
        so they never assemble the identifier; this is the same match
        that walk reaches.

        The **representative** when a boolean left the surface as
        several faces — the largest piece, which is what best stands
        for the surface when only one face can be returned. Deriving a
        datum's kind wants exactly that. Callers that need the *whole*
        surface want :meth:`occ_faces`.

        Returns None rather than raising for every ordinary reason it
        can fail — no part back-reference, OCC absent, evaluation
        error, no match — so callers can degrade instead of crashing.
        """
        return self._matched_occ_face()

    def occ_faces(self, *, compound=None) -> tuple:
        """Every OCC face this NamedFace owns, representative first.

        Public name for :meth:`_matched_occ_faces`. A keyway splits a
        bore into two OCC faces at the cylinder's seam, and **both of
        them are the bore**.

        ``compound`` matches against that shape instead of the whole
        model. A linked curve passes the model as it stood before its
        sketch, so a feature the sketch drives cannot remove its source.
        """
        return self._matched_occ_faces(given=compound)

    def _matched_occ_face(self):
        """The OCC ``TopoDS_Face`` this NamedFace binds to, or None.

        The **representative** when a boolean left the surface as
        several faces — the largest piece, which is what best stands
        for the surface when only one face can be returned. Deriving a
        datum's kind wants exactly that. Callers that need the *whole*
        surface want :meth:`_matched_occ_faces`.

        Returns None rather than raising for every ordinary reason it
        can fail — no part back-reference, OCC absent, evaluation
        error, no match — so callers can degrade instead of crashing.
        """
        group = self._matched_occ_faces()
        return group[0] if group else None

    def _matched_occ_faces(self, *, given=None) -> tuple:
        """Every OCC face this NamedFace owns, representative first.

        A keyway splits a bore into two OCC faces at the cylinder's
        seam, and **both of them are the bore**. ``assign_matches``
        returns only the representative, so anything reading the whole
        surface through it silently loses half the geometry — which is
        what ``NamedFace.edges`` was doing.
        ``assign_matches_multi`` (the B-rep seat's #54) is the form
        that answers with the group, and this is the kernel-side caller
        its docstring names: *"binding projected polylines to a name,
        or enumerating a face's edges"*.

        Returns ``()`` on every ordinary failure. A face nothing split
        gives a 1-tuple, so the representative path above is unchanged
        for it.

        Walks to the part through the registry, evaluates (and caches
        on the registry) the OCC compound, and asks the matcher.
        Function-local imports avoid a circular dependency (geometry/
        → drawing/binding/ → geometry/).
        """
        if self._registry is None or self._registry._part is None:
            return ()

        try:
            from kenforma.export.step import FeatureEvaluator
            from kenforma.drawing.binding import (
                assign_matches_multi, expected_attrs,
            )
            from kenforma.drawing.binding.match import score_match
            from kenforma.drawing.binding.occ_attrs import (
                occ_face_attrs, seam_split_groups,
            )
            from OCC.Core.TopExp import TopExp_Explorer
            from OCC.Core.TopAbs import TopAbs_FACE
            from OCC.Core.TopoDS import topods
        except ImportError:
            return ()

        part = self._registry._part

        # Build (and lightly cache) the OCC compound. Cache lives on
        # the registry — first call evaluates, subsequent calls reuse.
        # A build that raises is cached too: lifting_eye names 165
        # faces and the fillet fails, and repeating that failure once
        # per name was a minute by itself. The answer is still no
        # faces.
        compound = given if given is not None else getattr(
            self._registry, '_cached_compound', None)
        if compound is None:
            try:
                compound, _ = FeatureEvaluator(part, posed=False).evaluate()
            except Exception as exc:
                self._registry._cached_compound = _OCC_COMPOUND_FAILED
                self._registry._cached_compound_error = str(exc)
                return ()
            self._registry._cached_compound = compound
            self._registry._cached_compound_error = None
        if compound is _OCC_COMPOUND_FAILED:
            return ()

        # The match does not depend on which name asked first. Edges
        # and ``_matched_occ_faces`` both ask; the second one must
        # not score the solid again. Keyed by the compound so a
        # rebuilt solid is not answered from the previous one.
        remembered = getattr(self, '_cached_matched_occ_faces', None)
        if remembered is not None and remembered[0] is compound:
            return remembered[1]

        def _remember(found: tuple) -> tuple:
            self._cached_matched_occ_faces = (compound, found)
            return found

        from kenforma.geometry.step_import import (
            identity_import_assignments,
            node_is_import_step,
        )
        if self.created_by and node_is_import_step(part, self.created_by):
            return _remember(tuple(
                identity_import_assignments(part, compound).get(self) or ()))

        # Attribute extraction and seam grouping are facts about the
        # solid, not about this name. Doing them once per named face
        # re-ran ``occ_face_attrs`` — and its iso-curve sampling —
        # over every OCC face for every name. On castle_dice_tower
        # that is 879 names against 1272 faces, and the walk did not
        # finish. The bundle is the one exploration, reused. A
        # different compound (a rebuilt part) misses and is rebuilt.
        # A given compound keeps its own slot so a linked-curve match
        # does not evict the whole-model bundle every other call.
        slot = ('_cached_given_bundle' if given is not None
                else '_cached_match_bundle')
        bundle = getattr(self._registry, slot, None)
        if bundle is None or bundle[0] is not compound:
            occ_faces = []
            explorer = TopExp_Explorer(compound, TopAbs_FACE)
            while explorer.More():
                occ_faces.append(topods.Face(explorer.Current()))
                explorer.Next()
            if not occ_faces:
                setattr(self._registry, slot, (compound, (), None))
                return _remember(())
            # The grouping is over *all* the solid's faces, not just
            # this one: whether two faces are pieces of one surface
            # is a fact about them, and asking with a one-face list
            # would find no groups at all.
            try:
                groups = seam_split_groups(occ_faces)
            except Exception:
                groups = None
            occ_with_attrs = tuple(
                (f, occ_face_attrs(f)) for f in occ_faces)
            bundle = (compound, occ_with_attrs, groups)
            setattr(self._registry, slot, bundle)
            # One expected_attrs walk per name, before the
            # per-name match. Grouping-peer discovery and each
            # later ``_matched_occ_faces`` share the face cache
            # (#3264). Per-face: a predictor failure must not
            # skip the rest of the names.
            for nf in part.named_faces():
                try:
                    expected_attrs(nf, part)
                except (TypeError, ValueError, KeyError, AttributeError):
                    continue
        else:
            _, occ_with_attrs, groups = bundle
            if not occ_with_attrs:
                return _remember(())

        expected = expected_attrs(self, part)
        nf_with_exp = [(self, expected)]
        # The bundle attrs are read-only. ``_merged_attrs`` copies
        # before it unions a group; ``score_match`` only reads.
        # Copying 1272 dicts per name was 879 × N allocations on
        # castle_dice_tower and did not change any score (#3264).
        occ_list = occ_with_attrs
        # Same-side coplanar partners (Lead Q2=A) are one surface and
        # two names. OCC may still emit both caps as coplanar faces;
        # the matcher then gap-gates (two scores of 0). Grouping them
        # here is the seam-split answer for that pair: one candidate,
        # one representative, both names bind the same face.
        #
        # Only that pair. ``score_match`` ≈ 0 on a polygon cap is
        # "same plane, predicted point inside the bbox" — every
        # remnant at the station of ``volute_casing``
        # ``ScrollBody.bottom`` / ``.top`` and of
        # ``castle_dice_tower`` ``Tray.bottom`` qualifies, and
        # folding them made those names enumerate 146 / 140 / 5
        # edges. The pair is an explicit ``union`` of the two
        # partner features, and OCC left exactly two faces.
        match_groups = list(groups) if groups else []
        partner_id = expected.get('same_side_partner')
        if partner_id:
            plane = [
                index
                for index, (_face, attrs) in enumerate(occ_with_attrs)
                if score_match(expected, attrs) <= 1e-9
            ]
            if (len(plane) == 2
                    and _union_same_side_operands(
                        part, self.identifier, partner_id)):
                match_groups.append(plane)
        assignments = assign_matches_multi(
            nf_with_exp,
            occ_list,
            groups=match_groups or None)
        return _remember(tuple(assignments.get(self) or ()))

    # ── Datums (Phase D5.1) ───────────────────────────────────────────────────

    def as_datum(self, letter: str, *, kind: Optional[str] = None) -> 'NamedFace':
        """Declare this face as datum ``letter`` on its part, and return
        it for chaining::

            part.named_face('mounting_face').as_datum('A')

        A datum is a property of the geometry rather than of one sheet
        (design doc D5-3), so the letter lands in a part-scoped table
        that every drawing of the part reads.

        ``kind`` is derived from the surface when not given — a
        cylindrical or conical face establishes an axis, a spherical
        one a point, everything else a plane.

        Raises ``DatumLetterInUseError`` if another face already holds
        the letter, ``FaceAlreadyDatumError`` if this face already
        holds a different one, and ``ValueError`` for a letter Y14.5
        does not allow. Re-declaring the same letter on the same face
        is a no-op. The policy lives in ``kenforma.geometry.datum``.
        """
        from kenforma.geometry.datum import declare_datum
        return declare_datum(self, letter, kind=kind)

    @property
    def datum(self):
        """The ``Datum`` declared on this face, or None."""
        from kenforma.geometry.datum import datum_of
        return datum_of(self)

    def datum_target(self, index: int = 1, *,
                     area: Optional[float] = None,
                     movable: bool = False) -> 'NamedFace':
        """Declare a Y14.5 §4.24 datum target on this face.

        The face must already carry ``as_datum``. ``index`` is
        one-based (A1, A2). Omit ``area`` for a target point
        (the X); pass a millimetre diameter for a circular
        target area.         The 3D overlay paints the divided
        circle (#756 painted the boxed letter).
        ``movable=True`` adds the filled triangle on the
        leader — overlay leftover of #1023. Wave 224 leftover:
        ``DatumTarget.of`` is the shop-sheet consume of
        letter / index / area. Wave 225 leftover: that
        consume also takes ``movable``.
        """
        from kenforma.geometry.datum import declare_datum_target
        return declare_datum_target(
            self, index, area=area, movable=movable)

    @property
    def datum_targets(self) -> tuple:
        """Every ``DeclaredDatumTarget`` on this face, index order."""
        from kenforma.geometry.datum import targets_of
        return targets_of(self)

    # ── Geometric tolerances (Phase D7.1) ─────────────────────────────────────

    def tolerance(self, characteristic, zone, *, datums=(),
                  composite=None, composite_datums=(),
                  tangent_plane=False,
                  unequally_disposed=False,
                  unequally_disposed_offset=None,
                  translation=False,
                  derived=False,
                  unit_basis=False,
                  average=False,
                  mmc=False,
                  lmc=False,
                  diametral=False,
                  datum_mmc=None,
                  datum_lmc=None,
                  reference=False,
                  basic=False) -> 'NamedFace':
        """Declare a geometric tolerance on this face, and return it for
        chaining::

            part.named_face('Boss1.top').tolerance(
                Characteristic.FLATNESS, ToleranceZone(0.05))

            part.named_face('Cut1.wall').tolerance(
                Characteristic.POSITION,
                ToleranceZone(0.5, diametral=True),
                datums=('A', 'B', 'C'),
                composite=ToleranceZone(0.1, diametral=True),
                composite_datums=('A',))

        ``as_datum``'s twin, and part-scoped for the same reason: a
        flatness callout is a fact about the part, so two drawings of it
        must not be able to disagree (design doc D7 §2, Andrew's answer
        to Q2).

        ``datums`` takes ``DatumReference`` objects or bare letters,
        which are wrapped. Unlike a datum letter, a face may carry
        several tolerances — a located hole normally has both position
        and perpendicularity — but not the same characteristic twice,
        which raises ``ToleranceAlreadyDeclaredError``. The semantic
        rules (a form tolerance takes no datums, a diametral zone suits
        only some characteristics) are the feature control frame's own
        and are not restated; the policy lives in
        ``kenforma.geometry.tolerance``.

        ``composite`` is the Y14.5 composite lower segment — the
        tighter zone the sheet ``CompositeFrame`` already draws.
        One characteristic, two rows, one declaration. The 3D
        overlay paints that stacked box (#765 painted the
        single-row frame).
        ``tangent_plane=True`` is the Y14.5 tangent-plane
        leftover (#1062): the FCF cell letters ``Ⓣ``.
        Same flag as ``DeclaredDimension.tangent_plane``.
        ``unequally_disposed=True`` is the Y14.5
        unequally-disposed FCF-cell leftover
        (Wave 183; #1074 / #1076 ``udp_place``
        parked this): the feature-control
        frame cell letters ``Ⓤ``
        (``|⌓|0.050 Ⓤ|A|``, ASCII
        ``|PROFS|0.050(U)|A|``). Same flag
        as ``DeclaredDimension.unequally_disposed``.
        Dimension-letter ``Ⓤ`` stays #1076.
        ``unequally_disposed_offset=`` is the
        Wave 184 leftover (first unused
        honest sibling after #1156
        glyph-only FCF Ⓤ): the feature-
        control frame cell letters the
        amount after Ⓤ
        (``|⌓|0.050 Ⓤ 0.100|A|``, ASCII
        ``|PROFS|0.050(U)0.100|A|``).
        Glyph-only FCF Ⓤ stays #1156.
        Dimension-letter amount stays #1082.
        ``translation=True`` is the Y14.5
        translation leftover (#1081):
        the FCF cell letters ``▶``.
        Same flag as ``DeclaredDimension.translation``.
        ``derived=True`` is the Y14.5
        derived-feature leftover
        (#1098 sibling):
        the FCF cell letters ``Ⓓ``.
        Same flag as ``DeclaredDimension.derived``.
        Mark-as-derived UI stays the
        chrome sibling — that leftover
        is the cell / overlay / sheet.
        ``unit_basis=True`` is the Y14.5
        unit-basis leftover
        (#1105 sibling):
        the FCF cell letters ``UB``.
        Same flag as ``DeclaredDimension.unit_basis``.
        Mark-as-unit-basis UI stays the
        chrome sibling — that leftover
        is the cell / overlay / sheet.
        ``average=True`` is the Y14.5
        average leftover
        (#1111 sibling):
        the FCF cell letters ``AVG``.
        Same flag as ``DeclaredDimension.average``.
        Mark-as-average UI stays the
        chrome sibling — that leftover
        is the cell / overlay / sheet.
        ``mmc=True`` is the Y14.5
        MMC leftover
        (#1117 sibling):
        the FCF cell letters ``Ⓜ``.
        Same flag as ``DeclaredDimension.mmc``.
        ``lmc=True`` is the LMC
        sibling: the FCF cell
        letters ``Ⓛ``. Same flag
        as ``DeclaredDimension.lmc``.
        Refused together.
        Mark-as-MMC/LMC UI stays the
        chrome sibling — this leftover
        is the cell / overlay / sheet.
        ``diametral=True`` is the Y14.5
        diametral-zone leftover
        (#1123 sibling):
        the FCF cell letters ``⌀``.
        Same flag as
        ``DeclaredDimension.diametral``
        and ``ToleranceZone.diametral``.
        ``DIAMETER`` / ``DIAMETRAL``
        size kinds already letter this
        prefix; the flag does not
        double-letter. Mark-as-diametral
        UI stays the chrome sibling —
        this leftover is the cell /
        overlay / sheet.
        ``datum_mmc=`` / ``datum_lmc=``
        are the Y14.5 datum-letter
        MMC / LMC leftover (Wave 180):
        the FCF datum cell letters
        ``Ⓜ`` / ``Ⓛ``. A letter
        or a sequence of letters
        already in ``datums`` /
        ``composite_datums``. Sets
        ``DatumReference.mmc`` /
        ``DatumReference.lmc``.
        Modifier.MMC / LMC already
        letter this glyph; the flag
        does not double-letter.
        Zone ``mmc=True`` /
        ``lmc=True`` stay #1123.
        Mark-as-datum-MMC/LMC UI
        stays the chrome sibling —
        this leftover is the cell /
        overlay / sheet.
        ``reference=True`` is the Y14.5
        §1.7.6 leftover (#1088):
        the FCF cell letters parentheses
        around the zone value. Same flag
        as ``DeclaredDimension.reference``.
        Mark-as-reference UI stays the
        chrome sibling — that leftover
        is the cell.
        ``basic=True`` is the Y14.5
        §1.3.23 leftover (#1092):
        the FCF cell letters a
        theoretically exact box around
        the zone value. Same flag as
        ``DeclaredDimension.basic``.
        Overlay box strokes stay #841.
        Mark-as-basic UI stays the
        chrome sibling — this leftover
        is the cell.
        """
        from kenforma.geometry.tolerance import declare_tolerance
        return declare_tolerance(
            self, characteristic, zone, datums=datums,
            composite=composite, composite_datums=composite_datums,
            tangent_plane=tangent_plane,
            unequally_disposed=unequally_disposed,
            unequally_disposed_offset=unequally_disposed_offset,
            translation=translation,
            derived=derived,
            unit_basis=unit_basis,
            average=average,
            mmc=mmc,
            lmc=lmc,
            diametral=diametral,
            datum_mmc=datum_mmc,
            datum_lmc=datum_lmc,
            reference=reference,
            basic=basic)

    @property
    def tolerances(self) -> tuple:
        """Every ``Tolerance`` declared on this face, in declaration order.

        A tuple rather than a single value because, unlike a datum, one
        face carries as many as it needs.
        """
        from kenforma.geometry.tolerance import tolerances_of
        return tolerances_of(self)

    def dimension(self, kind, nominal, *, to=None, plus_minus=None,
                  plus=None, minus=None, basic=False,
                  reference=False, limit=False,
                  not_to_scale=False,
                  maximum=False, minimum=False,
                  places=None,
                  statistical=False,
                  arc_length=False,
                  spherical=False,
                  controlled_radius=False,
                  square=False,
                  depth=False,
                  counterbore=False,
                  countersink=False,
                  spotface=False,
                  taper=False,
                  slope=False,
                  chamfer=False,
                  thru=False,
                  typical=False,
                  equally_spaced=False,
                  continuous_feature=False,
                  between=False,
                  between_from=None,
                  between_to=None,
                  all_around=False,
                  all_over=False,
                  envelope=False,
                  free_state=False,
                  projected=False,
                  independency=False,
                  tangent_plane=False,
                  unequally_disposed=False,
                  unequally_disposed_offset=None,
                  translation=False,
                  derived=False,
                  unit_basis=False,
                  average=False,
                  mmc=False,
                  lmc=False,
                  diametral=False,
                  arrows_outside=False) -> 'NamedFace':
        """Declare a size or location dimension on this face.

        The D7 dimensions-only dataset, ``tolerance``'s twin for a
        number rather than a feature control frame::

            part.named_face('Cut1.wall').dimension(
                DimensionKind.DIAMETRAL, 9.931 * mm)

            part.named_face('Boss1.left').dimension(
                DimensionKind.LINEAR, 40.0 * mm, to='Boss1.right',
                plus_minus=0.1 * mm)

            part.named_face('Boss1.left').dimension(
                DimensionKind.LINEAR, 40.0 * mm, to='Boss1.right',
                basic=True)

            part.named_face('Boss1.left').dimension(
                DimensionKind.ORIGIN, 40.0 * mm, to='Boss1.right')

            part.named_face('Boss1.left').dimension(
                DimensionKind.LINEAR, 40.0 * mm, to='Boss1.right',
                reference=True)

            part.named_face('Boss1.left').dimension(
                DimensionKind.LINEAR, 40.0 * mm, to='Boss1.right',
                plus_minus=0.1 * mm, limit=True)

            part.named_face('Boss1.left').dimension(
                DimensionKind.LINEAR, 40.0 * mm, to='Boss1.right',
                not_to_scale=True)

            part.named_face('Boss1.left').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.right',
                maximum=True)

            part.named_face('Boss1.left').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.right',
                places=4)

            part.named_face('Boss1.left').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.right',
                plus_minus=0.1 * mm, statistical=True)

            part.named_face('Boss1.left').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.right',
                arc_length=True)

            part.named_face('Cut1.wall').dimension(
                DimensionKind.DIAMETRAL, 9.0 * mm, spherical=True)

            part.named_face('Cut1.wall').dimension(
                DimensionKind.RADIAL, 4.5 * mm, controlled_radius=True)

            part.named_face('Boss1.side_0').dimension(
                DimensionKind.LINEAR, 40.0 * mm, to='Boss1.side_2',
                square=True)

            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                depth=True)

            part.named_face('Cut1.wall').dimension(
                DimensionKind.DIAMETRAL, 14.0 * mm, counterbore=True)

            part.named_face('Cut1.wall').dimension(
                DimensionKind.DIAMETRAL, 16.0 * mm, countersink=True)

            part.named_face('Cut1.wall').dimension(
                DimensionKind.DIAMETRAL, 14.0 * mm, spotface=True)

            part.named_face('Cut1.wall').dimension(
                DimensionKind.DIAMETRAL, 16.0 * mm, taper=True)

            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                slope=True)

            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 2.0 * mm, to='Boss1.bottom',
                chamfer=True)

            part.named_face('Cut1.wall').dimension(
                DimensionKind.DIAMETRAL, 8.0 * mm, thru=True)

            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                typical=True)

            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                places=4, equally_spaced=True)

            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                continuous_feature=True)

            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                between=True)

            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                between=True, between_from='A', between_to='B')

            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                all_around=True)

            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                all_over=True)

            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                envelope=True)

            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                free_state=True)

            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                projected=True)

            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                independency=True)

            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                tangent_plane=True)

            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                unequally_disposed=True)

            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                unequally_disposed=True,
                unequally_disposed_offset=0.1 * mm)

            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                translation=True)

            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                derived=True)

            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                unit_basis=True)

            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                average=True)

            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                mmc=True)

            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                lmc=True)

            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                diametral=True)

        Part-scoped for Q2's reason: two sheets that disagree about
        a 40 mm width are two sheets one of which is wrong. The
        sheet draws a *view* of this table; it does not invent a
        second copy. ``export_step(..., pmi=True)`` writes the same
        records into XCAF beside GeomTolerance. Chain
        ``.present_at(...)`` to override the derived text point.
        ``plus_minus=`` is the bilateral band; ``plus=`` / ``minus=``
        are asymmetric. ``basic=True`` is the Y14.5 §1.3.23
        theoretically exact value (boxed on the 3D overlay; refused
        together with a plus-minus band). ``ORIGIN`` is the
        Y14.5 §1.8.12 circle in place of the origin
        arrowhead. ``reference=True`` is the Y14.5 §1.7.6
        informational value (parentheses on the 3D overlay;
        refused together with a plus-minus band or with
        ``basic=True``). ``limit=True`` is the Y14.5 §1.7.5
        high-low form (stacked on the 3D overlay; needs a
        plus-minus band; refused together with ``basic=True``
        or ``reference=True``).         ``not_to_scale=True`` is the
        Y14.5 §1.7.12 not-to-scale form (underlined on the
        3D overlay; allowed with a plus-minus band; refused
        together with ``basic=True``, ``reference=True``, or
        ``limit=True``).         ``maximum=True`` / ``minimum=True``
        is the Y14.5 §5.5 single-limit form (``MAX`` or
        ``MIN`` after the printed value; refused with a
        plus-minus band and with ``basic=True``,
        ``reference=True``, ``limit=True``, or
        ``not_to_scale=True``).         ``places=N`` is the
        Y14.5 §1.8.13 repetitive form (``NX`` before
        the printed value; two or more places; composes
        with the other furniture). ``statistical=True``
        is the Y14.5 §2.17 statistical-tolerancing
        form (``ST`` after the plus-minus band, in
        an elongated hexagon; needs a band; refused
        with ``basic=True``, ``reference=True``,
        ``maximum=True``, or ``minimum=True``).
        ``arc_length=True`` is the Y14.5 §1.8.11
        arc-length form (circular-segment mark
        above the printed value; composes with
        the other furniture; refused on
        ``ANGULAR``).
        ``spherical=True`` is the Y14.5 §1.8.1 /
        §1.8.2.5 spherical size form (``S⌀``
        on a diameter, ``SR`` on a radius;
        composes with the other furniture;
        refused on a location, an angle, or
        a hole callout).
        ``controlled_radius=True`` is the
        Y14.5 §1.8.2.1 controlled-radius
        form (``CR`` on a radius; composes
        with the other furniture; refused
        on a diameter, a location, an
        angle, or a hole callout, and
        refused together with
        ``spherical=True``).
        ``square=True`` is the Y14.5
        §6.3.16 square-size form
        (``□`` on a linear size;
        composes with the other
        furniture; refused on a
        circular size, an angle, a
        location stack, or a hole
        callout, and refused together
        with ``spherical=True`` or
        ``controlled_radius=True``).
        ``depth=True`` is the Y14.5
        §1.8.7 depth / deep form
        (``↧`` on a linear size;
        composes with the other
        furniture; refused on a
        circular size, an angle, a
        location stack, or a hole
        callout, and refused together
        with ``square=True``,
        ``spherical=True``, or
        ``controlled_radius=True``).
        ``counterbore=True`` is the
        Y14.5 §6.3.12 counterbore
        form (``⌴`` on a diameter;
        composes with the other
        furniture; refused on a
        linear size, a radius, an
        angle, a location stack, or
        a hole callout, and refused
        together with
        ``spherical=True``,
        ``square=True``,
        ``depth=True``, or
        ``controlled_radius=True``).
        ``countersink=True`` is the
        Y14.5 §6.3.13 countersink
        form (``⌵`` on a diameter;
        composes with the other
        furniture; refused on a
        linear size, a radius, an
        angle, a location stack, or
        a hole callout, and refused
        together with
        ``spherical=True``,
        ``square=True``,
        ``depth=True``,
        ``controlled_radius=True``,
        or ``counterbore=True``).
        ``spotface=True`` is the
        Y14.5 hole-callout
        spotface form (``SF`` on
        a diameter; composes with
        the other furniture;
        refused on a linear size,
        a radius, an angle, a
        location stack, or a hole
        callout, and refused
        together with
        ``spherical=True``,
        ``square=True``,
        ``depth=True``,
        ``controlled_radius=True``,
        ``counterbore=True``, or
        ``countersink=True``).
        ``taper=True`` is the
        Y14.5 §2.13 conical-taper
        form (``⌲`` on a diameter;
        composes with the other
        furniture; refused on a
        linear size, a radius, an
        angle, a location stack, or
        a hole callout, and refused
        together with
        ``spherical=True``,
        ``square=True``,
        ``depth=True``,
        ``controlled_radius=True``,
        ``counterbore=True``,
        ``countersink=True``, or
        ``spotface=True``).
        ``slope=True`` is the
        Y14.5 §2.14 slope form
        (``⌓`` on a linear size;
        composes with the other
        furniture; refused on a
        circular size, an angle, a
        location stack, or a hole
        callout, and refused
        together with
        ``spherical=True``,
        ``square=True``,
        ``depth=True``,
        ``controlled_radius=True``,
        ``counterbore=True``,
        ``countersink=True``,
        ``spotface=True``, or
        ``taper=True``).
        ``chamfer=True`` is the
        Y14.5 §4.5.16.1 45°
        chamfer note (``× 45°``
        on a linear size;
        composes with the other
        furniture; refused on a
        circular size, an angle, a
        location stack, or a hole
        callout, and refused
        together with
        ``spherical=True``,
        ``square=True``,
        ``depth=True``,
        ``controlled_radius=True``,
        ``counterbore=True``,
        ``countersink=True``,
        ``spotface=True``,
        ``taper=True``, or
        ``slope=True``).
        ``thru=True`` is the
        Y14.5 hole-callout
        THRU form (``THRU``
        on a diameter;
        composes with the other
        furniture; refused on a
        linear size, a radius,
        an angle, a location
        stack, or a hole
        callout, and refused
        together with
        ``spherical=True``,
        ``square=True``,
        ``depth=True``,
        ``controlled_radius=True``,
        ``counterbore=True``,
        ``countersink=True``,
        ``spotface=True``,
        ``taper=True``,
        ``slope=True``, or
        ``chamfer=True``).
        ``typical=True`` is the
        Y14.5 §1.8.13 typical
        form (``TYP`` on a
        size or angle;
        composes with the other
        furniture, including
        ``places=N`` and
        ``thru=True``; refused
        on a location stack or
        a hole callout).
        ``equally_spaced=True``
        is the Y14.5 §1.8.13
        equally-spaced form
        (``EQ SP`` on a size
        or angle; composes
        with the other
        furniture, including
        ``places=N`` and
        ``typical=True``;
        refused on a location
        stack or a hole
        callout).
        ``continuous_feature=True``
        is the Y14.5 §2.7.5
        continuous-feature
        form (``CF`` on a
        size or angle, inside
        the hexagonal
        enclosure; composes
        with the other
        furniture, including
        ``places=N``,
        ``equally_spaced=True``,
        and ``typical=True``;
        refused on a location
        stack or a hole
        callout).
        ``between=True`` is
        the Y14.5 §3.3.19
        between form (``↔``
        on a size or angle;
        composes with the
        other furniture,
        including
        ``places=N``,
        ``continuous_feature=True``,
        and ``typical=True``;
        refused on a location
        stack or a hole
        callout). Named
        extremities
        (``between_from`` /
        ``between_to``) letter
        ``↔ A/B`` after the
        symbol; both letters
        or neither. The pair
        implies
        ``between=True``.
        ``between=True``
        without the pair stays
        the bare ``↔`` note.
        ``all_around=True`` is
        the Y14.5 §3.3.17
        all-around form (``↻``
        on a size or angle;
        composes with the
        other furniture,
        including
        ``places=N``,
        ``between=True``,
        and ``typical=True``;
        refused on a location
        stack or a hole
        callout). The circle
        on the leader elbow
        is the 3D overlay
        furniture for this
        flag.
        ``all_over=True`` is
        the Y14.5 §3.3.18
        all-over form (``◎``
        on a size or angle;
        composes with the
        other furniture,
        including
        ``places=N``,
        ``all_around=True``,
        and ``typical=True``;
        refused on a location
        stack or a hole
        callout). The double
        circle on the leader
        elbow is the 3D
        overlay furniture
        for this flag.
        ``envelope=True`` is
        the Y14.5 §2.7.1
        envelope form (``Ⓔ``
        on a feature of size;
        composes with the
        other furniture,
        including
        ``places=N``,
        ``all_over=True``,
        and ``typical=True``;
        refused on an angle,
        a location stack, or
        a hole callout).
        ``free_state=True`` is
        the Y14.5 free-state
        form (``Ⓕ`` on a
        size or angle;
        composes with the
        other furniture,
        including
        ``places=N``,
        ``envelope=True``,
        ``all_over=True``,
        and ``typical=True``;
        refused on a location
        stack or a hole
        callout).
        ``projected=True`` is
        the Y14.5 projected
        tolerance zone form
        (``Ⓟ`` on a size or
        angle; composes with
        the other furniture,
        including
        ``places=N``,
        ``envelope=True``,
        ``free_state=True``,
        ``all_over=True``,
        and ``typical=True``;
        refused on a location
        stack or a hole
        callout).
        ``independency=True`` is
        the Y14.5 independency
        form (``Ⓘ`` on a
        feature of size;
        composes with the
        other furniture,
        including
        ``places=N``,
        ``envelope=True``,
        ``free_state=True``,
        ``projected=True``,
        ``all_over=True``,
        and ``typical=True``;
        refused on an angle,
        a location stack, or
        a hole callout).
        ``tangent_plane=True`` is
        the Y14.5 tangent-plane
        form (``Ⓣ`` on a
        size or angle;
        composes with the
        other furniture,
        including
        ``places=N``,
        ``envelope=True``,
        ``free_state=True``,
        ``projected=True``,
        ``independency=True``,
        ``all_over=True``,
        and ``typical=True``;
        refused on a location
        stack or a hole
        callout).
        ``unequally_disposed=True``
        is the Y14.5 unequally
        disposed form (``Ⓤ``
        on a size or angle;
        composes with the
        other furniture,
        including
        ``places=N``,
        ``envelope=True``,
        ``free_state=True``,
        ``projected=True``,
        ``independency=True``,
        ``tangent_plane=True``,
        ``all_over=True``,
        and ``typical=True``;
        refused on a location
        stack or a hole
        callout).
        ``unequally_disposed_offset=``
        is the Y14.5 amount
        after ``Ⓤ``
        (``5.000 Ⓤ 0.100``).
        ``translation=True``
        is the Y14.5 translation
        form (``▶`` on a
        size or angle;
        composes with the
        other furniture,
        including
        ``places=N``,
        ``envelope=True``,
        ``free_state=True``,
        ``projected=True``,
        ``independency=True``,
        ``tangent_plane=True``,
        ``unequally_disposed=True``,
        ``all_over=True``,
        and ``typical=True``;
        refused on a location
        stack or a hole
        callout).
        ``derived=True``
        is the Y14.5 derived
        feature form (``Ⓓ``
        on a size or angle;
        composes with the
        other furniture,
        including
        ``places=N``,
        ``envelope=True``,
        ``free_state=True``,
        ``projected=True``,
        ``independency=True``,
        ``tangent_plane=True``,
        ``unequally_disposed=True``,
        ``translation=True``,
        ``all_over=True``,
        and ``typical=True``;
        refused on a location
        stack or a hole
        callout).
        ``unit_basis=True``
        is the Y14.5 unit
        basis form (``UB``
        on a size or angle;
        composes with the
        other furniture,
        including
        ``places=N``,
        ``envelope=True``,
        ``free_state=True``,
        ``projected=True``,
        ``independency=True``,
        ``tangent_plane=True``,
        ``unequally_disposed=True``,
        ``translation=True``,
        ``derived=True``,
        ``all_over=True``,
        and ``typical=True``;
        refused on a location
        stack or a hole
        callout).
        ``average=True``
        is the Y14.5 average
        form (``AVG``
        on a size or angle;
        composes with the
        other furniture,
        including
        ``places=N``,
        ``envelope=True``,
        ``free_state=True``,
        ``projected=True``,
        ``independency=True``,
        ``tangent_plane=True``,
        ``unequally_disposed=True``,
        ``translation=True``,
        ``derived=True``,
        ``unit_basis=True``,
        ``all_over=True``,
        and ``typical=True``;
        refused on a location
        stack or a hole
        callout).
        ``mmc=True``
        is the Y14.5 MMC
        form (``Ⓜ``
        on a size or angle;
        composes with the
        other furniture,
        including
        ``places=N``,
        ``envelope=True``,
        ``free_state=True``,
        ``projected=True``,
        ``independency=True``,
        ``tangent_plane=True``,
        ``unequally_disposed=True``,
        ``translation=True``,
        ``derived=True``,
        ``unit_basis=True``,
        ``average=True``,
        ``all_over=True``,
        and ``typical=True``;
        refused with
        ``lmc=True`` and
        on a location stack
        or a hole callout).
        ``lmc=True``
        is the Y14.5 LMC
        form (``Ⓛ``
        on a size or angle;
        the mutually exclusive
        sibling of ``mmc=``).
        ``diametral=True``
        is the Y14.5 diametral
        zone form (``⌀``
        before a size or angle;
        composes with the
        other furniture,
        including
        ``places=N``,
        ``envelope=True``,
        ``free_state=True``,
        ``projected=True``,
        ``independency=True``,
        ``tangent_plane=True``,
        ``unequally_disposed=True``,
        ``translation=True``,
        ``derived=True``,
        ``unit_basis=True``,
        ``average=True``,
        ``mmc=True``,
        ``lmc=True``,
        ``all_over=True``,
        and ``typical=True``;
        ``DIAMETER`` /
        ``DIAMETRAL`` already
        letter this prefix;
        refused on a location
        stack or a hole
        callout).
        ``arrows_outside=True``
        is the Y14.5 §1.7.2 /
        §1.7.6 arrows-outside
        form (tips on the
        extension, bodies past
        them; the authored
        leftover of automatic
        narrow-span; composes
        with the other
        furniture, including
        ``places=N``,
        ``envelope=True``,
        ``free_state=True``,
        ``projected=True``,
        ``independency=True``,
        ``tangent_plane=True``,
        ``unequally_disposed=True``,
        ``translation=True``,
        ``derived=True``,
        ``unit_basis=True``,
        ``average=True``,
        ``mmc=True``,
        ``lmc=True``,
        ``diametral=True``,
        ``all_over=True``,
        and ``typical=True``;
        refused on a location
        stack or a hole
        callout).
        Not full D7.
        """
        from kenforma.geometry.dimension import declare_dimension
        return declare_dimension(
            self, kind, nominal, to=to, plus_minus=plus_minus,
            plus=plus, minus=minus, basic=basic,
            reference=reference, limit=limit,
            not_to_scale=not_to_scale,
            maximum=maximum, minimum=minimum,
            places=places,
            statistical=statistical,
            arc_length=arc_length,
            spherical=spherical,
            controlled_radius=controlled_radius,
            square=square,
            depth=depth,
            counterbore=counterbore,
            countersink=countersink,
            spotface=spotface,
            taper=taper,
            slope=slope,
            chamfer=chamfer,
            thru=thru,
            typical=typical,
            equally_spaced=equally_spaced,
            continuous_feature=continuous_feature,
            between=between,
            between_from=between_from,
            between_to=between_to,
            all_around=all_around,
            all_over=all_over,
            envelope=envelope,
            free_state=free_state,
            projected=projected,
            independency=independency,
            tangent_plane=tangent_plane,
            unequally_disposed=unequally_disposed,
            unequally_disposed_offset=unequally_disposed_offset,
            translation=translation,
            derived=derived,
            unit_basis=unit_basis,
            average=average,
            mmc=mmc,
            lmc=lmc,
            diametral=diametral,
            arrows_outside=arrows_outside,
        )

    @property
    def dimensions(self) -> tuple:
        """Every ``DeclaredDimension`` that names this face."""
        from kenforma.geometry.dimension import dimensions_of
        return dimensions_of(self)

    def present_at(self, text_point, *, origin=None, normal=None,
                   point2=None, direction=None) -> 'NamedFace':
        """Override the derived presentation of the latest PMI on this face.

        First author-placed presentation slice. The plane still
        comes from ``named_face_frame`` unless ``origin`` /
        ``normal`` are given; ``text_point`` is the layout the
        derived slice answered with a 10 mm offset::

            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom'
            ).present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))

        Returns the face, for chaining. Filled 3D arrows follow
        the same placement. Not full D7.
        """
        from kenforma.geometry.presentation import present_at
        return present_at(
            self, text_point, origin=origin, normal=normal,
            point2=point2, direction=direction,
        )

    def _resolve_edges(self) -> list:
        """Build the NamedEdge list by walking through the registry to
        the part and asking OCC.

        Function-local imports avoid a circular dependency (geometry/
        → drawing/binding/ → geometry/).
        """
        if self._registry is None or self._registry._part is None:
            return []

        try:
            from OCC.Core.TopExp import TopExp_Explorer
            from OCC.Core.TopAbs import TopAbs_EDGE
            from OCC.Core.TopoDS import topods
        except ImportError:
            # OCC not available (sandbox) — geometric resolution
            # impossible. Return empty rather than crash so callers
            # can handle gracefully.
            return []

        from kenforma.geometry.edge import NamedEdge

        # Every piece of the surface, not just the representative. A
        # keyway splits a bore in two at the cylinder's seam and both
        # pieces are the bore, so taking only the representative
        # returned half this face's edges — the B-rep seat flagged
        # exactly that when #54 shipped assign_matches_multi.
        matched_occ_faces = self._matched_occ_faces()
        if not matched_occ_faces:
            return []

        geom_key = edge_geom_key

        def edges_of(occ_face):
            found = []
            edge_exp = TopExp_Explorer(occ_face, TopAbs_EDGE)
            while edge_exp.More():
                found.append(topods.Edge(edge_exp.Current()))
                edge_exp.Next()
            return found

        # Enumerate over the whole group, dropping only what a piece
        # shares with a piece already counted.
        #
        # Deliberately *not* deduplicated within a single face. A
        # cylinder's wire traverses its seam edge twice, forward and
        # reversed, and both traversals are part of that face's
        # boundary: collapsing them would quietly take every unsplit
        # cylinder in the shipped set from four edges to three. Only
        # the boundary two *different* pieces hold in common is one
        # edge counted twice, and only that is merged.
        raw_edges = []
        seen_in_earlier_pieces = set()
        for occ_face in matched_occ_faces:
            found = edges_of(occ_face)
            if seen_in_earlier_pieces:
                try:
                    found = [e for e in found
                             if geom_key(e) not in seen_in_earlier_pieces]
                except Exception:
                    # A degenerate edge with no readable curve: keep
                    # them all rather than dropping geometry we could
                    # not key.
                    pass
            raw_edges.extend(found)
            if len(matched_occ_faces) > 1:
                try:
                    seen_in_earlier_pieces.update(geom_key(e) for e in found)
                except Exception:
                    pass

        # The rule is `edge_sort_key`, at module level so that a test
        # can put an edge through the same function this does rather
        # than through its own copy of the arithmetic.
        try:
            raw_edges.sort(key=edge_sort_key)
        except Exception:
            # If sort fails for some reason (e.g. degenerate edge with
            # no curve), fall back to traversal order.
            pass

        return [
            NamedEdge(
                identifier=f'{self.identifier}.edge_{i}',
                parent_face=self,
                index=i,
                _occ_edge=raw_edges[i],
            )
            for i in range(len(raw_edges))
        ]

    # ── User-facing alias affordance ──────────────────────────────────────────

    def rename(self, alias: str) -> None:
        """Set an alias for this face. Shortcut for
        ``registry.set_alias(self.identifier, alias)``.

        Raises ``InvalidAliasError`` if ``alias`` isn't a legal alias,
        ``ReservedAliasError`` if it collides with the propagator's
        identifier pattern, or ``AliasInUseError`` if another face
        already has this alias.
        """
        if self._registry is None:
            # Face not yet registered. Calling rename on a face that
            # isn't in a registry is almost certainly a bug.
            raise RuntimeError(
                f"NamedFace {self.identifier!r} is not attached to a "
                f"FaceRegistry; call registry.add(face) first."
            )
        self._registry.set_alias(self.identifier, alias)

    def set_color(self, color) -> None:
        """Attach an RGB colour this face carries into STEP CAF.

        ``color`` is a ``kenforma.color.Color``, a 6-digit hex string,
        or an ``(r, g, b)`` triple in ``[0, 1]``. ``None`` clears it.
        Unnamed faces have no colour; an unset colour leaves the face
        unstyled in the CAF document.

        When this face is in a registry the colour is stored there
        too, so ``propagate_all`` rebuilds keep it — the same shape
        as aliases. A standalone face (tests) stores it on itself.
        """
        if self._registry is None:
            self.color = None if color is None else coerce_face_rgb(color)
            return
        self._registry.set_color(self.identifier, color)

    # ── Debug-friendly repr ───────────────────────────────────────────────────

    def __repr__(self) -> str:
        alias_part = f" alias={self.alias!r}" if self.alias else ""
        return (f"<NamedFace {self.identifier} {self.status.value}"
                f"{alias_part}>")
