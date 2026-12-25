"""The orchestrator: find businesses, research them, score them, then draft for the good fits."""
import operator
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from .agents import Agents, total
from .store import untouched

PARALLEL = 4


class State(TypedDict, total=False):
    leads: list[dict]
    researched: Annotated[list[dict], operator.add]
    scored: Annotated[list[dict], operator.add]


def build(agents: Agents, store, campaign_id):
    campaign = agents.campaign

    def find(state):
        store.sync_own_list(campaign_id, campaign.own_businesses())
        have = store.leads(campaign_id)
        missing = campaign.find_count - sum(b["origin"] == "found" for b in have)
        if missing > 0:
            for lead in agents.find(missing, [b["name"] for b in have]):
                store.add_lead(campaign_id, "found", lead)
        return {"leads": [b for b in store.leads(campaign_id) if untouched(b)]}

    def save(lead, **fields):
        # The user may have edited or decided on this one while the agents were working.
        if untouched(store.lead(lead["id"])):
            store.update_lead(lead["id"], **fields)

    def research(lead):
        profile = agents.research(lead)
        outcome = "research failed" if not profile else "off limits" if profile["off_limits"] == "yes" else "researched"
        # Clear older results, so a changed event never shows a pitch written for the old one.
        save(lead, profile=profile, outcome=outcome, score=None, total=None,
             subject="", body="", follow_up="", thank_you="", checks=None)
        return {"researched": [{**lead, "profile": profile, "outcome": outcome}]}

    def score(lead):
        result = agents.score(lead, lead["profile"])
        points = total(result, campaign.weights) if result else None
        outcome = "scoring failed" if not result else "low score" if points < campaign.min_score else "scored"
        save(lead, score=result, total=points, outcome=outcome)
        return {"scored": [{**lead, "score": result, "outcome": outcome}]}

    def draft(lead):
        pitch = agents.draft(lead, lead["profile"])
        if pitch:
            save(lead, outcome="drafted", subject=pitch["subject"], body=pitch["body"], follow_up=pitch["follow_up"],
                 thank_you=pitch["thank_you"], checks=pitch["check_before_sending"])
        else:
            save(lead, outcome="drafting failed")
        return {}

    def to(step, field, outcome=None):
        def route(state):
            return [Send(step, b) for b in state.get(field, []) if outcome in (None, b["outcome"])] or END
        return route

    g = StateGraph(State)
    g.add_node("find", find)
    g.add_node("research", research)
    g.add_node("all_researched", lambda state: {})
    g.add_node("score", score)
    g.add_node("all_scored", lambda state: {})
    g.add_node("draft", draft)
    g.add_edge(START, "find")
    g.add_conditional_edges("find", to("research", "leads"), ["research", END])
    g.add_edge("research", "all_researched")
    g.add_conditional_edges("all_researched", to("score", "researched", "researched"), ["score", END])
    g.add_edge("score", "all_scored")
    g.add_conditional_edges("all_scored", to("draft", "scored", "scored"), ["draft", END])
    g.add_edge("draft", END)
    return g.compile()


def run(campaign, campaign_id, claude, store, budget):
    """Run the whole swarm once and record how it ended. Never raises for problems the user can fix."""
    try:
        claude.check()
        agents = Agents(claude, store, budget, campaign, campaign_id)
        build(agents, store, campaign_id).invoke({}, {"max_concurrency": PARALLEL})
    except Exception as e:
        store.end_run(campaign_id, "stopped", str(e))
        raise
    if agents.ran_out:
        store.end_run(campaign_id, "stopped", agents.ran_out)
        return
    failed = sum("failed" in b["outcome"] for b in store.leads(campaign_id))
    store.end_run(campaign_id, "finished", f"{failed} of the businesses couldn't be finished. "
                  "Start the agents again to retry them." if failed else "")
