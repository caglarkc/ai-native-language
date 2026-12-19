//! In-memory P-Rust v0.2 container framing. Section contents require separate validation.
use crate::{ReadError, Reader, write_u64};
use sha2::{Digest, Sha256};

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Context {
    pub target: String,
    pub flags: u64,
    pub features: Vec<String>,
    pub cfg: Vec<String>,
}
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Header {
    pub minor: u64,
    pub rustc: String,
    pub ra: String,
    pub kind_version: u64,
    pub tree_digest: [u8; 32],
    pub exclusions: Vec<Vec<u8>>,
    pub contexts: Vec<Context>,
}
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Section<'a> {
    pub kind: u64,
    pub critical: bool,
    pub data: &'a [u8],
}
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Container<'a> {
    pub header: Header,
    pub sections: Vec<Section<'a>>,
}
/// All limits are caller-selected, including the maximum size of each text or path.
#[derive(Clone, Copy, Debug)]
pub struct Limits {
    pub items: usize,
    pub bytes: usize,
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Error {
    Read(ReadError),
    Magic,
    Version,
    Path,
    Order,
    Context,
    Flags,
    Section,
    MissingSection,
    Range,
    Hash,
}
impl From<ReadError> for Error {
    fn from(value: ReadError) -> Self {
        Self::Read(value)
    }
}
fn count(reader: &mut Reader<'_>, limit: usize) -> Result<usize, Error> {
    let n = usize::try_from(reader.integer()?).map_err(|_| ReadError::LimitExceeded)?;
    if n > limit {
        return Err(ReadError::LimitExceeded.into());
    }
    Ok(n)
}
fn raw<'a>(reader: &mut Reader<'a>, n: usize) -> Result<&'a [u8], Error> {
    let result = reader.remaining.get(..n).ok_or(ReadError::Truncated)?;
    reader.remaining = reader.remaining.get(n..).ok_or(ReadError::Truncated)?;
    Ok(result)
}
fn path_ok(path: &[u8]) -> bool {
    !path.is_empty()
        && !path.contains(&0)
        && path
            .split(|b| *b == b'/')
            .all(|p| !p.is_empty() && p != b"." && p != b"..")
}
fn texts(reader: &mut Reader<'_>, limits: Limits) -> Result<Vec<String>, Error> {
    let n = count(reader, limits.items)?;
    let mut values: Vec<String> = Vec::new();
    for _ in 0..n {
        let value = reader.text(limits.bytes)?;
        if value.is_empty()
            || values
                .last()
                .is_some_and(|last| last.as_bytes() >= value.as_bytes())
        {
            return Err(Error::Order);
        }
        values.push(value.to_owned());
    }
    Ok(values)
}
fn context_bytes(c: &Context, out: &mut Vec<u8>) {
    put_bytes(c.target.as_bytes(), out);
    write_u64(c.flags, out);
    for list in [&c.features, &c.cfg] {
        write_u64(list.len() as u64, out);
        for item in list {
            put_bytes(item.as_bytes(), out);
        }
    }
}
fn put_bytes(bytes: &[u8], out: &mut Vec<u8>) {
    write_u64(bytes.len() as u64, out);
    out.extend_from_slice(bytes);
}
fn valid_target(s: &str) -> bool {
    s.split('-').all(|part| {
        !part.is_empty()
            && part
                .bytes()
                .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_')
    })
}
fn check_sections(sections: &[Section<'_>]) -> Result<(), Error> {
    let mut previous = 1;
    for section in sections {
        if section.kind <= previous {
            return Err(Error::Order);
        }
        previous = section.kind;
        match section.kind {
            2..=12 | 14 if !section.critical => return Err(Error::Flags),
            13 if section.critical => return Err(Error::Flags),
            15.. if section.critical => return Err(Error::Section),
            _ => {}
        }
    }
    for required in (2..=12).chain(std::iter::once(14)) {
        if !sections.iter().any(|s| s.kind == required) {
            return Err(Error::MissingSection);
        }
    }
    Ok(())
}
/// Validate framing and all payload hashes. This does not validate payload records.
pub fn read(input: &[u8], limits: Limits) -> Result<Container<'_>, Error> {
    let mut r = Reader::new(input);
    if raw(&mut r, 8)? != b"PRUST02\0" {
        return Err(Error::Magic);
    }
    if r.integer()? != 0 {
        return Err(Error::Version);
    }
    let minor = r.integer()?;
    if minor < 2 {
        return Err(Error::Version);
    }
    let rustc = r.text(limits.bytes)?.to_owned();
    let ra = r.text(limits.bytes)?.to_owned();
    let kind_version = r.integer()?;
    let tree_digest: [u8; 32] = raw(&mut r, 32)?.try_into().map_err(|_| Error::Range)?;
    let n = count(&mut r, limits.items)?;
    let mut exclusions: Vec<Vec<u8>> = Vec::new();
    for _ in 0..n {
        let path = r.bytes(limits.bytes)?;
        if !path_ok(path) {
            return Err(Error::Path);
        }
        if exclusions.last().is_some_and(|p| p.as_slice() >= path) {
            return Err(Error::Order);
        }
        exclusions.push(path.to_vec());
    }
    let n = count(&mut r, limits.items)?;
    if n == 0 {
        return Err(Error::Context);
    }
    let mut contexts = Vec::new();
    let mut previous: Option<Vec<u8>> = None;
    let mut common = None;
    for _ in 0..n {
        let target = r.text(limits.bytes)?.to_owned();
        let flags = r.integer()?;
        if !valid_target(&target) || flags & !31 != 0 {
            return Err(Error::Context);
        }
        if common.is_some_and(|c| c != flags & 18) {
            return Err(Error::Context);
        }
        common = Some(flags & 18);
        let context = Context {
            target,
            flags,
            features: texts(&mut r, limits)?,
            cfg: texts(&mut r, limits)?,
        };
        let mut encoded = Vec::new();
        context_bytes(&context, &mut encoded);
        if previous.as_ref().is_some_and(|p| p >= &encoded) {
            return Err(Error::Order);
        }
        previous = Some(encoded);
        contexts.push(context);
    }
    let n = count(&mut r, limits.items)?;
    let mut entries = Vec::new();
    for _ in 0..n {
        let kind = r.integer()?;
        let flags = r.integer()?;
        if flags > 1 {
            return Err(Error::Flags);
        }
        let offset = usize::try_from(r.integer()?).map_err(|_| Error::Range)?;
        let len = usize::try_from(r.integer()?).map_err(|_| Error::Range)?;
        let hash: [u8; 32] = raw(&mut r, 32)?.try_into().map_err(|_| Error::Range)?;
        entries.push((kind, flags != 0, offset, len, hash));
    }
    let mut offset = input
        .len()
        .checked_sub(r.remaining.len())
        .ok_or(Error::Range)?;
    let mut sections = Vec::new();
    for (kind, critical, start, len, hash) in entries {
        if start != offset {
            return Err(Error::Range);
        }
        offset = start.checked_add(len).ok_or(Error::Range)?;
        let data = input.get(start..offset).ok_or(Error::Range)?;
        let computed: [u8; 32] = Sha256::digest(data).into();
        if computed != hash {
            return Err(Error::Hash);
        }
        sections.push(Section {
            kind,
            critical,
            data,
        });
    }
    if offset != input.len() {
        return Err(Error::Range);
    }
    check_sections(&sections)?;
    Ok(Container {
        header: Header {
            minor,
            rustc,
            ra,
            kind_version,
            tree_digest,
            exclusions,
            contexts,
        },
        sections,
    })
}
/// Encode framing with fixed-point offsets, and validate the produced header and directory.
pub fn write(container: &Container<'_>, limits: Limits) -> Result<Vec<u8>, Error> {
    check_sections(&container.sections)?;
    let h = &container.header;
    let mut prefix = b"PRUST02\0".to_vec();
    write_u64(0, &mut prefix);
    write_u64(h.minor, &mut prefix);
    put_bytes(h.rustc.as_bytes(), &mut prefix);
    put_bytes(h.ra.as_bytes(), &mut prefix);
    write_u64(h.kind_version, &mut prefix);
    prefix.extend_from_slice(&h.tree_digest);
    write_u64(h.exclusions.len() as u64, &mut prefix);
    for p in &h.exclusions {
        put_bytes(p, &mut prefix);
    }
    write_u64(h.contexts.len() as u64, &mut prefix);
    for c in &h.contexts {
        context_bytes(c, &mut prefix);
    }
    write_u64(container.sections.len() as u64, &mut prefix);
    let mut first = prefix.len();
    loop {
        let mut directory = Vec::new();
        let mut offset = first;
        for s in &container.sections {
            write_u64(s.kind, &mut directory);
            write_u64(u64::from(s.critical), &mut directory);
            write_u64(
                u64::try_from(offset).map_err(|_| Error::Range)?,
                &mut directory,
            );
            write_u64(
                u64::try_from(s.data.len()).map_err(|_| Error::Range)?,
                &mut directory,
            );
            directory.extend_from_slice(&Sha256::digest(s.data));
            offset = offset.checked_add(s.data.len()).ok_or(Error::Range)?;
        }
        let next = prefix
            .len()
            .checked_add(directory.len())
            .ok_or(Error::Range)?;
        if next == first {
            let mut out = prefix;
            out.extend(directory);
            for s in &container.sections {
                out.extend_from_slice(s.data);
            }
            read(&out, limits)?;
            return Ok(out);
        }
        first = next;
    }
}

