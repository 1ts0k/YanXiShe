BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS upload_sessions(
 id TEXT PRIMARY KEY,
 upload_mode TEXT NOT NULL CHECK(upload_mode IN ('single','batch')),
 source_type TEXT NOT NULL DEFAULT 'local',
 study_date TEXT,
 processing_mode TEXT NOT NULL CHECK(processing_mode IN ('immediate','queue','archive','confirm')),
 status TEXT NOT NULL DEFAULT 'received',
 idempotency_key TEXT NOT NULL UNIQUE,
 created_at TEXT NOT NULL,
 completed_at TEXT
);
CREATE TABLE IF NOT EXISTS upload_items(
 id TEXT PRIMARY KEY,
 session_id TEXT NOT NULL REFERENCES upload_sessions(id),
 source_id TEXT NOT NULL REFERENCES files(id),
 question_id TEXT REFERENCES questions(id),
 attempt_id TEXT REFERENCES study_attempts(id),
 correction_id TEXT REFERENCES correction_records(id),
 association_type TEXT NOT NULL CHECK(association_type IN ('study_material','question','attempt','correction','answer','review')),
 matching_status TEXT NOT NULL DEFAULT 'unmatched' CHECK(matching_status IN ('unmatched','candidate','confirmed','needs_review')),
 matching_confidence REAL CHECK(matching_confidence IS NULL OR matching_confidence BETWEEN 0 AND 1),
 duplicate_source INTEGER NOT NULL DEFAULT 0 CHECK(duplicate_source IN (0,1)),
 review_status TEXT NOT NULL DEFAULT 'pending',
 created_at TEXT NOT NULL,
 UNIQUE(session_id,source_id,association_type)
);
CREATE TABLE IF NOT EXISTS question_versions(
 id TEXT PRIMARY KEY,
 question_id TEXT NOT NULL REFERENCES questions(id),
 version_no INTEGER NOT NULL,
 content_hash TEXT NOT NULL,
 conditions_hash TEXT NOT NULL,
 normalized_body TEXT NOT NULL,
 source_id TEXT REFERENCES files(id),
 source_page INTEGER,
 source_region TEXT,
 created_at TEXT NOT NULL,
 UNIQUE(question_id,version_no),
 UNIQUE(question_id,content_hash)
);
CREATE TABLE IF NOT EXISTS study_attempts(
 id TEXT PRIMARY KEY,
 question_id TEXT NOT NULL REFERENCES questions(id),
 question_version_id TEXT REFERENCES question_versions(id),
 activity_type TEXT NOT NULL CHECK(activity_type IN ('original','independent_retest')),
 status TEXT NOT NULL CHECK(status IN ('not_attempted','unknown','partial','completed','needs_review')),
 occurred_at TEXT,
 independence TEXT CHECK(independence IS NULL OR independence IN ('independent','hinted','answer_viewed','unknown')),
 hint_used INTEGER CHECK(hint_used IS NULL OR hint_used IN (0,1)),
 answer_viewed INTEGER CHECK(answer_viewed IS NULL OR answer_viewed IN (0,1)),
 elapsed_seconds INTEGER CHECK(elapsed_seconds IS NULL OR elapsed_seconds>=0),
 counted_attempt_id INTEGER REFERENCES attempts(id),
 created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS attempt_revisions(
 id TEXT PRIMARY KEY,
 attempt_id TEXT NOT NULL REFERENCES study_attempts(id),
 revision_no INTEGER NOT NULL,
 source_id TEXT REFERENCES files(id),
 content TEXT NOT NULL DEFAULT '',
 latex TEXT NOT NULL DEFAULT '',
 regions_json TEXT NOT NULL DEFAULT '[]',
 recognition_status TEXT NOT NULL DEFAULT 'needs_review',
 idempotency_key TEXT NOT NULL UNIQUE,
 created_at TEXT NOT NULL,
 UNIQUE(attempt_id,revision_no)
);
CREATE TABLE IF NOT EXISTS correction_records(
 id TEXT PRIMARY KEY,
 question_id TEXT NOT NULL REFERENCES questions(id),
 attempt_id TEXT NOT NULL REFERENCES study_attempts(id),
 revision_no INTEGER NOT NULL,
 source_id TEXT REFERENCES files(id),
 content TEXT NOT NULL DEFAULT '',
 latex TEXT NOT NULL DEFAULT '',
 user_reason TEXT,
 correctness TEXT NOT NULL DEFAULT 'unknown' CHECK(correctness IN ('correct','incorrect','partial','unknown')),
 completeness TEXT NOT NULL DEFAULT 'unknown' CHECK(completeness IN ('complete','incomplete','unknown')),
 verification_status TEXT NOT NULL DEFAULT 'needs_review',
 regions_json TEXT NOT NULL DEFAULT '[]',
 idempotency_key TEXT NOT NULL UNIQUE,
 created_at TEXT NOT NULL,
 UNIQUE(attempt_id,revision_no)
);
CREATE TABLE IF NOT EXISTS document_regions(
 id TEXT PRIMARY KEY,
 source_id TEXT NOT NULL REFERENCES files(id),
 question_id TEXT REFERENCES questions(id),
 attempt_id TEXT REFERENCES study_attempts(id),
 correction_id TEXT REFERENCES correction_records(id),
 page INTEGER NOT NULL CHECK(page>0),
 normalized_box TEXT NOT NULL,
 region_type TEXT NOT NULL DEFAULT 'unknown' CHECK(region_type IN ('question_body','question_image','question_condition','user_attempt','user_error_mark','user_error_reason','user_correction','source_reference_answer','unknown')),
 detected_color TEXT NOT NULL DEFAULT 'unknown' CHECK(detected_color IN ('black','red','blue','mixed','unknown')),
 color_confidence REAL CHECK(color_confidence IS NULL OR color_confidence BETWEEN 0 AND 1),
 semantic_confidence REAL CHECK(semantic_confidence IS NULL OR semantic_confidence BETWEEN 0 AND 1),
 recognized_text TEXT,
 recognized_latex TEXT,
 review_status TEXT NOT NULL DEFAULT 'needs_review' CHECK(review_status IN ('needs_review','confirmed','rejected')),
 revision_id TEXT,
 created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS answer_versions(
 id TEXT PRIMARY KEY,
 question_id TEXT NOT NULL REFERENCES questions(id),
 question_version_id TEXT REFERENCES question_versions(id),
 attempt_id TEXT REFERENCES study_attempts(id),
 answer_type TEXT NOT NULL CHECK(answer_type IN ('source_reference','user_answer','user_correction','ai_candidate','verified_standard')),
 content TEXT NOT NULL,
 final_result TEXT,
 latex TEXT,
 source_id TEXT REFERENCES files(id),
 source_page INTEGER,
 source_regions TEXT NOT NULL DEFAULT '[]',
 verification_status TEXT NOT NULL DEFAULT 'unverified',
 verification_run_id TEXT,
 version_no INTEGER NOT NULL,
 confidence REAL CHECK(confidence IS NULL OR confidence BETWEEN 0 AND 1),
 created_at TEXT NOT NULL,
 UNIQUE(question_id,answer_type,version_no)
);
CREATE INDEX IF NOT EXISTS upload_item_source ON upload_items(source_id,created_at);
CREATE INDEX IF NOT EXISTS upload_item_question ON upload_items(question_id,created_at);
CREATE INDEX IF NOT EXISTS study_attempt_question ON study_attempts(question_id,occurred_at);
CREATE INDEX IF NOT EXISTS attempt_revision_attempt ON attempt_revisions(attempt_id,revision_no);
CREATE INDEX IF NOT EXISTS correction_attempt ON correction_records(attempt_id,revision_no);
CREATE INDEX IF NOT EXISTS document_region_source ON document_regions(source_id,page);
PRAGMA user_version=5;
COMMIT;
