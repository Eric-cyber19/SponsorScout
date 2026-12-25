import { useState } from "react";
import { api } from "./api.js";
import { img } from "./art.js";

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

function Google({ children = "Continue with Google" }) {
  const [error, setError] = useState("");
  const go = () => api("/google/start", "POST").then((r) => { location.href = r.go_to; }, (e) => setError(e.message));
  return (
    <>
      <button type="button" className="google" onClick={go}>
        <svg viewBox="0 0 48 48" width="20" height="20" aria-hidden="true">
          <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z" />
          <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z" />
          <path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z" />
          <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z" />
        </svg>{children}</button>
      {error && <p className="error" role="alert">{error}</p>}
    </>
  );
}
const Or = () => <p className="muted or">or use an email and password</p>;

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

/** The sign-in pages: a form beside a picture. */
function Door({ children }) {
  return (
    <div className="door">
      <div className="door-form"><a href="#/" className="brand">SponsorScout</a><div className="signin">{children}</div></div>
      <div className="door-art coral" aria-hidden="true">
        <p>Find your yes.</p>
        <img src={img("handshake")} alt="" /><img src={img("running_shoe")} alt="" /><img src={img("pizza")} alt="" /><img src={img("performing_arts")} alt="" />
      </div>
    </div>
  );
}

/** Everything someone sees before they are signed in. */
export function Welcome({ code, first, open, google, problem, onDone }) {
  const [page, setPage] = useState(code ? "link" : open && first === "sign-up" ? "sign up" : "sign in");
  const [recovery, setRecovery] = useState("");
  const go = (to, text) => <button type="button" className="link" onClick={() => setPage(to)}>{text}</button>;

  async function useCode(form) {
    const typed = form.code.includes("#/join/") ? decodeURIComponent(form.code.split("#/join/")[1]) : form.code;
    await api("/sign-in", "POST", { code: typed.trim() });
    await onDone();
    history.replaceState(null, "", "#/"); // keeps the invite out of the browser's history
    dispatchEvent(new HashChangeEvent("hashchange"));
  }

  if (recovery) return <Door><RecoveryCode code={recovery} onDone={onDone} /></Door>;
  return (
    <Door>
      {problem && <p className="error" role="alert">{problem}</p>}
      {page === "sign up" && <>
        <h1>Let's find your yes</h1>
        <p>It's free to try. Make an account and plan your first event.</p>
        {google && <><Google /><Or /></>}
        <SignUp onCode={setRecovery} />
        <p>Already have an account? {go("sign in", "Sign in")}</p>
        <p className="muted">Your email is only used to sign you in. Other people and the owner can't see your events on
          this website. They are stored on the owner's server.
          {" "}<a href="/privacy.html">Privacy</a></p>
      </>}
      {page === "sign in" && <>
        <h1>Welcome back</h1>
        {google && <><Google /><Or /></>}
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
    </Door>
  );
}

/** The signed-in person's own settings. */
export default function Account({ person, google, onChange }) {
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
        {google && <><Google /><Or /></>}
        <SignUp onCode={setRecovery} />
      </div>
    );
  }
  return (
    <div className="signin">
      <h1>Your account</h1>
      <p>Signed in as {person.email}</p>
      {person.google
        ? <p>{person.has_password ? "You can sign in with Google or your password." : "You sign in with Google."}</p>
        : google && <Google>Connect Google</Google>}
      {person.has_password && <>
      <h2>Change your password</h2>
      <p>This signs out your other devices and gives you a new recovery code.</p>
      <Form button="Change password" onSend={async (form) => setRecovery((await api("/me/password", "POST", form)).recovery_code)}>
        <input type="hidden" name="email" autoComplete="username" value={person.email} />
        <label><span>Current password</span><input name="current" type="password" autoComplete="current-password" required /></label>
        <NewPassword label="New password" />
      </Form>
      </>}
      {error && <p className="error" role="alert">{error}</p>}
      {!person.is_owner && <>
        <h2>Delete your account</h2>
        <button className="link danger" onClick={() => confirm("Delete your account, events and pitches? This can't be undone.") && leave("/me", "DELETE")}>
          Delete my account and events</button>
      </>}
    </div>
  );
}
