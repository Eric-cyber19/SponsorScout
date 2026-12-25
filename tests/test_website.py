"""The hosted version: strangers stay out, people can't see each other's events, and limits hold."""
import time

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
             ("POST", "/api/people"), ("PATCH", "/api/people/1"), ("PATCH", "/api/leads/1")]
    calls += [(m, f"/api/campaigns/{cid}{end}") for m, end in (
        ("GET", ""), ("PUT", ""), ("DELETE", ""), ("POST", "/run"), ("POST", "/stop"), ("GET", "/export.md"), ("GET", "/copy.json"))]
    for method, path in calls:
        assert stranger.request(method, path, json=DETAILS if method != "GET" else None).status_code == 401, path
    assert stranger.post("/api/sign-in", json={"code": "wrong"}).status_code == 401
    assert stranger.get("/api/status").json()["person"] is None


def test_every_route_was_considered():
    """A new route must be added to the checks here, or be one of the few that are open on purpose."""
    open_to_all = {"/api/health", "/api/status", "/api/sign-in", "/api/sign-out", "/api/key"}
    routes = {r.path for r in Website().app.routes if getattr(r, "path", "").startswith("/api")}
    assert routes - open_to_all == {
        "/api/people", "/api/people/{person_id}", "/api/campaigns", "/api/campaigns/open", "/api/campaigns/{campaign_id}",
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
    spent = pat.get("/api/status").json()["person"]["spent"]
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
