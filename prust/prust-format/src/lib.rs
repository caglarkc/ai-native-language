#![deny(clippy::unwrap_used, clippy::expect_used, clippy::indexing_slicing)]

/// Errors encountered while reading canonical unsigned LEB128 values.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum IntegerError {
    /// The input ended before a terminating byte.
    Truncated,
    /// The encoded value exceeds 64 bits or uses more than ten bytes.
    Overflow,
    /// The encoding contains a redundant leading zero group.
    NonCanonical,
}

/// Encode a u64 in its shortest unsigned LEB128 representation.
pub fn write_u64(mut value: u64, output: &mut Vec<u8>) {
    loop {
        let mut byte = (value & 0x7f) as u8;
        value >>= 7;
        if value != 0 {
            byte |= 0x80;
        }
        output.push(byte);
        if value == 0 {
            break;
        }
    }
}

/// Decode one canonical unsigned LEB128 value and return its byte length.
pub fn read_u64(input: &[u8]) -> Result<(u64, usize), IntegerError> {
    let mut value = 0u64;
    for (index, byte) in input.iter().copied().take(10).enumerate() {
        if index == 9 && byte > 1 {
            return Err(IntegerError::Overflow);
        }
        let payload = u64::from(byte & 0x7f);
        value |= payload << (index * 7);
        if byte & 0x80 == 0 {
            if index > 0 && payload == 0 {
                return Err(IntegerError::NonCanonical);
            }
            return Ok((value, index + 1));
        }
    }
    if input.len() >= 10 {
        Err(IntegerError::Overflow)
    } else {
        Err(IntegerError::Truncated)
    }
}

/// A bounded reader over an in-memory section; it never performs I/O.
#[derive(Debug)]
pub struct Reader<'a> {
    remaining: &'a [u8],
}

/// Structural errors from a bounded reader.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ReadError {
    Integer(IntegerError),
    Truncated,
    LimitExceeded,
    InvalidUtf8,
    TrailingBytes,
}

impl<'a> Reader<'a> {
    pub fn new(input: &'a [u8]) -> Self {
        Self { remaining: input }
    }

    pub fn integer(&mut self) -> Result<u64, ReadError> {
        let (value, length) = read_u64(self.remaining).map_err(ReadError::Integer)?;
        self.remaining = self.remaining.get(length..).ok_or(ReadError::Truncated)?;
        Ok(value)
    }

    /// Read length-prefixed bytes with an explicit caller-supplied resource limit.
    pub fn bytes(&mut self, limit: usize) -> Result<&'a [u8], ReadError> {
        let length = usize::try_from(self.integer()?).map_err(|_| ReadError::LimitExceeded)?;
        if length > limit {
            return Err(ReadError::LimitExceeded);
        }
        let value = self.remaining.get(..length).ok_or(ReadError::Truncated)?;
        self.remaining = self.remaining.get(length..).ok_or(ReadError::Truncated)?;
        Ok(value)
    }

    pub fn text(&mut self, limit: usize) -> Result<&'a str, ReadError> {
        std::str::from_utf8(self.bytes(limit)?).map_err(|_| ReadError::InvalidUtf8)
    }

    pub fn finish(self) -> Result<(), ReadError> {
        if self.remaining.is_empty() {
            Ok(())
        } else {
            Err(ReadError::TrailingBytes)
        }
    }
}

