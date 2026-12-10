"""
tests/test_example_headers.py
=============================
Every shipped ``.kenforma`` must say its export-control classification
out loud, and the detector must actually find what it says.

Why a separate check
--------------------
``detect_classification`` returns ``UNCONTROLLED`` when it finds no
marker. That is the right default for a parser — refusing to run an
unmarked file would break every scratch sketch — but it means the two
failure modes below are indistinguishable from a correctly-uncontrolled
file, at every gate in the system:

  1. **No marker at all.** The file never says. Export, the AI panel and
     the autodim CLI all treat it as exportable.
  2. **A marker the detector cannot reach.** PR #25: the scan was a flat
     first 20 lines, ``examples/turbopump_impeller.kenforma`` declares
     ITAR on line 22, and a controlled part read as UNCONTROLLED
     everywhere. Four other examples declare past line 20 and were right
     only because they say UNCONTROLLED — the value a missed marker falls
     back to. The bug was invisible precisely because the wrong answer
     and the default are the same string.

``tests/test_classification.py::TestShippedExamples`` (kernel/AI seat)
already asserts that a built Part agrees with
``detect_classification`` of its own header. That cannot catch either
case above: with no reachable marker, both sides say ``UNCONTROLLED``
and agree. This file closes that by reading the *declaration* out of the
source independently and holding the detector to it.

The ground truth here is deliberately stricter than the detector: the
documented form, ``# Classification: <value>``, colon included. The
detector matches any comment line containing the word, which is why
``engine_mount.kenforma`` — whose banner mentions "Classification
propagation" three lines above its real marker — resolves on the
description rather than the declaration. It gets the right answer there
only because both are UNCONTROLLED. See the note on
``test_no_example_is_resolved_by_a_line_that_is_not_its_declaration``.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from kenforma.runner import Classification, detect_classification


EXAMPLES_DIR = Path(__file__).parent.parent / 'examples'

# Collected at import so a renamed or emptied examples directory is a
# collection-time failure rather than a silently empty sweep.
EXAMPLE_FILES = sorted(EXAMPLES_DIR.rglob('*.kenforma'))

#: The count at the time of writing; the guard asserts "no fewer".
SHIPPED_EXAMPLE_COUNT = 69

#: The documented declaration form. Colon required — this is the line a
#: human writes on purpose, as opposed to prose that mentions the word.
DECLARATION = re.compile(r'^\s*#\s*Classification\s*:\s*(?P<value>.+?)\s*$')


def _declarations(source: str) -> list[tuple[int, str]]:
    """Every ``# Classification: ...`` line, as (1-based line no, value)."""
    return [
        (n, m.group('value'))
        for n, line in enumerate(source.splitlines(), start=1)
        if (m := DECLARATION.match(line))
    ]


def _expected_from(value: str) -> Classification:
    """What a declaration of `value` means, by the detector's own rules."""
    upper = value.upper()
    if 'ITAR' in upper:
        return Classification.ITAR
    if 'CLASSIFIED' in upper:
        return Classification.CLASSIFIED
    return Classification.UNCONTROLLED


def test_examples_directory_is_populated():
    """Guard against a sweep that passes because it found nothing."""
    assert EXAMPLES_DIR.is_dir(), f'examples dir missing: {EXAMPLES_DIR}'
    assert len(EXAMPLE_FILES) >= SHIPPED_EXAMPLE_COUNT, (
        f'expected at least {SHIPPED_EXAMPLE_COUNT} examples, '
        f'found {len(EXAMPLE_FILES)}'
    )


@pytest.mark.parametrize(
    'path', EXAMPLE_FILES, ids=lambda p: str(p.relative_to(EXAMPLES_DIR)),
)
class TestEveryExampleDeclaresItsClassification:

    def test_declares_a_classification(self, path):
        """The file must say. Silence reads as UNCONTROLLED everywhere."""
        decls = _declarations(path.read_text(encoding='utf-8'))
        assert decls, (
            f'{path.name} has no "# Classification: ..." line. Without one '
            f'every gate in the system — export, the AI panel, autodim — '
            f'treats it as UNCONTROLLED by default, and nothing anywhere '
            f'reports that the file never said.'
        )

    def test_the_detector_agrees_with_the_declaration(self, path):
        """A marker the detector cannot reach is worse than no marker.

        This is the PR #25 shape: the declaration is right there in the
        file, the detector's scan window does not reach it, and the
        answer silently degrades to the default.
        """
        source = path.read_text(encoding='utf-8')
        decls  = _declarations(source)
        if not decls:
            pytest.skip('covered by test_declares_a_classification')
        line_no, value = decls[0]
        expected = _expected_from(value)
        actual   = detect_classification(source)
        assert actual is expected, (
            f'{path.name} declares "{value}" on line {line_no}, which means '
            f'{expected.name}, but detect_classification() returns '
            f'{actual.name}. Either the declaration is outside the scan '
            f'window or an earlier comment line is being resolved instead.'
        )

    def test_declares_exactly_once(self, path):
        """Two declarations mean the file disagrees with itself.

        The detector takes the first it reaches, so a second one is at
        best noise and at worst a contradiction nobody will notice.
        """
        decls = _declarations(path.read_text(encoding='utf-8'))
        assert len(decls) <= 1, (
            f'{path.name} declares its classification {len(decls)} times: '
            + ', '.join(f'line {n} "{v}"' for n, v in decls)
        )


class TestDeclarationsAreReachable:
    """Properties of the set as a whole, not of any one file."""

    def test_every_itar_example_is_detected_as_itar(self):
        """The direction that matters: a controlled part read as
        controlled. An UNCONTROLLED file that fails detection still
        answers UNCONTROLLED and nobody notices; an ITAR one that fails
        gets exported."""
        wrong = []
        for path in EXAMPLE_FILES:
            source = path.read_text(encoding='utf-8')
            decls  = _declarations(source)
            if not decls:
                continue
            if _expected_from(decls[0][1]) is Classification.ITAR:
                if detect_classification(source) is not Classification.ITAR:
                    wrong.append(path.name)
        assert not wrong, (
            f'declared ITAR but detected otherwise: {wrong}. These would '
            f'export.'
        )

    def test_no_example_is_resolved_by_a_line_that_is_not_its_declaration(self):
        """The detector matches any comment containing "Classification".

        A banner that says "Classification propagation" above the real
        marker resolves first. Today the only example that does this,
        engine_mount.kenforma, is UNCONTROLLED either way — so this test
        passes and is a tripwire rather than a bug report. If it ever
        fails, the prose is deciding an export-control answer, and the
        detector needs to require the colon.
        """
        loose = re.compile(r'^\s*#.*Classification')
        shadowed = []
        for path in EXAMPLE_FILES:
            lines = path.read_text(encoding='utf-8').splitlines()
            first_mention = next(
                (n for n, line in enumerate(lines, start=1) if loose.match(line)),
                None,
            )
            decls = _declarations(path.read_text(encoding='utf-8'))
            if first_mention is None or not decls:
                continue
            if first_mention < decls[0][0]:
                # A non-declaration mention comes first. Harmless only
                # while both resolve to the same classification.
                if detect_classification(path.read_text(encoding='utf-8')) is not \
                        _expected_from(decls[0][1]):
                    shadowed.append(
                        f'{path.name}: line {first_mention} shadows the '
                        f'declaration on line {decls[0][0]}'
                    )
        assert not shadowed, shadowed
