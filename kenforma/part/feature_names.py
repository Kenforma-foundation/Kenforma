"""Occurrence identity for features that share a name.

Three tables used to key a feature by its name, so a later feature
with the same name replaced the earlier one:

* the face registry (``Rib.top`` registered once, not once per Rib),
* ``Part._feature_index``,
* the STEP evaluator's pattern and mirror seed cache.

The key is the feature's position in the ordered ``_features`` list.
Public face names stay ``{name}.{role}`` for the first feature with
that name — the names every unique-name part already has, and the
names the first of a repeated name already published. A later
feature with the same name publishes
``{name}.occ_{k}.{role}``, where ``k`` is its 1-based rank among
features of that name that publish faces (every kind except
``sketch``; a sketch has no faces, so it does not take a slot).
``occ_`` is a path segment of the same shape as the existing
``instance_`` and ``side_`` segments, so a patterned copy reads
``Pat.instance_1.Rib.occ_2.top``.

A name that occurs once resolves exactly as it always has. A
repeated bare name is two different lookups:

* Building (``.get``, a face selector, a sketch argument) never
  raises. ``Rib.top`` is the first occurrence, because that
  occurrence keeps the legacy face names. ``Rib.occ_N`` is
  occurrence N. ``pattern`` / ``mirror`` / a boolean still bind the
  occurrence stored on ``children`` when that name is repeated.
* An explicit lookup — ``rollback_to('Rib')``, ``get_feature``,
  ``index['Rib']`` — raises :class:`AmbiguousFeatureName`. Guessing
  the last feature was the wrong one, and guessing the first one
  on a call the author wrote by hand is the same mistake.

Iterating the index yields positions (``list(index) == [0, 1]``),
not feature names.
"""

from __future__ import annotations

import copy
import re
import warnings
from typing import Optional

# Re-export so UI and solver do not import the private ``_hole`` module.
# The tuple is defined once, on that module.
from kenforma.part._hole import (
    DERIVED_FEATURE_SUFFIXES as DERIVED_FEATURE_SUFFIXES,
    derived_companion_names as derived_companion_names,
)


class FeatureNameError(ValueError):
    """The suppress string form refused a name.

    An unknown name, a suppress that runs before the feature exists,
    and a duplicate bare name are not ambiguity. A duplicate is
    raised from :class:`AmbiguousFeatureName`, and ``str`` of this
    error is :func:`ambiguous_name_message`.
    """


class AmbiguousFeatureName(LookupError, ValueError):
    """``name`` matches more than one feature.

    A ``ValueError`` as well as a ``LookupError``, so an existing
    ``except ValueError`` around ``rollback_to`` still catches it.
    Raised only for an explicit lookup (``rollback_to('Rib')``,
    ``get_feature``, ``index['Rib']``). A ``.kenforma`` file that
    calls ``rollback_to('Rib')`` when more than one feature is named
    Rib now errors; pass the feature node or its index in
    ``_features``. Soft lookups used while building do not raise.

    Attributes
    ----------
    name : str
    occurrences : list[tuple[int, object]]
        ``(position, feature)`` in feature-list order.
    """

    def __init__(self, name: str, occurrences: list, features=None) -> None:
        self.name = name
        self.occurrences = list(occurrences)
        # Stems that ``get_feature`` and ``rollback_to`` accept, with
        # the feature kind, so a sketch and an extrude never both
        # print as ``'Base'``.
        self.suggestions = (
            names_that_resolve(features, self.occurrences)
            if features is not None else []
        )
        shown = ', '.join(self.suggestions) if self.suggestions else (
            _join_features(self.occurrences, features)
        )
        super().__init__(
            f"Feature name {name!r} is ambiguous: {shown}. "
            f"Look the feature up by one of these names."
        )


class DuplicateFeatureNameWarning(UserWarning):
    """A part has two features with the same name.

    Raised as a warning, never an exception. Duplicate names stay
    legal; the warning names every feature that carries the name
    and its position in the feature list.
    """


_OCC_SEGMENT = re.compile(r'^occ_[1-9]\d*$')


def counts_toward_face_stem(node) -> bool:
    """Whether ``node`` takes a rank in :func:`assign_face_stems`.

    Sketches publish no faces, so a sketch does not consume an
    occurrence slot. An extrude named ``Base`` that follows a sketch
    also named ``Base`` keeps the faces ``Base.top``, ``Base.bottom``
    and ``Base.side_*`` — the names a file already uses — rather than
    ``Base.occ_2.*``.

    Every other kind counts, including a suppressed feature: the
    stem is that feature's place among face-publishing features,
    not "the nth one that builds". Unique-name parts have no
    ``occ_`` segment either way, so their face identifiers stay
    the strings they were.
    """
    return getattr(node, 'kind', None) not in ('sketch', 'derived_sketch')


