use prust_format::{blob, container, files, package, syntax};
use sha2::{Digest, Sha256};
fn lim() -> package::Limits {
    package::Limits {
        container: container::Limits {
            items: 1000,
            bytes: 1 << 20,
        },
        strings: 1000,
        string_bytes: 1 << 20,
        blobs: blob::Limits {
            blobs: 1000,
            total_bytes: 1 << 20,
        },
        files: files::Limits {
            entries: 1000,
            path_bytes: 1 << 20,
            target_bytes: 1 << 20,
        },
        syntax: syntax::Limits {
            chunks: 1000,
            records: 10000,
            depth: 1000,
            output_bytes: 1 << 20,
        },
        noncore_records: 1000,
        noncore_record_bytes: 1 << 20,
    }
}
fn unhex(s: &str) -> Vec<u8> {
    s.split_whitespace()
        .map(|v| u8::from_str_radix(v, 16).unwrap())
        .collect()
}
fn main() {
    let cases = [
        (
            "empty-project",
            vec![],
            vec![],
            "870b8d5acf19c4c20441d4d061f3eaa5f97efb5ec0c136bd7619a13ace9ebeaf",
        ),
        (
            "empty-rs-l2",
            vec![b"e.rs".to_vec()],
            vec![vec![]],
            "c75f383e3ef2026a843dcc3a65f123a55601d87f6ed4954cad2ab9c9f3d3dc0e",
        ),
        (
            "raw-dir-symlink",
            vec![b"d".to_vec(), b"d/a".to_vec(), b"d/l".to_vec()],
            vec![vec![255]],
            "c953a8de9cb442a1e3bf511dc0ac86dc04ceea7217863ba6bbfd187595217e82",
        ),
        (
            "mixed-core-l1",
            vec![
                b"bom.rs".to_vec(),
                b"comment.rs".to_vec(),
                b"crlf.rs".to_vec(),
                b"main.rs".to_vec(),
                b"x\xff.rs".to_vec(),
            ],
            vec![
                b"\xef\xbb\xbf".to_vec(),
                b"// hi\n".to_vec(),
                b"\r\n".to_vec(),
                b"fn main(){}".to_vec(),
                vec![255],
            ],
            "0b36905c869ff9fd30661a03b14c576f154eeffb45ec03eb44d9370987cccaab",
        ),
    ];
    for (name, paths, contents, digest) in cases {
        let text = std::fs::read_to_string(format!(
            "{}/{name}.hex",
            std::env::var("DN11_VECTORS").unwrap()
        ))
        .unwrap();
        let bytes = unhex(&text);
        let d = package::decode(&bytes, lim()).unwrap_or_else(|e| panic!("{name}: {e:?}"));
        assert_eq!(
            d.files.iter().map(|x| x.path.clone()).collect::<Vec<_>>(),
            paths,
            "{name}"
        );
        assert!(d.files.iter().all(|x| x.mode == 0), "{name}");
        assert_eq!(
            d.contents
                .iter()
                .map(|(_, v)| v.clone())
                .collect::<Vec<_>>(),
            contents,
            "{name}"
        );
        assert_eq!(
            d.container.header.tree_digest.to_vec(),
            unhex(
                &digest
                    .as_bytes()
                    .chunks(2)
                    .map(|x| std::str::from_utf8(x).unwrap())
                    .collect::<Vec<_>>()
                    .join(" ")
            ),
            "{name}"
        );
        if name == "raw-dir-symlink" {
            assert!(matches!(&d.files[0].payload, files::Payload::Directory));
            assert!(matches!(&d.files[2].payload,files::Payload::Symlink(x) if x==b"../a"));
        }
        let (expected_entries, blobs): (Vec<files::Entry>, Vec<Vec<u8>>) = match name {
            "empty-project" => (vec![], vec![]),
            "empty-rs-l2" => (
                vec![files::Entry {
                    path: b"e.rs".to_vec(),
                    mode: 0,
                    payload: files::Payload::File {
                        level: 2,
                        edition: 0,
                        content_ref: 0,
                        content_hash: Sha256::digest(b"").into(),
                    },
                }],
                vec![],
            ),
            "raw-dir-symlink" => (
                vec![
                    files::Entry {
                        path: b"d".to_vec(),
                        mode: 0,
                        payload: files::Payload::Directory,
                    },
                    files::Entry {
                        path: b"d/a".to_vec(),
                        mode: 0,
                        payload: files::Payload::File {
                            level: 0,
                            edition: 0,
                            content_ref: 0,
                            content_hash: Sha256::digest([255]).into(),
                        },
                    },
                    files::Entry {
                        path: b"d/l".to_vec(),
                        mode: 0,
                        payload: files::Payload::Symlink(b"../a".to_vec()),
                    },
                ],
                vec![vec![255]],
            ),
            "mixed-core-l1" => (
                paths
                    .iter()
                    .zip(contents.iter())
                    .enumerate()
                    .map(|(i, (path, data))| files::Entry {
                        path: path.clone(),
                        mode: 0,
                        payload: files::Payload::File {
                            level: if i == 4 { 0 } else { 1 },
                            edition: 0,
                            content_ref: 0,
                            content_hash: Sha256::digest(data).into(),
                        },
                    })
                    .collect(),
                vec![vec![255]],
            ),
            _ => unreachable!(),
        };
        let file_wire = files::write(&expected_entries, &blobs, lim().files).unwrap();
        let section = d.container.sections.iter().find(|s| s.kind == 4).unwrap();
        assert_eq!(
            file_wire, section.data,
            "{name} independently constructed FILE_TABLE"
        );
        assert_eq!(
            package::encode(&d.container, lim()).unwrap(),
            bytes,
            "{name} decoded-derived encoding"
        );
    }
}
