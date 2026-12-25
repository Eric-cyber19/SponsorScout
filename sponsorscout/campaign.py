"""What the user types in: who they are, the event, and what they want from sponsors."""
import re

from typing import Annotated

from pydantic import BaseModel, Field, field_validator, model_validator

from .models import CRITERIA


Line = Annotated[str, Field(max_length=500)]


class Weights(BaseModel):
    """How much each criterion counts. Must add up to 100."""
    past_support: int = Field(30, ge=0)
    audience_match: int = Field(25, ge=0)
    event_fit: int = Field(20, ge=0)
    local: int = Field(15, ge=0)
    reachable: int = Field(10, ge=0)

    @model_validator(mode="after")
    def adds_up(self):
        if sum(getattr(self, c) for c in CRITERIA) != 100:
            raise ValueError("The five scoring weights must add up to 100.")
        return self


class Campaign(BaseModel):
    # Who is asking
    organization: str = Field(min_length=1, max_length=200)
    about: str = Field("", max_length=1000)
    sender_name: str = Field(min_length=1, max_length=100)
    sender_title: str = Field("", max_length=100)
    phone: str = Field("", max_length=50)
    area: str = Field(min_length=1, max_length=300)

    # The event
    event_name: str = Field(min_length=1, max_length=200)
    event_when: str = Field("", max_length=200)
    event_details: str = Field("", max_length=2000)
    audience: str = Field(min_length=1, max_length=500)

    # What is being traded
    needs: str = Field(min_length=1, max_length=1000)
    offers: list[Line] = Field(min_length=1, max_length=20)
    past_sponsors: list[Line] = Field([], max_length=40)

    # Which sponsors
    sponsor_kinds: str = Field("", max_length=500)
    find_count: int = Field(10, ge=0, le=30)
    own_list: list[Line] = Field([], max_length=40)  # "Name | why it fits | what to ask for", the last two optional
    own_list_note: str = Field("", max_length=1000)

    # Rules
    never_approach: list[Line] = Field([], max_length=40)
    policy: list[Line] = Field([], max_length=40)
    flag_words: list[Line] = Field([], max_length=40)

    # Limits
    weights: Weights = Weights()
    min_score: int = Field(40, ge=0, le=100)
    max_cost: float = Field(5.0, gt=0, le=100)

    @field_validator("offers", "past_sponsors", "own_list", "never_approach", "policy", "flag_words", mode="before")
    @classmethod
    def no_blank_lines(cls, lines):
        return [line.strip() for line in lines if line.strip()] if isinstance(lines, list) else lines

    @model_validator(mode="after")
    def has_someone_to_pitch(self):
        if not self.find_count and not self.own_list:
            raise ValueError("Ask the agents to find at least 1 business, or list some of your own.")
        return self

    def own_businesses(self):
        """One entry per business on the user's list. Repeats are dropped."""
        found = {}
        for line in self.own_list:
            name, why, ask = ([p.strip() for p in line.split("|")] + ["", ""])[:3]
            if name and key(name):
                found.setdefault(key(name), {"key": key(name), "name": name, "why": why, "ask": ask})
        return list(found.values())

    def brief(self):
        """The part every judging and writing agent sees."""
        return {
            "organization": {"name": self.organization, "about": self.about, "area": self.area,
                             "past_sponsors": self.past_sponsors},
            "event": {"name": self.event_name, "when": self.event_when, "details": self.event_details,
                      "audience": self.audience},
            "needs": self.needs, "offers": self.offers, "about_our_notes": self.own_list_note,
        }


def key(name: str) -> str:
    """'The Corner Cafe, LLC' and 'corner cafe' count as the same business."""
    name = re.sub(r"\(.*?\)", " ", name.lower()).replace("&", " and ")
    name = re.sub(r"[^\w ]", "", name)
    return " ".join(w for w in name.split() if w not in {"the", "llc", "inc", "co"})
