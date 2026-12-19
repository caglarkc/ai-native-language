# DN-20 ordinary L2 fixture scope

The dedicated CI pins independent DN-23 fixture inputs to commit `296636e47c6a557f1afaf2a926b5db9ceae46f6b`. The test compares the hand-authored expectations with the fixture bytes, then parses and roundtrips a complete L2 package without compiling or executing fixture source. The expected content hash and tree digest are calculated independently from those inputs.

| Category | Covered | Catalog total |
| --- | ---: | ---: |
| bytes | 4 | 28 |
| comments | 2 | 24 |
| editions | 4 | 24 |
| items | 1 | 52 |

Other categories are untested by this check. These eleven examples do not satisfy the complete DN-20 fixture catalog or T2 acceptance; that gate remains open.
