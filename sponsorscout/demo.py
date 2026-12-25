"""Stand-in for Claude, so the whole flow can run free and offline. All of its text is placeholder."""
import json
import time


class DemoClaude:
    def __init__(self, delay=0.0):
        self.delay = delay

    def check(self):
        pass

    def ask(self, *, agent, system, prompt, shape, usage, web=0):
        time.sleep(self.delay)
        data, url = json.loads(prompt), "https://example.com/demo"
        usage.tokens_in, usage.tokens_out = usage.tokens_in + 1000, usage.tokens_out + 200
        if agent == "find":
            return {"businesses": [
                {"name": f"Demo Business {len(data['already_have']) + i + 1}", "address": "", "source_url": url,
                 "why": "DEMO placeholder reason.", "ask": data["needs"][:80]} for i in range(data["how_many"])]}, url
        if agent == "research":
            blocked = "off limits" in data["business"]["why"].lower()
            return {
                "summary": "DEMO placeholder profile.", "customers": "DEMO", "location": "DEMO",
                "facts": [{"fact": "DEMO fact", "source_url": url}], "sponsorship_history": [],
                "contact_route": "DEMO contact", "contact_email": "", "contact_url": url,
                "off_limits": "yes" if blocked else "no",
                "off_limits_reason": "DEMO: your notes say so." if blocked else "", "not_confirmed": [],
            }, url
        if agent == "score":
            points = 1 if "weak fit" in data["our_notes"]["why"].lower() else 4
            one = {"points": points, "reason": "DEMO reason."}
            return {**{c: dict(one) for c in ("past_support", "audience_match", "event_fit", "local", "reachable")},
                    "summary": "DEMO placeholder score."}, ""
        event = data["event"]["name"]
        return {"subject": f"DEMO pitch to {data['business']} for {event}", "body": "DEMO placeholder pitch. Do not send.",
                "follow_up": "DEMO placeholder follow-up.", "thank_you": "DEMO placeholder thank-you.",
                "check_before_sending": []}, ""
