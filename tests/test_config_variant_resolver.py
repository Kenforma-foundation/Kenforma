"""Tests for kenforma.assembly.config_variant_resolver."""

from __future__ import annotations

import pytest

from kenforma.assembly.config_variant_resolver import (
    AssemblyCycleError,
    AssemblyNodeDef,
    ComponentRef,
    ConfigCycleError,
    ConfigVariantSpec,
    resolve_assembly_variant,
)


def _sample_registry() -> dict[str, AssemblyNodeDef]:
    sub = AssemblyNodeDef(
        assembly_id="ActuatorSub",
        components=(
            ComponentRef("Piston", "PART_PISTON"),
            ComponentRef("Sensor", "PART_SENSOR"),
        ),
        configs={
            "Default": ConfigVariantSpec("Default", param_overrides={"stroke_mm": 50.0}),
            "LongStroke": ConfigVariantSpec(
                "LongStroke",
                parent_config="Default",
                param_overrides={"stroke_mm": 80.0},
                suppressed_instances=("Sensor",),
            ),
        },
    )
    top = AssemblyNodeDef(
        assembly_id="TopAsm",
        components=(
            ComponentRef("Frame", "PART_FRAME"),
            ComponentRef("Act1", "ActuatorSub", active_config="Default"),
            ComponentRef("Cover", "PART_COVER"),
        ),
        configs={
            "Default": ConfigVariantSpec("Default", param_overrides={"finish": "anodize"}),
            "FlightLite": ConfigVariantSpec(
                "FlightLite",
                parent_config="Default",
                suppressed_instances=("Cover",),
                flexible_instances=("Act1",),
                child_config_overrides={"Act1": "LongStroke"},
            ),
        },
    )
    return {"TopAsm": top, "ActuatorSub": sub}


def test_recursive_variant_resolution_overrides_and_determinism() -> None:
    reg = _sample_registry()
    res1 = resolve_assembly_variant(reg, "TopAsm", "FlightLite")
    res2 = resolve_assembly_variant(reg, "TopAsm", "FlightLite")
    assert res1.sha256 == res2.sha256
    assert res1.inheritance_chain == ("Default", "FlightLite")

    by_path = {i.instance_path: i for i in res1.instances}
    assert by_path["Cover"].suppressed is True
    assert by_path["Act1"].flexible is True
    assert by_path["Act1"].active_config == "LongStroke"
    assert by_path["Act1/Piston"].flexible is True
    assert by_path["Act1/Piston"].resolved_params["stroke_mm"] == 80.0
    assert by_path["Act1/Sensor"].suppressed is True


def test_config_and_assembly_cycle_detection() -> None:
    bad_cfg = {
        "Root": AssemblyNodeDef(
            "Root",
            configs={
                "A": ConfigVariantSpec("A", parent_config="B"),
                "B": ConfigVariantSpec("B", parent_config="A"),
            },
        )
    }
    with pytest.raises(ConfigCycleError):
        resolve_assembly_variant(bad_cfg, "Root", "A")

    bad_asm = {
        "A1": AssemblyNodeDef("A1", (ComponentRef("c", "A2"),), {"Default": ConfigVariantSpec("Default")}),
        "A2": AssemblyNodeDef("A2", (ComponentRef("c", "A1"),), {"Default": ConfigVariantSpec("Default")}),
    }
    with pytest.raises(AssemblyCycleError):
        resolve_assembly_variant(bad_asm, "A1", "Default")
