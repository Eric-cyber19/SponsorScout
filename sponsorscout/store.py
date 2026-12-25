"""SQLite: campaigns, the businesses in each one, and every task the agents ran."""
import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS campaigns (
  id INTEGER PRIMARY KEY, details TEXT NOT NULL, created TEXT,
  run_status TEXT NOT NULL DEFAULT 'not started'
    CHECK (run_status IN ('not started','running','finished','stopped')),
  run_message TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS leads (
  id INTEGER PRIMARY KEY, campaign_id INTEGER NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
  key TEXT NOT NULL, name TEXT NOT NULL, address TEXT NOT NULL DEFAULT '', why TEXT NOT NULL DEFAULT '',
  ask TEXT NOT NULL DEFAULT '', origin TEXT NOT NULL CHECK (origin IN ('yours','found')),
  source_url TEXT NOT NULL DEFAULT '', profile TEXT, score TEXT, total INTEGER,
  outcome TEXT NOT NULL DEFAULT 'waiting',
  subject TEXT NOT NULL DEFAULT '', body TEXT NOT NULL DEFAULT '', follow_up TEXT NOT NULL DEFAULT '',
  thank_you TEXT NOT NULL DEFAULT '', checks TEXT,
  edited INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'to review'
    CHECK (status IN ('to review','approved','rejected','sent','said yes','said no')),
  UNIQUE (campaign_id, key));
CREATE TABLE IF NOT EXISTS tasks (
  id INTEGER PRIMARY KEY, campaign_id INTEGER NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
  agent TEXT, business TEXT,
  status TEXT CHECK (status IN ('queued','running','done','failed')),
  input_hash TEXT, input TEXT, output TEXT, error TEXT, attempts INTEGER DEFAULT 0,
  reused INTEGER DEFAULT 0, tokens_in INTEGER DEFAULT 0, tokens_out INTEGER DEFAULT 0,
  searches INTEGER DEFAULT 0, cost REAL DEFAULT 0, updated TEXT);
CREATE INDEX IF NOT EXISTS reuse ON tasks (agent, input_hash, status);
"""
JSON_FIELDS = ("profile", "score", "checks")


class OutOfBudget(Exception):
    """The cost cap was reached, or the user pressed Stop."""


class Budget:
    """Money for one run. Set aside before each call, so parallel calls can't all slip past the cap."""

    def __init__(self, cap: float):
        self.cap, self.spent, self.reserved, self.stopped = cap, 0.0, 0.0, False
        self.lock = threading.Lock()

    def reserve(self, amount):
        with self.lock:
            if self.stopped:
                raise OutOfBudget("You stopped the run. Start it again to continue.")
            if self.spent + self.reserved + amount > self.cap:
                raise OutOfBudget(f"Cost cap: ${self.spent:.2f} of ${self.cap:.2f} spent, and the next step "
                                  "might not fit. Start it again to continue.")
            self.reserved += amount

    def settle(self, reserved, actual):
        with self.lock:
            self.reserved -= reserved
            self.spent += actual


class Store:
    def __init__(self, path: Path | str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)
        self.lock = threading.RLock()
        # Nothing can still be running when the program has only just started.
        self._write("UPDATE campaigns SET run_status='stopped', run_message='SponsorScout was closed during the run. "
                    "Start it again to continue.' WHERE run_status='running'")
        self._write("UPDATE tasks SET status='failed', error='SponsorScout was closed' WHERE status IN ('queued','running')")

    def _write(self, sql, *args):
        with self.lock, self.db:
            return self.db.execute(sql, args)

    def _rows(self, sql, *args):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args)]

    # Campaigns
    def add_campaign(self, details: dict) -> int:
        return self._write("INSERT INTO campaigns (details, created) VALUES (?,?)", json.dumps(details), _now()).lastrowid

    def campaigns(self):
        rows = self._rows("SELECT * FROM campaigns ORDER BY id DESC")
        return [{**r, "details": json.loads(r["details"])} for r in rows]

    def campaign(self, campaign_id):
        return next((c for c in self.campaigns() if c["id"] == campaign_id), None)

    def save_details(self, campaign_id, details: dict):
        self._write("UPDATE campaigns SET details=? WHERE id=?", json.dumps(details), campaign_id)

    def start_run(self, campaign_id) -> bool:
        """Mark it running. False if it already was."""
        return self._write("UPDATE campaigns SET run_status='running', run_message='' "
                           "WHERE id=? AND run_status!='running'", campaign_id).rowcount == 1

    def end_run(self, campaign_id, status, message=""):
        self._write("UPDATE campaigns SET run_status=?, run_message=? WHERE id=?", status, message, campaign_id)

    def delete_campaign(self, campaign_id):
        self._write("DELETE FROM campaigns WHERE id=?", campaign_id)

    # Businesses
    def leads(self, campaign_id):
        rows = self._rows("SELECT * FROM leads WHERE campaign_id=? ORDER BY outcome='off limits', "
                          "total IS NULL, total DESC, id", campaign_id)
        return [{**r, **{f: json.loads(r[f]) if r[f] else None for f in JSON_FIELDS}} for r in rows]

    def lead(self, lead_id):
        row = self._rows("SELECT campaign_id FROM leads WHERE id=?", lead_id)
        return next(b for b in self.leads(row[0]["campaign_id"]) if b["id"] == lead_id) if row else None

    def add_lead(self, campaign_id, origin, lead: dict):
        self._write("INSERT OR IGNORE INTO leads (campaign_id, origin, key, name, address, why, ask, source_url) "
                    "VALUES (?,?,?,?,?,?,?,?)", campaign_id, origin, lead["key"], lead["name"],
                    lead.get("address", ""), lead["why"], lead["ask"], lead.get("source_url", ""))

    def update_lead(self, lead_id, **fields):
        fields = {k: json.dumps(v) if k in JSON_FIELDS and v is not None else v for k, v in fields.items()}
        self._write(f"UPDATE leads SET {', '.join(f'{k}=?' for k in fields)} WHERE id=?", *fields.values(), lead_id)

    def sync_own_list(self, campaign_id, businesses):
        """Match the saved businesses to the user's list, leaving anything they already worked on alone."""
        wanted = {b["key"]: b for b in businesses}
        for lead in self.leads(campaign_id):
            if lead["key"] in wanted:
                b = wanted[lead["key"]]
                self.update_lead(lead["id"], name=b["name"], why=b["why"] or lead["why"], ask=b["ask"] or lead["ask"])
            elif lead["origin"] == "yours" and untouched(lead):
                self._write("DELETE FROM leads WHERE id=?", lead["id"])
        for b in businesses:
            self.add_lead(campaign_id, "yours", b)

    # Tasks
    def queue(self, campaign_id, agent, business, input_hash, payload):
        return self._write(
            "INSERT INTO tasks (campaign_id, agent, business, status, input_hash, input, updated)"
            " VALUES (?,?,?,'queued',?,?,?)",
            campaign_id, agent, business, input_hash, json.dumps(payload), _now()).lastrowid

    def update_task(self, task_id, **fields):
        fields["updated"] = _now()
        self._write(f"UPDATE tasks SET {', '.join(f'{k}=?' for k in fields)} WHERE id=?", *fields.values(), task_id)

    def earlier_result(self, agent, input_hash):
        rows = self._rows("SELECT output FROM tasks WHERE agent=? AND input_hash=? AND status='done' "
                          "ORDER BY id DESC LIMIT 1", agent, input_hash)
        return json.loads(rows[0]["output"]) if rows else None

    def tasks(self, campaign_id):
        return self._rows("SELECT * FROM tasks WHERE campaign_id=? ORDER BY id", campaign_id)


def untouched(lead):
    """True while the user hasn't edited or decided anything, so the agents may still change it."""
    return lead["status"] == "to review" and not lead["edited"]


def _now():
    return datetime.now().isoformat(timespec="seconds")
