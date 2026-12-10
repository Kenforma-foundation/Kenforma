"""Source writes for the Configuration dock. No Qt.

A switch or Add… must land as a public kernel call so the next
run — and Save — reproduce it. No new format key.
"""

from __future__ import annotations

from kenforma.part.configuration import DEFAULT_CONFIGURATION_NAME
from kenforma.runner import KenformaRunner
from kenforma.ui.configuration_emit import (
    ADD_ATTR,
    BOTH_HOSTS,
    NESTED_SWITCH_FIX,
    NO_SLOT_FIX,
    SWITCH_ASSEMBLY,
    SWITCH_EXPORTS_SUMMARY,
    SWITCH_PART,
    apply_add,
    apply_switch,
    colliding_name,
    suggested_copy_name,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit


_CUBE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='pad_profile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
"""

_TWO_CONFIGS = _CUBE + """\
part.add_configuration('Thin')
"""

_ASM = """\
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem, mm

assembly = Assembly(
    name='stack',
    units=UnitSystem('mm', 'degree'),
)
"""

_EXPORT_ABOVE_CTOR = """\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

def show(*_a, **_k):
    pass

show()
part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
)
"""


def test_apply_switch_appends_set_active():
    edit = apply_switch(_CUBE, 'Default')
    assert isinstance(edit, SourceEdit)
    assert f"part.{SWITCH_PART}('Default')" in edit.text
    assert edit.text.count(SWITCH_PART) == 1


def test_apply_switch_rewrites_existing_activate():
    source = _TWO_CONFIGS + "part.activate_configuration('Thin')\n"
    edit = apply_switch(source, 'Default')
    assert isinstance(edit, SourceEdit)
    assert "part.activate_configuration('Default')" in edit.text
    assert "part.activate_configuration('Thin')" not in edit.text
    assert edit.text.count('activate_configuration') == 1


def test_apply_add_appends_copy_from():
    edit = apply_add(_CUBE, 'Wide', copy_from='Default')
    assert isinstance(edit, SourceEdit)
    assert (
        f"part.{ADD_ATTR}('Wide', copy_from='Default')" in edit.text
    )


def test_apply_add_assembly_uses_activate_on_switch():
    added = apply_add(_ASM, 'Collapsed', copy_from='Default')
    assert isinstance(added, SourceEdit)
    switched = apply_switch(added.text, 'Collapsed')
    assert isinstance(switched, SourceEdit)
    assert f"assembly.{SWITCH_ASSEMBLY}('Collapsed')" in switched.text


def test_rerun_after_switch():
    """A written switch survives KenformaRunner.run_source."""
    source = _TWO_CONFIGS + "part.activate_configuration('Thin')\n"
    edit = apply_switch(source, DEFAULT_CONFIGURATION_NAME)
    assert not isinstance(edit, Refusal)
    result = KenformaRunner().run_source(edit.text)
    assert result.success, list(result.errors)
    assert result.part is not None
    assert result.part.active_configuration == DEFAULT_CONFIGURATION_NAME
    assert 'Thin' in result.part.configurations


def test_rerun_after_add():
    """A written Add… survives KenformaRunner.run_source."""
    edit = apply_add(_CUBE, 'Wide', copy_from='Default')
    assert not isinstance(edit, Refusal)
    result = KenformaRunner().run_source(edit.text)
    assert result.success, list(result.errors)
    assert result.part is not None
    assert result.part.configurations == (
        DEFAULT_CONFIGURATION_NAME, 'Wide')
    assert result.part.active_configuration == DEFAULT_CONFIGURATION_NAME


def test_rerun_after_assembly_switch():
    added = apply_add(_ASM, 'Collapsed', copy_from='Default')
    switched = apply_switch(added.text, 'Collapsed')
    result = KenformaRunner().run_source(switched.text)
    assert result.success, list(result.errors)
    assert result.assembly is not None
    assert result.assembly.active_configuration == 'Collapsed'


def test_suggested_copy_name_and_collision():
    names = (DEFAULT_CONFIGURATION_NAME, 'Copy of Default')
    assert suggested_copy_name('Default', names) == 'Copy of Default 2'
    assert colliding_name('default', names) == DEFAULT_CONFIGURATION_NAME
    assert colliding_name('Wide', names) is None


def test_refuse_unparseable_and_no_host():
    bad = apply_switch('def (', 'Thin')
    assert isinstance(bad, Refusal)
    empty = apply_add('x = 1\n', 'Thin')
    assert isinstance(empty, Refusal)
    assert 'Part' in str(empty) or 'Assembly' in str(empty)


def test_add_then_switch_after_existing_switch_runs():
    """HIGH-2: Add lands before the existing switch; then Switch runs."""
    source = _TWO_CONFIGS + "part.activate_configuration('Thin')\n"
    added = apply_add(source, 'Wide', copy_from='Thin')
    assert isinstance(added, SourceEdit)
    assert added.text.index("add_configuration('Wide'") < added.text.index(
        'activate_configuration')
    switched = apply_switch(added.text, 'Wide')
    assert isinstance(switched, SourceEdit)
    assert switched.text.index("add_configuration('Wide'") < switched.text.index(
        "activate_configuration('Wide')")
    result = KenformaRunner().run_source(switched.text)
    assert result.success, list(result.errors)
    assert result.part is not None
    assert result.part.active_configuration == 'Wide'
    assert 'Wide' in result.part.configurations


def test_refuse_a_export_default_export_script():
    """HIGH-3: two switches + exports — refuse, caption names the line."""
    source = _CUBE + """\
