#![deny(clippy::unwrap_used, clippy::expect_used, clippy::indexing_slicing)]

pub mod editor_context;
pub mod editor_repair;
pub mod editor_transaction;

use serde::Deserialize;
use serde_json::value::RawValue;

#[derive(Debug, PartialEq, Eq)]
pub enum Reject {
    Unauthorized,
    StaleRevision,
    HashMismatch,
    InvalidJson,
    TargetMismatch,
}

#[derive(Debug, PartialEq, Eq, Clone, Copy, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Op {
    ReplaceExpr,
    ReplaceFnBody,
}

#[derive(Debug, PartialEq, Eq, Clone, Copy)]
pub enum TargetKind {
    Expression,
    FunctionBody,
}

#[derive(Debug, PartialEq, Eq)]
pub struct Binding<'a> {
    pub authorized: bool,
    pub run_id: &'a str,
    pub file_id: &'a str,
    pub item_path: &'a str,
    pub node_path: &'a str,
    pub revision: &'a str,
    pub expected_hash: &'a str,
    pub target_id: &'a str,
    pub op: Op,
    pub kind: TargetKind,
}

#[derive(Debug, PartialEq, Eq)]
pub struct Bound<'a> {
    binding: &'a Binding<'a>,
}

impl<'a> Bound<'a> {
    pub fn binding(&self) -> &Binding<'a> {
        self.binding
    }
}

pub fn bind<'a>(binding: &'a Binding<'a>, revision: &str, hash: &str) -> Result<Bound<'a>, Reject> {
    if !binding.authorized {
        return Err(Reject::Unauthorized);
    }
    if binding.revision != revision {
        return Err(Reject::StaleRevision);
    }
    if binding.expected_hash != hash {
        return Err(Reject::HashMismatch);
    }
    if [
        binding.run_id,
        binding.file_id,
        binding.item_path,
        binding.node_path,
        binding.target_id,
    ]
    .iter()
    .any(|s| s.is_empty())
    {
        return Err(Reject::TargetMismatch);
    }
    if !matches!(
        (binding.op, binding.kind),
        (Op::ReplaceExpr, TargetKind::Expression) | (Op::ReplaceFnBody, TargetKind::FunctionBody)
    ) {
        return Err(Reject::TargetMismatch);
    }
    Ok(Bound { binding })
}

#[derive(Debug, PartialEq, Eq)]
pub struct Action<'a> {
    bound: &'a Bound<'a>,
    replacement: String,
}

impl<'a> Action<'a> {
    pub fn op(&self) -> Op {
        self.bound.binding.op
    }
    pub fn target_id(&self) -> &str {
        self.bound.binding.target_id
    }
    pub fn replacement(&self) -> &str {
        &self.replacement
    }
    pub fn binding(&self) -> &Binding<'a> {
        self.bound.binding
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Wire<'a> {
    #[serde(borrow)]
    schema_version: &'a RawValue,
    op: Op,
    target_id: String,
    replacement: String,
}

fn is_one(raw: &str) -> bool {
    let (mantissa, exponent) = match raw.split_once(['e', 'E']) {
        Some((m, e)) => match e.parse::<i64>() {
            Ok(n) => (m, n),
            Err(_) => return false,
        },
        None => (raw, 0),
    };
    if mantissa.starts_with('-') {
        return false;
    }
    let fraction = mantissa.split_once('.').map_or(0, |(_, f)| f.len());
    let digits: String = mantissa.chars().filter(|c| *c != '.').collect();
    let Some(one) = digits.find('1') else {
        return false;
    };
    if digits.chars().filter(|c| *c != '0').count() != 1 {
        return false;
    }
    let trailing = digits.len().saturating_sub(one + 1);
    i64::try_from(fraction)
        .ok()
        .zip(i64::try_from(trailing).ok())
        .is_some_and(|(f, t)| exponent == f - t)
}

