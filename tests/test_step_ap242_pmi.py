"""
tests/test_step_ap242_pmi.py
============================
Tests for Phase 4 Drawings / MBD: STEP AP242DIS PMI & GD&T semantic export
and round-trip reader (``kenforma.export._step.ap242_pmi``).

Plain-tier tests cover the PMI data model (``DatumFeature``, ``GDTFrame``),
Pint Quantity validation, datum reference frame validation, deterministic
JSON sidecar generation, and zero-OCC import hygiene.
``@pytest.mark.occ`` tests verify real ISO 10303-21 ``AP242DIS`` STEP write,
``read_step_pmi`` round-trip, JSON sidecar emission, and ITAR refusal.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from kenforma.export import (
    ITARViolationError,
    PMI_SCHEMA_VERSION,
    SUPPORTED_CHARACTERISTICS,
    DatumFeature,
    GDTFrame,
    build_pmi_sidecar_dict,
    export_step_ap242_pmi,
    read_step_pmi,
)
from kenforma.part import Material, Part
from kenforma.runner import Classification
from kenforma.units import UnitSystem, mm


def _make_part(name: str = 'mbd_block', classification=None) -> Part:
    part = Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )
    if classification is not None:
        part._classification = classification
    zero = 0.0 * mm

    @part.sketch(part.XY_plane)
    def base_sk(sk):
        sk.polyline(
            [(zero, zero), (50.0 * mm, zero), (50.0 * mm, 40.0 * mm), (zero, 40.0 * mm)],
            name='outline',
        )
        return sk

    part.extrude(base_sk, depth=20.0 * mm, name='Block')

    @part.sketch(part.XY_plane)
    def bore_sk(sk):
        sk.circle(sk.point(25.0 * mm, 20.0 * mm), 6.0 * mm, name='bore')
        return sk

    part.cut_extrude(bore_sk, depth=20.0 * mm, direction='+Z', name='Bore')
    return part


# ── Plain-tier PMI model, validation, sidecar, and zero-OCC probe ────────────

class TestPMIModelAndValidation:

    def test_datum_and_all_seven_gdt_characteristics(self):
        p = _make_part()
        d_a = DatumFeature('a', p.named_face('Block.bottom'), description='Primary seat')
        d_b = DatumFeature('B', 'Block.side_0')
        d_c = DatumFeature('C', 'Block.side_1')
        assert d_a.letter == 'A'
        assert d_a.face == 'Block.bottom'

        frames = [
            GDTFrame('flatness', 0.05 * mm, 'Block.bottom'),
            GDTFrame('parallelism', 0.08 * mm, 'Block.top', datums=('A',)),
            GDTFrame('perpendicularity', 0.10 * mm, 'Block.side_0', modifier='MMC', datums='A'),
            GDTFrame('position', 0.15 * mm, 'Bore.wall', modifier='MMC', datums='A|B|C', diameter_zone=True),
            GDTFrame('concentricity', 0.04 * mm, 'Bore.wall', modifier='RFS', datums=('A',)),
            GDTFrame('profile_surface', 0.20 * mm, 'Block.side_2', datums=('A', 'B')),
            GDTFrame('circular_runout', 0.06 * mm, 'Bore.wall', modifier='LMC', datums=('A',)),
        ]
        assert {f.characteristic for f in frames} == set(SUPPORTED_CHARACTERISTICS)
        assert frames[3].drf == 'A|B|C'
        assert frames[3].modifier == 'MMC'
        assert frames[3].diameter_zone is True
        assert frames[0].tolerance_mm == pytest.approx(0.05)

        sidecar = build_pmi_sidecar_dict(p, datums=(d_a, d_b, d_c), gdt_frames=frames)
        assert sidecar['schema_version'] == PMI_SCHEMA_VERSION == 1
        assert sidecar['step_schema'] == 'AP242DIS'
        assert len(sidecar['datums']) == 3
        assert len(sidecar['gdt_frames']) == 7
        # Strictly JSON-serializable
        assert json.loads(json.dumps(sidecar))['part_name'] == 'mbd_block'

    def test_validation_refuses_bare_floats_bad_chars_and_undeclared_datums(self):
        p = _make_part()
        with pytest.raises(TypeError):
            # Bare float tolerance must fail strict Pint Quantity check
            GDTFrame('flatness', 0.05, 'Block.bottom')
        with pytest.raises(ValueError):
            GDTFrame('flatness', 0.0 * mm, 'Block.bottom')
        with pytest.raises(ValueError):
            GDTFrame('bogus_char', 0.05 * mm, 'Block.bottom')
        with pytest.raises(ValueError):
            GDTFrame('flatness', 0.05 * mm, 'Block.bottom', modifier='BAD')
        with pytest.raises(ValueError):
            GDTFrame('position', 0.1 * mm, 'Bore.wall', datums=('A', 'B', 'C', 'D'))
        with pytest.raises(ValueError):
            DatumFeature('123', 'Block.bottom')

        # Undeclared datum referenced in sidecar
        with pytest.raises(ValueError, match='undeclared datum'):
            build_pmi_sidecar_dict(
                p,
                datums=(DatumFeature('A', 'Block.bottom'),),
                gdt_frames=(GDTFrame('position', 0.1 * mm, 'Bore.wall', datums=('A', 'B')),),
            )

    def test_zero_occ_import_on_fresh_subprocess(self):
        env = dict(os.environ)
        env['MPLCONFIGDIR'] = '/tmp/mpl'
        code = (
            'import sys; '
            'from kenforma.export import DatumFeature, GDTFrame, export_step_ap242_pmi, read_step_pmi; '
            'assert not any(m == "OCC" or m.startswith("OCC.") for m in sys.modules); '
            'print("PMI_PROBE_OK")'
        )
        proc = subprocess.run(
            [sys.executable, '-c', code],
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        assert 'PMI_PROBE_OK' in proc.stdout


# ── OCC STEP AP242DIS write & round-trip tests ───────────────────────────────

@pytest.mark.occ
class TestStepAP242PMIOCC:

    def test_export_ap242_pmi_and_roundtrip_read(self, tmp_path: Path):
        p = _make_part()
        datums = (
            DatumFeature('A', 'Block.bottom', description='Primary plane'),
            DatumFeature('B', 'Block.side_0', description='Secondary plane'),
            DatumFeature('C', 'Block.side_1', description='Tertiary plane'),
        )
        frames = (
            GDTFrame('flatness', 0.05 * mm, 'Block.bottom', name='FlatA'),
            GDTFrame('parallelism', 0.08 * mm, 'Block.top', datums=('A',), name='ParTop'),
            GDTFrame(
                'perpendicularity', 0.10 * mm, 'Block.side_0',
                modifier='MMC', datums=('A',), name='PerpB',
            ),
            GDTFrame(
                'position', 0.15 * mm, 'Bore.wall',
                modifier='MMC', datums=('A', 'B', 'C'), diameter_zone=True, name='PosBore',
            ),
            GDTFrame(
                'concentricity', 0.04 * mm, 'Bore.wall',
                datums=('A',), name='ConcBore',
            ),
            GDTFrame(
                'profile_surface', 0.20 * mm, 'Block.side_2',
                datums=('A', 'B'), name='ProfSide',
            ),
            GDTFrame(
                'circular_runout', 0.06 * mm, 'Bore.wall',
                modifier='LMC', datums=('A',), name='RunoutBore',
            ),
        )

        out_step = tmp_path / 'mbd_block.step'
        res = export_step_ap242_pmi(
            p,
            out_step,
            datums=datums,
            gdt_frames=frames,
            emit_json_sidecar=True,
        )
        assert res.success is True
        assert out_step.is_file()
        assert res.sidecar_path is not None
        sc_path = Path(res.sidecar_path)
        assert sc_path.is_file()
        sc_data = json.loads(sc_path.read_text(encoding='utf-8'))
        assert sc_data['schema_version'] == 1
        assert len(sc_data['datums']) == 3
        assert len(sc_data['gdt_frames']) == 7

        # Verify STEP AP242DIS schema header and real ISO 10303-21 PMI entities
        step_text = out_step.read_text(encoding='utf-8', errors='replace')
        assert 'AP242' in step_text
        assert 'DATUM_FEATURE' in step_text
        assert 'PARALLELISM_TOLERANCE' in step_text
        assert 'PERPENDICULARITY_TOLERANCE' in step_text

        # Round-trip read back via read_step_pmi
        rt = read_step_pmi(out_step)
        assert 'AP242' in rt.schema
        assert rt.n_xcaf_dimtols >= 7
        assert {d['letter'] for d in rt.datums} == {'A', 'B', 'C'}
        assert len(rt.gdt_frames) == 7
        by_name = {f['name']: f for f in rt.gdt_frames}
        assert by_name['PosBore']['characteristic'] == 'position'
        assert by_name['PosBore']['drf'] == 'A|B|C'
        assert by_name['PosBore']['modifier'] == 'MMC'
        assert by_name['PosBore']['diameter_zone'] is True
        assert by_name['PosBore']['tolerance_mm'] == pytest.approx(0.15)
        assert by_name['RunoutBore']['modifier'] == 'LMC'

    def test_itar_gate_refuses_export_by_default(self, tmp_path: Path):
        p = _make_part(name='secret_part', classification=Classification.ITAR)
        out_step = tmp_path / 'secret.step'
        with pytest.raises(ITARViolationError):
            export_step_ap242_pmi(
                p,
                out_step,
                datums=(DatumFeature('A', 'Block.bottom'),),
                allow_itar=False,
            )
        assert not out_step.exists()