def _node_name(node) -> str:
    name = getattr(node, 'name', '')
    return name if isinstance(name, str) else ''


def stem_for_rank(name: str, rank: int) -> str:
    """``name`` for rank 1, ``name.occ_k`` for a later rank."""
    return name if rank == 1 else f'{name}.occ_{rank}'


def ranked_face_stems(features):
    """``(feature, stem)`` for every feature that takes a face rank.

    Order is list order. Rank is 1-based among features
    :func:`counts_toward_face_stem` accepts that share a name.
    """
    ranks: dict[str, int] = {}
    for feat in features or ():
        if not counts_toward_face_stem(feat):
            continue
        name = _node_name(feat)
        ranks[name] = ranks.get(name, 0) + 1
        yield feat, stem_for_rank(name, ranks[name])


def names_that_resolve(features, only=None) -> list:
    """Labels a caller can pass back to ``get_feature`` or ``rollback_to``.

    Each label is ``'Rib' (extrude)`` or ``'Rib.occ_2' (extrude)``:
    the stem :func:`feature_for_stem` accepts, then the feature kind.
    ``only`` restricts the list to those features (an ambiguity).
    Without it, every ranked face stem is listed (a not-found hint).
    Sketches publish no stem, so they are not suggested.
    """
    wanted = None
    if only is not None:
        wanted = set()
        for item in only:
            feat = item[1] if isinstance(item, tuple) else item
            wanted.add(id(feat))
    labels = []
    for feat, stem in ranked_face_stems(features):
        if wanted is not None and id(feat) not in wanted:
            continue
        kind = getattr(feat, 'kind', None) or 'feature'
        labels.append(f'{stem!r} ({kind})')
    return labels


def feature_for_stem(features, stem: str):
    """The feature whose public face stem is ``stem``, or ``None``.

    ``Rib`` is the first ranked feature named Rib. ``Rib.occ_2`` is
    the second. This is the build-path reading of a face selector.
    """
    if not isinstance(stem, str) or not stem:
        return None
    for feat, ranked in ranked_face_stems(features):
        if ranked == stem:
            return feat
    return None


def split_selector(selector) -> tuple[str, str]:
    """``(stem, rest)`` of a face selector.

    ``Rib.top`` is ``('Rib', 'top')``, the same split as
    ``str.partition('.')``. ``Rib.occ_2.top`` is
    ``('Rib.occ_2', 'top')``: the occurrence segment belongs to the
    feature. ``Pat.instance_1.Rib.top`` stays
    ``('Pat', 'instance_1.Rib.top')`` — a pattern prefix is not an
    ``occ_`` stem, so a unique-name patterned selector splits the
    way ``partition`` always has.
    """
    text = '' if selector is None else str(selector)
    head, dot, tail = text.partition('.')
    if not dot:
        return text, ''
    segment, seg_dot, rest = tail.partition('.')
    if _OCC_SEGMENT.match(segment):
        return f'{head}.{segment}', (rest if seg_dot else '')
    return head, tail


def _get_sketch_map(part, features, index) -> dict:
    """Return ``name -> first sketch node``, cached across unpinned appends."""
    token = getattr(part, '_pinned_tree_token', None)
    cached = getattr(part, '_cached_sketch_map', None)
    if token is not None:
        if cached is not None and cached[0] == ('pin', token):
            return cached[1]
        smap: dict = {}
        for feat in features:
            if getattr(feat, 'kind', None) in ('sketch', 'derived_sketch'):
                fname = getattr(feat, 'name', None)
                if fname not in smap:
                    smap[fname] = feat
        try:
            part._cached_sketch_map = (('pin', token), smap)
        except AttributeError:
            pass
        return smap
    n = len(features)
    rev = getattr(index, '_mutation_rev', 0)
    if (cached is not None and cached[0] == 'live'
            and cached[1] == id(features) and cached[2] == rev):
        prev_len, prev_first, prev_last, smap = (
            cached[3], cached[4], cached[5], cached[6],
        )
        if n == prev_len and (
            n == 0 or (features[0] is prev_first and features[-1] is prev_last)
        ):
            return smap
        if n > prev_len and (
            prev_len == 0
            or (features[0] is prev_first and features[prev_len - 1] is prev_last)
        ):
            for feat in features[prev_len:]:
                if getattr(feat, 'kind', None) in ('sketch', 'derived_sketch'):
                    fname = getattr(feat, 'name', None)
                    if fname not in smap:
                        smap[fname] = feat
            try:
                part._cached_sketch_map = (
                    'live', id(features), rev, n, features[0], features[-1], smap,
                )
            except AttributeError:
                pass
            return smap
    smap = {}
    for feat in features:
        if getattr(feat, 'kind', None) in ('sketch', 'derived_sketch'):
            fname = getattr(feat, 'name', None)
            if fname not in smap:
                smap[fname] = feat
    try:
        part._cached_sketch_map = (
            'live', id(features), rev, n,
            features[0] if n else None, features[-1] if n else None, smap,
        )
    except AttributeError:
        pass
    return smap


