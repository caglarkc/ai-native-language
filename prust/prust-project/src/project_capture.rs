//! Stacked DN-30 preparation; integration must expose this module and add codec dependencies.
//! The caller-supplied root is a trusted anchor, canonicalized and identity-checked.
//! Descendants are opened relative to descriptors without following symlinks.
//! Detected concurrent changes fail; this is not an atomic filesystem snapshot.

#[cfg(unix)]
mod unix {
    use prust_format::files::{self, Entry, Payload};
    use sha2::{Digest, Sha256};
    use std::{
        collections::{BTreeMap, BTreeSet},
        ffi::OsStr,
        fs::File,
        io::{self, Read},
        os::unix::{ffi::OsStrExt, fs::MetadataExt},
        path::{Component, Path, PathBuf},
    };

    use rustix::fs::{self, AtFlags, Dir, FileType, Mode, OFlags, Stat};

    #[derive(Clone, Copy)]
    pub struct Limits {
        pub max_depth: usize,
        pub max_entries: usize,
        pub max_total_bytes: usize,
        pub max_file_bytes: usize,
    }
    #[derive(Debug)]
    pub enum Error {
        Io(io::Error),
        System(rustix::io::Errno),
        Limit,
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
    impl From<rustix::io::Errno> for Error {
        fn from(e: rustix::io::Errno) -> Self {
            Self::System(e)
        }
    }
    #[derive(Debug)]
    pub struct Capture {
        pub entries: Vec<Entry>,
        pub blobs: Vec<Vec<u8>>,
        pub tree_digest: [u8; 32],
        pub exclusions: Vec<Vec<u8>>,
        pub special: Vec<Vec<u8>>,
        pub collisions: Vec<(Vec<u8>, Vec<u8>)>,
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
    fn same(a: &Stat, b: &Stat) -> bool {
        a.st_dev == b.st_dev
            && a.st_ino == b.st_ino
            && a.st_mode == b.st_mode
            && a.st_size == b.st_size
            && a.st_mtime == b.st_mtime
            && a.st_mtime_nsec == b.st_mtime_nsec
            && a.st_ctime == b.st_ctime
            && a.st_ctime_nsec == b.st_ctime_nsec
    }
    fn join(parent: &[u8], name: &OsStr) -> Vec<u8> {
        let mut path = parent.to_vec();
        if !path.is_empty() {
            path.push(b'/');
        }
        path.extend_from_slice(name.as_bytes());
        path
    }
    struct Frame {
        fd: std::os::fd::OwnedFd,
        dir: Dir,
        prefix: Vec<u8>,
        before: Stat,
    }
    fn walk(
        root: &Path,
        exclusions: &[Vec<u8>],
        pending: &mut Vec<Pending>,
        special: &mut Vec<Vec<u8>>,
        limits: Limits,
    ) -> Result<(), Error> {
        let anchor = std::fs::canonicalize(root)?;
        let expected = std::fs::metadata(root)?;
        let flags = OFlags::RDONLY | OFlags::DIRECTORY | OFlags::NOFOLLOW | OFlags::CLOEXEC;
        let mut fd = fs::open(
            if anchor.is_absolute() {
                Path::new("/")
            } else {
                Path::new(".")
            },
            flags,
            Mode::empty(),
        )?;
        for component in anchor.components() {
            match component {
                Component::RootDir | Component::CurDir => {}
                Component::Normal(name) => {
                    fd = fs::openat(&fd, name, flags, Mode::empty())?;
                }
                _ => return Err(Error::UnsupportedRoot),
            }
        }
        let before = fs::fstat(&fd)?;
        let after = std::fs::metadata(root)?;
        if u128::from(expected.dev()) != before.st_dev as u128
            || u128::from(expected.ino()) != before.st_ino as u128
            || u128::from(after.dev()) != before.st_dev as u128
            || u128::from(after.ino()) != before.st_ino as u128
            || std::fs::canonicalize(root)? != anchor
        {
            return Err(Error::Changed(root.to_path_buf()));
        }
        let dir = Dir::read_from(&fd)?;
        let mut stack = vec![Frame {
            fd,
            dir,
            prefix: Vec::new(),
            before,
        }];
        let mut entries = 0usize;
        let mut total = 0usize;
        while !stack.is_empty() {
            let depth = stack.len();
            let Some(frame) = stack.last_mut() else { break };
            let Some(child) = frame.dir.read() else {
                if !same(&frame.before, &fs::fstat(&frame.fd)?) {
                    return Err(Error::Changed(root.to_path_buf()));
                }
                let completed = stack.pop().ok_or(Error::Limit)?;
                if let Some(parent) = stack.last() {
                    let name = completed
                        .prefix
                        .rsplit(|b| *b == b'/')
                        .next()
                        .ok_or(Error::Limit)?;
                    let current = fs::statat(
                        &parent.fd,
                        OsStr::from_bytes(name),
                        AtFlags::SYMLINK_NOFOLLOW,
                    )?;
                    if !same(&completed.before, &current) {
                        return Err(Error::Changed(root.to_path_buf()));
                    }
                }
                continue;
            };
            let child = child?;
            let name = child.file_name();
            let name_bytes = name.to_bytes();
            if name_bytes == b"." || name_bytes == b".." {
                continue;
            }
            entries = entries.checked_add(1).ok_or(Error::Limit)?;
            if entries > limits.max_entries {
                return Err(Error::Limit);
            }
            let relative = join(&frame.prefix, OsStr::from_bytes(name_bytes));
            total = total.checked_add(relative.len()).ok_or(Error::Limit)?;
            if total > limits.max_total_bytes {
                return Err(Error::Limit);
            }
            let metadata = fs::statat(&frame.fd, name, AtFlags::SYMLINK_NOFOLLOW)?;
            let kind = FileType::from_raw_mode(metadata.st_mode);
            let default_dir = frame.prefix.is_empty()
                && kind.is_dir()
                && (name_bytes == b".git" || name_bytes == b"target");
            if default_dir || excluded(&relative, exclusions) {
                continue;
            }
            let mode = u64::from(metadata.st_mode & 0o7777);
            if kind.is_symlink() {
                let remaining = limits
                    .max_total_bytes
                    .checked_sub(total)
                    .ok_or(Error::Limit)?;
                let ceiling = remaining.checked_add(1).ok_or(Error::Limit)?;
                let mut size = ceiling.min(128);
                let mut target = Vec::new();
                loop {
                    target
                        .try_reserve_exact(size.saturating_sub(target.len()))
                        .map_err(|_| Error::Limit)?;
                    target.resize(size, 0);
                    let used = fs::readlinkat_raw(&frame.fd, name, target.as_mut_slice())?;
                    if used < size {
                        target.truncate(used);
                        break;
                    }
                    if size == ceiling {
                        return Err(Error::Limit);
                    }
                    size = size.saturating_mul(2).min(ceiling);
                }
                if !same(
                    &metadata,
                    &fs::statat(&frame.fd, name, AtFlags::SYMLINK_NOFOLLOW)?,
                ) {
                    return Err(Error::Changed(root.to_path_buf()));
                }
                total = total.checked_add(target.len()).ok_or(Error::Limit)?;
                if total > limits.max_total_bytes {
                    return Err(Error::Limit);
                }
                pending.push(Pending {
                    path: relative,
                    mode,
                    payload: PendingPayload::Symlink(target),
                });
            } else if kind.is_dir() {
                if depth > limits.max_depth {
                    return Err(Error::Limit);
                }
                let fd = fs::openat(
                    &frame.fd,
                    name,
                    OFlags::RDONLY | OFlags::DIRECTORY | OFlags::NOFOLLOW | OFlags::CLOEXEC,
                    Mode::empty(),
                )?;
                if !same(&metadata, &fs::fstat(&fd)?) {
                    return Err(Error::Changed(root.to_path_buf()));
                }
                let dir = Dir::read_from(&fd)?;
                pending.push(Pending {
                    path: relative.clone(),
                    mode,
                    payload: PendingPayload::Directory,
                });
                stack.push(Frame {
                    fd,
                    dir,
                    prefix: relative,
                    before: metadata,
                });
            } else if kind.is_file() {
                let fd = fs::openat(
                    &frame.fd,
                    name,
                    OFlags::RDONLY | OFlags::NOFOLLOW | OFlags::CLOEXEC | OFlags::NONBLOCK,
                    Mode::empty(),
                )?;
                if !same(&metadata, &fs::fstat(&fd)?) {
                    return Err(Error::Changed(root.to_path_buf()));
                }
                let file = File::from(fd);
                let cap = limits
                    .max_file_bytes
                    .min(limits.max_total_bytes.saturating_sub(total));
                let max = u64::try_from(cap)
                    .map_err(|_| Error::Limit)?
                    .checked_add(1)
                    .ok_or(Error::Limit)?;
                let mut content = Vec::new();
                (&file).take(max).read_to_end(&mut content)?;
                if content.len() > cap {
                    return Err(Error::Limit);
                }
                if !same(&metadata, &fs::fstat(&file)?)
                    || !same(
                        &metadata,
                        &fs::statat(&frame.fd, name, AtFlags::SYMLINK_NOFOLLOW)?,
                    )
                {
                    return Err(Error::Changed(root.to_path_buf()));
                }
                total = total.checked_add(content.len()).ok_or(Error::Limit)?;
                pending.push(Pending {
                    path: relative,
                    mode,
                    payload: PendingPayload::File(content),
                });
            } else {
                special.push(relative);
            }
        }
        let final_metadata = std::fs::metadata(root)?;
        if final_metadata.dev() != expected.dev()
            || final_metadata.ino() != expected.ino()
            || std::fs::canonicalize(root)? != anchor
        {
            return Err(Error::Changed(root.to_path_buf()));
        }
        Ok(())
    }
    /// Capture an L0 snapshot. Caller supplies all additional exclusions, including any
    /// in-root CARGO_TARGET_DIR, as raw relative paths. Default root exclusions are recorded.
    pub fn capture(
        root: &Path,
        extra_exclusions: &[Vec<u8>],
        limits: Limits,
    ) -> Result<Capture, Error> {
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
        walk(root, extra_exclusions, &mut pending, &mut special, limits)?;
        for name in [b".git".as_slice(), b"target".as_slice()] {
            if !extra_exclusions.iter().any(|e| e == name) && pending.iter().any(|e| e.path == name)
            {
                exclusions.retain(|e| e != name);
            }
        }
        pending.sort_by(|a, b| a.path.cmp(&b.path));
        special.sort();
        let mut folded: BTreeMap<Vec<u8>, Vec<Vec<u8>>> = BTreeMap::new();
        let mut collisions = Vec::new();
        for entry in &pending {
            let key: Vec<u8> = entry.path.iter().map(u8::to_ascii_lowercase).collect();
            let previous = folded.entry(key).or_default();
            for old in previous.iter() {
                if collisions.len() >= limits.max_entries {
                    return Err(Error::Limit);
                }
                collisions.push((old.clone(), entry.path.clone()));
            }
            previous.push(entry.path.clone());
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
                    let content_ref = *indexes.get(&(hash, data)).ok_or(Error::Limit)?;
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
            collisions,
        })
    }
}
#[cfg(unix)]
pub use unix::{Capture, Error, Limits, capture};

#[cfg(not(unix))]
#[derive(Clone, Copy)]
pub struct Limits {
    pub max_depth: usize,
    pub max_entries: usize,
    pub max_total_bytes: usize,
    pub max_file_bytes: usize,
}
#[cfg(not(unix))]
#[derive(Debug)]
pub enum Error {
    UnsupportedPlatform,
}
#[cfg(not(unix))]
pub struct Capture;
#[cfg(not(unix))]
pub fn capture(_: &std::path::Path, _: &[Vec<u8>], _: Limits) -> Result<Capture, Error> {
    Err(Error::UnsupportedPlatform)
}

#[cfg(all(test, unix))]
mod tests {
    use super::{Limits, capture};
    use std::{fs, os::unix::fs::symlink};

