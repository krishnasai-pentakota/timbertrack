# Backup and restore

TimberTrack runs on the Supabase Free plan. The Free plan takes no automatic
backups, and a database backup never contains the photos and weigh slips kept in
Storage. This folder fixes both.

## What is backed up

| Part | How | Where |
|---|---|---|
| Database: logins, roles, every table, history | `supabase db dump` (roles, schema, data) | `db/` inside the backup |
| Photos and weigh slips (bucket `lorry-files`) | every file downloaded, with a checksum list | `storage/lorry-files/` inside the backup |

Everything is packed into one file, `timbertrack-<date>.tar.gz.gpg`, encrypted
with AES-256. Without the passphrase the file cannot be read.

## Nightly backup (GitHub Actions)

`.github/workflows/nightly-backup.yml` runs every night at 2:00 AM India time
and can also be started by hand (Actions tab > Nightly backup > Run workflow).
Each run keeps its encrypted file for 90 days under the run's Artifacts.

One-time setup, in GitHub > this repository > Settings > Secrets and variables >
Actions > New repository secret:

| Secret | Where to find it |
|---|---|
| `SUPABASE_DB_URL` | Supabase dashboard > Connect > Session pooler connection string, with the database password filled in |
| `SUPABASE_URL` | `https://yqcsmuycditxkhvdfwyz.supabase.co` |
| `SUPABASE_SERVICE_ROLE_KEY` | Supabase dashboard > Project Settings > API keys > service_role (secret) |
| `BACKUP_PASSPHRASE` | Make up a long passphrase. Write it down and keep it offline with the business owner. Losing it means losing every backup. |

The repository is public, so the backup files are encrypted before upload. A
private repository or the owner's own storage is a better long-term home; move
the workflow there when the accounts are handed over.

## Backup by hand

```bash
export SUPABASE_DB_URL=... SUPABASE_URL=... SUPABASE_SERVICE_ROLE_KEY=... BACKUP_PASSPHRASE=...
ops/backup/backup.sh            # writes backups/timbertrack-<date>.tar.gz.gpg
```

Needs the Supabase CLI (and Docker, which it uses for `db dump`), gpg and python3.

## Restore drill (do this once now, then once a month)

A backup is only proven when it has been restored. Never restore into the live
project; `restore.sh` refuses the live project ref.

1. In Supabase, create a new scratch project (Free plan allows two projects),
   region Mumbai. Note its ref, database password and service_role key.
2. Download the latest backup artifact from the Actions tab and unzip it.
3. Run:
   ```bash
   export TARGET_DB_URL=... TARGET_SUPABASE_URL=https://<scratch-ref>.supabase.co
   export TARGET_SERVICE_ROLE_KEY=... BACKUP_PASSPHRASE=...
   ops/backup/restore.sh timbertrack-<date>.tar.gz.gpg
   ```
4. Compare the counts it prints with the live project (users, profiles, loads,
   load_files, load_billing, payments, storage objects).
5. Open the app against the scratch project: serve the `app/` folder locally
   (for example `python3 -m http.server -d app 8080`) and, before the app's main
   script, set `window.ADITYA_CONFIG = {url: "https://<scratch-ref>.supabase.co", key: "<scratch anon key>"}`
   (the app reads this in its Settings block). Sign in as the owner, open a load,
   and check that its driver photo and weigh slip open.
6. Write the date, backup file name and result in the log below. Pause or delete
   the scratch project afterwards.

### Restore log

| Date | Backup file | Counts match | App opened, photo opened | By |
|---|---|---|---|---|
| | | | | |

## If the live project is lost

Create a new project, run the restore above into it, deploy the
`team-admin` Edge Function from `supabase/functions/team-admin`, point the app's
Supabase URL and anon key at the new project, and redeploy the site. Staff keep
their logins because `auth.users` is in the backup.
