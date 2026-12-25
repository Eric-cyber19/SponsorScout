"""The hosted version: strangers stay out, people can't see each other's events, and limits hold."""
import time
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from sponsorscout.access import Site
from sponsorscout.server import create_app
from sponsorscout.store import Store
from tests.test_agents import DETAILS, Spy

OWNER_CODE = "a-long-random-owner-code"


class Website:
    def __init__(self, monthly_limit=100, claude=None):
        self.store = Store(":memory:")
        self.app = create_app(self.store, claude or Spy(), Site(OWNER_CODE, monthly_limit))
        self.owner = self.visitor(OWNER_CODE)

    def visitor(self, code=None):
        page = TestClient(self.app, base_url="https://scout.example", headers={"x-sponsorscout": "1"})
        if code:
            assert page.post("/api/sign-in", json={"code": code}).status_code == 200
        return page

    def invite(self, name="Pat", spend_limit=5):
        return self.visitor(self.owner.post("/api/people", json={"name": name, "spend_limit": spend_limit}).json()["code"])


def add(page, **changes):
    return page.post("/api/campaigns", json={**DETAILS, **changes}).json()["id"]


def wait(page, cid):
    for _ in range(200):
        campaign = page.get(f"/api/campaigns/{cid}").json()
        if campaign["run_status"] != "running":
            return campaign
        time.sleep(0.02)
    raise AssertionError("the run never ended")


def test_strangers_get_nothing():
    site = Website()
    cid = add(site.owner)
    stranger = site.visitor()
    calls = [("GET", "/api/campaigns"), ("POST", "/api/campaigns"), ("POST", "/api/campaigns/open"), ("GET", "/api/people"),
             ("POST", "/api/people"), ("PATCH", "/api/people/1"), ("PUT", "/api/public"), ("DELETE", "/api/me"), ("POST", "/api/me/password"), ("PATCH", "/api/leads/1")]
    calls += [(m, f"/api/campaigns/{cid}{end}") for m, end in (
        ("GET", ""), ("PUT", ""), ("DELETE", ""), ("POST", "/run"), ("POST", "/stop"), ("GET", "/export.md"), ("GET", "/copy.json"))]
    for method, path in calls:
        assert stranger.request(method, path, json=DETAILS if method != "GET" else None).status_code == 401, path
    assert stranger.post("/api/sign-in", json={"code": "wrong"}).status_code == 401
    assert stranger.get("/api/status").json()["person"] is None


def test_every_route_was_considered():
    """A new route must be added to the checks here, or be one of the few that are open on purpose."""
    open_to_all = {"/api/health", "/api/status", "/api/sign-in", "/api/sign-out", "/api/key", "/api/sign-up", "/api/log-in", "/api/recover",
                   "/api/google/start", "/api/google/finish"}
    routes = {r.path for r in Website().app.routes if getattr(r, "path", "").startswith("/api")}
    assert routes - open_to_all == {
        "/api/people", "/api/people/{person_id}", "/api/public", "/api/me", "/api/me/password", "/api/campaigns", "/api/campaigns/open", "/api/campaigns/{campaign_id}",
        "/api/campaigns/{campaign_id}/run", "/api/campaigns/{campaign_id}/stop", "/api/leads/{lead_id}",
        "/api/campaigns/{campaign_id}/export.md", "/api/campaigns/{campaign_id}/copy.json"}


def test_people_cannot_see_or_touch_each_others_events():
    site = Website()
    ann, bob = site.invite("Ann"), site.invite("Bob")
    cid = add(ann)
    ann.post(f"/api/campaigns/{cid}/run")
    lead = wait(ann, cid)["leads"][0]["id"]
    for other in (bob, site.owner):
        assert other.get("/api/campaigns").json() == []
        for method, path in (("GET", ""), ("PUT", ""), ("DELETE", ""), ("POST", "/run"), ("POST", "/stop"),
                             ("GET", "/export.md"), ("GET", "/copy.json")):
            assert other.request(method, f"/api/campaigns/{cid}{path}", json=DETAILS if method == "PUT" else None).status_code == 404
        assert other.patch(f"/api/leads/{lead}", json={"body": "mine now"}).status_code == 404
    assert len(ann.get("/api/campaigns").json()) == 1


