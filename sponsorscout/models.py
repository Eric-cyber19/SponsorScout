"""The shape of each agent's answer."""
from typing import Literal

from pydantic import BaseModel


class Lead(BaseModel):
    name: str
    address: str
    why: str
    ask: str
    source_url: str


class Leads(BaseModel):
    businesses: list[Lead]


class Fact(BaseModel):
    fact: str
    source_url: str


class Profile(BaseModel):
    summary: str
    customers: str
    location: str
    facts: list[Fact]
    sponsorship_history: list[Fact]
    contact_route: str
    contact_email: str
    contact_url: str
    off_limits: Literal["no", "unsure", "yes"]
    off_limits_reason: str
    not_confirmed: list[str]


class Criterion(BaseModel):
    points: Literal[0, 1, 2, 3, 4, 5]
    reason: str


class Score(BaseModel):
    past_support: Criterion
    audience_match: Criterion
    event_fit: Criterion
    local: Criterion
    reachable: Criterion
    summary: str


class Pitch(BaseModel):
    subject: str
    body: str
    follow_up: str
    thank_you: str
    check_before_sending: list[str]


CRITERIA = ["past_support", "audience_match", "event_fit", "local", "reachable"]
