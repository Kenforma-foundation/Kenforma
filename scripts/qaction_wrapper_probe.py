"""
Find where a window's ``QAction`` children stop being ``QAction``s.

A pytest plugin for the crash in ``docs/flake-register.md`` §1. It needs
**no crash**: it reports the defect from a run that finishes green, and
hits within a run or two of::

    QT_QPA_PLATFORM=offscreen PYTHONPATH=scripts \
        pytest tests -k "ui_" -q -s -p qaction_wrapper_probe

After every test it walks every live ``KenformaMainWindow`` and asks
each object ``findChildren(QAction)`` returned what class it thinks it
is. A "QAction" that reports ``QTextDocument`` is the defect.

What it answers, and why each question is here
----------------------------------------------
Asking the bad object what it is does **not** tell you what went wrong,
because both stories produce the same answer:

A. the window's child list holds a dangling pointer — memory freed
   without ``~QObject`` unlinking it, which is heap corruption;
B. a ``QAction`` died, its address was reused by an unrelated
   ``QObject``, and sip still has the dead action's **wrapper**
   registered for that address, so a live object comes back wearing a
   ``QAction`` wrapper. Nothing is corrupt; the address book is stale.

So it asks three questions the two stories answer differently.

* **Which filter finds it.** ``findChildren`` converts each child with
  sip and type-checks on the **Python** side, so under B the address
  answers to ``findChildren(QAction)`` and *not* to
  ``findChildren(<its real class>)``. Under A it would be the other way
  round. This is the question that settles it.
* **Which window attribute holds it**, if any — the window keeps named
  references to the actions it cares about.
* **What the address last held while it was healthy.** This turns
  "index 12 went wrong" into the name of the action that used to be
  there, and the test it was last seen in — which is how the culprit
  was identified as the Named faces dock's ``toggleViewAction()``.
"""
from __future__ import annotations

_BROKEN = []
#: address -> (text, objectName, which test it was last healthy in).
#: A bad address is looked up here, which turns "index 12 went wrong"
#: into the name of the action that used to be there.
_SEEN = {}
#: Stop after this many bad tests so the log stays readable.
_MAX = 3


def _live_windows():
    try:
        from PyQt6.QtWidgets import QApplication
    except ImportError:
        return []
    app = QApplication.instance()
    if app is None:
        return []
    return [w for w in app.allWidgets()
            if type(w).__name__ == 'KenformaMainWindow']


def _describe(obj):
    from PyQt6 import sip
    bits = []
    try:
        bits.append(f'addr=0x{sip.unwrapinstance(obj):x}')
    except (RuntimeError, TypeError):
        bits.append('addr=?')
    try:
        bits.append(f'isdeleted={sip.isdeleted(obj)}')
    except (RuntimeError, TypeError):
        bits.append('isdeleted=?')
    bits.append(f'pytype={type(obj).__name__}')
    try:
        bits.append(f'metaObject={obj.metaObject().className()}')
    except (RuntimeError, TypeError) as exc:
        bits.append(f'metaObject raised {exc!r}')
    return ' '.join(bits)


def _bad_children(window, nodeid=''):
    from PyQt6.QtGui import QAction
    bad = []
    try:
        kids = window.findChildren(QAction)
    except (RuntimeError, TypeError) as exc:
        return [(-1, f'findChildren itself raised {exc!r}')]
    for i, obj in enumerate(kids):
        try:
            name = obj.metaObject().className()
        except (RuntimeError, TypeError):
            bad.append((i, _describe(obj)))
            continue
        if name not in ('QAction', 'QWidgetAction'):
            bad.append((i, _describe(obj)))
            continue
        # Healthy: remember what lives here, so that if this address
        # goes bad later the log can say what it used to be.
        addr = _address(obj)
        if addr is not None:
            try:
                _SEEN[addr] = (obj.text(), obj.objectName(), nodeid)
            except (RuntimeError, TypeError):
                pass
    return bad


def _address(obj):
    from PyQt6 import sip
    try:
        return sip.unwrapinstance(obj)
    except (RuntimeError, TypeError):
        return None


def _class_named(name):
    from PyQt6 import QtCore, QtGui, QtWidgets
    for module in (QtWidgets, QtGui, QtCore):
        klass = getattr(module, name, None)
        if klass is not None:
            return klass
    return None


