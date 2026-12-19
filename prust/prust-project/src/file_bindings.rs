//! Pure binding of prepared capture facts to an explicitly ordered full FILE_TABLE view.
//! TOML key spelling below is provisional: the specification does not define wire escaping.
use crate::{
    manifest_index::{self, Entry, Index, ManifestInput, ManifestKind},
    metadata::{Observation, ObservedTarget},
    prepare::{CargoFailure, Prepared},
    project::{Edge, Package, Target},
};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum FileKind {
    File,
    Directory,
    Symlink,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct FileRow<'a> {
    pub id: usize,
    pub path: &'a [u8],
    pub kind: FileKind,
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum BindError {
    InvalidTable,
    MissingParent,
    CaptureMismatch,
    InvalidManifest,
    InvalidEntry,
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum CargoBindError {
    Unavailable(CargoFailure),
    MissingPackage,
    MissingTarget,
    ConflictingProject,
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BoundEntry<'a> {
    pub original: &'a Entry,
    pub provisional_toml_key: String,
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BoundManifest<'p, 'a> {
    pub file_id: usize,
    pub original: &'p ManifestInput<'a>,
    pub entries: Vec<BoundEntry<'p>>,
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BoundPackage<'a> {
    pub package_id: usize,
    pub manifest_file_id: usize,
    pub original: &'a Package,
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BoundTarget<'a> {
    pub target_id: usize,
    pub package_id: usize,
    pub root_file_id: usize,
    pub original: &'a ObservedTarget,
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BoundEdge<'a> {
    pub source_package_id: usize,
    /// Lexical captured-path match only, not Cargo resolution.
    pub lexical_target_package_id: Option<usize>,
    pub original: &'a Edge,
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BoundProject<'a> {
    pub packages: Vec<BoundPackage<'a>>,
    pub targets: Vec<BoundTarget<'a>>,
    pub edges: Vec<BoundEdge<'a>>,
    pub observation: &'a Observation,
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Bindings<'p, 'a> {
    pub manifests: Vec<BoundManifest<'p, 'a>>,
    pub cargo: Result<BoundProject<'p>, CargoBindError>,
}

fn valid(path: &[u8]) -> bool {
    !path.is_empty()
        && path
            .split(|b| *b == b'/')
            .all(|p| !p.is_empty() && p != b"." && p != b".." && !p.contains(&0))
}
fn parent(path: &[u8]) -> Option<&[u8]> {
    path.iter()
        .rposition(|b| *b == b'/')
        .and_then(|i| path.get(..i))
}
/// Only provisional TOML dotted key spelling; not a normative wire key encoding.
fn render(key: &[String]) -> String {
    key.iter()
        .map(|s| toml_edit::Key::new(s).display_repr().into_owned())
        .collect::<Vec<_>>()
        .join(".")
}
/// F values are validated against the full table, including directories and symlinks.
pub fn bind<'p, 'a>(
    prepared: &'p Prepared<'a>,
    rows: &[FileRow<'_>],
) -> Result<Bindings<'p, 'a>, BindError> {
    let mut map = BTreeMap::new();
    let mut previous: Option<&[u8]> = None;
    for (id, row) in rows.iter().enumerate() {
        if id != row.id || !valid(row.path) || previous.is_some_and(|p| p >= row.path) {
            return Err(BindError::InvalidTable);
        }
        if let Some(parent) = parent(row.path)
            && !map
                .get(parent)
                .is_some_and(|(kind, _)| *kind == FileKind::Directory)
        {
            return Err(BindError::MissingParent);
        }
        previous = Some(row.path);
        map.insert(row.path, (row.kind, id));
    }
    let mut capture = BTreeMap::new();
    for file in &prepared.files {
        if capture.insert(file.path, file.bytes).is_some() {
            return Err(BindError::CaptureMismatch);
        }
    }
    let normal: BTreeSet<&[u8]> = rows
        .iter()
        .filter(|r| r.kind == FileKind::File)
        .map(|r| r.path)
        .collect();
    if capture.keys().copied().collect::<BTreeSet<_>>() != normal {
        return Err(BindError::CaptureMismatch);
    }
    let expected = capture
        .keys()
        .filter(|path| manifest_index::classify(path).is_some())
        .count();
    if expected != prepared.manifests.len() {
        return Err(BindError::InvalidManifest);
    }
    let mut seen = BTreeSet::new();
    let mut manifests = Vec::new();
    let mut manifest_kinds = BTreeMap::new();
    for manifest in &prepared.manifests {
        let Some((FileKind::File, id)) = map.get(manifest.path).copied() else {
            return Err(BindError::InvalidManifest);
        };
        if !seen.insert(id)
            || capture.get(manifest.path).copied() != Some(manifest.bytes)
            || manifest_index::classify(manifest.path) != Some(manifest.kind)
        {
            return Err(BindError::InvalidManifest);
        }
        manifest_kinds.insert(manifest.path, manifest.kind);
        let mut entries = Vec::new();
        if let Index::Indexed(items) = &manifest.index {
            let text = std::str::from_utf8(manifest.bytes).map_err(|_| BindError::InvalidEntry)?;
            for item in items {
                if item.key.is_empty()
                    || item.span.start >= item.span.end
                    || text.get(item.span.clone()).is_none()
                {
                    return Err(BindError::InvalidEntry);
                }
                entries.push(BoundEntry {
                    original: item,
                    provisional_toml_key: render(&item.key),
                });
            }
            entries.sort_by(|a, b| {
                (
                    &a.provisional_toml_key,
                    a.original.span.start,
                    a.original.span.end,
                )
                    .cmp(&(
                        &b.provisional_toml_key,
                        b.original.span.start,
                        b.original.span.end,
                    ))
            });
            if entries.windows(2).any(|w| {
                w.first().zip(w.get(1)).is_some_and(|(a, b)| {
                    a.provisional_toml_key == b.provisional_toml_key
                        && a.original.span == b.original.span
                })
            }) {
                return Err(BindError::InvalidEntry);
            }
        }
        manifests.push(BoundManifest {
            file_id: id,
            original: manifest,
            entries,
        });
    }
    manifests.sort_by_key(|m| m.file_id);
    let cargo = bind_project(prepared, &map, &manifest_kinds);
    Ok(Bindings { manifests, cargo })
}
fn bind_project<'p>(
    prepared: &'p Prepared<'_>,
    rows: &BTreeMap<&[u8], (FileKind, usize)>,
    manifests: &BTreeMap<&[u8], ManifestKind>,
) -> Result<BoundProject<'p>, CargoBindError> {
    let cargo = prepared
        .cargo
        .as_ref()
        .map_err(|e| CargoBindError::Unavailable(e.clone()))?;
    let mut packages_sorted: Vec<_> = cargo.project.packages.iter().collect();
    packages_sorted.sort_by(|a, b| a.manifest_path.cmp(&b.manifest_path));
    let mut ids = BTreeMap::new();
    let mut packages = Vec::new();
    for (id, package) in packages_sorted.into_iter().enumerate() {
        let Some((FileKind::File, file_id)) = rows.get(package.manifest_path.as_slice()).copied()
        else {
            return Err(CargoBindError::MissingPackage);
        };
        if manifests.get(package.manifest_path.as_slice()) != Some(&ManifestKind::CargoToml) {
            return Err(CargoBindError::MissingPackage);
        }
        if ids.insert(package.manifest_path.as_slice(), id).is_some() {
            return Err(CargoBindError::ConflictingProject);
        }
        packages.push(BoundPackage {
            package_id: id,
            manifest_file_id: file_id,
            original: package,
        });
    }
    let mut targets = Vec::new();
    if let Observation::Attached(overlay) = &cargo.observation {
        for target in &overlay.targets {
            let package_id = *ids
                .get(target.manifest_path.as_slice())
                .ok_or(CargoBindError::MissingPackage)?;
            let Some((FileKind::File, root_file_id)) =
                rows.get(target.source_path.as_slice()).copied()
            else {
                return Err(CargoBindError::MissingTarget);
            };
            targets.push(BoundTarget {
                target_id: 0,
                package_id,
                root_file_id,
                original: target,
            });
        }
        targets.sort_by(|a, b| {
            (
                &a.original.manifest_path,
                a.original.kind,
                &a.original.name,
                &a.original.source_path,
            )
                .cmp(&(
                    &b.original.manifest_path,
                    b.original.kind,
                    &b.original.name,
                    &b.original.source_path,
                ))
        });
        if targets.windows(2).any(|w| {
            w.first().zip(w.get(1)).is_some_and(|(a, b)| {
                (
                    a.original.manifest_path.as_slice(),
                    a.original.kind,
                    a.original.name.as_str(),
                    a.original.source_path.as_slice(),
                ) == (
                    b.original.manifest_path.as_slice(),
                    b.original.kind,
                    b.original.name.as_str(),
                    b.original.source_path.as_slice(),
                )
            })
        }) {
            return Err(CargoBindError::ConflictingProject);
        }
        for (id, target) in targets.iter_mut().enumerate() {
            target.target_id = id;
        }
    }
    let mut edges = Vec::new();
    for edge in &cargo.project.edges {
        let source_package_id = *ids
            .get(edge.source.as_slice())
            .ok_or(CargoBindError::MissingPackage)?;
        let lexical_target_package_id = match &edge.target {
            Target::CapturedPackage(path) => Some(
                *ids.get(path.as_slice())
                    .ok_or(CargoBindError::MissingPackage)?,
            ),
            _ => None,
        };
        edges.push(BoundEdge {
            source_package_id,
            lexical_target_package_id,
            original: edge,
        });
    }
    edges.sort_by(|a, b| {
        (&a.original.source, &a.original.key, &a.original.raw_path).cmp(&(
            &b.original.source,
            &b.original.key,
            &b.original.raw_path,
        ))
    });
    if edges.windows(2).any(|w| {
        w.first().zip(w.get(1)).is_some_and(|(a, b)| {
            (&a.original.source, &a.original.key, &a.original.raw_path)
                == (&b.original.source, &b.original.key, &b.original.raw_path)
        })
    }) {
        return Err(CargoBindError::ConflictingProject);
    }
    Ok(BoundProject {
        packages,
        targets,
        edges,
        observation: &cargo.observation,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::prepare::{
        CapturedFile, prepare,
        tests::{SMALL, WORKSPACE, row, typed},
    };
    const SMALL_ROWS: &[FileRow<'_>] = &[
        FileRow {
            id: 0,
            path: b"Cargo.lock",
            kind: FileKind::File,
        },
        FileRow {
            id: 1,
            path: b"Cargo.toml",
            kind: FileKind::File,
        },
        FileRow {
            id: 2,
            path: b"src",
            kind: FileKind::Directory,
        },
        FileRow {
            id: 3,
            path: b"src/lib.rs",
            kind: FileKind::File,
        },
    ];
    const WORKSPACE_ROWS: &[FileRow<'_>] = &[
        FileRow {
            id: 0,
            path: b"Cargo.lock",
            kind: FileKind::File,
        },
        FileRow {
            id: 1,
            path: b"Cargo.toml",
            kind: FileKind::File,
        },
        FileRow {
            id: 2,
            path: b"consumer",
            kind: FileKind::Directory,
        },
        FileRow {
            id: 3,
            path: b"consumer/Cargo.toml",
            kind: FileKind::File,
        },
        FileRow {
            id: 4,
            path: b"consumer/src",
            kind: FileKind::Directory,
        },
        FileRow {
            id: 5,
            path: b"consumer/src/lib.rs",
            kind: FileKind::File,
        },
        FileRow {
            id: 6,
            path: b"producer",
            kind: FileKind::Directory,
        },
        FileRow {
            id: 7,
            path: b"producer/Cargo.toml",
            kind: FileKind::File,
        },
        FileRow {
            id: 8,
            path: b"producer/src",
            kind: FileKind::Directory,
        },
        FileRow {
            id: 9,
            path: b"producer/src/lib.rs",
            kind: FileKind::File,
        },
    ];
    #[test]
    fn owned_full_tables_and_metadata() -> Result<(), String> {
        let meta = typed(&row("fixture_math", ""), "\"id-fixture_math\"")?;
        let prep = prepare(SMALL, Some(b"Cargo.toml"), "/capture", Some(&meta))
            .map_err(|e| format!("{e:?}"))?;
        let bound = bind(&prep, SMALL_ROWS).map_err(|e| format!("{e:?}"))?;
        assert_eq!(
            bound
                .manifests
                .iter()
                .map(|m| m.file_id)
                .collect::<Vec<_>>(),
            vec![0, 1]
        );
        let project = bound.cargo.map_err(|e| format!("{e:?}"))?;
        assert_eq!(
            project
                .packages
                .first()
                .map(|p| (p.package_id, p.manifest_file_id)),
            Some((0, 1))
        );
        assert_eq!(
            project
                .targets
                .first()
                .map(|t| (t.package_id, t.root_file_id)),
            Some((0, 3))
        );
        let metadata = typed(
            &format!(
                "{},{}",
                row("producer", "producer/"),
                row("consumer", "consumer/")
            ),
            "\"id-producer\",\"id-consumer\"",
        )?;
        let prep = prepare(WORKSPACE, Some(b"Cargo.toml"), "/capture", Some(&metadata))
            .map_err(|e| format!("{e:?}"))?;
        let bound = bind(&prep, WORKSPACE_ROWS).map_err(|e| format!("{e:?}"))?;
        assert_eq!(
            bound
                .manifests
                .iter()
                .map(|m| m.file_id)
                .collect::<Vec<_>>(),
            vec![0, 1, 3, 7]
        );
        let project = bound.cargo.map_err(|e| format!("{e:?}"))?;
        assert_eq!(
            project
                .packages
                .iter()
                .map(|p| (p.package_id, p.manifest_file_id))
                .collect::<Vec<_>>(),
            vec![(0, 3), (1, 7)]
        );
        assert_eq!(
            project
                .targets
                .iter()
                .map(|t| (t.target_id, t.package_id, t.root_file_id))
                .collect::<Vec<_>>(),
            vec![(0, 0, 5), (1, 1, 9)]
        );
        assert_eq!(
            project
                .edges
                .first()
                .map(|e| (e.source_package_id, e.lexical_target_package_id)),
            Some((0, Some(1)))
        );
        Ok(())
    }
    #[test]
    fn provisional_keys_and_repeated_spans() -> Result<(), String> {
        let text = b"\"a.b\" = 1\na.b = 2\n[[items]]\nname = 'one'\n[[items]]\nname = 'two'\n";
        let files = [CapturedFile {
            path: b"Cargo.toml",
            bytes: text,
        }];
        let prep =
            prepare(&files, Some(b"Cargo.toml"), "/capture", None).map_err(|e| format!("{e:?}"))?;
        let rows = [FileRow {
            id: 0,
            path: b"Cargo.toml",
            kind: FileKind::File,
        }];
        let bound = bind(&prep, &rows).map_err(|e| format!("{e:?}"))?;
        let entries = &bound.manifests.first().ok_or("no manifest")?.entries;
        for e in entries {
            let keys = toml_edit::Key::parse(&e.provisional_toml_key).map_err(|e| e.to_string())?;
            assert_eq!(
                keys.iter().map(|k| k.get()).collect::<Vec<_>>(),
                e.original
                    .key
                    .iter()
                    .map(String::as_str)
                    .collect::<Vec<_>>()
            );
            assert!(text.get(e.original.span.clone()).is_some());
        }
        assert!(entries.iter().any(|e| e.provisional_toml_key == "\"a.b\""));
        assert!(entries.iter().any(|e| e.provisional_toml_key == "a.b"));
        assert_eq!(
            entries
                .iter()
                .filter(|e| e.provisional_toml_key == "items.name")
                .count(),
            2
        );
        Ok(())
    }
    #[test]
    fn table_validation_and_cargo_unavailability() -> Result<(), String> {
        let prep = prepare(SMALL, None, "/capture", None).map_err(|e| format!("{e:?}"))?;
        let bound = bind(&prep, SMALL_ROWS).map_err(|e| format!("{e:?}"))?;
        assert_eq!(bound.manifests.len(), 2);
        assert_eq!(
            bound.cargo,
            Err(CargoBindError::Unavailable(CargoFailure::NoRootSelected))
        );
        let shifted = [
            FileRow {
                id: 0,
                path: b"Cargo.lock",
                kind: FileKind::File,
            },
            FileRow {
                id: 1,
                path: b"Cargo.toml",
                kind: FileKind::File,
            },
            FileRow {
                id: 2,
                path: b"link",
                kind: FileKind::Symlink,
            },
            FileRow {
                id: 3,
                path: b"src",
                kind: FileKind::Directory,
            },
            FileRow {
                id: 4,
                path: b"src/lib.rs",
                kind: FileKind::File,
            },
        ];
        assert_eq!(
            bind(&prep, &shifted)
                .map_err(|e| format!("{e:?}"))?
                .manifests
                .iter()
                .map(|m| m.file_id)
                .collect::<Vec<_>>(),
            vec![0, 1]
        );
        let typed_metadata = typed(&row("fixture_math", ""), "\"id-fixture_math\"")?;
        let mut with_target = prepare(
            SMALL,
            Some(b"Cargo.toml"),
            "/capture",
            Some(&typed_metadata),
        )
        .map_err(|e| format!("{e:?}"))?;
        let shifted_bound = bind(&with_target, &shifted).map_err(|e| format!("{e:?}"))?;
        assert_eq!(
            shifted_bound
                .cargo
                .map_err(|e| format!("{e:?}"))?
                .targets
                .first()
                .map(|t| t.root_file_id),
            Some(4)
        );
        if let Ok(cargo) = &mut with_target.cargo
            && let Observation::Attached(overlay) = &mut cargo.observation
            && let Some(target) = overlay.targets.first_mut()
        {
            target.source_path = b"src/missing.rs".to_vec();
        }
        let unavailable = bind(&with_target, SMALL_ROWS).map_err(|e| format!("{e:?}"))?;
        assert_eq!(unavailable.manifests.len(), 2);
        assert_eq!(unavailable.cargo, Err(CargoBindError::MissingTarget));
        let mut wrong_manifest =
            prepare(SMALL, Some(b"Cargo.toml"), "/capture", None).map_err(|e| format!("{e:?}"))?;
        if let Ok(cargo) = &mut wrong_manifest.cargo
            && let Some(package) = cargo.project.packages.first_mut()
        {
            package.manifest_path = b"src/lib.rs".to_vec();
        }
        let bound_wrong = bind(&wrong_manifest, SMALL_ROWS).map_err(|e| format!("{e:?}"))?;
        assert_eq!(bound_wrong.manifests.len(), 2);
        assert_eq!(bound_wrong.cargo, Err(CargoBindError::MissingPackage));
        let mut duplicate_edge = prepare(WORKSPACE, Some(b"Cargo.toml"), "/capture", None)
            .map_err(|e| format!("{e:?}"))?;
        if let Ok(cargo) = &mut duplicate_edge.cargo
            && let Some(edge) = cargo.project.edges.first().cloned()
        {
            cargo.project.edges.push(edge);
        }
        let bound_duplicate =
            bind(&duplicate_edge, WORKSPACE_ROWS).map_err(|e| format!("{e:?}"))?;
        assert_eq!(bound_duplicate.manifests.len(), 4);
        assert_eq!(
            bound_duplicate.cargo,
            Err(CargoBindError::ConflictingProject)
        );
        let mut wrong = SMALL_ROWS.to_vec();
        if let Some(row) = wrong.get_mut(2) {
            row.kind = FileKind::Symlink;
        }
        assert!(matches!(bind(&prep, &wrong), Err(BindError::MissingParent)));
        let mut bad_id = SMALL_ROWS.to_vec();
        if let Some(row) = bad_id.get_mut(1) {
            row.id = 0;
        }
        assert!(matches!(bind(&prep, &bad_id), Err(BindError::InvalidTable)));
        let mut duplicate = SMALL_ROWS.to_vec();
        if let Some(row) = duplicate.get_mut(1) {
            row.path = b"Cargo.lock";
        }
        assert!(matches!(
            bind(&prep, &duplicate),
            Err(BindError::InvalidTable)
        ));
        assert!(matches!(
            bind(&prep, SMALL_ROWS.get(..3).ok_or("short")?),
            Err(BindError::CaptureMismatch)
        ));
        Ok(())
    }
}