def _get_stem_map(part, features, index) -> dict:
    """Return ``stem -> feature node``, cached across unpinned appends."""
    token = getattr(part, '_pinned_tree_token', None)
    cached = getattr(part, '_cached_stem_map', None)
    if token is not None:
        if cached is not None and cached[0] == ('pin', token):
            return cached[1]
        fmap = {ranked: feat for feat, ranked in ranked_face_stems(features)}
        try:
            part._cached_stem_map = (('pin', token), fmap)
        except AttributeError:
            pass
        return fmap
    n = len(features)
    rev = getattr(index, '_mutation_rev', 0)
    if (cached is not None and cached[0] == 'live'
            and cached[1] == id(features) and cached[2] == rev):
        prev_len, prev_first, prev_last, fmap, ranks = (
            cached[3], cached[4], cached[5], cached[6], cached[7],
        )
        if n == prev_len and (
            n == 0 or (features[0] is prev_first and features[-1] is prev_last)
        ):
            return fmap
        if n > prev_len and (
            prev_len == 0
            or (features[0] is prev_first and features[prev_len - 1] is prev_last)
        ):
            for feat in features[prev_len:]:
                if not counts_toward_face_stem(feat):
                    continue
                fname = _node_name(feat)
                ranks[fname] = ranks.get(fname, 0) + 1
                fmap[stem_for_rank(fname, ranks[fname])] = feat
            try:
                part._cached_stem_map = (
                    'live', id(features), rev, n,
                    features[0], features[-1], fmap, ranks,
                )
            except AttributeError:
                pass
            return fmap
    fmap = {}
    ranks: dict[str, int] = {}
    for feat in features:
        if not counts_toward_face_stem(feat):
            continue
        fname = _node_name(feat)
        ranks[fname] = ranks.get(fname, 0) + 1
        fmap[stem_for_rank(fname, ranks[fname])] = feat
    try:
        part._cached_stem_map = (
            'live', id(features), rev, n,
            features[0] if n else None, features[-1] if n else None, fmap, ranks,
        )
    except AttributeError:
        pass
    return fmap


def lookup_sketch(part, name):
    """The sketch named ``name``. Never raises.

    Sketches are resolved by kind, so an extrude that reuses the
    sketch's name does not hide it. The first sketch with that name
    wins when more than one exists. A plain dict index keeps
    ``.get``: propagator tests map the sketch name straight to the
    node.
    """
    if name is None or name == '':
        return None
    index = getattr(part, '_feature_index', None)
    features = getattr(part, '_features', None)
    if isinstance(index, OccurrenceFeatureIndex) and features is not None:
        return _get_sketch_map(part, features, index).get(name)
    if index is None:
        return None
    try:
        return index.get(name)
    except Exception:
        return None


def lookup_face_source(part, stem):
    """Feature a face selector names. Never raises.

    On an :class:`OccurrenceFeatureIndex` this is
    :func:`feature_for_stem`: the bare name is the first occurrence,
    ``Name.occ_N`` is occurrence N. A plain dict index (propagator
    and drawing unit tests) keeps ``.get``, which is last-wins and
    does not know about ``occ_``.
    """
    if not isinstance(stem, str) or not stem:
        return None
    index = getattr(part, '_feature_index', None)
    features = getattr(part, '_features', None)
    if isinstance(index, OccurrenceFeatureIndex) and features is not None:
        found = _get_stem_map(part, features, index).get(stem)
        if found is not None:
            return found
        overrides = getattr(index, '_overrides', None) or {}
        if stem in overrides:
            return overrides[stem]
        return None
    if index is None:
        return None
    try:
        return index.get(stem)
    except Exception:
        return None


def face_stem(node) -> str:
    """Public face-name stem for this feature occurrence.

    The first feature with a given name keeps the bare name, so
    ``Rib.top`` is unchanged. A later one was given
    ``{name}.occ_{k}`` by :func:`assign_face_stems`. A node that
    has not been stamped — a propagator unit test, a feature that
    is the only one with its name — uses ``node.name``.
    """
    stem = getattr(node, '_face_stem', None)
    if isinstance(stem, str) and stem:
        return stem
    name = getattr(node, 'name', '')
    return name if isinstance(name, str) else ''


def ambiguous_name_message(exc: AmbiguousFeatureName) -> str:
    """Name each occurrence, ``'Rib' (extrude)`` then ``'Rib.occ_2'``.

    For a caller outside the kernel (a tool, a hole callout) that
    has to turn :class:`AmbiguousFeatureName` into a sentence the
    author can act on. Every quoted stem is a name ``get_feature``
    accepts. The kind is in the label so two features never print
    as the same bare name.
    """
    labels = list(getattr(exc, 'suggestions', None) or [])
    if not labels:
        for _index, feature in exc.occurrences:
            stem = face_stem(feature) or _node_name(feature)
            kind = getattr(feature, 'kind', None) or 'feature'
            labels.append(f'{stem!r} ({kind})')
    shown = ', '.join(labels)
    return (
        f"Feature name {exc.name!r} is ambiguous. "
        f"Name the occurrence: {shown}."
    )