def _which_filter_finds_it(window, addr, reported):
    """Does ``findChildren`` filter on the C++ type or the wrapper type?

    This is what separates the two stories, and asking the same object
    what it is does **not** separate them — ``findChildren(QObject)``
    hands back the very same wrapper, so of course it agrees with
    itself.

    Ask instead which *filter* the address answers to.

    * If ``findChildren(<reported class>)`` finds it and
      ``findChildren(QAction)`` does not, the filter is the C++
      metaObject and the child list is handing out something that is
      genuinely a live object of another class.
    * If it is the other way round — QAction finds it, its real class
      does not — the filter is the **Python wrapper type**, so sip is
      holding a dead QAction's wrapper for an address that has been
      reused, and nothing is corrupt.
    """
    from PyQt6.QtGui import QAction
    out = {}
    klass = _class_named(reported)
    for label, k in (('QAction', QAction), (reported, klass)):
        if k is None:
            out[label] = 'no such class'
            continue
        try:
            out[label] = any(_address(o) == addr
                             for o in window.findChildren(k))
        except (RuntimeError, TypeError) as exc:
            out[label] = f'raised {exc!r}'
    return out


def _which_action_was_it(window, addr):
    """The window keeps named references to the actions it cares about.

    If one of them is at ``addr``, that names the dead action outright
    rather than leaving it to be inferred from an index.
    """
    named = []
    for attr in dir(window):
        if not attr.endswith('_action') and not attr.endswith('_actions'):
            continue
        try:
            value = getattr(window, attr)
        except (AttributeError, RuntimeError):
            continue
        for candidate in (value if isinstance(value, (list, tuple))
                          else [value]):
            if _address(candidate) == addr:
                named.append(attr)
    return named


def obj_at(window, addr):
    """The object ``findChildren`` hands back for ``addr``, or None."""
    from PyQt6.QtGui import QAction
    for candidate in window.findChildren(QAction):
        if _address(candidate) == addr:
            return candidate
    return None


def _menu_note(menu):
    """What can be said about a holding menu **without touching it**.

    Only `sip.isdeleted` and the referrers of the wrapper. An earlier
    version asked for ``title()`` and ``parent()`` and segfaulted on
    exactly the objects it was built to report: a holder can be as
    stale as the action it holds, and a stale ``QWidget``-family
    wrapper cannot be asked anything at all — not its title, not its
    parent, not even its class.
    """
    from PyQt6 import sip
    bits = []
    try:
        bits.append('deleted' if sip.isdeleted(menu) else 'live')
    except (RuntimeError, TypeError):
        bits.append('deleted=?')
    try:
        bits.append(f'addr=0x{sip.unwrapinstance(menu):x}')
    except (RuntimeError, TypeError):
        bits.append('addr=?')
    import gc
    holders = {type(r).__name__ for r in gc.get_referrers(menu)}
    bits.append(f'held by {sorted(holders)[:4]}')
    return ' '.join(bits)


def _who_still_holds(obj):
    """What is keeping the stale wrapper alive.

    A wrapper can only go stale if it is still alive when its C++
    object dies, so whatever holds it is the thing to change. Reported
    as short reprs of the *referrers* rather than a graph: the useful
    answer is almost always a frame, a dict of a known object, or a
    container this seat owns.
    """
    import gc
    if obj is None:
        return ['(the address is no longer reachable this way)']
    out = []
    for ref in gc.get_referrers(obj):
        kind = type(ref).__name__
        try:
            if isinstance(ref, dict):
                keys = [k for k, v in ref.items() if v is obj]
                out.append(f'dict with keys {keys[:4]}')
            elif isinstance(ref, (list, tuple, set)):
                out.append(f'{kind} of {len(ref)}')
            elif kind == 'frame':
                out.append(f'frame {ref.f_code.co_name} '
                           f'({ref.f_code.co_filename.split("/")[-1]}'
                           f':{ref.f_lineno})')
            elif kind in ('QMenu', 'QMenuBar', 'QToolBar'):
                out.append(f'{kind} {_menu_note(ref)}')
            else:
                out.append(kind)
        except Exception as exc:                    # noqa: BLE001
            out.append(f'{kind} (repr raised {exc!r})')
    return out or ['nothing — only the probe\'s own reference']


