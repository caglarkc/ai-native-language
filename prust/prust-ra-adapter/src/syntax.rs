//! Owned, byte-preserving RA parse preparation. No RA types cross this boundary.
use crate::kind_map;
use ra_ap_syntax::{ast::SourceFile, Edition, NodeOrToken};

#[derive(Clone, Copy, Debug)]
pub struct Limits { pub input_bytes: usize, pub records: usize, pub depth: usize, pub stack_bytes: usize }
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum Error { InvalidUtf8, Edition, Limit, Worker, Sentinel, NonLossless }
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum Record { Node { kind: u16, children: u64, start: u64, end: u64 }, Token { kind: u16, text: String, start: u64, end: u64 } }
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Parsed { pub records: Vec<Record>, pub parse_errors: usize }

/// Parse on a worker with a caller-selected stack. A worker stack overflow may abort the process;
/// depth checks during traversal do not guarantee that the parser itself cannot overflow.
pub fn parse(source: Vec<u8>, edition: u16, limits: Limits) -> Result<Parsed, Error> {
    if source.len() > limits.input_bytes || limits.stack_bytes == 0 { return Err(Error::Limit); }
    let text = String::from_utf8(source).map_err(|_| Error::InvalidUtf8)?;
    let edition = match edition { 2015 => Edition::Edition2015, 2018 => Edition::Edition2018, 2021 => Edition::Edition2021, 2024 => Edition::Edition2024, _ => return Err(Error::Edition) };
    std::thread::Builder::new().stack_size(limits.stack_bytes).spawn(move || parse_inner(&text, edition, limits)).map_err(|_| Error::Worker)?.join().map_err(|_| Error::Worker)?
}
fn parse_inner(text: &str, edition: Edition, limits: Limits) -> Result<Parsed, Error> {
    let parsed = SourceFile::parse(text, edition);
    let parse_errors = parsed.errors().len();
    let root = parsed.syntax_node();
    let mut pending = vec![(NodeOrToken::Node(root), 1usize)];
    let mut records = Vec::new();
    let mut rebuilt = String::new();
    while let Some((element, depth)) = pending.pop() {
        if records.len() >= limits.records || depth > limits.depth { return Err(Error::Limit); }
        match element {
            NodeOrToken::Node(node) => {
                let range = node.text_range();
                let children: Vec<_> = node.children_with_tokens().collect();
                let child_count = u64::try_from(children.len()).map_err(|_| Error::Limit)?;
                let kind = kind_map::to_prust(&node.kind()).map_err(|_| Error::Sentinel)?;
                records.push(Record::Node { kind, children: child_count, start: u64::from(u32::from(range.start())), end: u64::from(u32::from(range.end())) });
                let child_depth = depth.checked_add(1).ok_or(Error::Limit)?;
                pending.extend(children.into_iter().rev().map(|child| (child, child_depth)));
            }
            NodeOrToken::Token(token) => {
                let range = token.text_range();
                let kind = kind_map::to_prust(&token.kind()).map_err(|_| Error::Sentinel)?;
                let value = token.text().to_string(); rebuilt.push_str(&value);
                records.push(Record::Token { kind, text: value, start: u64::from(u32::from(range.start())), end: u64::from(u32::from(range.end())) });
            }
        }
    }
    if rebuilt.as_bytes() != text.as_bytes() { return Err(Error::NonLossless); }
    Ok(Parsed { records, parse_errors })
}

#[cfg(test)]
mod tests {
    use super::{parse, Error, Limits, Record};
    const LIMITS: Limits = Limits { input_bytes: 1024, records: 1024, depth: 128, stack_bytes: 8 * 1024 * 1024 };
    #[test]
    fn editions_and_raw_source() {
        for edition in [2015, 2018, 2021, 2024] {
            for source in ["fn main() {}\r\n", "// x\r", "#!/bin/env rust\nfn main(){}\n", "\u{feff}fn main(){}"] {
                let parsed = parse(source.as_bytes().to_vec(), edition, LIMITS).unwrap_or_else(|e| panic!("{e:?}"));
                let text: String = parsed.records.iter().filter_map(|r| match r { Record::Token { text, .. } => Some(text.as_str()), _ => None }).collect();
                assert_eq!(text.as_bytes(), source.as_bytes());
            }
        }
    }
    #[test]
    fn rejects_invalid_inputs() {
        assert_eq!(parse(vec![0xff], 2024, LIMITS), Err(Error::InvalidUtf8));
        assert_eq!(parse(vec![], 2000, LIMITS), Err(Error::Edition));
        assert_eq!(parse(vec![0; 2], 2024, Limits { input_bytes: 1, ..LIMITS }), Err(Error::Limit));
    }
}
