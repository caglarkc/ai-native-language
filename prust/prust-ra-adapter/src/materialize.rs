//! Convert owned RA traversal records to the frozen codec's CST types.
//! Integration requires the serial addition of the prust-format path dependency.
use crate::syntax::{Parsed, Record};
use prust_format::syntax::{Chunk, Record as WireRecord};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Error {
    UnsortedPool,
    MissingString,
    Limit,
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct UnknownKind {
    pub position_kind: u8,
    pub ordinal: u64,
}

/// The caller creates one globally sorted, unique UTF-8 pool for the package.
/// UnknownKind entries provide input to IMPORT_REPORT tag 6.
pub fn materialize(
    file: u64,
    parsed: &Parsed,
    pool: &[&str],
) -> Result<(Chunk, Vec<UnknownKind>), Error> {
    if pool.windows(2).any(|pair| match pair {
        [a, b] => a.as_bytes() >= b.as_bytes(),
        _ => false,
    }) {
        return Err(Error::UnsortedPool);
    }
    let mut records = Vec::new();
    let mut unknown = Vec::new();
    let mut token_ordinal = 0u64;
    for record in &parsed.records {
        match record {
            Record::Node { kind, children, .. } => {
                if *kind == 334 {
                    unknown.push(UnknownKind {
                        position_kind: 0,
                        ordinal: u64::try_from(records.len()).map_err(|_| Error::Limit)?,
                    });
                }
                records.push(WireRecord::Node {
                    kind: u64::from(*kind),
                    children: *children,
                });
            }
            Record::Token { kind, text, .. } => {
                let id = pool
                    .binary_search_by(|value| value.as_bytes().cmp(text.as_bytes()))
                    .map_err(|_| Error::MissingString)?;
                if *kind == 334 {
                    unknown.push(UnknownKind {
                        position_kind: 1,
                        ordinal: token_ordinal,
                    });
                }
                token_ordinal = token_ordinal.checked_add(1).ok_or(Error::Limit)?;
                records.push(WireRecord::Token {
                    kind: u64::from(*kind),
                    string: u64::try_from(id).map_err(|_| Error::Limit)?,
                });
            }
        }
    }
    Ok((Chunk { file, records }, unknown))
}

#[cfg(test)]
mod tests {
    use super::{Error, materialize};
    use crate::syntax::{Parsed, Record};
    #[test]
    fn requires_canonical_global_pool() {
        let parsed = Parsed {
            records: vec![Record::Token {
                kind: 118,
                text: "b".into(),
                start: 0,
                end: 1,
            }],
            parse_errors: 0,
        };
        assert!(materialize(0, &parsed, &["a", "b"]).is_ok());
        assert_eq!(
            materialize(0, &parsed, &["b", "a"]),
            Err(Error::UnsortedPool)
        );
        assert_eq!(materialize(0, &parsed, &["a"]), Err(Error::MissingString));
    }
}
