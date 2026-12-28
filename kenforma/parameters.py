"""First-class sweepable design parameters (``Part.param``) & CLI override scope.

Zero eager OpenCASCADE imports. Uses ``contextvars.ContextVar`` so nested or
concurrent ``KenformaRunner.run(..., params=...)`` calls remain isolated.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import re
from typing import Any, Iterator, Mapping, Optional, Sequence

import pint

_PARAM_OVERRIDES: ContextVar[dict[str, Any]] = ContextVar(
    '_KENFORMA_PARAM_OVERRIDES',
    default={},
)

_IDENT_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')
_NUM_UNIT_RE = re.compile(
    r'^([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*([A-Za-z°µμ][A-Za-z0-9_/*^-]*)$'
)
_INT_RE = re.compile(r'^[+-]?\d+$')
_FLOAT_RE = re.compile(r'^[+-]?(?:\d+\.\d*|\.\d+|\d+[eE][+-]?\d+|\d+\.\d*[eE][+-]?\d+)$')

_UNIT_ALIASES: dict[str, str] = {
    'mm': 'millimeter',
    'millimeter': 'millimeter',
    'millimeters': 'millimeter',
    'cm': 'centimeter',
    'centimeter': 'centimeter',
    'centimeters': 'centimeter',
    'm': 'meter',
    'meter': 'meter',
    'meters': 'meter',
    'um': 'micrometer',
    'µm': 'micrometer',
    'μm': 'micrometer',
    'in': 'inch',
    'inch': 'inch',
    'inches': 'inch',
    'ft': 'foot',
    'foot': 'foot',
    'feet': 'foot',
    'deg': 'degree',
    'degree': 'degree',
    'degrees': 'degree',
    '°': 'degree',
    'rad': 'radian',
    'radian': 'radian',
    'radians': 'radian',
}


@dataclass(frozen=True)
class DesignParam:
    """Metadata and resolved value for a declared sweepable ``Part.param``."""

    name: str
    default: Any
    value: Any
    bounds: Optional[tuple[Any, Any]] = None
    description: str = ''
    overridden: bool = False


def current_param_overrides() -> dict[str, Any]:
    """Return a copy of the active ``param_override_scope`` mapping."""
    return dict(_PARAM_OVERRIDES.get())


@contextmanager
def param_override_scope(overrides: Optional[Mapping[str, Any]]) -> Iterator[dict[str, Any]]:
    """Temporarily bind ``Part.param`` overrides for the current execution context."""
    if not overrides:
        yield dict(_PARAM_OVERRIDES.get())
        return
    merged = dict(_PARAM_OVERRIDES.get())
    merged.update(overrides)
    token = _PARAM_OVERRIDES.set(merged)
    try:
        yield dict(merged)
    finally:
        _PARAM_OVERRIDES.reset(token)


def parse_param_override(spec: str) -> tuple[str, Any]:
    """Parse ``KEY=VAL`` (e.g. ``boss_r=15mm``, ``w=0.5in``, ``angle=45deg``, ``count=6``)."""
    from kenforma.units import Q_

    if '=' not in str(spec):
        raise ValueError(f'Invalid --param {spec!r}: expected KEY=VAL')
    key, raw_val = str(spec).split('=', 1)
    key = key.strip()
    raw_val = raw_val.strip()
    if not _IDENT_RE.match(key):
        raise ValueError(f'Invalid parameter name {key!r} in --param {spec!r}')
    if not raw_val:
        raise ValueError(f'Empty value for parameter {key!r} in --param {spec!r}')

    low = raw_val.lower()
    if low == 'true':
        return key, True
    if low == 'false':
        return key, False
    if _INT_RE.match(raw_val):
        return key, int(raw_val)
    if _FLOAT_RE.match(raw_val):
        return key, float(raw_val)

    m = _NUM_UNIT_RE.match(raw_val)
    if m is not None:
        num = float(m.group(1))
        unit_tok = m.group(2)
        unit_name = _UNIT_ALIASES.get(unit_tok.lower(), unit_tok)
        try:
            qty = Q_(num, unit_name)
        except Exception as exc:
            raise ValueError(f'Unknown unit {unit_tok!r} in --param {spec!r}') from exc
        if not isinstance(qty, pint.Quantity):
            raise ValueError(f'Invalid quantity {raw_val!r} in --param {spec!r}')
        return key, qty

    return key, raw_val


def parse_param_overrides(specs: Optional[Sequence[str]]) -> dict[str, Any]:
    """Parse a sequence of ``KEY=VAL`` strings into an override dict."""
    out: dict[str, Any] = {}
    for spec in specs or ():
        k, v = parse_param_override(spec)
        out[k] = v
    return out


def _coerce_override(name: str, default: Any, override: Any) -> Any:
    """Validate and coerce an override value against ``default``'s type/dimensionality."""
    if isinstance(default, pint.Quantity):
        if not isinstance(override, pint.Quantity):
            raise TypeError(
                f'Parameter {name!r} expects a Pint Quantity compatible with '
                f'{default.units}, got {type(override).__name__} ({override!r})'
            )
        if not override.is_compatible_with(default.units):
            raise ValueError(
                f'Parameter {name!r} unit mismatch: override {override.units} '
                f'is incompatible with default {default.units}'
            )
        return override.to(default.units)

    if isinstance(override, pint.Quantity):
        raise TypeError(
            f'Parameter {name!r} expects a scalar {type(default).__name__}, '
            f'got Quantity ({override!r})'
        )
    if isinstance(default, bool):
        if not isinstance(override, bool):
            raise TypeError(f'Parameter {name!r} expects bool, got {type(override).__name__}')
        return override
    if isinstance(default, int):
        if isinstance(override, bool) or not isinstance(override, int):
            raise TypeError(f'Parameter {name!r} expects int, got {type(override).__name__}')
        return int(override)
    if isinstance(default, float):
        if isinstance(override, bool) or not isinstance(override, (int, float)):
            raise TypeError(f'Parameter {name!r} expects float, got {type(override).__name__}')
        return float(override)
    return override


