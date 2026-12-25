import { useEffect, useState } from "react";
import { api } from "./api.js";

const joinLink = (code) => `${location.origin}/#/join/${encodeURIComponent(code)}`;

function CopyLink({ title, url, children }) {
  const [copied, setCopied] = useState("");
  return (
    <div className="notice">
      <strong>{title}</strong>
      <p>{children}</p>
      <div className="row">
        <input readOnly value={url} aria-label="Link" onFocus={(e) => e.target.select()} />
        <button onClick={() => navigator.clipboard.writeText(url).then(() => setCopied("Copied"), () => setCopied("Select the link and copy it"))}>Copy</button>
        <span role="status">{copied}</span>
      </div>
    </div>
  );
}

const money = (n) => `$${n.toFixed(2)}`;

export default function People() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [name, setName] = useState("");
  const [limit, setLimit] = useState(5);
  const [link, setLink] = useState(null);
  const load = () => api("/people").then(setData).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);
  if (!data) return <p>{error || "Loading"}</p>;

  async function invite(e) {
    e.preventDefault();
    setError("");
    try {
      const { code } = await api("/people", "POST", { name, spend_limit: limit });
      setLink({ name, url: joinLink(code) });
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

      <PublicLink key={JSON.stringify(data.public)} data={data} onSaved={setData} />

      <h2>Invite someone with their own limit</h2>
      <form className="row invite" onSubmit={invite}>
        <label><span>Name</span><input value={name} onChange={(e) => setName(e.target.value)} required /></label>
        <label><span>Total they can spend, in dollars</span>
          <input type="number" min="0" max="1000" step="0.5" value={limit} onChange={(e) => setLimit(e.target.value)} required /></label>
        <button className="primary">Create invite</button>
      </form>
      {link && (
        <CopyLink key={link.url} title={`Invite for ${link.name}`} url={link.url}>Send them this link yourself. It is shown only once.</CopyLink>)}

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

function PublicLink({ data, onSaved }) {
  const [form, setForm] = useState({ ...data.public, public: !!data.public.public });
  const [state, setState] = useState("");
  async function save(e) {
    e.preventDefault();
    setState("");
    try {
      onSaved(await api("/public", "PUT", form));
    } catch (err) {
      setState(err.message);
    }
  }
  const amount = (name, label) => (
    <label><span>{label}</span>
      <input type="number" min="0" max="1000" step="0.5" required value={form[name]} onChange={(e) => setForm({ ...form, [name]: e.target.value })} /></label>
  );
  return (
    <form onSubmit={save}>
      <h2>Public link</h2>
      <p>{data.public.public
        ? <>Anyone can sign up at <strong>{location.origin}</strong>. </>
        : "Only people you invite can use the website. "}
        {data.visitors} {data.visitors === 1 ? "person has" : "people have"} signed up there. They used {money(data.visitors_month)} this month.</p>
      <label className="check"><input type="checkbox" checked={form.public} onChange={(e) => setForm({ ...form, public: e.target.checked })} />
        Let anyone sign up</label>
      <div className="row invite">
        {amount("free_each", "Free for each person, in dollars")}
        {amount("free_month", "Free for all of them each month, in dollars")}
        <button className="primary">Save</button>
        {state && <span role="alert" className="error">{state}</span>}
      </div>
    </form>
  );
}
