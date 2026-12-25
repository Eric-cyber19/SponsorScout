"""What the user types in: who they are, the event, and what they want from sponsors."""
import re

from pydantic import BaseModel, Field, field_validator, model_validator

from .models import CRITERIA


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
    about: str = ""
    sender_name: str = Field(min_length=1, max_length=100)
    sender_title: str = ""
    phone: str = ""
    area: str = Field(min_length=1, max_length=300)

    # The event
    event_name: str = Field(min_length=1, max_length=200)
    event_when: str = ""
    event_details: str = ""
    audience: str = Field(min_length=1, max_length=500)

    # What is being traded
    needs: str = Field(min_length=1, max_length=1000)
    offers: list[str] = Field(min_length=1)
    past_sponsors: list[str] = []

    # Which sponsors
    sponsor_kinds: str = ""
    find_count: int = Field(10, ge=0, le=30)
    own_list: list[str] = []  # "Name | why it fits | what to ask for", the last two optional
    own_list_note: str = ""

    # Rules
    never_approach: list[str] = []
    policy: list[str] = []
    flag_words: list[str] = []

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