def assign_face_stems(part) -> None:
    """Stamp ``_face_stem`` on every ranked feature, in list order.

    Rank 1 keeps the bare name. Rank ``k`` (k ≥ 2) gets
    ``{name}.occ_{k}``. Which features take a rank is
    :func:`counts_toward_face_stem`. A part whose names are all
    unique stamps every stem equal to the name, so every face
    identifier stays the string it was.
    """
    features = getattr(part, '_features', None) or ()
    stems = {id(feat): stem for feat, stem in ranked_face_stems(features)}
    for feat in features:
        stem = stems.get(id(feat))
        if stem is None:
            continue
        try:
            feat._face_stem = stem
        except Exception:
            # A stand-in that rejects new attributes keeps ``node.name``
            # via :func:`face_stem`. Unique-name tests use real nodes
            # or SimpleNamespace, both of which accept the attribute,
            # and on those the stem equals the name.
            pass


def identifiers_for_stem(identifiers, stem: str) -> list:
    """Face ids that belong to the occurrence whose stem is ``stem``.

    ``Rib`` must not collect ``Rib.occ_2.top``. The first
    occurrence's prefix is ``Rib.``, and the later occurrence's
    ids start with that too. A stem that already contains
    ``.occ_`` is exact. On a part with no repeated names no
    identifier has an ``occ_`` segment, so this is the prefix
    match the registry has always used.
    """
    prefix = stem + '.'
    bare = '.occ_' not in stem
    out = []
    for ident in identifiers:
        if not isinstance(ident, str):
            continue
        if ident != stem and not ident.startswith(prefix):
            continue
        if bare and ident.startswith(prefix):
            segment = ident[len(prefix):].split('.', 1)[0]
            if _OCC_SEGMENT.match(segment):
                continue
        out.append(ident)
    return out


