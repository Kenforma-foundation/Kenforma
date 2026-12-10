"""
kenforma.ui.product_commands
============================
Trusted home for feature-local Ctrl+K providers.

This package starts empty. A feature brief adds only
``cmd_<digits>_<feature>.py`` — never this ``__init__``, never
:mod:`kenforma.ui.product_command_loader`, never
:mod:`kenforma.ui.command_palette`. There is no registration call,
no decorator, and no edit of a central list.

Contract
--------
Short name ``cmd_<digits>_<feature>`` (``cmd_01_rib``, not
``cmd_rib`` and not a user-directory plugin). The module defines
``PRODUCT_COMMANDS``, an immutable sequence of
:class:`~kenforma.ui.product_command_loader.ProductCommand`:

* ``rank`` — integer intra-module order (``bool`` is refused).
* ``spec`` — a :class:`~kenforma.ui.primary_chrome.CommandSpec`
  (id, title, keywords, contexts, optional ``enabled`` /
  ``hide_when_disabled``). No new shortcut in an enabler that has
  not asked for one.
* ``bind(window)`` — returns the zero-arg trigger. Import the
  feature dialog *inside* that trigger, not at module import, not
  in ``bind``, not at application startup.
* ``disabled_reason(window)`` — optional grey-row sentence.

The loader sorts fully qualified module names, then each module's
descriptors by ``rank`` then ``spec.key``. Duplicate ids or
normalized titles — including collisions with shipped catalog,
Wrap, Extrude/Cut, or harvested rows — raise
:class:`~kenforma.ui.product_command_loader.ProductCommandError`
instead of replacing a shipped command. A provider whose import or
``bind()`` raises is logged once and skipped; other providers still
load and the palette still opens.

Providers may import lightweight UI metadata. They must not
construct Qt objects, touch settings or documents, import
OpenCASCADE, or execute model code during discovery.

Example (not shipped)::

    from kenforma.ui.primary_chrome import CommandSpec
    from kenforma.ui.product_command_loader import ProductCommand

    def bind_feature(window):
        def _run():
            from kenforma.ui.feature_dialog import open_dialog
            open_dialog(window)
        return _run

    PRODUCT_COMMANDS = (
        ProductCommand(
            rank=10,
            spec=CommandSpec(
                'feature', 'Feature…',
                ('feature',),
                '', 'Features',
                contexts=frozenset(('part', 'assembly')),
            ),
            bind=bind_feature,
        ),
    )
"""

__all__: tuple[str, ...] = ()
