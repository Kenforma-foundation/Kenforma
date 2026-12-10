"""
tests/test_examples_sweep.py
============================
Every shipped .kenforma example must build with no errors.

This is the sweep that used to be run by hand and reported in handoff
docs as "25 of 26" — rocker_arm.kenforma called an Assembly.mate_distance
that never existed. It is a test now so the next regression is caught on
the PR instead of four months later.

Run with:
    pytest tests/test_examples_sweep.py -v
"""

from pathlib import Path

import pytest

from kenforma.runner import KenformaRunner


EXAMPLES_DIR = Path(__file__).parent.parent / 'examples'

# Collected at import time so a missing/renamed examples directory shows
# up as a collection-time failure rather than a silently empty sweep.
# rglob so a multi-part folder such as examples/micro_turbojet/ is
# in the sweep, not only the top-level files.
EXAMPLE_FILES = sorted(EXAMPLES_DIR.rglob('*.kenforma'))

# The count at the time of writing. The sweep asserts "no fewer than
# this", so adding an example is fine and deleting one is deliberate.
SHIPPED_EXAMPLE_COUNT = 69


def test_examples_directory_is_populated():
    """Guard against a sweep that passes because it found nothing."""
    assert EXAMPLES_DIR.is_dir(), f"examples dir missing: {EXAMPLES_DIR}"
    assert len(EXAMPLE_FILES) >= SHIPPED_EXAMPLE_COUNT, (
        f"expected at least {SHIPPED_EXAMPLE_COUNT} examples, "
        f"found {len(EXAMPLE_FILES)}"
    )


@pytest.mark.parametrize(
    'path', EXAMPLE_FILES, ids=lambda p: str(p.relative_to(EXAMPLES_DIR)),
)
def test_example_builds_without_errors(path):
    result = KenformaRunner().run(str(path))
    assert result.errors == [], (
        f"{path.name} failed to build:\n  "
        + "\n  ".join(result.errors)
    )
    assert result.part is not None or result.assembly is not None, (
        f"{path.name} produced neither a Part nor an Assembly"
    )
