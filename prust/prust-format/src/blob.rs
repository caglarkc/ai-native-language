//! Canonical in-memory BLOB_STORE encoding and validation.
use crate::{ReadError, Reader, write_u64};
use sha2::{Digest, Sha256};

pub const CHUNK_SIZE: usize = 1_048_576;

#[derive(Clone, Copy, Debug)]
pub struct Limits {
    pub blobs: usize,
    pub total_bytes: usize,
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Error {
    Read(ReadError),
    LimitExceeded,
    ChunkCount,
    ChunkLength,
    ChunkHash,
    BlobHash,
    Order,
}
impl From<ReadError> for Error {
    fn from(value: ReadError) -> Self {
        Self::Read(value)
    }
}
fn digest(bytes: &[u8]) -> [u8; 32] {
    Sha256::digest(bytes).into()
}
fn read_hash(r: &mut Reader<'_>) -> Result<[u8; 32], Error> {
    let bytes = r.remaining.get(..32).ok_or(ReadError::Truncated)?;
    r.remaining = r.remaining.get(32..).ok_or(ReadError::Truncated)?;
    bytes
        .try_into()
        .map_err(|_| Error::Read(ReadError::Truncated))
}
fn size(n: u64) -> Result<usize, Error> {
    usize::try_from(n).map_err(|_| Error::LimitExceeded)
}
fn chunks(n: usize) -> usize {
    n.div_ceil(CHUNK_SIZE)
}

/// Decode and verify chunk and whole-blob hashes, canonical order, and limits.
pub fn read(input: &[u8], limits: Limits) -> Result<Vec<Vec<u8>>, Error> {
    let mut r = Reader::new(input);
    let count = size(r.integer()?)?;
    if count > limits.blobs {
        return Err(Error::LimitExceeded);
    }
    let mut blobs: Vec<Vec<u8>> = Vec::new();
    let mut total = 0usize;
    let mut previous_hash: Option<[u8; 32]> = None;
    for _ in 0..count {
        let expected = read_hash(&mut r)?;
        let length = size(r.integer()?)?;
        total = total.checked_add(length).ok_or(Error::LimitExceeded)?;
        if total > limits.total_bytes {
            return Err(Error::LimitExceeded);
        }
        let chunk_count = size(r.integer()?)?;
        if chunk_count != chunks(length) {
            return Err(Error::ChunkCount);
        }
        let mut data = Vec::new();
        data.try_reserve_exact(length)
            .map_err(|_| Error::LimitExceeded)?;
        for index in 0..chunk_count {
            let expected_chunk = read_hash(&mut r)?;
            let chunk = r.bytes(CHUNK_SIZE)?;
            let expected_len = if index + 1 == chunk_count {
                length - index * CHUNK_SIZE
            } else {
                CHUNK_SIZE
            };
            if chunk.len() != expected_len {
                return Err(Error::ChunkLength);
            }
            if digest(chunk) != expected_chunk {
                return Err(Error::ChunkHash);
            }
            data.extend_from_slice(chunk);
        }
        if digest(&data) != expected {
            return Err(Error::BlobHash);
        }
        if let Some(previous) = previous_hash {
            if previous > expected
                || (previous == expected && blobs.last().is_some_and(|b| b >= &data))
            {
                return Err(Error::Order);
            }
        }
        previous_hash = Some(expected);
        blobs.push(data);
    }
    r.finish()?;
    Ok(blobs)
}
/// Encode blobs already in canonical (SHA-256, data) order without duplicates.
pub fn write(blobs: &[&[u8]], limits: Limits) -> Result<Vec<u8>, Error> {
    if blobs.len() > limits.blobs {
        return Err(Error::LimitExceeded);
    }
    let mut output = Vec::new();
    write_u64(blobs.len() as u64, &mut output);
    let mut total = 0usize;
    let mut previous: Option<([u8; 32], &[u8])> = None;
    for data in blobs {
        total = total.checked_add(data.len()).ok_or(Error::LimitExceeded)?;
        if total > limits.total_bytes {
            return Err(Error::LimitExceeded);
        }
        let hash = digest(data);
        if previous.is_some_and(|(h, d)| (h, d) >= (hash, *data)) {
            return Err(Error::Order);
        }
        output.extend_from_slice(&hash);
        write_u64(data.len() as u64, &mut output);
        write_u64(chunks(data.len()) as u64, &mut output);
        for chunk in data.chunks(CHUNK_SIZE) {
            output.extend_from_slice(&digest(chunk));
            write_u64(chunk.len() as u64, &mut output);
            output.extend_from_slice(chunk);
        }
        previous = Some((hash, data));
    }
    Ok(output)
}

#[cfg(test)]
mod tests {
    use super::{CHUNK_SIZE, Error, Limits, digest, read, write};
    const LIMITS: Limits = Limits {
        blobs: 8,
        total_bytes: 4 * CHUNK_SIZE,
    };
    #[test]
    fn roundtrip_empty_and_chunk_boundaries() {
        for n in [
            0,
            1,
            CHUNK_SIZE - 1,
            CHUNK_SIZE,
            CHUNK_SIZE + 1,
            2 * CHUNK_SIZE,
        ] {
            let bytes = vec![42; n];
            let encoded = write(&[&bytes], LIMITS).unwrap_or_else(|e| panic!("{e:?}"));
            assert_eq!(read(&encoded, LIMITS), Ok(vec![bytes]));
        }
    }
    #[test]
    fn rejects_corruption_count_length_order_and_limits() {
        let encoded = write(&[b"abc"], LIMITS).unwrap_or_else(|e| panic!("{e:?}"));
        let mut corrupted = encoded.clone();
        if let Some(last) = corrupted.last_mut() {
            *last ^= 1;
        }
        assert_eq!(read(&corrupted, LIMITS), Err(Error::ChunkHash));
        let mut wrong_blob_hash = encoded.clone();
        if let Some(first_hash_byte) = wrong_blob_hash.get_mut(1) {
            *first_hash_byte ^= 1;
        }
        assert_eq!(read(&wrong_blob_hash, LIMITS), Err(Error::BlobHash));
        let mut wrong_count = encoded.clone();
        if let Some(count) = wrong_count.get_mut(34) {
            *count = 0;
        }
        assert_eq!(read(&wrong_count, LIMITS), Err(Error::ChunkCount));
        let mut wrong_len = encoded.clone();
        if let Some(len) = wrong_len.get_mut(67) {
            *len = 2;
        }
        assert_eq!(read(&wrong_len, LIMITS), Err(Error::ChunkLength));
        assert_eq!(write(&[b"a", b"a"], LIMITS), Err(Error::Order));
        assert_eq!(
            write(
                &[b"abc"],
                Limits {
                    blobs: 1,
                    total_bytes: 2
                }
            ),
            Err(Error::LimitExceeded)
        );
        assert_eq!(
            read(
                &encoded,
                Limits {
                    blobs: 0,
                    total_bytes: 100
                }
            ),
            Err(Error::LimitExceeded)
        );
        let a = b"a".as_slice();
        let b = b"b".as_slice();
        let sorted = if digest(a) < digest(b) {
            [a, b]
        } else {
            [b, a]
        };
        let packed = write(&sorted, LIMITS).unwrap_or_else(|e| panic!("{e:?}"));
        assert_eq!(
            read(&packed, LIMITS),
            Ok(sorted.iter().map(|x| x.to_vec()).collect())
        );
        assert_eq!(
            write(
                &[
                    sorted.last().copied().unwrap_or_default(),
                    sorted.first().copied().unwrap_or_default()
                ],
                LIMITS
            ),
            Err(Error::Order)
        );
    }
}
