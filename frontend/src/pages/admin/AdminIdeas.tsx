import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { api, useApi } from '../../api/client';
import type { AdminIdeaDetail, AdminIdeaRow, AdminUserRow } from '../../api/types';
import { ErrorMsg, Loading, StatusPill } from '../../components/Bits';
import { stageLabel } from '../../components/IdeaPath';
import { IdeaReviewModal } from '../../components/IdeaReviewModal';
import { fmtDate } from '../../lib/format';
import { AdminShell } from './AdminShell';

export function AdminIdeas() {
  const [params] = useSearchParams();
  const [status, setStatus] = useState('');
  const [owner, setOwner] = useState(params.get('owner') ?? '');
  const [search, setSearch] = useState('');
  const [q, setQ] = useState('');
  const [open, setOpen] = useState<AdminIdeaDetail | null>(null);
  const [note, setNote] = useState('');
  const [acting, setActing] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [reload, setReload] = useState(0);
  useEffect(() => { const t = setTimeout(() => setQ(search), 250); return () => clearTimeout(t); }, [search]);

  const users = useApi<{ items: AdminUserRow[] }>('/admin/users');
  const qs = new URLSearchParams();
  if (status) qs.set('status', status);
  if (owner) qs.set('owner_id', owner);
  if (q.trim()) qs.set('q', q.trim());
  const { data, error, loading } = useApi<{ items: AdminIdeaRow[]; statuses: string[] }>(`/admin/ideas?${qs.toString()}&r=${reload}`);

  const show = (id: number) => api.get<AdminIdeaDetail>(`/admin/ideas/${id}`).then((d) => { setNote(''); setActionError(null); setOpen(d); });
  const act = async (action: 'advance' | 'return' | 'complete' | 'archive' | 'restore') => {
    if (!open) return;
    setActing(true); setActionError(null);
    try {
      const d = await api.post<AdminIdeaDetail>(`/admin/ideas/${open.id}/${action}`, { note });
      setOpen(d); setNote(''); setReload((n) => n + 1);
    } catch (e) {
      setActionError(e instanceof Error ? e.message : 'That did not work. Try again.');
    } finally { setActing(false); }
  };
  const openParam = params.get('open');
  useEffect(() => { if (openParam) void show(Number(openParam)); }, [openParam]);

  return (
    <AdminShell subtitle="Every idea from every user. Move each one through the stages, or send it back to its owner.">
      <div className="toolbar">
        <input className="toolbar__search" placeholder="Search by title or reference" value={search} onChange={(e) => setSearch(e.target.value)} aria-label="Search ideas" />
        <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status">
          <option value="">All statuses</option>
          {data?.statuses.map((s) => <option key={s}>{s}</option>)}</select>
        <select value={owner} onChange={(e) => setOwner(e.target.value)} aria-label="Owner">
          <option value="">All owners</option>
          {users.data?.items.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}</select>
        <span className="small muted toolbar__count">{data ? `${data.items.length} ideas` : ''}</span>
      </div>
      {error && <ErrorMsg text={error} />}
      {loading && !data && <Loading />}
      {data && (
        <section className="card card--flush">
          <div className="tablewrap">
            <table className="table table--click">
              <thead><tr><th>Reference</th><th>Idea</th><th>Owner</th><th>Status</th><th>Stage</th><th>Horizon</th><th>Created</th></tr></thead>
              <tbody>
                {data.items.map((i) => (
                  <tr key={i.id} onClick={() => void show(i.id)} tabIndex={0} onKeyDown={(e) => e.key === 'Enter' && void show(i.id)}>
                    <td className="nowrap small">{i.reference_id ?? 'Draft'}</td>
                    <td><strong>{i.title}</strong>{i.challenge && <><br /><span className="small muted">Challenge: {i.challenge}</span></>}</td>
                    <td className="nowrap">{i.owner.name}</td>
                    <td><StatusPill status={i.status} /></td>
                    <td>{stageLabel(i.stage)}</td><td>{i.horizon ?? 'Not set'}</td><td className="nowrap">{fmtDate(i.created_at)}</td>
                  </tr>
                ))}
                {data.items.length === 0 && <tr><td colSpan={7} className="muted">No ideas match these filters.</td></tr>}
              </tbody>
            </table>
          </div>
        </section>
      )}
      {open && (
        <IdeaReviewModal idea={open} note={note} setNote={setNote} acting={acting} error={actionError}
                         onAct={(a) => void act(a)} onClose={() => setOpen(null)} />
      )}
    </AdminShell>
  );
}
