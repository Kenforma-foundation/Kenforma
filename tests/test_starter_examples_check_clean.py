"""
tests/test_starter_examples_check_clean.py
==========================================
Starter examples must pass ``kenforma check`` with zero warnings.

A new user's first check should not report leftover degrees of
freedom. The starter set is the numbered ``.kenforma`` list under
the ``## Examples`` heading in ``AGENTS.md`` when that file and
heading are on the tree (PR #2694 adds the file; it is not on main
yet, and this test does not create it). If the heading is present
but no numbered ``examples/*.kenforma`` rows parse, the test fails;
it does not fall back to a default list. Fall back to the hard-coded
PR #2694 list only when the file or the ``## Examples`` heading is
absent. ``README.md``'s start-here file is
``examples/first_hour.kenforma`` ("That is the first-hour path"),
already item 5 of the same list. Item 8 of the AGENTS list is
``drawings/bracket.kendraw``, which ``kenforma check`` does not run.

``kenforma_check`` is a thin wrapper around
``KenformaRunner.run`` (``tests/test_runner.py`` calls that same
function). This test uses the runner so each sketch's DOF is
visible, which is what the CLI prints as
"N degree(s) of freedom remaining — sketch is underconstrained".
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from kenforma.runner import KenformaRunner


REPO = Path(__file__).resolve().parent.parent
EXAMPLES = REPO / "examples"

#: Heading that opens the teaching-order list in AGENTS.md (PR #2694).
_AGENTS_MARKER = "## Examples"

_EXAMPLE_ITEM = re.compile(r"^\d+\.\s+\[examples/([A-Za-z0-9_.-]+\.kenforma)\]")

#: PR #2694 ``AGENTS.md``, ``## Examples``, the
#: ``.kenforma`` rows only, in that order. ``README.md`` Quick start
#: names ``examples/first_hour.kenforma`` as the first-hour path.
_HARDCODED_STARTERS = (
    "filleted_block.kenforma",
    "chamfered_block.kenforma",
    "cut_plate.kenforma",
    "open_box.kenforma",
    "first_hour.kenforma",
    "gdt_pad.kenforma",
    "bracket.kenforma",
)


def _starters_from_agents_md() -> tuple[str, ...] | None:
    """Numbered ``examples/*.kenforma`` rows under ``## Examples``, or None.

    None means ``AGENTS.md`` is missing or has no ``## Examples``
    heading. An empty tuple means the heading is present but no rows
    parsed; the caller must fail rather than fall back.
    """
    path = REPO / "AGENTS.md"
    if not path.is_file():
        return None
    lines = path.read_text(encoding="utf-8").splitlines()
    start = next(
        (i for i, line in enumerate(lines) if line.strip() == _AGENTS_MARKER),
        None,
    )
    if start is None:
        return None
    found: list[str] = []
    for line in lines[start + 1 :]:
        if line.startswith("#"):
            break
        match = _EXAMPLE_ITEM.match(line.strip())
        if match:
            found.append(match.group(1))
    return tuple(found)


def starter_examples() -> tuple[str, ...]:
    """Starter ``.kenforma`` files from ``## Examples``, or the fallback list.

    The fallback is used only when ``AGENTS.md`` or its ``## Examples``
    heading is absent. A present heading with no parseable rows fails.
    """
    parsed = _starters_from_agents_md()
    if parsed is None:
        return _HARDCODED_STARTERS
    if not parsed:
        raise AssertionError(
            "AGENTS.md has ## Examples but no numbered examples/*.kenforma rows parsed"
        )
    return parsed


def test_the_starter_list_includes_cut_plate():
    """The file this seat was sent to fix has to be in the set."""
    assert "cut_plate.kenforma" in starter_examples()


def test_missing_agents_md_falls_back_to_the_hardcoded_list(monkeypatch, tmp_path):
    monkeypatch.setattr("tests.test_starter_examples_check_clean.REPO", tmp_path)
    assert starter_examples() == _HARDCODED_STARTERS


def test_agents_md_without_examples_heading_falls_back(monkeypatch, tmp_path):
    (tmp_path / "AGENTS.md").write_text(
        "# Kenforma\n\n## Tests\n\n1. [examples/bracket.kenforma](examples/bracket.kenforma)\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("tests.test_starter_examples_check_clean.REPO", tmp_path)
    assert starter_examples() == _HARDCODED_STARTERS


def test_examples_heading_with_no_rows_fails_and_does_not_fall_back(monkeypatch, tmp_path):
    (tmp_path / "AGENTS.md").write_text(
        "# Kenforma\n\n## Examples\n\nTeaching order.\n\n"
        "## Known follow-ups\n\n"
        "1. [examples/bracket.kenforma](examples/bracket.kenforma)\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("tests.test_starter_examples_check_clean.REPO", tmp_path)
    with pytest.raises(AssertionError, match="## Examples"):
        starter_examples()


def test_examples_heading_rows_are_the_starter_list(monkeypatch, tmp_path):
    (tmp_path / "AGENTS.md").write_text(
        "## Examples\n"
        "1. [examples/cut_plate.kenforma](examples/cut_plate.kenforma) — x\n"
        "2. [examples/open_box.kenforma](examples/open_box.kenforma) — y\n"
        "8. [drawings/bracket.kendraw](drawings/bracket.kendraw) — z\n"
        "## Known follow-ups\n"
        "1. [examples/bracket.kenforma](examples/bracket.kenforma) — later\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("tests.test_starter_examples_check_clean.REPO", tmp_path)
    assert starter_examples() == (
        "cut_plate.kenforma",
        "open_box.kenforma",
    )


@pytest.mark.parametrize("filename", starter_examples())
def test_starter_example_passes_kenforma_check(filename):
    path = EXAMPLES / filename
    assert path.is_file(), filename
    result = KenformaRunner(solve_sketches=True).run(str(path))
    assert result.success, result.errors
    assert result.errors == []
    assert result.sketch_results, filename
    for sketch in result.sketch_results:
        text = " ".join(sketch.warnings)
        assert "underconstrained" not in text, (filename, sketch.name, text)
        assert "degree(s) of freedom" not in text, (filename, sketch.name, text)
        assert sketch.warnings == [], (filename, sketch.name, sketch.warnings)
        assert sketch.dof == 0, (filename, sketch.name, sketch.dof, sketch.warnings)
        assert sketch.errors == []
    assert result.warnings == [], result.warnings
