"""
kenforma.units
==============
Units for Kenforma: the pint registry, the unit names a .kenforma file
imports, and the display-unit declaration.

Every dimensional value in a .kenforma file is an explicit pint
``Quantity``, built by multiplying a number by a unit name from this
module. There is no implicit wrapping — a bare ``int`` or ``float``
passed to a sketch or feature method raises ``TypeError``, naming the
argument and showing the fix. See DESIGN.md sections 2 to 4.

Usage
-----
    from kenforma.units import UnitSystem, inch, degree

    units  = UnitSystem('inch', 'degree')   # display units only
    WIDTH  = 6.0  * inch
    ANGLE  = 30.0 * degree
    N      = 4                              # a count: an int, not a length

Rules worth stating once:

- **Zero is not exempt.** ``sk.point(0, 0)`` raises exactly as
  ``sk.point(0.5, 0.5)`` does. Write ``sk.point(0 * inch, 0 * inch)``.
- **Integers are for counts.** Pattern counts, indices and loop bounds
  stay bare ints; nothing asks them to be lengths.
- **Arithmetic propagates units**, so ``(WIDTH - 2 * EDGE) / (N - 1)``
  is a length Quantity without further ceremony.
- **A mismatched dimension raises from pint**, not from kenforma:
  ``depth=30.0 * degree`` is a ``DimensionalityError``.
- **Some kwargs are dimensionless on purpose** and take bare numbers —
  ``color_hue``, ``count``, ``metallic``, ``roughness``.

Everything is normalised to SI (metres, radians) at the DSL boundary,
before the solver or the geometry kernel sees it.

Historical note: .kenforma files were once parsed through an AST
transformer that wrapped bare float literals with the ambient unit. It
was deleted in Tier 1.5 Phase E; ``execute_kenforma_source`` compiles
the source unmodified. Docstrings in this module described that
transformer for several releases after it stopped existing, which is
worth remembering when reading any other module's units prose.
"""

from __future__ import annotations

import ast
import contextvars
from dataclasses import dataclass, field
from typing import Optional

# The string ``execute_kenforma_source`` is compiling, paired with the
# compile filename. A token reset in ``finally`` restores the outer
# text after a nested exec and clears it when the exec raises. This is
# not a ``linecache`` entry and not a module dict.
_EXECUTED_SOURCE: contextvars.ContextVar[tuple[str, str] | None] = (
    contextvars.ContextVar('kenforma_executed_source', default=None)
)

import pint

# ── Pint unit registry ────────────────────────────────────────────────────────
_ureg = pint.UnitRegistry()
# Abbreviated pretty format: `in` rather than `inch`, `mm` rather than
# `millimeter`. Set on the registry's formatter — `_ureg.default_format`
# is the same setting under a name pint deprecated.
_ureg.formatter.default_format = "~P"

Q_ = _ureg.Quantity

# ── Convenience unit aliases (available via `from kenforma.units import *`) ──

# Length
mm          = _ureg.millimeter
cm          = _ureg.centimeter
meter       = _ureg.meter
inch        = _ureg.inch
ft          = _ureg.foot
yard        = _ureg.yard
um          = _ureg.micrometer   # micrometre; shown as µm

# Angle
degree      = _ureg.degree
deg         = degree
radian      = _ureg.radian

# Mass
kg          = _ureg.kilogram
g           = _ureg.gram
lbm         = _ureg.pound

# Force
N           = _ureg.newton
kN          = _ureg.kilonewton
lbf         = _ureg.force_pound

# Pressure
Pa          = _ureg.pascal
kPa         = _ureg.kilopascal
MPa         = _ureg.megapascal
GPa         = _ureg.gigapascal
psi         = _ureg.psi
bar         = _ureg.bar

# Temperature
kelvin      = _ureg.kelvin
celsius     = _ureg.degC
fahrenheit  = _ureg.degF

