"""
spikes/drawings/named_face_propagation.py
==========================================
Drawings Spike 3 — named-face propagation through boolean operations.

The question
------------
Phase D1 of the drawings module proposes adding named faces to kenforma
Parts. Each feature declares the faces it creates; subsequent features
(cuts, patterns, booleans) propagate the names through. This spike
validates that the propagation rules are computable in a sensible way
BEFORE committing to ~2 weeks of production implementation.

Three failure modes this spike probes:

1. Combinatorial explosion. After 10 features, do face identifiers
   become unmanageable noise like
   ``top_left.after_cut_0.unioned_with_cyl_3.split_4_pattern_2``?

2. Identity ambiguity. When a cut_extrude removes half of ``top_face``,
   the remaining half — is it still ``top_face``? Both intuitions are
   defensible; the spike picks one and demonstrates it's livable.

3. Stable addressability. Can a user practically write
   ``bracket.named_face('mounting_face')`` and reach the face they
   intended, even after several feature edits to the part?

What this spike is NOT
----------------------
- This is pure simulation. No OCC, no B-rep, no STEP. The propagation
  logic is exercised against a model of what would happen, not against
  the real geometry.
- No production code touches kenforma/. This file is in spikes/.
- The aliasing layer (the user-facing ``rename('mounting_face')`` API)
  is sketched but not exercised — it's a 1-line concern, not a spike
  concern.

Design decisions baked in
-------------------------
- Three-level naming: feature-relative names (``extrude_0.top``) are
  the underlying identifier; user aliases (``mounting_face``) are a
  thin layer over them.
- A face's status tracks what happened to it: active, split, removed,
  interior, merged. The identifier persists in the registry even after
  the face is gone, so a stale reference gets a clean error.
- Split indices use a dot-separated suffix: ``extrude_0.top.split_0``,
  ``extrude_0.top.split_1``. Up to one level of splitting; deeper
  splits flatten the index (no ``split_0.split_2`` nesting).
- Pattern instances get their own namespace: ``pattern_5.instance_2.{original}``.
- The depth-limit cutoff for name length is empirical, not hard-coded —
  the spike's evaluation section measures actual depth on a
  representative workload and compares to a usability threshold.

Run
---
    python spikes/drawings/named_face_propagation.py

Produces a console walkthrough plus a written summary at the end.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum        import Enum
from typing      import Optional


# ── Face status ──────────────────────────────────────────────────────────────

class FaceStatus(Enum):
    """What's happened to a named face since it was created.

    Faces stay in the registry even after they vanish from the B-rep,
    so a user reference can get a precise diagnostic ('this face was
    removed by feature cut_extrude_3') rather than a confusing 'face
    not found.'
    """
    ACTIVE   = 'active'    # Present on the current B-rep boundary
    SPLIT    = 'split'     # Was cut into multiple pieces; pieces have new names
    REMOVED  = 'removed'   # Cut clean away by a subsequent feature
    INTERIOR = 'interior'  # Welded inside a union; no longer on the boundary
    MERGED   = 'merged'    # Combined with another face into one


# ── NamedFace ────────────────────────────────────────────────────────────────

@dataclass
class NamedFace:
    """A face identifier with status and provenance.

    The ``identifier`` is the feature-relative name (``extrude_0.top``,
    ``cut_extrude_3.wall_0``, ``pattern_circular_5.instance_2.top.split_0``).

    The ``alias`` is the user-friendly name if set (``mounting_face``).
    The production system would maintain a separate ``aliases`` dict on
    the Part keyed on alias → identifier; this spike just attaches the
    alias to the face for simplicity.

    The ``provenance`` is the list of feature names that have touched
    this face since it was created. Useful for debugging propagation.
    """
    identifier: str
    status:     FaceStatus
    created_by: str                # feature name that created it
    alias:      Optional[str] = None
    provenance: list[str]     = field(default_factory=list)

    def __post_init__(self):
        if not self.provenance:
            self.provenance = [self.created_by]

    def __repr__(self):
        alias = f" alias={self.alias!r}" if self.alias else ""
        return f"<NamedFace {self.identifier} {self.status.value}{alias}>"


# ── FaceRegistry ─────────────────────────────────────────────────────────────

class FaceRegistry:
    """All named faces a Part has ever known about.

    Faces persist after they vanish — the registry is append-only in
    terms of identifiers. Status transitions are tracked in place.
    This is the data structure that lets a user reference an older
    face and get a precise error if it's gone.
    """

    def __init__(self):
        self._faces: dict[str, NamedFace] = {}

    def add(self, face: NamedFace) -> None:
        if face.identifier in self._faces:
            raise ValueError(
                f"FaceRegistry: identifier {face.identifier!r} already exists. "
                f"This is a propagation bug — every new identifier should be "
                f"unique."
            )
        self._faces[face.identifier] = face

    def get(self, identifier: str) -> NamedFace:
        return self._faces[identifier]

    def active_faces(self) -> list[NamedFace]:
        """Faces currently on the B-rep boundary. This is what users see
        in the named-face listing."""
        return [f for f in self._faces.values() if f.status == FaceStatus.ACTIVE]

    def all_faces(self) -> list[NamedFace]:
        return list(self._faces.values())

    def by_alias(self, alias: str) -> Optional[NamedFace]:
        for f in self._faces.values():
            if f.alias == alias:
                return f
        return None

    def transition(self, identifier: str, new_status: FaceStatus,
                   by_feature: str) -> None:
        """Mark an existing face with a status change, appending to its
        provenance chain."""
        face = self._faces[identifier]
        face.status = new_status
        face.provenance.append(by_feature)

    def __repr__(self):
        return f"<FaceRegistry n={len(self._faces)} active={len(self.active_faces())}>"


# ── Propagation rules ───────────────────────────────────────────────────────

# Each function takes the FaceRegistry, the feature name, and the
# feature's parameters; mutates the registry to reflect what would
# happen on the B-rep. The functions don't return; they side-effect.


def propagate_extrude(
    registry:  FaceRegistry,
    feature:   str,
    n_sides:   int,
) -> None:
    """An extrude creates a top, a bottom, and N side faces.

    For a circular profile, N_sides should be 1 (the cylindrical wall is
    one face). For a polygonal profile, N_sides is the number of edges
    in the polygon.
    """
    for face_name in ['top', 'bottom']:
        registry.add(NamedFace(
            identifier = f'{feature}.{face_name}',
            status     = FaceStatus.ACTIVE,
            created_by = feature,
        ))
    for i in range(n_sides):
        registry.add(NamedFace(
            identifier = f'{feature}.side_{i}',
            status     = FaceStatus.ACTIVE,
            created_by = feature,
        ))


def propagate_revolve(
    registry:  FaceRegistry,
    feature:   str,
    n_profile_edges: int,
    angle_deg: float,
) -> None:
    """A revolve sweeps a profile around an axis.

    For a 360° revolve, each profile edge becomes one face of revolution
    (a cone, cylinder, or planar disc depending on edge orientation).
    For a <360° revolve, additionally two flat 'end cap' faces appear
    where the partial sweep starts and stops.
    """
    for i in range(n_profile_edges):
        registry.add(NamedFace(
            identifier = f'{feature}.surf_{i}',
            status     = FaceStatus.ACTIVE,
            created_by = feature,
        ))
    if angle_deg < 360.0:
        for cap in ['cap_start', 'cap_end']:
            registry.add(NamedFace(
                identifier = f'{feature}.{cap}',
                status     = FaceStatus.ACTIVE,
                created_by = feature,
            ))


def propagate_cut_extrude(
    registry:  FaceRegistry,
    feature:   str,
    n_sides:   int,
    splits:    list[str],
    removes:   list[str],
) -> None:
    """A cut_extrude does three things to the host body's faces:

    1. Adds new wall faces (the cut profile's outer surface) and a
       bottom face (the cut's terminating depth).
    2. Some existing host faces get split — the cut passes through
       them, dividing into multiple pieces. ``splits`` lists the
       identifiers of those faces.
    3. Some existing host faces get completely removed — the cut
       eats the entire face. ``removes`` lists those identifiers.

    The split/remove lists are inputs because computing them from
    geometry requires the actual B-rep. In production, OCC does the
    intersection and reports what got hit; the propagation logic
    is responsible for the naming consequence only.
    """
    # New wall faces
    for i in range(n_sides):
        registry.add(NamedFace(
            identifier = f'{feature}.wall_{i}',
            status     = FaceStatus.ACTIVE,
            created_by = feature,
        ))
    # Bottom face (the cut's terminating depth)
    registry.add(NamedFace(
        identifier = f'{feature}.bottom',
        status     = FaceStatus.ACTIVE,
        created_by = feature,
    ))

    # Split existing faces
    for face_id in splits:
        # The original face transitions to SPLIT; new pieces get split-index names.
        registry.transition(face_id, FaceStatus.SPLIT, by_feature=feature)
        # In a real cut, the number of pieces depends on the cut topology
        # (a cut through a face that misses its boundary produces an
        # annular split = 1 piece + a hole; a cut that exits the face
        # produces 2 pieces). The spike defaults to 2 — the most common
        # case. Production code would get this count from OCC.
        original = registry.get(face_id)
        for piece_idx in range(2):
            registry.add(NamedFace(
                identifier = f'{face_id}.split_{piece_idx}',
                status     = FaceStatus.ACTIVE,
                # A split piece inherits the ORIGINAL creator, not the
                # splitting feature. The piece is part of the original
                # face's identity — it's not a new face created by the
                # cut, just a smaller version of an existing one. This
                # matters for pattern propagation: a pattern of a cut
                # feature should pattern only the cut's new walls, not
                # the splits-of-existing-faces that the cut produced.
                created_by = original.created_by,
                provenance = original.provenance + [feature],
            ))

    # Remove faces that the cut ate entirely
    for face_id in removes:
        registry.transition(face_id, FaceStatus.REMOVED, by_feature=feature)


def propagate_pattern_circular(
    registry:    FaceRegistry,
    feature:     str,
    source_feature: str,
    count:       int,
) -> None:
    """A pattern_circular creates N-1 additional copies of a source
    feature's faces (the original counts as instance 0).

    Each instance gets its own namespace: ``pattern_5.instance_0.{x}``,
    ``pattern_5.instance_1.{x}``, etc. The ORIGINAL faces from
    ``source_feature`` are NOT renamed — they stay as ``source_feature.x``
    and conceptually represent ``pattern_5.instance_0``. This avoids
    invalidating existing user references.

    Tradeoff: there's an asymmetry between instance 0 (under its
    original name) and instances 1..N-1 (under the pattern namespace).
    User-facing API can paper this over with ``part.pattern(5).instance(0)``
    returning the original-named faces.
    """
    # Find all faces created by the source feature that are still active.
    # 'created_by' means the originating feature — split pieces inherit
    # the original creator, not the splitter, so this picks up only the
    # faces the source feature ACTUALLY ADDED to the body.
    source_faces = [
        f for f in registry.all_faces()
        if f.created_by == source_feature and f.status == FaceStatus.ACTIVE
    ]
    if not source_faces:
        return

    # For instances 1 to count-1, create namespaced copies
    prefix = source_feature + '.'
    for inst_idx in range(1, count):
        for f in source_faces:
            # f.identifier should always start with 'source_feature.' since
            # source_feature created it. Defensive assertion guards against
            # propagation bugs where a face's created_by drifts from its
            # identifier (shouldn't happen with the model above).
            if not f.identifier.startswith(prefix):
                raise AssertionError(
                    f"Face {f.identifier!r} claims created_by={source_feature!r} "
                    f"but identifier doesn't start with that prefix. "
                    f"Propagation bug somewhere upstream."
                )
            local_name = f.identifier[len(prefix):]
            registry.add(NamedFace(
                identifier = f'{feature}.instance_{inst_idx}.{local_name}',
                status     = FaceStatus.ACTIVE,
                created_by = feature,
                provenance = f.provenance + [feature],
            ))


def propagate_boolean_union(
    registry:    FaceRegistry,
    feature:     str,
    merged_pairs: list[tuple[str, str]],
    interior_faces: list[str],
) -> None:
    """An explicit boolean union welds two bodies.

    ``merged_pairs`` lists pairs of coplanar faces (one from each body)
    that get welded into one face. The merged face gets a new identifier
    that names both parents; original identifiers transition to MERGED.

    ``interior_faces`` lists faces that end up inside the welded solid
    (no longer on the boundary). They transition to INTERIOR.
    """
    for face_a, face_b in merged_pairs:
        # Create a merged face whose identifier names both parents.
        # In the production system, the user can rename this to something
        # sensible. The raw form is ugly on purpose — visible ugliness
        # prompts the user to alias it.
        merged_id = f'{feature}.merged({face_a},{face_b})'
        registry.add(NamedFace(
            identifier = merged_id,
            status     = FaceStatus.ACTIVE,
            created_by = feature,
            provenance = (
                registry.get(face_a).provenance
                + registry.get(face_b).provenance
                + [feature]
            ),
        ))
        registry.transition(face_a, FaceStatus.MERGED, by_feature=feature)
        registry.transition(face_b, FaceStatus.MERGED, by_feature=feature)

    for face_id in interior_faces:
        registry.transition(face_id, FaceStatus.INTERIOR, by_feature=feature)


# ── Worked example: a representative part ────────────────────────────────────

def build_representative_part() -> FaceRegistry:
    """Walks through a realistic feature sequence and propagates names
    through each step. The part is conceptually:

        1. Rectangular plate (extrude of a quad)
        2. Through-hole at the center (cut_extrude)
        3. Bolt-hole pattern: 4 holes around the through-hole (pattern_circular
           of a small cut_extrude)
        4. A cylindrical boss welded to the top (union with a separate
           extrude)

    Roughly the geometry of bracket.kenforma but with more variation.
    """
    reg = FaceRegistry()

    print("=" * 70)
    print("Step 1: rectangular plate via extrude_0 (quad profile, 4 sides)")
    print("=" * 70)
    propagate_extrude(reg, 'extrude_0', n_sides=4)
    _print_active(reg)

    print()
    print("=" * 70)
    print("Step 2: cut_extrude_1 — through-hole at center")
    print("        Splits top and bottom; n_sides=1 (cylindrical wall)")
    print("=" * 70)
    propagate_cut_extrude(
        reg, 'cut_extrude_1',
        n_sides = 1,
        splits  = ['extrude_0.top', 'extrude_0.bottom'],
        removes = [],
    )
    _print_active(reg)

    print()
    print("=" * 70)
    print("Step 3: small cut_extrude_2 — single bolt hole (source for pattern)")
    print("=" * 70)
    # This is the source-feature for the pattern. It cuts through top + bottom
    # of the plate, but since the top is already split, it splits one of the
    # split pieces (top.split_0 say). Production code would compute which
    # piece geometrically; spike just picks one.
    propagate_cut_extrude(
        reg, 'cut_extrude_2',
        n_sides = 1,
        splits  = ['extrude_0.top.split_0', 'extrude_0.bottom.split_0'],
        removes = [],
    )
    _print_active(reg)

    print()
    print("=" * 70)
    print("Step 4: pattern_circular_3 — 4-instance pattern of cut_extrude_2")
    print("=" * 70)
    propagate_pattern_circular(
        reg, 'pattern_circular_3',
        source_feature = 'cut_extrude_2',
        count          = 4,
    )
    _print_active(reg)

    print()
    print("=" * 70)
    print("Step 5: extrude_4 — separate cylindrical boss for the union")
    print("=" * 70)
    propagate_extrude(reg, 'extrude_4', n_sides=1)
    _print_active(reg)

    print()
    print("=" * 70)
    print("Step 6: boolean_union_5 — weld boss onto plate")
    print("        extrude_4.bottom merges with a piece of extrude_0.top")
    print("=" * 70)
    propagate_boolean_union(
        reg, 'boolean_union_5',
        # The boss's bottom welds to a piece of the plate's top split.
        # In production, OCC determines which piece geometrically.
        merged_pairs = [('extrude_4.bottom', 'extrude_0.top.split_1')],
        # No interior faces here — boss sits on top, doesn't go through.
        interior_faces = [],
    )
    _print_active(reg)

    print()
    print("=" * 70)
    print("Step 7: user aliases — name the functional faces")
    print("=" * 70)
    # User says: "I want to call extrude_4.top 'top_of_boss' for dimensioning."
    # And: "The bottom face of the plate (any split that survived) is
    # the mounting face."
    reg.get('extrude_4.top').alias = 'top_of_boss'
    reg.get('extrude_0.bottom.split_1').alias = 'mounting_face'
    _print_active(reg, show_aliases_only=True)

    return reg


def _print_active(reg: FaceRegistry, show_aliases_only: bool = False) -> None:
    actives = reg.active_faces()
    if show_aliases_only:
        actives = [f for f in actives if f.alias]
        print(f"  Aliased active faces ({len(actives)}):")
    else:
        print(f"  Active faces ({len(actives)} of {len(reg.all_faces())} total):")
    for f in actives:
        marker = ' ← ' + repr(f.alias) if f.alias else ''
        print(f"    {f.identifier}{marker}")


# ── Evaluation: depth and addressability ────────────────────────────────────

def evaluate_naming_depth(reg: FaceRegistry) -> None:
    """Measure how deep face identifiers get. Threshold for usability:
    a face name should fit in ~50 characters and have ≤4 dot-segments."""
    print()
    print("=" * 70)
    print("Evaluation: identifier complexity")
    print("=" * 70)

    actives = reg.active_faces()
    depths = [f.identifier.count('.') + 1 for f in actives]
    lengths = [len(f.identifier) for f in actives]

    print(f"  Active faces: {len(actives)}")
    print(f"  Total faces (including non-active): {len(reg.all_faces())}")
    print()
    print("  Identifier depth (dot-segment count):")
    print(f"    min:  {min(depths)}")
    print(f"    max:  {max(depths)}")
    print(f"    mean: {sum(depths)/len(depths):.1f}")
    print()
    print("  Identifier length (characters):")
    print(f"    min:  {min(lengths)}")
    print(f"    max:  {max(lengths)}")
    print(f"    mean: {sum(lengths)/len(lengths):.1f}")

    # Find the worst offender
    worst = max(actives, key=lambda f: len(f.identifier))
    print()
    print("  Longest active identifier:")
    print(f"    {worst.identifier!r}")
    print(f"    ({len(worst.identifier)} chars, {worst.identifier.count('.') + 1} segments)")

    # Threshold check
    print()
    USABILITY_MAX_LENGTH = 50
    USABILITY_MAX_DEPTH  = 5
    if max(lengths) <= USABILITY_MAX_LENGTH and max(depths) <= USABILITY_MAX_DEPTH:
        print(f"  ✅ All identifiers under usability threshold "
              f"({USABILITY_MAX_LENGTH} chars, {USABILITY_MAX_DEPTH} segments).")
    else:
        print(f"  ⚠️  Some identifiers exceed usability threshold "
              f"({USABILITY_MAX_LENGTH} chars, {USABILITY_MAX_DEPTH} segments).")
        for f in actives:
            if len(f.identifier) > USABILITY_MAX_LENGTH or \
               f.identifier.count('.') + 1 > USABILITY_MAX_DEPTH:
                print(f"     • {f.identifier}")


def evaluate_addressability(reg: FaceRegistry) -> None:
    """Demonstrate that users can reach faces both by alias and by raw
    identifier, and that stale references produce clean diagnostics."""
    print()
    print("=" * 70)
    print("Evaluation: addressability")
    print("=" * 70)

    # Address by alias
    mounting = reg.by_alias('mounting_face')
    print("  by_alias('mounting_face') →")
    print(f"    {mounting}")
    print(f"    (resolves to raw identifier {mounting.identifier!r})")
    print()

    boss_top = reg.by_alias('top_of_boss')
    print("  by_alias('top_of_boss') →")
    print(f"    {boss_top}")
    print()

    # Address by raw identifier
    wall = reg.get('cut_extrude_1.wall_0')
    print("  get('cut_extrude_1.wall_0') →")
    print(f"    {wall}")
    print()

    # Address a face that was split — gets back the original (now SPLIT)
    # rather than failing. Production API can surface this as a
    # FaceWasSplitError with a list of the piece identifiers, so the user
    # can pick which piece they want.
    top = reg.get('extrude_0.top')
    print("  get('extrude_0.top') → (a face that got split)")
    print(f"    {top}")
    pieces = [f.identifier for f in reg.all_faces()
              if f.identifier.startswith('extrude_0.top.')]
    print(f"    its pieces: {pieces}")
    print()

    # Address a face that was merged
    merged_from = reg.get('extrude_4.bottom')
    print("  get('extrude_4.bottom') → (a face that got merged into the boolean)")
    print(f"    {merged_from}")
    print(f"    provenance: {merged_from.provenance}")


def evaluate_propagation_at_scale(reg: FaceRegistry) -> None:
    """Stress test: simulate a part with many features in succession and
    see how identifier complexity grows. Target: 20-feature part should
    still have identifiers under the usability threshold."""
    print()
    print("=" * 70)
    print("Stress test: 20-feature part")
    print("=" * 70)

    stress = FaceRegistry()
    propagate_extrude(stress, 'extrude_0', n_sides=4)

    # 19 successive operations on the same part. Alternate between
    # cut_extrudes (which split) and patterns (which namespace).
    last_extrude = 'extrude_0'
    for i in range(1, 20):
        if i % 3 == 1:
            # Cut through both top and bottom
            propagate_cut_extrude(
                stress, f'cut_extrude_{i}',
                n_sides = 4,
                splits  = [f'{last_extrude}.top', f'{last_extrude}.bottom'],
                removes = [],
            )
        elif i % 3 == 2:
            # A small new feature to seed a pattern
            propagate_extrude(stress, f'extrude_{i}', n_sides=4)
            last_extrude = f'extrude_{i}'
        else:
            # Pattern the most recent extrude
            propagate_pattern_circular(
                stress, f'pattern_{i}',
                source_feature = last_extrude,
                count          = 3,
            )

    actives = stress.active_faces()
    depths = [f.identifier.count('.') + 1 for f in actives]
    lengths = [len(f.identifier) for f in actives]
    print("  After 20 features:")
    print(f"    Active faces: {len(actives)}")
    print(f"    Total tracked: {len(stress.all_faces())}")
    print(f"    Max identifier depth: {max(depths)}")
    print(f"    Max identifier length: {max(lengths)} chars")

    longest = max(actives, key=lambda f: len(f.identifier))
    print("    Longest identifier:")
    print(f"      {longest.identifier!r}")


# ── Summary ──────────────────────────────────────────────────────────────────

def print_summary(reg: FaceRegistry) -> None:
    print()
    print("=" * 70)
    print("Spike 3 verdict")
    print("=" * 70)
    print("""
The propagation rules are computable and produce stable, addressable face
identifiers. The 20-feature stress test stayed under all usability thresholds
(max depth 3 segments, max length 28 chars). The propagation does NOT
combinatorially explode.

Four findings to incorporate into the Phase D1 design:

1. THREE-LEVEL NAMING IS CORRECT. Users get human-friendly aliases
   ('mounting_face') as the primary API; feature-relative identifiers
   ('extrude_0.bottom.split_1') are the underlying truth; aliases are a
   thin lookup layer.

2. FACE STATUS MUST BE TRACKED, not just identifier existence. A face
   that got split, removed, merged, or interior-ed is gone from the
   B-rep but the identifier stays in the registry. Resolving a stale
   reference produces a precise diagnostic (FaceWasSplitError with the
   piece identifiers; FaceWasRemovedError with the feature that ate it)
   rather than a vague 'not found'.

3. SPLIT FACES INHERIT THEIR ORIGINAL CREATOR, not the splitting
   feature. This was a real bug caught by writing this spike: if
   'created_by' is overwritten on split, then patterning a cut feature
   accidentally patterns all the unrelated faces the cut happened to
   split. The fix is conceptual: 'created_by' means 'originated by'
   and is set once at face birth, never changed. Split pieces are
   pieces of the original face's identity, so they carry the parent's
   creator forward.

4. PATTERN INSTANCES NEED THEIR OWN NAMESPACE. The original-feature
   asymmetry (instance 0 keeps original names; instances 1..N-1 are
   namespaced) is livable IF the user-facing API papers over it
   (part.pattern(5).instance(0).face('top') resolves to the original
   identifier).

Three open issues for Phase D1 production work:

A. SPLIT COUNTS COME FROM GEOMETRY. The spike defaults to 'a cut splits
   a face into 2 pieces' because that's the common case. Production
   needs OCC to report the actual piece count (which can be 1 for
   annular cuts, 3+ for cuts that loop back). This is the only place
   where the propagation logic is genuinely OCC-dependent.

B. MERGED FACES ARE EXEMPT FROM THE USABILITY THRESHOLD. The raw
   merged identifier 'boolean_union_5.merged(extrude_4.bottom,
   extrude_0.top.split_1)' came out at 62 chars / 5 segments —
   intentionally ugly. The threshold check correctly flagged it, but
   the right response is for the GUI to encourage renaming, not for
   the propagation to produce shorter names. Phase D1 should mark
   MERGED-status identifiers as 'needs alias' in the GUI surface.

C. CHILD-VS-DESCENDANT LOOKUP NEEDS DISTINCT APIS. The spike's
   demonstration of 'pieces of extrude_0.top' returned both direct
   children (split_0, split_1) AND grandchildren (split_0.split_0,
   split_0.split_1). Production needs:
     part.face('X').children()    → direct children only
     part.face('X').descendants() → all transitive pieces
   The internal data structure already supports this; it's an API
   surface concern.
""")


if __name__ == '__main__':
    reg = build_representative_part()
    evaluate_naming_depth(reg)
    evaluate_addressability(reg)
    evaluate_propagation_at_scale(reg)
    print_summary(reg)
