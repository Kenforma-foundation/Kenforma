"""
Per-run memo for ``Assembly.insert`` / ``Assembly._resolve_part``.

The memo lives for one :meth:`kenforma.runner.KenformaRunner.run` (every
assembly constructed while that run is on the stack shares it) or, when
an ``Assembly`` is built directly, for that one assembly load. It is a
dict in memory. Nothing is written to disk.

``KENFORMA_INSERT_MEMO=0`` (also ``false``, ``no``, ``off``) turns the
memo off. The same switch turns off B-rep reuse in
``kenforma.geometry.brep_cache``. It does not disable
:func:`check_name_stability`, which is a process-level record of named
faces so a later load of the same file can warn when names drifted.
"""

from __future__ import annotations

import contextvars
import dataclasses
import hashlib
import os
from collections import OrderedDict
from collections.abc import Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional


INSERT_MEMO_ENV = 'KENFORMA_INSERT_MEMO'
RUN_MEMO_DISABLE_ENV = 'KENFORMA_DISABLE_RUN_MEMO'
COW_PART_ENV = 'KENFORMA_COW_PART'

#: Sentinel for a parameter value that cannot be part of a memo key.
UNCACHEABLE = object()

_RUN_MEMO: contextvars.ContextVar[Optional[dict]] = contextvars.ContextVar(
    'kenforma_insert_memo',
    default=None,
)

#: STEP content hashes for the run now executing. Not process-global:
#: a later run reads the file again.
_STEP_DIGESTS: contextvars.ContextVar[Optional[dict]] = contextvars.ContextVar(
    'kenforma_step_digests',
    default=None,
)

#: Nested ``KenformaRunner.run()`` part-result memo for the active ``run_memo_scope``.
_NESTED_RUN_RESULTS: contextvars.ContextVar[Optional[dict]] = contextvars.ContextVar(
    'kenforma_nested_run_results',
    default=None,
)


def memo_enabled() -> bool:
    """True unless ``KENFORMA_INSERT_MEMO`` disables memo and B-rep reuse.

    Read on each call so a test can flip the switch without reimporting.
    """
    raw = os.environ.get(INSERT_MEMO_ENV, '1')
    return raw.strip().lower() not in {'0', 'false', 'no', 'off'}


def run_memo_enabled() -> bool:
    """True unless ``KENFORMA_DISABLE_RUN_MEMO=1`` or ``KENFORMA_INSERT_MEMO=0``."""
    if not memo_enabled():
        return False
    raw = os.environ.get(RUN_MEMO_DISABLE_ENV, '')
    return raw.strip().lower() not in {'1', 'true', 'yes', 'on'}


def cow_part_enabled() -> bool:
    """True unless ``KENFORMA_COW_PART=0`` disables copy-on-write Part shells."""
    raw = os.environ.get(COW_PART_ENV, '1')
    return raw.strip().lower() not in {'0', 'false', 'no', 'off'}


def current_nested_run_cache() -> Optional[dict]:
    """Return the active nested-run result memo dict, or ``None`` outside a scope."""
    if not run_memo_enabled():
        return None
    return _NESTED_RUN_RESULTS.get()


def current_run_memo() -> Optional[dict]:
    """The memo dict for the ``KenformaRunner.run`` now executing, or None."""
    if not memo_enabled():
        return None
    return _RUN_MEMO.get()


def current_step_digests() -> Optional[dict]:
    """STEP content hashes for this run, or None outside one.

    The dict is born with the outermost :func:`run_memo_scope` and
    dies with it, including when that run raises. A nested ``run``
    keeps the outer dict and does not clear it. A STEP file rewritten
    during the run keeps the first digest until the run ends. The
    next run, or any call outside a run, hashes the file again.
    Nothing here is keyed by mtime or size.
    """
    if not memo_enabled():
        return None
    return _STEP_DIGESTS.get()


