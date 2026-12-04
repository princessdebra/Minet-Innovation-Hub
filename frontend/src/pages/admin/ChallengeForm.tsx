import { FormEvent, useState } from 'react';
import { ApiError, api } from '../../api/client';
import type { ManagedChallenge } from '../../api/types';
import { Modal } from '../../components/Modal';
import { useApp } from '../../state/AppContext';

/** Add or edit a challenge. Innovation admins send it for approval; Super admins publish it directly. */
export function ChallengeForm({ existing, onClose, onSaved }:
  { existing?: ManagedChallenge; onClose: () => void; onSaved: (c: ManagedChallenge) => void }) {
  const { reference, can } = useApp();
  const approver = can('challenge:approve');
  const types = reference.innovation_types;
  const [f, setF] = useState({
    title: existing?.title ?? '', how_might_we: existing?.how_might_we ?? '', source: existing?.source ?? '',
    horizon: existing?.horizon ?? '', sponsor: existing?.sponsor ?? '', background: existing?.background ?? '',
    success_looks_like: existing?.success_looks_like ?? '',
    type_ids: existing ? types.filter((t) => existing.types.includes(t.name)).map((t) => t.id) : [] as number[],
    is_featured: existing?.is_featured ?? false,
    opens_at: existing?.opens_at ? existing.opens_at.slice(0, 10) : '', closes_at: existing?.closes_at ? existing.closes_at.slice(0, 10) : '',
  });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const set = <K extends keyof typeof f>(k: K, v: (typeof f)[K]) => setF((p) => ({ ...p, [k]: v }));
  const Err = ({ k }: { k: string }) => (errors[k] ? <p className="field__error">{errors[k]}</p> : null);

  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setErrors({});
    const body = { ...f, opens_at: f.opens_at ? `${f.opens_at}T00:00:00` : null, closes_at: f.closes_at ? `${f.closes_at}T23:59:00` : null };
    try {
      const saved = existing
        ? await api.put<ManagedChallenge>(`/admin/challenges/${existing.id}`, body)
        : await api.post<ManagedChallenge>('/admin/challenges', body);
      onSaved(saved);
    } catch (err) {
      setErrors(err instanceof ApiError && Object.keys(err.errors).length ? err.errors : { form: (err as Error).message });
      setBusy(false);
    }
  }

  return (
    <Modal title={existing ? 'Edit challenge' : 'Add a challenge'} onClose={onClose} wide>
      <form onSubmit={submit}>
        <div className="field"><label htmlFor="c-title">Title</label>
          <input id="c-title" value={f.title} maxLength={160} onChange={(e) => set('title', e.target.value)} autoFocus /><Err k="title" /></div>
        <div className="field"><label htmlFor="c-hmw">The challenge, as a question</label>
          <textarea id="c-hmw" rows={3} value={f.how_might_we} onChange={(e) => set('how_might_we', e.target.value)}
                    placeholder="How might we help clients see where their claim stands without having to call?" /><Err k="how_might_we" /></div>
        <div className="grid-2">
          <div className="field"><label htmlFor="c-src">Where did it come from?</label>
            <select id="c-src" value={f.source} onChange={(e) => set('source', e.target.value)}>
              <option value="">Choose...</option>{reference.sources.map((s) => <option key={s}>{s}</option>)}</select><Err k="source" /></div>
          <div className="field"><label htmlFor="c-hz">Horizon</label>
            <select id="c-hz" value={f.horizon} onChange={(e) => set('horizon', e.target.value)}>
              <option value="">Choose...</option>{reference.horizons.map((h) => <option key={h.id}>{h.name}</option>)}</select><Err k="horizon" /></div>
        </div>
        <div className="field"><label htmlFor="c-sp">Sponsor (a role or team)</label>
          <input id="c-sp" value={f.sponsor} maxLength={80} onChange={(e) => set('sponsor', e.target.value)} /><Err k="sponsor" /></div>
        <div className="field"><label>Innovation types</label>
          <div className="chips">
            {types.map((t) => (
              <label key={t.id} className="check">
                <input type="checkbox" checked={f.type_ids.includes(t.id)}
                       onChange={() => set('type_ids', f.type_ids.includes(t.id) ? f.type_ids.filter((x) => x !== t.id) : [...f.type_ids, t.id])} />
                <span className="check__box" aria-hidden="true" /><span>{t.name}</span>
              </label>
            ))}
          </div><Err k="type_ids" /></div>
        <div className="field"><label htmlFor="c-bg">Background (optional)</label>
          <textarea id="c-bg" rows={3} value={f.background} onChange={(e) => set('background', e.target.value)} /></div>
        <div className="field"><label htmlFor="c-ok">What success looks like (optional)</label>
          <textarea id="c-ok" rows={3} value={f.success_looks_like} onChange={(e) => set('success_looks_like', e.target.value)} /></div>
        <div className="grid-2">
          <div className="field"><label htmlFor="c-o">Opens on (optional)</label>
            <input id="c-o" type="date" value={f.opens_at} onChange={(e) => set('opens_at', e.target.value)} /></div>
          <div className="field"><label htmlFor="c-c">Closes on (optional)</label>
            <input id="c-c" type="date" value={f.closes_at} onChange={(e) => set('closes_at', e.target.value)} /><Err k="closes_at" /></div>
        </div>
        {approver && (
          <label className="check"><input type="checkbox" checked={f.is_featured} onChange={(e) => set('is_featured', e.target.checked)} />
            <span className="check__box" aria-hidden="true" /><span>Feature this challenge on Home</span></label>
        )}
        <Err k="form" />
        <p className="small muted">
          {approver ? 'As a Super admin, your challenge goes live straight away.'
            : 'A Super admin reviews every challenge before colleagues can see it. You will find its status under Admin console, Challenges.'}
        </p>
        <div className="modal__actions">
          <button type="button" className="btn btn--outline" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn btn--primary" disabled={busy}>
            {existing ? 'Save changes' : approver ? 'Publish challenge' : 'Send for approval'}</button>
        </div>
      </form>
    </Modal>
  );
}
