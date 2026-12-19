use prust_format::{ReadError, blob, container};

fn sample() -> container::Container<'static> {
    container::Container {
        header: container::Header {
            minor: 2,
            rustc: "r".into(),
            ra: "a".into(),
            kind_version: 1,
            tree_digest: [0; 32],
            exclusions: vec![b"target".to_vec()],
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
                data: b"a",
            })
            .collect(),
    }
}

#[test]
fn container_header_section_and_limits() {
    let limits = container::Limits {
        items: 12,
        bytes: 6,
    };
    let value = sample();
    let encoded = container::write(&value, limits).unwrap_or_else(|e| panic!("{e:?}"));
    assert_eq!(container::read(&encoded, limits), Ok(value.clone()));
    assert_eq!(
        container::read(
            &encoded,
            container::Limits {
                items: 11,
                ..limits
            }
        ),
        Err(container::Error::Read(ReadError::LimitExceeded))
    );
    assert_eq!(
        container::read(&encoded, container::Limits { bytes: 5, ..limits }),
        Err(container::Error::Read(ReadError::LimitExceeded))
    );
    let mut bad = encoded.clone();
    if let Some(byte) = bad.first_mut() {
        *byte = 0;
    }
    assert_eq!(container::read(&bad, limits), Err(container::Error::Magic));
    let mut bad = encoded.clone();
    if let Some(byte) = bad.last_mut() {
        *byte = b'b';
    }
    assert_eq!(container::read(&bad, limits), Err(container::Error::Hash));
    let mut bad = value.clone();
    bad.header.minor = 1;
    assert_eq!(
        container::write(&bad, limits),
        Err(container::Error::Version)
    );
    let mut later = value.clone();
    later.header.minor = 3;
    later.sections.push(container::Section {
        kind: 15,
        critical: false,
        data: b"",
    });
    assert!(
        container::write(
            &later,
            container::Limits {
                items: 13,
                ..limits
            }
        )
        .is_ok()
    );
    if let Some(last) = later.sections.last_mut() {
        last.critical = true;
    }
    assert_eq!(
        container::write(
            &later,
            container::Limits {
                items: 13,
                ..limits
            }
        ),
        Err(container::Error::Section)
    );
    let mut bad = value.clone();
    if let Some(first) = bad.sections.first_mut() {
        first.critical = false;
    }
    assert_eq!(container::write(&bad, limits), Err(container::Error::Flags));
    let mut bad = value.clone();
    bad.sections.reverse();
    assert_eq!(container::write(&bad, limits), Err(container::Error::Order));
    let mut bad = value;
    bad.header.exclusions = vec![b"target".to_vec(), b"target".to_vec()];
    assert_eq!(container::write(&bad, limits), Err(container::Error::Order));
}

#[test]
fn blob_counts_bytes_chunks_and_hashes() {
    let limits = blob::Limits {
        blobs: 1,
        total_bytes: 3,
    };
    let encoded = blob::write(&[b"abc"], limits).unwrap_or_else(|e| panic!("{e:?}"));
    assert_eq!(blob::read(&encoded, limits), Ok(vec![b"abc".to_vec()]));
    assert_eq!(
        blob::write(&[b"abc"], blob::Limits { blobs: 0, ..limits }),
        Err(blob::Error::LimitExceeded)
    );
    assert_eq!(
        blob::read(
            &encoded,
            blob::Limits {
                total_bytes: 2,
                ..limits
            }
        ),
        Err(blob::Error::LimitExceeded)
    );
    assert_eq!(
        blob::write(
            &[b"a", b"a"],
            blob::Limits {
                blobs: 2,
                total_bytes: 2
            }
        ),
        Err(blob::Error::Order)
    );
    let mut bad = encoded.clone();
    if let Some(byte) = bad.get_mut(34) {
        *byte = 0;
    }
    assert_eq!(blob::read(&bad, limits), Err(blob::Error::ChunkCount));
    let mut bad = encoded.clone();
    if let Some(byte) = bad.get_mut(67) {
        *byte = 2;
    }
    assert_eq!(blob::read(&bad, limits), Err(blob::Error::ChunkLength));
    let mut bad = encoded.clone();
    if let Some(byte) = bad.last_mut() {
        *byte = b'd';
    }
    assert_eq!(blob::read(&bad, limits), Err(blob::Error::ChunkHash));
    let mut bad = encoded;
    if let Some(byte) = bad.get_mut(1) {
        *byte ^= 1;
    }
    assert_eq!(blob::read(&bad, limits), Err(blob::Error::BlobHash));
    let data = vec![b'x'; blob::CHUNK_SIZE + 1];
    let limits = blob::Limits {
        blobs: 1,
        total_bytes: data.len(),
    };
    let encoded = blob::write(&[&data], limits).unwrap_or_else(|e| panic!("{e:?}"));
    assert_eq!(blob::read(&encoded, limits), Ok(vec![data]));
}

