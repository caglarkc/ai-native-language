//! Capture-relative lexical candidates, never filesystem or Rust name resolution.
//! The caller verifies the occurrence, source file, active cfg and scope. In particular,
//! inline scopes, alternative path attributes and cfg_attr require caller verification.
use crate::source_links::{Argument, LinkKind, SourceLink};

/// Per-occurrence context: `occurrence` must equal the exact input link, including spans.
/// `module_dir` is caller-verified: parent for crate roots/mod.rs, or the verified
/// module directory for other files. Each module scope asserts that the caller has
/// verified its active cfg, inline scope, and all applicable overrides. Default
/// asserts there is no active override. Override is for a non-inline module only.
pub struct Context<'a> {
    pub source_file: &'a [u8],
    pub occurrence: &'a SourceLink,
    pub scope: Scope<'a>,
}
pub enum Scope<'a> {
    Unknown,
    ModuleDefault {
        module_dir: &'a [u8],
    },
    ModuleOverride {
        attribute: &'a SourceLink,
    },
    /// Caller verifies this is the physical source file containing the occurrence.
    Include,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Certainty {
    VerifiedModuleContext,
    UnverifiedMacroBinding,
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Candidate {
    Unresolved,
    Missing {
        certainty: Certainty,
    },
    Unique {
        path: Vec<u8>,
        certainty: Certainty,
    },
    Ambiguous {
        paths: Vec<Vec<u8>>,
        certainty: Certainty,
    },
}

fn canonical(path: &[u8], allow_empty: bool) -> bool {
    if path.is_empty() {
        return allow_empty;
    }
    path.split(|b| *b == b'/')
        .all(|part| !part.is_empty() && part != b"." && part != b".." && !part.contains(&0))
}
fn parent(path: &[u8]) -> &[u8] {
    path.iter()
        .rposition(|b| *b == b'/')
        .and_then(|i| path.get(..i))
        .unwrap_or(b"")
}
fn join(dir: &[u8], value: &str) -> Option<Vec<u8>> {
    if !canonical(dir, true)
        || value.is_empty()
        || value.starts_with('/')
        || value.contains(['\\', ':', '\0'])
    {
        return None;
    }
    let mut pieces: Vec<&[u8]> = if dir.is_empty() {
        Vec::new()
    } else {
        dir.split(|b| *b == b'/').collect()
    };
    for part in value.as_bytes().split(|b| *b == b'/') {
        match part {
            b"." => {}
            b"" | b".." => return None,
            _ => pieces.push(part),
        }
    }
    if pieces.is_empty() {
        return None;
    }
    Some(pieces.join(&b'/'))
}
fn compare(paths: Vec<Vec<u8>>, captured: &[&[u8]], certainty: Certainty) -> Candidate {
    let mut matches: Vec<Vec<u8>> = paths
        .into_iter()
        .filter(|p| captured.contains(&p.as_slice()))
        .collect();
    matches.sort();
    matches.dedup();
    match matches.as_slice() {
        [] => Candidate::Missing { certainty },
        [path] => Candidate::Unique {
            path: path.clone(),
            certainty,
        },
        _ => Candidate::Ambiguous {
            paths: matches,
            certainty,
        },
    }
}
/// Match only against caller-supplied capture-relative regular-file paths. `Missing`
/// means absent from this capture, not absent from the filesystem. Macro results are
/// lexical only: a bare macro may be shadowed. Overrides are evaluated through
/// the owning module occurrence; this does not bind or emit a wire target.
/// The borrowed occurrence and its raw text and spans are never modified.
#[must_use]
pub fn match_candidate(link: &SourceLink, context: &Context<'_>, captured: &[&[u8]]) -> Candidate {
    if link != context.occurrence
        || !canonical(context.source_file, false)
        || !captured.contains(&context.source_file)
        || captured.iter().any(|p| !canonical(p, false))
    {
        return Candidate::Unresolved;
    }
    match (&link.kind, &context.scope, &link.argument) {
        (LinkKind::Module, Scope::ModuleDefault { module_dir }, Argument::ModuleName(name)) => {
            if name.is_empty() || name.starts_with("r#") || name.contains(['/', '\\', ':']) {
                return Candidate::Unresolved;
            }
            let Some(a) = join(module_dir, &format!("{name}.rs")) else {
                return Candidate::Unresolved;
            };
            let Some(b) = join(module_dir, &format!("{name}/mod.rs")) else {
                return Candidate::Unresolved;
            };
            compare(vec![a, b], captured, Certainty::VerifiedModuleContext)
        }
        (LinkKind::Module, Scope::ModuleOverride { attribute }, Argument::ModuleName(name)) => {
            if attribute.kind != LinkKind::PathAttribute
                || attribute.module.as_deref() != Some(name.as_str())
                || attribute.span.start < link.span.start
                || attribute.span.start >= attribute.span.end
                || attribute.span.end > link.span.end
                || attribute.span.end > link.raw_span.start
            {
                return Candidate::Unresolved;
            }
            let Argument::Literal(path) = &attribute.argument else {
                return Candidate::Unresolved;
            };
            let Some(path) = join(parent(context.source_file), path) else {
                return Candidate::Unresolved;
            };
            compare(vec![path], captured, Certainty::VerifiedModuleContext)
        }
        (
            LinkKind::Include
            | LinkKind::IncludeStr
            | LinkKind::IncludeBytes
            | LinkKind::DocIncludeStr,
            Scope::Include,
            Argument::Literal(value),
        ) => {
            let Some(path) = join(parent(context.source_file), value) else {
                return Candidate::Unresolved;
            };
            compare(vec![path], captured, Certainty::UnverifiedMacroBinding)
        }
        _ => Candidate::Unresolved,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::source_links::{RustEdition, source_links};

    #[test]
    fn scoped_modules_match_capture_only() -> Result<(), String> {
        let links = source_links("mod foo;", RustEdition::E2021).map_err(|e| format!("{e:?}"))?;
        let link = links.first().ok_or("missing module")?;
        let context = Context {
            source_file: b"src/lib.rs",
            occurrence: link,
            scope: Scope::ModuleDefault { module_dir: b"src" },
        };
        let certainty = Certainty::VerifiedModuleContext;
        assert_eq!(
            match_candidate(link, &context, &[b"src/lib.rs"]),
            Candidate::Missing { certainty }
        );
        assert_eq!(
            match_candidate(link, &context, &[b"src/lib.rs", b"src/foo.rs"]),
            Candidate::Unique {
                path: b"src/foo.rs".to_vec(),
                certainty
            }
        );
        assert_eq!(
            match_candidate(
                link,
                &context,
                &[b"src/lib.rs", b"src/foo.rs", b"src/foo/mod.rs"]
            ),
            Candidate::Ambiguous {
                paths: vec![b"src/foo.rs".to_vec(), b"src/foo/mod.rs".to_vec()],
                certainty
            }
        );
        let other_source = "// other module\nmod foo;";
        let other_links =
            source_links(other_source, RustEdition::E2021).map_err(|e| format!("{e:?}"))?;
        let other = other_links.first().ok_or("missing other module")?;
        let common: &[&[u8]] = &[
            b"src/lib.rs",
            b"src/outer.rs",
            b"src/foo.rs",
            b"src/outer/foo.rs",
            b"src/other:valid\\name",
        ];
        let other_context = Context {
            source_file: b"src/outer.rs",
            occurrence: other,
            scope: Scope::ModuleDefault {
                module_dir: b"src/outer",
            },
        };
        assert_eq!(
            match_candidate(link, &context, common),
            Candidate::Unique {
                path: b"src/foo.rs".to_vec(),
                certainty
            }
        );
        assert_eq!(
            match_candidate(other, &other_context, common),
            Candidate::Unique {
                path: b"src/outer/foo.rs".to_vec(),
                certainty
            }
        );
        assert_eq!(
            match_candidate(other, &context, common),
            Candidate::Unresolved
        );
        let nested = Context {
            source_file: b"src/outer.rs",
            occurrence: link,
            scope: Scope::ModuleDefault {
                module_dir: b"src/outer",
            },
        };
        assert_eq!(
            match_candidate(
                link,
                &nested,
                &[b"src/outer.rs", b"src/foo.rs", b"src/outer/foo/mod.rs"]
            ),
            Candidate::Unique {
                path: b"src/outer/foo/mod.rs".to_vec(),
                certainty
            }
        );
        let modrs = Context {
            source_file: b"src/outer/mod.rs",
            occurrence: link,
            scope: Scope::ModuleDefault {
                module_dir: b"src/outer",
            },
        };
        assert_eq!(
            match_candidate(link, &modrs, &[b"src/outer/mod.rs", b"src/outer/foo.rs"]),
            Candidate::Unique {
                path: b"src/outer/foo.rs".to_vec(),
                certainty
            }
        );
        Ok(())
    }
    #[test]
    fn overrides_are_associated_by_occurrence_span() -> Result<(), String> {
        let source = "#[cfg(feature = \"a\")] #[path = \"special.rs\"] mod foo; #[cfg(feature = \"b\")] mod foo;";
        let links = source_links(source, RustEdition::E2021).map_err(|e| format!("{e:?}"))?;
        let modules: Vec<_> = links
            .iter()
            .filter(|l| l.kind == LinkKind::Module)
            .collect();
        let attr = links
            .iter()
            .find(|l| l.kind == LinkKind::PathAttribute)
            .ok_or("missing attr")?;
        let first = modules.first().ok_or("missing first")?;
        let second = modules.get(1).ok_or("missing second")?;
        let context = Context {
            source_file: b"src/outer.rs",
            occurrence: first,
            scope: Scope::ModuleOverride { attribute: attr },
        };
        let files: &[&[u8]] = &[b"src/outer.rs", b"src/special.rs", b"src/outer/foo.rs"];
        assert_eq!(
            match_candidate(first, &context, files),
            Candidate::Unique {
                path: b"src/special.rs".to_vec(),
                certainty: Certainty::VerifiedModuleContext
            }
        );
        let wrong = Context {
            source_file: b"src/outer.rs",
            occurrence: second,
            scope: Scope::ModuleOverride { attribute: attr },
        };
        assert_eq!(
            match_candidate(second, &wrong, files),
            Candidate::Unresolved
        );
        assert_eq!(
            match_candidate(second, &context, files),
            Candidate::Unresolved
        );
        Ok(())
    }
    #[test]
    fn includes_are_unverified_and_unknown_context_stays_unresolved() -> Result<(), String> {
        let source = "// é\nconst S: &str = include_str!(\"./hello.txt\"); include!(concat!(env!(\"OUT_DIR\"), \"/generated.rs\"));";
        let links = source_links(source, RustEdition::E2021).map_err(|e| format!("{e:?}"))?;
        let literal = links
            .iter()
            .find(|l| l.kind == LinkKind::IncludeStr)
            .ok_or("missing literal")?;
        let dynamic = links
            .iter()
            .find(|l| l.kind == LinkKind::Include)
            .ok_or("missing dynamic")?;
        let original = (*literal).clone();
        let files: &[&[u8]] = &[b"src/lib.rs", b"src/hello.txt"];
        let context = Context {
            source_file: b"src/lib.rs",
            occurrence: literal,
            scope: Scope::Include,
        };
        assert_eq!(
            match_candidate(literal, &context, files),
            Candidate::Unique {
                path: b"src/hello.txt".to_vec(),
                certainty: Certainty::UnverifiedMacroBinding
            }
        );
        assert_eq!(literal, &original);
        assert_eq!(
            source.get(literal.raw_span.clone()),
            Some(literal.raw.as_str())
        );
        assert_eq!(
            source.get(literal.span.clone()),
            Some("include_str!(\"./hello.txt\")")
        );
        let unknown = Context {
            source_file: b"src/lib.rs",
            occurrence: literal,
            scope: Scope::Unknown,
        };
        assert_eq!(
            match_candidate(literal, &unknown, files),
            Candidate::Unresolved
        );
        let dynamic_context = Context {
            source_file: b"src/lib.rs",
            occurrence: dynamic,
            scope: Scope::Include,
        };
        assert_eq!(
            match_candidate(dynamic, &dynamic_context, files),
            Candidate::Unresolved
        );
        Ok(())
    }
}