part.add_configuration('A')
part.set_active_configuration('A')
export_step(part, 'A.step')
part.set_active_configuration('Default')
export_step(part, 'Default.step')
"""
    refused = apply_switch(source, 'A')
    assert isinstance(refused, Refusal)
    assert 'Line ' in refused.message
    assert 'set_active_configuration' in refused.message
    second = source.splitlines().index(
        "part.set_active_configuration('Default')") + 1
    assert f'Line {second}:' in refused.message


def test_insert_switch_before_export():
    """HIGH-3: no switch yet — insert before the first export_step."""
    source = _TWO_CONFIGS + "export_step(part, 'out.step')\n"
    edit = apply_switch(source, 'Thin')
    assert isinstance(edit, SourceEdit)
    assert edit.text.index(f"part.{SWITCH_PART}('Thin')") < edit.text.index(
        'export_step')
    assert "part.add_configuration('Thin')" in edit.text


def test_repeated_switch_with_export_step():
    """MED A: one switch already before export_step — rewrite in place."""
    source = (
        _TWO_CONFIGS
        + "part.activate_configuration('Thin')\n"
        + "export_step(part, 'out.step')\n"
    )
    first = apply_switch(source, DEFAULT_CONFIGURATION_NAME)
    assert isinstance(first, SourceEdit)
    assert "part.activate_configuration('Default')" in first.text
    assert first.text.count('activate_configuration') == 1
    assert first.text.index('activate_configuration') < first.text.index(
        'export_step')
    assert first.summary == SWITCH_EXPORTS_SUMMARY.format(
        name=DEFAULT_CONFIGURATION_NAME)
    second = apply_switch(first.text, 'Thin')
    assert isinstance(second, SourceEdit)
    assert "part.activate_configuration('Thin')" in second.text
    assert second.text.count('activate_configuration') == 1
    assert second.text.index('activate_configuration') < second.text.index(
        'export_step')
    assert second.summary == SWITCH_EXPORTS_SUMMARY.format(name='Thin')


def test_set_material_does_not_block_switch():
    """MED A: part.set_material is not an export/show denylist hit."""
    source = (
        _CUBE
        + "part.set_material(Material.steel())\n"
        + "part.activate_configuration('Default')\n"
    )
    edit = apply_switch(source, 'Thin')
    assert isinstance(edit, SourceEdit)
    assert "part.activate_configuration('Thin')" in edit.text
    assert "part.set_material(Material.steel())" in edit.text
    assert edit.text.count('activate_configuration') == 1
    inserted = apply_switch(
        _CUBE + "part.set_material(Material.steel())\n", 'Default')
    assert isinstance(inserted, SourceEdit)
    assert inserted.text.index('set_material') < inserted.text.index(
        f"part.{SWITCH_PART}('Default')")


def test_refuse_nested_switch():
    """MED B: a switch that is not top-level — refuse, caption names the line."""
    nests = (
        "if True:\n    part.set_active_configuration('Thin')\n",
        "for _ in range(1):\n    part.set_active_configuration('Thin')\n",
        "def pick():\n    part.set_active_configuration('Thin')\n",
        "with True:\n    part.set_active_configuration('Thin')\n",
        "try:\n    part.set_active_configuration('Thin')\nexcept Exception:\n    pass\n",
    )
    for nest in nests:
        source = _TWO_CONFIGS + nest
        refused = apply_switch(source, DEFAULT_CONFIGURATION_NAME)
        assert isinstance(refused, Refusal)
        switch_line = source.splitlines().index(
            "    part.set_active_configuration('Thin')") + 1
        assert refused.message == (
            f"Line {switch_line}: part.set_active_configuration('Thin')"
        )
        assert refused.fix == NESTED_SWITCH_FIX


def test_switch_never_lands_above_constructor():
    """NIT: never insert a switch above the Part / Assembly constructor."""
    source = _EXPORT_ABOVE_CTOR
    edit = apply_switch(source, 'Default')
    assert isinstance(edit, SourceEdit)
    assert edit.text.index('show()') < edit.text.index('part = Part')
    assert edit.text.index('part = Part') < edit.text.index(
        f"part.{SWITCH_PART}('Default')")
    added = apply_add(source, 'Wide')
    assert isinstance(added, SourceEdit)
    assert added.text.index('part = Part') < added.text.index(
        "add_configuration('Wide'")
    asm = """\
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem, mm

