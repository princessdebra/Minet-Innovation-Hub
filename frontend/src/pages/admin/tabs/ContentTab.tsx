import { FormEvent, useEffect, useRef, useState } from 'react';
import { AlertTriangle, BookOpen, ChevronDown, ChevronUp, Film, Pencil, Plus, Trash2 } from 'lucide-react';
import { ApiError, api, useApi } from '../../../api/client';
import { formatMinutes, type AdminCourse, type ContentBlock,
         type LessonSummary, type ModuleSummary,
         type PictureSuggestion } from '../../../api/lms';
import { Modal } from '../../../components/Modal';
import { ErrorMsg, Loading } from '../../../components/Bits';
import { ReviewableBlock } from '../../../components/lms/BlockRenderer';
import { LessonVideoPanel } from '../../../components/lms/LessonVideoPanel';
import { RichTextEditor } from '../../../components/lms/RichTextEditor';
import { NarrationScriptEditor, isScript } from '../../../components/lms/NarrationScriptEditor';
import { PictureFinderButton, usePictureSuggestions } from '../../../components/lms/PictureFinder';
import { isNarration } from '../../../components/lms/NarrationPlayer';
import { SlidesEditor } from '../../../components/lms/SlidesEditor';
import { ReadingEditor } from '../../../components/lms/ReadingEditor';

const EDITABLE_TEXT: ContentBlock['block_type'][] = ['rich_text', 'slide', 'notes', 'html_fallback'];

/** Blocks that only have plain text still open in the formatted editor. */
function textAsHtml(value: string): string {
  const escape = (v: string) => v.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  return value.split(/\n\s*\n/).filter((p) => p.trim()).map((p) => `<p>${escape(p.trim())}</p>`).join('');
}

/* ------------------------------------------------------------- block editor -- */

