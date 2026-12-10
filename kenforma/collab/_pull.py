"""
kenforma.collab._pull
=====================
The pull operation, and the ``kenforma pull`` subcommand.

    kenforma pull <assembly.kenforma>            fetch every pin, and the
                                                 pins inside what it pulls
    kenforma pull <assembly.kenforma> --no-recursive
                                                 one level only
    kenforma pull <assembly.kenforma> --update   move pins to the ref tip
    kenforma pull <assembly.kenforma> --status   report, fetch nothing
    kenforma pull <assembly.kenforma> --record-geometry
                                                 record what each pin builds
    kenforma pull <assembly.kenforma> --record-geometry --rerecord
                                                 accept a changed shape
    kenforma pull --purge-controlled             empty the controlled cache

The order of steps is the export-control-relevant part. A part's source
is read out of git **into memory**, classified there, and only then
offered to the cache, which decides where — or whether — it may be
written.

That was not enough on its own, and round nine is why. Reading a file
out of git means fetching it, and a fetch writes objects — into a
mirror whose location is chosen before anyone knows what the file is.
So first contact with a commit now happens in a throwaway probe outside
the ordinary cache, and its objects are installed into the root the
classification chooses, or removed with the probe if the pull is
refused. A remote already known to serve controlled parts skips the
probe: its mirror is under the controlled root, which is where the
probe would have put it anyway. See :func:`_obtain`.

Verification is not optional and never auto-corrects:

* the content hash must match the pin whenever the commit is unchanged,
  because a changed file at an unchanged commit means the upstream
  history moved under the pin;
* the classification recorded in the pin must match the header of what
  was actually pulled (Andrew's decision, 2026-09-06), because a pin
  that says UNCONTROLLED for a file that now says otherwise is exactly
  the failure the whole boundary rule exists to catch.

Resolving a pulled part at *run* time — the cache read, the same
classification re-check on load, and ``Assembly.insert`` — is C1.c and
lives in the runner.

**``--record-geometry`` is the one subcommand here that executes
anything**, and it says so in its help. Every other path parses,
because a file that references unpulled parts is exactly the file that
cannot be run. This one has the opposite requirement: a pin's
``geometry_hash`` is the hash of the *evaluated* part, so nothing can
record it without building, which is why the field shipped with C1 and
stayed empty. It builds each pinned part **on its own, out of the
cache**, rather than through the assembly that names it — the same
number by the same route ``Assembly.insert`` takes, and the only route
that still works when the recorded hash is the thing being replaced.
Nothing is recorded for a part that did not build: a hash from a build
that did not finish is worse than no hash.

Phase C1.d added one step to the order above: after the classification
is known and before anything is written, the consuming assembly's own
declared classification has to be at least as controlled. See
``kenforma/collab/_boundary.py`` for the rule and the ``into`` argument
of :func:`pull_part` for how it arrives here. ``--purge-controlled``,
the other half of C1.d, is in ``kenforma/collab/_purge.py``; it takes no
assembly, because it is about the cache rather than about any one file.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from kenforma.collab import _cache, _git
from kenforma.collab._boundary import check_classification_boundary
from kenforma.collab._errors import (
    CollabError,
    ControlledCacheRootError,
    PinVerificationError,
    ProbeResidualError,
    RemotePartSpecError,
    RemotePartUnavailableError,
    StaleMirrorError,
    TransitivePullError,
)
from kenforma.collab._pins import parse_pins, rewrite_pins
from kenforma.collab._remote import RemotePart, source_file_hash


@dataclass
class PullResult:
    """What one pin resolved to."""

    part:           RemotePart      # the pin, updated when --update moved it
    commit:         str
    file_hash:      str
    classification: str
    cached_path:    Path
    fetched:        bool            # did this touch the network?
    updated:        bool            # did the pin move?
    #: Pins found *inside* the pulled file — phase C2's subject. Read
    #: statically from the fetched bytes; the file is never executed
    #: here. Empty for a part file, which is almost every pull.
    nested:         tuple = ()
    #: How far from the file the user named. 0 for a pin written in
    #: their own assembly, 1 for one found inside what that pulled, and
    #: so on. Presentation only — the walk carries its own depth.
    depth:          int = 0
    #: Set when the pulled file carries something shaped like a pin that
    #: cannot be read. Distinguished from "no pins" because the two lead
    #: somewhere different: one is a normal part, the other is a pin
    #: nobody can act on.
    nested_unreadable: Optional[str] = None

    def describe(self) -> str:
        state = 'updated' if self.updated else ('fetched' if self.fetched
                                                else 'cached')
        return (f'{self.part.url}@{self.part.ref} {self.part.path} '
                f'→ {self.commit[:10]} [{self.classification}] ({state})')


def pull_part(
    part: RemotePart,
    *,
    update: bool = False,
    timeout: float = _git.DEFAULT_TIMEOUT,
    into=None,
) -> PullResult:
    """Fetch, verify and cache one ``RemotePart``.

    Parameters
    ----------
    into : Classification or None
        What the consuming assembly *declares for itself*, when there is
        one. Supplied, phase C1.d's boundary rule runs before anything
        touches the disk, so a refused pull leaves no extracted file
        behind. ``None`` means no assembly context — the caller is
        fetching a part, not putting it into anything.

        Every user-facing path supplies it: ``pull_assembly`` reads the
        assembly file's header, and ``Assembly.insert`` re-checks the
        same rule at load time against the bytes in the cache. That
        second check is the load-bearing one, because it fires however
        the cache was filled; this one is the early, cheaper refusal.

    Raises
    ------
    GitCommandError
        git failed, timed out, or is not installed.
    RemotePartUnavailableError
        The pinned commit is not reachable from the pin's ref.
    PinVerificationError
        The content or the classification does not match the pin.
    ControlledPullRefusedError, ControlledCacheUnconfiguredError
        Export-control policy refuses this pull here.
    ClassificationBoundaryError
        ``into`` names an assembly that may not hold this part.
    """
    from kenforma.runner import detect_classification

    commit, data, fetched, probe = _obtain(part, update=update,
                                           timeout=timeout)
    try:
        digest = source_file_hash(data)
        source = data.decode('utf-8', errors='replace')
        classification = detect_classification(source)
        value = classification.value

        same_commit = part.commit == commit
        if same_commit and part.file_hash and part.file_hash != digest:
            raise PinVerificationError(
                f'{part.path} at commit {commit[:10]} does not match its '
                f'pin.\n'
                f'  pinned: {part.file_hash}\n'
                f'  actual: {digest}\n'
                f'The same commit cannot have two contents: the upstream '
                f'history was rewritten, or the pin was edited by hand. Not '
                f'auto-corrected — someone has to look.'
            )
        if same_commit and part.classification and part.classification != value:
            raise PinVerificationError(
                f'{part.path} at commit {commit[:10]} is classified {value}, '
                f'but its pin records {part.classification}. A classification '
                f'that changes under a pin is never a formatting nit; resolve '
                f'it before pulling again.'
            )

        description = f'{part.path} from {part.url}@{part.ref}'

        # What a remote serves decides where its objects may live, so
        # record it before anything is installed. Escalates only: a
        # repository that has served one controlled part is a controlled
        # repository, mixed contents and all.
        _cache.record_repo_classification(part.url, classification)

        # C1.d, before the write: a part the consuming assembly may not
        # hold must not land on this disk at all.
        #
        # `into is None` means no assembly was named, and the check is
        # skipped rather than run against a guessed UNCONTROLLED. The two
        # are different questions: `resolve_write_root` below already
        # decides *where* a controlled part may live (and refuses on a CI
        # runner), while the boundary is about what may *hold* it, which is
        # a property of an assembly. Fetching a part into the operator's own
        # vault composes it with nothing. Every path where composition
        # actually happens names the assembly: `pull_assembly` passes the
        # file's declared header, and `Assembly.insert` re-runs the same
        # rule at load time against the bytes in the cache — that one is the
        # load-bearing gate, because it fires however the cache was filled.
        if into is not None:
            check_classification_boundary(
                classification, into, part_description=description,
            )

        write_root = _cache.resolve_write_root(
            classification, part_description=description,
        )

        # Both refusals above happen before this line, so a refused pull
        # installs nothing: the probe holding the objects is removed in
        # `except BaseException` and the remote's mirror is never created.
        _install_probe(part.url, commit, probe, write_root, timeout=timeout)

        target = _cache.part_cache_path(commit, part.path, root=write_root)
        controlled = _cache.is_controlled(classification)
        _write_cached(target, data, controlled=controlled)

        resolved = part.resolved(
            commit=commit, file_hash=digest, classification=value,
        )
        _record_in_index(resolved, write_root, target, fetched=fetched)

        nested, unreadable = _nested_pins(source, description)
        result = PullResult(
            part           = resolved,
            commit         = commit,
            file_hash      = digest,
            classification = value,
            cached_path    = target,
            fetched        = fetched,
            updated        = update and part.commit != commit,
            nested         = nested,
            nested_unreadable = unreadable,
        )
    except BaseException as in_flight:
        if probe is not None:
            try:
                _cache.remove_tree(probe)
            except OSError as cleanup:
                in_flight.add_note(
                    f'also failed to remove probe {probe}: {cleanup}'
                )
        raise
    else:
        if probe is not None:
            try:
                _cache.remove_tree(probe)
            except OSError as cleanup:
                raise ProbeResidualError(probe, cleanup) from cleanup
        return result


def _nested_pins(source: str, description: str) -> tuple:
    """Pins the pulled file carries of its own — C2.a.

    Returns ``(pins, unreadable)``. Statically read, exactly as the
    local assembly's pins are: the pulled file is not executed here and
    must not be, since the reason to look is that it may reference parts
    that are not on this machine.

    **It reports; it does not refuse.** A refusal would be the obvious
    move and would be wrong: pinning the nested parts in your own
    assembly *does* work today (measured — it fills the cache the
    sub-assembly then reads), so refusing the pull would break the one
    workaround people have. What was wrong was never that the pull
    happened; it was that it claimed success on a tree that could not
    build. See ``docs/phase-c2-transitive-pulls-design.md`` §1.
    """
    try:
        return tuple(record.part for record in parse_pins(
            source, filename=description,
        )), None
    except RemotePartSpecError as e:
        # A pulled file whose own pin is malformed. Not this pull's
        # failure — the file is still cached and still valid Python —
        # but the reader has to know the tree could not be surveyed.
        return (), str(e)


#: How deep a recursive pull will walk before refusing.
#:
#: Not a principled number, and it is not pretending to be one: an
#: unbounded walk over other people's repositories should have a limit
#: somebody chose. A cross-repository assembly tree deeper than this is
#: a thing to look at rather than to serve. **Andrew's §5 question 2 may
#: replace it**; it is one constant either way.
MAX_PULL_DEPTH: int = 8


def _describe_chain(chain) -> str:
    """A pin chain, one indented line per hop."""
    return '\n'.join(
        f'{"  " * (i + 1)}→ {pin.url}@{pin.ref} {pin.path}'
        + (f' ({pin.commit[:10]})' if pin.commit else ' (unpinned)')
        for i, pin in enumerate(chain)
    )


def _pull_nested(owner, *, timeout, seen, chain, into_enum):
    """Pull what ``owner``'s file pins, depth first — C2.b.

    ``seen`` maps a pin key to the result that fetched it, so a diamond
    — two parts pinning the same third — costs one fetch rather than
    two. ``chain`` is the path from the user's own file to here, used
    for the cycle guard and for every error message.

    **Nested pins are never updated.** ``pull_part(update=True)`` moves
    a pin to the tip of its ref, and a nested pin is not ours to move:
    the sub-assembly references one specific commit, and fetching a
    different one would fill the cache with a part that assembly does
    not use. Only the pins in the user's own file move, and only when
    they ask.

    ``into_enum`` is the classification of the file that *declares*
    these pins, not of the assembly the user typed — design §2.2. Every
    edge checked against its own declarer gives the most restrictive
    level along a path, which is the property C1.d wanted.
    """
    from kenforma.runner import Classification

    results = []
    for pin in owner.nested:
        key = _pin_key(pin)
        hop = chain + [pin]
        # `chain` starts at the pin in the user's own file, so the hop's
        # length is one more than how far this pin is from them.
        depth = len(hop) - 1

        if any(_pin_key(seen_pin) == key for seen_pin in chain):
            raise TransitivePullError(
                f'a pin cycle: {pin.path} is reached from itself.\n'
                f'{_describe_chain(hop)}\n'
                f'Nothing can resolve this — each file would have to '
                f'exist before the one it names.'
            )

        if key in seen:
            # A diamond, not a cycle: fetched once, but the boundary is
            # still a property of *this* edge, so it is checked again
            # rather than inherited from whoever got here first.
            earlier = seen[key]
            check_classification_boundary(
                Classification(earlier.classification), into_enum,
                part_description=f'{pin.path} from {pin.url}@{pin.ref}',
            )
            continue

        if depth > MAX_PULL_DEPTH:
            raise TransitivePullError(
                f'this pin graph is deeper than {MAX_PULL_DEPTH} levels, '
                f'which is as far as a pull will walk:\n'
                f'{_describe_chain(hop)}'
            )

        child = pull_part(pin, update=False, timeout=timeout, into=into_enum)
        child.depth = depth
        seen[key] = child
        results.append(child)
        results.extend(_pull_nested(
            child, timeout=timeout, seen=seen, chain=hop,
            into_enum=Classification(child.classification),
        ))
    return results


def uncovered_nested_pins(results) -> list:
    """The nested pins nothing has put in the cache.

    Returns ``[(owner, pin), ...]``. This is the exact set that makes a
    pull incomplete: a nested pin already resolvable is one the run will
    find (the sub-assembly reads the same cache), and one that is not is
    a build that will fail, one layer down, naming a file the user never
    wrote.

    An unpinned nested pin — no commit — is always uncovered: there is
    nothing to resolve it to. It arrives as ``RemotePartSpecError``
    rather than the two "not there" errors, which is why all three are
    caught: this function answers "will the run find it", and every way
    of not finding it is the same answer.
    """
    uncovered = []
    for result in results:
        for pin in result.nested:
            try:
                resolve_cached_part(pin)
            except (RemotePartUnavailableError, PinVerificationError,
                    RemotePartSpecError):
                uncovered.append((result, pin))
    return uncovered


# ── Getting the bytes without deciding where they live ────────────────────────

def _obtain(part: RemotePart, *, update: bool, timeout: float):
    """Read the pinned file, without writing objects anywhere yet.

    Returns ``(commit, data, fetched, probe)``. ``probe`` is a scratch
    directory the caller must remove and, if the pull proceeds, install
    from; ``None`` when the mirror already had everything and no fetch
    happened.

    Two paths, and the split is the whole point of this change:

    * **The mirror already has it.** A repeat pull, or one whose commit
      was fetched earlier. The blob is read with lazy fetching forbidden,
      so nothing is written and nothing reaches the network — which is
      what makes `kenforma pull` offline and instant the second time.

    * **Anything else needs the network,** and a fetch writes objects.
      Where they may be written depends on a classification that is
      inside the file we have not read yet, so the fetch goes into a
      throwaway mirror instead. The caller classifies from there and
      installs the objects into the root that answer chooses — or
      removes them, if the answer is that this pull may not happen.

    A repository already known controlled skips the probe: its mirror is
    under the controlled root, so fetching into it directly is exactly
    the thing the probe exists to arrange.
    """
    known = _cache.repo_classification(part.url)
    if known is not None and _cache.is_controlled(known):
        root = _cache.resolve_write_root(
            known, part_description=f'{part.path} from {part.url}@{part.ref}',
        )
        mirror = _cache.mirror_dir(part.url, root=root)
        _git.ensure_mirror(part.url, mirror, timeout=timeout)
        commit, fetched = _resolve_commit(part, mirror, update=update,
                                          timeout=timeout)
        return commit, _git.read_blob(mirror, commit, part.path,
                                      timeout=timeout), fetched, None

    mirror = _cache.existing_mirror(part.url)
    if mirror is not None and not update and part.is_pinned:
        if (_git.has_commit(mirror, part.commit, timeout=timeout)
                and _git.have_blob(mirror, part.commit, part.path,
                                   timeout=timeout)):
            data = _git.read_blob(mirror, part.commit, part.path,
                                  timeout=timeout, no_lazy_fetch=True)
            return part.commit, data, False, None

    probe = _cache.probe_dir()
    try:
        scratch = probe / 'mirror'
        _git.ensure_mirror(part.url, scratch, timeout=timeout)
        commit, _ = _resolve_commit(part, scratch, update=update,
                                    timeout=timeout)
        data = _git.read_blob(scratch, commit, part.path, timeout=timeout)
    except BaseException as exc:
        try:
            _cache.remove_tree(probe)
        except OSError as cleanup:
            exc.add_note(f'also failed to remove probe {probe}: {cleanup}')
        raise
    return commit, data, True, probe


def _resolve_commit(part: RemotePart, mirror: Path, *, update: bool,
                    timeout: float):
    """The commit this pull is for, fetching if it is not already here."""
    if update or not part.is_pinned:
        return _git.fetch_ref(mirror, part.ref, timeout=timeout), True

    commit = part.commit
    if _git.has_commit(mirror, commit, timeout=timeout):
        return commit, False
    _git.fetch_ref(mirror, part.ref, timeout=timeout)
    if not _git.has_commit(mirror, commit, timeout=timeout):
        raise RemotePartUnavailableError(
            f'commit {commit[:10]} for {part.path} is not reachable '
            f'from {part.url}@{part.ref}. The pin may name a commit '
            f'that was rewritten or never pushed; `kenforma pull '
            f'--update` would move the pin to the tip of '
            f'{part.ref!r}, which is a decision, not a repair.'
        )
    return commit, True


def _install_probe(url: str, commit: str, probe: Optional[Path],
                   write_root: Path, *, timeout: float) -> None:
    """Move a probe's objects into the mirror the classification chose.

    Nothing to do when there was no probe — the mirror already held
    everything, and it is already in the right root.

    When a repository has just been found controlled and an uncontrolled
    mirror of it exists from before this rule, that old mirror is
    removed rather than fetched into. It holds objects of a repository
    now known to be controlled, and leaving it is the exact defect this
    change exists to close.
    """
    if probe is None:
        return
    destination = _cache.mirror_dir(url, root=write_root)
    _git.ensure_mirror(url, destination, timeout=timeout)
    _git.transplant(probe / 'mirror', destination, commit, timeout=timeout)

    stale = _cache.mirror_dir(url, root=_cache.cache_root())
    if stale != destination and stale.exists():
        try:
            _cache.remove_tree(stale)
        except OSError as exc:
            raise StaleMirrorError(stale) from exc


def _write_cached(target: Path, data: bytes, *, controlled: bool) -> None:
    """Write the extracted source, tightening permissions when controlled.

    The 0700 on a controlled part's directories is hygiene, not a
    security boundary, and the design doc says so out loud: it keeps a
    controlled part out of a careless `ls`, and claims nothing more.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    if controlled:
        for directory in (target.parent, target.parent.parent):
            try:
                directory.chmod(0o700)
            except OSError:
                pass        # a filesystem without POSIX modes; not fatal
    target.write_bytes(data)
    if controlled:
        try:
            target.chmod(0o600)
        except OSError:
            pass


