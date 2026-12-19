//! Core validation and partial non-core wire validation; unsupported variants are rejected.
use crate::{ReadError, Reader, blob, container, files, read_string_pool, syntax};

#[derive(Clone, Copy, Debug)]
pub struct Limits {
    pub container: container::Limits,
    pub strings: usize,
    pub string_bytes: usize,
    pub blobs: blob::Limits,
    pub files: files::Limits,
    pub syntax: syntax::Limits,
    pub noncore_records: usize,
    pub noncore_record_bytes: usize,
}
#[derive(Debug)]
pub enum Error {
    Container(container::Error),
    Pool(crate::PoolError),
    Blob(blob::Error),
    Files(files::Error),
    Syntax(syntax::Error),
    Read(ReadError),
    Missing,
    NonCoreLimit,
    NoSema,
    ContentReference,
    ExcludedPath,
    StructIndex(crate::struct_index::Error),
    ProjectModel(crate::project_model::Error),
    ImportReport(crate::import_report::Error),
    SemanticWire(crate::semantic_wire::Error),
    Scopes(crate::scopes::Error),
    UnsupportedNonCoreRecord,
}
impl From<container::Error> for Error {
    fn from(e: container::Error) -> Self {
        Self::Container(e)
    }
}
impl From<crate::PoolError> for Error {
    fn from(e: crate::PoolError) -> Self {
        Self::Pool(e)
    }
}
impl From<blob::Error> for Error {
    fn from(e: blob::Error) -> Self {
        Self::Blob(e)
    }
}
impl From<files::Error> for Error {
    fn from(e: files::Error) -> Self {
        Self::Files(e)
    }
}
impl From<syntax::Error> for Error {
    fn from(e: syntax::Error) -> Self {
        Self::Syntax(e)
    }
}
impl From<ReadError> for Error {
    fn from(e: ReadError) -> Self {
        Self::Read(e)
    }
}
#[derive(Debug)]
pub struct Decoded<'a> {
    pub container: container::Container<'a>,
    pub files: Vec<files::Entry>,
    /// File ID and reconstructed bytes, in file table order, for every regular file.
    pub contents: Vec<(usize, Vec<u8>)>,
}
fn section<'a>(c: &container::Container<'a>, kind: u64) -> Result<&'a [u8], Error> {
    c.sections
        .iter()
        .find(|s| s.kind == kind)
        .map(|s| s.data)
        .ok_or(Error::Missing)
}
fn manifest_kind(path: &[u8]) -> Option<u64> {
    let name = path.rsplit(|b| *b == b'/').next()?;
    match name {
        b"Cargo.toml" => Some(0),
        b"Cargo.lock" => Some(1),
        b"config" | b"config.toml"
            if path == b".cargo/config"
                || path.ends_with(b"/.cargo/config")
                || path == b".cargo/config.toml"
                || path.ends_with(b"/.cargo/config.toml") =>
        {
            Some(2)
        }
        b"rust-toolchain" | b"rust-toolchain.toml" => Some(3),
        _ => None,
    }
}
fn noncore(
    data: &[u8],
    kind: u64,
    limits: Limits,
    files: &[files::Entry],
    contents: &[(usize, Vec<u8>)],
    strings: &[&str],
) -> Result<usize, Error> {
    let mut r = Reader::new(data);
    if kind == 13 && r.integer()? != 1 {
        return Ok(0);
    }
    let n = usize::try_from(r.integer()?).map_err(|_| Error::NonCoreLimit)?;
    if n > limits.noncore_records {
        return Err(Error::NonCoreLimit);
    }
    let mut previous: Option<Vec<u64>> = None;
    let mut manifest_ids = std::collections::BTreeSet::new();
    for _ in 0..n {
        let record = r.bytes(limits.noncore_record_bytes)?;
        let mut record = Reader::new(record);
        let key = match kind {
            9 => {
                let file = record.integer()?;
                let manifest_type = record.integer()?;
                if manifest_type > 3 {
                    return Err(Error::UnsupportedNonCoreRecord);
                }
                let index = usize::try_from(file).map_err(|_| Error::ContentReference)?;
                let f = files.get(index).ok_or(Error::ContentReference)?;
                if !matches!(f.payload, files::Payload::File { .. }) {
                    return Err(Error::ContentReference);
                }
                if manifest_kind(&f.path) != Some(manifest_type) {
                    return Err(Error::UnsupportedNonCoreRecord);
                }
                manifest_ids.insert(index);
                let length = contents
                    .iter()
                    .find(|(id, _)| *id == index)
                    .map(|(_, v)| v.len())
                    .ok_or(Error::ContentReference)?;
                let entries =
                    usize::try_from(record.integer()?).map_err(|_| Error::NonCoreLimit)?;
                if entries > limits.noncore_records {
                    return Err(Error::NonCoreLimit);
                }
                let mut previous_entry: Option<(&str, u64, u64)> = None;
                for _ in 0..entries {
                    let string =
                        usize::try_from(record.integer()?).map_err(|_| Error::ContentReference)?;
                    let name = *strings.get(string).ok_or(Error::ContentReference)?;
                    let start = record.integer()?;
                    let end = record.integer()?;
                    let value = record.integer()?;
                    if start > end || end > length as u64 || value > 4 {
                        return Err(Error::UnsupportedNonCoreRecord);
                    }
                    let key = (name, start, end);
                    if previous_entry.is_some_and(|p| p >= key) {
                        return Err(Error::UnsupportedNonCoreRecord);
                    }
                    previous_entry = Some(key);
                }
                vec![file]
            }
            14 => {
                let tag = record.integer()?;
                match tag {
                    2 => {
                        let reason = record.integer()?;
                        let count = record.integer()?;
                        if reason > 9 {
                            return Err(Error::UnsupportedNonCoreRecord);
                        }
                        vec![tag, reason, count]
                    }
                    3 => {
                        let tool = record.integer()?;
                        let version = record.integer()?;
                        if usize::try_from(tool)
                            .ok()
                            .and_then(|i| strings.get(i))
                            .is_none()
                            || usize::try_from(version)
                                .ok()
                                .and_then(|i| strings.get(i))
                                .is_none()
                        {
                            return Err(Error::ContentReference);
                        }
                        vec![tag, tool, version]
                    }
                    _ => return Err(Error::UnsupportedNonCoreRecord),
                }
            }
            _ => return Err(Error::UnsupportedNonCoreRecord),
        };
        record.finish()?;
        if previous.as_ref().is_some_and(|p| p >= &key) {
            return Err(Error::UnsupportedNonCoreRecord);
        }
        previous = Some(key);
    }
    r.finish()?;
    if kind == 9 {
        for (id, entry) in files.iter().enumerate() {
            if matches!(entry.payload, files::Payload::File { .. })
                && manifest_kind(&entry.path).is_some()
                && !manifest_ids.contains(&id)
            {
                return Err(Error::Missing);
            }
        }
    }
    Ok(n)
}
/// Validates core data and supported non-core wire shapes; this is not full semantic validation.
pub fn decode(input: &[u8], limits: Limits) -> Result<Decoded<'_>, Error> {
    let container = container::read(input, limits.container)?;
    let strings = read_string_pool(section(&container, 2)?, limits.strings, limits.string_bytes)?;
    let blobs = blob::read(section(&container, 3)?, limits.blobs)?;
    let files = files::read(
        section(&container, 4)?,
        &blobs,
        container.header.tree_digest,
        limits.files,
    )?;
    for file in &files {
        if container.header.exclusions.iter().any(|excluded| {
            file.path == *excluded
                || file
                    .path
                    .strip_prefix(excluded.as_slice())
                    .is_some_and(|rest| rest.first() == Some(&b'/'))
        }) {
            return Err(Error::ExcludedPath);
        }
    }
    // Reserve the total L0 output budget before cloning any blob references.
    let mut total_bytes = 0usize;
    for file in &files {
        if let files::Payload::File {
            level: 0,
            content_ref,
            ..
        } = &file.payload
        {
            let blob = blobs
                .get(usize::try_from(*content_ref).map_err(|_| Error::ContentReference)?)
                .ok_or(Error::ContentReference)?;
            total_bytes = total_bytes
                .checked_add(blob.len())
                .ok_or(Error::NonCoreLimit)?;
            if total_bytes > limits.syntax.output_bytes {
                return Err(Error::NonCoreLimit);
            }
        }
    }
    let (cst, cst_data) = syntax::read_budget(
        section(&container, 5)?,
        &files,
        &strings,
        2,
        limits.syntax,
        &mut total_bytes,
    )?;
    let (tokens, token_data) = syntax::read_budget(
        section(&container, 6)?,
        &files,
        &strings,
        1,
        limits.syntax,
        &mut total_bytes,
    )?;
    let mut cst_iter = cst_data.into_iter();
    let mut token_iter = token_data.into_iter();
    let mut contents = Vec::new();
    for (id, file) in files.iter().enumerate() {
        if let files::Payload::File {
            level, content_ref, ..
        } = &file.payload
        {
            let data = match level {
                0 => blobs
                    .get(usize::try_from(*content_ref).map_err(|_| Error::ContentReference)?)
                    .ok_or(Error::ContentReference)?
                    .clone(),
                1 => token_iter.next().ok_or(Error::ContentReference)?,
                2 => cst_iter.next().ok_or(Error::ContentReference)?,
                _ => return Err(Error::ContentReference),
            };
            contents.push((id, data));
        }
    }
    let sema = container
        .header
        .contexts
        .first()
        .is_some_and(|c| c.flags & 2 != 0);
    let semantic_context = crate::semantic_wire::Context {
        files: &files,
        strings: &strings,
        cst: &cst,
        tokens: &tokens,
        contexts: container.header.contexts.len(),
        max_records: limits.noncore_records,
        max_bytes: limits.noncore_record_bytes,
    };
    let symbols = crate::semantic_wire::symbols(section(&container, 10)?, &semantic_context)
        .map_err(Error::SemanticWire)?;
    crate::semantic_wire::occurrences(section(&container, 11)?, &semantic_context, &symbols)
        .map_err(Error::SemanticWire)?;
    crate::scopes::validate(
        section(&container, 12)?,
        section(&container, 10)?,
        &semantic_context,
        &contents,
    )
    .map_err(Error::Scopes)?;
    if !sema && !symbols.is_empty() {
        return Err(Error::NoSema);
    }
    if !sema && section(&container, 12)? != [0] {
        return Err(Error::NoSema);
    }
    if !sema && section(&container, 11)? != [0] {
        return Err(Error::NoSema);
    }
    for s in &container.sections {
        if s.kind == 7 {
            crate::struct_index::validate(
                s.data,
                &cst,
                &strings,
                limits.noncore_records,
                limits.noncore_record_bytes,
            )
            .map_err(Error::StructIndex)?;
        } else if s.kind == 8 {
            crate::project_model::validate(
                s.data,
                &files,
                &strings,
                &contents,
                limits.noncore_records,
                limits.noncore_record_bytes,
            )
            .map_err(Error::ProjectModel)?;
        } else if s.kind == 14 {
            crate::import_report::validate(
                s.data,
                crate::import_report::Context {
                    files: &files,
                    contents: &contents,
                    strings: &strings,
                    cst: &cst,
                    tokens: &tokens,
                    sema,
                    max_records: limits.noncore_records,
                    max_bytes: limits.noncore_record_bytes,
                },
            )
            .map_err(Error::ImportReport)?;
        } else if s.kind == 9 {
            let count = noncore(s.data, s.kind, limits, &files, &contents, &strings)?;
            if !sema && (10..=12).contains(&s.kind) && count != 0 {
                return Err(Error::NoSema);
            }
        } else if s.kind == 13 {
            if !sema {
                return Err(Error::NoSema);
            }
            crate::scopes::cache(s.data, &semantic_context, &contents).map_err(Error::Scopes)?;
        }
    }
    Ok(Decoded {
        container,
        files,
        contents,
    })
}
/// Encode a supplied container and validate all core data before returning it.
pub fn encode(container: &container::Container<'_>, limits: Limits) -> Result<Vec<u8>, Error> {
    let bytes = container::write(container, limits.container)?;
    decode(&bytes, limits)?;
    Ok(bytes)
}

