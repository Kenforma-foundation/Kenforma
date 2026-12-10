"""
kenforma.collab._errors
=======================
Every way a cross-repo pull can refuse, as distinct types.

They are distinct because the caller's response differs: a malformed
pin is the user's file to fix, an uncached commit is a `kenforma pull`
away, a hash mismatch means the upstream history moved under a pin, and
an export-control refusal is not a thing to work around at all.
"""

from __future__ import annotations


class CollabError(RuntimeError):
    """Base for every collaboration failure."""


class RemotePartSpecError(CollabError, ValueError):
    """A ``RemotePart`` pin is missing a field or has an unusable value.

    Also a ``ValueError`` so ordinary argument-validation handling
    catches it.
    """


class RemotePartUnavailableError(CollabError):
    """The pinned commit is not in the local cache and nothing fetched it.

    The message always names the ``kenforma pull`` command that fixes
    it: resolving a part must never fetch on its own.
    """


class PinVerificationError(CollabError):
    """What was pulled does not match what the pin says.

    A content-hash mismatch (the upstream history moved under the pin,
    or the cache was edited) or a classification mismatch (the file's
    header no longer matches the classification recorded in the pin).
    Never auto-corrected: both mean a human has to look.
    """


class ControlledCacheRootError(CollabError):
    """The controlled cache root is not a safe place to write or purge.

    Empty-after-strip, relative, HOME or an ancestor of HOME, a
    filesystem or drive root, a symlink or junction, or a path outside
    the configured root. The named sentence is the refusal; nothing is
    deleted.
    """

    def __init__(self, configured, reason):
        self.configured = configured
        self.reason = reason
        super().__init__(
            f'KENFORMA_CONTROLLED_CACHE_DIR={configured!r} {reason}; '
            f'refusing to purge or write there. Nothing was removed.'
        )


class ControlledCacheUnconfiguredError(CollabError):
    """A controlled part was pulled with no controlled cache configured.

    Andrew's decision, 2026-09-06: controlled parts have no default
    cache location. An unset location is an error, not ``$HOME`` — a
    wrong default writes controlled data somewhere it should not be,
    and does it silently.
    """


class ControlledPullRefusedError(CollabError):
    """A controlled part was pulled somewhere it may not be pulled.

    Andrew's decision, 2026-09-06: ``kenforma pull`` refuses a
    controlled part when ``CI`` is set, unless a human has set the
    override on that runner. A developer's machine has been cleared to
    hold the data; a runner has not.
    """


class ClassificationBoundaryError(CollabError):
    """A controlled part was brought into an assembly not cleared for it.

    Phase C1.d. A part's classification travels with the part, and an
    assembly may only take a controlled part if it declares itself at
    least as controlled. Andrew's decision 1, 2026-09-06: **no flag
    override**. The only way through is the consuming assembly's own
    ``# Classification:`` header, which is a reviewable edit in the
    repo rather than a line of shell history.

    Distinct from :class:`ControlledPullRefusedError`, which is about
    *where* the pull is happening (a CI runner that has not been
    cleared), not about what it is being pulled into.
    """


class TransitivePullError(CollabError):
    """A recursive pull could not finish walking the pin graph.

    Phase C2.b. Two conditions, both about the shape of the graph
    rather than about any one part: a cycle, and a tree deeper than
    :data:`kenforma.collab.MAX_PULL_DEPTH`. The message carries the
    chain in both cases, because "there is a cycle" without the loop is
    a report nobody can act on.
    """


class GitCommandError(CollabError):
    """A git invocation failed, timed out, or was not usable.

    Unlike the drawing autocommit's soft failure, a failed pull is
    fatal: the user asked for a part and did not get one.
    """


class ProbeResidualError(CollabError):
    """The throwaway probe could not be removed after a pull.

    The probe at ``path`` may still hold the part's objects. Raised
    only on the success path: an in-flight refusal keeps its type and
    the cleanup failure is attached as a note.
    """

    def __init__(self, path, reason=None):
        self.path = path
        self.reason = reason
        message = (
            f'The probe at {path} could not be removed and may still '
            f"hold the part's objects."
        )
        if reason is not None:
            message = f'{message} ({reason})'
        super().__init__(message)


class StaleMirrorError(CollabError):
    """A stale uncontrolled mirror of a controlled repository remains."""

    def __init__(self, path):
        self.path = path
        super().__init__(
            f'a stale uncontrolled mirror of a controlled repository '
            f'is still at {path}'
        )
