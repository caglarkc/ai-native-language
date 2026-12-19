//! Structural validation for symbol and occurrence records; no semantic analysis.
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
    Reference,
    Order,
    Field,
    Span,
}
impl From<ReadError> for Error {
    fn from(e: ReadError) -> Self {
        Self::Read(e)
    }
}
pub struct Context<'a> {
    pub files: &'a [Entry],
    pub strings: &'a [&'a str],
    pub cst: &'a [Chunk],
    pub tokens: &'a [Chunk],
    pub contexts: usize,
    pub max_records: usize,
    pub max_bytes: usize,
}
fn get<T>(values: &[T], id: u64) -> Result<&T, Error> {
    values
        .get(usize::try_from(id).map_err(|_| Error::Reference)?)
        .ok_or(Error::Reference)
}
fn level(context: &Context<'_>, file: u64) -> Result<u64, Error> {
    match &get(context.files, file)?.payload {
        Payload::File { level, .. } => Ok(*level),
        _ => Err(Error::Reference),
    }
}
fn chunk(chunks: &[Chunk], file: u64) -> Result<&Chunk, Error> {
    chunks
        .iter()
        .find(|c| c.file == file)
        .ok_or(Error::Reference)
}
fn token_span(context: &Context<'_>, file: u64, ordinal: u64) -> Result<(u64, u64), Error> {
    let records = match level(context, file)? {
        1 => &chunk(context.tokens, file)?.records,
        2 => &chunk(context.cst, file)?.records,
        _ => return Err(Error::Reference),
    };
    let mut index = 0u64;
    let mut offset = 0u64;
    for record in records {
        if let Record::Token { string, .. } = record {
            let len = get(context.strings, *string)?.len() as u64;
            let end = offset.checked_add(len).ok_or(Error::Limit)?;
            if index == ordinal {
                return Ok((offset, end));
            }
            index = index.checked_add(1).ok_or(Error::Limit)?;
            offset = end;
        }
    }
    Err(Error::Reference)
}
pub(crate) fn records(data: &[u8], context: &Context<'_>) -> Result<Vec<Vec<u8>>, Error> {
    let mut r = Reader::new(data);
    let count = usize::try_from(r.integer()?).map_err(|_| Error::Limit)?;
    if count > context.max_records {
        return Err(Error::Limit);
    }
    let mut result = Vec::new();
    for _ in 0..count {
        result.push(r.bytes(context.max_bytes)?.to_vec());
    }
    r.finish()?;
    Ok(result)
}
/// Returns context-tagged symbol IDs; scope reciprocity is validated separately.
pub fn symbols(data: &[u8], context: &Context<'_>) -> Result<BTreeSet<(u64, u64)>, Error> {
    let mut ids = BTreeSet::new();
    let mut previous = None;
    for bytes in records(data, context)? {
        let mut r = Reader::new(&bytes);
        let ctx = r.integer()?;
        let id = r.integer()?;
        let kind = r.integer()?;
        let name = r.integer()?;
        let path = r.integer()?;
        let def = r.integer()?;
        let node = r.integer()?;
        let _scope = r.integer()?;
        let visibility = r.integer()?;
        let cfg = r.integer()?;
        let flags = r.integer()?;
        let origin = r.integer()?;
        r.finish()?;
        if usize::try_from(ctx).map_err(|_| Error::Reference)? >= context.contexts {
            return Err(Error::Reference);
        }
        if previous.is_some_and(|p| p >= (ctx, id)) {
            return Err(Error::Order);
        }
        previous = Some((ctx, id));
        if kind > 38 || visibility > 2 || cfg > 2 || flags > 31 || origin > 2 {
            return Err(Error::Field);
        }
        get(context.strings, name)?;
        get(context.strings, path)?;
        if (def == 0) != (node == 0) {
            return Err(Error::Field);
        }
        if def != 0 {
            if origin == 2 {
                return Err(Error::Field);
            }
            let file = def - 1;
            let ordinal = node - 1;
            match level(context, file)? {
                1 => {
                    token_span(context, file, ordinal)?;
                }
                2 => {
                    let item = get(&chunk(context.cst, file)?.records, ordinal)?;
                    if !matches!(item, Record::Node { .. }) {
                        return Err(Error::Reference);
                    }
                }
                _ => return Err(Error::Reference),
            }
        }
        ids.insert((ctx, id));
    }
    Ok(ids)
}
/// Verify occurrence token ranges and context-local symbol references.
pub fn occurrences(
    data: &[u8],
    context: &Context<'_>,
    symbols: &BTreeSet<(u64, u64)>,
) -> Result<(), Error> {
    let mut previous = None;
    for bytes in records(data, context)? {
        let mut r = Reader::new(&bytes);
        let ctx = r.integer()?;
        let file = r.integer()?;
        let token = r.integer()?;
        let start = r.integer()?;
        let end = r.integer()?;
        let tag = r.integer()?;
        let binding = r.integer()?;
        let role = r.integer()?;
        let flags = r.integer()?;
        r.finish()?;
        if usize::try_from(ctx).map_err(|_| Error::Reference)? >= context.contexts {
            return Err(Error::Reference);
        }
        let key = (ctx, file, token, start, end, role);
        if previous.is_some_and(|p| p >= key) {
            return Err(Error::Order);
        }
        previous = Some(key);
        if role > 16 || flags > 15 || tag > 1 || (tag == 1 && binding > 9) {
            return Err(Error::Field);
        }
        if tag == 0 && !symbols.contains(&(ctx, binding)) {
            return Err(Error::Reference);
        }
        let (a, b) = token_span(context, file, token)?;
        if start > end || start < a || end > b {
            return Err(Error::Span);
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::{Context, Error, occurrences, symbols};
    use crate::{
        files::{Entry, Payload},
        syntax::{Chunk, Record},
        write_u64,
    };
    fn pack(rows: &[Vec<u64>]) -> Vec<u8> {
        let mut out = Vec::new();
        write_u64(rows.len() as u64, &mut out);
        for row in rows {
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
    fn context_symbols_and_token_spans() {
        let files = vec![Entry {
            path: b"a".to_vec(),
            mode: 0,
            payload: Payload::File {
                level: 1,
                edition: 3,
                content_ref: 0,
                content_hash: [0; 32],
            },
        }];
        let chunks = vec![Chunk {
            file: 0,
            records: vec![Record::Token {
                kind: 118,
                string: 0,
            }],
        }];
        let ctx = Context {
            files: &files,
            strings: &["abc"],
            cst: &[],
            tokens: &chunks,
            contexts: 1,
            max_records: 10,
            max_bytes: 100,
        };
        let symbol = pack(&[vec![0, 42, 3, 0, 0, 1, 1, 0, 0, 0, 0, 1]]);
        let ids = symbols(&symbol, &ctx).unwrap_or_else(|e| panic!("{e:?}"));
        assert_eq!(
            occurrences(&pack(&[vec![0, 0, 0, 1, 3, 0, 42, 1, 0]]), &ctx, &ids),
            Ok(())
        );
        assert_eq!(
            occurrences(&pack(&[vec![0, 0, 0, 1, 4, 0, 42, 1, 0]]), &ctx, &ids),
            Err(Error::Span)
        );
        assert_eq!(
            occurrences(&pack(&[vec![0, 0, 0, 0, 1, 0, 43, 1, 0]]), &ctx, &ids),
            Err(Error::Reference)
        );
        assert_eq!(
            symbols(&pack(&[vec![1, 42, 3, 0, 0, 1, 1, 0, 0, 0, 0, 1]]), &ctx),
            Err(Error::Reference)
        );
        assert!(symbols(&[1, 0], &ctx).is_err());
    }
}
