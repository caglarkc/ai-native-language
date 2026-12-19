//! Isolated fixture probe: stdin source bytes; arguments: edition, SHA-256 hex, stack bytes.
use prust_format::{
    files::{Entry, Payload},
    syntax::{self, Limits},
};
use prust_ra_adapter::{materialize, syntax as adapter};
use std::io::{self, Read};
fn run() -> Result<(), String> {
    let mut args = std::env::args().skip(1);
    let edition: u16 = args
        .next()
        .ok_or("edition")?
        .parse()
        .map_err(|_| "edition")?;
    let hex = args.next().ok_or("digest")?;
    if hex.len() != 64 || !hex.is_ascii() {
        return Err("digest".into());
    }
    let mut hash = [0u8; 32];
    for (slot, pair) in hash.iter_mut().zip(hex.as_bytes().chunks_exact(2)) {
        let part = std::str::from_utf8(pair).map_err(|_| "digest")?;
        *slot = u8::from_str_radix(part, 16).map_err(|_| "digest")?;
    }
    let stack: usize = args.next().ok_or("stack")?.parse().map_err(|_| "stack")?;
    let mut input = Vec::new();
    io::stdin()
        .read_to_end(&mut input)
        .map_err(|e| e.to_string())?;
    let lim = adapter::Limits {
        input_bytes: 11_000_000,
        records: 12_000_000,
        depth: 12_000_000,
        stack_bytes: stack,
    };
    let parsed =
        adapter::parse(input.clone(), edition, lim).map_err(|e| format!("adapter:{e:?}"))?;
    let mut pool: Vec<&str> = parsed
        .records
        .iter()
        .filter_map(|r| match r {
            adapter::Record::Token { text, .. } => Some(text.as_str()),
            _ => None,
        })
        .collect();
    pool.sort_unstable();
    pool.dedup();
    let (chunk, unknown) =
        materialize::materialize(0, &parsed, &pool).map_err(|e| format!("materialize:{e:?}"))?;
    let edition_id = match edition {
        2015 => 1,
        2018 => 2,
        2021 => 3,
        2024 => 4,
        _ => return Err("edition".into()),
    };
    let files = [Entry {
        path: b"fixture.rs".to_vec(),
        mode: 0,
        payload: Payload::File {
            level: 2,
            edition: edition_id,
            content_ref: 0,
            content_hash: hash,
        },
    }];
    let decoded = syntax::reconstruct(
        &[chunk],
        &files,
        &pool,
        2,
        Limits {
            chunks: 1,
            records: 12_000_000,
            depth: 12_000_000,
            output_bytes: 11_000_000,
        },
    )
    .map_err(|e| format!("codec:{e:?}"))?;
    if decoded.first().map(Vec::as_slice) != Some(input.as_slice()) {
        return Err("bytes differ".into());
    }
    println!(
        "L2 records={} parse_errors={} unknown={}",
        parsed.records.len(),
        parsed.parse_errors,
        unknown.len()
    );
    Ok(())
}
fn main() {
    if let Err(e) = run() {
        eprintln!("{e}");
        std::process::exit(1);
    }
}
