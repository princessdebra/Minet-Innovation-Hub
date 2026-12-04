import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Download } from 'lucide-react';
import { useApi } from '../../api/client';
import type { AdminActivityData, AdminUserRow } from '../../api/types';
import { ErrorMsg, Loading } from '../../components/Bits';
import { actionLabel, categoryLabel } from '../../lib/format';
import { ActivityTable } from './ActivityTable';
import { AdminShell } from './AdminShell';

const PAGE = 50;

export function AdminActivity() {
  const [params] = useSearchParams();
  const [userId, setUserId] = useState(params.get('user') ?? '');
  const [category, setCategory] = useState('');
  const [action, setAction] = useState('');
  const [search, setSearch] = useState('');
  const [q, setQ] = useState('');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [views, setViews] = useState(false);
  const [offset, setOffset] = useState(0);
  useEffect(() => { const t = setTimeout(() => { setQ(search); setOffset(0); }, 300); return () => clearTimeout(t); }, [search]);

  const users = useApi<{ items: AdminUserRow[] }>('/admin/users');
  const qs = new URLSearchParams();
  if (userId) qs.set('user_id', userId);
  if (category) qs.set('category', category);
  if (action) qs.set('action', action);
  if (q.trim()) qs.set('q', q.trim());
  if (from) qs.set('date_from', from);
  if (to) qs.set('date_to', to);
  if (views) qs.set('include_views', 'true');
  const base = qs.toString();
  const page = new URLSearchParams(base); page.set('limit', String(PAGE)); page.set('offset', String(offset));
  const { data, error, loading } = useApi<AdminActivityData>(`/admin/activity?${page.toString()}`);

  const reset = <T,>(set: (v: T) => void) => (v: T) => { set(v); setOffset(0); };
  const end = data ? Math.min(offset + PAGE, data.total) : 0;

  return (
    <AdminShell subtitle="Everything people do in the Innovation Hub, newest first.">
      <section className="card filters">
        <label>Person
          <select value={userId} onChange={(e) => reset(setUserId)(e.target.value)}>
            <option value="">Everyone</option>
            {users.data?.items.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
          </select></label>
        <label>Type
          <select value={category} onChange={(e) => reset(setCategory)(e.target.value)}>
            <option value="">All types</option>
            {data?.categories.filter((c) => c !== 'navigation').map((c) => <option key={c} value={c}>{categoryLabel(c)}</option>)}
          </select></label>
        <label>Action
          <select value={action} onChange={(e) => reset(setAction)(e.target.value)}>
            <option value="">Any action</option>
            {data?.actions.filter((a) => a !== 'navigation.page_view').map((a) => <option key={a} value={a}>{actionLabel(a)}</option>)}
          </select></label>
        <label>From<input type="date" value={from} onChange={(e) => reset(setFrom)(e.target.value)} /></label>
        <label>To<input type="date" value={to} onChange={(e) => reset(setTo)(e.target.value)} /></label>
        <label className="filters__search">Search<input value={search} placeholder="Text in the details or email" onChange={(e) => setSearch(e.target.value)} /></label>
        <label className="filters__check"><input type="checkbox" checked={views} onChange={(e) => reset(setViews)(e.target.checked)} /> Include page views</label>
        <a className="btn btn--outline filters__export" href={`/api/admin/activity/export.csv?${base}`}><Download size={15} /> Export CSV</a>
      </section>

      {error && <ErrorMsg text={error} />}
      {loading && !data && <Loading />}
      {data && (
        <section className="card card--flush">
          <ActivityTable items={data.items} />
          <div className="pager">
            <span className="small muted">{data.total === 0 ? 'No results' : `Showing ${offset + 1} to ${end} of ${data.total}`}</span>
            <span>
              <button className="btn btn--outline" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Previous</button>
              <button className="btn btn--outline" disabled={end >= data.total} onClick={() => setOffset(offset + PAGE)}>Next</button>
            </span>
          </div>
        </section>
      )}
    </AdminShell>
  );
}
