"""Content-addressed disk + in-memory cache for converged sketch solves.

Keyed by SHA-256 of canonical topology, initial variable seeds, display units,
solver config, and driving constraint expressions (entity tags + SI targets).
Env overrides: ``KENFORMA_DISABLE_SKETCH_CACHE=1``, ``KENFORMA_SKETCH_CACHE_DIR``.
"""

from __future__ import annotations

import contextlib
import contextvars
import enum
import hashlib
import json
import numbers
import os
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any, Optional

from kenforma.solver.constraints import _unwrap_sketch_geom

_SCHEMA_VERSION = 4
_MEM_MAX_ENTRIES = 512
_MEM_LOCK = threading.Lock()
_MEM_CACHE: OrderedDict[str, dict[str, Any]] = OrderedDict()
_DISK_CACHE_ACTIVE: contextvars.ContextVar[bool] = contextvars.ContextVar(
    '_kenforma_sketch_disk_cache_active', default=False,
)


def sketch_disk_cache_active() -> bool:
    """True inside ``sketch_disk_cache_scope()`` (e.g. ``KenformaRunner.run()``)."""
    return bool(_DISK_CACHE_ACTIVE.get())


@contextlib.contextmanager
def sketch_disk_cache_scope(enabled: bool = True):
    """Enable (or disable) the solved-sketch disk cache for this call scope."""
    token = _DISK_CACHE_ACTIVE.set(bool(enabled))
    try:
        yield
    finally:
        _DISK_CACHE_ACTIVE.reset(token)


class _Uncacheable(Exception):
    """Raised when a sketch/constraint contains non-canonical objects."""


def cache_enabled() -> bool:
    flag = os.environ.get('KENFORMA_DISABLE_SKETCH_CACHE', '').strip().lower()
    return flag not in ('1', 'true', 'yes', 'on')


def cache_dir() -> Path:
    override = os.environ.get('KENFORMA_SKETCH_CACHE_DIR', '').strip()
    if override:
        return Path(override)
    xdg = os.environ.get('XDG_CACHE_HOME', '').strip()
    return (Path(xdg) if xdg else (Path.home() / '.cache')) / 'kenforma' / 'sketch_solve'


def clear_memory_cache() -> None:
    with _MEM_LOCK:
        _MEM_CACHE.clear()


def _build_entity_map(sketch) -> tuple[dict[int, str], list[Any]]:
    emap: dict[int, str] = {}
    origin = getattr(sketch, 'origin', None)
    if origin is not None:
        emap[id(_unwrap_sketch_geom(origin))] = 'origin'

    def _items(attr: str):
        raw = getattr(sketch, attr, None)
        if not raw:
            return []
        return list(raw.items()) if isinstance(raw, dict) else [
            (str(i), obj) for i, obj in enumerate(raw)
        ]

    def _pt(pt) -> str:
        return 'none' if pt is None else emap.get(id(_unwrap_sketch_geom(pt)), '?')

    for name, pt in _items('_points'):
        emap[id(_unwrap_sketch_geom(pt))] = f'pt:{name}'
    entities: list[Any] = []
    for name, ln in _items('_lines'):
        tag = f'ln:{name}'
        emap[id(_unwrap_sketch_geom(ln))] = tag
        entities.append([tag, _pt(getattr(ln, 'start', None)), _pt(getattr(ln, 'end', None))])
    for name, ci in _items('_circles'):
        tag = f'ci:{name}'
        emap[id(_unwrap_sketch_geom(ci))] = tag
        entities.append([tag, _pt(getattr(ci, 'center', None))])
    for name, ar in _items('_arcs'):
        tag = f'ar:{name}'
        emap[id(_unwrap_sketch_geom(ar))] = tag
        entities.append([
            tag, _pt(getattr(ar, 'center', None)), _pt(getattr(ar, 'start', None)),
            _pt(getattr(ar, 'end', None)), bool(getattr(ar, 'ccw', True)),
        ])
    for attr, prefix in (('_ellipses', 'el'), ('_parabolas', 'pb'),
                         ('_splines', 'sp'), ('_style_splines', 'ss'),
                         ('_curves', 'cv'), ('_polylines', 'pl')):
        for name, obj in _items(attr):
            tag = f'{prefix}:{name}'
            emap[id(_unwrap_sketch_geom(obj))] = tag
            entities.append([tag])
    return emap, entities