show()
assembly = Assembly(
    name='stack',
    units=UnitSystem('mm', 'degree'),
)
"""
    switched = apply_switch(asm, 'Default')
    assert isinstance(switched, SourceEdit)
    assert switched.text.index('assembly = Assembly') < switched.text.index(
        f"assembly.{SWITCH_ASSEMBLY}('Default')")


def test_insert_after_ctor_and_add_with_export_above_part():
    """HIGH-4: export above Part + add — switch after both, builds green."""
    source = _EXPORT_ABOVE_CTOR + "part.add_configuration('Wide')\n"
    edit = apply_switch(source, 'Wide')
    assert isinstance(edit, SourceEdit)
    assert edit.text.index('part = Part') < edit.text.index(
        "add_configuration('Wide'")
    assert edit.text.index("add_configuration('Wide'") < edit.text.index(
        f"part.{SWITCH_PART}('Wide')")
    result = KenformaRunner().run_source(edit.text)
    assert result.success, list(result.errors)
    assert result.part is not None
    assert result.part.active_configuration == 'Wide'


def test_refuse_export_between_two_adds():
    """HIGH-4: export between two adds — no slot after the later add."""
    source = _CUBE + """\
part.add_configuration('A')
export_step(part, 'A.step')
part.add_configuration('B')
"""
    refused = apply_switch(source, 'B')
    assert isinstance(refused, Refusal)
    export_line = source.splitlines().index(
        "export_step(part, 'A.step')") + 1
    assert refused.message == f"Line {export_line}: export_step(part, 'A.step')"
    assert refused.fix == NO_SLOT_FIX
    earlier = apply_switch(source, 'A')
    assert isinstance(earlier, SourceEdit)
    assert earlier.text.index("add_configuration('A'") < earlier.text.index(
        f"part.{SWITCH_PART}('A')")
    assert earlier.text.index(f"part.{SWITCH_PART}('A')") < earlier.text.index(
        'export_step')
    assert earlier.text.index('export_step') < earlier.text.index(
        "add_configuration('B'")


def test_switch_moves_after_later_add():
    """HIGH-2 fallback: a switch above the target add is moved after it."""
    source = (
        _CUBE
        + "part.activate_configuration('Default')\n"
        + "part.add_configuration('Wide')\n"
    )
    edit = apply_switch(source, 'Wide')
    assert isinstance(edit, SourceEdit)
    assert edit.text.index("add_configuration('Wide'") < edit.text.index(
        "activate_configuration('Wide')")
    result = KenformaRunner().run_source(edit.text)
    assert result.success, list(result.errors)
    assert result.part.active_configuration == 'Wide'


def test_refuse_part_and_assembly_together():
    source = _CUBE + """
from kenforma.assembly import Assembly
assembly = Assembly(
    name='stack',
    units=UnitSystem('mm', 'degree'),
)
"""
    refused = apply_switch(source, 'Thin')
    assert isinstance(refused, Refusal)
    assert refused.message == BOTH_HOSTS
    added = apply_add(source, 'Wide')
    assert isinstance(added, Refusal)
    assert added.message == BOTH_HOSTS
