"""#4519 QA2 LOWs: pins for export_iges(Assembly) paths nothing checked.

The inch file's G-section unit field (a mm file passed the old inch
pin), the CLASSIFIED branch of the ITAR gate, the pass-through of the
assembly document's warnings, the face count, and the ExportError
message path (mutants M12, M3, M4, M5 and M9 in the #4519 review).
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

import kenforma.export.step_assembly as step_assembly  # noqa: E402
from kenforma.export import ITARViolationError, export_iges  # noqa: E402
from kenforma.export._step.errors import ExportError  # noqa: E402
from kenforma.runner import Classification  # noqa: E402

from tests.test_iges_assembly_export_occ import _two_cubes  # noqa: E402


def _global_section(path):
    """The IGES G section (columns 1-72 of every 'G' line), joined."""
    lines = path.read_text(encoding='ascii', errors='replace').splitlines()
    return ''.join(line[:72] for line in lines
                   if len(line) >= 73 and line[72] == 'G')


@pytest.mark.parametrize('unit, flag, name', [
    ('inch', ',1,4HINCH,', 'INCH'),
    ('mm', ',2,2HMM,', 'MM'),
])
def test_the_unit_field_names_the_requested_unit(tmp_path, unit, flag, name):
    asm, _first, _second = _two_cubes(tmp_path)
    target = tmp_path / f'asm_{unit}.igs'
    result = export_iges(asm, target, unit=unit)
    assert result.success, result.errors
    gsec = _global_section(target)
    assert flag in gsec, gsec
    other = '4HINCH' if name == 'MM' else '2HMM'
    assert other not in gsec


def test_a_classified_assembly_needs_allow_itar(tmp_path):
    asm, _first, _second = _two_cubes(tmp_path)
    asm._file_classification = Classification.CLASSIFIED
    target = tmp_path / 'asm.igs'
    with pytest.raises(ITARViolationError, match='CLASSIFIED'):
        export_iges(asm, target)
    assert not target.exists()
    assert export_iges(asm, target, allow_itar=True).success


def test_the_face_count_is_every_written_face(tmp_path):
    asm, _first, _second = _two_cubes(tmp_path)
    result = export_iges(asm, tmp_path / 'asm.igs')
    assert result.success, result.errors
    assert result.n_shapes == 2
    assert result.n_faces == 12


def test_document_warnings_reach_the_result(tmp_path, monkeypatch):
    real = step_assembly._xcaf_document_with_assembly

    def with_warning(assembly, config):
        doc, meta = real(assembly, config)
        meta = dict(meta)
        meta['warnings'] = list(meta['warnings']) + ['pin: kept warning']
        return doc, meta

    monkeypatch.setattr(
        step_assembly, '_xcaf_document_with_assembly', with_warning)
    asm, _first, _second = _two_cubes(tmp_path)
    result = export_iges(asm, tmp_path / 'asm.igs')
    assert result.success, result.errors
    assert 'pin: kept warning' in result.warnings


def test_an_export_error_is_the_result_error(tmp_path, monkeypatch):
    def refuse(assembly, config):
        raise ExportError('pin: part file could not be read')

    monkeypatch.setattr(
        step_assembly, '_xcaf_document_with_assembly', refuse)
    asm, _first, _second = _two_cubes(tmp_path)
    target = tmp_path / 'asm.igs'
    target.write_bytes(b'keep me')
    result = export_iges(asm, target)
    assert result.success is False
    assert result.errors == ['pin: part file could not be read']
    assert target.read_bytes() == b'keep me'
