"""
kenforma.features.registry
==========================
Pure-Python feature plugin registry (zero OCC/Qt/OpenGL imports).

A feature plugin declares a :class:`FeatureSpec` and registers it with
:func:`register_feature`. Heavy backend hooks (``occ_eval``, ``sdf_emit``)
are stored as lazy ``"pkg.mod:attr"`` dotted strings and resolved via
:func:`resolve_hook` only when the corresponding backend runs.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import importlib
import pkgutil
from typing import Any, Callable


@dataclass(frozen=True)
class FeatureSpec:
    """Declarative specification for a self-registering Kenforma feature."""

    kind: str
    part_method: str | None = None
    part_builder: Callable[..., Any] | None = None
    propagate: Callable[..., None] | None = None
    occ_eval: str | None = None
    sdf_emit: str | None = None
    format_spec_shipped: bool = True
    is_body_op: bool = False
    is_boolean: bool = False
    modifies_faces: bool = True

    def __call__(self, target: Callable[..., Any]) -> Callable[..., Any]:
        """Support ``@register_feature(FeatureSpec(...))`` decorator usage."""
        if self.part_builder is None and callable(target):
            updated = replace(self, part_builder=target)
            if _REGISTRY.get(self.kind) is self:
                _REGISTRY[self.kind] = updated
        return target


_REGISTRY: dict[str, FeatureSpec] = {}
_DISCOVERED: bool = False
_DISCOVERING: bool = False


def register_feature(spec: FeatureSpec) -> FeatureSpec:
    """Register *spec* under ``spec.kind``, refusing duplicates.

    May be called directly (``register_feature(FeatureSpec(...))``) or
    used as a decorator (``@register_feature(FeatureSpec(...))``).
    """
    if not isinstance(spec, FeatureSpec):
        raise TypeError(
            f'register_feature expects a FeatureSpec, got {type(spec).__name__}'
        )
    if not isinstance(spec.kind, str) or not spec.kind.strip():
        raise ValueError('FeatureSpec.kind must be a non-empty string')
    if spec.kind in _REGISTRY:
        raise ValueError(
            f'Feature kind {spec.kind!r} is already registered'
        )
    _REGISTRY[spec.kind] = spec
    return spec


def unregister_feature(kind: str) -> FeatureSpec | None:
    """Remove *kind* from the registry (intended for test teardown)."""
    return _REGISTRY.pop(kind, None)


def discover_features() -> dict[str, FeatureSpec]:
    """Import all plugin modules under ``kenforma.features`` once (cached)."""
    global _DISCOVERED, _DISCOVERING
    if not _DISCOVERED and not _DISCOVERING:
        _DISCOVERING = True
        try:
            import kenforma.features as pkg

            pkg_path = getattr(pkg, '__path__', None)
            if pkg_path is not None:
                for modinfo in pkgutil.iter_modules(pkg_path):
                    name = modinfo.name
                    if name == 'registry' or name.startswith('_'):
                        continue
                    importlib.import_module(f'kenforma.features.{name}')
            _DISCOVERED = True
        finally:
            _DISCOVERING = False
    return dict(_REGISTRY)


def get_feature(kind: str) -> FeatureSpec | None:
    """Return the registered :class:`FeatureSpec` for *kind*, or ``None``."""
    discover_features()
    return _REGISTRY.get(kind)


def all_features() -> dict[str, FeatureSpec]:
    """Return a shallow copy of all registered feature specs."""
    return discover_features()


def plugin_face_modifying_methods() -> frozenset[str]:
    """Return ``part_method`` names of registered plugins that modify faces."""
    return frozenset(
        spec.part_method
        for spec in discover_features().values()
        if spec.part_method and spec.modifies_faces
    )


def plugin_non_face_moving_methods() -> frozenset[str]:
    """Return ``part_method`` names of registered plugins that do not move faces."""
    return frozenset(
        spec.part_method
        for spec in discover_features().values()
        if spec.part_method and not spec.modifies_faces
    )


def resolve_hook(dotted: str) -> Callable[..., Any]:
    """Lazily resolve a ``"pkg.mod:attr"`` hook string to a callable."""
    if not isinstance(dotted, str) or ':' not in dotted:
        raise ValueError(
            f'Hook path must have the form "pkg.mod:attr", got {dotted!r}'
        )
    module_name, attr_path = dotted.split(':', 1)
    if not module_name or not attr_path:
        raise ValueError(
            f'Hook path must have the form "pkg.mod:attr", got {dotted!r}'
        )
    obj: Any = importlib.import_module(module_name)
    for part in attr_path.split('.'):
        obj = getattr(obj, part)
    if not callable(obj):
        raise TypeError(
            f'Resolved hook {dotted!r} is not callable ({type(obj).__name__})'
        )
    return obj
