# Manifest capture clarification

DN-11 applies the approved plan §3.2 and v0.2 §7.5 as follows: every captured matching regular file is indexed regardless of effective Cargo scope. This includes nested basenames `Cargo.toml`, `Cargo.lock`, `rust-toolchain`, and `rust-toolchain.toml`, plus paths ending in `.cargo/config` or `.cargo/config.toml`. This resolves the earlier scope question without changing the wire layout.
