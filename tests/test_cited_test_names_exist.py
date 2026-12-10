"""
tests/test_cited_test_names_exist.py
====================================
Every test class named in a docstring or comment must exist.

Prose that cites a test by name is load-bearing in this repo. It is how
one seat tells the next which assertion holds a decision down —
"``TestWhatIsNotASeamSplit`` holds all three down", "``TestBackendName``
pins it and explains why", "a floor that drops silently is the thing
this table exists to prevent". A reader who follows one of those names
and finds nothing has to reconstruct the argument from scratch, and the
prose that sent them there still reads as authoritative.

Nothing catches that today. A renamed or inlined test class leaves every
citation of it silently wrong, and the suite stays green because a
comment is not code.

This is the same shape as two defects already found by hand:

* ``BINDING_FLOOR``'s comment said "distinct OCC faces bound" while the
  assertion counted names (round eight, fixed in PR #66).
* ``solid_probe.py`` cites ``TestTheProbeAgreesWithTheHeuristic``, which
  does not exist (found by the OCC seat in PR #83).

Both were found by a person reading carefully. This file is that reading
turned into a gate.

Scope: ``kenforma/`` and ``tests/``. Docstrings via ``ast``, comments via
``tokenize`` — the `#:` attribute comments matter, and they are the ones
``ast`` cannot see.

Owned by the QA seat. Pure Python; no marker.
"""

from __future__ import annotations

import ast
import io
import re
import tokenize
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent

#: Where a citation may live. `docs/` is deliberately out of scope: it
#: cites tests constantly and is prose for humans, not a place a rename
#: should be able to fail the suite.
SCANNED = ('kenforma', 'tests')

#: A citation. ``Test`` followed by an uppercase letter, so ordinary
#: English — "Tests", "Testing", "Tested" — is not swept up. A
#: ``Class::method`` citation is matched on its class half, which is the
#: part this file can resolve.
CITATION = re.compile(r'\b(Test[A-Z][A-Za-z0-9_]*)')

#: Names that are real classes from outside this repo, so they resolve
#: for a reader even though nothing here defines them. Keep this list
#: short and specific: every entry is a hole in the check.
FOREIGN = frozenset({
    'TestCase',        # unittest.TestCase
    'TestReport',      # pytest's report object
    'TestShortLogReport',
})

#: Citations that do not resolve, with the seat that owns the prose and
#: what it looks like it meant. **This is a defect register, not a
#: quarantine**: the assertion below still runs over the whole tree, a
#: *new* unresolved citation fails immediately, and
#: ``test_every_known_entry_is_still_unresolved`` fails the moment one is
#: fixed — so whoever fixes it has to come here and delete the entry.
#:
#: Neither of these is a rename this seat can make on another seat's
#: behalf: the first names a *method*, not a class, and the second has no
#: single obvious target. Both are reported rather than guessed at.
KNOWN_UNRESOLVED = {
    'TestScrollWallInsideTheBore': (
        'tests/test_drawing_binding_occ.py',
        'seat 2 (OCC)',
        'The thing that pins which three scroll sides the bore consumes '
        'is a method, not a class: '
        'TestNoRegressionAgainstTheAuditBaseline::'
        'test_volute_casing_trades_three_scroll_sides_for_the_bore.',
    ),
    'TestTheProbeAgreesWithTheHeuristic': (
        'kenforma/drawing/binding/solid_probe.py',
        'seat 2 (OCC)',
        'No class of this name exists. The nearest thing asserting the '
        'probe-versus-heuristic relation is '
        'TestRefinementOnlyEverRemoves in '
        'tests/test_drawing_binding_through_cut_occ.py, but that is a '
        'guess at intent rather than a rename, so it is left to that '
        'seat. Found independently by PR #83.',
    ),
}


def _python_files() -> list[Path]:
    out: list[Path] = []
    for directory in SCANNED:
        out += [
            p for p in sorted((REPO_ROOT / directory).rglob('*.py'))
            if '__pycache__' not in p.parts
        ]
    return out


def _defined_class_names() -> set[str]:
    """Every class defined anywhere in the scanned tree.

    Not just ``Test*``: a citation is resolvable if *something* by that
    name exists, and restricting the definition side would make the
    check stricter than the claim it is testing.
    """
    names: set[str] = set()
    for path in _python_files():
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if isinstance(node, ast.ClassDef):
                names.add(node.name)
    return names


