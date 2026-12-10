"""Regression tests for #4807, #4808, and #4809.

- #4808: insert_assembly() per-project sys.modules / sys.path isolation
- #4807: instance_dof() for mated insert_assembly() subassemblies
- #4809: export_step(assembly) preserves instance names on XCAF component labels
"""

from __future__ import annotations

from pathlib import Path
import sys
import types

import pytest

from kenforma.assembly import Assembly
from kenforma.assembly.dof import instance_dof
from kenforma.units import UnitSystem, degree, mm


def _write_box_part_file(path: Path, *, name: str, w_mm: float = 20.0, h_mm: float = 10.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.part import Part\n"
        "from kenforma.units import UnitSystem, mm\n\n"
        f"part = Part(name={name!r}, units=UnitSystem('mm', 'degree'))\n"
        "@part.sketch(part.XY_plane)\n"
        "def profile(sk):\n"
        f"    sk.polyline([(0*mm, 0*mm), ({w_mm}*mm, 0*mm), ({w_mm}*mm, {w_mm}*mm), (0*mm, {w_mm}*mm)], name='r')\n"
        "    return sk\n"
        f"part.extrude(profile, depth={h_mm}*mm, name='Body')\n",
        encoding='utf-8',
    )
    return path


def _write_project_with_flat_modules(
    proj_dir: Path,
    *,
    tag: str,
    width_mm: float,
    height_mm: float,
    feature_name: str,
) -> Path:
    proj_dir.mkdir(parents=True, exist_ok=True)
    (proj_dir / 'geometry.py').write_text(
        f"WIDTH_MM = {width_mm}\n"
        f"HEIGHT_MM = {height_mm}\n"
        f"FEATURE_TAG = {feature_name!r}\n",
        encoding='utf-8',
    )
    (proj_dir / 'model.py').write_text(
        "import geometry\n"
        "from kenforma.part import Part\n"
        "from kenforma.units import UnitSystem, mm\n\n"
        "def build_part():\n"
        f"    p = Part(name='part_{tag}', units=UnitSystem('mm', 'degree'))\n"
        "    w = geometry.WIDTH_MM * mm\n"
        "    h = geometry.HEIGHT_MM * mm\n"
        "    @p.sketch(p.XY_plane)\n"
        "    def sk(s):\n"
        "        s.polyline([(0*mm, 0*mm), (w, 0*mm), (w, w), (0*mm, w)], name='r')\n"
        "        return s\n"
        "    p.extrude(sk, depth=h, name=geometry.FEATURE_TAG)\n"
        "    return p\n",
        encoding='utf-8',
    )
    (proj_dir / 'core.kenforma').write_text(
        "# Classification: UNCONTROLLED\n"
        "import model\n"
        "part = model.build_part()\n",
        encoding='utf-8',
    )
    asm_path = proj_dir / 'asm.kenforma'
    asm_path.write_text(
        "# Classification: UNCONTROLLED\n"
        "import geometry\n"
        "from kenforma.assembly import Assembly\n"
        "from kenforma.units import UnitSystem\n\n"
        f"assembly = Assembly(name='asm_{tag}', units=UnitSystem('mm', 'degree'))\n"
        "inst = assembly.insert('core.kenforma', name='core').fixed()\n"
        "assert inst.part.get_feature(geometry.FEATURE_TAG) is not None\n",
        encoding='utf-8',
    )
    return asm_path


def _write_simple_subassembly(sub_dir: Path, *, part_name: str = 'widget') -> Path:
    sub_dir.mkdir(parents=True, exist_ok=True)
    _write_box_part_file(sub_dir / f'{part_name}.kenforma', name=part_name)
    asm_path = sub_dir / 'sub.kenforma'
    asm_path.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.assembly import Assembly\n"
        "from kenforma.units import UnitSystem\n\n"
        "assembly = Assembly(name='sub_asm', units=UnitSystem('mm', 'degree'))\n"
        f"assembly.insert('{part_name}.kenforma', name={part_name!r}).fixed()\n",
        encoding='utf-8',
    )
    return asm_path


class TestIssue4808ImportIsolation:
    def test_two_projects_with_same_flat_module_names_isolated(self, tmp_path: Path) -> None:
        asm_a = _write_project_with_flat_modules(
            tmp_path / 'proj_a', tag='alpha', width_mm=20.0, height_mm=10.0, feature_name='PadAlpha',
        )
        asm_b = _write_project_with_flat_modules(
            tmp_path / 'proj_b', tag='beta', width_mm=45.0, height_mm=25.0, feature_name='PadBeta',
        )

        saved_path = list(sys.path)
        parent = Assembly(name='top', units=UnitSystem('mm', 'degree'))
        sub_a = parent.insert_assembly(asm_a, name='sub_a')
        sub_b = parent.insert_assembly(asm_b, name='sub_b')

        assert sub_a.instance('core').part.name == 'part_alpha'
        assert sub_b.instance('core').part.name == 'part_beta'
        assert sub_a.instance('core').part.get_feature('PadAlpha') is not None
        assert sub_b.instance('core').part.get_feature('PadBeta') is not None
        assert 'model' not in sys.modules
        assert 'geometry' not in sys.modules
        assert sys.path == saved_path

    def test_caller_existing_module_restored_after_insert(self, tmp_path: Path, monkeypatch) -> None:
        asm_a = _write_project_with_flat_modules(
            tmp_path / 'proj_a', tag='alpha', width_mm=20.0, height_mm=10.0, feature_name='PadAlpha',
        )
        sentinel = types.ModuleType('model')
        sentinel.__file__ = str(tmp_path / 'caller_model.py')
        sentinel.ORIGIN = 'caller'
        monkeypatch.setitem(sys.modules, 'model', sentinel)

        parent = Assembly(name='top', units=UnitSystem('mm', 'degree'))
        sub_a = parent.insert_assembly(asm_a, name='sub_a')
        assert sub_a.instance('core').part.name == 'part_alpha'
        assert sys.modules.get('model') is sentinel
        assert sys.modules['model'].ORIGIN == 'caller'


