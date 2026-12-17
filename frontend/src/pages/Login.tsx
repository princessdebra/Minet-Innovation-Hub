import { FormEvent, ReactNode, useState } from 'react';
import { ApiError, api } from '../api/client';
import type { User } from '../api/types';
import logo from '../assets/minet-logo-stacked.png';

function AuthShell({ title, intro, children }: { title: string; intro?: string; children: ReactNode }) {
  return (
    <div className="auth">
      <div className="auth__card card">
        <img className="auth__logo" src={logo} alt="Minet, Centre for Innovation and Analytics" />
        <h1>{title}</h1>
        {intro && <p className="muted auth__intro">{intro}</p>}
        {children}
      </div>
    </div>
  );
}

export function Login({ onSignedIn }: { onSignedIn: () => Promise<void> }) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError(null);
    try { await api.post('/auth/login', { email, password }); await onSignedIn(); }
    catch (err) { setError(err instanceof ApiError ? err.message : 'Could not sign in.'); setBusy(false); }
  }

  return (
    <AuthShell title="Sign in to the Innovation Hub"
               intro="Sign in with your Minet network username and password, the ones you use to log in to your computer.">
      <form onSubmit={submit} className="auth__form">
        <div className="field"><label htmlFor="email">Username</label>
          <input id="email" type="text" autoComplete="username" value={email} autoFocus
                 placeholder="Your network username" autoCapitalize="none" spellCheck={false}
                 onChange={(e) => setEmail(e.target.value)} required /></div>
        <div className="field"><label htmlFor="password">Password</label>
          <input id="password" type="password" autoComplete="current-password" value={password}
                 onChange={(e) => setPassword(e.target.value)} required /></div>
        {error && <p className="field__error" role="alert">{error}</p>}
        <button type="submit" className="btn btn--primary btn--lg btn--block" disabled={busy}>
          {busy ? 'Signing in...' : 'Sign in'}
        </button>
      </form>
      <p className="small muted auth__foot">Use your username only, without the @ and everything after it. Forgotten your password? Reset it through IT, as for your Windows account.</p>
    </AuthShell>
  );
}

export function ChangePasswordForm({ onDone, submitLabel = 'Save password' }:
  { onDone: () => void | Promise<void>; submitLabel?: string }) {
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [confirm, setConfirm] = useState('');
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (next !== confirm) { setErrors({ confirm: 'The two new passwords do not match.' }); return; }
    setBusy(true); setErrors({});
    try { await api.post<User>('/auth/change-password', { current_password: current, new_password: next }); await onDone(); }
    catch (err) {
      setErrors(err instanceof ApiError && Object.keys(err.errors).length ? err.errors : { form: (err as Error).message });
      setBusy(false);
    }
  }
  const Err = ({ k }: { k: string }) => (errors[k] ? <p className="field__error" role="alert">{errors[k]}</p> : null);

  return (
    <form onSubmit={submit} className="auth__form">
      <div className="field"><label htmlFor="cur">Current or temporary password</label>
        <input id="cur" type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} required />
        <Err k="current_password" /></div>
      <div className="field"><label htmlFor="new">New password</label>
        <input id="new" type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} required />
        <p className="small muted">At least 10 characters, with a letter and a number.</p><Err k="new_password" /></div>
      <div className="field"><label htmlFor="conf">Confirm new password</label>
        <input id="conf" type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} required />
        <Err k="confirm" /></div>
      <Err k="form" />
      <button type="submit" className="btn btn--primary btn--lg btn--block" disabled={busy}>{busy ? 'Saving...' : submitLabel}</button>
    </form>
  );
}

export function ChangePasswordScreen({ user, onDone, onLogout }:
  { user: User; onDone: () => Promise<void>; onLogout: () => Promise<void> }) {
  return (
    <AuthShell title="Set your own password"
               intro={`Welcome, ${user.name.split(' ')[0]}. Your account uses a temporary password, so please choose a new one before you continue.`}>
      <ChangePasswordForm onDone={onDone} submitLabel="Save and continue" />
      <p className="small auth__foot"><button className="linkbtn" onClick={() => void onLogout()}>Sign out</button></p>
    </AuthShell>
  );
}
