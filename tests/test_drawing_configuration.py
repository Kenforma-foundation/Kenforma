"""Drawing.load_part configuration= pin (Drawings seat).

Andrew approved (2026-11-01) the public ``configuration=`` keyword
and the ``.kendraw`` pin on ``PartRef``. After the ``.kenforma``
source runs, ``load_part`` activates that row. ``None`` is today's
behaviour: no switch, hash of the solid the file left.

Pins
----
* Thin volume 400 mm³; Default 1000 − 40π mm³ (OCC).
* Two configurations → two distinct geometry hashes, each stable.
* Unknown name raises ``PartLoadError`` listing ``Wide`` and ``Thin``
  and appends no ``PartRef``.
* ``configuration=None`` hash equals today's ``execute_kenforma_source``
  hash.
* Thin hole hidden-line count 0 vs >0 on Default (OCC, front view).
* One Drawing, same path, Thin + Default: volumes 400 vs 1000 − 40π
  and distinct HLR. Cache key is (path, configuration), not path.
* Unknown config does not rewrite a stale ``file_hash`` in the ``.kendraw``.
* ``release()`` fast-forward of two refs of one file is per-ref:
  only the stale ``geometry_hash`` moves; ``configuration=`` stays.

Non-goals (not in this file): BOM, assembly configs, UI, DXF.
"""

from __future__ import annotations

import hashlib
import inspect
import math
import textwrap
from pathlib import Path

import pytest

from kenforma.drawing import Drawing, DrawingMetadata, PartLoadError, PartRef, Sheet
from kenforma.drawing._runner import draw_kendraw_file
from kenforma.geometry import part_geometry_hash
from kenforma.units import execute_kenforma_source


# 10 mm cube, Ø4 through-hole from the top face. Thin: Pad.depth 4 mm,
# Hole suppressed. Wide is a named row so an unknown-name refusal can
# list it; it does not change the Default solid.
_BLOCK_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='config_block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='pad_profile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
# Default cut is −Z. Sketch the hole on the top so it actually
# consumes the cube (tests/test_part_configurations_occ.py).
top = part.offset_plane(part.XY_plane, offset=10.0 * mm)

@part.sketch(top, name='hole_profile')
def hole_profile(sk):
    o = sk.point(5.0 * mm, 5.0 * mm, name='O')
    sk.circle(o, radius=2.0 * mm, name='C')
    return sk

