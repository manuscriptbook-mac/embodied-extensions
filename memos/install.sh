#!/bin/sh
# Memos の固定バージョンを取得し、チェックサムを照合して置く。
# usage: memos/install.sh [install-dir]   既定: ~/.local/share/embodied-extensions/memos/bin
set -eu
here=$(cd "$(dirname "$0")" && pwd)
. "$here/VERSION"
dest=${1:-"$HOME/.local/share/embodied-extensions/memos/bin"}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

url="https://github.com/usememos/memos/releases/download/$version/$asset"
echo "download $url"
curl -fsSL -o "$work/$asset" "$url"
actual=$(shasum -a 256 "$work/$asset" | cut -d' ' -f1)
if [ "$actual" != "$sha256" ]; then
  echo "checksum mismatch: expected $sha256, got $actual" >&2
  exit 1
fi
mkdir -p "$work/x" "$dest"
tar -xzf "$work/$asset" -C "$work/x"
install -m 0755 "$work/x/memos" "$dest/memos"
"$dest/memos" --version
