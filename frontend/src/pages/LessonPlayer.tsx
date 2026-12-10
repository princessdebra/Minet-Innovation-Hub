import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { Award, Check, ChevronLeft, ChevronRight, ClipboardCheck, Clock, Film } from 'lucide-react';
import { ApiError, api, useApi } from '../api/client';
import { formatMinutes, type CompleteLessonResponse, type ContentBlock, type LessonResponse } from '../api/lms';
import { PageHeader } from '../components/PageHeader';
import { BlockRenderer, LessonVideo, Transcript } from '../components/lms/BlockRenderer';
import { NarrationPlayer, groupNarration, visibleBlocks, type LessonItem } from '../components/lms/NarrationPlayer';
import { isScript } from '../components/lms/NarrationScriptEditor';
import { SlideDeck, type DeckSlide } from '../components/lms/SlideDeck';
import { LessonOutline } from '../components/lms/LessonOutline';
import { LessonTypeBadge } from '../components/lms/lessonType';
import { ErrorMsg, Loading, ProgressBar } from '../components/Bits';

const HEARTBEAT_SECONDS = 60;

type Item = LessonItem | { kind: 'deck'; slides: DeckSlide[] };

/** Fold each run of slide blocks into one slide viewer. A picture that comes straight after a
    slide belongs to that slide. */
function withDecks(items: LessonItem[]): Item[] {
  const out: Item[] = [];
  for (const item of items) {
    const last = out[out.length - 1];
    if (item.kind === 'block' && item.block.block_type === 'slide') {
      if (last && last.kind === 'deck') last.slides.push({ block: item.block });
      else out.push({ kind: 'deck', slides: [{ block: item.block }] });
    } else if (item.kind === 'block' && ['image', 'diagram'].includes(item.block.block_type)
               && last && last.kind === 'deck' && !last.slides[last.slides.length - 1].image) {
      last.slides[last.slides.length - 1].image = item.block;
    } else {
      out.push(item);
    }
  }
  return out;
}