part.cut_extrude(hole_profile, depth=11.0 * mm, name='Hole')
part.add_configuration('Thin')
part.configure(
    'Thin',
    overrides={'Pad': {'depth': 4.0 * mm}},
    suppress=['Hole'],
)
part.add_configuration('Wide')
"""

HOLE_VOLUME_MM3 = math.pi * (2.0 ** 2) * 10.0  # 40π
DEFAULT_VOLUME_MM3 = 1000.0 - HOLE_VOLUME_MM3
THIN_VOLUME_MM3 = 400.0


def _write_block(tmp_path: Path, name: str = 'block.kenforma') -> Path:
    path = tmp_path / name
    path.write_text(_BLOCK_SOURCE, encoding='utf-8')
    return path


def _drawing() -> Drawing:
    return Drawing(sheet=Sheet.B())


def _load(path: Path, *, configuration=None, **kw):
    d = _drawing()
    part = d.load_part('/anywhere/fake.kendraw', str(path),
                       configuration=configuration, **kw)
    return d, part


def _today_hash(path: Path) -> str:
    """Geometry hash of the part as ``execute_kenforma_source`` leaves it.

    That is what ``Drawing.load_part`` hashed before ``configuration=``.
    """
    source = path.read_text(encoding='utf-8')
    ns = execute_kenforma_source(
        source,
        extra_globals={
            '__file__': str(path),
            '__kenforma_base__': str(path.parent),
        },
        filename=str(path),
    )
    return part_geometry_hash(ns['part'])


def _volume_mm3(part) -> float:
    pytest.importorskip('OCC.Core', reason='pythonocc-core required for the B-rep')
    from kenforma.export.step import FeatureEvaluator

    _compound, shapes = FeatureEvaluator(part).evaluate()
    if not shapes:
        return 0.0
    return FeatureEvaluator._solid_volume(shapes[0])


def _hole_hidden_count(view) -> int:
    """Hidden ink that belongs to the hole, in this view's own frame.

    Position-independent: no part-local X. Prefer polylines bound to a
    ``Hole.*`` face. If binding is empty, count near-vertical hidden
    strokes whose mean X sits inside the view bbox (the generators).
    Thin suppresses Hole, so both paths are 0.
    """
    data = view.hidden_line_data()
    hidden = data.all_hidden()
    hidden_ids = {id(pl) for pl in hidden}
    bound = 0
    for face, pls in data.face_to_polylines.items():
        ident = getattr(face, 'identifier', '') or ''
        if not str(ident).startswith('Hole'):
            continue
        bound += sum(1 for pl in pls if id(pl) in hidden_ids)
    if bound:
        return bound
    xmin, _ymin, xmax, _ymax = data.bbox
    width = xmax - xmin
    if width <= 0:
        return 0
    x_tol = 0.05 * width
    inset = x_tol
    n = 0
    for poly in hidden:
        if len(poly) < 2:
            continue
        xs = [p[0] for p in poly]
        if max(xs) - min(xs) > x_tol:
            continue
        cx = 0.5 * (min(xs) + max(xs))
        if xmin + inset < cx < xmax - inset:
            n += 1
    return n


# ── Public API ────────────────────────────────────────────────────────────────

class TestLoadPartConfigurationAPI:
    def test_configuration_is_keyword_only_and_defaults_to_none(self):
        params = inspect.signature(Drawing.load_part).parameters
        assert 'configuration' in params
        spec = params['configuration']
        assert spec.kind is inspect.Parameter.KEYWORD_ONLY
        assert spec.default is None

    def test_partref_records_none_by_default(self):
        ref = PartRef(path=Path('block.kenforma'))
        assert ref.configuration is None

    def test_partref_accepts_a_configuration_pin(self):
        ref = PartRef(path=Path('block.kenforma'), configuration='Thin')
        assert ref.configuration == 'Thin'


class TestNoneIsToday:
    def test_omitted_configuration_matches_execute_source_hash(self, tmp_path):
        path = _write_block(tmp_path)
        today = _today_hash(path)
        d, part = _load(path)
        assert d.part_refs[0].configuration is None
        assert d.part_refs[0].geometry_hash == today
        assert part_geometry_hash(part) == today
        assert part.active_configuration == 'Default'

    def test_explicit_none_is_the_same_pin(self, tmp_path):
        path = _write_block(tmp_path)
        omitted, _ = _load(path)
        explicit, _ = _load(path, configuration=None)
        assert omitted.part_refs[0].configuration is None
        assert explicit.part_refs[0].configuration is None
        assert omitted.part_refs[0].geometry_hash == (
            explicit.part_refs[0].geometry_hash
        )

    def test_explicit_default_is_recorded_none_is_not(self, tmp_path):
        path = _write_block(tmp_path)
        none_d, none_part = _load(path, configuration=None)
        default_d, default_part = _load(path, configuration='Default')
        assert none_d.part_refs[0].configuration is None
        assert default_d.part_refs[0].configuration == 'Default'
        assert none_part.active_configuration == 'Default'
        assert default_part.active_configuration == 'Default'
        assert none_d.part_refs[0].geometry_hash == (
            default_d.part_refs[0].geometry_hash
        )


class TestActivateAfterSourceRuns:
    def test_thin_is_active_and_recorded(self, tmp_path):
        path = _write_block(tmp_path)
        d, part = _load(path, configuration='Thin')
        assert part.active_configuration == 'Thin'
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)
        assert part.get_feature('Hole').suppressed is True
        assert d.part_refs[0].configuration == 'Thin'
        assert d.part_refs[0].part is part

    def test_hash_is_taken_after_activation(self, tmp_path):
        path = _write_block(tmp_path)
        source = path.read_text(encoding='utf-8')
        ns = execute_kenforma_source(
            source,
            extra_globals={
                '__file__': str(path),
                '__kenforma_base__': str(path.parent),
            },
            filename=str(path),
        )
        before = part_geometry_hash(ns['part'])
        ns['part'].activate_configuration('Thin')
        after = part_geometry_hash(ns['part'])
        assert after != before

        d, part = _load(path, configuration='Thin')
        assert d.part_refs[0].geometry_hash == after
        assert part_geometry_hash(part) == after
        assert d.part_refs[0].geometry_hash != before

    def test_two_configs_are_independent_parts(self, tmp_path):
        path = _write_block(tmp_path)
        d = _drawing()
        thin = d.load_part('/anywhere/fake.kendraw', str(path),
                           configuration='Thin')
        default = d.load_part('/anywhere/fake.kendraw', str(path),
                              configuration='Default')
        assert thin is not default
        assert thin.active_configuration == 'Thin'
        assert default.active_configuration == 'Default'
        assert thin.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)
        assert default.get_feature('Pad').params['depth_si'] == pytest.approx(0.010)
        assert thin.get_feature('Hole').suppressed is True
        assert default.get_feature('Hole').suppressed is False
        assert len(d.part_refs) == 2
        assert d.part_refs[0].configuration == 'Thin'
        assert d.part_refs[1].configuration == 'Default'
        assert d.part_refs[0].part is thin
        assert d.part_refs[1].part is default

        thin.activate_configuration('Default')
        assert thin.active_configuration == 'Default'
        assert default.active_configuration == 'Default'
        assert default.get_feature('Pad').params['depth_si'] == pytest.approx(0.010)
        assert default.get_feature('Hole').suppressed is False


class TestGeometryHashes:
    def test_two_configs_have_distinct_stable_hashes(self, tmp_path):
        path = _write_block(tmp_path)
        first = _drawing()
        first.load_part('/anywhere/fake.kendraw', str(path),
                        configuration='Thin')
        first.load_part('/anywhere/fake.kendraw', str(path),
                        configuration='Default')
        thin_hash = first.part_refs[0].geometry_hash
        default_hash = first.part_refs[1].geometry_hash
        assert thin_hash != default_hash
        assert thin_hash is not None and default_hash is not None

        second = _drawing()
        second.load_part('/anywhere/fake.kendraw', str(path),
                         configuration='Thin')
        second.load_part('/anywhere/fake.kendraw', str(path),
                         configuration='Default')
        assert second.part_refs[0].geometry_hash == thin_hash
        assert second.part_refs[1].geometry_hash == default_hash

        third = _drawing()
        third.load_part('/anywhere/fake.kendraw', str(path),
                        configuration='Default')
        third.load_part('/anywhere/fake.kendraw', str(path),
                        configuration='Thin')
        assert third.part_refs[0].geometry_hash == default_hash
        assert third.part_refs[1].geometry_hash == thin_hash

    def test_none_hash_is_unchanged_from_today(self, tmp_path):
        path = _write_block(tmp_path)
        today = _today_hash(path)
        d, _part = _load(path)
        assert d.part_refs[0].geometry_hash == today


class TestUnknownNameRefuses:
    def test_message_lists_wide_and_thin_and_appends_no_partref(self, tmp_path):
        path = _write_block(tmp_path)
        d = _drawing()
        with pytest.raises(PartLoadError) as caught:
            d.load_part('/anywhere/fake.kendraw', str(path),
                        configuration='Nope')
        message = str(caught.value)
        assert 'Wide' in message
        assert 'Thin' in message
        assert 'Nope' in message
        assert caught.value.available == ('Default', 'Thin', 'Wide')
        assert PartLoadError('boom').available == ()
        assert d.part_refs == []

    def test_failed_load_does_not_append_beside_a_good_ref(self, tmp_path):
        path = _write_block(tmp_path)
        d = _drawing()
        d.load_part('/anywhere/fake.kendraw', str(path), configuration='Thin')
        assert len(d.part_refs) == 1
        with pytest.raises(PartLoadError, match='Wide'):
            d.load_part('/anywhere/fake.kendraw', str(path),
                        configuration='Nope')
        assert len(d.part_refs) == 1
        assert d.part_refs[0].configuration == 'Thin'

    def test_lookuperror_from_activate_is_partloaderror(
            self, tmp_path, monkeypatch):
        """N1: LookupError covers KeyError; both become PartLoadError."""
        from kenforma.part import Part

        path = _write_block(tmp_path)
        d = _drawing()

        def _raise(self, name):
            raise KeyError(name)

        monkeypatch.setattr(Part, 'activate_configuration', _raise)
        with pytest.raises(PartLoadError, match='Wide'):
            d.load_part('/anywhere/fake.kendraw', str(path),
                        configuration='Thin')
        assert d.part_refs == []

    def test_lookuperror_base_from_activate_is_partloaderror(
            self, tmp_path, monkeypatch):
        from kenforma.part import Part

        path = _write_block(tmp_path)
        d = _drawing()

        def _raise(self, name):
            raise LookupError(name)

        monkeypatch.setattr(Part, 'activate_configuration', _raise)
        with pytest.raises(PartLoadError, match='Wide'):
            d.load_part('/anywhere/fake.kendraw', str(path),
                        configuration='Thin')
        assert d.part_refs == []

    def test_unknown_config_does_not_rewrite_file_hash(self, tmp_path):
        """S1: activate is refused before the .kendraw file_hash rewrite."""
        path = _write_block(tmp_path)
        actual = hashlib.sha256(
            path.read_text(encoding='utf-8').encode('utf-8')
        ).hexdigest()
        stale = 'a' * 64
        kd = tmp_path / 'sheet.kendraw'
        kd.write_text(textwrap.dedent(f"""\
            from kenforma.drawing import Drawing, Sheet
            d = Drawing(sheet=Sheet.A(scale='1:1'))
            part = d.load_part(
                __file__,
                {path.name!r},
                configuration='Nope',
                file_hash={stale!r},
            )
        """), encoding='utf-8')
        result = draw_kendraw_file(kd)
        assert result.success is False
        joined = '\n'.join(result.errors)
        assert 'Wide' in joined
        assert 'Thin' in joined
        rewritten = kd.read_text(encoding='utf-8')
        assert stale in rewritten
        assert actual not in rewritten
        assert "configuration='Nope'" in rewritten
        assert result.drawing is None

    def test_draw_kendraw_unknown_name_does_not_write_a_ref(self, tmp_path):
        path = _write_block(tmp_path)
        kd = tmp_path / 'sheet.kendraw'
        kd.write_text(textwrap.dedent(f"""\
            from kenforma.drawing import Drawing, Sheet
            d = Drawing(sheet=Sheet.A(scale='1:1'))
            part = d.load_part(__file__, {path.name!r}, configuration='Nope')
        """), encoding='utf-8')
        result = draw_kendraw_file(kd)
        assert result.success is False
        joined = '\n'.join(result.errors)
        assert 'Wide' in joined
        assert 'Thin' in joined
        assert result.drawing is None


class TestKendrawPinPersists:
    def test_load_part_in_kendraw_records_configuration(self, tmp_path):
        path = _write_block(tmp_path)
        kd = tmp_path / 'sheet.kendraw'
        kd.write_text(textwrap.dedent(f"""\
            from kenforma.drawing import Drawing, Sheet
            d = Drawing(sheet=Sheet.A(scale='1:1'))
            part = d.load_part(__file__, {path.name!r}, configuration='Thin')
        """), encoding='utf-8')
        result = draw_kendraw_file(kd)
        assert result.success, result.errors
        drawing = result.drawing
        assert drawing is not None
        assert len(drawing.part_refs) == 1
        ref = drawing.part_refs[0]
        assert ref.configuration == 'Thin'
        assert ref.part is not None
        assert ref.part.active_configuration == 'Thin'
        assert "configuration='Thin'" in kd.read_text(encoding='utf-8')

    def test_file_hash_rewrite_keeps_the_configuration_pin(self, tmp_path):
        path = _write_block(tmp_path)
        actual = hashlib.sha256(
            path.read_text(encoding='utf-8').encode('utf-8')
        ).hexdigest()
        stale = 'a' * 64
        kd = tmp_path / 'sheet.kendraw'
        kd.write_text(textwrap.dedent(f"""\
            from kenforma.drawing import Drawing, Sheet
            d = Drawing(sheet=Sheet.A(scale='1:1'))
            part = d.load_part(
                __file__,
                {path.name!r},
                configuration='Thin',
                file_hash={stale!r},
            )
        """), encoding='utf-8')
        result = draw_kendraw_file(kd)
        assert result.success, result.errors
        rewritten = kd.read_text(encoding='utf-8')
        assert "configuration='Thin'" in rewritten
        assert actual in rewritten
        assert stale not in rewritten
        assert result.drawing.part_refs[0].configuration == 'Thin'
        assert result.drawing.part_refs[0].file_hash == actual

    def test_omitted_configuration_stays_absent_in_source(self, tmp_path):
        path = _write_block(tmp_path)
        kd = tmp_path / 'sheet.kendraw'
        kd.write_text(textwrap.dedent(f"""\
            from kenforma.drawing import Drawing, Sheet
            d = Drawing(sheet=Sheet.A(scale='1:1'))
            part = d.load_part(__file__, {path.name!r})
        """), encoding='utf-8')
        result = draw_kendraw_file(kd)
        assert result.success, result.errors
        assert result.drawing.part_refs[0].configuration is None
        assert 'configuration=' not in kd.read_text(encoding='utf-8')


class TestReleaseFastForwardPerRef:
    def test_only_the_stale_configured_ref_moves(self, tmp_path):
        """S2: two refs of one file; release fast-forwards per ref.

        Thin is pinned stale, Default is current. Rule 3 (relevance
        hash matches) rewrites only Thin's geometry_hash.
        ``configuration=`` on both lines stays. ``stale_part_refs``
        names only Thin before release and is empty after.
        """
        path = _write_block(tmp_path)
        probe = _drawing()
        probe.load_part('/anywhere/fake.kendraw', str(path),
                        configuration='Thin')
        probe.load_part('/anywhere/fake.kendraw', str(path),
                        configuration='Default')
        thin_hash = probe.part_refs[0].geometry_hash
        default_hash = probe.part_refs[1].geometry_hash
        assert thin_hash != default_hash
        stale = 'sha256:' + 'c' * 64

        kd = tmp_path / 'sheet.kendraw'
        kd.write_text(textwrap.dedent(f"""\
            from kenforma.drawing import Drawing, DrawingMetadata, Sheet
            d = Drawing(
                sheet=Sheet.B(),
                metadata=DrawingMetadata(title='T', drawing_number='X'),
            )
            thin = d.load_part(
                __file__, {path.name!r},
                configuration='Thin',
                geometry_hash={stale!r},
            )
            default = d.load_part(
                __file__, {path.name!r},
                configuration='Default',
                geometry_hash={default_hash!r},
            )
        """), encoding='utf-8')

        d = Drawing(
            sheet=Sheet.B(),
            metadata=DrawingMetadata(title='T', drawing_number='X'),
        )
        d.load_part(str(kd), str(path), configuration='Thin',
                    geometry_hash=stale)
        d.load_part(str(kd), str(path), configuration='Default',
                    geometry_hash=default_hash)
        assert [r.configuration for r in d.part_refs] == ['Thin', 'Default']
        stale_refs = d.stale_part_refs()
        assert [r.configuration for r in stale_refs] == ['Thin']
        assert stale_refs[0] is d.part_refs[0]
        assert d.part_refs[1] not in stale_refs
        assert d.part_refs[1].geometry_changed is False

        d.pinned_relevance_hash = d.relevance_hash()
        out = d.release(tmp_path / 'sheet.tex')
        assert out.exists()
        assert d.stale_part_refs() == []
        assert d.part_refs[0].pinned_geometry_hash == thin_hash
        assert d.part_refs[1].pinned_geometry_hash == default_hash
        assert d.part_refs[0].configuration == 'Thin'
        assert d.part_refs[1].configuration == 'Default'

        source = kd.read_text(encoding='utf-8')
        assert stale not in source
        assert thin_hash in source
        assert default_hash in source
        assert "configuration='Thin'" in source
        assert "configuration='Default'" in source


# ── OCC: volumes and hidden-line hole count ───────────────────────────────────

@pytest.mark.occ
class TestDrawingConfigurationOcc:
    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for the B-rep')

    @pytest.mark.occ
    def test_volumes_thin_400_default_1000_minus_40pi(self, tmp_path):
        path = _write_block(tmp_path)
        _thin_d, thin = _load(path, configuration='Thin')
        _default_d, default = _load(path, configuration='Default')
        assert _volume_mm3(thin) == pytest.approx(THIN_VOLUME_MM3, rel=1e-6)
        assert _volume_mm3(default) == pytest.approx(
            DEFAULT_VOLUME_MM3, rel=1e-6)

    @pytest.mark.occ
    def test_thin_hole_hidden_line_count_is_zero(self, tmp_path):
        from kenforma.drawing.view import OrthographicView

        path = _write_block(tmp_path)
        _thin_d, thin = _load(path, configuration='Thin')
        _default_d, default = _load(path, configuration='Default')
        thin_view = OrthographicView(
            thin, projection='front', pos=(80.0, 80.0),
        )
        default_view = OrthographicView(
            default, projection='front', pos=(80.0, 80.0),
        )
        assert _hole_hidden_count(thin_view) == 0
        assert _hole_hidden_count(default_view) > 0

    @pytest.mark.occ
    def test_same_path_two_configs_key_hlr_and_volumes(self, tmp_path):
        """HLR / view cache key is (path, configuration), not path.

        One Drawing, one ``.kenforma``, Thin and Default. If a cache
        keyed on path alone, both views would share one projection
        and one volume. ``project_part`` takes ``self.part``; each
        ``load_part`` is an independent Part, so the two views must
        differ. OCC MEDIUM on #3573.
        """
        from kenforma.drawing.view import OrthographicView

        path = _write_block(tmp_path)
        d = _drawing()
        thin = d.load_part(
            '/anywhere/fake.kendraw', str(path), configuration='Thin')
        default = d.load_part(
            '/anywhere/fake.kendraw', str(path), configuration='Default')
        assert d.part_refs[0].path == d.part_refs[1].path
        assert d.part_refs[0].configuration == 'Thin'
        assert d.part_refs[1].configuration == 'Default'
        assert d.part_refs[0].geometry_hash != d.part_refs[1].geometry_hash
        assert _volume_mm3(thin) == pytest.approx(THIN_VOLUME_MM3, rel=1e-6)
        assert _volume_mm3(default) == pytest.approx(
            DEFAULT_VOLUME_MM3, rel=1e-6)

        thin_view = d.view(OrthographicView(
            thin, projection='front', pos=(80.0, 80.0),
        ))
        default_view = d.view(OrthographicView(
            default, projection='front', pos=(200.0, 80.0),
        ))
        thin_n = _hole_hidden_count(thin_view)
        default_n = _hole_hidden_count(default_view)
        assert thin_n == 0
        assert default_n > 0
        assert thin_view._hidden_line_data is not default_view._hidden_line_data
        assert thin_view.part is not default_view.part
        thin_h = (thin_view.hidden_line_data().bbox[3]
                  - thin_view.hidden_line_data().bbox[1])
        default_h = (default_view.hidden_line_data().bbox[3]
                     - default_view.hidden_line_data().bbox[1])
        assert thin_h != pytest.approx(default_h, abs=0.5)
