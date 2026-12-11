"""CI monolith LOC ratchet enforcing shrinking ceilings on core modules.

Wave 6A locks `kenforma/solver/aidl.py` and `kenforma/drawing/binding/occ_attrs.py`
strictly at or below 5,000 LOC and caps the remaining three core modules at their
current Wave 5 ceilings (to be tightened to <= 5,000 LOC in Wave 6B).
"""

from __future__ import annotations

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

# Shrinking LOC ceilings for the five core monolith targets.
# Ceilings may only be lowered, never raised.
MONOLITH_LOC_CEILINGS: dict[str, int] = {
    "kenforma/solver/aidl.py": 5_000,
    "kenforma/drawing/binding/occ_attrs.py": 5_000,
    "kenforma/export/_step/evaluator.py": 8_100,
    "kenforma/part/__init__.py": 7_300,
    "kenforma/gpu/first_paint_lod.py": 6_600,
}


@pytest.mark.parametrize(("rel_path", "max_loc"), sorted(MONOLITH_LOC_CEILINGS.items()))
def test_monolith_stays_within_loc_ceiling(rel_path: str, max_loc: int) -> None:
    """Every tracked core module must stay at or below its LOC ratchet ceiling."""
    target = REPO_ROOT / rel_path
    assert target.is_file(), f"Missing tracked module: {rel_path}"
    loc = len(target.read_text(encoding="utf-8").splitlines())
    assert loc <= max_loc, (
        f"{rel_path} grew to {loc} LOC, exceeding its ratchet ceiling of {max_loc} LOC"
    )
