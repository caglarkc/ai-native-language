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