def _prose(path: Path) -> list[tuple[int, str]]:
    """Every docstring and comment in `path`, with a line number."""
    source = path.read_text(encoding='utf-8')
    found: list[tuple[int, str]] = []

    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.Module, ast.ClassDef,
                             ast.FunctionDef, ast.AsyncFunctionDef)):
            text = ast.get_docstring(node, clean=False)
            if text:
                found.append((getattr(node, 'lineno', 1), text))

    # Comments are not in the AST, and `#:` attribute comments are where
    # this repo puts its most load-bearing prose.
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type == tokenize.COMMENT:
            found.append((token.start[0], token.string))

    return found


def _citations() -> dict[str, list[str]]:
    """``{cited name: ['path:line', ...]}`` for the whole scanned tree."""
    out: dict[str, list[str]] = {}
    for path in _python_files():
        for line, text in _prose(path):
            for match in CITATION.finditer(text):
                name = match.group(1)
                if name in FOREIGN:
                    continue
                where = f'{path.relative_to(REPO_ROOT).as_posix()}:{line}'
                out.setdefault(name, []).append(where)
    return out


@pytest.fixture(scope='module')
def citations() -> dict[str, list[str]]:
    return _citations()


@pytest.fixture(scope='module')
def defined() -> set[str]:
    return _defined_class_names()


class TestTheScanItself:
    """A scan that finds nothing passes for the wrong reason."""

    def test_it_reads_a_useful_number_of_files(self):
        assert len(_python_files()) > 100

    def test_it_finds_the_classes_this_file_defines(self, defined):
        assert 'TestTheScanItself' in defined
        assert 'TestEveryCitedTestExists' in defined

    def test_it_finds_citations(self, citations):
        # This module's own docstring cites three real classes.
        assert 'TestWhatIsNotASeamSplit' in citations
        assert 'TestBackendName' in citations

    def test_it_reads_hash_colon_comments_not_just_docstrings(self,
                                                              citations):
        """The volute_casing citation lives in a `#:` comment, which
        `ast` cannot see. If this stops passing, the tokenize half of
        the scan has been lost and the check silently narrows."""
        where = citations['TestScrollWallInsideTheBore']
        assert any(w.startswith('tests/test_drawing_binding_occ.py')
                   for w in where)

    def test_ordinary_english_is_not_a_citation(self):
        for word in ('Tests', 'Testing', 'Tested', 'Testable', 'test_foo'):
            assert not CITATION.fullmatch(word), word

    def test_a_class_style_name_is_a_citation(self):
        for word in ('TestFoo', 'TestTheThing', 'TestA'):
            assert CITATION.fullmatch(word), word


class TestEveryCitedTestExists:

    def test_no_citation_names_a_class_that_does_not_exist(
            self, citations, defined):
        broken = {
            name: where for name, where in sorted(citations.items())
            if name not in defined and name not in KNOWN_UNRESOLVED
        }
        assert broken == {}, (
            'Prose cites test classes that do not exist:\n  ' +
            '\n  '.join(f'{name} — cited at {", ".join(where)}'
                        for name, where in broken.items()) +
            '\n\nEither the class was renamed and the prose should follow '
            'it, or the prose is describing a test that was never '
            'written. If it belongs to another seat and the right fix is '
            'not an obvious rename, add it to KNOWN_UNRESOLVED in this '
            'file with the owner, and report it.'
        )

    def test_every_known_entry_is_still_unresolved(self, defined):
        """The register may only shrink, and only deliberately.

        A fixed citation makes its entry stale, and a stale entry is how
        a defect register turns into a list nobody reads. This fails the
        moment one is fixed, so the fixer deletes the entry.
        """
        resolved = sorted(n for n in KNOWN_UNRESOLVED if n in defined)
        assert resolved == [], (
            f'{resolved} now resolve(s). Delete the entry from '
            f'KNOWN_UNRESOLVED in this file — the fix is done.'
        )

    def test_every_known_entry_is_still_cited(self, citations):
        """And the other way: prose deleted rather than corrected also
        makes the entry stale."""
        gone = sorted(n for n in KNOWN_UNRESOLVED if n not in citations)
        assert gone == [], (
            f'{gone} is no longer cited anywhere. Delete the entry from '
            f'KNOWN_UNRESOLVED in this file.'
        )

    def test_every_known_entry_names_a_file_that_exists(self):
        for name, (path, _seat, _note) in KNOWN_UNRESOLVED.items():
            assert (REPO_ROOT / path).exists(), (name, path)

    def test_the_register_stays_small(self):
        # Not a style rule. This register is the escape hatch, and an
        # escape hatch that grows is the check failing by another route.
        assert len(KNOWN_UNRESOLVED) <= 5
