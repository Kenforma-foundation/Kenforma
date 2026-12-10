"""N2 pin: ``vent_<N>`` aliases are reserved, recorded in the release notes.

Kept off ``tests/test_vent.py`` so TARGETED_SUBSET does not collect the
OCC vent solids in the no-OCC ci.yml targeted job.
"""

from __future__ import annotations

from pathlib import Path


def test_release_notes_mention_reserved_vent_aliases():
    text = (Path(__file__).resolve().parents[1] / 'docs' / 'release-notes.md').read_text(
        encoding='utf-8')
    assert 'vent_1' in text, text
    assert 'vent_<N>' in text, text
