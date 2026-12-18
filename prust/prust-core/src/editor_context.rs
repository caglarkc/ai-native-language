use crate::{Bound, Op};
use serde::Serialize;

pub trait ScopeProvider {
    fn query(&mut self, bound: &Bound<'_>) -> String;
}
pub trait Tokenizer {
    fn count(&self, serialized: &str) -> usize;
    fn revision(&self) -> &str;
}
pub trait ConstraintEngine {
    type Mask;
    fn mask(&self, target: &str, op: Op) -> Self::Mask;
}
#[derive(Serialize)]
struct Part<'a> {
    kind: &'a str,
    role: &'a str,
    value: &'a str,
}
pub struct Request<'a> {
    pub task: &'a str,
    pub source: &'a str,
    pub signature: &'a str,
    pub examples: Vec<&'a str>,
    pub neighbors: Vec<&'a str>,
    pub runtime_revision: &'a str,
}
pub struct Context {
    pub serialized: String,
    pub digest: String,
    pub tokenizer_revision: String,
    pub runtime_revision: String,
    pub token_count: usize,
}
#[derive(Debug, PartialEq, Eq)]
pub enum Error {
    ContextOverflow,
    InvalidPin,
    Serialization,
}
pub struct Prepared<'a> {
    bound: &'a Bound<'a>,
    scope: String,
}
impl<'a> Prepared<'a> {
    pub fn new(bound: &'a Bound<'a>, scope: &mut impl ScopeProvider) -> Self {
        Self {
            bound,
            scope: scope.query(bound),
        }
    }
    pub fn mask<E: ConstraintEngine>(&self, engine: &E) -> E::Mask {
        engine.mask(self.bound.binding().target_id, self.bound.binding().op)
    }
    pub fn context(&self, req: &Request<'_>, tokenizer: &impl Tokenizer) -> Result<Context, Error> {
        if tokenizer.revision().is_empty() || req.runtime_revision.is_empty() {
            return Err(Error::InvalidPin);
        }
        let op = match self.bound.binding().op {
            Op::ReplaceExpr => "replace_expr",
            Op::ReplaceFnBody => "replace_fn_body",
        };
        let schema = include_str!("../../../docs/plan/editor/aksiyon-v1.schema.json");
        let mut examples = req.examples.len();
        let mut neighbors = req.neighbors.len();
        loop {
            let mut parts = vec![
                Part {
                    kind: "task",
                    role: "instruction",
                    value: req.task,
                },
                Part {
                    kind: "schema",
                    role: "instruction",
                    value: schema,
                },
                Part {
                    kind: "target",
                    role: "instruction",
                    value: self.bound.binding().target_id,
                },
                Part {
                    kind: "op",
                    role: "instruction",
                    value: op,
                },
                Part {
                    kind: "source",
                    role: "data",
                    value: req.source,
                },
                Part {
                    kind: "signature",
                    role: "data",
                    value: req.signature,
                },
                Part {
                    kind: "scope",
                    role: "data",
                    value: &self.scope,
                },
            ];
            parts.extend(req.examples.iter().take(examples).map(|value| Part {
                kind: "example",
                role: "data",
                value,
            }));
            parts.extend(req.neighbors.iter().take(neighbors).map(|value| Part {
                kind: "neighbor",
                role: "data",
                value,
            }));
            let serialized = serde_json::to_string(&parts).map_err(|_| Error::Serialization)?;
            let count = tokenizer.count(&serialized);
            if count <= 2048 - 384 {
                return Ok(Context {
                    digest: blake3::hash(serialized.as_bytes()).to_hex().to_string(),
                    serialized,
                    token_count: count,
                    tokenizer_revision: tokenizer.revision().into(),
                    runtime_revision: req.runtime_revision.into(),
                });
            }
            if neighbors > 0 {
                neighbors -= 1;
            } else if examples > 0 {
                examples -= 1;
            } else {
                return Err(Error::ContextOverflow);
            }
        }
    }
}
