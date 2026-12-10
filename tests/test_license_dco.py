"""
tests/test_license_dco.py
=========================
Wave 220 UI leftover (Decision 4′ 0.1 IN / Foundation Decisions 1–2):
license split + DCO.

Pins the files a contributor needs, not a file-by-file SPDX sweep
and not a sitting foundation TSC. DualBrep / CADFS stay parked.
This is not a redo of #1459.

What is in this slice
---------------------
* ``LICENSE`` maps AGPL-3.0 kernel / Apache-2.0 desktop.
* ``LICENSE.kernel`` is GNU AGPL v3.
* ``LICENSE.desktop`` is Apache 2.0.
* ``DCO.txt`` is DCO 1.1.
* ``CONTRIBUTING.md`` points at DCO + the license texts.

What is not
-----------
* DualBrep / CADFS (parked).
* A Technical Steering Committee.
* ``docs/STATUS.md`` (Planner).
* The Wave 219 first-hour path (#1459).
"""

from __future__ import annotations

from pathlib import Path


REPO = Path(__file__).resolve().parent.parent
README = REPO / 'README.md'
LICENSE = REPO / 'LICENSE'
LICENSE_KERNEL = REPO / 'LICENSE.kernel'
LICENSE_DESKTOP = REPO / 'LICENSE.desktop'
DCO = REPO / 'DCO.txt'
CONTRIBUTING = REPO / 'CONTRIBUTING.md'
FORMAT_SPEC = REPO / 'kenforma' / 'geometry' / 'format_spec.py'
FIRST_HOUR = REPO / 'kenforma' / 'ui' / 'first_hour.py'

REQUIRED = (
    LICENSE,
    LICENSE_KERNEL,
    LICENSE_DESKTOP,
    DCO,
    CONTRIBUTING,
)

#: Same parked pair as format-spec v0.1 and the first-hour leftover.
#: Read as text so this pin collects without pint / OCC / Qt.
PARKED_SYSTEMS = frozenset({'DualBrep', 'CADFS'})
FIRST_HOUR_DOC = 'docs/first-hour.md'
FIRST_HOUR_EXAMPLE = 'examples/first_hour.kenforma'


def _text(path: Path) -> str:
    return path.read_text(encoding='utf-8')


class TestTheLicenseAndDcoFilesExist:

    def test_every_named_file_is_on_disk(self):
        for path in REQUIRED:
            assert path.is_file(), path.name
            assert path.stat().st_size > 0, path.name


class TestTheSplitIsTheFoundationLock:

    def test_readme_points_at_the_split(self):
        text = _text(README)
        assert '## License' in text
        assert 'AGPL-3.0' in text
        assert 'Apache-2.0' in text
        assert 'LICENSE.kernel' in text
        assert 'LICENSE.desktop' in text
        assert 'DCO.txt' in text
        assert 'CONTRIBUTING.md' in text
        assert 'Proprietary — Andrew Duggleby' not in text
        assert 'Counsel review' not in text
        assert 'legal review' not in text.lower()
        assert 'pending review' not in text.lower()

    def test_license_map_names_both_grants(self):
        text = _text(LICENSE)
        assert 'AGPL-3.0' in text
        assert 'Apache-2.0' in text
        assert 'LICENSE.kernel' in text
        assert 'LICENSE.desktop' in text
        assert 'DCO.txt' in text
        assert 'Geometry kernel' in text
        assert 'desktop application' in text.lower() or 'Desktop application' in text
        assert 'Counsel review' not in text
        assert 'legal review' not in text.lower()
        assert 'pending review' not in text.lower()
        assert 'outstanding' not in text.lower()
        assert 'supersedes' in text.lower()

    def test_kernel_text_is_agpl_v3(self):
        text = _text(LICENSE_KERNEL)
        assert 'GNU AFFERO GENERAL PUBLIC LICENSE' in text
        assert 'Version 3, 19 November 2007' in text
        assert 'END OF TERMS AND CONDITIONS' in text

    def test_desktop_text_is_apache_2(self):
        text = _text(LICENSE_DESKTOP)
        assert 'Apache License' in text
        assert 'Version 2.0, January 2004' in text
        assert 'END OF TERMS AND CONDITIONS' in text


class TestTheDcoIsVersion11:

    def test_dco_is_the_linux_foundation_text(self):
        text = _text(DCO)
        assert 'Developer Certificate of Origin' in text
        assert 'Version 1.1' in text
        assert 'The Linux Foundation' in text
        assert '(a) The contribution was created in whole or in part by me' in text
        assert '(d) I understand and agree that this project' in text


class TestContributingPointsAtDcoAndLicense:

    def test_contributing_names_the_grant_and_the_signoff(self):
        text = _text(CONTRIBUTING)
        assert 'LICENSE' in text
        assert 'LICENSE.kernel' in text
        assert 'LICENSE.desktop' in text
        assert 'DCO.txt' in text
        assert 'Signed-off-by:' in text
        assert 'git commit -s' in text
        assert 'AGPL-3.0' in text
        assert 'Apache-2.0' in text
        assert 'CLA' in text
        assert 'Counsel review' not in text
        assert 'legal review' not in text.lower()
        assert 'pending review' not in text.lower()
        assert 'still outstanding' not in text.lower()

    def test_contributing_does_not_invent_a_sitting_tsc(self):
        text = _text(CONTRIBUTING)
        assert 'no sitting foundation' in text.lower()
        assert 'TSC' in text
        assert 'elect' not in text.lower()
        assert 'voting members' not in text.lower()


class TestParkedAndOutOfScopeStayOut:

    def test_dualbrep_and_cadfs_stay_parked(self):
        parked = "PARKED_SYSTEMS = frozenset({'DualBrep', 'CADFS'})"
        assert parked in _text(FORMAT_SPEC)
        assert parked in _text(FIRST_HOUR)
        for path in REQUIRED:
            source = _text(path)
            assert 'import DualBrep' not in source
            assert 'import CADFS' not in source
            assert 'class DualBrep' not in source
            assert 'class CADFS' not in source
            assert 'DualBrep(' not in source
            assert 'CADFS(' not in source

    def test_this_is_not_the_first_hour_path(self):
        for path in REQUIRED:
            source = _text(path)
            assert FIRST_HOUR_EXAMPLE not in source
            assert 'python3.12 -m venv' not in source
            if FIRST_HOUR_DOC in source or 'Help → First hour' in source:
                assert '#1459' in source
                assert 'not a redo' in source.lower() or 'is not' in source.lower()

    def test_status_md_is_not_this_slice(self):
        for path in REQUIRED:
            source = _text(path)
            assert 'docs/STATUS.md' not in source or 'left for Planner' in source
            assert 'edit STATUS.md' not in source.lower()
