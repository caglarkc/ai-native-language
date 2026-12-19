use prust_format::{blob, container, files, package, syntax, write_string_pool};
use sha2::{Digest, Sha256};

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

fn manifest_package(
    manifest: &[u8],
    flags: u64,
    cache: Option<&[u8]>,
    lim: package::Limits,
) -> Result<Vec<u8>, package::Error> {
    let raw = b"a";
    let entry = files::Entry {
        path: b"Cargo.lock".to_vec(),
        mode: 0,
        payload: files::Payload::File {
            level: 0,
            edition: 0,
            content_ref: 0,
            content_hash: Sha256::digest(raw).into(),
        },
    };
    let entries = std::slice::from_ref(&entry);
    let pool = write_string_pool(&["k"]).unwrap_or_else(|e| panic!("{e:?}"));
    let blob = blob::write(&[raw], lim.blobs).unwrap_or_else(|e| panic!("{e:?}"));
    let table =
        files::write(entries, &[raw.to_vec()], lim.files).unwrap_or_else(|e| panic!("{e:?}"));
    let mut sections = Vec::new();
    for kind in 2..=14 {
        if kind == 13 && cache.is_none() {
            continue;
        }
        let data: &[u8] = match kind {
            2 => &pool,
            3 => &blob,
            4 => &table,
            9 => manifest,
            13 => cache.unwrap_or_default(),
            _ => &[0],
        };
        sections.push(container::Section {
            kind,
            critical: kind != 13,
            data,
        });
    }
    let value = container::Container {
        header: container::Header {
            minor: 2,
            rustc: "r".into(),
            ra: "a".into(),
            kind_version: 1,
            tree_digest: files::tree_digest(entries),
            exclusions: vec![],
            contexts: vec![container::Context {
                target: "x".into(),
                flags,
                features: vec![],
                cfg: vec![],
            }],
        },
        sections,
    };
    package::encode(&value, lim)
}

#[test]
fn cargo_lock_manifest_exact_bounds_and_order() {
    // One Cargo.lock record, one entry: string 0, byte span [0,1), value type 4.
    let valid = [1, 7, 0, 1, 1, 0, 0, 1, 4];
    let mut lim = limits();
    lim.noncore_records = 1;
    lim.noncore_record_bytes = 7;
    lim.syntax.output_bytes = 1;
    let encoded = manifest_package(&valid, 0, None, lim).unwrap_or_else(|e| panic!("{e:?}"));
    let decoded = package::decode(&encoded, lim).unwrap_or_else(|e| panic!("{e:?}"));
    assert_eq!(decoded.contents, vec![(0, b"a".to_vec())]);
    assert_eq!(
        package::encode(&decoded.container, lim).unwrap_or_else(|e| panic!("{e:?}")),
        encoded
    );
    let mut smaller = lim;
    smaller.syntax.output_bytes = 0;
    assert!(matches!(
        package::decode(&encoded, smaller),
        Err(package::Error::NonCoreLimit)
    ));
    smaller = lim;
    smaller.noncore_records = 0;
    assert!(matches!(
        package::decode(&encoded, smaller),
        Err(package::Error::NonCoreLimit)
    ));
    for bad in [
        [1, 7, 0, 1, 1, 0, 1, 0, 4], // start > end
        [1, 7, 0, 1, 1, 0, 0, 2, 4], // end beyond file
        [1, 7, 0, 1, 1, 0, 0, 1, 5], // unknown value type
        [1, 7, 0, 0, 1, 0, 0, 1, 4], // wrong manifest type
    ] {
        assert!(matches!(
            manifest_package(&bad, 0, None, lim),
            Err(package::Error::UnsupportedNonCoreRecord)
        ));
    }
    let duplicate = [1, 11, 0, 1, 2, 0, 0, 1, 4, 0, 0, 1, 4];
    assert!(matches!(
        manifest_package(&duplicate, 0, None, limits()),
        Err(package::Error::UnsupportedNonCoreRecord)
    ));
}

#[test]
fn semantic_cache_requires_sema_but_unknown_cache_version_can_be_skipped() {
    let manifest = [1, 3, 0, 1, 0];
    assert!(manifest_package(&manifest, 0, None, limits()).is_ok());
    assert!(matches!(
        manifest_package(&manifest, 0, Some(&[2]), limits()),
        Err(package::Error::NoSema)
    ));
    assert!(manifest_package(&manifest, 2, Some(&[2]), limits()).is_ok());
    assert!(manifest_package(&manifest, 2, Some(&[1, 0]), limits()).is_ok());
}
