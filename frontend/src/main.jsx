import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { api } from "./api.js";
import Account, { Welcome } from "./Account.jsx";
import Details from "./Details.jsx";
import Dashboard from "./Dashboard.jsx";
import Event from "./Event.jsx";
import People from "./People.jsx";
import Home from "./Home.jsx";
import Icon from "./Icon.jsx";
import "@fontsource-variable/gabarito";
import "@fontsource-variable/figtree";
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
  const [, id, page, leadId] = hash.split("/");
  const entrance = ["sign-up", "sign-in", "join"].includes(id);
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
    if (!id && !problem) return <Home open={status.public} />;
    const done = () => refresh().then(() => { if (entrance) location.hash = "#/"; });
    return <Welcome key={code + id} code={code} first={id} open={status.public} google={status.google} problem={problem} onDone={done} />;
  }
  const { person } = status;

  let view = <Dashboard person={person} />;
  if (id === "people" && person?.is_owner) view = <People />;
  else if (id === "account" && person) view = <Account person={person} google={status.google} onChange={refresh} />;
  else if (id === "new") view = <Details key="new" />;
  else if (id && page === "edit") view = <Details key={id} id={id} />;
  else if (id && !entrance) view = <Event key={`${id}/${leadId}`} id={id} leadId={leadId} needsKey={!status.has_key} hosted={status.hosted} blocked={person?.out_of_money} onKey={refresh} />;

  const here = id === "people" || id === "account" || id === "new" ? id : id && !entrance ? "" : "home";
  const tab = (name, href, icon, text) => <a href={href} aria-current={here === name ? "page" : undefined}><Icon name={icon} /><span>{text}</span></a>;
  return (
    <div className="app">
      <header className="side">
        <a href="#/" className="brand">SponsorScout</a>
        <nav aria-label="Main">
          {tab("home", "#/", "home", "Home")}
          {tab("new", "#/new", "plus", "New event")}
          {person?.is_owner && tab("people", "#/people", "people", "People")}
          {person && tab("account", "#/account", "me", "Account")}
        </nav>
        <div className="side-end">
          {status.demo && <span className="tag">Demo<span className="long">: placeholder text</span></span>}
          {person && !person.is_owner && <span className="tag"><strong>${person.left.toFixed(2)}</strong> <span className="long">of agent work </span>left</span>}
          {!status.hosted && status.has_key && !status.demo && (
            <button className="link" onClick={() => confirm("Forget the saved API key on this computer?")
              && api("/key", "DELETE").then(setStatus)}>Forget API key</button>)}
          {(person?.email || person?.is_owner) && (
            <button className="out" onClick={() => api("/sign-out", "POST").then(() => { location.hash = "#/"; refresh(); })}><Icon name="out" /><span>Sign out</span></button>)}
        </div>
      </header>
      <main>{problem && <p className="error" role="alert">{problem}</p>}{view}</main>
    </div>
  );
}

createRoot(document.getElementById("root")).render(<App />);
