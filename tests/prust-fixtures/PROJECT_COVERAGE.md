# DN-23 project coverage (in progress)

Fixture names below refer to `project/<name>/input/recipe.json`. These are source-tree test designs, not converter test results. Semantic records remain incomplete.

| PLAN §9.3 item | Fixture names |
| --- | --- |
| virtual workspace, membership, defaults, glob | virtual-workspace, workspace-default-members, workspace-glob-members |
| workspace inheritance, exclude, nested nonmember | workspace-edition-inherit, workspace-inherited-version, workspace-exclude, nested-nonmember |
| path dependency and patch | path-dependency, patch-path, workspace-path-dependency-inherit, target-specific-dependency |
| build.rs and OUT_DIR | build-script, out-dir-include |
| tests, examples, benches | integration-tests, example-target, bench-target, explicit-test-path, explicit-example-path, explicit-bench-path |
| autobins and src/bin | autobins-disabled, bin-auto-discovery, no-default-bin-target, explicit-bin-path |
| include assets | include-str-asset, include-bytes-asset |
| binary assets, empty directories, modes | include-bytes-asset, png-asset, nested-empty-directories, executable-script, owner-only-file |
| symlinks: file, directory, broken, cycle | relative-file-link, directory-symlink, broken-symlink, self-loop-link, two-link-cycle |
| non-UTF-8 name and case collision | raw-filename, raw-directory-name, case-collision |
| configuration, toolchain, vendor | cargo-config, rust-toolchain, vendor-file |
| path/include/cfg_attr relations | module-path-attribute, nested-module-files, include-relative-source, cfg-attribute-path |
| default and custom exclusions | default-exclusions, custom-target-exclusion, nested-custom-target-exclusion |

Original package and true two-member workspace source tests: `roundtrip-package-assertion` and `roundtrip-workspace-path-dependency`; precomputed tree digests and separate offline Cargo checks do not establish converter roundtrip.

Per-file expectations are present for all 58 project recipes, including `png-asset` and the two source projects. Completeness of semantic roles, exact parser results, and all error conditions requires independent review; these fields do not imply converter test passes. Collision export has an explicit expected error class but is untested.

Open: target filesystem collision export; source-to-package-to-source runtime; exact per-file semantic records and opacity; full 400-fixture cross-category catalogue. No Cargo, build scripts, proc macros, or converter are executed by the materialization workflow.
