"""Who may use the website and how much they may spend. Only used when SponsorScout is hosted."""
import hashlib
import hmac
import os
import secrets
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta

COOKIE = "sponsorscout"
GOOGLE_COOKIE = "sponsorscout-google"  # ties Google's answer to the browser that asked
SESSION_DAYS = 30
NEW_PER_ADDRESS, NEW_PER_DAY = 20, 300  # new accounts a day, so a script can't fill the disk
EVENTS_PER_VISITOR = 10
PUBLIC = {"public": 0.0, "free_each": 1.0, "free_month": 10.0}  # until the owner changes them


@dataclass
class Site:
    """Settings from the hosting service. The API key itself is read by keys.py."""
    owner_code: str
    monthly_limit: float = 25.0
    secure_cookie: bool = True
    google_client_id: str = ""  # empty: no Google button
    address: str = ""  # such as https://example.com, where Google sends people back to

    def __post_init__(self):
        if len(self.owner_code) < 20:
            raise SystemExit("Set SPONSORSCOUT_OWNER_CODE to a random code of at least 20 characters.")

    @classmethod
    def from_environment(cls):
        return cls(os.environ.get("SPONSORSCOUT_OWNER_CODE", ""),
                   float(os.environ.get("SPONSORSCOUT_MONTHLY_LIMIT") or 25),
                   google_client_id=os.environ.get("SPONSORSCOUT_GOOGLE_CLIENT_ID", "").strip(),
                   address=os.environ.get("SPONSORSCOUT_ADDRESS") or os.environ.get("RENDER_EXTERNAL_URL", ""))


def hashed(secret: str) -> str:
    # Codes are long and random, so a plain hash is enough. The real ones are never stored.
    return hashlib.sha256(secret.strip().encode()).hexdigest()


def new_code() -> str:
    return secrets.token_urlsafe(18)


def public_settings(store) -> dict:
    return {**PUBLIC, **store.settings()}


class NewAccounts:
    """Counts today's new accounts. Addresses stay in memory and are dropped at midnight."""

    def __init__(self):
        self.day, self.total, self.by_address = None, 0, {}
        self.lock = threading.Lock()

    def allow(self, address) -> bool:
        with self.lock:
            if self.day != (today := datetime.now().date()):
                self.day, self.total, self.by_address = today, 0, {}
            if self.total >= NEW_PER_DAY or self.by_address.get(address, 0) >= NEW_PER_ADDRESS:
                return False
            self.total += 1
            if address:
                self.by_address[address] = self.by_address.get(address, 0) + 1
            return True


class Attempts:
    """Slows down password guessing. Kept in memory only."""
    WINDOW = 15 * 60
    PER_PAIR, PER_EMAIL, PER_ADDRESS = 10, 100, 50  # a stranger's guesses rarely lock the real person out

    def __init__(self):
        self.failed, self.lock = {}, threading.Lock()

    def _limits(self, email, address):
        yield ("pair", email, address), self.PER_PAIR
        yield ("email", email), self.PER_EMAIL
        if address:
            yield ("address", address), self.PER_ADDRESS

    def allow(self, email, address):
        with self.lock:
            since = time.monotonic() - self.WINDOW
            self.failed = {k: kept for k, times in self.failed.items() if (kept := [t for t in times if t > since])}
            return all(len(self.failed.get(k, ())) < most for k, most in self._limits(email, address))

    def failure(self, email, address):
        with self.lock:
            for k, _ in self._limits(email, address):
                self.failed.setdefault(k, []).append(time.monotonic())


# scrypt with the settings OWASP recommends. Each one takes 16 MB, so only a few at once on a small server.
SCRYPT = {"n": 2**14, "r": 8, "p": 5}
_few_at_once = threading.Semaphore(3)


def scramble(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    with _few_at_once:
        return f"{salt.hex()}${hashlib.scrypt(password.encode(), salt=salt, **SCRYPT).hex()}"


NOBODY = scramble(secrets.token_urlsafe())


def right_password(person, password) -> bool:
    """Takes as long for an unknown email as for a known one, so the timing gives nothing away."""
    saved = (person and person["password"]) or NOBODY
    same = hmac.compare_digest(scramble(password, bytes.fromhex(saved.split("$")[0])), saved)
    return same and saved != NOBODY


def new_recovery_code() -> str:
    letters = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # none that look alike
    return "-".join("".join(secrets.choice(letters) for _ in range(5)) for _ in range(4))


def recovery_hash(code: str) -> str:
    return hashed("".join(c for c in code.upper() if c.isalnum()))


def start_session(store, person_id):
    token = secrets.token_urlsafe(32)
    store.add_session(hashed(token), person_id, (datetime.now() + timedelta(days=SESSION_DAYS)).isoformat(timespec="seconds"))
    return token


def sign_in(store, code):
    """Return a session token, or None if the code is wrong or was turned off."""
    person = store.person_by_code(hashed(code))
    if not person:
        return None
    return start_session(store, person["id"])


def money_left(store, site, person, budgets) -> tuple[float, str]:
    """Dollars of the website's money this person may still use, and what to say when it's gone.

    budgets: the runs going on now. All of what they may spend counts as gone."""
    # Read what runs still hold before reading what was spent. A cost that lands in between counts twice, never zero times.
    held = sum(b.cap - b.spent for b in budgets)
    held_by_visitors = sum(b.cap - b.spent for b in budgets if b.visitor)
    month = site.monthly_limit - store.spent_this_month() - held
    if person["visitor"]:
        public = public_settings(store)
        own = public["free_each"] - store.spent_by(person["id"])
        everyone = min(month, public["free_month"] - store.spent_this_month(visitors_only=True)
                       - held_by_visitors)
        if own <= everyone:
            return own, "You've used your free agent work. Everything you have so far stays here."
        return everyone, "This month's free agent work is used up. Come back next month."
    if person["is_owner"]:
        return month, "The website reached its spending limit for this month."
    own = person["spend_limit"] - store.spent_by(person["id"])
    if own <= month:
        return own, "You've used your spending limit. Ask the person who invited you for more."
    return month, "The website reached its spending limit for this month. Ask the person who invited you."