pub fn accept_model_action<'a>(
    bound: &'a Bound<'a>,
    role: &str,
    message: &[u8],
) -> Result<Action<'a>, Reject> {
    if role != "assistant" {
        return Err(Reject::Unauthorized);
    }
    if message.len() > 20_000 {
        return Err(Reject::InvalidJson);
    }
    let text = std::str::from_utf8(message).map_err(|_| Reject::InvalidJson)?;
    if !text
        .trim_start_matches([' ', '\t', '\r', '\n'])
        .starts_with('{')
    {
        return Err(Reject::InvalidJson);
    }
    let wire: Wire<'_> = serde_json::from_slice(message).map_err(|_| Reject::InvalidJson)?;
    let alias = &wire.target_id;
    let mut chars = alias.chars();
    let valid_alias = chars.next().is_some_and(|c| c.is_ascii_alphabetic())
        && chars.all(|c| c.is_ascii_alphanumeric() || c == '_' || c == '-')
        && alias.len() <= 32;
    if !is_one(wire.schema_version.get())
        || !valid_alias
        || wire.replacement.is_empty()
        || wire.replacement.len() > 16_384
        || wire.replacement.chars().count() > 16_384
    {
        return Err(Reject::InvalidJson);
    }
    if wire.op != bound.binding.op || wire.target_id != bound.binding.target_id {
        return Err(Reject::TargetMismatch);
    }
    Ok(Action {
        bound,
        replacement: wire.replacement,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    fn binding() -> Binding<'static> {
        Binding {
            authorized: true,
            run_id: "run",
            file_id: "file",
            item_path: "item",
            node_path: "node",
            revision: "r1",
            expected_hash: "h1",
            target_id: "T1",
            op: Op::ReplaceExpr,
            kind: TargetKind::Expression,
        }
    }
    fn run(s: &[u8]) -> Result<(), Reject> {
        let b = binding();
        match bind(&b, "r1", "h1") {
            Ok(bound) => accept_model_action(&bound, "assistant", s).map(|_| ()),
            Err(e) => Err(e),
        }
    }
    fn msg(version: &str) -> String {
        format!(
            r#"{{"schema_version":{version},"op":"replace_expr","target_id":"T1","replacement":"x"}}"#
        )
    }
    #[test]
    fn numeric_const_exact() {
        for v in ["1", "1.0", "10e-1", "0.01e2", "1e0"] {
            assert!(run(msg(v).as_bytes()).is_ok(), "{v}");
        }
        for v in ["1.00000000000000001", "true", "\"1\"", "0", "-1"] {
            assert_eq!(run(msg(v).as_bytes()), Err(Reject::InvalidJson), "{v}");
        }
    }
    #[test]
    fn rejects_invalid_messages() {
        for s in [
            r#"{"schema_version":1,"op":"replace_expr","target_id":"T1","replacement":"x","replacement":"y"}"#,
            r#"{"schema_version":1,"op":"replace_expr","target_id":"T1","replacement":"x","path":"a"}"#,
            r#"{"schema_version":1,"op":"replace_expr","target_id":"T1","replacement":"x"} {}"#,
            "[]",
            "```json",
            r#"{"schema_version":1,"op":"replace_expr","target_id":"T1","replacement":""}"#,
        ] {
            assert_eq!(run(s.as_bytes()), Err(Reject::InvalidJson));
        }
        assert_eq!(run(&[0xff]), Err(Reject::InvalidJson));
        assert_eq!(run(&vec![b' '; 20_001]), Err(Reject::InvalidJson));
        assert_eq!(
            run(msg("1")
                .replace("\"x\"", &format!("\"{}\"", "é".repeat(8193)))
                .as_bytes()),
            Err(Reject::InvalidJson)
        );
    }
    #[test]
    fn binding_and_role_guards() {
        let mut b = binding();
        assert!(matches!(
            bind(&b, "old", "wrong"),
            Err(Reject::StaleRevision)
        ));
        assert!(matches!(bind(&b, "r1", "wrong"), Err(Reject::HashMismatch)));
        b.authorized = false;
        assert!(matches!(
            bind(&b, "old", "wrong"),
            Err(Reject::Unauthorized)
        ));
        b.authorized = true;
        if let Ok(bound) = bind(&b, "r1", "h1") {
            assert_eq!(
                accept_model_action(&bound, "user", b"bad").map(|_| ()),
                Err(Reject::Unauthorized)
            );
        } else {
            panic!("bind failed");
        }
        assert_eq!(
            run(msg("1").replace("T1", "T2").as_bytes()),
            Err(Reject::TargetMismatch)
        );
        assert_eq!(
            run(msg("1")
                .replace("replace_expr", "replace_fn_body")
                .as_bytes()),
            Err(Reject::TargetMismatch)
        );
        assert_eq!(
            run(msg("1").replace("T1", "../bad").as_bytes()),
            Err(Reject::InvalidJson)
        );
        assert_eq!(
            run(msg("1").replace("replace_expr", "bad").as_bytes()),
            Err(Reject::InvalidJson)
        );
    }
    #[test]
    fn all_duplicate_fields_fail() {
        for suffix in [
            r#", "schema_version":1"#,
            r#", "op":"replace_expr""#,
            r#", "target_id":"T1""#,
            r#", "replacement":"x""#,
        ] {
            let value = msg("1").replace('}', &format!("{suffix}}}"));
            assert_eq!(run(value.as_bytes()), Err(Reject::InvalidJson));
        }
    }
    #[test]
    fn limits_duplicates_and_body() {
        let base = msg("1");
        let exact = format!("{}{}", base, " ".repeat(20_000 - base.len()));
        assert!(run(exact.as_bytes()).is_ok());
        assert_eq!(
            run(format!("{exact} ").as_bytes()),
            Err(Reject::InvalidJson)
        );
        for (n, ok) in [(8192, true), (8193, false)] {
            let value = msg("1").replace("\"x\"", &format!("\"{}\"", "é".repeat(n)));
            assert_eq!(run(value.as_bytes()).is_ok(), ok);
        }
        assert_eq!(run(br#"{"schema_version":1,"op":"replace_expr","target_id":"T1","replacement":"x","replace\u006dent":"y"}"#), Err(Reject::InvalidJson));
        assert_eq!(
            run(br#"{"schema_version":1,"op":"replace_expr","target_id":"T1"}"#),
            Err(Reject::InvalidJson)
        );
        let exact_plus_one = msg("1").replace("\"x\"", &format!("\"{}x\"", "é".repeat(8192)));
        assert_eq!(run(exact_plus_one.as_bytes()), Err(Reject::InvalidJson));
        let mut b = binding();
        b.op = Op::ReplaceFnBody;
        b.kind = TargetKind::FunctionBody;
        let body = msg("1")
            .replace("replace_expr", "replace_fn_body")
            .replace("\"x\"", "\"{ x }\"");
        if let Ok(bound) = bind(&b, "r1", "h1") {
            assert!(accept_model_action(&bound, "assistant", body.as_bytes()).is_ok());
        } else {
            panic!("bind failed");
        }
    }
}
