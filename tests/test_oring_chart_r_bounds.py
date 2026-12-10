"""Table-wide Parker ORD 5700 Chart R bound for every AS568 series.

Parker Design Chart 4-2 (static radial) and Design Chart 4-3 (face
seal) use the same groove-radius R band per series. First dash of
each series: 0xx 004, 1xx 102, 2xx 201, 3xx 309, 4xx 425. Edge-radius
literals are the ten _GROOVE_TABLE cells (axial then radial) for CS
0.070 / 0.103 / 0.139 / 0.210 / 0.275. Do not import those floats
from kenforma.oring — a production typo must not pin itself.
"""

import pytest

# Private import of _GROOVE_TABLE is allowed in a test: iterating the
# production table is the table-wide Chart R claim (a new CS row fails
# until it is mapped in _CS_SERIES).
from kenforma.oring import _GROOVE_TABLE, oring_groove_spec


# Parker ORD 5700 Chart R (in), identical in Design Chart 4-2 and 4-3.
_CHART_R_BOUNDS = {
    '0xx': (0.005, 0.015),
    '1xx': (0.005, 0.015),
    '2xx': (0.010, 0.025),
    '3xx': (0.020, 0.035),
    '4xx': (0.020, 0.035),
}

# CS (in) -> Parker Chart R series. A new _GROOVE_TABLE key must land here.
_CS_SERIES = {
    0.070: '0xx',
    0.103: '1xx',
    0.139: '2xx',
    0.210: '3xx',
    0.275: '4xx',
}

# First dash of each AS568 series in the v1 table.
_FIRST_DASH = {
    '0xx': '004',
    '1xx': '102',
    '2xx': '201',
    '3xx': '309',
    '4xx': '425',
}

# Literal pin of every _GROOVE_TABLE edge_radius cell.
# dash, seal_type, edge_radius_in
_EDGE_RADIUS_PINS = (
    ('004', 'static_axial',  0.010),
    ('004', 'static_radial', 0.010),
    ('102', 'static_axial',  0.010),
    ('102', 'static_radial', 0.015),
    ('201', 'static_axial',  0.018),
    ('201', 'static_radial', 0.020),
    ('309', 'static_axial',  0.028),
    ('309', 'static_radial', 0.030),
    ('425', 'static_axial',  0.030),
    ('425', 'static_radial', 0.035),
)

_SEAL_TYPES = ('static_axial', 'static_radial')


class TestParkerChartRBounds:
    """Every series' edge_radius sits inside Chart R, both seal types."""

    def test_every_groove_table_row_in_chart_r(self):
        assert set(_GROOVE_TABLE) == set(_CS_SERIES)
        for cs, by_type in _GROOVE_TABLE.items():
            assert set(_GROOVE_TABLE[cs]) == {'static_axial', 'static_radial'}
            lo, hi = _CHART_R_BOUNDS[_CS_SERIES[cs]]
            for seal_type in by_type:
                _depth, _width, edge_radius, _squeeze = by_type[seal_type]
                assert lo <= edge_radius <= hi

    @pytest.mark.parametrize('series', list(_CHART_R_BOUNDS))
    @pytest.mark.parametrize('seal_type', _SEAL_TYPES)
    def test_first_dash_edge_radius_in_chart_r(self, series, seal_type):
        lo, hi = _CHART_R_BOUNDS[series]
        g = oring_groove_spec(_FIRST_DASH[series], seal_type)
        assert lo <= g.edge_radius <= hi

    @pytest.mark.parametrize('dash, seal_type, edge_r', _EDGE_RADIUS_PINS)
    def test_edge_radius_literal_pin(self, dash, seal_type, edge_r):
        g = oring_groove_spec(dash, seal_type)
        assert g.edge_radius == edge_r