def _record_in_index(
    part: RemotePart, root: Path, target: Path, *, fetched: bool,
) -> None:
    """Note what was pulled, for `--status` and for humans reading the cache."""
    index = _cache.read_index(root)
    entries = index.setdefault('parts', {})
    entries[f'{part.url}#{part.path}'] = {
        'url':            part.url,
        'path':           part.path,
        'ref':            part.ref,
        'commit':         part.commit,
        'file_hash':      part.file_hash,
        'classification': part.classification,
        'cached_path':    str(target),
        'last_pull':      datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'last_fetch':     fetched,
    }
    _cache.write_index(index, root)


def resolve_cached_part(part: RemotePart, *, verify: bool = True) -> Path:
    """The cached source path for a pinned part. Reads; never fetches.

    This is the hook the runner needs for C1.c: ``Assembly.insert``
    calls it for a ``RemotePart`` and then continues down its existing
    path with the returned file. It deliberately cannot reach the
    network — resolving a part at run time must never be a surprise
    fetch, so an uncached pin is an error that names the command.

    With ``verify`` (the default) the cached file is re-checked against
    its pin on every load: the content hash, and the classification
    recorded in the pin. That is Andrew's decision 5 — the pull-time
    check catches what upstream did, and this one catches a hand-edited
    or tampered cache, which is the only copy the runner ever reads.

    Raises
    ------
    RemotePartSpecError
        The pin names no commit, so there is nothing to resolve.
    RemotePartUnavailableError
        Nothing has pulled this commit yet.
    PinVerificationError
        The cached file does not match its pin.
    """
    from kenforma.runner import detect_classification

    if not part.is_pinned:
        raise RemotePartSpecError(
            f'{part.path} from {part.url}@{part.ref} has no commit pinned. '
            f'Run `kenforma pull <assembly> --update` to resolve it.'
        )

    for root in (_cache.cache_root(), _cache.controlled_cache_root()):
        if root is None:
            continue
        candidate = _cache.part_cache_path(part.commit, part.path, root=root)
        if candidate.is_file():
            break
    else:
        raise RemotePartUnavailableError(
            f'{part.path} at commit {part.commit[:10]} is not in the local '
            f'cache. Run `kenforma pull <assembly>` to fetch it; resolving '
            f'a part never fetches on its own.'
        )

    if verify:
        data = candidate.read_bytes()
        digest = source_file_hash(data)
        if part.file_hash and digest != part.file_hash:
            raise PinVerificationError(
                f'the cached copy of {part.path} does not match its pin.\n'
                f'  pinned: {part.file_hash}\n'
                f'  cached: {digest}\n'
                f'Delete it and pull again; a cache that disagrees with a '
                f'pin is not something to build against.'
            )
        actual = detect_classification(data.decode('utf-8', errors='replace'))
        if part.classification and actual.value != part.classification:
            raise PinVerificationError(
                f'the cached copy of {part.path} is classified '
                f'{actual.value}, but its pin records '
                f'{part.classification}. Re-verified on every load, '
                f'because the cache is the only copy the runner reads.'
            )

    return candidate


