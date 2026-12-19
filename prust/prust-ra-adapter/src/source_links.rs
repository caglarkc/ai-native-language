//! Syntactic source-link declarations only: no filesystem lookup or macro resolution.
//! Inline modules and qualified macro calls are not links. Bare macro names are merely
//! syntactic matches, and a module record does not imply a default path when overridden.
//! Attributes and cfg are reported syntactically; cfg is not evaluated.
use ra_ap_syntax::{
    AstNode, AstToken, Edition, SourceFile, SyntaxElement, SyntaxNode, SyntaxToken,
    ast::{self, HasAttrs, HasName},
};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum RustEdition {
    E2015,
    E2018,
    E2021,
    E2024,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub enum LinkKind {
    Module,
    PathAttribute,
    Include,
    IncludeStr,
    IncludeBytes,
    DocIncludeStr,
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Argument {
    ModuleName(String),
    Literal(String),
    Unresolved,
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SourceLink {
    pub kind: LinkKind,
    /// Half-open byte offsets of the complete syntactic construct.
    pub span: std::ops::Range<usize>,
    /// Original name or RHS; macro argument is the exact text inside delimiters,
    /// including whitespace and any trailing comma. No normalization is performed.
    pub raw: String,
    /// Exact half-open byte range in the input corresponding to `raw`.
    pub raw_span: std::ops::Range<usize>,
    pub argument: Argument,
    /// Module name for a path attribute, when available.
    pub module: Option<String>,
}
fn span(node: &SyntaxNode) -> std::ops::Range<usize> {
    let range = node.text_range();
    u32::from(range.start()) as usize..u32::from(range.end()) as usize
}
fn significant(node: &SyntaxNode) -> Vec<SyntaxElement> {
    node.children_with_tokens()
        .filter(|element| match element {
            SyntaxElement::Token(t) => !t.kind().is_trivia(),
            SyntaxElement::Node(_) => true,
        })
        .collect()
}
fn token(element: Option<&SyntaxElement>) -> Option<&SyntaxToken> {
    match element? {
        SyntaxElement::Token(t) => Some(t),
        SyntaxElement::Node(_) => None,
    }
}
fn literal(t: &SyntaxToken) -> Option<String> {
    ast::String::cast(t.clone())?
        .value()
        .ok()
        .map(|s| s.into_owned())
}
fn path_attribute(attr: ast::Attr, module: &str) -> Option<SourceLink> {
    let ast::Meta::KeyValueMeta(meta) = attr.meta()? else {
        return None;
    };
    if meta.path()?.syntax().text().to_string() != "path" {
        return None;
    }
    let ast::Expr::Literal(expr) = meta.expr()? else {
        return None;
    };
    let rhs = expr.syntax().first_token()?;
    let value = literal(&rhs)?;
    Some(SourceLink {
        kind: LinkKind::PathAttribute,
        span: span(attr.syntax()),
        raw: rhs.text().to_string(),
        raw_span: usize::from(rhs.text_range().start())..usize::from(rhs.text_range().end()),
        argument: Argument::Literal(value),
        module: Some(module.to_owned()),
    })
}
fn macro_link(call: ast::MacroCall) -> Option<SourceLink> {
    let path = call.path()?.syntax().text().to_string();
    let kind = match path.as_str() {
        "include" => LinkKind::Include,
        "include_str" => LinkKind::IncludeStr,
        "include_bytes" => LinkKind::IncludeBytes,
        _ => return None,
    };
    let tree = call.token_tree()?;
    let text = tree.syntax().text().to_string();
    let raw = text.get(1..text.len().checked_sub(1)?)?.to_owned();
    let tree_span = span(tree.syntax());
    let raw_span = tree_span.start.checked_add(1)?..tree_span.end.checked_sub(1)?;
    let parts = significant(tree.syntax());
    let inner = parts.get(1..parts.len().checked_sub(1)?)?;
    let argument = match inner {
        [one] => token(Some(one)).and_then(literal),
        [one, comma] if token(Some(comma)).is_some_and(|t| t.text() == ",") => {
            token(Some(one)).and_then(literal)
        }
        _ => None,
    }
    .map_or(Argument::Unresolved, Argument::Literal);
    Some(SourceLink {
        kind,
        span: span(call.syntax()),
        raw,
        raw_span,
        argument,
        module: None,
    })
}
fn doc_include(attr: ast::Attr) -> Option<SourceLink> {
    let ast::Meta::KeyValueMeta(meta) = attr.meta()? else {
        return None;
    };
    if meta.path()?.syntax().text().to_string() != "doc" {
        return None;
    }
    let ast::Expr::MacroExpr(expr) = meta.expr()? else {
        return None;
    };
    let mut link = macro_link(expr.macro_call()?)?;
    if link.kind != LinkKind::IncludeStr {
        return None;
    }
    link.kind = LinkKind::DocIncludeStr;
    link.span = span(attr.syntax());
    Some(link)
}
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SourceLinkError {
    TooLong,
    Parse,
}
/// Extract declarations in source byte order. Does not follow or resolve any path.
/// Parse errors return no partial declarations.
pub fn source_links(
    source: &str,
    edition: RustEdition,
) -> Result<Vec<SourceLink>, SourceLinkError> {
    if u32::try_from(source.len()).is_err() {
        return Err(SourceLinkError::TooLong);
    }
    let edition = match edition {
        RustEdition::E2015 => Edition::Edition2015,
        RustEdition::E2018 => Edition::Edition2018,
        RustEdition::E2021 => Edition::Edition2021,
        RustEdition::E2024 => Edition::Edition2024,
    };
    let parse = SourceFile::parse(source, edition);
    if !parse.errors().is_empty() {
        return Err(SourceLinkError::Parse);
    }
    let tree = parse.tree();
    let mut links = Vec::new();
    for node in tree.syntax().descendants() {
        if let Some(module) = ast::Module::cast(node.clone())
            && module.semicolon_token().is_some()
            && module.item_list().is_none()
            && let Some(name_node) = module.name()
        {
            let name = name_node.syntax().text().to_string();
            links.push(SourceLink {
                kind: LinkKind::Module,
                span: span(module.syntax()),
                raw_span: span(name_node.syntax()),
                raw: name.clone(),
                argument: Argument::ModuleName(name.clone()),
                module: None,
            });
            links.extend(module.attrs().filter_map(|a| path_attribute(a, &name)));
        }
        if let Some(link) = ast::Attr::cast(node.clone()).and_then(doc_include) {
            links.push(link);
        }
        if let Some(call) = ast::MacroCall::cast(node)
            && !call
                .syntax()
                .ancestors()
                .any(|ancestor| ast::Attr::can_cast(ancestor.kind()))
            && let Some(link) = macro_link(call)
        {
            links.push(link);
        }
    }
    links.sort_by(|a, b| {
        (a.span.start, a.span.end, a.kind, &a.raw).cmp(&(b.span.start, b.span.end, b.kind, &b.raw))
    });
    Ok(links)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn declarations_and_original_byte_offsets() -> Result<(), SourceLinkError> {
        let source = "// é\n#[path = r#\"d/ü.rs\"#] mod foo;\ninclude!(\"file.rs\");\nconst S: &str = include_str!(\"h\\x65llo.txt\",);\nconst B: &[u8] = include_bytes!(r#\"data.bin\"#);\n";
        let links = source_links(source, RustEdition::E2021)?;
        assert_eq!(links.len(), 5);
        assert!(
            links
                .iter()
                .all(|l| source.get(l.raw_span.clone()) == Some(l.raw.as_str()))
        );
        assert!(
            links
                .iter()
                .any(|l| l.kind == LinkKind::Module && l.raw == "foo")
        );
        assert!(links.iter().any(|l| l.kind == LinkKind::PathAttribute
            && l.argument == Argument::Literal("d/ü.rs".into())
            && l.module.as_deref() == Some("foo")));
        assert!(
            links.iter().any(|l| l.kind == LinkKind::Include
                && l.argument == Argument::Literal("file.rs".into()))
        );
        assert!(links.iter().any(|l| l.kind == LinkKind::IncludeStr
            && l.raw == "\"h\\x65llo.txt\","
            && l.argument == Argument::Literal("hello.txt".into())));
        assert!(links.iter().any(|l| l.kind == LinkKind::IncludeBytes
            && l.argument == Argument::Literal("data.bin".into())));
        Ok(())
    }
    #[test]
    fn direct_doc_include_is_single_link() -> Result<(), SourceLinkError> {
        let source = "#[doc = include_str!(r#\"a.md\"#)]\nstruct X;";
        let links = source_links(source, RustEdition::E2021)?;
        assert_eq!(links.len(), 1);
        assert!(
            links
                .first()
                .is_some_and(|link| link.kind == LinkKind::DocIncludeStr
                    && link.raw == "r#\"a.md\"#"
                    && source.get(link.raw_span.clone()) == Some(link.raw.as_str())
                    && link.argument == Argument::Literal("a.md".into())
                    && source.get(link.span.clone()) == Some("#[doc = include_str!(r#\"a.md\"#)]"))
        );
        Ok(())
    }
    #[test]
    fn ignores_non_links() -> Result<(), SourceLinkError> {
        let source = "// include!(\"comment\")\nconst S: &str = r#\"include!(text)\"#;\nmod inline { fn x() {} }\nfn f() { foo::include!(\"x\"); include!(concat!(env!(\"OUT_DIR\"), \"/generated.rs\")); other!(include!(\"opaque.rs\")); }";
        let links = source_links(source, RustEdition::E2024)?;
        assert_eq!(links.len(), 1);
        assert_eq!(
            links.first().map(|l| (&l.kind, &l.argument)),
            Some((&LinkKind::Include, &Argument::Unresolved))
        );
        assert!(
            links
                .iter()
                .all(|l| source.get(l.raw_span.clone()) == Some(l.raw.as_str()))
        );
        Ok(())
    }
}