def test_only_the_owner_manages_people_and_nobody_sets_the_key():
    site = Website()
    pat = site.invite()
    assert pat.get("/api/people").status_code == 403
    assert pat.post("/api/people", json={"name": "Friend"}).status_code == 403
    assert pat.patch("/api/people/2", json={"spend_limit": 999}).status_code == 403
    for page in (pat, site.owner):
        assert page.post("/api/key", json={"key": "x"}).status_code == 403
        assert page.delete("/api/key").status_code == 403


def test_turning_someone_off_works_right_away():
    site = Website()
    pat = site.invite()
    site.owner.patch("/api/people/2", json={"active": False})
    assert pat.get("/api/campaigns").status_code == 401


def test_a_persons_limit_holds_across_runs_and_deleted_events():
    site = Website(claude=Spy(priced=True))
    pat = site.invite(spend_limit=2)
    for _ in range(6):
        cid = add(pat, max_cost=100, event_when=str(time.time()))  # new wording, so nothing is reused
        refused = pat.post(f"/api/campaigns/{cid}/run").status_code == 402
        wait(pat, cid)
        pat.delete(f"/api/campaigns/{cid}")
    assert refused
    spent = site.store.spent_by(2)
    assert 1 < spent <= 2.0001


def test_the_monthly_limit_covers_everyone_even_at_the_same_time():
    site = Website(monthly_limit=3, claude=Spy(priced=True))
    people = [site.invite(name, spend_limit=50) for name in ("A", "B", "C")] + [site.owner]
    events = [(p, add(p, max_cost=50, event_when=str(i))) for i, p in enumerate(people)]
    for p, cid in events:
        p.post(f"/api/campaigns/{cid}/run")
    for p, cid in events:
        wait(p, cid)
    assert 0 < site.store.spent_this_month() <= 3.0001


def test_one_run_at_a_time_per_person():
    claude = Spy()
    claude.delay = 0.1
    pat = Website(claude=claude).invite()
    first, second = add(pat), add(pat)
    pat.post(f"/api/campaigns/{first}/run")
    assert pat.post(f"/api/campaigns/{second}/run").status_code == 409
    pat.post(f"/api/campaigns/{first}/stop")
    wait(pat, first)


def test_a_saved_copy_can_be_opened_by_someone_else():
    site = Website()
    ann, bob = site.invite("Ann"), site.invite("Bob")
    cid = add(ann)
    ann.post(f"/api/campaigns/{cid}/run")
    before = wait(ann, cid)
    ann.patch(f"/api/leads/{before['leads'][0]['id']}", json={"body": "Edited", "status": "approved"})
    copy = ann.get(f"/api/campaigns/{cid}/copy.json").json()
    new = bob.post("/api/campaigns/open", json=copy).json()["id"]
    leads = bob.get(f"/api/campaigns/{new}").json()["leads"]
    assert len(leads) == len(before["leads"])
    assert leads[0]["body"] == "Edited" and leads[0]["status"] == "approved"
    assert bob.post("/api/campaigns/open", json={"details": {}, "leads": []}).status_code == 422


def test_cookie_is_locked_down_and_codes_are_not_stored():
    site = Website()
    page = site.visitor()
    cookie = page.post("/api/sign-in", json={"code": OWNER_CODE}).headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=strict" in cookie
    assert OWNER_CODE not in str(site.store.people())
    page.post("/api/sign-out")
    assert page.get("/api/campaigns").status_code == 401


def test_a_new_owner_code_replaces_the_old_one():
    store = Store(":memory:")
    for code in ("the-first-owner-code-abc", "the-second-owner-code-abc"):
        app = create_app(store, Spy(), Site(code))
    page = TestClient(app, base_url="https://scout.example", headers={"x-sponsorscout": "1"})
    assert page.post("/api/sign-in", json={"code": "the-first-owner-code-abc"}).status_code == 401
    assert page.post("/api/sign-in", json={"code": "the-second-owner-code-abc"}).status_code == 200


