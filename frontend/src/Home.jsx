import { useState } from "react";
import { img } from "./art.js";

// Made-up businesses, and the page says so.
const MATCHES = [
  { name: "Corner Cup Coffee", art: "hot_beverage", tint: "sky", fit: 92, why: "Poured free coffee at two local runs last year.", ask: "Coffee for 200 runners" },
  { name: "Big Slice Pizza", art: "pizza", tint: "sun", fit: 88, why: "Two blocks from the finish line and big on school teams.", ask: "Pizza for the volunteers" },
  { name: "Spoke Street Bikes", art: "bicycle", tint: "mint", fit: 84, why: "Sponsors the spring trail cleanup every year.", ask: "A tune-up for the raffle" },
  { name: "Maple Community Bank", art: "bank", tint: "pink", fit: 79, why: "Has a small grants page for neighborhood events.", ask: "$250 for race shirts" },
];
const EVENTS = [
  ["flag_in_hole", "Golf outings", "mint"], ["running_shoe", "5Ks", "sky"], ["performing_arts", "School plays", "sun"], ["laptop", "Hackathons", "pink"],
  ["canned_food", "Food drives", "coral"], ["soccer_ball", "Team seasons", "mint"], ["musical_notes", "Concerts", "sky"], ["paw_prints", "Shelter days", "sun"],
];
const STEPS = [
  ["calendar", "sun", "Say what you need", "Tell it about your event, who's coming, what you need and what sponsors get back. It takes a few minutes."],
  ["magnifier", "sky", "Meet your matches", "AI agents search the web for businesses that fit, read up on each one, and rank them with reasons."],
  ["love_letter", "pink", "Send it your way", "Every good match comes with a message. Edit it, approve it, and send it from your own email."],
];
const SCORE = [["Past support", 4], ["Audience match", 5], ["Fits what you need", 5], ["Local", 5], ["Easy to reach", 4]];
const MESSAGES = {
  Pitch: "Hi Dana, I saw Corner Cup poured coffee at the river run last fall. We're hosting a 5K on May 15 with about 200 runners. Would you bring coffee for the finish line? We'd put your logo on every race shirt.",
  "Follow-up": "Hi Dana, just checking in on coffee for our May 15 race. Even a couple of urns would make 200 cold runners very happy. Is there someone else I should ask?",
  "Thank-you": "Hi Dana, thank you! Coffee at the finish line is going to make the morning. I'll send the setup time and the shirt proof with your logo this week.",
};
const MORE = [
  ["shopping_bags", "Bring your own list", "Add businesses you already know, let the agents find new ones, or do both."],
  ["bullseye", "Facts with links", "Each fact links to the page it came from, so you can check it yourself."],
  ["megaphone", "Your rules", "Name who should never be asked, and what no message should say."],
  ["chart_increasing", "Track every answer", "Mark what you sent, who said yes and who to nudge."],
  ["t_shirt", "Keeps your edits", "Run the agents again and they leave anything you changed alone."],
  ["locked", "Private to you", "Other people can't see your events, your list or your messages."],
];

function MatchDeck() {
  const [at, setAt] = useState(0);
  const [said, setSaid] = useState("");
  const m = MATCHES[at % MATCHES.length];
  const next = (word) => { setSaid(word); setAt(at + 1); };
  return (
    <div className="phone">
      <div className="phone-top"><strong>Spring 5K</strong><span>4 matches</span></div>
      <article key={at} className="match">
        <div className={`match-art ${m.tint}`}><img src={img(m.art)} alt="" /><b>{m.fit}<small>fit</small></b></div>
        <h2>{m.name}</h2>
        <p>{m.why}</p>
        <p className="ask">Ask for: <strong>{m.ask}</strong></p>
      </article>
      <div className="deck-actions">
        <button onClick={() => next("Skipped")}>Skip</button>
        <button className="primary" onClick={() => next("Approved")}>Approve</button>
      </div>
      <p className="phone-note" role="status">{said ? `${said}. Here's the next one.` : "Try it. These businesses are made up."}</p>
    </div>
  );
}

