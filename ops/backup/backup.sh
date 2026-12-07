#!/bin/bash
# Full TimberTrack backup: database (roles, schema, data) + every Storage file,
# packed into one encrypted file.
#
# Needs: supabase CLI, gpg, python3, and these environment variables:
#   SUPABASE_DB_URL            connection string (Supabase dashboard > Connect > Session pooler)
#   SUPABASE_URL               https://<project-ref>.supabase.co
#   SUPABASE_SERVICE_ROLE_KEY  service role key (Settings > API keys); reads every Storage file
#   BACKUP_PASSPHRASE          passphrase that encrypts the backup; keep it somewhere safe offline
#   BACKUP_BUCKETS             optional, default "lorry-files"
# Output: backups/timbertrack-<UTC time>.tar.gz.gpg and a .sha256 next to it.
set -euo pipefail
: "${SUPABASE_DB_URL:?}" "${SUPABASE_URL:?}" "${SUPABASE_SERVICE_ROLE_KEY:?}" "${BACKUP_PASSPHRASE:?}"
HERE="$(cd "$(dirname "$0")" && pwd)"
STAMP="$(date -u +%Y%m%d-%H%M%SZ)"
OUT="${BACKUP_OUT:-backups}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$OUT" "$WORK/db" "$WORK/storage"

echo "1/4 database"
supabase db dump --db-url "$SUPABASE_DB_URL" -f "$WORK/db/roles.sql" --role-only
supabase db dump --db-url "$SUPABASE_DB_URL" -f "$WORK/db/schema.sql"
supabase db dump --db-url "$SUPABASE_DB_URL" -f "$WORK/db/data.sql" --use-copy --data-only
for f in roles schema data; do test -s "$WORK/db/$f.sql" || { echo "empty $f.sql"; exit 1; }; done

echo "2/4 storage files"
for b in ${BACKUP_BUCKETS:-lorry-files}; do
  python3 -I "$HERE/storage_sync.py" download "$b" "$WORK/storage/$b"
done

echo "3/4 pack and encrypt"
cat > "$WORK/README.txt" <<TXT
TimberTrack backup taken $STAMP from $SUPABASE_URL
db/roles.sql, db/schema.sql, db/data.sql : supabase db dump output
storage/<bucket>/ : every file, with _manifest.json (path, size, sha256)
Restore with ops/backup/restore.sh (see docs/BACKUP_AND_RESTORE.md).
TXT
NAME="timbertrack-$STAMP.tar.gz.gpg"
tar -C "$WORK" -czf - README.txt db storage \
  | gpg --batch --yes --pinentry-mode loopback --passphrase-fd 3 \
        --symmetric --cipher-algo AES256 -o "$OUT/$NAME" 3<<<"$BACKUP_PASSPHRASE"
(cd "$OUT" && sha256sum "$NAME" > "$NAME.sha256")

echo "4/4 done: $OUT/$NAME ($(du -h "$OUT/$NAME" | cut -f1))"
