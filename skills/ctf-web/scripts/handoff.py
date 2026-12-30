"""Save a short, already redacted Markdown note and recover it by run ID."""

import argparse
from contextlib import closing
from pathlib import Path
import re
import sqlite3
import tempfile


def save(db, run_id, note):
    if not note.startswith("# ") or "\n" not in note.strip():
        raise ValueError("Expected a Markdown title and a nonempty body")
    db.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS markdown_handoffs (
                handoff_id INTEGER PRIMARY KEY,
                run_id TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                summary_md TEXT NOT NULL
            )
        """)
        return conn.execute(
            "INSERT INTO markdown_handoffs(run_id, summary_md) VALUES (?, ?)",
            (run_id, note),
        ).lastrowid


def latest(db, run_id):
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        row = conn.execute(
            "SELECT handoff_id, summary_md FROM markdown_handoffs "
            "WHERE run_id = ? ORDER BY handoff_id DESC LIMIT 1",
            (run_id,),
        ).fetchone()
    if row is None:
        raise ValueError("No saved Markdown for this run")
    return row


def publish(path, note):
    data = note.encode("utf-8")
    path.parent.mkdir(mode=0o700, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temp = Path(tmp.name)
    try:
        with tmp:
            tmp.write(data)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    if path.read_bytes() != data:
        raise ValueError("Markdown verification failed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["save", "restore"])
    parser.add_argument("run_id")
    parser.add_argument("draft", nargs="?", type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", args.run_id):
        parser.error("Use a lowercase run ID with letters, digits, _ or -")
    if (args.operation == "save") != (args.draft is not None):
        parser.error("Only save requires a Markdown draft")

    db = Path(".context/ledger.sqlite3")
    path = db.parent / "handoffs" / f"run-{args.run_id}.md"
    try:
        if args.operation == "save":
            note = args.draft.read_text(encoding="utf-8-sig")
            saved_id = save(db, args.run_id, note)
        version, restored = latest(db, args.run_id)
        if args.operation == "save" and (version, restored) != (saved_id, note):
            raise ValueError("SQLite verification failed")
        publish(path, restored)
    except (OSError, sqlite3.Error, ValueError) as error:
        parser.exit(1, f"handoff: {error}\n")
    print(f"{args.operation} verified: {path} (handoff_id={version})")


if __name__ == "__main__":
    main()