class OccurrenceFeatureIndex(dict):
    """``position → feature``, with unique-name lookup preserved.

    Integer keys are positions in ``_features``. ``keys()``,
    ``items()``, ``values()``, ``__iter__`` and ``len`` yield those
    positions only (``list(index) == [0, 1]``). A name is not a key:
    ``'S0' in index`` can be true while ``'S0' in index.keys()`` is
    false, and the same is true of ``'Rib.occ_2'``. Nothing in the
    kernel iterates the index by name.

    A unique name still resolves: ``index['Boss1']`` and
    ``index.get('Boss1')`` return that feature. A sketch does not
    count. ``get_feature('Base')`` is the extrude when a sketch
    shares that name; :func:`lookup_sketch` is the sketch.

    ``index['Rib']`` on a repeated name raises
    :class:`AmbiguousFeatureName`. ``index.get`` does not: a bare
    name returns the first non-sketch occurrence, and ``Rib.occ_2``
    returns occurrence 2. ``__getitem__``, ``__contains__``,
    ``pop``, ``__delitem__`` and ``setdefault`` all resolve a stem
    the same way. ``setdefault`` never stores a string key.
    Assigning ``index['Fillet1'] = node`` still stores an override,
    not a dict key; that entry wins over the occurrence map.

    ``pop('Rib.occ_2')`` removes that node and the remaining
    features are ranked again. The node that was stamped
    ``Rib.occ_3`` is then what ``'Rib.occ_2'`` resolves, while its
    ``_face_stem`` attribute still says ``Rib.occ_3`` until
    :func:`assign_face_stems` runs again. No kernel caller pops
    by name.
    """

    def __init__(self, features=()) -> None:
        super().__init__()
        self._by_name: dict[str, list[int]] = {}
        self._overrides: dict = {}
        self._mutation_rev: int = 0
        for index, node in enumerate(features):
            self._bind(index, node)

    def _bind(self, occurrence: int, node) -> None:
        dict.__setitem__(self, occurrence, node)
        name = getattr(node, 'name', '')
        if not isinstance(name, str):
            name = ''
        self._by_name.setdefault(name, []).append(occurrence)

    def _ordered_nodes(self):
        return [
            dict.__getitem__(self, key)
            for key in self
            if isinstance(key, int) and not isinstance(key, bool)
        ]

    def _name_slots(self, name) -> list:
        """Positions of the features a bare name resolves to.

        Sketches do not count when any other feature carries the
        name, so a sketch and an extrude both called ``Base`` are
        the extrude here and the sketch in :func:`lookup_sketch`.
        A name that only a sketch uses still finds that sketch.
        """
        try:
            occs = list(self._by_name.get(name) or ())
        except TypeError:
            return []
        solid = [
            index for index in occs
            if counts_toward_face_stem(dict.__getitem__(self, index))
        ]
        return solid or occs

    def _missing(self, key) -> KeyError:
        shown = ', '.join(names_that_resolve(self._ordered_nodes())) or 'none'
        return KeyError(
            f"Feature name {key!r} was not found. "
            f"Names that resolve: {shown}."
        )

    def _position_of(self, node) -> Optional[int]:
        for index in self:
            if isinstance(index, int) and not isinstance(index, bool):
                if dict.__getitem__(self, index) is node:
                    return index
        return None

    def _forget(self, occurrence: int):
        node = dict.pop(self, occurrence)
        self._mutation_rev += 1
        name = getattr(node, 'name', '')
        if not isinstance(name, str):
            name = ''
        slots = [i for i in self._by_name.get(name, ()) if i != occurrence]
        if slots:
            self._by_name[name] = slots
        else:
            self._by_name.pop(name, None)
        return node

    def is_ambiguous(self, name: str) -> bool:
        """True when more than one non-sketch feature carries ``name``.

        An override stored under that name is one answer, so it is
        not ambiguous. An ``occ_`` stem names one occurrence. A
        sketch sharing a name with one extrude does not make the
        extrude ambiguous.
        """
        if name in self._overrides:
            return False
        if isinstance(name, str) and '.occ_' in name:
            return False
        return len(self._name_slots(name)) > 1

    def __getitem__(self, key):
        if isinstance(key, int) and not isinstance(key, bool):
            return dict.__getitem__(self, key)
        if key in self._overrides:
            return self._overrides[key]
        if isinstance(key, str) and '.occ_' in key:
            found = feature_for_stem(self._ordered_nodes(), key)
            if found is not None:
                return found
            raise self._missing(key)
        occs = self._name_slots(key)
        if not occs:
            raise self._missing(key)
        if len(occs) == 1:
            return dict.__getitem__(self, occs[0])
        nodes = [(i, dict.__getitem__(self, i)) for i in occs]
        raise AmbiguousFeatureName(key, nodes, self._ordered_nodes())

    def get(self, key, default=None):
        """Soft lookup. Never raises :class:`AmbiguousFeatureName`.

        A unique name returns that feature, as ``dict.get`` did when
        the index was a plain dict. A repeated bare name returns the
        first non-sketch occurrence (the one that keeps
        ``Name.role``). ``Name.occ_N`` returns that ranked
        occurrence. A sketch is returned only when no other feature
        carries the name. Anything else returns ``default``.
        """
        try:
            if isinstance(key, int) and not isinstance(key, bool):
                return dict.__getitem__(self, key)
        except KeyError:
            return default
        if key in self._overrides:
            return self._overrides[key]
        if isinstance(key, str) and '.occ_' in key:
            found = feature_for_stem(self._ordered_nodes(), key)
            if found is not None:
                return found
            return default
        occs = self._name_slots(key) if isinstance(key, str) else None
        if not occs:
            return default
        try:
            return dict.__getitem__(self, occs[0])
        except KeyError:
            return default

    def __contains__(self, key) -> bool:
        if isinstance(key, int) and not isinstance(key, bool):
            return dict.__contains__(self, key)
        if key in self._overrides:
            return True
        if isinstance(key, str) and '.occ_' in key:
            return feature_for_stem(self._ordered_nodes(), key) is not None
        if not isinstance(key, str):
            return False
        return bool(self._name_slots(key))

    def pop(self, key, *default):
        """Remove the feature ``key`` resolves to.

        An integer is a position. A name or ``Name.occ_N`` stem uses
        the same resolution as :meth:`__getitem__`. A repeated bare
        name raises :class:`AmbiguousFeatureName`. A miss raises
        ``KeyError`` unless a default was passed. The dict key that
        goes away is the position, never the string.
        """
        if isinstance(key, int) and not isinstance(key, bool):
            if dict.__contains__(self, key):
                return self._forget(key)
            if default:
                return default[0]
            raise KeyError(key)
        try:
            node = self[key]
        except KeyError:
            if default:
                return default[0]
            raise
        position = self._position_of(node)
        if position is None:
            if default:
                return default[0]
            raise KeyError(key)
        return self._forget(position)

    def __delitem__(self, key) -> None:
        if isinstance(key, int) and not isinstance(key, bool):
            self._forget(key)
            return
        node = self[key]
        position = self._position_of(node)
        if position is None:
            raise KeyError(key)
        self._forget(position)

    def setdefault(self, key, default=None):
        """Return the feature ``key`` resolves to, or ``default``.

        An integer key keeps ``dict.setdefault``. A string that
        resolves returns that feature. A string that does not is
        not stored: the default is returned and ``keys()`` is
        unchanged. A repeated bare name raises
        :class:`AmbiguousFeatureName`.
        """
        if isinstance(key, int) and not isinstance(key, bool):
            return dict.setdefault(self, key, default)
        try:
            return self[key]
        except KeyError:
            return default

    def __setitem__(self, key, value) -> None:
        if isinstance(key, int) and not isinstance(key, bool):
            # Rebinding a position drops the previous name entry for
            # that slot so a test that replaces index[i] does not
            # leave the old name pointing at it.
            if dict.__contains__(self, key):
                self._mutation_rev += 1
                old = dict.__getitem__(self, key)
                old_name = getattr(old, 'name', '')
                slots = self._by_name.get(old_name, [])
                self._by_name[old_name] = [i for i in slots if i != key]
                if not self._by_name[old_name]:
                    del self._by_name[old_name]
            self._bind(key, value)
            return
        self._overrides[key] = value

    def __reduce_ex__(self, protocol):
        # dict's own reducer restores items through ``__setitem__``
        # and also restores ``_by_name``, so every name is bound
        # twice — or, under pickle, ``_by_name`` is missing.
        return (
            OccurrenceFeatureIndex._restore,
            (self._ordered_nodes(), dict(self._overrides)),
        )

    @staticmethod
    def _restore(features, overrides):
        index = OccurrenceFeatureIndex(features)
        index._overrides = dict(overrides or {})
        return index

    def __copy__(self):
        return OccurrenceFeatureIndex._restore(
            self._ordered_nodes(), self._overrides)

    def __deepcopy__(self, memo):
        clone = OccurrenceFeatureIndex._restore(
            [copy.deepcopy(node, memo) for node in self._ordered_nodes()],
            copy.deepcopy(self._overrides, memo),
        )
        memo[id(self)] = clone
        return clone


