use prust_format::{blob, container, files, package, syntax, write_string_pool};
use prust_ra_adapter::{materialize, syntax as adapter};
use std::io::Read;

fn hash(s: &str) -> [u8; 32] {
    let bytes = (0..32)
        .map(|i| u8::from_str_radix(&s[i * 2..i * 2 + 2], 16).unwrap())
        .collect::<Vec<_>>();
    bytes.try_into().unwrap()
}
fn main() {
    let args: Vec<String> = std::env::args().collect();
    let edition: u16 = args[1].parse().unwrap();
    let mut input = Vec::new();
    std::io::stdin().read_to_end(&mut input).unwrap();
    let parsed = adapter::parse(
        input.clone(),
        edition,
        adapter::Limits {
            input_bytes: 4096,
            records: 4096,
            depth: 512,
            stack_bytes: 8 * 1024 * 1024,
        },
    )
    .unwrap();
    assert_eq!(parsed.parse_errors, 0);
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
    let (chunk, unknown) = materialize::materialize(0, &parsed, &pool).unwrap();
    assert!(unknown.is_empty());
    let lim = package::Limits {
        container: container::Limits {
            items: 100,
            bytes: 100000,
        },
        strings: 4096,
        string_bytes: 100000,
        blobs: blob::Limits {
            blobs: 10,
            total_bytes: 4096,
        },
        files: files::Limits {
            entries: 10,
            path_bytes: 4096,
            target_bytes: 4096,
        },
        syntax: syntax::Limits {
            chunks: 10,
            records: 4096,
            depth: 512,
            output_bytes: 4096,
        },
        noncore_records: 100,
        noncore_record_bytes: 4096,
    };
    let entry = files::Entry {
        path: b"lib.rs".to_vec(),
        mode: 0o644,
        payload: files::Payload::File {
            level: 2,
            edition: match edition {
                2015 => 1,
                2018 => 2,
                2021 => 3,
                2024 => 4,
                _ => panic!("edition"),
            },
            content_ref: 0,
            content_hash: hash(&args[2]),
        },
    };
    let entries = vec![entry];
    let tree = files::tree_digest(&entries);
    assert_eq!(tree, hash(&args[3]));
    let pool_data = write_string_pool(&pool).unwrap();
    let blob_data = blob::write(&[], lim.blobs).unwrap();
    let file_data = files::write(&entries, &[], lim.files).unwrap();
    let cst = syntax::write(&[chunk], &entries, &pool, 2, lim.syntax).unwrap();
    let tokens = syntax::write(&[], &entries, &pool, 1, lim.syntax).unwrap();
    let payloads: Vec<(u64, &[u8])> = vec![
        (2, &pool_data),
        (3, &blob_data),
        (4, &file_data),
        (5, &cst),
        (6, &tokens),
        (7, &[0]),
        (8, &[0]),
        (9, &[0]),
        (10, &[0]),
        (11, &[0]),
        (12, &[0]),
        (14, &[0]),
    ];
    let value = container::Container {
        header: container::Header {
            minor: 2,
            rustc: "1.100.1".into(),
            ra: "0.0.372".into(),
            kind_version: 1,
            tree_digest: tree,
            exclusions: vec![],
            contexts: vec![container::Context {
                target: "x86_64-unknown-linux-gnu".into(),
                flags: 0,
                features: vec![],
                cfg: vec![],
            }],
        },
        sections: payloads
            .into_iter()
            .map(|(kind, data)| container::Section {
                kind,
                critical: true,
                data,
            })
            .collect(),
    };
    let encoded = package::encode(&value, lim).unwrap();
    let decoded = package::decode(&encoded, lim).unwrap();
    assert_eq!(decoded.files, entries);
    assert_eq!(decoded.contents, vec![(0, input)]);
    assert_eq!(decoded.container.header.tree_digest, tree);
}
