"""#4218 OCC review LOW-4: the seam-grouping docstrings name the kinds the code keys.

``_surface_identity_key`` grew from cylinder / cone to every periodic or
leftover surface kind, but its docstring and ``seam_split_groups``' still
said "cylinders, cones and extruded ellipses". These pins tie the
docstring's "Keyed kinds:" list to the code, both ways, so the next kind
added without a docstring line fails here.
"""
import ast
import inspect
import re
import textwrap

from kenforma.drawing.binding import occ_attrs


def _code_kinds() -> set:
    src = textwrap.dedent(inspect.getsource(occ_attrs._surface_identity_key))
    kinds = set()
    for node in ast.walk(ast.parse(src)):
        if (isinstance(node, ast.Compare) and len(node.ops) == 1
                and isinstance(node.ops[0], ast.Eq)
                and isinstance(node.left, ast.Call)
                and isinstance(node.left.func, ast.Attribute)
                and node.left.func.attr == 'get'
                and node.left.args
                and isinstance(node.left.args[0], ast.Constant)
                and node.left.args[0].value == 'kind'
                and isinstance(node.comparators[0], ast.Constant)):
            kinds.add(node.comparators[0].value)
    return kinds


def _doc_kinds() -> set:
    doc = inspect.getdoc(occ_attrs._surface_identity_key) or ''
    m = re.search(r'Keyed kinds:(.*?)\.\s*\n\s*\n', doc, re.S)
    assert m is not None, 'docstring has no "Keyed kinds:" paragraph'
    return {k.strip() for k in m.group(1).replace('\n', ' ').split(',')
            if k.strip()}


def test_code_keys_more_than_cylinder_and_cone():
    kinds = _code_kinds()
    assert {'cylinder', 'cone', 'hyperbolic_paraboloid',
            'revolved_bspline'} <= kinds
    # Tripwire: a newly keyed kind must also be added to this count
    # and to the docstring's "Keyed kinds:" list.
    assert len(kinds) == 22, (
        f'{len(kinds)} keyed kinds, not 22: a new kind was keyed; '
        'update this count and the "Keyed kinds:" docstring list')


def test_docstring_lists_exactly_the_keyed_kinds():
    doc, code = _doc_kinds(), _code_kinds()
    assert doc - code == set(), f'docstring extras not keyed: {sorted(doc - code)}'
    assert code - doc == set(), f'keyed kinds missing from docstring: {sorted(code - doc)}'


def test_unkeyed_kinds_return_none():
    for kind in ('plane', 'torus', 'sphere', 'unknown'):
        assert occ_attrs._surface_identity_key({'kind': kind}) is None


def test_identity_key_docstring_drops_cylinder_or_cone_claim():
    doc = inspect.getdoc(occ_attrs._surface_identity_key)
    assert 'not a cylinder or a cone' not in doc
    assert 'seam_split_groups' in doc and 'axis' in doc


def test_seam_split_groups_docstring_drops_three_kind_claim():
    doc = inspect.getdoc(occ_attrs.seam_split_groups)
    assert 'cylinders, cones\nand extruded ellipses' not in doc
    assert 'cylinders, cones and extruded ellipses' not in doc.replace('\n', ' ')
    assert '_surface_identity_key' in doc
    assert 'axis' in doc
    assert 'hyperbolic-paraboloid' in doc and '#4217' in doc


def _optional_axis_kinds() -> set:
    """Keyed kinds whose branch never reads ``attrs['axis']`` directly."""
    src = textwrap.dedent(inspect.getsource(occ_attrs._surface_identity_key))
    fn = ast.parse(src).body[0]
    out = set()
    for stmt in fn.body:
        if not isinstance(stmt, ast.If):
            continue
        test = stmt.test
        if not (isinstance(test, ast.Compare)
                and isinstance(test.comparators[0], ast.Constant)):
            continue
        branch = ast.Module(body=stmt.body, type_ignores=[])
        direct = any(
            isinstance(n, ast.Subscript)
            and isinstance(n.slice, ast.Constant) and n.slice.value == 'axis'
            for n in ast.walk(branch))
        if not direct:
            out.add(test.comparators[0].value)
    return out


def test_identity_key_docstring_names_every_optional_axis_kind():
    # #4223 OCC LOW-1: seven keyed kinds read the axis with
    # ``attrs.get('axis', ())`` and hyperbolic_paraboloid has none; a
    # face of any of them without an axis is keyed but never grouped.
    kinds = _optional_axis_kinds()
    assert kinds == {
        'hyperbolic_paraboloid', 'elliptic_paraboloid', 'elliptic_cone',
        'elliptic_cylinder', 'hyperbolic_cylinder', 'parabolic_cylinder',
        'hyperbolic_cone', 'parabolic_cone',
    }, sorted(kinds)
    doc = inspect.getdoc(occ_attrs._surface_identity_key)
    m = re.search(r'Optional-axis kinds:(.*?)\.', doc, re.S)
    assert m is not None, 'docstring has no "Optional-axis kinds:" list'
    listed = {k.strip() for k in m.group(1).replace('\n', ' ').split(',')
              if k.strip()}
    assert listed | {'hyperbolic_paraboloid'} == kinds
    assert 'hyperbolic_paraboloid never carries one' in doc.replace('\n', ' ')


def test_unkeyed_wording_names_the_general_surfaces():
    # #4223 OCC LOW-2: "free-form" read oddly next to the keyed
    # extruded/revolved Bezier and B-spline kinds.
    key_doc = inspect.getdoc(occ_attrs._surface_identity_key)
    seam_doc = inspect.getdoc(occ_attrs.seam_split_groups)
    for doc in (key_doc, seam_doc):
        assert 'free-form' not in doc
        assert 'B-spline/Bezier' in doc
    for kind in ('bspline_surface', 'bezier_surface', 'loft', 'pipe',
                 'hyperboloid', 'canal'):
        assert occ_attrs._surface_identity_key({'kind': kind}) is None
