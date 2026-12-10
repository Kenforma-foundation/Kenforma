"""
kenforma.collab._git
====================
The git operations a pull needs, as subprocess calls.

Subprocess rather than a library, per the C1 design doc: it is what
``kenforma/drawing/_runner.py``'s autocommit already does, it adds no
dependency, and — the reason that matters most — the user's existing
credentials, SSH agent, ``~/.gitconfig``, proxy and CA bundle all work
with no code from us. A library that reimplements auth is a library
that gets somebody's corporate setup wrong.

Rules this module keeps, all of them checkable in review:

* Always the list form. Never ``shell=True``, never an f-string command.
* Never a credential in a URL, an error message or the index. Auth is
  the user's git configuration's job.
* Every network call has a timeout. A hung fetch must not hang a UI.
* Every result is checked. Unlike the autocommit's soft failure, a
  failed pull is fatal: the user asked for a part and did not get one.

One thing about git that this module has to keep saying out loud,
because it is the opposite of what a blobless clone sounds like: **a
fetch and a ``cat-file`` are both writes.** ``--filter=blob:none``
makes a *promisor* clone, in which ``cat-file`` on a missing blob goes
and gets it and keeps it; and a transport with no filtering support at
all — ``file://`` among them — brings every blob on the first fetch
anyway. So where a mirror lives is an export-control decision, not a
caching one. :func:`have_blob` is how a caller asks whether it can read
without writing; ``kenforma.collab._cache`` decides where a mirror may
be, and ``_pull._obtain`` arranges for the classification to be known
first.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Optional, Sequence

from kenforma.collab._errors import GitCommandError

#: Seconds before a git invocation is abandoned.
DEFAULT_TIMEOUT: float = 60.0

#: ``--filter=blob:none`` needs this; below it, fetch everything and say so.
PARTIAL_CLONE_MIN_VERSION: tuple = (2, 19)

#: Forbids the lazy blob fetch a promisor clone would otherwise do. Git
#: 2.36 and later; on an older git the variable is ignored, which costs
#: correctness nothing here — see :func:`have_blob`.
NO_LAZY_FETCH_ENV: str = 'GIT_NO_LAZY_FETCH'


def run_git(
    args: Sequence[str],
    *,
    cwd: Optional[Path] = None,
    timeout: float = DEFAULT_TIMEOUT,
    check: bool = True,
    env: Optional[dict] = None,
) -> subprocess.CompletedProcess:
    """Run one git command and return its result.

    ``env`` adds to the inherited environment rather than replacing it:
    the user's git configuration, SSH agent and proxy settings all live
    there and none of them is ours to drop.

    Raises ``GitCommandError`` on a non-zero exit (when ``check``), on a
    timeout, or when git is not installed.
    """
    argv = ['git', *args]
    child_env = None
    if env:
        child_env = dict(os.environ)
        child_env.update(env)
    try:
        result = subprocess.run(
            argv, cwd=str(cwd) if cwd else None, env=child_env,
            capture_output=True, text=True, timeout=timeout,
            encoding='utf-8', errors='replace',
        )
    except FileNotFoundError as e:
        raise GitCommandError(
            'git is not installed or not on PATH; kenforma pull needs it.'
        ) from e
    except subprocess.TimeoutExpired as e:
        raise GitCommandError(
            f'git {" ".join(args)} timed out after {timeout:g}s.'
        ) from e
    if check and result.returncode != 0:
        raise GitCommandError(
            f'git {" ".join(args)} failed ({result.returncode}): '
            f'{(result.stderr or result.stdout).strip()}'
        )
    return result


def git_version() -> tuple:
    """The installed git's version as a tuple, e.g. ``(2, 43, 0)``."""
    out = run_git(['--version'], timeout=10).stdout.strip()
    # "git version 2.43.0" — and on some builds a trailing suffix.
    parts = out.split()
    numbers = parts[2].split('.') if len(parts) >= 3 else []
    version = []
    for chunk in numbers[:3]:
        digits = ''.join(c for c in chunk if c.isdigit())
        if not digits:
            break
        version.append(int(digits))
    if not version:
        raise GitCommandError(f'could not parse git version from {out!r}')
    return tuple(version)


def supports_partial_clone() -> bool:
    """True when this git understands ``--filter=blob:none``."""
    try:
        return git_version() >= PARTIAL_CLONE_MIN_VERSION
    except GitCommandError:
        return False


def ensure_mirror(url: str, mirror: Path, *, timeout: float = DEFAULT_TIMEOUT) -> Path:
    """Create the bare mirror for ``url`` if it does not exist yet.

    No network here: this only prepares the local repository and its
    remote. Fetching is a separate, explicit step.
    """
    if (mirror / 'HEAD').exists():
        return mirror
    mirror.mkdir(parents=True, exist_ok=True)
    run_git(['init', '--bare', '--quiet'], cwd=mirror, timeout=timeout)
    run_git(['remote', 'add', 'origin', url], cwd=mirror, timeout=timeout)
    return mirror


