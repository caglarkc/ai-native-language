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
        // Construct all core payloads and header from the independently specified inputs.
        let strings: Vec<&str> = if name == "mixed-core-l1" {
            vec![
                "\n", "\r\n", " ", "(", ")", "// hi", "fn", "main", "{", "}", "\u{feff}",
            ]
        } else {
            vec![]
        };
        let pool_wire = prust_format::write_string_pool(&strings).unwrap();
        let blob_refs: Vec<&[u8]> = blobs.iter().map(|v| v.as_slice()).collect();
        let blob_wire = blob::write(&blob_refs, lim().blobs).unwrap();
        let cst_chunks = if name == "empty-rs-l2" {
            vec![syntax::Chunk {
                file: 0,
                records: vec![syntax::Record::Node {
                    kind: 269,
                    children: 0,
                }],
            }]
        } else {
            vec![]
        };
        let token_chunks = if name == "mixed-core-l1" {
            vec![
                (0, vec![(335, 10)]),
                (1, vec![(63, 5), (327, 0)]),
                (2, vec![(327, 1)]),
                (
                    3,
                    vec![
                        (103, 6),
                        (327, 2),
                        (118, 7),
                        (157, 3),
                        (254, 4),
                        (156, 8),
                        (253, 9),
                    ],
                ),
            ]
            .into_iter()
            .map(|(file, items)| syntax::Chunk {
                file,
                records: items
                    .into_iter()
                    .map(|(kind, string)| syntax::Record::Token { kind, string })
                    .collect(),
            })
            .collect()
        } else {
            vec![]
        };
        let cst_wire =
            syntax::write(&cst_chunks, &expected_entries, &strings, 2, lim().syntax).unwrap();
        let token_wire =
            syntax::write(&token_chunks, &expected_entries, &strings, 1, lim().syntax).unwrap();
        let typed_table = files::write(&expected_entries, &blobs, lim().files).unwrap();
        let empty = [0u8];
        let payloads: Vec<(u64, &[u8])> = vec![
            (2, &pool_wire),
            (3, &blob_wire),
            (4, &typed_table),
            (5, &cst_wire),
            (6, &token_wire),
            (7, &empty),
            (8, &empty),
            (9, &empty),
            (10, &empty),
            (11, &empty),
            (12, &empty),
            (14, &empty),
        ];
        let header = container::Header {
            minor: 2,
            rustc: "1".into(),
            ra: "1".into(),
            kind_version: 1,
            tree_digest: files::tree_digest(&expected_entries),
            exclusions: vec![],
            contexts: vec![container::Context {
                target: "x86_64-unknown-linux-gnu".into(),
                flags: 0,
                features: vec![],
                cfg: vec![],
            }],
        };
        let typed = container::Container {
            header,
            sections: payloads
                .into_iter()
                .map(|(kind, data)| container::Section {
                    kind,
                    critical: true,
                    data,
                })
                .collect(),
        };
        assert_eq!(
            package::encode(&typed, lim()).unwrap(),
            bytes,
            "{name} independent typed full encoding"
        );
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
    // Linked section records: framing only, not a semantic identity assertion.
    let vectors = std::env::var("DN11_VECTORS").unwrap();
    let linked = unhex(&std::fs::read_to_string(format!("{vectors}/linked-noncore.hex")).unwrap());
    let decoded = package::decode(&linked, lim()).expect("linked framing vector");
    assert_eq!(decoded.files[0].path, b"a.rs");
    assert_eq!(decoded.contents[0].1, b"a");
    assert_eq!(package::encode(&decoded.container, lim()).unwrap(), linked);

    let strings = vec!["a"];
    let entries = vec![files::Entry {
        path: b"a.rs".to_vec(),
        mode: 0,
        payload: files::Payload::File {
            level: 2,
            edition: 0,
            content_ref: 0,
            content_hash: Sha256::digest(b"a").into(),
        },
    }];
    let pool = prust_format::write_string_pool(&strings).unwrap();
    let blob = blob::write(&[], lim().blobs).unwrap();
    let table = files::write(&entries, &[], lim().files).unwrap();
    let nodes = vec![syntax::Chunk {
        file: 0,
        records: vec![
            syntax::Record::Node {
                kind: 269,
                children: 1,
            },
            syntax::Record::Node {
                kind: 102,
                children: 1,
            },
            syntax::Record::Token {
                kind: 118,
                string: 0,
            },
        ],
    }];
    let cst = syntax::write(&nodes, &entries, &strings, 2, lim().syntax).unwrap();
    fn rec(fields: &[u64]) -> Vec<u8> {
        let mut b = Vec::new();
        for &f in fields {
            prust_format::write_u64(f, &mut b);
        }
        let mut out = vec![1];
        prust_format::write_u64(b.len() as u64, &mut out);
        out.extend(b);
        out
    }
    let z = [0u8];
    let s7 = rec(&[0, 1, 0, 1, 0, 0]);
    let s10 = rec(&[0, 0, 0, 0, 0, 1, 2, 1, 0, 0, 0, 0]);
    let s11 = rec(&[0, 0, 0, 0, 1, 0, 0, 1, 0]);
    let s12 = rec(&[0, 0, 0, 0, 0, 1, 0, 1, 0, 0]);
    let mut s13 = vec![1];
    s13.extend(rec(&[0, 0, 0, 0, 1, 0]));
    let s14 = rec(&[3, 0, 0]);
    let sections: Vec<(u64, &[u8])> = vec![
        (2, &pool),
        (3, &blob),
        (4, &table),
        (5, &cst),
        (6, &z),
        (7, &s7),
        (8, &z),
        (9, &z),
        (10, &s10),
        (11, &s11),
        (12, &s12),
        (13, &s13),
        (14, &s14),
    ];
    let header = container::Header {
        minor: 2,
        rustc: "1".into(),
        ra: "1".into(),
        kind_version: 1,
        tree_digest: files::tree_digest(&entries),
        exclusions: vec![],
        contexts: vec![container::Context {
            target: "x86_64-unknown-linux-gnu".into(),
            flags: 2,
            features: vec![],
            cfg: vec![],
        }],
    };
    let typed = container::Container {
        header,
        sections: sections
            .into_iter()
            .map(|(kind, data)| container::Section {
                kind,
                critical: kind != 13,
                data,
            })
            .collect(),
    };
    assert_eq!(
        package::encode(&typed, lim()).unwrap(),
        linked,
        "independent linked wire fields"
    );

    // Multi-file packet: hand-selected values, no section bytes obtained from the decoder.
    let multi =
        unhex(&std::fs::read_to_string(format!("{vectors}/prep-multiproject.hex")).unwrap());
    let source = b"a";
    let digest: [u8; 32] = Sha256::digest(source).into();
    let entries = vec![
        files::Entry {
            path: b"Cargo.toml".to_vec(),
            mode: 0,
            payload: files::Payload::File {
                level: 0,
                edition: 0,
                content_ref: 0,
                content_hash: digest,
            },
        },
        files::Entry {
            path: b"src.rs".to_vec(),
            mode: 0,
            payload: files::Payload::File {
                level: 1,
                edition: 0,
                content_ref: 0,
                content_hash: digest,
            },
        },
    ];
    let strings = vec!["a"];
    let pool = prust_format::write_string_pool(&strings).unwrap();
    let blob = blob::write(&[source.as_slice()], lim().blobs).unwrap();
    let table = files::write(&entries, &[source.to_vec()], lim().files).unwrap();
    let tokens = vec![syntax::Chunk {
        file: 1,
        records: vec![syntax::Record::Token {
            kind: 118,
            string: 0,
        }],
    }];
    let token = syntax::write(&tokens, &entries, &strings, 1, lim().syntax).unwrap();
    fn rows(values: &[&[u64]]) -> Vec<u8> {
        let mut out = Vec::new();
        prust_format::write_u64(values.len() as u64, &mut out);
        for fields in values {
            let mut body = Vec::new();
            for &v in *fields {
                prust_format::write_u64(v, &mut body);
            }
            prust_format::write_u64(body.len() as u64, &mut out);
            out.extend(body);
        }
        out
    }
    let model = rows(&[
        &[0, 0, 0, 0, 0, 1],
        &[1, 0, 0, 0, 0, 1, 1],
        &[2, 0, 0, 0, 1, 0],
        &[3, 0, 0, 0, 1, 0],
        &[4, 0, 1, 0, 0],
        &[5, 0, 1, 0, 1, 0, 1, 0],
    ]);
    let manifest = rows(&[&[0, 0, 0]]);
    let symbol = rows(&[&[0, 0, 38, 0, 0, 0, 0, 0, 0, 0, 0, 2]]);
    let occ = rows(&[&[0, 1, 0, 0, 1, 0, 0, 1, 0]]);
    let cache = [2u8, 255, 255];
    let z = [0u8];
    let sections: Vec<(u64, &[u8])> = vec![
        (2, &pool),
        (3, &blob),
        (4, &table),
        (5, &z),
        (6, &token),
        (7, &z),
        (8, &model),
        (9, &manifest),
        (10, &symbol),
        (11, &occ),
        (12, &z),
        (13, &cache),
        (14, &z),
    ];
    let header = container::Header {
        minor: 2,
        rustc: "1".into(),
        ra: "1".into(),
        kind_version: 1,
        tree_digest: files::tree_digest(&entries),
        exclusions: vec![],
        contexts: vec![container::Context {
            target: "x86_64-unknown-linux-gnu".into(),
            flags: 2,
            features: vec![],
            cfg: vec![],
        }],
    };
    let typed = container::Container {
        header,
        sections: sections
            .into_iter()
            .map(|(kind, data)| container::Section {
                kind,
                critical: kind != 13,
                data,
            })
            .collect(),
    };
    assert_eq!(
        package::encode(&typed, lim()).unwrap(),
        multi,
        "independent multi-project packet"
    );
    let out = package::decode(&multi, lim()).unwrap();
    assert_eq!(
        out.files.iter().map(|e| e.path.clone()).collect::<Vec<_>>(),
        vec![b"Cargo.toml".to_vec(), b"src.rs".to_vec()]
    );
    assert_eq!(out.contents, vec![(0, b"a".to_vec()), (1, b"a".to_vec())]);
    assert_eq!(
        out.container.header.tree_digest,
        files::tree_digest(&entries)
    );
    for (idx, start, end, expected) in [
        (803, 795, 806, "SemanticWire"),
        (774, 731, 776, "ProjectModel"),
    ] {
        let old = Sha256::digest(&multi[start..end]);
        let hash_pos = multi.windows(32).position(|v| v == old.as_slice()).unwrap();
        let mut bad = multi.clone();
        bad[idx] = if idx == 803 { 1 } else { 3 };
        let hash = Sha256::digest(&bad[start..end]);
        bad[hash_pos..hash_pos + 32].copy_from_slice(&hash);
        let error = package::decode(&bad, lim()).unwrap_err();
        assert!(format!("{error:?}").contains(expected), "{error:?}");
    }

    // Captured root and nested manifest families: typed tree, explicit manifest records.
    for (name, paths, dirs, kinds, expected_digest) in [
        (
            "prep-manifest-family",
            vec![
                ".cargo",
                ".cargo/config",
                ".cargo/config.toml",
                "Cargo.lock",
                "Cargo.toml",
                "rust-toolchain",
                "rust-toolchain.toml",
            ],
            vec![0usize],
            vec![(1u64, 2u64), (2, 2), (3, 1), (4, 0), (5, 3), (6, 3)],
            "6bca25763199516c2ba25e48059d84abc6a4446e16758d87464b374298c3bd1a",
        ),
        (
            "prep-nested-manifest",
            vec![
                "member",
                "member/.cargo",
                "member/.cargo/config",
                "member/.cargo/config.toml",
            ],
            vec![0usize, 1],
            vec![(2u64, 2u64), (3, 2)],
            "1b2b07b73fb54d91415ba067d2ffb2992e3012737f7679591aa3edcc051292ad",
        ),
    ] {
        let expected = unhex(&std::fs::read_to_string(format!("{vectors}/{name}.hex")).unwrap());
        let empty_digest: [u8; 32] = Sha256::digest(b"").into();
        let entries: Vec<_> = paths
            .iter()
            .enumerate()
            .map(|(i, p)| files::Entry {
                path: p.as_bytes().to_vec(),
                mode: 0,
                payload: if dirs.contains(&i) {
                    files::Payload::Directory
                } else {
                    files::Payload::File {
                        level: 0,
                        edition: 0,
                        content_ref: 0,
                        content_hash: empty_digest,
                    }
                },
            })
            .collect();
        let blob_wire = blob::write(&[b"".as_slice()], lim().blobs).unwrap();
        let table = files::write(&entries, &[vec![]], lim().files).unwrap();
        let records: Vec<Vec<u64>> = kinds.iter().map(|&(id, kind)| vec![id, kind, 0]).collect();
        let refs: Vec<&[u64]> = records.iter().map(Vec::as_slice).collect();
        let manifest = rows(&refs);
        let z = [0u8];
        let payloads: Vec<(u64, &[u8])> = vec![
            (2, &z),
            (3, &blob_wire),
            (4, &table),
            (5, &z),
            (6, &z),
            (7, &z),
            (8, &z),
            (9, &manifest),
            (10, &z),
            (11, &z),
            (12, &z),
            (14, &z),
        ];
        let header = container::Header {
            minor: 2,
            rustc: "1".into(),
            ra: "1".into(),
            kind_version: 1,
            tree_digest: files::tree_digest(&entries),
            exclusions: vec![],
            contexts: vec![container::Context {
                target: "x86_64-unknown-linux-gnu".into(),
                flags: 0,
                features: vec![],
                cfg: vec![],
            }],
        };
        assert_eq!(
            header
                .tree_digest
                .iter()
                .map(|b| format!("{b:02x}"))
                .collect::<String>(),
            expected_digest
        );
        let typed = container::Container {
            header,
            sections: payloads
                .into_iter()
                .map(|(kind, data)| container::Section {
                    kind,
                    critical: true,
                    data,
                })
                .collect(),
        };
        assert_eq!(
            package::encode(&typed, lim()).unwrap(),
            expected,
            "{name} typed packet"
        );
        let out = package::decode(&expected, lim()).unwrap();
        assert_eq!(
            out.files.iter().map(|e| e.path.clone()).collect::<Vec<_>>(),
            paths
                .iter()
                .map(|p| p.as_bytes().to_vec())
                .collect::<Vec<_>>()
        );
        assert_eq!(out.contents.len(), kinds.len());
        for (id, entry) in out.files.iter().enumerate() {
            assert_eq!(entry.mode, 0, "{name} mode at {id}");
            if dirs.contains(&id) {
                assert!(
                    matches!(&entry.payload, files::Payload::Directory),
                    "{name} directory at {id}"
                );
            } else {
                assert!(
                    matches!(
                        &entry.payload,
                        files::Payload::File {
                            level: 0,
                            edition: 0,
                            content_ref: 0,
                            ..
                        }
                    ),
                    "{name} file at {id}"
                );
                let actual = out
                    .contents
                    .iter()
                    .find(|(fid, _)| *fid == id)
                    .expect("missing decoded file");
                assert!(actual.1.is_empty(), "{name} nonempty file at {id}");
            }
        }
        let mut wrong = records.clone();
        wrong[0][1] = 1;
        let wrong_refs: Vec<&[u64]> = wrong.iter().map(Vec::as_slice).collect();
        let wrong_wire = rows(&wrong_refs);
        let mut changed = typed.clone();
        changed
            .sections
            .iter_mut()
            .find(|s| s.kind == 9)
            .unwrap()
            .data = &wrong_wire;
        assert!(matches!(
            package::encode(&changed, lim()),
            Err(package::Error::UnsupportedNonCoreRecord)
        ));
        let missing_refs: Vec<&[u64]> = records.iter().skip(1).map(Vec::as_slice).collect();
        let missing_wire = rows(&missing_refs);
        let mut changed = typed.clone();
        changed
            .sections
            .iter_mut()
            .find(|s| s.kind == 9)
            .unwrap()
            .data = &missing_wire;
        assert!(matches!(
            package::encode(&changed, lim()),
            Err(package::Error::Missing)
        ));
    }

    // SECTION-only synthetic structural profiles; not real Rust parse semantics.
    let mut records = vec![syntax::Record::Node {
        kind: 269,
        children: 13,
    }];
    for i in 0..13 {
        records.push(syntax::Record::Node {
            kind: 102,
            children: 1,
        });
        if i == 2 {
            records.push(syntax::Record::Node {
                kind: 102,
                children: 1,
            });
        }
        records.push(syntax::Record::Token {
            kind: 118,
            string: 0,
        });
    }
    let chunks = vec![syntax::Chunk { file: 0, records }];
    let profile = rows(&[
        &[0, 1, 0, 1, 0, 0],
        &[0, 3, 1, 2, 1, 3],
        &[0, 5, 2, 3, 2, 0],
        &[0, 6, 2, 3, 13, 0],
        &[0, 8, 3, 4, 3, 3],
        &[0, 10, 4, 5, 4, 3],
        &[0, 12, 5, 6, 5, 3],
        &[0, 14, 6, 7, 6, 3],
        &[0, 16, 7, 8, 7, 3],
        &[0, 18, 8, 9, 8, 3],
        &[0, 20, 9, 10, 9, 3],
        &[0, 22, 10, 11, 10, 3],
        &[0, 24, 11, 12, 11, 3],
        &[0, 26, 12, 13, 12, 3],
    ]);
    assert_eq!(
        profile,
        unhex(
            "0e 06 00 01 00 01 00 00 06 00 03 01 02 01 03 06 00 05 02 03 02 00 06 00 06 02 03 0d 00 06 00 08 03 04 03 03 06 00 0a 04 05 04 03 06 00 0c 05 06 05 03 06 00 0e 06 07 06 03 06 00 10 07 08 07 03 06 00 12 08 09 08 03 06 00 14 09 0a 09 03 06 00 16 0a 0b 0a 03 06 00 18 0b 0c 0b 03 06 00 1a 0c 0d 0c 03"
        )
    );
    assert_eq!(
        prust_format::struct_index::validate(&profile, &chunks, &["a"], 100, 100),
        Ok(())
    );
    assert_eq!(
        prust_format::struct_index::validate(
            &unhex(
                "0e 06 00 01 00 01 00 00 06 00 03 01 02 01 03 06 00 05 02 03 02 01 06 00 06 02 03 0d 00 06 00 08 03 04 03 03 06 00 0a 04 05 04 03 06 00 0c 05 06 05 03 06 00 0e 06 07 06 03 06 00 10 07 08 07 03 06 00 12 08 09 08 03 06 00 14 09 0a 09 03 06 00 16 0a 0b 0a 03 06 00 18 0b 0c 0b 03 06 00 1a 0c 0d 0c 03"
            ),
            &chunks,
            &["a"],
            100,
            100
        ),
        Err(prust_format::struct_index::Error::Flags)
    );
    assert_eq!(
        prust_format::struct_index::validate(
            &unhex(
                "0e 06 00 01 00 01 00 00 06 00 03 01 02 01 03 06 00 05 02 03 00 00 06 00 06 02 03 0d 00 06 00 08 03 04 03 03 06 00 0a 04 05 04 03 06 00 0c 05 06 05 03 06 00 0e 06 07 06 03 06 00 10 07 08 07 03 06 00 12 08 09 08 03 06 00 14 09 0a 09 03 06 00 16 0a 0b 0a 03 06 00 18 0b 0c 0b 03 06 00 1a 0c 0d 0c 03"
            ),
            &chunks,
            &["a"],
            100,
            100
        ),
        Err(prust_format::struct_index::Error::Owner)
    );
    let sample_files: Vec<_> = [
        (b"A".as_slice(), 2u64),
        (b"a".as_slice(), 2),
        (b"x.rs".as_slice(), 0),
    ]
    .into_iter()
    .map(|(p, level)| files::Entry {
        path: p.to_vec(),
        mode: 0,
        payload: files::Payload::File {
            level,
            edition: 0,
            content_ref: 0,
            content_hash: [0; 32],
        },
    })
    .collect();
    let sample_content = vec![(0, b"a".to_vec()), (1, b"a".to_vec()), (2, vec![])];
    let unknown = vec![syntax::Chunk {
        file: 0,
        records: vec![syntax::Record::Node {
            kind: 334,
            children: 0,
        }],
    }];
    let empty_chunks: Vec<syntax::Chunk> = vec![];
    for (tag, (fields, positive, negative, expected_error)) in [
        (
            &[0, 0, 2, 1, 1, 0][..],
            "01 06 00 00 02 01 01 00",
            "01 06 00 00 01 02 01 00",
            prust_format::import_report::Error::Field,
        ),
        (
            &[1, 1, 120, 0][..],
            "01 04 01 01 78 00",
            "01 04 01 01 78 03",
            prust_format::import_report::Error::Field,
        ),
        (
            &[2, 0, 1][..],
            "01 03 02 00 01",
            "01 03 02 0a 01",
            prust_format::import_report::Error::Field,
        ),
        (
            &[3, 0, 0][..],
            "01 03 03 00 00",
            "01 03 03 01 00",
            prust_format::import_report::Error::Reference,
        ),
        (
            &[4, 0, 1][..],
            "01 03 04 00 01",
            "01 03 04 01 00",
            prust_format::import_report::Error::Field,
        ),
        (
            &[5, 2, 7][..],
            "01 03 05 02 07",
            "01 03 05 02 08",
            prust_format::import_report::Error::Field,
        ),
        (
            &[6, 0, 2, 0, 0][..],
            "01 05 06 00 02 00 00",
            "01 05 06 00 02 00 01",
            prust_format::import_report::Error::Reference,
        ),
    ]
    .into_iter()
    .enumerate()
    {
        let encoded = rows(&[fields]);
        assert_eq!(encoded, unhex(positive), "report tag {tag}");
        let cst = if tag == 6 { &unknown } else { &empty_chunks };
        let ctx = || prust_format::import_report::Context {
            files: &sample_files,
            contents: &sample_content,
            strings: &["tool"],
            cst,
            tokens: &empty_chunks,
            sema: tag == 5,
            max_records: 100,
            max_bytes: 100,
        };
        assert_eq!(
            prust_format::import_report::validate(&encoded, ctx()),
            Ok(()),
            "report tag {tag}"
        );
        assert_eq!(
            prust_format::import_report::validate(&unhex(negative), ctx()),
            Err(expected_error),
            "report negative tag {tag}"
        );
    }

    // Two contexts: symbol ID zero is a framing placeholder, not a semantic identity.
    let ctx_files = vec![files::Entry {
        path: b"a.rs".to_vec(),
        mode: 0,
        payload: files::Payload::File {
            level: 2,
            edition: 0,
            content_ref: 0,
            content_hash: Sha256::digest(b"a").into(),
        },
    }];
    let ctx_chunks = vec![syntax::Chunk {
        file: 0,
        records: vec![
            syntax::Record::Node {
                kind: 269,
                children: 1,
            },
            syntax::Record::Node {
                kind: 102,
                children: 1,
            },
            syntax::Record::Token {
                kind: 118,
                string: 0,
            },
        ],
    }];
    let no_chunks: Vec<syntax::Chunk> = vec![];
    let ctx_strings = ["a"];
    let ctx_contents = vec![(0, b"a".to_vec())];
    let ctx = prust_format::semantic_wire::Context {
        files: &ctx_files,
        strings: &ctx_strings,
        cst: &ctx_chunks,
        tokens: &no_chunks,
        contexts: 2,
        max_records: 10,
        max_bytes: 100,
    };
    let sym = rows(&[
        &[0, 0, 0, 0, 0, 1, 2, 1, 0, 0, 0, 0],
        &[1, 0, 0, 0, 0, 1, 2, 1, 0, 0, 0, 0],
    ]);
    let occ = rows(&[&[0, 0, 0, 0, 1, 0, 0, 1, 0], &[1, 0, 0, 0, 1, 0, 0, 1, 0]]);
    let scp = rows(&[
        &[0, 0, 0, 0, 0, 1, 0, 1, 0, 0],
        &[1, 0, 0, 0, 0, 1, 0, 1, 0, 0],
    ]);
    assert_eq!(
        sym,
        unhex("02 0c 00 00 00 00 00 01 02 01 00 00 00 00 0c 01 00 00 00 00 01 02 01 00 00 00 00")
    );
    assert_eq!(
        occ,
        unhex("02 09 00 00 00 00 01 00 00 01 00 09 01 00 00 00 01 00 00 01 00")
    );
    assert_eq!(
        scp,
        unhex("02 0a 00 00 00 00 00 01 00 01 00 00 0a 01 00 00 00 00 01 00 01 00 00")
    );
    let ids = prust_format::semantic_wire::symbols(&sym, &ctx).unwrap();
    assert_eq!(ids.len(), 2);
    assert_eq!(
        prust_format::semantic_wire::occurrences(&occ, &ctx, &ids),
        Ok(())
    );
    assert_eq!(
        prust_format::scopes::validate(&scp, &sym, &ctx, &ctx_contents),
        Ok(())
    );
    let mut missing = ids.clone();
    missing.remove(&(1, 0));
    assert_eq!(
        prust_format::semantic_wire::occurrences(&occ, &ctx, &missing),
        Err(prust_format::semantic_wire::Error::Reference)
    );
    let partial = rows(&[
        &[0, 0, 0, 0, 0, 1, 0, 1, 0, 0],
        &[1, 0, 0, 0, 0, 1, 0, 0, 0],
    ]);
    assert_eq!(
        prust_format::scopes::validate(&partial, &sym, &ctx, &ctx_contents),
        Err(prust_format::scopes::Error::Reference)
    );

    // Cache v1 section: four literal tags, and opaque future version.
    let cache_strings = ["a", "b", "c", "d"];
    let cache_ctx = prust_format::semantic_wire::Context {
        files: &ctx_files,
        strings: &cache_strings,
        cst: &ctx_chunks,
        tokens: &no_chunks,
        contexts: 1,
        max_records: 10,
        max_bytes: 100,
    };
    let mut cache = vec![1];
    cache.extend(rows(&[
        &[0, 0, 0, 0, 1, 0],
        &[0, 1, 0, 0, 1, 1],
        &[0, 2, 0, 0, 1, 2],
        &[0, 3, 0, 0, 1, 3],
    ]));
    assert_eq!(
        cache,
        unhex(
            "01 04 06 00 00 00 00 01 00 06 00 01 00 00 01 01 06 00 02 00 00 01 02 06 00 03 00 00 01 03"
        )
    );
    assert_eq!(
        prust_format::scopes::cache(&cache, &cache_ctx, &ctx_contents),
        Ok(())
    );
    assert_eq!(
        prust_format::scopes::cache(&unhex("02 ff ff"), &cache_ctx, &ctx_contents),
        Ok(())
    );
    assert_eq!(
        prust_format::scopes::cache(
            &unhex("01 02 06 00 00 00 00 01 00 06 00 00 00 00 01 00"),
            &cache_ctx,
            &ctx_contents
        ),
        Err(prust_format::scopes::Error::Order)
    );
    assert_eq!(
        prust_format::scopes::cache(
            &unhex("01 01 06 00 00 00 00 01 04"),
            &cache_ctx,
            &ctx_contents
        ),
        Err(prust_format::scopes::Error::Reference)
    );
    assert_eq!(
        prust_format::scopes::cache(
            &unhex("01 01 06 01 00 00 00 01 00"),
            &cache_ctx,
            &ctx_contents
        ),
        Err(prust_format::scopes::Error::Reference)
    );
    assert!(matches!(
        prust_format::scopes::cache(
            &unhex("01 01 07 00 00 00 00 01 00"),
            &cache_ctx,
            &ctx_contents
        ),
        Err(prust_format::scopes::Error::Wire(_))
    ));
    assert!(matches!(
        prust_format::scopes::cache(&unhex("80 00"), &cache_ctx, &ctx_contents),
        Err(prust_format::scopes::Error::Read(_))
    ));

    // Independent occurrence binding_tag=1 record, no semantic resolution claim.
    let unresolved = rows(&[&[0, 0, 0, 0, 1, 1, 0, 16, 1]]);
    assert_eq!(unresolved, unhex("01 09 00 00 00 00 01 01 00 10 01"));
    assert_eq!(
        prust_format::semantic_wire::occurrences(&unresolved, &ctx, &ids),
        Ok(())
    );
    let invalid_reason = rows(&[&[0, 0, 0, 0, 1, 1, 10, 16, 1]]);
    assert_eq!(
        prust_format::semantic_wire::occurrences(&invalid_reason, &ctx, &ids),
        Err(prust_format::semantic_wire::Error::Field)
    );

    // Frozen single-byte corruption recipes, with the section digest repaired where specified.
    let original = unhex(&std::fs::read_to_string(format!("{vectors}/empty-rs-l2.hex")).unwrap());
    for (name, expected) in [
        ("uleb", "NonCanonical"),
        ("offset", "Range"),
        ("section", "Hash"),
        ("tree", "TreeDigest"),
        ("sentinel", "Kind"),
        ("unknown", "Kind"),
    ] {
        let mut bad = original.clone();
        match name {
            "uleb" => {
                bad[8] = 0x80;
                bad[9] = 0;
            }
            "offset" => bad[80] ^= 1,
            "section" => bad[522] ^= 1,
            "tree" => bad[15] ^= 1,
            "sentinel" | "unknown" => {
                bad[571] = if name == "sentinel" { 0x9c } else { 0xd0 };
                bad[572] = 2;
                let hash = Sha256::digest(&bad[567..574]);
                bad[194..226].copy_from_slice(&hash);
            }
            _ => unreachable!(),
        }
        let failure = package::decode(&bad, lim()).unwrap_err();
        assert!(
            format!("{failure:?}").contains(expected),
            "{name}: {failure:?}"
        );
    }
    // Independently construct large raw-file packets from the fixed recipe.
    for (n, expected_size, expected_hash) in [
        (
            1048576,
            1049240,
            "cca0462980cad0d75fa6a06c385724999ccec4359083a035e5a6acc59742fa3c",
        ),
        (
            1048577,
            1049274,
            "ba8e88a50b37949de16b294f6d3b0dc6770a72ed56709c88d6a64253c15a42f6",
        ),
    ] {
        let data = vec![b'x'; n];
        let blobs = vec![data.clone()];
        let entries = vec![files::Entry {
            path: b"large.bin".to_vec(),
            mode: 0,
            payload: files::Payload::File {
                level: 0,
                edition: 0,
                content_ref: 0,
                content_hash: Sha256::digest(&data).into(),
            },
        }];
        let mut limits = lim();
        limits.blobs.total_bytes = 4 << 20;
        limits.syntax.output_bytes = 4 << 20;
        limits.container.bytes = 4 << 20;
        let blob_wire = blob::write(&[&data], limits.blobs).unwrap();
        let table = files::write(&entries, &blobs, limits.files).unwrap();
        let empty = [0u8];
        let payloads: Vec<(u64, &[u8])> = vec![
            (2, &empty),
            (3, &blob_wire),
            (4, &table),
            (5, &empty),
            (6, &empty),
            (7, &empty),
            (8, &empty),
            (9, &empty),
            (10, &empty),
            (11, &empty),
            (12, &empty),
            (14, &empty),
        ];
        let header = container::Header {
            minor: 2,
            rustc: "1".into(),
            ra: "1".into(),
            kind_version: 1,
            tree_digest: files::tree_digest(&entries),
            exclusions: vec![],
            contexts: vec![container::Context {
                target: "x86_64-unknown-linux-gnu".into(),
                flags: 0,
                features: vec![],
                cfg: vec![],
            }],
        };
        let c = container::Container {
            header,
            sections: payloads
                .into_iter()
                .map(|(kind, data)| container::Section {
                    kind,
                    critical: true,
                    data,
                })
                .collect(),
        };
        let bytes = package::encode(&c, limits).unwrap();
        if n == 1048576 {
            let old_hash = Sha256::digest(&blob_wire);
            let hash_at = bytes
                .windows(32)
                .position(|w| w == old_hash.as_slice())
                .unwrap();
            let mut bad = bytes.clone();
            bad[535 + 36] = 2;
            let new_hash = Sha256::digest(&bad[535..535 + 1048648]);
            bad[hash_at..hash_at + 32].copy_from_slice(&new_hash);
            let failure = package::decode(&bad, limits).unwrap_err();
            assert!(
                format!("{failure:?}").contains("ChunkCount"),
                "chunk count: {failure:?}"
            );
        }
        assert_eq!(bytes.len(), expected_size);
        assert_eq!(
            Sha256::digest(&bytes)
                .iter()
                .map(|b| format!("{b:02x}"))
                .collect::<String>(),
            expected_hash
        );
        assert_eq!(package::decode(&bytes, limits).unwrap().contents[0].1, data);
    }
}
