"""Pins for kenforma.pipe: B36.19M stainless schedules, B36.10M XXS walls,
and the NPS 1/8-3/8 Sch 160 / XXS rows of the 2018 edition.

Every expected value below is ASME B36.19M-2018 / B36.10M-2018 Table 2.1,
inches, as cross-read from the secondary charts named in the brief.
"""
import pytest

from kenforma.pipe import pipe_size, PipeSize, _TABLE

# ── B36.19M stainless: (NPS, schedule) -> wall, inches ────────────────────
B36_19M = {
    0.125: (None, 0.049, 0.068, 0.095),
    0.25: (None, 0.065, 0.088, 0.119),
    0.375: (None, 0.065, 0.091, 0.126),
    0.5: (0.065, 0.083, 0.109, 0.147),
    0.75: (0.065, 0.083, 0.113, 0.154),
    1.0: (0.065, 0.109, 0.133, 0.179),
    1.25: (0.065, 0.109, 0.140, 0.191),
    1.5: (0.065, 0.109, 0.145, 0.200),
    2.0: (0.065, 0.109, 0.154, 0.218),
    2.5: (0.083, 0.120, 0.203, 0.276),
    3.0: (0.083, 0.120, 0.216, 0.300),
    3.5: (0.083, 0.120, 0.226, 0.318),
    4.0: (0.083, 0.120, 0.237, 0.337),
    5.0: (0.109, 0.134, 0.258, 0.375),
    6.0: (0.109, 0.134, 0.280, 0.432),
    8.0: (0.109, 0.148, 0.322, 0.500),
    10.0: (0.134, 0.165, 0.365, 0.500),
    12.0: (0.156, 0.180, 0.375, 0.500),
}
STAINLESS_CASES = [
    (nps, sch, wall)
    for nps, walls in B36_19M.items()
    for sch, wall in zip(('5S', '10S', '40S', '80S'), walls)
    if wall is not None
]
XXS = {0.125: 0.190, 0.25: 0.238, 0.375: 0.252,
       0.5: 0.294, 0.75: 0.308, 1.0: 0.358, 1.25: 0.382, 1.5: 0.400,
       2.0: 0.436, 2.5: 0.552, 3.0: 0.600, 4.0: 0.674, 5.0: 0.750,
       6.0: 0.864, 8.0: 0.875, 10.0: 1.000, 12.0: 1.000}
OD = {0.125: 0.405, 0.25: 0.540, 0.375: 0.675, 0.5: 0.840, 0.75: 1.050,
      1.0: 1.315, 1.25: 1.660, 1.5: 1.900, 2.0: 2.375, 2.5: 2.875,
      3.0: 3.500, 3.5: 4.000, 4.0: 4.500, 5.0: 5.563, 6.0: 6.625,
      8.0: 8.625, 10.0: 10.750, 12.0: 12.750}


@pytest.mark.parametrize('nps,sch,wall', STAINLESS_CASES)
def test_b36_19m_wall_od_id(nps, sch, wall):
    p = pipe_size(nps, sch)
    assert p.schedule == sch
    assert p.wall == wall
    assert p.OD == OD[nps]
    assert p.ID == pytest.approx(OD[nps] - 2 * wall, abs=1e-9)


def test_b36_19m_row_count():
    assert len(STAINLESS_CASES) == 69
    # 69 rows NPS 1/8-12 here; NPS 14-24 rows (22 more) are pinned in
    # test_pipe_tables_b36_extras.py.
    assert sum(1 for k in _TABLE if k[1] in ('5S', '10S', '40S', '80S')
               and k[0] <= 12) == 69
    assert sum(1 for k in _TABLE if k[1] == 'XXS') == 17


@pytest.mark.parametrize('nps', [0.125, 0.25, 0.375])
def test_5s_refused_below_half_inch(nps):
    with pytest.raises(KeyError, match='Schedule 5S not available'):
        pipe_size(nps, '5S')


@pytest.mark.parametrize('spelling', ['10S', '10s', 'Sch 10S', 'sch 10s',
                                      ' 10 S '])
