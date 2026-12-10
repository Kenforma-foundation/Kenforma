"""
tests/test_drawing_dxf_r12_bytes.py
==================================
U12 check 13: ``backend='dxf'`` still writes R12 ``AC1009`` bytes.

Two fixtures — the bracket sheet, and a section+hatch sheet — are
hashed after ``stable_export_bytes``. A byte that moves fails.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

pytest.importorskip('ezdxf', reason='ezdxf required for the DXF backend')
pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from tests._stable_export import stable_export_bytes

DRAWINGS = Path(__file__).resolve().parent.parent / 'drawings'

# OCC-verified at 537b8a91 on OCCT 7.9.0 and 8.0.1, twice each,
# deterministic. ``backend='dxf'`` only. Hashes are of
# ``stable_export_bytes`` so ezdxf clocks do not move the pin.
# A later change that would move these bytes must stop and report
# rather than re-pin.
R12_SHA256 = {
    # re-pinned after #3455: projection symbol moved +21.603 mm X (104 VERTEX); entity counts/types unchanged (Lead 2 ruling 2026-10-20)
    'bracket': (
        'fdb72417d0dad5c206baac7650191bed'
        '1620cacf3fe68d84bfa1a61f89cb6cbc'
    ),
    'sae_manifold_section': (
        'b1a875987da79d7ec4c053975b00e13e'
        'eb59eea593265de38cc5e2d26cb4de16'
    ),
}


def _export_r12(name, tmp_path):
    from kenforma.drawing._runner import draw_kendraw_file

    out = tmp_path / f'{name}.dxf'
    result = draw_kendraw_file(
        DRAWINGS / f'{name}.kendraw', out=out, backend='dxf')
    assert result.success, result.errors
    raw = out.read_bytes()
    import ezdxf
    doc = ezdxf.readfile(str(out))
    assert doc.header['$ACADVER'] == 'AC1009'
    return stable_export_bytes(raw)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.mark.occ
@pytest.mark.parametrize('name', ('bracket', 'sae_manifold_section'))
def test_r12_bytes_match_the_pin(name, tmp_path):
    digest = _sha256(_export_r12(name, tmp_path))
    assert digest == R12_SHA256[name], (
        f'{name}.dxf R12 bytes moved; got {digest}')