# ── Whole-file operations ─────────────────────────────────────────────────────

def pull_assembly(
    path,
    *,
    update: bool = False,
    timeout: float = _git.DEFAULT_TIMEOUT,
    recursive: bool = True,
) -> list:
    """Pull every pin in an assembly file; rewrite the pins when updating.

    The file is parsed, never executed: it may reference parts that have
    not been pulled yet, which is precisely when running it fails.

    The assembly's own ``# Classification:`` header is read from that
    same text and carried into every pull, so phase C1.d's boundary rule
    refuses a controlled part before it is written (see ``into`` on
    :func:`pull_part`). Its *declared* header, not anything derived from
    what it inserts: an assembly earns a controlled part by saying so.

    ``recursive`` follows the pins inside what was pulled — C2.b, and
    **on by default** since Andrew's answer to §5 question 1
    (2026-09-09). The reason it is the default is that the alternative
    was: a pull that reports success on a tree that cannot be built.
    Fetching from a repository the assembly does not name is a real
    cost, and the answer to it is that the pull says which
    repositories those were, not that it quietly leaves the tree
    broken.

    ``recursive=False`` is ``--no-recursive``, and gives C2.a's
    behaviour: the nested pins are read and reported, and nothing extra
    is fetched.
    """
    from kenforma.runner import detect_classification

    source_path = Path(path)
    source = source_path.read_text(encoding='utf-8')
    records = parse_pins(source, filename=str(source_path))
    declared = detect_classification(source)

    results = []
    updates: dict = {}
    seen: dict = {}
    for index, record in enumerate(records):
        result = pull_part(record.part, update=update, timeout=timeout,
                           into=declared)
        seen[_pin_key(result.part)] = result
        results.append(result)
        if recursive:
            from kenforma.runner import Classification

            results.extend(_pull_nested(
                result, timeout=timeout, seen=seen, chain=[result.part],
                into_enum=Classification(result.classification),
            ))
        if update:
            updates[index] = {
                'commit':         result.commit,
                'file_hash':      result.file_hash,
                'classification': result.classification,
            }

    if updates:
        rewritten = rewrite_pins(source, updates, filename=str(source_path))
        if rewritten != source:
            source_path.write_text(rewritten, encoding='utf-8')

    return results


