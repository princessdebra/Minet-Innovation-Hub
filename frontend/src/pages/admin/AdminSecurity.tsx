import { useEffect, useState } from 'react';
import { Download } from 'lucide-react';
import { api, useApi } from '../../api/client';
import type { SecurityAccount, SecurityEvent, SecurityOverview } from '../../api/types';
import { ErrorMsg, Loading, Tabs } from '../../components/Bits';
import { useApp } from '../../state/AppContext';
import { fmtDateTime, roleLabel, timeAgo } from '../../lib/format';
import { AdminShell } from './AdminShell';
import { ConfirmModal, CredentialsModal } from './Credentials';

type Tab = 'overview' | 'events' | 'accounts';
const TABS: { id: Tab; label: string }[] = [
  { id: 'overview', label: 'Overview' }, { id: 'events', label: 'Sign-in and password log' }, { id: 'accounts', label: 'Accounts' },
];
const KINDS: { value: string; label: string }[] = [
  { value: '', label: 'Everything' }, { value: 'failed', label: 'Failed sign-ins' }, { value: 'lockout', label: 'Lockouts and unlocks' },
  { value: 'password', label: 'Password changes and resets' }, { value: 'signin', label: 'Sign-ins and sign-outs' },
  { value: 'accounts', label: 'Account and role changes' },
];

export function AdminSecurity() {
  const [tab, setTab] = useState<Tab>('overview');
  return (
    <AdminShell title="Security" subtitle="Sign-ins, failed attempts, lockouts and password changes. This view shows no ideas or course content.">
      <Tabs tabs={TABS} value={tab} onChange={setTab} />
      {tab === 'overview' && <Overview go={setTab} />}
      {tab === 'events' && <Events />}
      {tab === 'accounts' && <Accounts />}
    </AdminShell>
  );
}

function Overview({ go }: { go: (t: Tab) => void }) {
  const { data, error, loading } = useApi<SecurityOverview>('/admin/security/overview');
  if (error) return <ErrorMsg text={error} />;
  if (loading || !data) return <Loading />;
  const cards = [
    { label: 'Failed sign-ins, last 24 hours', value: data.failed_24h }, { label: 'Failed sign-ins, last 7 days', value: data.failed_7d },
    { label: 'Sign-ins, last 24 hours', value: data.signins_24h }, { label: 'Password changes, last 7 days', value: data.password_changes_7d },
    { label: 'Active sessions now', value: data.active_sessions }, { label: 'Waiting to set a password', value: data.must_change_password },
  ];
  return (
    <>
      <div className="grid-4 stats">
        {cards.map((c) => <div key={c.label} className="card stat"><span className="small muted">{c.label}</span><strong>{c.value}</strong></div>)}
      </div>
      <div className="grid-2">
        <section className="card">
          <h3 className="card-title">Locked accounts</h3>
          {data.locked_now.length === 0 ? <p className="muted">No accounts are locked.</p> : (
            <ul className="plainlist">
              {data.locked_now.map((u) => (
                <li key={u.id}><strong>{u.name}</strong> <span className="small muted">{u.email}, {roleLabel(u.role)}</span>
                  <br /><span className="small">Unlocks by itself at {fmtDateTime(u.locked_until)}</span></li>
              ))}
            </ul>
          )}
          <button className="linkbtn" onClick={() => go('accounts')}>Open accounts</button>
        </section>
        <section className="card">
          <h3 className="card-title">Addresses with many failed sign-ins</h3>
          {data.noisy_addresses.length === 0 ? <p className="muted">Nothing unusual in the last 24 hours.</p> : (
            <ul className="plainlist">
              {data.noisy_addresses.map((a) => <li key={a.ip}><strong>{a.ip}</strong> <span className="small muted">{a.failures} failed attempts</span></li>)}
            </ul>
          )}
          <p className="small muted">Five or more failures from one address in a day are listed here. More than 20 in 15 minutes blocks that address for a while.</p>
        </section>
      </div>
      <section className="card">
        <h3 className="card-title">Latest events</h3>
        <EventTable items={data.recent} />
        <button className="linkbtn" onClick={() => go('events')}>See the full log</button>
      </section>
    </>
  );
}

