PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY,
  question TEXT NOT NULL,
  scope_json TEXT NOT NULL,
  total INTEGER NOT NULL DEFAULT 0,
  state TEXT NOT NULL CHECK(state IN ('running','paused','partial','done')),
  summary TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS tasks (
  run_id TEXT NOT NULL REFERENCES runs(run_id),
  task_id TEXT NOT NULL,
  source_refs TEXT NOT NULL,
  input_version TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'pending'
    CHECK(state IN ('pending','running','done','blocked','failed')),
  attempts INTEGER NOT NULL DEFAULT 0,
  owner TEXT,
  lease_until INTEGER,
  result_json TEXT,
  reason TEXT,
  PRIMARY KEY (run_id, task_id),
  CHECK(state <> 'done' OR result_json IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS task_queue ON tasks(run_id,state,task_id);
