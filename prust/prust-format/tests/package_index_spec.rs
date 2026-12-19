use prust_format::{blob, container, files, package, struct_index, syntax, write_u64};

fn limits() -> package::Limits {
    package::Limits {
        container: container::Limits {
            items: 20,
            bytes: 100,
        },
        strings: 10,
        string_bytes: 100,
        blobs: blob::Limits {
            blobs: 10,
            total_bytes: 100,
        },
        files: files::Limits {
            entries: 10,
            path_bytes: 100,
            target_bytes: 100,
        },
        syntax: syntax::Limits {
            chunks: 10,
            records: 20,
            depth: 10,
            output_bytes: 10,
        },
        noncore_records: 10,
        noncore_record_bytes: 100,
    }
}

fn index(rows: &[[u64; 6]]) -> Vec<u8> {
    let mut out = Vec::new();
    write_u64(rows.len() as u64, &mut out);
    for row in rows {
        let mut body = Vec::new();
        for field in row {
            write_u64(*field, &mut body);
        }
        write_u64(body.len() as u64, &mut out);
        out.extend(body);
    }
    out
}

#[test]
fn index_adjacent_arguments_and_limits() {
    let chunk = syntax::Chunk {
        file: 0,
        records: vec![
            syntax::Record::Node {
                kind: 269,
                children: 2,
            },
            syntax::Record::Node {
                kind: 45,
                children: 1,
            },
            syntax::Record::Token {
                kind: 118,
                string: 0,
            },
            syntax::Record::Node {
                kind: 45,
                children: 1,
            },
            syntax::Record::Token {
                kind: 118,
                string: 1,
            },
        ],
    };
    let chunks = std::slice::from_ref(&chunk);
    let rows = [[0, 0, 0, 2, 2, 0], [0, 1, 0, 1, 13, 0], [0, 3, 1, 2, 13, 0]];
    let wire = index(&rows);
    assert_eq!(
        struct_index::validate(&wire, chunks, &["a", "b"], 3, 6),
        Ok(())
    );
    assert_eq!(
        struct_index::validate(&wire, chunks, &["a", "b"], 2, 6),
        Err(struct_index::Error::Limit)
    );
    assert_eq!(
        struct_index::validate(&index(&rows[1..]), chunks, &["a", "b"], 3, 6),
        Err(struct_index::Error::Owner)
    );
    assert_eq!(
        struct_index::validate(&index(&[[0, 0, 0, 1, 2, 0]]), chunks, &["a", "b"], 3, 6),
        Err(struct_index::Error::Span)
    );
    assert_eq!(
        struct_index::validate(&index(&[[0, 0, 0, 2, 2, 3]]), chunks, &["a", "b"], 3, 6),
        Err(struct_index::Error::Flags)
    );
    assert_eq!(
        struct_index::validate(&index(&[[0, 2, 0, 1, 0, 0]]), chunks, &["a", "b"], 3, 6),
        Err(struct_index::Error::Reference)
    );
    assert_eq!(
        struct_index::validate(&index(&[[0, 2, 0, 1, 8, 3]]), chunks, &["a", "b"], 3, 6),
        Ok(())
    );
}

#[test]
fn index_nested_arguments_overlap() {
    let chunk = syntax::Chunk {
        file: 0,
        records: vec![
            syntax::Record::Node {
                kind: 269,
                children: 1,
            },
            syntax::Record::Node {
                kind: 45,
                children: 1,
            },
            syntax::Record::Node {
                kind: 45,
                children: 1,
            },
            syntax::Record::Token {
                kind: 118,
                string: 0,
            },
        ],
    };
    let rows = [[0, 0, 0, 1, 2, 0], [0, 1, 0, 1, 13, 0], [0, 2, 0, 1, 13, 0]];
    assert_eq!(
        struct_index::validate(&index(&rows), std::slice::from_ref(&chunk), &["a"], 3, 6),
        Err(struct_index::Error::Span)
    );
}

fn container_for<'a>(
    table: &'a [u8],
    digest: [u8; 32],
    exclusions: Vec<Vec<u8>>,
) -> container::Container<'a> {
    container::Container {
        header: container::Header {
            minor: 2,
            rustc: "r".into(),
            ra: "a".into(),
            kind_version: 1,
            tree_digest: digest,
            exclusions,
            contexts: vec![container::Context {
                target: "x".into(),
                flags: 0,
                features: vec![],
                cfg: vec![],
            }],
        },
        sections: (2..=12)
            .chain(std::iter::once(14))
            .map(|kind| container::Section {
                kind,
                critical: true,
                data: if kind == 4 { table } else { &[0] },
            })
            .collect(),
    }
}

#[test]
fn exclusion_matches_components_not_prefixes() {
    for (path, excluded) in [(b"target".as_slice(), true), (b"target2".as_slice(), false)] {
        let entry = files::Entry {
            path: path.to_vec(),
            mode: 0,
            payload: files::Payload::Directory,
        };
        let entries = std::slice::from_ref(&entry);
        let table = files::write(entries, &[], limits().files).unwrap_or_else(|e| panic!("{e:?}"));
        let value = container_for(
            &table,
            files::tree_digest(entries),
            vec![b"target".to_vec()],
        );
        let bytes =
            container::write(&value, limits().container).unwrap_or_else(|e| panic!("{e:?}"));
        if excluded {
            assert!(matches!(
                package::decode(&bytes, limits()),
                Err(package::Error::ExcludedPath)
            ));
        } else {
            assert!(package::decode(&bytes, limits()).is_ok());
        }
    }
    let entries = [
        files::Entry {
            path: b"target".to_vec(),
            mode: 0,
            payload: files::Payload::Directory,
        },
        files::Entry {
            path: b"target/a".to_vec(),
            mode: 0,
            payload: files::Payload::Directory,
        },
    ];
    let table = files::write(&entries, &[], limits().files).unwrap_or_else(|e| panic!("{e:?}"));
    let value = container_for(
        &table,
        files::tree_digest(&entries),
        vec![b"target".to_vec()],
    );
    let bytes = container::write(&value, limits().container).unwrap_or_else(|e| panic!("{e:?}"));
    assert!(matches!(
        package::decode(&bytes, limits()),
        Err(package::Error::ExcludedPath)
    ));
}
