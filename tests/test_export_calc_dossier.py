"""Tests for Export v9 engineering calculation-sheet & compliance dossier compiler."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.export.calc_dossier import (
    CalcDossierSpec,
    CalcEquationCheck,
    CalcInput,
    CalcSection,
    compile_calc_dossier,
    verify_calc_dossier_signature,
)


def _sample_spec(*, include_fail: bool = False) -> CalcDossierSpec:
    struct_checks = [
        CalcEquationCheck(
            'S-01',
            'Lug net-section stress',
            'sigma = P / A_net',
            180.0,
            276.0,
            'MPa',
            relation='<=',
            standard_ref='NASA-STD-5020',
        ),
        CalcEquationCheck(
            'S-02',
            'Buckling margin',
            'SF_buck = P_cr / P',
            1.55,
            1.50,
            '-',
            relation='>=',
            warn_margin_pct=10.0,
            standard_ref='NASA SP-8007',
        ),
    ]
    if include_fail:
        struct_checks.append(
            CalcEquationCheck(
                'S-03',
                'Pin bearing stress',
                'sigma_br = P / (D*t)',
                620.0,
                552.0,
                'MPa',
                relation='<=',
            )
        )
    return CalcDossierSpec(
        document_id='CALC-2026-001',
        title='Payload Bracket & Cold-Plate Dossier',
        part_number='BRK-6061',
        revision='B',
        author='A. Engineer',
        reviewer='B. Reviewer',
        sections=(
            CalcSection(
                '1',
                'Structural Sizing',
                'STRUCTURAL',
                summary='Launch quasi-static load case & lug analysis.',
                inputs=(
                    CalcInput('Design Load', 'P', 12000.0, 'N', 'ICD Rev 2'),
                    CalcInput('Alloy', 'Mat', 'Al 6061-T6 & anodized', '-', 'Drawing'),
                ),
                checks=tuple(struct_checks),
            ),
            CalcSection(
                '2',
                'Thermal Margin',
                'THERMAL',
                checks=(
                    CalcEquationCheck('T-01', 'Junction temp', 'T_j = T_c + Q*R_jc', 78.0, 110.0, 'C'),
                ),
            ),
        ),
        notes=('All loads include 1.5x ultimate safety factor.',),
    )


def test_dossier_pass_warn_fail_and_sha256_tamper_detection() -> None:
    d_warn = compile_calc_dossier(_sample_spec(include_fail=False))
    assert d_warn.overall_status == 'WARN'
    assert d_warn.counts_by_status == {'PASS': 2, 'WARN': 1, 'FAIL': 0}
    assert d_warn.governing_check_id == 'S-02'
    assert d_warn.min_safety_factor == pytest.approx(1.55 / 1.50, rel=1e-9)

    raw_json = d_warn.to_json()
    assert verify_calc_dossier_signature(raw_json)
    # Tampering with a single field breaks the SHA-256 signature
    tampered = json.loads(raw_json)
    tampered['overall_status'] = 'PASS'
    assert not verify_calc_dossier_signature(json.dumps(tampered))

    # FAIL status overrides WARN and PASS
    d_fail = compile_calc_dossier(_sample_spec(include_fail=True))
    assert d_fail.overall_status == 'FAIL'
    assert d_fail.counts_by_status['FAIL'] == 1
    assert d_fail.governing_check_id == 'S-03'


def test_html5_and_markdown_rendering_and_escaping() -> None:
    d = compile_calc_dossier(_sample_spec(include_fail=False))
    assert d.html5.startswith('<!DOCTYPE html>')
    assert 'badge-WARN' in d.html5
    assert 'Al 6061-T6 &amp; anodized' in d.html5
    assert d.content_sha256 in d.html5
    assert '# Payload Bracket & Cold-Plate Dossier' in d.markdown
    assert d.content_sha256 in d.markdown


def test_validation_refusals() -> None:
    with pytest.raises(TypeError):
        compile_calc_dossier('not-a-spec')  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        CalcEquationCheck('C1', 'Bad rel', 'a=b', 1.0, 2.0, relation='==')
    with pytest.raises(ValueError):
        CalcEquationCheck('C1', 'Zero allow', 'a=b', 1.0, 0.0)
    with pytest.raises(ValueError):
        CalcDossierSpec('DOC1', 'Title', 'PN', 'A', 'Auth', sections=())


def test_fresh_subprocess_zero_occ_qt_gl() -> None:
    code = (
        'import sys\n'
        'import kenforma.export.calc_dossier\n'
        'loaded = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not loaded, f"Unexpected heavy imports: {loaded}"\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