function BlockEditor({ block, onClose, onSaved }: {
  block: ContentBlock; onClose: () => void; onSaved: () => void;
}) {
  const data = block.data || {};
  const [title, setTitle] = useState(block.title ?? '');
  const [html, setHtml] = useState(typeof data.html === 'string' ? data.html : '');
  const [text, setText] = useState(typeof data.text === 'string' ? data.text : '');
  const [items, setItems] = useState(
    Array.isArray(data.items) ? (data.items as string[]).join('\n') : '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const isList = block.block_type === 'key_takeaways';
  const isText = EDITABLE_TEXT.includes(block.block_type);

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setError(null);
    try {
      await api.patch(`/lms/admin/blocks/${block.id}`, {
        block_type: block.block_type,
        title: title.trim() || null,
        data: {
          ...data,
          ...(isText ? { html, text } : {}),
          ...(isList ? { items: items.split('\n').map((i) => i.trim()).filter(Boolean) } : {}),
        },
        asset_id: typeof data.asset_id === 'number' ? data.asset_id : null,
        needs_review: false,
      });
      onSaved();
      onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not save this block.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={`Edit ${block.block_type.replace(/_/g, ' ')}`} onClose={onClose} wide>
      <form onSubmit={save} className="studioform">
        {block.import_note && (
          <div className="notice notice--amber notice--inline">
            <AlertTriangle size={16} />
            <p className="small">{block.import_note}</p>
          </div>
        )}
        <div className="field">
          <label htmlFor="b-title">Block title</label>
          <input id="b-title" value={title} onChange={(e) => setTitle(e.target.value)} />
        </div>
        {isText && (
          <RichTextEditor id="b-content" label="Content" initialHtml={html || textAsHtml(text)}
                          onChange={(nextHtml, nextText) => { setHtml(nextHtml); setText(nextText); }} />
        )}
        {isList && (
          <div className="field">
            <label htmlFor="b-items">Items</label>
            <textarea id="b-items" rows={6} value={items} placeholder="One item per line" onChange={(e) => setItems(e.target.value)} />
          </div>
        )}
        {!isText && !isList && (
          <p className="muted small">
            This block type has no text to edit here. Delete it if it is not wanted, or replace
            the media from the lesson.
          </p>
        )}
        {error && <ErrorMsg text={error} />}
        <div className="studioform__actions">
          <button type="submit" className="btn btn--primary" disabled={busy}>
            {busy ? 'Saving...' : 'Save and mark reviewed'}
          </button>
          <button type="button" className="btn btn--outline" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Modal>
  );
}

/** "slide text", "slide text and narration", ... */
function listOf(items: string[]): string {
  return items.length < 2 ? items.join('') : `${items.slice(0, -1).join(', ')} and ${items[items.length - 1]}`;
}

/* ------------------------------------------------------------ lesson editor -- */

function LessonEditor({ lessonId, suggestion, onClose, onChanged }: {
  lessonId: number; suggestion: PictureSuggestion | null;
  onClose: () => void; onChanged: () => void;
}) {
  // Admin route: serves drafts too, and includes the review flags.
  const { data, error, loading, reload } = useApi<{ lesson: LessonSummary & { blocks: ContentBlock[] }; video_outdated: string[]; video_updating: boolean; video_retrying: boolean }>(
    `/lms/admin/lessons/${lessonId}`);
  const [editing, setEditing] = useState<ContentBlock | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [titleDraft, setTitleDraft] = useState<string | null>(null);
  const [scriptOpen, setScriptOpen] = useState(false);
  const [slidesOpen, setSlidesOpen] = useState(false);
  const [readingOpen, setReadingOpen] = useState(false);
  const [mediaVersion, setMediaVersion] = useState(0);   // re-reads video jobs after a rebuild starts
  const [starting, setStarting] = useState(false);
  const [saving, setSaving] = useState(false);

  async function saveTitle(event: FormEvent) {
    event.preventDefault();
    const current = data?.lesson;
    if (!current || titleDraft === null || !titleDraft.trim()) return;
    setActionError(null); setSaving(true);
    try {
      await api.patch(`/lms/admin/lessons/${lessonId}`, {
        title: titleDraft.trim(), description: current.description,
        lesson_type: current.lesson_type, estimated_minutes: current.estimated_minutes,
        objectives: current.objectives, is_published: current.is_published ?? true,
        completion_rule: current.completion_rule,
      });
      setTitleDraft(null);
      refreshLesson();
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : 'Could not save the title.');
    } finally {
      setSaving(false);
    }
  }

  async function rebuildVideo() {
    setActionError(null); setStarting(true);
    try {
      await api.post(`/lms/admin/lessons/${lessonId}/video/assemble`);
      refreshLesson();
    } catch (err) {
      setActionError(err instanceof ApiError
        ? (Object.values(err.errors)[0] || err.message) : 'Could not update the video.');
    } finally {
      setStarting(false);
    }
  }

  /** After any change: re-read the lesson and its video jobs. */
  function refreshLesson() {
    setMediaVersion((v) => v + 1);
    reload();
    onChanged();
  }

  // A queued retry can succeed at any moment: look in now and then.
  const retrying = Boolean(data?.video_retrying);
  useEffect(() => {
    if (!retrying) return;
    const timer = setInterval(() => reload(), 20000);
    return () => clearInterval(timer);
  }, [retrying]); // eslint-disable-line react-hooks/exhaustive-deps
  // While the video is being updated, keep the lesson current until it is done.
  const updating = Boolean(data?.video_updating);
  useEffect(() => {
    if (!updating) return;
    const timer = setInterval(() => reload(), 5000);
    return () => clearInterval(timer);
  }, [updating]); // eslint-disable-line react-hooks/exhaustive-deps
  const wasUpdating = useRef(updating);
  useEffect(() => {
    if (wasUpdating.current && !updating) { setMediaVersion((v) => v + 1); onChanged(); }
    wasUpdating.current = updating;
  }, [updating]); // eslint-disable-line react-hooks/exhaustive-deps

  async function removeBlock(blockId: number) {
    setActionError(null);
    try {
      await api.del(`/lms/admin/blocks/${blockId}`);
      refreshLesson();
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : 'Could not delete the block.');
    }
  }

  /** Keep an interactive activity the lesson cannot run as ordinary lesson text, without its buttons. */
  async function keepAsText(block: ContentBlock) {
    setActionError(null);
    const noise = /^(←?\s*back|next\s*→?|reset|✕|details|step \d+\s*(\/|of)\s*\d+|stages?|build steps)$/i;
    const esc = (t: string) => t.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    const lines = String(block.data?.text ?? '').split(String.fromCharCode(10)).map((l) => l.trim())
      .filter((l) => l && !noise.test(l) && !/^[\p{Extended_Pictographic}\s]+$/u.test(l));
    const unique = lines.filter((l, i) => lines.indexOf(l) === i);
    const [heading, ...rest] = unique;
    const html = `<h3>${esc(heading ?? block.title ?? '')}</h3>` + rest.map((l) => `<p>${esc(l)}</p>`).join('');
    try {
      await api.patch(`/lms/admin/blocks/${block.id}`, {
        block_type: 'rich_text', title: heading ?? block.title ?? null, data: { html }, needs_review: false });
      refreshLesson();
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : 'Could not keep this as text.');
    }
  }

  async function addBlock() {
    setActionError(null);
    try {
      await api.post(`/lms/admin/lessons/${lessonId}/blocks`, {
        block_type: 'rich_text', title: 'New section',
        data: { html: '<p>Write the lesson content here.</p>', text: 'Write the lesson content here.' },
      });
      reload();
      onChanged();
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : 'Could not add a block.');
    }
  }

  const lesson = data?.lesson;
  const script = lesson?.blocks.find(isScript);
  // The narration script is listed so it can be edited; the audio clips are not.
  const shown = (lesson?.blocks ?? []).filter((b) => !isNarration(b) && b.block_type !== 'reading');
  const reading = lesson?.blocks.find((b) => b.block_type === 'reading');
  const outdated = data?.video_outdated ?? [];
  return (
    <Modal title={lesson?.title ?? 'Lesson'} onClose={() => { if (!editing && !scriptOpen && !slidesOpen && !readingOpen) onClose(); }} wide>
      {error && <ErrorMsg text={error} />}
      {loading && !lesson && <Loading />}
      {lesson && (
        <div className="lessoneditor">
          <p className="small muted">
            {shown.length} block{shown.length === 1 ? '' : 's'}
            {' • '}{formatMinutes(lesson.estimated_minutes)}
          </p>
          {updating && (
            <div className="rebuildbar rebuildbar--busy" role="status">
              <Film size={17} />
              <span>
                <strong>Updating the video with your changes.</strong> You can carry on or close
                this window. It takes a few minutes if the narration changed.
              </span>
            </div>
          )}
          {!updating && (outdated.length > 0 || retrying) && (
            <div className="rebuildbar" role="status">
              <AlertTriangle size={17} />
              <span>
                {outdated.length > 0 ? (
                  <><strong>The video doesn&rsquo;t include your latest changes</strong> to the {listOf(outdated)}.</>
                ) : <strong>The video hasn&rsquo;t been updated yet.</strong>}
                {retrying && ' It is queued and will be tried again automatically.'}
              </span>
              <button type="button" className="btn btn--primary btn--compact" disabled={starting}
                      onClick={() => void rebuildVideo()}>
                <Film size={14} /> {starting ? 'Starting...' : 'Update video'}
              </button>
            </div>
          )}
          {actionError && <ErrorMsg text={actionError} />}
          <form className="titlerow" onSubmit={saveTitle}>
            <div className="field">
              <label htmlFor="l-title">Lesson title</label>
              <input id="l-title" value={titleDraft ?? lesson.title} maxLength={200}
                     onChange={(e) => setTitleDraft(e.target.value)} />
            </div>
            <button type="submit" className="btn btn--primary btn--compact"
                    disabled={saving || titleDraft === null || !titleDraft.trim() || titleDraft.trim() === lesson.title}>
              {saving ? 'Saving...' : 'Save title'}
            </button>
          </form>
          <LessonVideoPanel key={mediaVersion} lessonId={lesson.id} blocks={lesson.blocks}
                            suggestion={suggestion}
                            onEditSlides={script ? () => setSlidesOpen(true) : undefined}
                            onChanged={() => { reload(); onChanged(); }} />
          {!script && (
            <button type="button" className="btn btn--outline btn--compact narration__add"
                    onClick={() => setScriptOpen(true)}>
              <Plus size={14} /> Add narration
            </button>
          )}
          <div className="lessoneditor__block">
            <div>
              <strong><BookOpen size={15} /> Reading after the video</strong>
              <p className="small muted">
                {reading ? `${reading.title ?? 'Reading'}, with a two-question activity.`
                  : 'None yet. Add extra knowledge for learners to read, then two questions.'}
              </p>
            </div>
            <div className="lessoneditor__tools">
              <button type="button" className="btn btn--outline btn--compact" onClick={() => setReadingOpen(true)}>
                <Pencil size={14} /> {reading ? 'Edit reading' : 'Add reading'}
              </button>
            </div>
          </div>
          {shown.map((block) => (
            <div key={block.id} className="lessoneditor__block">
              <ReviewableBlock block={block} />
              <div className="lessoneditor__tools">
                {script && block.data?.video_source === 'ffmpeg' ? (
                  // The words on a narrated video are its slides.
                  <button type="button" className="btn btn--primary btn--compact"
                          onClick={() => setSlidesOpen(true)}>
                    <Pencil size={14} /> Edit slides
                  </button>
                ) : (
                  <button className="icon-btn" aria-label={isScript(block) ? 'Edit narration' : 'Edit block'}
                          onClick={() => (isScript(block) ? setScriptOpen(true) : setEditing(block))}>
                    <Pencil size={15} />
                  </button>
                )}
                {block.block_type === 'unsupported' && (
                  <button type="button" className="btn btn--primary btn--compact" onClick={() => void keepAsText(block)}>
                    Keep as lesson text
                  </button>
                )}
                <button className="icon-btn" aria-label="Delete block"
                        onClick={() => void removeBlock(block.id)}>
                  <Trash2 size={15} />
                </button>
              </div>
            </div>
          ))}
          <button className="btn btn--outline" onClick={() => void addBlock()}>
            <Plus size={15} /> Add a text block
          </button>
        </div>
      )}
      {scriptOpen && (
        <NarrationScriptEditor lessonId={lessonId} script={script} onClose={() => setScriptOpen(false)}
                               onSaved={refreshLesson} />
      )}
      {slidesOpen && (
        <SlidesEditor lessonId={lessonId} onClose={() => setSlidesOpen(false)} onSaved={refreshLesson} />
      )}
      {readingOpen && (
        <ReadingEditor lessonId={lessonId} lessonTitle={lesson?.title ?? 'Lesson'}
                       onClose={() => setReadingOpen(false)} onSaved={refreshLesson} />
      )}
      {editing && (
        <BlockEditor block={editing} onClose={() => setEditing(null)}
                     onSaved={refreshLesson} />
      )}
    </Modal>
  );
}

