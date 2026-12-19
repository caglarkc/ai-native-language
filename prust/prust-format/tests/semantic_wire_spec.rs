use prust_format::{
    files::{Entry, Payload},
    scopes,
    semantic_wire::{self, Context},
    syntax::{Chunk, Record},
    write_u64,
};
use std::collections::BTreeSet;

fn pack(rows: &[Vec<u64>]) -> Vec<u8> {
    let mut out = Vec::new();
    write_u64(rows.len() as u64, &mut out);
    for row in rows {
        let mut record = Vec::new();
        for value in row {
            write_u64(*value, &mut record);
        }
        write_u64(record.len() as u64, &mut out);
        out.extend(record);
    }
    out
}

#[test]
fn semantic_boundaries_and_scope_links() {
    let files = [Entry {
        path: b"a".to_vec(),
        mode: 0,
        payload: Payload::File {
            level: 1,
            edition: 3,
            content_ref: 0,
            content_hash: [0; 32],
        },
    }];
    let chunks = [Chunk {
        file: 0,
        records: vec![Record::Token {
            kind: 118,
            string: 0,
        }],
    }];
    let context = Context {
        files: &files,
        strings: &["abc"],
        cst: &[],
        tokens: &chunks,
        contexts: 1,
        max_records: 10,
        max_bytes: 100,
    };
    let base = vec![0, 42, 38, 0, 0, 1, 1, 0, 2, 2, 31, 1];
    assert!(semantic_wire::symbols(&pack(std::slice::from_ref(&base)), &context).is_ok());
    for (index, value) in [(0, 1), (2, 39), (3, 1), (8, 3), (9, 3), (10, 32), (11, 3)] {
        let mut row = base.clone();
        row[index] = value;
        assert!(
            semantic_wire::symbols(&pack(&[row]), &context).is_err(),
            "field {index}"
        );
    }
    assert!(semantic_wire::symbols(&pack(&[base.clone(), base]), &context).is_err());
    let ids: BTreeSet<_> = [(0, 42)].into_iter().collect();
    let valid = vec![0, 0, 0, 0, 3, 0, 42, 16, 15];
    assert!(
        semantic_wire::occurrences(&pack(std::slice::from_ref(&valid)), &context, &ids).is_ok()
    );
    for (index, value) in [
        (0, 1),
        (2, 1),
        (3, 4),
        (4, 4),
        (5, 2),
        (6, 43),
        (7, 17),
        (8, 16),
    ] {
        let mut row = valid.clone();
        row[index] = value;
        assert!(
            semantic_wire::occurrences(&pack(&[row]), &context, &ids).is_err(),
            "field {index}"
        );
    }
    assert!(semantic_wire::occurrences(&pack(&[valid.clone(), valid]), &context, &ids).is_err());
    let symbol = pack(&[vec![0, 42, 3, 0, 0, 0, 0, 1, 0, 0, 0, 1]]);
    let contents = [(0, b"abc".to_vec())];
    let scope = vec![0, 0, 0, 0, 0, 3, 0, 1, 42, 0];
    assert_eq!(
        scopes::validate(
            &pack(std::slice::from_ref(&scope)),
            &symbol,
            &context,
            &contents
        ),
        Ok(())
    );
    for (index, value) in [
        (0, 1),
        (1, 1),
        (2, 1),
        (3, 1),
        (4, 4),
        (5, 4),
        (6, 7),
        (8, 43),
    ] {
        let mut row = scope.clone();
        row[index] = value;
        assert!(
            scopes::validate(&pack(&[row]), &symbol, &context, &contents).is_err(),
            "field {index}"
        );
    }
}
