"""Everything for one event as a Markdown file."""


def markdown(campaign, leads):
    d = campaign["details"]
    out = [f"# Sponsor pitches: {d['event_name']}", "", f"{d['organization']}. {d['event_when']}".strip(), "",
           "SponsorScout doesn't send anything. Check each message, then send it yourself.", "",
           "| Business | Score | Status |", "|---|---|---|"]
    out += [f"| {b['name'].replace('|', '/')} | {'' if b['total'] is None else b['total']} | "
            f"{b['status'] if b['body'] else b['outcome']} |" for b in leads]
    for b in leads:
        if not b["body"] or b["status"] == "rejected":
            continue
        profile = b["profile"] or {}
        out += ["", f"## {b['name']}", f"**Status:** {b['status']}"]
        if profile:
            route = " ".join(dict.fromkeys(filter(None, (
                profile["contact_route"], profile["contact_email"], profile["contact_url"]))))
            out += [f"**Contact:** {route or 'none found'}"]
        out += [f"**Check:** {c}" for c in b["checks"] or []]
        out += ["", f"**Subject:** {b['subject']}", "", b["body"]]
        for title, field in (("Follow-up, if they don't answer", "follow_up"), ("Thank-you, if they say yes", "thank_you")):
            if b[field]:
                out += ["", f"### {title}", b[field]]
    return "\n".join(out) + "\n"
