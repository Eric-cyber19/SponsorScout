import { useCallback, useEffect, useState } from "react";
import { api } from "./api.js";
import { CRITERIA } from "./Details.jsx";
import { Dots } from "./Home.jsx";
import { businessArt, eventArt, tint } from "./art.js";

const OUTCOMES = {
  waiting: "Waiting", researched: "Researched", scored: "Scored", drafted: "Pitch ready", "low score": "Low score",
  "off limits": "Off limits", "research failed": "Research failed", "scoring failed": "Scoring failed",
  "drafting failed": "Drafting failed",
};
const AGENTS = { find: "Finding", research: "Researching", score: "Scoring", draft: "Drafting" };
const label = (lead) => (lead.body && lead.status !== "to review" ? sentence(lead.status) : OUTCOMES[lead.outcome]);
const sentence = (s) => s[0].toUpperCase() + s.slice(1);

export default function Event({ id, leadId, needsKey, hosted, blocked, onKey }) {
  const [event, setEvent] = useState(null);
  const [error, setError] = useState("");
  const [openId, setOpenId] = useState(Number(leadId) || null);
  const load = useCallback(() => api(`/campaigns/${id}`).then(setEvent).catch((e) => setError(e.message)), [id]);
  useEffect(() => { load(); }, [load]);
  const running = event?.run_status === "running";
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(load, 1500);
    return () => clearInterval(timer);
  }, [running, load]);
  useEffect(() => { if (event && !running) onKey(); }, [running, !event]); // the money left may have changed
  if (!event) return <p>{error || "Loading"}</p>;

  const act = (path, method) => { setError(""); return api(path, method).then(load, (e) => setError(e.message)); };
  const { details, leads } = event;
  const open = leads.find((b) => b.id === openId) || leads.find((b) => b.body) || leads[0];
  const change = async (leadId, fields) => {
    const saved = await api(`/leads/${leadId}`, "PATCH", fields);
    setEvent((old) => ({ ...old, leads: old.leads.map((b) => (b.id === saved.id ? saved : b)) }));
  };
  const count = (s) => leads.filter((b) => b.body && b.status === s).length;

  return (
    <>
      <div className={`banner ${tint(details.event_name)}`}>
        <img src={eventArt(details.event_name)} alt="" />
        <div>
          <h1>{details.event_name}</h1>
          <p>{[details.organization, details.event_when].filter(Boolean).join(", ")}</p>
        </div>
      </div>
      <div className="row spread">
        <ul className="stats">
          {leads.some((b) => b.body) && [["to review", "To review"], ["approved", "Approved"], ["sent", "Sent"], ["said yes", "Said yes"]].map(([s, name]) => (
            <li key={s}><strong>{count(s)}</strong>{name}</li>))}
        </ul>
        <div className="row">
          {running
            ? <button onClick={() => act(`/campaigns/${id}/stop`, "POST")}>Stop</button>
            : <>
              <a className="button" href={`#/${id}/edit`}>Edit details</a>
              {leads.length > 0 && <a className="button" href={`/api/campaigns/${id}/export.md`}>Download pitches</a>}
              {leads.length > 0 && <a className="button" href={`/api/campaigns/${id}/copy.json`}>Save a copy</a>}
              <button className="primary" disabled={needsKey || !!blocked} onClick={() => act(`/campaigns/${id}/run`, "POST")}>
                {event.tasks.length || leads.length ? "Run agents again" : "Start the agents"}
              </button>
            </>}
        </div>
      </div>

      {needsKey && !running && (hosted
        ? <p className="notice">The agents can't start yet, because the website has no API key. Its owner needs to add one.</p>
        : <KeyForm onSaved={onKey} />)}
      {blocked && !running && <p className="notice">{blocked}</p>}
      {error && <p className="error" role="alert">{error}</p>}
      {event.run_message && <p className="notice">{event.run_message}</p>}
      {running && <Progress tasks={event.tasks} />}
      {!running && !leads.length && (
        <p className="empty">Nothing here yet. Start the agents to
          {details.find_count > 0 ? ` find ${details.find_count} businesses and` : ""} draft pitches.
          They will spend at most about ${details.max_cost.toFixed(2)}, and nothing gets sent.</p>
      )}
      {!running && leads.length > 0 && (
        <p className="muted">
          {event.cost > 0 && `Agent work so far: $${event.cost.toFixed(2)}. `}Running again leaves alone anything you edited or decided.
        </p>
      )}

      {leads.length > 0 && (
        <div className="split">
          <ul className="leads" aria-label="Businesses">
            {leads.map((b) => (
              <li key={b.id}>
                <button aria-current={b.id === open.id} onClick={() => setOpenId(b.id)}>
                  <Avatar name={b.name} />
                  <span className="name">{b.name}<small>{label(b)}</small></span>
                  <span className="score">{b.total ?? ""}</span>
                </button>
              </li>
            ))}
          </ul>
          <Lead key={`${open.id}-${open.outcome}`} lead={open} change={change} />
        </div>
      )}

      {!running && (
        <button className="link danger" onClick={() => confirm(`Delete "${details.event_name}" and its pitches? This can't be undone.`)
          && api(`/campaigns/${id}`, "DELETE").then(() => { location.hash = "#/"; }, (e) => setError(e.message))}>
          Delete this event</button>
      )}
    </>
  );
}