def test_a_weak_owner_code_will_not_start():
    with pytest.raises(SystemExit):
        Site("short")


def test_events_made_before_logins_still_open(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE campaigns (id INTEGER PRIMARY KEY, details TEXT NOT NULL, created TEXT, "
                "run_status TEXT NOT NULL DEFAULT 'not started', run_message TEXT NOT NULL DEFAULT '')")
    old.execute("INSERT INTO campaigns (details) VALUES ('{\"event_name\": \"Old one\"}')")
    old.commit()
    old.close()
    assert Store(path).campaigns()[0]["details"]["event_name"] == "Old one"


def go_public(site, free_each=1, free_month=10):
    answer = site.owner.put("/api/public", json={"public": True, "free_each": free_each, "free_month": free_month})
    assert answer.status_code == 200


PASSWORD = "a good long password"


def newcomer(site, email=None):
    page = site.visitor()
    site.emails = getattr(site, "emails", 0) + 1
    answer = page.post("/api/sign-up", json={"email": email or f"p{site.emails}@example.com", "password": PASSWORD})
    assert answer.status_code == 200
    page.recovery = answer.json()["recovery_code"]
    return page


def log_in(page, email="ann@example.com", password=PASSWORD, **more):
    return page.post("/api/log-in", json={"email": email, "password": password}, **more).status_code


def test_the_public_link_is_closed_until_the_owner_opens_it():
    site = Website()
    assert not site.visitor().get("/api/status").json()["public"]
    assert site.visitor().post("/api/sign-up", json={"email": "a@b.co", "password": PASSWORD}).status_code == 403
    settings = {"public": True, "free_each": 100, "free_month": 100}
    assert site.invite().put("/api/public", json=settings).status_code == 403
    go_public(site)
    assert site.visitor().get("/api/status").json()["public"]
    assert newcomer(site).put("/api/public", json=settings).status_code == 403


def test_people_from_the_same_public_link_see_only_their_own_events():
    site = Website()
    go_public(site)
    ann, bob = newcomer(site), newcomer(site)
    cid, golf = add(ann), add(site.owner, event_name="Owner's event")
    ann.post(f"/api/campaigns/{cid}/run")
    lead = wait(ann, cid)["leads"][0]["id"]
    for other in (bob, site.owner):
        for method, path in (("GET", ""), ("PUT", ""), ("DELETE", ""), ("POST", "/run"), ("POST", "/stop"),
                             ("GET", "/export.md"), ("GET", "/copy.json")):
            assert other.request(method, f"/api/campaigns/{cid}{path}", json=DETAILS if method == "PUT" else None).status_code == 404
        assert other.patch(f"/api/leads/{lead}", json={"body": "mine now"}).status_code == 404
    assert bob.get("/api/campaigns").json() == []
    assert ann.get(f"/api/campaigns/{golf}").status_code == 404
    assert [c["id"] for c in ann.get("/api/campaigns").json()] == [cid]
    assert [c["id"] for c in site.owner.get("/api/campaigns").json()] == [golf]


def test_the_owner_sees_only_how_many_visitors_there_are():
    site = Website()
    go_public(site)
    newcomer(site)
    data = site.owner.get("/api/people").json()
    assert data["visitors"] == 1 and [p["name"] for p in data["people"]] == ["Owner"]
    assert site.owner.patch("/api/people/2", json={"spend_limit": 50}).status_code == 404


def test_one_persons_results_are_never_reused_for_another():
    claude = Spy()
    site = Website(claude=claude)
    ann, bob = site.invite("Ann"), site.invite("Bob")
    for page in (ann, bob):
        cid = add(page)
        page.post(f"/api/campaigns/{cid}/run")
        assert not any(t["reused"] for t in wait(page, cid)["tasks"])


def test_an_account_opens_the_same_events_on_another_device():
    site = Website()
    go_public(site)
    ann = newcomer(site, "Ann@Example.com")
    cid = add(ann)
    phone = site.visitor()
    assert log_in(phone, " ann@example.COM ") == 200
    assert phone.get("/api/campaigns").json()[0]["id"] == cid
    assert log_in(site.visitor(), password="not the password") == 401
    assert log_in(site.visitor(), "nobody@example.com") == 401


def test_bad_sign_ups_are_refused():
    site = Website()
    go_public(site)
    ann = newcomer(site, "ann@example.com")
    for email, password, code in (("ann@example.com", PASSWORD, 409), ("ANN@example.com", PASSWORD, 409),
                                  ("not an email", PASSWORD, 422), ("b@example.com", "short", 422), ("b@example.com", "a" * 12, 422)):
        assert site.visitor().post("/api/sign-up", json={"email": email, "password": password}).status_code == code
    assert ann.post("/api/sign-up", json={"email": "two@example.com", "password": PASSWORD}).status_code == 409


def test_a_recovery_code_works_once_and_signs_everyone_else_out():
    site = Website()
    go_public(site)
    ann = newcomer(site, "ann@example.com")
    cid, page = add(ann), site.visitor()
    body = {"email": "ann@example.com", "password": "another long password"}
    assert page.post("/api/recover", json={**body, "recovery_code": "WRONG"}).status_code == 401
    answer = page.post("/api/recover", json={**body, "recovery_code": ann.recovery.lower().replace("-", " ")})
    assert answer.status_code == 200 and answer.json()["recovery_code"] != ann.recovery
    assert page.get("/api/campaigns").json()[0]["id"] == cid
    assert ann.get("/api/campaigns").status_code == 401
    assert site.visitor().post("/api/recover", json={**body, "recovery_code": ann.recovery}).status_code == 401
    assert log_in(site.visitor()) == 401 and log_in(site.visitor(), password="another long password") == 200


def test_changing_a_password_needs_the_current_one():
    site = Website()
    go_public(site)
    ann, thief = newcomer(site, "ann@example.com"), site.visitor()
    log_in(thief)
    new = {"password": "another long password"}
    assert ann.post("/api/me/password", json={**new, "current": "wrong"}).status_code == 401
    assert ann.post("/api/me/password", json={**new, "current": PASSWORD}).status_code == 200
    assert ann.get("/api/campaigns").status_code == 200 and thief.get("/api/campaigns").status_code == 401
    assert site.invite().post("/api/me/password", json={**new, "current": "x"}).status_code == 403


def test_guessing_is_stopped_without_locking_the_real_person_out():
    site = Website()
    go_public(site)
    newcomer(site, "ann@example.com")
    bad, home = {"cf-connecting-ip": "6.6.6.6"}, {"cf-connecting-ip": "1.1.1.1"}
    codes = [log_in(site.visitor(), password=f"guess {i}", headers=bad) for i in range(11)]
    assert codes == [401] * 10 + [429]
    assert log_in(site.visitor(), headers=bad) == 429
    assert log_in(site.visitor(), headers=home) == 200


def test_people_who_came_by_a_link_can_make_an_account_and_keep_their_events():
    site = Website()
    code = site.owner.post("/api/people", json={"name": "Pat", "spend_limit": 5}).json()["code"]
    pat, golf = site.visitor(code), add(site.owner)
    cid = add(pat)
    assert pat.post("/api/sign-up", json={"email": "pat@example.com", "password": PASSWORD}).status_code == 200
    assert pat.get("/api/campaigns").json()[0]["id"] == cid
    assert site.visitor().post("/api/sign-in", json={"code": code}).status_code == 401  # the old link is spent
    assert site.owner.post("/api/sign-up", json={"email": "pat@example.com", "password": PASSWORD}).status_code == 409
    assert site.owner.post("/api/sign-up", json={"email": "owner@example.com", "password": PASSWORD}).status_code == 200
    laptop = site.visitor()
    assert log_in(laptop, "owner@example.com") == 200
    assert laptop.get("/api/people").status_code == 200 and laptop.get("/api/campaigns").json()[0]["id"] == golf
    assert site.visitor(OWNER_CODE).get("/api/people").status_code == 200  # the owner code still works
    site.owner.patch("/api/people/2", json={"active": False})
    assert log_in(site.visitor(), "pat@example.com") == 401


def test_passwords_and_codes_are_never_stored_or_sent_back():
    site = Website()
    go_public(site)
    ann = newcomer(site, "ann@example.com")
    saved = str(site.store._rows("SELECT * FROM people"))
    assert PASSWORD not in saved and ann.recovery not in saved
    for page, path in ((ann, "/api/status"), (site.owner, "/api/people")):
        text = page.get(path).text
        assert "$" not in text and "hash" not in text
    assert "ann@example.com" not in site.owner.get("/api/people").text


def test_a_visitor_can_delete_everything():
    site = Website()
    go_public(site)
    ann = newcomer(site, "ann@example.com")
    cid = add(ann)
    assert ann.delete("/api/me").status_code == 200
    assert ann.get("/api/campaigns").status_code == 401
    assert log_in(site.visitor()) == 401
    assert site.store.campaign(cid) is None
    assert newcomer(site).get("/api/campaigns").json() == []
    assert site.owner.delete("/api/me").status_code == 403


def test_a_free_run_finishes_whole_pitches_and_says_what_is_left():
    site = Website()
    go_public(site, free_each=1)
    ann = newcomer(site)
    cid = add(ann, own_list=[], find_count=10, max_cost=50)
    ann.post(f"/api/campaigns/{cid}/run")
    event = wait(ann, cid)
    assert [b["outcome"] for b in event["leads"]] == ["drafted"] * 2
    assert "2 businesses" in event["run_message"]


def test_free_limits_hold_for_each_visitor_and_for_all_of_them():
    site = Website(claude=Spy(priced=True))
    go_public(site, free_each=1.5, free_month=4)
    pages = [newcomer(site) for _ in range(6)]
    for _ in range(3):
        started = []
        for i, page in enumerate(pages):
            cid = add(page, max_cost=100, event_when=str(time.time()))
            page.post(f"/api/campaigns/{cid}/run")
            started.append((page, cid))
        for page, cid in started:
            wait(page, cid)
    assert all(site.store.spent_by(i) <= 1.5001 for i in range(2, 8))
    assert 2 < site.store.spent_this_month(visitors_only=True) <= 4.0001
    refused = pages[-1].post(f"/api/campaigns/{cid}/run")
    assert refused.status_code == 402 and "free" in refused.json()["detail"]
    own = add(site.owner)
    assert site.owner.post(f"/api/campaigns/{own}/run").status_code == 200  # the owner still has room
    wait(site.owner, own)


def test_a_script_cannot_make_endless_visitors_or_events():
    site = Website()
    go_public(site)
    codes = [site.visitor().post("/api/sign-up", json={"email": f"bot{i}@example.com", "password": PASSWORD},
                                       headers={"cf-connecting-ip": "1.2.3.4"}).status_code for i in range(21)]
    assert codes == [200] * 20 + [429]
    ann = newcomer(site)
    for _ in range(10):
        add(ann)
    assert ann.post("/api/campaigns", json=DETAILS).status_code == 409
    assert ann.post("/api/sign-in", content=b"x" * 600_000).status_code == 413
    assert ann.post("/api/sign-in", content=iter([b"x"])).status_code == 413  # size not declared


def test_a_site_made_before_the_public_link_still_opens(tmp_path):
    import sqlite3
    path = tmp_path / "site.db"
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE people (id INTEGER PRIMARY KEY, name TEXT NOT NULL, code_hash TEXT NOT NULL UNIQUE, "
                "spend_limit REAL NOT NULL, is_owner INTEGER NOT NULL DEFAULT 0, active INTEGER NOT NULL DEFAULT 1, created TEXT)")
    old.execute("INSERT INTO people (name, code_hash, spend_limit, is_owner) VALUES ('Owner', 'x', 0, 1)")
    old.commit()
    old.close()
    assert Store(path).people()[0]["visitor"] == 0


# Google sign-in. A made-up key signs the notes, in place of Google's.
CLIENT = "site.apps.googleusercontent.com"


@pytest.fixture
def sign(monkeypatch):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from google.auth import crypt, jwt
    from google.oauth2 import id_token

    def pair():
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        private = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                                    serialization.NoEncryption())
        public = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        return crypt.RSASigner.from_string(private, "k1"), public.decode()

    (googles, public), (forgers, _) = pair(), pair()
    monkeypatch.setattr(id_token, "_fetch_certs", lambda *_: {"k1": public})

    def note(nonce, sub="1", email="ann@gmail.com", forged=False, **changes):
        now = int(time.time())
        claims = {"iss": "https://accounts.google.com", "aud": CLIENT, "sub": sub, "email": email, "email_verified": True,
                  "iat": now, "exp": now + 3600, "nonce": nonce, **changes}
        return jwt.encode(forgers if forged else googles, claims).decode()
    return note


