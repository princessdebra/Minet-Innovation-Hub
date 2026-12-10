import { useState } from 'react';
import { AlertTriangle, CheckCircle2, Loader2, Sparkles, Undo2 } from 'lucide-react';
import { api } from '../../api/client';
import type { AdminCourse } from '../../api/lms';
import { ErrorMsg } from '../Bits';
import { Modal } from '../Modal';
import type { SlideData } from './SlideCard';
import { errorText as message, useDrafts } from './useDrafts';

type Proposed = SlideData & { from: number | null; changed: boolean };
interface Proposal { summary: string; changed: number; slides: Proposed[]; original: SlideData[]; warnings: string[] }

const IDEAS = [
  'Make the language simpler for colleagues new to the subject',
  'Shorten the narration of every slide',
  'Make the tone more conversational',
  'Make the slides clearer and less crowded',
];

const points = (s: SlideData) => (s.points.length ? s.points.map((p) => `• ${p}`).join('\n') : '');
const slidesBody = (slides: SlideData[]) => ({
  slides: slides.map((s) => ({ heading: s.heading, points: s.points, table: s.table, narration: s.narration,
                               visual: s.visual, picture: s.picture, design: s.design ?? null })),
});

function Before({ slide }: { slide: SlideData | undefined }) {
  if (!slide) return <div className="refine__side"><span className="small muted">New slide</span></div>;
  return (
    <div className="refine__side">
      <strong>{slide.heading}</strong>
      {slide.points.length > 0 && <p className="small refine__points">{points(slide)}</p>}
      <p className="small muted">{slide.narration}</p>
    </div>
  );
}

/** Ask the AI to improve a course that already exists, without starting it again. The AI works on the
 *  server, so closing the pop-up or reloading the page loses nothing. */
