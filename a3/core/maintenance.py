"""Between-task operations for the local software prototype.

Only Engine calls these under its writer lock. No HTTP, paths, device methods,
model registration or arbitrary SQL are accepted from a client.
"""

import json
import secrets
from dataclasses import replace
from datetime import datetime, timezone

from .assembly import capability_id
from .detectors import identity, number
from .guards import TERMINAL, text_id
from .ledger import encode

EDITABLE = ("attempts", "max_active_s", "max_segment_s", "cap_usd", "recovery")


def utc():
    return datetime.now(timezone.utc).isoformat()


def validate(base, changes):
    """Permit tightening within the assembled adapter, scene and price limits."""
    if not isinstance(changes, dict) or not changes or set(changes) - set(EDITABLE):
        raise ValueError("UNSUPPORTED_SETTING")
    for field, value in changes.items():
        limit = getattr(base, field)
        if field == "recovery":
            ok = type(value) is bool and (not value or limit)
        else:
            ok = number(value) and 0 < value <= limit
            if field == "attempts":
                ok = ok and type(value) is int
        if not ok:
            raise ValueError("INVALID_SETTING_" + field.upper())


class Settings:
    def __init__(self, db, base, caps):
        self.base = self.selected = base
        self.db = db
        self.binding = identity([base.snapshot(), capability_id(caps)])
        self.version = 0
        db.execute("""CREATE TABLE IF NOT EXISTS setting_versions(
            revision INTEGER PRIMARY KEY, binding TEXT NOT NULL, actor TEXT NOT NULL,
            utc TEXT NOT NULL, settings TEXT NOT NULL, digest TEXT NOT NULL)""")
        row = db.execute("""SELECT revision,binding,settings,digest FROM setting_versions
                             ORDER BY revision DESC LIMIT 1""").fetchone()
        if row:
            self.version, binding, raw, digest = row
            fields = json.loads(raw)
            if (
                binding != self.binding
                or not isinstance(fields, dict)
                or set(fields) != set(EDITABLE)
                or identity([binding, fields]) != digest
            ):
                raise ValueError("PROFILE_BINDING_CHANGED")
            validate(base, fields)
            self.selected = replace(base, **fields)

    def current(self):
        return {
            "revision": self.version,
            "profile": self.selected.snapshot(),
            "limits": {k: getattr(self.base, k) for k in EDITABLE},
        }

    def save(self, user, expected, changes):
        if type(expected) is not int or expected != self.version:
            raise ValueError("STALE_SETTINGS")
        validate(self.base, changes)
        selected = replace(self.selected, **changes)
        if selected.max_segment_s > selected.max_active_s:
            raise ValueError("SEGMENT_EXCEEDS_ACTIVE_LIMIT")
        if selected == self.selected:
            raise ValueError("NO_CHANGE")
        fields = {k: getattr(selected, k) for k in EDITABLE}
        with self.db:
            cursor = self.db.execute(
                """INSERT INTO setting_versions(binding,actor,utc,settings,digest)
                VALUES(?,?,?,?,?)""",
                (self.binding, identity(user), utc(), encode(fields), identity([self.binding, fields])),
            )
        self.version = cursor.lastrowid
        self.selected = selected
        return self.current()


class ReplayRemoval:
    """Single-use confirmation for an unreferenced, historical synthetic replay."""

    def __init__(self, db):
        self.db = db
        self.pending = {}
        db.execute("""CREATE TABLE IF NOT EXISTS removal_audit(
            task_digest TEXT PRIMARY KEY, actor_digest TEXT NOT NULL,
            utc TEXT NOT NULL, removed_events INTEGER NOT NULL, outcome TEXT NOT NULL)""")

    def inspect(self, user, task, current):
        if not text_id(task):
            raise ValueError("INVALID_TASK_ID")
        row = self.db.execute(
            "SELECT terminal,view FROM tasks WHERE task=? AND owner=?", (task, user)
        ).fetchone()
        if not row:
            raise PermissionError("TASK_NOT_VISIBLE")
        view = json.loads(row[1])
        if view["source"] != "synthetic":
            raise PermissionError("PROTECTED_SOURCE")
        if (
            task == current
            or row[0] not in TERMINAL
            or view["stop"] != "CONFIRMED"
            or view["integrity"] != "OK"
        ):
            raise ValueError("RECORD_IN_USE")
        # Any appended evaluation depends on its source, even a NOT_ASSESSED review.
        events = self.db.execute(
            "SELECT cursor,body FROM events WHERE task=? AND owner=? ORDER BY cursor", (task, user)
        ).fetchall()
        if not events or any(json.loads(entry[1])["event"] == "EVALUATION" for entry in events):
            raise ValueError("RECORD_REFERENCED")
        return len(events), identity([row, events]), row[0]

    def preview(self, owner, task, current, now):
        size, digest, _ = self.inspect(owner[0], task, current)
        token = secrets.token_hex(24)
        self.pending = {k: v for k, v in self.pending.items() if now < v[0]}
        self.pending[owner] = (now + 60.0, token, task, digest)
        return {"task_id": task, "events": size, "confirmation": token, "expires_in_s": 60}

    def confirm(self, owner, task, current, now, token):
        ticket = self.pending.pop(owner, None)
        if (
            not ticket
            or not isinstance(token, str)
            or not token.isascii()
            or not secrets.compare_digest(ticket[1], token)
            or ticket[2] != task
            or now >= ticket[0]
        ):
            raise PermissionError("CONFIRMATION_REQUIRED")
        user = owner[0]
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            size, digest, outcome = self.inspect(user, task, current)
            if digest != ticket[3]:
                raise ValueError("RECORD_CHANGED")
            self.db.execute(
                "INSERT INTO removal_audit VALUES(?,?,?,?,?)",
                (identity(task), identity(user), utc(), size, outcome),
            )
            # Reserve the high-water marks without retaining the replay or exposing
            # an event to another user. Reusing a cursor or generation is unsafe.
            self.db.execute(
                """INSERT INTO events(task,owner,generation,body)
                SELECT NULL,NULL,MAX(generation),? FROM events WHERE task=? AND owner=?""",
                (encode({"event": "REPLAY_REMOVED"}), task, user),
            )
            self.db.execute("DELETE FROM events WHERE task=? AND owner=?", (task, user))
            self.db.execute("DELETE FROM tasks WHERE task=? AND owner=?", (task, user))
            # Keep minimal request receipts to prevent a replayed START from moving again.
        return {"removed": True, "events": size}