def google_site(public=True):
    site = Website()
    site.app = create_app(site.store, Spy(), Site(OWNER_CODE, 100, google_client_id=CLIENT, address="https://scout.example"))
    site.owner = site.visitor(OWNER_CODE)
    if public:
        go_public(site)
    return site


def google_in(page, sign, **who):
    from urllib.parse import parse_qs, urlparse
    asked = parse_qs(urlparse(page.post("/api/google/start").json()["go_to"]).query)
    assert asked["redirect_uri"] == ["https://scout.example/"] and asked["scope"] == ["openid email"]
    return page.post("/api/google/finish", json={"credential": sign(asked["nonce"][0], **who)}).status_code


def test_google_makes_an_account_and_opens_it_again_later(sign):
    site = google_site()
    ann = site.visitor()
    assert google_in(ann, sign) == 200
    cid, phone = add(ann), site.visitor()
    assert google_in(phone, sign, email="new-address@gmail.com") == 200  # the same Google person
    assert phone.get("/api/campaigns").json()[0]["id"] == cid
    bob = site.visitor()
    assert google_in(bob, sign, sub="2", email="bob@gmail.com") == 200
    assert bob.get("/api/campaigns").json() == []
    assert log_in(site.visitor(), "ann@gmail.com", "") == 401
    assert site.visitor().post("/api/recover", json={"email": "ann@gmail.com", "recovery_code": "", "password": PASSWORD}).status_code == 401


