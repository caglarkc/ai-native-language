use prust_format::{
    files::{Entry, Payload},
    scopes,
    semantic_wire::{self, Context},
    syntax::{Chunk, Record},
    write_u64,
};
use std::collections::BTreeSet;

fn pack(rows: &[Vec<u64>]) -> Vec<u8> {
    let mut result = Vec::new();
    write_u64(rows.len() as u64, &mut result);
    for row in rows {
        let mut record = Vec::new();
        for n in row {
            write_u64(*n, &mut record);
        }
        write_u64(record.len() as u64, &mut result);
        result.extend(record);
    }
    result
}
fn file(level: u64) -> Entry {
    Entry {
        path: b"a".to_vec(),
        mode: 0,
        payload: Payload::File {
            level,
            edition: 0,
            content_ref: 0,
            content_hash: [0; 32],
        },
    }
}
#[test]
fn semantic_l2_l0_definition_and_record_limits() {
    let l2 = [file(2)];
    let l0 = [file(0)];
    let chunks = [Chunk {
        file: 0,
        records: vec![
            Record::Node {
                kind: 269,
                children: 1,
            },
            Record::Token {
                kind: 118,
                string: 0,
            },
        ],
    }];
    fn context<'a>(files: &'a [Entry], chunks: &'a [Chunk]) -> Context<'a> {
        Context {
            files,
            strings: &["abc"],
            cst: chunks,
            tokens: chunks,
            contexts: 1,
            max_records: 1,
            max_bytes: 100,
        }
    }
    let absent = vec![0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 2];
    let defined = vec![0, 1, 0, 0, 0, 1, 1, 0, 0, 0, 0, 0];
    let token_definition = vec![0, 1, 0, 0, 0, 1, 2, 0, 0, 0, 0, 0];
    assert!(
        semantic_wire::symbols(&pack(std::slice::from_ref(&absent)), &context(&l2, &chunks))
            .is_ok()
    );
    assert!(
        semantic_wire::symbols(
            &pack(std::slice::from_ref(&defined)),
            &context(&l2, &chunks)
        )
        .is_ok()
    );
    assert!(semantic_wire::symbols(&pack(&[token_definition]), &context(&l2, &chunks)).is_err());
    assert!(semantic_wire::symbols(&pack(&[defined]), &context(&l0, &chunks)).is_err());
    assert_eq!(
        semantic_wire::symbols(&pack(&[absent.clone(), absent]), &context(&l2, &chunks)),
        Err(semantic_wire::Error::Limit)
    );
    let ids = BTreeSet::new();
    let row = vec![0, 0, 0, 0, 3, 1, 0, 0, 0];
    assert!(
        semantic_wire::occurrences(
            &pack(std::slice::from_ref(&row)),
            &context(&l2, &chunks),
            &ids
        )
        .is_ok()
    );
    assert!(semantic_wire::occurrences(&pack(&[row]), &context(&l0, &chunks), &ids).is_err());
}
#[test]
fn occurrence_reason_and_empty_span_boundaries() {
    let files = [file(1)];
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
        max_records: 2,
        max_bytes: 100,
    };
    let ids = BTreeSet::new();
    for reason in [0, 9] {
        assert!(
            semantic_wire::occurrences(
                &pack(&[vec![0, 0, 0, 1, 1, 1, reason, 0, 0]]),
                &context,
                &ids
            )
            .is_ok()
        );
    }
    for reason in [10, 11] {
        assert_eq!(
            semantic_wire::occurrences(
                &pack(&[vec![0, 0, 0, 1, 1, 1, reason, 0, 0]]),
                &context,
                &ids
            ),
            Err(semantic_wire::Error::Field)
        );
    }
}
#[test]
fn scope_limits_and_empty_span_boundaries() {
    let files = [file(0)];
    let contents = [(0, b"abc".to_vec())];
    let context = Context {
        files: &files,
        strings: &["a"],
        cst: &[],
        tokens: &[],
        contexts: 1,
        max_records: 3,
        max_bytes: 100,
    };
    let symbols = pack(&[
        vec![0, 1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0],
        vec![0, 2, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0],
        vec![0, 3, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0],
    ]);
    let valid = vec![0, 0, 0, 0, 1, 1, 0, 3, 1, 2, 3, 3, 1, 2, 1, 3, 2, 3];
    assert_eq!(
        scopes::validate(&pack(&[valid]), &symbols, &context, &contents),
        Ok(())
    );
    let too_many_members = vec![0, 0, 0, 0, 1, 1, 0, 4];
    assert_eq!(
        scopes::validate(&pack(&[too_many_members]), &symbols, &context, &contents),
        Err(scopes::Error::Limit)
    );
    let too_many_shadows = vec![0, 0, 0, 0, 1, 1, 0, 3, 1, 2, 3, 4];
    assert_eq!(
        scopes::validate(&pack(&[too_many_shadows]), &symbols, &context, &contents),
        Err(scopes::Error::Limit)
    );
    let mut cache = vec![1];
    cache.extend(pack(&[vec![0, 0, 0, 1, 1, 0]]));
    assert_eq!(scopes::cache(&cache, &context, &contents), Ok(()));
}
