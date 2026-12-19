"""Single-owner SQLite journal. An accepted command is never an outbox to replay."""
import json
import sqlite3
from datetime import datetime, timezone
from contextlib import closing
from pathlib import Path

from .assembly import SLEEVE, task_scope
from .guards import TERMINAL


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False,
                      sort_keys=True, separators=(",", ":"))


def _record(db, user, task_id):
    row = db.execute("SELECT view FROM tasks WHERE task=? AND owner=?", (task_id, user)).fetchone()
    if not row:
        raise PermissionError("TASK_NOT_VISIBLE")
    view = json.loads(row[0])
    events = [json.loads(r[0]) for r in db.execute(
        "SELECT body FROM events WHERE task=? AND owner=? ORDER BY cursor", (task_id, user))]
    view["allowed"] = []
    view["adjustments"] = []
    return dict(view=view, events=events, result=view["result"], assets=[],
                source="replay", read_only=True)


def read_record(path, user, task_id):
    """Offline inspection, including after a crash. Never construct an Engine."""
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        return _record(db, user, task_id)


class Ledger:
    def __init__(self, filename=":memory:"):
        self.db = sqlite3.connect(filename, timeout=0.3, check_same_thread=False)
        try:
            self.db.execute("PRAGMA locking_mode=EXCLUSIVE")
            self.db.execute("PRAGMA synchronous=FULL")
            self.db.executescript("""
                BEGIN EXCLUSIVE;
                CREATE TABLE IF NOT EXISTS requests(
                    owner TEXT, key TEXT, request_id TEXT, digest TEXT, receipt TEXT,
                    PRIMARY KEY(owner, key), UNIQUE(owner, request_id));
                CREATE TABLE IF NOT EXISTS tasks(
                    task TEXT PRIMARY KEY, owner TEXT NOT NULL, view TEXT NOT NULL,
                    terminal TEXT);
                CREATE TABLE IF NOT EXISTS events(
                    cursor INTEGER PRIMARY KEY, task TEXT, owner TEXT, generation INTEGER,
                    body TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS by_task ON events(task, cursor);
                CREATE INDEX IF NOT EXISTS by_owner ON events(owner, cursor);
                CREATE UNIQUE INDEX IF NOT EXISTS one_active ON tasks((1))
                    WHERE terminal IS NULL;
                CREATE TRIGGER IF NOT EXISTS preserve_terminal
                    BEFORE UPDATE OF terminal ON tasks
                    WHEN OLD.terminal IS NOT NULL AND NEW.terminal IS NOT OLD.terminal
                    BEGIN SELECT RAISE(ABORT, 'terminal outcome cannot change'); END;
                COMMIT;
            """)
        except BaseException:
            self.db.close()
            raise

    def close(self):
        self.db.close()

    def restart(self, now):
        """Seal interrupted tasks. Never replay pending motion, even after acceptance."""
        with self.db:
            for _task, owner, raw in self.db.execute(
                    "SELECT task,owner,view FROM tasks WHERE terminal IS NULL").fetchall():
                view = json.loads(raw)
                view.update(state="FAILED", stop="UNCONFIRMED", authority="NONE", allowed=[],
                            reason_code="PROCESS_INTERRUPTED", integrity="INTERRUPTED",
                            control_generation=view["control_generation"] + 1,
                            sequence_no=view["sequence_no"] + 1)
                view["result"].update(outcome="FAILED", autonomous_success=False,
                                      terminal_reason="PROCESS_INTERRUPTED")
                self._write(owner, view, "INTERRUPTED", now, {})
            # The in-memory queue does not survive process death.
            for owner, key, raw in self.db.execute(
                    "SELECT owner,key,receipt FROM requests").fetchall():
                receipt = json.loads(raw)
                if receipt["disposition"] == "QUEUED":
                    receipt.update(disposition="REJECTED", reason_code="PROCESS_INTERRUPTED")
                    self._finish(owner, key, receipt)
        return self.db.execute("SELECT COALESCE(MAX(generation),0) FROM events").fetchone()[0]

    def lookup(self, user, key, request_id, digest):
        match = self.db.execute(
            "SELECT digest,receipt FROM requests WHERE owner=? AND (key=? OR request_id=?)",
            (user, key, request_id)).fetchone()
        if not match:
            return None
        if match[0] != digest:
            return dict(request_id=request_id, disposition="REJECTED", reason_code="IDEMPOTENCY_CONFLICT")
        original = json.loads(match[1])
        return dict(original, disposition="DUPLICATE", original=original)

    def register(self, user, key, digest, receipt):
        with self.db:
            self.db.execute("INSERT INTO requests VALUES(?,?,?,?,?)",
                            (user, key, receipt["request_id"], digest, encode(receipt)))

    def _finish(self, user, key, receipt):
        self.db.execute("UPDATE requests SET receipt=? WHERE owner=? AND key=?",
                        (encode(receipt), user, key))

    def _write(self, user, view, kind, now, data):
        task, generation = view["task_id"], view["control_generation"]
        if task is not None:
            outcome = view["state"] if view["state"] in TERMINAL else None
            self.db.execute("""INSERT INTO tasks(task,owner,view,terminal) VALUES(?,?,?,?)
                             ON CONFLICT(task) DO UPDATE SET view=excluded.view,
                             terminal=excluded.terminal""", (task, user, encode(view), outcome))
        obj = dict(event=kind, task_id=task, control_generation=generation,
                   source=view["source"], sequence_no=view["sequence_no"],
                   state=view["state"], authority=view["authority"], stop=view["stop"],
                   reason_code=view["reason_code"], request_id=view.get("request_id"),
                   wall_monotonic_s=now, utc=datetime.now(timezone.utc).isoformat(),
                   schema_version=view["schema_version"], remaining=view["remaining"],
                   details=data)
        self.db.execute("INSERT INTO events(task,owner,generation,body) VALUES(?,?,?,?)",
                        (task, user, generation, encode(obj)))

    def append(self, user, view, kind, now, data, receipt=None):
        with self.db:
            self._write(user, view, kind, now, data)
            if receipt:
                self._finish(user, *receipt)

    def evaluate(self, task_id, quality, reason, evidence_ref, reviewer, now):
        """Persist new annotations without touching the terminal event or its reason."""
        with self.db:
            row = self.db.execute("SELECT owner,view FROM tasks WHERE task=? AND terminal IS NOT NULL",
                                  (task_id,)).fetchone()
            if not row:
                raise ValueError("NO_TERMINAL_TASK")
            user, raw = row
            view = json.loads(raw)
            view["sequence_no"] += 1
            result = view["result"]
            result.update(quality=quality, quality_reason=reason)
            # Development sources never receive an affirmative success label.
            negative = (quality == "FAIL" or result["manual"] or result["help_requested"]
                        or result["outcome"] != "COMPLETED")
            result["autonomous_success"] = False if negative else None
            self._write(user, view, "EVALUATION", now, dict(
                quality=quality, reason=reason, evidence_ref=evidence_ref, reviewer=reviewer))
        return view["sequence_no"]

    def record(self, user, task_id):
        return _record(self.db, user, task_id)

    def history(self, user, outcome=None, before=None):
        """Newest closed tasks only. Updating a result does not move its row."""
        if outcome is not None and outcome not in TERMINAL:
            raise ValueError("INVALID_OUTCOME")
        if before is not None and (type(before) is not int or not 0 < before < 2**63):
            raise ValueError("INVALID_PAGE")
        where, params = ["owner=?", "terminal IS NOT NULL"], [user]
        if outcome:
            where.append("terminal=?")
            params.append(outcome)
        if before is not None:
            where.append("rowid<?")
            params.append(before)
        size = 12
        rows = self.db.execute(
            "SELECT rowid, task, view FROM tasks WHERE " + " AND ".join(where)
            + " ORDER BY rowid DESC LIMIT ?", params + [size + 1]).fetchall()
        items = []
        for _, task, raw in rows[:size]:
            view = json.loads(raw)
            result = view["result"]
            # Do not include later offline reviews or stop confirmations in the duration.
            query = "SELECT body FROM events WHERE task=? AND owner=? ORDER BY cursor "
            first = self.db.execute(query + "LIMIT 1", (task, user)).fetchone()
            start = json.loads(first[0]) if first else None
            end = None
            for (body,) in self.db.execute(query + "DESC", (task, user)):
                event = json.loads(body)
                if event["state"] not in TERMINAL:
                    break
                end = event
            duration = None
            if start and end and result.get("terminal_reason") != "PROCESS_INTERRUPTED":
                duration = max(0, round(end["wall_monotonic_s"] - start["wall_monotonic_s"], 2))
            items.append(dict(task_id=task, source=view["source"],
                              help_reason=view.get("help_reason"),
                              started_at=start["utc"] if start else None, duration_s=duration,
                              outcome=result["outcome"], quality=result["quality"],
                              manual=result["manual"], help_requested=result["help_requested"],
                              recovery=result["local_recovery"], attempts=view.get("attempts", 0),
                              interrupted=result.get("terminal_reason") == "PROCESS_INTERRUPTED",
                              sleeve_only=task_scope(view) == SLEEVE.scope, task_scope=task_scope(view)))
        return dict(read_only=True, items=items,
                    next_before=rows[size - 1][0] if len(rows) > size else None)

    def incremental(self, user, after, task_id=None):
        query, params = "owner=?", [user]
        if task_id:
            query += " AND task=?"
            params.append(task_id)
        cursor = self.db.execute("SELECT COALESCE(MAX(cursor),0) FROM events WHERE " + query,
                                 params).fetchone()[0]
        reset = after > cursor
        records = self.db.execute(
            "SELECT cursor,body FROM events WHERE " + query + " AND cursor>? ORDER BY cursor LIMIT 257",
            params + [after]).fetchall()
        if reset or len(records) > 256:
            return [], cursor, True
        return [dict(json.loads(row[1]), event_cursor=row[0]) for row in records], cursor, False
