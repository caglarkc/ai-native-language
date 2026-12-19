#!/bin/sh
# This fixed fixture is trusted; this script is not a manifest executor.
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
nonce=$(cat /input/nonce) || exit 1
case "$nonce" in *[!0-9a-f]*|'') exit 1;; esac
test "${#nonce}" -eq 32 || exit 1
mount -t proc proc /proc || exit 1
mount -t sysfs sysfs /sys || exit 1
mount -t devtmpfs devtmpfs /dev || exit 1
if su nobody -s /bin/sh -c 'test -w /dev/hvc0'; then
  echo EGT18_CONSOLE_NOT_PRIVATE
  poweroff -f
  exit 1
fi
if ! apk --repositories-file /dev/null add --force-non-repository --no-network --no-cache /libgcc.apk; then
  echo EGT18_APK_VERIFY_OR_INSTALL_FAIL
  poweroff -f
  exit 1
fi
mkdir -p /tmp/smoke
chmod 1777 /tmp /tmp/smoke
cat > /tmp/smoke/Cargo.toml <<'EOF'
[package]
name = "egt18-trusted-smoke"
version = "0.1.0"
edition = "2021"
EOF
cat > /tmp/smoke/Cargo.lock <<'EOF'
version = 4

[[package]]
name = "egt18-trusted-smoke"
version = "0.1.0"
EOF
mkdir /tmp/smoke/src
mkdir /tmp/smoke/tests
if ! test -f /input/lib.rs || ! cat /input/lib.rs > /tmp/smoke/src/lib.rs; then
  echo EGT18_INPUT_FAIL
  poweroff -f
  exit 1
fi
if ! test -f /input/oracle.rs || ! cat /input/oracle.rs > /tmp/smoke/tests/oracle.rs; then
  echo EGT18_ORACLE_FAIL
  poweroff -f
  exit 1
fi
chmod -R a+rX /tmp/smoke
export CARGO_HOME=/tmp/cargo-home CARGO_TARGET_DIR=/tmp/cargo-target
export CARGO_NET_OFFLINE=true
export RUSTFLAGS='-C linker=rust-lld -C link-self-contained=yes'
if su nobody -s /bin/sh -c 'ulimit -t 30; ulimit -f 65536; cd /tmp/smoke && cargo check --locked --offline' > /tmp/check.log 2>&1; then
  check=PASS
else
  echo "EGT18_RESULT:$nonce:FAIL:NOT_RUN"
  poweroff -f
  exit 1
fi
if su nobody -s /bin/sh -c 'ulimit -t 30; ulimit -f 65536; cd /tmp/smoke && cargo test --locked --offline --test oracle' > /tmp/test.log 2>&1 && grep -Eq '^running [1-9][0-9]* tests?\r?$' /tmp/test.log; then
  echo "EGT18_RESULT:$nonce:$check:PASS"
else
  echo "EGT18_RESULT:$nonce:$check:FAIL"
fi
poweroff -f
