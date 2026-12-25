"""Where the user's Claude API key lives: in memory, or in the computer's own password store."""
import os

import keyring
import keyring.errors

SERVICE = "SponsorScout"
_in_memory = None


def get():
    if _in_memory:
        return _in_memory
    if key := os.environ.get("SPONSORSCOUT_API_KEY"):
        return key
    try:
        return keyring.get_password(SERVICE, "claude")
    except keyring.errors.KeyringError:
        return None


def save(key, remember):
    """Return True if it will still be there next time."""
    global _in_memory
    _in_memory = key
    if not remember:
        return False
    try:
        keyring.set_password(SERVICE, "claude", key)
        return True
    except keyring.errors.KeyringError:
        return False


def forget():
    global _in_memory
    _in_memory = None
    try:
        keyring.delete_password(SERVICE, "claude")
    except keyring.errors.KeyringError:
        pass
