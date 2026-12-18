-- Run by backup.sh after a backup is written: tells the office when its database was last backed up (app/backups.py reads it; the control
-- tower shows it and the alert path warns when it is overdue). Variables from psql -v: file (the file name only), bytes, offsite (true/false).
INSERT INTO app_settings (key, value, updated_at)
VALUES ('last_backup',
        json_build_object('at', to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"'),
                          'file', :'file',
                          'bytes', (:'bytes')::bigint,
                          'offsite', (:'offsite')::boolean),
        now())
ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = EXCLUDED.updated_at;
