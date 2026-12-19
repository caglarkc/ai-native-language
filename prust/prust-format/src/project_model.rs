//! PROJECT_MODEL wire records and source-key validation.
use crate::{
    ReadError, Reader,
    files::{Entry, Payload},
};
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Error {
    Read(ReadError),
    Limit,
    Tag,
    Order,
    Reference,
    Enum,
    Span,
}
impl From<ReadError> for Error {
    fn from(e: ReadError) -> Self {
        Self::Read(e)
    }
}
fn get<T>(items: &[T], id: u64) -> Result<&T, Error> {
    items
        .get(usize::try_from(id).map_err(|_| Error::Reference)?)
        .ok_or(Error::Reference)
}
fn string<'a>(strings: &[&'a str], id: u64) -> Result<&'a [u8], Error> {
    Ok(get(strings, id)?.as_bytes())
}
fn file(files: &[Entry], id: u64, normal: bool) -> Result<&Entry, Error> {
    let f = get(files, id)?;
    if normal && !matches!(f.payload, Payload::File { .. }) {
        return Err(Error::Reference);
    }
    Ok(f)
}
fn number(n: u64) -> Vec<u8> {
    n.to_be_bytes().to_vec()
}
fn span(
    r: &mut Reader<'_>,
    file_id: u64,
    contents: &[(usize, Vec<u8>)],
) -> Result<(u64, u64), Error> {
    let start = r.integer()?;
    let end = r.integer()?;
    let id = usize::try_from(file_id).map_err(|_| Error::Reference)?;
    let len = contents
        .iter()
        .find(|(i, _)| *i == id)
        .map(|(_, b)| b.len())
        .ok_or(Error::Reference)?;
    if start > end || end > len as u64 {
        return Err(Error::Span);
    }
    Ok((start, end))
}
/// Validate record shapes, references and source-key ordering. No Cargo analysis is run.
pub fn validate(
    data: &[u8],
    files: &[Entry],
    strings: &[&str],
    contents: &[(usize, Vec<u8>)],
    max_records: usize,
    max_bytes: usize,
) -> Result<(), Error> {
    let mut r = Reader::new(data);
    let count = usize::try_from(r.integer()?).map_err(|_| Error::Limit)?;
    if count > max_records {
        return Err(Error::Limit);
    }
    let mut ids = [0u64; 6];
    let mut previous = None;
    let mut last_key: Option<Vec<Vec<u8>>> = None;
    let mut packages: Vec<Vec<u8>> = Vec::new();
    let mut targets: Vec<Vec<Vec<u8>>> = Vec::new();
    for _ in 0..count {
        let mut rec = Reader::new(r.bytes(max_bytes)?);
        let tag = rec.integer()?;
        let id = rec.integer()?;
        let index = usize::try_from(tag).map_err(|_| Error::Tag)?;
        let next = ids.get_mut(index).ok_or(Error::Tag)?;
        if id != *next {
            return Err(Error::Order);
        }
        *next = next.checked_add(1).ok_or(Error::Limit)?;
        if previous.is_some_and(|p| p > tag) {
            return Err(Error::Order);
        }
        if previous != Some(tag) {
            last_key = None;
        }
        previous = Some(tag);
        let key = match tag {
            0 => {
                let name = rec.integer()?;
                let version = rec.integer()?;
                let manifest = rec.integer()?;
                let edition = rec.integer()?;
                string(strings, name)?;
                string(strings, version)?;
                if edition > 4 {
                    return Err(Error::Enum);
                }
                let path = file(files, manifest, true)?.path.clone();
                packages.push(path.clone());
                vec![path]
            }
            1 => {
                let package = rec.integer()?;
                let kind = rec.integer()?;
                let name = rec.integer()?;
                let root = rec.integer()?;
                let edition = rec.integer()?;
                if kind > 5 || edition > 4 {
                    return Err(Error::Enum);
                }
                let key = vec![
                    get(&packages, package)?.clone(),
                    number(kind),
                    string(strings, name)?.to_vec(),
                    file(files, root, true)?.path.clone(),
                ];
                targets.push(key.clone());
                key
            }
            2 => {
                let package = rec.integer()?;
                let name = rec.integer()?;
                let n = usize::try_from(rec.integer()?).map_err(|_| Error::Limit)?;
                if n > max_records {
                    return Err(Error::Limit);
                }
                let mut previous_member: Option<&[u8]> = None;
                for _ in 0..n {
                    let value = string(strings, rec.integer()?)?;
                    if previous_member.is_some_and(|p| p >= value) {
                        return Err(Error::Order);
                    }
                    previous_member = Some(value);
                }
                vec![
                    get(&packages, package)?.clone(),
                    string(strings, name)?.to_vec(),
                ]
            }
            3 => {
                let package = rec.integer()?;
                let name = rec.integer()?;
                let target = rec.integer()?;
                let path = rec.integer()?;
                if target != 0 {
                    get(&packages, target - 1)?;
                }
                vec![
                    get(&packages, package)?.clone(),
                    string(strings, name)?.to_vec(),
                    string(strings, path)?.to_vec(),
                ]
            }
            4 => {
                let f = rec.integer()?;
                let target = rec.integer()?;
                let path = rec.integer()?;
                let mut key = vec![file(files, f, false)?.path.clone()];
                key.extend(get(&targets, target)?.clone());
                key.push(string(strings, path)?.to_vec());
                key
            }
            5 => {
                let f = rec.integer()?;
                let (start, end) = span(&mut rec, f, contents)?;
                let kind = rec.integer()?;
                let target = rec.integer()?;
                let raw = rec.integer()?;
                if kind > 5 {
                    return Err(Error::Enum);
                }
                if target != 0 {
                    file(files, target - 1, false)?;
                }
                vec![
                    file(files, f, true)?.path.clone(),
                    number(start),
                    number(end),
                    number(kind),
                    string(strings, raw)?.to_vec(),
                ]
            }
            _ => return Err(Error::Tag),
        };
        rec.finish()?;
        if last_key.as_ref().is_some_and(|p| p >= &key) {
            return Err(Error::Order);
        }
        last_key = Some(key);
    }
    r.finish()?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::{Error, validate};
    use crate::{
        files::{Entry, Payload},
        write_u64,
    };
    fn section(records: &[Vec<u64>]) -> Vec<u8> {
        let mut out = Vec::new();
        write_u64(records.len() as u64, &mut out);
        for fields in records {
            let mut record = Vec::new();
            for value in fields {
                write_u64(*value, &mut record);
            }
            write_u64(record.len() as u64, &mut out);
            out.extend(record);
        }
        out
    }
    fn fixtures() -> (Vec<Entry>, Vec<(usize, Vec<u8>)>) {
        (
            vec![Entry {
                path: b"Cargo.toml".to_vec(),
                mode: 0,
                payload: Payload::File {
                    level: 0,
                    edition: 0,
                    content_ref: 0,
                    content_hash: [0; 32],
                },
            }],
            vec![(0, b"abc".to_vec())],
        )
    }
    #[test]
    fn valid_all_tags_and_negative_fields() {
        let (files, contents) = fixtures();
        let strings = ["a"];
        let records = vec![
            vec![0, 0, 0, 0, 0, 1],
            vec![1, 0, 0, 0, 0, 0, 1],
            vec![2, 0, 0, 0, 1, 0],
            vec![3, 0, 0, 0, 1, 0],
            vec![4, 0, 0, 0, 0],
            vec![5, 0, 0, 0, 3, 0, 1, 0],
        ];
        assert_eq!(
            validate(&section(&records), &files, &strings, &contents, 20, 100),
            Ok(())
        );
        assert_eq!(
            validate(
                &section(&[vec![0, 1, 0, 0, 0, 1]]),
                &files,
                &strings,
                &contents,
                20,
                100
            ),
            Err(Error::Order)
        );
        assert_eq!(
            validate(
                &section(&[vec![0, 0, 0, 0, 0, 5]]),
                &files,
                &strings,
                &contents,
                20,
                100
            ),
            Err(Error::Enum)
        );
        assert_eq!(
            validate(
                &section(&[vec![0, 0, 1, 0, 0, 1]]),
                &files,
                &strings,
                &contents,
                20,
                100
            ),
            Err(Error::Reference)
        );
        assert!(validate(&[1, 0], &files, &strings, &contents, 20, 100).is_err());
    }
}
