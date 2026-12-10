"""
tests/test_hardware_manifest.py
===============================
The manifest and the marker registry cannot drift apart.

``tests/hardware_manifest.py`` is read by two things: the hardware job,
which fails when a required package is absent, and this file. The point
of one list with two readers is that a tier added to ``pytest.ini``
without a manifest entry fails *here*, in the cloud, rather than going
unnoticed on the one machine that could have run it.

Owned by the QA seat. Pure Python; imports nothing the manifest names.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from .hardware_manifest import (
    CLOUD_GPU, LAPTOP, Requirement, check, main, report,
)


REPO_ROOT = Path(__file__).resolve().parent.parent

#: Hardware tiers, i.e. every marker in pytest.ini that gates a package.
#: A tier with no manifest entry is a tier nobody notices going quiet.
HARDWARE_MARKERS = ('occ', 'gpu', 'display', 'latex')


class TestTheEntriesAreWellFormed:

    @pytest.mark.parametrize('req', LAPTOP, ids=[r.label for r in LAPTOP])
    def test_it_names_a_module_or_a_binary_or_an_env_but_only_one(self, req):
        kinds = (req.module, req.binary, req.env)
        assert sum(item is not None for item in kinds) == 1, req.label

    @pytest.mark.parametrize('req', LAPTOP, ids=[r.label for r in LAPTOP])
    def test_it_says_how_to_install_it(self, req):
        # The failure message is the whole value of the check: "PyOpenGL
        # is missing" without the command is a second search.
        assert req.install.strip(), req.label

    @pytest.mark.parametrize('req', LAPTOP, ids=[r.label for r in LAPTOP])
    def test_an_unenforced_entry_carries_a_reason(self, req):
        if not req.enforced:
            assert req.note.strip(), (
                f'{req.label} is not enforced and says nothing about why. '
                f'An unenforced entry with no reason is a hole nobody '
                f'closes.'
            )

    def test_the_labels_are_unique(self):
        labels = [r.label for r in LAPTOP]
        assert len(labels) == len(set(labels))

    def test_laptop_lists_gmsh_and_kenforma_moose_exe(self):
        by_label = {req.label: req for req in LAPTOP}
        assert by_label['gmsh'].module == 'gmsh'
        assert by_label['gmsh'].enforced
        moose = by_label['KENFORMA_MOOSE_EXE']
        assert moose.env == 'KENFORMA_MOOSE_EXE'
        assert moose.enforced

    def test_cloud_gpu_drops_latexmk_and_moose_keeps_jax(self):
        laptop = {req.label: req for req in LAPTOP}
        cloud = {req.label: req for req in CLOUD_GPU}
        assert 'latexmk' in laptop and 'latexmk' not in cloud
        assert 'KENFORMA_MOOSE_EXE' in laptop and 'KENFORMA_MOOSE_EXE' not in cloud
        assert cloud['jax'].enforced
        assert cloud['gmsh'].enforced
        assert set(laptop) - set(cloud) == {'latexmk', 'KENFORMA_MOOSE_EXE'}


class TestItDoesNotDriftFromTheMarkerRegistry:

    @pytest.mark.parametrize('req', LAPTOP, ids=[r.label for r in LAPTOP])
    def test_every_marker_it_names_is_registered(self, req, pytestconfig):
        if not req.marker:
            return
        registered = {line.split(':', 1)[0].strip()
                      for line in pytestconfig.getini('markers')}
        assert req.marker in registered, (
            f'{req.label} gates -m {req.marker}, which pytest.ini does not '
            f'register.'
        )

    @pytest.mark.parametrize('marker', HARDWARE_MARKERS)
    def test_every_hardware_tier_has_at_least_one_requirement(self, marker):
        covered = {r.marker for r in LAPTOP}
        assert marker in covered, (
            f'No manifest entry gates -m {marker}. Add one to '
            f'tests/hardware_manifest.py::LAPTOP, or the tier can go quiet '
            f'on the laptop with the job still green.'
        )

    def test_every_hardware_marker_here_is_registered(self, pytestconfig):
        registered = {line.split(':', 1)[0].strip()
                      for line in pytestconfig.getini('markers')}
        assert set(HARDWARE_MARKERS) <= registered


class TestTheCheckItself:

    def test_a_present_module_passes(self):
        assert check(Requirement('numpy', 'numpy', None, '', 'x')) is None

    def test_a_missing_module_gives_a_reason(self):
        reason = check(Requirement('nope', 'kenforma_no_such_module',
                                   None, '', 'x'))
        assert reason and 'ModuleNotFoundError' in reason

    def test_a_present_binary_passes(self):
        assert check(Requirement('python', None, 'python3', '', 'x')) is None

    def test_a_missing_binary_gives_a_reason(self):
        reason = check(Requirement('nope', None, 'kenforma-no-such-binary',
                                   '', 'x'))
        assert reason and 'not on PATH' in reason

    def test_a_missing_env_gives_a_reason(self, monkeypatch):
        monkeypatch.delenv('KENFORMA_NO_SUCH_EXE', raising=False)
        reason = check(Requirement(
            'nope', None, None, '', 'x', env='KENFORMA_NO_SUCH_EXE',
        ))
        assert reason == 'KENFORMA_NO_SUCH_EXE is missing or unset'

    def test_a_present_env_path_passes(self, monkeypatch, tmp_path):
        exe = tmp_path / 'moose-opt'
        exe.write_text('#!/bin/sh\n', encoding='utf-8')
        exe.chmod(0o755)
        monkeypatch.setenv('KENFORMA_NO_SUCH_EXE', str(exe))
        assert check(Requirement(
            'ok', None, None, '', 'x', env='KENFORMA_NO_SUCH_EXE',
        )) is None

    def test_an_import_that_raises_something_else_is_still_a_reason(self):
        """A package that installs but cannot load — a broken C
        extension, a missing system library — is exactly the case a
        bare ``ModuleNotFoundError`` catch would miss, and it is the one
        that produced tests/_qt.py."""
        reason = check(Requirement('broken', 'tests._broken_probe',
                                   None, '', 'x'))
        assert reason is not None


class TestTheExitCode:
    """The job only fails when it should."""

    def _run(self, requirements, capsys):
        import tests.hardware_manifest as manifest
        original = manifest.LAPTOP
        manifest.LAPTOP = requirements
        try:
            return main([])
        finally:
            manifest.LAPTOP = original

    def test_all_present_exits_zero(self, capsys):
        ok = (Requirement('numpy', 'numpy', None, '', 'x'),)
        assert self._run(ok, capsys) == 0

    def test_a_missing_enforced_package_exits_one(self, capsys):
        bad = (Requirement('nope', 'kenforma_no_such_module', None, '', 'x'),)
        assert self._run(bad, capsys) == 1

    def test_a_missing_unenforced_package_exits_zero(self, capsys):
        """CuPy today: reported, not fatal."""
        soft = (Requirement('nope', 'kenforma_no_such_module', None, '',
                            'x', enforced=False, note='why'),)
        assert self._run(soft, capsys) == 0

    def test_the_failure_names_the_install_command(self, capsys):
        bad = (Requirement('nope', 'kenforma_no_such_module', None, '',
                           'pip install nope'),)
        self._run(bad, capsys)
        assert 'pip install nope' in capsys.readouterr().out

    def test_report_lists_every_requirement(self, capsys):
        _missing, lines = report(LAPTOP)
        capsys.readouterr()
        assert len(lines) == len(LAPTOP)


def test_the_manifest_file_is_where_the_workflow_looks():
    """The drafted hardware.yml runs `python -m tests.hardware_manifest`.
    If this module moves, that step breaks on the one machine nobody can
    reproduce locally."""
    assert (REPO_ROOT / 'tests' / 'hardware_manifest.py').is_file()
    draft = (REPO_ROOT / 'docs' / 'draft-workflows' / 'hardware.yml').read_text(encoding='utf-8')
    assert 'python -m tests.hardware_manifest' in draft
