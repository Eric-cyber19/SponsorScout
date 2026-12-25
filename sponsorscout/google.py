"""Sign in with Google. Google sends the browser back with a signed note saying who the person is.

Only the site's public client ID is needed, so there is no Google secret to keep.
"""
from dataclasses import dataclass
from urllib.parse import urlencode

from google.auth.exceptions import GoogleAuthError
from google.auth.transport import requests
from google.oauth2 import id_token

PAGE = "https://accounts.google.com/o/oauth2/v2/auth"


@dataclass
class GooglePerson:
    id: str  # Google's number for them, which never changes
    email: str
    owns_email: bool  # Google runs this address, so whoever signs in is its real owner


def page_address(client_id, return_to, nonce):
    return PAGE + "?" + urlencode({"client_id": client_id, "redirect_uri": return_to, "response_type": "id_token",
                                   "scope": "openid email", "nonce": nonce, "prompt": "select_account"})


def read(credential, client_id, nonce) -> GooglePerson | None:
    """None unless Google signed it, for this website, for the sign-in this browser started, a moment ago."""
    try:
        # Checks the signature, the time, who signed it and which website it is for.
        note = id_token.verify_oauth2_token(credential, requests.Request(), client_id, clock_skew_in_seconds=10)
    except (ValueError, GoogleAuthError):
        return None
    if not nonce or note.get("nonce") != nonce or not note.get("email") or not note.get("email_verified"):
        return None
    email = note["email"].strip().lower()
    # https://developers.google.com/identity/gsi/web/guides/verify-google-id-token
    return GooglePerson(note["sub"], email, email.endswith("@gmail.com") or bool(note.get("hd")))
