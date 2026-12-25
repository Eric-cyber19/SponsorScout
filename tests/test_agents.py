import json

import anthropic
import httpx2
import pytest
from pydantic import ValidationError

from sponsorscout.agents import RESERVE, Agents, drop_unseen_leads, drop_unseen_sources, total
from sponsorscout.campaign import Campaign, Weights
from sponsorscout.demo import DemoClaude
from sponsorscout.graph import run
from sponsorscout.llm import BadAnswer, Claude, SetupError, Usage
from sponsorscout.models import CRITERIA, Profile
from sponsorscout.store import Budget, Store

DETAILS = dict(
    organization="Riverside Food Bank", sender_name="Sam Lee", area="Dayton, Ohio", event_name="Harvest 5K",
    audience="300 runners and families", needs="Water, race shirts, cash", offers=["Logo on the race shirt"],
    find_count=3, past_sponsors=["Corner Cafe gave coffee in 2025"],
    own_list=["Corner Cafe | Gave coffee last year | Coffee", "Big Bank", "Hilltop Pub | Off limits: a bar",
              "Far Away Co | Weak fit", "the big bank, LLC"])


class Spy(DemoClaude):
    """Demo replies, plus failures and costs on request."""

    def __init__(self, fail=None, times=0, priced=False):
        super().__init__()
        self.fail, self.times, self.priced, self.calls, self.prompts = fail, times, priced, [], []

    def ask(self, *, agent, prompt, usage, **rest):
        self.calls.append(agent)
        self.prompts.append((agent, prompt))
        usage.cost += RESERVE[agent] if self.priced else 0
        if self.fail and self.fail in prompt and self.times:
            self.times -= 1
            raise BadAnswer("test failure")
        return super().ask(agent=agent, prompt=prompt, usage=usage, **rest)


def go(claude, store=None, campaign_id=None, cap=100, **changes):
    store, campaign = store or Store(":memory:"), Campaign(**{**DETAILS, **changes})
    campaign_id = campaign_id or store.add_campaign(campaign.model_dump())
    run(campaign, campaign_id, claude, store, Budget(cap))
    return store, campaign_id


def outcomes(store, campaign_id):
    return {b["name"]: b["outcome"] for b in store.leads(campaign_id)}


def test_any_event_goes_from_details_to_drafts():
    store, cid = go(Spy())
    assert outcomes(store, cid) == {
        "Corner Cafe": "drafted", "Big Bank": "drafted", "Far Away Co": "low score", "Hilltop Pub": "off limits",
        "Demo Business 5": "drafted", "Demo Business 6": "drafted", "Demo Business 7": "drafted"}
    assert store.leads(cid)[-1]["name"] == "Hilltop Pub"
    assert store.campaign(cid)["run_status"] == "finished"


def test_every_agent_gets_the_users_own_details():
    claude = Spy()
    go(claude, needs="A bouncy castle", own_list_note="Our list came from a school fair.")
    for agent, prompt in claude.prompts:
        assert "Dayton" in prompt and "school fair" in prompt
        assert agent == "research" or "bouncy castle" in prompt


def test_the_code_itself_knows_nothing_about_one_chapter():
    from pathlib import Path
    import sponsorscout
    code = "".join(p.read_text(encoding="utf-8") for p in Path(sponsorscout.__file__).parent.glob("*.py")).lower()
    for word in ("delta upsilon", "lehigh", "eric", "bethlehem", "golf", "fraternity"):
        assert f" {word}" not in code


def test_own_list_only_needs_no_search():
    claude = Spy()
    store, cid = go(claude, find_count=0)
    assert "find" not in claude.calls and len(store.leads(cid)) == 4


def test_find_only_needs_no_list():
    store, cid = go(Spy(), own_list=[])
    assert len(store.leads(cid)) == 3


def test_asking_for_more_later_adds_only_the_missing_ones():
    store, cid = go(Spy())
    go(Spy(), store, cid, find_count=5)
    assert sum(b["origin"] == "found" for b in store.leads(cid)) == 5


def test_one_failure_is_retried_and_recovers():
    store, cid = go(Spy('"name": "Big Bank"', times=1), find_count=0)
    task = next(t for t in store.tasks(cid) if t["business"] == "Big Bank")
    assert (task["status"], task["attempts"]) == ("done", 2)


def test_two_failures_are_shown_and_do_not_stop_the_rest():
    store, cid = go(Spy('"name": "Big Bank"', times=2), find_count=0)
    assert outcomes(store, cid)["Big Bank"] == "research failed"
    assert outcomes(store, cid)["Corner Cafe"] == "drafted"
    assert store.campaign(cid)["run_message"].startswith("1 of the businesses")
    assert any("test failure" in (t["error"] or "") for t in store.tasks(cid))


def test_cost_cap_stops_and_a_second_run_continues():
    store, cid = go(Spy(priced=True), cap=1.5)
    assert sum(t["cost"] for t in store.tasks(cid)) <= 1.5001
    assert store.campaign(cid)["run_status"] == "stopped" and "Cost cap" in store.campaign(cid)["run_message"]
    go(Spy(), store, cid)
    assert store.campaign(cid)["run_status"] == "finished"
    assert sum(o == "drafted" for o in outcomes(store, cid).values()) == 5


def test_running_again_pays_for_nothing_new():
    store, cid = go(Spy())
    second = Spy()
    go(second, store, cid)
    assert second.calls == []


def test_edited_and_decided_pitches_survive_another_run():
    store, cid = go(Spy())
    leads = {b["name"]: b["id"] for b in store.leads(cid)}
    store.update_lead(leads["Corner Cafe"], body="My own words", edited=1)
    store.update_lead(leads["Big Bank"], status="sent")
    claude = Spy()
    go(claude, store, cid, event_when="A new date", own_list=[])
    after = {b["name"]: b for b in store.leads(cid)}
    assert after["Corner Cafe"]["body"] == "My own words" and after["Big Bank"]["status"] == "sent"
    assert "Far Away Co" not in after  # taken off the list, and nobody had touched it
    assert not any('"business": "Big Bank"' in p for _, p in claude.prompts)