@dataclass
class GeometryPinRow:
    """What ``--record-geometry`` did, or did not do, with one pin."""

    line:     int
    part:     RemotePart
    observed: Optional[str] = None
    #: 'recorded', 're-recorded', 'already recorded', or 'unreadable'.
    action:   str = 'unreadable'
    #: Why the part could not be hashed, when ``action`` says so.
    problem:  Optional[str] = None

    @property
    def ok(self) -> bool:
        return self.action != 'unreadable'

    def describe(self) -> str:
        if self.action == 'recorded':
            return f'line {self.line}: {self.part.path} ← {self.observed}'
        if self.action == 're-recorded':
            return (f'line {self.line}: {self.part.path} '
                    f'{self.part.geometry_hash} → {self.observed} '
                    f'(shape changed, accepted)')
        if self.action == 'already recorded':
            return (f'line {self.line}: {self.part.path} '
                    f'already records its geometry')
        return f'line {self.line}: {self.part.path} — {self.problem}'


def _pin_key(part: RemotePart) -> tuple:
    """What identifies a pin across the parse and the run.

    The commit is in the key because two pins on the same path at
    different commits are two different parts, and recording one's hash
    against the other would be worse than recording nothing.
    """
    return (part.url, part.path, part.ref, part.commit)


def hash_pinned_part(part: RemotePart) -> tuple:
    """Build one pinned part out of the cache and hash its geometry.

    Returns ``(hash, problem)``, exactly one of which is None.

    **The part file is run on its own, not through the assembly that
    names it.** ``Assembly.insert`` hashes ``KenformaRunner().run(the
    cached file).part``, so this is the same number by the same route —
    and taking it here rather than from a whole-assembly build is what
    makes re-recording possible at all. Going through the assembly
    means going through ``_verify_geometry_pin``, which raises on
    precisely the stale pin the user is trying to correct: the recorded
    hash blocks the command that exists to replace it.

    It executes the pulled part, which is the same code
    ``kenforma run`` on the assembly executes and no more.
    """
    from kenforma.geometry import part_geometry_hash
    from kenforma.runner import KenformaRunner

    try:
        cached = resolve_cached_part(part)
    except RemotePartUnavailableError as e:
        return None, f'not in the cache ({e}); run `kenforma pull` first'
    result = KenformaRunner().run(str(cached))
    if result.exception or result.errors or result.part is None:
        detail = result.exception or (result.errors or ['it built no part'])[0]
        return None, f'did not build: {str(detail).splitlines()[-1]}'
    return part_geometry_hash(result.part), None


