//! Convert owned RA traversal records to the frozen codec's CST types.
//! Integration requires the serial addition of the prust-format path dependency.
use crate::syntax::{Parsed, Record};
use prust_format::syntax::{Chunk, Record as WireRecord};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Error {
    UnsortedPool,
    MissingString,
    Limit,
    InvalidTree,
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct UnknownKind {
    pub position_kind: u8,
    pub ordinal: u64,
}

/// The caller creates one globally sorted, unique UTF-8 pool for the package.
/// UnknownKind entries provide input to IMPORT_REPORT tag 6. Structural closure is
/// checked here; the codec consumer must still validate kind categories and file hashes.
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
    let mut child_stack: Vec<u64> = Vec::new();
    if !matches!(parsed.records.first(), Some(Record::Node { .. })) {
        return Err(Error::InvalidTree);
    }
    for (index, item) in parsed.records.iter().enumerate() {
        if index != 0 {
            while child_stack.last() == Some(&0) {
                child_stack.pop();
            }
            let remaining = child_stack.last_mut().ok_or(Error::InvalidTree)?;
            *remaining = remaining.checked_sub(1).ok_or(Error::InvalidTree)?;
        }
        if let Record::Node { children, .. } = item {
            child_stack.push(*children);
        }
    }
    while child_stack.last() == Some(&0) {
        child_stack.pop();
    }
    if !child_stack.is_empty() {
        return Err(Error::InvalidTree);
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
            records: vec![
                Record::Node {
                    kind: 269,
                    children: 1,
                    start: 0,
                    end: 1,
                },
                Record::Token {
                    kind: 118,
                    text: "b".into(),
                    start: 0,
                    end: 1,
                },
            ],
            parse_errors: 0,
        };
        assert!(materialize(0, &parsed, &["a", "b"]).is_ok());
        assert_eq!(
            materialize(0, &parsed, &["b", "a"]),
            Err(Error::UnsortedPool)
        );
        assert_eq!(materialize(0, &parsed, &["a"]), Err(Error::MissingString));
        let broken = Parsed {
            records: vec![Record::Token {
                kind: 118,
                text: "b".into(),
                start: 0,
                end: 1,
            }],
            parse_errors: 0,
        };
        assert_eq!(materialize(0, &broken, &["b"]), Err(Error::InvalidTree));
        let broken = Parsed {
            records: vec![Record::Node {
                kind: 269,
                children: 1,
                start: 0,
                end: 0,
            }],
            parse_errors: 0,
        };
        assert_eq!(materialize(0, &broken, &[]), Err(Error::InvalidTree));
    }
}