def _canon(obj: Any, emap: dict[int, str]) -> Any:
    if obj is None:
        return None
    if isinstance(obj, bool):
        return ['b', obj]
    if isinstance(obj, enum.Enum):
        return ['enum', type(obj).__name__, _canon(obj.value, emap)]
    if isinstance(obj, numbers.Real):
        return ['f', repr(float(obj))]
    if isinstance(obj, str):
        return ['s', obj]
    if hasattr(obj, 'to_base_units') and hasattr(obj, 'magnitude'):
        try:
            q = obj.to_base_units()
            return ['q', repr(float(q.magnitude)), str(q.units)]
        except (TypeError, ValueError, AttributeError) as exc:
            raise _Uncacheable() from exc
    unwrapped = _unwrap_sketch_geom(obj)
    uid = id(unwrapped)
    if uid in emap:
        return ['e', emap[uid]]
    if isinstance(obj, (list, tuple)):
        return ['seq', [_canon(x, emap) for x in obj]]
    if isinstance(obj, (set, frozenset)):
        items = [_canon(x, emap) for x in obj]
        items.sort(key=lambda item: json.dumps(item, separators=(',', ':'), sort_keys=True))
        return ['set', items]
    if isinstance(obj, dict):
        return ['dict', [[str(k), _canon(v, emap)]
                         for k, v in sorted(obj.items()) if k != 'at']]
    if hasattr(obj, 'kind') and hasattr(obj, 'lhs'):
        return [
            'expr', str(obj.kind),
            _canon(getattr(obj, 'lhs', None), emap),
            _canon(getattr(obj, 'rhs', None), emap),
            _canon(getattr(obj, 'value', None), emap),
            _canon(getattr(obj, 'params', None) or {}, emap),
        ]
    if hasattr(obj, 'tolist') and not isinstance(obj, (bytes, bytearray)):
        try:
            return ['arr', _canon(obj.tolist(), emap)]
        except Exception as exc:
            raise _Uncacheable() from exc
    raise _Uncacheable()


def sketch_solve_cache_key(sketch, var_reg, config) -> Optional[str]:
    """Return a SHA-256 hex digest for ``sketch`` + ``var_reg`` + ``config``."""
    try:
        emap, entities = _build_entity_map(sketch)
        units = getattr(sketch, 'units', None)
        payload = {
            'v': _SCHEMA_VERSION,
            'u': [str(getattr(units, 'length', '')), str(getattr(units, 'angle', ''))],
            'tol': repr(float(config.tol)),
            'hier': bool(config.hierarchical),
            'vars': [[v.name, repr(float(v.value)), bool(v.fixed)] for v in var_reg.all_vars],
            'ents': entities,
            'cons': [
                _canon(expr, emap)
                for expr in (getattr(sketch, 'constraints', ()) or ())
                if not getattr(expr, 'is_reference', False)
            ],
        }
        return hashlib.sha256(
            json.dumps(payload, separators=(',', ':'), sort_keys=True).encode('utf-8'),
        ).hexdigest()
    except (_Uncacheable, TypeError, ValueError, AttributeError):
        return None


def lookup_sketch_solve(key: str, var_names: list[str]) -> Optional[dict[str, Any]]:
    """Load a cached solve record from memory or disk, or return None."""
    if not key or not cache_enabled():
        return None
    with _MEM_LOCK:
        entry = _MEM_CACHE.get(key)
        if entry is not None:
            _MEM_CACHE.move_to_end(key)
            if entry.get('var_names') == var_names:
                return entry
    path = cache_dir() / f'{key}.json'
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError, TypeError):
        return None
    if (not isinstance(raw, dict) or raw.get('v') != _SCHEMA_VERSION
            or raw.get('var_names') != var_names
            or not isinstance(raw.get('values'), list)
            or len(raw['values']) != len(var_names)
            or not isinstance(raw.get('n_groups'), int)
            or not isinstance(raw.get('layers_solved'), list)
            or not isinstance(raw.get('warnings'), list)):
        return None
    with _MEM_LOCK:
        _MEM_CACHE[key] = raw
        _MEM_CACHE.move_to_end(key)
        while len(_MEM_CACHE) > _MEM_MAX_ENTRIES:
            _MEM_CACHE.popitem(last=False)
    return raw


def store_sketch_solve(
    key: str, var_names: list[str], values: list[float], *,
    system_status_value: str, jacobian_rank: int, dof_after: int,
    residual: float, hinge_lock: str, n_groups: int = 0,
    layers_solved: tuple[str, ...] = (),
    warnings: tuple[str, ...] = (),
) -> None:
    """Persist a cleanly converged solve record atomically to memory + disk."""
    if not key or not cache_enabled():
        return
    record = {
        'v': _SCHEMA_VERSION, 'var_names': list(var_names),
        'values': [float(x) for x in values], 'system_status': str(system_status_value),
        'jacobian_rank': int(jacobian_rank), 'dof_after': int(dof_after),
        'residual': float(residual), 'hinge_lock': str(hinge_lock),
        'n_groups': int(n_groups), 'layers_solved': [str(x) for x in layers_solved],
        'warnings': [str(w) for w in warnings],
    }
    with _MEM_LOCK:
        _MEM_CACHE[key] = record
        _MEM_CACHE.move_to_end(key)
        while len(_MEM_CACHE) > _MEM_MAX_ENTRIES:
            _MEM_CACHE.popitem(last=False)
    try:
        cdir = cache_dir()
        cdir.mkdir(parents=True, exist_ok=True)
        tmp = cdir / f'{key}.tmp.{os.getpid()}.{threading.get_ident()}'
        tmp.write_text(json.dumps(record, separators=(',', ':')), encoding='utf-8')
        os.replace(tmp, cdir / f'{key}.json')
    except OSError:
        pass
