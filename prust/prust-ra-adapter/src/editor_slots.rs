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

#[cfg(test)]
mod tests {
    use super::*;
    fn run(original: &str, old: &str, replacement: &str, kind: SlotKind) -> Result<(), SlotError> {
        let start = original.find(old).ok_or(SlotError::Slot)?;
        let candidate = original.replacen(old, replacement, 1);
        validate_edit(
            original,
            &candidate,
            start,
            start + old.len(),
            start + replacement.len(),
            kind,
        )
    }
    #[test]
    fn expr_and_body_and_precedence() {
        assert_eq!(
            run(
                "fn f()->i32 { let x = a*g(); x }",
                "g()",
                "(b+c)",
                SlotKind::Expression
            ),
            Ok(())
        );
        assert!(
            run(
                "fn f()->i32 { let x = a*g(); x }",
                "g()",
                "b+c",
                SlotKind::Expression
            )
            .is_err()
        );
        assert_eq!(
            run(
                "fn f()->i32 { 1 }",
                "{ 1 }",
                "{ 2 }",
                SlotKind::FunctionBody
            ),
            Ok(())
        );
        assert!(run("fn f()->i32 { 1 }", "{ 1 }", "2", SlotKind::FunctionBody).is_err());
    }
    #[test]
    fn unsafe_and_macros_are_closed() {
        assert_eq!(
            run("fn f(){ foo!(); }", "foo!()", "x", SlotKind::Expression),
            Err(SlotError::Unsupported)
        );
        assert_eq!(
            run(
                "fn f(){ unsafe { x() } }",
                "x()",
                "y()",
                SlotKind::Expression
            ),
            Err(SlotError::Unsupported)
        );
    }
}
