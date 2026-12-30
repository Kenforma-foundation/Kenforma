"""Tests for Issue #246: angled-datum cut_extrude Not drawn notices cleared on assembly load."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from kenforma.assembly import Assembly
from kenforma.color import ColorRegistry
from kenforma.geometry.step_tessellate import ImportedMeshSet, TessellationMesh
from kenforma.part import Material, Part
from kenforma.ui.gl._occ_assembly_parallel import (
    predict_assembly_occ_instances,
    tessellate_unique_parts_parallel,
)
from kenforma.ui.gl._occ_mesh_fallback import (
    filter_resolved_assembly_undrawn,
    has_occ_resolvable_undrawn,
)
from kenforma.ui.gl._viewport_mesh_disk_cache import has_angled_datum_cut_extrude
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.ui.gl.imported_mesh import collect_assembly_imported_meshes
from kenforma.units import UnitSystem, inch


def _angled_cut_part(name: str, cut_name: str) -> Part:
    p = Part(
        name=name,
        units=UnitSystem('inch', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @p.sketch(p.XY_plane)
    def base_sk(sk):
        sk.polyline([(0 * inch, 0 * inch), (2 * inch, 0 * inch), (2 * inch, 2 * inch), (0 * inch, 2 * inch)], name='b')
        return sk

    p.extrude(base_sk, depth=1.5 * inch, name='Base')
    angled = p.plane_through_points(
        (0 * inch, 0 * inch, 0.75 * inch),
        (2 * inch, 0 * inch, 0.75 * inch),
        (0 * inch, 1.5 * inch, 1.4 * inch),
        name='Angled35',
    )

    @p.sketch(angled)
    def port_sk(sk):
        c = sk.point(1.0 * inch, 0.6 * inch, name='C')
        sk.circle(c, 0.2 * inch)
        return sk

    p.cut_extrude(port_sk, depth=1.0 * inch, name=cut_name)
    return p


def _plain_box_part(name: str) -> Part:
    p = Part(name=name, units=UnitSystem('inch', 'degree'), material=Material.aluminum(), registry=ColorRegistry())

    @p.sketch(p.XY_plane)
    def base_sk(sk):
        sk.polyline([(0 * inch, 0 * inch), (1 * inch, 0 * inch), (1 * inch, 1 * inch), (0 * inch, 1 * inch)], name='b')
        return sk

    p.extrude(base_sk, depth=1.0 * inch, name='Base')
    return p


def test_angled_datum_cut_extrude_detection_and_pre_occ_prediction() -> None:
    stub_wp = _angled_cut_part('StubPart', 'Stub4Bore')
    plain = _plain_box_part('PlainBox')

    assert has_angled_datum_cut_extrude(stub_wp) is True
    assert has_angled_datum_cut_extrude(plain) is False
    assert has_occ_resolvable_undrawn(stub_wp, ()) is True

    asm = SimpleNamespace(
        name='Asm',
        instances=[
            SimpleNamespace(name='stub_wp', part=stub_wp, suppressed=False, hidden=False, visible=True, transparency=1.0),
            SimpleNamespace(name='plain_0', part=plain, suppressed=False, hidden=False, visible=True, transparency=1.0),
        ],
        subassemblies=[],
    )
    with patch('kenforma.ui.gl._occ_assembly_parallel._occ_available_cached', return_value=True), patch(
        'kenforma.ui.gl._viewport_mesh_disk_cache._occ_available_cached', return_value=True
    ):
        assert predict_assembly_occ_instances(asm) == frozenset({'stub_wp'})


def test_parallel_tessellation_serial_retry_recovers_transient_worker_failure() -> None:
    attempts = {'A': 0, 'B': 0}

    def _flaky_tess(part, *, linear_deflection_mm=None):
        attempts[part.name] += 1
        if part.name == 'A' and attempts['A'] == 1:
            return None
        return f'mesh:{part.name}'

    work = [
        ('inst_a', None, SimpleNamespace(name='A'), 'kA', 0.5),
        ('inst_b', None, SimpleNamespace(name='B'), 'kB', 0.5),
    ]
    out = tessellate_unique_parts_parallel(work, tessellate_fn=_flaky_tess)
    assert out == {('kA', 0.5): 'mesh:A', ('kB', 0.5): 'mesh:B'}
    assert attempts['A'] == 2


def test_filter_clears_angled_cuts_and_preserves_angled_extrude() -> None:
    def _m(fname: str) -> TessellationMesh:
        return TessellationMesh(
            feature_name=fname,
            positions=[[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]],
            indices=[[0, 1, 2]],
            normals=[[0.0, 0.0, 1.0]],
            bbox_si=((0.0, 0.0, 0.0), (1.0, 1.0, 0.0)),
        )

    reason = "the viewport can't draw features on an angled datum plane yet; Export STEP builds the solid"
    meshes = ImportedMeshSet(meshes=[_m('block_in.Block'), _m('stub_wp.Stub'), _m('stub_wn.Stub')])
    undrawn = [
        ('block_in.WaterPort9', 'cut_extrude', reason),
        ('block_in.WaterSockP10_1', 'cut_extrude', reason),
        ('stub_wp.Stub4Bore', 'cut_extrude', reason),
        ('stub_wn.Stub4Bore', 'cut_extrude', reason),
        ('block_in.AngledBoss', 'extrude', reason),
    ]
    remaining = filter_resolved_assembly_undrawn(undrawn, meshes)
    assert remaining == [('block_in.AngledBoss', 'extrude', reason)]


@pytest.mark.occ
def test_live_occ_assembly_block_in_and_stubs_clear_angled_cut_notices(tmp_path: Path) -> None:
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    p_stub = tmp_path / 'stub.kenforma'
    p_block = tmp_path / 'block_in.kenforma'
    part_tpl = (
        "# Classification: UNCONTROLLED\n"
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, inch\n"
        "part = Part(name={name!r}, units=UnitSystem('inch', 'degree'), "
        "material=Material.aluminum(), registry=ColorRegistry())\n"
        "@part.sketch(part.XY_plane)\n"
        "def base_sk(sk):\n"
        "    sk.polyline([(0*inch, 0*inch), (2*inch, 0*inch), (2*inch, 2*inch), (0*inch, 2*inch)], name='b')\n"
        "    return sk\n"
        "part.extrude(base_sk, depth=1.5*inch, name='Base')\n"
        "angled = part.plane_through_points((0*inch, 0*inch, 0.75*inch), (2*inch, 0*inch, 0.75*inch), "
        "(0*inch, 1.5*inch, 1.4*inch), name='Angled35')\n"
        "@part.sketch(angled)\n"
        "def port_sk(sk):\n"
        "    c = sk.point(1.0*inch, 0.6*inch, name='C')\n"
        "    sk.circle(c, 0.2*inch)\n"
        "    return sk\n"
        "part.cut_extrude(port_sk, depth=1.0*inch, name={cut!r})\n"
    )
    p_stub.write_text(part_tpl.format(name='StubPart', cut='Stub4Bore'), encoding='utf-8')
    p_block.write_text(part_tpl.format(name='BlockPart', cut='WaterPort9'), encoding='utf-8')

    asm = Assembly('BA6HRepro', units=UnitSystem('inch', 'degree'))
    asm.insert(str(p_block), name='block_in')
    asm.insert(str(p_stub), name='stub_wp')
    asm.insert(str(p_stub), name='stub_wn')

    compiler = GlslSdfCompiler()
    pre_occ = predict_assembly_occ_instances(asm)
    assert pre_occ == frozenset({'block_in', 'stub_wp', 'stub_wn'})
    compiler.update_assembly(asm, skip_sdf_instances=pre_occ)
    meshes, asm_undrawn = collect_assembly_imported_meshes(asm, compiler.last_undrawn)
    filtered = filter_resolved_assembly_undrawn(asm_undrawn, meshes, assembly=asm)
    assert [m.feature_name for m in meshes.meshes] == [
        'block_in.BlockPart',
        'stub_wp.StubPart',
        'stub_wn.StubPart',
    ]
    assert filtered == []
