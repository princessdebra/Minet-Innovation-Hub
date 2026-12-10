import { useState } from 'react';
import { AlertTriangle, BookOpen, Loader2 } from 'lucide-react';
import type { AdminCourse } from '../../api/lms';
import { api } from '../../api/client';
import { ErrorMsg } from '../Bits';
import { ReadingPreview, parseReading } from './ReadingBlock';
import { errorText, useDrafts } from './useDrafts';

type Result = { reading: Record<string, unknown>; words: number };

/** Add a reading, with a two-question activity, after the video of each lesson. The AI writes them on the
 *  server, so closing or reloading this page loses nothing. */
export function ReadingsPanel({ course, onChanged }: { course: AdminCourse; onChanged: (message: string) => void }) {
  const lessons = (course.modules ?? []).flatMap((m) => m.lessons);
  const { drafts, queue, cancel, setState, reload } = useDrafts<Result>(course.id, 'reading');
  const [chosen, setChosen] = useState<number[]>(() => lessons.map((l) => l.id));
  const [focus, setFocus] = useState('');
  const [keep, setKeep] = useState<number[] | null>(null);       // null: every ready draft
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (lessons.length === 0) return null;

  const ready = drafts.filter((d) => d.status === 'ready');
  const pending = drafts.filter((d) => d.status === 'queued' || d.status === 'processing');
  const failed = drafts.filter((d) => d.status === 'failed');
  const isKept = (id: number) => (keep ? keep.includes(id) : true);
  const total = drafts.length;

  async function write() {
    setError(null); setBusy(true);
    try { await queue(lessons.filter((l) => chosen.includes(l.id)).map((l) => l.id), focus); }
    catch (err) { setError(errorText(err, 'Could not start writing the readings.')); }
    setBusy(false);
  }

  async function keepSelected() {
    setBusy(true); setError(null);
    const failures: string[] = []; let count = 0;
    for (const d of ready) {
      if (!isKept(d.id) || !d.result) continue;
      try {
        await api.put(`/lms/admin/lessons/${d.lesson_id}/reading`, d.result.reading);
        await setState(d.id, 'kept'); count += 1;
      } catch (err) { failures.push(`${d.lesson_title}: ${errorText(err, 'not saved')}`); }
    }
    for (const d of [...ready, ...failed]) if (!isKept(d.id) || d.status === 'failed') {
      try { await setState(d.id, 'discarded'); } catch { /* it stays listed */ }
    }
    setBusy(false); setKeep(null);
    if (failures.length) setError(`Not saved: ${failures.join(' • ')}`);
    await reload();
    if (count) onChanged(`Added readings to ${count} lesson${count === 1 ? '' : 's'}.`);
  }

  async function discardAll() {
    setBusy(true);
    for (const d of [...ready, ...failed]) { try { await setState(d.id, 'discarded'); } catch { /* ignore */ } }
    setBusy(false); setKeep(null); await reload();
  }

  return (
    <section className="card refine">
      <div className="records__head">
        <h2 className="card-title">Readings after the videos</h2>
        <span className="small muted">Extra knowledge to read, then a two-question activity</span>
      </div>
      <p className="muted small">
        The AI writes a reading for each lesson from your source documents and the lesson itself. It adds
        knowledge the video does not have; it is not a course overview. Learners read it after the video, then
        answer two questions. If they miss one they see the answer and carry on. The AI writes them in the
        background, so you can leave or reload this page. You read every reading before it is saved.
      </p>

      {pending.length === 0 && (
        <>
          <div className="field">
            <label htmlFor="readings-focus">Focus (optional)</label>
            <input id="readings-focus" maxLength={500} value={focus} onChange={(e) => setFocus(e.target.value)}
                   placeholder="e.g. practical workplace examples" />
          </div>
          <div className="field">
            <span className="field__label">Lessons ({chosen.length} of {lessons.length})</span>
            <div className="refine__lessons">
              <button type="button" className="linkbtn"
                      onClick={() => setChosen(chosen.length === lessons.length ? [] : lessons.map((l) => l.id))}>
                {chosen.length === lessons.length ? 'Select none' : 'Select all'}
              </button>
              {lessons.map((l) => (
                <label key={l.id} className="check">
                  <input type="checkbox" checked={chosen.includes(l.id)}
                         onChange={() => setChosen((c) => (c.includes(l.id) ? c.filter((x) => x !== l.id) : [...c, l.id]))} />
                  <span className="check__box" aria-hidden="true" /><span>{l.title}</span>
                </label>
              ))}
            </div>
          </div>
          <p className="small muted"><AlertTriangle size={13} /> A lesson that already has a reading gets a new one only if you keep the new draft.</p>
          <button type="button" className="btn btn--primary" disabled={chosen.length === 0 || busy || !!course.has_active_job}
                  onClick={() => void write()}><BookOpen size={15} /> Write the readings</button>
        </>
      )}

      {pending.length > 0 && (
        <>
          <p><Loader2 size={15} className="spin" /> Writing readings: {total - pending.length} of {total} done&hellip;</p>
          <progress value={total - pending.length} max={total} style={{ width: '100%' }} />
          <p className="small muted">This runs on the server. You can leave this page and come back.</p>
          <button type="button" className="btn btn--outline" onClick={() => void cancel()}>Stop writing</button>
        </>
      )}

      {error && <ErrorMsg text={error} />}

      {(ready.length > 0 || failed.length > 0) && (
        <>
          <h3 className="h3">Ready to review</h3>
          <p className="small muted">Tick the readings to keep. Open one to read it and try its activity. These stay here until you keep or discard them.</p>
          {ready.map((d) => (
            <div key={d.id} className="refine__lesson">
              <label className="check">
                <input type="checkbox" checked={isKept(d.id)}
                       onChange={(e) => setKeep((k) => {
                         const base = k ?? ready.map((x) => x.id);
                         return e.target.checked ? [...base, d.id] : base.filter((x) => x !== d.id);
                       })} />
                <span className="check__box" aria-hidden="true" />
                <span><strong>{d.lesson_title}</strong> <span className="small muted">{d.result?.words} words</span></span>
              </label>
              {d.result && <details><summary className="small">Read it</summary><ReadingPreview reading={parseReading(d.result.reading)} /></details>}
            </div>
          ))}
          {failed.map((d) => (
            <div key={d.id} className="refine__lesson">
              <strong>{d.lesson_title}</strong><p className="small jobpanel__error">{d.error}</p>
            </div>
          ))}
          <div className="studioform__actions">
            <button type="button" className="btn btn--primary" disabled={busy || ready.filter((d) => isKept(d.id)).length === 0}
                    onClick={() => void keepSelected()}>
              {busy ? 'Saving...' : `Keep ${ready.filter((d) => isKept(d.id)).length} reading${ready.filter((d) => isKept(d.id)).length === 1 ? '' : 's'}`}
            </button>
            <button type="button" className="btn btn--outline" disabled={busy} onClick={() => void discardAll()}>Discard these drafts</button>
          </div>
        </>
      )}
    </section>
  );
}
