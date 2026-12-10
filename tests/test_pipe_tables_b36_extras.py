"""Pins for the kenforma.pipe extras Andrew approved 2026-11-28 08:44 CT:
STD/XS walls at NPS 10-12, NPS 14-24 sizes, the small-size Sch 10 rows,
and 'schedule 40' parsing.

Every expected value is ASME B36.10M-2018 / B36.19M-2018 Table 2.1, inches,
as cross-read from the secondary charts named in the brief. Rows the
standard does not list (NPS 22 Sch 40/40S/80S, XXS from NPS 14) are
pinned as refusals here.
"""
import pytest

from kenforma.pipe import pipe_size, _TABLE

# ── B36.10M NPS 14-24 int schedules -> wall, inches ─────────────────────────
LARGE = {
    14: {10: 0.250, 20: 0.312, 30: 0.375, 40: 0.438, 60: 0.594, 80: 0.750,
         100: 0.938, 120: 1.094, 140: 1.250, 160: 1.406},
    16: {10: 0.250, 20: 0.312, 30: 0.375, 40: 0.500, 60: 0.656, 80: 0.844,
         100: 1.031, 120: 1.219, 140: 1.438, 160: 1.594},
    18: {10: 0.250, 20: 0.312, 30: 0.438, 40: 0.562, 60: 0.750, 80: 0.938,
         100: 1.156, 120: 1.375, 140: 1.562, 160: 1.781},
    20: {10: 0.250, 20: 0.375, 30: 0.500, 40: 0.594, 60: 0.812, 80: 1.031,
         100: 1.281, 120: 1.500, 140: 1.750, 160: 1.969},
    22: {10: 0.250, 20: 0.375, 30: 0.500, 60: 0.875, 80: 1.125,
         100: 1.375, 120: 1.625, 140: 1.875, 160: 2.125},
    24: {10: 0.250, 20: 0.375, 30: 0.562, 40: 0.688, 60: 0.969,
         80: 1.219, 100: 1.531, 120: 1.812, 140: 2.062, 160: 2.344},
}
LARGE_CASES = [(n, s, w) for n, row in LARGE.items() for s, w in row.items()]

# ── B36.19M NPS 14-24 stainless -> wall, inches ─────────────────────────────
LARGE_S = {
    14: (0.156, 0.188, 0.375, 0.500),
    16: (0.165, 0.188, 0.375, 0.500),
    18: (0.165, 0.188, 0.375, 0.500),
    20: (0.188, 0.218, 0.375, 0.500),
    22: (0.188, 0.218, None, None),
    24: (0.218, 0.250, 0.375, 0.500),
}
LARGE_S_CASES = [(n, s, w) for n, ws in LARGE_S.items()
                 for s, w in zip(('5S', '10S', '40S', '80S'), ws)
                 if w is not None]

# ── STD / XS identification walls, inches ───────────────────────────────────
STD = {0.125: 0.068, 0.25: 0.088, 0.375: 0.091, 0.5: 0.109, 0.75: 0.113,
       1: 0.133, 1.25: 0.140, 1.5: 0.145, 2: 0.154, 2.5: 0.203, 3: 0.216,
       3.5: 0.226, 4: 0.237, 5: 0.258, 6: 0.280, 8: 0.322, 10: 0.365,
       12: 0.375, 14: 0.375, 16: 0.375, 18: 0.375, 20: 0.375, 22: 0.375,
       24: 0.375}
XS = {0.125: 0.095, 0.25: 0.119, 0.375: 0.126, 0.5: 0.147, 0.75: 0.154,
      1: 0.179, 1.25: 0.191, 1.5: 0.200, 2: 0.218, 2.5: 0.276, 3: 0.300,
      3.5: 0.318, 4: 0.337, 5: 0.375, 6: 0.432, 8: 0.500, 10: 0.500,
      12: 0.500, 14: 0.500, 16: 0.500, 18: 0.500, 20: 0.500, 22: 0.500,
      24: 0.500}

# ── B36.10M Sch 10, NPS 1/8-12 (checked, unchanged) ─────────────────────────
SCH10_SMALL = {0.125: 0.049, 0.25: 0.065, 0.375: 0.065, 0.5: 0.083,
               0.75: 0.083, 1: 0.109, 1.25: 0.109, 1.5: 0.109, 2: 0.109,
               2.5: 0.120, 3: 0.120, 3.5: 0.120, 4: 0.120, 5: 0.134,
               6: 0.134, 8: 0.148, 10: 0.165, 12: 0.180}


