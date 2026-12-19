# DN-23 macro coverage

These are hand-authored expected inputs, not product test results. All recipe paths are under `macros/` and each case belongs only to that primary category.

| PLAN §9.3 | Fixture names |
| --- | --- |
| macro_rules fragment specifiers | fragment-block, expr, expr_2021, ident, item, lifetime, literal, meta, pat, pat_param, path, stmt, tt, ty, vis (each prefixed `fragment-`) |
| repetitions and separators | repeat-star, repeat-plus, repeat-optional, repeat-comma, repeat-semicolon, repeat-trailing-comma, repeat-nested, repeat-two-bindings |
| nesting and delimiters | nested-invocation, paren-delimiter, bracket-delimiter, brace-delimiter |
| common std macro expression lists | std-println-ok, std-format-ok, std-assert-ok, std-assert-eq-ok, std-panic-ok, std-vec-list |
| semi-opaque fallback boundaries | std-vec-repeat-fallback, std-format-fallback, std-println-fallback |
| proc-macro references | proc-bang, proc-attribute, proc-derive |
| conditional/path/include | cfg-attr, path-attribute, include-macro |

Expression-list trailing-comma behavior is a SPEC-SORU; it is recorded conditionally rather than silently decided. Exact semantic links, parse fallback outcomes, and downstream conversion remain untested. Harness checks bytes and digest, not Rust semantics or macro execution.

All 50 macro expectation files now specify nominal outer parse/L2 and manual binding or unresolved reasons; 49 include explicit opaque byte regions and source role spans, while fragment-ident includes role spans and textual opacity. Trailing comma remains conditional. These annotations have not been validated against converter output.
