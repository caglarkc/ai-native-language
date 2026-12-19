//! IMPORT_REPORT wire and structural validation.
use crate::{
    ReadError, Reader,
    files::{Entry, Payload},
    syntax::{Chunk, Record},
};
use std::collections::BTreeSet;
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Error {
    Read(ReadError),
    Limit,
    Tag,
    Field,
    Reference,
    Order,
    Missing,
}
impl From<ReadError> for Error {
    fn from(e: ReadError) -> Self {
        Self::Read(e)
    }
}
#[derive(Eq, PartialEq, Ord, PartialOrd)]
enum Part {
    Num(u64),
    Bytes(Vec<u8>),
}
fn file(files: &[Entry], id: u64) -> Result<&Entry, Error> {
    files
        .get(usize::try_from(id).map_err(|_| Error::Reference)?)
        .ok_or(Error::Reference)
}
fn string<'a>(strings: &[&'a str], id: u64) -> Result<&'a str, Error> {
    strings
        .get(usize::try_from(id).map_err(|_| Error::Reference)?)
        .copied()
        .ok_or(Error::Reference)
}
fn valid_path(path: &[u8]) -> bool {
    !path.is_empty()
        && !path.contains(&0)
        && path
            .split(|b| *b == b'/')
            .all(|c| !c.is_empty() && c != b"." && c != b"..")
}
fn unknown(
    chunks: &[Chunk],
    level: u64,
    set: &mut BTreeSet<(u64, u64, u64, u64)>,
) -> Result<(), Error> {
    for chunk in chunks {
        let mut token = 0u64;
        for (ordinal, record) in chunk.records.iter().enumerate() {
            match record {
                Record::Node { kind, .. } if *kind == 334 => {
                    set.insert((
                        chunk.file,
                        level,
                        0,
                        u64::try_from(ordinal).map_err(|_| Error::Limit)?,
                    ));
                }
                Record::Token { kind, .. } => {
                    if *kind == 334 {
                        set.insert((chunk.file, level, 1, token));
                    }
                    token = token.checked_add(1).ok_or(Error::Limit)?;
                }
                _ => {}
            }
        }
    }
    Ok(())
}
/// Validate record fields and available core references; no external analysis is performed.
pub struct Context<'a> {
    pub files: &'a [Entry],
    pub contents: &'a [(usize, Vec<u8>)],
    pub strings: &'a [&'a str],
    pub cst: &'a [Chunk],
    pub tokens: &'a [Chunk],
    pub sema: bool,
    pub max_records: usize,
    pub max_bytes: usize,
}
pub fn validate(data: &[u8], context: Context<'_>) -> Result<(), Error> {
    let Context {
        files,
        contents,
        strings,
        cst,
        tokens,
        sema,
        max_records,
        max_bytes,
    } = context;
    let mut expected_unknown = BTreeSet::new();
    unknown(cst, 2, &mut expected_unknown)?;
    unknown(tokens, 1, &mut expected_unknown)?;
    let mut required_l0 = BTreeSet::new();
    if sema {
        for (id, f) in files.iter().enumerate() {
            if f.path.ends_with(b".rs") && matches!(f.payload, Payload::File { level: 0, .. }) {
                required_l0.insert(u64::try_from(id).map_err(|_| Error::Limit)?);
            }
        }
    }
    let mut r = Reader::new(data);
    let count = usize::try_from(r.integer()?).map_err(|_| Error::Limit)?;
    if count > max_records {
        return Err(Error::Limit);
    }
    let mut previous: Option<Vec<Part>> = None;
    for _ in 0..count {
        let mut rec = Reader::new(r.bytes(max_bytes)?);
        let tag = rec.integer()?;
        let mut key = vec![Part::Num(tag)];
        match tag {
            0 => {
                let f = rec.integer()?;
                let from = rec.integer()?;
                let to = rec.integer()?;
                let reason = rec.integer()?;
                let offset = rec.integer()?;
                if !matches!(file(files, f)?.payload, Payload::File { .. }) {
                    return Err(Error::Reference);
                }
                if !matches!((from, to), (2, 1) | (2, 0) | (1, 0)) || reason > 5 {
                    return Err(Error::Field);
                }
                if offset > 0 {
                    let index = usize::try_from(f).map_err(|_| Error::Reference)?;
                    let len = contents
                        .iter()
                        .find(|(id, _)| *id == index)
                        .map(|(_, b)| b.len())
                        .ok_or(Error::Reference)?;
                    if offset - 1 > len as u64 {
                        return Err(Error::Field);
                    }
                }
                key.extend([f, from, to, reason, offset].into_iter().map(Part::Num));
            }
            1 => {
                let path = rec.bytes(max_bytes)?;
                let kind = rec.integer()?;
                if !valid_path(path) || kind > 2 {
                    return Err(Error::Field);
                }
                key.push(Part::Bytes(path.to_vec()));
                key.push(Part::Num(kind));
            }
            2 => {
                let reason = rec.integer()?;
                let count = rec.integer()?;
                if reason > 9 {
                    return Err(Error::Field);
                }
                key.extend([reason, count].into_iter().map(Part::Num));
            }
            3 => {
                let a = rec.integer()?;
                let b = rec.integer()?;
                let name = string(strings, a)?;
                let version = string(strings, b)?;
                key.push(Part::Bytes(name.as_bytes().to_vec()));
                key.push(Part::Bytes(version.as_bytes().to_vec()));
            }
            4 => {
                let a = rec.integer()?;
                let b = rec.integer()?;
                let first = file(files, a)?;
                let second = file(files, b)?;
                if a >= b || !first.path.eq_ignore_ascii_case(&second.path) {
                    return Err(Error::Field);
                }
                key.extend([a, b].into_iter().map(Part::Num));
            }
            5 => {
                let f = rec.integer()?;
                let reason = rec.integer()?;
                if !sema || reason != 7 || !required_l0.remove(&f) {
                    return Err(Error::Field);
                }
                key.extend([f, reason].into_iter().map(Part::Num));
            }
            6 => {
                let f = rec.integer()?;
                let level = rec.integer()?;
                let position = rec.integer()?;
                let ordinal = rec.integer()?;
                if !expected_unknown.remove(&(f, level, position, ordinal)) {
                    return Err(Error::Reference);
                }
                key.extend([f, level, position, ordinal].into_iter().map(Part::Num));
            }
            _ => return Err(Error::Tag),
        }
        rec.finish()?;
        if previous.as_ref().is_some_and(|p| p >= &key) {
            return Err(Error::Order);
        }
        previous = Some(key);
    }
    r.finish()?;
    if !required_l0.is_empty() || !expected_unknown.is_empty() {
        return Err(Error::Missing);
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::{Context, Error, validate};
    use crate::{
        files::{Entry, Payload},
        syntax::{Chunk, Record},
        write_u64,
    };
    fn pack(records: &[Vec<u64>]) -> Vec<u8> {
        let mut out = Vec::new();
        write_u64(records.len() as u64, &mut out);
        for row in records {
            let mut record = Vec::new();
            for n in row {
                write_u64(*n, &mut record);
            }
            write_u64(record.len() as u64, &mut out);
            out.extend(record);
        }
        out
    }
    #[test]
    fn unknown_and_l0_reports_are_required_and_checked() {
        let files = vec![Entry {
            path: b"a.rs".to_vec(),
            mode: 0,
            payload: Payload::File {
                level: 0,
                edition: 0,
                content_ref: 0,
                content_hash: [0; 32],
            },
        }];
        let chunks = vec![Chunk {
            file: 0,
            records: vec![Record::Token {
                kind: 334,
                string: 0,
            }],
        }];
        let contents = vec![(0, b"x".to_vec())];
        let ctx = || Context {
            files: &files,
            contents: &contents,
            strings: &[],
            cst: &[],
            tokens: &chunks,
            sema: true,
            max_records: 10,
            max_bytes: 100,
        };
        assert_eq!(
            validate(&pack(&[vec![5, 0, 7], vec![6, 0, 1, 1, 0]]), ctx()),
            Ok(())
        );
        assert_eq!(
            validate(&pack(&[vec![5, 0, 7]]), ctx()),
            Err(Error::Missing)
        );
        assert_eq!(
            validate(&pack(&[vec![5, 0, 7], vec![6, 0, 1, 1, 1]]), ctx()),
            Err(Error::Reference)
        );
        assert_eq!(validate(&pack(&[vec![5, 0, 8]]), ctx()), Err(Error::Field));
    }
}
