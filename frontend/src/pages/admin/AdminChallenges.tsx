import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Plus } from 'lucide-react';
import { ApiError, api, useApi } from '../../api/client';
import type { ManagedChallenge, ManagedChallenges } from '../../api/types';
import { ErrorMsg, Loading, Tabs } from '../../components/Bits';
import { Modal } from '../../components/Modal';
import { useApp } from '../../state/AppContext';
import { fmtDate } from '../../lib/format';
import { AdminShell } from './AdminShell';
import { ChallengeForm } from './ChallengeForm';

type Filter = 'all' | 'Pending' | 'Approved' | 'Rejected';
const TABS: { id: Filter; label: string }[] = [
  { id: 'all', label: 'All' }, { id: 'Pending', label: 'Awaiting approval' },
  { id: 'Approved', label: 'Live' }, { id: 'Rejected', label: 'Rejected' },
];

function StatusBadge({ s }: { s: ManagedChallenge['approval_status'] }) {
  const cls = s === 'Approved' ? '' : s === 'Pending' ? 'pill--dark' : 'pill--red';
  return <span className={`pill ${cls}`}>{s === 'Approved' ? 'Live' : s === 'Pending' ? 'Awaiting approval' : 'Rejected'}</span>;
}

export function AdminChallenges() {
  const { user, can } = useApp();
  const [filter, setFilter] = useState<Filter>('all');
  const { data, error, loading, reload } = useApi<ManagedChallenges>(
    `/admin/challenges${filter === 'all' ? '' : `?status=${filter}`}`);
  const [form, setForm] = useState<{ existing?: ManagedChallenge } | null>(null);
  const [reviewing, setReviewing] = useState<{ c: ManagedChallenge; kind: 'approve' | 'reject' } | null>(null);
  const [note, setNote] = useState('');
  const [problem, setProblem] = useState('');
  const [notice, setNotice] = useState<string | null>(null);
  const approver = can('challenge:approve');

  async function review() {
    if (!reviewing) return;
    setProblem('');
    try {
      await api.post(`/admin/challenges/${reviewing.c.id}/${reviewing.kind}`, { note });
      setNotice(`"${reviewing.c.title}" was ${reviewing.kind === 'approve' ? 'approved and is now live' : 'rejected'}.`);
      setReviewing(null); setNote(''); reload();
    } catch (e) { setProblem(e instanceof ApiError && e.errors.note ? e.errors.note : (e as Error).message); }
  }

  return (
    <AdminShell title="Challenges" subtitle={approver ? 'Review proposed challenges and publish your own.' : 'Propose challenges for colleagues to respond to. A Super admin approves each one before it goes live.'}>
      <div className="toolbar">
        <Tabs tabs={TABS.map((t) => ({ ...t, label: t.id === 'Pending' && data?.pending_count ? `${t.label} (${data.pending_count})` : t.label }))}
              value={filter} onChange={setFilter} />
        <button className="btn btn--primary toolbar__add" onClick={() => setForm({})}><Plus size={16} /> Add a challenge</button>
      </div>
      {notice && <p className="notice" role="status">{notice}</p>}
      {error && <ErrorMsg text={error} />}
      {loading && !data && <Loading />}
      {data && (
        <section className="card card--flush">
          <div className="tablewrap">
            <table className="table">
              <thead><tr><th>Challenge</th><th>Horizon</th><th>Status</th><th>Proposed by</th><th /></tr></thead>
              <tbody>
                {data.items.map((c) => (
                  <tr key={c.id}>
                    <td><strong>{c.title}</strong><br /><span className="small muted">{c.how_might_we}</span>
                      {c.review_note && <p className="small field__error">Reviewer note: {c.review_note}</p>}</td>
                    <td>{c.horizon}</td>
                    <td><StatusBadge s={c.approval_status} />
                      {c.reviewed_at && <div className="small muted">{c.reviewed_by}, {fmtDate(c.reviewed_at)}</div>}</td>
                    <td>{c.created_by ?? 'Seeded'}</td>
                    <td className="rowactions">
                      {c.approval_status === 'Approved' && <Link className="linkbtn" to={`/explore/${c.id}`}>View</Link>}
                      {approver && c.approval_status === 'Pending' && c.created_by_id !== user.id && (
                        <>
                          <button className="linkbtn" onClick={() => setReviewing({ c, kind: 'approve' })}>Approve</button>
                          <button className="linkbtn" onClick={() => setReviewing({ c, kind: 'reject' })}>Reject</button>
                        </>
                      )}
                      {c.approval_status !== 'Approved' && (approver || c.created_by_id === user.id) && (
                        <button className="linkbtn" onClick={() => setForm({ existing: c })}>
                          {c.approval_status === 'Rejected' ? 'Fix and resend' : 'Edit'}</button>
                      )}
                      {approver && c.approval_status === 'Approved' && (
                        <button className="linkbtn" onClick={() => setForm({ existing: c })}>Edit</button>
                      )}
                    </td>
                  </tr>
                ))}
                {data.items.length === 0 && <tr><td colSpan={5} className="muted">No challenges here yet.</td></tr>}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {form && <ChallengeForm existing={form.existing} onClose={() => setForm(null)}
        onSaved={(c) => { setForm(null); reload();
          setNotice(c.approval_status === 'Pending' ? `"${c.title}" was sent to a Super admin for approval.` : `"${c.title}" is saved.`); }} />}
      {reviewing && (
        <Modal title={reviewing.kind === 'approve' ? 'Approve this challenge?' : 'Reject this challenge?'} onClose={() => setReviewing(null)}>
          <p><strong>{reviewing.c.title}</strong></p>
          <p className="muted">{reviewing.kind === 'approve'
            ? 'It becomes visible to everyone on Explore challenges straight away.'
            : 'It stays hidden. Say why, so the author can fix it and send it again.'}</p>
          <div className="field"><label htmlFor="rv">{reviewing.kind === 'approve' ? 'Note (optional)' : 'Reason'}</label>
            <textarea id="rv" rows={3} value={note} onChange={(e) => setNote(e.target.value)} /></div>
          {problem && <p className="field__error">{problem}</p>}
          <div className="modal__actions">
            <button className="btn btn--outline" onClick={() => setReviewing(null)}>Cancel</button>
            <button className="btn btn--primary" onClick={review}>{reviewing.kind === 'approve' ? 'Approve' : 'Reject'}</button>
          </div>
        </Modal>
      )}
    </AdminShell>
  );
}
