"""Plain-tier tests for Wave 33 PR 2/2: O(1) incremental FaceRegistry propagation."""

from __future__ import annotations

from kenforma.color import ColorRegistry
from kenforma.geometry import _propagation as prop
from kenforma.geometry._propagation import propagate_all, propagate_append
from kenforma.part import Material, Part
from kenforma.part.active import source_run
from kenforma.units import UnitSystem, degree, mm


def _make_part(name: str = 'w33_inc') -> Part:
    return Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )


def _rect_sketch(part: Part, name: str, x0: float, y0: float, w: float, h: float, plane=None):
    @part.sketch(plane or part.XY_plane, name=name)
    def _sk(sk):
        sk.polyline(
            [(x0 * mm, y0 * mm), ((x0 + w) * mm, y0 * mm),
             ((x0 + w) * mm, (y0 + h) * mm), (x0 * mm, (y0 + h) * mm)],
            name=f'{name}_poly',
        )
        return sk

    return _sk


def _reg_snapshot(reg) -> dict[str, tuple[str, str]]:
    return {
        f.identifier: (str(f.status), str(f.created_by))
        for f in reg.all_faces()
    }


def test_incremental_propagate_matches_fresh_propagate_all_across_feature_kinds(monkeypatch):
    """Clean unique-name appends use O(1) propagate_append and match fresh propagate_all."""
    calls = {'full': 0}
    orig_all = prop.propagate_all

    def _spy_all(*args, **kwargs):
        calls['full'] += 1
        return orig_all(*args, **kwargs)

    monkeypatch.setattr(prop, 'propagate_all', _spy_all)

    part = _make_part('rich_inc')
    s1 = _rect_sketch(part, 'BaseSk', 0.0, 0.0, 60.0, 40.0)
    base = part.extrude(s1, depth=15.0 * mm, name='Base')

    s2 = _rect_sketch(part, 'CutSk', 10.0, 10.0, 10.0, 10.0, plane=part.plane_from_face('Base.top'))
    part.cut_extrude(s2, depth=5.0 * mm, name='Pocket')

    s3 = _rect_sketch(part, 'BossSk', 45.0, 0.0, 15.0, 15.0)
    boss = part.extrude(s3, depth=10.0 * mm, name='SideBoss')
    part.union(base, boss, name='Fuse')

    s4 = _rect_sketch(part, 'RevSk', 20.0, 0.0, 5.0, 10.0, plane=part.XZ_plane)
    part.revolve(s4, axis='Z', angle=360.0 * degree, name='Ring')

    part.pattern_linear(boss, direction='+X', count=2, spacing=20.0 * mm, name='PatX')
    part.fillet(part.named_face('Base.top'), radius=1.0 * mm, name='Fil1')
    part.chamfer(part.named_face('Base.bottom'), distance=1.0 * mm, name='Chm1')

    assert calls['full'] == 0
    assert part._registration_registry is part._face_registry

    fresh = orig_all(part)
    assert _reg_snapshot(part._face_registry) == _reg_snapshot(fresh)


def test_incremental_propagate_falls_back_on_duplicate_names_suppress_and_rollback():
    """Duplicate names (.occ_2), suppression, and rollback fall back cleanly to propagate_all."""
    part = _make_part('fallback_cases')
    s1 = _rect_sketch(part, 'S1', 0.0, 0.0, 30.0, 20.0)
    rib1 = part.extrude(s1, depth=10.0 * mm, name='Rib')
    s2 = _rect_sketch(part, 'S2', 40.0, 0.0, 30.0, 20.0)
    rib2 = part.extrude(s2, depth=10.0 * mm, name='Rib')

    # Direct propagate_append rejects duplicate stem name
    assert propagate_append(part._face_registry, rib2, part) is False
    assert 'Rib.occ_2.top' in part._face_registry
    assert _reg_snapshot(part._face_registry) == _reg_snapshot(propagate_all(part))

    # Suppression separates published vs registration registries
    part.suppress(rib2)
    assert 'Rib.occ_2.top' not in part._face_registry
    assert 'Rib.occ_2.top' in part._registration_registry
    assert _reg_snapshot(part._face_registry) == _reg_snapshot(propagate_all(part))
    assert _reg_snapshot(part._registration_registry) == _reg_snapshot(
        propagate_all(part, include_inactive=True),
    )

    part.unsuppress(rib2)
    assert 'Rib.occ_2.top' in part._face_registry
    assert _reg_snapshot(part._face_registry) == _reg_snapshot(propagate_all(part))

    # Rollback falls back and matches fresh propagate_all
    part.rollback_to(rib1)
    assert _reg_snapshot(part._face_registry) == _reg_snapshot(propagate_all(part))
    part.clear_rollback()
    assert _reg_snapshot(part._face_registry) == _reg_snapshot(propagate_all(part))


def test_incremental_propagate_across_source_run_flushes(monkeypatch):
    """Deferred source_run flushes (mid-run named_face + exit) stay O(1) incremental."""
    calls = {'full': 0}
    orig_all = prop.propagate_all

    def _spy_all(*args, **kwargs):
        calls['full'] += 1
        return orig_all(*args, **kwargs)

    monkeypatch.setattr(prop, 'propagate_all', _spy_all)

    part = _make_part('source_run_inc')
    with source_run():
        s1 = _rect_sketch(part, 'PadSk', 0.0, 0.0, 40.0, 40.0)
        part.extrude(s1, depth=8.0 * mm, name='Pad')
        # Mid-run flush via plane_from_face
        top_plane = part.plane_from_face('Pad.top')
        s2 = _rect_sketch(part, 'CapSk', 10.0, 10.0, 20.0, 20.0, plane=top_plane)
        part.extrude(s2, depth=6.0 * mm, name='Cap')
        part.fillet(part.named_face('Cap.top'), radius=1.0 * mm, name='CapRound')

    assert calls['full'] == 0
    assert part._registration_registry is part._face_registry
    assert _reg_snapshot(part._face_registry) == _reg_snapshot(orig_all(part))
