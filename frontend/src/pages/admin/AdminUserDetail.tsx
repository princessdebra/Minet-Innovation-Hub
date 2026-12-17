import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowRight } from 'lucide-react';
import { api, useApi } from '../../api/client';
import type { AdminUserDetailData } from '../../api/types';
import { ErrorMsg, Loading, ProgressBar } from '../../components/Bits';
import { useApp } from '../../state/AppContext';
import { fmtDate, fmtDateTime, ROLE_LABELS, roleLabel, timeAgo } from '../../lib/format';
import { ActivityTable } from './ActivityTable';
import { AdminShell } from './AdminShell';
import { ConfirmModal, CredentialsModal } from './Credentials';
import { StatusPills } from './AdminUsers';

export function AdminUserDetail() {
  const { id } = useParams();
  const { user: me } = useApp();
  const { data, error, loading, reload } = useApi<AdminUserDetailData>(`/admin/users/${id}`);
  const [creds, setCreds] = useState<{ email: string; password: string } | null>(null);
  const [confirm, setConfirm] = useState<'reset' | 'toggle' | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function changeRole(role: string) {
    try {
      await api.put(`/admin/users/${id}`, { role });
      setNotice(`Role changed to ${roleLabel(role)}.`);
      reload();
    } catch (e) { setNotice((e as Error).message); }
  }
  async function saveAdUsername() {
    const v = window.prompt('Active Directory username (the one used to sign in, e.g. SmithJ). Leave empty to clear.', data?.user.ad_username ?? '');
    if (v === null) return;
    try { await api.put(`/admin/users/${id}`, { ad_username: v }); setNotice('Sign-in username saved.'); reload(); }
    catch (e) { setNotice((e as Error).message); }
  }
  const back = { to: '/admin/users', label: 'All users' };

  if (error) return <AdminShell title="User" back={back}><ErrorMsg text={error} /></AdminShell>;
  if (loading || !data) return <AdminShell title="User" back={back}><Loading /></AdminShell>;
  const u = data.user;

  async function run() {
    try {
      if (confirm === 'reset') {
        const r = await api.post<{ temporary_password: string; email: string }>(`/admin/users/${u.id}/reset-password`);
        setCreds({ email: r.email, password: r.temporary_password });
      } else {
        await api.put(`/admin/users/${u.id}`, { is_active: !u.is_active });
        setNotice(`${u.name} is now ${u.is_active ? 'inactive' : 'active'}.`);
      }
      reload();
    } catch (e) { setNotice((e as Error).message); }
    setConfirm(null);
  }

  return (
    <AdminShell title={u.name} subtitle={u.email} back={back}>
      {notice && <p className="notice" role="status">{notice}</p>}
      <section className="card userhead">
        <dl className="facts">
          <div><dt>Role</dt><dd>{roleLabel(u.role)}</dd></div>
          <div><dt>Sign-in username</dt><dd>{u.ad_username ?? 'not set'} <button className="btn btn--outline" style={{ marginLeft: 8, padding: "2px 10px", minHeight: 0 }} onClick={() => void saveAdUsername()}>Edit</button></dd></div>
          <div><dt>Status</dt><dd><StatusPills u={u} /></dd></div>
          <div><dt>Account created</dt><dd>{fmtDate(u.created_at)}</dd></div>
          <div><dt>Last sign-in</dt><dd>{fmtDateTime(u.last_login_at)}</dd></div>
          <div><dt>Last activity</dt><dd>{timeAgo(u.last_activity_at)}</dd></div>
          <div><dt>Ideas submitted</dt><dd>{u.ideas_submitted}</dd></div>
          <div><dt>Paths completed</dt><dd>{u.paths_completed}</dd></div>
          <div><dt>Mentor requests</dt><dd>{data.mentor_requests}</dd></div>
          <div><dt>Courses enrolled</dt><dd>{data.courses.length}</dd></div>
          <div><dt>Certificates</dt><dd>{data.certificates}</dd></div>
        </dl>
        <div className="userhead__actions">
          {u.id !== me.id && (
            <label className="rolepick">Role
              <select value={u.role} onChange={(e) => void changeRole(e.target.value)} aria-label="Change role">
                {Object.entries(ROLE_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </label>
          )}
          <button className="btn btn--outline" onClick={() => setConfirm('reset')}>Reset password</button>
          {u.id !== me.id && <button className="btn btn--outline" onClick={() => setConfirm('toggle')}>{u.is_active ? 'Deactivate' : 'Activate'}</button>}
        </div>
      </section>

      <div className="grid-2 admin-split">
        <section className="card">
          <h3 className="card-title">Ideas ({data.ideas.length})</h3>
          {data.ideas.length === 0 ? <p className="muted">No ideas yet.</p> : (
            <ul className="plain-list">
              {data.ideas.map((i) => (
                <li key={i.key}><span><Link to={`/admin/ideas?owner=${u.id}&open=${i.id}`}>{i.title}</Link>
                  <br /><span className="small muted">{i.reference_id ?? 'Draft'}{i.created_at ? ` · ${fmtDate(i.created_at)}` : ''}</span></span>
                  <span className="pill">{i.status}</span></li>
              ))}
            </ul>
          )}
        </section>
        <section className="card">
          <h3 className="card-title">Experiments and learning</h3>
          <ul className="plain-list">
            {data.experiments.map((e) => <li key={e.key}><span>{e.title}</span><span className="pill">{e.status}</span></li>)}
            {data.experiments.length === 0 && <li className="muted">No experiments.</li>}
          </ul>
          <p className="small muted spaced">Learning paths started</p>
          <ul className="plain-list">
            {data.learning.map((l) => (
              <li key={l.id} className="lp"><span>{l.title}</span><span className="lp__bar"><ProgressBar percent={l.percent} /></span>
                <span className="small">{l.percent}%</span></li>
            ))}
            {data.learning.length === 0 && <li className="muted">None started.</li>}
          </ul>
        </section>
      </div>

      <section className="card admin-split">
        <h3 className="card-title">Academy courses</h3>
        {data.courses.length === 0 ? <p className="muted">Not enrolled on any course.</p> : (
          <ul className="plain-list">
            {data.courses.map((c) => (
              <li key={c.id} className="lp"><span>{c.title}</span>
                <span className="lp__bar"><ProgressBar percent={c.percent} /></span>
                <span className="small">{c.completed_at ? 'Done' : `${c.percent}%`}</span></li>
            ))}
          </ul>
        )}
      </section>

      <section className="card">
        <div className="section-head"><h3>Recent activity</h3>
          <Link to={`/admin/activity?user=${u.id}`} className="cta">Full history <ArrowRight size={14} /></Link></div>
        <ActivityTable items={data.activity} empty="No activity recorded yet." />
      </section>

      {creds && <CredentialsModal email={creds.email} password={creds.password} title={`New password for ${u.name}`} onClose={() => setCreds(null)} />}
      {confirm && (
        <ConfirmModal title={confirm === 'reset' ? 'Reset password?' : u.is_active ? 'Deactivate account?' : 'Activate account?'}
          message={confirm === 'reset' ? `${u.name} will be signed out and must use a new temporary password.`
            : u.is_active ? `${u.name} will be signed out and will not be able to sign in. Their ideas and history are kept.` : `${u.name} will be able to sign in again.`}
          confirmLabel={confirm === 'reset' ? 'Reset password' : u.is_active ? 'Deactivate' : 'Activate'}
          onConfirm={run} onClose={() => setConfirm(null)} />
      )}
    </AdminShell>
  );
}
