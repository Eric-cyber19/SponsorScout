import { useEffect, useState } from "react";
import { api } from "./api.js";

const WEIGHTS = { past_support: 30, audience_match: 25, event_fit: 20, local: 15, reachable: 10 };
const BLANK = {
  organization: "", about: "", sender_name: "", sender_title: "", phone: "", area: "",
  event_name: "", event_when: "", event_details: "", audience: "", needs: "", offers: [], past_sponsors: [],
  sponsor_kinds: "", find_count: 10, own_list: [], own_list_note: "", never_approach: [], policy: [], flag_words: [],
  weights: WEIGHTS, min_score: 40, max_cost: 5,
};
export const CRITERIA = {
  past_support: "Past support", audience_match: "Audience match", event_fit: "Fits what you need",
  local: "Local", reachable: "Easy to reach",
};

export default function Details({ id }) {
  const [d, setD] = useState(id ? null : BLANK);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    if (id) api(`/campaigns/${id}`).then((c) => setD(c.details)).catch((e) => setError(e.message));
  }, [id]);
  if (!d) return <p>{error || "Loading"}</p>;

  const set = (name, value) => setD((old) => ({ ...old, [name]: value }));
  const text = (name, label, props = {}) => {
    const { hint, lines, big, ...rest } = props;
    const Input = lines || big ? "textarea" : "input";
    return (
      <label>
        <span>{label}{rest.required && <em> (needed)</em>}</span>
        {hint && <small>{hint}</small>}
        <Input rows={lines || big ? 3 : undefined} value={lines ? d[name].join("\n") : d[name]} {...rest}
          onChange={(e) => set(name, lines ? e.target.value.split("\n") : e.target.value)} />
      </label>
    );
  };
  const number = (name, label, props) => (
    <label><span>{label}</span>
      <input type="number" value={d[name]} onChange={(e) => set(name, e.target.value)} required {...props} />
    </label>
  );

  async function save(e) {
    e.preventDefault();
    setSaving(true);
    setError("");
    try {
      const saved = await api(id ? `/campaigns/${id}` : "/campaigns", id ? "PUT" : "POST", d);
      location.hash = `#/${saved.id}`;
    } catch (err) {
      setError(err.message);
      setSaving(false);
    }
  }
  const weightTotal = Object.values(d.weights).reduce((a, b) => a + Number(b), 0);

  return (
    <form onSubmit={save} className="details">
      <h1>{id ? "Edit details" : "New event"}</h1>

      <fieldset>
        <legend>The event</legend>
        {text("event_name", "What is the event?", { required: true, placeholder: "Spring 5K, school play, hackathon" })}
        <div className="two">
          {text("event_when", "When is it?", { placeholder: "Saturday, May 8, 2027" })}
          {text("area", "Where should sponsors be?", { required: true, placeholder: "Town and state, or a neighborhood" })}
        </div>
        {text("audience", "Who will be there?", { required: true, placeholder: "About 200 students and their families" })}
        {text("event_details", "Anything else the agents should know?", { big: true,
          hint: "Include anything they should not mention, such as a venue that isn't booked yet." })}
      </fieldset>

      <fieldset>
        <legend>The ask</legend>
        {text("needs", "What do you need from sponsors?", { big: true, required: true,
          placeholder: "Cash, prizes, food for 50 people, a venue" })}
        {text("offers", "What do sponsors get back?", { lines: true, required: true,
          hint: "One per line. Pitches only promise what is listed here.", placeholder: "Logo on the banner\nInstagram post" })}
        {text("past_sponsors", "Who has sponsored you before?", { lines: true,
          hint: "One per line, with what they gave. Pitches only thank businesses listed here." })}
      </fieldset>

      <fieldset>
        <legend>You</legend>
        {text("organization", "Group or organization", { required: true })}
        {text("about", "About your group", { hint: "A sentence or two, such as size, what you do and your followers." })}
        <div className="two">
          {text("sender_name", "Your name", { required: true, autoComplete: "name" })}
          {text("sender_title", "Your role")}
        </div>
        {text("phone", "Phone", { hint: "Goes at the end of each pitch. Leave it blank to add it later.", type: "tel" })}
      </fieldset>

      <fieldset>
        <legend>Which sponsors</legend>
        <div className="two">
          {number("find_count", "How many should the agents find?", { min: 0, max: 30 })}
          {text("sponsor_kinds", "What kind?", { placeholder: "Any, or local restaurants, tech companies" })}
        </div>
        {text("own_list", "Businesses you already have in mind", { lines: true, rows: 5,
          hint: "One per line: Name | why it fits | what to ask for. Only the name is needed." })}
        {d.own_list.some(Boolean) && text("own_list_note", "Anything to know about your list?", {
          hint: "For example, that they sponsored someone else's event and not yours." })}
        {text("never_approach", "Who should never be asked?", { lines: true,
          hint: "One per line. Matching businesses get no pitch.", placeholder: "Bars and breweries" })}
        {text("policy", "Rules every pitch must follow", { lines: true, hint: "One per line." })}
        {text("flag_words", "Words to warn you about", { lines: true, hint: "One per line. You see a warning if a message uses one." })}
      </fieldset>

      <details>
        <summary>Scoring and cost</summary>
        <div className="two">
          {number("max_cost", "Most to spend per run, in dollars", { min: 0.5, max: 100, step: 0.5 })}
          {number("min_score", "Lowest score that gets a pitch", { min: 0, max: 100 })}
        </div>
        <p className="muted">How much each part of the score counts. They must add up to 100. Now: {weightTotal}.</p>
        <div className="weights">
          {Object.entries(CRITERIA).map(([name, label]) => (
            <label key={name}><span>{label}</span>
              <input type="number" min="0" max="100" value={d.weights[name]}
                onChange={(e) => set("weights", { ...d.weights, [name]: e.target.value })} />
            </label>
          ))}
        </div>
      </details>

      {error && <p className="error" role="alert">{error}</p>}
      <div className="row">
        <button className="primary" disabled={saving}>Save</button>
        <a className="button" href={id ? `#/${id}` : "#/"}>Cancel</a>
      </div>
    </form>
  );
}
