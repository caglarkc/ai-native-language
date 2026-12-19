//! One-repair orchestration over trusted local check metadata; not an external verifier.
use crate::editor_context::{ConstraintEngine, Prepared, Request, ScopeProvider, Tokenizer};
use crate::editor_transaction::{CandidateChecks, Formatter, MemoryStore, Reject};
use crate::{Bound, accept_model_action};
use prust_ra_adapter::editor_slots::RustEdition;
use std::cell::{Cell, RefCell};

#[derive(Clone, Copy)]
pub enum Code {
    TypeMismatch,
    LocalSyntax,
}
#[derive(Clone, Copy)]
pub enum Origin {
    LocalCompiler,
    LocalSyntax,
    Macro,
    Build,
    Unknown,
}
pub struct Diagnostic {
    pub origin: Origin,
    pub code: Code,
    pub run: String,
    pub file: String,
    pub item: String,
    pub node: String,
    pub candidate_digest: String,
    pub replacement_digest: String,
    pub start: usize,
    pub end: usize,
}
pub enum CheckFailure {
    Local(Box<Diagnostic>),
    StatusOnly,
    Terminal(Reject),
}
/// Trusted checker must authenticate source and origin; status-only external results cannot repair.
pub trait LocalChecks {
    fn baseline(&self, source: &str) -> Result<(), Reject>;
    fn check(&self, candidate: &str) -> Result<(), CheckFailure>;
    fn test(&self, candidate: &str) -> Result<(), Reject>;
}
pub trait Generator<M> {
    fn generate(&mut self, context: &str, mask: &M) -> Vec<u8>;
}
struct Attempt<'a, C> {
    checker: &'a C,
    baseline_done: &'a Cell<bool>,
    failure: &'a RefCell<Option<(CheckFailure, String)>>,
}
impl<C: LocalChecks> CandidateChecks for Attempt<'_, C> {
    fn baseline(&self, original: &str) -> Result<(), Reject> {
        if self.baseline_done.get() {
            return Ok(());
        }
        self.checker.baseline(original)?;
        self.baseline_done.set(true);
        Ok(())
    }
    fn check(&self, candidate: &str) -> Result<(), Reject> {
        match self.checker.check(candidate) {
            Ok(()) => Ok(()),
            Err(CheckFailure::Terminal(e)) => Err(e),
            Err(e) => {
                *self.failure.borrow_mut() = Some((e, candidate.into()));
                Err(Reject::CheckFailed)
            }
        }
    }
    fn test(&self, candidate: &str) -> Result<(), Reject> {
        self.checker.test(candidate)
    }
}
fn hash(s: &str) -> String {
    blake3::hash(s.as_bytes()).to_hex().to_string()
}
/// Reject formatting shifts: no raw-to-formatted span mapping is claimed.
fn sanitized(
    bound: &Bound<'_>,
    replacement: &str,
    candidate: &str,
    original: &str,
    start: usize,
    end: usize,
    d: &Diagnostic,
) -> Option<String> {
    let b = bound.binding();
    let prefix = original.get(..start)?;
    let suffix = original.get(end..)?;
    if !matches!(
        (d.origin, d.code),
        (Origin::LocalCompiler, Code::TypeMismatch) | (Origin::LocalSyntax, Code::LocalSyntax)
    ) || d.run != b.run_id
        || d.file != b.file_id
        || d.item != b.item_path
        || d.node != b.node_path
        || d.candidate_digest != hash(candidate)
        || d.replacement_digest != hash(replacement)
        || candidate != [prefix, replacement, suffix].concat()
        || d.start > d.end
        || d.end > replacement.len()
        || !replacement.is_char_boundary(d.start)
        || !replacement.is_char_boundary(d.end)
    {
        return None;
    }
    let (code, summary) = match d.code {
        Code::TypeMismatch => ("E0308", "Type mismatch in replacement"),
        Code::LocalSyntax => ("syntax", "Syntax error in replacement"),
    };
    Some(format!("{code}: {summary}; bytes [{}, {})", d.start, d.end))
}
#[derive(Debug, PartialEq, Eq)]
pub enum Error {
    Transaction(Reject),
    Context,
    InvalidAction,
    SourceMismatch,
    PinChanged,
}
/// `request` and pinned tokenizer/runtime/mask must come from the trusted host.
pub struct RunInput<'a, 'b, 'c> {
    pub bound: &'a Bound<'b>,
    pub store: &'a MemoryStore,
    pub request: &'a Request<'c>,
    pub edition: RustEdition,
}
pub fn run<M, E: ConstraintEngine<Mask = M>, T: Tokenizer, G: Generator<M>, C: LocalChecks>(
    input: RunInput<'_, '_, '_>,
    scope: &mut impl ScopeProvider,
    tokenizer: &T,
    engine: &E,
    generator: &mut G,
    formatter: &impl Formatter,
    checks: &C,
) -> Result<String, Error> {
    let RunInput {
        bound,
        store,
        request,
        edition,
    } = input;
    let (original, start, end) = store
        .preflight(bound.binding())
        .map_err(Error::Transaction)?;
    if request.source != original
        || request.repair.is_some()
        || tokenizer.revision().is_empty()
        || engine.revision().is_empty()
    {
        return Err(Error::SourceMismatch);
    }
    let tok_pin = tokenizer.revision().to_owned();
    let mask_pin = engine.revision().to_owned();
    let prepared = Prepared::new(bound, scope);
    let mask = prepared.mask(engine);
    let first = prepared
        .context(request, tokenizer)
        .map_err(|_| Error::Context)?;
    let message = generator.generate(&first.serialized, &mask);
    let action =
        accept_model_action(bound, "assistant", &message).map_err(|_| Error::InvalidAction)?;
    let done = Cell::new(false);
    let failure = RefCell::new(None);
    let attempt = Attempt {
        checker: checks,
        baseline_done: &done,
        failure: &failure,
    };
    match store.apply(&action, edition, formatter, &attempt) {
        Ok(revision) => return Ok(revision),
        Err(Reject::CheckFailed) => {}
        Err(e) => return Err(Error::Transaction(e)),
    }
    let Some((CheckFailure::Local(d), candidate)) = failure.into_inner() else {
        return Err(Error::Transaction(Reject::CheckFailed));
    };
    let Some(diagnostic) = sanitized(
        bound,
        action.replacement(),
        &candidate,
        &original,
        start,
        end,
        &d,
    ) else {
        return Err(Error::Transaction(Reject::CheckFailed));
    };
    let current = store
        .preflight(bound.binding())
        .map_err(Error::Transaction)?;
    if current != (original.clone(), start, end) {
        return Err(Error::SourceMismatch);
    }
    if tokenizer.revision() != tok_pin || engine.revision() != mask_pin {
        return Err(Error::PinChanged);
    }
    let repair = Request {
        task: request.task,
        source: request.source,
        signature: request.signature,
        examples: request.examples.clone(),
        neighbors: request.neighbors.clone(),
        runtime_revision: request.runtime_revision,
        repair: Some((action.replacement(), &diagnostic)),
    };
    let context = prepared
        .context(&repair, tokenizer)
        .map_err(|_| Error::Context)?;
    let message = generator.generate(&context.serialized, &mask);
    let repaired =
        accept_model_action(bound, "assistant", &message).map_err(|_| Error::InvalidAction)?;
    let failure = RefCell::new(None);
    let attempt = Attempt {
        checker: checks,
        baseline_done: &done,
        failure: &failure,
    };
    store
        .apply(&repaired, edition, formatter, &attempt)
        .map_err(Error::Transaction)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::editor_transaction::Formatter;
    use crate::{Binding, Op, TargetKind, bind};
    struct Scope(Cell<usize>);
    impl ScopeProvider for Scope {
        fn query(&mut self, _: &Bound<'_>) -> String {
            self.0.set(self.0.get() + 1);
            "scope".into()
        }
    }
    struct Tok;
    impl Tokenizer for Tok {
        fn count(&self, _: &str) -> usize {
            1
        }
        fn revision(&self) -> &str {
            "tok1"
        }
    }
    struct Engine;
    impl ConstraintEngine for Engine {
        type Mask = (String, Op);
        fn revision(&self) -> &str {
            "mask1"
        }
        fn mask(&self, target: &str, op: Op) -> Self::Mask {
            (target.into(), op)
        }
    }
    struct Model {
        calls: usize,
        leak: bool,
    }
    impl Generator<(String, Op)> for Model {
        fn generate(&mut self, context: &str, mask: &(String, Op)) -> Vec<u8> {
            self.calls += 1;
            assert_eq!(mask, &("T".into(), Op::ReplaceExpr));
            if context.contains("SECRET-CANARY") {
                self.leak = true;
            }
            if self.calls == 2 {
                assert!(context.contains("E0308"));
                assert!(context.contains("previous_replacement"));
            }
            let value = if self.calls == 1 { "2" } else { "3" };
            format!(r#"{{"schema_version":1,"op":"replace_expr","target_id":"T","replacement":"{value}"}}"#).into_bytes()
        }
    }
    struct Fmt;
    impl Formatter for Fmt {
        fn format(&self, source: &str, _: RustEdition) -> Result<String, Reject> {
            Ok(source.into())
        }
    }
    #[derive(Clone, Copy)]
    enum Mode {
        Recover,
        Twice,
        Status,
        Timeout,
        Unavailable,
        FormatShift,
        WrongFile,
        WrongRun,
        Macro,
        Build,
        Unknown,
        BadSpan,
        Baseline,
        Test,
    }
    struct Checks {
        mode: Mode,
        baseline: Cell<usize>,
        check: Cell<usize>,
        test: Cell<usize>,
    }
    impl LocalChecks for Checks {
        fn baseline(&self, _: &str) -> Result<(), Reject> {
            self.baseline.set(self.baseline.get() + 1);
            if matches!(self.mode, Mode::Baseline) {
                Err(Reject::BaselineFailed)
            } else {
                Ok(())
            }
        }
        fn check(&self, candidate: &str) -> Result<(), CheckFailure> {
            self.check.set(self.check.get() + 1);
            if self.check.get() == 1 || matches!(self.mode, Mode::Twice) {
                if matches!(self.mode, Mode::Status) {
                    return Err(CheckFailure::StatusOnly);
                }
                if matches!(self.mode, Mode::Timeout) {
                    return Err(CheckFailure::Terminal(Reject::Timeout));
                }
                if matches!(self.mode, Mode::Unavailable) {
                    return Err(CheckFailure::Terminal(Reject::VerifierUnavailable));
                }
                let rep = if matches!(self.mode, Mode::FormatShift) {
                    "2+0"
                } else if self.check.get() == 1 {
                    "2"
                } else {
                    "3"
                };
                return Err(CheckFailure::Local(Box::new(Diagnostic {
                    origin: match self.mode {
                        Mode::Macro => Origin::Macro,
                        Mode::Build => Origin::Build,
                        Mode::Unknown => Origin::Unknown,
                        _ => Origin::LocalCompiler,
                    },
                    code: Code::TypeMismatch,
                    run: if matches!(self.mode, Mode::WrongRun) {
                        "bad"
                    } else {
                        "r"
                    }
                    .into(),
                    file: if matches!(self.mode, Mode::WrongFile) {
                        "bad"
                    } else if matches!(self.mode, Mode::Recover) {
                        "SECRET-CANARY"
                    } else {
                        "file"
                    }
                    .into(),
                    item: "item".into(),
                    node: "node".into(),
                    candidate_digest: hash(candidate),
                    replacement_digest: hash(rep),
                    start: 0,
                    end: if matches!(self.mode, Mode::BadSpan) {
                        99
                    } else {
                        1
                    },
                })));
            }
            Ok(())
        }
        fn test(&self, _: &str) -> Result<(), Reject> {
            self.test.set(self.test.get() + 1);
            if matches!(self.mode, Mode::Test) {
                Err(Reject::TestFailed)
            } else {
                Ok(())
            }
        }
    }
    #[test]
    fn one_repair_is_bound_and_terminal_paths_publish_nothing() {
        for mode in [
            Mode::Recover,
            Mode::Twice,
            Mode::Status,
            Mode::Timeout,
            Mode::Unavailable,
            Mode::WrongFile,
            Mode::WrongRun,
            Mode::Macro,
            Mode::Build,
            Mode::Unknown,
            Mode::BadSpan,
            Mode::Baseline,
            Mode::Test,
        ] {
            let source = "// ü\r\nfn f() -> i32 { 1 }\r\n";
            let Some(start) = source.find('1') else {
                panic!("fixture")
            };
            let target_hash = hash("1");
            let b = Binding {
                authorized: true,
                run_id: "r",
                file_id: if matches!(mode, Mode::Recover) {
                    "SECRET-CANARY"
                } else {
                    "file"
                },
                item_path: "item",
                node_path: "node",
                revision: "r1",
                expected_hash: &target_hash,
                target_id: "T",
                op: Op::ReplaceExpr,
                kind: TargetKind::Expression,
            };
            let Ok(bound) = bind(&b, "r1", &target_hash) else {
                panic!("bind")
            };
            let Ok(store) = MemoryStore::new(&b, source, start, start + 1) else {
                panic!("store")
            };
            let req = Request {
                task: "change",
                source,
                signature: "fn f",
                examples: vec![],
                neighbors: vec![],
                runtime_revision: "run1",
                repair: None,
            };
            let mut scope = Scope(Cell::new(0));
            let mut model = Model {
                calls: 0,
                leak: false,
            };
            let checks = Checks {
                mode,
                baseline: Cell::new(0),
                check: Cell::new(0),
                test: Cell::new(0),
            };
            let result = run(
                RunInput {
                    bound: &bound,
                    store: &store,
                    request: &req,
                    edition: RustEdition::E2024,
                },
                &mut scope,
                &Tok,
                &Engine,
                &mut model,
                &Fmt,
                &checks,
            );
            let Ok((revision, output)) = store.snapshot() else {
                panic!("snapshot")
            };
            assert_eq!(scope.0.get(), 1);
            assert!(!model.leak);
            assert_eq!(checks.baseline.get(), 1);
            if matches!(mode, Mode::Recover) {
                assert!(result.is_ok());
                assert_ne!(revision, "r1");
                assert_eq!(output, source.replacen('1', "3", 1));
                assert_eq!(
                    (model.calls, checks.check.get(), checks.test.get()),
                    (2, 2, 1)
                );
            } else {
                assert!(result.is_err());
                assert_eq!((revision.as_str(), output.as_str()), ("r1", source));
                let expected = if matches!(mode, Mode::Twice | Mode::Test) {
                    2
                } else {
                    1
                };
                assert_eq!(model.calls, expected);
                assert_eq!(checks.test.get(), usize::from(matches!(mode, Mode::Test)));
            }
        }
    }
    #[test]
    fn sanitizer_rejects_non_utf8_boundaries_and_wrong_digest() {
        let h = hash("ü");
        let b = Binding {
            authorized: true,
            run_id: "r",
            file_id: "f",
            item_path: "i",
            node_path: "n",
            revision: "v",
            expected_hash: &h,
            target_id: "T",
            op: Op::ReplaceExpr,
            kind: TargetKind::Expression,
        };
        let Ok(bound) = bind(&b, "v", &h) else {
            panic!("bind")
        };
        let mut d = Diagnostic {
            origin: Origin::LocalSyntax,
            code: Code::LocalSyntax,
            run: "r".into(),
            file: "f".into(),
            item: "i".into(),
            node: "n".into(),
            candidate_digest: hash("ü"),
            replacement_digest: hash("ü"),
            start: 1,
            end: 2,
        };
        assert!(sanitized(&bound, "ü", "ü", "x", 0, 1, &d).is_none());
        d.start = 0;
        d.candidate_digest = "SECRET-CANARY".into();
        assert!(sanitized(&bound, "ü", "ü", "x", 0, 1, &d).is_none());
    }
    #[test]
    fn formatter_shift_and_mismatched_target_never_sanitize() {
        let h = hash("1");
        let b = Binding {
            authorized: true,
            run_id: "r",
            file_id: "f",
            item_path: "i",
            node_path: "n",
            revision: "v",
            expected_hash: &h,
            target_id: "T",
            op: Op::ReplaceExpr,
            kind: TargetKind::Expression,
        };
        let Ok(bound) = bind(&b, "v", &h) else {
            panic!("bind")
        };
        let mut d = Diagnostic {
            origin: Origin::LocalCompiler,
            code: Code::TypeMismatch,
            run: "r".into(),
            file: "f".into(),
            item: "i".into(),
            node: "n".into(),
            candidate_digest: hash(" 2 "),
            replacement_digest: hash("2"),
            start: 0,
            end: 1,
        };
        assert!(sanitized(&bound, "2", " 2 ", "1", 0, 1, &d).is_none());
        d.candidate_digest = hash("2");
        assert!(sanitized(&bound, "2", "2", "1", 0, 1, &d).is_some());
        d.item = "wrong".into();
        assert!(sanitized(&bound, "2", "2", "1", 0, 1, &d).is_none());
        d.item = "i".into();
        d.node = "wrong".into();
        assert!(sanitized(&bound, "2", "2", "1", 0, 1, &d).is_none());
    }
    struct Success;
    impl CandidateChecks for Success {
        fn baseline(&self, _: &str) -> Result<(), Reject> {
            Ok(())
        }
        fn check(&self, _: &str) -> Result<(), Reject> {
            Ok(())
        }
        fn test(&self, _: &str) -> Result<(), Reject> {
            Ok(())
        }
    }
    struct Competing<'a> {
        store: &'a MemoryStore,
        hash: &'a str,
    }
    impl LocalChecks for Competing<'_> {
        fn baseline(&self, _: &str) -> Result<(), Reject> {
            Ok(())
        }
        fn check(&self, candidate: &str) -> Result<(), CheckFailure> {
            let b = Binding {
                authorized: true,
                run_id: "rival",
                file_id: "file",
                item_path: "item",
                node_path: "node",
                revision: "r1",
                expected_hash: self.hash,
                target_id: "T",
                op: Op::ReplaceExpr,
                kind: TargetKind::Expression,
            };
            let Ok(bound) = bind(&b, "r1", self.hash) else {
                panic!("bind")
            };
            let msg =
                br#"{"schema_version":1,"op":"replace_expr","target_id":"T","replacement":"4"}"#;
            let Ok(action) = accept_model_action(&bound, "assistant", msg) else {
                panic!("action")
            };
            assert!(
                self.store
                    .apply(&action, RustEdition::E2024, &Fmt, &Success)
                    .is_ok()
            );
            Err(CheckFailure::Local(Box::new(Diagnostic {
                origin: Origin::LocalCompiler,
                code: Code::TypeMismatch,
                run: "r".into(),
                file: "file".into(),
                item: "item".into(),
                node: "node".into(),
                candidate_digest: hash(candidate),
                replacement_digest: hash("2"),
                start: 0,
                end: 1,
            })))
        }
        fn test(&self, _: &str) -> Result<(), Reject> {
            panic!("test must not run")
        }
    }
    #[test]
    fn competing_revision_stops_before_repair_generation() {
        let source = "fn f() -> i32 { 1 }";
        let Some(start) = source.find('1') else {
            panic!("fixture")
        };
        let h = hash("1");
        let b = Binding {
            authorized: true,
            run_id: "r",
            file_id: "file",
            item_path: "item",
            node_path: "node",
            revision: "r1",
            expected_hash: &h,
            target_id: "T",
            op: Op::ReplaceExpr,
            kind: TargetKind::Expression,
        };
        let Ok(bound) = bind(&b, "r1", &h) else {
            panic!("bind")
        };
        let Ok(store) = MemoryStore::new(&b, source, start, start + 1) else {
            panic!("store")
        };
        let req = Request {
            task: "change",
            source,
            signature: "fn f",
            examples: vec![],
            neighbors: vec![],
            runtime_revision: "v",
            repair: None,
        };
        let mut scope = Scope(Cell::new(0));
        let mut model = Model {
            calls: 0,
            leak: false,
        };
        assert_eq!(
            run(
                RunInput {
                    bound: &bound,
                    store: &store,
                    request: &req,
                    edition: RustEdition::E2024
                },
                &mut scope,
                &Tok,
                &Engine,
                &mut model,
                &Fmt,
                &Competing {
                    store: &store,
                    hash: &h
                }
            ),
            Err(Error::Transaction(Reject::StaleRevision))
        );
        assert_eq!(model.calls, 1);
        assert_eq!(scope.0.get(), 1);
        let Ok((_, value)) = store.snapshot() else {
            panic!("snapshot")
        };
        assert_eq!(value, source.replacen('1', "4", 1));
    }
    struct ShiftFmt;
    impl Formatter for ShiftFmt {
        fn format(&self, source: &str, _: RustEdition) -> Result<String, Reject> {
            Ok(source.replace("2+0", "2 + 0"))
        }
    }
    struct ShiftModel(usize);
    impl Generator<(String, Op)> for ShiftModel {
        fn generate(&mut self, _: &str, _: &(String, Op)) -> Vec<u8> {
            self.0 += 1;
            br#"{"schema_version":1,"op":"replace_expr","target_id":"T","replacement":"2+0"}"#
                .to_vec()
        }
    }
    #[test]
    fn formatting_shift_is_terminal_before_repair() {
        let source = "fn f() -> i32 { 1 }";
        let Some(start) = source.find('1') else {
            panic!("fixture")
        };
        let h = hash("1");
        let b = Binding {
            authorized: true,
            run_id: "r",
            file_id: "file",
            item_path: "item",
            node_path: "node",
            revision: "r1",
            expected_hash: &h,
            target_id: "T",
            op: Op::ReplaceExpr,
            kind: TargetKind::Expression,
        };
        let Ok(bound) = bind(&b, "r1", &h) else {
            panic!("bind")
        };
        let Ok(store) = MemoryStore::new(&b, source, start, start + 1) else {
            panic!("store")
        };
        let req = Request {
            task: "change",
            source,
            signature: "fn f",
            examples: vec![],
            neighbors: vec![],
            runtime_revision: "v",
            repair: None,
        };
        let mut scope = Scope(Cell::new(0));
        let mut model = ShiftModel(0);
        let checks = Checks {
            mode: Mode::FormatShift,
            baseline: Cell::new(0),
            check: Cell::new(0),
            test: Cell::new(0),
        };
        assert_eq!(
            run(
                RunInput {
                    bound: &bound,
                    store: &store,
                    request: &req,
                    edition: RustEdition::E2024
                },
                &mut scope,
                &Tok,
                &Engine,
                &mut model,
                &ShiftFmt,
                &checks
            ),
            Err(Error::Transaction(Reject::CheckFailed))
        );
        assert_eq!(model.0, 1);
        assert_eq!(checks.test.get(), 0);
        assert_eq!(store.snapshot(), Ok(("r1".into(), source.into())));
    }
}
