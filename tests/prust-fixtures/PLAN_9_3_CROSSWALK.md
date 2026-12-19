# PLAN §9.3 fixture coverage crosswalk

Each cell points to an existing recipe; this is coverage mapping, not a claim that the converter or all semantic expectations passed. Some records contain selected occurrences only: every actual detected occurrence still requires a valid binding or explicit reason under v0.2 §7.7.

| PLAN item | Existing fixture(s) |
| --- | --- |
| Bytes: empty, whitespace, tabs | `bytes/empty-rs`, `bytes/only-spaces`, `bytes/tab-only` |
| Bytes: BOM, shebang vs inner attribute | `bytes/bom`, `bytes/shebang`, `bytes/inner-attribute` |
| Bytes: LF, CRLF, lone CR, mixed, missing EOF | `bytes/lf`, `bytes/crlf`, `bytes/bare-cr`, `bytes/mixed-newlines`, `bytes/no-final-newline` |
| Bytes: NUL, invalid UTF-8, 10MB | `bytes/nul`, `bytes/invalid-utf8`, `size/table-10mb` |
| Unicode scripts: Turkish, Chinese, Arabic | `unicode/turkish-lower`, `unicode/chinese-function`, `unicode/arabic-function` |
| Unicode combining, NFC/NFD, confusables, emoji | `unicode/combining-sequence`, `unicode/nfc-identifier`, `unicode/nfd-identifier`, `unicode/mixed-latin-cyrillic`, `literals/string-emoji`, `comments/line-emoji` |
| Literals raw strings and delimiters | `literals/raw-zero`, `literals/raw-one`, `literals/raw-two`, `literals/raw-three` |
| Literals byte/C strings, chars/escapes | `literals/byte-string`, `literals/c-string`, `literals/char-escape`, `literals/char-unicode-escape` |
| Literals numbers, suffixes, bases, float, tuple indices | `literals/integer-separated`, `literals/integer-hex`, `literals/integer-octal`, `literals/integer-binary`, `literals/float-trailing-dot`, `literals/float-exponent-suffix`, `editions/2021-tuple-index-chain` |
| Literals reserved prefix, gen, raw lifetime | `editions/2021-reserved-prefix`, `editions/2024-gen-reserved`, `editions/2021-raw-lifetime` |
| Comments nested, inner/outer doc, doc attribute and include | `comments/block-nested`, `comments/inner-line-doc`, `comments/inner-block-doc`, `comments/outer-line-doc`, `comments/outer-block-doc`, `comments/doc-attribute`, `comments/doc-include` |
| Edition 2015 async/dyn/try names, bare trait, try macro | `editions/2015-async-name`, `editions/2015-dyn-name`, `editions/2015-try-name`, `editions/2015-bare-trait`, `editions/2015-try-macro` |
| Edition 2018, 2021, 2024 and changed parsing | `editions/2018-async-function`, `editions/2021-gen-identifier`, `editions/2024-gen-reserved` |
| Items struct enum trait impl union extern and others | `items/unit-struct`, `items/unit-enum-variant`, `items/trait-item`, `items/trait-impl`, `items/union-item`, `items/extern-block`, `items/type-alias`, `items/const-item`, `items/static-item`, `items/use-nested` |
| Items GAT HRTB const generic impl Trait and use capture | `items/gat`, `items/hrtb`, `items/const-generic-expr`, `items/impl-trait-argument`, `items/impl-trait-return`, `items/impl-trait-assoc`, `items/precise-capture` |
| Items async closure let chain let-else label inline const never | `items/async-closure`, `items/let-chain`, `items/let-else`, `items/labeled-block`, `items/inline-const`, `items/never-return` |
| Macros all fragment specifiers | `macros/fragment-block`, `macros/fragment-expr`, `macros/fragment-expr_2021`, `macros/fragment-ident`, `macros/fragment-item`, `macros/fragment-lifetime`, `macros/fragment-literal`, `macros/fragment-meta`, `macros/fragment-pat`, `macros/fragment-pat_param`, `macros/fragment-path`, `macros/fragment-stmt`, `macros/fragment-tt`, `macros/fragment-ty`, `macros/fragment-vis` |
| Macros repetitions, nested calls, three delimiters | `macros/repeat-star`, `macros/repeat-plus`, `macros/repeat-optional`, `macros/repeat-nested`, `macros/repeat-comma`, `macros/nested-invocation`, `macros/paren-delimiter`, `macros/bracket-delimiter`, `macros/brace-delimiter` |
| Macros semi-opaque std and fallback | `macros/std-println-ok`, `macros/std-format-ok`, `macros/std-assert-ok`, `macros/std-assert-eq-ok`, `macros/std-panic-ok`, `macros/std-vec-list`, `macros/std-vec-repeat-fallback`, `macros/std-format-fallback` |
| Macros proc bang/attr/derive, cfg_attr, path, include | `macros/proc-bang`, `macros/proc-attribute`, `macros/proc-derive`, `macros/cfg-attr`, `macros/path-attribute`, `macros/include-macro` |
| Opaque unsafe, union, raw pointer, extern | `items/unsafe-function`, `items/unsafe-block`, `items/union-item`, `items/raw-pointer`, `items/extern-block` |
| Opaque asm, global asm, naked asm, nightly syntax | `opaque/asm-empty`, `opaque/global-asm`, `opaque/naked-asm`, `opaque/nightly-try-block`, `opaque/nightly-yield`, `opaque/nightly-box-pattern`, `opaque/nightly-decl-macro` |
| Malformed unmatched delimiters, semicolon, truncated, intentional error | `malformed/unclosed-paren`, `malformed/missing-semicolon`, `malformed/incomplete-struct`, `malformed/missing-const-value` |
| Depth and size 10000, 100000, 1MiB | `size/nested-10000`, `size/array-100000`, `size/line-1mib` |
| Project virtual workspace, inheritance, exclude, nonmember | `project/virtual-workspace`, `project/workspace-edition-inherit`, `project/workspace-exclude`, `project/nested-nonmember` |
| Project path dep, patch, build/OUT_DIR | `project/path-dependency`, `project/patch-path`, `project/build-script`, `project/out-dir-include` |
| Project tests, examples, benches, autobins, bin | `project/integration-tests`, `project/example-target`, `project/bench-target`, `project/autobins-disabled`, `project/bin-auto-discovery` |
| Project includes, binary PNG, empty dirs, exec | `project/include-str-asset`, `project/include-bytes-asset`, `project/png-asset`, `project/empty-directory`, `project/executable-script` |
| Project symlinks file/directory/broken/cycle | `project/relative-file-link`, `project/directory-symlink`, `project/broken-symlink`, `project/self-loop-link` |
| Project raw name, case collision, config/toolchain/vendor | `project/raw-filename`, `project/case-collision`, `project/cargo-config`, `project/rust-toolchain`, `project/vendor-file` |
| Semantics shadow chain, local/item, glob conflict, reexport | `semantic/shadow-triple`, `semantic/local-versus-item`, `semantic/glob-ambiguous`, `semantic/reexport` |
| Semantics trait methods, associated type/const, Self | `semantic/trait-method-call`, `semantic/associated-type`, `semantic/associated-const`, `semantic/self-type` |
| Semantics capture, format, doc link, metavariable/hygiene | `semantic/closure-capture`, `semantic/format-capture`, `semantic/doc-link`, `semantic/macro-metavariable`, `semantic/macro-local-hygiene` |
| Semantics labels, lifetimes, cfg | `semantic/label-break`, `semantic/lifetime-parameter`, `semantic/cfg-feature-on`, `semantic/cfg-feature-off` |

Open: crosswalk proves listed recipe existence, not execution, unique semantic correctness, parser capability, or independent approval. Lone CR, trailing comma and primitive-type symbol representation remain spec/context questions.
