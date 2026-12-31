"""Initialize and maintain the redacted CTF context ledger."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3


SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (run_id TEXT PRIMARY KEY, scope_json TEXT NOT NULL, goal TEXT NOT NULL, state TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS questions (run_id TEXT NOT NULL, q_id TEXT NOT NULL, question TEXT NOT NULL, owner TEXT, state TEXT NOT NULL, next_check TEXT, PRIMARY KEY(run_id,q_id));
CREATE TABLE IF NOT EXISTS hypotheses (run_id TEXT NOT NULL, h_id TEXT NOT NULL, q_id TEXT NOT NULL, claim TEXT NOT NULL, falsifier TEXT, state TEXT NOT NULL, PRIMARY KEY(run_id,h_id));
CREATE TABLE IF NOT EXISTS evidence (run_id TEXT NOT NULL, e_id TEXT NOT NULL, environment TEXT NOT NULL, observed_at TEXT NOT NULL, source_locator TEXT NOT NULL, sha256 TEXT, redacted INTEGER NOT NULL, observation TEXT NOT NULL, PRIMARY KEY(run_id,e_id));
CREATE TABLE IF NOT EXISTS experiments (run_id TEXT NOT NULL, x_id TEXT NOT NULL, q_id TEXT NOT NULL, input_summary TEXT NOT NULL, prediction TEXT NOT NULL, result TEXT, evidence_ids_json TEXT NOT NULL, stop_reason TEXT, PRIMARY KEY(run_id,x_id));
CREATE TABLE IF NOT EXISTS account_facts (fact_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, platform TEXT NOT NULL, challenge TEXT, field TEXT NOT NULL, value TEXT NOT NULL, source_ref TEXT NOT NULL, confirmed_at TEXT NOT NULL, state TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS action_queue (run_id TEXT NOT NULL, item_id TEXT NOT NULL, position INTEGER NOT NULL, priority INTEGER NOT NULL, q_id TEXT, action TEXT NOT NULL, owner TEXT, state TEXT NOT NULL, PRIMARY KEY(run_id,item_id));
CREATE TABLE IF NOT EXISTS resources (run_id TEXT NOT NULL, r_id TEXT NOT NULL, owner_q_id TEXT, kind TEXT NOT NULL, locator TEXT NOT NULL, state TEXT NOT NULL, PRIMARY KEY(run_id,r_id));
CREATE TABLE IF NOT EXISTS markdown_handoffs (handoff_id INTEGER PRIMARY KEY, run_id TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, summary_md TEXT NOT NULL);
"""

ALLOWED_TABLES = {
    "runs", "questions", "hypotheses", "evidence", "experiments",
    "account_facts", "action_queue", "resources",
}
STATE_KEYS = {"runs": "run_id", "questions": "q_id", "hypotheses": "h_id", "action_queue": "item_id", "resources": "r_id"}


def initialize(conn):
    conn.executescript(SCHEMA)


def add(conn, table, row):
    if table not in ALLOWED_TABLES or not isinstance(row, dict) or not row:
        raise ValueError("Unsupported table or empty row")
    columns = {item[1] for item in conn.execute(f"PRAGMA table_info({table})")}
    if set(row) - columns:
        raise ValueError("Unknown ledger columns")
    if table == "evidence" and row.get("redacted") != 1:
        raise ValueError("Evidence must be reviewed and marked redacted")
    if table == "account_facts" and str(row.get("field", "")).lower() in {"email", "password", "token", "cookie"}:
        raise ValueError("Secret-bearing account fields are forbidden")
    names = list(row)
    placeholders = ",".join("?" for _ in names)
    statement = f"INSERT INTO {table} ({','.join(names)}) VALUES ({placeholders})"
    with conn:
        conn.execute(statement, [row[name] for name in names])


def set_state(conn, table, run_id, item_id, state):
    if table not in STATE_KEYS:
        raise ValueError("State updates are not supported for this table")
    key = STATE_KEYS[table]
    where = f"{key}=?" if table == "runs" else f"run_id=? AND {key}=?"
    params = (item_id,) if table == "runs" else (run_id, item_id)
    with conn:
        changed = conn.execute(f"UPDATE {table} SET state=? WHERE {where}", (state, *params)).rowcount
    if changed != 1:
        raise ValueError("No matching row in this run")


def summary(conn, run_id):
    result = {}
    for table in ("questions", "hypotheses", "evidence", "experiments", "action_queue", "resources"):
        result[table] = conn.execute(f"SELECT COUNT(*) FROM {table} WHERE run_id=?", (run_id,)).fetchone()[0]
    result["open_resources"] = [row[0] for row in conn.execute(
        "SELECT r_id FROM resources WHERE run_id=? AND state NOT IN ('closed','released') ORDER BY r_id", (run_id,))]
    result["pending_actions"] = [row[0] for row in conn.execute(
        "SELECT item_id FROM action_queue WHERE run_id=? AND state IN ('pending','running','blocked') ORDER BY priority DESC, position ASC, item_id ASC", (run_id,))]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path(".context/ledger.sqlite3"))
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("init")
    add_parser = actions.add_parser("add")
    add_parser.add_argument("table", choices=sorted(ALLOWED_TABLES))
    add_parser.add_argument("json_file", type=Path)
    state_parser = actions.add_parser("state")
    state_parser.add_argument("table", choices=sorted(STATE_KEYS))
    state_parser.add_argument("run_id")
    state_parser.add_argument("item_id")
    state_parser.add_argument("new_state")
    summary_parser = actions.add_parser("summary")
    summary_parser.add_argument("run_id")
    args = parser.parse_args()
    if args.action == "init":
        args.db.parent.mkdir(parents=True, exist_ok=True)
    elif not args.db.is_file():
        parser.exit(1, "ledger: initialize the database first\n")
    try:
        with closing(sqlite3.connect(args.db)) as conn:
            if args.action == "init":
                initialize(conn)
                print(f"Initialized {args.db}")
            elif args.action == "add":
                add(conn, args.table, json.loads(args.json_file.read_text(encoding="utf-8")))
                print(f"Added one {args.table} row")
            elif args.action == "state":
                set_state(conn, args.table, args.run_id, args.item_id, args.new_state)
                print("Updated one state")
            else:
                print(json.dumps(summary(conn, args.run_id), ensure_ascii=False))
    except (OSError, sqlite3.Error, ValueError, json.JSONDecodeError) as error:
        parser.exit(1, f"ledger: {type(error).__name__}: {error}\n")


if __name__ == "__main__":
    main()
