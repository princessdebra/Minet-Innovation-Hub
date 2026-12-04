import { useState } from 'react';
import { Modal } from '../../components/Modal';

export function CredentialsModal({ email, password, onClose, title = 'Share these sign-in details' }:
  { email: string; password: string; onClose: () => void; title?: string }) {
  const [copied, setCopied] = useState(false);
  const text = `Innovation Hub sign-in\nAddress: ${window.location.origin}\nEmail: ${email}\nTemporary password: ${password}\nYou will be asked to choose your own password when you first sign in.`;
  return (
    <Modal title={title} onClose={onClose}>
      <p className="muted">This password is shown once and is not stored in readable form. Share it with the person directly.</p>
      <dl className="creds">
        <div><dt>Email</dt><dd>{email}</dd></div>
        <div><dt>Temporary password</dt><dd><code>{password}</code></dd></div>
        <div><dt>Address</dt><dd>{window.location.origin}</dd></div>
      </dl>
      <p className="small muted">They will be asked to set their own password at first sign-in.</p>
      <div className="modal__actions">
        <button className="btn btn--outline" onClick={async () => { await navigator.clipboard.writeText(text).catch(() => undefined); setCopied(true); }}>
          {copied ? 'Copied' : 'Copy details'}
        </button>
        <button className="btn btn--primary" onClick={onClose}>Done</button>
      </div>
    </Modal>
  );
}

export function ConfirmModal({ title, message, confirmLabel, onConfirm, onClose }:
  { title: string; message: string; confirmLabel: string; onConfirm: () => void | Promise<void>; onClose: () => void }) {
  const [busy, setBusy] = useState(false);
  return (
    <Modal title={title} onClose={onClose}>
      <p className="muted">{message}</p>
      <div className="modal__actions">
        <button className="btn btn--outline" onClick={onClose}>Cancel</button>
        <button className="btn btn--primary" disabled={busy} onClick={async () => { setBusy(true); await onConfirm(); }}>{confirmLabel}</button>
      </div>
    </Modal>
  );
}
