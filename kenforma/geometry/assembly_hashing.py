"""
kenforma.geometry.assembly_hashing
===================================
The assembly geometry hash: what changed about *this arrangement of
these parts*.

``docs/phase-d6-assembly-drawing-design.md`` §5, and Andrew's Q2 answer
— **it gets its own field**, rather than reusing ``PartRef.geometry_hash``.
Reusing that field is less machinery; a separate one means a stale
drawing can say *why* it is stale, a part moved or a pose did, and the
error message is the product.

Why a part hash is not enough
-----------------------------
``part_geometry_hash`` answers "is this the same part", and it is
deliberately blind to placement:
``tests/test_geometry_hash.py::test_a_placement_is_not_geometry`` pins
one bracket at three poses hashing identically, and the starfighter's
four wings share one hash at four different S-foil angles. That is
correct — it is what makes the hash usable as a cross-repo pin.

It is also insufficient for an assembly sheet. Move ``S_FOIL_ANGLE``
from 0° to 45° and **every part hash is unchanged** while the drawing —
which is a picture of the relationship — is stale. So an assembly's
identity needs the poses and the mates as well as the parts.

The two properties that matter
------------------------------
Both are easy to get wrong in opposite directions, and both are tested:

* **A re-solve that reproduces the same poses must not move the hash.**
  The solver converges to floating-point noise, and a hash that moved on
  the last bit would report every rebuild as a change — which is a
  change-detector nobody reads. ``_SIGNIFICANT_DIGITS`` is what absorbs
  it, borrowed from the part hash so the two agree about what "the same
  number" means.
* **A pose change must move it.** A hash that misses the thing it exists
  to catch is worse than no hash at all, because it is trusted.

Canonical form
--------------
``part_geometry_hash``'s shape, one level up: a versioned header, one
line per component, instances in **insert order** and mates in
**declaration order** — reordering either is a different assembly, so
neither is sorted.
"""

from __future__ import annotations

import hashlib

from kenforma.geometry.hashing import (
    GeometryHashError,
    _num,
    part_geometry_hash,
)


#: Bump when the canonical form below changes, so a stored hash from an
#: older form compares unequal rather than appearing to match. Separate
#: from ``GEOMETRY_HASH_VERSION`` because the two forms change for
#: different reasons — a new mate kind moves this one and not that one.
ASSEMBLY_HASH_VERSION = 1


def assembly_geometry_hash(assembly) -> str:
    """``'sha256:<hex>'`` for an assembly: its parts, poses and mates.

    Raises :class:`GeometryHashError` when an instance holds no resolved
    part. Refusing rather than skipping, for the same reason the part
    hash refuses an unserializable parameter: a hash that quietly
    ignores a component stops detecting changes to it, and fails
    silently rather than loudly.
    """
    components = assembly_hash_components(assembly)

    lines = [f'kenforma-assembly-hash|v{ASSEMBLY_HASH_VERSION}']
    lines.extend(components['instances'])
    lines.extend(components['mates'])
    # Extra only when the assembly has inserts, so an old file's hash
    # (no subassemblies) is unchanged.
    lines.extend(components.get('subassemblies') or ())
    digest = hashlib.sha256('\n'.join(lines).encode('utf-8')).hexdigest()
    return f'sha256:{digest}'


def assembly_hash_components(assembly) -> dict:
    """``{'instances': [...], 'mates': [...], 'subassemblies': [...]}``.

    Exposed for the same reason ``geometry_hash_components`` is: **the
    drawing-relevant filter is a digest over a subset of these.** A
    sheet references some instances and not others, so relevance is
    selection rather than a second hashing scheme.

    ``subassemblies`` is empty when the assembly has none, so today's
    hashes stay put. An insert, a flexible toggle, a child-part edit,
    or flexible child motion adds a line and moves the digest. The
    source field is ``os.path.relpath`` to the parent assembly
    directory (posix), so a sibling ``../shared`` child stays
    relative and a checkout or machine move does not. An unsaved
    parent (``_base`` is ``'.'``) is relative to the working
    directory, so that digest follows cwd.
    """
    return {
        'instances': [_instance_line(i) for i in assembly.instances],
        'mates': [_mate_line(m) for m in getattr(assembly, 'mates', ())],
        'subassemblies': _subassembly_lines(assembly),
    }


def relative_assembly_source(source, assembly) -> str:
    """Child path relative to ``assembly._base``, posix.

    A sibling such as ``../shared/child.kenforma`` stays relative
    (``os.path.relpath``). A symlink whose target sits outside the
    parent folder, or a cross-drive path (``ValueError`` from
    ``os.path.relpath``), falls back to absolute. An unsaved parent
    (``_base`` is ``'.'``) is relative to the working directory, so
    the digest follows cwd.
    """
    import os
    from pathlib import Path

    if not source:
        return ''
    raw = Path(source)
    path = raw.resolve()
    base = getattr(assembly, '_base', None)
    if base is None:
        return path.as_posix()
    base_r = Path(base).resolve()
    if _symlink_outside_folder(raw, path, base_r):
        return path.as_posix()
    try:
        rel = os.path.relpath(os.fspath(path), os.fspath(base_r))
    except ValueError:
        return path.as_posix()
    return rel.replace(os.sep, '/')


