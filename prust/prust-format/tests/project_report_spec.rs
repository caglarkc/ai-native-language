use prust_format::{
    files::{Entry, Payload},
    import_report::{self, Context},
    project_model,
    syntax::{Chunk, Record},
    write_u64,
};

fn pack(rows: &[Vec<u8>]) -> Vec<u8> {
    let mut out = Vec::new();
    write_u64(rows.len() as u64, &mut out);
    for row in rows {
        write_u64(row.len() as u64, &mut out);
        out.extend(row);
    }
    out
}
fn row(fields: &[u64]) -> Vec<u8> {
    let mut out = Vec::new();
    for value in fields {
        write_u64(*value, &mut out);
    }
    out
}
fn file(path: &[u8], level: u64) -> Entry {
    Entry {
        path: path.to_vec(),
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
fn project_records_enums_references_and_source_order() {
    let files = [file(b"Cargo.toml", 0), file(b"src.rs", 0)];
    let contents = [(0, b"abc".to_vec()), (1, b"xyz".to_vec())];
    let strings = ["a", "b"];
    let check = |records: Vec<Vec<u8>>| {
        project_model::validate(&pack(&records), &files, &strings, &contents, 20, 100)
    };
    let pkg = row(&[0, 0, 0, 1, 0, 4]);
    let target = row(&[1, 0, 0, 5, 0, 1, 4]);
    let feature = row(&[2, 0, 0, 0, 2, 0, 1]);
    let dep = row(&[3, 0, 0, 0, 1, 1]);
    let member = row(&[4, 0, 1, 0, 0]);
    let link = row(&[5, 0, 1, 0, 3, 5, 1, 0]);
    assert!(
        check(vec![
            pkg.clone(),
            target.clone(),
            feature,
            dep,
            member,
            link
        ])
        .is_ok()
    );
    for bad in [
        row(&[0, 1, 0, 1, 0, 4]),
        row(&[0, 0, 0, 1, 0, 5]),
        row(&[0, 0, 2, 1, 0, 4]),
        row(&[0, 0, 0, 1, 2, 4]),
        row(&[6, 0]),
    ] {
        assert!(check(vec![bad]).is_err());
    }
    for bad in [
        row(&[1, 0, 1, 0, 0, 1, 1]),
        row(&[1, 0, 0, 6, 0, 1, 1]),
        row(&[1, 0, 0, 0, 0, 1, 5]),
        row(&[1, 0, 0, 0, 0, 2, 1]),
        row(&[2, 0, 0, 0, 2, 1, 0]),
        row(&[2, 0, 0, 0, 2, 0, 0]),
        row(&[3, 0, 0, 0, 2, 0]),
        row(&[4, 0, 1, 1, 0]),
        row(&[5, 0, 1, 0, 4, 0, 0, 0]),
        row(&[5, 0, 1, 2, 1, 0, 0, 0]),
        row(&[5, 0, 1, 0, 3, 6, 0, 0]),
        row(&[5, 0, 1, 0, 3, 0, 3, 0]),
    ] {
        let prefix = if bad.first() == Some(&1) {
            vec![pkg.clone()]
        } else {
            vec![pkg.clone(), target.clone()]
        };
        let mut records = prefix;
        records.push(bad);
        assert!(check(records).is_err());
    }
    assert!(check(vec![pkg.clone(), row(&[0, 1, 0, 1, 0, 1])]).is_err());
    assert!(check(vec![pkg.clone(), row(&[0, 1, 0, 1, 1, 1])]).is_ok());
    assert!(check(vec![pkg.clone(), target.clone(), row(&[0, 1, 0, 1, 1, 1])]).is_err());
    assert!(check(vec![pkg.clone(), row(&[3, 0, 0, 0, 0, 0])]).is_ok());
    assert!(check(vec![pkg.clone(), row(&[5, 0, 1, 0, 3, 0, 0, 0])]).is_ok());
    assert!(project_model::validate(&pack(&[pkg]), &files, &strings, &contents, 0, 100).is_err());
}

#[test]
fn report_records_limits_paths_and_order() {
    let files = [file(b"A.rs", 0), file(b"a.rs", 0)];
    let contents = [(0, b"abc".to_vec()), (1, b"xyz".to_vec())];
    let strings = ["a", "b"];
    let check = |records: Vec<Vec<u8>>| {
        import_report::validate(
            &pack(&records),
            Context {
                files: &files,
                contents: &contents,
                strings: &strings,
                cst: &[],
                tokens: &[],
                sema: false,
                max_records: 20,
                max_bytes: 100,
            },
        )
    };
    let fallback = row(&[0, 0, 2, 1, 5, 4]);
    assert!(
        check(vec![
            fallback.clone(),
            row(&[2, 9, 1]),
            row(&[3, 0, 1]),
            row(&[4, 0, 1])
        ])
        .is_ok()
    );
    for bad in [
        row(&[0, 2, 2, 1, 0, 0]),
        row(&[0, 0, 1, 2, 0, 0]),
        row(&[0, 0, 2, 1, 6, 0]),
        row(&[0, 0, 2, 1, 0, 5]),
        row(&[2, 10, 0]),
        row(&[3, 2, 0]),
        row(&[4, 1, 0]),
        row(&[4, 0, 0]),
        row(&[5, 0, 7]),
        row(&[6, 0, 1, 1, 0]),
        row(&[7]),
    ] {
        assert!(check(vec![bad]).is_err());
    }
    assert!(check(vec![fallback.clone(), fallback]).is_err());
    assert!(check(vec![row(&[2, 1, 1]), row(&[2, 0, 1])]).is_err());
    for path in [
        b"".as_slice(),
        b"/a",
        b"a/",
        b"a//b",
        b".",
        b"../a",
        b"a/../b",
        b"a\0b",
    ] {
        let mut record = vec![1];
        write_u64(path.len() as u64, &mut record);
        record.extend(path);
        record.push(0);
        assert!(check(vec![record]).is_err(), "path {path:?}");
    }
    for kind in 0..=2 {
        let mut record = vec![1, 3];
        record.extend(b"a/b");
        record.push(kind);
        assert!(check(vec![record]).is_ok());
    }
    assert!(check(vec![vec![1, 1, b'a', 3]]).is_err());
}

#[test]
fn report_required_unknown_and_l0_records() {
    let files = [file(b"a.rs", 0)];
    let contents = [(0, b"x".to_vec())];
    let chunks = [Chunk {
        file: 0,
        records: vec![Record::Token {
            kind: 334,
            string: 0,
        }],
    }];
    let check = |records: Vec<Vec<u8>>, sema: bool, limit: usize| {
        import_report::validate(
            &pack(&records),
            Context {
                files: &files,
                contents: &contents,
                strings: &["x"],
                cst: &[],
                tokens: &chunks,
                sema,
                max_records: limit,
                max_bytes: 100,
            },
        )
    };
    let l0 = row(&[5, 0, 7]);
    let unknown = row(&[6, 0, 1, 1, 0]);
    assert!(check(vec![l0.clone(), unknown.clone()], true, 2).is_ok());
    assert!(check(vec![unknown.clone()], true, 2).is_err());
    assert!(check(vec![l0.clone()], true, 2).is_err());
    assert!(check(vec![l0.clone(), unknown.clone()], false, 2).is_err());
    assert!(check(vec![l0.clone(), row(&[6, 0, 1, 0, 0])], true, 2).is_err());
    assert!(check(vec![l0.clone(), row(&[6, 0, 1, 1, 1])], true, 2).is_err());
    assert!(check(vec![l0, unknown], true, 1).is_err());
}

#[test]
fn project_eof_and_exact_record_budget() {
    let files = [file(b"Cargo.toml", 0), file(b"src.rs", 0)];
    let contents = [(0, b"abc".to_vec()), (1, b"xyz".to_vec())];
    let strings = ["a", "b"];
    let pkg = row(&[0, 0, 0, 1, 0, 4]);
    let feature = row(&[2, 0, 0, 0, 2, 0, 1]);
    let data = pack(&[pkg.clone(), feature]);
    assert_eq!(
        project_model::validate(&data, &files, &strings, &contents, 2, 100),
        Ok(())
    );
    assert_eq!(
        project_model::validate(&data, &files, &strings, &contents, 1, 100),
        Err(project_model::Error::Limit)
    );
    let eof = row(&[5, 0, 1, 3, 3, 0, 0, 0]);
    assert!(project_model::validate(&pack(&[eof]), &files, &strings, &contents, 2, 100).is_ok());
    let beyond = row(&[5, 0, 1, 3, 4, 0, 0, 0]);
    assert!(
        project_model::validate(&pack(&[beyond]), &files, &strings, &contents, 2, 100).is_err()
    );
    let t0 = row(&[1, 0, 0, 0, 0, 1, 1]);
    let t1 = row(&[1, 1, 0, 1, 0, 1, 1]);
    assert!(
        project_model::validate(
            &pack(&[pkg.clone(), t0, t1]),
            &files,
            &strings,
            &contents,
            3,
            100
        )
        .is_ok()
    );
    let t1_first = row(&[1, 0, 0, 1, 0, 1, 1]);
    let t0_second = row(&[1, 1, 0, 0, 0, 1, 1]);
    assert_eq!(
        project_model::validate(
            &pack(&[pkg, t1_first, t0_second]),
            &files,
            &strings,
            &contents,
            3,
            100
        ),
        Err(project_model::Error::Order)
    );
}

#[test]
fn report_unknown_cst_node_and_l0_rust_requirement() {
    let files = [
        file(b"a.rs", 2),
        file(b"b.rs", 0),
        file(b"c.txt", 0),
        file(b"d.rs", 1),
    ];
    let chunks = [Chunk {
        file: 0,
        records: vec![Record::Node {
            kind: 334,
            children: 0,
        }],
    }];
    let check = |records: Vec<Vec<u8>>, sema| {
        import_report::validate(
            &pack(&records),
            Context {
                files: &files,
                contents: &[],
                strings: &[],
                cst: &chunks,
                tokens: &[],
                sema,
                max_records: 10,
                max_bytes: 100,
            },
        )
    };
    let unknown = row(&[6, 0, 2, 0, 0]);
    let l0 = row(&[5, 1, 7]);
    assert_eq!(check(vec![l0.clone(), unknown.clone()], true), Ok(()));
    assert_eq!(
        check(vec![unknown.clone()], true),
        Err(import_report::Error::Missing)
    );
    assert_eq!(
        check(vec![l0.clone(), row(&[6, 0, 2, 0, 1])], true),
        Err(import_report::Error::Reference)
    );
    assert_eq!(
        check(vec![row(&[5, 2, 7]), unknown.clone()], true),
        Err(import_report::Error::Field)
    );
    assert_eq!(
        check(vec![row(&[5, 3, 7]), unknown.clone()], true),
        Err(import_report::Error::Field)
    );
    assert_eq!(check(vec![unknown], false), Ok(()));
}
