import { FormEvent, useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { ArrowRight, ChevronRight } from 'lucide-react';
import { ApiError, api, useApi } from '../api/client';
import type { InnovationType, LearningData } from '../api/types';
import { TYPE_DETAILS } from '../data/innovationTypes';
import { useApp } from '../state/AppContext';
import { PageHeader } from '../components/PageHeader';
import { Modal } from '../components/Modal';
import { ErrorMsg, Loading, ProgressBar } from '../components/Bits';
import learnPhoto from '../assets/learn-hero.jpg';
import { recordRecEvents, type RecItem, type Recommendations } from '../api/engagement';
import { RecommendationSections } from '../components/engagement/RecommendationSections';
import { CourseCatalog } from '../components/lms/CourseCatalog';
import { LevelCard } from '../components/LevelCard';

/** The course to pick up next, shown in the photo banner. */
function ContinueHero({ item }: { item: RecItem }) {
  const link = item.next_lesson ? `/learn/lessons/${item.next_lesson.id}` : `/learn/courses/${item.id}`;
  const started = item.status === 'in_progress';
  const label = started ? 'Continue learning' : 'Start learning';
  return (
    <section className="hero hero--compact hero--continue">
      <div className="hero__copy">
        <div className="continue__head">
          <span className="hero__eyebrow">{label}</span>
          {item.lesson_count > 0 && (
            <span className="small continue__module">{item.lesson_count} lesson{item.lesson_count === 1 ? '' : 's'}</span>
          )}
        </div>
        <h2>{item.title}{started && <> • {item.progress_percent}% complete</>}</h2>
        {item.next_lesson && <p>Up next: {item.next_lesson.title}</p>}
        {started && <ProgressBar percent={item.progress_percent} dark />}
        <div className="hero__actions">
          <Link to={link} className="btn btn--primary"
                onClick={() => void recordRecEvents([{ item_id: item.id, section: 'continue', event: 'click' }])}>
            {label} <ArrowRight size={14} />
          </Link>
        </div>
      </div>
      <img className="hero__photo" src={learnPhoto} alt="Colleagues learning together at a computer" />
    </section>
  );
}

export function Learn() {
  const { reference } = useApp();
  const { data, error, loading, reload } = useApi<LearningData>('/learning');
  const [activeType, setActiveType] = useState<InnovationType | null>(null);
  const [mentor, setMentor] = useState(false);
  const [area, setArea] = useState(reference.mentor_areas[0]);
  const [message, setMessage] = useState('');
  const [mentorErr, setMentorErr] = useState<string | null>(null);
  const [sent, setSent] = useState(false);
  const recs = useApi<Recommendations>('/engagement/me/recommendations');
  const current = recs.data?.sections.find((s) => s.key === 'continue')?.items[0];
  const others = (recs.data?.sections ?? []).filter((s) => s.key !== 'continue');
  const { hash } = useLocation();
  useEffect(() => {   // old /learn/courses links land on the catalogue
    if (hash === '#courses') document.getElementById('courses')?.scrollIntoView({ behavior: 'smooth' });
  }, [hash, recs.data]);

  async function submitMentor(e: FormEvent) {
    e.preventDefault(); setMentorErr(null);
    try { await api.post('/mentor-requests', { area, message }); setSent(true); }
    catch (err) { setMentorErr(err instanceof ApiError ? err.message : 'Could not send the request.'); }
  }
  async function community(join: boolean) { await api.post(`/community/${join ? 'join' : 'leave'}`); reload(); }

  return (
    <>
      <PageHeader title="Innovation Academy"
                  subtitle="Practical courses built around the challenges and initiatives you are working on." />
      {current && <ContinueHero item={current} />}
      <LevelCard />
      {others.length > 0 && (
        <RecommendationSections sections={others} limit={3} onChanged={recs.reload} />
      )}
      <CourseCatalog />
      {error && <ErrorMsg text={error} />}
      {loading && !data && <Loading />}
      {data && (
        <>
          <section id="types" className="card types-card">
            <h2>Discover the ten types of innovation</h2>
            <p className="muted">One initiative can combine several innovation types and has one primary strategic horizon. Select a type to see what it means.</p>
            <div className="grid-2 types-grid">
              {data.types.map((t) => (
                <button key={t.id} type="button" className="typetile" onClick={() => setActiveType(t)}>
                  <strong>{t.name}</strong><ChevronRight size={16} />
                </button>
              ))}
            </div>
          </section>

          <h2 className="h2">People to learn with</h2>
          <div className="grid-2">
            <section className="card people">
              <div className="people__head">
                <h3>Find a mentor</h3><span className="small muted">Customer research, data, operations, tech</span></div>
              <p className="muted">Connect with colleagues who have experience in customer research, data, operations or technology.</p>
              <button className="cta cta--caps" onClick={() => { setSent(false); setMentor(true); }}>Request a connection</button>
            </section>
            <section className="card people">
              <div className="people__head">
                <h3>Innovation community &amp; collaboration</h3><span className="small muted">Connect across teams</span></div>
              <p className="muted">Discuss challenges, share lessons and find collaborators across teams. Bring your claims or partner-onboarding question.</p>
              <div className="people__foot">
                <button className="cta cta--caps" onClick={() => void community(!data.community.joined)}>
                  {data.community.joined ? 'Leave the community' : 'Join the community'}
                </button>
                <span className="small muted">{data.community.joined ? 'You are a member. ' : ''}{data.community.member_count} members (sample)</span>
              </div>
            </section>
          </div>
        </>
      )}

      {activeType && (
        <Modal title={activeType.name} onClose={() => setActiveType(null)}>
          {(() => {
            const detail = TYPE_DETAILS[activeType.name];
            return (
              <div className="typemodal">
                {detail && <span className="typemodal__group">{detail.group}</span>}
                <p className="typemodal__lead">{activeType.short_description}.</p>
                {detail ? (
                  <>
                    <p>{detail.what}</p>
                    <h4>Questions to ask</h4>
                    <ul>{detail.ask.map((q) => <li key={q}>{q}</li>)}</ul>
                    <h4>Illustrative example</h4>
                    <p className="muted">{detail.example}</p>
                  </>
                ) : null}
                <p className="small muted typemodal__foot">One idea can combine several types. You choose them when you submit an idea.</p>
                <div className="typemodal__actions">
                  <Link to="/ideas/new" className="btn btn--primary" onClick={() => setActiveType(null)}>Submit an idea <ArrowRight size={14} /></Link>
                  <button type="button" className="btn btn--outline" onClick={() => setActiveType(null)}>Close</button>
                </div>
              </div>
            );
          })()}
        </Modal>
      )}

      {mentor && (
        <Modal title="Request a mentor connection" onClose={() => setMentor(false)}>
          {sent ? (
            <>
              <p>Your request has been recorded. The Innovation team will suggest a colleague with experience in {area.toLowerCase()}.</p>
              <button className="btn btn--primary" onClick={() => setMentor(false)}>Close</button>
            </>
          ) : (
            <form onSubmit={submitMentor}>
              <div className="field"><label htmlFor="area">Area of experience</label>
                <select id="area" value={area} onChange={(e) => setArea(e.target.value)}>
                  {reference.mentor_areas.map((a) => <option key={a}>{a}</option>)}
                </select></div>
              <div className="field"><label htmlFor="msg">What would you like help with? (optional)</label>
                <textarea id="msg" rows={3} value={message} onChange={(e) => setMessage(e.target.value)} /></div>
              {mentorErr && <p className="field__error">{mentorErr}</p>}
              <button type="submit" className="btn btn--primary">Send request</button>
            </form>
          )}
        </Modal>
      )}
    </>
  );
}
