#!/bin/sh
# Trusted guest supervisor. No expected values are present in the guest.
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
nonce=$(cat /input/nonce) || exit 1
case "$nonce" in *[!0-9a-f]*|'') exit 1;; esac
test "${#nonce}" -eq 32 || exit 1
mount -t proc proc /proc || exit 1
mount -t sysfs sysfs /sys || exit 1
mount -t devtmpfs devtmpfs /dev || exit 1
if su nobody -s /bin/sh -c 'test -w /dev/hvc0'; then poweroff -f; exit 1; fi
apk --repositories-file /dev/null add --force-non-repository --no-network --no-cache /libgcc.apk > /tmp/apk.log 2>&1 || { poweroff -f; exit 1; }
mkdir -p /tmp/smoke/src/bin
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
cat /input/lib.rs > /tmp/smoke/src/lib.rs || exit 1
mode=$(cat /input/mode) || exit 1
case "$mode" in
 check) test ! -e /input/driver.rs && test ! -e /input/cases || exit 1 ;;
 final) cat /input/driver.rs > /tmp/smoke/src/bin/driver.rs || exit 1 ;;
 *) exit 1 ;;
esac
chmod -R a+rX /tmp/smoke
export CARGO_HOME=/tmp/cargo-home CARGO_TARGET_DIR=/tmp/cargo-target CARGO_NET_OFFLINE=true
export RUSTFLAGS='-C linker=rust-lld -C link-self-contained=yes'
if ! su nobody -s /bin/sh -c 'ulimit -t 30; ulimit -f 65536; cd /tmp/smoke && cargo check --locked --offline' > /tmp/check.log 2>&1; then
 echo "EGT18_RESULT:$nonce:FAIL:NOT_RUN"; poweroff -f; exit 1
fi
if test "$mode" = check; then echo "EGT18_RESULT:$nonce:PASS:NOT_RUN"; poweroff -f; exit 0; fi
if ! su nobody -s /bin/sh -c 'ulimit -t 30; ulimit -f 65536; cd /tmp/smoke && cargo run --bin driver --locked --offline' > /tmp/cases.out 2>/tmp/cases.err; then
 echo "EGT18_RESULT:$nonce:PASS:FAIL"; poweroff -f; exit 1
fi
test "$(wc -c < /tmp/cases.out)" -le 4096 || { poweroff -f; exit 1; }
while IFS= read -r line; do
 printf '%s\n' "$line" | grep -Eq '^[A-Za-z0-9_-]{1,24}:[0-9]{1,10}$' || { poweroff -f; exit 1; }
 printf 'EGT18_CASE:%s:%s\n' "$nonce" "$line"
done < /tmp/cases.out
echo "EGT18_RESULT:$nonce:PASS:PASS"
poweroff -f
