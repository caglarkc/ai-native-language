//! Lossless MANIFEST input facts from captured normal-file bytes. No filesystem access.
//! Keys retain decoded structural segments. Order is segments then source spans; a future
//! wire encoder must define injective key rendering and re-sort by its encoded bytes.
//! Arrays, including arrays of inline tables, remain whole value spans; inline tables and explicit tables have
//! their own spans plus child entries. Implicit/dotted containers are not synthesized.
use std::ops::Range;
use toml_edit::{Document, Item, Table, Value};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ManifestKind {
    CargoToml,
    CargoLock,
    CargoConfig,
    RustToolchain,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ValueKind {
    Other,
    Dependency,
    DevDependency,
    BuildDependency,
    Workspace,
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Entry {
    pub key: Vec<String>,
    pub span: Range<usize>,
    pub kind: ValueKind,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum RawReason {
    InvalidUtf8,
    InvalidToml,
    LegacyToolchain,
    MissingOrInvalidSpan,
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Index {
    Indexed(Vec<Entry>),
    Raw(RawReason),
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ManifestInput<'a> {
    pub path: &'a [u8],
    pub bytes: &'a [u8],
    pub kind: ManifestKind,
    pub index: Index,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PathError {
    NonCanonical,
}

pub(crate) fn classify(path: &[u8]) -> Option<ManifestKind> {
    let basename = path.rsplit(|b| *b == b'/').next()?;
    match basename {
        b"Cargo.toml" => Some(ManifestKind::CargoToml),
        b"Cargo.lock" => Some(ManifestKind::CargoLock),
        b"rust-toolchain" | b"rust-toolchain.toml" => Some(ManifestKind::RustToolchain),
        b"config" | b"config.toml"
            if path.rsplit(|b| *b == b'/').nth(1) == Some(b".cargo".as_slice()) =>
        {
            Some(ManifestKind::CargoConfig)
        }
        _ => None,
    }
}
fn kind(file: ManifestKind, key: &[String]) -> ValueKind {
    if file != ManifestKind::CargoToml {
        return ValueKind::Other;
    }
    let part = |i| key.get(i).map(String::as_str);
    let group = match (part(0), part(1)) {
        (Some("workspace"), Some("dependencies")) => Some("dependencies"),
        (Some("workspace"), _) => return ValueKind::Workspace,
        (Some("target"), _) if key.len() >= 3 => part(2),
        (Some("target"), _) => None,
        (root, _) => root,
    };
    match group {
        Some("dependencies") => ValueKind::Dependency,
        Some("dev-dependencies") => ValueKind::DevDependency,
        Some("build-dependencies") => ValueKind::BuildDependency,
        _ => ValueKind::Other,
    }
}
fn push(
    out: &mut Vec<Entry>,
    file: ManifestKind,
    key: &[String],
    span: Option<Range<usize>>,
    text: &str,
) -> Result<(), ()> {
    let span = span.ok_or(())?;
    if span.start >= span.end || text.get(span.clone()).is_none() {
        return Err(());
    }
    out.push(Entry {
        key: key.to_vec(),
        kind: kind(file, key),
        span,
    });
    Ok(())
}
fn value(
    v: &Value,
    out: &mut Vec<Entry>,
    file: ManifestKind,
    key: &mut Vec<String>,
    text: &str,
) -> Result<(), ()> {
    if let Some(table) = v.as_inline_table() {
        if !table.is_dotted() {
            push(out, file, key, v.span(), text)?;
        }
        for (name, child) in table.iter() {
            key.push(name.to_owned());
            value(child, out, file, key, text)?;
            key.pop();
        }
    } else {
        push(out, file, key, v.span(), text)?;
    }
    Ok(())
}
fn table(
    t: &Table,
    out: &mut Vec<Entry>,
    file: ManifestKind,
    key: &mut Vec<String>,
    text: &str,
    emit: bool,
) -> Result<(), ()> {
    if emit && !t.is_implicit() && !t.is_dotted() {
        push(out, file, key, t.span(), text)?;
    }
    for (name, item) in t.iter() {
        key.push(name.to_owned());
        match item {
            Item::None => return Err(()),
            Item::Value(v) => value(v, out, file, key, text)?,
            Item::Table(t) => table(t, out, file, key, text, true)?,
            Item::ArrayOfTables(a) => {
                for t in a.iter() {
                    table(t, out, file, key, text, true)?;
                }
            }
        }
        key.pop();
    }
    Ok(())
}
fn legacy_channel(text: &str) -> bool {
    let token = text
        .strip_suffix("\r\n")
        .or_else(|| text.strip_suffix('\n'))
        .unwrap_or(text);
    let named = ["stable", "beta", "nightly"].iter().any(|name| {
        token == *name
            || token
                .strip_prefix(name)
                .is_some_and(|s| s.starts_with('-') && s.len() > 1)
    });
    let version = token.as_bytes().first().is_some_and(u8::is_ascii_digit);
    (named || version)
        && token
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'-' | b'_' | b'.'))
}
/// Index a captured normal file. Unknown names return None; recognized raw files
/// retain their original borrowed bytes and explicit reason. No text is reserialized.
pub fn index<'a>(path: &'a [u8], bytes: &'a [u8]) -> Result<Option<ManifestInput<'a>>, PathError> {
    if path.is_empty()
        || path
            .split(|b| *b == b'/')
            .any(|p| p.is_empty() || p == b"." || p == b".." || p.contains(&0))
    {
        return Err(PathError::NonCanonical);
    }
    let Some(file) = classify(path) else {
        return Ok(None);
    };
    let index = match std::str::from_utf8(bytes) {
        Err(_) => Index::Raw(RawReason::InvalidUtf8),
        Ok(text) => match Document::parse(text) {
            Err(_)
                if path.rsplit(|b| *b == b'/').next() == Some(b"rust-toolchain".as_slice())
                    && legacy_channel(text) =>
            {
                Index::Raw(RawReason::LegacyToolchain)
            }
            Err(_) => Index::Raw(RawReason::InvalidToml),
            Ok(doc) => {
                let mut entries = Vec::new();
                if table(
                    doc.as_table(),
                    &mut entries,
                    file,
                    &mut Vec::new(),
                    text,
                    false,
                )
                .is_err()
                {
                    Index::Raw(RawReason::MissingOrInvalidSpan)
                } else {
                    entries.sort_by(|a, b| {
                        (&a.key, a.span.start, a.span.end).cmp(&(&b.key, b.span.start, b.span.end))
                    });
                    Index::Indexed(entries)
                }
            }
        },
    };
    Ok(Some(ManifestInput {
        path,
        bytes,
        kind: file,
        index,
    }))
}

#[cfg(test)]
mod tests {
    use super::*;
    // Exact bytes from the two owned recipe.json inputs at 8318f3ebb256178e7b7efc6d2d3209683871fa81.
    const SMALL: &[u8] =
        b"[package]\nname = \"fixture_math\"\nversion = \"0.1.0\"\nedition = \"2021\"\n";
    const SMALL_LOCK: &[u8] = b"# This file is automatically @generated by Cargo.\n# It is not intended for manual editing.\nversion = 4\n\n[[package]]\nname = \"fixture_math\"\nversion = \"0.1.0\"\n";
    const ROOT: &[u8] = b"[workspace]\nmembers = [\"producer\", \"consumer\"]\nresolver = \"2\"\n[workspace.package]\nedition = \"2021\"\n";
    const PRODUCER: &[u8] =
        b"[package]\nname = \"producer\"\nversion = \"0.1.0\"\nedition.workspace = true\n";
    const CONSUMER: &[u8] = b"[package]\nname = \"consumer\"\nversion = \"0.1.0\"\nedition.workspace = true\n[dependencies]\nproducer = { path = \"../producer\" }\n";
    const WORKSPACE_LOCK: &[u8] = b"# This file is automatically @generated by Cargo.\n# It is not intended for manual editing.\nversion = 4\n\n[[package]]\nname = \"consumer\"\nversion = \"0.1.0\"\ndependencies = [\n \"producer\",\n]\n\n[[package]]\nname = \"producer\"\nversion = \"0.1.0\"\n";
    fn indexed(path: &[u8], data: &[u8]) -> Result<Vec<Entry>, String> {
        match index(path, data).map_err(|e| format!("{e:?}"))? {
            Some(ManifestInput {
                index: Index::Indexed(entries),
                ..
            }) => Ok(entries),
            other => Err(format!("unexpected {other:?}")),
        }
    }
    #[test]
    fn owned_manifest_and_lock_bytes() -> Result<(), String> {
        for (path, data) in [
            (b"Cargo.toml".as_slice(), SMALL),
            (b"Cargo.lock", SMALL_LOCK),
            (b"nested/Cargo.toml", ROOT),
            (b"producer/Cargo.toml", PRODUCER),
            (b"consumer/Cargo.toml", CONSUMER),
            (b"Cargo.lock", WORKSPACE_LOCK),
        ] {
            let result = index(path, data)
                .map_err(|e| format!("{e:?}"))?
                .ok_or("missing")?;
            assert!(std::ptr::eq(result.path, path) && std::ptr::eq(result.bytes, data));
            let entries = indexed(path, data)?;
            assert!(!entries.is_empty());
            assert!(entries.iter().all(|e| data.get(e.span.clone()).is_some()));
        }
        let entries = indexed(b"Cargo.lock", WORKSPACE_LOCK)?;
        let names: Vec<_> = entries
            .iter()
            .filter(|e| e.key == ["package", "name"])
            .collect();
        assert_eq!(names.len(), 2);
        assert_ne!(
            names.first().map(|e| &e.span),
            names.get(1).map(|e| &e.span)
        );
        assert_eq!(
            names
                .iter()
                .filter_map(|e| WORKSPACE_LOCK.get(e.span.clone()))
                .collect::<Vec<_>>(),
            vec![b"\"consumer\"".as_slice(), b"\"producer\"".as_slice()]
        );
        assert!(entries.iter().all(|e| e.kind == ValueKind::Other));
        let entries = indexed(b"consumer/Cargo.toml", CONSUMER)?;
        assert!(
            entries
                .iter()
                .any(|e| e.key == ["dependencies", "producer", "path"]
                    && e.kind == ValueKind::Dependency
                    && CONSUMER.get(e.span.clone()) == Some(b"\"../producer\"".as_slice()))
        );
        Ok(())
    }
    #[test]
    fn structural_keys_and_classes() -> Result<(), String> {
        let data = b"\"a.b\" = 1\na.b = 2\n[workspace.dependencies]\nfoo = { path = \"foo\" }\n[target.'cfg(unix)'.dev-dependencies]\nbar = \"1\"\n[build-dependencies]\nz = \"1\"\n[target.'cfg(unix)'.workspace]\nx = 1\n[package.metadata.dependencies]\ny = \"2\"\n[workspace.package]\nedition = \"2021\"\n";
        let entries = indexed(b"Cargo.toml", data)?;
        assert!(
            entries
                .iter()
                .any(|e| e.key == ["a.b"] && data.get(e.span.clone()) == Some(b"1".as_slice()))
        );
        assert!(
            entries
                .iter()
                .any(|e| e.key == ["a", "b"] && data.get(e.span.clone()) == Some(b"2".as_slice()))
        );
        assert!(
            entries
                .iter()
                .any(|e| e.key == ["workspace", "dependencies", "foo", "path"]
                    && e.kind == ValueKind::Dependency)
        );
        assert!(entries.iter().any(|e| e.key
            == ["target", "cfg(unix)", "dev-dependencies", "bar"]
            && e.kind == ValueKind::DevDependency));
        assert!(
            entries
                .iter()
                .any(|e| e.key == ["build-dependencies", "z"]
                    && e.kind == ValueKind::BuildDependency)
        );
        assert!(entries.iter().any(
            |e| e.key == ["workspace", "package", "edition"] && e.kind == ValueKind::Workspace
        ));
        assert!(
            entries
                .iter()
                .any(|e| e.key == ["target", "cfg(unix)", "workspace", "x"]
                    && e.kind == ValueKind::Other)
        );
        assert!(
            entries
                .iter()
                .any(|e| e.key == ["package", "metadata", "dependencies", "y"]
                    && e.kind == ValueKind::Other)
        );
        Ok(())
    }
    #[test]
    fn classification_and_raw_reasons() -> Result<(), PathError> {
        assert_eq!(
            index(b"a/.cargo/config.toml", b"")?.map(|m| (m.kind, m.index)),
            Some((ManifestKind::CargoConfig, Index::Indexed(vec![])))
        );
        assert_eq!(
            index(b"x/rust-toolchain", b"stable\n")?.map(|m| m.index),
            Some(Index::Raw(RawReason::LegacyToolchain))
        );
        assert_eq!(
            index(b"Cargo.toml", b"[invalid")?.map(|m| m.index),
            Some(Index::Raw(RawReason::InvalidToml))
        );
        assert_eq!(
            index(b"Cargo.toml", &[255])?.map(|m| m.index),
            Some(Index::Raw(RawReason::InvalidUtf8))
        );
        assert_eq!(
            index(b".cargo/config", b"")?.map(|m| m.kind),
            Some(ManifestKind::CargoConfig)
        );
        assert_eq!(
            index(b"rust-toolchain.toml", b"[toolchain]\nchannel = 'stable'\n")?.map(|m| m.kind),
            Some(ManifestKind::RustToolchain)
        );
        assert_eq!(
            index(b"rust-toolchain.toml", b"stable\n")?.map(|m| m.index),
            Some(Index::Raw(RawReason::InvalidToml))
        );
        assert_eq!(
            index(b"rust-toolchain", b"bad words\nmore words\n")?.map(|m| m.index),
            Some(Index::Raw(RawReason::InvalidToml))
        );
        assert!(index(b"x/config.toml", b"")?.is_none());
        Ok(())
    }
}