export function RefineCourse({ course, onChanged }: {
  course: AdminCourse; onChanged: (message: string) => void;
}) {
  const lessons = (course.modules ?? []).flatMap((m) => m.lessons.map((l) => ({ ...l, module: m.title })));
  const { drafts, writing, queue, cancel, setState, reload } = useDrafts<Proposal>(course.id, 'refine');
  const [instruction, setInstruction] = useState('');
  const [chosen, setChosen] = useState<number[]>(() => lessons.map((l) => l.id));
  const [keep, setKeep] = useState<number[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(false);

  if (lessons.length === 0) return null;
  const toggle = (id: number) => setChosen((c) => (c.includes(id) ? c.filter((x) => x !== id) : [...c, id]));
  const pending = drafts.filter((d) => d.status === 'queued' || d.status === 'processing');
  const review = drafts.filter((d) => d.state === null && (d.status === 'ready' || d.status === 'failed'));
  const ready = review.filter((d) => d.status === 'ready' && d.result);
  const kept = drafts.filter((d) => d.state === 'kept' && d.result);
  const isKept = (d: { id: number; result: Proposal | null }) =>
    (keep ? keep.includes(d.id) : !!d.result && d.result.changed > 0 && !d.result.warnings.length);
  const chosenReady = ready.filter(isKept);

  async function start() {
    setBusy(true); setError(null);
    try { await queue(lessons.filter((l) => chosen.includes(l.id)).map((l) => l.id), instruction); }
    catch (err) { setError(message(err, 'Could not start the improvement.')); }
    setBusy(false);
  }

  async function save(list: typeof drafts, restore: boolean) {
    const failed: string[] = []; let count = 0;
    for (const d of list) {
      if (!d.result) continue;
      try {
        await api.put(`/lms/admin/lessons/${d.lesson_id}/slides`, slidesBody(restore ? d.result.original : d.result.slides));
        await setState(d.id, restore ? 'undone' : 'kept'); count += 1;
      } catch (err) { failed.push(`${d.lesson_title}: ${message(err, 'could not be saved')}`); }
    }
    if (failed.length) setError(`Not saved: ${failed.join(' • ')}`);
    return count;
  }

  async function apply() {
    setBusy(true); setError(null);
    const n = await save(chosenReady, false);
    for (const d of review) if (!chosenReady.includes(d)) { try { await setState(d.id, 'discarded'); } catch { /* stays listed */ } }
    setBusy(false); setKeep(null); await reload();
    if (n) onChanged(`Improved ${n} lesson${n === 1 ? '' : 's'}. Videos are being rebuilt.`);
  }

  async function undo() {
    setBusy(true); setError(null);
    const n = await save(kept, true);
    setBusy(false); await reload();
    if (n) onChanged('Put the lessons back as they were. Videos are being rebuilt.');
  }

  async function discard() {
    setBusy(true);
    for (const d of review) { try { await setState(d.id, 'discarded'); } catch { /* ignore */ } }
    setBusy(false); setKeep(null); await reload();
  }

  const close = () => { if (!busy) setOpen(false); };
  const body = (
    <div className="refine">
      {pending.length === 0 && (
        <>
          <p className="muted small">
            Describe how the lessons should be better. The AI rewrites the slides and narration to match, and
            you read the changes before anything is saved. Nothing is regenerated from scratch.
          </p>
          <div className="field">
            <label htmlFor="refine-instruction">What should change?</label>
            <textarea id="refine-instruction" rows={3} maxLength={2000} value={instruction}
                      placeholder="e.g. Make the language simpler, and add a short recap at the end of each lesson."
                      onChange={(e) => setInstruction(e.target.value)} />
            <div className="refine__ideas">
              {IDEAS.map((idea) => (
                <button key={idea} type="button" className="chip" onClick={() => setInstruction(idea)}>{idea}</button>
              ))}
            </div>
          </div>
          <div className="field">
            <span className="field__label">Lessons to improve ({chosen.length} of {lessons.length})</span>
            <div className="refine__lessons">
              <button type="button" className="linkbtn"
                      onClick={() => setChosen(chosen.length === lessons.length ? [] : lessons.map((l) => l.id))}>
                {chosen.length === lessons.length ? 'Select none' : 'Select all'}
              </button>
              {lessons.map((l) => (
                <label key={l.id} className="check">
                  <input type="checkbox" checked={chosen.includes(l.id)} onChange={() => toggle(l.id)} />
                  <span className="check__box" aria-hidden="true" />
                  <span>{l.title}</span>
                </label>
              ))}
            </div>
          </div>
          {course.status === 'published' && (
            <p className="small muted">
              <AlertTriangle size={13} /> This course is published: changes you keep reach learners once saved.
            </p>
          )}
          {course.has_active_job && (
            <p className="small muted">A generation is still running for this course. Wait for it to finish first.</p>
          )}
          <button type="button" className="btn btn--primary"
                  disabled={instruction.trim().length < 5 || chosen.length === 0 || busy || !!course.has_active_job}
                  onClick={() => void start()}>
            <Sparkles size={15} /> Preview the changes
          </button>
        </>
      )}

      {pending.length > 0 && (
        <>
          <p><Loader2 size={15} className="spin" /> Improving lessons: {drafts.length - pending.length} of {drafts.length} done&hellip;</p>
          <progress value={drafts.length - pending.length} max={drafts.length} style={{ width: '100%' }} />
          <p className="small muted">This runs on the server. You can close this window or leave the page and come back.</p>
          <button type="button" className="btn btn--outline" onClick={() => void cancel()}>Stop and review what is done</button>
        </>
      )}

      {error && <ErrorMsg text={error} />}

      {review.length > 0 && (
        <>
          <h3 className="h3">Ready to review</h3>
          <p className="small muted">Tick the lessons whose changes you want to keep. These stay here until you decide.</p>
          {review.map((d) => {
            const o = d.result;
            if (d.status === 'failed' || !o) {
              return <div key={d.id} className="refine__lesson"><strong>{d.lesson_title}</strong><p className="small jobpanel__error">{d.error}</p></div>;
            }
            return (
              <div key={d.id} className="refine__lesson">
                <label className="check">
                  <input type="checkbox" disabled={o.changed === 0} checked={isKept(d)}
                         onChange={(e) => setKeep((k) => {
                           const base = k ?? ready.filter(isKept).map((x) => x.id);
                           return e.target.checked ? [...base, d.id] : base.filter((x) => x !== d.id);
                         })} />
                  <span className="check__box" aria-hidden="true" />
                  <span><strong>{d.lesson_title}</strong>{' '}
                    <span className="small muted">
                      {o.changed === 0 ? 'no changes' : `${o.changed} slide${o.changed === 1 ? '' : 's'} changed`}
                    </span>
                  </span>
                </label>
                {o.summary && <p className="small">{o.summary}</p>}
                {o.warnings.map((w, i) => <p key={i} className="small refine__warn"><AlertTriangle size={13} /> {w}</p>)}
                {o.changed > 0 && (
                  <details>
                    <summary className="small">See the changes</summary>
                    {o.slides.map((s, i) => s.changed && (
                      <div key={i} className="refine__compare">
                        <Before slide={s.from ? o.original[s.from - 1] : undefined} />
                        <div className="refine__side refine__side--new">
                          <strong>{s.heading}</strong>
                          {s.points.length > 0 && <p className="small refine__points">{points(s)}</p>}
                          <p className="small muted">{s.narration}</p>
                        </div>
                      </div>
                    ))}
                    {o.original.length > new Set(o.slides.map((s) => s.from).filter(Boolean)).size && (
                      <p className="small muted">Some original slides were removed or merged.</p>
                    )}
                  </details>
                )}
              </div>
            );
          })}
          <div className="studioform__actions">
            <button type="button" className="btn btn--primary" disabled={busy || chosenReady.length === 0}
                    onClick={() => void apply()}>
              {busy ? 'Saving...' : `Keep changes to ${chosenReady.length} lesson${chosenReady.length === 1 ? '' : 's'}`}
            </button>
            <button type="button" className="btn btn--outline" disabled={busy} onClick={() => void discard()}>
              Discard these drafts
            </button>
          </div>
          <p className="small muted">Saving updates each lesson&rsquo;s narration and rebuilds its video in the background.</p>
        </>
      )}

      {kept.length > 0 && pending.length === 0 && review.length === 0 && (
        <>
          <p><CheckCircle2 size={16} /> Improved {kept.length} lesson{kept.length === 1 ? '' : 's'}. Their voice and
            videos are being rebuilt; check them in the Content tab.</p>
          <button type="button" className="btn btn--outline" disabled={busy} onClick={() => void undo()}>
            <Undo2 size={14} /> Undo these changes
          </button>
          <p className="small muted">Undo is available for a week.</p>
        </>
      )}
    </div>
  );
  const waiting = pending.length + ready.length;
  return (
    <section className="card refine-launch">
      <div className="records__head">
        <div>
          <h2 className="card-title">Improve the existing course</h2>
          <p className="small muted">Keeps what is there and changes only what you ask. You read the changes before anything is saved.</p>
        </div>
        <button type="button" className="btn btn--primary" onClick={() => setOpen(true)}>
          <Sparkles size={15} /> {writing ? 'Improving…' : waiting > 0 ? 'Review the changes' : 'Improve the course'}
        </button>
      </div>
      {open && <Modal title="Improve the existing course" onClose={close} wide>{body}</Modal>}
    </section>
  );
}
