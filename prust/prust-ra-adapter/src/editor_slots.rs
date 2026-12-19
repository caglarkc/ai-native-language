use ra_ap_syntax::{AstNode, Edition, SourceFile, SyntaxNode, ast};

#[derive(Clone, Copy)]
pub enum SlotKind {
    Expression,
    FunctionBody,
}
#[derive(Clone, Copy)]
pub enum RustEdition {
    E2021,
    E2024,
}
#[derive(Debug, PartialEq, Eq)]
pub enum SlotError {
    Parse,
    Unsupported,
    Opaque,
    Slot,
    Exterior,
}
fn checked(
    source: &str,
    start: usize,
    end: usize,
    kind: SlotKind,
    edition: RustEdition,
) -> Result<(SyntaxNode, SyntaxNode), SlotError> {
    let edition = match edition {
        RustEdition::E2021 => Edition::Edition2021,
        RustEdition::E2024 => Edition::Edition2024,
    };
    let parse = SourceFile::parse(source, edition);
    if !parse.errors().is_empty() {
        return Err(SlotError::Parse);
    }
    let root = parse.tree().syntax().clone();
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
    let owner = node
        .ancestors()
        .find_map(ast::Fn::cast)
        .ok_or(SlotError::Unsupported)?;
    let body = owner.body().ok_or(SlotError::Unsupported)?;
    for ancestor in node.ancestors() {
        if ancestor == *body.syntax() {
            break;
        }
        let kind = format!("{:?}", ancestor.kind());
        if kind == "CONST" || kind == "STATIC" {
            return Err(SlotError::Unsupported);
        }
    }
    if !node.ancestors().any(|n| n == *body.syntax()) {
        return Err(SlotError::Unsupported);
    }
    let parent = owner.syntax().parent().ok_or(SlotError::Unsupported)?;
    let parent_kind = format!("{:?}", parent.kind());
    let top = parent_kind == "SOURCE_FILE";
    let implementation = parent_kind == "ITEM_LIST"
        && parent
            .parent()
            .is_some_and(|n| format!("{:?}", n.kind()) == "IMPL");
    if !top && !implementation {
        return Err(SlotError::Unsupported);
    }
    for element in node.descendants_with_tokens() {
        let k = format!("{:?}", element.kind());
        if k.contains("MACRO") {
            return Err(SlotError::Opaque);
        }
        if k == "UNSAFE_KW" || k == "ATTR" {
            return Err(SlotError::Unsupported);
        }
    }
    for ancestor in node.ancestors() {
        if format!("{:?}", ancestor.kind()).contains("MACRO") {
            return Err(SlotError::Opaque);
        }
        for child in ancestor.children_with_tokens() {
            let k = format!("{:?}", child.kind());
            if k == "UNSAFE_KW" || k == "ATTR" {
                return Err(SlotError::Unsupported);
            }
        }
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
    edition: RustEdition,
) -> Result<(), SlotError> {
    let (old_root, old_node) = checked(original, start, old_end, kind, edition)?;
    let (new_root, new_node) = checked(candidate, start, new_end, kind, edition)?;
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
            RustEdition::E2024,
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
    fn constants_and_trait_defaults_are_not_editable() {
        assert!(run("const C: i32 = 1;", "1", "2", SlotKind::Expression).is_err());
        assert!(
            run(
                "fn f() { const C: i32 = 1; }",
                "1",
                "2",
                SlotKind::Expression
            )
            .is_err()
        );
        assert!(
            run(
                "trait T { fn f() -> i32 { 1 } }",
                "1",
                "2",
                SlotKind::Expression
            )
            .is_err()
        );
    }
    #[test]
    fn opaque_sibling_is_unchanged() {
        assert_eq!(
            run(
                "fn f(){ foo!(); let x = 1; }",
                "1",
                "2",
                SlotKind::Expression
            ),
            Ok(())
        );
    }
    #[test]
    fn unsafe_and_macros_are_closed() {
        assert_eq!(
            run("fn f(){ foo!(); }", "foo!()", "x", SlotKind::Expression),
            Err(SlotError::Opaque)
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
