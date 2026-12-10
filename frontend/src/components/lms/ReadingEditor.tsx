import { useEffect, useState } from 'react';
import { Sparkles, Trash2 } from 'lucide-react';
import { ApiError, api } from '../../api/client';
import { Modal } from '../Modal';
import { ErrorMsg, Loading } from '../Bits';
import { ReadingPreview, parseReading, type ReadingData } from './ReadingBlock';

interface Form {
  title: string; sources: string[];
  sections: { heading: string; text: string; table: string }[];
  takeaways: string;
  questions: { prompt: string; options: string[]; correct: number; explanation: string }[];
}
const SLOTS = 4;
const blankQuestion = () => ({ prompt: '', options: ['', '', '', ''], correct: 0, explanation: '' });
const blankForm = (): Form => ({ title: '', sources: [], takeaways: '',
  sections: [{ heading: '', text: '', table: '' }], questions: [blankQuestion(), blankQuestion()] });

export function toForm(r: ReadingData): Form {
  return {
    title: r.title, sources: r.sources, takeaways: r.takeaways.join('\n'),
    sections: r.sections.map((s) => ({ heading: s.heading, text: s.paragraphs.join('\n\n'),
                                        table: (s.table ?? []).map((row) => row.join(' | ')).join('\n') })),
    questions: r.questions.map((q) => {
      const options = [...q.options.map((o) => o.text), '', '', '', ''].slice(0, SLOTS);
      return { prompt: q.prompt, options, explanation: q.explanation ?? '',
               correct: Math.max(0, q.options.findIndex((o) => o.id === q.correct)) };
    }),
  };
}

function toBody(f: Form) {
  return {
    title: f.title.trim() || 'Reading', sources: f.sources,
    takeaways: f.takeaways.split('\n').map((t) => t.trim()).filter(Boolean),
    sections: f.sections.filter((s) => s.heading.trim() && (s.text.trim() || s.table.trim())).map((s) => {
      const rows = s.table.split('\n').map((l) => l.split('|').map((c) => c.trim())).filter((r) => r.some(Boolean));
      return { heading: s.heading.trim(), paragraphs: s.text.split(/\n\s*\n/).map((p) => p.trim()).filter(Boolean),
               ...(rows.length > 1 ? { table: rows } : {}) };
    }),
    questions: f.questions.map((q, n) => {
      const kept = q.options.map((text, i) => ({ text: text.trim(), i })).filter((o) => o.text);
      return { id: n + 1, prompt: q.prompt.trim(), explanation: q.explanation.trim(),
               options: kept.map((o, k) => ({ id: 'abcd'[k], text: o.text })),
               correct: 'abcd'[Math.max(0, kept.findIndex((o) => o.i === q.correct))] };
    }),
  };
}

const message = (err: unknown, fallback: string) => (err instanceof ApiError
  ? (Object.values(err.errors)[0] || err.message) : fallback);

