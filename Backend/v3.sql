BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS dispatch(
 job_id TEXT PRIMARY KEY REFERENCES jobs, owner_id TEXT NOT NULL DEFAULT 'local',
 origin TEXT NOT NULL DEFAULT 'local', idempotency_key TEXT UNIQUE, priority INTEGER DEFAULT 0,
 worker_id TEXT, heartbeat_at REAL, started_at TEXT, finished_at TEXT, retry_count INTEGER DEFAULT 0,
 timeout INTEGER DEFAULT 900, stage TEXT, error_code TEXT, parent TEXT REFERENCES jobs,
 completed_steps TEXT DEFAULT '[]');
INSERT OR IGNORE INTO dispatch(job_id) SELECT id FROM jobs;
CREATE TRIGGER IF NOT EXISTS register_job AFTER INSERT ON jobs BEGIN
 INSERT INTO dispatch(job_id) VALUES(new.id);
END;
CREATE TABLE IF NOT EXISTS receipts(
 source_id TEXT PRIMARY KEY REFERENCES files, study_date TEXT, subject TEXT,
 document_type TEXT, exam_id TEXT REFERENCES exams, received TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS daily_reports(
 id INTEGER PRIMARY KEY, day TEXT NOT NULL, version INTEGER NOT NULL, payload TEXT NOT NULL,
 created TEXT NOT NULL, UNIQUE(day,version), UNIQUE(day,payload));
CREATE TABLE IF NOT EXISTS bridge_audit(
 id INTEGER PRIMARY KEY, created TEXT, principal TEXT, tool TEXT, summary TEXT, outcome TEXT, job_id TEXT);
CREATE TABLE IF NOT EXISTS services(name TEXT PRIMARY KEY, heartbeat REAL, detail TEXT);
CREATE TABLE IF NOT EXISTS grants(id INTEGER PRIMARY KEY CHECK(id=1),revoked_before INTEGER DEFAULT 0,scopes TEXT);
INSERT OR IGNORE INTO grants(id) VALUES(1);
CREATE INDEX IF NOT EXISTS job_type_state ON jobs(type,status);
PRAGMA user_version=3;
COMMIT;
