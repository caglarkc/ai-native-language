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

#[cfg(test)]
mod tests {
    use super::{IntegerError, read_u64, write_u64};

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