def _symlink_outside_folder(raw, resolved, base) -> bool:
    """True when ``raw`` is a symlink whose target leaves ``base``."""
    try:
        if not raw.is_symlink():
            return False
    except OSError:
        return False
    try:
        resolved.relative_to(base)
    except ValueError:
        return True
    return False


def _subassembly_lines(assembly) -> list:
    lines = []
    for sub in getattr(assembly, 'subassemblies', ()) or ():
        transform = getattr(sub, 'transform', None)
        pose = (
            _pose(transform, where=f'subassembly {sub.name!r} pose')
            if transform is not None else ''
        )
        source_s = relative_assembly_source(
            getattr(sub, 'source_path', None), assembly,
        )
        lines.append('|'.join([
            'subassembly',
            str(getattr(sub, 'name', '')),
            source_s,
            'flexible' if getattr(sub, 'flexible', False) else 'rigid',
            pose,
        ]))
        child = getattr(sub, 'assembly', None)
        if child is None:
            continue
        # Recurse the child's own hash: parts, mates, poses, and
        # nested inserts. A child edit or flexible motion moves this.
        child_components = assembly_hash_components(child)
        lines.extend(child_components['instances'])
        lines.extend(child_components['mates'])
        lines.extend(child_components['subassemblies'])
    return lines


def _instance_line(instance) -> str:
    """``instance|<name>|<part hash>|<pose>``.

    The part hash rather than the part's own text, so an instance of a
    part whose geometry moved reads as changed here too — the two hashes
    compose rather than duplicating each other.
    """
    part = getattr(instance, 'part', None)
    if part is None:
        raise GeometryHashError(
            f'instance {getattr(instance, "name", "?")!r} has no resolved '
            f'part, so this assembly cannot be hashed. The run that built '
            f'it recorded why; fix that rather than hashing around it.')

    transform = instance.transform
    part_pose = getattr(part, '_pose', None)
    if part_pose is not None:
        import numpy as np
        T_pose = np.asarray(part_pose, dtype=float)
        if not np.array_equal(T_pose, np.eye(4)):
            transform = np.asarray(transform, dtype=float) @ T_pose
    parts = [
        'instance',
        str(instance.name),
        part_geometry_hash(part),
        _pose(transform, where=f'instance {instance.name!r} pose'),
    ]
    # Extra fields only when they differ from the authored default so
    # an old file's hash is unchanged.
    part_cfg = getattr(part, 'active_configuration', None)
    if part_cfg and part_cfg != 'Default':
        parts.append(f'config:{part_cfg}')
    if bool(getattr(instance, 'suppressed', False)):
        parts.append('suppressed')
    return '|'.join(parts)


def _pose(transform, *, where: str) -> str:
    """The 3×4 of a 4×4 that carries information, canonically.

    The bottom row of a rigid transform is ``0 0 0 1`` by construction
    and says nothing, so it is left out rather than hashed as a constant
    — twelve numbers, not sixteen.
    """
    return ','.join(
        _num(transform[row][col], where=f'{where}[{row}][{col}]')
        for row in range(3) for col in range(4)
    )


def _mate_line(mate) -> str:
    """``mate|<name>|<kind>|<a>|<b>|<offset>|<angle>[|<radius>]``.

    The mates are in the line-up because two assemblies with identical
    parts at identical poses can still be different designs: one holds
    its arrangement when a dimension changes and the other does not.
    That is the difference between a model and a snapshot of one.
    """
    kind = getattr(mate, 'kind', None)
    parts = [
        'mate',
        str(getattr(mate, 'name', '') or ''),
        getattr(kind, 'name', str(kind)),
        _entity(getattr(mate, 'entity_a', None), where='entity_a'),
        _entity(getattr(mate, 'entity_b', None), where='entity_b'),
        _num(getattr(mate, 'offset_si', 0.0) or 0.0, where='offset_si'),
        _num(getattr(mate, 'angle_rad', 0.0) or 0.0, where='angle_rad'),
    ]
    if bool(getattr(mate, 'suppressed', False)):
        parts.append('suppressed')
    # Extra only when the radius is authored. Zero is the default for
    # every non-tangent mate; including it would move every existing
    # assembly hash. A configuration that overrides radius to a
    # non-zero value is then visible in the digest.
    radius_si = float(getattr(mate, 'radius_si', 0.0) or 0.0)
    if abs(radius_si) > 0.0:
        parts.append(_num(radius_si, where='radius_si'))
    return '|'.join(parts)


def _entity(entity, *, where: str) -> str:
    """One end of a mate: which instance, which entity, and where on it.

    The local vectors are included, not just the names. A mate
    re-declared against a different point on the same face is a
    different constraint, and a hash that only read the names would call
    the two assemblies identical.
    """
    if entity is None:
        return 'none'

    instance = getattr(entity, 'instance', None)
    parts = [
        str(getattr(instance, 'name', '?')),
        str(getattr(entity, 'name', '?')),
    ]
    for attribute in ('normal_local', 'direction_local', 'point_local'):
        vector = getattr(entity, attribute, None)
        if vector is None:
            continue
        parts.append(attribute[0] + ':' + ','.join(
            _num(component, where=f'{where}.{attribute}')
            for component in vector))
    return '/'.join(parts)