/** Write or change the reading that follows a lesson's video, and its two activity questions. */
export function ReadingEditor({ lessonId, lessonTitle, onClose, onSaved }: {
  lessonId: number; lessonTitle: string; onClose: () => void; onSaved: () => void;
}) {
  const [form, setForm] = useState<Form | null>(null);
  const [existing, setExisting] = useState(false);
  const [focus, setFocus] = useState('');
  const [busy, setBusy] = useState(false);
  const [writing, setWriting] = useState(false);
  const [preview, setPreview] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.get<{ reading: Record<string, unknown> | null }>(`/lms/admin/lessons/${lessonId}/reading`)
      .then((r) => { setExisting(!!r.reading); setForm(r.reading ? toForm(parseReading(r.reading)) : blankForm()); })
      .catch((e) => setError(message(e, 'Could not open the reading.')));
  }, [lessonId]);

  const change = (patch: Partial<Form>) => setForm((f) => f && { ...f, ...patch });
  const section = (i: number, patch: Partial<Form['sections'][0]>) =>
    form && change({ sections: form.sections.map((s, n) => (n === i ? { ...s, ...patch } : s)) });
  const question = (i: number, patch: Partial<Form['questions'][0]>) =>
    form && change({ questions: form.questions.map((q, n) => (n === i ? { ...q, ...patch } : q)) });

  async function writeWithAi() {
    if (existing && !window.confirm('Replace what is written here with a new reading from the AI?')) return;
    setWriting(true); setError(null);
    try {
      const r = await api.post<{ reading: Record<string, unknown> }>(
        `/lms/admin/lessons/${lessonId}/reading/draft`, { focus });
      setForm(toForm(parseReading(r.reading)));
    } catch (e) { setError(message(e, 'The AI could not write a reading.')); } finally { setWriting(false); }
  }

  async function save() {
    if (!form) return;
    setBusy(true); setError(null);
    try {
      await api.put(`/lms/admin/lessons/${lessonId}/reading`, toBody(form));
      onSaved(); onClose();
    } catch (e) { setError(message(e, 'Could not save the reading.')); } finally { setBusy(false); }
  }

  async function remove() {
    if (!window.confirm('Remove the reading from this lesson?')) return;
    setBusy(true);
    try { await api.del(`/lms/admin/lessons/${lessonId}/reading`); onSaved(); onClose(); }
    catch (e) { setError(message(e, 'Could not remove the reading.')); setBusy(false); }
  }

  let previewData: ReadingData | null = null;
  if (form && preview) {
    const b = toBody(form);
    previewData = { ...b, questions: b.questions.map((q) => ({ ...q })) } as ReadingData;
  }

  return (
    <Modal title={`Reading: ${lessonTitle}`} onClose={onClose} wide>
      {!form && !error && <Loading />}
      {form && (
        <div className="readingeditor">
          <p className="small muted">
            Extra knowledge for learners to read after the video, then two questions about it. A wrong answer
            only shows the right one; it never stops anyone moving on.
          </p>
          <div className="field">
            <label htmlFor="rd-focus">Write it with the AI (optional focus)</label>
            <div className="refine__ideas">
              <input id="rd-focus" value={focus} maxLength={500} style={{ flex: 1 }}
                     placeholder="e.g. practical examples for claims handlers"
                     onChange={(e) => setFocus(e.target.value)} />
              <button type="button" className="btn btn--outline btn--compact" disabled={writing || busy}
                      onClick={() => void writeWithAi()}>
                <Sparkles size={14} /> {writing ? 'Writing...' : existing ? 'Rewrite with AI' : 'Write with AI'}
              </button>
            </div>
          </div>
          {error && <ErrorMsg text={error} />}

          {!preview ? (
            <>
              <div className="field">
                <label htmlFor="rd-title">Title</label>
                <input id="rd-title" value={form.title} maxLength={120} onChange={(e) => change({ title: e.target.value })} />
              </div>
              {form.sections.map((s, i) => (
                <div key={i} className="card readingeditor__section">
                  <div className="field">
                    <label htmlFor={`rd-h-${i}`}>Section {i + 1} heading</label>
                    <input id={`rd-h-${i}`} value={s.heading} maxLength={120} onChange={(e) => section(i, { heading: e.target.value })} />
                  </div>
                  <div className="field">
                    <label htmlFor={`rd-t-${i}`}>Text (leave a blank line between paragraphs)</label>
                    <textarea id={`rd-t-${i}`} rows={6} value={s.text} onChange={(e) => section(i, { text: e.target.value })} />
                  </div>
                  <div className="field">
                    <label htmlFor={`rd-tb-${i}`}>Table (optional: one row per line, cells separated by |, first row = titles)</label>
                    <textarea id={`rd-tb-${i}`} rows={3} value={s.table} onChange={(e) => section(i, { table: e.target.value })} />
                  </div>
                  {form.sections.length > 1 && (
                    <button type="button" className="linkbtn"
                            onClick={() => change({ sections: form.sections.filter((_, n) => n !== i) })}>Remove this section</button>
                  )}
                </div>
              ))}
              {form.sections.length < 8 && (
                <button type="button" className="btn btn--outline btn--compact"
                        onClick={() => change({ sections: [...form.sections, { heading: '', text: '', table: '' }] })}>
                  Add a section
                </button>
              )}
              <div className="field">
                <label htmlFor="rd-take">Key takeaways (one per line)</label>
                <textarea id="rd-take" rows={3} value={form.takeaways} onChange={(e) => change({ takeaways: e.target.value })} />
              </div>
              <h3 className="card-title">Activity: two questions</h3>
              {form.questions.map((q, n) => (
                <div key={n} className="card readingeditor__section">
                  <div className="field">
                    <label htmlFor={`rd-q-${n}`}>Question {n + 1}</label>
                    <input id={`rd-q-${n}`} value={q.prompt} maxLength={400} onChange={(e) => question(n, { prompt: e.target.value })} />
                  </div>
                  {q.options.map((o, i) => (
                    <div key={i} className="readingeditor__option">
                      <input type="radio" name={`rd-c-${n}`} checked={q.correct === i} aria-label={`Option ${i + 1} is correct`}
                             onChange={() => question(n, { correct: i })} />
                      <input value={o} maxLength={300} placeholder={`Option ${i + 1}${i > 2 ? ' (optional)' : ''}`}
                             aria-label={`Option ${i + 1}`}
                             onChange={(e) => question(n, { options: q.options.map((x, k) => (k === i ? e.target.value : x)) })} />
                    </div>
                  ))}
                  <p className="small muted">Select the circle next to the correct answer.</p>
                  <div className="field">
                    <label htmlFor={`rd-e-${n}`}>Why it is right (shown after the learner answers)</label>
                    <input id={`rd-e-${n}`} value={q.explanation} maxLength={500} onChange={(e) => question(n, { explanation: e.target.value })} />
                  </div>
                </div>
              ))}
            </>
          ) : previewData && <ReadingPreview reading={previewData} />}

          <div className="studioform__actions">
            <button type="button" className="btn btn--primary" disabled={busy || writing} onClick={() => void save()}>
              {busy ? 'Saving...' : 'Save reading'}
            </button>
            <button type="button" className="btn btn--outline" onClick={() => setPreview((p) => !p)}>
              {preview ? 'Back to editing' : 'Preview as a learner'}
            </button>
            {existing && (
              <button type="button" className="btn btn--outline" disabled={busy} onClick={() => void remove()}>
                <Trash2 size={14} /> Remove reading
              </button>
            )}
          </div>
        </div>
      )}
    </Modal>
  );
}