def _child_named(owner, name: str):
    if owner is None:
        return None
    matches = [
        child for child in (getattr(owner, 'children', None) or ())
        if getattr(child, 'name', None) == name
    ]
    if len(matches) == 1:
        return matches[0]
    return None


def resolve_feature(part, name, owner=None):
    """The feature ``name`` refers to.

    One feature with that name: that feature. Several: the
    ``owner``'s child with that name, which is the occurrence a
    pattern, mirror or boolean was handed. Several and no single
    such child: the first occurrence. A bare name on the build
    path means that first occurrence, and this function does not
    raise. ``None`` when the name is missing.

    A plain dict index (propagator unit tests) does not raise, so
    a unique name still comes back from ``.get`` exactly as before.
    """
    if not name:
        return None
    index = getattr(part, '_feature_index', None)
    if index is None:
        return None
    if isinstance(index, OccurrenceFeatureIndex) and index.is_ambiguous(name):
        child = _child_named(owner, name)
        if child is not None:
            return child
        return index.get(name)
    try:
        return index.get(name)
    except AmbiguousFeatureName:
        child = _child_named(owner, name)
        if child is not None:
            return child
        return None


# Feature method → the counter ``Part._auto_name`` uses. A string that
# is already a prefix (``Boss``, ``Fillet``) is used as itself.
_KIND_PREFIX = {
    'extrude': 'Boss',
    'cut_extrude': 'Cut',
    'union': 'Union',
    'difference': 'Diff',
    'intersection': 'Inter',
    'smooth_union': 'SmoothUnion',
    'sweep': 'Sweep',
    'cut_sweep': 'CutSweep',
    'helix': 'Helix',
    'polyline_path': 'Path',
    'sketch_3d': 'Sketch3D',
    'derived_sketch': 'DerivedSketch',
    'revolve': 'Revolve',
    'cut_revolve': 'Revolve',
    'pattern_linear': 'Pat',
    'pattern_circular': 'CPat',
    'pattern_curve': 'CrvPat',
    'pattern_sketch': 'SkPat',
    'pattern_fill': 'FillPat',
    'mirror': 'Mir',
    'loft': 'Loft',
    'cut_loft': 'Loft',
    'boundary': 'Boundary',
    'mounting_boss': 'MountingBoss',
    'vent': 'Vent',
    'shell': 'Skin',
    'draft': 'Draft',
    'thicken': 'Thicken',
    'offset_face': 'Offset',
    'delete_face': 'DeleteFace',
    'move_face': 'MoveFace',
    'rotate_face': 'RotateFace',
    'move_body': 'Move',
    'delete_body': 'Delete',
    'split': 'Split',
    'intersect': 'Intersect',
    'derived': 'Derived',
    'fillet': 'Fillet',
    'fillet_variable': 'FilletVar',
    'chamfer': 'Chamfer',
    'import_step': 'Import',
    'import_iges': 'Import',
    'rib': 'Rib',
    'thread': 'Thread',
    'reference_axis': 'Axis',
    'reference_point': 'Point',
    'coordinate_system': 'CSys',
    'flex': 'Flex',
    'snap_hook': 'SnapHook',
    'lip_groove': 'LipGroove',
}


