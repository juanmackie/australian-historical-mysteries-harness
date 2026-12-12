# Case 006 · Synthetic dating and provenance

> **SYNTHETIC - NOT A REAL CLAIM.**
> Every photograph, note, source and year in this case is invented to
> test the harness. Nothing here is a real record or a real photograph.

## Question

Can the harness narrow a claimed year interval for an undated photograph
with dated constraints from the cited rows, rank the narrowest feasible
interval first, and keep a photograph whose constraints conflict at the
bottom instead of hiding the conflict?

## The invented material

Three fictional notes describe the constraints: a post-office note
[S:SRC-D001], a uniform note [S:SRC-D002] and a street directory
[S:SRC-D003]. Four fictional photographs have claimed ranges in
`inputs/items.csv`, and `inputs/constraints.csv` records the terminus
post quem and terminus ante quem rows.

## What this case tests

1. Interval intersection: a claimed range narrowed by a TPQ and a TAQ.
2. Fallback bounds: an item with no claimed years uses `default_range`.
3. Contradiction reporting: an item whose constraints cannot all hold is
   marked infeasible and ranked last, with the conflicting row named.
4. Ranking: feasible items by ascending width, then item id.
5. No figure: this type publishes no coordinates.

## What this case does not establish

- It dates no real photograph. An interval is an intersection of cited
  rows, not a proven date.
- An empty interval means the rows as recorded cannot all hold; it does
  not say which row is wrong.
- The years are exact integers here; real dating evidence is fuzzy.
