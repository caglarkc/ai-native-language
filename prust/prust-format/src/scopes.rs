//! Scope and semantic cache structural records, independent of semantic resolution.
use crate::{
    ReadError, Reader,
    semantic_wire::{self, Context},
};
use std::collections::{BTreeMap, BTreeSet};
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Error {
    Read(ReadError),
    Wire(semantic_wire::Error),
    Limit,
    Order,
    Reference,
    Field,
    Span,
}
impl From<ReadError> for Error {
    fn from(e: ReadError) -> Self {
        Self::Read(e)
    }
}
impl From<semantic_wire::Error> for Error {
    fn from(e: semantic_wire::Error) -> Self {
        Self::Wire(e)
    }
}
fn file_len(contents: &[(usize, Vec<u8>)], file: u64) -> Result<u64, Error> {
    let id = usize::try_from(file).map_err(|_| Error::Reference)?;
    contents
        .iter()
        .find(|(i, _)| *i == id)
        .map(|(_, b)| b.len() as u64)
        .ok_or(Error::Reference)
}
fn check_ctx(ctx: u64, context: &Context<'_>) -> Result<(), Error> {
    if usize::try_from(ctx).map_err(|_| Error::Reference)? >= context.contexts {
        Err(Error::Reference)
    } else {
        Ok(())
    }
}
type CacheKey = (u64, u64, u64, u64, u64, Vec<u8>);
type ScopeKey = (u64, u64, u64, u64);