#[test]
fn context_canonical_order_and_shared_flags() {
    let limits = container::Limits {
        items: 20,
        bytes: 64,
    };
    let make = |target: &str, flags| container::Context {
        target: target.into(),
        flags,
        features: vec![],
        cfg: vec![],
    };
    let check = |contexts| {
        let mut value = sample();
        value.header.contexts = contexts;
        container::write(&value, limits)
    };
    for target in ["x86_64-linux", "x-linux"] {
        assert!(check(vec![make(target, 0)]).is_ok());
    }
    for target in ["x--linux", "X-linux", "x-!"] {
        assert_eq!(check(vec![make(target, 0)]), Err(container::Error::Context));
    }
    for flags in [0, 1, 4] {
        assert!(check(vec![make("a", flags)]).is_ok());
    }
    assert_eq!(check(vec![make("a", 32)]), Err(container::Error::Context));
    for flags in [0, 2] {
        assert!(check(vec![make("a", flags), make("b", flags)]).is_ok());
    }
    for (a, b) in [(0, 2), (2, 0)] {
        assert_eq!(
            check(vec![make("a", a), make("b", b)]),
            Err(container::Error::Context)
        );
    }
    assert_eq!(
        check(vec![make("b", 0), make("a", 0)]),
        Err(container::Error::Order)
    );
    // Encoded text lengths precede bytes: "z" sorts before "aa".
    assert!(check(vec![make("z", 0), make("aa", 0)]).is_ok());
    assert_eq!(
        check(vec![make("aa", 0), make("z", 0)]),
        Err(container::Error::Order)
    );
    for cfg in [false, true] {
        let mut context = make("a", 0);
        if cfg {
            context.cfg = vec!["a".into(), "b".into()];
        } else {
            context.features = vec!["a".into(), "b".into()];
        }
        assert!(check(vec![context.clone()]).is_ok());
        for invalid in [
            vec!["".into()],
            vec!["a".into(), "a".into()],
            vec!["b".into(), "a".into()],
        ] {
            let mut bad = context.clone();
            if cfg {
                bad.cfg = invalid;
            } else {
                bad.features = invalid;
            }
            assert_eq!(check(vec![bad]), Err(container::Error::Order));
        }
    }
}

#[test]
fn blob_reader_requires_canonical_distinct_order() {
    use sha2::{Digest, Sha256};
    fn record(data: &[u8]) -> Vec<u8> {
        let hash = Sha256::digest(data);
        let mut out = hash.to_vec();
        out.extend([1, 1]);
        out.extend(hash);
        out.push(1);
        out.extend(data);
        out
    }
    let mut records = [record(b"a"), record(b"b")];
    records.sort();
    let wire = |a: &[u8], b: &[u8]| {
        let mut out = vec![2];
        out.extend(a);
        out.extend(b);
        out
    };
    let limits = blob::Limits {
        blobs: 2,
        total_bytes: 2,
    };
    assert!(blob::read(&wire(&records[0], &records[1]), limits).is_ok());
    assert_eq!(
        blob::read(&wire(&records[1], &records[0]), limits),
        Err(blob::Error::Order)
    );
    assert_eq!(
        blob::read(&wire(&records[0], &records[0]), limits),
        Err(blob::Error::Order)
    );
}