@pytest.mark.parametrize("bad", [{"forged": True}, {"aud": "another-site"}, {"iss": "https://evil.example"}, {"exp": 1_000_000},
                                 {"nonce": "from another browser"}, {"email_verified": False}])
def test_a_fake_or_stolen_google_answer_is_refused(sign, bad):
    site = google_site()
    page = site.visitor()
    page.post("/api/google/start")
    nonce = page.cookies["sponsorscout-google"]
    assert page.post("/api/google/finish", json={"credential": sign(**{"nonce": nonce, **bad})}).status_code == 401
    assert page.get("/api/campaigns").status_code == 401
    assert site.visitor().post("/api/google/finish", json={"credential": sign(nonce)}).status_code == 401  # stolen
    assert page.post("/api/google/finish", json={"credential": "nonsense"}).status_code == 401


def test_someone_who_signed_up_with_your_email_is_shut_out_when_you_arrive(sign):
    site = google_site()
    squatter = newcomer(site, "ann@gmail.com")
    ann = site.visitor()
    assert google_in(ann, sign) == 200
    assert squatter.get("/api/campaigns").status_code == 401
    assert log_in(site.visitor(), "ann@gmail.com") == 401
    assert ann.get("/api/status").json()["person"]["has_password"] is False


def test_google_cannot_take_over_an_address_it_does_not_run_or_the_owners_account(sign):
    site = google_site()
    newcomer(site, "ann@school.edu")
    assert google_in(site.visitor(), sign, email="ann@school.edu") == 409
    assert google_in(site.visitor(), sign, email="ann@school.edu", hd="school.edu") == 200
    site.owner.post("/api/sign-up", json={"email": "owner@gmail.com", "password": PASSWORD})
    assert google_in(site.visitor(), sign, sub="9", email="owner@gmail.com") == 409