def _name_of(ref):
    """A stable name for a referrer, or None if it is only a container.

    Containers — plain dicts, lists, tuples — are the links in the
    chain rather than its end. Anything with a module name, a
    qualified name, or a code object is somewhere a reader can go and
    look, which is what makes it worth stopping at.
    """
    kind = type(ref).__name__
    if kind == 'module':
        return f'module {getattr(ref, "__name__", "?")}'
    if kind == 'frame':
        code = ref.f_code
        return (f'frame {code.co_name} '
                f'({code.co_filename}:{ref.f_lineno})')
    if kind in ('function', 'method'):
        return f'{kind} {getattr(ref, "__qualname__", "?")}'
    if kind in ('dict', 'list', 'tuple', 'set', 'cell', 'deque'):
        return None
    module = getattr(type(ref), '__module__', '')
    # Every Qt object — a PyQt6 class or one of this application's
    # widgets — is a link in this chain, not its end. "Held by a
    # QMenu" and "held by a KenformaMainWindow" are both answers to
    # the wrong question: the useful one is what holds *the window*,
    # which is where a person can go and change something.
    try:
        from PyQt6.QtCore import QObject
        if isinstance(ref, QObject):
            return None
    except (ImportError, RuntimeError, TypeError):   # pragma: no cover
        pass
    if kind == 'type':
        return f'class {getattr(ref, "__qualname__", kind)} '\
               f'({getattr(ref, "__module__", "?")})'
    return f'{kind} from {module}' if module else kind


def _chain_to_named(obj, *, depth=8, width=6):
    """Walk ``gc.get_referrers`` up until something has a name.

    The question this answers: *what, that a person could go and edit,
    is keeping the dead wrapper alive?* A chain that ends in a module
    global or a class attribute inside ``kenforma/`` is an application
    defect — a registry that never forgets. One that ends in a pytest
    frame or fixture cache is test infrastructure, and a different
    problem with a different owner.

    Breadth-limited on purpose: the referrer graph of a Qt object is
    wide, and the first named thing on any path is the useful answer,
    not an exhaustive listing.
    """
    import gc
    seen = {id(obj)}
    frontier = [(obj, [])]
    out = []
    for _ in range(depth):
        nxt = []
        for node, path in frontier:
            for ref in gc.get_referrers(node)[:width]:
                if id(ref) in seen:
                    continue
                seen.add(id(ref))
                name = _name_of(ref)
                step = path + [type(ref).__name__]
                if name is not None:
                    out.append(' -> '.join(step[:-1] + [name]))
                    if len(out) >= 4:
                        return out
                else:
                    nxt.append((ref, step))
        if not nxt:
            break
        frontier = nxt
    return out or ['(no named referrer within reach)']


def pytest_runtest_teardown(item):
    if len(_BROKEN) >= _MAX:
        return
    for window in _live_windows():
        try:
            bad = _bad_children(window, item.nodeid)
        except Exception as exc:                    # noqa: BLE001
            bad = [(-2, f'probe raised {exc!r}')]
        if bad:
            _BROKEN.append((item.nodeid, bad))
            print(f'\n*** QACTION PROBE: {len(bad)} bad after {item.nodeid}')
            for idx, what in bad:
                print(f'      [{idx}] {what}')
                addr = None
                for piece in what.split():
                    if piece.startswith('addr=0x'):
                        addr = int(piece[5:], 16)
                if addr is None:
                    continue
                reported = what.split('metaObject=')[-1].split()[0] \
                    if 'metaObject=' in what else ''
                if reported:
                    which = _which_filter_finds_it(window, addr, reported)
                    print(f'          found by filter: {which}')
                named = _which_action_was_it(window, addr)
                print(f'          window attributes at it: {named or "none"}')
                was = _SEEN.get(addr)
                print(f'          this address last held: {was or "never seen healthy"}')
                stale = obj_at(window, addr)
                for line in _who_still_holds(stale):
                    print(f'          held by: {line}')
                for line in _chain_to_named(stale):
                    print(f'          up to: {line}')
            return


def pytest_sessionfinish(session, exitstatus):
    if not _BROKEN:
        print('\n*** QACTION PROBE: nothing bad seen this run')
    else:
        print(f'\n*** QACTION PROBE: first bad test was {_BROKEN[0][0]}')
