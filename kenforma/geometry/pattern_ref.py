"""
kenforma.geometry.pattern_ref
=============================
``part.pattern('P').instance(2).face('wall')`` — D1 Commit 5.

The identifiers this addresses have existed since D1 shipped: the
propagators emit ``ToothPattern.instance_2.GapCut.wall`` and
``part.named_face`` resolves it. What was never built is the typed
accessor, and its value is exactly that a caller stops assembling that
string by hand — ``docs/phase-d1-named-faces-design.md`` §B4 puts it as
*"the user-facing API papers over the asymmetry"*.

**The asymmetry it papers over.** Instance 0 keeps the patterned
feature's original identifiers (``GapCut.wall``); instances 1..N-1 are
namespaced (``ToothPattern.instance_1.GapCut.wall``). A caller looping
over instances has to special-case zero, and the two spellings look
nothing alike, so the special case is easy to get wrong in a direction
that still resolves — reading instance 0's face N times.

**The extent is never this layer's own opinion.** A linear pattern's is
``linear_pattern_extent``'s and a circular pattern's skip set is
``circular_pattern_skips``'s — the same functions the propagator uses,
so the accessor and the registry cannot drift apart about which
instances exist. That is not tidiness: both of those functions exist
because an extent worked out independently in two places is an extent
the two places eventually disagree about, which is exactly how a 3x2
plate came to show six holes and name three (#302).

This class briefly carried a **refusal** for a circular pattern's
skipped instance, because the propagator named instances
``_apply_pattern_circular`` never cut — six named, four cut on a ring
with ``skip=[1, 3]``. The propagator honours ``skip`` now, so the name
is simply absent and the refusal is gone with it. What remains is a
message: asking a skipped instance for a face says the instance was
skipped, rather than reporting a missing role on an instance that reads
as though it should have one.

Everything that resolves a face goes through ``Part.named_face``, so
aliases, ``FaceNotActiveError`` and the split/removed diagnostics behave
identically whether a caller arrives by string or by accessor. This
class adds addressing, not a second lookup path.

The B-rep half is the same idea. ``.face(role)`` is the name;
``.occ_face(role)`` / ``.occ_faces(role)`` are that name after the
drawings binder has claimed a ``TopoDS_Face`` (or several, when a
boolean left one surface as a group). ``.frame(role)`` is the
prediction the binder already makes, in SI metres — no OCC required.
None of those walks invent a second match: they call
``NamedFace.occ_faces`` and ``named_face_frame`` on the identifier
``.face`` already resolved.

The edge half is the same addressing, one suffix down.
``.edge('wall.edge_0')`` papers over the instance-0 spelling the way
``.face('wall')`` does, and hands back a ``NamedEdge``.
``.occ_edge('wall.edge_0')`` is that name after ``NamedFace.edges``
has numbered the bound ``TopoDS_Edge``. ``.edge(role).frame()`` is
the line or circle in SI metres, read off that same edge — not a
second predictor. ``.frame(role)`` stays the *face* frame; an edge
does not steal it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from kenforma.geometry._propagation import (
    circular_pattern_skips,
    linear_pattern_cell,
    linear_pattern_extent,
)

if TYPE_CHECKING:                                    # pragma: no cover
    from kenforma.geometry.edge import NamedEdge
    from kenforma.geometry.face import NamedFace

# The two feature kinds that namespace their instances. A third pattern
# kind would have to say how many instances it has before it could be
# addressed, which is what ``PatternRef._extent`` would need to grow.
PATTERN_KINDS = (
    'pattern_linear', 'pattern_circular',
    'pattern_curve', 'pattern_sketch', 'pattern_fill',
)


class NotAPatternError(ValueError):
    """``part.pattern()`` was given a feature that is not a pattern.

    A ``ValueError`` rather than a ``KeyError`` because the name was
    found — it just does not name the kind of thing that has instances.
    """


class InstanceRef:
    """One instance of a pattern. Obtained from :meth:`PatternRef.instance`."""

    __slots__ = ('_pattern', '_index')

    def __init__(self, pattern: 'PatternRef', index: int) -> None:
        self._pattern = pattern
        self._index = index

    # ── Identity ──────────────────────────────────────────────────────────────

    @property
    def pattern(self) -> 'PatternRef':
        return self._pattern

    @property
    def index(self) -> int:
        """The flat instance index, always non-negative.

        A negative index handed to :meth:`PatternRef.instance` is
        resolved before it gets here, so ``pattern.instance(-1).index``
        is ``count - 1`` rather than ``-1``.
        """
        return self._index

    @property
    def cell(self) -> tuple[int, int]:
        """``(i, j)`` — the grid cell this instance occupies.

        For a circular pattern, and for a 1-D linear one, this is
        ``(index, 0)``. For a 2-D linear pattern it decomposes the flat
        index the way the evaluator tiles the grid, via
        ``linear_pattern_cell``. The flat index is the naming scheme, so
        this is the only honest way to ask "which column and row is
        this?" without re-deriving a convention that already exists in
        three call sites.
        """
        count_1, _count_2 = self._pattern.grid
        return linear_pattern_cell(self._index, count_1)

    @property
    def prefix(self) -> str:
        """The identifier prefix for this instance's faces.

        ``''`` for instance 0, which keeps the patterned feature's own
        identifiers, and ``'<pattern>.instance_<i>.'`` for the rest.
        **This is the asymmetry**; everything else here exists so that a
        caller never has to know about it.
        """
        if self._index == 0:
            return ''
        return f'{self._pattern.name}.instance_{self._index}.'

    # ── Faces ─────────────────────────────────────────────────────────────────

    def identifier(self, role: str) -> str:
        """The full identifier for ``role`` on this instance, as a string.

        Resolves the same way :meth:`face` does, and raises the same
        errors — this is :meth:`face` without the registry lookup at the
        end, for callers that want to hand a string to something else
        (a ``.kendraw``, a mate, an error message).
        """
        return self._resolve(role)

    def face(self, role: str) -> 'NamedFace':
        """The ``NamedFace`` for ``role`` on this instance.

        ``role`` is the **original, pre-pattern** role name — ``'wall'``,
        ``'top'`` — and the pattern namespacing is handled here. A
        fully-qualified role (``'GapCut.wall'``) is also accepted, and is
        the way to disambiguate when a pattern covers more than one
        feature.

        Goes through ``Part.named_face``, so an alias resolves, and a
        face that exists but is not ACTIVE raises ``FaceNotActiveError``
        with the same diagnostic a string lookup would have produced.
        """
        return self._pattern._part.named_face(self._resolve(role))

    def faces(self) -> list:
        """Every ACTIVE named face on this instance, sorted by identifier."""
        from kenforma.geometry.face import FaceStatus

        registry = self._pattern._part._face_registry
        prefix = self.prefix
        found = []
        for face in registry.all_faces():
            if face.status != FaceStatus.ACTIVE:
                continue
            if self._owns(face.identifier, prefix):
                found.append(face)
        return sorted(found, key=lambda f: f.identifier)

    def frame(self, role: str):
        """The predicted :class:`~kenforma.geometry.face_frame.FaceFrame`
        for ``role`` on this instance, in SI metres.

        Same conversion ``named_face_frame`` already owns — millimetres
        from the binder, metres for mates — so a pattern instance's
        hole does not get a second, drifting derivation. ``None`` when
        the face exists but is not a plane or a cylinder the binder
        can predict.
        """
        from kenforma.geometry.face_frame import named_face_frame

        named = self.face(role)
        return named_face_frame(self._pattern._part, named.identifier)

    def occ_face(self, role: str):
        """The representative OCC ``TopoDS_Face`` for ``role`` on this
        instance, or ``None``.

        Goes through :meth:`face` and then ``NamedFace.occ_face``, so a
        skipped instance still raises the skip-list ``KeyError``, a
        consumed face still raises ``FaceNotActiveError``, and the
        match is the same assignment drawings already use. ``None``
        when OCC is absent, evaluation fails, or the binder cannot
        claim a face — including a through-cut floor the registry
        still names.
        """
        return self.face(role).occ_face()

    def occ_faces(self, role: str) -> tuple:
        """Every OCC face ``role`` owns on this instance,
        representative first.

        Empty tuple for the same reasons :meth:`occ_face` returns
        ``None``. A boolean-split wall is several faces under one
        name; the representative alone would silently drop a piece.
        """
        return self.face(role).occ_faces()

    def edge(self, role: str) -> 'NamedEdge':
        """The ``NamedEdge`` for ``role`` on this instance.

        ``role`` is a face role plus ``.edge_<N>`` — ``'wall.edge_0'``,
        ``'GapCut.wall.edge_0'``. The face half resolves the same way
        :meth:`face` does (instance-0 asymmetry, aliases, skip-list
        message). The suffix is the index ``NamedFace.edges`` already
        numbered.

        When the face's edges can be enumerated this is
        ``face.edges[N]``, the same object ``Part.named_edge`` returns
        for the assembled identifier. When they cannot (no
        OpenCASCADE, binder miss) this still returns a ``NamedEdge``
        handle so the caller has the identifier without assembling
        it. :meth:`NamedEdge.occ_edge` / :meth:`NamedEdge.frame` then
        return ``None`` rather than pretending there is geometry.

        A role with no ``.edge_<N>`` is a ``ValueError`` — that is a
        face role, and guessing which of a cylinder's four edges was
        meant is the failure this accessor exists to not have.
        """
        face_role, index = _split_edge_role(role)
        named = self.face(face_role)
        edges = named.edges
        if edges:
            if index >= len(edges):
                raise IndexError(
                    f"{named.identifier!r}.edge_{index} is out of range: "
                    f"{named.identifier!r} has {len(edges)} edges "
                    f"(edge_0 to edge_{len(edges) - 1})."
                )
            return edges[index]
        from kenforma.geometry.edge import NamedEdge
        return NamedEdge(
            identifier=f'{named.identifier}.edge_{index}',
            parent_face=named,
            index=index,
        )

    def occ_edge(self, role: str):
        """The OCC ``TopoDS_Edge`` for ``role`` on this instance, or
        ``None``.

        Goes through :meth:`edge` and then ``NamedEdge.occ_edge``, so
        a skipped instance still raises the skip-list ``KeyError``, a
        consumed face still raises ``FaceNotActiveError``, and the
        edge is the same one ``NamedFace.edges`` numbered. ``None``
        when OCC is absent, evaluation fails, or the face has no
        bound edges.
        """
        return self.edge(role).occ_edge()

    def roles(self) -> list[str]:
        """The role names :meth:`face` accepts on this instance.

        Fully qualified (``'GapCut.wall'``), because that spelling is
        always unambiguous. The short form is what a caller normally
        passes; this is what an error message can afford to list.
        """
        prefix = self.prefix
        return [f.identifier[len(prefix):] for f in self.faces()]

    # ── Resolution ────────────────────────────────────────────────────────────

    def _owns(self, identifier: str, prefix: str) -> bool:
        """True if ``identifier`` is one of this instance's faces.

        Instance 0 is the awkward one: its prefix is empty, so "starts
        with the prefix" matches every face on the part. It owns exactly
        the faces of the features being patterned, which is the same
        test ``_pattern_propagate`` uses to decide what to clone.
        """
        if prefix:
            return identifier.startswith(prefix)
        return any(identifier == feat or identifier.startswith(feat + '.')
                   for feat in self._pattern.features)

    def _resolve(self, role: str) -> str:
        """``role`` → full identifier, refusing rather than guessing.

        Tried in order: the role as given under this instance's prefix
        (already qualified, or a feature whose whole face is the role);
        the role as a bare name, which is how an **alias** arrives since
        an alias is a whole-part name and carries no prefix; then
        ``<feature>.<role>`` for each patterned feature. More than one
        match across different features is ambiguous and raises rather
        than picking the first — picking would silently address a
        different hole.

        **Every candidate is checked for ownership**, and that is not
        belt-and-braces on instance 0. Instance 0's prefix is empty, so
        the "role as given" probe is a bare lookup of ``role`` against a
        registry whose ``find`` tries aliases first — a face aliased
        ``'wall'`` anywhere on the part would answer, and the caller
        would get a face from a feature this pattern never touched, with
        no error. Resolving through the face rather than the string also
        canonicalises an alias to its identifier, the same rule
        ``named_edge`` states for the face half of an edge identifier.
        """
        registry = self._pattern._part._face_registry
        prefix = self.prefix

        for probe in (f'{prefix}{role}', role):
            found = registry.find(probe)
            if found is not None and self._owns(found.identifier, prefix):
                return found.identifier

        matches = []
        for feat in self._pattern.features:
            candidate = registry.find(f'{prefix}{feat}.{role}')
            if (candidate is not None
                    and self._owns(candidate.identifier, prefix)
                    and candidate.identifier not in matches):
                matches.append(candidate.identifier)

        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise KeyError(
                f"Role {role!r} is ambiguous on {self!r}: it matches "
                f"{', '.join(repr(m) for m in matches)}. Qualify it with "
                f"the feature name, e.g. "
                f"{matches[0][len(prefix):]!r}."
            )

        if self._index in self._pattern.skipped:
            raise KeyError(
                f"{self!r} is in the pattern's skip list, so the "
                f"evaluator built no geometry for it and the propagator "
                f"named no faces. Nothing is wrong with {role!r}; there "
                f"is no instance {self._index} to ask. "
                f"pattern.instances() omits it."
            )

        known = self.roles()
        listed = ', '.join(repr(r) for r in known) if known else 'none'
        raise KeyError(
            f"No face {role!r} on {self!r}. Roles on this instance: "
            f"{listed}."
        )

    # ── Display ───────────────────────────────────────────────────────────────

    def __repr__(self) -> str:
        return (f"<InstanceRef {self._pattern.name}"
                f".instance_{self._index}>")

    def __eq__(self, other) -> bool:
        if not isinstance(other, InstanceRef):
            return NotImplemented
        return (self._pattern.name == other._pattern.name
                and self._index == other._index
                and self._pattern._part is other._pattern._part)

    def __hash__(self) -> int:
        return hash((id(self._pattern._part), self._pattern.name, self._index))


def _split_edge_role(role: str) -> tuple[str, int]:
    """``'wall.edge_0'`` → ``('wall', 0)``. Refuses rather than guessing."""
    face_role, separator, index_text = role.rpartition('.edge_')
    if not separator or not face_role:
        raise ValueError(
            f"Not an edge role: {role!r}. Expected "
            f"'<face-role>.edge_<N>', e.g. 'wall.edge_0'."
        )
    if not index_text.isdigit():
        raise ValueError(
            f"Not an edge role: {role!r}. The part after "
            f"'.edge_' must be a non-negative integer, got "
            f"{index_text!r}."
        )
    return face_role, int(index_text)


class PatternRef:
    """A pattern feature, addressed by instance. From ``Part.pattern``."""

    __slots__ = ('_part', '_node')

    def __init__(self, part, node) -> None:
        self._part = part
        self._node = node

    # ── Identity ──────────────────────────────────────────────────────────────

    @property
    def name(self) -> str:
        return self._node.name

    @property
    def kind(self) -> str:
        """``'pattern_linear'`` or ``'pattern_circular'``."""
        return self._node.kind

    @property
    def node(self):
        """The underlying ``FeatureNode``."""
        return self._node

    @property
    def features(self) -> list[str]:
        """The names of the features this pattern repeats.

        ``_pattern_propagate`` accepts both ``'feature'`` (what every
        pattern in the tree uses today) and a plural ``'features'``; this
        reads the same two keys the same way, so the accessor and the
        propagator cannot drift on what is being patterned.
        """
        feat = self._node.params.get('feature')
        if feat is not None:
            return [feat]
        return list(self._node.params.get('features') or [])

    # ── Extent ────────────────────────────────────────────────────────────────

    @property
    def grid(self) -> tuple[int, int]:
        """``(count_1, count_2)`` — the instance grid's shape.

        A circular pattern is ``(count, 1)``. A linear one defers to
        ``linear_pattern_extent``, the single definition #302 established
        after finding three call sites disagreeing: a second axis counts
        only when direction, spacing and a count above one are all
        present, because that is what the evaluator builds.
        """
        if self.kind == 'pattern_linear':
            return linear_pattern_extent(self._node.params)
        if self.kind in ('pattern_curve', 'pattern_sketch', 'pattern_fill'):
            from kenforma.geometry.pattern_driven import driven_pattern_stations
            try:
                n = len(driven_pattern_stations(self._part, self._node))
            except (TypeError, ValueError):
                n = 0
            if n >= 2:
                return (n, 1)
        return (max(int(self._node.params.get('count') or 1), 1), 1)

    @property
    def count(self) -> int:
        """Total instances, including instance 0 and any skipped ones.

        ``count`` is the addressable range — ``range(pattern.count)`` is
        the loop to write — not the number that carry geometry. A
        circular pattern's ``skip`` list removes geometry without
        renumbering what follows, so the skipped index still has to be a
        valid thing to ask about and be refused.
        """
        count_1, count_2 = self.grid
        return count_1 * count_2

    @property
    def skipped(self) -> frozenset:
        """Instance indices a circular pattern's ``skip`` list omits.

        Empty for a linear pattern, which has no such parameter. Index 0
        is never in here: the evaluator's loop starts at 1, so the seed
        is built whatever ``skip`` says, and ``skip=[0]`` is a request
        the geometry does not honour.
        """
        if self.kind != 'pattern_circular':
            return frozenset()
        return circular_pattern_skips(self._node.params)

    # ── Instances ─────────────────────────────────────────────────────────────

    def instance(self, index: int) -> InstanceRef:
        """The instance at flat ``index``.

        Negative indices count from the end, as they do for a list —
        ``pattern.instance(-1)`` is the last instance. The resulting
        ``InstanceRef.index`` is always the resolved non-negative one.

        Raises ``IndexError`` when the index is outside the pattern.

        A **skipped** circular instance is no longer refused here. It was
        while the propagator named instances the evaluator never cut: the
        registry had the name, and handing back a face for geometry that
        was never built is the failure this accessor exists to not have.
        The propagator honours ``skip`` now, so the name is simply not
        there, and this is an ordinary lookup that fails at
        :meth:`InstanceRef.face` — where the message says the instance
        was skipped rather than leaving a bare missing-role error.
        """
        total = self.count
        resolved = index + total if index < 0 else index
        if resolved < 0 or resolved >= total:
            raise IndexError(
                f"{self!r} has {total} instance"
                f"{'' if total == 1 else 's'} "
                f"({self._shape_text()}), so index {index} is out of "
                f"range. Valid indices are 0..{total - 1}"
                f"{f' or -1..-{total}' if total else ''}."
            )
        return InstanceRef(self, resolved)

    def instances(self) -> list[InstanceRef]:
        """Every buildable instance, in flat index order.

        Skipped circular instances are left out — this is the loop to
        write when the point is to touch geometry, where
        ``range(count)`` is the one for addressing.
        """
        return [InstanceRef(self, i) for i in range(self.count)
                if i not in self.skipped]

    def _shape_text(self) -> str:
        count_1, count_2 = self.grid
        if count_2 > 1:
            return f'{count_1}x{count_2} grid'
        return 'flat'

    # ── Sequence protocol ─────────────────────────────────────────────────────

    def __len__(self) -> int:
        return self.count

    def __getitem__(self, index: int) -> InstanceRef:
        return self.instance(index)

    def __iter__(self):
        """Iterates the **buildable** instances, matching :meth:`instances`.

        Deliberately not ``range(count)``: a ``for inst in pattern``
        that handed out an instance with no geometry would be the same
        trap by a shorter spelling.
        """
        return iter(self.instances())

    def __repr__(self) -> str:
        return f"<PatternRef {self.name!r} ({self.kind}, {self.count})>"