function KeyForm({ onSaved }) {
  const [key, setKey] = useState("");
  const [remember, setRemember] = useState(true);
  const [state, setState] = useState("");
  async function save(e) {
    e.preventDefault();
    setState("Checking");
    try {
      await api("/key", "POST", { key, remember });
      onSaved();
    } catch (err) {
      setState(err.message);
    }
  }
  return (
    <form className="notice" onSubmit={save}>
      <strong>Add your Claude API key to start the agents</strong>
      <p>Make one at <a href="https://platform.claude.com" target="_blank" rel="noreferrer">platform.claude.com</a>.
        It is billed separately from a Claude subscription.</p>
      <div className="row">
        <input type="password" aria-label="API key" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} required />
        <button className="primary">Save key</button>
      </div>
      <label className="check"><input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
        Remember it in this computer's password store</label>
      {state && <p role="status">{state}</p>}
    </form>
  );
}

export function Avatar({ name }) {
  const art = businessArt(name);
  return <span className={`avatar ${tint(name)}`} aria-hidden="true">{art ? <img src={art} alt="" /> : name.replace(/^the /i, "")[0]?.toUpperCase()}</span>;
}

function Progress({ tasks }) {
  const active = tasks.filter((t) => t.status === "running");
  return (
    <div className="notice working" role="status">
      <strong>The agents are working</strong>
      <ul>
        {active.map((t) => <li key={t.id}>{t.agent === "find" ? "Finding businesses" : `${AGENTS[t.agent]} ${t.business}`}</li>)}
        {!active.length && <li>Getting ready</li>}
      </ul>
    </div>
  );
}

const MESSAGES = { body: "Pitch", follow_up: "Follow-up", thank_you: "Thank-you" };

