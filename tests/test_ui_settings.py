"""
tests/test_ui_settings.py
=========================
The QSettings organisation and application this UI opens.

Decision 5: both names are the literal ``Kenforma``. ``app_settings``
opens that one store and no other. The factory argument is how a test
sees the call without opening the machine's real configuration.

Retired plaintext keys are seeded below as ``==`` string literals.
They are not read from ``RETIRED_SETTING_KEYS``, so dropping any one
name from that constant leaves the seed in place and fails the test.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.ui.settings import APPLICATION, ORGANISATION, app_settings


class TestTheApplicationsStore:

    def test_the_names_are_the_new_ones(self):
        assert ORGANISATION == 'Kenforma'
        assert APPLICATION == 'Kenforma'

    def test_app_settings_file_is_under_the_session_tmp_dir(
            self, _isolate_qsettings):
        """GPU C3 / QA2 A3: the default store must not be the runner ini."""
        pytest.importorskip('PyQt6.QtCore')
        path = Path(app_settings().fileName())
        root = Path(_isolate_qsettings)
        assert path.is_relative_to(root)

    def test_app_settings_opens_exactly_the_kenforma_store(self):
        """The store list is the output that changed: one pair, no other."""
        asked = []

        def factory(organisation, application):
            asked.append((organisation, application))
            return object()

        app_settings(factory)
        assert asked == [('Kenforma', 'Kenforma')]

    def test_purge_is_once_per_settings_path(self, monkeypatch):
        """Ten windows must not list allKeys on every _settings()."""
        import kenforma.ui.settings as settings_mod

        created = []
        listed = []

        class Fake:
            def __init__(self, organisation, application):
                created.append((organisation, application))
                self._org = organisation
                self._app = application

            def organizationName(self):
                return self._org

            def applicationName(self):
                return self._app

            def fileName(self):
                return '/tmp/kenforma-settings-cache.ini'

            def allKeys(self):
                listed.append(1)
                return []

        monkeypatch.setattr(settings_mod, '_PURGED_PATHS', set())
        monkeypatch.setattr(settings_mod, 'QSettings', Fake)
        monkeypatch.setattr(settings_mod, '_QT', True)
        first = settings_mod.app_settings()
        second = settings_mod.app_settings()
        assert first is not second
        assert created == [('Kenforma', 'Kenforma'), ('Kenforma', 'Kenforma')]
        assert listed == [1]

    def test_deleted_qsettings_is_not_returned(self, monkeypatch):
        """A torn-down wrapper must not be handed back on the next open."""
        import kenforma.ui.settings as settings_mod

        class Fake:
            def __init__(self, organisation, application):
                self._alive = True
                self._org = organisation
                self._app = application

            def organizationName(self):
                self._require_alive()
                return self._org

            def applicationName(self):
                self._require_alive()
                return self._app

            def fileName(self):
                self._require_alive()
                return '/tmp/kenforma-settings-cache.ini'

            def allKeys(self):
                self._require_alive()
                return []

            def _require_alive(self):
                if not self._alive:
                    raise RuntimeError(
                        'wrapped C/C++ object of type QSettings '
                        'has been deleted')

            def delete(self):
                self._alive = False

        monkeypatch.setattr(settings_mod, '_PURGED_PATHS', set())
        monkeypatch.setattr(settings_mod, 'QSettings', Fake)
        monkeypatch.setattr(settings_mod, '_QT', True)
        first = settings_mod.app_settings()
        first.delete()
        second = settings_mod.app_settings()
        assert second is not first
        assert second.allKeys() == []

    def test_a_new_settings_path_is_purged_again(self, monkeypatch):
        import kenforma.ui.settings as settings_mod

        listed = []
        paths = iter((
            '/tmp/kenforma-a.ini',
            '/tmp/kenforma-b.ini',
        ))

        class Fake:
            def __init__(self, organisation, application):
                self._path = next(paths)

            def organizationName(self):
                return 'Kenforma'

            def applicationName(self):
                return 'Kenforma'

            def fileName(self):
                return self._path

            def allKeys(self):
                listed.append(self._path)
                return []

        monkeypatch.setattr(settings_mod, '_PURGED_PATHS', set())
        monkeypatch.setattr(settings_mod, 'QSettings', Fake)
        monkeypatch.setattr(settings_mod, '_QT', True)
        settings_mod.app_settings()
        settings_mod.app_settings()
        assert listed == ['/tmp/kenforma-a.ini', '/tmp/kenforma-b.ini']

    def test_non_dialog_writer_invalidates_the_interaction_scale_cache(self):
        """GPU C2: a writer other than PreferencesDialog.save() must drop the cache."""
        from kenforma.ui.gl import adaptive_scale as scale_mod
        from kenforma.ui.gl.adaptive_scale import (
            INTERACTION_SCALE_ENABLED_KEY,
            cached_interaction_scale_settings,
            invalidate_interaction_scale_settings_cache,
        )

        class Store:
            def __init__(self, values=None):
                self.values = dict(values or {})

            def value(self, key, default=None):
                return self.values.get(key, default)

            def setValue(self, key, value):
                self.values[key] = value

            def fileName(self):
                return '/tmp/kenforma-settings-cache.ini'

            def organizationName(self):
                return 'Kenforma'

            def applicationName(self):
                return 'Kenforma'

        scale_mod.invalidate_interaction_scale_settings_cache()
        store = Store({INTERACTION_SCALE_ENABLED_KEY: True})
        assert cached_interaction_scale_settings(store)[2] is True
        store.setValue(INTERACTION_SCALE_ENABLED_KEY, False)
        assert cached_interaction_scale_settings(store)[2] is True
        invalidate_interaction_scale_settings_cache()
        assert cached_interaction_scale_settings(store)[2] is False
        scale_mod.invalidate_interaction_scale_settings_cache()


class _SeamStore:
    """A factory-seam store with the QSettings methods the purge calls."""

    def __init__(self):
        self._values = {}
        self.removed = []

    def setValue(self, key, value):
        self._values[key] = value

    def value(self, key, default=None):
        return self._values.get(key, default)

    def allKeys(self):
        return list(self._values)

    def remove(self, key):
        self.removed.append(key)
        self._values.pop(key, None)


def _seed_literal(store, name, literal, value):
    """Insert ``name`` only when it equals the string literal ``literal``."""
    if name == literal:
        store.setValue(name, value)


class TestRetiredPlaintextKeys:

    def test_open_purges_retired_keys_and_keeps_projects_dir(self):
        """A second open removes nothing. ``projectsDir`` survives."""
        store = _SeamStore()
        # Exact names, each seeded by an == string literal. Not imported
        # from RETIRED_SETTING_KEYS.
        _seed_literal(store, 'claudeApiKey', 'claudeApiKey', 'sk-test')
        _seed_literal(store, 'aiModel', 'aiModel', 'retired-model')
        _seed_literal(store, 'autodimRubric', 'autodimRubric', 'retired-rubric')
        _seed_literal(
            store,
            'gitToken/https://example.test/a.git',
            'gitToken/https://example.test/a.git',
            'plaintext-a',
        )
        _seed_literal(
            store,
            'gitToken/https://example.test/b.git',
            'gitToken/https://example.test/b.git',
            'plaintext-b',
        )
        _seed_literal(store, 'projectsDir', 'projectsDir', '/kept/projects')

        def factory(organisation, application):
            assert organisation == 'Kenforma'
            assert application == 'Kenforma'
            return store

        assert app_settings(factory) is store
        assert 'claudeApiKey' not in store.allKeys()
        assert 'aiModel' not in store.allKeys()
        assert 'autodimRubric' not in store.allKeys()
        assert 'gitToken/https://example.test/a.git' not in store.allKeys()
        assert 'gitToken/https://example.test/b.git' not in store.allKeys()
        assert store.allKeys() == ['projectsDir']
        assert store.value('projectsDir') == '/kept/projects'
        assert set(store.removed) == {
            'claudeApiKey',
            'aiModel',
            'autodimRubric',
            'gitToken/https://example.test/a.git',
            'gitToken/https://example.test/b.git',
        }

        removed = list(store.removed)
        app_settings(factory)
        assert store.removed == removed
        assert store.allKeys() == ['projectsDir']
        assert store.value('projectsDir') == '/kept/projects'

    def test_a_store_that_cannot_list_keys_does_not_raise(self):
        class Blind:
            def allKeys(self):
                raise RuntimeError('cannot list keys')

        store = Blind()

        def factory(organisation, application):
            assert organisation == 'Kenforma'
            assert application == 'Kenforma'
            return store

        assert app_settings(factory) is store
        assert app_settings(factory) is store