/* --------------------------------------------------------------- main tab -- */

export function ContentTab({ course, onChanged }: {
  course: AdminCourse; onChanged: (message?: string) => void;
}) {
  const modules = course.modules ?? [];
  const [openLesson, setOpenLesson] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [newTitle, setNewTitle] = useState('');
  const [videos, setVideos] = useState<string | null>(null);
  const pictures = usePictureSuggestions(course.id);
  const anyUpdating = modules.some((m) => m.lessons.some((l) => l.video_updating));
  useEffect(() => {
    if (!anyUpdating) return;
    const timer = setInterval(() => onChanged(), 8000);
    return () => clearInterval(timer);
  }, [anyUpdating]); // eslint-disable-line react-hooks/exhaustive-deps

  async function assembleAll() {
    setError(null); setVideos('Queuing...');
    try {
      const r = await api.post<{ queued: number }>(`/lms/admin/courses/${course.id}/videos/assemble`);
      setVideos(`${r.queued} narrated video${r.queued === 1 ? '' : 's'} queued. Open a lesson to follow its progress.`);
    } catch (err) {
      setVideos(null);
      setError(err instanceof ApiError ? (Object.values(err.errors)[0] || err.message) : 'Could not queue the videos.');
    }
  }

  async function addModule(event: FormEvent) {
    event.preventDefault();
    setError(null);
    try {
      await api.post(`/lms/admin/courses/${course.id}/modules`, {
        title: newTitle.trim() || 'New module', description: null,
        estimated_minutes: 0, is_published: true,
      });
      setNewTitle(''); setAdding(false);
      onChanged('Module added.');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not add the module.');
    }
  }

  async function addLesson(moduleId: number) {
    setError(null);
    try {
      await api.post(`/lms/admin/modules/${moduleId}/lessons`, {
        title: 'New lesson', estimated_minutes: 5, completion_rule: 'view', is_published: true,
      });
      onChanged('Lesson added.');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not add the lesson.');
    }
  }

  async function removeModule(moduleId: number) {
    setError(null);
    try {
      await api.del(`/lms/admin/modules/${moduleId}`);
      onChanged('Module deleted.');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not delete the module.');
    }
  }

  async function removeLesson(lessonId: number) {
    setError(null);
    try {
      await api.del(`/lms/admin/lessons/${lessonId}`);
      onChanged('Lesson deleted.');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not delete the lesson.');
    }
  }

  async function move(list: { id: number }[], index: number, delta: number, url: string) {
    const next = [...list];
    const target = index + delta;
    if (target < 0 || target >= next.length) return;
    [next[index], next[target]] = [next[target], next[index]];
    setError(null);
    try {
      await api.post(url, { ordered_ids: next.map((item) => item.id) });
      onChanged();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not reorder.');
    }
  }

  function lessonButton(lesson: LessonSummary) {
    const idea = pictures.ideas.get(lesson.id);
    return (
      <button className="lessonlist__item" onClick={() => setOpenLesson(lesson.id)}>
        <span className="lessonlist__text">
          <strong>{lesson.title}</strong>
          <em>
            {formatMinutes(lesson.estimated_minutes)}
            {lesson.completion_rule === 'assessment' && ' • assessment required'}
            {!lesson.is_published && ' • hidden'}
          </em>
        </span>
        {idea && (
          <span className="status-pill status-pill--sky" title={`${idea.concept}: ${idea.reason}`}>
            Picture suggested
          </span>
        )}
        {lesson.video_updating ? (
          <span className="status-pill status-pill--sky">Updating video</span>
        ) : lesson.video_outdated && (
          <span className="status-pill status-pill--orange">Video out of date</span>
        )}
        {lesson.needs_review && (
          <span className="status-pill status-pill--amber">Needs review</span>
        )}
        <Pencil size={14} />
      </button>
    );
  }

  return (
    <>
      {error && <ErrorMsg text={error} />}

      {pictures.error && <ErrorMsg text={pictures.error} />}
      {modules.length > 0 && (
        <div className="contentbar contentbar--wrap">
          <button type="button" className="btn btn--outline btn--compact" onClick={() => void assembleAll()}>
            <Film size={14} /> Create narrated videos for all lessons
          </button>
          <PictureFinderButton active={pictures.active} status={pictures.status}
                               onStart={() => void pictures.start()} />
          {videos && <span className="small" role="status">{videos}</span>}
        </div>
      )}

      {modules.length === 0 && (
        <div className="card empty">
          <strong>This course has no content yet.</strong>
          <p className="muted">
            Generate it with AI, import an export archive, or add a module by hand below.
          </p>
        </div>
      )}

      {modules.map((module: ModuleSummary, moduleIndex) => {
        // A topic with one lesson of the same name is one thing: show it once.
        const only = module.lessons.length === 1
          && module.lessons[0].title.trim() === module.title.trim() ? module.lessons[0] : null;
        if (only) {
          return (
            <section key={module.id} className="card modulecard modulecard--admin modulecard--single">
              {lessonButton(only)}
              <div className="modulecard__tools">
                <button className="icon-btn" aria-label="Add a lesson" title="Add a lesson to this topic"
                        onClick={() => void addLesson(module.id)}>
                  <Plus size={15} />
                </button>
              <button className="icon-btn" aria-label="Move module up"
                      disabled={moduleIndex === 0}
                      onClick={() => void move(modules, moduleIndex, -1,
                        `/lms/admin/courses/${course.id}/modules/reorder`)}>
                <ChevronUp size={15} />
              </button>
              <button className="icon-btn" aria-label="Move module down"
                      disabled={moduleIndex === modules.length - 1}
                      onClick={() => void move(modules, moduleIndex, 1,
                        `/lms/admin/courses/${course.id}/modules/reorder`)}>
                <ChevronDown size={15} />
              </button>
              <button className="icon-btn" aria-label="Delete module"
                      onClick={() => void removeModule(module.id)}>
                <Trash2 size={15} />
              </button>
              </div>
            </section>
          );
        }
        return (
        <section key={module.id} className="card modulecard modulecard--admin">
          <div className="modulecard__head">
            <h3>{module.title}</h3>
            <div className="modulecard__tools">
              <button className="icon-btn" aria-label="Move module up"
                      disabled={moduleIndex === 0}
                      onClick={() => void move(modules, moduleIndex, -1,
                        `/lms/admin/courses/${course.id}/modules/reorder`)}>
                <ChevronUp size={15} />
              </button>
              <button className="icon-btn" aria-label="Move module down"
                      disabled={moduleIndex === modules.length - 1}
                      onClick={() => void move(modules, moduleIndex, 1,
                        `/lms/admin/courses/${course.id}/modules/reorder`)}>
                <ChevronDown size={15} />
              </button>
              <button className="icon-btn" aria-label="Delete module"
                      onClick={() => void removeModule(module.id)}>
                <Trash2 size={15} />
              </button>
            </div>
          </div>

          <ol className="lessonlist lessonlist--admin">
            {module.lessons.map((lesson, lessonIndex) => (
              <li key={lesson.id}>
                {lessonButton(lesson)}
                <div className="lessonlist__tools">
                  <button className="icon-btn" aria-label="Move lesson up"
                          disabled={lessonIndex === 0}
                          onClick={() => void move(module.lessons, lessonIndex, -1,
                            `/lms/admin/modules/${module.id}/lessons/reorder`)}>
                    <ChevronUp size={14} />
                  </button>
                  <button className="icon-btn" aria-label="Move lesson down"
                          disabled={lessonIndex === module.lessons.length - 1}
                          onClick={() => void move(module.lessons, lessonIndex, 1,
                            `/lms/admin/modules/${module.id}/lessons/reorder`)}>
                    <ChevronDown size={14} />
                  </button>
                  <button className="icon-btn" aria-label="Delete lesson"
                          onClick={() => void removeLesson(lesson.id)}>
                    <Trash2 size={14} />
                  </button>
                </div>
              </li>
            ))}
          </ol>

          <button className="cta" onClick={() => void addLesson(module.id)}>
            <Plus size={14} /> Add a lesson
          </button>
        </section>
        );
      })}

      {adding ? (
        <form className="card studioform" onSubmit={addModule}>
          <div className="field">
            <label htmlFor="m-title">Module title</label>
            <input id="m-title" value={newTitle} autoFocus
                   onChange={(e) => setNewTitle(e.target.value)} placeholder="e.g. Getting started" />
          </div>
          <div className="studioform__actions">
            <button type="submit" className="btn btn--primary">Add module</button>
            <button type="button" className="btn btn--outline" onClick={() => setAdding(false)}>
              Cancel
            </button>
          </div>
        </form>
      ) : (
        <button className="btn btn--outline" onClick={() => setAdding(true)}>
          <Plus size={15} /> Add a module
        </button>
      )}

      {openLesson !== null && (
        <LessonEditor lessonId={openLesson} suggestion={pictures.ideas.get(openLesson) ?? null}
                      onClose={() => { setOpenLesson(null); pictures.reload(); }}
                      onChanged={() => { onChanged(); pictures.reload(); }} />
      )}
    </>
  );
}
