use ra_ap_syntax::{AstNode, Edition, ast::SourceFile};
use std::{
    io::{self, BufRead},
    panic,
};

fn main() {
    for line in io::stdin().lock().lines() {
        let Ok(path) = line else {
            println!("input_error");
            continue;
        };
        let result = panic::catch_unwind(|| {
            let bytes = std::fs::read(path).map_err(|_| "read_error")?;
            let source = std::str::from_utf8(&bytes).map_err(|_| "invalid_utf8")?;
            let parsed = SourceFile::parse(source, Edition::Edition2024);
            Ok::<_, &str>(parsed.tree().syntax().text().to_string().as_bytes() == bytes)
        });
        println!(
            "{}",
            match result {
                Ok(Ok(true)) => "equal",
                Ok(Ok(false)) => "different",
                Ok(Err(e)) => e,
                Err(_) => "panic",
            }
        );
    }
}

#[allow(dead_code)]
fn api_types(
    _: Option<ra_ap_ide_db::defs::NameClass<'_>>,
    _: Option<ra_ap_ide_db::defs::NameRefClass<'_>>,
    _: Option<ra_ap_ide::StaticIndex<'_>>,
) {
}
