"""Undo-group transaction helpers extracted from Part."""

from __future__ import annotations

from contextlib import AbstractContextManager
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from kenforma.part import Part


class _UndoGroup:
    """One activation of :meth:`Part.undo_group`.

    The token is what makes exit last-in, first-out. Calling
    ``__exit__`` on any group other than the newest one raises
    and leaves the part's group stacks as they were.
    """

    def __init__(self, part: 'Part', label: str) -> None:
        self._part = part
        self._label = label
        self._token = object()

    def __enter__(self) -> None:
        self._part._enter_undo_group(self._label, self._token)

    def __exit__(self, exc_type, exc, tb) -> bool:
        self._part._exit_undo_group(self._token, exc_type, exc)
        return False


class PartUndoGroupsMixin:
    """Undo-group transaction helpers extracted from Part."""

    @property
    def can_undo(self) -> bool:
        """True when an undo entry exists and no group is open.

        An open :meth:`undo_group` reports False, so a caller that
        checks this before ``undo()`` does not raise. ``undo()``
        still raises if it is called with a group open.
        """
        if self._undo_group_depth:
            return False
        return bool(self._undo_stack)

    @property
    def can_redo(self) -> bool:
        """True when a redo entry exists and no group is open.

        Same rule as :attr:`can_undo`: False for the duration of
        :meth:`undo_group`. ``redo()`` still raises if called anyway.
        """
        if self._undo_group_depth:
            return False
        return bool(self._redo_stack)

    @property
    def in_undo_group(self) -> bool:
        """True while this part is inside :meth:`undo_group`."""
        return self._undo_group_depth > 0

    @property
    def undo_history(self) -> tuple[str | None, ...]:
        """Labels of the undo stack, oldest to newest.

        ``None`` is an entry pushed outside :meth:`undo_group`.
        Undo moves that entry's label onto the redo stack; redo
        puts the same label back. Labels are not part of
        ``geometry_hash`` or any other hash.
        """
        return tuple(self._undo_labels)

    @property
    def redo_history(self) -> tuple[str | None, ...]:
        """Labels of the redo stack, oldest to newest.

        Mirrors :attr:`undo_history`. ``None`` is an entry that was
        pushed outside :meth:`undo_group`. Undo moves a label here;
        redo moves it back. Labels are not part of any hash.
        """
        return tuple(self._redo_labels)

    def undo_group(self, label: str) -> AbstractContextManager[None]:
        """Group every mutation in the block into one undo entry.

        ``label`` is a non-empty ``str``. It is recorded on the
        entry and returned by :attr:`undo_history`. A label that is
        not a ``str`` raises ``TypeError``. An empty label raises
        ``ValueError``.

        Every group is atomic, nested ones included. Entering any
        group snapshots the part. An exception that leaves a group
        puts that group back to its own entry state and propagates
        with its traceback. Nested groups keep the outermost label
        and push nothing of their own. If the outer block catches
        the inner exception, the outer group continues and, on
        success, commits one entry of the edits that survived the
        inner rollback. That commit happens only when the part at
        exit differs from the snapshot taken when the outer group
        was entered. When nothing survived, the states match and
        the outer group pushes nothing.

        A group commits one entry iff the part's state differs at
        exit. Cheap fields are compared first: feature count, names,
        kinds, suppressed flags, the rollback index, then the
        aliases, colours, datums, tolerances, dimensions and z-stack
        the entry snapshot already holds. ``feature_geometry_hash``
        runs only when those match, once per feature in one walk of
        each list, with no second deepcopy. The auto-name counters
        are not part of that comparison. They are still stored on
        the snapshot and restored by undo and by a rollback, but a
        caught failure can bump a counter before it raises, and
        that alone must not commit or clear redo. A block that
        mutates nothing, and a block whose calls are all no-ops,
        pushes nothing and leaves redo alone. The same no-op calls
        outside a group still push one entry each. A sketch that
        holds curves is compared from those curves, so the exit
        does not raise and an empty group still pushes nothing.
        An explicit curve's x range is a length. A quantity is
        written in millimetres. A bare float is the part's own
        length unit, then millimetres: on an inch part ``2*inch``
        matches ``2.0``, and on a millimetre part ``2*inch``
        matches ``50.8``. Callable curves are compared by
        identity. The snapshot keeps the same function objects,
        so an unchanged curve still matches, and two lambdas
        that share a qualname compare unequal. That identity is
        undo-only and is not part of ``part_geometry_hash``. Any
        other hash error still counts as a change: a successful
        block must not fail on the way out.

        ``FeatureNode.visible`` and sketch constraints are not
        part of the comparison. A group that only toggles
        visibility, or only adds a constraint, pushes nothing.
        The same calls outside a group push nothing either.

        ``rename_face`` does not push an undo entry of its own.
        Inside a group the alias change is part of that comparison,
        so a group that only renames a face commits one entry and
        undo restores the aliases. Recording an ungrouped
        ``rename_face`` is a follow-up.

        Undoing a group also reverts bookkeeping a mutator changes
        before it records history, or changes without recording
        history at all. The auto-name counter is one of those: after
        a grouped ``extrude`` is undone, the next boss reuses the
        name the group used. An ungrouped ``extrude`` that is undone
        does not give that name back.

        ``undo`` or ``redo`` inside the block raises RuntimeError
        and changes nothing. :attr:`can_undo` and :attr:`can_redo`
        are False while the group is open. :attr:`in_undo_group`
        is True.

        Rollback is all or nothing. The restored tree is built and
        validated on a candidate — propagation, the datum table, and
        the tolerance table — and only then swapped in. When that
        succeeds, the part ends at this group's entry state: features,
        registry, counters, rollback, aliases, colours, datums, and,
        for the outermost group, both history stacks and their labels.
        When building the candidate fails, none of those fields are
        assigned, so the part keeps the complete state it had when
        the exception was raised. The entry snapshot is discarded
        with the group, so there is no undo entry that returns to
        the pre-group state; that is the S3 rule, and U11's error
        handling has to live with it. Either way the group depth,
        tokens and savepoints match the groups that are still open,
        and an outermost group ends at depth 0. A failed rollback
        raises ``RuntimeError`` whose ``__cause__`` is the original
        exception and whose message is
        ``undo_group rollback failed: ...``. A rollback that
        succeeds re-raises that original exception itself.

        A feature handle taken before the group, or before an
        undo, does not survive a restore. Re-resolve handles by
        name (``get_feature``) after an exception or undo.
        The same refusal applies outside a group. These mutators
        raise ``ValueError`` for a node that is not in the tree:
        ``suppress``, ``unsuppress``, ``rollback_to`` (when passed
        a node), ``union``, ``difference``, ``intersection``,
        ``smooth_union``, ``pattern_linear``, ``pattern_circular``,
        and ``mirror``.

        A part and its groups belong to one thread. A group must
        not span ``await`` or ``yield``. Groups exit last in,
        first out. Any other exit raises RuntimeError and does not
        roll the part back. That refused exit does not run again,
        so the part stays inside the groups that are still open:
        ``can_undo`` stays False, ``undo`` stays refused, and
        nothing public closes those groups. The part is unusable
        for undo afterwards.
        """
        return _UndoGroup(self, label)

    def _enter_undo_group(self, label: str, token: object) -> None:
        """Open one group. Depth advances inside the ``try``."""
        if not isinstance(label, str):
            raise TypeError(
                f'undo_group label must be str, not {type(label).__name__}'
            )
        if label == '':
            raise ValueError('undo_group label must be non-empty')
        outermost = self._undo_group_depth == 0
        # One snapshot per entry. Commit and abort share it: abort
        # does not push, so the adopted feature list is not also a
        # stack entry. Nested entries snapshot too; that copy is the
        # savepoint an inner exception restores.
        self._snapshot_state_deep = True
        try:
            snapshot = self._snapshot_state()
        finally:
            self._snapshot_state_deep = False
        savepoint = {
            'snapshot': snapshot,
            'outermost': outermost,
            'saved_dirty': self._undo_group_dirty,
        }
        if outermost:
            savepoint['saved_undo'] = list(self._undo_stack)
            savepoint['saved_redo'] = list(self._redo_stack)
            savepoint['saved_undo_labels'] = list(self._undo_labels)
            savepoint['saved_redo_labels'] = list(self._redo_labels)
        entered = False
        try:
            self._undo_group_depth += 1
            entered = True
            self._undo_group_tokens.append(token)
            self._undo_group_savepoints.append(savepoint)
            if outermost:
                self._undo_group_label = label
                self._undo_group_dirty = False
        except BaseException:
            if entered:
                self._undo_group_depth -= 1
                if (self._undo_group_tokens
                        and self._undo_group_tokens[-1] is token):
                    self._undo_group_tokens.pop()
                if (self._undo_group_savepoints
                        and self._undo_group_savepoints[-1] is savepoint):
                    self._undo_group_savepoints.pop()
                if outermost:
                    self._undo_group_label = None
                    self._undo_group_dirty = False
            raise

    def _exit_undo_group(
        self,
        token: object,
        exc_type: Optional[type],
        exc: Optional[BaseException],
    ) -> None:
        """Close the group that ``token`` opened, or refuse."""
        if (not self._undo_group_tokens
                or self._undo_group_tokens[-1] is not token):
            raise RuntimeError('undo_group exited out of order')
        self._undo_group_depth -= 1
        self._undo_group_tokens.pop()
        savepoint = self._undo_group_savepoints.pop()
        if exc_type is not None:
            if exc is None:
                exc = exc_type()
            self._abort_undo_group(savepoint, exc)
            return
        if savepoint['outermost']:
            self._commit_undo_group(savepoint['snapshot'])

    def _abort_undo_group(
        self,
        savepoint: dict,
        original: BaseException,
    ) -> None:
        """Restore this group's entry state, or leave it untouched.

        The candidate is validated before any Part field is assigned.
        ``savepoint['snapshot']`` is not on a stack. Depth, tokens
        and savepoints were already popped by :meth:`_exit_undo_group`.
        A failed build raises ``RuntimeError`` from ``original`` and
        does not assign the image.
        """
        try:
            prepared = self._prepare_restored_state(savepoint['snapshot'])
        except BaseException as restore_err:
            self._close_aborted_group(savepoint, restored=False)
            raise RuntimeError(
                f'undo_group rollback failed: {restore_err!r}'
            ) from original
        self._install_restored_state(prepared)
        self._close_aborted_group(savepoint, restored=True)

    def _close_aborted_group(self, savepoint: dict, *, restored: bool) -> None:
        """Finish group bookkeeping after the feature image is settled.

        ``restored`` means the entry image was swapped in. Otherwise
        the part still holds the pre-abort image, and the history
        stacks stay with it. A nested group that did roll back gives
        the outer group its dirty flag from entry of the nested group.
        One that could not roll back stays dirty, because those edits
        are still in the tree. The flag is not the commit decision:
        the outermost exit compares the part with the entry snapshot.
        """
        if savepoint['outermost']:
            if restored:
                self._undo_stack = savepoint['saved_undo']
                self._redo_stack = savepoint['saved_redo']
                self._undo_labels = savepoint['saved_undo_labels']
                self._redo_labels = savepoint['saved_redo_labels']
                self._notify_history_changed()
            self._undo_group_label = None
            self._undo_group_dirty = False
            return
        if restored:
            self._undo_group_dirty = savepoint['saved_dirty']

    def _commit_undo_group(self, commit_snapshot: dict) -> None:
        """Push one labelled entry iff the part differs from entry.

        ``commit_snapshot`` is the snapshot taken when this group
        was entered. Equal states push nothing and leave redo
        intact. The comparison does not call ``_snapshot_state``.
        """
        label = self._undo_group_label
        self._undo_group_label = None
        self._undo_group_dirty = False
        if self._undo_group_state_matches(commit_snapshot):
            return
        self._undo_stack.append(commit_snapshot)
        self._undo_labels.append(label)
        self._trim_history(self._undo_stack, self._undo_labels)
        self._redo_stack.clear()
        self._redo_labels.clear()
        self._notify_history_changed()

    def _undo_group_state_matches(self, snapshot: dict) -> bool:
        """True when the live part equals ``snapshot``.

        Cheap fields first. Hashes run only when those match, one
        digest per feature. A hash error means "differs": the
        caller commits rather than failing a block that succeeded.

        Counters are not compared. ``_auto_name`` bumps them before
        checks that can raise, so a caught failure can differ only
        there. The snapshot still carries them for undo and abort.
        """
        if not self._undo_group_cheap_match(snapshot):
            return False
        try:
            live = self._feature_geometry_hashes(self._features)
            saved = self._feature_geometry_hashes(snapshot['features'])
        except Exception:
            return False
        return live == saved

    def _undo_group_cheap_match(self, snapshot: dict) -> bool:
        """Names, kinds, flags, rollback, and the snapshot's tables.

        No hashing and no deepcopy. Feature count is the length of
        the name tuple.
        """
        live = self._features
        saved = snapshot['features']
        if len(live) != len(saved):
            return False
        for feature, old in zip(live, saved):
            if (feature.name != old.name
                    or feature.kind != old.kind
                    or bool(feature.suppressed) != bool(old.suppressed)):
                return False
        if getattr(self, '_rollback_index', None) != snapshot['rollback_index']:
            return False
        if getattr(self, '_z_stack', 0.0) != snapshot['z_stack']:
            return False
        if self._alias_table() != snapshot['face_aliases']:
            return False
        if self._color_table() != snapshot['face_colors']:
            return False
        if dict(getattr(self, '_datums', {})) != snapshot['datums']:
            return False
        if (dict(getattr(self, '_datum_targets', {}))
                != snapshot.get('datum_targets', {})):
            return False
        if list(getattr(self, '_tolerances', [])) != snapshot['tolerances']:
            return False
        if list(getattr(self, '_dimensions', [])) != snapshot['dimensions']:
            return False
        if self._configurations_picture() != self._snapshot_configurations_picture(
                snapshot):
            return False
        return True

    def _alias_table(self) -> dict:
        self._ensure_face_registry()
        store = getattr(self, '_face_registry_store', None)
        return dict(store.aliases()) if store is not None else {}

    def _color_table(self) -> dict:
        self._ensure_face_registry()
        store = getattr(self, '_face_registry_store', None)
        return dict(store.colors()) if store is not None else {}