def observed_geometry_hashes(path) -> dict:
    """Hash every pinned part this file names, out of the cache.

    Returns ``{pin key: 'sha256:...'}``, omitting any pin that could
    not be read — :func:`record_geometry_pins` reports those by name,
    which is the layer that has somewhere to say it.

    Reads the pins statically and builds each part on its own, so a
    stale hash, a broken assembly, or a pin the assembly never inserts
    are all still recordable. What it cannot do without is the cache.
    """
    source_path = Path(path)
    source = source_path.read_text(encoding='utf-8')
    observed = {}
    for record in parse_pins(source, filename=str(source_path)):
        digest, _problem = hash_pinned_part(record.part)
        if digest is not None:
            observed[_pin_key(record.part)] = digest
    return observed


def record_geometry_pins(path, *, write: bool = True,
                         rerecord: bool = False) -> list:
    """Write each pin's observed ``geometry_hash`` into the file.

    Fills the field C1 shipped and never filled: ``geometry_hash`` is
    verified on every load (``Assembly.insert``) and nothing produced
    one, so the check was inert on every pin ever written.

    A pin that already records a hash is left alone unless ``rerecord``
    says otherwise. That flag is how a **deliberate** shape change is
    accepted: ``--update`` moves a pin to a commit whose part may be a
    different solid, the next build refuses — which is the whole point —
    and the way forward is to look at the part and say so, not to
    hand-edit the hash out of the file. Off by default, because
    accepting a shape change silently is the one thing a geometry pin
    exists to prevent.
    """
    source_path = Path(path)
    source = source_path.read_text(encoding='utf-8')
    records = parse_pins(source, filename=str(source_path))

    rows, updates = [], {}
    for index, record in enumerate(records):
        part = record.part
        seen, problem = hash_pinned_part(part)
        row = GeometryPinRow(line=record.lineno, part=part, observed=seen)
        if problem is not None:
            row.problem = problem
        elif not part.geometry_hash:
            row.action = 'recorded'
            updates[index] = {'geometry_hash': seen}
        elif rerecord and seen != part.geometry_hash:
            row.action = 're-recorded'
            updates[index] = {'geometry_hash': seen}
        else:
            row.action = 'already recorded'
        rows.append(row)

    if write and updates:
        rewritten = rewrite_pins(source, updates, filename=str(source_path))
        if rewritten != source:
            source_path.write_text(rewritten, encoding='utf-8')
    return rows


