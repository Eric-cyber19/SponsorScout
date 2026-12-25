import { useEffect, useState } from "react";
import { api } from "./api.js";

export function SignIn({ code, onDone }) {
  const [value, setValue] = useState(code || "");
  const [error, setError] = useState("");
  async function submit(e) {
    e.preventDefault();
    setError("");
    // An invite link may be pasted whole.
    const typed = value.includes("#/join/") ? decodeURIComponent(value.split("#/join/")[1]) : value;
    try {
      await api("/sign-in", "POST", { code: typed.trim() });
      await onDone();
      history.replaceState(null, "", "#/"); // keeps the invite out of the browser's history
      dispatchEvent(new HashChangeEvent("hashchange"));
    } catch (err) {
      setError(err.message);
    }
  }
  return (
    <form className="signin" onSubmit={submit}>
      <h1>{code ? "You're invited to SponsorScout" : "Sign in to SponsorScout"}</h1>
      <p>Describe an event, and AI agents find businesses that could sponsor it and draft a message to each one.
        You review the messages and send them yourself.</p>
      {code
        ? <p className="muted">Don't share your invite link. Anyone who has it can use your account.</p>
        : <label><span>Invite link or code</span>
          <input type="password" value={value} onChange={(e) => setValue(e.target.value)} required autoComplete="current-password" /></label>}
      {error && <p className="error" role="alert">{error}</p>}
      <button className="primary">{code ? "Continue" : "Sign in"}</button>
    </form>
  );
}

const money = (n) => `$${n.toFixed(2)}`;

export default function People() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [name, setName] = useState("");
  const [limit, setLimit] = useState(5);
  const [link, setLink] = useState(null);
  const [copied, setCopied] = useState("");
  const load = () => api("/people").then(setData).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);
  if (!data) return <p>{error || "Loading"}</p>;

  async function invite(e) {
    e.preventDefault();
    setError("");
    try {
      const { code } = await api("/people", "POST", { name, spend_limit: limit });
      setLink({ name, url: `${location.origin}/#/join/${encodeURIComponent(code)}` });
      setCopied("");
      setName("");
      load();
    } catch (err) {
      setError(err.message);
    }
  }
  const change = (id, fields) => api(`/people/${id}`, "PATCH", fields).then(setData, (e) => setError(e.message));

  return (
    <>
      <h1>People</h1>
      <p>This month, everyone together has used {money(data.month)} of the {money(data.monthly_limit)} limit.</p>
      {error && <p className="error" role="alert">{error}</p>}

      <form className="row invite" onSubmit={invite}>
        <label><span>Name</span><input value={name} onChange={(e) => setName(e.target.value)} required /></label>
        <label><span>Total they can spend, in dollars</span>
          <input type="number" min="0" max="1000" step="0.5" value={limit} onChange={(e) => setLimit(e.target.value)} required /></label>
        <button className="primary">Create invite</button>
      </form>
      {link && (
        <div className="notice">
          <strong>Invite for {link.name}</strong>
          <p>Send them this link yourself. It is shown only once.</p>
          <div className="row">
            <input readOnly value={link.url} aria-label="Invite link" onFocus={(e) => e.target.select()} />
            <button onClick={() => navigator.clipboard.writeText(link.url).then(() => setCopied("Copied"), () => setCopied("Select the link and copy it"))}>Copy</button>
            <span role="status">{copied}</span>
          </div>
        </div>
      )}

      <div className="table"><table>
        <thead><tr><th>Name</th><th>Spent</th><th>Limit</th><th></th></tr></thead>
        <tbody>
          {data.people.map((p) => (
            <tr key={p.id}>
              <td>{p.name}{p.is_owner ? " (you)" : ""}</td>
              <td>{money(p.spent)}</td>
              <td>{p.is_owner ? "Monthly limit only" : (
                <input type="number" min="0" max="1000" step="0.5" defaultValue={p.spend_limit} aria-label={`Limit for ${p.name}`}
                  onBlur={(e) => e.target.value !== "" && Number(e.target.value) !== p.spend_limit && change(p.id, { spend_limit: e.target.value })} />)}</td>
              <td>{!p.is_owner && <button onClick={() => change(p.id, { active: !p.active })}>{p.active ? "Turn off" : "Turn on"}</button>}</td>
            </tr>
          ))}
        </tbody>
      </table></div>
      <p className="muted">Turning someone off signs them out right away and keeps their events. You can't see anyone's events here.</p>
    </>
  );
}