class TestIssue4807SubassemblyInstanceDof:
    def test_fully_mated_subassembly_reports_zero_dof(self, tmp_path: Path) -> None:
        base_file = _write_box_part_file(tmp_path / 'base.kenforma', name='base')
        sub_path = _write_simple_subassembly(tmp_path / 'sub')
        parent = Assembly(name='top', units=UnitSystem('mm', 'degree'))
        base = parent.insert(base_file, name='base').fixed()
        sub = parent.insert_assembly(sub_path, name='sub1')
        sub.translate(50 * mm, 30 * mm, 20 * mm)

        # Unmated subassembly has 6 free DOF
        assert instance_dof(parent, sub).n_free == 6

        # Coincident Z face + concentric Z axis -> 1 rotational DOF remains
        parent.mate_coincident(base.face('Body.top'), sub.face('widget', 'Body.bottom'))
        parent.mate_concentric(base.axis('Z'), sub.axis('widget', 'Z'))
        parent.solve()
        dof_1 = instance_dof(parent, sub)
        assert dof_1.n_free == 1

        # Add angle mate on X axes -> fully constrained (0 DOF)
        parent.mate_angle(base.axis('X'), sub.axis('widget', 'X'), angle=0.0 * degree)
        parent.solve()
        dof_0 = instance_dof(parent, sub)
        assert dof_0.n_free == 0
        assert dof_0.free_translations == ()
        assert dof_0.free_rotations == ()

    def test_fixed_subassembly_reports_zero_dof(self, tmp_path: Path) -> None:
        sub_path = _write_simple_subassembly(tmp_path / 'sub_fixed')
        parent = Assembly(name='top_fixed', units=UnitSystem('mm', 'degree'))
        sub = parent.insert_assembly(sub_path, name='sub_grounded').fixed()
        assert instance_dof(parent, sub).n_free == 0


@pytest.mark.occ
class TestIssue4809StepXcafInstanceNames:
    def test_repeated_subassemblies_preserve_instance_names_in_step(self, tmp_path: Path) -> None:
        from OCC.Core.IFSelect import IFSelect_RetDone
        from OCC.Core.STEPCAFControl import STEPCAFControl_Reader
        from OCC.Core.TDF import TDF_LabelSequence
        from OCC.Core.TDocStd import TDocStd_Document
        from OCC.Core.XCAFApp import XCAFApp_Application
        from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool

        from kenforma.export import export_step

        sub_path = _write_simple_subassembly(tmp_path / 'sub', part_name='widget')
        parent = Assembly(name='rack', units=UnitSystem('mm', 'degree'))
        s1 = parent.insert_assembly(sub_path, name='copy_1').fixed()
        s2 = parent.insert_assembly(sub_path, name='copy_2')
        s2.translate(40 * mm, 0 * mm, 0 * mm)
        s3 = parent.insert_assembly(sub_path, name='copy_3')
        s3.translate(80 * mm, 0 * mm, 0 * mm)
        assert s1 is not None

        out_step = tmp_path / 'rack.step'
        res = export_step(parent, out_step)
        assert res.success, res.errors
        assert res.n_shapes == 3

        # 1. Verify raw STEP text contains all 3 distinct qualified instance names
        step_text = out_step.read_text(encoding='utf-8', errors='replace')
        for expected in ('copy_1.widget', 'copy_2.widget', 'copy_3.widget'):
            assert expected in step_text, f'Missing {expected!r} in STEP output'

        # 2. Verify XCAF round-trip component labels carry all 3 instance names
        app = XCAFApp_Application.GetApplication()
        doc = TDocStd_Document('MDTV-XCAF')
        app.NewDocument('MDTV-XCAF', doc)
        reader = STEPCAFControl_Reader()
        reader.SetNameMode(True)
        assert reader.ReadFile(str(out_step)) == IFSelect_RetDone
        assert reader.Transfer(doc)

        shape_tool = XCAFDoc_DocumentTool.ShapeTool(doc.Main())
        free_shapes = TDF_LabelSequence()
        shape_tool.GetFreeShapes(free_shapes)
        assert free_shapes.Length() >= 1

        comp_names: list[str] = []
        for idx in range(1, free_shapes.Length() + 1):
            root_lbl = free_shapes.Value(idx)
            comps = TDF_LabelSequence()
            shape_tool.GetComponents(root_lbl, comps, False)
            for c_idx in range(1, comps.Length() + 1):
                lbl = comps.Value(c_idx)
                comp_names.append(lbl.GetLabelName())

        assert sorted(comp_names) == ['copy_1.widget', 'copy_2.widget', 'copy_3.widget']
