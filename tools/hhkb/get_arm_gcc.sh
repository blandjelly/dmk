#!/usr/bin/env bash
# Fetch the Arm GCC used for HHKB (STM32L072) builds: GCC 16.2.0, binutils 2.47, newlib 4.6.0
# from the Arch Linux package archive (no Arm or xPack build of GCC 16 exists yet). Linux x86_64.
#
# GCC 16 makes the Hybrid builds about 3.3 KB smaller than Ubuntu's GCC 13.2 (Hybrid ANSI:
# 80 -> 3432 bytes of flash free). The packages are pinned by version and SHA-256.
#
# Usage: tools/hhkb/get_arm_gcc.sh [DIR]    (default: ~/.cache/dmk/arm-gcc-16.2.0)
# Prints the bin directory; build_all.sh uses the default location by itself for HHKB builds,
# otherwise put it first on PATH. With GITHUB_PATH set (GitHub Actions) it is
# also added there. Needs curl and either zstd (tar --zstd) or Python with the zstandard module
# (or uv). The compiler links against the host's libisl.so.23, libmpc.so.3, libmpfr.so.6,
# libgmp.so.10 and libzstd.so.1 (installed with build-essential on Ubuntu 24.04).
set -euo pipefail

DIR="${1:-${XDG_CACHE_HOME:-$HOME/.cache}/dmk/arm-gcc-16.2.0}"
ARCHIVE="https://archive.archlinux.org/packages/a"
PACKAGES=(
    "arm-none-eabi-gcc/arm-none-eabi-gcc-16.2.0-1-x86_64.pkg.tar.zst b3fca2319f030bafe17873b4cbcaef3d643043a99f18317cc2793bcaf563b702"
    "arm-none-eabi-binutils/arm-none-eabi-binutils-2.47-1-x86_64.pkg.tar.zst b494d4e01cc35c4bcef8522c28d32a9b086460f1037eaaa7a046f2c378d0d7d1"
    "arm-none-eabi-newlib/arm-none-eabi-newlib-4.6.0.20260123-1-any.pkg.tar.zst 52a414b03ef9a641b0d1e2009e093998954cbe95196cfac7649e47f97e23eda3"
)
BIN="$DIR/usr/bin"

if [[ "$(uname -s)-$(uname -m)" != "Linux-x86_64" ]]; then
    echo "get_arm_gcc.sh: Linux x86_64 only" >&2
    exit 1
fi

if ! "$BIN/arm-none-eabi-gcc" --version 2>/dev/null | grep -q " 16\.2\.0"; then
    mkdir -p "$DIR/pkg"
    for entry in "${PACKAGES[@]}"; do
        path="${entry% *}"
        sum="${entry#* }"
        file="$DIR/pkg/${path#*/}"
        if [[ ! -f "$file" ]] || ! echo "$sum  $file" | sha256sum -c --status; then
            curl -fsSL --retry 4 -o "$file" "$ARCHIVE/$path"
            echo "$sum  $file" | sha256sum -c --status || { echo "checksum mismatch: $file" >&2; exit 1; }
        fi
        if tar --zstd --version >/dev/null 2>&1 && command -v zstd >/dev/null; then
            tar --zstd -xf "$file" -C "$DIR" --exclude='.PKGINFO' --exclude='.BUILDINFO' --exclude='.MTREE'
        else
            script='import sys, tarfile, zstandard
with open(sys.argv[2], "rb") as fh:
    with tarfile.open(fileobj=zstandard.ZstdDecompressor().stream_reader(fh), mode="r|") as t:
        t.extractall(sys.argv[1], filter="tar")'
            if python3 -c 'import zstandard' 2>/dev/null; then
                python3 -c "$script" "$DIR" "$file"
            elif command -v uv >/dev/null; then
                uv run --quiet --no-project --with zstandard python -c "$script" "$DIR" "$file"
            else
                echo "get_arm_gcc.sh: needs zstd, Python zstandard or uv to unpack $file" >&2
                exit 1
            fi
        fi
    done
    rm -f "$DIR/.PKGINFO" "$DIR/.BUILDINFO" "$DIR/.MTREE" "$DIR/.INSTALL"
    rm -rf "$DIR/pkg" # about 300 MB of packages; the unpacked compiler is what is kept
fi

"$BIN/arm-none-eabi-gcc" --version | head -1 >&2
if [[ -n "${GITHUB_PATH:-}" ]]; then
    echo "$BIN" >> "$GITHUB_PATH"
fi
echo "$BIN"