# Time
second      = _ureg.second
ms          = _ureg.millisecond

# All exportable names
__all__ = [
    # Registry
    'UnitSystem', 'fixed', 'free', 'dimensionless',
    'execute_kenforma_source',
    # Length
    'mm', 'cm', 'meter', 'inch', 'ft', 'yard', 'um',
    # Angle
    'degree', 'deg', 'radian',
    # Mass
    'kg', 'g', 'lbm',
    # Force
    'N', 'kN', 'lbf',
    # Pressure
    'Pa', 'kPa', 'MPa', 'GPa', 'psi', 'bar',
    # Temperature
    'kelvin', 'celsius', 'fahrenheit',
    # Time
    'second', 'ms',
    # Pint quantity constructor (power users)
    'Q_',
]


# ── UnitSystem ────────────────────────────────────────────────────────────────

@dataclass
class UnitSystem:
    """
    Declares a .kenforma file's **display** units.

    This is what dimension annotations and STEP export headers render
    in, via :meth:`display`. It converts nothing on its own and it does
    not make bare numbers legal: arithmetic uses whatever unit was
    written at each assignment, and pint converts between them where it
    must. A file can declare ``UnitSystem('inch', 'degree')`` and still
    write ``25.0 * mm``; both reach the kernel as the same SI metres.

    Each field takes either a ``pint.Unit`` or a string pint can parse;
    both are normalised to ``pint.Unit`` at construction, so
    ``UnitSystem('inch', 'degree')`` and ``UnitSystem(length=inch,
    angle=degree)`` produce equal objects.

    The string form goes to pint, so it wants pint's spelling. A few
    units are re-exported here under engineering aliases whose names
    pint does not know — ``lbm`` is pint's ``pound``, ``lbf`` its
    ``force_pound`` — so for those pass the object, or pint's name.
    An unknown name raises ``pint.UndefinedUnitError`` here, where the
    traceback still points at the file's own UnitSystem line.

    Examples
    --------
        units = UnitSystem('inch', 'degree')
        units = UnitSystem('mm', 'radian')
        units = UnitSystem(length=inch, angle=degree, mass=lbm,
                           force=lbf, pressure=psi)
    """
    length:   pint.Unit = field(default_factory=lambda: meter)
    angle:    pint.Unit = field(default_factory=lambda: degree)
    mass:     pint.Unit = field(default_factory=lambda: kg)
    force:    pint.Unit = field(default_factory=lambda: N)
    pressure: pint.Unit = field(default_factory=lambda: Pa)
    temp:     pint.Unit = field(default_factory=lambda: kelvin)

    _UNIT_FIELDS = ('length', 'angle', 'mass', 'force', 'pressure', 'temp')

    def __post_init__(self):
        """Normalise every field to a ``pint.Unit``.

        ``UnitSystem('inch', 'degree')`` is the spelling every .kenforma
        file uses, and it used to leave plain ``str`` in fields the type
        hints call ``pint.Unit``. Anything that then formatted one with
        pint's short-form spec — ``__repr__`` here, ``SketchPoint``'s —
        raised ``ValueError: Unknown format code '~' for object of type
        'str'``, so a unit system built the documented way could not be
        printed. Normalising here means both spellings produce the same
        object and every consumer downstream gets a real Unit.

        An unrecognised unit name raises ``pint.UndefinedUnitError`` at
        construction, where the traceback points at the .kenforma file's
        own UnitSystem line, rather than at whatever later tried to
        convert against it.
        """
        for name in self._UNIT_FIELDS:
            value = getattr(self, name)
            if not isinstance(value, pint.Unit):
                setattr(self, name, _ureg.Unit(value))

    def to_si(self, value: pint.Quantity) -> pint.Quantity:
        """Convert any Quantity to its SI base unit."""
        return value.to_base_units()

    def wrap_float(self, value: float) -> pint.Quantity:
        """Wrap a bare float with the ambient length unit."""
        return Q_(value, self.length)

    def display(self, value: pint.Quantity) -> pint.Quantity:
        """Convert an SI value back to ambient units for display."""
        try:
            dimensionality = value.dimensionality
            if '[length]' in str(dimensionality):
                return value.to(self.length)
            elif '[angle]' in str(dimensionality):
                return value.to(self.angle)
            elif '[mass]' in str(dimensionality):
                return value.to(self.mass)
            elif '[force]' in str(dimensionality):
                return value.to(self.force)
            elif '[pressure]' in str(dimensionality):
                return value.to(self.pressure)
            elif '[temperature]' in str(dimensionality):
                return value.to(self.temp)
        except pint.DimensionalityError:
            pass
        return value

    def __repr__(self) -> str:
        return (f"UnitSystem(length={self.length:~}, angle={self.angle:~}, "
                f"mass={self.mass:~}, force={self.force:~}, "
                f"pressure={self.pressure:~}, temp={self.temp:~})")