#[cfg(test)]
mod tests {
    use super::{Limits, decode, encode, manifest_kind, noncore};
    use crate::{
        blob,
        container::{self, Container, Context, Header, Section},
        files::{self, Entry, Payload},
        syntax::{self, Chunk, Record},
        write_string_pool,
    };
    use sha2::{Digest, Sha256};
    fn limits() -> Limits {
        Limits {
            container: container::Limits {
                items: 100,
                bytes: 1024,
            },
            strings: 10,
            string_bytes: 100,
            blobs: blob::Limits {
                blobs: 10,
                total_bytes: 100,
            },
            files: files::Limits {
                entries: 10,
                path_bytes: 100,
                target_bytes: 100,
            },
            syntax: syntax::Limits {
                chunks: 10,
                records: 100,
                depth: 10,
                output_bytes: 100,
            },
            noncore_records: 10,
            noncore_record_bytes: 100,
        }
    }
    proptest::proptest! {
        #[test]
        fn arbitrary_input_never_panics(input in proptest::collection::vec(proptest::num::u8::ANY, 0..4096)) {
            let _ = decode(&input, limits());
        }
    }
    #[test]
    fn manifest_aliases_match_only_expected_paths() {
        for path in [
            b".cargo/config".as_slice(),
            b".cargo/config.toml",
            b"sub/.cargo/config",
            b"sub/.cargo/config.toml",
        ] {
            assert_eq!(manifest_kind(path), Some(2));
        }
        for path in [
            b"rust-toolchain".as_slice(),
            b"rust-toolchain.toml",
            b"sub/rust-toolchain",
            b"sub/rust-toolchain.toml",
        ] {
            assert_eq!(manifest_kind(path), Some(3));
        }
        for path in [
            b"config.toml".as_slice(),
            b"notcargo/config.toml",
            b"rust-toolchain.toml.bak",
        ] {
            assert_eq!(manifest_kind(path), None);
        }
    }
    #[test]
    fn manifest_and_report_records_validate_wire_fields() {
        let entry = Entry {
            path: b"Cargo.toml".to_vec(),
            mode: 0,
            payload: Payload::File {
                level: 0,
                edition: 0,
                content_ref: 0,
                content_hash: [0; 32],
            },
        };
        let files = vec![entry];
        let contents = vec![(0, b"abc".to_vec())];
        assert!(noncore(&[1, 3, 0, 0, 0], 9, limits(), &files, &contents, &[]).is_ok());
        assert!(noncore(&[1, 3, 0, 4, 0], 9, limits(), &files, &contents, &[]).is_err());
        assert!(noncore(&[1, 0], 9, limits(), &files, &contents, &[]).is_err());
        assert!(noncore(&[1, 3, 2, 1, 4], 14, limits(), &files, &contents, &[]).is_ok());
        assert!(noncore(&[1, 3, 2, 10, 4], 14, limits(), &files, &contents, &[]).is_err());
    }
    #[test]
    fn complete_package_all_levels_roundtrips() {
        let lim = limits();
        let raw = b"raw".to_vec();
        let blobs = vec![raw.clone()];
        let entry = |path: &[u8], level, hash| Entry {
            path: path.to_vec(),
            mode: 0o644,
            payload: Payload::File {
                level,
                edition: 3,
                content_ref: 0,
                content_hash: hash,
            },
        };
        let files = vec![
            entry(b"a", 0, Sha256::digest(&raw).into()),
            entry(b"b", 1, Sha256::digest(b"x").into()),
            entry(b"c", 2, Sha256::digest(b"x").into()),
        ];
        let cst = vec![Chunk {
            file: 2,
            records: vec![
                Record::Node {
                    kind: 269,
                    children: 1,
                },
                Record::Token {
                    kind: 118,
                    string: 0,
                },
            ],
        }];
        let tokens = vec![Chunk {
            file: 1,
            records: vec![Record::Token {
                kind: 118,
                string: 0,
            }],
        }];
        let pool = write_string_pool(&["x"]).unwrap_or_else(|e| panic!("{e:?}"));
        let blob = blob::write(&[&raw], lim.blobs).unwrap_or_else(|e| panic!("{e:?}"));
        let file_table =
            files::write(&files, &blobs, lim.files).unwrap_or_else(|e| panic!("{e:?}"));
        let cst_data =
            syntax::write(&cst, &files, &["x"], 2, lim.syntax).unwrap_or_else(|e| panic!("{e:?}"));
        let token_data = syntax::write(&tokens, &files, &["x"], 1, lim.syntax)
            .unwrap_or_else(|e| panic!("{e:?}"));
        let payloads: Vec<(u64, &[u8])> = vec![
            (2, &pool),
            (3, &blob),
            (4, &file_table),
            (5, &cst_data),
            (6, &token_data),
            (7, &[0]),
            (8, &[0]),
            (9, &[0]),
            (10, &[0]),
            (11, &[0]),
            (12, &[0]),
            (14, &[0]),
        ];
        let container = Container {
            header: Header {
                minor: 2,
                rustc: "rust".into(),
                ra: "ra".into(),
                kind_version: 1,
                tree_digest: files::tree_digest(&files),
                exclusions: vec![],
                contexts: vec![Context {
                    target: "x86_64-unknown-linux-gnu".into(),
                    flags: 0,
                    features: vec![],
                    cfg: vec![],
                }],
            },
            sections: payloads
                .into_iter()
                .map(|(kind, data)| Section {
                    kind,
                    critical: true,
                    data,
                })
                .collect(),
        };
        let bytes = encode(&container, lim).unwrap_or_else(|e| panic!("{e:?}"));
        let decoded = decode(&bytes, lim).unwrap_or_else(|e| panic!("{e:?}"));
        assert_eq!(
            decoded.contents,
            vec![(0, raw.clone()), (1, b"x".to_vec()), (2, b"x".to_vec())]
        );
        assert_eq!(
            encode(&decoded.container, lim).unwrap_or_else(|e| panic!("{e:?}")),
            bytes
        );
        let mut bounded = lim;
        bounded.syntax.output_bytes = 4;
        assert!(decode(&bytes, bounded).is_err());
        let mut invalid = container.clone();
        if let Some(s) = invalid.sections.iter_mut().find(|s| s.kind == 7) {
            s.data = &[1, 0];
        }
        assert!(encode(&invalid, lim).is_err());
        let repeated = vec![
            entry(b"a", 0, Sha256::digest(&raw).into()),
            entry(b"b", 0, Sha256::digest(&raw).into()),
        ];
        let repeated_table =
            files::write(&repeated, &blobs, lim.files).unwrap_or_else(|e| panic!("{e:?}"));
        let mut repeated_container = container.clone();
        repeated_container.header.tree_digest = files::tree_digest(&repeated);
        for s in &mut repeated_container.sections {
            if s.kind == 4 {
                s.data = &repeated_table;
            }
            if s.kind == 5 || s.kind == 6 {
                s.data = &[0];
            }
        }
        let repeated_bytes = encode(&repeated_container, lim).unwrap_or_else(|e| panic!("{e:?}"));
        bounded.syntax.output_bytes = 5;
        assert!(decode(&repeated_bytes, bounded).is_err());
        let mut broken = bytes.clone();
        if let Some(last) = broken.last_mut() {
            *last ^= 1;
        }
        assert!(decode(&broken, lim).is_err());
        let mut wrong = container.clone();
        if let Some(s) = wrong.sections.iter_mut().find(|s| s.kind == 10) {
            s.data = &[1, 0];
        }
        assert!(encode(&wrong, lim).is_err());
    }
}
