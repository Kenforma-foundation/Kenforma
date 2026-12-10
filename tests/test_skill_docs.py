"""
Every claim in ``skills/*/SKILL.md`` that a machine can check.

The two skill documents are what somebody else's Claude reads before it
writes a `.kenforma` file. They are documentation the model follows
*literally*: an API name that no longer exists there produces code that
fails on the user's first run, in their editor, with nothing in this
repository having noticed.

Why this file exists
--------------------
Kenforma already guards another model-facing artefact. The
collaboration walkthrough has ``tests/test_collaboration_demo.py``.
**The skills had nothing**, and they are the artefact furthest from
anyone who would notice: a skill fails in front of a customer. The
embedded AI panel, and the test that pinned its system prompt, were
removed before the public release (2026-09-26).

The defect class is not hypothetical here. PR #13 removed three
documented APIs from these files that never existed, and replaced a
"known-good minimal file" that did not build.

What it found today: nothing
----------------------------
Every check below passes on the tree as it stands — 49 API names (the
count `test_the_api_checks_matched_something` itself makes: per skill,
per receiver, deduplicated within each; 41 as one set across both
files), 45 imported names, three whole-file examples that build. That
is worth saying plainly rather than dressing up: this is a regression
guard, not a bug fix. It earns its place by making the *next* rename fail here
instead of in someone's editor, and by asserting enough that a regex
which quietly stops matching fails rather than passes.

Cloud tier: no Qt, no OCC, no network. Parsing markdown and building
parts is all of it.

Run with:
    pytest tests/test_skill_docs.py -v
"""

from __future__ import annotations

import importlib
import re
from pathlib import Path

import pytest

from kenforma.assembly import Assembly
from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.sketch import Sketch

SKILLS_DIR = Path(__file__).parent.parent / 'skills'
SKILLS = sorted(SKILLS_DIR.rglob('SKILL.md'))
IDS = [p.parent.name for p in SKILLS]


def _blocks(path: Path) -> list:
    """Every fenced code block in a skill document."""
    return re.findall(r'```\w*\n(.*?)```', path.read_text(encoding='utf-8'),
                      re.S)


def _whole_files(path: Path) -> list:
    """The blocks that are a complete part file rather than a fragment.

    A block that builds a ``Part`` with a ``UnitSystem`` is something a
    user can paste and run, which is the only kind this file can honestly
    put through the runner.
    """
    return [b for b in _blocks(path)
            if 'Part(' in b and 'UnitSystem(' in b]


def _members(cls) -> set:
    return {name for name in dir(cls) if not name.startswith('__')}


def test_there_are_skill_documents_to_check():
    """A rule that matched nothing would pass for ever and guard nothing."""
    assert len(SKILLS) >= 2, [str(p) for p in SKILLS]


# ── The APIs the skills tell a model to call ──────────────────────────────────

@pytest.mark.parametrize('skill', SKILLS, ids=IDS)
@pytest.mark.parametrize('receiver,pattern,owner', [
    ('part',     r'\bpart\.([a-z_]+)\(',              Part),
    ('assembly', r'\b(?:assembly|asm)\.([a-z_]+)\(',  Assembly),
    ('sketch',   r'\b(?:sk|s)\.([a-z_]+)\(',          Sketch),
], ids=['part', 'assembly', 'sketch'])
def test_every_method_named_exists(skill, receiver, pattern, owner):
    named = set(re.findall(pattern, skill.read_text(encoding='utf-8')))
    missing = sorted(n for n in named if n not in _members(owner))
    assert missing == [], (
        f'{skill.parent.name} tells a model to call {receiver} methods that '
        f'do not exist: {missing}')


def test_the_api_checks_matched_something():
    """The regexes above, asserted as a body rather than per file.

    The debug skill legitimately names no assembly methods; the author
    skill names twenty on `part` alone. Counting across both is what
    makes a regex that silently stopped matching visible, without
    forcing a shape on either document.
    """
    total = 0
    for skill in SKILLS:
        text = skill.read_text(encoding='utf-8')
        for pattern in (r'\bpart\.([a-z_]+)\(',
                        r'\b(?:assembly|asm)\.([a-z_]+)\(',
                        r'\b(?:sk|s)\.([a-z_]+)\('):
            total += len(set(re.findall(pattern, text)))
    assert total >= 30, f'only {total} API names found across {len(SKILLS)}'


