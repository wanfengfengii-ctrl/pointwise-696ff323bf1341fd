BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS manuals (
    slug TEXT PRIMARY KEY NOT NULL
);

CREATE TABLE IF NOT EXISTS sections (
    id INTEGER PRIMARY KEY,
    manual TEXT NOT NULL REFERENCES manuals(slug),
    slug TEXT NOT NULL,
    ordinal INTEGER NOT NULL CHECK (ordinal > 0),
    generation INTEGER NOT NULL DEFAULT 0 CHECK (generation >= 0),
    UNIQUE (manual, slug),
    UNIQUE (manual, ordinal)
);

CREATE TABLE IF NOT EXISTS sentences (
    id INTEGER PRIMARY KEY,
    section_id INTEGER NOT NULL REFERENCES sections(id),
    body TEXT NOT NULL,
    initial_position INTEGER CHECK (initial_position >= 0),
    UNIQUE (section_id, initial_position)
);

CREATE TABLE IF NOT EXISTS working_text (
    section_id INTEGER PRIMARY KEY REFERENCES sections(id),
    sentence_ids TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS proof_contexts (
    id INTEGER PRIMARY KEY,
    section_id INTEGER NOT NULL REFERENCES sections(id),
    generation INTEGER NOT NULL,
    payload TEXT NOT NULL,
    UNIQUE (section_id, generation)
);

CREATE TABLE IF NOT EXISTS replacements (
    id INTEGER PRIMARY KEY,
    section_id INTEGER NOT NULL REFERENCES sections(id),
    source_proof INTEGER NOT NULL REFERENCES proof_contexts(id),
    before_proof INTEGER NOT NULL REFERENCES proof_contexts(id),
    after_proof INTEGER NOT NULL REFERENCES proof_contexts(id),
    start_position INTEGER NOT NULL CHECK (start_position >= 0),
    removed_ids TEXT NOT NULL,
    inserted_ids TEXT NOT NULL,
    before_ids TEXT NOT NULL,
    after_ids TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS replacements_by_section ON replacements(section_id, id);

CREATE TABLE IF NOT EXISTS withdrawals (
    replacement_id INTEGER PRIMARY KEY REFERENCES replacements(id),
    before_proof INTEGER NOT NULL REFERENCES proof_contexts(id),
    after_proof INTEGER NOT NULL REFERENCES proof_contexts(id)
);

CREATE TABLE IF NOT EXISTS annotations (
    id INTEGER PRIMARY KEY,
    section_id INTEGER NOT NULL REFERENCES sections(id),
    sequence INTEGER NOT NULL CHECK (sequence > 0),
    proof_id INTEGER NOT NULL REFERENCES proof_contexts(id),
    original_choice TEXT NOT NULL,
    body TEXT NOT NULL,
    UNIQUE (section_id, sequence)
);

CREATE TABLE IF NOT EXISTS annotation_dispositions (
    annotation_id INTEGER PRIMARY KEY REFERENCES annotations(id),
    state TEXT NOT NULL,
    target TEXT,
    location_proof INTEGER REFERENCES proof_contexts(id),
    CHECK ((state = 'placed' AND target IS NOT NULL AND location_proof IS NOT NULL)
        OR (state = 'unplaced' AND target IS NULL AND location_proof IS NULL))
);

CREATE TABLE IF NOT EXISTS relocations (
    id INTEGER PRIMARY KEY,
    annotation_id INTEGER NOT NULL REFERENCES annotations(id),
    proof_id INTEGER NOT NULL REFERENCES proof_contexts(id),
    choice TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS editions (
    id INTEGER PRIMARY KEY,
    proof_id INTEGER NOT NULL REFERENCES proof_contexts(id),
    payload TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS return_issues (
    id INTEGER PRIMARY KEY,
    main_edition_id INTEGER NOT NULL REFERENCES editions(id),
    paper_quota INTEGER NOT NULL CHECK (paper_quota >= 0),
    slip_quota INTEGER NOT NULL CHECK (slip_quota >= 0),
    plan_payload TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS return_receipts (
    id INTEGER PRIMARY KEY,
    issue_id INTEGER NOT NULL REFERENCES return_issues(id),
    entry_sentence_id INTEGER NOT NULL,
    paper_no INTEGER NOT NULL,
    slip_no INTEGER,
    actual_sentence_id INTEGER NOT NULL,
    result_payload TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS return_receipts_issue ON return_receipts(issue_id, id);

COMMIT;
