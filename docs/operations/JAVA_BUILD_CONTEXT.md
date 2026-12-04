> **ESKİ — DEĞİŞTİRİLDİ (2026-12-02):** Bu belge çok dilli (17 hedefli) ortak program dönemine aittir. Proje **tek dil, tek hedef Rust (P-Rust)** yönüne geçti; bkz. [D13](../decisions/D13-rust-tek-hedef.md), [P-Rust v0.1](../spec/P-RUST-v0.1.md) ve [eski yapı envanteri](../LEGACY.md). İçerik tarihsel kayıt olarak korunur; bağlayıcı değildir.

# Java resolved build context (experimental)

This path imports supplied Java source files and a **resolved, pinned** JAR
classpath. It does not run Maven or Gradle, download dependencies, interpret
plugins or profiles, discover source roots, or prove that an adapter behaves
like a JAR method. The Java source subset and target emitters remain limited.

`import_java_graph_collection(manifest, sources, entries, dependency_artifacts=..., build_files=...)`
accepts source and artifact bytes keyed by their declared paths or coordinates.
Each source record has `path` and `sha256`; entries have `module`, `source`, and
`signature`. The optional `build` object has:

- `system`: `maven`, `gradle`, or `resolved`.
- `dependencies`: ordered `{coordinate, sha256}` JAR records. Coordinates use
  `group:artifact:version` and an optional classifier. All JAR bytes must be
  supplied and match their hashes.
- `bindings`: explicit records with `java` (fully qualified static method
  signature), `dependency` (the coordinate containing its class), `symbol`,
  `params`, `returns`, `artifactSha256`, and `permission`. Parameter and return
  types are currently `i32`, `i64`, or `bool`; Java uses `int`, `long`, or
  `boolean`. `artifactSha256` hashes the separately supplied adapter artifact,
  not the JAR. Each external call must match a binding and javac attribution.
  An `int` source argument can widen to a declared Java `long` parameter before
  invoking the adapter; the adapter contract still names `i64`.
  For a Java `void` method, add `javaReturns: "void"` and set `returns` to
  `{"kind":"bool"}`. The trusted adapter must return a boolean acknowledgement;
  it is discarded by the Java program. A missing or mismatched declaration is
  rejected. This is an adapter ABI convention, not Java's return value.
- Optional `descriptor`: `{kind, path, sha256}` for a `maven-pom` or
  `gradle-lock`, supplied in `build_files`. The narrow POM check compares literal
  compile-scope direct dependencies with the classpath. The lock check compares
  `compileClasspath` coordinates. Inheritance, dependency management, profiles,
  unsupported scopes/forms, and module-path or multi-release JARs are rejected.
- Optional `resolution`: `{format: "0.1", sourceRoots, direct, edges}` is a
  caller-supplied resolved project graph. Roots are sorted, non-overlapping paths
  relative to the project root (`.` means the root itself); every supplied
  source must belong to one root. `direct` is a sorted coordinate list and
  `edges` is a sorted list of `{from, to}` coordinates. Every pinned artifact
  must be reachable from a direct dependency. The POM check also requires its
  direct dependencies to match `direct`. This model records supplied build
  results; it does not execute a build, discover omitted sources, or establish
  that the reported graph matches the build tool's actual resolution.

The returned collection embeds source and build provenance, while
`effectManifests` describes the per-entry adapter contracts. `SharedProject`
requires matching adapter bytes, callbacks and permissions at execution and
rejects a substituted source-bound contract. `MultiProject.verify_sources`
can recheck source, JAR and descriptor hashes. The Java multi-entry emitter
binds the union of effects at each call; other registered targets can emit an
individual entry with `emit_collection_entry_source`, subject to their explicit
capability limits. Adapters are trusted host code; external class initialization
and exceptions are not modeled automatically.

The CLI provides the same bounded paths:

```text
python -m language_core import-java-graph-v02 manifest.json entries.json \
  --root PROJECT_ROOT --jar group:artifact:version=/path/to/artifact.jar \
  --java /path/to/java --output collection.json
python -m language_core emit-entry-v02 collection.json --module package.Class \
  --entry 'method()' --target javascript --output emitted.json
```

`emitted.json` contains the source and its effect/global contracts. Sources and
an optional descriptor are read under `PROJECT_ROOT`; each JAR path is supplied
explicitly. Output creation does not overwrite existing files. Javac runs with
annotation processing disabled and an isolated temporary working directory.