@pytest.mark.parametrize('skill', SKILLS, ids=IDS)
def test_every_material_named_exists(skill):
    named = set(re.findall(r'\bMaterial\.([a-z_]+)\(',
                           skill.read_text(encoding='utf-8')))
    missing = sorted(n for n in named if not hasattr(Material, n))
    assert missing == [], (
        f'{skill.parent.name} names materials that do not exist: {missing}')


# ── The imports the skills tell a model to write ──────────────────────────────

def _import_lines(skill: Path) -> list:
    """``from kenforma… import a, b`` lines, module and names."""
    found = []
    for line in skill.read_text(encoding='utf-8').splitlines():
        match = re.match(
            r'\s*from\s+(kenforma[\w.]*)\s+import\s+(.+?)\s*(?:#.*)?$', line)
        if match and not match.group(2).startswith('('):
            found.append((match.group(1),
                          [n.strip() for n in match.group(2).split(',')
                           if n.strip()]))
    return found


@pytest.mark.parametrize('skill', SKILLS, ids=IDS)
def test_every_import_resolves(skill):
    """The first line of generated code, and the first thing to break.

    A model that writes the import the skill showed it gets an
    ImportError before any geometry is attempted, which is the worst
    possible first impression and the cheapest thing to check.
    """
    problems = []
    for module_name, names in _import_lines(skill):
        try:
            module = importlib.import_module(module_name)
        except ImportError as e:
            problems.append(f'{module_name}: {e}')
            continue
        problems += [f'{module_name} has no {n!r}'
                     for n in names if not hasattr(module, n)]
    assert problems == [], f'{skill.parent.name}: {problems}'


def test_the_import_check_matched_something():
    total = sum(len(names) for skill in SKILLS
                for _module, names in _import_lines(skill))
    assert total >= 30, f'only {total} imported names found'


# ── The examples a user would paste ───────────────────────────────────────────

@pytest.mark.parametrize('skill', SKILLS, ids=IDS)
def test_every_whole_file_example_builds(skill, tmp_path):
    """The check PR #13 paid for.

    A "known-good minimal file" that does not build has shipped in these
    documents before. It is the one claim in a skill that can be settled
    completely rather than argued about, so it is settled here.
    """
    blocks = _whole_files(skill)
    for index, body in enumerate(blocks):
        path = tmp_path / f'{skill.parent.name}_{index}.kenforma'
        path.write_text(body, encoding='utf-8')
        result = KenformaRunner().run(str(path))
        assert not result.exception, (
            f'{skill.parent.name} example {index} raised:\n'
            f'{result.exception}')
        assert result.errors == [], (
            f'{skill.parent.name} example {index} did not build: '
            f'{result.errors}')
        assert result.part is not None or result.assembly is not None, (
            f'{skill.parent.name} example {index} built nothing at all')


def test_the_examples_exist_to_be_built():
    total = sum(len(_whole_files(skill)) for skill in SKILLS)
    assert total >= 3, (
        f'only {total} runnable whole-file examples across the skills; a '
        f'document that shows none is one nobody can check')


# ── The classification header, which the skills also teach ────────────────────

@pytest.mark.parametrize('skill', SKILLS, ids=IDS)
def test_the_classification_levels_named_are_real(skill):
    """A skill that teaches a level the runner does not know teaches a
    file that reads as controlled — the gate treats an unrecognised
    header as the thing it must protect."""
    from kenforma.runner import Classification

    known = {level.value for level in Classification}
    named = set(re.findall(r'#\s*Classification:\s*([A-Z][A-Z ]+)',
                           skill.read_text(encoding='utf-8')))
    unknown = sorted(n.strip() for n in named if n.strip() not in known)
    assert unknown == [], (
        f'{skill.parent.name} names classification levels the runner does '
        f'not recognise: {unknown}. An unrecognised header is refused by '
        f'every gate, so a model taught one writes files that get no AI '
        f'assistance and no STEP export.')
