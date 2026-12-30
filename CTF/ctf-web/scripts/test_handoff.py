"""Exercise the installed Markdown handoff CLI in isolated working directories."""

from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[3]
SKILL = ROOT / "skills" / "ctf-web"
CLI = SKILL / "scripts" / "handoff.py"
NOTE = "# 인계 메모\n\n## 확인한 정보\n가상 ID example-1\n\n## 작업 큐\n1. 문서 검토 (pending)\n"


class HandoffTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.db = self.root / ".context/ledger.sqlite3"
        self.output = self.root / ".context/handoffs/run-a.md"
        self.draft = self.root / ".context/draft-a.md"

    def call(self, *args, ok=True):
        result = subprocess.run(
            [sys.executable, str(CLI), *args], cwd=self.root, capture_output=True
        )
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        self.assertNotIn(b"example-1", result.stdout + result.stderr)
        return result.stdout

    def test_save_and_restore_in_separate_processes(self):
        self.db.parent.mkdir()
        doc = (SKILL / "references/context-sqlite.md").read_text(encoding="utf-8")
        schema = doc.split("```sql", 1)[1].split("```", 1)[0]
        with closing(sqlite3.connect(self.db)) as conn:
            conn.executescript(schema)
        self.draft.write_text(NOTE, encoding="utf-8")
        self.call("save", "a", self.draft)
        self.assertEqual(self.output.read_bytes(), NOTE.encode())
        self.output.unlink()
        self.draft.unlink()
        self.call("restore", "a")
        self.assertEqual(self.output.read_bytes(), NOTE.encode())

    def test_latest_version_is_scoped_to_run(self):
        draft = self.root / "note.md"
        for run, text in [("a", NOTE), ("a", "# 인계\n최신"), ("b", "# 인계\n별도")]:
            draft.write_text(text, encoding="utf-8")
            self.call("save", run, draft)
        self.output.write_text("stale", encoding="utf-8")
        self.assertIn(b"handoff_id=2", self.call("restore", "a"))
        self.assertEqual(self.output.read_text(encoding="utf-8"), "# 인계\n최신")
        with closing(sqlite3.connect(self.db)) as conn:
            rows = conn.execute(
                "SELECT summary_md FROM markdown_handoffs WHERE run_id='a' ORDER BY handoff_id"
            ).fetchall()
        self.assertEqual(rows, [(NOTE,), ("# 인계\n최신",)])
        self.call("restore", "missing", ok=False)
        self.assertFalse((self.output.parent / "run-missing.md").exists())

    def test_missing_database_or_invalid_input_cannot_create_a_checkpoint(self):
        self.call("restore", "a", ok=False)
        draft = self.root / "note.md"
        draft.write_text("# empty\n", encoding="utf-8")
        self.call("save", "a", draft, ok=False)
        draft.write_text(NOTE, encoding="utf-8")
        self.call("save", "../a", draft, ok=False)
        self.assertFalse(self.db.exists())

    def test_recover_after_file_write_failure(self):
        self.output.parent.mkdir(parents=True)
        self.output.mkdir()
        self.draft.write_text(NOTE, encoding="utf-8")
        self.call("save", "a", self.draft, ok=False)
        self.output.rmdir()
        self.call("restore", "a")
        self.assertEqual(self.output.read_bytes(), NOTE.encode())


if __name__ == "__main__":
    unittest.main()