def auto_prefix(kind: str) -> str:
    """Counter prefix for a feature method, or ``kind`` when it is one.

    ``'extrude'`` and ``'Boss'`` are the same counter. ``'cut_extrude'``
    and ``'Cut'`` are the other one ``_extrude_calls`` splits out.
    ``'fillet'`` and ``'Fillet'`` are the fillet counter.
    """
    return _KIND_PREFIX.get(kind, kind)


def _feature_names(part) -> set:
    return {
        feature.name
        for feature in (getattr(part, '_features', None) or ())
        if isinstance(getattr(feature, 'name', None), str)
    }


def _next_free(prefix: str, start: int, taken: set) -> tuple:
    """``(counter, name)`` of the next ``{prefix}{n}`` not in ``taken``.

    ``start`` is the counter already stored (0 before any bare call).
    The search begins at ``start + 1``, which is how a part that has
    never reused a name stays ``Boss1``, ``Boss2``, ….
    """
    number = start
    while True:
        number += 1
        candidate = f'{prefix}{number}'
        if candidate not in taken:
            return number, candidate


def next_auto_name(part, kind: str, *taken_names: str) -> str:
    """The name a bare call of ``kind`` would receive right now.

    Does not move the counter and does not register a feature.
    ``Part._auto_name`` consumes this same name. A ``name=`` on the
    call does not come through here, so it does not increment the
    counter — the same rule :func:`predict_auto_names` states
    (#2595) — and a candidate already held by a
    feature, a sketch, or ``taken_names`` is skipped.

    ``kind`` is a feature method (``'fillet'``, ``'extrude'``,
    ``'cut_extrude'``) or the prefix itself (``'Fillet'``,
    ``'Boss'``, ``'Cut'``). The rename UI calls
    :func:`predict_auto_names` for a source list, which is this
    rule for several calls at once. A bare call after an explicit
    ``Boss1`` is ``Boss2`` in both places.
    """
    prefix = auto_prefix(kind)
    taken = _feature_names(part)
    taken.update(name for name in taken_names if isinstance(name, str))
    counters = getattr(part, '_counters', None) or {}
    _number, name = _next_free(prefix, counters.get(prefix, 0), taken)
    return name


def consume_auto_name(part, kind: str, *taken_names: str) -> str:
    """:func:`next_auto_name`, and store the counter it used.

    This is the only writer of ``Part._counters``. ``Part._auto_name``
    is a wrapper around it.
    """
    prefix = auto_prefix(kind)
    taken = _feature_names(part)
    taken.update(name for name in taken_names if isinstance(name, str))
    counters = part._counters
    number, name = _next_free(prefix, counters.get(prefix, 0), taken)
    counters[prefix] = number
    return name


def predict_auto_names(prefix: str, calls_have_name, taken=()) -> list:
    """Auto-names of the bare calls in one counter group, in order.

    ``calls_have_name[i]`` is true when that call has a ``name=`` of
    any kind. Those calls do not consume the counter and are not in
    the result. A string item is a literal ``name=``: it is taken
    from that call onward, not before, so an earlier bare call still
    receives the name a later explicit call will reuse. ``taken`` is
    the names already held when the group starts (a sketch, another
    counter). A bare call then takes the next ``{prefix}{n}`` that
    is not held and not already handed to an earlier bare call.

    ``predict_auto_names('Boss', [True, False], {'Boss1'})`` is
    ``['Boss2']``. ``predict_auto_names('Fillet', [False, False], ())``
    is ``['Fillet1', 'Fillet2']``. ``predict_auto_names('Boss',
    [False], ())`` is ``['Boss1']``.

    On a part whose names are unique and where no explicit name
    equals a bare call's candidate, ``taken`` never hits, and this
    is ``Fillet1``, ``Fillet2``, … — the names #2595 pins.
    """
    number = 0
    used = {name for name in taken if isinstance(name, str)}
    out = []
    for item in calls_have_name:
        if isinstance(item, str):
            used.add(item)
            continue
        if item:
            continue
        number, name = _next_free(prefix, number, used)
        used.add(name)
        out.append(name)
    return out


# The one spelling of the duplicate-name sentence. ``check()``, the
# load warning, and ``kenforma.ui.feature_name.duplicate_feature_name``
# all use it. The scanner cannot import kenforma — the read-only
# test hides the package — so it reads this assignment out of the
# source with ``ast``.
DUPLICATE_FEATURE_NAME_SENTENCE = (
    "A feature named {name!r} already exists in this part."
)


