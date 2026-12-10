"""
kenforma.ui.alias_place
=======================
What a Name-this-face gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.alias_emit` turns it into a
``part.rename_face`` insertion. The viewport is an editor for
the file, so this is the payload, not a second model.

#857 wrote named-face ``.present_at`` from a right-click. The leftover:
the kernel already records ``Part.rename_face`` on a handle, the
examples write it by hand, and the Named faces panel only scratchpads
the live Part. Rename face… stays the session-only editor; this
writes the file.
"""

from __future__ import annotations

from dataclasses import dataclass

from kenforma.geometry.face import is_reserved_identifier, is_valid_alias

#: Stable 16c refusal — dialog accept and emit use this same string.
DUPLICATE_ALIAS = (
    'Alias {alias!r} is already written on {owner}. '
    'Pick a different alias, or clear that rename_face first.')

#: Owner used when ``taken`` is a bare name list.
DUPLICATE_ALIAS_OWNER = 'another face'


def duplicate_alias_message(alias: str, owner: str = '') -> str:
    """The one 16c refuse. ``owner`` is the face that already holds ``alias``."""
    face = (owner or '').strip() or DUPLICATE_ALIAS_OWNER
    return DUPLICATE_ALIAS.format(alias=alias, owner=face)


def taken_owners(taken) -> dict[str, str]:
    """``{alias: owning face}`` from a name list or an owner map.

    A mapping keeps the face. A bare name list uses
    :data:`DUPLICATE_ALIAS_OWNER` so the same format string still fills.
    """
    if isinstance(taken, dict):
        out: dict[str, str] = {}
        for alias, face in taken.items():
            name = str(alias).strip()
            if not name:
                continue
            owner = str(face).strip() if face is not None else ''
            out[name] = owner or DUPLICATE_ALIAS_OWNER
        return out
    return {
        str(name).strip(): DUPLICATE_ALIAS_OWNER
        for name in (taken or ())
        if str(name).strip()
    }


def suggest_alias(identifier: str) -> str:
    """CamelCase of the identifier segments, or ``''``.

    ``Box.top`` → ``BoxTop``; ``Boss1.top`` → ``Boss1Top``. A
    reserved or otherwise illegal result stays empty — the form
    then asks rather than inventing a second name.
    """
    text = (identifier or '').strip()
    if not text:
        return ''
    parts = []
    for chunk in text.replace('.', '_').split('_'):
        if chunk:
            parts.append(chunk[:1].upper() + chunk[1:])
    suggestion = ''.join(parts)
    return suggestion if is_valid_alias(suggestion) else ''


def normalize_alias(alias: str, *, taken=()) -> str:
    """A legal user alias, or raise.

    ``taken`` is aliases already used on other faces — a name
    list, or ``{alias: owning face}``. A hit raises
    :data:`DUPLICATE_ALIAS`.
    """
    text = (alias or '').strip()
    if not text:
        raise ValueError('Name this face needs an alias.')
    if is_reserved_identifier(text):
        raise ValueError(
            'Name this face alias must not look like a reserved '
            'identifier (extrude_0.top).')
    if not is_valid_alias(text):
        raise ValueError(
            'Name this face alias must start with a letter and '
            'contain only letters, digits, and underscores.')
    owners = taken_owners(taken)
    if text in owners:
        raise ValueError(duplicate_alias_message(text, owners[text]))
    return text


@dataclass(frozen=True)
class AliasPlacement:
    """A persisted face alias the user asked to write."""

    face: str
    alias: str = ''
    taken: tuple = ()

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Name this face needs a named face.')
        object.__setattr__(self, 'face', face)
        owners = taken_owners(self.taken)
        object.__setattr__(self, 'taken', tuple(owners))
        chosen = (self.alias or '').strip() or suggest_alias(face)
        object.__setattr__(
            self, 'alias', normalize_alias(chosen, taken=owners))
