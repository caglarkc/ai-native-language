//! Partial Cargo project facts from explicitly captured manifests, without filesystem access.
//! Dependency targets are lexical captured-manifest matches, not Cargo validation of
//! package names, renames, versions, or compatibility.
use crate::manifest::{InheritableDeclaration, ManifestError, ManifestFacts, parse_manifest};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CapturedManifest<'a> {
    pub path: &'a [u8],
    pub text: &'a str,
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ModelError {
    InvalidPath(Vec<u8>),
    DuplicatePath(Vec<u8>),
    MissingRoot,
    Manifest { path: Vec<u8>, error: ManifestError },
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Membership {
    Root,
    StandaloneRoot,
    ExplicitMember,
    Unverified,
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Value {
    Literal(String),
    Inherited(String),
    DefaultEdition2015,
    Absent,
    UnresolvedInheritance,
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Package {
    /// Stable package identity; package order is ascending raw manifest path bytes.
    pub manifest_path: Vec<u8>,
    pub name: Option<String>,
    pub version: Value,
    pub edition: Value,
    pub membership: Membership,
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Target {
    CapturedPackage(Vec<u8>),
    Absolute,
    OutsideCapture,
    MissingPackage,
    Unsupported,
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Edge {
    /// Source package identity; targets are lexical matches, not Cargo resolution.
    pub source: Vec<u8>,
    pub key: String,
    pub raw_path: String,
    pub target: Target,
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum MemberStatus {
    Verified(Vec<u8>),
    Unsupported,
    MissingOrAmbiguous,
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Member {
    pub declaration: String,
    pub status: MemberStatus,
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Project {
    pub packages: Vec<Package>,
    pub edges: Vec<Edge>,
    pub members: Vec<Member>,
}

// Only canonical capture-relative paths are accepted as identities.
fn valid(path: &[u8]) -> bool {
    !path.is_empty()
        && path
            .split(|b| *b == b'/')
            .all(|c| !c.is_empty() && c != b"." && c != b".." && !c.contains(&0))
        && path.rsplit(|b| *b == b'/').next() == Some(b"Cargo.toml".as_slice())
}
fn parent(path: &[u8]) -> &[u8] {
    path.iter()
        .rposition(|b| *b == b'/')
        .and_then(|i| path.get(..i))
        .unwrap_or(b"")
}
fn join(base: &[u8], raw: &str) -> Result<Vec<u8>, Target> {
    if raw.is_empty() || raw.contains(['\0', '\\']) {
        return Err(Target::Unsupported);
    }
    if raw.starts_with('/') {
        return Err(Target::Absolute);
    }
    let mut parts: Vec<&[u8]> = if base.is_empty() {
        Vec::new()
    } else {
        base.split(|b| *b == b'/').collect()
    };
    for part in raw.as_bytes().split(|b| *b == b'/') {
        match part {
            b"" | b"." => {}
            b".." => {
                if parts.pop().is_none() {
                    return Err(Target::OutsideCapture);
                }
            }
            _ => parts.push(part),
        }
    }
    parts.push(b"Cargo.toml");
    Ok(parts.join(&b'/'))
}
fn value(decl: &InheritableDeclaration, inherited: Option<&str>, verified: bool) -> Value {
    match decl {
        InheritableDeclaration::Literal(s) => Value::Literal(s.clone()),
        InheritableDeclaration::Absent => Value::Absent,
        InheritableDeclaration::Workspace if verified => inherited
            .map_or(Value::UnresolvedInheritance, |s| {
                Value::Inherited(s.to_owned())
            }),
        InheritableDeclaration::Workspace => Value::UnresolvedInheritance,
    }
}
fn descendant(dir: &[u8], path: &[u8]) -> bool {
    dir.is_empty()
        || path
            .strip_prefix(dir)
            .is_some_and(|suffix| suffix.starts_with(b"/"))
}
fn nested_workspace(
    manifests: &BTreeMap<Vec<u8>, ManifestFacts>,
    root: &[u8],
    path: &[u8],
) -> bool {
    manifests.iter().any(|(other, facts)| {
        facts.has_workspace
            && other != root
            && other != path
            && descendant(parent(root), other)
            && descendant(parent(other), path)
    })
}
/// Construct a partial model. The root and all paths are capture-relative canonical bytes.
/// Only explicit literal workspace members are verified; Cargo discovery and globs are not performed.
pub fn build_project(
    root_path: &[u8],
    inputs: &[CapturedManifest<'_>],
) -> Result<Project, ModelError> {
    let mut manifests = BTreeMap::new();
    for input in inputs {
        if !valid(input.path) {
            return Err(ModelError::InvalidPath(input.path.to_vec()));
        }
        if manifests.contains_key(input.path) {
            return Err(ModelError::DuplicatePath(input.path.to_vec()));
        }
        let facts = parse_manifest(input.text).map_err(|error| ModelError::Manifest {
            path: input.path.to_vec(),
            error,
        })?;
        manifests.insert(input.path.to_vec(), facts);
    }
    let root = manifests.get(root_path).ok_or(ModelError::MissingRoot)?;
    let candidates: Vec<_> = root
        .workspace_members
        .iter()
        .flatten()
        .map(|member| {
            let result = if member.contains(['*', '?', '[', ']']) {
                Err(Target::Unsupported)
            } else {
                join(parent(root_path), member)
            };
            (member, result)
        })
        .collect();
    let mut counts = BTreeMap::new();
    for (_, candidate) in &candidates {
        if let Ok(path) = candidate {
            *counts.entry(path.clone()).or_insert(0usize) += 1;
        }
    }
    let mut verified = BTreeSet::new();
    let members = candidates
        .into_iter()
        .map(|(member, candidate)| {
            let status = match candidate {
                Err(Target::Unsupported) => MemberStatus::Unsupported,
                Err(_) => MemberStatus::MissingOrAmbiguous,
                Ok(path) => {
                    let matching = manifests.get(&path);
                    let eligible = counts.get(&path) == Some(&1)
                        && !root.has_exclude
                        && descendant(parent(root_path), &path)
                        && !nested_workspace(&manifests, root_path, &path)
                        && matching.is_some_and(|f| {
                            !f.has_workspace
                                && f.package
                                    .as_ref()
                                    .is_some_and(|p| !p.has_workspace_override)
                        });
                    if eligible {
                        verified.insert(path.clone());
                        MemberStatus::Verified(path)
                    } else {
                        MemberStatus::MissingOrAmbiguous
                    }
                }
            };
            Member {
                declaration: member.clone(),
                status,
            }
        })
        .collect();
    let mut packages = Vec::new();
    for (path, facts) in &manifests {
        if let Some(package) = &facts.package {
            let membership = if path == root_path
                && facts.has_workspace
                && !package.has_workspace_override
            {
                Membership::Root
            } else if path == root_path && !facts.has_workspace && !package.has_workspace_override {
                Membership::StandaloneRoot
            } else if verified.contains(path) {
                Membership::ExplicitMember
            } else {
                Membership::Unverified
            };
            let inheritance_allowed =
                matches!(membership, Membership::Root | Membership::ExplicitMember);
            let edition = if package.edition == InheritableDeclaration::Absent {
                Value::DefaultEdition2015
            } else {
                value(
                    &package.edition,
                    root.workspace_edition.as_deref(),
                    inheritance_allowed,
                )
            };
            packages.push(Package {
                manifest_path: path.clone(),
                name: package.name.clone(),
                version: value(
                    &package.version,
                    root.workspace_version.as_deref(),
                    inheritance_allowed,
                ),
                edition,
                membership,
            });
        }
    }
    let mut edges = Vec::new();
    for (path, facts) in &manifests {
        if facts.package.is_none() {
            continue;
        }
        for dep in &facts.dependency_paths {
            let target = match join(parent(path), &dep.path) {
                Err(reason) => reason,
                Ok(target) if manifests.get(&target).is_some_and(|f| f.package.is_some()) => {
                    Target::CapturedPackage(target)
                }
                Ok(_) => Target::MissingPackage,
            };
            edges.push(Edge {
                source: path.clone(),
                key: dep.key.clone(),
                raw_path: dep.path.clone(),
                target,
            });
        }
    }
    edges.sort_by(|a, b| (&a.source, &a.key, &a.raw_path).cmp(&(&b.source, &b.key, &b.raw_path)));
    Ok(Project {
        packages,
        edges,
        members,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    // Exact manifest bytes from recipe.json at 8318f3ebb256178e7b7efc6d2d3209683871fa81.
    const SMALL: &str =
        "[package]\nname = \"fixture_math\"\nversion = \"0.1.0\"\nedition = \"2021\"\n";
    const ROOT: &str = "[workspace]\nmembers = [\"producer\", \"consumer\"]\nresolver = \"2\"\n[workspace.package]\nedition = \"2021\"\n";
    const PRODUCER: &str =
        "[package]\nname = \"producer\"\nversion = \"0.1.0\"\nedition.workspace = true\n";
    const CONSUMER: &str = "[package]\nname = \"consumer\"\nversion = \"0.1.0\"\nedition.workspace = true\n[dependencies]\nproducer = { path = \"../producer\" }\n";
    #[test]
    fn captured_fixtures() -> Result<(), ModelError> {
        let small = build_project(
            b"Cargo.toml",
            &[CapturedManifest {
                path: b"Cargo.toml",
                text: SMALL,
            }],
        )?;
        assert_eq!(
            small
                .packages
                .first()
                .map(|p| (&p.name, &p.version, &p.edition)),
            Some((
                &Some("fixture_math".into()),
                &Value::Literal("0.1.0".into()),
                &Value::Literal("2021".into())
            ))
        );
        assert_eq!(
            small
                .packages
                .first()
                .map(|p| (&p.manifest_path, &p.membership)),
            Some((&b"Cargo.toml".to_vec(), &Membership::StandaloneRoot))
        );
        let project = build_project(
            b"Cargo.toml",
            &[
                CapturedManifest {
                    path: b"producer/Cargo.toml",
                    text: PRODUCER,
                },
                CapturedManifest {
                    path: b"Cargo.toml",
                    text: ROOT,
                },
                CapturedManifest {
                    path: b"consumer/Cargo.toml",
                    text: CONSUMER,
                },
            ],
        )?;
        assert_eq!(
            project
                .packages
                .iter()
                .map(|p| (&p.manifest_path, &p.membership, &p.edition))
                .collect::<Vec<_>>(),
            vec![
                (
                    &b"consumer/Cargo.toml".to_vec(),
                    &Membership::ExplicitMember,
                    &Value::Inherited("2021".into())
                ),
                (
                    &b"producer/Cargo.toml".to_vec(),
                    &Membership::ExplicitMember,
                    &Value::Inherited("2021".into())
                )
            ]
        );
        assert_eq!(
            project.edges,
            vec![Edge {
                source: b"consumer/Cargo.toml".to_vec(),
                key: "producer".into(),
                raw_path: "../producer".into(),
                target: Target::CapturedPackage(b"producer/Cargo.toml".to_vec())
            }]
        );
        Ok(())
    }
    #[test]
    fn alias_is_a_manifest_key() -> Result<(), ModelError> {
        let consumer = "[package]\nname='consumer'\n[dependencies]\nalias = { package = 'producer', path = '../producer' }\n";
        let project = build_project(
            b"Cargo.toml",
            &[
                CapturedManifest {
                    path: b"Cargo.toml",
                    text: ROOT,
                },
                CapturedManifest {
                    path: b"consumer/Cargo.toml",
                    text: consumer,
                },
                CapturedManifest {
                    path: b"producer/Cargo.toml",
                    text: PRODUCER,
                },
            ],
        )?;
        assert_eq!(
            project.edges.first().map(|e| (&e.key, &e.target)),
            Some((
                &"alias".to_owned(),
                &Target::CapturedPackage(b"producer/Cargo.toml".to_vec())
            ))
        );
        Ok(())
    }
    #[test]
    fn standalone_and_unusable_paths_remain_unresolved() -> Result<(), ModelError> {
        let text = "[package]\nname='one'\nversion.workspace=true\nedition.workspace=true\n[dependencies]\nempty={path=''}\nselfref={path='./'}\n";
        let result = build_project(
            b"Cargo.toml",
            &[CapturedManifest {
                path: b"Cargo.toml",
                text,
            }],
        )?;
        let package = result.packages.first().ok_or(ModelError::MissingRoot)?;
        assert_eq!(package.membership, Membership::StandaloneRoot);
        assert_eq!(package.version, Value::UnresolvedInheritance);
        assert_eq!(package.edition, Value::UnresolvedInheritance);
        assert_eq!(
            result.edges.first().map(|e| &e.target),
            Some(&Target::Unsupported)
        );
        assert_eq!(
            result.edges.last().map(|e| &e.target),
            Some(&Target::CapturedPackage(b"Cargo.toml".to_vec()))
        );
        Ok(())
    }

    #[test]
    fn partial_inputs_stay_unresolved() -> Result<(), ModelError> {
        let root = "[workspace]\nmembers = ['x', './x', 'crates/*']\n[workspace.package]\nedition = '2021'\n";
        let member = "[package]\nname = 'x'\nversion.workspace = true\nedition.workspace = true\n[dependencies]\nalias = { package = 'real', path = '../../elsewhere' }\n";
        let model = build_project(
            b"Cargo.toml",
            &[
                CapturedManifest {
                    path: b"Cargo.toml",
                    text: root,
                },
                CapturedManifest {
                    path: b"x/Cargo.toml",
                    text: member,
                },
            ],
        )?;
        let package = model.packages.first().ok_or(ModelError::MissingRoot)?;
        assert_eq!(package.membership, Membership::Unverified);
        assert_eq!(package.edition, Value::UnresolvedInheritance);
        assert_eq!(package.version, Value::UnresolvedInheritance);
        assert_eq!(
            model.edges.first().map(|e| (&e.key, &e.target)),
            Some((&"alias".to_owned(), &Target::OutsideCapture))
        );
        assert_eq!(
            model.members.last().map(|m| &m.status),
            Some(&MemberStatus::Unsupported)
        );
        assert!(matches!(
            build_project(
                b"Cargo.toml",
                &[
                    CapturedManifest {
                        path: b"Cargo.toml",
                        text: root
                    },
                    CapturedManifest {
                        path: b"Cargo.toml",
                        text: root
                    }
                ]
            ),
            Err(ModelError::DuplicatePath(_))
        ));
        Ok(())
    }
}
