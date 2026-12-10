"""
kenforma.collab._remote
=======================
``RemotePart`` — where a part lives when it is not in this repo.

The pin is written in the assembly file, not in a side-car lockfile, so
one file review shows which part moved and to what::

    bracket = RemotePart(
        url            = 'https://github.com/acme/brackets.git',
        path           = 'parts/l_bracket.kenforma',
        ref            = 'release',                   # required
        commit         = 'a3b2c918...',               # written by --update
        file_hash      = 'sha256:e4d5...',            # written by --update
        classification = 'UNCONTROLLED',              # written by --update
    )

``ref`` and ``commit`` are both kept on purpose. ``ref`` is intent
("follow the release branch"); ``commit`` is fact ("this is what we
built against"). Only ``kenforma pull --update`` moves ``commit``.

``ref`` has no default (Andrew, 2026-09-06): a pin whose intent is
unstated is not a dependency anyone can reason about later, and the
cost of stating it is one keyword argument.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, replace
from typing import Optional

from kenforma.collab._errors import RemotePartSpecError

#: Transports a pin may name. ``file://`` is first-class, not test-only
#: (Andrew, 2026-09-06): two repos on one machine is a real workflow,
#: the classification rules apply identically, and a scheme the tests
#: exercise but users cannot is where bugs hide.
ALLOWED_SCHEMES: tuple = ('https', 'ssh', 'file')

#: A full git object name. Pins record the resolved commit, never an
#: abbreviation: an abbreviation can become ambiguous as a repo grows.
_COMMIT_RE = re.compile(r'^[0-9a-f]{40}$')

_HASH_PREFIX = 'sha256:'


def source_file_hash(data: bytes) -> str:
    """The pin's content hash for a part's source bytes."""
    return f'{_HASH_PREFIX}{hashlib.sha256(data).hexdigest()}'


@dataclass(frozen=True)
class RemotePart:
    """A pinned reference to a ``.kenforma`` file in another repository.

    Attributes
    ----------
    url
        Clone URL. Scheme must be in ``ALLOWED_SCHEMES``.
    path
        Repo-relative path to the ``.kenforma`` file.
    ref
        Branch or tag this pin follows. Required.
    commit
        The resolved 40-hex commit. None until the first
        ``kenforma pull --update``.
    file_hash
        ``sha256:...`` of the source at ``commit``. Verified on every
        pull; a mismatch is an error, never an auto-correction.
    classification
        The classification recorded at pull time, as its
        ``Classification.value`` string. Re-verified against the cached
        file's header on every load (Andrew, 2026-09-06).
    geometry_hash
        ``sha256:...`` of the part's *evaluated geometry*
        (``kenforma.geometry.part_geometry_hash``, D1 §C4, built in
        round 9). Distinct from ``file_hash``, which hashes the source
        text: a reformat moves ``file_hash`` and not this one, and that
        is the whole point of having both.

        Still not computed *here*. Computing it means building the part,
        and pulling deliberately never executes a pulled file — that is
        a security property, not an oversight. It is verified at load
        time instead, by ``Assembly.insert``, which has the built Part
        in hand.
    name
        Optional instance name for the assembly. Advisory in C1.a/b.
    """

    url:            str
    path:           str
    ref:            str
    commit:         Optional[str] = None
    file_hash:      Optional[str] = None
    classification: Optional[str] = None
    geometry_hash:  Optional[str] = None
    name:           Optional[str] = None

    def __post_init__(self):
        validate_remote_part(self)

    @property
    def is_pinned(self) -> bool:
        """True when this pin names a specific commit."""
        return self.commit is not None

    @property
    def scheme(self) -> str:
        return self.url.split('://', 1)[0].lower()

    def resolved(
        self,
        *,
        commit: str,
        file_hash: str,
        classification: Optional[str] = None,
    ) -> 'RemotePart':
        """A copy of this pin with the pulled facts filled in."""
        return replace(
            self,
            commit         = commit,
            file_hash      = file_hash,
            classification = classification or self.classification,
        )

    def describe(self) -> str:
        """One line for CLI output: ``url@ref path (commit)``."""
        where = self.commit[:10] if self.commit else 'unpinned'
        return f'{self.url}@{self.ref} {self.path} ({where})'


def validate_remote_part(part: RemotePart) -> None:
    """Raise ``RemotePartSpecError`` if a pin cannot be acted on.

    Validation is deliberately mechanical — a URL scheme allowlist, a
    non-empty repo-relative path, a required ref, a well-formed commit
    and hash. It does not touch the network or the filesystem, so a
    malformed pin is reported before anything is fetched.
    """
    if not part.url or '://' not in part.url:
        raise RemotePartSpecError(
            f'RemotePart url must include a scheme, got {part.url!r}. '
            f'Expected one of: {", ".join(ALLOWED_SCHEMES)}.'
        )
    if part.scheme not in ALLOWED_SCHEMES:
        raise RemotePartSpecError(
            f'RemotePart url scheme {part.scheme!r} is not allowed. '
            f'Expected one of: {", ".join(ALLOWED_SCHEMES)}.'
        )
    if not part.path or part.path.startswith('/') or '..' in part.path.split('/'):
        raise RemotePartSpecError(
            f'RemotePart path must be a repo-relative path without "..", '
            f'got {part.path!r}.'
        )
    if not part.ref:
        raise RemotePartSpecError(
            'RemotePart requires an explicit ref — the branch or tag this '
            'pin follows. There is no default: a pin whose intent is '
            'unstated cannot be reasoned about when it moves.'
        )
    if part.commit is not None and not _COMMIT_RE.match(part.commit):
        raise RemotePartSpecError(
            f'RemotePart commit must be a full 40-character hex object '
            f'name, got {part.commit!r}.'
        )
    if part.file_hash is not None:
        if not part.file_hash.startswith(_HASH_PREFIX):
            raise RemotePartSpecError(
                f'RemotePart file_hash must start with {_HASH_PREFIX!r}, '
                f'got {part.file_hash!r}.'
            )
        digest = part.file_hash[len(_HASH_PREFIX):]
        if len(digest) != 64 or not re.match(r'^[0-9a-f]{64}$', digest):
            raise RemotePartSpecError(
                f'RemotePart file_hash is not a sha256 digest: '
                f'{part.file_hash!r}.'
            )