export default function Home({ open }) {
  const [tab, setTab] = useState("Pitch");
  const start = open ? <a className="button primary big" href="#/sign-up">Get started free</a> : <a className="button primary big" href="#/sign-in">Sign in</a>;
  const jump = (e) => { e.preventDefault(); document.getElementById("how").scrollIntoView(); };
  return (
    <div className="home">
      <header className="hero">
        <nav className="wide" aria-label="Main">
          <a href="#/" className="brand">SponsorScout</a>
          <a href="#/sign-in" className="plain">Sign in</a>
          {open && <a className="button primary" href="#/sign-up">Get started</a>}
        </nav>
        <div className="wide hero-in">
          <div>
            <h1>Find your yes.</h1>
            <p className="lede">SponsorScout finds businesses that fit your event, gets to know them, and writes the first message. You choose who hears from you.</p>
            <div className="row">{start}<a className="plain" href="#how" onClick={jump}>See how it works</a></div>
          </div>
          <div className="stage coral">
            <img className="float a" src={img("party_popper")} alt="" /><img className="float b" src={img("trophy")} alt="" />
            <img className="float c" src={img("admission_tickets")} alt="" />
            <MatchDeck />
          </div>
        </div>
      </header>

      <main>
        <section className="wide">
          <h2>Whatever you're putting on</h2>
          <ul className="stories">
            {EVENTS.map(([art, name, color]) => <li key={name}><span className={color}><img src={img(art)} alt="" /></span>{name}</li>)}
          </ul>
        </section>

        <section className="wide" id="how">
          <h2>From idea to inbox in three steps</h2>
          <ol className="steps">
            {STEPS.map(([art, color, title, text]) => (
              <li key={title} className={color}><img src={img(art)} alt="" /><h3>{title}</h3><p>{text}</p></li>))}
          </ol>
        </section>

        <section className="wide pair">
          <div className="talk">
            <h2>Messages that know who they're talking to</h2>
            <p>Each business gets a pitch, a follow-up and a thank-you, written around something real it has done.</p>
            <div className="tabs" role="tablist" aria-label="Example messages">
              {Object.keys(MESSAGES).map((name) => <button key={name} role="tab" aria-selected={tab === name} onClick={() => setTab(name)}>{name}</button>)}
            </div>
            <div className="bubble" key={tab}>{MESSAGES[tab]}</div>
          </div>
          <div className="why mint">
            <div className="why-top"><img src={img("hot_beverage")} alt="" /><div><h3>Corner Cup Coffee</h3><p>Made-up example</p></div><b>92</b></div>
            <h2>A score you can argue with</h2>
            <ul>
              {SCORE.map(([name, n]) => <li key={name}><span>{name}</span><Dots n={n} /></li>)}
            </ul>
            <p>Every score comes with reasons, and you decide what counts most.</p>
          </div>
        </section>

        <section className="wide">
          <h2>The details, handled</h2>
          <ul className="more">
            {MORE.map(([art, title, text]) => <li key={title}><img src={img(art)} alt="" /><div><h3>{title}</h3><p>{text}</p></div></li>)}
          </ul>
        </section>

        <section className="last coral">
          <div className="wide">
            <div>
              <h2>Nothing goes out without you.</h2>
              <p>SponsorScout can't send messages. AI can get facts wrong, so you read each one, fix what you like, and send it yourself.</p>
              {start}
            </div>
            <img src={img("handshake")} alt="" />
          </div>
        </section>
      </main>
      <footer className="wide"><span className="brand">SponsorScout</span><a href="/privacy.html">Privacy</a><a href="#/sign-in">Sign in</a></footer>
    </div>
  );
}

export function Dots({ n }) {
  return <span className="dots" role="img" aria-label={`${n} of 5`}>{[1, 2, 3, 4, 5].map((i) => <i key={i} className={i <= n ? "on" : ""} />)}</span>;
}
