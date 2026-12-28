#!/bin/sh
# One private display and one throwaway executable. Never start or control Steam.
set -eu
umask 077
fail() {
    printf '{"ok":false,"probe":"glx32","error":"%s"}\n' "$1"
    exit 1
}

for tool in gcc Xvfb xvfb-run xauth timeout mktemp; do
    command -v "$tool" >/dev/null || fail "missing-$tool"
done
dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd) || fail path
tmp=$(mktemp -d) || fail temp
trap 'rm -f -- "$tmp/probe" && rmdir -- "$tmp"' EXIT
gcc -std=c11 -O2 -Wall -Wextra -m32 "$dir/gl_probe.c" -o "$tmp/probe" -lGL -lX11 || fail build

export LIBGL_ALWAYS_SOFTWARE=true GALLIUM_DRIVER=llvmpipe
result=$(xvfb-run -a -s '-screen 0 640x360x24 -nolisten tcp +extension GLX' \
    timeout -k 2s 20s "$tmp/probe") || fail runtime
printf '%s\n' "$result"