    #[test]
    fn captures_files_directories_and_symlinks() -> Result<(), Box<dyn std::error::Error>> {
        let root = std::fs::canonicalize(std::env::temp_dir())?
            .join(format!("prust-capture-{}", std::process::id()));
        fs::create_dir(&root)?;
        fs::create_dir(root.join("empty"))?;
        fs::write(root.join("a"), b"hello")?;
        symlink("a", root.join("link"))?;
        let result = capture(
            &root,
            &[],
            Limits {
                max_depth: 8,
                max_entries: 100,
                max_total_bytes: 1024,
                max_file_bytes: 512,
            },
        );
        fs::remove_dir_all(&root)?;
        let captured = result.map_err(|e| format!("{e:?}"))?;
        assert_eq!(captured.entries.len(), 3);
        assert_eq!(captured.blobs, vec![b"hello".to_vec()]);
        Ok(())
    }
    #[test]
    fn symlink_target_respects_remaining_budget() -> Result<(), Box<dyn std::error::Error>> {
        use prust_format::files::Payload;
        use std::{ffi::OsStr, os::unix::ffi::OsStrExt};
        let root = fs::canonicalize(std::env::temp_dir())?
            .join(format!("prust-capture-link-{}", std::process::id()));
        fs::create_dir(&root)?;
        let raw = b"a\xffbc";
        symlink(OsStr::from_bytes(raw), root.join("link"))?;
        let limits = |max_total_bytes| Limits {
            max_depth: 4,
            max_entries: 10,
            max_total_bytes,
            max_file_bytes: 100,
        };
        let exact = capture(&root, &[], limits(8));
        let over = capture(&root, &[], limits(7));
        fs::remove_dir_all(&root)?;
        let exact = exact.map_err(|e| format!("{e:?}"))?;
        let entry = exact.entries.first().ok_or("missing link")?;
        assert!(matches!(&entry.payload, Payload::Symlink(value) if value == raw));
        assert!(matches!(over, Err(super::Error::Limit)));
        Ok(())
    }
}