def test_connecting_google_keeps_the_password_and_events(sign):
    site = google_site()
    golf = add(site.owner)
    assert google_in(site.owner, sign, sub="9", email="owner@gmail.com") == 200
    laptop = site.visitor()
    assert google_in(laptop, sign, sub="9", email="owner@gmail.com") == 200
    assert laptop.get("/api/people").status_code == 200 and laptop.get("/api/campaigns").json()[0]["id"] == golf
    assert site.visitor(OWNER_CODE).get("/api/people").status_code == 200
    ann = newcomer(site, "ann@school.edu")
    assert google_in(ann, sign, sub="9", email="owner@gmail.com") == 409  # already someone else's
    assert google_in(ann, sign, sub="3", email="ann.other@gmail.com") == 200
    assert log_in(site.visitor(), "ann@school.edu") == 200


def test_google_respects_a_closed_site_and_stays_off_until_set_up(sign):
    assert google_in(google_site(public=False).visitor(), sign) == 403
    site = Website()
    assert site.visitor().post("/api/google/start").status_code == 403
    assert site.visitor().get("/api/status").json()["google"] is False


def test_a_deleted_google_account_starts_empty_next_time(sign):
    site = google_site()
    ann = site.visitor()
    google_in(ann, sign)
    add(ann)
    assert ann.delete("/api/me").status_code == 200
    assert google_in(ann, sign) == 200
    assert ann.get("/api/campaigns").json() == []