def _cached_path(part: RemotePart):
    """Where this pin's source already is, or None."""
    if not part.is_pinned:
        return None
    for root in (_cache.cache_root(), _cache.controlled_cache_root()):
        if root is None:
            continue
        candidate = _cache.part_cache_path(part.commit, part.path, root=root)
        if candidate.is_file():
            return candidate
    return None


def _nested_of_cached(cached, description) -> tuple:
    """The pins inside a file already in the cache.

    Offline and static: the bytes are on this disk and are read, never
    run. Returns ``(pins, unreadable)`` like :func:`_nested_pins`.
    """
    if cached is None:
        return (), None
    try:
        source = cached.read_text(encoding='utf-8', errors='replace')
    except OSError as e:
        return (), f'the cached file could not be read ({e})'
    return _nested_pins(source, description)


def status_assembly(path, *, recursive: bool = True) -> list:
    """What each pin says and whether its source is already cached.

    Fetches nothing, so it works offline and says so honestly. Every
    row carries ``nested`` — how many pins that part holds of its own —
    which is readable from the cache alone and is the question C2 made
    worth asking.

    ``recursive`` walks those nested pins as far as the cache goes,
    depth first, so the rows describe the tree rather than one level of
    it. A pin whose source is not cached ends its branch: there is
    nothing on this disk to read.

    A branch can also end at :data:`MAX_PULL_DEPTH`, and that one is
    reported: the row carries ``depth_stopped``, because a pull of the
    same tree does not stop there quietly — it raises *"this pin graph
    is deeper than N levels"*. A survey whose whole job is to say what a
    pull would do must not show a clean tree for a graph the pull then
    refuses.

    On by default, following the pull: one flag with one meaning across
    both verbs is worth more than either default on its own, and a user
    who now gets a whole tree fetched should be able to see the same
    tree described. ``--no-recursive`` narrows both.
    """
    source_path = Path(path)
    source = source_path.read_text(encoding='utf-8')
    rows = []
    seen: set = set()

    def survey(part, *, line, depth):
        cached = _cached_path(part)
        nested, unreadable = _nested_of_cached(
            cached, f'{part.path} from {part.url}@{part.ref}',
        )
        # The survey stops one hop before the pull raises, so a row that
        # still holds pins at the limit is the row where the two verbs
        # would part company. Said in the row rather than left for the
        # reader to infer from `nested` and `depth`: a truncated tree
        # that looks whole is worse than no survey, because the pull it
        # is meant to preview then refuses.
        #
        # `recursive=False` is not this. Every row holds unwalked pins
        # then, and the user asked for that.
        stopped = bool(nested) and recursive and depth >= MAX_PULL_DEPTH
        rows.append({
            'part':          part,
            'cached':        cached,
            'line':          line,
            'depth':         depth,
            'nested':        len(nested),
            'unreadable':    unreadable,
            'depth_stopped': stopped,
        })
        if not recursive or depth >= MAX_PULL_DEPTH:
            return
        for pin in nested:
            key = _pin_key(pin)
            if key in seen:
                continue
            seen.add(key)
            survey(pin, line=None, depth=depth + 1)

    for record in parse_pins(source, filename=str(source_path)):
        seen.add(_pin_key(record.part))
        survey(record.part, line=record.lineno, depth=0)
    return rows


def _report_nested(results, path, *, recursive: bool) -> int:
    """Say what the pulled files pin of their own — C2.a.

    Exit 0 only when the tree can actually be built. Until this, a pull
    whose parts pin further parts printed "1 part(s) pulled" and left
    the failure to surface at run time, one layer down, naming a file
    the user never wrote. The pull was not wrong to happen; it was wrong
    to call that success.
    """
    for result in results:
        if result.nested_unreadable:
            print(f'WARNING: {result.part.path} carries a RemotePart pin '
                  f'that cannot be read, so its dependencies could not be '
                  f'surveyed: {result.nested_unreadable}', file=sys.stderr)

    with_nested = [r for r in results if r.nested]
    if not with_nested and not any(r.nested_unreadable for r in results):
        return 0

    uncovered = uncovered_nested_pins(results)
    by_owner = {}
    for owner, pin in uncovered:
        by_owner.setdefault(id(owner), (owner, []))[1].append(pin)

    for result in with_nested:
        count = len(result.nested)
        missing = by_owner.get(id(result), (None, []))[1]
        if not missing:
            if not recursive:
                # When the walk ran these were just fetched, and a line
                # per node saying so is noise. Under --no-recursive,
                # "they are already there" is the whole answer.
                print(f'  {result.part.path} pins {count} part(s) of its '
                      f'own; all are already in the cache.')
            continue
        print(f'ERROR: {result.part.path} pins {count} part(s) of its own, '
              f'and {len(missing)} of them cannot be resolved:',
              file=sys.stderr)
        for pin in missing:
            where = pin.commit[:10] if pin.commit else 'unpinned'
            print(f'    {pin.url}@{pin.ref} {pin.path} ({where})',
                  file=sys.stderr)

    if uncovered:
        # Name a fix that works. The run-time error this replaces names
        # `kenforma pull`, which is the command that produced the state.
        print(
            f'\n{path.name} will not build: `kenforma run` reports the '
            f'missing part one layer down, naming a file that is not in '
            f'your assembly.\n'
            f'Following those pins is what a pull does by default; this '
            f'run was asked not to. Drop --no-recursive to fetch them, '
            f'and each edge is checked against the classification of the '
            f'file that declares it. Pinning those parts in your own '
            f'assembly works as well, and is the older way — it fills '
            f'the same cache the sub-assembly reads.',
            file=sys.stderr,
        )
    return 1 if (uncovered or any(r.nested_unreadable for r in results)) else 0


# ── CLI ───────────────────────────────────────────────────────────────────────

