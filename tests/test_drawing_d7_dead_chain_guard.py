"""The D7 dead dimension chain stays gone, and the live walkers stay put.

The owning module is ``kenforma/geometry/dimension.py``. Its
module-level ``declared_*_for`` functions are pinned to the 60 live
names. The 25 of those that ``kenforma.geometry`` exports are pinned
in ``__all__``. A regex over every ``kenforma/**/*.py`` file rejects a
``D7_*_NEXT_LEFTOVER`` sentinel, a ``declared_(after_)*next_leftover_for``
walker, or an ``(after_)+next_leftover`` flag. An AST walk (no import)
rejects any other ``declared_*_for`` definition outside the owning
module, except the one live datum-target walker.
"""

from __future__ import annotations

import ast
import re
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
OWNING = "kenforma/geometry/dimension.py"
INIT = "kenforma/geometry/__init__.py"
DATUM = "kenforma/geometry/datum.py"
ANNOTATION = "kenforma/drawing/annotation/dimension.py"

# The one live ``declared_*_for`` that does not live in the owning module.
ALLOWED_FOREIGN = frozenset({
    (DATUM, "declared_datum_target_for"),
})

WALKER_NAME = re.compile(r"^declared_\w+_for$")
SENTINEL = re.compile(r"\bD7_[A-Za-z0-9_]*NEXT_LEFTOVER\b")
DEAD_WALKER = re.compile(r"\bdeclared_(?:after_)*next_leftover_for\b")
DEAD_FLAG = re.compile(r"\b(?:after_)+next_leftover\b")

# Source order in kenforma/geometry/dimension.py at the batch-4 tip.
LIVE_WALKERS = frozenset({
    "declared_tangent_plane_for",
    "declared_fcf_tangent_plane_for",
    "declared_unequally_disposed_for",
    "declared_unequally_disposed_offset_for",
    "declared_translation_for",
    "declared_derived_for",
    "declared_fcf_derived_for",
    "declared_unit_basis_for",
    "declared_fcf_unit_basis_for",
    "declared_average_for",
    "declared_fcf_average_for",
    "declared_mmc_for",
    "declared_lmc_for",
    "declared_diametral_for",
    "declared_arrows_outside_for",
    "declared_not_to_scale_for",
    "declared_limit_for",
    "declared_maximum_for",
    "declared_minimum_for",
    "declared_places_for",
    "declared_statistical_for",
    "declared_arc_length_for",
    "declared_spherical_for",
    "declared_controlled_radius_for",
    "declared_square_for",
    "declared_depth_for",
    "declared_counterbore_for",
    "declared_countersink_for",
    "declared_spotface_for",
    "declared_taper_for",
    "declared_slope_for",
    "declared_chamfer_for",
    "declared_thru_for",
    "declared_typical_for",
    "declared_equally_spaced_for",
    "declared_continuous_feature_for",
    "declared_between_for",
    "declared_between_extremities_for",
    "declared_origin_for",
    "declared_chain_for",
    "declared_through_line_for",
    "declared_hole_for",
    "declared_angular_for",
    "declared_ordinate_for",
    "declared_baseline_for",
    "declared_radial_for",
    "declared_diametral_dimension_for",
    "declared_diameter_dimension_for",
    "declared_linear_dimension_for",
    "declared_all_around_for",
    "declared_all_over_for",
    "declared_envelope_for",
    "declared_free_state_for",
    "declared_projected_for",
    "declared_independency_for",
    "declared_basic_for",
    "declared_fcf_basic_for",
    "declared_fcf_reference_for",
    "declared_reference_for",
    "declared_plus_minus_for",
})

# The subset of LIVE_WALKERS that is in kenforma.geometry.__all__.
EXPORTED_WALKERS = frozenset({
    "declared_tangent_plane_for",
    "declared_fcf_tangent_plane_for",
    "declared_unequally_disposed_for",
    "declared_unequally_disposed_offset_for",
    "declared_translation_for",
    "declared_fcf_derived_for",
    "declared_fcf_unit_basis_for",
    "declared_fcf_average_for",
    "declared_between_extremities_for",
    "declared_origin_for",
    "declared_chain_for",
    "declared_through_line_for",
    "declared_hole_for",
    "declared_angular_for",
    "declared_ordinate_for",
    "declared_baseline_for",
    "declared_radial_for",
    "declared_diametral_dimension_for",
    "declared_diameter_dimension_for",
    "declared_linear_dimension_for",
    "declared_basic_for",
    "declared_fcf_basic_for",
    "declared_fcf_reference_for",
    "declared_reference_for",
    "declared_plus_minus_for",
})

_FIXTURE_FILES = (OWNING, INIT, DATUM, ANNOTATION)


def _python_files(root: Path):
    kenforma = root / "kenforma"
    if not kenforma.is_dir():
        return
    yield from sorted(kenforma.rglob("*.py"))