def test_anyone_can_read_the_privacy_page():
    assert "Deleting it" in Website().visitor().get("/privacy.html").text


def test_home_shows_what_is_waiting_on_you():
    site = Website()
    ann = site.invite("Ann")
    cid = add(ann)
    ann.post(f"/api/campaigns/{cid}/run")
    lead = next(b for b in wait(ann, cid)["leads"] if b["body"])["id"]

    def waiting():
        [event] = ann.get("/api/campaigns").json()
        return [kind for kind, leads in event["to_do"].items() if lead in [b["id"] for b in leads]], event["counts"]

    def change(**fields):
        return ann.patch(f"/api/leads/{lead}", json=fields).json()

    assert waiting()[0] == ["review"]
    change(status="approved")
    assert waiting()[0] == ["send"]
    assert change(status="sent")["edited"] == 0
    assert waiting()[0] == [] and waiting()[1]["sent"] == 1  # too soon to follow up
    site.store.update_lead(lead, sent_on=(date.today() - timedelta(days=6)).isoformat())
    assert waiting()[0] == []
    site.store.update_lead(lead, sent_on=(date.today() - timedelta(days=7)).isoformat())
    assert waiting()[0] == ["follow up"]
    copy = ann.get(f"/api/campaigns/{cid}/copy.json").json()
    new = ann.post("/api/campaigns/open", json=copy).json()["id"]
    assert ann.get("/api/campaigns").json()[0]["to_do"]["follow up"], "a saved copy keeps the day it was sent"
    ann.delete(f"/api/campaigns/{new}")
    change(followed_up=True)
    assert waiting()[0] == []
    change(status="said yes")
    assert waiting()[1]["said yes"] == 1 and waiting()[1]["sent"] == 0


def test_events_from_before_the_home_page_still_open(tmp_path):
    path = tmp_path / "old.db"
    old = Store(path)
    cid = old.add_campaign(DETAILS)
    old.add_lead(cid, "yours", {"key": "a", "name": "A", "why": "", "ask": ""})
    old.update_lead(old.leads(cid)[0]["id"], status="sent", body="Hi")
    old.db.executescript("ALTER TABLE leads DROP COLUMN sent_on; ALTER TABLE leads DROP COLUMN followed_up;")
    old.db.close()
    for _ in range(2):
        [lead] = Store(path).leads(cid)
        assert lead["body"] == "Hi" and lead["sent_on"] == date.today().isoformat() and lead["followed_up"] == 0
