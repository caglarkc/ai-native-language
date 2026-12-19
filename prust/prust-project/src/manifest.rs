//! Static declarations from caller-provided Cargo manifest text.
//!
//! Workspace membership and Cargo's defaults are deliberately not inferred.

use std::fmt;
use toml_edit::{DocumentMut, Item, TableLike};

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ManifestFacts {
    pub package: Option<PackageFacts>,
    pub workspace_edition: Option<String>,
    pub workspace_version: Option<String>,
    pub has_workspace: bool,
    pub has_exclude: bool,
    /// Decoded TOML member strings in order; globs are not expanded. None means absent.
    pub workspace_members: Option<Vec<String>>,
    /// Explicit root [dependencies] paths only; keys may be aliases.
    pub dependency_paths: Vec<DependencyPath>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DependencyPath {
    /// Manifest key, not a resolved package identity.
    pub key: String,
    /// Decoded TOML path string, without normalization or traversal.
    pub path: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PackageFacts {
    pub name: Option<String>,
    pub edition: EditionDeclaration,
    pub version: EditionDeclaration,
    pub has_workspace_override: bool,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum InheritableDeclaration {
    Absent,
    Literal(String),
    /// The caller must establish workspace membership and provide its declaration.
    Workspace,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ResolvedEdition<'a> {
    Absent,
    Literal(&'a str),
    UnresolvedWorkspace,
}

pub use InheritableDeclaration as EditionDeclaration;

impl InheritableDeclaration {
    /// Resolve only against an edition supplied for a caller-verified workspace.
    #[must_use]
    pub fn with_workspace<'a>(&'a self, workspace_edition: Option<&'a str>) -> ResolvedEdition<'a> {
        match self {
            Self::Absent => ResolvedEdition::Absent,
            Self::Literal(value) => ResolvedEdition::Literal(value),
            Self::Workspace => workspace_edition.map_or(
                ResolvedEdition::UnresolvedWorkspace,
                ResolvedEdition::Literal,
            ),
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ManifestError {
    pub field: &'static str,
    pub detail: String,
}

impl fmt::Display for ManifestError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}: {}", self.field, self.detail)
    }
}
impl std::error::Error for ManifestError {}

fn table<'a>(item: &'a Item, field: &'static str) -> Result<&'a dyn TableLike, ManifestError> {
    item.as_table_like().ok_or_else(|| ManifestError {
        field,
        detail: "expected a table".into(),
    })
}
fn string(item: &Item, field: &'static str) -> Result<String, ManifestError> {
    item.as_str()
        .map(str::to_owned)
        .ok_or_else(|| ManifestError {
            field,
            detail: "expected a string".into(),
        })
}

fn declaration(
    item: Option<&Item>,
    field: &'static str,
) -> Result<EditionDeclaration, ManifestError> {
    match item {
        None => Ok(EditionDeclaration::Absent),
        Some(item) if item.as_str().is_some() => {
            Ok(EditionDeclaration::Literal(string(item, field)?))
        }
        Some(item) => {
            let inheritance = table(item, field)?;
            if inheritance.len() == 1
                && inheritance.get("workspace").and_then(Item::as_bool) == Some(true)
            {
                Ok(EditionDeclaration::Workspace)
            } else {
                Err(ManifestError {
                    field,
                    detail: "expected a string or workspace = true".into(),
                })
            }
        }
    }
}

fn parse_members(item: &Item) -> Result<Vec<String>, ManifestError> {
    let invalid = || ManifestError {
        field: "workspace.members",
        detail: "expected an array of strings".into(),
    };
    item.as_array()
        .ok_or_else(invalid)?
        .iter()
        .map(|value| value.as_str().map(str::to_owned).ok_or_else(invalid))
        .collect()
}

/// Parse declarations without accessing the filesystem or invoking Cargo.
pub fn parse_manifest(text: &str) -> Result<ManifestFacts, ManifestError> {
    let doc = text.parse::<DocumentMut>().map_err(|error| ManifestError {
        field: "manifest",
        detail: error.to_string(),
    })?;
    let package = doc
        .get("package")
        .map(|item| {
            let package = table(item, "package")?;
            let name = package
                .get("name")
                .map(|item| string(item, "package.name"))
                .transpose()?;
            let edition = declaration(package.get("edition"), "package.edition")?;
            let version = declaration(package.get("version"), "package.version")?;
            let has_workspace_override = package.get("workspace").is_some();
            Ok(PackageFacts {
                name,
                edition,
                version,
                has_workspace_override,
            })
        })
        .transpose()?;
    let workspace = doc
        .get("workspace")
        .map(|item| table(item, "workspace"))
        .transpose()?;
    let workspace_package = workspace
        .and_then(|w| w.get("package"))
        .map(|p| table(p, "workspace.package"))
        .transpose()?;
    let workspace_edition = workspace_package
        .and_then(|p| p.get("edition"))
        .map(|item| string(item, "workspace.package.edition"))
        .transpose()?;
    let workspace_version = workspace_package
        .and_then(|p| p.get("version"))
        .map(|item| string(item, "workspace.package.version"))
        .transpose()?;
    let has_workspace = workspace.is_some();
    let has_exclude = workspace.is_some_and(|w| w.get("exclude").is_some());
    let workspace_members = workspace
        .and_then(|workspace| workspace.get("members"))
        .map(parse_members)
        .transpose()?;
    let mut dependency_paths = Vec::new();
    if let Some(item) = doc.get("dependencies") {
        for (key, declaration) in table(item, "dependencies")?.iter() {
            if let Some(path) = declaration
                .as_table_like()
                .and_then(|fields| fields.get("path"))
            {
                dependency_paths.push(DependencyPath {
                    key: key.to_owned(),
                    path: string(path, "dependencies.path")?,
                });
            }
        }
    }
    Ok(ManifestFacts {
        package,
        workspace_edition,
        workspace_version,
        has_workspace,
        has_exclude,
        workspace_members,
        dependency_paths,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn standalone_and_absent_declarations() -> Result<(), ManifestError> {
        let facts = parse_manifest("[package]\nname = 'sample'\nedition = \"2021\"\n")?;
        assert_eq!(
            facts.package,
            Some(PackageFacts {
                name: Some("sample".into()),
                edition: EditionDeclaration::Literal("2021".into()),
                version: EditionDeclaration::Absent,
                has_workspace_override: false
            })
        );
        let facts = parse_manifest("[package]\nname = 'sample'\n")?;
        assert_eq!(
            facts.package.map(|p| p.edition),
            Some(EditionDeclaration::Absent)
        );
        Ok(())
    }

    #[test]
    fn virtual_workspace_and_member_inheritance() -> Result<(), ManifestError> {
        let root = parse_manifest(
            "[workspace]\nmembers = ['one', 'two']\n[workspace.package]\nedition = '2024'\n",
        )?;
        assert_eq!(root.package, None);
        assert_eq!(root.workspace_edition.as_deref(), Some("2024"));
        for text in [
            "[package]\nname = 'one'\nedition.workspace = true\n",
            "[package]\nname = 'one'\nedition = { workspace = true }\n",
        ] {
            let member = parse_manifest(text)?;
            let edition = member.package.as_ref().map(|p| &p.edition);
            assert_eq!(edition, Some(&EditionDeclaration::Workspace));
            if let Some(edition) = edition {
                assert_eq!(
                    edition.with_workspace(None),
                    ResolvedEdition::UnresolvedWorkspace
                );
                assert_eq!(
                    edition.with_workspace(root.workspace_edition.as_deref()),
                    ResolvedEdition::Literal("2024")
                );
            }
        }
        Ok(())
    }

    // Exact Cargo.toml bytes in recipe.json at 8318f3ebb256178e7b7efc6d2d3209683871fa81,
    // tests/prust-fixtures/project/roundtrip-workspace-path-dependency/input/recipe.json.
    #[test]
    fn pinned_workspace_manifest_declarations() -> Result<(), ManifestError> {
        let root = parse_manifest(
            "[workspace]\nmembers = [\"producer\", \"consumer\"]\nresolver = \"2\"\n[workspace.package]\nedition = \"2021\"\n",
        )?;
        let producer = parse_manifest(
            "[package]\nname = \"producer\"\nversion = \"0.1.0\"\nedition.workspace = true\n",
        )?;
        let consumer = parse_manifest(
            "[package]\nname = \"consumer\"\nversion = \"0.1.0\"\nedition.workspace = true\n[dependencies]\nproducer = { path = \"../producer\" }\n",
        )?;
        assert_eq!(
            root.workspace_members,
            Some(vec!["producer".into(), "consumer".into()])
        );
        assert!(producer.dependency_paths.is_empty());
        assert_eq!(
            consumer.dependency_paths,
            vec![DependencyPath {
                key: "producer".into(),
                path: "../producer".into()
            }]
        );
        Ok(())
    }

    #[test]
    fn scoped_declarations_and_errors() -> Result<(), ManifestError> {
        let facts = parse_manifest(
            "[workspace]\nmembers = []\n[dependencies]\nregistry = '1'\ninherited = { workspace = true }\n[dependencies.alias]\npackage = 'other'\npath = './somewhere'\n",
        )?;
        assert_eq!(facts.workspace_members, Some(vec![]));
        assert_eq!(
            facts.dependency_paths,
            vec![DependencyPath {
                key: "alias".into(),
                path: "./somewhere".into()
            }]
        );
        assert_eq!(parse_manifest("")?.workspace_members, None);
        for (text, field) in [
            ("[workspace]\nmembers = [1]", "workspace.members"),
            ("[dependencies]\nx = { path = 42 }", "dependencies.path"),
        ] {
            assert_eq!(parse_manifest(text).err().map(|e| e.field), Some(field));
        }
        Ok(())
    }

    #[test]
    fn malformed_declarations_report_field() {
        for (text, field) in [
            ("[package]\nname = 1", "package.name"),
            ("[package]\nedition.workspace = false", "package.edition"),
            (
                "[workspace.package]\nedition = 2024",
                "workspace.package.edition",
            ),
            ("[package", "manifest"),
        ] {
            assert_eq!(parse_manifest(text).err().map(|e| e.field), Some(field));
        }
    }
}
