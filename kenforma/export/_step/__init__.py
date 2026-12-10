"""Internal modules for kenforma.export.step. Import from step."""


def step_attr(name, fallback):
    """Public ``kenforma.export.step`` binding so tests can patch it.

    Returns ``getattr(kenforma.export.step, name, fallback)``. A
    circular import while the facade is still loading falls back.
    """
    try:
        from kenforma.export import step as step_mod
        return getattr(step_mod, name, fallback)
    except (ImportError, AttributeError):
        return fallback