@contextmanager
def run_memo_scope() -> Iterator[Optional[dict]]:
    """Install a memo for the outermost ``KenformaRunner.run``.

    A nested ``run`` (the part file an assembly inserts) keeps the
    outer memo, and the outer STEP-digest dict. Turning the env
    switch off installs nothing.
    """
    if not memo_enabled():
        yield None
        return
    current = _RUN_MEMO.get()
    if current is not None:
        yield current
        return
    memo: dict = {}
    token = _RUN_MEMO.set(memo)
    digest_token = _STEP_DIGESTS.set({})
    nested_token = _NESTED_RUN_RESULTS.set({})
    try:
        yield memo
    finally:
        _NESTED_RUN_RESULTS.reset(nested_token)
        _STEP_DIGESTS.reset(digest_token)
        _RUN_MEMO.reset(token)


def nested_run_cache_key(
    runner,
    file_path: str,
    *,
    parameters=None,
    params=None,
    configuration: Optional[str] = None,
) -> Optional[tuple]:
    """Build a stat + parameter + solver fingerprint key for nested ``KenformaRunner.run()``."""
    from kenforma.parameters import current_param_overrides

    effective_params = current_param_overrides()
    if params:
        effective_params.update(params)
    params_key = freeze_parameters(effective_params or None)
    parameters_key = freeze_parameters(parameters)
    if params_key is UNCACHEABLE or parameters_key is UNCACHEABLE:
        return None
    try:
        resolved = Path(file_path).resolve()
        st = resolved.stat()
    except OSError:
        return None
    return (
        str(resolved),
        st.st_mtime_ns,
        st.st_size,
        params_key,
        parameters_key,
        configuration,
        runner_fingerprint(runner),
    )


def clone_cached_run_result(cached):
    """Return a fresh ``RunResult`` with a copy-on-write (or deep) ``Part`` copy."""
    if cow_part_enabled() and hasattr(cached.part, 'cow_copy'):
        part_copy = cached.part.cow_copy()
    else:
        part_copy = cached.part.independent_copy()
    ns_copy = dict(cached.namespace)
    for k, v in list(ns_copy.items()):
        if v is cached.part:
            ns_copy[k] = part_copy
    return dataclasses.replace(
        cached,
        part=part_copy,
        namespace=ns_copy,
        sketch_results=list(cached.sketch_results),
        idle_sketches=dict(cached.idle_sketches),
        warnings=list(cached.warnings),
        errors=list(cached.errors),
    )


def freeze_parameters(parameters) -> object:
    """A stable key for insert parameters, or :data:`UNCACHEABLE`.

    ``None`` (no parameters passed) and ``{}`` (an empty mapping
    injected into the part file) are different keys. Two inserts that
    cannot be frozen do not share an entry: the caller executes both.
    """
    try:
        return _freeze(parameters)
    except TypeError:
        return UNCACHEABLE


def freeze_context(context) -> object:
    """A stable key for insert ``context=``, or :data:`UNCACHEABLE`.

    Tuples already freeze (``(instance, id, kind)``). ``None`` and
    ``{}`` are different keys, the same as :func:`freeze_parameters`.
    """
    return freeze_parameters(context)


def _freeze(value) -> object:
    # ``bool`` is a subclass of ``int``, and ``True == 1``. A bare
    # value would make those one memo entry. Tag the type first.
    if isinstance(value, bool):
        return ('bool', bool(value))
    if value is None or isinstance(value, (int, str, bytes)):
        return value
    if isinstance(value, float):
        return ('float', format(value, '.12g'))
    magnitude = getattr(value, 'magnitude', None)
    units = getattr(value, 'units', None)
    if (magnitude is not None and units is not None
            and hasattr(value, 'dimensionality')):
        return ('quantity', _freeze(magnitude), str(units))
    if isinstance(value, Mapping):
        return (
            'dict',
            tuple(sorted(
                (str(key), _freeze(item)) for key, item in value.items()
            )),
        )
    if isinstance(value, (list, tuple)):
        return (type(value).__name__, tuple(_freeze(item) for item in value))
    tolist = getattr(value, 'tolist', None)
    if callable(tolist):
        return ('array', _freeze(tolist()))
    raise TypeError(
        f'insert parameter of type {type(value).__name__} has no memo key'
    )


