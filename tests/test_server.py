import time

import pytest
from fastapi.testclient import TestClient

from sponsorscout.demo import DemoClaude
from sponsorscout.server import create_app
from sponsorscout.store import Store
from tests.test_agents import DETAILS

OURS = {"x-sponsorscout": "1"}


@pytest.fixture
def page():
    return TestClient(create_app(Store(":memory:"), DemoClaude()), base_url="http://127.0.0.1", headers=OURS)


def wait(page, cid):
    for _ in range(100):
        campaign = page.get(f"/api/campaigns/{cid}").json()
        if campaign["run_status"] != "running":
            return campaign
        time.sleep(0.05)
    raise AssertionError("the run never ended")


def test_details_to_reviewed_pitch(page):
    cid = page.post("/api/campaigns", json=DETAILS).json()["id"]
    assert page.post(f"/api/campaigns/{cid}/run").status_code == 200
    campaign = wait(page, cid)
    lead = campaign["leads"][0]
    assert campaign["run_status"] == "finished" and lead["body"]
    changed = page.patch(f"/api/leads/{lead['id']}", json={"body": "Better words"}).json()
    assert changed["body"] == "Better words" and changed["edited"] == 1
    assert page.patch(f"/api/leads/{lead['id']}", json={"status": "approved"}).json()["status"] == "approved"
    text = page.get(f"/api/campaigns/{cid}/export.md").text
    assert "Better words" in text and "Harvest 5K" in text


def test_missing_details_are_refused(page):
    assert page.post("/api/campaigns", json={**DETAILS, "event_name": ""}).status_code == 422
    assert page.post("/api/campaigns", json={**DETAILS, "own_list": [], "find_count": 0}).status_code == 422


def test_other_websites_cannot_use_it(page):
    cid = page.post("/api/campaigns", json=DETAILS).json()["id"]
    assert page.post(f"/api/campaigns/{cid}/run", headers={"x-sponsorscout": ""}).status_code == 403
    assert page.get("/api/campaigns", headers={"host": "evil.example"}).status_code == 400


def test_two_runs_at_once_are_refused():
    page = TestClient(create_app(Store(":memory:"), DemoClaude(delay=0.1)), base_url="http://127.0.0.1", headers=OURS)
    cid = page.post("/api/campaigns", json=DETAILS).json()["id"]
    page.post(f"/api/campaigns/{cid}/run")
    assert page.post(f"/api/campaigns/{cid}/run").status_code == 409
    assert page.put(f"/api/campaigns/{cid}", json=DETAILS).status_code == 409
    page.post(f"/api/campaigns/{cid}/stop")
    campaign = wait(page, cid)
    assert campaign["run_status"] == "stopped" and "You stopped" in campaign["run_message"]


def test_unknown_things_are_404(page):
    assert page.get("/api/campaigns/99").status_code == 404
    assert page.patch("/api/leads/99", json={"status": "sent"}).status_code == 404
