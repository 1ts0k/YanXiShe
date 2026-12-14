BEGIN IMMEDIATE;
ALTER TABLE upload_sessions ADD COLUMN request_fingerprint TEXT NOT NULL DEFAULT '';
PRAGMA user_version=6;
COMMIT;
