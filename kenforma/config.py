"""
kenforma.config
===============
Project configuration: ``kenforma.toml``.

What it is
----------
A file at the root of a project, found the way git finds ``.git`` — by
walking up from the file being worked on until it appears or the
filesystem root is reached. One key so far::

    [organisation]
    name = "Acme Engineering"

That name is what lands in a drawing's title block and in a STEP file's
header, so it is the thing an outside reader sees. Both were hard-coded
to the previous owner's name until round ten.

Why a file rather than a setting
--------------------------------
It belongs to the *project*, not to the machine: two people working on
the same repository must produce identically-stamped output, and a
value in each person's QSettings cannot promise that. It is also
reviewable and diffable, which a registry key is not.

The shipped default
-------------------
``Kenforma``. A project that has not set ``[organisation] name``
stamps that, and a name in ``kenforma.toml`` replaces it. A
per-drawing customer and an explicit STEP organisation still win.

Failure behaviour
-----------------
Every failure falls back to the default and none of them raise. A typo
in a config file must not take down an export that was otherwise going
to succeed -- the sheet is still correct engineering, and the wrong
name on it is visible. Unreadable file, malformed TOML, missing table,
missing key, wrong type: all the default, with a warning logged.

No new dependency: ``tomllib`` is in the standard library from 3.11,
which is this project's floor.
"""

from __future__ import annotations

import contextlib
import logging
import tomllib
from contextvars import ContextVar
from pathlib import Path
from typing import Optional

#: The file this module looks for.
CONFIG_FILENAME = 'kenforma.toml'

#: The organisation name used when no configuration says otherwise.
#: See the module docstring. A name in ``kenforma.toml`` replaces it.
DEFAULT_ORGANISATION = 'Kenforma'

#: How far up to walk before giving up. The filesystem root ends the
#: search on its own; this is a guard against a pathological symlink
#: loop, not a real limit -- 64 is far deeper than any real checkout.
_MAX_DEPTH = 64

_log = logging.getLogger('kenforma.config')

#: Where to search when no caller names a starting point.
#:
#: The working directory is the wrong default for the case that matters:
#: a ``.kenforma`` is run *by path*, from an editor or a CI job whose cwd
#: is anywhere, and the project it belongs to is the one holding it. The
#: two values that reach output — a drawing's ``customer`` and a STEP
#: header's ``organization`` — are ``default_factory`` fields on
#: dataclasses the *user's file* constructs, so no argument can be
#: threaded from the runner to them. What the runner can do is say where
#: the search should start while that file runs, which is this.
#:
#: A ContextVar rather than a module global because the UI runs a file on
#: a worker thread: a plain global set there would be visible to every
#: other thread, and two runs of files in different projects could hand
#: each other the wrong name. Each thread gets its own value, and the
#: default is None — "nobody said, so use the working directory", which
#: is exactly the old behaviour.
_SEARCH_ROOT: ContextVar[Optional[Path]] = ContextVar(
    'kenforma_config_search_root', default=None)


@contextlib.contextmanager
def searching_from(start):
    """Search for ``kenforma.toml`` from ``start`` for the duration.

    ``start`` may be a file or a directory, as ``find_config_file``
    takes it. ``None`` restores the working-directory default, so a
    caller with nothing better to offer need not special-case it.

    Restores the previous value on the way out, including when the body
    raises: a run that failed must not leave the next one searching from
    its directory.
    """
    token = _SEARCH_ROOT.set(Path(start) if start is not None else None)
    try:
        yield
    finally:
        _SEARCH_ROOT.reset(token)


def current_search_root() -> Optional[Path]:
    """Where a caller that names no start will search from, or None."""
    return _SEARCH_ROOT.get()


def find_config_file(start=None) -> Optional[Path]:
    """The nearest ``kenforma.toml`` at or above ``start``, or None.

    ``start`` may be a file or a directory; a file's directory is where
    the search begins, so callers can pass the ``.kenforma`` they are
    running without thinking about it.

    With no ``start``, the search begins at whatever :func:`searching_from`
    is currently scoped to, and at the working directory when nothing is
    — so ``organisation_name()`` called from inside a running file finds
    that file's project, wherever the process was started.
    """
    if start is None:
        start = _SEARCH_ROOT.get()
    here = Path(start) if start is not None else Path.cwd()
    try:
        here = here.resolve()
    except OSError:
        return None
    if here.is_file():
        here = here.parent

    for _ in range(_MAX_DEPTH):
        candidate = here / CONFIG_FILENAME
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            return None
        if here.parent == here:          # filesystem root
            return None
        here = here.parent
    return None


def load_config(start=None) -> dict:
    """The parsed ``kenforma.toml`` as a dict, or ``{}``.

    Never raises: an unreadable or malformed file logs a warning and
    reads as no configuration at all.
    """
    path = find_config_file(start)
    if path is None:
        return {}
    try:
        with open(path, 'rb') as handle:
            return tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        _log.warning('%s could not be read (%s); using defaults',
                     path, exc)
        return {}


def organisation_name(start=None) -> str:
    """The configured organisation name, or ``Kenforma``."""
    table = load_config(start).get('organisation')
    if not isinstance(table, dict):
        return DEFAULT_ORGANISATION
    name = table.get('name')
    if not isinstance(name, str) or not name.strip():
        return DEFAULT_ORGANISATION
    return name
