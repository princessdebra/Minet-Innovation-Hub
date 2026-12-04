import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ChevronDown } from 'lucide-react';
import { roleLabel } from '../lib/format';
import { useApp } from '../state/AppContext';
import { ChangePasswordForm } from '../pages/Login';
import { Modal } from './Modal';

export function AccountMenu() {
  const { user, logout } = useApp();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [pw, setPw] = useState(false);
  const [done, setDone] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const close = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, []);

  return (
    <div className="account" ref={ref}>
      <button className="account__btn" onClick={() => setOpen((o) => !o)} aria-haspopup="menu" aria-expanded={open}>
        {user.name} <ChevronDown size={14} />
      </button>
      {open && (
        <div className="account__menu" role="menu">
          <div className="account__who"><strong>{user.name}</strong><span>{user.email}</span>
            <span className="pills"><span className="pill">{roleLabel(user.role)}</span>
              {user.level && user.role !== 'SuperAdmin' && user.role !== 'ITAdmin' && <span className="pill pill--dark">{user.level}</span>}</span></div>
          <button role="menuitem" onClick={() => { setOpen(false); setDone(false); setPw(true); }}>Change password</button>
          <button role="menuitem" onClick={async () => { navigate('/'); await logout(); }}>Sign out</button>
        </div>
      )}
      {pw && (
        <Modal title="Change password" onClose={() => setPw(false)}>
          {done ? (
            <><p>Your password has been changed.</p><button className="btn btn--primary" onClick={() => setPw(false)}>Close</button></>
          ) : <ChangePasswordForm onDone={() => setDone(true)} />}
        </Modal>
      )}
    </div>
  );
}