/// Decode a sorted, duplicate-free string pool under explicit resource limits.
pub fn read_string_pool(
    input: &[u8],
    max_strings: usize,
    max_string_bytes: usize,
) -> Result<Vec<&str>, PoolError> {
    let mut reader = Reader::new(input);
    let count = usize::try_from(reader.integer()?).map_err(|_| ReadError::LimitExceeded)?;
    if count > max_strings {
        return Err(ReadError::LimitExceeded.into());
    }
    let mut values = Vec::new();
    for _ in 0..count {
        let value = reader.text(max_string_bytes)?;
        if values
            .last()
            .is_some_and(|previous: &&str| previous.as_bytes() >= value.as_bytes())
        {
            return Err(PoolError::UnsortedOrDuplicate);
        }
        values.push(value);
    }
    reader.finish()?;
    Ok(values)
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PoolError {
    Read(ReadError),
    UnsortedOrDuplicate,
}

impl From<ReadError> for PoolError {
    fn from(error: ReadError) -> Self {
        Self::Read(error)
    }
}

#[cfg(test)]
mod tests {
    use super::{
        IntegerError, PoolError, ReadError, Reader, read_string_pool, read_u64, write_u64,
    };

    #[test]
    fn string_pool_requires_sorted_unique_values_and_limits() {
        assert_eq!(read_string_pool(&[2, 0, 1, b'a'], 2, 1), Ok(vec!["", "a"]));
        assert_eq!(
            read_string_pool(&[2, 1, b'a', 1, b'a'], 2, 1),
            Err(PoolError::UnsortedOrDuplicate)
        );
        assert_eq!(
            read_string_pool(&[1, 0], 0, 1),
            Err(PoolError::Read(ReadError::LimitExceeded))
        );
        assert_eq!(
            read_string_pool(&[0, 0], 1, 1),
            Err(PoolError::Read(ReadError::TrailingBytes))
        );
    }

    #[test]
    fn bounded_reader_rejects_bad_lengths_and_trailing_data() {
        assert_eq!(Reader::new(&[2, b'a']).bytes(8), Err(ReadError::Truncated));
        assert_eq!(
            Reader::new(&[2, b'a', b'b']).bytes(1),
            Err(ReadError::LimitExceeded)
        );
        assert_eq!(Reader::new(&[1, 0xff]).text(1), Err(ReadError::InvalidUtf8));
        assert_eq!(Reader::new(&[0]).finish(), Err(ReadError::TrailingBytes));
        let mut reader = Reader::new(&[1, b'a']);
        assert_eq!(reader.text(1), Ok("a"));
        assert_eq!(reader.finish(), Ok(()));
    }

    #[test]
    fn canonical_examples_and_boundaries() {
        for (value, bytes) in [
            (0, vec![0]),
            (127, vec![0x7f]),
            (128, vec![0x80, 1]),
            (624_485, vec![0xe5, 0x8e, 0x26]),
            (
                u64::MAX,
                vec![0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 1],
            ),
        ] {
            let mut encoded = Vec::new();
            write_u64(value, &mut encoded);
            assert_eq!(encoded, bytes);
            assert_eq!(read_u64(&encoded), Ok((value, encoded.len())));
        }
    }

    #[test]
    fn rejects_invalid_encodings() {
        assert_eq!(read_u64(&[]), Err(IntegerError::Truncated));
        assert_eq!(read_u64(&[0x80]), Err(IntegerError::Truncated));
        assert_eq!(read_u64(&[0x80, 0]), Err(IntegerError::NonCanonical));
        assert_eq!(read_u64(&[0xff; 10]), Err(IntegerError::Overflow));
        assert_eq!(
            read_u64(&[0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 2]),
            Err(IntegerError::Overflow)
        );
    }

    #[test]
    fn roundtrips_deterministic_sample() {
        let mut value = 0x0123_4567_89ab_cdef_u64;
        for _ in 0..100_000 {
            value = value.wrapping_mul(6364136223846793005).wrapping_add(1);
            let mut encoded = Vec::new();
            write_u64(value, &mut encoded);
            assert_eq!(read_u64(&encoded), Ok((value, encoded.len())));
        }
    }
}

pub mod container;

pub mod blob;

/// Encode strings in their canonical ID order, rejecting duplicates or unsorted input.
pub fn write_string_pool(values: &[&str]) -> Result<Vec<u8>, PoolError> {
    let mut output = Vec::new();
    write_u64(values.len() as u64, &mut output);
    let mut previous: Option<&[u8]> = None;
    for value in values {
        let bytes = value.as_bytes();
        if previous.is_some_and(|p| p >= bytes) {
            return Err(PoolError::UnsortedOrDuplicate);
        }
        write_u64(bytes.len() as u64, &mut output);
        output.extend_from_slice(bytes);
        previous = Some(bytes);
    }
    Ok(output)
}

#[cfg(test)]
mod pool_writer_tests {
    use super::{PoolError, read_string_pool, write_string_pool};
    #[test]
    fn pool_write_roundtrip_and_order() {
        let strings = ["", "a", "é"];
        let bytes = write_string_pool(&strings).unwrap_or_else(|e| panic!("{e:?}"));
        assert_eq!(read_string_pool(&bytes, 3, 2), Ok(strings.to_vec()));
        assert_eq!(
            write_string_pool(&["b", "a"]),
            Err(PoolError::UnsortedOrDuplicate)
        );
        assert_eq!(
            write_string_pool(&["a", "a"]),
            Err(PoolError::UnsortedOrDuplicate)
        );
    }
}

pub mod files;

pub mod syntax;

pub mod package;

#[cfg(test)]
mod property_tests {
    use super::{read_string_pool, read_u64, write_string_pool, write_u64};
    use proptest::prelude::*;
    proptest! {
        #[test]
        fn integer_roundtrip(value in any::<u64>()) {
            let mut encoded = Vec::new();
            write_u64(value, &mut encoded);
            prop_assert_eq!(read_u64(&encoded), Ok((value, encoded.len())));
        }
        #[test]
        fn sorted_string_pools_roundtrip(mut values in prop::collection::vec("[a-z]{0,16}", 0..40)) {
            values.sort(); values.dedup();
            let refs: Vec<&str> = values.iter().map(String::as_str).collect();
            let encoded = write_string_pool(&refs).map_err(|e| TestCaseError::fail(format!("{e:?}")))?;
            prop_assert_eq!(read_string_pool(&encoded, 40, 16), Ok(refs));
        }
    }
}

pub mod struct_index;

pub mod project_model;

pub mod import_report;

pub mod semantic_wire;

pub mod scopes;
