"""SQLite: campaigns, the businesses in each one, and every task the agents ran."""
import json
import sqlite3
import threading
from datetime import date, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS people (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, code_hash TEXT NOT NULL UNIQUE,
  spend_limit REAL NOT NULL, is_owner INTEGER NOT NULL DEFAULT 0, active INTEGER NOT NULL DEFAULT 1, created TEXT,
  visitor INTEGER NOT NULL DEFAULT 0,  -- 1: came in by the public link, without an invite
  email TEXT, password TEXT, recovery_hash TEXT, google_id TEXT);  -- empty until they make an account
CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value REAL NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY, person_id INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE, expires TEXT NOT NULL);
-- Kept apart from tasks, so deleting an event never gives anyone their money back.
CREATE TABLE IF NOT EXISTS spending (
  id INTEGER PRIMARY KEY, person_id INTEGER NOT NULL, cost REAL NOT NULL, month TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS campaigns (
  id INTEGER PRIMARY KEY, person_id INTEGER NOT NULL DEFAULT 0, details TEXT NOT NULL, created TEXT,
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
  sent_on TEXT, followed_up INTEGER NOT NULL DEFAULT 0,  -- the day the user said they sent it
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
    """Money for one run. Set aside before each call, so parallel calls can't all slip past the cap.

    visitor: the person came by the public link.
    refusal: what to say, instead of the usual advice, if the Claude account behind the run has no money left.
    """

    def __init__(self, cap: float, visitor=False, refusal=None):
        self.cap, self.spent, self.reserved, self.stopped = cap, 0.0, 0.0, False
        self.visitor, self.refusal = visitor, refusal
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
        if "person_id" not in {c["name"] for c in self.db.execute("PRAGMA table_info(campaigns)")}:
            self.db.execute("ALTER TABLE campaigns ADD COLUMN person_id INTEGER NOT NULL DEFAULT 0")  # made before logins
        have = {c["name"] for c in self.db.execute("PRAGMA table_info(people)")}
        for column, kind in (("visitor", "INTEGER NOT NULL DEFAULT 0"), ("email", "TEXT"), ("password", "TEXT"),
                             ("recovery_hash", "TEXT"), ("google_id", "TEXT")):
            if column not in have:  # made before the public link or accounts
                self.db.execute(f"ALTER TABLE people ADD COLUMN {column} {kind}")
        if "sent_on" not in {c["name"] for c in self.db.execute("PRAGMA table_info(leads)")}:  # made before the home page
            self.db.execute("ALTER TABLE leads ADD COLUMN sent_on TEXT")
            self.db.execute("ALTER TABLE leads ADD COLUMN followed_up INTEGER NOT NULL DEFAULT 0")
            self.db.execute("UPDATE leads SET sent_on=? WHERE status IN ('sent','said yes','said no')", (today(),))
            self.db.commit()
        self.db.execute("CREATE UNIQUE INDEX IF NOT EXISTS one_account_per_email ON people (email)")
        self.db.execute("CREATE UNIQUE INDEX IF NOT EXISTS one_account_per_google ON people (google_id)")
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
    def add_campaign(self, details: dict, person_id=0) -> int:
        return self._write("INSERT INTO campaigns (person_id, details, created) VALUES (?,?,?)",
                           person_id, json.dumps(details), _now()).lastrowid

    def campaigns(self, person_id=0):
        rows = self._rows("SELECT * FROM campaigns WHERE person_id=? ORDER BY id DESC", person_id)
        return [{**r, "details": json.loads(r["details"])} for r in rows]

    def campaign(self, campaign_id):
        rows = self._rows("SELECT * FROM campaigns WHERE id=?", campaign_id)
        return {**rows[0], "details": json.loads(rows[0]["details"])} if rows else None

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

    # People and money, used only when SponsorScout runs as a website
    def add_person(self, name, code_hash, spend_limit, is_owner=False):
        return self._write("INSERT INTO people (name, code_hash, spend_limit, is_owner, created) VALUES (?,?,?,?,?)",
                           name, code_hash, spend_limit, int(is_owner), _now()).lastrowid

    def set_owner(self, code_hash):
        """There is one owner. A new owner code replaces the old one and signs the owner out everywhere."""
        owner = self._rows("SELECT id, code_hash FROM people WHERE is_owner=1")
        if not owner:
            self.add_person("Owner", code_hash, 0, is_owner=True)
        elif owner[0]["code_hash"] != code_hash:
            self.update_person(owner[0]["id"], code_hash=code_hash)

    def people(self):
        """Everyone with an invite. People who came by the public link are never listed."""
        return self._rows("SELECT p.*, COALESCE((SELECT SUM(cost) FROM spending WHERE person_id=p.id), 0) AS spent "
                          "FROM people p WHERE visitor=0 ORDER BY p.id")

    def visitor_count(self):
        return self._rows("SELECT COUNT(*) AS n FROM people WHERE visitor=1 AND active=1")[0]["n"]

    def person_by_code(self, code_hash):
        rows = self._rows("SELECT * FROM people WHERE code_hash=? AND active=1", code_hash)
        return rows[0] if rows else None

    def update_person(self, person_id, **fields):
        self._write(f"UPDATE people SET {', '.join(f'{k}=?' for k in fields)} WHERE id=?", *fields.values(), person_id)
        if "code_hash" in fields or not fields.get("active", 1):
            self._write("DELETE FROM sessions WHERE person_id=?", person_id)

    def person_by_email(self, email):
        rows = self._rows("SELECT * FROM people WHERE email=? AND active=1", email)
        return rows[0] if rows else None

    def save_account(self, person_id, email, password, recovery_hash, code_hash=None) -> bool:
        """code_hash: replaces the link they used before. False if the email is taken or they already have an account."""
        try:
            return self._write("UPDATE people SET email=?, password=?, recovery_hash=?, code_hash=COALESCE(?, code_hash) "
                               "WHERE id=? AND email IS NULL", email, password, recovery_hash, code_hash,
                               person_id).rowcount == 1
        except sqlite3.IntegrityError:
            return False

    def person_by_google(self, google_id):
        rows = self._rows("SELECT * FROM people WHERE google_id=? AND active=1", google_id)
        return rows[0] if rows else None

    def connect_google(self, person_id, google_id, email, code_hash=None) -> bool:
        """Let them sign in with Google too. False if that Google account or email belongs to someone else here."""
        try:
            return self._write("UPDATE people SET google_id=?, email=COALESCE(email, ?), code_hash=COALESCE(?, code_hash) "
                               "WHERE id=? AND google_id IS NULL", google_id, email, code_hash, person_id).rowcount == 1
        except sqlite3.IntegrityError:
            return False

    def drop_password(self, person_id):
        """Only Google can open it from now on. Signs them out everywhere."""
        self._write("UPDATE people SET password=NULL, recovery_hash=NULL WHERE id=?", person_id)
        self._write("DELETE FROM sessions WHERE person_id=?", person_id)

    def add_account(self, email, password, recovery_hash, code_hash, google_id=None):
        """Someone new from the public link. None if the email is taken."""
        try:
            return self._write("INSERT INTO people (name, code_hash, spend_limit, visitor, created, email, password, recovery_hash, "
                               "google_id) VALUES ('Visitor',?,0,1,?,?,?,?,?)", code_hash, _now(), email, password,
                               recovery_hash, google_id).lastrowid
        except sqlite3.IntegrityError:
            return None

    def change_password(self, person_id, password, recovery_hash):
        """Signs them out everywhere."""
        self._write("UPDATE people SET password=?, recovery_hash=? WHERE id=?",
                    password, recovery_hash, person_id)
        self._write("DELETE FROM sessions WHERE person_id=?", person_id)

    def erase_person(self, person_id, code_hash):
        """Delete their events and lock the account. The row stays, so its number is never given to someone else."""
        self._write("DELETE FROM campaigns WHERE person_id=?", person_id)
        self.update_person(person_id, name="", code_hash=code_hash, active=0, email=None, password=None, recovery_hash=None,
                           google_id=None)

    def settings(self):
        return {r["name"]: r["value"] for r in self._rows("SELECT * FROM settings")}

    def save_settings(self, values: dict):
        for name, value in values.items():
            self._write("INSERT OR REPLACE INTO settings VALUES (?,?)", name, float(value))

    def add_session(self, token_hash, person_id, expires):
        self._write("DELETE FROM sessions WHERE expires < ?", _now())
        self._write("INSERT INTO sessions VALUES (?,?,?)", token_hash, person_id, expires)

    def end_session(self, token_hash):
        self._write("DELETE FROM sessions WHERE token_hash=?", token_hash)

    def person_by_session(self, token_hash):
        rows = self._rows("SELECT p.* FROM people p JOIN sessions s ON s.person_id=p.id "
                          "WHERE s.token_hash=? AND s.expires > ? AND p.active=1", token_hash, _now())
        return rows[0] if rows else None

    def add_spending(self, campaign_id, cost):
        self._write("INSERT INTO spending (person_id, cost, month) SELECT person_id, ?, ? FROM campaigns WHERE id=?",
                    cost, _now()[:7], campaign_id)

    def spent_by(self, person_id):
        return self._rows("SELECT COALESCE(SUM(cost), 0) AS s FROM spending WHERE person_id=?", person_id)[0]["s"]

    def spent_this_month(self, visitors_only=False):
        only = " AND person_id IN (SELECT id FROM people WHERE visitor=1)" if visitors_only else ""
        return self._rows(f"SELECT COALESCE(SUM(cost), 0) AS s FROM spending WHERE month=?{only}", _now()[:7])[0]["s"]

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

    def earlier_result(self, campaign_id, agent, input_hash):
        """The same person's last answer to the same question. Never someone else's."""
        rows = self._rows("SELECT t.output FROM tasks t JOIN campaigns c ON c.id=t.campaign_id "
                          "WHERE t.agent=? AND t.input_hash=? AND t.status='done' "
                          "AND c.person_id=(SELECT person_id FROM campaigns WHERE id=?) ORDER BY t.id DESC LIMIT 1",
                          agent, input_hash, campaign_id)
        return json.loads(rows[0]["output"]) if rows else None

    def tasks(self, campaign_id):
        return self._rows("SELECT * FROM tasks WHERE campaign_id=? ORDER BY id", campaign_id)


def untouched(lead):
    """True while the user hasn't edited or decided anything, so the agents may still change it."""
    return lead["status"] == "to review" and not lead["edited"]


def today():
    return date.today().isoformat()


def _now():
    return datetime.now().isoformat(timespec="seconds")
