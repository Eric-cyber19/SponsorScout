import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { api } from "./api.js";
import Account, { Welcome } from "./Account.jsx";
import Details from "./Details.jsx";
import Event from "./Event.jsx";
import People from "./People.jsx";
import "./style.css";

// Google sends people back with its answer after the #. Take it out of the address bar right away.
const fromGoogle = /^#(id_token|error)=|[#&]id_token=/.test(location.hash) ? new URLSearchParams(location.hash.slice(1)) : null;
if (fromGoogle) history.replaceState(null, "", "#/");
let sent = false;
const finishGoogle = () => (fromGoogle.get("id_token")
  ? api("/google/finish", "POST", { credential: fromGoogle.get("id_token") })
  : Promise.reject(new Error("Google sign-in was cancelled.")));

function useHash() {
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    const update = () => { setHash(location.hash); scrollTo(0, 0); };
    addEventListener("hashchange", update);
    return () => removeEventListener("hashchange", update);
  }, []);
  return hash;
}

function App() {
  const [status, setStatus] = useState(null);
  const refresh = () => api("/status").then(setStatus).catch(() => {});
  const hash = useHash();
  const [, id, page] = hash.split("/");
  const [problem, setProblem] = useState("");
  useEffect(() => {
    if (fromGoogle && !sent) {
      sent = true;
      finishGoogle().catch((e) => setProblem(e.message)).then(refresh);
    } else {
      setProblem("");
      refresh();
    }
  }, [hash]);

  if (!status) return null;
  if (status.hosted && (!status.person || id === "join")) {
    const code = id === "join" ? decodeURIComponent(page || "") : "";
    return <main><Welcome key={code} code={code} open={status.public} google={status.google} problem={problem} onDone={refresh} /></main>;
  }
  const { person } = status;

  let view = <Events noAccount={person && !person.email} />;
  if (id === "people" && person?.is_owner) view = <People />;
  else if (id === "account" && person) view = <Account person={person} google={status.google} onChange={refresh} />;
  else if (id === "new") view = <Details key="new" />;
  else if (id && page === "edit") view = <Details key={id} id={id} />;
  else if (id) view = <Event key={id} id={id} needsKey={!status.has_key} hosted={status.hosted} blocked={person?.out_of_money} onKey={refresh} />;

  return (
    <>
      <header className="top">
        <a href="#/" className="brand">SponsorScout</a>
        {status.demo && <span className="tag warn">Demo: all results are placeholder text</span>}
        {!status.hosted && status.has_key && !status.demo && (
          <button className="link" onClick={() => confirm("Forget the saved API key on this computer?")
            && api("/key", "DELETE").then(setStatus)}>Forget API key</button>
        )}
        {person?.is_owner && <a href="#/people">People</a>}
        {person && !person.is_owner && (
          <span className="muted">${person.left.toFixed(2)} left</span>)}
        {person && <a href="#/account">Account</a>}
        {(person?.email || person?.is_owner) && <button className="link" onClick={() => api("/sign-out", "POST").then(refresh)}>Sign out</button>}
      </header>
      <main>{problem && <p className="error" role="alert">{problem}</p>}{view}</main>
    </>
  );
}

function Events({ noAccount }) {
  const [events, setEvents] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => { api("/campaigns").then(setEvents).catch((e) => setError(e.message)); }, []);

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

  return (
    <>
      <div className="row spread">
        <h1>Your events</h1>
        <div className="row">
          <label className="button">Open a saved copy
            <input type="file" accept=".json,application/json" className="hidden" onChange={open} /></label>
          <a className="button primary" href="#/new">New event</a>
        </div>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {events?.length === 0 && (
        <div className="empty">
          <p>Describe an event and what you need from sponsors. The agents find businesses, research them, rank them
            and draft a message to each one.</p>
          <p>Nothing is ever sent. You review the messages and send them yourself.</p>
        </div>
      )}
      {noAccount && (
        <p className="notice"><a href="#/account">Make an account</a> to sign in with an email and password on any device.
          Your events here stay with you.</p>
      )}
      <ul className="events">
        {events?.map((e) => (
          <li key={e.id}>
            <a href={`#/${e.id}`}>
              <strong>{e.event_name}</strong>
              <span className="muted">{[e.organization, e.event_when].filter(Boolean).join(", ")}</span>
              <span className="muted">
                {e.run_status === "running" ? "Agents working" : e.drafts ? `${e.drafts} pitches` : "No pitches yet"}
              </span>
            </a>
          </li>
        ))}
      </ul>
    </>
  );
}

createRoot(document.getElementById("root")).render(<App />);
