"""Who may use the website and how much they may spend. Only used when SponsorScout is hosted."""
import hashlib
import os
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

COOKIE = "sponsorscout"
SESSION_DAYS = 30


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


def sign_in(store, code):
    """Return a session token, or None if the code is wrong or was turned off."""
    person = store.person_by_code(hashed(code))
    if not person:
        return None
    token = secrets.token_urlsafe(32)
    expires = (datetime.now() + timedelta(days=SESSION_DAYS)).isoformat(timespec="seconds")
    store.add_session(hashed(token), person["id"], expires)
    return token


def money_left(store, site, person, promised) -> tuple[float, str]:
    """Dollars this person may still use, and what to say when it's gone. promised = held by runs going on now."""
    month = site.monthly_limit - store.spent_this_month() - promised
    if person["is_owner"]:
        return month, "The website reached its spending limit for this month."
    own = person["spend_limit"] - store.spent_by(person["id"])
    if own <= month:
        return own, "You've used your spending limit. Ask the person who invited you for more."
    return month, "The website reached its spending limit for this month. Ask the person who invited you."
