import { useState } from "react";
import { api } from "./api.js";

/** A form that shows what went wrong and can't be sent twice. */
function Form({ onSend, button, children }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(e) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      await onSend(Object.fromEntries(new FormData(e.target)));
    } catch (err) {
      setError(err.message);
    }
    setBusy(false);
  }
  return (
    <form onSubmit={submit}>
      {children}
      {error && <p className="error" role="alert">{error}</p>}
      <button className="primary" disabled={busy}>{button}</button>
    </form>
  );
}

const Email = () => (
  <label><span>Email</span><input name="email" type="email" autoComplete="username" maxLength="254" required /></label>);
const NewPassword = ({ label = "Password" }) => (
  <label><span>{label}</span><small>At least 10 characters</small>
    <input name="password" type="password" autoComplete="new-password" minLength="10" maxLength="200" required /></label>);

function RecoveryCode({ code, onDone }) {
  const [copied, setCopied] = useState("");
  return (
    <>
      <h1>Save your recovery code</h1>
      <p>If you forget your password, this code is the only way back in. Keep it somewhere safe, such as your password
        manager. It is shown only once.</p>
      <div className="row">
        <input readOnly value={code} aria-label="Recovery code" onFocus={(e) => e.target.select()} />
        <button onClick={() => navigator.clipboard.writeText(code).then(() => setCopied("Copied"), () => setCopied("Select the code and copy it"))}>Copy</button>
        <span role="status">{copied}</span>
      </div>
      <button className="primary next" onClick={onDone}>I saved it</button>
    </>
  );
}

function SignUp({ onCode }) {
  return (
    <Form button="Create account" onSend={async (form) => onCode((await api("/sign-up", "POST", form)).recovery_code)}>
      <Email /><NewPassword />
    </Form>
  );
}

/** Everything someone sees before they are signed in. */
export function Welcome({ code, open, onDone }) {
  const [page, setPage] = useState(code ? "link" : open ? "sign up" : "sign in");
  const [recovery, setRecovery] = useState("");
  const go = (to, text) => <button type="button" className="link" onClick={() => setPage(to)}>{text}</button>;

  async function useCode(form) {
    const typed = form.code.includes("#/join/") ? decodeURIComponent(form.code.split("#/join/")[1]) : form.code;
    await api("/sign-in", "POST", { code: typed.trim() });
    await onDone();
    history.replaceState(null, "", "#/"); // keeps the invite out of the browser's history
    dispatchEvent(new HashChangeEvent("hashchange"));
  }

  if (recovery) return <div className="signin"><RecoveryCode code={recovery} onDone={onDone} /></div>;
  return (
    <div className="signin">
      {page === "sign up" && <>
        <h1>Find sponsors for your event</h1>
        <p>Describe an event, and AI agents find businesses that could sponsor it and draft a message to each one.
          You review the messages and send them yourself. It's free to try.</p>
        <SignUp onCode={setRecovery} />
        <p>Already have an account? {go("sign in", "Sign in")}</p>
        <p className="muted">Your email is only used to sign you in. Other people and the owner can't see your events on
          this website. They are stored on the owner's server.</p>
      </>}
      {page === "sign in" && <>
        <h1>Sign in to SponsorScout</h1>
        <Form key="in" button="Sign in" onSend={async (form) => { await api("/log-in", "POST", form); await onDone(); }}>
          <Email />
          <label><span>Password</span><input name="password" type="password" autoComplete="current-password" required /></label>
        </Form>
        <p className="row">{open && go("sign up", "Create an account")}{go("forgot", "Forgot your password?")}{go("link", "Use an invite or code")}</p>
      </>}
      {page === "forgot" && <>
        <h1>Set a new password</h1>
        <Form key="forgot" button="Save password" onSend={async (form) => setRecovery((await api("/recover", "POST", form)).recovery_code)}>
          <Email />
          <label><span>Recovery code</span><small>You saved it when you made your account.</small>
            <input name="recovery_code" autoComplete="off" required /></label>
          <NewPassword label="New password" />
        </Form>
        <p>{go("sign in", "Back to sign in")}</p>
      </>}
      {page === "link" && <>
        <h1>{code ? "You're invited to SponsorScout" : "Use an invite or code"}</h1>
        <Form key="link" button="Continue" onSend={useCode}>
          {code
            ? <><input type="hidden" name="code" value={code} /><p>AI agents find businesses that could sponsor your event and draft a message to each one.</p></>
            : <label><span>Invite link or code</span><input name="code" type="password" autoComplete="off" required /></label>}
        </Form>
        <p>{go("sign in", "Sign in with an email instead")}</p>
      </>}
    </div>
  );
}

/** The signed-in person's own settings. */
export default function Account({ person, onChange }) {
  const [recovery, setRecovery] = useState("");
  const [error, setError] = useState("");
  const leave = (path, method) => api(path, method).then(() => { location.hash = "#/"; onChange(); }, (e) => setError(e.message));

  if (recovery) {
    return <div className="signin"><RecoveryCode code={recovery} onDone={() => { location.hash = "#/"; onChange(); }} /></div>;
  }
  if (!person.email) {
    return (
      <div className="signin">
        <h1>Make an account</h1>
        <p>Use an email and password to open your events on any device. Everything you have here stays.
          {!person.is_owner && " The link you used before stops working."}</p>
        <SignUp onCode={setRecovery} />
      </div>
    );
  }
  return (
    <div className="signin">
      <h1>Your account</h1>
      <p>Signed in as {person.email}</p>
      <h2>Change your password</h2>
      <p>This signs out your other devices and gives you a new recovery code.</p>
      <Form button="Change password" onSend={async (form) => setRecovery((await api("/me/password", "POST", form)).recovery_code)}>
        <input type="hidden" name="email" autoComplete="username" value={person.email} />
        <label><span>Current password</span><input name="current" type="password" autoComplete="current-password" required /></label>
        <NewPassword label="New password" />
      </Form>
      {error && <p className="error" role="alert">{error}</p>}
      {!person.is_owner && <>
        <h2>Delete your account</h2>
        <button className="link danger" onClick={() => confirm("Delete your account, events and pitches? This can't be undone.") && leave("/me", "DELETE")}>
          Delete my account and events</button>
      </>}
    </div>
  );
}
