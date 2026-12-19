use prust_format::files::Payload;
use prust_project::project_capture::{Limits, capture};
use std::{env, error::Error, path::Path};

fn hex(data: &[u8]) -> String {
    data.iter().map(|b| format!("{b:02x}")).collect()
}
fn unhex(s: &str) -> Result<Vec<u8>, Box<dyn Error>> {
    if !s.len().is_multiple_of(2) {
        return Err("odd hex".into());
    }
    (0..s.len())
        .step_by(2)
        .map(|i| Ok(u8::from_str_radix(&s[i..i + 2], 16)?))
        .collect()
}
fn main() -> Result<(), Box<dyn Error>> {
    let mut args = env::args().skip(1);
    let root = args.next().ok_or("missing root")?;
    let exclusions = args.map(|s| unhex(&s)).collect::<Result<Vec<_>, _>>()?;
    let result = capture(
        Path::new(&root),
        &exclusions,
        Limits {
            max_depth: 128,
            max_entries: 10000,
            max_total_bytes: 32 * 1024 * 1024,
            max_file_bytes: 16 * 1024 * 1024,
        },
    )
    .map_err(|e| format!("{e:?}"))?;
    println!("digest\t{}", hex(&result.tree_digest));
    for e in &result.entries {
        match &e.payload {
            Payload::Directory => println!("entry\t{}\tdirectory\t{}\t", hex(&e.path), e.mode),
            Payload::Symlink(target) => println!(
                "entry\t{}\tsymlink\t{}\t{}",
                hex(&e.path),
                e.mode,
                hex(target)
            ),
            Payload::File { content_ref, .. } => {
                let index = usize::try_from(*content_ref)?;
                let data = result.blobs.get(index).ok_or("missing blob")?;
                println!("entry\t{}\tfile\t{}\t{}", hex(&e.path), e.mode, hex(data));
            }
        }
    }
    for (a, b) in &result.collisions {
        println!("collision\t{}\t{}", hex(a), hex(b));
    }
    for p in &result.special {
        println!("special\t{}", hex(p));
    }
    Ok(())
}