def _rel(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def module_walker_names(source: str) -> set[str]:
    """Module-level ``declared_*_for`` function names in ``source``."""
    tree = ast.parse(source)
    return {
        node.name
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and WALKER_NAME.match(node.name)
    }


def live_walker_diff(source: str) -> str:
    """Empty when ``source`` defines exactly ``LIVE_WALKERS``."""
    found = module_walker_names(source)
    missing = sorted(LIVE_WALKERS - found)
    extra = sorted(found - LIVE_WALKERS)
    if not missing and not extra:
        return ""
    lines = [
        "declared_*_for in kenforma/geometry/dimension.py "
        "is not the pinned set of 60 live walkers",
        f"missing ({len(missing)}): " + ", ".join(missing),
        f"extra ({len(extra)}): " + ", ".join(extra),
    ]
    return "\n".join(lines)


def exported_names(source: str) -> set[str]:
    """Names bound by the ``__all__`` literal in ``source``."""
    tree = ast.parse(source)
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id == "__all__":
                value = ast.literal_eval(node.value)
                return set(value)
    raise AssertionError("kenforma/geometry/__init__.py has no __all__ literal")


def export_diff(source: str) -> str:
    """Empty when every exported live walker is still in ``__all__``."""
    found = exported_names(source)
    missing = sorted(EXPORTED_WALKERS - found)
    if not missing:
        return ""
    return (
        "live walkers missing from kenforma.geometry.__all__ "
        f"({len(missing)}): " + ", ".join(missing)
    )


def dead_pattern_hits(root: Path) -> list[str]:
    """Sentinel, dead-walker, and dead-flag hits under ``kenforma/``."""
    hits = []
    for path in _python_files(root):
        text = path.read_text(encoding="utf-8")
        rel = _rel(root, path)
        for pattern in (SENTINEL, DEAD_WALKER, DEAD_FLAG):
            for match in pattern.finditer(text):
                line = text.count("\n", 0, match.start()) + 1
                hits.append(f"{rel}:{line}: {match.group(0)}")
    return hits


def foreign_walker_defs(root: Path) -> list[tuple[str, str, int]]:
    """``declared_*_for`` defs outside the owning module, via AST."""
    found = []
    for path in _python_files(root):
        rel = _rel(root, path)
        if rel == OWNING:
            continue
        text = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(text)
        except SyntaxError as exc:
            found.append((rel, f"<syntax error: {exc}>", 1))
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if WALKER_NAME.match(node.name):
                    found.append((rel, node.name, node.lineno))
    return found


def foreign_walker_diff(root: Path) -> str:
    """Empty when the only foreign walker def is the datum-target one."""
    found = foreign_walker_defs(root)
    found_pairs = {(rel, name) for rel, name, _line in found}
    unexpected = sorted(
        f"{rel}:{line}: {name}"
        for rel, name, line in found
        if (rel, name) not in ALLOWED_FOREIGN
    )
    missing = sorted(
        f"{rel}: {name}"
        for rel, name in ALLOWED_FOREIGN - found_pairs
    )
    if not unexpected and not missing:
        return ""
    lines = [
        "declared_*_for definitions outside "
        "kenforma/geometry/dimension.py drifted"
    ]
    if unexpected:
        lines.append(
            f"unexpected ({len(unexpected)}): " + "; ".join(unexpected)
        )
    if missing:
        lines.append(f"missing ({len(missing)}): " + "; ".join(missing))
    return "\n".join(lines)


def guard_problems(root: Path) -> list[str]:
    """Every way ``root`` breaks the D7 chain pin. Empty means clean."""
    problems = []
    owning = root / OWNING
    init = root / INIT
    if not owning.is_file():
        problems.append(f"missing {OWNING}")
    else:
        message = live_walker_diff(owning.read_text(encoding="utf-8"))
        if message:
            problems.append(message)
    if not init.is_file():
        problems.append(f"missing {INIT}")
    else:
        message = export_diff(init.read_text(encoding="utf-8"))
        if message:
            problems.append(message)
    problems.extend(dead_pattern_hits(root))
    message = foreign_walker_diff(root)
    if message:
        problems.append(message)
    return problems


def assert_guard(root: Path) -> None:
    problems = guard_problems(root)
    assert not problems, "\n".join(problems)


def _fixture(tmp_path: Path) -> Path:
    """A copy of the four source files the pin reads."""
    for rel in _FIXTURE_FILES:
        dest = tmp_path / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, dest)
    return tmp_path


def test_d7_dead_chain_walkers_do_not_reappear():
    assert len(LIVE_WALKERS) == 60
    assert len(EXPORTED_WALKERS) == 25
    assert EXPORTED_WALKERS <= LIVE_WALKERS
    assert_guard(ROOT)


def test_guard_fails_when_a_live_walker_is_removed(tmp_path):
    root = _fixture(tmp_path)
    path = root / OWNING
    source = path.read_text(encoding="utf-8")
    mutated = source.replace(
        "def declared_mmc_for(",
        "def declared_mmc_retired(",
        1,
    )
    assert mutated != source
    path.write_text(mutated, encoding="utf-8")
    with pytest.raises(AssertionError, match="missing \\(1\\): declared_mmc_for"):
        assert_guard(root)


def test_guard_fails_when_a_walker_is_added_to_the_owning_module(tmp_path):
    root = _fixture(tmp_path)
    path = root / OWNING
    path.write_text(
        path.read_text(encoding="utf-8")
        + "\n\ndef declared_after_next_leftover_for(annotation, drawing):\n"
        + "    return False\n",
        encoding="utf-8",
    )
    with pytest.raises(AssertionError, match="extra \\(1\\): declared_after_next_leftover_for"):
        assert_guard(root)


def test_guard_fails_when_a_dead_flag_is_readded(tmp_path):
    root = _fixture(tmp_path)
    path = root / ANNOTATION
    path.write_text(
        path.read_text(encoding="utf-8") + "\nafter_next_leftover: bool = False\n",
        encoding="utf-8",
    )
    with pytest.raises(AssertionError, match=r"after_next_leftover"):
        assert_guard(root)


def test_guard_fails_when_a_dead_walker_is_readded_in_another_module(tmp_path):
    root = _fixture(tmp_path)
    path = root / "kenforma" / "drawing" / "x.py"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "def declared_after_next_leftover_for(annotation, drawing):\n"
        "    return False\n",
        encoding="utf-8",
    )
    with pytest.raises(AssertionError, match="kenforma/drawing/x.py"):
        assert_guard(root)


def test_fixture_copy_passes_the_guard(tmp_path):
    assert_guard(_fixture(tmp_path))
