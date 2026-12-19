#![no_main]
use libfuzzer_sys::fuzz_target;
use prust_format::{blob, container, files, package, syntax};

fuzz_target!(|data: &[u8]| {
    let limits = package::Limits {
        container: container::Limits {
            items: 256,
            bytes: 1 << 20,
        },
        strings: 256,
        string_bytes: 1 << 20,
        blobs: blob::Limits {
            blobs: 256,
            total_bytes: 1 << 20,
        },
        files: files::Limits {
            entries: 256,
            path_bytes: 4096,
            target_bytes: 4096,
        },
        syntax: syntax::Limits {
            chunks: 256,
            records: 4096,
            depth: 256,
            output_bytes: 1 << 20,
        },
        noncore_records: 4096,
        noncore_record_bytes: 1 << 20,
    };
    let _ = package::decode(data, limits);
});
