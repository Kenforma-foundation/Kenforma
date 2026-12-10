"""Recursive assembly configuration & derived-variant resolver.

Resolves hierarchical configuration inheritance (parent -> derived variant),
suppression/unsuppression overrides, flexible subassembly flags, and recursive
subassembly configuration propagation with deterministic cycle detection and
SHA-256 variant fingerprinting.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from typing import Any, Mapping


class ConfigCycleError(ValueError):
    """Raised when configuration inheritance forms a cycle."""


class AssemblyCycleError(ValueError):
    """Raised when recursive subassembly references form a cycle."""


@dataclass(frozen=True)
class ComponentRef:
    """One child component or subassembly instance inside an assembly node."""

    instance_id: str
    part_or_asm_id: str
    active_config: str = "Default"
    suppressed: bool = False
    flexible: bool = False


@dataclass(frozen=True)
class ConfigVariantSpec:
    """Named configuration or derived variant for an assembly node."""

    name: str
    parent_config: str | None = None
    param_overrides: dict[str, Any] = field(default_factory=dict)
    suppressed_instances: tuple[str, ...] = ()
    unsuppressed_instances: tuple[str, ...] = ()
    flexible_instances: tuple[str, ...] = ()
    child_config_overrides: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class AssemblyNodeDef:
    """Assembly definition holding child instances and named configurations."""

    assembly_id: str
    components: tuple[ComponentRef, ...] = ()
    configs: dict[str, ConfigVariantSpec] = field(default_factory=dict)


@dataclass(frozen=True)
class ResolvedInstance:
    """Flattened resolved instance entry in a variant BOM/scene tree."""

    instance_path: str
    part_or_asm_id: str
    active_config: str
    suppressed: bool
    flexible: bool
    is_subassembly: bool
    resolved_params: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "instance_path": self.instance_path,
            "part_or_asm_id": self.part_or_asm_id,
            "active_config": self.active_config,
            "suppressed": self.suppressed,
            "flexible": self.flexible,
            "is_subassembly": self.is_subassembly,
            "resolved_params": {
                k: self.resolved_params[k] for k in sorted(self.resolved_params)
            },
        }


@dataclass(frozen=True)
class ResolvedAssemblyVariant:
    """Fully resolved, deterministic configuration snapshot of an assembly."""

    root_assembly_id: str
    config_name: str
    inheritance_chain: tuple[str, ...]
    root_params: dict[str, Any]
    instances: tuple[ResolvedInstance, ...]
    sha256: str

    @property
    def active_instances(self) -> tuple[ResolvedInstance, ...]:
        return tuple(inst for inst in self.instances if not inst.suppressed)


def resolve_config_inheritance(
    configs: Mapping[str, ConfigVariantSpec],
    config_name: str,
) -> tuple[tuple[str, ...], dict[str, Any], set[str], set[str], dict[str, str]]:
    """Walk parent_config links from base to derived, detecting cycles."""
    if config_name not in configs:
        raise KeyError(f"Configuration {config_name!r} not found")

    chain_rev: list[str] = []
    seen: set[str] = set()
    cur: str | None = config_name
    while cur is not None:
        if cur in seen:
            raise ConfigCycleError(f"Configuration inheritance cycle at {cur!r}")
        if cur not in configs:
            raise KeyError(f"Parent configuration {cur!r} not found")
        seen.add(cur)
        chain_rev.append(cur)
        cur = configs[cur].parent_config

    chain = tuple(reversed(chain_rev))
    merged_params: dict[str, Any] = {}
    suppressed: set[str] = set()
    flexible: set[str] = set()
    child_cfgs: dict[str, str] = {}

    for cname in chain:
        spec = configs[cname]
        merged_params.update(spec.param_overrides)
        for iid in spec.suppressed_instances:
            suppressed.add(iid)
        for iid in spec.unsuppressed_instances:
            suppressed.discard(iid)
        for iid in spec.flexible_instances:
            flexible.add(iid)
        child_cfgs.update(spec.child_config_overrides)

    return chain, merged_params, suppressed, flexible, child_cfgs


def resolve_assembly_variant(
    registry: Mapping[str, AssemblyNodeDef],
    root_assembly_id: str,
    config_name: str = "Default",
) -> ResolvedAssemblyVariant:
    """Recursively resolve an assembly configuration tree with cycle detection."""
    if root_assembly_id not in registry:
        raise KeyError(f"Assembly {root_assembly_id!r} not found in registry")

    root_def = registry[root_assembly_id]
    root_chain, root_params, _, _, _ = resolve_config_inheritance(
        root_def.configs, config_name
    )

    resolved_list: list[ResolvedInstance] = []

    def _walk(
        asm_id: str,
        cfg_name: str,
        prefix: str,
        parent_suppressed: bool,
        parent_flexible: bool,
        ancestors: frozenset[str],
    ) -> None:
        if asm_id in ancestors:
            raise AssemblyCycleError(f"Subassembly cycle detected involving {asm_id!r}")
        asm_def = registry[asm_id]
        _, params, sup_set, flex_set, child_cfgs = resolve_config_inheritance(
            asm_def.configs, cfg_name
        )
        next_anc = ancestors | {asm_id}

        for comp in asm_def.components:
            path = f"{prefix}/{comp.instance_id}" if prefix else comp.instance_id
            eff_sup = parent_suppressed or (comp.instance_id in sup_set) or (
                comp.suppressed and comp.instance_id not in set(asm_def.configs[cfg_name].unsuppressed_instances)
            )
            eff_flex = parent_flexible or comp.flexible or (comp.instance_id in flex_set)
            eff_cfg = child_cfgs.get(comp.instance_id, comp.active_config)
            is_sub = comp.part_or_asm_id in registry

            resolved_list.append(
                ResolvedInstance(
                    instance_path=path,
                    part_or_asm_id=comp.part_or_asm_id,
                    active_config=eff_cfg,
                    suppressed=eff_sup,
                    flexible=eff_flex,
                    is_subassembly=is_sub,
                    resolved_params=dict(params),
                )
            )
            if is_sub and not eff_sup:
                _walk(
                    comp.part_or_asm_id,
                    eff_cfg,
                    path,
                    eff_sup,
                    eff_flex,
                    next_anc,
                )

    _walk(root_assembly_id, config_name, "", False, False, frozenset())

    payload = {
        "root_assembly_id": root_assembly_id,
        "config_name": config_name,
        "inheritance_chain": list(root_chain),
        "root_params": {k: root_params[k] for k in sorted(root_params)},
        "instances": [inst.to_dict() for inst in resolved_list],
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return ResolvedAssemblyVariant(
        root_assembly_id=root_assembly_id,
        config_name=config_name,
        inheritance_chain=root_chain,
        root_params=root_params,
        instances=tuple(resolved_list),
        sha256=digest,
    )


__all__ = [
    "AssemblyCycleError",
    "AssemblyNodeDef",
    "ComponentRef",
    "ConfigCycleError",
    "ConfigVariantSpec",
    "ResolvedAssemblyVariant",
    "ResolvedInstance",
    "resolve_assembly_variant",
    "resolve_config_inheritance",
]
