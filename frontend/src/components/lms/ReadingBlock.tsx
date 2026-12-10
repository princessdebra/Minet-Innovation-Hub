import { useState } from 'react';
import { BookOpen, Check, Lightbulb, X } from 'lucide-react';
import { api } from '../../api/client';

export interface ReadingQuestion {
  id: number; prompt: string; options: { id: string; text: string }[];
  correct?: string; explanation?: string;
}
export interface ReadingData {
  title: string;
  sections: { heading: string; paragraphs: string[]; table?: string[][] }[];
  takeaways: string[]; questions: ReadingQuestion[]; sources: string[];
}
export interface AnswerResult {
  correct: boolean; correct_option: string; explanation: string; first_correct?: boolean; attempts?: number;
}
export type SavedAnswers = Record<string, AnswerResult & { option: string }>;
type Check = (questionId: number, option: string) => Promise<AnswerResult>;

export function parseReading(data: Record<string, unknown>): ReadingData {
  return {
    title: typeof data.title === 'string' ? data.title : 'Reading',
    sections: Array.isArray(data.sections) ? data.sections as ReadingData['sections'] : [],
    takeaways: Array.isArray(data.takeaways) ? data.takeaways as string[] : [],
    questions: Array.isArray(data.questions) ? data.questions as ReadingQuestion[] : [],
    sources: Array.isArray(data.sources) ? data.sources as string[] : [],
  };
}

/** One question of the activity. A wrong answer shows the right one; nobody is held back. */
function Question({ number, question, check, saved, onResult }: {
  number: number; question: ReadingQuestion; check: Check; saved?: SavedAnswers[string];
  onResult: (id: number, result: AnswerResult) => void;
}) {
  const [picked, setPicked] = useState<string | null>(saved?.option ?? null);
  const [result, setResult] = useState<AnswerResult | null>(saved ?? null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  async function submit() {
    if (!picked) return;
    setBusy(true); setFailed(false);
    try { const r = await check(question.id, picked); setResult(r); onResult(question.id, r); } catch { setFailed(true); } finally { setBusy(false); }
  }
  const text = (id: string) => question.options.find((o) => o.id === id)?.text ?? '';
  return (
    <section className="card readingq">
      <h3>{number}. {question.prompt}</h3>
      <div className="quizq__options">
        {question.options.map((o, i) => {
          const state = !result ? '' : o.id === result.correct_option ? 'is-right'
            : o.id === picked ? 'is-wrong' : '';
          return (
            <label key={o.id} className={`quizopt ${picked === o.id ? 'is-active' : ''} ${state}`}>
              <input type="radio" name={`reading-q-${question.id}`} checked={picked === o.id}
                     disabled={!!result} onChange={() => setPicked(o.id)} />
              <span className="quizopt__box">{picked === o.id && <Check size={12} strokeWidth={3} />}</span>
              <span><strong>{String.fromCharCode(65 + i)}.</strong> {o.text}</span>
            </label>
          );
        })}
      </div>
      {!result && (
        <button type="button" className="btn btn--outline btn--compact" disabled={!picked || busy}
                onClick={() => void submit()}>{busy ? 'Checking...' : 'Check my answer'}</button>
      )}
      {failed && <p className="small jobpanel__error">Could not check this answer. Try again.</p>}
      {result && (
        <div className={`readingq__result ${result.correct ? 'is-right' : 'is-wrong'}`} role="status">
          {result.correct
            ? <strong><Check size={15} /> Correct.</strong>
            : <strong><X size={15} /> Not quite. The correct answer is: {text(result.correct_option)}</strong>}
          {result.explanation && <p className="small">{result.explanation}</p>}
          {!result.correct && (
            <button type="button" className="btn btn--outline btn--compact"
                    onClick={() => { setResult(null); setPicked(null); }}>Try again</button>
          )}
        </div>
      )}
    </section>
  );
}

/** The reading after a lesson video, with its two-question activity. */
export function ReadingView({ reading, check, saved = {} }: { reading: ReadingData; check: Check; saved?: SavedAnswers }) {
  const [first, setFirst] = useState<Record<number, boolean>>(() => Object.fromEntries(
    Object.entries(saved).map(([id, a]) => [Number(id), a.first_correct ?? a.correct])));
  const onResult = (id: number, r: AnswerResult) => setFirst((f) => (id in f ? f : { ...f, [id]: r.first_correct ?? r.correct }));
  const words = reading.sections.flatMap((x) => x.paragraphs).join(' ').split(/\s+/).length;
  const minutes = Math.max(1, Math.round(words / 200));
  const answered = reading.questions.filter((q) => q.id in first);
  return (
    <article className="reading">
      <header className="reading__head">
        <span className="reading__eyebrow"><BookOpen size={14} /> Reading &middot; about {minutes} min</span>
        <h2 className="reading__title">{reading.title}</h2>
      </header>
      {reading.sections.map((s, i) => (
        <section key={i} className="reading__section">
          <h3><span className="reading__num">{i + 1}</span>{s.heading}</h3>
          {s.paragraphs.map((p, j) => <p key={j}>{p}</p>)}
          {s.table && s.table.length > 0 && (
            <table className="reading__table">
              <tbody>
                {s.table.map((row, r) => (
                  <tr key={r}>{row.map((cell, c) => (r === 0
                    ? <th key={c}>{cell}</th> : <td key={c} className={c === 0 ? 'is-label' : ''}>{cell}</td>))}</tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      ))}
      {reading.takeaways.length > 0 && (
        <section className="reading__takeaways">
          <h3><Lightbulb size={18} /> Key takeaways</h3>
          <ul>{reading.takeaways.map((t, i) => <li key={i}>{t}</li>)}</ul>
        </section>
      )}
      {reading.sources.length > 0 && (
        <p className="small muted">Further reading drawn from: {reading.sources.join('; ')}</p>
      )}
      {reading.questions.length > 0 && (
        <div className="reading__activity">
          <h3>Activity: check what you have read</h3>
          <p className="small muted">Two quick questions. If you miss one, we will show you the answer, and you can carry on to the next lesson either way.</p>
          {reading.questions.map((q, i) => <Question key={q.id} number={i + 1} question={q} check={check}
                                                    saved={saved[String(q.id)]} onResult={onResult} />)}
          {reading.questions.length > 0 && answered.length === reading.questions.length && (
            <p className="readingq__score"><strong>Your score: {answered.filter((q) => first[q.id]).length} of {reading.questions.length} right the first time.</strong> You can carry on to the next lesson.</p>
          )}
        </div>
      )}
    </article>
  );
}

/** The learner's reading: answers are checked on the server. */
export function LessonReading({ lessonId, data, saved }: { lessonId: number; data: Record<string, unknown>; saved?: SavedAnswers }) {
  return <ReadingView reading={parseReading(data)} saved={saved}
                      check={(questionId, option) => api.post<AnswerResult>(
                        `/lms/lessons/${lessonId}/reading/answer`, { question_id: questionId, option })} />;
}

/** The same reading for an administrator, whose copy holds the answers. */
export function ReadingPreview({ reading }: { reading: ReadingData }) {
  return <ReadingView reading={reading} check={async (id, option) => {
    const q = reading.questions.find((x) => x.id === id)!;
    return { correct: option === q.correct, correct_option: q.correct ?? '', explanation: q.explanation ?? '' };
  }} />;
}
