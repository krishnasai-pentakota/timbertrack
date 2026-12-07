#!/bin/bash
# Restore a TimberTrack backup into a Supabase project.
# NEVER point this at the live project: it is for a new or scratch project.
#
#   restore.sh <backup .tar.gz.gpg>
# Needs: psql, gpg, python3, and these environment variables for the TARGET project:
#   TARGET_DB_URL                 connection string of the target project
#   TARGET_SUPABASE_URL           https://<target-ref>.supabase.co
#   TARGET_SERVICE_ROLE_KEY       service role key of the target project
#   BACKUP_PASSPHRASE             the passphrase the backup was made with
#   LIVE_PROJECT_REF              optional, default yqcsmuycditxkhvdfwyz (refused as a target)
set -euo pipefail
FILE="${1:?usage: restore.sh <backup.tar.gz.gpg>}"
: "${TARGET_DB_URL:?}" "${TARGET_SUPABASE_URL:?}" "${TARGET_SERVICE_ROLE_KEY:?}" "${BACKUP_PASSPHRASE:?}"
LIVE="${LIVE_PROJECT_REF:-yqcsmuycditxkhvdfwyz}"
case "$TARGET_DB_URL $TARGET_SUPABASE_URL" in *"$LIVE"*) echo "Refusing: target is the live project"; exit 1;; esac
HERE="$(cd "$(dirname "$0")" && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

if [ -f "$FILE.sha256" ]; then (cd "$(dirname "$FILE")" && sha256sum -c "$(basename "$FILE").sha256"); fi
gpg --batch --pinentry-mode loopback --passphrase-fd 3 -d "$FILE" 3<<<"$BACKUP_PASSPHRASE" | tar -C "$WORK" -xzf -

echo "1/3 database"
psql --single-transaction --variable ON_ERROR_STOP=1 \
  --file "$WORK/db/roles.sql" --file "$WORK/db/schema.sql" \
  --command 'SET session_replication_role = replica' \
  --file "$WORK/db/data.sql" --dbname "$TARGET_DB_URL"

echo "2/3 storage files"
for d in "$WORK"/storage/*/; do
  b="$(basename "$d")"
  SUPABASE_URL="$TARGET_SUPABASE_URL" SUPABASE_SERVICE_ROLE_KEY="$TARGET_SERVICE_ROLE_KEY" \
    python3 -I "$HERE/storage_sync.py" upload "$b" "$d"
done

echo "3/3 counts in the restored project"
psql --dbname "$TARGET_DB_URL" -At -F ' ' -c "
  select 'users', count(*) from auth.users union all
  select 'profiles', count(*) from public.profiles union all
  select 'loads', count(*) from public.loads union all
  select 'load_files', count(*) from public.load_files union all
  select 'load_billing', count(*) from public.load_billing union all
  select 'payments', count(*) from public.payments union all
  select 'storage objects', count(*) from storage.objects"
echo "Compare these counts with the live project, then open the app against the target (see docs)."
