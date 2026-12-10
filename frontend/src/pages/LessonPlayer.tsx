import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { Award, Check, ChevronLeft, ChevronRight, ClipboardCheck } from 'lucide-react';
import { ApiError, api, useApi } from '../api/client';
import type { CompleteLessonResponse, LessonResponse } from '../api/lms';
import { PageHeader } from '../components/PageHeader';
import { BlockRenderer, LessonVideo } from '../components/lms/BlockRenderer';
import { NarrationPlayer, groupNarration, visibleBlocks } from '../components/lms/NarrationPlayer';
import { LessonReading } from '../components/lms/ReadingBlock';
import { ErrorMsg, Loading, ProgressBar } from '../components/Bits';

const HEARTBEAT_SECONDS = 60;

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
  const [page, setPage] = useState<'lesson' | 'reading'>('lesson');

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

  useEffect(() => { setUnmet([]); setEarned(null); setActionError(null); setPage('lesson'); }, [id]);

  const back = { to: '/learn', label: 'Innovation Academy' };
  if (error) return <><PageHeader title="Lesson" back={back} /><ErrorMsg text={error} /></>;
  if (loading || !data) return <><PageHeader title="Lesson" back={back} /><Loading /></>;

  const { lesson, course, navigation, assessments, enrollment } = data;
  const isComplete = lesson.status === 'completed';
  const shown = visibleBlocks(lesson.blocks);          // the video carries the narration
  const videos = shown.filter((b) => b.block_type === 'video' && typeof b.data?.src === 'string');
  const readings = shown.filter((b) => b.block_type === 'reading');
  const rest = shown.filter((b) => !videos.includes(b) && !readings.includes(b));
  const hasReading = readings.length > 0;
  const onReading = hasReading && page === 'reading';   // the reading is its own page after the video
  const openReading = () => { setPage('reading'); window.scrollTo?.({ top: 0 }); document.querySelector('main')?.scrollTo?.({ top: 0 }); };

  // With autoplay on, finishing the video moves on exactly as "Mark complete" does.
  function videoEnded(autoplay: boolean) {
    if (!autoplay) return;
    if (hasReading) { openReading(); return; }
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

      <div className="player">
        <div className={`player__main ${theater ? 'player__main--wide' : ''}`}>
          <div className="player__meta">
            <span className="small muted">
              Lesson {navigation.position} of {navigation.total}
            </span>
            {isComplete && <span className="status-pill status-pill--emerald">Completed</span>}
          </div>
          <ProgressBar percent={enrollment.progress_percent} />

          {hasReading && (
            <ol className="player__steps" aria-label="Lesson pages">
              <li className={!onReading ? 'is-current' : 'is-done'}><button type="button" onClick={() => setPage('lesson')}>1 &middot; Watch</button></li>
              <li className={onReading ? 'is-current' : ''}><button type="button" onClick={openReading}>2 &middot; Read &amp; check</button></li>
            </ol>
          )}

          {!onReading && videos.map((block, index) => (
            <div key={block.id} className="player__video">
              <LessonVideo block={block} theater={theater} onTheater={() => setTheater((v) => !v)}
                           onEnded={index === 0 ? videoEnded : undefined} />
            </div>
          ))}

          {!onReading && lesson.objectives.length > 0 && (
            <section className="card player__objectives">
              <h2 className="card-title">In this lesson</h2>
              <ul className="objectives">
                {lesson.objectives.map((o, i) => <li key={i}><Check size={14} strokeWidth={2.5} /> {o}</li>)}
              </ul>
            </section>
          )}

          {!onReading && rest.length > 0 && (
            <article className="card player__content">
              {groupNarration(rest).map((item) => item.kind === 'narration'
                ? <NarrationPlayer key={`n-${item.blocks[0].id}`} blocks={item.blocks} />
                : <BlockRenderer key={item.block.id} block={item.block} />)}
            </article>
          )}
          {onReading && readings.map((b) => <LessonReading key={b.id} lessonId={lesson.id} data={b.data} saved={data?.reading_answers} />)}
          {shown.length === 0 && !onReading && <p className="muted">This lesson has no content yet.</p>}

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
              <Link to={`/learn/certificates/${earned.id}`} className="btn btn--primary">View certificate</Link>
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
              {hasReading && !onReading && (
                <button className="btn btn--primary" onClick={openReading}>
                  Continue to the reading <ChevronRight size={15} />
                </button>
              )}
              {onReading && (
                <button className="btn btn--outline" onClick={() => setPage('lesson')}>
                  <ChevronLeft size={15} /> Back to the video
                </button>
              )}
              {!isComplete && (!hasReading || onReading) && (
                <button className="btn btn--primary" onClick={() => void markComplete()} disabled={busy}>
                  {busy ? 'Saving...' : <>Mark complete <Check size={15} /></>}
                </button>
              )}
              {navigation.next_id && (!hasReading || onReading) && (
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
      </div>
    </>
  );
}
