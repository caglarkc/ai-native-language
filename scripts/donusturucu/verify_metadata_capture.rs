//! Data-only verifier; compiled directly against the existing pinned rlibs by the capture script.
use cargo_metadata::MetadataCommand;
use prust_project::{
    metadata::{EditionProvenance, Fallback, Kind, Observation, attach},
    project::{CapturedManifest, Target, Value},
};
use std::{env, fs, path::Path};
fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<String> = env::args().collect();
    let root = args.get(1).ok_or("missing root")?;
    let data = fs::read_to_string(args.get(2).ok_or("missing JSON")?)?;
    let workspace = args.get(3).ok_or("missing case")? == "workspace";
    let paths: Vec<&str> = if workspace {
        vec!["Cargo.toml", "producer/Cargo.toml", "consumer/Cargo.toml"]
    } else {
        vec!["Cargo.toml"]
    };
    let texts: Vec<String> = paths
        .iter()
        .map(|p| fs::read_to_string(Path::new(root).join(p)))
        .collect::<Result<_, _>>()?;
    let manifests: Vec<_> = paths
        .iter()
        .zip(&texts)
        .map(|(path, text)| CapturedManifest {
            path: path.as_bytes(),
            text,
        })
        .collect();
    let files: Vec<&[u8]> = if workspace {
        vec![b"producer/src/lib.rs", b"consumer/src/lib.rs"]
    } else {
        vec![b"src/lib.rs"]
    };
    let metadata = MetadataCommand::parse(&data)?;
    let result = attach(root, b"Cargo.toml", &manifests, &files, Some(&metadata))
        .map_err(|e| format!("model: {e:?}"))?;
    if args.get(4).is_some_and(|flag| flag == "fallback") {
        let failed = attach(root, b"Cargo.toml", &manifests, &files, None)
            .map_err(|e| format!("model: {e:?}"))?;
        assert_eq!(failed.project, result.project);
        assert_eq!(failed.observation, Observation::Fallback(Fallback::Missing));
        println!("fallback=Missing static=equal");
        return Ok(());
    }
    let Observation::Attached(overlay) = result.observation else {
        return Err(format!("fallback: {:?}", result.observation).into());
    };
    let expected: Vec<(&str, &str)> = if workspace {
        vec![
            ("consumer", "consumer/src/lib.rs"),
            ("producer", "producer/src/lib.rs"),
        ]
    } else {
        vec![("fixture_math", "src/lib.rs")]
    };
    assert_eq!(overlay.packages.len(), expected.len());
    assert_eq!(overlay.targets.len(), expected.len());
    for ((package, target), (name, file)) in
        overlay.packages.iter().zip(&overlay.targets).zip(expected)
    {
        assert_eq!(package.name, name);
        assert!(!package.id.repr.is_empty());
        assert_eq!(package.edition, "2021");
        assert_eq!(
            package.edition_provenance,
            EditionProvenance::CorroboratedStatic
        );
        assert_eq!(target.manifest_path, package.manifest_path);
        assert_eq!(target.name, name);
        assert_eq!(target.kind, Kind::Lib);
        assert_eq!(target.source_path, file.as_bytes());
        assert_eq!(target.edition, "2021");
    }
    if !workspace {
        assert!(result.project.edges.is_empty());
    }
    if workspace {
        assert!(
            result
                .project
                .packages
                .iter()
                .all(|p| p.edition == Value::Inherited("2021".into()))
        );
        let edge = result.project.edges.first().ok_or("missing edge")?;
        assert_eq!(result.project.edges.len(), 1);
        assert_eq!(edge.source, b"consumer/Cargo.toml");
        assert_eq!(edge.key, "producer");
        assert_eq!(edge.raw_path, "../producer");
        assert_eq!(
            edge.target,
            Target::CapturedPackage(b"producer/Cargo.toml".to_vec())
        );
        let consumer = metadata
            .packages
            .iter()
            .find(|p| p.name.as_str() == "consumer")
            .ok_or("missing consumer")?;
        let dep = consumer
            .dependencies
            .iter()
            .find(|d| d.name.as_str() == "producer")
            .ok_or("missing dependency")?;
        assert_eq!(
            dep.path.as_ref().map(|p| p.as_str()),
            Some(format!("{root}/producer").as_str())
        );
    }
    println!(
        "attached packages={} targets={} edge={}",
        overlay.packages.len(),
        overlay.targets.len(),
        workspace
    );
    Ok(())
}
