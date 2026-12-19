use prust_format::{files, syntax};
use sha2::{Digest, Sha256};

fn directory(path: &[u8], mode: u64) -> files::Entry {
    files::Entry {
        path: path.to_vec(),
        mode,
        payload: files::Payload::Directory,
    }
}

#[test]
fn file_table_boundaries_and_executable_bits() {
    let limits = files::Limits {
        entries: 1,
        path_bytes: 1,
        target_bytes: 1,
    };
    let entries = vec![directory(b"a", 0o7777)];
    let encoded = files::write(&entries, &[], limits).unwrap_or_else(|e| panic!("{e:?}"));
    assert_eq!(encoded, [1, 1, b'a', 1, 0xff, 0x1f]);
    let digest = files::tree_digest(&entries);
    assert_eq!(
        files::read(&encoded, &[], digest, limits),
        Ok(entries.clone())
    );
    assert_eq!(
        files::write(
            &entries,
            &[],
            files::Limits {
                entries: 0,
                ..limits
            }
        ),
        Err(files::Error::Limit)
    );
    assert_eq!(
        files::read(
            &encoded,
            &[],
            digest,
            files::Limits {
                entries: 0,
                ..limits
            }
        ),
        Err(files::Error::Limit)
    );
    assert_eq!(
        files::write(
            &entries,
            &[],
            files::Limits {
                path_bytes: 0,
                ..limits
            }
        ),
        Err(files::Error::Limit)
    );
    assert_eq!(
        files::write(&[directory(b"a", 0o10000)], &[], limits),
        Err(files::Error::Mode)
    );
    assert_eq!(
        files::tree_digest(&[directory(b"a", 0o644)]),
        files::tree_digest(&[directory(b"a", 0o600)])
    );
    assert_ne!(
        files::tree_digest(&[directory(b"a", 0o644)]),
        files::tree_digest(&[directory(b"a", 0o744)])
    );
    let link = files::Entry {
        path: b"a".to_vec(),
        mode: 0,
        payload: files::Payload::Symlink(b"x".to_vec()),
    };
    assert!(files::write(std::slice::from_ref(&link), &[], limits).is_ok());
    assert_eq!(
        files::write(
            &[link],
            &[],
            files::Limits {
                target_bytes: 0,
                ..limits
            }
        ),
        Err(files::Error::Limit)
    );
}

#[test]
fn cst_exact_limits_and_linkage() {
    let file = files::Entry {
        path: b"a".to_vec(),
        mode: 0,
        payload: files::Payload::File {
            level: 2,
            edition: 3,
            content_ref: 0,
            content_hash: Sha256::digest(b"a").into(),
        },
    };
    let chunk = syntax::Chunk {
        file: 0,
        records: vec![
            syntax::Record::Node {
                kind: 269,
                children: 1,
            },
            syntax::Record::Token {
                kind: 118,
                string: 0,
            },
        ],
    };
    let chunks = vec![chunk];
    let limits = syntax::Limits {
        chunks: 1,
        records: 2,
        depth: 1,
        output_bytes: 1,
    };
    let encoded = [1, 0, 2, 0, 0x8d, 2, 1, 1, 118, 0];
    assert_eq!(
        syntax::read(&encoded, std::slice::from_ref(&file), &["a"], 2, limits),
        Ok(chunks.clone())
    );
    assert_eq!(
        syntax::write(&chunks, std::slice::from_ref(&file), &["a"], 2, limits),
        Ok(encoded.to_vec())
    );
    assert_eq!(
        syntax::reconstruct(&chunks, std::slice::from_ref(&file), &["a"], 2, limits),
        Ok(vec![b"a".to_vec()])
    );
    for narrow in [
        syntax::Limits {
            chunks: 0,
            ..limits
        },
        syntax::Limits {
            records: 1,
            ..limits
        },
        syntax::Limits { depth: 0, ..limits },
        syntax::Limits {
            output_bytes: 0,
            ..limits
        },
    ] {
        assert_eq!(
            syntax::read(&encoded, std::slice::from_ref(&file), &["a"], 2, narrow),
            Err(syntax::Error::Limit)
        );
        assert_eq!(
            syntax::reconstruct(&chunks, std::slice::from_ref(&file), &["a"], 2, narrow),
            Err(syntax::Error::Limit)
        );
    }
    assert_eq!(
        syntax::read(
            &[0],
            &[],
            &[],
            2,
            syntax::Limits {
                chunks: 0,
                ..limits
            }
        ),
        Ok(vec![])
    );
    assert_eq!(
        syntax::reconstruct(&[], std::slice::from_ref(&file), &["a"], 2, limits),
        Err(syntax::Error::Missing)
    );
    let wrong = vec![syntax::Chunk {
        file: 1,
        records: chunks
            .first()
            .map(|c| c.records.clone())
            .unwrap_or_default(),
    }];
    assert_eq!(
        syntax::reconstruct(&wrong, std::slice::from_ref(&file), &["a"], 2, limits),
        Err(syntax::Error::File)
    );
    assert_eq!(
        syntax::reconstruct(&chunks, &[file], &["b"], 2, limits),
        Err(syntax::Error::Hash)
    );
}
