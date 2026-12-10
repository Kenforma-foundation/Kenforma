"""
kenforma.geometry.registry
==========================
``FaceRegistry`` — per-Part container tracking every face.

The registry is the source of truth for face state on a Part. It's
append-only on identifiers (no face is ever removed from the
registry, only transitioned to REMOVED or INTERIOR status),
which means stale references get precise diagnostics rather than
'face not found' errors.

See ``docs/phase-d1-named-faces-design.md`` for the design rationale.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Mapping, Optional
import warnings

from kenforma.geometry.face import (
    FaceStatus,
    NamedFace,
    coerce_face_rgb,
    is_reserved_identifier,
    is_valid_alias,
)


# ── Exceptions & Geometric Alias Signatures ───────────────────────────────────


class FaceAliasMismatchWarning(UserWarning):
    """Emitted when a face alias bound to a geometric signature no longer
    matches its target face (e.g. after a STEP file regenerates) and no
    unique replacement face could be re-bound (#4803)."""


@dataclass(frozen=True)
class FaceGeometricSignature:
    """Geometric fingerprint stored alongside an alias on imported STEP faces.

    Used to detect silent renumbering when a STEP file is regenerated and to
    re-bind the alias to the matching face (#4803).
    """

    kind: str
    area_mm2: float
    centroid_mm: tuple[float, float, float]
    normal: tuple[float, float, float] = (0.0, 0.0, 0.0)
    radius_mm: Optional[float] = None

    def matches(
        self,
        other: FaceGeometricSignature,
        *,
        area_rel_tol: float = 0.05,
        centroid_tol_mm: float = 1.0,
        normal_dot_min: float = 0.98,
    ) -> bool:
        if self.kind != other.kind:
            return False
        area_scale = max(abs(self.area_mm2), abs(other.area_mm2), 1e-9)
        if abs(self.area_mm2 - other.area_mm2) / area_scale > area_rel_tol:
            return False
        dx = self.centroid_mm[0] - other.centroid_mm[0]
        dy = self.centroid_mm[1] - other.centroid_mm[1]
        dz = self.centroid_mm[2] - other.centroid_mm[2]
        if math.sqrt(dx * dx + dy * dy + dz * dz) > centroid_tol_mm:
            return False
        n1 = math.sqrt(sum(v * v for v in self.normal))
        n2 = math.sqrt(sum(v * v for v in other.normal))
        if n1 > 1e-9 and n2 > 1e-9:
            dot = sum(a * b for a, b in zip(self.normal, other.normal)) / (n1 * n2)
            # Planes distinguish opposite outward normals; cylinders/cones/tori
            # allow axis-sign flips.
            cmp = dot if self.kind == 'plane' else abs(dot)
            if cmp < normal_dot_min:
                return False
        if self.radius_mm is not None and other.radius_mm is not None:
            r_scale = max(abs(self.radius_mm), abs(other.radius_mm), 1e-9)
            if abs(self.radius_mm - other.radius_mm) / r_scale > area_rel_tol:
                return False
        return True

    def distance_score(self, other: FaceGeometricSignature) -> float:
        dx = self.centroid_mm[0] - other.centroid_mm[0]
        dy = self.centroid_mm[1] - other.centroid_mm[1]
        dz = self.centroid_mm[2] - other.centroid_mm[2]
        c_dist = math.sqrt(dx * dx + dy * dy + dz * dz)
        area_scale = max(abs(self.area_mm2), abs(other.area_mm2), 1e-9)
        area_rel = abs(self.area_mm2 - other.area_mm2) / area_scale
        return c_dist + 10.0 * area_rel

    def to_dict(self) -> dict:
        return {
            'kind': self.kind,
            'area_mm2': round(float(self.area_mm2), 6),
            'centroid_mm': [round(float(v), 6) for v in self.centroid_mm],
            'normal': [round(float(v), 6) for v in self.normal],
            'radius_mm': round(float(self.radius_mm), 6) if self.radius_mm is not None else None,
        }

    @classmethod
    def from_dict(cls, data: Mapping) -> FaceGeometricSignature:
        c = data['centroid_mm']
        n = data.get('normal', (0.0, 0.0, 0.0))
        r = data.get('radius_mm')
        return cls(
            kind=str(data['kind']),
            area_mm2=float(data['area_mm2']),
            centroid_mm=(float(c[0]), float(c[1]), float(c[2])),
            normal=(float(n[0]), float(n[1]), float(n[2])),
            radius_mm=None if r is None else float(r),
        )

class FaceNotActiveError(Exception):
    """Raised when a caller looks up a face that exists in the
    registry but isn't ACTIVE (i.e. was REMOVED or became INTERIOR
    by a later feature).

    The error message includes a precise diagnostic naming the
    feature that caused the transition.
    """


class InvalidAliasError(ValueError):
    """Raised when an alias is syntactically invalid (e.g. contains
    a dot, starts with a digit, contains a space)."""


class ReservedAliasError(ValueError):
    """Raised when an alias collides with the reserved
    propagator-generated identifier pattern (e.g. attempting to
    set alias ``extrude_0.top`` — that's an identifier shape, not
    an alias shape)."""


class AliasInUseError(ValueError):
    """Raised when an alias is already in use on another face."""


# ── FaceRegistry ──────────────────────────────────────────────────────────────

class FaceRegistry:
    """Per-Part container tracking every face the part has ever known.

    Faces persist after they vanish — the registry is append-only on
    identifiers, with status transitions tracked in place. This
    enables precise diagnostics on stale references.

    Aliases are tracked in a parallel ``alias → identifier`` dict so
    lookup-by-alias is O(1). Aliases are owned by the registry, not
    by the face — a face can have at most one alias, and an alias
    points to exactly one identifier.

    The registry is intended to be owned by a Part (one registry per
    Part). It can also be used standalone for testing.
    """

    def __init__(self) -> None:
        self._faces:   dict[str, NamedFace] = {}
        self._aliases: dict[str, str]       = {}   # alias → identifier
        self._alias_signatures: dict[str, FaceGeometricSignature] = {}
        self._colors:  dict[str, tuple[float, float, float]] = {}
        # Back-reference to the owning Part. Set by Part.__init__ right
        # after constructing the registry. Used by NamedFace.edges (and
        # any future helpers) to walk back through the part to the OCC
        # compound when geometric queries are needed. Defaults to None
        # so the registry can be used standalone in tests; geometric
        # queries on faces with a None back-ref raise a clear error
        # instead of crashing.
        self._part = None

    # ── Add / lookup ──────────────────────────────────────────────────────────

    def add(self, face: NamedFace) -> NamedFace:
        """Insert a face into the registry. Returns the inserted face.

        Sets ``face._registry = self`` so the face's own helpers
        (``edges``, ``set_alias``, the frame accessors) can reach the
        registry — and through ``self._part``, the Part's OCC compound
        — without callers passing either around. The three accessors
        this sentence used to name went with the SPLIT/MERGED model in
        #346.

        If ``face.alias`` was set at construction time, the alias is
        validated and indexed; the same validation rules as
        ``set_alias`` apply. To avoid pre-populating with bad aliases,
        most callers leave ``face.alias = None`` and call ``set_alias``
        separately after add.

        Raises ``ValueError`` if a face with the same identifier already
        exists — this is a propagation bug since every new identifier
        should be unique.
        """
        if face.identifier in self._faces:
            raise ValueError(
                f"FaceRegistry: identifier {face.identifier!r} already "
                f"exists. This is a propagation bug — every new "
                f"identifier should be unique."
            )
        face._registry = self
        self._faces[face.identifier] = face

        # If the face was constructed with a pre-set alias, register
        # it. Validate via set_alias, which will raise on a bad alias.
        # The dance with temporary-None is so set_alias's "already-on-
        # this-face" check doesn't get confused.
        if face.alias is not None:
            pending_alias = face.alias
            face.alias = None
            self.set_alias(face.identifier, pending_alias)
        return face

    def get(self, identifier: str) -> NamedFace:
        """Look up a face by identifier. Raises ``KeyError`` if not present.

        This is the low-level lookup — it returns the face regardless
        of status. Callers that want active-only should use
        ``get_active`` or check ``face.status`` themselves.
        """
        return self._faces[identifier]

    def get_active(self, identifier: str) -> NamedFace:
        """Look up an ACTIVE face by identifier.

        Raises ``KeyError`` if not present, or ``FaceNotActiveError``
        with a precise diagnostic if present but not ACTIVE.
        """
        face = self._faces[identifier]
        if face.status == FaceStatus.ACTIVE:
            return face
        raise FaceNotActiveError(_inactive_diagnostic(face, self))

    def by_alias(self, alias: str) -> Optional[NamedFace]:
        """Look up a face by alias. Returns ``None`` if no face has
        this alias. Status-agnostic (returns even REMOVED faces if
        their alias survives)."""
        identifier = self._aliases.get(alias)
        if identifier is None:
            return None
        return self._faces.get(identifier)

    def find(self, name_or_alias: str) -> Optional[NamedFace]:
        """Look up by either alias or identifier. Returns ``None`` if
        neither matches. Aliases are tried first."""
        face = self.by_alias(name_or_alias)
        if face is not None:
            return face
        return self._faces.get(name_or_alias)

    def has(self, name_or_alias: str) -> bool:
        """True if a face with this identifier or alias exists,
        regardless of status."""
        return self.find(name_or_alias) is not None

    def __contains__(self, name_or_alias: str) -> bool:
        return self.has(name_or_alias)

    # ── Enumeration ───────────────────────────────────────────────────────────

    def active_faces(self) -> list[NamedFace]:
        """All ACTIVE faces. Sorted by identifier for stable ordering."""
        return sorted(
            (f for f in self._faces.values()
             if f.status == FaceStatus.ACTIVE),
            key=lambda f: f.identifier,
        )

    def all_faces(self) -> list[NamedFace]:
        """Every face the registry has ever known about, all statuses.
        Sorted by identifier."""
        return sorted(self._faces.values(), key=lambda f: f.identifier)

    def aliases(self) -> dict[str, str]:
        """alias → identifier mapping. Returns a copy."""
        return dict(self._aliases)

    def colors(self) -> dict[str, tuple[float, float, float]]:
        """identifier → RGB mapping. Returns a copy."""
        return dict(self._colors)

    def __len__(self) -> int:
        return len(self._faces)

    def __repr__(self) -> str:
        n_active = sum(1 for f in self._faces.values()
                       if f.status == FaceStatus.ACTIVE)
        return f"<FaceRegistry n={len(self._faces)} active={n_active}>"

    # ── Status transitions ────────────────────────────────────────────────────

    def transition(self, identifier: str, new_status: FaceStatus,
                   by_feature: str) -> None:
        """Mark an existing face with a status change.

        Appends ``by_feature`` to the face's provenance chain so
        diagnostic messages can trace which feature caused the change.

        Raises ``KeyError`` if the identifier isn't in the registry.
        """
        face = self._faces[identifier]
        face.status = new_status
        face.provenance.append(by_feature)

    # ── Aliases ───────────────────────────────────────────────────────────────

    def set_alias(
        self,
        identifier: str,
        alias: str,
        *,
        signature: Optional[FaceGeometricSignature] = None,
    ) -> None:
        """Set or change the alias for the face with ``identifier``.

        Validates the alias:
          - must be syntactically valid (``is_valid_alias``)
          - must not match a reserved identifier pattern
          - must not already be in use on a different face

        Optionally stores a :class:`FaceGeometricSignature` with the alias so
        renumbered imported STEP faces can be re-bound or flagged (#4803).

        Raises ``KeyError`` if the identifier isn't in the registry,
        ``InvalidAliasError`` / ``ReservedAliasError`` /
        ``AliasInUseError`` on validation failures.
        """
        face = self._faces[identifier]   # raises KeyError if missing

        if not is_valid_alias(alias):
            if is_reserved_identifier(alias):
                raise ReservedAliasError(
                    f"Alias {alias!r} collides with the propagator-"
                    f"generated identifier pattern. Aliases must be "
                    f"human-readable names (letters, digits, "
                    f"underscores; must start with a letter; no dots)."
                )
            raise InvalidAliasError(
                f"Alias {alias!r} is not a legal alias. Must start "
                f"with a letter and contain only letters, digits, "
                f"and underscores. No dots allowed."
            )

        # Check for an existing user of this alias.
        existing_id = self._aliases.get(alias)
        if existing_id is not None and existing_id != identifier:
            raise AliasInUseError(
                f"Alias {alias!r} is already in use on face "
                f"{existing_id!r}. Use clear_alias({alias!r}) first, "
                f"or pick a different alias."
            )

        # If this face had a different alias before, drop it from
        # the reverse index.
        if face.alias is not None and face.alias != alias:
            self._aliases.pop(face.alias, None)
            self._alias_signatures.pop(face.alias, None)

        face.alias = alias
        self._aliases[alias] = identifier
        if signature is not None:
            self._alias_signatures[alias] = signature

    def alias_signature(self, alias: str) -> Optional[FaceGeometricSignature]:
        """Return the stored :class:`FaceGeometricSignature` for ``alias``, if any."""
        return self._alias_signatures.get(alias)

    def alias_signatures(self) -> dict[str, FaceGeometricSignature]:
        """Return a copy of all ``alias → FaceGeometricSignature`` entries."""
        return dict(self._alias_signatures)

    def rebind_aliases(
        self,
        candidate_signatures: Mapping[str, FaceGeometricSignature],
        *,
        warn_on_mismatch: bool = True,
        area_rel_tol: float = 0.05,
        centroid_tol_mm: float = 1.0,
        normal_dot_min: float = 0.98,
    ) -> dict[str, str]:
        """Verify aliased faces against ``candidate_signatures`` and re-bind on renumbering.

        Returns a dict ``{alias: new_identifier}`` for every alias that was
        moved to a different face identifier. When a stored signature no longer
        matches its bound face and no candidate matches it, emits
        :class:`FaceAliasMismatchWarning` if ``warn_on_mismatch`` is True.
        """
        rebound: dict[str, str] = {}
        for alias, expected in list(self._alias_signatures.items()):
            current_id = self._aliases.get(alias)
            if current_id is None:
                continue
            current_sig = candidate_signatures.get(current_id)
            if current_sig is not None and expected.matches(
                current_sig,
                area_rel_tol=area_rel_tol,
                centroid_tol_mm=centroid_tol_mm,
                normal_dot_min=normal_dot_min,
            ):
                continue

            prefix = current_id.rsplit('.', 1)[0] + '.' if '.' in current_id else ''
            matches: list[tuple[float, str]] = []
            for cand_id, cand_sig in candidate_signatures.items():
                if cand_id not in self._faces:
                    continue
                if prefix and not cand_id.startswith(prefix):
                    continue
                cand_face = self._faces[cand_id]
                if cand_face.status is not FaceStatus.ACTIVE:
                    continue
                if cand_face.alias is not None and cand_face.alias != alias:
                    continue
                if expected.matches(
                    cand_sig,
                    area_rel_tol=area_rel_tol,
                    centroid_tol_mm=centroid_tol_mm,
                    normal_dot_min=normal_dot_min,
                ):
                    matches.append((expected.distance_score(cand_sig), cand_id))

            if matches:
                matches.sort(key=lambda item: item[0])
                best_id = matches[0][1]
                old_face = self._faces.get(current_id)
                if old_face is not None and old_face.alias == alias:
                    old_face.alias = None
                new_face = self._faces[best_id]
                new_face.alias = alias
                self._aliases[alias] = best_id
                rebound[alias] = best_id
            elif warn_on_mismatch:
                warnings.warn(
                    f"Face alias {alias!r} (bound to {current_id!r}) no longer matches its "
                    f"recorded geometric signature ({expected.kind}, area={expected.area_mm2:.2f} mm2, "
                    f"centroid={expected.centroid_mm}) and no matching replacement face was found.",
                    FaceAliasMismatchWarning,
                    stacklevel=2,
                )
        return rebound

    def clear_alias(self, identifier_or_alias: str) -> None:
        """Remove the alias for a face.

        Accepts either the face's identifier or its current alias.
        Idempotent: clearing a face with no alias is a no-op (does
        not raise).

        Raises ``KeyError`` if neither the identifier nor the alias
        is in the registry.
        """
        # Find the face — try alias first, then identifier.
        face = self.by_alias(identifier_or_alias)
        if face is None:
            face = self._faces.get(identifier_or_alias)
        if face is None:
            raise KeyError(identifier_or_alias)

        if face.alias is not None:
            self._aliases.pop(face.alias, None)
            self._alias_signatures.pop(face.alias, None)
            face.alias = None

    def set_color(self, identifier: str, color) -> None:
        """Attach or clear the STEP-CAF colour for ``identifier``.

        ``color`` is coerced the same way ``NamedFace.set_color`` is.
        ``None`` clears it. Raises ``KeyError`` if the identifier is
        not in the registry.
        """
        face = self._faces[identifier]
        rgb = None if color is None else coerce_face_rgb(color)
        face.color = rgb
        if rgb is None:
            self._colors.pop(identifier, None)
        else:
            self._colors[identifier] = rgb


# ── Internal helpers ──────────────────────────────────────────────────────────

def _inactive_diagnostic(face: NamedFace, reg: FaceRegistry) -> str:
    """Build a precise diagnostic message for a non-ACTIVE face.

    Different message per status:
      REMOVED  → "was REMOVED by feature 'X'"
      INTERIOR → "became INTERIOR via feature 'X'"
    """
    # Whichever feature caused the transition is the last entry in
    # the provenance chain (since transition() appends).
    if len(face.provenance) >= 2:
        by_feature = face.provenance[-1]
    else:
        by_feature = '?'

    common = f"Face {face.display_name!r} is not ACTIVE"

    if face.status == FaceStatus.REMOVED:
        return (f"{common}; was REMOVED by feature {by_feature!r}.")

    if face.status == FaceStatus.INTERIOR:
        return (f"{common}; became INTERIOR (welded inside the solid) "
                f"via feature {by_feature!r}.")

    # Defensive: shouldn't reach here, but be informative.
    return f"{common}; status is {face.status.value!r}."
