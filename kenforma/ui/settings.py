"""
kenforma.ui.settings
====================
One place that says what QSettings this application uses.

``app_settings()`` returns the QSettings every part of the UI should
use. ``factory(organisation, application)`` builds that store so tests
can open one without touching the settings of whoever runs the suite.
Calling the real factory opens that machine's store, which is not
something a test may do.

Called from ``KenformaApplication`` at startup and lazily by every
caller, so no entry point can miss it.

Every open removes leftover plaintext credential keys: ``claudeApiKey``,
``aiModel``, ``autodimRubric``, and every ``gitToken/`` key. Git
collaboration does not read those keys. It uses the user's git
credentials, SSH agent and ``~/.gitconfig``
(``kenforma.collab._git``). A second open finds nothing to remove. A
store that cannot list its keys is left as it is and does not raise.
``projectsDir`` is not one of those keys.
"""

from __future__ import annotations

try:
    from PyQt6.QtCore import QSettings
    _QT = True
except ImportError:                                   # pragma: no cover
    _QT = False

#: The organisation and application this app's settings live under.
ORGANISATION = 'Kenforma'
APPLICATION = 'Kenforma'

#: Preferences the removed panel wrote and nothing reads now.
RETIRED_SETTING_KEYS = (
    'claudeApiKey',
    'aiModel',
    'autodimRubric',
)

#: ``gitToken/<url>`` held a plaintext token. Collaboration does not
#: read it: ``kenforma.collab._git`` uses the user's git credentials,
#: SSH agent and ``~/.gitconfig``.
RETIRED_SETTING_PREFIX = 'gitToken/'


def _purge_retired_settings(store) -> None:
    """Remove leftover plaintext credential keys from ``store``.

    Runs on every open. Once the keys are gone, a second open removes
    nothing. Listing is the only step that may fail closed: a store
    with no ``allKeys``, or one whose listing raises, is left unchanged
    so startup does not raise.
    """
    try:
        keys = list(store.allKeys())
    except Exception:
        return
    for key in keys:
        if key in RETIRED_SETTING_KEYS or (
            isinstance(key, str) and key.startswith(RETIRED_SETTING_PREFIX)
        ):
            store.remove(key)


#: ``(organisation, application, fileName)`` already purged this
#: process. Never a QSettings wrapper: tests replace the store and
#: QApplication teardown deletes the C++ object. Ten windows still
#: skip ``allKeys`` after the first open of the same ini.
_PURGED_PATHS: set[tuple[str, str, str]] = set()


def settings_identity(store) -> tuple[str, str, str] | None:
    """Organisation, application, and ini path, or None.

    A store that cannot name its file (test stand-ins, a deleted
    wrapper) is None so it does not share the process cache with
    the real ini. Used to skip a second ``allKeys`` purge and to
    key the interaction-scale value cache.
    """
    if store is None:
        return None
    path_fn = getattr(store, 'fileName', None)
    if not callable(path_fn):
        return None
    try:
        path = str(path_fn() or '')
    except Exception:
        return None
    if not path:
        return None

    def _name(attr, fallback):
        getter = getattr(store, attr, None)
        try:
            value = getter() if callable(getter) else getter
        except Exception:
            return fallback
        if value is None:
            return fallback
        return str(value)

    return (
        _name('organizationName', ORGANISATION),
        _name('applicationName', APPLICATION),
        path,
    )


def app_settings(factory=None):
    """The application's QSettings.

    ``factory(organisation, application)`` builds the store. The default
    factory is ``QSettings``. Tests pass their own so they never open
    the settings of whoever runs the suite.

    Each call returns a fresh wrapper. The retired-key purge runs
    once per ``settings_identity`` and is skipped on later opens of
    the same organisation / application / path. See
    :data:`RETIRED_SETTING_KEYS`.
    """
    if factory is None:
        if not _QT:                                   # pragma: no cover
            raise ImportError('PyQt6 is required for kenforma.ui.settings')
        store = QSettings(ORGANISATION, APPLICATION)
    else:
        store = factory(ORGANISATION, APPLICATION)
    ident = settings_identity(store)
    if ident is None or ident not in _PURGED_PATHS:
        _purge_retired_settings(store)
        if ident is not None:
            _PURGED_PATHS.add(ident)
    return store
