//! Owned, byte-preserving RA parse preparation. No RA types cross this boundary.
use crate::kind_map;
use ra_ap_syntax::{Edition, NodeOrToken, ast::SourceFile};

#[derive(Clone, Copy, Debug)]
pub struct Limits {
    pub input_bytes: usize,
    pub records: usize,
    pub depth: usize,
    pub stack_bytes: usize,
}
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum Error {
    InvalidUtf8,
    Edition,
    Limit,
    Worker,
    Sentinel,
    NonLossless { first_difference: usize },
}
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum Record {
    Node {
        kind: u16,
        children: u64,
        start: u64,
        end: u64,
    },
    Token {
        kind: u16,
        text: String,
        start: u64,
        end: u64,
    },
}
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Parsed {
    pub records: Vec<Record>,
    pub parse_errors: usize,
}

/// Parse on a worker with a caller-selected stack. A worker stack overflow may abort the process;
/// depth checks during traversal do not guarantee that the parser itself cannot overflow.
pub fn parse(source: Vec<u8>, edition: u16, limits: Limits) -> Result<Parsed, Error> {
    if source.len() > limits.input_bytes
        || u32::try_from(source.len()).is_err()
        || limits.stack_bytes == 0
    {
        return Err(Error::Limit);
    }
    let text = String::from_utf8(source).map_err(|_| Error::InvalidUtf8)?;
    let edition = match edition {
        2015 => Edition::Edition2015,
        2018 => Edition::Edition2018,
        2021 => Edition::Edition2021,
        2024 => Edition::Edition2024,
        _ => return Err(Error::Edition),
    };
    std::thread::Builder::new()
        .stack_size(limits.stack_bytes)
        .spawn(move || parse_inner(&text, edition, limits))
        .map_err(|_| Error::Worker)?
        .join()
        .map_err(|_| Error::Worker)?
}
fn parse_inner(text: &str, edition: Edition, limits: Limits) -> Result<Parsed, Error> {
    // RA's lexer detects shebang at byte zero. Strip the UTF-8 BOM for parsing,
    // then add the frozen BOM token before the first RA child.
    let (bom, input) = match text.strip_prefix('\u{feff}') {
        Some(rest) => (true, rest),
        None => (false, text),
    };
    let shift = if bom { 3u64 } else { 0u64 };
    let parsed = SourceFile::parse(input, edition);
    let parse_errors = parsed.errors().len();
    let root = parsed.syntax_node();
    let mut pending = vec![(NodeOrToken::Node(root), 1usize)];
    let mut records = Vec::new();
    let mut rebuilt = String::new();
    while let Some((element, depth)) = pending.pop() {
        if records.len() >= limits.records || depth > limits.depth {
            return Err(Error::Limit);
        }
        match element {
            NodeOrToken::Node(node) => {
                let range = node.text_range();
                let children: Vec<_> = node.children_with_tokens().collect();
                let is_root = records.is_empty();
                let child_count = u64::try_from(children.len())
                    .map_err(|_| Error::Limit)?
                    .checked_add(u64::from(is_root && bom))
                    .ok_or(Error::Limit)?;
                let kind = kind_map::to_prust(&node.kind()).map_err(|_| Error::Sentinel)?;
                records.push(Record::Node {
                    kind,
                    children: child_count,
                    start: if is_root {
                        0
                    } else {
                        u64::from(u32::from(range.start())) + shift
                    },
                    end: u64::from(u32::from(range.end())) + shift,
                });
                if is_root && bom {
                    if records.len() >= limits.records
                        || depth.checked_add(1).ok_or(Error::Limit)? > limits.depth
                    {
                        return Err(Error::Limit);
                    }
                    rebuilt.push('\u{feff}');
                    records.push(Record::Token {
                        kind: 335,
                        text: "\u{feff}".into(),
                        start: 0,
                        end: 3,
                    });
                }
                let child_depth = depth.checked_add(1).ok_or(Error::Limit)?;
                pending.extend(children.into_iter().rev().map(|child| (child, child_depth)));
            }
            NodeOrToken::Token(token) => {
                let range = token.text_range();
                let kind = kind_map::to_prust(&token.kind()).map_err(|_| Error::Sentinel)?;
                let value = token.text().to_string();
                rebuilt.push_str(&value);
                records.push(Record::Token {
                    kind,
                    text: value,
                    start: u64::from(u32::from(range.start())) + shift,
                    end: u64::from(u32::from(range.end())) + shift,
                });
            }
        }
    }
    if let Some(first_difference) = first_difference(text.as_bytes(), rebuilt.as_bytes()) {
        return Err(Error::NonLossless { first_difference });
    }
    Ok(Parsed {
        records,
        parse_errors,
    })
}

fn first_difference(original: &[u8], rebuilt: &[u8]) -> Option<usize> {
    original
        .iter()
        .zip(rebuilt)
        .position(|(a, b)| a != b)
        .or_else(|| {
            if original.len() == rebuilt.len() {
                None
            } else {
                Some(original.len().min(rebuilt.len()))
            }
        })
}

#[cfg(test)]
mod tests {
    use super::{Error, Limits, Record, first_difference, parse};
    const LIMITS: Limits = Limits {
        input_bytes: 1024,
        records: 1024,
        depth: 128,
        stack_bytes: 8 * 1024 * 1024,
    };
    #[test]
    fn editions_and_raw_source() {
        for edition in [2015, 2018, 2021, 2024] {
            for source in [
                "fn main() {}\r\n",
                "// x\r",
                "#!/bin/env rust\nfn main(){}\n",
                "\u{feff}fn main(){}",
                "\u{feff}#!/bin/env rust\nfn main(){}\r\n",
                "#![allow(dead_code)]\nfn main(){}",
            ] {
                let parsed = parse(source.as_bytes().to_vec(), edition, LIMITS)
                    .unwrap_or_else(|e| panic!("{e:?}"));
                let text: String = parsed
                    .records
                    .iter()
                    .filter_map(|r| match r {
                        Record::Token { text, .. } => Some(text.as_str()),
                        _ => None,
                    })
                    .collect();
                assert_eq!(text.as_bytes(), source.as_bytes());
                if source.starts_with('\u{feff}') {
                    assert!(parsed.records.iter().any(|r| matches!(
                        r,
                        Record::Token {
                            kind: 335,
                            start: 0,
                            end: 3,
                            ..
                        }
                    )));
                }
                if source.trim_start_matches('\u{feff}').starts_with("#!/") {
                    assert!(
                        parsed
                            .records
                            .iter()
                            .any(|r| matches!(r, Record::Token { kind: 260, .. }))
                    );
                }
            }
        }
    }
    #[test]
    fn reports_first_difference_including_truncation() {
        assert_eq!(first_difference(b"abc", b"axc"), Some(1));
        assert_eq!(first_difference(b"abc", b"ab"), Some(2));
        assert_eq!(first_difference(b"abc", b"abc"), None);
    }
    #[test]
    fn rejects_invalid_inputs() {
        assert_eq!(parse(vec![0xff], 2024, LIMITS), Err(Error::InvalidUtf8));
        assert_eq!(parse(vec![], 2000, LIMITS), Err(Error::Edition));
        assert_eq!(
            parse(
                vec![0; 2],
                2024,
                Limits {
                    input_bytes: 1,
                    ..LIMITS
                }
            ),
            Err(Error::Limit)
        );
    }
}
