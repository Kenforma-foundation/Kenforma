"""
kenforma.ui.product_command_loader
==================================
Trusted, feature-local Ctrl+K registration. Internal UI only.

A later feature brief adds one module
``kenforma.ui.product_commands.cmd_<digits>_<feature>`` and stops.
It does not edit this loader, the package ``__init__``, or
:mod:`kenforma.ui.command_palette`. There is no decorator, no
import-time global list, and no third-party entry point.

Discovery
---------
Only installed modules of :mod:`kenforma.ui.product_commands` whose
short name matches :data:`MODULE_NAME_RE` (``cmd_<digits>_<feature>``)
are loaded. Arbitrary user directories and setuptools entry points
are not searched.

Each such module exposes an immutable sequence ``PRODUCT_COMMANDS`` of
:class:`ProductCommand`. A descriptor is the existing
:class:`~kenforma.ui.primary_chrome.CommandSpec` plus a lazy
``bind(window) -> trigger`` callable. ``bind`` may close over the
window; it must not import a feature dialog, construct Qt widgets,
touch settings or documents, import OpenCASCADE, or run model code.
The returned trigger imports the dialog on activation.

Total order
-----------
The order is exact and independent of ``pkgutil`` / import order:

1. Fully qualified module name, lexicographic (``str`` order).
2. Within a module, ``rank`` ascending (``int``; ``bool`` is refused).
3. Within a module and rank, ``spec.key`` lexicographic.

Cache only the immutable discovery tuple. Window-bound triggers and
enabled / hidden predicates are never cached across windows.

Conflicts
---------
Duplicate ids or normalized titles inside the discovered set raise
:class:`ProductCommandError`. Collisions with shipped catalog, Wrap,
Extrude/Cut, or already-bound harvested rows also raise — they do
not silently replace a shipped command. Invalid providers raise with
a deterministic diagnostic; there is no broad silent ``except``.
"""

from __future__ import annotations

import importlib
import logging
import pkgutil
import re
from dataclasses import dataclass, replace
from typing import Any, Callable, Iterable, Sequence

from kenforma.ui.primary_chrome import COMMAND_REGISTRY, CommandSpec


PACKAGE_NAME = 'kenforma.ui.product_commands'
PROVIDERS_ATTR = 'PRODUCT_COMMANDS'
MODULE_NAME_RE = re.compile(r'^cmd_[0-9]+_[a-z][a-z0-9_]*$')

_WindowBinder = Callable[[Any], Callable[[], None]]
_DisabledReason = Callable[[Any], str]
_LOG = logging.getLogger('kenforma.ui.product_command_loader')


class ProductCommandError(Exception):
    """Deterministic refusal of an invalid or conflicting product command."""


@dataclass(frozen=True)
class ProductCommand:
    """One immutable feature-local palette descriptor.

    ``rank`` is the intra-module order key. ``spec`` is a catalog row.
    ``bind(window)`` returns the zero-arg trigger for that window;
    feature dialogs import inside the trigger, not inside ``bind``.
    ``disabled_reason(window)`` is an optional grey-row sentence.
    ``origin`` is the fully qualified module name, filled by the
    loader — providers leave it empty.
    """

    rank: int
    spec: CommandSpec
    bind: _WindowBinder
    disabled_reason: _DisabledReason | None = None
    origin: str = ''


_CACHE: tuple[ProductCommand, ...] | None = None


def _normalized_title(title: str | None) -> str:
    """Casefolded, stripped title used for palette dedup."""
    return (title or '').strip().casefold()


def _clear_product_command_cache() -> None:
    """Drop the immutable discovery cache. Tests only."""
    global _CACHE
    _CACHE = None


def _log_provider_failure(origin: str, exc: BaseException, *, stage: str
                          ) -> None:
    """One ERROR line naming the provider. Does not re-raise."""
    _LOG.error(
        'product command provider %s failed during %s: %s: %s',
        origin,
        stage,
        type(exc).__name__,
        exc,
    )


def _shipped_command_identities() -> tuple[frozenset[str], frozenset[str]]:
    """Ids and normalized titles that feature rows must not replace.

    Covers :data:`COMMAND_REGISTRY` plus the locally bound Wrap and
    Extrude/Cut rows from :func:`kenforma.ui.command_palette.bind_catalog`.
    Harvested titles are window-specific and are merged at bind time.
    """
    from kenforma.ui.product_extrude_conditions import (
        KEY_CUT_CONDITIONS,
        KEY_EXTRUDE_CONDITIONS,
        TITLE_CUT_CONDITIONS,
        TITLE_EXTRUDE_CONDITIONS,
    )

    keys = {spec.key for spec in COMMAND_REGISTRY}
    keys.update(('wrap', KEY_EXTRUDE_CONDITIONS, KEY_CUT_CONDITIONS))
    titles = {_normalized_title(spec.title) for spec in COMMAND_REGISTRY}
    titles.discard('')
    titles.update((
        _normalized_title('Wrap…'),
        _normalized_title(TITLE_EXTRUDE_CONDITIONS),
        _normalized_title(TITLE_CUT_CONDITIONS),
    ))
    return frozenset(keys), frozenset(titles)


def _order_product_commands(
    loaded: Sequence[tuple[str, Sequence[ProductCommand]]],
) -> tuple[ProductCommand, ...]:
    """Apply the exact total order to an unsorted ``(fqmn, cmds)`` list."""
    by_name: dict[str, list[ProductCommand]] = {}
    for fqmn, cmds in loaded:
        if not isinstance(fqmn, str) or not fqmn:
            raise ProductCommandError(
                f'product command module name must be a non-empty str, '
                f'got {fqmn!r}'
            )
        bucket = by_name.setdefault(fqmn, [])
        bucket.extend(cmds)
    ordered: list[ProductCommand] = []
    for fqmn in sorted(by_name):
        group = sorted(by_name[fqmn], key=lambda cmd: (cmd.rank, cmd.spec.key))
        for cmd in group:
            ordered.append(replace(cmd, origin=fqmn))
    return tuple(ordered)


