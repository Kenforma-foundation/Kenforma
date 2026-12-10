"""
Where first contact with an unknown remote leaves its scratch objects.

``probe_dir`` had no tests. It is the function that decides where the
bytes of an as-yet-unclassified part sit for the duration of one pull —
the thing ``docs/collab-probe-residual.md`` measured — and until now
nothing asserted any of its three branches.

What is under test
------------------
Reading a file out of git means fetching it, and a fetch writes objects
into a mirror whose location has to be chosen *before* anyone knows what
the file is. Round nine's answer was a throwaway probe outside the
ordinary cache, installed into the root the classification chooses or
removed with the probe if the pull is refused.

``$KENFORMA_PROBE_DIR`` is the residual note's recommendation, built. It
does not remove the transit — it makes it **placeable**, so an operator
with an encrypted or memory-backed scratch directory can say where first
contact happens instead of inheriting whatever ``$TMPDIR`` points at.
Whether the default transit is acceptable at all is still Andrew's to
rule on, and every ruling he might make needs somewhere cleared to name.

The order the tests pin, and why it is that order:

1. **A configured controlled root wins.** It is the location already
   cleared to hold controlled data, and where the objects are going to
   be installed anyway. A hint must not move them somewhere less
   cleared.
2. ``$KENFORMA_PROBE_DIR``, when one is named.
3. A system temporary directory.

Set-but-unusable raises rather than falling back, which is the one
behaviour here worth arguing about and is argued in the docstring: a
setting that silently reverts to ``$TMPDIR`` is worse than no setting,
because the operator believes they placed the transit and did not.

Cloud tier: no network, no git, no Qt.

Run with:
    pytest tests/test_collab_probe.py -v
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from kenforma.collab import (
    CONTROLLED_CACHE_DIR_ENV,
    PROBE_DIR_ENV,
    CollabError,
)
from kenforma.collab import _cache


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    monkeypatch.delenv(CONTROLLED_CACHE_DIR_ENV, raising=False)
    monkeypatch.delenv(PROBE_DIR_ENV, raising=False)


class TestWhereTheProbeGoes:

    def test_a_controlled_root_wins(self, tmp_path, monkeypatch):
        # It is the location already cleared for controlled data, and
        # where the objects would be installed anyway.
        vault = tmp_path / 'vault'
        hint = tmp_path / 'hint'
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, str(vault))
        monkeypatch.setenv(PROBE_DIR_ENV, str(hint))

        probe = _cache.probe_dir()
        assert vault in probe.parents
        assert not hint.exists(), (
            'the hint must not move a probe out of the cleared location')

    def test_the_named_directory_is_used_when_there_is_no_vault(
        self, tmp_path, monkeypatch,
    ):
        hint = tmp_path / 'scratch'
        monkeypatch.setenv(PROBE_DIR_ENV, str(hint))

        probe = _cache.probe_dir()
        assert hint in probe.parents
        assert probe.is_dir()

    def test_it_is_created_if_it_does_not_exist(self, tmp_path, monkeypatch):
        # An operator naming a location on a fresh machine should not
        # have to mkdir it first.
        hint = tmp_path / 'deep' / 'scratch'
        monkeypatch.setenv(PROBE_DIR_ENV, str(hint))
        assert not hint.exists()

        probe = _cache.probe_dir()
        assert hint.is_dir()
        assert hint in probe.parents

    def test_a_user_path_is_expanded(self, tmp_path, monkeypatch):
        home = tmp_path / 'home'
        home.mkdir()
        # Windows Path.expanduser reads USERPROFILE, not HOME. Set both
        # and pin expanduser so a leftover ~\\scratch cannot escape
        # tmp_path (kenforma-probe-* folders in the real user home).
        monkeypatch.setenv('HOME', str(home))
        monkeypatch.setenv('USERPROFILE', str(home))
        monkeypatch.setattr(Path, 'home', lambda: home)

        def _expanduser(self):
            text = str(self)
            if text.startswith('~'):
                rest = text[1:]
                if rest.startswith(('/', '\\')):
                    rest = rest[1:]
                return home.joinpath(rest) if rest else home
            return Path(text)

        monkeypatch.setattr(Path, 'expanduser', _expanduser)
        monkeypatch.setenv(PROBE_DIR_ENV, '~/scratch')

        probe = _cache.probe_dir()
        assert (home / 'scratch') in probe.parents
        assert probe.is_relative_to(tmp_path)

    def test_the_system_temp_dir_is_the_fallback(self, tmp_path, monkeypatch):
        monkeypatch.setenv('TMPDIR', str(tmp_path))
        monkeypatch.setattr(tempfile, 'tempdir', str(tmp_path))

        probe = _cache.probe_dir()
        assert tmp_path in probe.parents

    def test_an_empty_setting_is_not_a_setting(self, tmp_path, monkeypatch):
        # An exported-but-blank variable is how a shell says "unset" by
        # accident; treating it as a location would fail confusingly.
        monkeypatch.setenv('TMPDIR', str(tmp_path))
        monkeypatch.setattr(tempfile, 'tempdir', str(tmp_path))
        monkeypatch.setenv(PROBE_DIR_ENV, '   ')

        probe = _cache.probe_dir()
        assert tmp_path in probe.parents

    def test_each_probe_is_its_own_directory(self, tmp_path, monkeypatch):
        monkeypatch.setenv(PROBE_DIR_ENV, str(tmp_path / 'scratch'))
        first, second = _cache.probe_dir(), _cache.probe_dir()
        assert first != second

    def test_the_name_says_what_it_is(self, tmp_path, monkeypatch):
        # Somebody looking at a directory listing on a machine that
        # holds controlled work should be able to tell what left it
        # there.
        monkeypatch.setenv(PROBE_DIR_ENV, str(tmp_path / 'scratch'))
        assert _cache.probe_dir().name.startswith('kenforma-probe-')


class TestAnUnusableSettingIsNotIgnored:
    """The one behaviour worth arguing about, and the argument.

    A setting that silently falls back to ``$TMPDIR`` is worse than no
    setting: the operator believes they placed the transit and did not.
    This seat shipped that exact defect once already — ``[ai]
    ollama_url`` resolved, was tested, and was passed to nobody — so it
    is asserted rather than assumed here.
    """

    def test_a_path_that_cannot_be_made_raises(self, tmp_path, monkeypatch):
        blocker = tmp_path / 'a_file'
        blocker.write_text('not a directory', encoding='utf-8')
        monkeypatch.setenv(PROBE_DIR_ENV, str(blocker / 'scratch'))

        with pytest.raises(CollabError) as excinfo:
            _cache.probe_dir()
        message = str(excinfo.value)
        assert PROBE_DIR_ENV in message
        assert 'not ignored' in message

    def test_it_does_not_quietly_use_the_temp_dir_instead(
        self, tmp_path, monkeypatch,
    ):
        blocker = tmp_path / 'a_file'
        blocker.write_text('not a directory', encoding='utf-8')
        temp = tmp_path / 'temp'
        temp.mkdir()
        monkeypatch.setenv('TMPDIR', str(temp))
        monkeypatch.setattr(tempfile, 'tempdir', str(temp))
        monkeypatch.setenv(PROBE_DIR_ENV, str(blocker / 'scratch'))

        with pytest.raises(CollabError):
            _cache.probe_dir()
        assert list(temp.iterdir()) == [], (
            'a refused setting must not leave a probe in the fallback')

    def test_a_vault_makes_the_bad_setting_irrelevant(
        self, tmp_path, monkeypatch,
    ):
        # The hint is never consulted when a controlled root exists, so
        # an unusable one cannot break a configured machine.
        blocker = tmp_path / 'a_file'
        blocker.write_text('not a directory', encoding='utf-8')
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, str(tmp_path / 'vault'))
        monkeypatch.setenv(PROBE_DIR_ENV, str(blocker / 'scratch'))

        assert _cache.probe_dir().is_dir()


class TestTheDefaultIsUnchanged:
    """Nothing here changes what is refused, or where anything lands.

    The knob moves one scratch directory on machines that name it. A
    machine that names nothing behaves exactly as it did, which is what
    makes this safe to ship before Andrew rules on the transit itself.
    """

    def test_nothing_configured_still_lands_in_the_system_temp_dir(
        self, tmp_path, monkeypatch,
    ):
        monkeypatch.setenv('TMPDIR', str(tmp_path))
        monkeypatch.setattr(tempfile, 'tempdir', str(tmp_path))
        probe = _cache.probe_dir()
        assert tmp_path in probe.parents
        assert probe.name.startswith('kenforma-probe-')

    def test_the_caller_still_owns_the_directory(self, tmp_path, monkeypatch):
        # probe_dir does not register a cleanup; pull_part removes the
        # probe in `except BaseException` / `else`. Asserted so a
        # future change that starts cleaning up here has to notice
        # the double.
        monkeypatch.setenv(PROBE_DIR_ENV, str(tmp_path / 'scratch'))
        probe = _cache.probe_dir()
        assert probe.exists()