def add_pull_subparser(subparsers) -> None:
    """Register ``kenforma pull`` on the kenforma CLI parser."""
    p = subparsers.add_parser(
        'pull',
        help='Fetch the parts an assembly references in other git repos.',
        description=(
            'Read the RemotePart pins in an assembly file, fetch each one '
            'into the local cache, and verify it against its pin. The file '
            'is parsed, never executed. Fetching is always an explicit '
            'user action: `kenforma run` resolves from the cache and never '
            'reaches the network on its own. Controlled parts are cached '
            'only where a controlled cache location has been configured, '
            'and are refused outright on a CI runner unless that runner '
            'has been cleared for them.'
        ),
    )
    p.add_argument(
        'assembly_path',
        nargs='?',
        help='Path to the .kenforma assembly file holding the pins. '
             'Optional with --purge-controlled, which is about the cache '
             'rather than about any one assembly.',
    )
    p.add_argument(
        '--update',
        action='store_true',
        help='Move each pin to the tip of the ref it follows and rewrite '
             'the pin in place. Without this, pins never move.',
    )
    p.add_argument(
        '--status',
        action='store_true',
        help='Report what is pinned and what is already cached. Fetches '
             'nothing; works offline.',
    )
    p.add_argument(
        '--no-recursive',
        action='store_true',
        help='Do not follow the pins inside what is pulled. By default '
             'a part that pins parts of its own resolves too, depth '
             f'first, at most {MAX_PULL_DEPTH} levels — which means '
             'fetching from repositories this assembly does not name, '
             'and the pull says which those were. Nested pins are never '
             'moved, since they belong to somebody else\'s file. This '
             'also narrows --status to one level.',
    )
    p.add_argument(
        '--record-geometry',
        action='store_true',
        help='Build the assembly and record each pin\'s geometry_hash — '
             'the hash of the part as evaluated, which no parse can '
             'know. This is the one pull option that RUNS the file, '
             'which is the same code `kenforma run` on it executes; it '
             'records nothing for a part that did not build. Once '
             'recorded, every later load checks it.',
    )
    p.add_argument(
        '--rerecord',
        action='store_true',
        help='With --record-geometry: replace a hash that is already '
             'there, accepting that the part has changed shape. This is '
             'how a deliberate --update is signed off; without it a '
             'recorded pin is never overwritten.',
    )
    p.add_argument(
        '--purge-controlled',
        action='store_true',
        help='Remove every controlled part from the controlled cache '
             '(KENFORMA_CONTROLLED_CACHE_DIR) and exit. Takes no '
             'assembly. Touches neither the ordinary cache nor the git '
             'mirrors, which hold no controlled content.',
    )
    p.add_argument(
        '--yes',
        action='store_true',
        help='Do not ask before purging. Required when stdin is not a '
             'terminal, so a script cannot delete controlled data by '
             'reaching a prompt nobody answers.',
    )
    p.add_argument(
        '--timeout',
        type=float,
        default=_git.DEFAULT_TIMEOUT,
        help=f'Seconds before a git call is abandoned (default: '
             f'{_git.DEFAULT_TIMEOUT:g}).',
    )


def _recursive(args) -> bool:
    """Whether to follow pins inside what is pulled.

    One flag, one meaning, both verbs: it narrows the pull and the
    ``--status`` survey alike. Reading the negative flag in one place
    keeps the double negative out of the three call sites.
    """
    return not getattr(args, 'no_recursive', False)


def _run_purge(args) -> int:
    """``kenforma pull --purge-controlled``.

    Exit codes: 0 when the controlled cache is empty afterwards —
    including when there was never one configured — and 1 when the user
    declined, when confirmation was impossible, or when anything
    survived. "Purged" has to mean purged.
    """
    from kenforma.collab._purge import (
        controlled_mirror_urls, controlled_parts_on_disk, purge_controlled,
    )

    try:
        root = _cache.controlled_cache_root()
    except ControlledCacheRootError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    if root is None:
        print(f'No controlled cache configured '
              f'({_cache.CONTROLLED_CACHE_DIR_ENV} is unset), so there is '
              f'nothing to purge.')
        return 0

    ordinary = []
    for url in controlled_mirror_urls(root):
        mirror = _cache.mirror_dir(url, root=_cache.cache_root())
        if os.path.lexists(mirror):
            ordinary.append(mirror)

    found = controlled_parts_on_disk(root) if root.exists() else []
    leftovers = (sorted(root.iterdir())
                 if root.exists() and root.is_dir() else [])
    managed = _cache.is_kenforma_managed_controlled_root(root)
    if leftovers and not managed:
        print(_cache.missing_controlled_sentinel_message(root),
              file=sys.stderr)
        if not ordinary:
            return 1
        found = []
        leftovers = []

    if not found and not leftovers and not ordinary:
        print(f'Controlled cache at {root} holds no parts; nothing to purge.')
        return 0

    layout = [p for p in leftovers
              if _cache.is_controlled_layout_name(p.name)]
    skipped = [p for p in leftovers if p not in layout]
    print(f'About to remove {len(found)} controlled part(s) and kenforma '
          f'cache layout under {root}:')
    for item in found:
        print(f'  {item}')
    for item in layout:
        if item not in found:
            print(f'  {item}')
    for item in ordinary:
        print(f'  {item}')
    for item in skipped:
        print(f'  skip {item} (not a kenforma cache layout)')

    if not getattr(args, 'yes', False):
        if not sys.stdin.isatty():
            print('ERROR: refusing to purge without confirmation. Re-run '
                  'with --yes; a script must say so explicitly rather '
                  'than reach a prompt nobody answers.', file=sys.stderr)
            return 1
        try:
            answer = input('Remove them? [y/N] ').strip().lower()
        except (EOFError, KeyboardInterrupt):
            answer = ''
        if answer not in ('y', 'yes'):
            print('Nothing removed.')
            return 1

    result = purge_controlled()
    print(result.describe())
    return 0 if result.removed else 1


