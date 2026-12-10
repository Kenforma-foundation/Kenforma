# Stable names

Face identifiers on a part come from **feature names**. An extrude named
`Block` publishes `Block.top`, `Block.bottom`, and `Block.lateral` (or
`Block.side_0` … for a polygon). Mates, drawings, and `PartInstance.face`
look those strings up. They are not OCC handles.

Give each feature a name that does not move when the file is built
again:

- a fixed string (`name='Block'`), or
- a counter that lives **on that part** (a local `itertools.count` in
  the `.kenforma` file, a parameter, a loop index).

A process-global counter — a module imported by several part files, a
file-level `itertools.count` that another load of the same file keeps
incrementing — shifts every name. The second build in the same process
then publishes `Block3.lateral` where the first published
`Block2.lateral`, and a mate that still says `Block2.lateral` misses.

Kenforma does not rename the features. When the same part file (same
resolved path, same source sha256, same parameters) is executed again
in this process and the named-face set differs, the insert warns and
the run still succeeds. A runner build of the part file records that
named-face set too, so building the parts and then the assembly in one
process warns on the first insert.

```text
Part file 'block.kenforma' gave different face names than its earlier run in this session (new: Block222.lateral; gone: Block2.lateral). Names built from a global counter change with build order; give each feature a stable name.
```
