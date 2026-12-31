"""Check local probe evidence and ledger isolation with an in-process server."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ledger import add, initialize, set_state, summary
from local_probe import execute


class Handler(BaseHTTPRequestHandler):
    requests = 0

    def do_GET(self):
        Handler.requests += 1
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "https://outside.example/secret?token=hidden")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("X-Powered-By", "fixture")
        self.send_header("Set-Cookie", "session=hidden")
        if self.headers.get("Accept") == "application/json":
            self.send_header("X-Route", "changed")
        self.end_headers()
        self.wfile.write(b"secret response body")

    def log_message(self, *_args):
        pass


class LocalProbeTest(unittest.TestCase):
    def setUp(self):
        Handler.requests = 0
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.temp = TemporaryDirectory()
        self.db = Path(self.temp.name) / "ledger.sqlite3"
        with closing(sqlite3.connect(self.db)) as conn:
            initialize(conn)
            add(conn, "runs", {"run_id": "case1", "scope_json": "{}", "goal": "test", "state": "running"})
            add(conn, "questions", {"run_id": "case1", "q_id": "q1", "question": "route?", "state": "running"})

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp.cleanup()

    def case(self, case_id, path="/", headers=None):
        return {"id": case_id, "q_id": "q1", "method": "GET", "path": path,
                "headers": headers or {}, "expected_if_true": "different", "expected_if_false": "same"}

    def test_records_each_attempt_without_secrets_or_redirect_follow(self):
        base = f"http://127.0.0.1:{self.server.server_port}"
        count = execute(base, [self.case("baseline"), self.case("changed", headers={"Accept": "application/json"}),
                               self.case("redirect", path="/redirect")], self.db, "case1", 2)
        self.assertEqual(count, 3)
        self.assertEqual(Handler.requests, 3)
        with closing(sqlite3.connect(self.db)) as conn:
            rows = conn.execute("SELECT observation FROM evidence ORDER BY e_id").fetchall()
            experiments = conn.execute("SELECT result,evidence_ids_json FROM experiments").fetchall()
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(result == "recorded" and json.loads(ids) for result, ids in experiments))
        observations = [json.loads(row[0]) for row in rows]
        self.assertEqual(sorted(item["output"]["status"] for item in observations), [200, 200, 302])
        joined = json.dumps(observations)
        self.assertNotIn("session=hidden", joined)
        self.assertNotIn("secret response body", joined)
        self.assertNotIn("token=hidden", joined)

    def test_rejects_external_or_secret_bearing_input(self):
        with self.assertRaises(ValueError):
            execute("https://outside.example", [self.case("one")], self.db, "case1", 2)
        with self.assertRaises(ValueError):
            execute(f"http://127.0.0.1:{self.server.server_port}",
                    [self.case("one", headers={"Cookie": "session=hidden"})], self.db, "case1", 2)
        self.assertEqual(Handler.requests, 0)

    def test_resource_state_update_is_scoped_to_run(self):
        with closing(sqlite3.connect(self.db)) as conn:
            add(conn, "resources", {"run_id": "case1", "r_id": "server", "kind": "process", "locator": "pid:1", "state": "open"})
            self.assertEqual(summary(conn, "case1")["open_resources"], ["server"])
            with self.assertRaises(ValueError):
                set_state(conn, "resources", "other", "server", "closed")
            set_state(conn, "resources", "case1", "server", "closed")
            self.assertEqual(summary(conn, "case1")["open_resources"], [])


if __name__ == "__main__":
    unittest.main()
