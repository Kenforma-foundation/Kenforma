"""
kenforma.ui.alias_roles
=======================
Geometry-based unique role names for Name-this-face.

No Qt. The Name-this-face dialog (or a test) asks for a short
list; choosing one fills the alias field. The field itself still
defaults to CamelCase when the picked face's geometry is
ambiguous — :func:`kenforma.ui.alias_place.suggest_alias`.

Rank 17 / 16a. Kernel identifiers already carry a role suffix
(``Box.top``, ``Hole.wall``, ``Pad.side_0``). This module turns
that suffix — and an optional predicted surface kind — into a
SolidWorks-style label (``top``, ``bore``, ``side_N``) that is
free of every alias already used on another face.
"""

from __future__ import annotations

import re
from typing import Iterable

from kenforma.geometry.face import is_valid_alias
from kenforma.ui.alias_place import DUPLICATE_ALIAS_OWNER, suggest_alias


#: Planar cap / side suffixes the propagator already stamps.
_KEEP_SUFFIXES = frozenset({
    'top', 'bottom', 'front', 'back', 'left', 'right',
})

#: Cylindrical / through-cut suffixes. The friendlier role is ``bore``.
_BORE_SUFFIXES = frozenset({
    'bore', 'wall', 'wall_inner', 'wall_outer',
    'bolt_hole', 'counterbore',
})

_SIDE_RE = re.compile(r'^side_(\d+)$')
_WALL_INDEX_RE = re.compile(r'^wall_(\d+)$')
_LATERAL_RE = re.compile(r'^lateral_(\d+)$')

PLANAR_KINDS = frozenset({'plane', 'planar'})
CYLINDER_KINDS = frozenset({'cylinder', 'cylindrical'})

#: Give up rather than mint an unbounded ``side_N`` / ``top_N``.
_MAX_UNIQUE = 10_000


def identifier_role(identifier: str) -> str:
    """Last dotted segment of a named-face id, or the id itself."""
    text = (identifier or '').strip()
    if not text:
        return ''
    if '.' not in text:
        return text
    return text.rsplit('.', 1)[-1]


def _taken_set(taken: Iterable[str]) -> set[str]:
    return {
        str(name).strip()
        for name in (taken or ())
        if str(name).strip()
    }


def _dominant_axis(normal) -> str:
    """``+z`` / ``-x`` / … when one component dominates, else ``''``."""
    if normal is None:
        return ''
    try:
        x, y, z = (float(normal[0]), float(normal[1]), float(normal[2]))
    except (TypeError, ValueError, IndexError):
        return ''
    ax, ay, az = abs(x), abs(y), abs(z)
    biggest = max(ax, ay, az)
    if biggest <= 0.0:
        return ''
    if az == biggest and az >= 0.9 * biggest and az > ax and az > ay:
        return '+z' if z > 0.0 else '-z'
    if ax == biggest and ax >= 0.9 * biggest and ax > ay and ax > az:
        return '+x' if x > 0.0 else '-x'
    if ay == biggest and ay >= 0.9 * biggest and ay > ax and ay > az:
        return '+y' if y > 0.0 else '-y'
    return ''


def role_from_geometry(identifier: str, *,
                       kind: str = '',
                       normal=None) -> str:
    """SolidWorks-style role for ``identifier``, or ``''`` if ambiguous.

    Prefers the kernel suffix (``Box.top`` → ``top``, ``Hole.wall``
    → ``bore``, ``Pad.side_2`` → ``side_2``). A cylindrical kind
    with no usable suffix is ``bore``. A planar kind without a
    suffix needs a dominant normal (``+z`` → ``top``); otherwise
    the geometry is ambiguous and this returns ``''``.
    """
    suffix = identifier_role(identifier)
    kind_key = (kind or '').strip().lower()

    if _SIDE_RE.fullmatch(suffix):
        return suffix
    if suffix in _KEEP_SUFFIXES:
        return suffix
    if suffix in _BORE_SUFFIXES:
        return 'bore'

    wall = _WALL_INDEX_RE.fullmatch(suffix)
    if wall:
        if kind_key in CYLINDER_KINDS:
            return 'bore'
        return f'side_{int(wall.group(1))}'

    lateral = _LATERAL_RE.fullmatch(suffix)
    if lateral:
        if kind_key in CYLINDER_KINDS:
            return 'bore'
        return f'side_{int(lateral.group(1))}'

    if kind_key in CYLINDER_KINDS:
        return 'bore'
    if kind_key in PLANAR_KINDS:
        axis = _dominant_axis(normal)
        if axis == '+z':
            return 'top'
        if axis == '-z':
            return 'bottom'
        if axis in ('+x', '-x', '+y', '-y'):
            return 'side_0'
        return ''
    return ''


