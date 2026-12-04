import { FormEvent, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Plus } from 'lucide-react';
import { ApiError, api, useApi } from '../../api/client';
import type { AdminUserRow, AdminUsersData } from '../../api/types';
import { Avatar, ErrorMsg, Loading } from '../../components/Bits';
import { Modal } from '../../components/Modal';
import { useApp } from '../../state/AppContext';
import { ROLE_INFO, ROLE_LABELS, roleLabel, timeAgo } from '../../lib/format';
import { AdminShell } from './AdminShell';
import { ConfirmModal, CredentialsModal } from './Credentials';

export function StatusPills({ u }: { u: AdminUserRow }) {
  return (
    <span className="pills">
      <span className={`pill ${u.is_active ? '' : 'pill--muted'}`}>{u.is_active ? 'Active' : 'Inactive'}</span>
      {u.locked && <span className="pill pill--red">Locked</span>}
      {u.must_change_password && u.is_active && <span className="pill pill--dark">Temporary password</span>}
    </span>
  );
}

export function AdminUsers() {
  const { user: me } = useApp();
  const [search, setSearch] = useState('');
  const [q, setQ] = useState('');
  const [role, setRole] = useState('');
  const [status, setStatus] = useState('');
  useEffect(() => { const t = setTimeout(() => setQ(search), 250); return () => clearTimeout(t); }, [search]);

  const qs = new URLSearchParams();
  if (q.trim()) qs.set('search', q.trim());
  if (role) qs.set('role', role);
  if (status) qs.set('status', status);
  const { data, error, loading, reload } = useApi<AdminUsersData>(`/admin/users?${qs.toString()}`);

  const [adding, setAdding] = useState(false);
  const [creds, setCreds] = useState<{ email: string; password: string; title: string } | null>(null);
  const [confirm, setConfirm] = useState<{ u: AdminUserRow; kind: 'reset' | 'toggle' } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function runConfirm() {
    if (!confirm) return;
    const { u, kind } = confirm;
    try {
      if (kind === 'reset') {
        const r = await api.post<{ temporary_password: string; email: string }>(`/admin/users/${u.id}/reset-password`);
        setCreds({ email: r.email, password: r.temporary_password, title: `New password for ${u.name}` });
      } else {
        await api.put(`/admin/users/${u.id}`, { is_active: !u.is_active });
        setNotice(`${u.name} is now ${u.is_active ? 'inactive' : 'active'}.`);
      }
      reload();
    } catch (e) { setNotice((e as Error).message); }
    setConfirm(null);
  }

  return (
    <AdminShell>
      <div className="toolbar">
        <input className="toolbar__search" placeholder="Search by name or email" value={search}
               onChange={(e) => setSearch(e.target.value)} aria-label="Search users" />
        <select value={role} onChange={(e) => setRole(e.target.value)} aria-label="Role">
          <option value="">All roles</option>
          {Object.entries(ROLE_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select>
        <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status">
          <option value="">All statuses</option><option value="active">Active</option><option value="inactive">Inactive</option></select>
        <button className="btn btn--primary toolbar__add" onClick={() => setAdding(true)}><Plus size={16} /> Add user</button>
      </div>
      {notice && <p className="notice" role="status">{notice}</p>}
      {error && <ErrorMsg text={error} />}
      {loading && !data && <Loading />}
      {data && (
        <section className="card card--flush">
          <div className="tablewrap">
            <table className="table">
              <thead><tr><th>Person</th><th>Role</th><th>Status</th><th>Last sign-in</th><th className="num">Ideas</th><th className="num">Paths</th><th /></tr></thead>
              <tbody>
                {data.items.map((u) => (
                  <tr key={u.id}>
                    <td><Link to={`/admin/users/${u.id}`} className="person"><Avatar initials={u.initials} />
                      <span><strong>{u.name}</strong><br /><span className="small muted">{u.email}</span></span></Link></td>
                    <td>{roleLabel(u.role)}</td>
                    <td><StatusPills u={u} /></td>
                    <td className="nowrap">{timeAgo(u.last_login_at)}</td>
                    <td className="num">{u.ideas_submitted}</td>
                    <td className="num">{u.paths_completed}</td>
                    <td className="rowactions">
                      <button className="linkbtn" onClick={() => setConfirm({ u, kind: 'reset' })}>Reset password</button>
                      {u.id !== me.id && (
                        <button className="linkbtn" onClick={() => setConfirm({ u, kind: 'toggle' })}>{u.is_active ? 'Deactivate' : 'Activate'}</button>
                      )}
                    </td>
                  </tr>
                ))}
                {data.items.length === 0 && <tr><td colSpan={7} className="muted">No users match these filters.</td></tr>}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {adding && <AddUser onClose={() => setAdding(false)}
                          onCreated={(email, password, name) => { setAdding(false); setCreds({ email, password, title: `Account created for ${name}` }); reload(); }} />}
      {creds && <CredentialsModal email={creds.email} password={creds.password} title={creds.title} onClose={() => setCreds(null)} />}
      {confirm && (
        <ConfirmModal
          title={confirm.kind === 'reset' ? 'Reset password?' : confirm.u.is_active ? 'Deactivate account?' : 'Activate account?'}
          message={confirm.kind === 'reset'
            ? `${confirm.u.name} will be signed out and must use a new temporary password.`
            : confirm.u.is_active ? `${confirm.u.name} will be signed out and will not be able to sign in. Their ideas and history are kept.`
              : `${confirm.u.name} will be able to sign in again.`}
          confirmLabel={confirm.kind === 'reset' ? 'Reset password' : confirm.u.is_active ? 'Deactivate' : 'Activate'}
          onConfirm={runConfirm} onClose={() => setConfirm(null)} />
      )}
    </AdminShell>
  );
}

function AddUser({ onClose, onCreated }: { onClose: () => void; onCreated: (email: string, password: string, name: string) => void }) {
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<string>('Employee');
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setErrors({});
    try {
      const r = await api.post<{ user: AdminUserRow; temporary_password: string }>('/admin/users', { name, email, role });
      onCreated(r.user.email, r.temporary_password, r.user.name);
    } catch (err) {
      setErrors(err instanceof ApiError && Object.keys(err.errors).length ? err.errors : { form: (err as Error).message });
      setBusy(false);
    }
  }
  const Err = ({ k }: { k: string }) => (errors[k] ? <p className="field__error">{errors[k]}</p> : null);
  return (
    <Modal title="Add a user" onClose={onClose}>
      <form onSubmit={submit}>
        <div className="field"><label htmlFor="n">Full name</label><input id="n" value={name} onChange={(e) => setName(e.target.value)} autoFocus /><Err k="name" /></div>
        <div className="field"><label htmlFor="e">Email address</label><input id="e" type="email" value={email} onChange={(e) => setEmail(e.target.value)} /><Err k="email" />
          <p className="small muted">They sign in with this email.</p></div>
        <div className="field"><label htmlFor="r">Role</label>
          <select id="r" value={role} onChange={(e) => setRole(e.target.value)}>
            {ROLE_INFO.map((r) => <option key={r.value} value={r.value}>{r.label}: {r.description}</option>)}
          </select><Err k="role" /></div>
        <Err k="form" />
        <p className="small muted">A temporary password is generated. You will see it once so you can share it.</p>
        <div className="modal__actions">
          <button type="button" className="btn btn--outline" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn btn--primary" disabled={busy}>Create account</button>
        </div>
      </form>
    </Modal>
  );
}