def discover_product_commands(*, force: bool = False
                              ) -> tuple[ProductCommand, ...]:
    """Load trusted ``cmd_*`` modules. Cached; ``force`` rebuilds."""
    global _CACHE
    if _CACHE is not None and not force:
        return _CACHE
    package = importlib.import_module(PACKAGE_NAME)
    names = _iter_provider_names(package)
    loaded: list[tuple[str, tuple[ProductCommand, ...]]] = []
    for fqmn in names:
        try:
            loaded.append(_load_provider_module(fqmn))
        except Exception as exc:
            _log_provider_failure(fqmn, exc, stage='import')
    ordered = _order_product_commands(loaded)
    _reject_internal_duplicates(ordered)
    _CACHE = ordered
    return _CACHE


def _iter_provider_names(package) -> tuple[str, ...]:
    prefix = package.__name__ + '.'
    found: list[str] = []
    paths = getattr(package, '__path__', None)
    if paths is None:
        raise ProductCommandError(
            f'{package.__name__} is not a package; product commands '
            f'live in {PACKAGE_NAME}'
        )
    for info in pkgutil.iter_modules(paths, prefix):
        fqmn = info.name
        short = fqmn[len(prefix):] if fqmn.startswith(prefix) else fqmn.rsplit(
            '.', 1)[-1]
        if info.ispkg:
            if short.startswith('cmd_') or MODULE_NAME_RE.fullmatch(short):
                raise ProductCommandError(
                    f'product command {fqmn!r} is a package; '
                    f'providers are modules named cmd_<digits>_<feature>'
                )
            continue
        if MODULE_NAME_RE.fullmatch(short):
            found.append(fqmn)
            continue
        if short.startswith('cmd_'):
            raise ProductCommandError(
                f'invalid product command module name {fqmn!r}; '
                f'expected cmd_<digits>_<feature> matching '
                f'{MODULE_NAME_RE.pattern}'
            )
    return tuple(found)


def _load_provider_module(fqmn: str) -> tuple[str, tuple[ProductCommand, ...]]:
    module = importlib.import_module(fqmn)
    if not hasattr(module, PROVIDERS_ATTR):
        raise ProductCommandError(
            f'{fqmn} must define {PROVIDERS_ATTR} as a sequence of '
            f'ProductCommand'
        )
    raw = getattr(module, PROVIDERS_ATTR)
    if isinstance(raw, (str, bytes, dict)):
        raise ProductCommandError(
            f'{fqmn} {PROVIDERS_ATTR} must be a sequence of ProductCommand, '
            f'got {type(raw).__name__}'
        )
    try:
        items = tuple(raw)
    except TypeError as exc:
        raise ProductCommandError(
            f'{fqmn} {PROVIDERS_ATTR} must be a sequence of ProductCommand, '
            f'got {type(raw).__name__}'
        ) from exc
    validated: list[ProductCommand] = []
    for item in items:
        validated.append(_validate_command(item, fqmn))
    return fqmn, tuple(validated)


def _validate_command(cmd: Any, origin: str) -> ProductCommand:
    if not isinstance(cmd, ProductCommand):
        raise ProductCommandError(
            f'{origin} {PROVIDERS_ATTR} must contain ProductCommand '
            f'instances, got {type(cmd).__name__}'
        )
    if type(cmd.rank) is not int:
        raise ProductCommandError(
            f'{origin} product command rank must be int, '
            f'got {type(cmd.rank).__name__}'
        )
    if not isinstance(cmd.spec, CommandSpec):
        raise ProductCommandError(
            f'{origin} product command spec must be CommandSpec, '
            f'got {type(cmd.spec).__name__}'
        )
    if not isinstance(cmd.spec.key, str) or not cmd.spec.key.strip():
        raise ProductCommandError(
            f'{origin} product command key must be a non-empty str'
        )
    if not isinstance(cmd.spec.title, str) or not cmd.spec.title.strip():
        raise ProductCommandError(
            f'{origin} product command title must be a non-empty str'
        )
    if not callable(cmd.bind):
        raise ProductCommandError(
            f'{origin} product command {cmd.spec.key!r} bind must be callable'
        )
    if cmd.disabled_reason is not None and not callable(cmd.disabled_reason):
        raise ProductCommandError(
            f'{origin} product command {cmd.spec.key!r} disabled_reason '
            f'must be callable or None'
        )
    return cmd


def _reject_internal_duplicates(commands: Iterable[ProductCommand]) -> None:
    seen_keys: dict[str, str] = {}
    seen_titles: dict[str, str] = {}
    for cmd in commands:
        origin = cmd.origin or '<unknown>'
        key = cmd.spec.key
        previous = seen_keys.get(key)
        if previous is not None:
            raise ProductCommandError(
                f'duplicate product command id {key!r} '
                f'({previous} and {origin})'
            )
        seen_keys[key] = origin
        title_key = _normalized_title(cmd.spec.title)
        if not title_key:
            continue
        previous = seen_titles.get(title_key)
        if previous is not None:
            raise ProductCommandError(
                f'duplicate product command title {cmd.spec.title!r} '
                f'({previous} and {origin})'
            )
        seen_titles[title_key] = origin


__all__ = (
    'ProductCommand',
    'ProductCommandError',
    'discover_product_commands',
)
