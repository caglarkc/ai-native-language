use prust_format::{
    files::{Entry, Payload},
    scopes,
    semantic_wire::Context,
    write_u64,
};

fn pack(rows: &[Vec<u64>]) -> Vec<u8> {
    let mut out = Vec::new();
    write_u64(rows.len() as u64, &mut out);
    for row in rows {
        let mut record = Vec::new();
        for n in row {
            write_u64(*n, &mut record);
        }
        write_u64(record.len() as u64, &mut out);
        out.extend(record);
    }
    out
}
fn scope(ctx: u64, id: u64, parent: u64, file: u64, start: u64, end: u64, kind: u64) -> Vec<u64> {
    vec![ctx, id, parent, file, start, end, kind, 0, 0]
}
fn file(path: &[u8]) -> Entry {
    Entry {
        path: path.to_vec(),
        mode: 0,
        payload: Payload::File {
            level: 0,
            edition: 0,
            content_ref: 0,
            content_hash: [0; 32],
        },
    }
}
#[test]
fn topology_preorder_siblings_containment_and_contexts() {
    let files = [file(b"a"), file(b"b")];
    let contents = [(0, b"abcd".to_vec()), (1, b"abcd".to_vec())];
    let context = Context {
        files: &files,
        strings: &["a", "b"],
        cst: &[],
        tokens: &[],
        contexts: 2,
        max_records: 10,
        max_bytes: 100,
    };
    let empty = pack(&[]);
    let check = |rows: &[Vec<u64>]| scopes::validate(&pack(rows), &empty, &context, &contents);
    let root = scope(0, 0, 0, 0, 1, 3, 0);
    let child = scope(0, 1, 1, 0, 1, 3, 6);
    assert!(check(&[root.clone(), child.clone()]).is_ok());
    assert!(check(&[root.clone(), scope(0, 1, 1, 0, 0, 3, 0)]).is_err());
    assert!(check(&[root.clone(), scope(0, 1, 1, 0, 1, 4, 0)]).is_err());
    assert!(check(&[root.clone(), scope(0, 1, 1, 1, 0, 4, 0)]).is_ok());
    assert!(check(&[root.clone(), scope(0, 1, 2, 0, 1, 3, 0)]).is_err());
    assert!(check(&[root.clone(), child.clone(), scope(0, 2, 1, 0, 1, 3, 6)]).is_err());
    assert!(
        check(&[
            root.clone(),
            scope(0, 1, 1, 0, 1, 2, 0),
            scope(0, 2, 1, 0, 2, 3, 0)
        ])
        .is_ok()
    );
    assert!(
        check(&[
            root.clone(),
            scope(0, 1, 1, 0, 2, 3, 0),
            scope(0, 2, 1, 0, 1, 2, 0)
        ])
        .is_err()
    );
    assert!(
        check(&[
            root.clone(),
            child.clone(),
            scope(0, 2, 1, 1, 0, 4, 0),
            scope(0, 3, 2, 0, 1, 2, 0)
        ])
        .is_err()
    );
    assert!(check(&[root.clone(), scope(0, 1, 0, 1, 0, 4, 0)]).is_ok());
    assert!(check(&[scope(0, 0, 0, 1, 0, 4, 0), scope(0, 1, 0, 0, 1, 3, 0)]).is_err());
    assert!(check(&[root.clone(), scope(1, 0, 0, 0, 1, 3, 0)]).is_ok());
    assert!(check(&[scope(1, 0, 0, 0, 1, 3, 0), root.clone()]).is_err());
    assert!(check(&[root, scope(1, 0, 1, 0, 1, 3, 0)]).is_err());
}
#[test]
fn membership_shadow_and_cache_boundaries() {
    let files = [file(b"a")];
    let contents = [(0, b"abcd".to_vec())];
    let context = Context {
        files: &files,
        strings: &["a", "b"],
        cst: &[],
        tokens: &[],
        contexts: 1,
        max_records: 3,
        max_bytes: 100,
    };
    let symbols = pack(&[
        vec![0, 1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0],
        vec![0, 2, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0],
    ]);
    let check = |row: Vec<u64>| scopes::validate(&pack(&[row]), &symbols, &context, &contents);
    assert!(check(vec![0, 0, 0, 0, 0, 4, 0, 2, 1, 2, 1, 2, 1]).is_ok());
    for row in [
        vec![0, 0, 0, 0, 0, 4, 0, 1, 1, 0],
        vec![0, 0, 0, 0, 0, 4, 0, 2, 2, 1, 0],
        vec![0, 0, 0, 0, 0, 4, 0, 2, 1, 3, 0],
        vec![0, 0, 0, 0, 0, 4, 0, 2, 1, 2, 1, 3, 1],
        vec![0, 0, 0, 0, 0, 4, 0, 2, 1, 2, 1, 1, 3],
        vec![0, 0, 0, 0, 0, 4, 0, 2, 1, 2, 2, 2, 1, 1, 2],
        vec![0, 0, 0, 0, 0, 4, 0, 4],
    ] {
        assert!(check(row).is_err());
    }
    let cache = |rows: &[Vec<u64>]| {
        let mut data = vec![1];
        data.extend(pack(rows));
        scopes::cache(&data, &context, &contents)
    };
    assert!(cache(&[vec![0, 3, 0, 0, 4, 0]]).is_ok());
    for row in [
        vec![1, 0, 0, 0, 4, 0],
        vec![0, 4, 0, 0, 4, 0],
        vec![0, 0, 0, 2, 1, 0],
        vec![0, 0, 0, 0, 5, 0],
        vec![0, 0, 0, 0, 4, 2],
    ] {
        assert!(cache(&[row]).is_err());
    }
    assert!(cache(&[vec![0, 0, 0, 0, 4, 1], vec![0, 0, 0, 0, 4, 0]]).is_err());
    assert!(cache(&[vec![0, 0, 0, 0, 4, 0], vec![0, 0, 0, 0, 4, 1]]).is_ok());
}
