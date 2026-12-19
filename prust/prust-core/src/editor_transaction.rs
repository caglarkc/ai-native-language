//! In-memory transaction prototype. Callers must supply trusted, isolated checks and formatter.
use crate::{Action, Binding, TargetKind};
use prust_ra_adapter::editor_slots::{RustEdition, SlotError, SlotKind, validate_edit};
use std::collections::BTreeSet;
use std::sync::Mutex;

#[derive(Debug, PartialEq, Eq)]
pub enum Reject {
    Unauthorized,
    TargetMismatch,
    StaleRevision,
    HashMismatch,
    AlreadyCommitted,
    InvalidRange,
    InvalidFragment,
    OpaqueBoundary,
    Unsupported,
    SlotChanged,
    FormatOutsideSpan,
    FormatFailed,
    BaselineFailed,
    CheckFailed,
    TestFailed,
    Timeout,
    VerifierUnavailable,
    CasConflict,
    StoreUnavailable,
}
pub trait Formatter {
    fn format(&self, source: &str, edition: RustEdition) -> Result<String, Reject>;
}
pub trait CandidateChecks {
    fn baseline(&self, original: &str) -> Result<(), Reject>;
    fn check(&self, candidate: &str) -> Result<(), Reject>;
    fn test(&self, candidate: &str) -> Result<(), Reject>;
}
struct State {
    file: String,
    item: String,
    node: String,
    kind: TargetKind,
    revision: String,
    source: String,
    start: usize,
    end: usize,
    runs: BTreeSet<String>,
    sequence: u64,
}
pub struct MemoryStore {
    state: Mutex<State>,
}
fn digest(s: &str) -> String {
    blake3::hash(s.as_bytes()).to_hex().to_string()
}
fn slot_error(e: SlotError) -> Reject {
    match e {
        SlotError::Parse => Reject::InvalidFragment,
        SlotError::Unsupported => Reject::Unsupported,
        SlotError::Opaque => Reject::OpaqueBoundary,
        SlotError::Slot | SlotError::Exterior => Reject::SlotChanged,
    }
}
impl MemoryStore {
    pub fn new(
        binding: &Binding<'_>,
        source: &str,
        start: usize,
        end: usize,
    ) -> Result<Self, Reject> {
        if !binding.authorized {
            return Err(Reject::Unauthorized);
        }
        let target = source.get(start..end).ok_or(Reject::InvalidRange)?;
        if digest(target) != binding.expected_hash {
            return Err(Reject::HashMismatch);
        }
        Ok(Self {
            state: Mutex::new(State {
                file: binding.file_id.into(),
                item: binding.item_path.into(),
                node: binding.node_path.into(),
                kind: binding.kind,
                revision: binding.revision.into(),
                source: source.into(),
                start,
                end,
                runs: BTreeSet::new(),
                sequence: 0,
            }),
        })
    }
    pub(crate) fn preflight(
        &self,
        binding: &Binding<'_>,
    ) -> Result<(String, usize, usize), Reject> {
        let state = self.state.lock().map_err(|_| Reject::StoreUnavailable)?;
        if state.runs.contains(binding.run_id) {
            return Err(Reject::AlreadyCommitted);
        }
        if !binding.authorized {
            return Err(Reject::Unauthorized);
        }
        if state.revision != binding.revision {
            return Err(Reject::StaleRevision);
        }
        if digest(
            state
                .source
                .get(state.start..state.end)
                .ok_or(Reject::InvalidRange)?,
        ) != binding.expected_hash
        {
            return Err(Reject::HashMismatch);
        }
        if state.file != binding.file_id
            || state.item != binding.item_path
            || state.node != binding.node_path
            || state.kind != binding.kind
        {
            return Err(Reject::TargetMismatch);
        }
        Ok((state.source.clone(), state.start, state.end))
    }
    pub fn apply(
        &self,
        action: &Action<'_>,
        edition: RustEdition,
        formatter: &impl Formatter,
        checks: &impl CandidateChecks,
    ) -> Result<String, Reject> {
        let binding = action.binding();
        let (original, start, end) = {
            let state = self.state.lock().map_err(|_| Reject::StoreUnavailable)?;
            if state.runs.contains(binding.run_id) {
                return Err(Reject::AlreadyCommitted);
            }
            if !binding.authorized {
                return Err(Reject::Unauthorized);
            }
            if state.revision != binding.revision {
                return Err(Reject::StaleRevision);
            }
            if state.file != binding.file_id
                || state.item != binding.item_path
                || state.node != binding.node_path
                || state.kind != binding.kind
            {
                return Err(Reject::TargetMismatch);
            }
            if digest(
                state
                    .source
                    .get(state.start..state.end)
                    .ok_or(Reject::InvalidRange)?,
            ) != binding.expected_hash
            {
                return Err(Reject::HashMismatch);
            }
            (state.source.clone(), state.start, state.end)
        };
        let prefix = original.get(..start).ok_or(Reject::InvalidRange)?;
        let suffix = original.get(end..).ok_or(Reject::InvalidRange)?;
        let candidate = [prefix, action.replacement(), suffix].concat();
        let kind = match binding.kind {
            TargetKind::Expression => SlotKind::Expression,
            TargetKind::FunctionBody => SlotKind::FunctionBody,
        };
        validate_edit(
            &original,
            &candidate,
            start,
            end,
            start + action.replacement().len(),
            kind,
            edition,
        )
        .map_err(slot_error)?;
        let formatted = formatter.format(&candidate, edition)?;
        if !formatted.starts_with(prefix)
            || !formatted.ends_with(suffix)
            || formatted.len() < prefix.len() + suffix.len()
        {
            return Err(Reject::FormatOutsideSpan);
        }
        if formatter.format(&formatted, edition)? != formatted {
            return Err(Reject::FormatFailed);
        }
        let new_end = formatted.len() - suffix.len();
        validate_edit(&original, &formatted, start, end, new_end, kind, edition)
            .map_err(slot_error)?;
        checks.baseline(&original)?;
        checks.check(&formatted)?;
        checks.test(&formatted)?;
        let mut state = self.state.lock().map_err(|_| Reject::StoreUnavailable)?;
        if state.runs.contains(binding.run_id) {
            return Err(Reject::AlreadyCommitted);
        }
        if state.revision != binding.revision
            || state.file != binding.file_id
            || state.item != binding.item_path
            || state.node != binding.node_path
            || state.kind != binding.kind
            || state.source != original
            || state.start != start
            || state.end != end
            || digest(state.source.get(start..end).ok_or(Reject::InvalidRange)?)
                != binding.expected_hash
        {
            return Err(Reject::CasConflict);
        }
        let next = state
            .sequence
            .checked_add(1)
            .ok_or(Reject::StoreUnavailable)?;
        state.revision = format!("{}:{next}", state.revision);
        state.sequence = next;
        state.source = formatted;
        state.end = new_end;
        state.runs.insert(binding.run_id.into());
        Ok(state.revision.clone())
    }
    pub fn snapshot(&self) -> Result<(String, String), Reject> {
        let state = self.state.lock().map_err(|_| Reject::StoreUnavailable)?;
        Ok((state.revision.clone(), state.source.clone()))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{Op, accept_model_action, bind};
    use std::io::Write;
    use std::process::{Command, Stdio};
    use std::sync::Barrier;
    struct Rustfmt(bool);
    impl Formatter for Rustfmt {
        fn format(&self, source: &str, edition: RustEdition) -> Result<String, Reject> {
            let edition = match edition {
                RustEdition::E2021 => "2021",
                RustEdition::E2024 => "2024",
            };
            let newline = if self.0 {
                "newline_style=Windows"
            } else {
                "newline_style=Unix"
            };
            let mut child = Command::new("rustfmt")
                .args([
                    "--edition",
                    edition,
                    "--config",
                    newline,
                    "--emit",
                    "stdout",
                ])
                .stdin(Stdio::piped())
                .stdout(Stdio::piped())
                .stderr(Stdio::null())
                .spawn()
                .map_err(|_| Reject::FormatFailed)?;
            child
                .stdin
                .take()
                .ok_or(Reject::FormatFailed)?
                .write_all(source.as_bytes())
                .map_err(|_| Reject::FormatFailed)?;
            let result = child.wait_with_output().map_err(|_| Reject::FormatFailed)?;
            if !result.status.success() {
                return Err(Reject::FormatFailed);
            }
            String::from_utf8(result.stdout).map_err(|_| Reject::FormatFailed)
        }
    }
    struct Identity;
    impl Formatter for Identity {
        fn format(&self, source: &str, _: RustEdition) -> Result<String, Reject> {
            Ok(source.into())
        }
    }
    struct Checks(bool);
    impl CandidateChecks for Checks {
        fn baseline(&self, _: &str) -> Result<(), Reject> {
            Ok(())
        }
        fn check(&self, _: &str) -> Result<(), Reject> {
            if self.0 {
                Ok(())
            } else {
                Err(Reject::CheckFailed)
            }
        }
        fn test(&self, _: &str) -> Result<(), Reject> {
            Ok(())
        }
    }
    fn binding<'a>(run: &'a str, hash: &'a str) -> Binding<'a> {
        Binding {
            authorized: true,
            run_id: run,
            file_id: "file",
            item_path: "fn",
            node_path: "expr",
            revision: "r1",
            expected_hash: hash,
            target_id: "T",
            op: Op::ReplaceExpr,
            kind: TargetKind::Expression,
        }
    }
    fn message(replacement: &str) -> Vec<u8> {
        format!(r#"{{"schema_version":1,"op":"replace_expr","target_id":"T","replacement":"{replacement}"}}"#).into_bytes()
    }
    #[test]
    fn real_rustfmt_idempotent_and_failure_atomic() {
        let original = "fn f() -> i32 {\n    1\n}\n";
        let Some(start) = original.find('1') else {
            panic!("fixture")
        };
        let hash = digest("1");
        let b = binding("r", &hash);
        let Ok(bound) = bind(&b, "r1", &hash) else {
            panic!("bind")
        };
        let msg = message("2");
        let Ok(action) = accept_model_action(&bound, "assistant", &msg) else {
            panic!("action")
        };
        let Ok(store) = MemoryStore::new(&b, original, start, start + 1) else {
            panic!("store")
        };
        assert_eq!(
            store.apply(&action, RustEdition::E2024, &Rustfmt(false), &Checks(false)),
            Err(Reject::CheckFailed)
        );
        assert_eq!(store.snapshot().map(|v| v.1), Ok(original.into()));
        assert!(
            store
                .apply(&action, RustEdition::E2024, &Rustfmt(false), &Checks(true))
                .is_ok()
        );
        assert_eq!(
            store.snapshot().map(|v| v.1),
            Ok(original.replacen('1', "2", 1))
        );
        assert_eq!(
            store.apply(&action, RustEdition::E2024, &Rustfmt(false), &Checks(true)),
            Err(Reject::AlreadyCommitted)
        );
    }
    struct Rendezvous<'a>(&'a Barrier);
    impl CandidateChecks for Rendezvous<'_> {
        fn baseline(&self, _: &str) -> Result<(), Reject> {
            self.0.wait();
            Ok(())
        }
        fn check(&self, _: &str) -> Result<(), Reject> {
            Ok(())
        }
        fn test(&self, _: &str) -> Result<(), Reject> {
            Ok(())
        }
    }
    #[test]
    fn simultaneous_publish_has_one_winner() {
        let original = "// ü\r\nfn f() -> i32 { 1 }\r\n";
        let Some(start) = original.find('1') else {
            panic!("fixture")
        };
        let hash = digest("1");
        let b1 = binding("a", &hash);
        let b2 = binding("b", &hash);
        let Ok(bound1) = bind(&b1, "r1", &hash) else {
            panic!("bind")
        };
        let Ok(bound2) = bind(&b2, "r1", &hash) else {
            panic!("bind")
        };
        let msg1 = message("2");
        let msg2 = message("3");
        let Ok(a) = accept_model_action(&bound1, "assistant", &msg1) else {
            panic!("action")
        };
        let Ok(b) = accept_model_action(&bound2, "assistant", &msg2) else {
            panic!("action")
        };
        let Ok(store) = MemoryStore::new(&b1, original, start, start + 1) else {
            panic!("store")
        };
        let barrier = Barrier::new(2);
        std::thread::scope(|scope| {
            let first = scope
                .spawn(|| store.apply(&a, RustEdition::E2024, &Identity, &Rendezvous(&barrier)));
            let second = scope
                .spawn(|| store.apply(&b, RustEdition::E2024, &Identity, &Rendezvous(&barrier)));
            let Ok(x) = first.join() else {
                panic!("thread")
            };
            let Ok(y) = second.join() else {
                panic!("thread")
            };
            assert_eq!(usize::from(x.is_ok()) + usize::from(y.is_ok()), 1);
            assert!(x == Err(Reject::CasConflict) || y == Err(Reject::CasConflict));
        });
        let Ok((_, result)) = store.snapshot() else {
            panic!("snapshot")
        };
        assert!(result.starts_with("// ü\r\n"));
        assert!(result.ends_with(" }\r\n"));
    }
    #[test]
    fn noop_competitors_do_not_both_publish() {
        let original = "fn f() -> i32 { 1 }";
        let Some(start) = original.find('1') else {
            panic!("fixture")
        };
        let hash = digest("1");
        let b1 = binding("a", &hash);
        let b2 = binding("b", &hash);
        let Ok(bound1) = bind(&b1, "r1", &hash) else {
            panic!("bind")
        };
        let Ok(bound2) = bind(&b2, "r1", &hash) else {
            panic!("bind")
        };
        let msg = message("1");
        let Ok(a) = accept_model_action(&bound1, "assistant", &msg) else {
            panic!("action")
        };
        let Ok(b) = accept_model_action(&bound2, "assistant", &msg) else {
            panic!("action")
        };
        let Ok(store) = MemoryStore::new(&b1, original, start, start + 1) else {
            panic!("store")
        };
        let barrier = Barrier::new(2);
        std::thread::scope(|scope| {
            let first = scope
                .spawn(|| store.apply(&a, RustEdition::E2024, &Identity, &Rendezvous(&barrier)));
            let second = scope
                .spawn(|| store.apply(&b, RustEdition::E2024, &Identity, &Rendezvous(&barrier)));
            let Ok(x) = first.join() else {
                panic!("thread")
            };
            let Ok(y) = second.join() else {
                panic!("thread")
            };
            assert_eq!(usize::from(x.is_ok()) + usize::from(y.is_ok()), 1);
        });
    }
    #[test]
    fn function_body_real_formatter() {
        let original = "fn f() -> i32 {\n    1\n}\n";
        let Some(start) = original.find('{') else {
            panic!("fixture")
        };
        let end = original.len() - 1;
        let Some(target) = original.get(start..end) else {
            panic!("fixture")
        };
        let hash = digest(target);
        let mut b = binding("body", &hash);
        b.kind = TargetKind::FunctionBody;
        b.op = Op::ReplaceFnBody;
        let Ok(bound) = bind(&b, "r1", &hash) else {
            panic!("bind")
        };
        let msg=br#"{"schema_version":1,"op":"replace_fn_body","target_id":"T","replacement":"{\n    2\n}"}"#;
        let Ok(action) = accept_model_action(&bound, "assistant", msg) else {
            panic!("action")
        };
        let Ok(store) = MemoryStore::new(&b, original, start, end) else {
            panic!("store")
        };
        assert!(
            store
                .apply(&action, RustEdition::E2024, &Rustfmt(false), &Checks(true))
                .is_ok()
        );
    }
    struct StepChecks {
        fail: usize,
        calls: std::cell::Cell<usize>,
    }
    impl CandidateChecks for StepChecks {
        fn baseline(&self, _: &str) -> Result<(), Reject> {
            self.calls.set(self.calls.get() + 1);
            if self.fail == 1 {
                Err(Reject::BaselineFailed)
            } else {
                Ok(())
            }
        }
        fn check(&self, _: &str) -> Result<(), Reject> {
            self.calls.set(self.calls.get() + 1);
            if self.fail == 2 {
                Err(Reject::CheckFailed)
            } else {
                Ok(())
            }
        }
        fn test(&self, _: &str) -> Result<(), Reject> {
            self.calls.set(self.calls.get() + 1);
            if self.fail == 3 {
                Err(Reject::TestFailed)
            } else {
                Ok(())
            }
        }
    }
    #[test]
    fn check_failures_never_publish_or_continue() {
        let original = "fn f() -> i32 { 1 }";
        let Some(start) = original.find('1') else {
            panic!("fixture")
        };
        let hash = digest("1");
        let b = binding("r", &hash);
        let Ok(bound) = bind(&b, "r1", &hash) else {
            panic!("bind")
        };
        let msg = message("2");
        let Ok(action) = accept_model_action(&bound, "assistant", &msg) else {
            panic!("action")
        };
        for (fail, expected) in [
            (1, Reject::BaselineFailed),
            (2, Reject::CheckFailed),
            (3, Reject::TestFailed),
        ] {
            let Ok(store) = MemoryStore::new(&b, original, start, start + 1) else {
                panic!("store")
            };
            let checks = StepChecks {
                fail,
                calls: std::cell::Cell::new(0),
            };
            assert_eq!(
                store.apply(&action, RustEdition::E2024, &Identity, &checks),
                Err(expected)
            );
            assert_eq!(checks.calls.get(), fail);
            assert_eq!(store.snapshot(), Ok(("r1".into(), original.into())));
        }
    }
    #[test]
    fn real_formatter_outside_span_never_publishes() {
        let original = "fn f( )->i32 {\n    1\n}\n";
        let Some(start) = original.find('1') else {
            panic!("fixture")
        };
        let hash = digest("1");
        let b = binding("r", &hash);
        let Ok(bound) = bind(&b, "r1", &hash) else {
            panic!("bind")
        };
        let msg = message("2");
        let Ok(action) = accept_model_action(&bound, "assistant", &msg) else {
            panic!("action")
        };
        let Ok(store) = MemoryStore::new(&b, original, start, start + 1) else {
            panic!("store")
        };
        let checks = StepChecks {
            fail: 0,
            calls: std::cell::Cell::new(0),
        };
        assert_eq!(
            store.apply(&action, RustEdition::E2024, &Rustfmt(false), &checks),
            Err(Reject::FormatOutsideSpan)
        );
        assert_eq!(checks.calls.get(), 0);
        assert_eq!(store.snapshot(), Ok(("r1".into(), original.into())));
    }
    #[derive(serde::Deserialize)]
    struct Manifest {
        cases: Vec<Fixture>,
    }
    #[derive(serde::Deserialize)]
    struct Fixture {
        id: String,
        base: FixtureBase,
        action: serde_json::Value,
        expect: FixtureExpected,
    }
    #[derive(serde::Deserialize)]
    struct FixtureBase {
        revision: String,
        file: String,
        target: String,
        op: String,
        source: String,
        span: String,
    }
    #[derive(serde::Deserialize)]
    struct FixtureExpected {
        code: String,
        terminal: String,
        calls: FixtureCalls,
    }
    #[derive(serde::Deserialize)]
    struct FixtureCalls {
        baseline: usize,
        check: usize,
        test: usize,
        publish: usize,
    }
    #[derive(Default)]
    struct ManifestChecks {
        baseline: std::cell::Cell<usize>,
        check: std::cell::Cell<usize>,
        test: std::cell::Cell<usize>,
    }
    impl CandidateChecks for ManifestChecks {
        fn baseline(&self, _: &str) -> Result<(), Reject> {
            self.baseline.set(self.baseline.get() + 1);
            Ok(())
        }
        fn check(&self, _: &str) -> Result<(), Reject> {
            self.check.set(self.check.get() + 1);
            Ok(())
        }
        fn test(&self, _: &str) -> Result<(), Reject> {
            self.test.set(self.test.get() + 1);
            Ok(())
        }
    }
    #[test]
    fn independent_manifest_transaction_subset() {
        let data = include_str!("../../../docs/plan/editor/fixtures.json");
        let Ok(manifest) = serde_json::from_str::<Manifest>(data) else {
            panic!("fixture manifest")
        };
        let selected = [
            "expr-ok",
            "body-ok",
            "crlf",
            "slot",
            "format",
            "fragment",
            "opaque-sibling",
            "cfg",
        ];
        for id in selected {
            let Some(case) = manifest.cases.iter().find(|case| case.id == id) else {
                panic!("missing fixture {id}")
            };
            let source = &case.base.source;
            let Some(start) = source.find(&case.base.span) else {
                panic!("span {id}")
            };
            assert_eq!(source.matches(&case.base.span).count(), 1);
            let end = start + case.base.span.len();
            let hash = digest(&case.base.span);
            let kind = if case.base.op == "replace_expr" {
                TargetKind::Expression
            } else {
                TargetKind::FunctionBody
            };
            let op = if kind == TargetKind::Expression {
                Op::ReplaceExpr
            } else {
                Op::ReplaceFnBody
            };
            let b = Binding {
                authorized: true,
                run_id: "fixture",
                file_id: &case.base.file,
                item_path: "f",
                node_path: "target",
                revision: &case.base.revision,
                expected_hash: &hash,
                target_id: &case.base.target,
                op,
                kind,
            };
            let Ok(bound) = bind(&b, &case.base.revision, &hash) else {
                panic!("binding {id}")
            };
            let Ok(message) = serde_json::to_vec(&case.action) else {
                panic!("action json {id}")
            };
            let Ok(action) = accept_model_action(&bound, "assistant", &message) else {
                panic!("adapter {id}")
            };
            let Ok(store) = MemoryStore::new(&b, source, start, end) else {
                panic!("store {id}")
            };
            let checks = ManifestChecks::default();
            let edition = if id == "expr-ok" {
                RustEdition::E2021
            } else {
                RustEdition::E2024
            };
            let result = store.apply(&action, edition, &Rustfmt(id == "crlf"), &checks);
            let code = match result {
                Ok(_) => "ok",
                Err(Reject::SlotChanged) => "slot_changed",
                Err(Reject::FormatOutsideSpan) => "format_outside_span",
                Err(Reject::InvalidFragment) => "invalid_fragment",
                Err(Reject::Unsupported) => "unsupported",
                _ => "unexpected",
            };
            assert_eq!(code, case.expect.code, "{id}");
            let Ok((revision, output)) = store.snapshot() else {
                panic!("snapshot {id}")
            };
            if code == "ok" {
                assert_ne!(revision, case.base.revision);
                assert_eq!(
                    output,
                    source.replacen(&case.base.span, action.replacement(), 1),
                    "{id}"
                );
            } else {
                assert_eq!(revision, case.base.revision);
                assert_eq!(output, *source);
            }
            let published = usize::from(revision != case.base.revision);
            let terminal = if published == 1 {
                "COMMITTED"
            } else {
                "REJECTED"
            };
            assert_eq!(terminal, case.expect.terminal, "{id}");
            assert_eq!(published, case.expect.calls.publish, "{id}");
            assert_eq!(checks.baseline.get(), case.expect.calls.baseline, "{id}");
            assert_eq!(checks.check.get(), case.expect.calls.check, "{id}");
            assert_eq!(checks.test.get(), case.expect.calls.test, "{id}");
        }
    }
}
