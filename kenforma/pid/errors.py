"""Exceptions for the P&ID toolchain."""

from __future__ import annotations


class PidError(Exception):
    """A P&ID source, check, or pass-cycle refusal."""


class ChangelogRewriteError(PidError):
    """An attempt to rewrite a past changelog row."""


class MissingExtraError(PidError):
    """An optional extra required for this command is not installed."""