export function LessonPlayer() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { data, error, loading, setData } = useApi<LessonResponse>(`/lms/lessons/${id}`);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [unmet, setUnmet] = useState<string[]>([]);
  const [earned, setEarned] = useState<CompleteLessonResponse['certificate']>(null);
  const spent = useRef(0);
  const [theater, setTheater] = useState(false);

  // Record time on the lesson. Never completes anything on its own.
  useEffect(() => {
    if (!id) return;
    spent.current = 0;
    const timer = setInterval(() => {
      spent.current += HEARTBEAT_SECONDS;
      api.post(`/lms/lessons/${id}/heartbeat`, { seconds_spent: HEARTBEAT_SECONDS })
        .catch(() => { /* time tracking is best effort; never block the learner */ });
    }, HEARTBEAT_SECONDS * 1000);
    return () => clearInterval(timer);
  }, [id]);

  useEffect(() => { setUnmet([]); setEarned(null); setActionError(null); }, [id]);

  const back = { to: '/learn', label: 'Learn & connect' };
  if (error) return <><PageHeader title="Lesson" back={back} /><ErrorMsg text={error} /></>;
  if (loading || !data) return <><PageHeader title="Lesson" back={back} /><Loading /></>;

  const { lesson, course, navigation, assessments, enrollment } = data;
  const isComplete = lesson.status === 'completed';
  const shown = visibleBlocks(lesson.blocks);          // the video carries the narration
  const videos = shown.filter((b) => b.block_type === 'video' && typeof b.data?.src === 'string');
  const rest = shown.filter((b) => !videos.includes(b));
  // A narrated lesson whose video is not built yet: say so, and open the transcript meanwhile.
  const preparing = videos.length === 0 && shown.some((b: ContentBlock) => isScript(b));

  // With autoplay on, finishing the video moves on exactly as "Mark complete" does.
  function videoEnded(autoplay: boolean) {
    if (!autoplay) return;
    if (!isComplete) void markComplete();
    else if (navigation.next_id) navigate(`/learn/lessons/${navigation.next_id}`);
  }

  async function markComplete() {
    setBusy(true); setActionError(null);
    try {
      const result = await api.post<CompleteLessonResponse>(
        `/lms/lessons/${lesson.id}/complete`, { seconds_spent: spent.current });
      spent.current = 0;
      setUnmet(result.unmet_requirements);
      setEarned(result.certificate);
      setData({ ...data!, lesson: { ...lesson, status: result.status }, enrollment: result.enrollment });
      if (result.status === 'completed' && navigation.next_id) {
        navigate(`/learn/lessons/${navigation.next_id}`);
      }
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : 'Could not save your progress.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader title={lesson.title}
                  back={{ to: `/learn/courses/${course.id}`, label: course.title }} />

      <div className={`player ${theater ? 'player--theater' : ''}`}>
        <div className="player__layout">
        <div className={`player__main ${theater ? 'player__main--wide' : ''}`}>
          <div className="player__meta">
            <span className="player__meta-left">
              <span className="small muted">Lesson {navigation.position} of {navigation.total}</span>
              <LessonTypeBadge type={lesson.lesson_type} />
              {lesson.estimated_minutes > 0 && (
                <span className="small muted"><Clock size={11} /> {formatMinutes(lesson.estimated_minutes)}</span>
              )}
            </span>
            {isComplete && <span className="status-pill status-pill--emerald">Completed</span>}
          </div>
          <ProgressBar percent={enrollment.progress_percent} />

          {preparing && (
            <div className="card videowait" role="status">
              <Film size={22} />
              <div>
                <strong>Your narrated video is being prepared</strong>
                <p className="small muted">
                  The narration is being recorded and the video built. This usually takes a few minutes.
                  Reload this page to check. You can read the transcript below in the meantime.
                </p>
              </div>
            </div>
          )}

          {videos.map((block, index) => (
            <div key={block.id} className="player__video">
              <LessonVideo block={block} theater={theater} onTheater={() => setTheater((v) => !v)}
                           onEnded={index === 0 ? videoEnded : undefined} />
            </div>
          ))}

          {lesson.objectives.length > 0 && (
            <section className="card player__objectives">
              <h2 className="card-title">In this lesson</h2>
              <ul className="objectives">
                {lesson.objectives.map((o, i) => <li key={i}><Check size={14} strokeWidth={2.5} /> {o}</li>)}
              </ul>
            </section>
          )}

          {rest.length > 0 && (
            <article className="card player__content">
              {withDecks(groupNarration(rest)).map((item) => {
                if (item.kind === 'deck') return <SlideDeck key={`d-${item.slides[0].block.id}`} slides={item.slides} />;
                if (item.kind === 'narration') return <NarrationPlayer key={`n-${item.blocks[0].id}`} blocks={item.blocks} />;
                if (isScript(item.block)) return <Transcript key={item.block.id} block={item.block} open={preparing} />;
                return <BlockRenderer key={item.block.id} block={item.block} />;
              })}
            </article>
          )}
          {shown.length === 0 && <p className="muted">This lesson has no content yet.</p>}

          {assessments.length > 0 && (
            <section className="card player__assessment">
              <ClipboardCheck size={18} />
              <div>
                <h3>{assessments[0].title}</h3>
                <p className="muted small">
                  {assessments[0].required
                    ? 'You need to pass this assessment to complete the course.'
                    : 'An optional check of your understanding.'}
                </p>
              </div>
              <Link to={`/learn/assessments/${assessments[0].id}`} className="btn btn--outline">
                Open assessment
              </Link>
            </section>
          )}

          {unmet.length > 0 && (
            <div className="card notice notice--amber">
              <strong>Before this lesson counts as complete</strong>
              <ul>{unmet.map((u, i) => <li key={i}>{u}</li>)}</ul>
            </div>
          )}

          {earned && (
            <div className="card notice notice--emerald">
              <Award size={18} />
              <div>
                <strong>You have completed {course.title}.</strong>
                <p className="small">Certificate {earned.certificate_number} has been issued.</p>
              </div>
              <Link to={`/learn/courses/${course.id}`} className="btn btn--primary">View certificate</Link>
            </div>
          )}

          {actionError && <ErrorMsg text={actionError} />}

          <nav className="player__nav">
            {navigation.previous_id
              ? <Link to={`/learn/lessons/${navigation.previous_id}`} className="btn btn--outline">
                  <ChevronLeft size={15} /> Previous
                </Link>
              : <span />}
            <div className="player__nav-right">
              {!isComplete && (
                <button className="btn btn--primary" onClick={() => void markComplete()} disabled={busy}>
                  {busy ? 'Saving...' : <>Mark complete <Check size={15} /></>}
                </button>
              )}
              {navigation.next_id && (
                <Link to={`/learn/lessons/${navigation.next_id}`}
                      className={`btn ${isComplete ? 'btn--primary' : 'btn--outline'}`}>
                  Next <ChevronRight size={15} />
                </Link>
              )}
              {!navigation.next_id && isComplete && (
                <Link to={`/learn/courses/${course.id}`} className="btn btn--primary">
                  Back to course
                </Link>
              )}
            </div>
          </nav>
        </div>
        {!theater && (
          <LessonOutline courseId={course.id} currentId={lesson.id} status={lesson.status} />
        )}
        </div>
      </div>
    </>
  );
}