function Lead({ lead, change }) {
  const [tab, setTab] = useState(lead.status === "sent" ? "follow_up" : lead.status === "said yes" ? "thank_you" : "body");
  const [draft, setDraft] = useState({ subject: lead.subject, body: lead.body, follow_up: lead.follow_up, thank_you: lead.thank_you });
  const [note, setNote] = useState("");
  const { profile, score } = lead;

  async function save(fields) {
    try {
      await change(lead.id, fields);
      setNote("Saved");
    } catch (e) {
      setNote(e.message);
    }
  }
  const field = (name) => ({
    value: draft[name],
    onChange: (e) => { setDraft({ ...draft, [name]: e.target.value }); setNote("Not saved yet"); },
    onBlur: () => draft[name] !== lead[name] && save({ [name]: draft[name] }),
  });
  const subject = tab === "body" ? draft.subject : `${tab === "follow_up" ? "Re: " : "Thank you: "}${draft.subject}`;
  const mail = `mailto:${encodeURIComponent(profile?.contact_email || "").replace("%40", "@")}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(draft[tab].replaceAll("\n", "\r\n"))}`;
  const blanks = [...new Set(draft[tab].match(/\[[^\]]+\]/g) || [])];
  const copy = () => navigator.clipboard.writeText(draft[tab]).then(() => setNote("Copied"), () => setNote("Couldn't copy. Select the text instead."));

  return (
    <section className="lead" aria-label={lead.name}>
      <div className="lead-top">
        <Avatar name={lead.name} />
        <div><h2>{lead.name}</h2><p className="muted">{lead.address || label(lead)}</p></div>
        {lead.total != null && <b className="fit">{lead.total}<small>fit</small></b>}
      </div>
      {profile && <p>{profile.summary}</p>}
      {profile?.off_limits !== "no" && profile?.off_limits_reason && (
        <p className="notice">{profile.off_limits === "yes" ? "Off limits: " : "Might be off limits: "}{profile.off_limits_reason}</p>
      )}
      {!lead.body && !profile && <p className="muted">{lead.why || "Not researched yet."}</p>}

      {lead.body && (
        <>
          {lead.checks?.length > 0 && (
            <div className="notice"><strong>Check before sending</strong>
              <ul>{lead.checks.map((c) => <li key={c}>{c}</li>)}</ul></div>
          )}
          <div className="tabs" role="tablist">
            {Object.entries(MESSAGES).filter(([name]) => lead[name]).map(([name, title]) => (
              <button key={name} role="tab" aria-selected={tab === name} onClick={() => setTab(name)}>{title}</button>
            ))}
          </div>
          {tab === "body" && <label><span>Subject</span><input {...field("subject")} /></label>}
          <label><span>{MESSAGES[tab]}</span><textarea className="message" {...field(tab)} /></label>
          {blanks.length > 0 && <p className="muted">Still to fill in: {blanks.join(", ")}</p>}

          <div className="row">
            {["to review", "rejected"].includes(lead.status) && (
              <button className="primary" onClick={() => save({ status: "approved" })}>Approve</button>)}
            {["to review", "approved"].includes(lead.status) && (
              <button onClick={() => save({ status: "rejected" })}>Reject</button>)}
            {!["to review", "rejected"].includes(lead.status) && (
              <><a className="button" href={mail}>Open in my email</a><button onClick={copy}>Copy text</button></>)}
            {lead.status === "approved" && <button className="primary" onClick={() => save({ status: "sent" })}>I sent it</button>}
            {lead.status === "sent" && !lead.followed_up && tab === "follow_up" && (
              <button className="primary" onClick={() => save({ followed_up: true })}>I followed up</button>)}
            {lead.status === "sent" && (
              <><button onClick={() => save({ status: "said yes" })}>They said yes</button>
                <button onClick={() => save({ status: "said no" })}>They said no</button></>)}
            {!["to review", "rejected"].includes(lead.status) && (
              <button className="link" onClick={() => save({ status: "to review" })}>Back to review</button>)}
            <span className="muted" role="status">{note}</span>
          </div>
        </>
      )}

      {profile && (
        <>
          <h3>How to reach them</h3>
          <p>{profile.contact_route || "No public contact found."}{" "}
            {profile.contact_email && <a href={`mailto:${profile.contact_email}`}>{profile.contact_email}</a>}{" "}
            <Source url={profile.contact_url}>Contact page</Source></p>
        </>
      )}
      {score && (
        <>
          <h3>Score: {lead.total} out of 100</h3>
          <p>{score.summary}</p>
          <dl>{Object.entries(CRITERIA).map(([name, title]) => (
            <div key={name}><dt>{title}<Dots n={score[name].points} /></dt><dd>{score[name].reason}</dd></div>))}</dl>
        </>
      )}
      {profile && (
        <>
          <h3>What the agents found</h3>
          <ul>{[...profile.sponsorship_history, ...profile.facts].map((f) => (
            <li key={f.fact}>{f.fact} <Source url={f.source_url}>Source</Source></li>))}</ul>
          {profile.not_confirmed.length > 0 && (
            <><h3>Not confirmed</h3><ul>{profile.not_confirmed.map((n) => <li key={n}>{n}</li>)}</ul></>)}
        </>
      )}
    </section>
  );
}

function Source({ url, children }) {
  return /^https?:\/\//.test(url || "") ? <a href={url} target="_blank" rel="noreferrer">{children}</a> : null;
}