def unique_role(role: str, taken: Iterable[str] = ()) -> str:
    """``role`` if free, else the next unused sibling, else ``''``.

    ``side_N`` walks the index (``side_0`` taken → ``side_1``).
    Other roles append ``_2``, ``_3``, … (``top`` taken → ``top_2``).
    A name that is not a legal alias is dropped rather than rewritten
    into something the form would then refuse.
    """
    text = (role or '').strip()
    if not text or not is_valid_alias(text):
        return ''
    used = _taken_set(taken)
    side = _SIDE_RE.fullmatch(text)
    if side:
        n = int(side.group(1))
        for _ in range(_MAX_UNIQUE):
            candidate = f'side_{n}'
            if candidate not in used and is_valid_alias(candidate):
                return candidate
            n += 1
        return ''
    if text not in used:
        return text
    for n in range(2, _MAX_UNIQUE + 2):
        candidate = f'{text}_{n}'
        if candidate not in used and is_valid_alias(candidate):
            return candidate
    return ''


def suggest_role_aliases(identifier: str, *,
                         taken: Iterable[str] = (),
                         kind: str = '',
                         normal=None) -> tuple[str, ...]:
    """Unique role chips for the picked face.

    Empty when geometry is ambiguous — the dialog then keeps the
    CamelCase default from :func:`suggest_alias`.
    """
    role = role_from_geometry(identifier, kind=kind, normal=normal)
    unique = unique_role(role, taken)
    if not unique:
        return ()
    return (unique,)


def default_alias(identifier: str, *,
                  taken: Iterable[str] = (),
                  kind: str = '',
                  normal=None) -> str:
    """Field default: unique role, or CamelCase when geometry is ambiguous."""
    roles = suggest_role_aliases(
        identifier, taken=taken, kind=kind, normal=normal)
    if roles:
        return roles[0]
    return suggest_alias(identifier)


def written_alias_owners(source: str, *, except_face: str = '') -> dict[str, str]:
    """``{alias: face}`` already written as ``rename_face`` / ``.rename``."""
    from kenforma.ui.alias_emit import named_faces
    from kenforma.ui.picking import Refusal
    from kenforma.ui.sketch_emit import _parse, _part_name

    tree = _parse(source or '')
    if isinstance(tree, Refusal):
        return {}
    part = _part_name(tree)
    if part is None:
        return {}
    skip = (except_face or '').strip()
    return {
        alias: face
        for face, alias in named_faces(tree, part).items()
        if face != skip and alias
    }


def written_aliases(source: str, *, except_face: str = '') -> tuple[str, ...]:
    """Aliases already written as ``rename_face`` / ``.rename`` in ``source``."""
    return tuple(written_alias_owners(source, except_face=except_face))


def taken_face_owners(identifier: str = '', *,
                      rows=(),
                      aliases: Iterable[str] = (),
                      source: str = '') -> dict[str, str]:
    """``{alias: owning face}`` for faces other than ``identifier``.

    ``rows`` are Named-faces panel records (``.identifier`` / ``.alias``).
    ``aliases`` is an explicit name list (owner falls back to
    :data:`~kenforma.ui.alias_place.DUPLICATE_ALIAS_OWNER`). ``source``
    adds written ``rename_face`` aliases. Identifiers themselves are
    not aliases (they contain dots) and do not occupy a role name.
    """
    owners: dict[str, str] = {}
    skip = (identifier or '').strip()
    for row in rows or ():
        ident = (getattr(row, 'identifier', '') or '').strip()
        if ident == skip:
            continue
        alias = (getattr(row, 'alias', '') or '').strip()
        if alias:
            owners.setdefault(alias, ident)
    for name in aliases or ():
        text = str(name).strip()
        if text:
            owners.setdefault(text, DUPLICATE_ALIAS_OWNER)
    if source:
        for alias, face in written_alias_owners(
                source, except_face=skip).items():
            owners.setdefault(alias, face)
    return owners


def taken_face_names(identifier: str = '', *,
                     rows=(),
                     aliases: Iterable[str] = (),
                     source: str = '') -> tuple[str, ...]:
    """Aliases already used on faces other than ``identifier``.

    ``rows`` are Named-faces panel records (``.identifier`` / ``.alias``).
    ``aliases`` is an explicit list. ``source`` adds written
    ``rename_face`` aliases. Identifiers themselves are not aliases
    (they contain dots) and do not occupy a role name.
    """
    return tuple(sorted(taken_face_owners(
        identifier, rows=rows, aliases=aliases, source=source)))
