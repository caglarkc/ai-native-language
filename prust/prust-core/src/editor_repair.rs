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
pub struct Diagnostic {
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
    Local(Diagnostic),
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
    if d.run != b.run_id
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
pub fn run<M, E: ConstraintEngine<Mask = M>, T: Tokenizer, G: Generator<M>, C: LocalChecks>(
    bound: &Bound<'_>,
    store: &MemoryStore,
    request: &Request<'_>,
    scope: &mut impl ScopeProvider,
    tokenizer: &T,
    engine: &E,
    generator: &mut G,
    formatter: &impl Formatter,
    checks: &C,
    edition: RustEdition,
) -> Result<String, Error> {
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
