//! Static declarations from caller-provided Cargo manifest text.
//!
//! Workspace membership and Cargo's defaults are deliberately not inferred.

use std::fmt;
use toml_edit::{DocumentMut, Item, TableLike};

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ManifestFacts {
    pub package: Option<PackageFacts>,
    pub workspace_edition: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PackageFacts {
    pub name: Option<String>,
    pub edition: EditionDeclaration,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum EditionDeclaration {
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

impl EditionDeclaration {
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
            let edition = match package.get("edition") {
                None => EditionDeclaration::Absent,
                Some(item) if item.as_str().is_some() => {
                    EditionDeclaration::Literal(string(item, "package.edition")?)
                }
                Some(item) => {
                    let inheritance = table(item, "package.edition")?;
                    if inheritance.len() != 1
                        || inheritance.get("workspace").and_then(Item::as_bool) != Some(true)
                    {
                        return Err(ManifestError {
                            field: "package.edition",
                            detail: "expected a string or workspace = true".into(),
                        });
                    }
                    EditionDeclaration::Workspace
                }
            };
            Ok(PackageFacts { name, edition })
        })
        .transpose()?;
    let workspace_edition = match doc.get("workspace") {
        None => None,
        Some(item) => match table(item, "workspace")?.get("package") {
            None => None,
            Some(item) => table(item, "workspace.package")?
                .get("edition")
                .map(|item| string(item, "workspace.package.edition"))
                .transpose()?,
        },
    };
    Ok(ManifestFacts {
        package,
        workspace_edition,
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
                edition: EditionDeclaration::Literal("2021".into())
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