/// Verify v1 cache record framing, context, sorted keys, file spans and string IDs.
pub fn cache(
    data: &[u8],
    context: &Context<'_>,
    contents: &[(usize, Vec<u8>)],
) -> Result<(), Error> {
    let mut r = Reader::new(data);
    let version = r.integer()?;
    if version != 1 {
        return Ok(());
    }
    let mut previous: Option<CacheKey> = None;
    for record in semantic_wire::records(r.remaining, context)? {
        let mut rec = Reader::new(&record);
        let ctx = rec.integer()?;
        let tag = rec.integer()?;
        let file = rec.integer()?;
        let start = rec.integer()?;
        let end = rec.integer()?;
        let value = rec.integer()?;
        rec.finish()?;
        check_ctx(ctx, context)?;
        if tag > 3 {
            return Err(Error::Field);
        }
        if start > end || end > file_len(contents, file)? {
            return Err(Error::Span);
        }
        let text = context
            .strings
            .get(usize::try_from(value).map_err(|_| Error::Reference)?)
            .ok_or(Error::Reference)?;
        let key = (ctx, tag, file, start, end, text.as_bytes().to_vec());
        if previous.as_ref().is_some_and(|p| p >= &key) {
            return Err(Error::Order);
        }
        previous = Some(key);
    }
    Ok(())
}
/// Validate scope preorder, parent ranges, symbol memberships and shadow references.
pub fn validate(
    data: &[u8],
    symbol_data: &[u8],
    context: &Context<'_>,
    contents: &[(usize, Vec<u8>)],
) -> Result<(), Error> {
    let mut expected = BTreeSet::new();
    let mut known = BTreeSet::new();
    for bytes in semantic_wire::records(symbol_data, context)? {
        let mut r = Reader::new(&bytes);
        let ctx = r.integer()?;
        let id = r.integer()?;
        for _ in 0..5 {
            r.integer()?;
        }
        let scope = r.integer()?;
        known.insert((ctx, id));
        if scope != 0 {
            expected.insert((ctx, scope - 1, id));
        }
    }
    let mut actual = BTreeSet::new();
    let mut previous_ctx = None;
    let mut parents: Vec<(u64, u64, u64)> = Vec::new();
    let mut stack: Vec<u64> = Vec::new();
    let mut last_sibling: BTreeMap<Option<u64>, ScopeKey> = BTreeMap::new();
    for bytes in semantic_wire::records(data, context)? {
        let mut r = Reader::new(&bytes);
        let ctx = r.integer()?;
        let id = r.integer()?;
        let parent = r.integer()?;
        let file = r.integer()?;
        let start = r.integer()?;
        let end = r.integer()?;
        let kind = r.integer()?;
        check_ctx(ctx, context)?;
        if previous_ctx.is_some_and(|p| p > ctx) {
            return Err(Error::Order);
        }
        if previous_ctx != Some(ctx) {
            parents.clear();
            stack.clear();
            last_sibling.clear();
            previous_ctx = Some(ctx);
        }
        if id != parents.len() as u64 || kind > 6 {
            return Err(Error::Field);
        }
        if start > end || end > file_len(contents, file)? {
            return Err(Error::Span);
        }
        let parent_id = if parent == 0 { None } else { Some(parent - 1) };
        if let Some(pid) = parent_id {
            let index = usize::try_from(pid).map_err(|_| Error::Reference)?;
            let &(pf, ps, pe) = parents.get(index).ok_or(Error::Reference)?;
            if pf == file && (start < ps || end > pe) {
                return Err(Error::Span);
            }
            while stack.last().is_some_and(|p| *p != pid) {
                stack.pop();
            }
            if stack.last() != Some(&pid) {
                return Err(Error::Order);
            }
        } else {
            stack.clear();
        }
        let key = (file, start, end, kind);
        if last_sibling.get(&parent_id).is_some_and(|p| p >= &key) {
            return Err(Error::Order);
        }
        last_sibling.insert(parent_id, key);
        let members = usize::try_from(r.integer()?).map_err(|_| Error::Limit)?;
        if members > context.max_records {
            return Err(Error::Limit);
        }
        let mut last = None;
        for _ in 0..members {
            let symbol = r.integer()?;
            if last.is_some_and(|p| p >= symbol) {
                return Err(Error::Order);
            }
            last = Some(symbol);
            if !known.contains(&(ctx, symbol)) {
                return Err(Error::Reference);
            }
            actual.insert((ctx, id, symbol));
        }
        let shadows = usize::try_from(r.integer()?).map_err(|_| Error::Limit)?;
        if shadows > context.max_records {
            return Err(Error::Limit);
        }
        let mut last = None;
        for _ in 0..shadows {
            let a = r.integer()?;
            let b = r.integer()?;
            let pair = (a, b);
            if last.is_some_and(|p| p >= pair) {
                return Err(Error::Order);
            }
            last = Some(pair);
            if !known.contains(&(ctx, a)) || !known.contains(&(ctx, b)) {
                return Err(Error::Reference);
            }
        }
        r.finish()?;
        parents.push((file, start, end));
        stack.push(id);
    }
    if actual != expected {
        return Err(Error::Reference);
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::{Error, cache, validate};
    use crate::{
        files::{Entry, Payload},
        semantic_wire::Context,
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
    fn scope_membership_and_cache() {
        let files = vec![Entry {
            path: b"a".to_vec(),
            mode: 0,
            payload: Payload::File {
                level: 0,
                edition: 0,
                content_ref: 0,
                content_hash: [0; 32],
            },
        }];
        let ctx = Context {
            files: &files,
            strings: &["x"],
            cst: &[],
            tokens: &[],
            contexts: 1,
            max_records: 10,
            max_bytes: 100,
        };
        let contents = vec![(0, b"abc".to_vec())];
        let symbols = pack(&[vec![0, 42, 3, 0, 0, 0, 0, 1, 0, 0, 0, 1]]);
        let scopes = pack(&[vec![0, 0, 0, 0, 0, 3, 0, 1, 42, 0]]);
        assert_eq!(validate(&scopes, &symbols, &ctx, &contents), Ok(()));
        assert_eq!(
            validate(
                &pack(&[vec![0, 0, 0, 0, 0, 4, 0, 1, 42, 0]]),
                &symbols,
                &ctx,
                &contents
            ),
            Err(Error::Span)
        );
        assert_eq!(
            validate(&[0], &symbols, &ctx, &contents),
            Err(Error::Reference)
        );
        let mut data = vec![1];
        data.extend(pack(&[vec![0, 0, 0, 0, 3, 0]]));
        assert_eq!(cache(&data, &ctx, &contents), Ok(()));
        assert!(cache(&[1, 1, 0], &ctx, &contents).is_err());
        assert_eq!(cache(&[2, 255], &ctx, &contents), Ok(()));
    }
}
