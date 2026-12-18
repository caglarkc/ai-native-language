//! FILE_TABLE parsing and tree digest. L1/L2 content is not verified here.
use crate::{ReadError, Reader, write_u64};
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum Payload {
    File {
        level: u64,
        edition: u64,
        content_ref: u64,
        content_hash: [u8; 32],
    },
    Directory,
    Symlink(Vec<u8>),
}
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Entry {
    pub path: Vec<u8>,
    pub mode: u64,
    pub payload: Payload,
}
#[derive(Clone, Copy, Debug)]
pub struct Limits {
    pub entries: usize,
    pub path_bytes: usize,
    pub target_bytes: usize,
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Error {
    Read(ReadError),
    Limit,
    Path,
    Order,
    Parent,
    Mode,
    Type,
    Level,
    Edition,
    Reference,
    ContentHash,
    Target,
    TreeDigest,
}
impl From<ReadError> for Error {
    fn from(value: ReadError) -> Self {
        Self::Read(value)
    }
}
fn valid_path(path: &[u8]) -> bool {
    !path.is_empty()
        && !path.contains(&0)
        && path
            .split(|b| *b == b'/')
            .all(|p| !p.is_empty() && p != b"." && p != b"..")
}
fn bytes(out: &mut Vec<u8>, value: &[u8]) {
    write_u64(value.len() as u64, out);
    out.extend_from_slice(value);
}
fn ty(payload: &Payload) -> u64 {
    match payload {
        Payload::File { .. } => 0,
        Payload::Directory => 1,
        Payload::Symlink(_) => 2,
    }
}
fn validate(entries: &[Entry], blobs: &[Vec<u8>], limits: Limits) -> Result<(), Error> {
    if entries.len() > limits.entries {
        return Err(Error::Limit);
    }
    let mut previous: Option<&[u8]> = None;
    let mut parents = BTreeMap::new();
    for entry in entries {
        let path = entry.path.as_slice();
        if path.len() > limits.path_bytes {
            return Err(Error::Limit);
        }
        if !valid_path(path) {
            return Err(Error::Path);
        }
        if previous.is_some_and(|p| p >= path) {
            return Err(Error::Order);
        }
        if let Some(index) = path.iter().rposition(|b| *b == b'/') {
            let parent = path.get(..index).ok_or(Error::Path)?;
            if parents.get(parent) != Some(&true) {
                return Err(Error::Parent);
            }
        }
        if entry.mode > 0o7777 {
            return Err(Error::Mode);
        }
        match &entry.payload {
            Payload::File {
                level,
                edition,
                content_ref,
                content_hash,
            } => {
                if *level > 2 {
                    return Err(Error::Level);
                }
                if *edition > 4 {
                    return Err(Error::Edition);
                }
                if *level == 0 {
                    let index = usize::try_from(*content_ref).map_err(|_| Error::Reference)?;
                    let blob = blobs.get(index).ok_or(Error::Reference)?;
                    let actual: [u8; 32] = Sha256::digest(blob).into();
                    if actual != *content_hash {
                        return Err(Error::ContentHash);
                    }
                } else if *content_ref != 0 {
                    return Err(Error::Reference);
                }
            }
            Payload::Directory => {}
            Payload::Symlink(target) => {
                if target.len() > limits.target_bytes {
                    return Err(Error::Limit);
                }
                if target.is_empty() || target.contains(&0) {
                    return Err(Error::Target);
                }
            }
        }
        parents.insert(path, matches!(entry.payload, Payload::Directory));
        previous = Some(path);
    }
    Ok(())
}
/// Compute the v0.2 tree digest from validated entry metadata.
/// This digest does not prove L1/L2 content matches their stored hashes.
pub fn tree_digest(entries: &[Entry]) -> [u8; 32] {
    let mut preimage = b"PRUST-TREE-02\0".to_vec();
    write_u64(entries.len() as u64, &mut preimage);
    for e in entries {
        bytes(&mut preimage, &e.path);
        write_u64(ty(&e.payload), &mut preimage);
        write_u64(e.mode & 0o111, &mut preimage);
        match &e.payload {
            Payload::File { content_hash, .. } => preimage.extend_from_slice(content_hash),
            Payload::Directory => {}
            Payload::Symlink(target) => bytes(&mut preimage, target),
        }
    }
    Sha256::digest(&preimage).into()
}
/// Read metadata, verify the tree digest and all L0 hashes. L1/L2 require later verification.
pub fn read(
    input: &[u8],
    blobs: &[Vec<u8>],
    expected_tree: [u8; 32],
    limits: Limits,
) -> Result<Vec<Entry>, Error> {
    let mut r = Reader::new(input);
    let count = usize::try_from(r.integer()?).map_err(|_| Error::Limit)?;
    if count > limits.entries {
        return Err(Error::Limit);
    }
    let mut entries = Vec::new();
    for _ in 0..count {
        let path = r.bytes(limits.path_bytes)?.to_vec();
        let kind = r.integer()?;
        let mode = r.integer()?;
        let payload = match kind {
            0 => {
                let level = r.integer()?;
                let edition = r.integer()?;
                let content_ref = r.integer()?;
                let hash: [u8; 32] = r
                    .remaining
                    .get(..32)
                    .ok_or(ReadError::Truncated)?
                    .try_into()
                    .map_err(|_| ReadError::Truncated)?;
                r.remaining = r.remaining.get(32..).ok_or(ReadError::Truncated)?;
                Payload::File {
                    level,
                    edition,
                    content_ref,
                    content_hash: hash,
                }
            }
            1 => Payload::Directory,
            2 => Payload::Symlink(r.bytes(limits.target_bytes)?.to_vec()),
            _ => return Err(Error::Type),
        };
        entries.push(Entry {
            path,
            mode,
            payload,
        });
    }
    r.finish()?;
    validate(&entries, blobs, limits)?;
    if tree_digest(&entries) != expected_tree {
        return Err(Error::TreeDigest);
    }
    Ok(entries)
}
/// Encode canonical FILE_TABLE metadata. L1/L2 content hashes remain unverified.
pub fn write(entries: &[Entry], blobs: &[Vec<u8>], limits: Limits) -> Result<Vec<u8>, Error> {
    validate(entries, blobs, limits)?;
    let mut out = Vec::new();
    write_u64(entries.len() as u64, &mut out);
    for e in entries {
        bytes(&mut out, &e.path);
        write_u64(ty(&e.payload), &mut out);
        write_u64(e.mode, &mut out);
        match &e.payload {
            Payload::File {
                level,
                edition,
                content_ref,
                content_hash,
            } => {
                write_u64(*level, &mut out);
                write_u64(*edition, &mut out);
                write_u64(*content_ref, &mut out);
                out.extend_from_slice(content_hash);
            }
            Payload::Directory => {}
            Payload::Symlink(target) => bytes(&mut out, target),
        }
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::{Entry, Error, Limits, Payload, read, tree_digest, write};
    use sha2::{Digest, Sha256};
    const LIMITS: Limits = Limits {
        entries: 10,
        path_bytes: 100,
        target_bytes: 100,
    };
    fn directory(path: &[u8]) -> Entry {
        Entry {
            path: path.to_vec(),
            mode: 0o755,
            payload: Payload::Directory,
        }
    }
    #[test]
    fn empty_tree_spec_preimage_digest() {
        assert_eq!(
            tree_digest(&[]),
            [
                0x87, 0x0b, 0x8d, 0x5a, 0xcf, 0x19, 0xc4, 0xc2, 0x04, 0x41, 0xd4, 0xd0, 0x61, 0xf3,
                0xea, 0xa5, 0xf9, 0x7e, 0xfb, 0x5e, 0xc0, 0xc1, 0x36, 0xbd, 0x76, 0x19, 0xa1, 0x3a,
                0xce, 0x9e, 0xbe, 0xaf
            ]
        );
        assert_eq!(read(&[0], &[], tree_digest(&[]), LIMITS), Ok(vec![]));
    }
    #[test]
    fn mixed_entries_roundtrip_and_digest() {
        let blobs = vec![b"abc".to_vec()];
        let hash = Sha256::digest(b"abc").into();
        let entries = vec![
            directory(b"d"),
            Entry {
                path: b"d/a".to_vec(),
                mode: 0o644,
                payload: Payload::File {
                    level: 0,
                    edition: 3,
                    content_ref: 0,
                    content_hash: hash,
                },
            },
            Entry {
                path: b"link".to_vec(),
                mode: 0o777,
                payload: Payload::Symlink(b"../d/a".to_vec()),
            },
        ];
        let encoded = write(&entries, &blobs, LIMITS).unwrap_or_else(|e| panic!("{e:?}"));
        assert_eq!(
            read(&encoded, &blobs, tree_digest(&entries), LIMITS),
            Ok(entries.clone())
        );
        assert_eq!(
            read(&encoded, &blobs, [0; 32], LIMITS),
            Err(Error::TreeDigest)
        );
        assert_eq!(
            read(&encoded, &[b"bad".to_vec()], tree_digest(&entries), LIMITS),
            Err(Error::ContentHash)
        );
    }
    #[test]
    fn rejects_invalid_metadata() {
        assert_eq!(
            write(&[directory(b"a/../b")], &[], LIMITS),
            Err(Error::Path)
        );
        assert_eq!(write(&[directory(b"a/b")], &[], LIMITS), Err(Error::Parent));
        assert_eq!(
            write(&[directory(b"b"), directory(b"a")], &[], LIMITS),
            Err(Error::Order)
        );
        let mut bad_mode = directory(b"a");
        bad_mode.mode = 4096;
        assert_eq!(write(&[bad_mode], &[], LIMITS), Err(Error::Mode));
        let link = Entry {
            path: b"a".to_vec(),
            mode: 0,
            payload: Payload::Symlink(vec![]),
        };
        assert_eq!(write(&[link], &[], LIMITS), Err(Error::Target));
        let file = Entry {
            path: b"a".to_vec(),
            mode: 0,
            payload: Payload::File {
                level: 1,
                edition: 4,
                content_ref: 1,
                content_hash: [0; 32],
            },
        };
        assert_eq!(write(&[file], &[], LIMITS), Err(Error::Reference));
    }
}