def runner_fingerprint(runner) -> tuple:
    """Runner inputs that can change the part ``run`` returns.

    Sketch solving moves coordinates. Solver tolerance, iteration cap,
    and the method do too. ``verbose`` does not, and is left out.
    """
    config = getattr(runner, '_solver_config', None)
    method = getattr(config, 'method', None)
    method_id = getattr(method, 'value', None)
    if method_id is None:
        method_id = str(method)
    return (
        bool(getattr(runner, '_solve_sketches', True)),
        bool(getattr(runner, '_solve_assembly', True)),
        str(method_id),
        float(getattr(config, 'tol', 0.0) or 0.0),
        int(getattr(config, 'max_iter', 0) or 0),
        float(getattr(config, 'regularization', 0.0) or 0.0),
        bool(getattr(config, 'sympy_simplify', True)),
        bool(getattr(config, 'hierarchical', True)),
    )


#: How many named-face sets this process keeps. Least recently used
#: is dropped. Independent of the per-load insert memo.
NAME_STABILITY_LIMIT = 512

_name_sets: OrderedDict[tuple, frozenset] = OrderedDict()


def _named_face_identifiers(part) -> frozenset:
    """ACTIVE face identifiers ``PartInstance.face`` looks up.

    ``Part.named_faces()`` is the public listing: feature-name
    propagation, no OpenCASCADE. Identifiers are the same strings a
    mate uses (``Block.lateral``, ``Pad.top``), not OCC handles.
    """
    return frozenset(
        face.identifier for face in part.named_faces()
    )


def _store_name_set(key, current) -> None:
    """Record ``current`` under ``key`` and drop the least-recent extra."""
    _name_sets[key] = current
    _name_sets.move_to_end(key)
    while len(_name_sets) > NAME_STABILITY_LIMIT:
        _name_sets.popitem(last=False)


def name_stability_key(path, parameters) -> Optional[tuple]:
    """The key ``Assembly._resolve_part`` passes to :func:`check_name_stability`.

    Resolves ``path`` the same way an insert does
    (``Path(path).resolve()``). Returns
    ``(str(resolved path), sha256 hex of the file bytes,
    freeze_parameters(parameters))``, or ``None`` when the file
    cannot be read or the parameters are :data:`UNCACHEABLE`.
    ``None`` parameters freeze equal to ``Assembly.insert(path)``'s
    default, so a standalone runner build and that insert share a
    key.
    """
    frozen = freeze_parameters(parameters)
    if frozen is UNCACHEABLE:
        return None
    try:
        resolved = Path(path).resolve()
        digest = hashlib.sha256(resolved.read_bytes()).hexdigest()
    except OSError:
        return None
    return (str(resolved), digest, frozen)


def record_name_set(key, part) -> None:
    """Store this file's named faces if this process has none yet.

    ``key`` is the same tuple :func:`check_name_stability` uses.
    An existing entry is left as it is. Never warns. Same LRU bound
    as :func:`check_name_stability`.
    """
    if key is None or part is None:
        return
    if key in _name_sets:
        return
    _store_name_set(key, _named_face_identifiers(part))


def check_name_stability(key, part) -> Optional[str]:
    """Warn when this file's named faces drifted in this process.

    ``key`` is ``(resolved path, source sha256, frozen parameters)``.
    The first set for a key is recorded. A later call whose set
    differs returns the warning sentence; the stored set is not
    replaced. ``KENFORMA_INSERT_MEMO=0`` does not skip this.
    """
    if part is None:
        return None
    current = _named_face_identifiers(part)
    recorded = _name_sets.get(key)
    if recorded is None:
        _store_name_set(key, current)
        return None
    _name_sets.move_to_end(key)
    if recorded == current:
        return None
    added = sorted(current - recorded)[:3]
    removed = sorted(recorded - current)[:3]
    new_ex = ', '.join(added) if added else 'none'
    old_ex = ', '.join(removed) if removed else 'none'
    filename = Path(key[0]).name
    return (
        f"Part file {filename!r} gave different face names than its "
        f"earlier run in this session (new: {new_ex}; gone: {old_ex}). "
        f"Names built from a global counter change with build order; "
        f"give each feature a stable name."
    )
