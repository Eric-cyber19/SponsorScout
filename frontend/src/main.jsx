import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { api } from "./api.js";
import Details from "./Details.jsx";
import Event from "./Event.jsx";
import "./style.css";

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
  const [, id, page] = useHash().split("/");
  const [status, setStatus] = useState(null);
  const refresh = () => api("/status").then(setStatus).catch(() => {});
  useEffect(() => { refresh(); }, []);

  let view = <Events />;
  if (id === "new") view = <Details key="new" />;
  else if (id && page === "edit") view = <Details key={id} id={id} />;
  else if (id) view = <Event key={id} id={id} needsKey={status && !status.has_key} onKey={refresh} />;

  return (
    <>
      <header className="top">
        <a href="#/" className="brand">SponsorScout</a>
        {status?.demo && <span className="tag warn">Demo: all results are placeholder text</span>}
        {status?.has_key && !status.demo && (
          <button className="link" onClick={() => confirm("Forget the saved API key on this computer?")
            && api("/key", "DELETE").then(setStatus)}>Forget API key</button>
        )}
      </header>
      <main>{view}</main>
    </>
  );
}

function Events() {
  const [events, setEvents] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => { api("/campaigns").then(setEvents).catch((e) => setError(e.message)); }, []);

  return (
    <>
      <div className="row spread">
        <h1>Your events</h1>
        <a className="button primary" href="#/new">New event</a>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {events?.length === 0 && (
        <div className="empty">
          <p>Describe an event and what you need from sponsors. The agents find businesses, research them, rank them
            and draft a message to each one.</p>
          <p>Nothing is ever sent. You review the messages and send them yourself.</p>
        </div>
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

createRoot(document.getElementById("root")).render(<StrictMode><App /></StrictMode>);