def test_stainless_spellings(spelling):
    assert pipe_size(2, spelling).wall == 0.109
    assert pipe_size(2, spelling).schedule == '10S'


def test_stainless_differs_from_carbon_where_b36_19m_differs():
    # 40S/80S are not Sch 40/80 at these sizes.
    assert pipe_size(12, '40S').wall == 0.375
    assert pipe_size(12, 40).wall == 0.406
    assert pipe_size(10, '80S').wall == 0.500
    assert pipe_size(10, 80).wall == 0.594
    assert pipe_size(12, '80S').wall == 0.500
    assert pipe_size(12, 80).wall == 0.688


@pytest.mark.parametrize('nps,wall', sorted(XXS.items()))
def test_xxs_real_wall(nps, wall):
    p = pipe_size(nps, 'XXS')
    assert p.schedule == 'XXS'
    assert p.wall == wall
    assert p.OD == OD[nps]


def test_xxs_is_not_sch_160():
    # Before the fix 'XXS' aliased to 160 (NPS 2: 0.344, NPS 8: 0.906).
    assert pipe_size(2, 'XXS').wall != pipe_size(2, 160).wall
    assert pipe_size(8, 'XXS').wall < pipe_size(8, 160).wall


@pytest.mark.parametrize('spelling', ['XXS', 'xxs', 'Sch XXS',
                                      'double extra strong'])
def test_xxs_spellings(spelling):
    assert pipe_size(2, spelling).wall == 0.436


@pytest.mark.parametrize('nps', [3.5])
def test_xxs_refused_where_not_listed(nps):
    with pytest.raises(KeyError, match='Schedule XXS not available'):
        pipe_size(nps, 'XXS')


# B36.10M-2018 Table 2-1 (rows added in 2018, adapted from B16.11-2011):
# Sch 160 and XXS at NPS 1/8, 1/4, 3/8. Sch 80 walls for contrast.
SMALL_160 = {0.125: 0.124, 0.25: 0.145, 0.375: 0.158}
SMALL_80 = {0.125: 0.095, 0.25: 0.119, 0.375: 0.126}


@pytest.mark.parametrize('nps,wall', sorted(SMALL_160.items()))
def test_small_sch160_is_2018_wall(nps, wall):
    p = pipe_size(nps, 160)
    assert p.wall == wall
    assert p.wall != SMALL_80[nps]  # before: 1/4, 3/8 copied Sch 80
    assert p.OD == OD[nps]
    assert p.ID == pytest.approx(OD[nps] - 2 * wall, abs=1e-9)


@pytest.mark.parametrize('sch', [160, '160', 'Sch 160'])
def test_nps_eighth_sch160_spellings(sch):
    assert pipe_size('1/8', sch).wall == 0.124


def test_nps_eighth_remaining_rows_unchanged():
    assert pipe_size(0.125, 10).wall == 0.049
    assert pipe_size(0.125, 40).wall == 0.068
    assert pipe_size(0.125, 80).wall == 0.095


def test_int_schedules_unchanged():
    # Spot pins: the approved change touches no int schedule except
    # NPS 1/8-3/8 Sch 160.
    assert pipe_size(2, 40) == PipeSize(2.0, 40, 2.375, 2.067, 0.154)
    assert pipe_size(2, 'STD').wall == 0.154
    assert pipe_size(2, 'XS').wall == 0.218
    assert pipe_size(2, 160).wall == 0.344
    assert pipe_size(8, 160).wall == 0.906
    ints = [k for k in _TABLE if not isinstance(k[1], str)]
    assert all(isinstance(k[1], int) for k in ints)


def test_available_list_sorts_mixed_keys():
    with pytest.raises(KeyError) as e:
        pipe_size(2, 999)
    msg = e.value.args[0]
    assert "10, 40, 80, 160, '5S', '10S', '40S', '80S', 'STD', 'XS', 'XXS'" in msg


def test_bad_nps_message():
    with pytest.raises(KeyError, match='not in the B36.10M / B36.19M table'):
        pipe_size(7, 40)