def duplicate_feature_name_phrase(name: str) -> str:
    """:data:`DUPLICATE_FEATURE_NAME_SENTENCE` filled in for ``name``.

    ``A feature named 'Rib' already exists in this part.``
    Exact spelling, including :func:`repr` quotes. ``check()`` and
    the load warning use this phrase and then name every position.
    """
    return DUPLICATE_FEATURE_NAME_SENTENCE.format(name=name)


def features_named(part, name: str) -> list:
    """``(position, feature)`` for every feature named ``name``.

    Comparison is ``==``, case-sensitive, with no strip. Positions
    are indexes into ``_features``. This is the finder #2595's
    ``feature_name_message`` should use instead of a second list.
    """
    hits = []
    for index, feature in enumerate(getattr(part, '_features', None) or ()):
        if getattr(feature, 'name', None) == name:
            hits.append((index, feature))
    return hits


def proposed_name_clash(names, proposed, *, current: Optional[str] = None):
    """The #2595 duplicate sentence, or ``None`` when the name is free.

    One occurrence of ``current`` is the row being renamed and is
    not a clash with itself. Blank names are not decided here.
    """
    text = '' if proposed is None else str(proposed)
    if not text:
        return None
    if current is not None and text == str(current):
        return None
    pool = list(names)
    if current is not None:
        try:
            pool.remove(str(current))
        except ValueError:
            pass
    if text in pool:
        return duplicate_feature_name_phrase(text)
    return None


def duplicate_groups(part) -> dict[str, list]:
    """``name → [(position, feature), ...]`` for names that repeat.

    Positions are indexes into ``_features``, sketches included.
    Order is list order. A part whose names are all unique returns
    an empty dict.
    """
    groups: dict[str, list] = {}
    for index, feature in enumerate(getattr(part, '_features', None) or ()):
        name = getattr(feature, 'name', '')
        groups.setdefault(name, []).append((index, feature))
    return {name: hits for name, hits in groups.items() if len(hits) > 1}


def feature_ordinals(features) -> dict[int, int]:
    """``_features`` index → 1-based ordinal among non-sketch features.

    Sketches are not rows in this count. Two extrudes named Rib, with
    a sketch before each, are position 1 and position 2 — the same
    numbers ``scripts/scan_duplicate_feature_names.py`` prints for
    that file. A sketch has no ordinal.
    """
    ordinal = 0
    out: dict[int, int] = {}
    for index, feature in enumerate(features or ()):
        if getattr(feature, 'kind', None) in (
                'sketch', 'sketch_3d', 'derived_sketch'):
            continue
        ordinal += 1
        out[index] = ordinal
    return out


def _join_features(hits, features=None) -> str:
    ordinals = feature_ordinals(features) if features is not None else {}
    bits = []
    for index, feature in hits:
        kind = getattr(feature, 'kind', '?')
        name = getattr(feature, 'name', '?')
        if kind == 'sketch':
            bits.append(f"sketch '{name}'")
            continue
        if kind == 'sketch_3d':
            bits.append(f"3D sketch '{name}'")
            continue
        if kind == 'derived_sketch':
            bits.append(f"derived sketch '{name}'")
            continue
        position = ordinals.get(index)
        if position is None:
            position = index + 1
        bits.append(f"position {position} ({kind} '{name}')")
    if len(bits) == 2:
        return f'{bits[0]} and {bits[1]}'
    if not bits:
        return ''
    return ', '.join(bits[:-1]) + ', and ' + bits[-1]


def format_duplicate_group(name: str, hits, features=None) -> str:
    """The shared sentence, plus every feature that carries ``name``.

    Starts with :func:`duplicate_feature_name_phrase` so ``check()``,
    the load warning, and #2595's inline refusal are one wording.
    Positions are 1-based and count features only (sketches are not
    rows). The scanner prints the same numbers.
    """
    return (
        f"{duplicate_feature_name_phrase(name)} "
        f"It is {_join_features(hits, features)}."
    )


def duplicate_feature_name_messages(part) -> list[str]:
    """One message per repeated name. Empty when every name is unique."""
    features = getattr(part, '_features', None) or ()
    return [
        format_duplicate_group(name, hits, features)
        for name, hits in duplicate_groups(part).items()
    ]


def warn_duplicate_feature_name(part, name: str, *, stacklevel: int = 2) -> None:
    """Warn when ``name`` first becomes repeated. Does not raise.

    A third feature with the same name does not warn again. The
    warning at the second registration names the two features that
    made it a duplicate; ``check()`` lists every one.
    """
    hits = duplicate_groups(part).get(name)
    if not hits or len(hits) != 2:
        return
    warnings.warn(
        format_duplicate_group(name, hits, getattr(part, '_features', None)),
        DuplicateFeatureNameWarning,
        stacklevel=stacklevel,
    )


def occurrence_of(part, node) -> Optional[int]:
    """Position of ``node`` in ``_features``, or ``None``."""
    for index, candidate in enumerate(getattr(part, '_features', None) or ()):
        if candidate is node:
            return index
    return None
