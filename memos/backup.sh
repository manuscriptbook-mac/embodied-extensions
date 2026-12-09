#!/bin/sh
# Memos の SQLite を 1 日 1 回バックアップし、新しい 14 個を残す。
# 動いている Memos から安全に写すため、sqlite3 の .backup（オンラインバックアップ）を使う。
# 写しには全投稿とパスワードのハッシュが入るので、自分だけが読める権限で置く。
# usage: memos/backup.sh [memos-dir]   既定: ~/.local/share/embodied-extensions/memos
set -eu
umask 077
dir=${1:-"$HOME/.local/share/embodied-extensions/memos"}
keep=${MEMOS_BACKUP_KEEP:-14}
src="$dir/data/memos_prod.db"
dest="$dir/backups"
[ -f "$src" ] || { echo "not found: $src" >&2; exit 1; }
mkdir -p "$dest"
chmod 700 "$dest"
out="$dest/memos_prod-$(date +%Y%m%d).db"
tmp="$out.tmp"
trap 'rm -f "$tmp" "$tmp-wal" "$tmp-shm" "$tmp-journal"' EXIT  # 失敗しても作りかけを残さない

# Memos の書き込みと重なったら最大 5 秒待つ
/usr/bin/sqlite3 -cmd ".timeout 5000" "$src" ".backup '$tmp'"
/usr/bin/sqlite3 "$tmp" 'PRAGMA journal_mode=DELETE;' >/dev/null  # 写しは 1 ファイルにまとめる
[ "$(/usr/bin/sqlite3 "$tmp" 'PRAGMA integrity_check;')" = "ok" ] || { echo "integrity check failed: $tmp" >&2; exit 1; }
mv "$tmp" "$out"
chmod 600 "$out"
ls -1 "$dest"/memos_prod-*.db | sort -r | tail -n +"$((keep + 1))" | while read -r old; do rm -f "$old"; done
echo "backup: $out ($(ls -1 "$dest"/memos_prod-*.db | wc -l | tr -d ' ') kept)"
