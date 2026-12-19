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
    CasConflict,
    StoreUnavailable,
}
pub trait Formatter {
    fn format(&self, source: &str) -> Result<String, Reject>;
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
            }),
        })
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
        let formatted = formatter.format(&candidate)?;
        if !formatted.starts_with(prefix)
            || !formatted.ends_with(suffix)
            || formatted.len() < prefix.len() + suffix.len()
        {
            return Err(Reject::FormatOutsideSpan);
        }
        if formatter.format(&formatted)? != formatted {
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
        state.revision = digest(&formatted);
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