def run_pull_subcommand(args) -> int:
    """Entry point for ``kenforma pull``.

    Exit codes: 0 when every pin resolved (or was reported), 1 on any
    parse error, verification failure, git failure or policy refusal.
    """
    if getattr(args, 'purge_controlled', False):
        return _run_purge(args)

    if not getattr(args, 'assembly_path', None):
        print('ERROR: an assembly path is required (it is optional only '
              'with --purge-controlled)', file=sys.stderr)
        return 1

    path = Path(args.assembly_path)
    if not path.is_file():
        print(f'ERROR: {path} not found', file=sys.stderr)
        return 1

    if getattr(args, 'record_geometry', False):
        try:
            rows = record_geometry_pins(
                path, rerecord=getattr(args, 'rerecord', False),
            )
        except (CollabError, OSError) as e:
            print(f'ERROR: {e}', file=sys.stderr)
            return 1
        if not rows:
            print(f'{path.name}: no RemotePart pins.')
            return 0
        for row in rows:
            print(f'  {row.describe()}')
        written = sum(1 for r in rows
                      if r.action in ('recorded', 're-recorded'))
        stale = [r for r in rows
                 if r.action == 'already recorded' and r.part.geometry_hash
                 and r.observed and r.observed != r.part.geometry_hash]
        missed = [r for r in rows if not r.ok]
        print(f'{written} pin(s) recorded in {path.name}'
              + (f'; {len(missed)} unreadable' if missed else ''))
        if stale:
            # Never overwritten without being asked: the user has to see
            # which part changed shape and say so.
            print(f'{len(stale)} pin(s) no longer match the part they '
                  f'name. Re-run with --rerecord to accept the new shape, '
                  f'after looking at what changed.', file=sys.stderr)
        # A pin that could not be read is a pin whose check stays inert,
        # so it is a failure of the command's own purpose rather than a
        # note in passing.
        return 1 if (missed or stale) else 0

    if getattr(args, 'rerecord', False):
        print('ERROR: --rerecord only means something with '
              '--record-geometry.', file=sys.stderr)
        return 1

    if getattr(args, 'status', False):
        try:
            rows = status_assembly(path, recursive=_recursive(args))
        except (CollabError, OSError) as e:
            print(f'ERROR: {e}', file=sys.stderr)
            return 1
        if not rows:
            print(f'{path.name}: no RemotePart pins.')
            return 0
        deeper = False
        for row in rows:
            part = row['part']
            where = 'cached' if row['cached'] else (
                'not cached' if part.is_pinned else 'unpinned'
            )
            recorded = part.classification or 'classification not recorded'
            # Whether the load-time geometry check will do anything is
            # not visible from the pin unless it is said: an absent
            # geometry_hash is not a warning, it is simply a check that
            # will pass on any geometry at all.
            geometry = ('geometry pinned' if part.geometry_hash
                        else 'geometry not pinned')
            # A row found inside another file has no line in this one,
            # and says where it came from instead.
            where_written = (f'line {row["line"]}' if row['line'] is not None
                             else '← pinned inside')
            print(f'  {"  " * row["depth"]}{where_written}: '
                  f'{part.describe()} [{recorded}; {geometry}] — {where}')
            if row['nested']:
                print(f'  {"  " * row["depth"]}    pins {row["nested"]} '
                      f'part(s) of its own')
            if row['unreadable']:
                print(f'  {"  " * row["depth"]}    its own pins could not '
                      f'be read: {row["unreadable"]}')
            if row['depth_stopped']:
                # The same sentence the pull raises with, so the two
                # verbs describe one limit rather than two behaviours.
                print(f'  {"  " * row["depth"]}    NOT SURVEYED past here: '
                      f'this pin graph is deeper than {MAX_PULL_DEPTH} '
                      f'levels, which is as far as a pull will walk — so '
                      f'a pull of this tree would refuse', file=sys.stderr)
                deeper = True
        if deeper:
            # Non-zero, because the survey did not answer the question it
            # was asked. `--status` exits 0 for a tree that cannot be
            # pulled only if it never noticed.
            return 1
        return 0

    try:
        results = pull_assembly(
            path, update=getattr(args, 'update', False),
            timeout=getattr(args, 'timeout', _git.DEFAULT_TIMEOUT),
            recursive=_recursive(args),
        )
    except (CollabError, OSError) as e:
        print(f'ERROR: {e}', file=sys.stderr)
        return 1

    if not results:
        print(f'{path.name}: no RemotePart pins.')
        return 0

    for result in results:
        # Indented by how far from the user's own file it was found, so
        # a tree reads as one.
        print(f'  {"  " * result.depth}{result.describe()}')
    moved = sum(1 for r in results if r.updated)
    named = {r.part.url for r in results if not r.depth}
    unnamed = sorted({r.part.url for r in results if r.depth} - named)
    repos = len(named | set(unnamed))
    transitive = sum(1 for r in results if r.depth)
    print(f'{len(results)} part(s) pulled'
          + (f' from {repos} repositories, {transitive} of them not named '
             f'in {path.name}' if transitive else '')
          + (f', {moved} pin(s) updated in {path.name}' if moved else ''))
    if unnamed:
        # A recursive pull fetches from repositories the user never wrote
        # down. That is a supply-chain fact and should read as one: the
        # list is printed whether or not anything went wrong, and a URL
        # is what a reader can act on where a count is not.
        print(f'Fetched from {len(unnamed)} repositor'
              f'{"y" if len(unnamed) == 1 else "ies"} '
              f'{path.name} does not name:')
        for url in unnamed:
            # Andrew's §5 answer 4: pulling one assembly may mark a
            # repository the user never named as controlled, through the
            # per-URL escalation `pull_part` already does. Wanted, and
            # surprising — so where it happened, the line says so rather
            # than leaving it to be discovered in the cache layout.
            level = _cache.repo_classification(url)
            if level is not None and _cache.is_controlled(level):
                print(f'    {url}  [{level.value} — this machine now '
                      f'treats the whole repository as controlled]')
            else:
                print(f'    {url}')
    return _report_nested(results, path, recursive=_recursive(args))