function EventTable({ items }: { items: SecurityEvent[] }) {
  if (items.length === 0) return <p className="muted">Nothing to show.</p>;
  return (
    <div className="tablewrap">
      <table className="table">
        <thead><tr><th>When</th><th>Event</th><th>Person</th><th>Address</th></tr></thead>
        <tbody>
          {items.map((e) => (
            <tr key={e.id}>
              <td className="nowrap">{fmtDateTime(e.time)}</td>
              <td>{e.summary}</td>
              <td>{e.user ?? e.email ?? 'Unknown'}</td>
              <td className="nowrap">{e.ip ?? ''}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const PAGE = 50;
function Events() {
  const { can } = useApp();
  const [kind, setKind] = useState('');
  const [search, setSearch] = useState('');
  const [q, setQ] = useState('');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [offset, setOffset] = useState(0);
  useEffect(() => { const t = setTimeout(() => { setQ(search); setOffset(0); }, 300); return () => clearTimeout(t); }, [search]);
  const qs = new URLSearchParams();
  if (kind) qs.set('kind', kind);
  if (q.trim()) qs.set('q', q.trim());
  if (from) qs.set('date_from', from);
  if (to) qs.set('date_to', to);
  const base = qs.toString();
  const page = new URLSearchParams(base); page.set('limit', String(PAGE)); page.set('offset', String(offset));
  const { data, error, loading } = useApi<{ items: SecurityEvent[]; total: number }>(`/admin/security/events?${page}`);
  const end = data ? Math.min(offset + PAGE, data.total) : 0;
  return (
    <>
      <div className="toolbar">
        <input className="toolbar__search" placeholder="Search by name, email or address" value={search}
               onChange={(e) => setSearch(e.target.value)} aria-label="Search the log" />
        <select value={kind} onChange={(e) => { setKind(e.target.value); setOffset(0); }} aria-label="Kind of event">
          {KINDS.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}</select>
        <input type="date" value={from} onChange={(e) => { setFrom(e.target.value); setOffset(0); }} aria-label="From date" />
        <input type="date" value={to} onChange={(e) => { setTo(e.target.value); setOffset(0); }} aria-label="To date" />
        {can('security:export') && (
          <a className="btn btn--outline toolbar__add" href={`/api/admin/security/events/export.csv?${base}`}><Download size={16} /> Export CSV</a>
        )}
      </div>
      {error && <ErrorMsg text={error} />}
      {loading && !data && <Loading />}
      {data && (
        <section className="card card--flush">
          <EventTable items={data.items} />
          <div className="pager">
            <span className="small muted">{data.total === 0 ? 'No events' : `${offset + 1} to ${end} of ${data.total}`}</span>
            <button className="btn btn--outline btn--compact" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Previous</button>
            <button className="btn btn--outline btn--compact" disabled={end >= data.total} onClick={() => setOffset(offset + PAGE)}>Next</button>
          </div>
        </section>
      )}
    </>
  );
}

function Accounts() {
  const { user: me } = useApp();
  const [search, setSearch] = useState('');
  const [q, setQ] = useState('');
  const [state, setState] = useState('');
  useEffect(() => { const t = setTimeout(() => setQ(search), 250); return () => clearTimeout(t); }, [search]);
  const qs = new URLSearchParams();
  if (q.trim()) qs.set('search', q.trim());
  if (state) qs.set('state', state);
  const { data, error, loading, reload } = useApi<{ items: SecurityAccount[] }>(`/admin/security/accounts?${qs}`);
  const [confirm, setConfirm] = useState<{ a: SecurityAccount; kind: 'unlock' | 'reset' | 'sign-out' } | null>(null);
  const [creds, setCreds] = useState<{ email: string; password: string; title: string } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function run() {
    if (!confirm) return;
    const { a, kind } = confirm;
    try {
      if (kind === 'reset') {
        const r = await api.post<{ temporary_password: string; email: string }>(`/admin/security/accounts/${a.id}/reset-password`);
        setCreds({ email: r.email, password: r.temporary_password, title: `New password for ${a.name}` });
      } else {
        await api.post(`/admin/security/accounts/${a.id}/${kind}`);
        setNotice(kind === 'unlock' ? `${a.name} can sign in again.` : `${a.name} was signed out of every device.`);
      }
      reload();
    } catch (e) { setNotice((e as Error).message); }
    setConfirm(null);
  }

  return (
    <>
      <div className="toolbar">
        <input className="toolbar__search" placeholder="Search by name or email" value={search}
               onChange={(e) => setSearch(e.target.value)} aria-label="Search accounts" />
        <select value={state} onChange={(e) => setState(e.target.value)} aria-label="State">
          <option value="">All accounts</option><option value="locked">Locked</option>
          <option value="must_change">Waiting to set a password</option><option value="inactive">Inactive</option></select>
      </div>
      {notice && <p className="notice" role="status">{notice}</p>}
      {error && <ErrorMsg text={error} />}
      {loading && !data && <Loading />}
      {data && (
        <section className="card card--flush">
          <div className="tablewrap">
            <table className="table">
              <thead><tr><th>Person</th><th>Role</th><th>State</th><th>Last sign-in</th><th className="num">Devices</th><th /></tr></thead>
              <tbody>
                {data.items.map((a) => (
                  <tr key={a.id}>
                    <td><strong>{a.name}</strong><br /><span className="small muted">{a.email}</span></td>
                    <td>{roleLabel(a.role)}</td>
                    <td><span className="pills">
                      <span className={`pill ${a.is_active ? '' : 'pill--muted'}`}>{a.is_active ? 'Active' : 'Inactive'}</span>
                      {a.locked && <span className="pill pill--red">Locked</span>}
                      {a.must_change_password && a.is_active && <span className="pill pill--dark">Temporary password</span>}
                      {a.failed_attempts > 0 && <span className="pill pill--muted">{a.failed_attempts} failed</span>}
                    </span></td>
                    <td className="nowrap">{timeAgo(a.last_login_at)}</td>
                    <td className="num">{a.active_sessions}</td>
                    <td className="rowactions">
                      {a.id !== me.id && a.locked && a.can_unlock && <button className="linkbtn" onClick={() => setConfirm({ a, kind: 'unlock' })}>Unlock</button>}
                      {a.id !== me.id && a.can_reset && <button className="linkbtn" onClick={() => setConfirm({ a, kind: 'reset' })}>Issue temporary password</button>}
                      {a.id !== me.id && a.can_reset && a.active_sessions > 0 && <button className="linkbtn" onClick={() => setConfirm({ a, kind: 'sign-out' })}>Sign out everywhere</button>}
                    </td>
                  </tr>
                ))}
                {data.items.length === 0 && <tr><td colSpan={6} className="muted">No accounts match.</td></tr>}
              </tbody>
            </table>
          </div>
          <p className="small muted" style={{ padding: '10px 16px' }}>
            IT admins can issue passwords and sign out employee accounts, and unlock employees and Innovation admins. Super admin and IT admin accounts are managed by a Super admin.</p>
        </section>
      )}
      {creds && <CredentialsModal email={creds.email} password={creds.password} title={creds.title} onClose={() => setCreds(null)} />}
      {confirm && (
        <ConfirmModal
          title={confirm.kind === 'unlock' ? 'Unlock this account?' : confirm.kind === 'reset' ? 'Issue a temporary password?' : 'Sign out everywhere?'}
          message={confirm.kind === 'unlock' ? `${confirm.a.name} will be able to try signing in again.`
            : confirm.kind === 'reset' ? `${confirm.a.name} will be signed out and must choose a new password at next sign-in. You will see the temporary password once.`
              : `${confirm.a.name} will be signed out of every device.`}
          confirmLabel={confirm.kind === 'unlock' ? 'Unlock' : confirm.kind === 'reset' ? 'Issue password' : 'Sign out'}
          onConfirm={run} onClose={() => setConfirm(null)} />
      )}
    </>
  );
}
