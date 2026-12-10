"""
kenforma.drawing.relevance
===========================
Which drawings does this change affect?

Phase D6 items 1 and 2 of ``docs/phase-d6-outline.md``, and the payoff
from Andrew's Q1 answer there — **per-component hashing**. With it,
relevance is not a second hashing scheme, it is a *selection*:

* **change detection** is the digest over all of a part's or assembly's
  components;
* **drawing relevance** is the digest over the components a particular
  sheet actually references.

``geometry_hash_components`` and ``assembly_hash_components`` already
produce those components. What was missing, and is here, is **the walk**:
given a ``Drawing``, which faces and which instances do its annotations
point at.

Why the walk is generic
-----------------------
It reads the dataclass fields of each annotation and follows anything
that looks like an anchor, rather than checking a list of attribute
names. ``from_``, ``to_``, ``applies_to``, ``circle``, ``origin`` and
``feature`` are the ones that exist today, and a list of those six would
be wrong the first time somebody adds a seventh — **silently**, by
under-reporting what a drawing depends on, which makes a stale sheet
look current. Missing an anchor is the one failure mode here that is
worse than being slow.

Annotations that anchor on other annotations are followed too: a feature
control frame hung beneath a diametral callout (Y14.5 form 1) depends on
whatever that callout depends on.

Datum letters are anchors as well
---------------------------------
``|⌖|⌀0.254 Ⓜ|A|BⓂ|`` is measured *from* A and B, so it depends on their
faces as surely as on the feature it qualifies — and it names them by
letter, which is not geometry. The letter is resolved through
``part.datums``, the part-scoped table ``as_datum`` writes into (D5-3),
because that is the only place the letter means a face.

On the two shipped GD&T sheets this changes nothing, and that is the
point rather than an argument against it: Y14.5 requires a referenced
datum to be identified on the drawing, so the datum feature carries a
``DatumFeatureSymbol`` that already contributes the same face. The case
it is for is the symbol sitting on a *different* sheet of a multi-sheet
drawing, where the frame's dependency on the datum feature would
otherwise go unrecorded.

What this does not cover, and why it says so
--------------------------------------------
A ``DetailCallout`` names a *region*, not a face, and a ``SectionView``
cuts one. Neither reduces to a set of named faces, so neither adds
anything here — a sheet whose only content is a detail view reads as
referencing whatever its annotations reference and nothing more. That
under-reports, which is the direction that makes a stale sheet look
current, so it is recorded rather than glossed: when a region-shaped
dependency is wanted it needs a component of its own in
``geometry_hash_components``, not a special case in this walk.

The same applies to a datum letter cited by an annotation that anchors
on two instances at once: which instance's table the letter means is
ambiguous, and it is left unresolved rather than guessed at across all
of them.

What the conservative fallback was, and why it can go
------------------------------------------------------
Until now the only safe rule was "any geometry-hash mismatch is
drawing-relevant", which is true and useless: every drawing of a part is
relevant to every change to it, so nothing is ever filtered. That is
what ``docs/phase-d6-outline.md`` §4 means by fast-forward rule (3)
being present but not useful.
"""

from __future__ import annotations

import dataclasses
import hashlib
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from kenforma.drawing.document import Drawing


#: Bump when the canonical form of :func:`drawing_relevance_hash`
#: changes, so a stored value from an older form compares unequal rather
#: than appearing to match.
RELEVANCE_HASH_VERSION = 1


@dataclass(frozen=True)
class ReferencedGeometry:
    """What a drawing depends on.

    ``faces`` holds ``(instance or None, face identifier)`` pairs —
    ``None`` for a part sheet, the instance name for an assembly one, so
    one drawing of four wings does not read as depending on all four
    when it only annotates one.
    """

    faces:     frozenset = frozenset()
    instances: frozenset = frozenset()
    parts:     tuple = ()
    assemblies: tuple = ()

    #: ``(instance or None, letter)`` for every datum a frame cites.
    #: Kept alongside ``faces`` rather than folded into it because the
    #: letter is resolved against a part's datum table, and a sheet whose
    #: part declares no such letter must read as *unresolved* rather than
    #: as *no dependency*.
    datums:    frozenset = frozenset()

    @property
    def face_identifiers(self) -> frozenset:
        """Just the face names, for a part sheet that has no instances."""
        return frozenset(identifier for _instance, identifier in self.faces)


