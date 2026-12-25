"""Who may use the website and how much they may spend. Only used when SponsorScout is hosted."""
import hashlib
import os
import secrets
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta

COOKIE = "sponsorscout"
SESSION_DAYS = 30
VISITOR_SESSION_DAYS = 180
NEW_PER_ADDRESS, NEW_PER_DAY = 20, 300  # new visitors a day, so a script can't fill the disk
EVENTS_PER_VISITOR = 10
PUBLIC = {"public": 0.0, "free_each": 1.0, "free_month": 10.0}  # until the owner changes them


@dataclass
class Site:
    """Settings from the hosting service. The API key itself is read by keys.py."""
    owner_code: str
    monthly_limit: float = 25.0
    secure_cookie: bool = True

    def __post_init__(self):
        if len(self.owner_code) < 20:
            raise SystemExit("Set SPONSORSCOUT_OWNER_CODE to a random code of at least 20 characters.")

    @classmethod
    def from_environment(cls):
        return cls(os.environ.get("SPONSORSCOUT_OWNER_CODE", ""),
                   float(os.environ.get("SPONSORSCOUT_MONTHLY_LIMIT") or 25))


def hashed(secret: str) -> str:
    # Codes are long and random, so a plain hash is enough. The real ones are never stored.
    return hashlib.sha256(secret.strip().encode()).hexdigest()


def new_code() -> str:
    return secrets.token_urlsafe(18)


def public_settings(store) -> dict:
    return {**PUBLIC, **store.settings()}


class NewVisitors:
    """Counts today's new visitors. Addresses stay in memory and are dropped at midnight."""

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


def add_visitor(store):
    """A private space for someone who came by the public link. Returns their session token."""
    return start_session(store, store.add_person("Visitor", hashed(new_code()), 0, visitor=True), VISITOR_SESSION_DAYS)


def start_session(store, person_id, days):
    token = secrets.token_urlsafe(32)
    store.add_session(hashed(token), person_id, (datetime.now() + timedelta(days=days)).isoformat(timespec="seconds"))
    return token


def sign_in(store, code):
    """Return (session token, days it lasts), or None if the code is wrong or was turned off."""
    person = store.person_by_code(hashed(code))
    if not person:
        return None
    days = VISITOR_SESSION_DAYS if person["visitor"] else SESSION_DAYS
    return start_session(store, person["id"], days), days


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
