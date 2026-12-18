"""Regression tests for Issue #150: solve_assembly() with unnamed mates (name='')."""
from __future__ import annotations

from pathlib import Path
import pytest

from kenforma.assembly import Assembly, AxisRef, FaceRef
from kenforma.units import degree, mm


_PART_SRC = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='link',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def base(sk):
    sk.polyline(
        [(0.0 * mm, 0.0 * mm), (40.0 * mm, 0.0 * mm), (40.0 * mm, 20.0 * mm), (0.0 * mm, 20.0 * mm)],
        name='outline',
    )
    return sk

part.extrude(base, depth=10.0 * mm, name='Body')
"""


def _build_unnamed_mates_assembly(tmp_path: Path) -> Assembly:
    pfile = tmp_path / "link.kenforma"
    pfile.write_text(_PART_SRC, encoding="utf-8")

    asm = Assembly("unnamed_mates_asm")
    base = asm.insert(pfile, name="base")
    arm = asm.insert(pfile, name="arm")
    arm.set_pose(tx=15.0 * mm, ty=8.0 * mm, tz=5.0 * mm, rz=12.0 * degree)

    asm.mate_fixed(base)
    # Unnamed coaxial/concentric mate (AxisRef contains np.ndarray direction_local)
    asm.mate_concentric(
        AxisRef(base, "z_axis", direction_local=(0.0, 0.0, 1.0), point_local=(0.0 * mm, 0.0 * mm, 0.0 * mm)),
        AxisRef(arm, "z_axis", direction_local=(0.0, 0.0, 1.0), point_local=(0.0 * mm, 0.0 * mm, 0.0 * mm)),
        name="",
    )
    # Unnamed face distance mate (FaceRef contains np.ndarray normal_local)
    asm.mate_distance(
        FaceRef(base, "top", normal_local=(0.0, 0.0, 1.0), point_local=(0.0 * mm, 0.0 * mm, 10.0 * mm)),
        FaceRef(arm, "bottom", normal_local=(0.0, 0.0, 1.0), point_local=(0.0 * mm, 0.0 * mm, 0.0 * mm)),
        distance=5.0 * mm,
        name="",
    )
    # Unnamed angle mate
    asm.mate_angle(
        AxisRef(base, "x_axis", direction_local=(1.0, 0.0, 0.0), point_local=(0.0 * mm, 0.0 * mm, 0.0 * mm)),
        AxisRef(arm, "x_axis", direction_local=(1.0, 0.0, 0.0), point_local=(0.0 * mm, 0.0 * mm, 0.0 * mm)),
        angle=30.0 * degree,
        name="",
    )
    return asm


@pytest.mark.parametrize("backend", ["auto", "sparse_se3"])
def test_solve_assembly_with_unnamed_mates_does_not_crash(tmp_path: Path, backend: str):
    """Issue #150: unnamed mates must not crash with ambiguous NumPy truth-value ValueError."""
    asm = _build_unnamed_mates_assembly(tmp_path)
    res = asm.solve(backend=backend)
    assert res.converged is True
    assert res.residual < 1e-4
    if backend == "auto":
        # Post-solve residuals dict must use fallback 'mate_<idx>' keys for unnamed mates
        assert len(res.residuals) >= 3
        assert any(k.startswith("mate_") for k in res.residuals)