@pytest.mark.parametrize('nps,sch,wall', LARGE_CASES)
def test_large_b36_10m_rows(nps, sch, wall):
    p = pipe_size(nps, sch)
    assert (p.nominal, p.schedule, p.wall) == (float(nps), sch, wall)
    assert p.OD == float(nps)
    assert p.ID == pytest.approx(nps - 2 * wall, abs=1e-9)


@pytest.mark.parametrize('nps,sch,wall', LARGE_S_CASES)
def test_large_b36_19m_rows(nps, sch, wall):
    p = pipe_size(nps, sch)
    assert (p.schedule, p.wall, p.OD) == (sch, wall, float(nps))


def test_large_row_counts():
    assert len(LARGE_CASES) == 59
    assert len(LARGE_S_CASES) == 22
    big = [k for k in _TABLE if k[0] >= 14]
    assert len(big) == 59 + 22 + 6 + 6   # + STD x6, XS x6


@pytest.mark.parametrize('nps,wall', sorted(STD.items()))
def test_std_wall(nps, wall):
    p = pipe_size(nps, 'STD')
    assert (p.schedule, p.wall) == ('STD', wall)


@pytest.mark.parametrize('nps,wall', sorted(XS.items()))
def test_xs_wall(nps, wall):
    p = pipe_size(nps, 'XS')
    assert (p.schedule, p.wall) == ('XS', wall)


def test_std_xs_fixed_at_nps_10_12():
    # Before: STD/XS aliased Sch 40/80 (10 XS 0.594, 12 STD 0.406, 12 XS
    # 0.688). B36.10M: STD 0.375 from NPS 12, XS 0.500 from NPS 10.
    assert pipe_size(10, 'XS').wall == 0.500
    assert pipe_size(10, 80).wall == 0.594
    assert pipe_size(12, 'STD').wall == 0.375
    assert pipe_size(12, 40).wall == 0.406
    assert pipe_size(12, 'XS').wall == 0.500
    assert pipe_size(12, 80).wall == 0.688
    assert pipe_size(10, 'STD').wall == pipe_size(10, 40).wall == 0.365


@pytest.mark.parametrize('spelling,key', [
    ('STD', 'STD'), ('std', 'STD'), ('standard', 'STD'), ('Sch STD', 'STD'),
    ('XS', 'XS'), ('xs', 'XS'), ('extra strong', 'XS'),
    ('extra-strong', 'XS')])
def test_std_xs_spellings(spelling, key):
    assert pipe_size(12, spelling).schedule == key


@pytest.mark.parametrize('nps,wall', sorted(SCH10_SMALL.items()))
def test_small_sch10_rows(nps, wall):
    assert pipe_size(nps, 10).wall == wall


@pytest.mark.parametrize('spelling,sch,wall', [
    ('schedule 40', 40, 0.154), ('Schedule 80', 80, 0.218),
    ('SCHEDULE 160', 160, 0.344), ('schedule 10S', '10S', 0.109),
    ('Schedule XXS', 'XXS', 0.436), ('schedule std', 'STD', 0.154),
    ('sch 40', 40, 0.154), ('Sch 40', 40, 0.154)])
def test_schedule_word_parses(spelling, sch, wall):
    p = pipe_size(2, spelling)
    assert (p.schedule, p.wall) == (sch, wall)


@pytest.mark.parametrize('nps,sch', [
    (22, 40), (22, '40S'), (22, '80S'),
    (14, 'XXS'), (24, 'XXS')])
def test_unlisted_large_rows_refused(nps, sch):
    assert (float(nps), sch) not in _TABLE
    with pytest.raises(KeyError, match=f'Schedule {sch} not available'):
        pipe_size(nps, sch)


def test_large_nps_accepted_as_string():
    assert pipe_size('24 in', 40).wall == 0.688
    assert pipe_size('16"', 'XS').OD == 16.0


def test_tie_broken_large_rows_ship():
    # Lead 2 ruling 2026-11-28: ship once a tie-breaking source agrees.
    assert pipe_size(14, 'XS').wall == 0.500
    assert [pipe_size(n, 10).wall for n in (14, 16, 18, 20, 22, 24)] == [
        0.250] * 6
    assert pipe_size(14, 10).wall != pipe_size(14, '10S').wall
