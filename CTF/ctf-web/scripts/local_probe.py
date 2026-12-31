"""Record bounded loopback HTTP comparisons in the CTF SQLite evidence ledger."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from ledger import initialize


MAX_BODY = 1024 * 1024
SECRET_HEADERS = {"authorization", "cookie", "proxy-authorization", "set-cookie", "x-api-key", "x-auth-token"}
SAFE_VALUE_HEADERS = {"server", "via", "x-powered-by", "vary", "content-type", "cache-control"}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, newurl):
        return None


def validate_base(base):
    parsed = urlsplit(base)
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "::1"}:
        raise ValueError("Base must be an HTTP loopback address")
    if parsed.username or parsed.password or parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        raise ValueError("Base must contain only scheme, loopback host, and port")
    if parsed.port is None:
        raise ValueError("Base needs an explicit port")
    return base.rstrip("/")


def validate_case(case):
    required = {"id", "q_id", "method", "path", "expected_if_true", "expected_if_false"}
    if not isinstance(case, dict) or not required.issubset(case):
        raise ValueError("Each case needs id, q_id, method, path, and two predictions")
    if not all(isinstance(case[key], str) and case[key] for key in required):
        raise ValueError("Case fields must be nonempty strings")
    if re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", case["id"]) is None:
        raise ValueError("Case ID must be a short lowercase identifier")
    if case["method"] not in {"GET", "HEAD", "OPTIONS"}:
        raise ValueError("Only read-only HTTP methods are supported")
    path = case["path"]
    if not path.startswith("/") or path.startswith("//") or "?" in path or "#" in path or "\r" in path or "\n" in path:
        raise ValueError("Path must be a local absolute path without query or fragment")
    headers = case.get("headers", {})
    if not isinstance(headers, dict):
        raise ValueError("Headers must be an object")
    for name, value in headers.items():
        if not isinstance(name, str) or not isinstance(value, str) or name.lower() in SECRET_HEADERS:
            raise ValueError("Invalid or secret-bearing request header")
        if "\r" in name + value or "\n" in name + value:
            raise ValueError("Header line breaks are forbidden")
    return headers


def response_summary(response):
    chunk = response.read(MAX_BODY + 1)
    truncated = len(chunk) > MAX_BODY
    captured = chunk[:MAX_BODY]
    names = sorted({name.lower() for name in response.headers.keys()})
    values = {
        name.lower(): value[:200]
        for name, value in response.headers.items()
        if name.lower() in SAFE_VALUE_HEADERS
    }
    location = response.headers.get("Location")
    if location:
        target = urlsplit(location)
        values["location_host"] = target.hostname or "relative"
    return {
        "status": response.status,
        "header_names": names,
        "safe_header_values": values,
        "captured_body_length": len(captured),
        "captured_body_sha256": hashlib.sha256(captured).hexdigest(),
        "body_truncated": truncated,
    }


def run_case(opener, base, case, timeout):
    headers = validate_case(case)
    request = Request(base + case["path"], headers=headers, method=case["method"])
    try:
        with opener.open(request, timeout=timeout) as response:
            return response_summary(response)
    except HTTPError as response:
        with response:
            return response_summary(response)
    except (URLError, TimeoutError, OSError) as error:
        return {"error_type": type(error).__name__}


def execute(base, cases, db, run_id, timeout):
    base = validate_base(base)
    if not isinstance(cases, list) or not cases:
        raise ValueError("Cases must be a nonempty array")
    ids = [case.get("id") for case in cases if isinstance(case, dict)]
    if len(ids) != len(cases) or len(set(ids)) != len(ids):
        raise ValueError("Case IDs must be unique")
    for case in cases:
        validate_case(case)
    db.parent.mkdir(parents=True, exist_ok=True)
    opener = build_opener(ProxyHandler({}), NoRedirect)
    with closing(sqlite3.connect(db)) as conn:
        initialize(conn)
        if conn.execute("SELECT 1 FROM runs WHERE run_id=?", (run_id,)).fetchone() is None:
            raise ValueError("Register the run before probing")
        for case in cases:
            if conn.execute("SELECT 1 FROM questions WHERE run_id=? AND q_id=?", (run_id, case["q_id"])).fetchone() is None:
                raise ValueError("Register each question before probing")
        for case in cases:
            x_id = "local-" + case["id"]
            e_id = x_id
            input_summary = json.dumps({
                "method": case["method"], "path": case["path"],
                "header_names": sorted(case.get("headers", {})), "environment": base,
            }, ensure_ascii=False)
            prediction = json.dumps({
                "if_true": case["expected_if_true"],
                "if_false": case["expected_if_false"],
            }, ensure_ascii=False)
            with conn:
                conn.execute("""INSERT INTO experiments
                    (run_id,x_id,q_id,input_summary,prediction,result,evidence_ids_json)
                    VALUES (?,?,?,?,?,?,?)""",
                    (run_id, x_id, case["q_id"], input_summary, prediction, None, "[]"))
            observed_at = datetime.now(timezone.utc).isoformat()
            result = run_case(opener, base, case, timeout)
            observation = json.dumps({"input": json.loads(input_summary), "output": result}, ensure_ascii=False)
            digest = hashlib.sha256(observation.encode("utf-8")).hexdigest()
            with conn:
                conn.execute("""INSERT INTO evidence
                    (run_id,e_id,environment,observed_at,source_locator,sha256,redacted,observation)
                    VALUES (?,?,?,?,?,?,?,?)""",
                    (run_id, e_id, "local", observed_at, "local_probe:" + case["id"], digest, 1, observation))
                conn.execute("""UPDATE experiments SET result=?, evidence_ids_json=?, stop_reason=?
                    WHERE run_id=? AND x_id=?""",
                    ("recorded", json.dumps([e_id]), result.get("error_type"), run_id, x_id))
    return len(cases)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--cases", required=True, type=Path)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--db", type=Path, default=Path(".context/ledger.sqlite3"))
    parser.add_argument("--timeout", type=float, default=3.0)
    args = parser.parse_args()
    if re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", args.run_id) is None:
        parser.error("Use a lowercase run ID with letters, digits, _ or -")
    if args.timeout <= 0 or args.timeout > 10:
        parser.error("Timeout must be between 0 and 10 seconds")
    try:
        count = execute(args.base_url, json.loads(args.cases.read_text(encoding="utf-8")), args.db, args.run_id, args.timeout)
    except (OSError, ValueError, sqlite3.Error, json.JSONDecodeError) as error:
        parser.exit(1, f"local_probe: {type(error).__name__}: {error}\n")
    print(f"Recorded {count} local attempts in {args.db}")


if __name__ == "__main__":
    main()
