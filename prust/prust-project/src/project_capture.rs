//! Stacked DN-30 preparation; integration must expose this module and add codec dependencies.
//! Capture checks metadata before and after each read; concurrent mutations still require
//! a descriptor-relative snapshot strategy for a full race-free guarantee.

#[cfg(unix)]
mod unix {
    use prust_format::files::{self, Entry, Payload};
    use sha2::{Digest, Sha256};
    use std::{
        collections::{BTreeMap, BTreeSet},
        ffi::OsStr,
        fs, io,
        os::unix::{ffi::OsStrExt, fs::MetadataExt},
        path::{Path, PathBuf},
    };

    #[derive(Debug)]
    pub enum Error {
        Io(io::Error),
        InvalidExclusion,
        Collision(Vec<u8>, Vec<u8>),
        Changed(PathBuf),
        UnsupportedRoot,
    }
    impl From<io::Error> for Error {
        fn from(value: io::Error) -> Self {
            Self::Io(value)
        }
    }
    #[derive(Debug)]
    pub struct Capture {
        pub entries: Vec<Entry>,
        pub blobs: Vec<Vec<u8>>,
        pub tree_digest: [u8; 32],
        pub exclusions: Vec<Vec<u8>>,
        pub special: Vec<Vec<u8>>,
    }
    struct Pending {
        path: Vec<u8>,
        mode: u64,
        payload: PendingPayload,
    }
    enum PendingPayload {
        File(Vec<u8>),
        Directory,
        Symlink(Vec<u8>),
    }
    fn valid(path: &[u8]) -> bool {
        !path.is_empty()
            && !path.contains(&0)
            && path
                .split(|b| *b == b'/')
                .all(|c| !c.is_empty() && c != b"." && c != b"..")
    }
    fn excluded(path: &[u8], exclusions: &[Vec<u8>]) -> bool {
        exclusions.iter().any(|e| {
            path == e
                || path
                    .strip_prefix(e.as_slice())
                    .is_some_and(|r| r.first() == Some(&b'/'))
        })
    }
    fn same(a: &fs::Metadata, b: &fs::Metadata) -> bool {
        a.dev() == b.dev()
            && a.ino() == b.ino()
            && a.mode() == b.mode()
            && a.size() == b.size()
            && a.mtime() == b.mtime()
            && a.mtime_nsec() == b.mtime_nsec()
            && a.ctime() == b.ctime()
            && a.ctime_nsec() == b.ctime_nsec()
    }
    fn join(parent: &[u8], name: &OsStr) -> Vec<u8> {
        let mut path = parent.to_vec();
        if !path.is_empty() {
            path.push(b'/');
        }
        path.extend_from_slice(name.as_bytes());
        path
    }
    fn walk(
        dir: &Path,
        prefix: &[u8],
        exclusions: &[Vec<u8>],
        pending: &mut Vec<Pending>,
        special: &mut Vec<Vec<u8>>,
    ) -> Result<(), Error> {
        let before = fs::symlink_metadata(dir)?;
        if !before.is_dir() {
            return Err(Error::Changed(dir.to_path_buf()));
        }
        for child in fs::read_dir(dir)? {
            let child = child?;
            let relative = join(prefix, &child.file_name());
            if excluded(&relative, exclusions) {
                continue;
            }
            let path = child.path();
            let metadata = fs::symlink_metadata(&path)?;
            let mode = u64::from(metadata.mode() & 0o7777);
            let kind = metadata.file_type();
            if kind.is_symlink() {
                let target = fs::read_link(&path)?.as_os_str().as_bytes().to_vec();
                if !same(&metadata, &fs::symlink_metadata(&path)?) {
                    return Err(Error::Changed(path));
                }
                pending.push(Pending {
                    path: relative,
                    mode,
                    payload: PendingPayload::Symlink(target),
                });
            } else if kind.is_dir() {
                pending.push(Pending {
                    path: relative.clone(),
                    mode,
                    payload: PendingPayload::Directory,
                });
                walk(&path, &relative, exclusions, pending, special)?;
                if !same(&metadata, &fs::symlink_metadata(&path)?) {
                    return Err(Error::Changed(path));
                }
            } else if kind.is_file() {
                let content = fs::read(&path)?;
                if !same(&metadata, &fs::symlink_metadata(&path)?) {
                    return Err(Error::Changed(path));
                }
                pending.push(Pending {
                    path: relative,
                    mode,
                    payload: PendingPayload::File(content),
                });
            } else {
                special.push(relative);
            }
        }
        if !same(&before, &fs::symlink_metadata(dir)?) {
            return Err(Error::Changed(dir.to_path_buf()));
        }
        Ok(())
    }
    /// Capture an L0 snapshot. Caller supplies all additional exclusions, including any
    /// in-root CARGO_TARGET_DIR, as raw relative paths. Default root exclusions are recorded.
    pub fn capture(root: &Path, extra_exclusions: &[Vec<u8>]) -> Result<Capture, Error> {
        let root_meta = fs::symlink_metadata(root)?;
        if !root_meta.is_dir() {
            return Err(Error::UnsupportedRoot);
        }
        let mut exclusions = vec![b".git".to_vec(), b"target".to_vec()];
        for e in extra_exclusions {
            if !valid(e) {
                return Err(Error::InvalidExclusion);
            }
            exclusions.push(e.clone());
        }
        exclusions.sort();
        exclusions.dedup();
        let mut pending = Vec::new();
        let mut special = Vec::new();
        walk(root, &[], &exclusions, &mut pending, &mut special)?;
        pending.sort_by(|a, b| a.path.cmp(&b.path));
        special.sort();
        let mut folded = BTreeMap::new();
        for entry in &pending {
            let key: Vec<u8> = entry.path.iter().map(u8::to_ascii_lowercase).collect();
            if let Some(previous) = folded.insert(key, entry.path.clone()) {
                return Err(Error::Collision(previous, entry.path.clone()));
            }
        }
        let mut blobs = BTreeSet::new();
        for e in &pending {
            if let PendingPayload::File(data) = &e.payload {
                let hash: [u8; 32] = Sha256::digest(data).into();
                blobs.insert((hash, data.clone()));
            }
        }
        let blobs: Vec<_> = blobs.into_iter().collect();
        let indexes: BTreeMap<_, _> = blobs
            .iter()
            .enumerate()
            .map(|(i, pair)| (pair.clone(), i as u64))
            .collect();
        let mut entries = Vec::new();
        for e in pending {
            let payload = match e.payload {
                PendingPayload::Directory => Payload::Directory,
                PendingPayload::Symlink(target) => Payload::Symlink(target),
                PendingPayload::File(data) => {
                    let hash: [u8; 32] = Sha256::digest(&data).into();
                    let content_ref = indexes[&(hash, data)];
                    Payload::File {
                        level: 0,
                        edition: 0,
                        content_ref,
                        content_hash: hash,
                    }
                }
            };
            entries.push(Entry {
                path: e.path,
                mode: e.mode,
                payload,
            });
        }
        let tree_digest = files::tree_digest(&entries);
        Ok(Capture {
            entries,
            blobs: blobs.into_iter().map(|(_, data)| data).collect(),
            tree_digest,
            exclusions,
            special,
        })
    }
}
#[cfg(unix)]
pub use unix::{Capture, Error, capture};