def test_an_edit_made_during_a_run_is_not_overwritten():
    store = Store(":memory:")

    class Editing(Spy):
        def ask(self, *, agent, prompt, **rest):
            if agent == "draft" and "Corner Cafe" in json.loads(prompt)["business"]:
                lead = next(b for b in store.leads(1) if b["name"] == "Corner Cafe")
                store.update_lead(lead["id"], body="Typed just now", edited=1)
            return super().ask(agent=agent, prompt=prompt, **rest)

    go(Editing(), store)
    assert next(b for b in store.leads(1) if b["name"] == "Corner Cafe")["body"] == "Typed just now"


def test_a_bad_key_is_explained():
    class NoKey(Spy):
        def check(self):
            raise SetupError("The Claude API didn't accept your key.")
    store = Store(":memory:")
    with pytest.raises(SetupError):
        go(NoKey(), store)
    assert "key" in store.campaign(1)["run_message"]


def test_an_account_limit_stops_the_run_and_says_why():
    class NoMoney(Spy):
        def ask(self, *, agent, **rest):
            if agent == "score":
                self.calls.append(agent)
                raise anthropic.BadRequestError(
                    "You have reached your specified API usage limits.", body=None,
                    response=httpx2.Response(400, request=httpx2.Request("POST", "https://api.anthropic.com")))
            return super().ask(agent=agent, **rest)

    claude = NoMoney()
    store, cid = go(claude)
    campaign = store.campaign(cid)
    assert campaign["run_status"] == "stopped" and "spending limit" in campaign["run_message"]
    assert claude.calls.count("score") <= 4  # only the ones already on their way
    go(Spy(), store, cid)
    assert store.campaign(cid)["run_status"] == "finished"


def test_closing_mid_run_is_recovered(tmp_path):
    store = Store(tmp_path / "t.db")
    cid = store.add_campaign(DETAILS)
    store.start_run(cid)
    assert not store.start_run(cid)
    assert Store(tmp_path / "t.db").campaign(cid)["run_status"] == "stopped"


def test_made_up_sources_and_businesses_are_dropped():
    seen = '{"url": "https://a.com/x"}'
    real, fake = "https://a.com/x", "https://b.com"
    profile = {"facts": [{"fact": "real", "source_url": real}, {"fact": "fake", "source_url": fake}],
               "sponsorship_history": [], "not_confirmed": []}
    drop_unseen_sources(profile, seen)
    assert [f["fact"] for f in profile["facts"]] == ["real"] and "fake" in profile["not_confirmed"][0]
    found = {"businesses": [{"name": "A", "source_url": real}, {"name": "B", "source_url": fake}]}
    drop_unseen_leads(found, seen)
    assert [b["name"] for b in found["businesses"]] == ["A"]
    with pytest.raises(BadAnswer):
        drop_unseen_leads({"businesses": [{"name": "B", "source_url": fake}]}, seen)


def test_weights():
    points = {c: {"points": 5 if c == "past_support" else 0} for c in CRITERIA}
    assert total(points, Weights()) == 30
    with pytest.raises(ValidationError):
        Weights(past_support=50)


def test_warnings():
    agents = Agents(None, None, None, Campaign(**{**DETAILS, "flag_words": ["beer"]}), 1)
    for name, flagged in (("Big Bank", True), ("The Corner Cafe", False)):
        pitch = {"subject": "", "body": "Thank you for being a sponsor. Would you do it again?",
                 "follow_up": "Free beer!", "thank_you": "", "check_before_sending": []}
        agents.add_warnings(pitch, name)
        assert any("WRONG THANK-YOU" in c for c in pitch["check_before_sending"]) is flagged
        assert any('"beer"' in c for c in pitch["check_before_sending"])


def test_real_client_request_pause_and_cost():
    """The real SDK against a fake server: request shape, resuming a paused search, and pricing."""
    profile = DemoClaude().ask(agent="research", system="", shape=Profile, usage=Usage(),
                               prompt=json.dumps({"business": {"why": ""}}))[0]
    found = {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1", "content": [
        {"type": "web_search_result", "url": "https://a.com/x", "title": "A", "encrypted_content": "x"}]}
    replies = [("pause_turn", [found]), ("end_turn", [{"type": "text", "text": json.dumps(profile)}])]
    sent = []

    def server(request):
        sent.append(json.loads(request.content))
        stop, content = replies[len(sent) - 1]
        return httpx2.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-sonnet-5-6",
            "stop_reason": stop, "stop_sequence": None, "content": content,
            "usage": {"input_tokens": 1000, "output_tokens": 100,
                      "server_tool_use": {"web_search_requests": 1, "web_fetch_requests": 0}}})

    claude = Claude.__new__(Claude)
    claude.client = anthropic.Anthropic(api_key="test", http_client=anthropic.DefaultHttpxClient(
        transport=httpx2.MockTransport(server)))
    usage = Usage()
    answer, seen = claude.ask(agent="research", system="s", prompt="p", shape=Profile, usage=usage, web=6)
    assert answer == profile and "https://a.com/x" in seen
    assert sent[1]["messages"][1]["role"] == "assistant"
    assert sent[0]["tools"][0]["max_uses"] == 6
    assert sent[0]["output_config"]["format"]["schema"]["additionalProperties"] is False
    assert usage.searches == 2
    assert round(usage.cost, 4) == round(2 * (1000 * 2 + 100 * 10) / 1e6 + 0.02, 4)
