"""The local web page. It only listens on this computer, and it has no way to send a message."""
import threading
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import export, keys
from .campaign import Campaign
from .graph import run
from .llm import Claude, SetupError
from .store import Budget, Store

WEB = Path(__file__).parent / "web"


class Key(BaseModel):
    key: str
    remember: bool = True


class LeadChange(BaseModel):
    subject: str | None = None
    body: str | None = None
    follow_up: str | None = None
    thank_you: str | None = None
    status: Literal["to review", "approved", "rejected", "sent", "said yes", "said no"] | None = None


def create_app(store: Store, demo=None):
    """demo: a stand-in for Claude. When given, nothing costs money and no key is needed."""
    app = FastAPI(title="SponsorScout", docs_url=None, redoc_url=None, openapi_url=None)
    budgets: dict[int, Budget] = {}

    @app.middleware("http")
    async def only_our_page(request: Request, call_next):
        # Another website open in the same browser can't add this header, so it can't change anything here.
        if request.method not in ("GET", "HEAD") and request.headers.get("x-sponsorscout") != "1":
            return JSONResponse({"detail": "Not allowed."}, 403)
        return await call_next(request)

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.exception_handler(SetupError)
    def setup_error(_, e):
        return JSONResponse({"detail": str(e)}, 400)

    def found(item):
        if not item:
            raise HTTPException(404, "That no longer exists.")
        return item

    def not_running(campaign_id):
        campaign = found(store.campaign(campaign_id))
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

    @app.get("/api/status")
    def status():
        return {"demo": bool(demo), "has_key": bool(demo or keys.get())}

    @app.post("/api/key")
    def save_key(body: Key):
        key = body.key.strip()
        if not key:
            raise HTTPException(400, "Paste your key first.")
        Claude(key).check()
        return {"remembered": keys.save(key, body.remember)}

    @app.delete("/api/key")
    def forget_key():
        keys.forget()
        return status()

    @app.get("/api/campaigns")
    def campaigns():
        return [{"id": c["id"], "event_name": c["details"]["event_name"], "organization": c["details"]["organization"],
                 "event_when": c["details"]["event_when"], "run_status": c["run_status"],
                 "drafts": sum(bool(b["body"]) for b in store.leads(c["id"]))} for c in store.campaigns()]

    @app.post("/api/campaigns")
    def add(details: Campaign):
        return {"id": store.add_campaign(details.model_dump())}

    @app.get("/api/campaigns/{campaign_id}")
    def show(campaign_id: int):
        campaign, tasks = found(store.campaign(campaign_id)), store.tasks(campaign_id)
        shown = ("id", "agent", "business", "status", "error", "reused", "cost")
        return {**campaign, "leads": store.leads(campaign_id), "cost": sum(t["cost"] for t in tasks),
                "tasks": [{k: t[k] for k in shown} for t in tasks[-150:]]}

    @app.put("/api/campaigns/{campaign_id}")
    def change(campaign_id: int, details: Campaign):
        not_running(campaign_id)
        store.save_details(campaign_id, details.model_dump())
        return {"id": campaign_id}

    @app.delete("/api/campaigns/{campaign_id}")
    def delete(campaign_id: int):
        not_running(campaign_id)
        store.delete_campaign(campaign_id)
        return {}

    @app.post("/api/campaigns/{campaign_id}/run")
    def start(campaign_id: int):
        campaign = Campaign(**not_running(campaign_id)["details"])
        claude = demo or Claude(keys.get())
        if not store.start_run(campaign_id):
            raise HTTPException(409, "The agents are already working on this one.")
        budgets[campaign_id] = Budget(campaign.max_cost)
        threading.Thread(target=work, args=(campaign, campaign_id, claude, budgets[campaign_id]), daemon=True).start()
        return {}

    @app.post("/api/campaigns/{campaign_id}/stop")
    def stop(campaign_id: int):
        if budget := budgets.get(campaign_id):
            budget.stopped = True
        return {}

    @app.patch("/api/leads/{lead_id}")
    def edit(lead_id: int, change: LeadChange):
        found(store.lead(lead_id))
        fields = change.model_dump(exclude_none=True)
        if set(fields) - {"status"}:
            fields["edited"] = 1
        if fields:
            store.update_lead(lead_id, **fields)
        return store.lead(lead_id)

    @app.get("/api/campaigns/{campaign_id}/export.md")
    def markdown(campaign_id: int):
        text = export.markdown(found(store.campaign(campaign_id)), store.leads(campaign_id))
        return PlainTextResponse(text, headers={"Content-Disposition": 'attachment; filename="sponsor-pitches.md"'})

    app.mount("/", StaticFiles(directory=WEB, html=True))
    return app