# ── Parameter types ───────────────────────────────────────────────────────────

@dataclass
class FixedParameter:
    """
    A parameter whose value is constant — the solver cannot vary it.

    The value is a Quantity like any other dimensional value in the
    file; ``si_value`` is what the solver consumes.

    Examples
    --------
        R     = fixed(25.0 * mm)
        WIDTH = fixed(6.0 * inch)
        ratio = fixed(dimensionless(0.75))   # genuinely unitless
    """
    value: pint.Quantity
    name:  Optional[str] = None

    @property
    def si_value(self) -> float:
        """Scalar SI value for solver consumption."""
        return self.value.to_base_units().magnitude

    def __repr__(self) -> str:
        return f"fixed({self.value})"


@dataclass
class FreeParameter:
    """
    A parameter the constraint solver is allowed to vary.

    The solver operates on the SI-normalized scalar value.
    Bounds are stored in SI as well.

    Examples
    --------
        R = free(25.0 * mm, bounds=(5 * mm, 50 * mm))
        a = free(1.0)                # unbounded
        k = free(0.5, bounds=(0, 1)) # dimensionless, bounded
    """
    value:  pint.Quantity
    bounds: Optional[tuple[pint.Quantity, pint.Quantity]] = None
    name:   Optional[str] = None

    @property
    def si_value(self) -> float:
        return self.value.to_base_units().magnitude

    @property
    def si_bounds(self) -> Optional[tuple[float, float]]:
        if self.bounds is None:
            return None
        lo, hi = self.bounds
        return (lo.to_base_units().magnitude,
                hi.to_base_units().magnitude)

    def update(self, new_si_value: float) -> 'FreeParameter':
        """Return new FreeParameter with updated SI value."""
        new_qty = Q_(new_si_value, self.value.to_base_units().units)
        return FreeParameter(value=new_qty, bounds=self.bounds,
                             name=self.name)

    def __repr__(self) -> str:
        if self.bounds:
            return f"free({self.value}, bounds={self.bounds})"
        return f"free({self.value})"


def fixed(value, name: Optional[str] = None) -> FixedParameter:
    """
    Declare a fixed parameter — solver cannot vary it.

        R = fixed(25.0 * mm)
    """
    if not isinstance(value, pint.Quantity):
        # Bare scalar — treat as dimensionless
        value = Q_(value, '')
    return FixedParameter(value=value, name=name)


def free(value, bounds=None, name: Optional[str] = None) -> FreeParameter:
    """
    Declare a free parameter — solver can vary it.

        R = free(25.0 * mm, bounds=(5 * mm, 50 * mm))
        a = free(1.0)
    """
    if not isinstance(value, pint.Quantity):
        value = Q_(value, '')

    if bounds is not None:
        lo, hi = bounds
        if not isinstance(lo, pint.Quantity):
            lo = Q_(lo, value.units)
        if not isinstance(hi, pint.Quantity):
            hi = Q_(hi, value.units)
        bounds = (lo, hi)

    return FreeParameter(value=value, bounds=bounds, name=name)


