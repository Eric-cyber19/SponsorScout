"""The web page. It has no way to send a message to a business.

It runs in one of two ways. On your own computer it only listens to that computer and needs no login.
As a website (when `site` is given) everyone needs an invite, sees only their own events, and has a spending limit.
"""
import threading
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import access, export, keys
from .campaign import Campaign, key as business_key
from .graph import run
from .llm import Claude, SetupError
from .models import Profile, Score
from .store import Budget, Store

WEB = Path(__file__).parent / "web"
ON_THIS_COMPUTER = {"id": 0, "name": "", "is_owner": 1}
SMALLEST_RUN = 0.50  # less than this can't finish anything useful
Text = Annotated[str, Field(max_length=10_000)]
Status = Literal["to review", "approved", "rejected", "sent", "said yes", "said no"]


class Key(BaseModel):
    key: str
    remember: bool = True


class LeadChange(BaseModel):
    subject: Text | None = None
    body: Text | None = None
    follow_up: Text | None = None
    thank_you: Text | None = None
    status: Status | None = None


class Code(BaseModel):
    code: str = Field(max_length=200)


class Invite(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    spend_limit: float = Field(5, ge=0, le=1000)


class PersonChange(BaseModel):
    spend_limit: float | None = Field(None, ge=0, le=1000)
    active: bool | None = None


class SavedLead(BaseModel):
    """One business in a saved copy of an event."""
    name: str = Field(min_length=1, max_length=200)
    address: Text = ""
    why: Text = ""
    ask: Text = ""
    origin: Literal["yours", "found"] = "yours"
    source_url: Text = ""
    profile: Profile | None = None
    score: Score | None = None
    total: int | None = Field(None, ge=0, le=100)
    outcome: Literal["waiting", "researched", "scored", "drafted", "low score", "off limits",
                     "research failed", "scoring failed", "drafting failed"] = "waiting"
    subject: Text = ""
    body: Text = ""
    follow_up: Text = ""
    thank_you: Text = ""
    checks: list[Text] | None = Field(None, max_length=50)
    edited: int = Field(0, ge=0, le=1)
    status: Status = "to review"


class SavedEvent(BaseModel):
    details: Campaign
    leads: list[SavedLead] = Field(max_length=100)


def create_app(store: Store, demo=None, site: access.Site | None = None):
    """demo: a stand-in for Claude. When given, nothing costs money and no key is needed."""
    app = FastAPI(title="SponsorScout", docs_url=None, redoc_url=None, openapi_url=None)
    budgets: dict[int, Budget] = {}
    starting = threading.Lock()
    if site:
        store.set_owner(access.hashed(site.owner_code))

    @app.middleware("http")
    async def only_our_page(request: Request, call_next):
        # Another website open in the same browser can't add this header, so it can't change anything here.
        if request.method not in ("GET", "HEAD") and request.headers.get("x-sponsorscout") != "1":
            return JSONResponse({"detail": "Not allowed."}, 403)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = "default-src 'self'; img-src data:; frame-ancestors 'none'"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    if not site:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.exception_handler(SetupError)
    def setup_error(_, e):
        return JSONResponse({"detail": str(e)}, 400)

    def found(item):
        if not item:
            raise HTTPException(404, "That no longer exists.")
        return item

    def signed_in(request: Request):
        if not site:
            return ON_THIS_COMPUTER
        token = request.cookies.get(access.COOKIE)
        person = token and store.person_by_session(access.hashed(token))
        if not person:
            raise HTTPException(401, "Open your invite link to sign in.")
        return person

    def owner_only(person=Depends(signed_in)):
        if not site or not person["is_owner"]:
            raise HTTPException(403, "Only the website's owner can do that.")
        return person

    def local_only():
        if site:
            raise HTTPException(403, "The website's API key is set by its owner.")

    Person = Annotated[dict, Depends(signed_in)]

    def mine(campaign_id, person):
        """Someone else's event looks exactly like one that doesn't exist."""
        campaign = store.campaign(campaign_id)
        return found(campaign if campaign and campaign["person_id"] == person["id"] else None)

    def my_lead(lead_id, person):
        lead = found(store.lead(lead_id))
        mine(lead["campaign_id"], person)
        return lead

    def not_running(campaign_id, person):
        campaign = mine(campaign_id, person)
        if campaign["run_status"] == "running":
            raise HTTPException(409, "The agents are still working. Stop them first, or wait until they finish.")
        return campaign

    def work(campaign, campaign_id, claude, budget):
        try:
            run(campaign, campaign_id, claude, store, budget)
        except SetupError:
            pass  # already saved as the run's message, which the page shows
        finally:
            budgets.pop(campaign_id, None)

    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.get("/api/status")
    def status(request: Request):
        answer = {"demo": bool(demo), "hosted": bool(site), "has_key": bool(demo or keys.get()), "person": None}
        try:
            person = signed_in(request)
        except HTTPException:
            return answer
        if site:
            answer["person"] = {"name": person["name"], "is_owner": bool(person["is_owner"]),
                                "spent": store.spent_by(person["id"]), "spend_limit": person["spend_limit"]}
        return answer

    @app.post("/api/key", dependencies=[Depends(local_only)])
    def save_key(body: Key):
        key = body.key.strip()
        if not key:
            raise HTTPException(400, "Paste your key first.")
        Claude(key).check()
        return {"remembered": keys.save(key, body.remember)}

    @app.delete("/api/key", dependencies=[Depends(local_only)])
    def forget_key(request: Request):
        keys.forget()
        return status(request)

    @app.post("/api/sign-in")
    def sign_in(body: Code, response: Response):
        token = access.sign_in(store, body.code) if site else None
        if not token:
            raise HTTPException(401, "That invite doesn't work. Ask for a new one.")
        response.set_cookie(access.COOKIE, token, max_age=access.SESSION_DAYS * 86400, httponly=True,
                            secure=site.secure_cookie, samesite="strict")
        return {}

    @app.post("/api/sign-out")
    def sign_out(request: Request, response: Response):
        if token := request.cookies.get(access.COOKIE):
            store.end_session(access.hashed(token))
        response.delete_cookie(access.COOKIE)
        return {}

    @app.get("/api/people", dependencies=[Depends(owner_only)])
    def people():
        shown = ("id", "name", "is_owner", "active", "spend_limit", "spent")
        return {"people": [{k: p[k] for k in shown} for p in store.people()],
                "month": store.spent_this_month(), "monthly_limit": site.monthly_limit}

    @app.post("/api/people", dependencies=[Depends(owner_only)])
    def invite(body: Invite):
        code = access.new_code()
        store.add_person(body.name.strip(), access.hashed(code), body.spend_limit)
        return {"code": code}  # shown once; only its hash is kept

    @app.patch("/api/people/{person_id}")
    def change_person(person_id: int, body: PersonChange, owner=Depends(owner_only)):
        if person_id == owner["id"]:
            raise HTTPException(400, "The owner can't be changed here.")
        if fields := body.model_dump(exclude_none=True):
            store.update_person(person_id, **fields)
        return people()

    @app.get("/api/campaigns")
    def campaigns(person: Person):
        return [{"id": c["id"], "event_name": c["details"]["event_name"], "organization": c["details"]["organization"],
                 "event_when": c["details"]["event_when"], "run_status": c["run_status"],
                 "drafts": sum(bool(b["body"]) for b in store.leads(c["id"]))} for c in store.campaigns(person["id"])]

    @app.post("/api/campaigns")
    def add(details: Campaign, person: Person):
        return {"id": store.add_campaign(details.model_dump(), person["id"])}

    @app.post("/api/campaigns/open")
    def open_saved(event: SavedEvent, person: Person):
        """Add an event from a copy saved with "Save a copy"."""
        campaign_id = store.add_campaign(event.details.model_dump(), person["id"])
        for lead in event.leads:
            fields = lead.model_dump()
            basics = {k: fields.pop(k) for k in ("name", "address", "why", "ask", "source_url")}
            store.add_lead(campaign_id, fields.pop("origin"), {**basics, "key": business_key(lead.name)})
            saved = next(b for b in store.leads(campaign_id) if b["key"] == business_key(lead.name))
            store.update_lead(saved["id"], **fields)
        if any(lead.body for lead in event.leads):
            store.end_run(campaign_id, "finished")
        return {"id": campaign_id}

    @app.get("/api/campaigns/{campaign_id}")
    def show(campaign_id: int, person: Person):
        campaign, tasks = mine(campaign_id, person), store.tasks(campaign_id)
        shown = ("id", "agent", "business", "status", "error", "reused", "cost")
        return {**campaign, "leads": store.leads(campaign_id), "cost": sum(t["cost"] for t in tasks),
                "tasks": [{k: t[k] for k in shown} for t in tasks[-150:]]}

    @app.put("/api/campaigns/{campaign_id}")
    def change(campaign_id: int, details: Campaign, person: Person):
        not_running(campaign_id, person)
        store.save_details(campaign_id, details.model_dump())
        return {"id": campaign_id}

    @app.delete("/api/campaigns/{campaign_id}")
    def delete(campaign_id: int, person: Person):
        not_running(campaign_id, person)
        store.delete_campaign(campaign_id)
        return {}

    @app.post("/api/campaigns/{campaign_id}/run")
    def start(campaign_id: int, person: Person):
        campaign = Campaign(**not_running(campaign_id, person)["details"])
        claude = demo or Claude(keys.get())
        with starting:  # one at a time, so two starts can't both claim the same money
            cap = campaign.max_cost
            if site:
                if any(c["run_status"] == "running" for c in store.campaigns(person["id"])):
                    raise HTTPException(409, "The agents are already working for you. Wait until they finish.")
                left, why = access.money_left(store, site, person, sum(b.cap for b in budgets.values()))
                if left < SMALLEST_RUN:
                    raise HTTPException(402, why)
                cap = min(cap, left)
            if not store.start_run(campaign_id):
                raise HTTPException(409, "The agents are already working on this one.")
            budgets[campaign_id] = Budget(cap)
        threading.Thread(target=work, args=(campaign, campaign_id, claude, budgets[campaign_id]), daemon=True).start()
        return {}

    @app.post("/api/campaigns/{campaign_id}/stop")
    def stop(campaign_id: int, person: Person):
        mine(campaign_id, person)
        if budget := budgets.get(campaign_id):
            budget.stopped = True
        return {}

    @app.patch("/api/leads/{lead_id}")
    def edit(lead_id: int, change: LeadChange, person: Person):
        my_lead(lead_id, person)
        fields = change.model_dump(exclude_none=True)
        if set(fields) - {"status"}:
            fields["edited"] = 1
        if fields:
            store.update_lead(lead_id, **fields)
        return store.lead(lead_id)

    @app.get("/api/campaigns/{campaign_id}/export.md")
    def markdown(campaign_id: int, person: Person):
        text = export.markdown(mine(campaign_id, person), store.leads(campaign_id))
        return PlainTextResponse(text, headers={"Content-Disposition": 'attachment; filename="sponsor-pitches.md"'})

    @app.get("/api/campaigns/{campaign_id}/copy.json")
    def save_copy(campaign_id: int, person: Person):
        campaign = mine(campaign_id, person)
        event = SavedEvent(details=campaign["details"], leads=store.leads(campaign_id))
        return Response(event.model_dump_json(indent=1), media_type="application/json",
                        headers={"Content-Disposition": 'attachment; filename="sponsorscout-event.json"'})

    app.mount("/", StaticFiles(directory=WEB, html=True))
    return app