def fetch_ref(
    mirror: Path,
    ref: str,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    partial: Optional[bool] = None,
) -> str:
    """Fetch ``ref`` into the mirror and return the commit it resolves to.

    Uses a blobless partial clone where git supports it, so a 400-part
    repo does not cost 400 parts' worth of objects to read one bracket.
    """
    use_partial = supports_partial_clone() if partial is None else partial
    args = ['fetch', '--quiet']
    if use_partial:
        args.append('--filter=blob:none')
    args += ['origin', ref]
    run_git(args, cwd=mirror, timeout=timeout)
    return rev_parse(mirror, 'FETCH_HEAD', timeout=timeout)


def rev_parse(mirror: Path, rev: str, *, timeout: float = DEFAULT_TIMEOUT) -> str:
    """Resolve ``rev`` to a full commit id inside the mirror."""
    out = run_git(['rev-parse', f'{rev}^{{commit}}'], cwd=mirror,
                  timeout=timeout).stdout.strip()
    if len(out) != 40:
        raise GitCommandError(f'unexpected rev-parse output for {rev!r}: {out!r}')
    return out


def has_commit(mirror: Path, commit: str, *, timeout: float = DEFAULT_TIMEOUT) -> bool:
    """True when the mirror already contains ``commit``.

    This is what makes the offline path work: a pin whose commit is
    already here needs no network at all.
    """
    if not (mirror / 'HEAD').exists():
        return False
    result = run_git(['cat-file', '-e', f'{commit}^{{commit}}'], cwd=mirror,
                     timeout=timeout, check=False)
    return result.returncode == 0


def read_blob(
    mirror: Path,
    commit: str,
    path: str,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    no_lazy_fetch: bool = False,
) -> bytes:
    """Read one file's bytes at ``commit`` — into memory, not onto disk.

    Deliberately in-memory: the pull has to know a part's classification
    before it may decide where the file is allowed to live, and reading
    it out to a default location first would defeat that.

    In-memory is not the whole story, which is why ``no_lazy_fetch``
    exists. In a promisor (blobless) clone this command *fetches* a
    missing blob and keeps it in the mirror's object store, so on a
    mirror whose classification is not yet settled it is a write, not a
    read. Set ``no_lazy_fetch`` to forbid that: the call then either
    answers from objects already present or fails, and the caller falls
    back to a probe. See :func:`have_blob`.
    """
    argv = ['git', 'cat-file', 'blob', f'{commit}:{path}']
    child_env = dict(os.environ)
    if no_lazy_fetch:
        child_env[NO_LAZY_FETCH_ENV] = '1'
    try:
        result = subprocess.run(
            argv, cwd=str(mirror), capture_output=True, timeout=timeout,
            env=child_env,
        )
    except subprocess.TimeoutExpired as e:
        raise GitCommandError(
            f'git cat-file for {path!r} timed out after {timeout:g}s.'
        ) from e
    if result.returncode != 0:
        stderr = result.stderr.decode('utf-8', errors='replace').strip()
        raise GitCommandError(
            f'{path!r} not found at commit {commit[:10]}: {stderr}'
        )
    return result.stdout


def have_blob(
    mirror: Path,
    commit: str,
    path: str,
    *,
    timeout: float = DEFAULT_TIMEOUT,
) -> bool:
    """True when this mirror can serve the blob without fetching it.

    The question the pull actually needs answered is "can I read this
    without writing anything?", which is what makes a repeat pull
    offline and instant.

    ``GIT_NO_LAZY_FETCH`` is what forbids the fetch. On a git too old to
    honour it the answer can come back True after a lazy fetch — which
    is harmless here, because a mirror only exists at all after a
    classification has been recorded for its remote, so the objects
    land in a root that classification already chose. The variable
    tightens the invariant; it is not what establishes it.
    """
    result = run_git(
        ['cat-file', '-e', f'{commit}:{path}'], cwd=mirror,
        timeout=timeout, check=False, env={NO_LAZY_FETCH_ENV: '1'},
    )
    return result.returncode == 0


def transplant(source: Path, destination: Path, commit: str, *,
               timeout: float = DEFAULT_TIMEOUT) -> None:
    """Copy one commit's objects from one local mirror into another.

    Local transport, no network: the probe already paid for the fetch,
    and this moves what it got into the mirror the classification chose.
    Fetching the commit id rather than a ref is deliberate — the probe
    resolved the ref once, and resolving it twice could land on two
    different commits if the remote moved in between.
    """
    run_git(
        ['fetch', '--quiet', '--no-tags', str(source), commit],
        cwd=destination, timeout=timeout,
    )
    run_git(
        ['update-ref', f'refs/kenforma/{commit}', commit],
        cwd=destination, timeout=timeout,
    )
