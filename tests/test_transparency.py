"""Tests for assembly transparency: PartInstance.set_transparency."""

import os
import tempfile
import pytest
from kenforma.units import UnitSystem, mm
from kenforma.assembly import Assembly


def _write_simple_part(tmpdir: str, name: str) -> str:
    """Write a trivial cylindrical part .kenforma file and return its path."""
    path = os.path.join(tmpdir, f'{name}.kenforma')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(f"""
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry
units = UnitSystem('mm', 'degree')
part = Part(name='{name}', units=units, material=Material.steel(), registry=ColorRegistry())

@part.sketch(part.XZ_plane)
def profile(sk):
    sk.polyline([(0*mm, 0*mm), (10*mm, 0*mm), (10*mm, 20*mm), (0*mm, 20*mm)])
    return sk
part.revolve(profile, axis=part.axis.Z, angle=360*degree, name='Body')
""")
    return path


class TestPartInstanceTransparency:

    def test_default_is_opaque(self):
        units = UnitSystem('mm', 'degree')
        with tempfile.TemporaryDirectory() as tmp:
            _write_simple_part(tmp, 'a')
            assy = Assembly(name='t', units=units, base_path=tmp)
            inst = assy.insert('a.kenforma', name='a')
            assert inst.transparency == 1.0

    def test_set_transparency(self):
        units = UnitSystem('mm', 'degree')
        with tempfile.TemporaryDirectory() as tmp:
            _write_simple_part(tmp, 'a')
            assy = Assembly(name='t', units=units, base_path=tmp)
            inst = assy.insert('a.kenforma', name='a')
            inst.set_transparency(0.3)
            assert inst.transparency == 0.3

    def test_set_transparency_returns_self_for_chaining(self):
        units = UnitSystem('mm', 'degree')
        with tempfile.TemporaryDirectory() as tmp:
            _write_simple_part(tmp, 'a')
            assy = Assembly(name='t', units=units, base_path=tmp)
            inst = assy.insert('a.kenforma', name='a')
            ret = inst.set_transparency(0.5).translate(10*mm, 0*mm, 0*mm)
            # Should be the same instance object
            assert ret is inst
            assert inst.transparency == 0.5

    def test_alpha_out_of_range_raises(self):
        units = UnitSystem('mm', 'degree')
        with tempfile.TemporaryDirectory() as tmp:
            _write_simple_part(tmp, 'a')
            assy = Assembly(name='t', units=units, base_path=tmp)
            inst = assy.insert('a.kenforma', name='a')
            with pytest.raises(ValueError):
                inst.set_transparency(1.5)
            with pytest.raises(ValueError):
                inst.set_transparency(-0.1)

    def test_alpha_boundary_values(self):
        units = UnitSystem('mm', 'degree')
        with tempfile.TemporaryDirectory() as tmp:
            _write_simple_part(tmp, 'a')
            assy = Assembly(name='t', units=units, base_path=tmp)
            inst = assy.insert('a.kenforma', name='a')
            # Both 0.0 and 1.0 should be valid
            inst.set_transparency(0.0)
            assert inst.transparency == 0.0
            inst.set_transparency(1.0)
            assert inst.transparency == 1.0

    def test_independent_instances_have_independent_alpha(self):
        units = UnitSystem('mm', 'degree')
        with tempfile.TemporaryDirectory() as tmp:
            _write_simple_part(tmp, 'a')
            _write_simple_part(tmp, 'b')
            assy = Assembly(name='t', units=units, base_path=tmp)
            a = assy.insert('a.kenforma', name='a')
            b = assy.insert('b.kenforma', name='b')
            a.set_transparency(0.3)
            assert a.transparency == 0.3
            assert b.transparency == 1.0   # default unchanged

    def test_compile_assembly_with_transparency(self):
        # Build an assembly where one part is transparent — confirm it
        # compiles without error and produces a valid SDF.
        from kenforma.ui.gl_viewport import GlslSdfCompiler

        units = UnitSystem('mm', 'degree')
        with tempfile.TemporaryDirectory() as tmp:
            _write_simple_part(tmp, 'shell')
            _write_simple_part(tmp, 'inner')
            assy = Assembly(name='t', units=units, base_path=tmp)
            shell = assy.insert('shell.kenforma', name='shell')
            inner = assy.insert('inner.kenforma', name='inner')
            shell.fixed()
            inner.translate(0*mm, 0*mm, 30*mm)
            shell.set_transparency(0.3)

            glsl = GlslSdfCompiler().compile_assembly(assy)
            # Should still emit valid SDF — transparency is applied at
            # render time via the uTransparencyArr uniform, not at SDF
            # compile time.
            assert 'sdf_scene' in glsl
            # This asserted `sdf_part_0` and `sdf_part_1` — one wrapper
            # per instance, which is what the instance dispatch path
            # emits. Shape dispatch became the default on 2026-09-09
            # (the card measures it 1.11x faster) and emits one function
            # per distinct *shape*, with the transform read from a
            # texture. `shell` and `inner` are written by the same
            # helper, so they are the same shape and share ONE
            # definition — the deduplication that path exists for.
            assert 'sdf_partdef_0' in glsl
            assert 'sdf_partdef_1' not in glsl
            # Both instances are still in the scene, and transparency is
            # still applied at render time from the material texture
            # rather than at SDF compile time, which is what this test is
            # really about.
            assert '_di0' in glsl and '_di1' in glsl
            assert 'uTransparencyArr' not in glsl
