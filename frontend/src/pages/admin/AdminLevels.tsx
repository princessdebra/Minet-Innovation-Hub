import { useEffect, useState } from 'react';
import { ApiError, api, useApi } from '../../api/client';
import type { Level, LevelHistoryItem, LevelPerson } from '../../api/types';
import { ErrorMsg, Loading } from '../../components/Bits';
import { Modal } from '../../components/Modal';
import { useApp } from '../../state/AppContext';
import { fmtDate, roleLabel } from '../../lib/format';
import { AdminShell } from './AdminShell';

interface LevelsData { levels: Level[]; items: LevelPerson[] }

export function AdminLevels() {
  const { user, can } = useApp();
  const [search, setSearch] = useState('');
  const [q, setQ] = useState('');
  const [level, setLevel] = useState('');
  useEffect(() => { const t = setTimeout(() => setQ(search), 250); return () => clearTimeout(t); }, [search]);
  const qs = new URLSearchParams();
  if (q.trim()) qs.set('search', q.trim());
  if (level) qs.set('level', level);
  const { data, error, loading, reload } = useApi<LevelsData>(`/admin/levels?${qs}`);
  const [target, setTarget] = useState<LevelPerson | null>(null);
  const [history, setHistory] = useState<{ p: LevelPerson; items: LevelHistoryItem[] } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function openHistory(p: LevelPerson) {
    const r = await api.get<{ history: LevelHistoryItem[] }>(`/admin/levels/${p.id}/history`);
    setHistory({ p, items: r.history });
  }

  return (
    <AdminShell title="People & levels" subtitle="Move colleagues up an Academy level when they are ready. Course completions are shown as evidence; nobody is promoted automatically.">
      <div className="toolbar">
        <input className="toolbar__search" placeholder="Search by name or email" value={search}
               onChange={(e) => setSearch(e.target.value)} aria-label="Search people" />
        <select value={level} onChange={(e) => setLevel(e.target.value)} aria-label="Level">
          <option value="">All levels</option>
          {data?.levels.map((l) => <option key={l}>{l}</option>)}
        </select>
      </div>
      {notice && <p className="notice" role="status">{notice}</p>}
      {error && <ErrorMsg text={error} />}
      {loading && !data && <Loading />}
      {data && (
        <section className="card card--flush">
          <div className="tablewrap">
            <table className="table">
              <thead><tr><th>Person</th><th>Level</th><th className="num">Courses completed</th><th className="num">Certificates</th>
                <th className="num">Ideas</th><th>Last change</th><th /></tr></thead>
              <tbody>
                {data.items.map((p) => (
                  <tr key={p.id}>
                    <td><strong>{p.name}</strong><br /><span className="small muted">{p.email}{p.role !== 'Employee' ? `, ${roleLabel(p.role)}` : ''}</span></td>
                    <td><span className="pill">{p.level}</span></td>
                    <td className="num">{p.courses_completed}</td>
                    <td className="num">{p.certificates}</td>
                    <td className="num">{p.ideas_submitted}</td>
                    <td className="nowrap">{p.last_changed ? fmtDate(p.last_changed) : 'Never'}</td>
                    <td className="rowactions">
                      {p.id !== user.id && (p.next_level || can('level:set_any')) && (
                        <button className="linkbtn" onClick={() => setTarget(p)}>
                          {p.next_level ? `Promote to ${p.next_level}` : 'Change level'}</button>
                      )}
                      <button className="linkbtn" onClick={() => void openHistory(p)}>History</button>
                    </td>
                  </tr>
                ))}
                {data.items.length === 0 && <tr><td colSpan={7} className="muted">Nobody matches these filters.</td></tr>}
              </tbody>
            </table>
          </div>
        </section>
      )}
      {target && data && (
        <ChangeLevel person={target} levels={data.levels} anyLevel={can('level:set_any')} onClose={() => setTarget(null)}
                     onDone={(msg) => { setTarget(null); setNotice(msg); reload(); }} />
      )}
      {history && (
        <Modal title={`Level history: ${history.p.name}`} onClose={() => setHistory(null)}>
          {history.items.length === 0 ? <p className="muted">No changes yet. {history.p.name} is {history.p.level}.</p> : (
            <ul className="plainlist">
              {history.items.map((h, i) => (
                <li key={i}><strong>{h.from} to {h.to}</strong> <span className="small muted">{fmtDate(h.time)}{h.by ? `, by ${h.by}` : ''}</span>
                  <br /><span className="small">{h.reason}</span></li>
              ))}
            </ul>
          )}
        </Modal>
      )}
    </AdminShell>
  );
}

function ChangeLevel({ person, levels, anyLevel, onClose, onDone }:
  { person: LevelPerson; levels: Level[]; anyLevel: boolean; onClose: () => void; onDone: (msg: string) => void }) {
  const choices = anyLevel ? levels.filter((l) => l !== person.level) : person.next_level ? [person.next_level] : [];
  const [to, setTo] = useState<string>(choices[0] ?? '');
  const [reason, setReason] = useState('');
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  async function save() {
    setBusy(true); setErrors({});
    try {
      await api.post(`/admin/levels/${person.id}`, { level: to, reason });
      onDone(`${person.name} is now ${to}.`);
    } catch (e) {
      setErrors(e instanceof ApiError && Object.keys(e.errors).length ? e.errors : { form: (e as Error).message });
      setBusy(false);
    }
  }
  return (
    <Modal title={`Change level: ${person.name}`} onClose={onClose}>
      <p className="muted">{person.name} is {person.level}. They have completed {person.courses_completed} course{person.courses_completed === 1 ? '' : 's'} and hold {person.certificates} certificate{person.certificates === 1 ? '' : 's'}.</p>
      <div className="field"><label htmlFor="lv">New level</label>
        <select id="lv" value={to} onChange={(e) => setTo(e.target.value)}>{choices.map((l) => <option key={l}>{l}</option>)}</select>
        {errors.level && <p className="field__error">{errors.level}</p>}</div>
      <div className="field"><label htmlFor="rs">Reason (kept in their history)</label>
        <textarea id="rs" rows={3} value={reason} onChange={(e) => setReason(e.target.value)}
                  placeholder="For example: completed Problem Definition and led a team workshop." />
        {errors.reason && <p className="field__error">{errors.reason}</p>}</div>
      {errors.form && <p className="field__error">{errors.form}</p>}
      <p className="small muted">{person.name} gets a notification{anyLevel ? ' when this is a promotion' : ''}. {anyLevel ? '' : 'You can promote one level at a time. Moving down or skipping needs a Super admin.'}</p>
      <div className="modal__actions">
        <button className="btn btn--outline" onClick={onClose}>Cancel</button>
        <button className="btn btn--primary" disabled={busy || !to} onClick={() => void save()}>Save level</button>
      </div>
    </Modal>
  );
}
