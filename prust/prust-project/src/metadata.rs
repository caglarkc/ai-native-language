//! Attach caller-verified typed Cargo metadata v1 as observations; no Cargo command or I/O is performed.
//! Paths use canonical absolute POSIX UTF-8 metadata strings and capture-relative bytes.
//! External non-workspace packages are ignored. The static project is never rewritten.
use crate::project::{CapturedManifest, Membership, ModelError, Project, Value, build_project};
use cargo_metadata::{Metadata, PackageId, TargetKind};
use std::collections::BTreeSet;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Fallback {
    Missing,
    InvalidRoot,
    InconsistentPackages,
    MissingCapture,
    UnsupportedTarget,
    DuplicateTarget,
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Observation {
    Attached(Overlay),
    Fallback(Fallback),
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ResultWithProject {
    pub project: Project,
    pub observation: Observation,
}
#[derive(Debug, Clone, PartialEq, Eq)]
/// Membership and edition are metadata observations; the static model remains authoritative
/// for its own declaration and unresolved-inheritance provenance.
pub enum EditionProvenance {
    CorroboratedStatic,
    ReportedByMetadata,
    Unverified2015,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ObservedPackage {
    pub manifest_path: Vec<u8>,
    pub id: PackageId,
    pub name: String,
    pub edition: String,
    pub edition_provenance: EditionProvenance,
}
/// The ordinal corresponds to P-Rust v0.2 target kind codes.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub enum Kind {
    Lib,
    Bin,
    Test,
    Bench,
    Example,
    Build,
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ObservedTarget {
    pub manifest_path: Vec<u8>,
    pub kind: Kind,
    pub name: String,
    pub source_path: Vec<u8>,
    pub edition: String,
    pub edition_provenance: EditionProvenance,
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Overlay {
    pub packages: Vec<ObservedPackage>,
    pub targets: Vec<ObservedTarget>,
}

fn canonical_absolute(path: &str) -> bool {
    path.starts_with('/')
        && (path == "/"
            || path.strip_prefix('/').is_some_and(|rest| {
                rest.split('/')
                    .all(|c| !c.is_empty() && c != "." && c != ".." && !c.contains(['\0', '\\']))
            }))
}
fn relative(root: &str, path: &str) -> Option<Vec<u8>> {
    if !canonical_absolute(root) || !canonical_absolute(path) {
        return None;
    }
    let suffix = if root == "/" {
        path.strip_prefix('/')?
    } else {
        path.strip_prefix(root)?.strip_prefix('/')?
    };
    if suffix.is_empty() {
        None
    } else {
        Some(suffix.as_bytes().to_vec())
    }
}
fn edition_matches(static_value: &Value, observed: &str) -> bool {
    match static_value {
        Value::Literal(s) | Value::Inherited(s) => s == observed,
        Value::DefaultEdition2015 => observed == "2015",
        Value::Absent | Value::UnresolvedInheritance => true,
    }
}
fn version_matches(static_value: &Value, observed: &str) -> bool {
    match static_value {
        Value::Literal(s) | Value::Inherited(s) => s == observed,
        Value::Absent | Value::UnresolvedInheritance => true,
        Value::DefaultEdition2015 => false,
    }
}
fn kind(kinds: &[TargetKind]) -> Option<Kind> {
    let mut result = None;
    for k in kinds {
        let next = match k {
            TargetKind::Lib
            | TargetKind::RLib
            | TargetKind::DyLib
            | TargetKind::CDyLib
            | TargetKind::StaticLib
            | TargetKind::ProcMacro => Kind::Lib,
            TargetKind::Bin => Kind::Bin,
            TargetKind::Test => Kind::Test,
            TargetKind::Bench => Kind::Bench,
            TargetKind::Example => Kind::Example,
            TargetKind::CustomBuild => Kind::Build,
            _ => return None,
        };
        if result.is_some_and(|old| old != next) {
            return None;
        }
        result = Some(next);
    }
    result
}
/// Returns the unchanged static model and either a validated overlay or a fallback reason.
/// All captured packages must be metadata workspace members; this deliberately narrow rule
/// does not infer workspace membership for captured external packages.
/// `source_files` is the caller-supplied list of captured regular file paths.
/// The caller must supply metadata from a verified Cargo format v1 acquisition. Typed
/// metadata cannot establish the raw version or whether edition fields were present;
/// pass None on missing or failed acquisition. No raw JSON validation occurs here.
pub fn attach(
    root: &str,
    selected_manifest: &[u8],
    manifests: &[CapturedManifest<'_>],
    source_files: &[&[u8]],
    metadata: Option<&Metadata>,
) -> Result<ResultWithProject, ModelError> {
    let project = build_project(selected_manifest, manifests)?;
    let observation = match metadata {
        None => Observation::Fallback(Fallback::Missing),
        Some(metadata) => {
            match overlay(&project, root, selected_manifest, source_files, metadata) {
                Ok(value) => Observation::Attached(value),
                Err(reason) => Observation::Fallback(reason),
            }
        }
    };
    Ok(ResultWithProject {
        project,
        observation,
    })
}
fn overlay(
    project: &Project,
    root: &str,
    selected: &[u8],
    source_files: &[&[u8]],
    metadata: &Metadata,
) -> Result<Overlay, Fallback> {
    let selected_dir = selected
        .strip_suffix(b"Cargo.toml")
        .ok_or(Fallback::InvalidRoot)?;
    let expected = if selected_dir.is_empty() {
        root.to_owned()
    } else {
        let dir = std::str::from_utf8(
            selected_dir
                .strip_suffix(b"/")
                .ok_or(Fallback::InvalidRoot)?,
        )
        .map_err(|_| Fallback::InvalidRoot)?;
        if root == "/" {
            format!("/{dir}")
        } else {
            format!("{root}/{dir}")
        }
    };
    if !canonical_absolute(root)
        || !canonical_absolute(&expected)
        || metadata.workspace_root.as_str() != expected
    {
        return Err(Fallback::InvalidRoot);
    }
    let mut ids = BTreeSet::new();
    for id in &metadata.workspace_members {
        if id.repr.is_empty() || !ids.insert(id.repr.clone()) {
            return Err(Fallback::InconsistentPackages);
        }
    }
    if ids.is_empty() {
        return Err(Fallback::InconsistentPackages);
    }
    if project
        .packages
        .iter()
        .any(|p| p.membership == Membership::StandaloneRoot)
        && ids.len() != 1
    {
        return Err(Fallback::InconsistentPackages);
    }
    let mut seen = BTreeSet::new();
    let mut paths = BTreeSet::new();
    let mut packages = Vec::new();
    let mut targets = Vec::new();
    for pkg in &metadata.packages {
        if !ids.contains(&pkg.id.repr) {
            continue;
        }
        if pkg.source.is_some() || !seen.insert(pkg.id.repr.clone()) {
            return Err(Fallback::InconsistentPackages);
        }
        let path = relative(root, pkg.manifest_path.as_str()).ok_or(Fallback::MissingCapture)?;
        if !paths.insert(path.clone()) {
            return Err(Fallback::InconsistentPackages);
        }
        let static_pkg = project
            .packages
            .iter()
            .find(|p| p.manifest_path == path)
            .ok_or(Fallback::MissingCapture)?;
        let pkg_edition = pkg.edition.as_str();
        if !matches!(pkg_edition, "2015" | "2018" | "2021" | "2024")
            || static_pkg
                .name
                .as_deref()
                .is_some_and(|n| n != pkg.name.as_str())
            || !version_matches(&static_pkg.version, &pkg.version.to_string())
            || !edition_matches(&static_pkg.edition, pkg_edition)
        {
            return Err(Fallback::InconsistentPackages);
        }
        packages.push(ObservedPackage {
            manifest_path: path.clone(),
            id: pkg.id.clone(),
            name: pkg.name.to_string(),
            edition: pkg_edition.to_owned(),
            edition_provenance: if matches!(
                static_pkg.edition,
                Value::UnresolvedInheritance | Value::Absent
            ) {
                if pkg_edition == "2015" {
                    EditionProvenance::Unverified2015
                } else {
                    EditionProvenance::ReportedByMetadata
                }
            } else {
                EditionProvenance::CorroboratedStatic
            },
        });
        for target in &pkg.targets {
            if target.name.is_empty() {
                return Err(Fallback::UnsupportedTarget);
            }
            let edition = target.edition.as_str();
            if !matches!(edition, "2015" | "2018" | "2021" | "2024") {
                return Err(Fallback::UnsupportedTarget);
            }
            let source =
                relative(root, target.src_path.as_str()).ok_or(Fallback::MissingCapture)?;
            if !source_files.iter().any(|p| *p == source) {
                return Err(Fallback::MissingCapture);
            }
            targets.push(ObservedTarget {
                manifest_path: path.clone(),
                kind: kind(&target.kind).ok_or(Fallback::UnsupportedTarget)?,
                name: target.name.clone(),
                source_path: source,
                edition: edition.to_owned(),
                edition_provenance: if edition == "2015" {
                    EditionProvenance::Unverified2015
                } else {
                    EditionProvenance::ReportedByMetadata
                },
            });
        }
    }
    if seen != ids || paths.len() != project.packages.len() {
        return Err(Fallback::InconsistentPackages);
    }
    packages.sort_by(|a, b| a.manifest_path.cmp(&b.manifest_path));
    targets.sort_by(|a, b| {
        (&a.manifest_path, a.kind, &a.name, &a.source_path).cmp(&(
            &b.manifest_path,
            b.kind,
            &b.name,
            &b.source_path,
        ))
    });
    if targets.windows(2).any(|w| {
        w.first().zip(w.get(1)).is_some_and(|(a, b)| {
            (&a.manifest_path, a.kind, &a.name, &a.source_path)
                == (&b.manifest_path, b.kind, &b.name, &b.source_path)
        })
    }) {
        return Err(Fallback::DuplicateTarget);
    }
    Ok(Overlay { packages, targets })
}

#[cfg(test)]
mod tests {
    use super::*;
    use cargo_metadata::MetadataCommand;
    // Manifest bytes from owned 8318f3ebb256178e7b7efc6d2d3209683871fa81 recipes.
    const SMALL: &str =
        "[package]\nname = \"fixture_math\"\nversion = \"0.1.0\"\nedition = \"2021\"\n";
    const ROOT: &str = "[workspace]\nmembers = [\"producer\", \"consumer\"]\nresolver = \"2\"\n[workspace.package]\nedition = \"2021\"\n";
    const PRODUCER: &str =
        "[package]\nname = \"producer\"\nversion = \"0.1.0\"\nedition.workspace = true\n";
    const CONSUMER: &str = "[package]\nname = \"consumer\"\nversion = \"0.1.0\"\nedition.workspace = true\n[dependencies]\nproducer = { path = \"../producer\" }\n";
    // Human-authored data, never generated by executing Cargo metadata.
    fn row(name: &str, dir: &str) -> String {
        format!(
            r#"{{"name":"{name}","version":"0.1.0","id":"id-{name}","dependencies":[],"targets":[{{"name":"{name}","kind":["lib"],"crate_types":["lib"],"src_path":"/capture/{dir}src/lib.rs","edition":"2021"}}],"features":{{}},"manifest_path":"/capture/{dir}Cargo.toml","edition":"2021"}}"#
        )
    }
    fn json(rows: &str, members: &str) -> String {
        format!(
            r#"{{"packages":[{rows}],"workspace_members":[{members}],"resolve":null,"workspace_root":"/capture","target_directory":"/capture/target","version":1}}"#
        )
    }
    #[test]
    fn small_and_workspace_overlays() -> Result<(), ModelError> {
        let small_json = json(&row("fixture_math", ""), "\"id-fixture_math\"");
        let small = attach(
            "/capture",
            b"Cargo.toml",
            &[CapturedManifest {
                path: b"Cargo.toml",
                text: SMALL,
            }],
            &[b"src/lib.rs"],
            MetadataCommand::parse(&small_json).ok().as_ref(),
        )?;
        assert!(matches!(&small.observation, Observation::Attached(v)
            if v.packages.first().is_some_and(|p| p.id.repr == "id-fixture_math" && p.name == "fixture_math" && p.edition == "2021" && p.edition_provenance == EditionProvenance::CorroboratedStatic)
            && v.targets.first().is_some_and(|t| t.name == "fixture_math" && t.kind == Kind::Lib && t.edition == "2021" && t.source_path == b"src/lib.rs")));

        let workspace_json = json(
            &format!(
                "{},{}",
                row("producer", "producer/"),
                row("consumer", "consumer/")
            ),
            "\"id-producer\",\"id-consumer\"",
        );
        let manifests = [
            CapturedManifest {
                path: b"Cargo.toml",
                text: ROOT,
            },
            CapturedManifest {
                path: b"producer/Cargo.toml",
                text: PRODUCER,
            },
            CapturedManifest {
                path: b"consumer/Cargo.toml",
                text: CONSUMER,
            },
        ];
        let result = attach(
            "/capture",
            b"Cargo.toml",
            &manifests,
            &[b"producer/src/lib.rs", b"consumer/src/lib.rs"],
            MetadataCommand::parse(&workspace_json).ok().as_ref(),
        )?;
        assert!(
            matches!(&result.observation, Observation::Attached(v) if v.targets.iter().map(|t| t.manifest_path.as_slice()).collect::<Vec<_>>() == vec![b"consumer/Cargo.toml".as_slice(), b"producer/Cargo.toml".as_slice()])
        );
        assert!(
            result
                .project
                .packages
                .iter()
                .all(|p| p.edition == Value::Inherited("2021".into()))
        );
        assert!(
            matches!(&result.observation, Observation::Attached(v) if v.packages.iter().all(|p| p.edition_provenance == EditionProvenance::CorroboratedStatic) && v.targets.iter().all(|t| t.kind == Kind::Lib && t.edition == "2021" && (t.name == "consumer" && t.source_path == b"consumer/src/lib.rs" || t.name == "producer" && t.source_path == b"producer/src/lib.rs")))
        );
        Ok(())
    }
    #[test]
    fn unresolved_edition_remains_metadata_only() -> Result<(), ModelError> {
        let root = "[workspace]\nmembers=['producer']\n";
        let manifests = [
            CapturedManifest {
                path: b"Cargo.toml",
                text: root,
            },
            CapturedManifest {
                path: b"producer/Cargo.toml",
                text: PRODUCER,
            },
        ];
        let data = json(&row("producer", "producer/"), "\"id-producer\"");
        let result = attach(
            "/capture",
            b"Cargo.toml",
            &manifests,
            &[b"producer/src/lib.rs"],
            MetadataCommand::parse(&data).ok().as_ref(),
        )?;
        assert_eq!(
            result.project.packages.first().map(|p| &p.edition),
            Some(&Value::UnresolvedInheritance)
        );
        assert!(
            matches!(result.observation, Observation::Attached(v) if v.packages.first().is_some_and(|p| p.edition_provenance == EditionProvenance::ReportedByMetadata))
        );
        Ok(())
    }
    #[test]
    fn typed_2015_defaults_are_explicitly_unverified() -> Result<(), ModelError> {
        let good = json(&row("fixture_math", ""), "\"id-fixture_math\"");
        let target_missing = good.replacen(",\"edition\":\"2021\"", "", 1);
        let manifest = [CapturedManifest {
            path: b"Cargo.toml",
            text: SMALL,
        }];
        let metadata = MetadataCommand::parse(&target_missing).ok();
        let result = attach(
            "/capture",
            b"Cargo.toml",
            &manifest,
            &[b"src/lib.rs"],
            metadata.as_ref(),
        )?;
        assert!(
            matches!(result.observation, Observation::Attached(v) if v.targets.first().is_some_and(|t| t.edition == "2015" && t.edition_provenance == EditionProvenance::Unverified2015))
        );
        let missing_package = good.replace(
            "\"manifest_path\":\"/capture/Cargo.toml\",\"edition\":\"2021\"",
            "\"manifest_path\":\"/capture/Cargo.toml\"",
        );
        let metadata = MetadataCommand::parse(&missing_package).ok();
        let result = attach(
            "/capture",
            b"Cargo.toml",
            &manifest,
            &[b"src/lib.rs"],
            metadata.as_ref(),
        )?;
        assert_eq!(
            result.observation,
            Observation::Fallback(Fallback::InconsistentPackages)
        );
        let default_manifest = [CapturedManifest {
            path: b"Cargo.toml",
            text: "[package]\nname='fixture_math'\nversion='0.1.0'\n",
        }];
        let metadata = MetadataCommand::parse(&missing_package).ok();
        let result = attach(
            "/capture",
            b"Cargo.toml",
            &default_manifest,
            &[b"src/lib.rs"],
            metadata.as_ref(),
        )?;
        assert!(
            matches!(result.observation, Observation::Attached(v) if v.packages.first().is_some_and(|p| p.edition == "2015" && p.edition_provenance == EditionProvenance::CorroboratedStatic))
        );
        Ok(())
    }
    #[test]
    fn fallback_keeps_static_project() -> Result<(), ModelError> {
        let manifests = [CapturedManifest {
            path: b"Cargo.toml",
            text: SMALL,
        }];
        let good = json(&row("fixture_math", ""), "\"id-fixture_math\"");
        let base = attach("/capture", b"Cargo.toml", &manifests, &[], None)?;
        assert_eq!(base.observation, Observation::Fallback(Fallback::Missing));
        for (data, root, files, expected) in [
            (
                good.clone(),
                "/other",
                vec![b"src/lib.rs".as_slice()],
                Fallback::InvalidRoot,
            ),
            (good.clone(), "/capture", vec![], Fallback::MissingCapture),
            (
                good.replace("\"edition\":\"2021\"", "\"edition\":\"2018\""),
                "/capture",
                vec![b"src/lib.rs".as_slice()],
                Fallback::InconsistentPackages,
            ),
            (
                good.replace(",\"edition\":\"2021\"", ""),
                "/capture",
                vec![b"src/lib.rs".as_slice()],
                Fallback::InconsistentPackages,
            ),
        ] {
            let result = attach(
                root,
                b"Cargo.toml",
                &manifests,
                &files,
                MetadataCommand::parse(&data).ok().as_ref(),
            )?;
            assert_eq!(result.project, base.project);
            assert_eq!(result.observation, Observation::Fallback(expected));
        }
        Ok(())
    }
}
