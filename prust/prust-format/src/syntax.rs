//! CST and TOKENS section records with bounded iterative reconstruction.
use crate::{
    ReadError, Reader,
    files::{Entry, Payload},
    write_u64,
};
use sha2::{Digest, Sha256};

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum Record {
    Node { kind: u64, children: u64 },
    Token { kind: u64, string: u64 },
}
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Chunk {
    pub file: u64,
    pub records: Vec<Record>,
}
#[derive(Clone, Copy, Debug)]
pub struct Limits {
    pub chunks: usize,
    pub records: usize,
    pub depth: usize,
    pub output_bytes: usize,
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Error {
    Read(ReadError),
    Limit,
    File,
    Order,
    Missing,
    Tag,
    Kind,
    Tree,
    String,
    Hash,
}
impl From<ReadError> for Error {
    fn from(e: ReadError) -> Self {
        Self::Read(e)
    }
}
fn token_kind(k: u64) -> bool {
    matches!(k, 2..=5|13|24..=26|28..=29|31..=32|34..=35|38|41..=44|46..=47|50|53|57..=58|60..=63|67|70..=74|77..=83|85|87|89..=91|96..=98|100..=101|103|107|110|112|115..=118|121|123|127|130..=135|139..=140|143|147|152..=157|162|165|172..=173|175..=176|178..=180|182|185|187..=190|192|194..=195|197..=199|213..=221|223..=224|226..=228|231..=232|242|248|251..=256|258..=266|270..=271|273|275|277..=281|286..=287|290|297|303|305|308..=309|311|314|319|323|326..=327|330|332|334..=335)
}
fn node_kind(k: u64) -> bool {
    (1..=335).contains(&k)
        && !matches!(k, 88 | 284 | 333)
        && (!token_kind(k) || matches!(k, 91 | 334))
}
fn count(r: &mut Reader<'_>, limit: usize) -> Result<usize, Error> {
    let n = usize::try_from(r.integer()?).map_err(|_| Error::Limit)?;
    if n > limit {
        return Err(Error::Limit);
    }
    Ok(n)
}
/// Validate chunk coverage, records, bounded traversal and reconstructed file hashes.
/// `level` must be 1 (TOKENS) or 2 (CST). Returned bytes follow chunk order.
pub fn reconstruct(
    chunks: &[Chunk],
    files: &[Entry],
    strings: &[&str],
    level: u64,
    limits: Limits,
) -> Result<Vec<Vec<u8>>, Error> {
    let mut budget = 0;
    reconstruct_budget(chunks, files, strings, level, limits, &mut budget)
}

pub(crate) fn reconstruct_budget(
    chunks: &[Chunk],
    files: &[Entry],
    strings: &[&str],
    level: u64,
    limits: Limits,
    budget: &mut usize,
) -> Result<Vec<Vec<u8>>, Error> {
    if !matches!(level, 1 | 2) {
        return Err(Error::File);
    }
    if chunks.len() > limits.chunks {
        return Err(Error::Limit);
    }
    let expected: Vec<usize> = files
        .iter()
        .enumerate()
        .filter_map(|(i, e)| match &e.payload {
            Payload::File { level: l, .. } if *l == level => Some(i),
            _ => None,
        })
        .collect();
    if expected.len() != chunks.len() {
        return Err(Error::Missing);
    }
    let mut outputs = Vec::new();
    let mut previous = None;
    let mut total_records = 0usize;
    for (chunk, file_id) in chunks.iter().zip(expected) {
        let id = usize::try_from(chunk.file).map_err(|_| Error::File)?;
        if previous.is_some_and(|p| p >= id) {
            return Err(Error::Order);
        }
        previous = Some(id);
        if id != file_id {
            return Err(Error::File);
        }
        let file = files.get(id).ok_or(Error::File)?;
        let Payload::File { content_hash, .. } = &file.payload else {
            return Err(Error::File);
        };
        total_records = total_records
            .checked_add(chunk.records.len())
            .ok_or(Error::Limit)?;
        if total_records > limits.records {
            return Err(Error::Limit);
        }
        let mut stack: Vec<u64> = Vec::new();
        let mut output = Vec::new();
        for (i, record) in chunk.records.iter().enumerate() {
            if level == 2 {
                if i == 0 && !matches!(record, Record::Node { .. }) {
                    return Err(Error::Tree);
                }
                if i != 0 {
                    while stack.last() == Some(&0) {
                        stack.pop();
                    }
                    let parent = stack.last_mut().ok_or(Error::Tree)?;
                    *parent -= 1;
                }
            }
            match record {
                Record::Node { kind, children } => {
                    if level != 2 {
                        return Err(Error::Tag);
                    }
                    if !node_kind(*kind) {
                        return Err(Error::Kind);
                    }
                    stack.push(*children);
                    if stack.len() > limits.depth {
                        return Err(Error::Limit);
                    }
                }
                Record::Token { kind, string } => {
                    if !token_kind(*kind) {
                        return Err(Error::Kind);
                    }
                    let value = strings
                        .get(usize::try_from(*string).map_err(|_| Error::String)?)
                        .ok_or(Error::String)?;
                    *budget = budget.checked_add(value.len()).ok_or(Error::Limit)?;
                    if *budget > limits.output_bytes {
                        return Err(Error::Limit);
                    }
                    output.extend_from_slice(value.as_bytes());
                }
            }
        }
        if level == 2 {
            if chunk.records.is_empty() {
                return Err(Error::Tree);
            }
            while stack.last() == Some(&0) {
                stack.pop();
            }
            if !stack.is_empty() {
                return Err(Error::Tree);
            }
        }
        let hash: [u8; 32] = Sha256::digest(&output).into();
        if hash != *content_hash {
            return Err(Error::Hash);
        }
        outputs.push(output);
    }
    Ok(outputs)
}
/// Parse and validate one complete CST or TOKENS section.
pub fn read(
    input: &[u8],
    files: &[Entry],
    strings: &[&str],
    level: u64,
    limits: Limits,
) -> Result<Vec<Chunk>, Error> {
    let mut budget = 0;
    let (chunks, _) = read_budget(input, files, strings, level, limits, &mut budget)?;
    Ok(chunks)
}

pub(crate) fn read_budget(
    input: &[u8],
    files: &[Entry],
    strings: &[&str],
    level: u64,
    limits: Limits,
    budget: &mut usize,
) -> Result<(Vec<Chunk>, Vec<Vec<u8>>), Error> {
    if !matches!(level, 1 | 2) {
        return Err(Error::File);
    }
    let mut r = Reader::new(input);
    let n = count(&mut r, limits.chunks)?;
    let mut chunks = Vec::new();
    let mut total = 0usize;
    for _ in 0..n {
        let file = r.integer()?;
        let count = count(&mut r, limits.records)?;
        total = total.checked_add(count).ok_or(Error::Limit)?;
        if total > limits.records {
            return Err(Error::Limit);
        }
        let mut records = Vec::new();
        for _ in 0..count {
            let tag = if level == 2 { r.integer()? } else { 1 };
            let kind = r.integer()?;
            let arg = r.integer()?;
            records.push(match tag {
                0 => Record::Node {
                    kind,
                    children: arg,
                },
                1 => Record::Token { kind, string: arg },
                _ => return Err(Error::Tag),
            });
        }
        chunks.push(Chunk { file, records });
    }
    r.finish()?;
    let output = reconstruct_budget(&chunks, files, strings, level, limits, budget)?;
    Ok((chunks, output))
}
/// Encode a section after validating its record graph and reconstructed content.
pub fn write(
    chunks: &[Chunk],
    files: &[Entry],
    strings: &[&str],
    level: u64,
    limits: Limits,
) -> Result<Vec<u8>, Error> {
    reconstruct(chunks, files, strings, level, limits)?;
    let mut out = Vec::new();
    write_u64(chunks.len() as u64, &mut out);
    for chunk in chunks {
        write_u64(chunk.file, &mut out);
        write_u64(chunk.records.len() as u64, &mut out);
        for record in &chunk.records {
            let (tag, kind, arg) = match record {
                Record::Node { kind, children } => (0, *kind, *children),
                Record::Token { kind, string } => (1, *kind, *string),
            };
            if level == 2 {
                write_u64(tag, &mut out);
            }
            write_u64(kind, &mut out);
            write_u64(arg, &mut out);
        }
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::{Chunk, Error, Limits, Record, read, reconstruct, write};
    use crate::files::{Entry, Payload};
    use sha2::{Digest, Sha256};
    const LIMITS: Limits = Limits {
        chunks: 10,
        records: 100,
        depth: 10,
        output_bytes: 100,
    };
    fn file(level: u64) -> Entry {
        Entry {
            path: b"a".to_vec(),
            mode: 0,
            payload: Payload::File {
                level,
                edition: 3,
                content_ref: 0,
                content_hash: Sha256::digest(b"a").into(),
            },
        }
    }
    fn cst() -> Vec<Chunk> {
        vec![Chunk {
            file: 0,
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
        }]
    }
    #[test]
    fn cst_and_tokens_roundtrip() {
        let chunks = cst();
        let files = [file(2)];
        let encoded = write(&chunks, &files, &["a"], 2, LIMITS).unwrap_or_else(|e| panic!("{e:?}"));
        assert_eq!(encoded, [1, 0, 2, 0, 0x8d, 2, 1, 1, 118, 0]);
        assert_eq!(
            read(&encoded, &files, &["a"], 2, LIMITS),
            Ok(chunks.clone())
        );
        assert_eq!(
            reconstruct(&chunks, &files, &["a"], 2, LIMITS),
            Ok(vec![b"a".to_vec()])
        );
        let tokens = vec![Chunk {
            file: 0,
            records: vec![Record::Token {
                kind: 118,
                string: 0,
            }],
        }];
        let encoded =
            write(&tokens, &[file(1)], &["a"], 1, LIMITS).unwrap_or_else(|e| panic!("{e:?}"));
        assert_eq!(encoded, [1, 0, 1, 118, 0]);
        assert_eq!(read(&encoded, &[file(1)], &["a"], 1, LIMITS), Ok(tokens));
    }
    #[test]
    fn rejects_incomplete_or_invalid_chunks() {
        let files = [file(2)];
        assert_eq!(read(&[0], &files, &["a"], 2, LIMITS), Err(Error::Missing));
        assert!(read(&[1, 0, 2, 0], &files, &["a"], 2, LIMITS).is_err());
        assert_eq!(
            read(&[1, 0, 1, 2, 1, 0], &files, &["a"], 2, LIMITS),
            Err(Error::Tag)
        );
        let mut chunks = cst();
        chunks.push(Chunk {
            file: 0,
            records: vec![],
        });
        assert_eq!(
            reconstruct(&chunks, &[file(2), file(2)], &["a"], 2, LIMITS),
            Err(Error::Order)
        );
        let bad = vec![Chunk {
            file: 0,
            records: vec![Record::Node {
                kind: 88,
                children: 0,
            }],
        }];
        assert_eq!(
            reconstruct(&bad, &files, &["a"], 2, LIMITS),
            Err(Error::Kind)
        );
        let bad = vec![Chunk {
            file: 0,
            records: vec![
                Record::Node {
                    kind: 269,
                    children: 2,
                },
                Record::Token {
                    kind: 118,
                    string: 0,
                },
            ],
        }];
        assert_eq!(
            reconstruct(&bad, &files, &["a"], 2, LIMITS),
            Err(Error::Tree)
        );
        assert_eq!(
            reconstruct(&cst(), &files, &["b"], 2, LIMITS),
            Err(Error::Hash)
        );
        assert_eq!(
            reconstruct(&cst(), &files, &[], 2, LIMITS),
            Err(Error::String)
        );
        assert_eq!(
            reconstruct(&cst(), &files, &["a"], 2, Limits { depth: 0, ..LIMITS }),
            Err(Error::Limit)
        );
    }
}
