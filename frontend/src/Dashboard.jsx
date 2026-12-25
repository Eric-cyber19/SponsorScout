import { useEffect, useState } from "react";
import { api } from "./api.js";
import { Avatar } from "./Event.jsx";
import { eventArt, img, tint } from "./art.js";

const START = [
  ["calendar", "sun", "Describe your event", "Say who's coming, what you need and what sponsors get back."],
  ["magnifier", "sky", "Let the agents look", "They find businesses that fit, read up on each one and write to them."],
  ["love_letter", "pink", "Review and send", "Read each message, fix what you like and send it from your own email."],
];
const some = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const sum = (events, count) => events.reduce((total, e) => total + count(e), 0);
const KINDS = {
  "follow up": { art: "megaphone", color: "pink", button: "Follow up", title: (n) => `${some(n, "business", "businesses")} to follow up with`, note: "It's been a week or more since you wrote." },
  send: { art: "love_letter", color: "mint", button: "Send", title: (n) => `${some(n, "pitch", "pitches")} ready to send`, note: "Approved by you, to send from your own email." },
  review: { art: "magnifier", color: "sky", button: "Review", title: (n) => `${some(n, "pitch", "pitches")} to review`, note: "Best match first." },
};

function headline(events) {
  const waiting = (kind) => sum(events, (e) => e.to_do[kind].length);
  if (waiting("follow up")) return "Time to follow up";
  if (waiting("send")) return `${some(waiting("send"), "pitch", "pitches")} ready to send`;
  if (waiting("review")) return `${some(waiting("review"), "pitch is", "pitches are")} waiting for you`;
  if (events.some((e) => e.run_status === "running")) return "The agents are on it";
  if (events.some((e) => !e.drafts)) return "Ready when you are";
  return "You're all caught up";
}

export default function Dashboard({ person }) {
  const [events, setEvents] = useState(null);
  const [error, setError] = useState("");
  const load = () => api("/campaigns").then(setEvents).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);
  const running = events?.some((e) => e.run_status === "running");
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(load, 4000);
    return () => clearInterval(timer);
  }, [running]);

  async function open(e) {
    const [file] = e.target.files;
    if (!file) return;
    try {
      const saved = await api("/campaigns/open", "POST", JSON.parse(await file.text()));
      location.hash = `#/${saved.id}`;
    } catch (err) {
      setError(err instanceof SyntaxError ? "That file isn't a saved SponsorScout event." : err.message);
    }
  }
  const openCopy = (
    <label className="button">Open a saved copy
      <input type="file" accept=".json,application/json" className="hidden" onChange={open} /></label>
  );
  const problem = error && <p className="error" role="alert">{error}</p>;
  const noAccount = person && !person.email && (
    <p className="notice"><a href="#/account">Make an account</a> to sign in on any device. Your events here stay with you.</p>
  );
  if (!events) return problem || null;

  if (!events.length) {
    return (
      <>
        <div className="row spread"><h1>Start here</h1>{openCopy}</div>
        {problem}{noAccount}
        <ol className="steps">
          {START.map(([art, color, title, text]) => (
            <li key={title} className={color}><img src={img(art)} alt="" /><h3>{title}</h3><p>{text}</p></li>))}
        </ol>
        <div className="begin">
          <a className="button primary big" href="#/new">Plan your first event</a>
          <p className="muted">Nothing is sent for you.{person && !person.is_owner && ` You have $${person.left.toFixed(2)} of free agent work to start with.`}</p>
        </div>
      </>
    );
  }

  const total = (status) => sum(events, (e) => e.counts[status]);
  const [waiting, yes, no] = ["sent", "said yes", "said no"].map(total);
  const toDo = Object.keys(KINDS).flatMap((kind) => events.filter((e) => e.to_do[kind].length).map((e) => ({ kind, event: e, leads: e.to_do[kind] })));
  const notStarted = events.filter((e) => !e.drafts && e.run_status !== "running");

  return (
    <>
      <div className="row spread">
        <h1>{headline(events)}</h1>
        <a className="button primary big" href="#/new">New event</a>
      </div>
      {problem}{noAccount}

      <div className="today">
        <section aria-labelledby="to-do">
          <h2 id="to-do">To do</h2>
          <ul className="todo">
            {toDo.map(({ kind, event, leads }, i) => {
              const { art, color, button, title, note } = KINDS[kind];
              return (
                <li key={kind + event.id}>
                  <span className={`tile ${color}`}><img src={img(art)} alt="" /></span>
                  <div className="what">
                    <h3>{title(leads.length)}</h3>
                    <p>{event.event_name}. {note}</p>
                    <span className="faces">{leads.slice(0, 5).map((b) => <Avatar key={b.id} name={b.name} />)}
                      {leads.length > 5 && <small>and {leads.length - 5} more</small>}</span>
                  </div>
                  <a className={i ? "button" : "button primary"} href={`#/${event.id}/business/${leads[0].id}`} aria-label={`${button}: ${event.event_name}`}>{button}</a>
                </li>
              );
            })}
            {notStarted.map((e) => (
              <li key={e.id}>
                <span className="tile sun"><img src={eventArt(e.event_name)} alt="" /></span>
                <div className="what"><h3>{e.event_name} has no pitches yet</h3><p>Start the agents to find and research businesses.</p></div>
                <a className="button" href={`#/${e.id}`} aria-label={`Open ${e.event_name}`}>Open</a>
              </li>
            ))}
            {!toDo.length && !notStarted.length && (
              <li><span className="tile mint"><img src={img(running ? "magnifier" : "party_popper")} alt="" /></span>
                <div className="what"><h3>{running ? "The agents are working" : "Nothing to do right now"}</h3>
                  <p>{running ? "Their pitches will show up here." : waiting ? "Follow-ups show up here a week after you send a pitch." : "Plan another event whenever you're ready."}</p></div></li>
            )}
          </ul>
        </section>

        <section aria-labelledby="progress">
          <h2 id="progress">Progress</h2>
          <dl className="numbers">
            <div className="wide-number coral"><dt>Pitches sent</dt><dd>{waiting + yes + no}</dd></div>
            <div><dt>Said yes</dt><dd>{yes}</dd></div>
            <div><dt>Said no</dt><dd>{no}</dd></div>
            <div><dt>Waiting</dt><dd>{waiting}</dd></div>
          </dl>
          {person && (
            <div className="left">
              <h3>${person.left.toFixed(2)} {person.is_owner ? "left for the website this month" : "of agent work left"}</h3>
              <p className="muted">{person.out_of_money || (person.is_owner
                ? "This covers you and everyone else. Your Claude credit can run out sooner."
                : `Enough for about ${some(person.businesses_left, "more business", "more businesses")}.`)}</p>
            </div>
          )}
        </section>
      </div>

      <div className="row spread"><h2>Your events</h2>{openCopy}</div>
      <ul className="events">
        {events.map((e) => (
          <li key={e.id}>
            <a href={`#/${e.id}`}>
              <span className={`cover ${tint(e.event_name)}`}><img src={eventArt(e.event_name)} alt="" />
                <span className="pill">{e.run_status === "running" ? "Agents working" : e.drafts ? some(e.drafts, "pitch", "pitches") : "Not started"}</span></span>
              <strong>{e.event_name}</strong>
              <span className="muted">{[e.organization, e.event_when].filter(Boolean).join(", ")}</span>
            </a>
          </li>
        ))}
      </ul>
    </>
  );
}
