BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS review_sessions(
 id TEXT PRIMARY KEY,
 day TEXT NOT NULL UNIQUE,
 budget_minutes INTEGER NOT NULL CHECK(budget_minutes BETWEEN 1 AND 600),
 status TEXT NOT NULL DEFAULT '进行中',
 created_at TEXT NOT NULL,
 updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS review_items(
 id TEXT PRIMARY KEY,
 qid TEXT NOT NULL REFERENCES questions(id),
 task_type TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT '待复习',
 due_at TEXT NOT NULL,
 deferred_until TEXT,
 priority REAL NOT NULL,
 estimate_minutes INTEGER NOT NULL CHECK(estimate_minutes > 0),
 elapsed_seconds INTEGER NOT NULL DEFAULT 0 CHECK(elapsed_seconds >= 0),
 timer_started_at REAL,
 mode TEXT NOT NULL DEFAULT '待选择',
 requested_hint INTEGER NOT NULL DEFAULT 0,
 viewed_answer INTEGER NOT NULL DEFAULT 0,
 created_at TEXT NOT NULL,
 idempotency_key TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS review_session_items(
 session_id TEXT NOT NULL REFERENCES review_sessions(id) ON DELETE CASCADE,
 item_id TEXT NOT NULL REFERENCES review_items(id),
 position INTEGER NOT NULL,
 scheduled INTEGER NOT NULL CHECK(scheduled IN (0,1)),
 PRIMARY KEY(session_id,item_id)
);
CREATE TABLE IF NOT EXISTS review_events(
 id INTEGER PRIMARY KEY,
 item_id TEXT NOT NULL REFERENCES review_items(id),
 event_type TEXT NOT NULL,
 event_at TEXT NOT NULL,
 detail TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS review_submissions(
 id TEXT PRIMARY KEY,
 item_id TEXT NOT NULL UNIQUE REFERENCES review_items(id),
 mode TEXT NOT NULL CHECK(mode IN ('快速自评','严格作答')),
 self_assessment TEXT,
 answer_text TEXT NOT NULL DEFAULT '',
 seconds INTEGER NOT NULL CHECK(seconds >= 0),
 independent INTEGER,
 hint_used INTEGER NOT NULL DEFAULT 0,
 answer_viewed INTEGER NOT NULL DEFAULT 0,
 file_id TEXT REFERENCES files(id),
 status TEXT NOT NULL,
 created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS review_item_due ON review_items(status,due_at,deferred_until);
CREATE INDEX IF NOT EXISTS review_session_day ON review_sessions(day);
CREATE INDEX IF NOT EXISTS review_event_item ON review_events(item_id,id);
PRAGMA user_version=4;
COMMIT;
