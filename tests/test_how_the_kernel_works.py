"""
tests/test_how_the_kernel_works.py
==================================
Wave 220 Kernel leftover (Decision 4′ 0.1 IN): architecture
stub of the shipped sketch → solve/AIDL → part → boolean →
STEP path.

Pins the written map, not a second kernel, not #1456 AtFront,
and not a STATUS.md fold. DualBrep / CADFS stay parked.
Decision 9 is superseded — U/D/I are real solids.
"""

from __future__ import annotations

from pathlib import Path


REPO = Path(__file__).resolve().parent.parent
STUB = REPO / 'docs' / 'how-the-kernel-works.md'


class TestTheKernelArchitectureStubExists:

    def test_the_stub_is_on_disk(self):
        assert STUB.is_file()

    def test_the_stub_names_the_shipped_path(self):
        text = STUB.read_text(encoding='utf-8')
        lower = text.lower()
        assert 'sketch' in lower
        assert 'part' in lower
        assert 'boolean' in lower
        assert 'union' in lower
        assert 'difference' in lower
        assert 'intersection' in lower

    def test_the_stub_names_solve_aidl_and_step(self):
        text = STUB.read_text(encoding='utf-8')
        lower = text.lower()
        assert 'aidl' in lower
        assert 'constraintsolver' in lower
        assert 'step' in lower
        assert 'featureevaluator' in lower


class TestTheStubStaysHonest:

    def test_decision_9_is_superseded_and_udi_are_real(self):
        text = STUB.read_text(encoding='utf-8')
        assert 'Decision 9' in text
        assert 'superseded' in text.lower()
        assert 'smooth_union' in text
        assert '#1373' in text or '#1375' in text

    def test_dualbrep_and_cadfs_stay_parked(self):
        text = STUB.read_text(encoding='utf-8')
        assert 'DualBrep' in text
        assert 'CADFS' in text
        assert 'parked' in text.lower()
        assert 'import DualBrep' not in text
        assert 'import CADFS' not in text
        assert 'class DualBrep' not in text
        assert 'class CADFS' not in text
        assert 'DualBrep(' not in text
        assert 'CADFS(' not in text

    def test_it_is_not_atfront_and_does_not_fold_status(self):
        text = STUB.read_text(encoding='utf-8')
        assert '#1456' in text
        assert 'AtFront' in text
        assert 'not a redo' in text.lower() or 'does not restate' in text.lower()
        assert 'docs/STATUS.md' not in text
        assert 'left for Planner' in text

    def test_it_links_first_hour_and_format_spec(self):
        text = STUB.read_text(encoding='utf-8')
        assert 'first-hour.md' in text
        assert 'format-spec-v0.1.md' in text
