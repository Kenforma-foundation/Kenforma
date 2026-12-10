"""
kenforma.part.configurations
============================
Parametric Part Configurations, Design Tables (CSV/JSON), inheritance,
and lightweight Assembly configuration resolution.

Pure Python — zero OCC, PyQt6, or OpenGL imports. Integrates cleanly
alongside :mod:`kenforma.part.configuration` and
:mod:`kenforma.assembly.configuration`.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
import io
import json
import math
from pathlib import Path
import re
from typing import Any, Callable, Mapping, Optional, Sequence

import numpy as np
import pint

from kenforma.units import meter, radian

_UREG = meter._REGISTRY


_UNIT_HEADER_RE = re.compile(r'^([^\[\]]+?)\s*\[([^\[\]]+)\]\s*$')
_VALID_DIM_KINDS = frozenset({'length', 'angle'})


def _validate_dimensional_value(name: str, value: Any, kind: str) -> pint.Quantity:
    """Enforce strict Pint Quantity for dimensional configuration parameters."""
    if not isinstance(value, pint.Quantity):
        raise TypeError(
            f'Configuration parameter {name!r} ({kind}) requires a Pint '
            f'Quantity (e.g. 10 * mm or 45 * degree), got {type(value).__name__}'
        )
    target = meter if kind == 'length' else radian
    try:
        mag = float(value.to(target).magnitude)
    except pint.DimensionalityError as exc:
        raise TypeError(
            f'Configuration parameter {name!r} requires {kind} dimensionality, '
            f'got {value.units!r}'
        ) from exc
    if not math.isfinite(mag):
        raise ValueError(f'Configuration parameter {name!r} must be finite')
    return value


def _encode_value(val: Any) -> Any:
    if isinstance(val, pint.Quantity):
        return {
            '__quantity__': True,
            'magnitude': float(val.magnitude),
            'units': str(val.units),
        }
    return val


def _decode_value(val: Any) -> Any:
    if isinstance(val, dict) and val.get('__quantity__') is True:
        return _UREG.Quantity(float(val['magnitude']), str(val['units']))
    return val


def _parse_scalar(text: str) -> Any:
    s = text.strip()
    if s == '':
        return None
    low = s.lower()
    if low == 'true':
        return True
    if low == 'false':
        return False
    try:
        return int(s)
    except ValueError:
        pass
    try:
        return float(s)
    except ValueError:
        return s


# ── ConfigurationSpec & DesignTable ──────────────────────────────────────────

@dataclass(frozen=True)
class ConfigurationSpec:
    """One named parametric configuration row with optional parent inheritance."""

    name: str
    params: Mapping[str, Any] = field(default_factory=dict)
    suppressed_features: frozenset[str] = field(default_factory=frozenset)
    parent: Optional[str] = None
    description: str = ''
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError('ConfigurationSpec.name must be a non-empty string')
        if self.parent is not None:
            if not isinstance(self.parent, str) or not self.parent.strip():
                raise ValueError('ConfigurationSpec.parent must be a non-empty string or None')
            if self.parent == self.name:
                raise ValueError(
                    f'Configuration {self.name!r} cannot inherit from itself (cycle)'
                )
        object.__setattr__(self, 'params', dict(self.params))
        object.__setattr__(self, 'suppressed_features', frozenset(self.suppressed_features))
        object.__setattr__(self, 'metadata', dict(self.metadata))


class DesignTable:
    """Parametric part-family configuration table with inheritance & CSV/JSON I/O.

    Parameters
    ----------
    configs : sequence of ConfigurationSpec, optional
        Initial configuration rows.
    dimensional_params : mapping of str -> {'length', 'angle'}, optional
        Parameters that must always be supplied as Pint Quantities of the
        declared dimensionality (bare floats/ints raise ``TypeError``).
    name : str
        Table name for serialization metadata.
    """

    def __init__(
        self,
        configs: Sequence[ConfigurationSpec] = (),
        *,
        dimensional_params: Optional[Mapping[str, str]] = None,
        name: str = 'DesignTable',
    ) -> None:
        self.name = str(name)
        self._dim_params: dict[str, str] = {}
        if dimensional_params:
            for k, kind in dimensional_params.items():
                if kind not in _VALID_DIM_KINDS:
                    raise ValueError(
                        f'dimensional_params[{k!r}] must be one of '
                        f'{sorted(_VALID_DIM_KINDS)}, got {kind!r}'
                    )
                self._dim_params[str(k)] = str(kind)
        self._configs: dict[str, ConfigurationSpec] = {}
        for spec in configs:
            self.add(spec)

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(self._configs.keys())

    @property
    def dimensional_params(self) -> dict[str, str]:
        return dict(self._dim_params)

    def __len__(self) -> int:
        return len(self._configs)

    def __contains__(self, name: object) -> bool:
        return name in self._configs

    def add(self, spec: ConfigurationSpec) -> None:
        """Register *spec*, validating dimensional Pint quantities."""
        if not isinstance(spec, ConfigurationSpec):
            raise TypeError(f'Expected ConfigurationSpec, got {type(spec).__name__}')
        if spec.name in self._configs:
            raise ValueError(f'Configuration {spec.name!r} already exists in DesignTable')
        for k, v in spec.params.items():
            kind = self._dim_params.get(k)
            if kind is not None:
                _validate_dimensional_value(k, v, kind)
        self._configs[spec.name] = spec

    def get(self, name: str) -> ConfigurationSpec:
        if name not in self._configs:
            raise KeyError(f'Unknown configuration {name!r}')
        return self._configs[name]

    def resolve(self, name: str) -> ConfigurationSpec:
        """Resolve *name* through its parent inheritance chain (cycle-checked)."""
        if name not in self._configs:
            raise KeyError(f'Unknown configuration {name!r}')
        chain: list[ConfigurationSpec] = []
        seen: set[str] = set()
        cur: Optional[str] = name
        while cur is not None:
            if cur in seen:
                cycle = ' -> '.join([c.name for c in chain] + [cur])
                raise ValueError(f'Configuration inheritance cycle detected: {cycle}')
            if cur not in self._configs:
                raise KeyError(
                    f'Configuration {chain[-1].name!r} inherits from unknown parent {cur!r}'
                )
            seen.add(cur)
            spec = self._configs[cur]
            chain.append(spec)
            cur = spec.parent

        merged_params: dict[str, Any] = {}
        merged_suppressed: set[str] = set()
        merged_meta: dict[str, Any] = {}
        for spec in reversed(chain):
            merged_params.update(spec.params)
            merged_suppressed.update(spec.suppressed_features)
            merged_meta.update(spec.metadata)

        for k, kind in self._dim_params.items():
            if k in merged_params:
                _validate_dimensional_value(k, merged_params[k], kind)

        leaf = self._configs[name]
        return ConfigurationSpec(
            name=leaf.name,
            params=merged_params,
            suppressed_features=frozenset(merged_suppressed),
            parent=leaf.parent,
            description=leaf.description,
            metadata=merged_meta,
        )

    def build_part(
        self,
        factory: Callable[..., Any],
        config_name: str,
        **extra_kwargs: Any,
    ) -> Any:
        """Build a Part by invoking *factory* with resolved overrides & suppressions."""
        resolved = self.resolve(config_name)
        kwargs = dict(resolved.params)
        kwargs.update(extra_kwargs)
        part = factory(**kwargs)

        if resolved.suppressed_features:
            for feat_name in sorted(resolved.suppressed_features):
                node = part.get_feature(feat_name) if hasattr(part, 'get_feature') else None
                if node is None:
                    raise KeyError(
                        f'Configuration {config_name!r} suppresses unknown '
                        f'feature {feat_name!r} on part {getattr(part, "name", "?")!r}'
                    )
                if hasattr(part, 'suppress'):
                    part.suppress(feat_name)
                else:
                    node.suppressed = True
            if hasattr(part, '_rebuild_face_registry'):
                part._rebuild_face_registry()

        part._active_design_config = config_name
        return part

    # ── JSON serialization ───────────────────────────────────────────────────

    def to_dict(self) -> dict[str, Any]:
        return {
            'schema_version': 1,
            'name': self.name,
            'dimensional_params': dict(self._dim_params),
            'configs': [
                {
                    'name': s.name,
                    'parent': s.parent,
                    'description': s.description,
                    'suppressed_features': sorted(s.suppressed_features),
                    'params': {k: _encode_value(v) for k, v in s.params.items()},
                    'metadata': dict(s.metadata),
                }
                for s in self._configs.values()
            ],
        }

    def to_json(self, path: Optional[Path | str] = None) -> str:
        text = json.dumps(self.to_dict(), indent=2, sort_keys=False)
        if path is not None:
            Path(path).write_text(text, encoding='utf-8')
        return text

    @classmethod
    def from_json(cls, text_or_path: str | Path) -> 'DesignTable':
        if isinstance(text_or_path, Path) or (
            isinstance(text_or_path, str)
            and not text_or_path.lstrip().startswith('{')
            and Path(text_or_path).is_file()
        ):
            raw = Path(text_or_path).read_text(encoding='utf-8')
        else:
            raw = str(text_or_path)
        data = json.loads(raw)
        dim_params = data.get('dimensional_params') or {}
        table = cls(dimensional_params=dim_params, name=data.get('name', 'DesignTable'))
        for row in data.get('configs', ()):
            params = {k: _decode_value(v) for k, v in (row.get('params') or {}).items()}
            table.add(ConfigurationSpec(
                name=row['name'],
                params=params,
                suppressed_features=frozenset(row.get('suppressed_features') or ()),
                parent=row.get('parent'),
                description=row.get('description', ''),
                metadata=row.get('metadata') or {},
            ))
        return table

    # ── CSV serialization ────────────────────────────────────────────────────

    def to_csv(self, path: Optional[Path | str] = None) -> str:
        """Export as a SolidWorks-style CSV table with ``param [unit]`` headers."""
        param_units: dict[str, Optional[str]] = {}
        for spec in self._configs.values():
            for k, v in spec.params.items():
                if k not in param_units:
                    param_units[k] = str(v.units) if isinstance(v, pint.Quantity) else None
                elif param_units[k] is None and isinstance(v, pint.Quantity):
                    param_units[k] = str(v.units)

        param_keys = list(param_units.keys())
        headers = ['config', 'parent', 'suppressed'] + [
            f'{k} [{param_units[k]}]' if param_units[k] else k for k in param_keys
        ]
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator='\n')
        writer.writerow(headers)
        for spec in self._configs.values():
            row = [
                spec.name,
                spec.parent or '',
                ';'.join(sorted(spec.suppressed_features)),
            ]
            for k in param_keys:
                if k not in spec.params:
                    row.append('')
                else:
                    v = spec.params[k]
                    u = param_units[k]
                    if isinstance(v, pint.Quantity) and u:
                        row.append(f'{float(v.to(u).magnitude):g}')
                    else:
                        row.append(str(v))
            writer.writerow(row)
        text = buf.getvalue()
        if path is not None:
            Path(path).write_text(text, encoding='utf-8')
        return text

    @classmethod
    def from_csv(
        cls,
        text_or_path: str | Path,
        *,
        dimensional_params: Optional[Mapping[str, str]] = None,
        name: str = 'DesignTable',
    ) -> 'DesignTable':
        if isinstance(text_or_path, Path) or (
            isinstance(text_or_path, str)
            and '\n' not in text_or_path
            and Path(text_or_path).is_file()
        ):
            raw = Path(text_or_path).read_text(encoding='utf-8')
        else:
            raw = str(text_or_path)
        reader = csv.DictReader(io.StringIO(raw))
        if not reader.fieldnames or 'config' not in reader.fieldnames:
            raise ValueError('DesignTable CSV requires a "config" column')

        col_specs: list[tuple[str, str, Optional[str]]] = []
        for col in reader.fieldnames:
            if col in ('config', 'parent', 'suppressed'):
                continue
            m = _UNIT_HEADER_RE.match(col)
            if m:
                col_specs.append((col, m.group(1).strip(), m.group(2).strip()))
            else:
                col_specs.append((col, col.strip(), None))

        table = cls(dimensional_params=dimensional_params, name=name)
        for row in reader:
            cfg_name = (row.get('config') or '').strip()
            if not cfg_name:
                continue
            parent_raw = (row.get('parent') or '').strip()
            parent = parent_raw if parent_raw else None
            sup_raw = (row.get('suppressed') or '').strip()
            suppressed = frozenset(
                tok.strip() for tok in sup_raw.split(';') if tok.strip()
            )
            params: dict[str, Any] = {}
            for col, pname, unit_str in col_specs:
                cell = (row.get(col) or '').strip()
                if cell == '':
                    continue
                if unit_str:
                    params[pname] = _UREG.Quantity(float(cell), unit_str)
                else:
                    params[pname] = _parse_scalar(cell)
            table.add(ConfigurationSpec(
                name=cfg_name,
                params=params,
                suppressed_features=suppressed,
                parent=parent,
            ))
        return table


# ── Lightweight Assembly Configuration Resolution ────────────────────────────

@dataclass(frozen=True)
class LightweightComponentRef:
    """Resolved component descriptor for selective / lightweight assembly load."""

    instance_name: str
    part_config: str
    suppressed: bool
    transform: np.ndarray
    source_path: Optional[str] = None
    loaded_geometry: bool = False


@dataclass(frozen=True)
class ResolvedAssemblyConfig:
    """Resolved state of an assembly under a named configuration."""

    assembly_name: str
    config_name: str
    lightweight: bool
    components: tuple[LightweightComponentRef, ...]
    active_instances: tuple[str, ...]
    suppressed_instances: tuple[str, ...]
    suppressed_mates: tuple[str, ...]
    component_configs: Mapping[str, str]

    def to_dict(self) -> dict[str, Any]:
        return {
            'assembly': self.assembly_name,
            'config': self.config_name,
            'lightweight': self.lightweight,
            'active_instances': list(self.active_instances),
            'suppressed_instances': list(self.suppressed_instances),
            'suppressed_mates': list(self.suppressed_mates),
            'component_configs': dict(self.component_configs),
            'components': [
                {
                    'instance': c.instance_name,
                    'part_config': c.part_config,
                    'suppressed': c.suppressed,
                    'loaded_geometry': c.loaded_geometry,
                    'source_path': c.source_path,
                }
                for c in self.components
            ],
        }


def resolve_assembly_configuration(
    assembly: Any,
    config_name: str,
    *,
    lightweight: bool = False,
    design_table: Optional[DesignTable] = None,
) -> ResolvedAssemblyConfig:
    """Resolve component configs and suppressions for an assembly configuration.

    Consults *design_table* (if supplied) and/or ``assembly._configurations``
    (native :class:`~kenforma.assembly.configuration.AssemblyConfiguration`).
    When ``lightweight=True``, suppressed instances are omitted from
    ``components`` and active components carry ``loaded_geometry=False`` so
    callers can defer heavy OCC B-Rep evaluation.
    """
    comp_cfg_overrides: dict[str, str] = {}
    inst_sup_overrides: dict[str, bool] = {}
    mate_sup_overrides: dict[str, bool] = {}

    found = False
    if design_table is not None and config_name in design_table:
        resolved = design_table.resolve(config_name)
        found = True
        for k, v in resolved.params.items():
            comp_cfg_overrides[str(k)] = str(v)
        for sname in resolved.suppressed_features:
            inst_sup_overrides[sname] = True
            mate_sup_overrides[sname] = True

    asm_configs = getattr(assembly, '_configurations', None) or {}
    if config_name in asm_configs:
        cfg = asm_configs[config_name]
        found = True
        for k, v in getattr(cfg, 'component_configs', {}).items():
            comp_cfg_overrides[str(k)] = str(v)
        for k, v in getattr(cfg, 'suppress_overrides', {}).items():
            inst_sup_overrides[str(k)] = bool(v)
        for k, v in getattr(cfg, 'mate_suppress_overrides', {}).items():
            mate_sup_overrides[str(k)] = bool(v)

    if not found and config_name != 'Default':
        raise KeyError(
            f'Assembly {getattr(assembly, "name", "?")!r} has no '
            f'configuration named {config_name!r}'
        )

    instances = list(getattr(assembly, 'instances', ()))
    mates = list(getattr(assembly, 'mates', ()))
    active_names: list[str] = []
    suppressed_names: list[str] = []
    comp_refs: list[LightweightComponentRef] = []
    resolved_comp_cfgs: dict[str, str] = {}

    for inst in instances:
        iname = inst.name
        sup = inst_sup_overrides.get(iname, bool(getattr(inst, 'suppressed', False)))
        part_cfg = comp_cfg_overrides.get(
            iname, str(getattr(inst, 'configuration', None) or 'Default'))
        resolved_comp_cfgs[iname] = part_cfg
        if sup:
            suppressed_names.append(iname)
            if lightweight:
                continue
        else:
            active_names.append(iname)

        src = getattr(inst, 'source_path', None)
        comp_refs.append(LightweightComponentRef(
            instance_name=iname,
            part_config=part_cfg,
            suppressed=sup,
            transform=np.asarray(inst.transform, dtype=np.float64).copy(),
            source_path=str(src) if src is not None else None,
            loaded_geometry=(not lightweight) and (getattr(inst, 'part', None) is not None),
        ))

    sup_mates: list[str] = []
    for idx, mc in enumerate(mates):
        mname = getattr(mc, 'name', '') or f'mate_{idx}'
        if mate_sup_overrides.get(mname, bool(getattr(mc, 'suppressed', False))):
            sup_mates.append(mname)

    return ResolvedAssemblyConfig(
        assembly_name=str(getattr(assembly, 'name', '')),
        config_name=config_name,
        lightweight=bool(lightweight),
        components=tuple(comp_refs),
        active_instances=tuple(active_names),
        suppressed_instances=tuple(suppressed_names),
        suppressed_mates=tuple(sup_mates),
        component_configs=resolved_comp_cfgs,
    )
