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
             ("POST", "/api/people"), ("PATCH", "/api/people/1"), ("PUT", "/api/public"), ("DELETE", "/api/me"), ("POST", "/api/me/link"), ("PATCH", "/api/leads/1")]
    calls += [(m, f"/api/campaigns/{cid}{end}") for m, end in (
        ("GET", ""), ("PUT", ""), ("DELETE", ""), ("POST", "/run"), ("POST", "/stop"), ("GET", "/export.md"), ("GET", "/copy.json"))]
    for method, path in calls:
        assert stranger.request(method, path, json=DETAILS if method != "GET" else None).status_code == 401, path
    assert stranger.post("/api/sign-in", json={"code": "wrong"}).status_code == 401
    assert stranger.get("/api/status").json()["person"] is None


def test_every_route_was_considered():
    """A new route must be added to the checks here, or be one of the few that are open on purpose."""
    open_to_all = {"/api/health", "/api/status", "/api/sign-in", "/api/sign-out", "/api/key", "/api/start"}
    routes = {r.path for r in Website().app.routes if getattr(r, "path", "").startswith("/api")}
    assert routes - open_to_all == {
        "/api/people", "/api/people/{person_id}", "/api/public", "/api/me", "/api/me/link", "/api/campaigns", "/api/campaigns/open", "/api/campaigns/{campaign_id}",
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


def newcomer(site):
    page = site.visitor()
    assert page.post("/api/start").status_code == 200
    return page


def test_the_public_link_is_closed_until_the_owner_opens_it():
    site = Website()
    assert not site.visitor().get("/api/status").json()["public"]
    assert site.visitor().post("/api/start").status_code == 403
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


def test_a_private_link_brings_the_events_back_and_replaces_the_old_one():
    site = Website()
    go_public(site)
    ann = newcomer(site)
    cid = add(ann)
    first, second = (ann.post("/api/me/link").json()["code"] for _ in range(2))
    assert site.visitor().post("/api/sign-in", json={"code": first}).status_code == 401
    phone = site.visitor(second)
    assert phone.get("/api/campaigns").json()[0]["id"] == cid
    assert ann.get("/api/campaigns").status_code == 200  # still signed in here
    assert site.owner.post("/api/me/link").status_code == 403


def test_starting_twice_keeps_the_same_events():
    site = Website()
    go_public(site)
    ann = newcomer(site)
    add(ann)
    ann.post("/api/start")
    assert len(ann.get("/api/campaigns").json()) == 1


def test_a_visitor_can_delete_everything():
    site = Website()
    go_public(site)
    ann = newcomer(site)
    cid, code = add(ann), ann.post("/api/me/link").json()["code"]
    assert ann.delete("/api/me").status_code == 200
    assert ann.get("/api/campaigns").status_code == 401
    assert site.visitor().post("/api/sign-in", json={"code": code}).status_code == 401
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
    codes = [site.visitor().post("/api/start", headers={"cf-connecting-ip": "1.2.3.4"}).status_code for _ in range(21)]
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
