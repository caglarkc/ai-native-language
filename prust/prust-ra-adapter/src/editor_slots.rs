use ra_ap_syntax::{AstNode, Edition, SourceFile, SyntaxNode, ast};

#[derive(Clone, Copy)]
pub enum SlotKind {
    Expression,
    FunctionBody,
}
#[derive(Debug, PartialEq, Eq)]
pub enum SlotError {
    Parse,
    Unsupported,
    Slot,
    Exterior,
}
fn checked(
    source: &str,
    start: usize,
    end: usize,
    kind: SlotKind,
) -> Result<(SyntaxNode, SyntaxNode), SlotError> {
    let parse = SourceFile::parse(source, Edition::Edition2024);
    if !parse.errors().is_empty() {
        return Err(SlotError::Parse);
    }
    let root = parse.tree().syntax().clone();
    for element in root.descendants_with_tokens() {
        let k = format!("{:?}", element.kind());
        if k.contains("MACRO") || k == "UNSAFE_KW" || k == "ATTR" {
            return Err(SlotError::Unsupported);
        }
    }
    let mut matches = root.descendants().filter(|n| {
        let range = n.text_range();
        usize::from(range.start()) == start
            && usize::from(range.end()) == end
            && match kind {
                SlotKind::Expression => ast::Expr::can_cast(n.kind()),
                SlotKind::FunctionBody => {
                    ast::BlockExpr::cast(n.clone()).is_some()
                        && n.parent()
                            .and_then(ast::Fn::cast)
                            .and_then(|f| f.body())
                            .is_some_and(|body| body.syntax() == n)
                }
            }
    });
    let node = matches.next().ok_or(SlotError::Slot)?;
    if matches.next().is_some() {
        return Err(SlotError::Slot);
    }
    Ok((root, node))
}
fn exterior(root: &SyntaxNode, target: &SyntaxNode, output: &mut String) {
    if root == target {
        output.push_str("<TARGET>");
        return;
    }
    output.push_str(&format!("({:?}", root.kind()));
    for child in root.children_with_tokens() {
        match child {
            ra_ap_syntax::NodeOrToken::Node(n) => exterior(&n, target, output),
            ra_ap_syntax::NodeOrToken::Token(t) => {
                output.push_str(&format!("{:?}:{:?}", t.kind(), t.text()))
            }
        }
    }
    output.push(')');
}
/// Compares full CST outside the selected typed node; target offsets are UTF-8 bytes.
pub fn validate_edit(
    original: &str,
    candidate: &str,
    start: usize,
    old_end: usize,
    new_end: usize,
    kind: SlotKind,
) -> Result<(), SlotError> {
    let (old_root, old_node) = checked(original, start, old_end, kind)?;
    let (new_root, new_node) = checked(candidate, start, new_end, kind)?;
    let mut old = String::new();
    let mut new = String::new();
    exterior(&old_root, &old_node, &mut old);
    exterior(&new_root, &new_node, &mut new);
    if old != new {
        return Err(SlotError::Exterior);
    }
    Ok(())
}
