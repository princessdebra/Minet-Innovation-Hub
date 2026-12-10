import { useMemo, useRef, useState } from 'react';
import { Check, Plus } from 'lucide-react';
import { ApiError, api, useApi } from '../../api/client';
import type { AIOutput } from '../../api/lms';
import { Modal } from '../Modal';
import { ErrorMsg, Loading } from '../Bits';
import { MAX_POINTS, SlideCard, blankDraft, bullets, copyDraft, fromDraft, toDraft,
         type Photo, type SlideDraft } from './SlideCard';
import { visualProblem } from './DiagramEditor';

type Scene = AIOutput['scenes'][number];
type Slides = Record<number, SlideDraft[]>;      // by topic number

const words = (text: string) => text.split(/\s+/).filter(Boolean).length;

/** About how long a lesson made of these topics takes: the longer of reading and listening. */
function estimate(scenes: Scene[], data: AIOutput, slides: Slides): number {
  const reading = scenes.reduce((n, s) => n + s.reading_words, 0) / data.reading_wpm;
  const listening = scenes.reduce((n, s) => n + (slides[s.number] ?? [])
    .reduce((m, slide) => m + words(slide.narration), 0), 0) / data.spoken_wpm;
  return Math.max(1, Math.ceil(Math.max(reading, listening)));
}

/** Cut the topics, in order, into lessons whose lengths come as close as possible to the targets. */
function arrange(scenes: Scene[], data: AIOutput, targets: number[], slides: Slides): number[] {
  const starts = [1];
  let at = 0;
  for (let lesson = 0; lesson < targets.length - 1; lesson++) {
    const left = targets.length - 1 - lesson;               // lessons still to fill after this one
    let best = at + 1, bestGap = Infinity;
    for (let end = at + 1; end <= scenes.length - left; end++) {
      const gap = Math.abs(estimate(scenes.slice(at, end), data, slides) - targets[lesson]);
      if (gap < bestGap) { best = end; bestGap = gap; }
    }
    at = best;
    starts.push(at + 1);
  }
  return starts;
}

