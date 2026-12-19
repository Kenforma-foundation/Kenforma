"""Regression tests for Issue #166: Assembly.insert() child part error surfacing."""
from __future__ import annotations

from pathlib import Path

from kenforma.runner import KenformaRunner


_BAD_IMPORT_PART = """\
# Classification: UNCONTROLLED
import nonexistent_helper_module
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='bad_part',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
"""

_BAD_SYNTAX_PART = """\
# Classification: UNCONTROLLED
def broken(
    return 42
"""

_GOOD_PART = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='good_part',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def base(sk):
    sk.polyline(
        [(0.0 * mm, 0.0 * mm), (30.0 * mm, 0.0 * mm), (30.0 * mm, 30.0 * mm), (0.0 * mm, 30.0 * mm)],
        name='outline',
    )
    return sk

part.extrude(base, depth=10.0 * mm, name='Body')
"""


def test_mated_assembly_surfaces_child_import_error_in_value_error_and_result(tmp_path: Path):
    """Issue #166 repro: bad child import + a.axis('Cyl1.lateral') surfaces root cause."""
    (tmp_path / "bad_part.kenforma").write_text(_BAD_IMPORT_PART, encoding="utf-8")
    (tmp_path / "good_part.kenforma").write_text(_GOOD_PART, encoding="utf-8")
    assy_file = tmp_path / "assy.kenforma"
    assy_file.write_text(
        """\
# Classification: UNCONTROLLED
from kenforma.assembly import Assembly

assembly = Assembly('repro_assy')
a = assembly.insert('bad_part.kenforma', name='A')
b = assembly.insert('good_part.kenforma', name='B')
assembly.mate_fixed(b)
assembly.mate_concentric(a.axis('Cyl1.lateral'), b.axis('Z'))
""",
        encoding="utf-8",
    )

    res = KenformaRunner().run(str(assy_file))
    assert res.success is False
    joined = "\n".join(res.errors)
    assert "nonexistent_helper_module" in joined
    # First error (ValueError from a.axis) itself carries the root cause
    assert "nonexistent_helper_module" in res.errors[0]
    assert "bad_part.kenforma" in res.errors[0]
    # And the partial Assembly._errors entry is also surfaced
    assert any("bad_part.kenforma:" in err and "nonexistent_helper_module" in err for err in res.errors[1:])


def test_unmated_assembly_surfaces_child_import_error_and_populates_load_errors(tmp_path: Path):
    """Unmated assembly loading a failing child surfaces error in RunResult & inst._load_errors."""
    (tmp_path / "bad_part.kenforma").write_text(_BAD_IMPORT_PART, encoding="utf-8")
    assy_file = tmp_path / "assy_unmated.kenforma"
    assy_file.write_text(
        """\
# Classification: UNCONTROLLED
from kenforma.assembly import Assembly

assembly = Assembly('unmated_assy')
a = assembly.insert('bad_part.kenforma', name='A')
a2 = assembly.insert('bad_part.kenforma', name='A2')
""",
        encoding="utf-8",
    )

    res = KenformaRunner().run(str(assy_file))
    assert res.assembly is not None
    assert res.errors
    assert any("nonexistent_helper_module" in err for err in res.errors)
    inst_a = res.assembly.get_instance("A")
    inst_a2 = res.assembly.get_instance("A2")
    assert inst_a is not None and inst_a.part is None
    assert any("nonexistent_helper_module" in err for err in inst_a._load_errors)
    # Memoized second insert of the same failing child also preserves _load_errors
    assert inst_a2 is not None and inst_a2.part is None
    assert any("nonexistent_helper_module" in err for err in inst_a2._load_errors)


def test_child_syntax_error_surfaced_in_assembly_run_result(tmp_path: Path):
    """A SyntaxError in an inserted child part is cleanly surfaced in RunResult.errors."""
    (tmp_path / "bad_syntax.kenforma").write_text(_BAD_SYNTAX_PART, encoding="utf-8")
    assy_file = tmp_path / "assy_syntax.kenforma"
    assy_file.write_text(
        """\
# Classification: UNCONTROLLED
from kenforma.assembly import Assembly

assembly = Assembly('syntax_assy')
a = assembly.insert('bad_syntax.kenforma', name='Bad')
""",
        encoding="utf-8",
    )

    res = KenformaRunner().run(str(assy_file))
    assert res.errors
    joined = "\n".join(res.errors)
    assert "bad_syntax.kenforma" in joined
    assert "Syntax error" in joined
