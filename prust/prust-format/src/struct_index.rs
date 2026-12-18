//! STRUCT_INDEX wire and structural validation against validated CST chunks.
use crate::{
    ReadError, Reader,
    syntax::{Chunk, Record},
};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Error {
    Read(ReadError),
    Limit,
    Reference,
    Order,
    Class,
    Flags,
    Span,
    Owner,
}
impl From<ReadError> for Error {
    fn from(e: ReadError) -> Self {
        Self::Read(e)
    }
}
#[derive(Clone, Copy)]
struct Node {
    start: u64,
    end: u64,
    parent: Option<usize>,
    is_token: bool,
}
fn nodes(chunk: &Chunk, strings: &[&str]) -> Result<Vec<Node>, Error> {
    let mut result: Vec<Node> = Vec::new();
    let mut stack: Vec<(usize, u64)> = Vec::new();
    let mut offset = 0u64;
    for record in &chunk.records {
        while stack.last().is_some_and(|(_, left)| *left == 0) {
            let (idx, _) = stack.pop().ok_or(Error::Reference)?;
            result.get_mut(idx).ok_or(Error::Reference)?.end = offset;
        }
        let parent = stack.last().map(|(idx, _)| *idx);
        if let Some((_, remaining)) = stack.last_mut() {
            *remaining = remaining.checked_sub(1).ok_or(Error::Reference)?;
        }
        let idx = result.len();
        let is_token = matches!(record, Record::Token { .. });
        result.push(Node {
            start: offset,
            end: offset,
            parent,
            is_token,
        });
        match record {
            Record::Node { children, .. } => stack.push((idx, *children)),
            Record::Token { string, .. } => {
                let value = strings
                    .get(usize::try_from(*string).map_err(|_| Error::Reference)?)
                    .ok_or(Error::Reference)?;
                offset = offset.checked_add(value.len() as u64).ok_or(Error::Limit)?;
                result.get_mut(idx).ok_or(Error::Reference)?.end = offset;
            }
        }
    }
    while let Some((idx, remaining)) = stack.pop() {
        if remaining != 0 {
            return Err(Error::Reference);
        }
        result.get_mut(idx).ok_or(Error::Reference)?.end = offset;
    }
    Ok(result)
}
/// Validate structural fields and CST spans; expression parsing is not performed.
pub fn validate(
    data: &[u8],
    chunks: &[Chunk],
    strings: &[&str],
    max_records: usize,
    max_bytes: usize,
) -> Result<(), Error> {
    let mut reader = Reader::new(data);
    let count = usize::try_from(reader.integer()?).map_err(|_| Error::Limit)?;
    if count > max_records {
        return Err(Error::Limit);
    }
    let mut tables = BTreeMap::new();
    for chunk in chunks {
        tables.insert(chunk.file, nodes(chunk, strings)?);
    }
    let mut previous = None;
    let mut owners = BTreeSet::new();
    let mut spans: BTreeMap<(u64, usize), Vec<(u64, u64)>> = BTreeMap::new();
    for _ in 0..count {
        let mut record = Reader::new(reader.bytes(max_bytes)?);
        let file = record.integer()?;
        let ordinal = record.integer()?;
        let start = record.integer()?;
        let end = record.integer()?;
        let class = record.integer()?;
        let flags = record.integer()?;
        record.finish()?;
        let key = (file, ordinal, class);
        if previous.is_some_and(|p| p >= key) {
            return Err(Error::Order);
        }
        previous = Some(key);
        if class > 13 {
            return Err(Error::Class);
        }
        if flags != if matches!(class, 1 | 3..=12) { 3 } else { 0 } {
            return Err(Error::Flags);
        }
        let table = tables.get(&file).ok_or(Error::Reference)?;
        let index = usize::try_from(ordinal).map_err(|_| Error::Reference)?;
        let node = table.get(index).ok_or(Error::Reference)?;
        if node.is_token && class != 8 {
            return Err(Error::Reference);
        }
        if node.start != start || node.end != end {
            return Err(Error::Span);
        }
        if class == 2 {
            owners.insert((file, index));
        }
        if class == 13 {
            if start == end {
                return Err(Error::Span);
            }
            let mut parent = node.parent;
            let mut owner = None;
            while let Some(idx) = parent {
                if owners.contains(&(file, idx)) {
                    owner = Some(idx);
                    break;
                }
                parent = table.get(idx).ok_or(Error::Reference)?.parent;
            }
            let owner = owner.ok_or(Error::Owner)?;
            let intervals = spans.entry((file, owner)).or_default();
            if intervals.iter().any(|(a, b)| start < *b && *a < end) {
                return Err(Error::Span);
            }
            intervals.push((start, end));
        }
    }
    reader.finish()?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::{Error, validate};
    use crate::syntax::{Chunk, Record};
    fn chunk() -> Vec<Chunk> {
        vec![Chunk {
            file: 0,
            records: vec![
                Record::Node {
                    kind: 269,
                    children: 1,
                },
                Record::Node {
                    kind: 45,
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
    fn half_opaque_argument_and_validation() {
        let records = [2, 6, 0, 0, 0, 1, 2, 0, 6, 0, 1, 0, 1, 13, 0];
        assert_eq!(validate(&records, &chunk(), &["x"], 8, 32), Ok(()));
        let no_owner = [1, 6, 0, 1, 0, 1, 13, 0];
        assert_eq!(
            validate(&no_owner, &chunk(), &["x"], 8, 32),
            Err(Error::Owner)
        );
        let bad_flags = [1, 6, 0, 0, 0, 1, 2, 3];
        assert_eq!(
            validate(&bad_flags, &chunk(), &["x"], 8, 32),
            Err(Error::Flags)
        );
        let bad_span = [1, 6, 0, 0, 0, 0, 2, 0];
        assert_eq!(
            validate(&bad_span, &chunk(), &["x"], 8, 32),
            Err(Error::Span)
        );
        let token_class = [1, 6, 0, 2, 0, 1, 0, 0];
        assert_eq!(
            validate(&token_class, &chunk(), &["x"], 8, 32),
            Err(Error::Reference)
        );
        assert!(validate(&[1, 0], &chunk(), &["x"], 8, 32).is_err());
    }
}
