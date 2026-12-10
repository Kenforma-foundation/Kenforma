"""
kenforma.drawing._abc
=====================
Abstract base classes for ``View`` and ``Annotation``, broken out
into a leaf module to avoid circular imports.

Why a separate module
---------------------
- ``Drawing`` (in ``document.py``) holds lists of ``View`` and
  ``Annotation`` and needs the ABCs for type checking.
- Concrete ``OrthographicView`` (in ``view/orthographic.py``)
  inherits from ``View``.
- Concrete ``LinearDimension`` (in ``annotation/dimension.py``)
  inherits from ``Annotation``.

If the ABCs lived in ``document.py``, importing anything from
``annotation`` or ``view`` would trigger a cycle: those submodules
import their ABCs from ``document``, but ``document`` (via
``annotation.tolerance``) imports through ``annotation/__init__.py``
which (since Commit 5) re-exports ``LinearDimension`` which imports
``Annotation`` from ``document`` — bang, circular import on the
first user-facing ``from kenforma.drawing import Drawing``.

Putting the ABCs in their own leaf module breaks the cycle:
``document.py`` and concrete annotation/view modules all import
from ``_abc.py``, which depends on nothing else in the drawing
package.

Public API: ``View``, ``Annotation``. These are also re-exported
by ``kenforma.drawing`` for backwards compatibility with
``from kenforma.drawing import View, Annotation``.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from kenforma.part import Part


# ── View ABC ──────────────────────────────────────────────────────────────────

class View(ABC):
    """Abstract base for everything that projects part geometry onto the sheet.

    Concrete subclasses arrive in Commit 3 (``OrthographicView``) and D3
    (``SectionView``, ``DetailView``, ``AuxiliaryView``).

    Common interface:

    ``part``
        The ``Part`` being projected.
    ``pos``
        Position of the view on the sheet, in millimeters, lower-left
        origin (Y up — engineering convention; the SVG backend flips
        at render time).
    ``scale``
        Optional per-view scale override. If ``None``, the view inherits
        the drawing's sheet scale. Accepts either form ``Sheet`` does —
        a ratio string ``'1:2'`` or a multiplier ``0.5`` — and is
        normalised to the multiplier at construction; see
        :meth:`_normalise_scale`.
    """

    part: 'Part'
    pos:  tuple
    scale: Optional[float]

    #: The sheet scale of the drawing this view was registered on, or
    #: ``None`` for a view nobody has handed to a ``Drawing`` yet.
    #: Stamped by ``Drawing.view()`` — a view is told its sheet at the
    #: moment it joins one, rather than carrying a back-reference to the
    #: whole drawing for the sake of one float.
    _sheet_scale: Optional[float] = None

    @property
    def effective_scale(self) -> float:
        """The scale this view is actually drawn at.

        On the ABC because every backend asks it of *a view*, not of an
        ``OrthographicView``. One accessor rather than the eleven copies
        of ``view.scale if view.scale is not None else 1.0`` the four
        backends, ``to_sheet``, the radial dimension, the detail callout
        and the auto-dim layout pass each carried. They agreed, so
        nothing looked wrong — but a scale that lives in eleven places
        is a scale that cannot be changed, and that is exactly what went
        wrong: the ``scale`` field above has promised since D2 that
        ``None`` inherits the drawing's sheet scale, and all eleven read
        1.0 instead, so ``Sheet.C(scale='1:4')`` labelled the title
        block and drew the part at 1:1.

        Three answers, in order: the view's own override, then the sheet
        it was registered on, then 1.0 for a view that belongs to no
        drawing — which is how the autodim layout pass and much of the
        suite build them, and is not a wrong drawing.
        """
        if self.scale is not None:
            return self.scale
        if self._sheet_scale is not None:
            return self._sheet_scale
        return 1.0

    def _normalise_scale(self) -> None:
        """Put ``scale`` into the one form everything downstream reads.

        Called from each concrete view's ``__post_init__``. Two things
        it fixes, and the second is why it exists:

        ``Sheet`` takes ``scale='1:2'`` and ``View`` took a multiplier,
        two same-named arguments a drawing author writes within a few
        lines of each other. Passing the string to a view was accepted
        at construction and raised ``Unknown format code 'f' for object
        of type 'str'`` from inside the SVG backend's ``fmt`` — a
        boundary that took the wrong type and failed somewhere else,
        which is `docs/STATUS.md` §4 item 24's shape. Both forms work
        now, because ``parse_scale_ratio`` already accepted both: one
        parser with two callers, and this one was not calling it.

        It also validates. A zero, a negative, or ``'1:0'`` used to
        reach the backend and divide or draw nothing; the parser has
        always refused all three with a message naming the value, and
        ``Sheet.__post_init__`` has always run it for exactly this
        reason.

        The refusal names **both spellings**. ``parse_scale_ratio``'s
        own messages are written from ``Sheet``'s vocabulary, where the
        ratio string is the idiomatic form and the multiplier is the
        undocumented one that also happens to work; an author who gets
        a view's scale wrong needs to be told that either is allowed
        here, which is the whole point of the argument agreeing with
        ``Sheet``'s. The parser's reason is kept as the second sentence
        rather than replaced — it is the specific one ("parts must both
        be positive", "must contain exactly one colon").

        ``ValueError`` stays ``ValueError`` and ``TypeError`` stays
        ``TypeError``: a malformed ratio is a bad value and a list is a
        bad type, and collapsing them would tell a caller less than the
        parser already does.

        Function-local import: ``sheet`` imports the drawing package,
        which imports this module.
        """
        if self.scale is None:
            return
        from kenforma.drawing.sheet import parse_scale_ratio, scale_echo

        try:
            self.scale = parse_scale_ratio(self.scale)
        except (ValueError, TypeError) as exc:
            reason = str(exc)
            # Echo the value once: when the parser's reason already
            # names it ("... Got '1e-400'."), do not say it twice
            # (#4370 QA2 FU-2 / Drawings r872_ NOTE-3).
            echo = scale_echo(self.scale)
            got = '' if echo in reason else f'; got {echo}'
            raise type(exc)(
                f"A view's scale is either a ratio string like '1:2' — "
                f'the form Sheet takes — or a multiplier like 0.5{got}. '
                f'{reason}'
            ) from exc

    @abstractmethod
    def endpoint(self, geom_ref, at: str = 'center'):
        """Project a 3D geometric reference (NamedFace / NamedEdge) into
        this view's 2D sheet coordinates.

        ``at`` selects which point on the geometry: ``'start'`` /
        ``'end'`` / ``'center'`` for edges, ``'centroid'`` /
        ``'corner_<i>'`` for faces. The exact set of valid ``at``
        values depends on the geometry kind.

        Returns a ``ViewPoint`` (defined in Commit 3 alongside
        ``OrthographicView``).
        """

    def move_to(self, x: float, y: float) -> 'View':
        """Set this view's sheet position to ``(x, y)`` in mm, returning
        ``self`` for chaining.

        Used to override auto-layout placement after ``standard_layout``
        has run:

            top, front, right = drawing.standard_layout('three_view')
            front.move_to(200, 150)         # tweak the front view

        Lives on the ABC (not a per-subclass method) so the same API
        works for every concrete view type — ``OrthographicView``
        today, ``SectionView`` / ``DetailView`` arriving later in
        Thread B.

        Validates that x and y are real numbers; doesn't validate
        whether ``(x, y)`` actually fits on the sheet — that's the
        user's responsibility once they've taken manual control.
        """
        if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
            raise TypeError(
                f'move_to(x, y) requires numeric x and y, got '
                f'x={type(x).__name__}, y={type(y).__name__}'
            )
        self.pos = (float(x), float(y))
        return self


# ── Annotation ABC ────────────────────────────────────────────────────────────

class Annotation(ABC):
    """Abstract base for dimensions, notes, GD&T frames, etc.

    Concrete subclasses arrive in Commit 5 (``LinearDimension``) and
    later phases (other dimension types in D3, notes/finish symbols in
    D3+, GD&T in D5).
    """

    @abstractmethod
    def uses_default_tolerance(self) -> bool:
        """Whether this annotation fell back to ``Drawing.default_tolerance``
        rather than having an explicit one provided.

        Annotations that have no tolerance concept (a plain text note,
        a centerline marker) return ``False``. Used by ``Drawing.export``
        to surface a warning listing every dimension that used the
        default — the "warning-emitting fallback" called for by the
        architecture doc.
        """