def _relevance_hosts(drawing):
    """Sheets whose annotations and views the relevance walk reads.

    A one-sheet drawing is ``(drawing,)``, the same object the walk
    used to read directly, so the hash does not move. A multi-sheet
    drawing includes each continuation: a view that lives only on
    sheet 2 is part of what the drawing shows. ``part_refs`` stay on
    the drawing and are not repeated per sheet.
    """
    sheets = getattr(drawing, 'sheets', None)
    if sheets:
        return tuple(sheets)
    return (drawing,)


def _part_ref_owner(drawing):
    """Where ``part_refs`` live. Drawing-wide, not per sheet."""
    if getattr(drawing, 'sheets', None):
        return drawing
    owner = getattr(drawing, 'owner', None)
    if owner is not None:
        return owner
    return drawing


def referenced_geometry(drawing: 'Drawing') -> ReferencedGeometry:
    """Walk a drawing's annotations and collect what they anchor on.

    Every sheet of the drawing is walked. A one-sheet drawing is one
    host, in the same order as before: its annotations, then its
    views, then ``part_refs``.
    """
    faces: set = set()
    instances: set = set()
    datums: set = set()
    parts = []
    assemblies = []

    for host in _relevance_hosts(drawing):
        # One walk per top-level annotation, so a datum letter can be
        # paired with the instance *that annotation* anchors on. A
        # single walk over the whole sheet would pool every instance
        # and resolve a frame's ``|A|`` against all of them.
        for annotation in getattr(host, 'annotations', ()) or ():
            local_faces: set = set()
            local_instances: set = set()
            local_letters: set = set()
            _walk(annotation, local_faces, local_instances, local_letters,
                  set())
            faces |= local_faces
            instances |= local_instances
            owner = (next(iter(local_instances))
                     if len(local_instances) == 1 else None)
            datums |= {(owner, letter) for letter in local_letters}

        for view in getattr(host, 'views', ()) or ():
            assembly = getattr(view, 'assembly', None)
            if assembly is not None:
                if not any(a is assembly for a in assemblies):
                    assemblies.append(assembly)
                continue
            part = getattr(view, 'part', None)
            if part is not None and not any(p is part for p in parts):
                parts.append(part)

    for ref in getattr(_part_ref_owner(drawing), 'part_refs', ()) or ():
        part = getattr(ref, 'part', None)
        if part is not None and not any(p is part for p in parts):
            parts.append(part)

    _resolve_datums(datums, faces, parts, assemblies)

    return ReferencedGeometry(
        faces=frozenset(faces),
        instances=frozenset(instances),
        parts=tuple(parts),
        assemblies=tuple(assemblies),
        datums=frozenset(datums),
    )


def _resolve_datums(datums: set, faces: set, parts: list,
                    assemblies: list) -> None:
    """Add the faces the cited datum letters resolve to.

    A position tolerance ``|⌖|⌀0.254 Ⓜ|A|BⓂ|`` is measured *from* datums
    A and B, so it depends on their faces as surely as on the feature it
    qualifies — and it names them by letter, which is not geometry. The
    letter is resolved through ``part.datums``, the part-scoped table
    ``as_datum`` writes into (D5-3), because that is the only place the
    letter means a face.

    On a part sheet the datum feature usually carries a
    ``DatumFeatureSymbol`` too, which contributes the same face through
    its own anchor — Y14.5 requires a referenced datum to be identified
    on the drawing. That makes this look redundant on the sheets that
    exist today and it is not: the symbol may sit on a *different* sheet
    of a multi-sheet drawing, and then the frame's dependency on the
    datum feature would go unrecorded, which is silent under-reporting.

    A letter the part does not declare adds nothing. It is not this
    module's job to complain — ``Drawing.release()`` already refuses a
    frame citing an undeclared datum, and duplicating that here would
    put a second, differently-worded refusal in the path of a *hash*.
    """
    for instance, letter in datums:
        for table in _datum_tables(instance, parts, assemblies):
            declared = table.get(letter)
            face_id = getattr(declared, 'face_id', None)
            if face_id is not None:
                faces.add((instance, str(face_id)))


