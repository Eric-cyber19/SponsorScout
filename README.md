# SponsorScout

**Try it: https://sponsorscout-u4od.onrender.com**

Describe an event and what you need from sponsors. A team of AI agents finds businesses, researches them, ranks them
and drafts a pitch, a follow-up and a thank-you for each one. You review everything in your browser and send it yourself.
SponsorScout has no way to send a message.

It works for any event or cause. Nothing about one group is written into the code.

## Start it on Windows
1. Install Python 3.11 or later from https://www.python.org/downloads/ if you don't have it.
2. Double-click **Start SponsorScout.bat**. The first time, it sets itself up, which takes a few minutes.
3. Your browser opens. Choose **New event**, fill in the form and start the agents.

The first run asks for a Claude API key from https://platform.claude.com, which is billed separately from a Claude
subscription. The page can keep it in your computer's password store. It is never written to this folder.

Keep the black window open while you use SponsorScout. Closing it stops the program.

## Start it on Mac or Linux
```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m sponsorscout
```
Add `--demo` to either one to try it free and offline with placeholder text.

## Put it online for other people
`render.yaml` sets it up as a website at https://render.com. Your API key pays for everyone, so it starts out invite-only, with spending limits.

1. At Render, choose **New > Blueprint** and pick this repository.
2. Paste your Claude API key when it asks for `SPONSORSCOUT_API_KEY`.
3. When it's live, open the service's **Environment** page and copy `SPONSORSCOUT_OWNER_CODE`. Sign in on the website with it.
4. Under **People**, create an invite link for each person, or tick **Let anyone sign up**.

With sign-up on, everyone can use the same address. People sign up with an email and password, and get a private space and a small amount of free agent work. No email is ever sent, so each account comes with a recovery code for a forgotten password. You set how much is free for each person and for all of them each month.

- Each person has a total spending limit, and `SPONSORSCOUT_MONTHLY_LIMIT` covers everyone together. Deleting an event doesn't reset either one.
- To add a **Continue with Google** button, make a web client at https://console.cloud.google.com/auth/clients with your site's address, ending in `/`, as the redirect URI. Put its client ID in `SPONSORSCOUT_GOOGLE_CLIENT_ID`. No client secret is needed.
- People see only their own events, and the owner can't see anyone else's on the website. Whoever runs the Render account can reach the database.
- Costs are estimated from Claude's token counts, so also set a spending limit in the Claude Console.
- To move an event between copies of SponsorScout, use **Save a copy** and **Open a saved copy**.

## How it works
```mermaid
flowchart TD
    form["You describe the event<br>and what you need"] --> finder["<b>Finder</b><br>searches the web"]
    form -. "your own list" .-> research
    finder --> research["<b>Research agent</b><br>sourced profile of each business"]
    research --> limits{"On your<br>never-ask list?"}
    limits -- yes --> stop["Stopped"]
    limits -- no --> score["<b>Fit-scoring agent</b><br>points and reasons"]
    score --> enough{"Scores<br>high enough?"}
    enough -- no --> low["Kept, no pitch"]
    enough -- yes --> draft["<b>Pitch-drafting agent</b><br>pitch, follow-up, thank-you"]
    draft --> review["<b>You</b> edit, approve or reject"]
    review --> send["<b>You</b> send it from your own email"]
```

1. **Finder** searches the web for businesses that fit. You can also list your own, or do both.
2. **Research agent** writes a sourced profile of each business. Facts and businesses whose link never showed up in the search results are dropped.
3. **Fit-scoring agent** gives 0 to 5 points on five criteria with reasons. Code does the weighted total.
4. **Pitch-drafting agent** writes the three messages for each business that scores high enough.

LangGraph runs the steps, 4 businesses at a time. Businesses on your "never ask" list are stopped before scoring.
A failed task is retried once and then shown as failed.

Running again reuses finished work, so you pay only for what is new or changed. It never touches a pitch you edited or decided on.
The spending limit is checked before each call using an estimate, so a run can end slightly over it.

Everything is saved in `out/campaigns.db` on your computer. The page only answers to your own computer.

## What it costs
These are the token counts and costs SponsorScout recorded on two real runs, at Claude's December 2026 prices.
The finder and research agents use Claude Sonnet 5.6. Scoring and drafting use Claude Opus 5.6.

**Finding 3 new businesses and drafting 3 pitches: $0.82, or about $0.27 a pitch**

| Agent | Tokens in | Tokens out | Web searches | Cost |
|---|--:|--:|--:|--:|
| Finder | 93,002 | 2,407 | 10 | $0.21 |
| Research | 324,814 | 10,759 | 15 | $0.45 |
| Fit scoring | 8,546 | 1,381 | 0 | $0.07 |
| Pitch drafting | 8,174 | 2,517 | 0 | $0.09 |
| **Total** | **434,536** | **17,064** | **25** | **$0.82** |

**A list of 20 businesses, ending in 19 pitches: $3.85, or about $0.20 a pitch**

| Agent | Tokens in | Tokens out | Web searches | Cost |
|---|--:|--:|--:|--:|
| Research | 2,184,265 | 64,614 | 96 | $2.94 |
| Fit scoring | 55,763 | 8,899 | 0 | $0.46 |
| Pitch drafting | 48,714 | 10,387 | 0 | $0.45 |
| **Total** | **2,288,742** | **83,900** | **96** | **$3.85** |

The second run used an earlier version without the finder, and reused research on 3 of the 20 from a run before it.
Reading the web is most of the cost, which is why the cheaper model does it. Token counts include text read from the
prompt cache, which costs less, so they don't multiply out to the exact cost.

## Work on the code
- Tests: `.venv\Scripts\python -m pytest tests`. They are free and use no real AI replies.
- Page: React, in `frontend/`. Run `npm install` and `npm run build` there to update `sponsorscout/web/`.
- LangSmith traces are optional. Set `LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY`. This sends prompts and answers to LangSmith.