/** What the AI wrote, slide by slide as the video will show it, before it is split into lessons. */
export function AIOutputReview({ jobId, onClose, onDone }: {
  jobId: number; onClose: () => void; onDone: (message: string) => void;
}) {
  const { data, error: loadError } = useApi<AIOutput>(`/lms/admin/generation-jobs/${jobId}/output`);
  const [slides, setSlides] = useState<Slides | null>(null);
  // The topics that start a lesson (topic 1 always does). By default each topic is a lesson.
  const [starts, setStarts] = useState<number[] | null>(null);
  const [titles, setTitles] = useState<Record<number, string>>({});
  const [targetText, setTargetText] = useState('');
  const [photos, setPhotos] = useState<Photo[]>([]);
  const [uploading, setUploading] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const nextKey = useRef(1000);
  const [layouts, setLayouts] = useState<Record<number, string>>({});   // by slide key, from the preview
  const fileInput = useRef<HTMLInputElement>(null);
  const attachTo = useRef<{ topic: number; key: number } | null>(null);

  if (data && !slides) {
    const start: Slides = {};
    let key = 0;
    for (const scene of data.scenes) start[scene.number] = scene.slides.map((s) => toDraft(s, key++));
    nextKey.current = key + 1000;
    setSlides(start);
  }

  const breaks = useMemo(() => new Set(starts ?? data?.scenes.map((s) => s.number) ?? []), [starts, data]);
  const targets = targetText.split(/[,\s]+/).map(Number).filter((n) => n > 0);

  const lessons = useMemo(() => {
    if (!data) return [];
    const groups: Scene[][] = [];
    for (const scene of data.scenes) {
      if (scene.number === 1 || breaks.has(scene.number)) groups.push([]);
      groups[groups.length - 1].push(scene);
    }
    return groups;
  }, [data, breaks]);

  function toggleBreak(number: number) {
    const next = new Set(breaks);
    if (next.has(number)) next.delete(number); else next.add(number);
    setStarts([...next].sort((a, b) => a - b));
  }

  function setTopic(topic: number, next: SlideDraft[]) {
    setSlides((all) => ({ ...(all ?? {}), [topic]: next }));
  }
  function update(topic: number, index: number, patch: Partial<SlideDraft>) {
    setTopic(topic, (slides?.[topic] ?? []).map((s, i) => (i === index ? { ...s, ...patch } : s)));
  }
  function move(topic: number, index: number, by: number) {
    const next = [...(slides?.[topic] ?? [])];
    [next[index], next[index + by]] = [next[index + by], next[index]];
    setTopic(topic, next);
  }
  function insertAfter(topic: number, index: number) {
    const list = slides?.[topic] ?? [];
    setTopic(topic, [...list.slice(0, index + 1), blankDraft(nextKey.current++), ...list.slice(index + 1)]);
  }

  function duplicate(topic: number, index: number) {
    const list = slides?.[topic] ?? [];
    setTopic(topic, [...list.slice(0, index + 1), copyDraft(list[index], nextKey.current++), ...list.slice(index + 1)]);
  }

  async function attach(file: File) {
    const target = attachTo.current;
    if (!target) return;
    const body = new FormData();
    body.append('file', file);
    setUploading(target.key); setError(null);
    try {
      const photo = await api.upload<Photo>(`/lms/admin/generation-jobs/${jobId}/slide-photos`, body);
      setPhotos((list) => [...list, photo]);
      setSlides((all) => all && ({ ...all, [target.topic]: all[target.topic].map(
        (s) => (s.key === target.key ? { ...s, picture: photo.asset_id } : s)) }));
    } catch (err) {
      setError(err instanceof ApiError
        ? (Object.values(err.errors)[0] || err.message) : 'Could not attach the photo.');
    } finally {
      setUploading(null);
    }
  }

  async function act(action: 'approve' | 'cancel') {
    if (action === 'cancel' && !window.confirm('Discard this output? You can then generate again.')) return;
    setError(null);
    let plan: unknown;
    if (action === 'approve' && slides) {
      for (const scene of data?.scenes ?? []) {
        const bad = (slides[scene.number] ?? []).findIndex((s) => !s.heading.trim() || !s.narration.trim()
          || bullets(s.points).length > MAX_POINTS);
        if (bad >= 0) {
          setError(`Topic ${scene.number}, slide ${bad + 1}: add a heading and what the narrator says `
            + `(at most ${MAX_POINTS} bullet points).`);
          return;
        }
        const broken = (slides[scene.number] ?? []).findIndex((s) => visualProblem(s.visual));
        if (broken >= 0) {
          setError(`Topic ${scene.number}, slide ${broken + 1}: ${visualProblem(slides[scene.number][broken].visual)}.`);
          return;
        }
      }
      plan = {
        lessons: lessons.map((group) => ({
          title: (titles[group[0].number] ?? group[0].title).trim() || group[0].title,
          topics: group.map((s) => s.number),
          topic_slides: Object.fromEntries(group.map((s) => [String(s.number), (slides[s.number] ?? []).map(fromDraft)])),
        })),
      };
    }
    setBusy(true);
    try {
      await api.post(`/lms/admin/generation-jobs/${jobId}/${action}`, plan);
      onDone(action === 'approve' ? 'Creating the lessons.' : 'Output discarded.');
    } catch (err) {
      setError(err instanceof ApiError
        ? (Object.values(err.errors)[0] || err.message) : 'Something went wrong.');
      setBusy(false);
    }
  }

  const total = data && slides ? lessons.reduce((n, g) => n + estimate(g, data, slides), 0) : 0;

  return (
    <Modal title="Review what the AI wrote" onClose={onClose} wide className="modal--slides">
      {loadError && <ErrorMsg text={loadError} />}
      {(!data || !slides) && !loadError && <Loading />}
      {data && slides && (
        <>
          <div className="aireview__intro">
            <h4>{data.title}</h4>
            {data.description && <p className="muted">{data.description}</p>}
            <p className="small">
              The AI wrote {data.scenes.length} topic{data.scenes.length === 1 ? '' : 's'}
              {data.question_count > 0 && <> and {data.question_count} quiz question{data.question_count === 1 ? '' : 's'}</>}.
              {' '}Each slide below is how the video will show it. Edit anything, then decide how the topics are grouped into lessons.
            </p>
            {data.warnings.map((w) => <p key={w} className="small muted">{w}</p>)}
            <div className="aireview__plan">
              <div className="field">
                <label htmlFor="ai-targets">Minutes for each lesson, e.g. 20, 15, 20</label>
                <input id="ai-targets" value={targetText} inputMode="numeric"
                       onChange={(e) => setTargetText(e.target.value)} />
              </div>
              <button type="button" className="btn btn--outline btn--compact" disabled={targets.length === 0}
                      onClick={() => setStarts(arrange(data.scenes, data, targets.slice(0, data.scenes.length), slides))}>
                Group the topics to fit
              </button>
              <button type="button" className="btn btn--outline btn--compact"
                      onClick={() => setStarts(data.scenes.map((s) => s.number))}>
                One lesson per topic
              </button>
            </div>
            <p className="small" role="status">
              <strong>{lessons.length} lesson{lessons.length === 1 ? '' : 's'}</strong>, about {total} minutes in all.
              {' '}The length follows the narration, so a lesson only gets longer with more topics or more narration.
            </p>
          </div>
          <div className="aireview__list">
            {lessons.map((group, index) => {
              const first = group[0].number;
              const lessonTitle = titles[first] ?? group[0].title;
              const minutes = estimate(group, data, slides);
              const target = targets[index];
              const count = group.reduce((n, s) => n + (slides[s.number] ?? []).length, 0);
              let before = 0;
              return (
                <section key={first} className="aireview__lesson" aria-label={`Lesson ${index + 1}`}>
                  <div className="aireview__lessonhead">
                    <strong>Lesson {index + 1}</strong>
                    <input aria-label={`Title of lesson ${index + 1}`} value={lessonTitle}
                           maxLength={200} onChange={(e) => setTitles({ ...titles, [first]: e.target.value })} />
                    <span className="small aireview__minutes">
                      about {minutes} min{target ? ` (aim ${target})` : ''}
                    </span>
                  </div>
                  {group.map((scene) => {
                    const topicSlides = slides[scene.number] ?? [];
                    const offset = before;
                    before += topicSlides.length;
                    return (
                      <article key={scene.number} className="aireview__scene">
                        {scene.number !== 1 && (
                          <label className="check aireview__split">
                            <input type="checkbox" checked={scene.number === first}
                                   onChange={() => toggleBreak(scene.number)} />
                            <span className="check__box" aria-hidden="true" />
                            <span>Start a new lesson here</span>
                          </label>
                        )}
                        <h4>{scene.number}. {scene.title}</h4>
                        {scene.description && <p className="small muted">{scene.description}</p>}
                        {topicSlides.map((slide, i) => (
                          <SlideCard key={slide.key} slide={slide} label={`Slide ${i + 1} of ${topicSlides.length}`}
                                     lessonTitle={lessonTitle} courseTitle={data.course_title}
                                     previous={i > 0 ? layouts[topicSlides[i - 1].key] : ''}
                                     onLayout={(layout) => setLayouts((all) => (all[slide.key] === layout
                                       ? all : { ...all, [slide.key]: layout }))}
                                     onDuplicate={() => duplicate(scene.number, i)}
                                     counter={`${offset + i + 1} / ${count}`} photos={photos}
                                     uploading={uploading === slide.key}
                                     onChange={(patch) => update(scene.number, i, patch)}
                                     onMove={(by) => move(scene.number, i, by)}
                                     onAdd={() => insertAfter(scene.number, i)}
                                     onDelete={() => {
                                       if (window.confirm('Delete this slide and its narration?')) {
                                         setTopic(scene.number, topicSlides.filter((_, n) => n !== i));
                                       }
                                     }}
                                     onAttach={() => {
                                       attachTo.current = { topic: scene.number, key: slide.key };
                                       fileInput.current?.click();
                                     }}
                                     canUp={i > 0} canDown={i < topicSlides.length - 1} />
                        ))}
                        <button type="button" className="btn btn--outline btn--compact slides__add"
                                onClick={() => insertAfter(scene.number, topicSlides.length - 1)}>
                          <Plus size={14} /> Add a slide to this topic
                        </button>
                        {scene.pictures > 0 && (
                          <p className="small muted">{scene.pictures} picture{scene.pictures === 1 ? '' : 's'}</p>
                        )}
                        {scene.questions.map((q, i) => (
                          <div key={i} className="aireview__part">
                            <span className="aireview__label">Quiz question</span>
                            <p><strong>{q.prompt}</strong></p>
                            <ul className="aireview__options">
                              {q.options.map((o, n) => (
                                <li key={n} className={o.correct ? 'is-correct' : ''}>
                                  {o.correct && <Check size={13} aria-label="Correct answer" />}{' '}
                                  <strong>{String.fromCharCode(65 + n)}.</strong> {o.text}
                                </li>
                              ))}
                            </ul>
                            {q.explanation && <p className="small muted">{q.explanation}</p>}
                          </div>
                        ))}
                      </article>
                    );
                  })}
                </section>
              );
            })}
          </div>
          <input ref={fileInput} type="file" hidden accept="image/png,image/jpeg,image/webp"
                 onChange={(e) => {
                   const file = e.target.files?.[0]; e.target.value = '';
                   if (file) void attach(file);
                 }} />
          <div className="slides__foot">
            {error && <ErrorMsg text={error} />}
            <div className="studioform__actions">
              <button type="button" className="btn btn--primary" disabled={busy || uploading !== null}
                      onClick={() => void act('approve')}>
                Create {lessons.length} lesson{lessons.length === 1 ? '' : 's'}
              </button>
              <button type="button" className="btn btn--outline" disabled={busy}
                      onClick={() => void act('cancel')}>
                Discard and start again
              </button>
              <button type="button" className="btn btn--outline" onClick={onClose}>Close</button>
            </div>
          </div>
        </>
      )}
    </Modal>
  );
}
