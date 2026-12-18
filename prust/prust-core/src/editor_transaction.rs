//! EDT-04 isolated prototype. Not exported until the parser and store adapters are integrated.
//! Implementations of `SlotGate` and `AtomicStore` are trusted boundaries; mock implementations
//! do not prove Rust syntax, formatting, storage isolation, or D14 interoperability.

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Kind {
    Expression,
    FunctionBody,
}
#[derive(Debug, PartialEq, Eq)]
pub enum Reject {
    InvalidRange,
    InvalidUtf8,
    InvalidFragment,
    SlotChanged,
    FormatOutsideSpan,
    CheckFailed,
    CasConflict,
    AlreadyCommitted,
}

pub struct Snapshot<'a> {
    pub revision: &'a str,
    pub target_hash: &'a str,
    pub source: &'a str,
    pub start: usize,
    pub end: usize,
    pub kind: Kind,
}
/// An adapter must fully parse the fragment and enclosing source, verify selected typed slot,
/// opaque/unsupported boundaries, exterior CST roles and pinned idempotent formatting. It must
/// return only formatted replacement bytes, not modify the snapshot or publish anything.
pub trait SlotGate {
    fn validate_and_format(
        &self,
        snapshot: &Snapshot<'_>,
        replacement: &str,
    ) -> Result<String, Reject>;
}
/// One atomic operation checks revision, target hash, and run replay, then publishes the entire
/// immutable candidate. Err means nothing was published. Implementations must serialize rivals.
pub trait AtomicStore {
    type Revision;
    fn compare_and_publish(
        &mut self,
        run: &str,
        revision: &str,
        hash: &str,
        candidate: &str,
    ) -> Result<Self::Revision, Reject>;
}
/// This boundary is a placeholder for a separately isolated verifier, not a verifier implementation.
pub trait CandidateChecks {
    fn check_and_test(&self, candidate: &str) -> Result<(), Reject>;
}
/// Construct a private candidate; only verified candidates reach the atomic store.
pub fn publish_checked<S: AtomicStore, G: SlotGate, C: CandidateChecks>(
    snapshot: &Snapshot<'_>,
    run: &str,
    replacement: &str,
    checks: &C,
    gate: &G,
    store: &mut S,
) -> Result<S::Revision, Reject> {
    let Some(prefix) = snapshot.source.get(..snapshot.start) else {
        return Err(Reject::InvalidRange);
    };
    let Some(suffix) = snapshot.source.get(snapshot.end..) else {
        return Err(Reject::InvalidRange);
    };
    if snapshot.start > snapshot.end || snapshot.source.get(snapshot.start..snapshot.end).is_none()
    {
        return Err(Reject::InvalidRange);
    }
    let formatted = gate.validate_and_format(snapshot, replacement)?;
    let candidate = [prefix, formatted.as_str(), suffix].concat();
    checks.check_and_test(&candidate)?;
    store.compare_and_publish(run, snapshot.revision, snapshot.target_hash, &candidate)
}

#[cfg(test)]
mod tests {
    use super::*;
    struct Checks(bool);
    impl CandidateChecks for Checks {
        fn check_and_test(&self, _: &str) -> Result<(), Reject> {
            if self.0 {
                Ok(())
            } else {
                Err(Reject::CheckFailed)
            }
        }
    }
    struct Gate;
    impl SlotGate for Gate {
        fn validate_and_format(
            &self,
            _: &Snapshot<'_>,
            replacement: &str,
        ) -> Result<String, Reject> {
            if replacement == "reject" {
                Err(Reject::SlotChanged)
            } else {
                Ok(replacement.into())
            }
        }
    }
    struct Store {
        revision: &'static str,
        hash: &'static str,
        published: Option<String>,
        run: Option<String>,
    }
    impl AtomicStore for Store {
        type Revision = &'static str;
        fn compare_and_publish(
            &mut self,
            run: &str,
            revision: &str,
            hash: &str,
            candidate: &str,
        ) -> Result<Self::Revision, Reject> {
            if self.run.as_deref() == Some(run) {
                return Err(Reject::AlreadyCommitted);
            }
            if self.revision != revision || self.hash != hash {
                return Err(Reject::CasConflict);
            }
            self.published = Some(candidate.into());
            self.run = Some(run.into());
            self.revision = "r2";
            Ok("r2")
        }
    }
    #[test]
    fn checked_publish_preserves_bytes_and_rejects_replay_and_rival() {
        let source = "// ü\r\nlet x = OLD;\r\n";
        let Some(start) = source.find("OLD") else {
            panic!("fixture")
        };
        let snapshot = Snapshot {
            revision: "r1",
            target_hash: "h1",
            source,
            start,
            end: start + 3,
            kind: Kind::Expression,
        };
        let mut store = Store {
            revision: "r1",
            hash: "h1",
            published: None,
            run: None,
        };
        assert_eq!(
            publish_checked(&snapshot, "run1", "new", &Checks(true), &Gate, &mut store),
            Ok("r2")
        );
        assert_eq!(store.published.as_deref(), Some("// ü\r\nlet x = new;\r\n"));
        assert_eq!(
            publish_checked(&snapshot, "run1", "x", &Checks(true), &Gate, &mut store),
            Err(Reject::AlreadyCommitted)
        );
        assert_eq!(
            publish_checked(&snapshot, "run2", "x", &Checks(true), &Gate, &mut store),
            Err(Reject::CasConflict)
        );
        assert_eq!(store.published.as_deref(), Some("// ü\r\nlet x = new;\r\n"));
    }
    #[test]
    fn failures_never_publish() {
        let snapshot = Snapshot {
            revision: "r1",
            target_hash: "h1",
            source: "ü",
            start: 1,
            end: 2,
            kind: Kind::FunctionBody,
        };
        let mut store = Store {
            revision: "r1",
            hash: "h1",
            published: None,
            run: None,
        };
        assert_eq!(
            publish_checked(&snapshot, "r", "x", &Checks(true), &Gate, &mut store),
            Err(Reject::InvalidRange)
        );
        let valid = Snapshot {
            start: 0,
            end: 2,
            ..snapshot
        };
        assert_eq!(
            publish_checked(&valid, "r", "reject", &Checks(true), &Gate, &mut store),
            Err(Reject::SlotChanged)
        );
        assert_eq!(
            publish_checked(&valid, "r", "x", &Checks(false), &Gate, &mut store),
            Err(Reject::CheckFailed)
        );
        assert!(store.published.is_none());
    }
}