#[cfg(test)]
mod tests {
    use super::{Container, Context, Error, Header, Limits, Section, read, write};
    fn sample() -> Container<'static> {
        Container {
            header: Header {
                minor: 2,
                rustc: "rust".into(),
                ra: "ra".into(),
                kind_version: 1,
                tree_digest: [0; 32],
                exclusions: vec![b".git".to_vec(), b"target".to_vec()],
                contexts: vec![Context {
                    target: "x86_64-unknown-linux-gnu".into(),
                    flags: 1,
                    features: vec![],
                    cfg: vec![],
                }],
            },
            sections: (2..=12)
                .chain(std::iter::once(14))
                .map(|kind| Section {
                    kind,
                    critical: true,
                    data: b"\0",
                })
                .collect(),
        }
    }
    const LIMITS: Limits = Limits {
        items: 100,
        bytes: 1024,
    };
    #[test]
    fn framing_roundtrip_and_hash() {
        let input = sample();
        let encoded = write(&input, LIMITS).unwrap_or_else(|e| panic!("{e:?}"));
        assert_eq!(read(&encoded, LIMITS), Ok(input));
        let mut damaged = encoded.clone();
        if let Some(last) = damaged.last_mut() {
            *last ^= 1;
        }
        assert_eq!(read(&damaged, LIMITS), Err(Error::Hash));
        assert!(
            read(
                encoded
                    .get(..encoded.len().saturating_sub(1))
                    .unwrap_or_default(),
                LIMITS
            )
            .is_err()
        );
        let mut trailing = encoded;
        trailing.push(0);
        assert_eq!(read(&trailing, LIMITS), Err(Error::Range));
    }
    #[test]
    fn invalid_headers_and_directories_are_rejected() {
        let mut input = sample();
        input.header.contexts.clear();
        assert_eq!(write(&input, LIMITS), Err(Error::Context));
        let mut input = sample();
        input.header.exclusions.push(b"../bad".to_vec());
        assert_eq!(write(&input, LIMITS), Err(Error::Path));
        let mut input = sample();
        if let Some(context) = input.header.contexts.first_mut() {
            context.flags = 32;
        }
        assert_eq!(write(&input, LIMITS), Err(Error::Context));
        let mut input = sample();
        input.sections.pop();
        assert_eq!(write(&input, LIMITS), Err(Error::MissingSection));
        let mut input = sample();
        input.sections.push(Section {
            kind: 15,
            critical: true,
            data: b"",
        });
        assert_eq!(write(&input, LIMITS), Err(Error::Section));
        let mut input = sample();
        input.sections.push(Section {
            kind: 15,
            critical: false,
            data: b"",
        });
        assert!(write(&input, LIMITS).is_ok());
    }
}
