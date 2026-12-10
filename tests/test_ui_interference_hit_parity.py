"""
tests/test_ui_interference_hit_parity.py
=======================================
The pool path and the thin clash probe name the same pairs.

A 0-pair file cannot show this. Three 2 in boxes, the middle one
shifted 1 in, produce two real overlaps (left ∩ mid, mid ∩ right)
and one flush pair that is not a clash. The pool's crossing probe
is on (``thin=True``). ``report_clashes`` still passes ``thin=False``
until its signature grows a ``thin`` argument; the comparison asks
for the thin probe explicitly so both sides stay the same when that
default flips.
"""

from __future__ import annotations

import inspect
import os
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.occ

_BOX = """\
# Classification: UNCONTROLLED
from kenforma.units import UnitSystem, inch
from kenforma.part import Part, Material

units = UnitSystem('inch', 'degree')
part = Part(units=units, name='box', material=Material.aluminum())
s = 2.0 * inch

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    sk.polyline([
        (0 * inch, 0 * inch), (s, 0 * inch), (s, s), (0 * inch, s),
    ])
    return sk

part.extrude(outline, depth=s, name='Box')
"""

_ASSEMBLY = """\
# Classification: UNCONTROLLED
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem, inch

units = UnitSystem('inch', 'degree')
assembly = Assembly(name='overlaps', units=units)
left = assembly.insert('box.kenforma', name='left')
mid = assembly.insert('box.kenforma', name='mid')
right = assembly.insert('box.kenforma', name='right')
left.fixed()
mid.translate(1.0 * inch, 0.0 * inch, 0.0 * inch)
right.translate(2.0 * inch, 0.0 * inch, 0.0 * inch)
"""


def _keys(hits):
    """Name pair, both orders normalised, plus ``distance_si``."""
    rows = []
    for hit in hits:
        a = str(hit.a)
        b = str(hit.b)
        if b < a:
            a, b = b, a
        rows.append((a, b, float(hit.distance_si)))
    return sorted(rows)


def _same(left, right):
    assert len(left) == len(right)
    for (a1, b1, d1), (a2, b2, d2) in zip(left, right):
        assert (a1, b1) == (a2, b2)
        assert d1 == pytest.approx(d2, abs=1e-12)


def _thin_hits(assembly):
    """The pairs ``report_clashes`` returns when both sides probe.

    ``report_clashes`` hardcodes ``thin=False`` today. When the
    signature accepts ``thin``, pass ``thin=True``. Until then the
    thin probe is ``assembly.clashes(thin=True)``, which is the call
    the pool's worker makes inside ``clash_placed_solids``.
    """
    from kenforma.ui.interference import report_clashes

    params = inspect.signature(report_clashes).parameters
    if 'thin' in params:
        report = report_clashes(assembly, thin=True)
        return _keys(report.clashes), 'report_clashes(assembly, thin=True)'
    direct = report_clashes(assembly)
    thin = _keys(assembly.clashes(thin=True))
    plain = _keys(direct.clashes)
    if plain != thin:
        false_probe = _keys(assembly.clashes(thin=False))
        assert plain == false_probe
    return thin, 'assembly.clashes(thin=True)'


def test_pool_hits_match_the_thin_probe(tmp_path, monkeypatch):
    pytest.importorskip('OCC.Core')
    pytest.importorskip('PyQt6.QtWidgets')
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    monkeypatch.setenv('KENFORMA_CLASH_WORK_ROOT', str(tmp_path / 'jobs'))
    (tmp_path / 'jobs').mkdir()
    (tmp_path / 'box.kenforma').write_text(_BOX, encoding='utf-8')
    asm_path = tmp_path / 'overlaps.kenforma'
    asm_path.write_text(_ASSEMBLY, encoding='utf-8')

    from PyQt6.QtWidgets import QApplication

    from kenforma.runner import KenformaRunner
    from kenforma.tools.clash_subprocess import SpawnClashPool
    from kenforma.ui.interference import report_clashes
    from kenforma.ui.interference_check import InterferenceChecker
    from kenforma.ui.interference_panel import InterferencePanel

    app = QApplication.instance() or QApplication([])
    result = KenformaRunner().run(str(asm_path))
    assert result.success, result.errors
    assembly = result.assembly
    assert assembly is not None
    expected, _probe = _thin_hits(assembly)
    assert {pair[:2] for pair in expected} == {
        ('left', 'mid'), ('mid', 'right'),
    }
    assert len(expected) >= 2

    panel = InterferencePanel()
    pool = SpawnClashPool(workers=2)
    checker = InterferenceChecker(panel, pool=pool)
    seen = []
    checker.report_ready.connect(seen.append)
    try:
        checker.schedule(
            assembly, announce=False, source=asm_path.read_text(encoding='utf-8'),
            classification='UNCONTROLLED', file_path=str(asm_path),
        )
        deadline = time.perf_counter() + 180
        while checker.is_running and time.perf_counter() < deadline:
            checker._poll()
            app.processEvents()
        app.processEvents()
        finals = [item for item in seen if not item.partial]
        assert finals, 'the pool produced no final report'
        final = finals[-1]
        assert final.report.unavailable is None, final.report.unavailable
        got = _keys(final.report.clashes)
        _same(got, expected)
        assert {pair[:2] for pair in got} == {
            ('left', 'mid'), ('mid', 'right'),
        }
        # ``report_clashes(assembly)`` agrees when it is already on the
        # thin probe. A difference that is only ``thin=False`` is the
        # hardcoded viewport load, not a pool miss.
        plain = _keys(report_clashes(assembly).clashes)
        if 'thin' in inspect.signature(report_clashes).parameters:
            _same(plain, got)
        elif plain != got:
            _same(_keys(assembly.clashes(thin=False)), plain)
        else:
            _same(plain, got)
    finally:
        checker.shutdown()
        panel.deleteLater()
