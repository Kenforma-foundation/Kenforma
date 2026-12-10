"""Tests for kenforma.export.release_package (SHA-256 archiver & verifier)."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

from kenforma.export.release_package import (
    ReleasePackageSpec,
    build_release_package,
    verify_release_package,
)


def _seed_staging(root: Path) -> None:
    (root / 'cad').mkdir(parents=True, exist_ok=True)
    (root / 'drawings').mkdir(parents=True, exist_ok=True)
    (root / 'cad' / 'bracket.kenforma').write_text('# Classification: UNCONTROLLED\npart = None\n', encoding='utf-8')
    (root / 'cad' / 'bracket.step').write_text('ISO-10303-21;\nEND-ISO-10303-21;\n', encoding='utf-8')
    (root / 'drawings' / 'DWG-101.dxf').write_text('0\nEOF\n', encoding='utf-8')
    (root / 'drawings' / 'DWG-101.svg').write_text('<svg/>\n', encoding='utf-8')
    (root / 'bracket_bom.csv').write_text('part,qty\nPN-101,2\n', encoding='utf-8')
    (root / 'fem_summary.md').write_text('# FEM OK\n', encoding='utf-8')


def test_build_and_verify_deterministic_zip_and_transmittal(tmp_path: Path) -> None:
    staging = tmp_path / 'stage'
    _seed_staging(staging)
    spec = ReleasePackageSpec(
        package_id='REL-2026-001',
        part_number='PN-101',
        revision='B',
        title='Actuator Mounting Bracket',
        classification='INTERNAL',
    )
    zip1 = tmp_path / 'pkg1.zip'
    zip2 = tmp_path / 'pkg2.zip'
    m1 = build_release_package(staging, spec, output_zip=zip1)
    m2 = build_release_package(staging, spec, output_zip=zip2)

    assert m1.is_complete is True
    assert m1.missing_categories == ()
    assert m1.total_files == 6
    assert len(m1.drawing_index) == 2
    assert m1.manifest_sha256 == m2.manifest_sha256
    assert zip1.read_bytes() == zip2.read_bytes()
    assert 'DWG-101' in m1.to_markdown()
    assert json.loads(m1.to_json())['classification'] == 'INTERNAL'

    v_zip = verify_release_package(zip1)
    assert v_zip.is_valid is True
    assert v_zip.checked_files == 6
    assert v_zip.manifest_hash_ok is True


def test_tamper_missing_and_unexpected_file_detection(tmp_path: Path) -> None:
    staging = tmp_path / 'stage'
    _seed_staging(staging)
    spec = ReleasePackageSpec('REL-2', 'PN-202', 'A', 'Housing', classification='CONTROLLED')
    build_release_package(staging, spec, write_manifest_to_staging=True)
    assert verify_release_package(staging).is_valid is True

    # Tamper with STEP file and add an unmanifested file.
    (staging / 'cad' / 'bracket.step').write_text('CORRUPTED\n', encoding='utf-8')
    (staging / 'rogue.txt').write_text('unexpected\n', encoding='utf-8')
    res = verify_release_package(staging)
    assert res.is_valid is False
    assert 'cad/bracket.step' in res.corrupted_files
    assert 'rogue.txt' in res.unexpected_files


def test_incomplete_category_detection_and_validation(tmp_path: Path) -> None:
    staging = tmp_path / 'partial'
    staging.mkdir()
    (staging / 'part.kenforma').write_text('x = 1\n', encoding='utf-8')
    m = build_release_package(staging, ReleasePackageSpec('REL-3', 'PN-3', 'A', 'Partial'))
    assert m.is_complete is False
    assert set(m.missing_categories) == {'step_3d', 'drawing', 'bom'}

    with pytest.raises(ValueError, match='classification'):
        build_release_package(staging, ReleasePackageSpec('REL-4', 'PN-4', 'A', 'Bad', classification='SECRET'))


def test_zero_occ_qt_opengl_import_hygiene() -> None:
    code = (
        'import sys; '
        'import kenforma.export.release_package as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "build_release_package")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
