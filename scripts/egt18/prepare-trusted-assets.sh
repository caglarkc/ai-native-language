#!/bin/bash
# Trusted upstream assets only; no downloaded installer is executed on the host.
set -euo pipefail
cd "$(dirname "$0")/../.."
python3 scripts/egt18/disk_budget.py start
mode="${1:-synthetic}"
case "$mode" in synthetic) init=trusted-smoke-init.sh; tag=s ;; blackbox) init=blackbox-init.sh; tag=b ;; *) exit 2 ;; esac
dest="$PWD/.agent-local/vz-$tag"
mkdir -p .agent-local
mkdir "$dest"  # Refuse to overwrite an existing asset directory.
mkdir -m 700 "$dest/gnupg"
fetch() { python3 scripts/egt18/disk_budget.py bytes 134217728; curl -fsSL --max-time 300 --max-filesize 134217728 -o "$dest/$1" "$2"; }
check() { test "$(shasum -a 256 "$dest/$1" | cut -d' ' -f1)" = "$2"; }
alpine=https://dl-cdn.alpinelinux.org/alpine/v3.25/releases/aarch64
fetch iso "$alpine/alpine-virt-3.25.1-aarch64.iso"
fetch iso.asc "$alpine/alpine-virt-3.25.1-aarch64.iso.asc"
fetch root.tar.gz "$alpine/alpine-minirootfs-3.25.1-aarch64.tar.gz"
fetch root.asc "$alpine/alpine-minirootfs-3.25.1-aarch64.tar.gz.asc"
fetch key.asc https://alpinelinux.org/keys/ncopa.asc
check key.asc 75a9a7e0cc35bfa946ce40c26133b3ed29a204fbd98a3b33331b659d927b3027
python3 scripts/egt18/disk_budget.py bytes 1048576
gpg --homedir "$dest/gnupg" --import "$dest/key.asc"
gpg --homedir "$dest/gnupg" --with-colons --fingerprint | grep -q '^fpr:::::::::0482D84022F52DF1C4E7CD43293ACD0907D9495A:'
gpg --homedir "$dest/gnupg" --verify "$dest/iso.asc" "$dest/iso"
gpg --homedir "$dest/gnupg" --verify "$dest/root.asc" "$dest/root.tar.gz"
check iso cf1d3e11b10a910f56c09f5c72209f895ad568cc1bf05518958c3d1675bd4ebd
check root.tar.gz ec3045bc27d4fdb0a6f4405f7f8a71058477832225c03f853f062e949d442964
rust=https://static.rust-lang.org/dist/2026-11-27
for part in rustc cargo rust-std; do
  fetch "$part.tar.xz" "$rust/$part-1.100.1-aarch64-unknown-linux-musl.tar.xz"
done
check rustc.tar.xz eeda24a5c2077d3e9377ee223ac93810d1fe27e5b8e6b6e3475a4158dfa709d4
check cargo.tar.xz cbafeb3969e4a2de9ed81bcbca267f5a4a52b104410cf4fff074abcc2e471a44
check rust-std.tar.xz af15016b12ee0e63c54c6142c4dd141a6cdbd98cba2ccecbc1e1ab22eadc7353
fetch libgcc.apk https://dl-cdn.alpinelinux.org/alpine/v3.25/main/aarch64/libgcc-15.2.0-r9.apk
check libgcc.apk d6f0e4e381dc6b91d80d5d9b4754737d31b91397e708a02709eb4bec4fc0c30d
python3 scripts/egt18/disk_budget.py bytes 0
mkdir -p "$dest/root/usr"
python3 scripts/egt18/disk_budget.py archive "$dest/root.tar.gz"
tar -xzf "$dest/root.tar.gz" -C "$dest/root"
for part in rustc cargo rust-std; do
  component="$part"; test "$part" != rust-std || component=rust-std-aarch64-unknown-linux-musl
  python3 scripts/egt18/disk_budget.py archive "$dest/$part.tar.xz"
  tar -xf "$dest/$part.tar.xz" --strip-components 2 -C "$dest/root/usr" "$part-1.100.1-aarch64-unknown-linux-musl/$component"
done
python3 scripts/egt18/disk_budget.py bytes 1048576
cp "$dest/libgcc.apk" "$dest/root/libgcc.apk"
cp "scripts/egt18/$init" "$dest/root/init"
chmod 755 "$dest/root/init"
python3 scripts/egt18/disk_budget.py bytes 134217728
tar -xf "$dest/iso" -C "$dest" boot/vmlinuz-virt
python3 scripts/egt18/disk_budget.py bytes 134217728
python3 scripts/egt18/unpack-kernel.py "$dest/boot/vmlinuz-virt" "$dest/Image"
python3 scripts/egt18/disk_budget.py tree "$dest/root"
(cd "$dest/root" && find . -print0 | cpio --null -o --format newc 2>/dev/null | gzip -1 > "$dest/base.gz")
python3 scripts/egt18/disk_budget.py bytes 0
gpgconf --homedir "$dest/gnupg" --kill gpg-agent
python3 - "$dest" <<'PY'
import pathlib, shutil, sys
p = pathlib.Path(sys.argv[1])
shutil.rmtree(p / 'root')
shutil.rmtree(p / 'gnupg')
shutil.rmtree(p / 'boot')
for name in ('iso', 'iso.asc', 'root.tar.gz', 'root.asc', 'key.asc', 'rustc.tar.xz', 'cargo.tar.xz', 'rust-std.tar.xz', 'libgcc.apk'):
    (p / name).unlink()
PY
echo "Trusted base prepared: $dest/Image and $dest/base.gz"
