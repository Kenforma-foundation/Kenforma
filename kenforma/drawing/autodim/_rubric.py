"""
kenforma.drawing.autodim._rubric
================================
Loading the per-customer auto-dim rubric.

The rubric is a Markdown file of house dimensioning conventions —
"for rocket-engine components the primary datum is the bore axis unless
explicitly overridden", "hole patterns get position tolerance MMC from
the bore datum". The optional LLM polish that used to inject this
file into a model prompt was removed on 2026-09-26. The rubric is
currently a house-conventions scaffold written by ``--init-rubric``
that no code path consumes.

Andrew's decision, 2026-05-14 (``docs/decisions.md``, and resolved
decision 4 in ``docs/drawings-architecture.md``): the rubric is a
per-customer file, **not** a kenforma-distributed one. Kenforma ships a
scaffold of the 11 conventions and nothing else; the values are the
customer's, and a convention left blank falls back to Y14.5 standard
practice.

There is no ``--rubric PATH`` flag. The optional LLM polish that
used to read a rubric was removed on 2026-09-26. The rubric is
currently a house-conventions scaffold written by ``--init-rubric``
that no code path consumes. ``~/.kenforma/autodim_rubric.md`` is
only the path that flag writes.

``kenforma autodim --init-rubric`` writes the scaffold to that default
path, and refuses to overwrite an existing file — a rubric represents
work nobody wants a CLI flag to eat.
"""

from __future__ import annotations

from importlib import resources
from pathlib import Path
from typing import Optional

#: Name of the packaged scaffold, in this package's directory.
TEMPLATE_NAME: str = 'rubric_template.md'

#: Where ``--init-rubric`` writes, and where the loader looks when
#: ``--rubric`` is not given, relative to the user's home directory.
DEFAULT_RUBRIC_RELPATH: tuple = ('.kenforma', 'autodim_rubric.md')


def default_rubric_path() -> Path:
    """``~/.kenforma/autodim_rubric.md``.

    Resolved on every call rather than at import, so a test (or a user
    switching HOME) gets the home directory in effect now.
    """
    return Path.home().joinpath(*DEFAULT_RUBRIC_RELPATH)


def rubric_template() -> str:
    """The packaged scaffold's text.

    Read through ``importlib.resources`` so it works from an editable
    checkout, an installed wheel, or a zipimport alike.
    """
    return (
        resources.files('kenforma.drawing.autodim')
        .joinpath(TEMPLATE_NAME)
        .read_text(encoding='utf-8')
    )


def load_rubric(path: 'str | Path | None' = None) -> Optional[str]:
    """Return the rubric text, or None when there is no rubric to use.

    Parameters
    ----------
    path
        An explicit rubric path (``--rubric``). When None, the default
        path is tried instead.

    Returns
    -------
    str or None
        The file's text, or None when no rubric was found at the
        default path. An explicit path always returns text or raises.

    Raises
    ------
    FileNotFoundError
        ``path`` was given and does not exist, or exists but is not a
        file. Silence would mean polishing without the conventions the
        user explicitly asked for.
    OSError
        The file exists but cannot be read.
    """
    if path is not None:
        rubric_path = Path(path).expanduser()
        if not rubric_path.is_file():
            raise FileNotFoundError(
                f'Rubric not found: {rubric_path}. Pass an existing '
                f'file to --rubric, or run `kenforma autodim '
                f'--init-rubric` to write the scaffold to '
                f'{default_rubric_path()}.'
            )
        return rubric_path.read_text(encoding='utf-8')

    default_path = default_rubric_path()
    if not default_path.is_file():
        # No rubric configured. Normal, and not worth a warning: the
        # generic Y14.5 prompt is the documented default behaviour.
        return None
    return default_path.read_text(encoding='utf-8')


def write_rubric_template(
    path: 'str | Path | None' = None,
    *,
    overwrite: bool = False,
) -> Path:
    """Write the scaffold to ``path`` (default: the default rubric path).

    Creates the parent directory if needed. Returns the path written.

    Raises
    ------
    FileExistsError
        The target exists and ``overwrite`` is False. The existing
        rubric is left untouched.
    """
    target = Path(path).expanduser() if path is not None \
        else default_rubric_path()
    if target.exists() and not overwrite:
        raise FileExistsError(
            f'{target} already exists — not overwriting. Edit it in '
            f'place, or delete it first if you want a fresh scaffold.'
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(rubric_template(), encoding='utf-8')
    return target