def _validate_bounds(name: str, value: Any, bounds: Optional[tuple[Any, Any]]) -> None:
    if bounds is None:
        return
    if not isinstance(bounds, (tuple, list)) or len(bounds) != 2:
        raise ValueError(f'Parameter {name!r} bounds must be a (min, max) pair, got {bounds!r}')
    lo, hi = bounds
    if isinstance(value, pint.Quantity):
        for bound_val in (lo, hi):
            if bound_val is None:
                continue
            if not isinstance(bound_val, pint.Quantity):
                raise TypeError(
                    f'Parameter {name!r} bounds must be Pint Quantities compatible with {value.units}'
                )
            if not bound_val.is_compatible_with(value.units):
                raise ValueError(
                    f'Parameter {name!r} bound {bound_val} is incompatible with {value.units}'
                )
        if lo is not None and value < lo:
            raise ValueError(f'Parameter {name!r} value {value} is below lower bound {lo}')
        if hi is not None and value > hi:
            raise ValueError(f'Parameter {name!r} value {value} exceeds upper bound {hi}')
        return

    if lo is not None and value < lo:
        raise ValueError(f'Parameter {name!r} value {value!r} is below lower bound {lo!r}')
    if hi is not None and value > hi:
        raise ValueError(f'Parameter {name!r} value {value!r} exceeds upper bound {hi!r}')


class PartParamMixin:
    """Mixin adding first-class sweepable design parameters to :class:`Part`."""

    def param(
        self,
        name: str,
        default: Any,
        *,
        bounds: Optional[tuple[Any, Any]] = None,
        description: str = '',
    ) -> Any:
        """Declare a named sweepable parameter and return its active value."""
        if not isinstance(name, str) or not _IDENT_RE.match(name):
            raise ValueError(f'Parameter name must be a valid identifier, got {name!r}')
        overrides = _PARAM_OVERRIDES.get()
        overridden = name in overrides
        value = _coerce_override(name, default, overrides[name]) if overridden else default
        _validate_bounds(name, value, bounds)
        store = self.__dict__.get('_design_params')
        if store is None:
            store = {}
            self._design_params = store
        store[name] = DesignParam(
            name=name,
            default=default,
            value=value,
            bounds=tuple(bounds) if bounds is not None else None,
            description=str(description),
            overridden=overridden,
        )
        return value

    def design_params(self) -> dict[str, DesignParam]:
        """Return a mapping of all declared ``Part.param`` entries on this part."""
        store = self.__dict__.get('_design_params')
        return dict(store) if store else {}