def dimensionless(value: float) -> pint.Quantity:
    """
    Build an explicitly dimensionless Quantity.

    Nothing wraps bare numbers any more, so this is no longer a way to
    opt out of anything — it is for the places that want a Quantity
    whose dimensionality is genuinely "none", so it can sit alongside
    dimensional ones in the same expression or parameter.

    A plain ratio passed to a kwarg documented as dimensionless
    (``color_hue``, ``metallic``, ``count``) needs no wrapper: pass the
    bare number.

        ratio = dimensionless(0.75)
        assert ratio.dimensionless
    """
    return Q_(value, '')


def matching_executed_source(filename: str) -> str | None:
    """Source text compiled under ``filename``, or None.

    ``constrain`` hashes that text into a constraint origin. A missing
    value, or a value compiled under a different filename, leaves the
    origin unset. Callers do not read ``linecache``.
    """
    current = _EXECUTED_SOURCE.get()
    if current is None or current[0] != filename:
        return None
    return current[1]


def execute_kenforma_source(
    source: str,
    extra_globals: Optional[dict] = None,
    filename: str = '<kenforma>'
) -> dict:
    """
    Parse, compile, and execute a .kenforma source string.

    Returns the namespace dict after execution — contains all
    named entities, parameters, sketches, and the Part object.

    Parameters
    ----------
    source : str
        Raw .kenforma file content.
    extra_globals : dict, optional
        Additional names to inject into execution namespace.
    filename : str
        Filename for error messages.

    Returns
    -------
    dict
        Execution namespace after running the file.

    Notes
    -----
    As of Tier 1.5 Phase E, the legacy AST transformer that used to
    wrap bare float literals with ambient-unit Quantities has been
    removed. Every dimensional value in a .kenforma file must be an
    explicit pint Quantity (e.g. ``6.0 * inch``). Bare floats passed
    to sketch or feature methods raise TypeError.
    """
    # Parse and compile directly — no AST rewriting. Publish the
    # string that was compiled before it runs, and always reset the
    # token: a nested ``insert`` under the same filename restores this
    # text, and a raise leaves nothing for the next run.
    tree = ast.parse(source, filename=filename)
    code = compile(tree, filename=filename, mode='exec')
    token = _EXECUTED_SOURCE.set((filename, source))
    try:
        # Build execution namespace.
        from kenforma.units import (
            UnitSystem, fixed, free, dimensionless,
            mm, cm, meter, inch, ft, yard, um,
            degree, deg, radian, kg, g, lbm,
            N, kN, lbf, Pa, kPa, MPa, GPa, psi, bar,
            kelvin, celsius, fahrenheit, second, ms, Q_
        )

        namespace = {
            # Unit system
            'UnitSystem': UnitSystem,
            'fixed': fixed,
            'free': free,
            'dimensionless': dimensionless,
            # Units
            'mm': mm, 'cm': cm, 'meter': meter,
            'inch': inch, 'ft': ft, 'yard': yard, 'um': um,
            'degree': degree, 'deg': deg, 'radian': radian,
            'kg': kg, 'g': g, 'lbm': lbm,
            'N': N, 'kN': kN, 'lbf': lbf,
            'Pa': Pa, 'kPa': kPa, 'MPa': MPa,
            'GPa': GPa, 'psi': psi, 'bar': bar,
            'kelvin': kelvin, 'celsius': celsius,
            'fahrenheit': fahrenheit,
            'second': second, 'ms': ms,
            'Q_': Q_,
        }

        if extra_globals:
            namespace.update(extra_globals)

        from kenforma.part.active import source_run
        with source_run():
            exec(code, namespace)
        return namespace
    finally:
        _EXECUTED_SOURCE.reset(token)