def _datum_tables(instance, parts: list, assemblies: list):
    """The datum tables a letter cited by ``instance`` could mean.

    ``None`` — a part sheet — means every part the drawing draws. A
    named instance means that instance's part and nothing else, so one
    wing's datum A does not drag in another's.
    """
    if instance is None:
        for part in parts:
            yield dict(getattr(part, 'datums', None) or {})
        return
    for assembly in assemblies:
        for candidate in getattr(assembly, 'instances', ()) or ():
            if getattr(candidate, 'name', None) != instance:
                continue
            part = getattr(candidate, 'part', None)
            if part is not None:
                yield dict(getattr(part, 'datums', None) or {})


def _walk(annotation, faces: set, instances: set, letters: set,
          seen: set) -> None:
    """Collect anchors from one annotation, following nested ones.

    ``seen`` guards against a cycle. Two annotations anchoring on each
    other is not something the API encourages, but a walk that hangs is
    a worse way to find out than a walk that stops.
    """
    if id(annotation) in seen:
        return
    seen.add(id(annotation))

    if not dataclasses.is_dataclass(annotation):
        return

    for field in dataclasses.fields(annotation):
        value = getattr(annotation, field.name, None)
        if isinstance(value, (list, tuple)):
            for item in value:
                _visit(item, faces, instances, letters, seen)
            continue
        _visit(value, faces, instances, letters, seen)


def _visit(value, faces: set, instances: set, letters: set,
           seen: set) -> None:
    """One field value: an annotation to follow, an anchor, or neither."""
    if value is None:
        return

    from kenforma.drawing._abc import Annotation

    if isinstance(value, Annotation):
        _walk(value, faces, instances, letters, seen)
        return
    # A ViewPoint / ViewFace / ViewCircle: the three carry a view and a
    # geometry reference, and nothing else in an annotation does.
    geom_ref = getattr(value, 'geom_ref', None)
    if geom_ref is not None and getattr(value, 'view', None) is not None:
        _record(geom_ref, faces, instances)
        return
    # A DatumReference: a letter, which is a dependency on whatever face
    # the part declared under it. Resolved later, once the parts are known.
    letter = getattr(value, 'letter', None)
    if isinstance(letter, str) and letter:
        letters.add(letter)


def _record(geom_ref, faces: set, instances: set) -> None:
    """Reduce one geometry reference to ``(instance, face identifier)``.

    An edge is recorded as **its parent face**: the components a hash
    exposes are per face, and an edge moves exactly when its face does.
    """
    instance = getattr(geom_ref, 'instance', None)
    if instance is not None:
        instances.add(instance)
        for attribute in ('face', 'edge'):
            inner = getattr(geom_ref, attribute, None)
            if inner is not None:
                geom_ref = inner
                break

    parent = getattr(geom_ref, 'parent_face', None)
    if parent is not None:                       # a NamedEdge
        geom_ref = parent

    identifier = getattr(geom_ref, 'identifier', None)
    if identifier is not None:
        faces.add((instance, str(identifier)))


def drawing_relevance_hash(drawing: 'Drawing') -> str:
    """``'sha256:<hex>'`` over only what this drawing references.

    Store it beside the drawing; recompute it after a rebuild; a
    difference means *this sheet* is stale, where a difference in the
    part or assembly hash only means something somewhere changed.

    A referenced face that has stopped existing changes the digest, by
    its line being absent. That is deliberate and matches
    ``geometry_hash_components``, which includes faces of every status
    for the same reason: a face that became REMOVED is very much a
    change a drawing referencing it needs to see.
    """
    from kenforma.geometry import (
        assembly_hash_components,
        geometry_hash_components,
    )

    referenced = referenced_geometry(drawing)
    lines = [f'kenforma-drawing-relevance|v{RELEVANCE_HASH_VERSION}']

    wanted = referenced.face_identifiers
    for part in referenced.parts:
        components = geometry_hash_components(part)['faces']
        for identifier in sorted(wanted & set(components)):
            lines.append(f'face|{identifier}|{components[identifier]}')

    for assembly in referenced.assemblies:
        components = assembly_hash_components(assembly)['instances']
        for line in components:
            if line.split('|')[1] in referenced.instances:
                lines.append(line)

    digest = hashlib.sha256('\n'.join(lines).encode('utf-8')).hexdigest()
    return f'sha256:{digest}'


def is_relevant(drawing: 'Drawing', stored_hash: Optional[str]) -> bool:
    """Would this change have moved the sheet?

    ``None`` — nothing stored — is relevant: an unknown state is not a
    match, and treating it as one would let a sheet that has never been
    checked pass as current.
    """
    if stored_hash is None:
        return True
    return drawing_relevance_hash(drawing) != stored_hash
