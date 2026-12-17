import { useEffect, useState, type ReactNode } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Mail, Pencil, Play } from 'lucide-react';
import { ApiError, api, useApi } from '../../api/client';
import { PageHeader } from '../../components/PageHeader';
import { Modal } from '../../components/Modal';
import { ErrorMsg, Loading, Tabs } from '../../components/Bits';

type Json = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

interface SettingsResponse {
  settings: Json; qualifying_choices: string[]; email_provider: string; ai_configured: boolean;
}

interface Template {
  rule: string; category: string; customised: boolean; enabled: boolean; title: string; body: string;
  body_b: string | null; email_subject: string;
}

const pct = (v: number | null | undefined) => (v === null || v === undefined ? '—' : `${v}%`);
const KIND_LABEL: Record<string, string> = {
  lesson_completed: 'Completing a lesson', assessment_submitted: 'Submitting an assessment',
  assessment_passed: 'Passing an assessment', course_completed: 'Completing a course',
  idea_submitted: 'Submitting an idea',
};
const RULE_LABEL: Record<string, string> = {
  'learning.not_started': 'Course not started', 'learning.unfinished_lesson': 'Unfinished lesson',
  'learning.missed_day': 'Missed a learning day', 'learning.reengage': 'Back after a break',
  'learning.personalised_return': 'Suggestions after a long break', 'learning.almost_done': 'Nearly finished a course',
  'learning.refresher': 'Refresher after an assessment', 'milestone.streak': 'Streak milestone',
  'milestone.course_completed': 'Course completed', 'recommendation.new_course': 'New course for you',
  'innovation.new_challenge': 'New challenge', 'innovation.deadline': 'Challenge closing soon',
  'innovation.viewed_no_idea': 'Viewed a challenge, no idea yet', 'innovation.idea_quiet': 'Invitation to share an idea',
  'innovation.idea_thanks': 'Thank you for an idea', 'innovation.idea_returned': 'Idea returned for changes',
  'innovation.idea_advanced': 'Idea moved to the next stage',
};
const label = (rule: string) => RULE_LABEL[rule.replace(/ \[[AB]\]$/, '')] ?? rule;

function Metric({ name, value }: { name: string; value: string | number }) {
  return (
    <div className="stat">
      <span className="stat__label">{name}</span>
      <span className="stat__num">{value}</span>
    </div>
  );
}

/* ---------------------------------------------------------------- analytics -- */

function AnalyticsTab() {
  const { data, error, loading, reload } = useApi<Json>('/engagement/admin/analytics');
  const [running, setRunning] = useState<string | null>(null);
  if (error) return <ErrorMsg text={error} />;
  if (loading || !data) return <Loading />;

  async function testEmail(all: boolean) {
    setRunning(all ? 'Sending every email type...' : 'Sending test email...');
    try {
      const res = await api.post<Json>(`/engagement/admin/test-email${all ? '?all=true' : ''}`);
      setRunning(res.provider === 'log'
        ? `${res.count} email(s) written to backend/var/outbox (email is not connected).`
        : `${res.count} email(s) sent to ${res.to}.`);
    } catch (e) { setRunning(e instanceof ApiError ? e.message : 'Could not send the test email.'); }
  }
  const l = data.learning, r = data.recommendations, n = data.notifications, i = data.innovation;

  async function runNow() {
    setRunning('Running...');
    try {
      const res = await api.post<Json>('/engagement/admin/run');
      setRunning(`Done: ${res.notifications_created} notifications, ${res.emails.sent} emails sent.`);
      reload();
    } catch (e) { setRunning(e instanceof ApiError ? e.message : 'Run failed.'); }
  }

  return (
    <>
      <div className="engadmin__bar">
        {running && <span className="small" role="status">{running}</span>}
        <button type="button" className="btn btn--outline" onClick={() => void testEmail(false)}>
          <Mail size={14} /> Send test email
        </button>
        <button type="button" className="btn btn--outline" onClick={() => void testEmail(true)}>
          <Mail size={14} /> Send all email types
        </button>
        <button type="button" className="btn btn--outline" onClick={() => void runNow()}>
          <Play size={14} /> Run engagement job now
        </button>
      </div>

      <h2 className="h2">Learning</h2>
      <div className="card stats stats--4">
        <Metric name="Active today" value={l.daily_active_learners} />
        <Metric name="Active this week" value={l.weekly_active_learners} />
        <Metric name="Active this month" value={l.monthly_active_learners} />
        <Metric name="Learning days per learner (30d)" value={l.avg_learning_days_30d ?? '—'} />
      </div>
      <div className="card stats stats--4">
        <Metric name="Course completion" value={pct(l.course_completion_rate)} />
        <Metric name="Lesson completion" value={pct(l.lesson_completion_rate)} />
        <Metric name="Returned after a break" value={l.returned_after_inactivity} />
        <Metric name="Ideas shared (30d)" value={i.ideas_submitted_30d} />
      </div>

      <h2 className="h2">Recommendations</h2>
      <div className="card stats stats--4">
        <Metric name="Shown" value={r.impressions} />
        <Metric name="Clicked" value={r.clicks} />
        <Metric name="Click-through" value={pct(r.click_through_rate)} />
        <Metric name="Led to enrolment" value={r.enrolments_from_recommendations} />
      </div>
      {r.by_section.length > 0 && (
        <div className="card engadmin__table">
          <table className="table">
            <thead><tr><th>Section</th><th className="table__num">Shown</th><th className="table__num">Clicked</th>
              <th className="table__num">Dismissed</th><th className="table__num">Click-through</th></tr></thead>
            <tbody>{r.by_section.map((s: Json) => (
              <tr key={s.section}><td>{s.section.replace(/_/g, ' ')}</td><td className="table__num">{s.impression ?? 0}</td>
                <td className="table__num">{s.click ?? 0}</td><td className="table__num">{s.dismiss ?? 0}</td>
                <td className="table__num">{pct(s.ctr)}</td></tr>
            ))}</tbody>
          </table>
        </div>
      )}

      <h2 className="h2">Notifications (90 days)</h2>
      <div className="card stats stats--4">
        <Metric name="Sent in the app" value={n.created_90d} />
        <Metric name="Read" value={pct(n.read_rate)} />
        <Metric name="Clicked" value={pct(n.click_rate)} />
        <Metric name="Email opt-out" value={pct(n.email_opt_out_rate)} />
      </div>
      <div className="card stats stats--4">
        <Metric name="Emails sent" value={n.emails.sent} />
        <Metric name="Emails scheduled" value={n.emails.scheduled} />
        <Metric name="Emails held back" value={n.emails.suppressed} />
        <Metric name="Emails failed" value={n.emails.failed} />
      </div>
      {n.by_rule.length > 0 && (
        <div className="card engadmin__table">
          <table className="table">
            <thead><tr><th>Message</th><th className="table__num">Sent</th><th className="table__num">Read</th>
              <th className="table__num">Clicked</th><th className="table__num">Led to action</th></tr></thead>
            <tbody>{n.by_rule.map((row: Json) => (
              <tr key={row.rule}><td>{label(row.rule)}{/\[(A|B)\]$/.test(row.rule) && ` (${row.rule.slice(-2, -1)})`}</td>
                <td className="table__num">{row.created}</td><td className="table__num">{pct(row.read_rate)}</td>
                <td className="table__num">{pct(row.click_rate)}</td><td className="table__num">{pct(row.conversion_rate)}</td></tr>
            ))}</tbody>
          </table>
        </div>
      )}

      <h2 className="h2">Innovation</h2>
      <div className="card stats stats--4">
        <Metric name="Ideas shared (30d)" value={i.ideas_submitted_30d} />
        <Metric name="Challenge participants" value={i.challenge_participants} />
        <Metric name="Open challenges" value={i.open_challenges} />
        <Metric name="Ideas after a nudge" value={i.ideas_within_window_of_innovation_nudge} />
      </div>
    </>
  );
}

/* ----------------------------------------------------------------- settings -- */

function Section({ title, children, onSave, saving }: {
  title: string; children: ReactNode; onSave: () => void; saving: boolean;
}) {
  return (
    <section className="card studioform engadmin__section">
      <h2 className="card-title">{title}</h2>
      {children}
      <div className="studioform__actions">
        <button type="button" className="btn btn--primary" disabled={saving} onClick={onSave}>
          {saving ? 'Saving...' : 'Save'}
        </button>
      </div>
    </section>
  );
}

function SettingsTab() {
  const { data, error, loading, reload } = useApi<SettingsResponse>('/engagement/admin/settings');
  const [draft, setDraft] = useState<Json | null>(null);
  const [status, setStatus] = useState<{ key: string; ok: boolean; text: string } | null>(null);
  const [saving, setSaving] = useState<string | null>(null);
  useEffect(() => { if (data) setDraft(structuredClone(data.settings)); }, [data]);
  if (error) return <ErrorMsg text={error} />;
  if (loading || !data || !draft) return <Loading />;
  const s = draft;
  const patch = (key: string, value: Json) => { setDraft({ ...s, [key]: { ...s[key], ...value } }); setStatus(null); };

  async function save(...keys: string[]) {
    setSaving(keys[0]); setStatus(null);
    try {
      for (const key of keys) await api.put(`/engagement/admin/settings/${key}`, s[key]);
      setStatus({ key: keys[0], ok: true, text: 'Saved.' }); reload();
    } catch (e) {
      setStatus({ key: keys[0], ok: false,
        text: e instanceof ApiError ? (Object.values(e.errors)[0] || e.message) : 'Could not save.' });
    } finally { setSaving(null); }
  }
  const feedback = (key: string) => status?.key === key && (
    status.ok ? <p className="small engadmin__saved" role="status">{status.text}</p> : <ErrorMsg text={status.text} />);

  const num = (key: string, field: string, name: string, min = 0, max = 500, step = 1) => (
    <div className="field">
      <label htmlFor={`${key}-${field}`}>{name}</label>
      <input id={`${key}-${field}`} type="number" min={min} max={max} step={step} value={s[key][field]}
             onChange={(e) => patch(key, { [field]: Number(e.target.value) })} />
    </div>
  );
  const flag = (checked: boolean, name: string, onChange: (v: boolean) => void, id: string) => (
    <label key={id} className="check" htmlFor={id}>
      <input id={id} type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span className="check__box" aria-hidden="true" />
      <span>{name}</span>
    </label>
  );

  return (
    <div className="engadmin__settings">
      <Section title="Learning streaks" onSave={() => void save('streaks')} saving={saving === 'streaks'}>
        <div className="field">{flag(s.streaks.enabled, 'Show learning streaks', (v) => patch('streaks', { enabled: v }), 'st-on')}</div>
        <div className="field">
          <span className="field__label">Counts as a learning day</span>
          <div className="engadmin__checks">
            {data.qualifying_choices.map((kind) => flag(s.streaks.qualifying.includes(kind), KIND_LABEL[kind] ?? kind,
              (v) => patch('streaks', { qualifying: v ? [...s.streaks.qualifying, kind]
                : s.streaks.qualifying.filter((k: string) => k !== kind) }), `st-${kind}`))}
          </div>
        </div>
        <div className="grid-2">{num('streaks', 'protection_days_per_week', 'Protected days per week', 0, 2)}</div>
        {feedback('streaks')}
      </Section>

      <Section title="Default weekly goal" onSave={() => void save('goals')} saving={saving === 'goals'}>
        <div className="grid-2">
          <div className="field">
            <label htmlFor="goal-type">Goal type</label>
            <select id="goal-type" value={s.goals.default_type} onChange={(e) => patch('goals', { default_type: e.target.value })}>
              <option value="days">Learning days</option><option value="minutes">Minutes</option><option value="lessons">Lessons</option>
            </select>
          </div>
          {num('goals', 'default_target', 'Target per week', 1, 600)}
        </div>
        {feedback('goals')}
      </Section>

      <Section title="Channels and categories" onSave={() => void save('channels', 'categories')} saving={saving === 'channels'}>
        <div className="field">
          <span className="field__label">Channels</span>
          <div className="engadmin__checks">
            {flag(s.channels.in_app, 'In-app notifications', (v) => patch('channels', { in_app: v }), 'ch-app')}
            {flag(s.channels.email, `Email (${data.email_provider})`, (v) => patch('channels', { email: v }), 'ch-mail')}
          </div>
        </div>
        <div className="field">
          <span className="field__label">Categories</span>
          <div className="engadmin__checks">
            {['learning', 'milestones', 'recommendations', 'innovation'].map((c) =>
              flag(s.categories[c], c[0].toUpperCase() + c.slice(1), (v) => patch('categories', { [c]: v }), `cat-${c}`))}
          </div>
        </div>
        {feedback('channels')}
      </Section>

      <Section title="Reminder schedule" onSave={() => void save('schedule')} saving={saving === 'schedule'}>
        <div className="grid-2">
          {num('schedule', 'missed_day_after_days', 'Friendly reminder after (days)', 1, 30)}
          {num('schedule', 'reengage_after_days', 'Re-engagement after (days)', 2, 60)}
          {num('schedule', 'personalised_email_after_days', 'Personalised suggestions after (days)', 3, 90)}
          {num('schedule', 'deadline_reminder_days', 'Challenge deadline reminder (days before)', 1, 14)}
        </div>
        {feedback('schedule')}
      </Section>

      <Section title="Limits" onSave={() => void save('limits')} saving={saving === 'limits'}>
        <div className="grid-2">
          {num('limits', 'max_learning_emails_per_day', 'Learning emails per day')}
          {num('limits', 'max_engagement_emails_per_week', 'Engagement emails per week')}
          {num('limits', 'max_in_app_per_day', 'In-app nudges per day')}
          {num('limits', 'conversion_window_hours', 'Conversion window (hours)', 1, 720)}
        </div>
        {feedback('limits')}
      </Section>

      <Section title="Recommendations" onSave={() => void save('recommendations')} saving={saving === 'recommendations'}>
        <div className="grid-2">
          {num('recommendations', 'min_co_learners', '"People also learned" minimum colleagues', 2, 100)}
          {num('recommendations', 'min_popular_learners', '"Popular" minimum colleagues', 2, 500)}
          {num('recommendations', 'max_sections', 'Sections shown', 1, 6)}
          {num('recommendations', 'items_per_section', 'Items per section', 1, 8)}
        </div>
        <span className="field__label">Scoring weights</span>
        <div className="grid-3">
          {Object.entries(s.recommendations.weights as Record<string, number>).map(([k, v]) => (
            <div className="field" key={k}>
              <label htmlFor={`w-${k}`}>{k[0].toUpperCase() + k.slice(1).replace(/_/g, ' ')}</label>
              <input id={`w-${k}`} type="number" step="0.1" min={0} max={10} value={v}
                     onChange={(e) => patch('recommendations', { weights: { ...s.recommendations.weights, [k]: Number(e.target.value) } })} />
            </div>
          ))}
        </div>
        {feedback('recommendations')}
      </Section>

      <Section title="AI wording and A/B tests" onSave={() => void save('ai', 'experiments')} saving={saving === 'ai'}>
        <div className="engadmin__checks engadmin__checks--stack">
          {flag(s.ai.enabled, data.ai_configured ? 'Use AI to word some messages' : 'Use AI to word some messages (not configured)',
                (v) => patch('ai', { enabled: v }), 'ai-on')}
          {flag(s.experiments.enabled, 'A/B test message wording', (v) => patch('experiments', { enabled: v }), 'ab-on')}
        </div>
        {feedback('ai')}
      </Section>
    </div>
  );
}

/* ---------------------------------------------------------------- messages -- */

function TemplateEditor({ template, onClose, onSaved }: {
  template: Template; onClose: () => void; onSaved: () => void;
}) {
  const [t, setT] = useState(template);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function save() {
    setBusy(true); setProblem(null);
    try {
      await api.put(`/engagement/admin/templates/${t.rule}`, {
        enabled: t.enabled, title: t.title, body: t.body, body_b: t.body_b || null, email_subject: t.email_subject });
      onSaved(); onClose();
    } catch (e) {
      setProblem(e instanceof ApiError ? (Object.values(e.errors)[0] || e.message) : 'Could not save.');
    } finally { setBusy(false); }
  }
  async function reset() {
    await api.del(`/engagement/admin/templates/${t.rule}`).catch(() => undefined);
    onSaved(); onClose();
  }

  return (
    <Modal title={label(t.rule)} onClose={onClose} wide>
      <div className="studioform">
        <div className="field">
          <label className="check" htmlFor="t-enabled">
            <input id="t-enabled" type="checkbox" checked={t.enabled} onChange={(e) => setT({ ...t, enabled: e.target.checked })} />
            <span className="check__box" aria-hidden="true" /><span>Send this message</span>
          </label>
        </div>
        <div className="field">
          <label htmlFor="t-title">Title</label>
          <input id="t-title" value={t.title} onChange={(e) => setT({ ...t, title: e.target.value })} />
        </div>
        <div className="field">
          <label htmlFor="t-body">Message</label>
          <textarea id="t-body" rows={3} value={t.body} onChange={(e) => setT({ ...t, body: e.target.value })} />
        </div>
        <div className="field">
          <label htmlFor="t-subject">Email subject</label>
          <input id="t-subject" value={t.email_subject} onChange={(e) => setT({ ...t, email_subject: e.target.value })} />
        </div>
        <div className="field">
          <label htmlFor="t-b">Variant B message (A/B test)</label>
          <textarea id="t-b" rows={3} value={t.body_b ?? ''} onChange={(e) => setT({ ...t, body_b: e.target.value })} />
        </div>
        {problem && <ErrorMsg text={problem} />}
        <div className="studioform__actions">
          <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void save()}>
            {busy ? 'Saving...' : 'Save message'}
          </button>
          {t.customised && <button type="button" className="btn btn--outline" onClick={() => void reset()}>Restore default</button>}
          <button type="button" className="btn btn--outline" onClick={onClose}>Cancel</button>
        </div>
      </div>
    </Modal>
  );
}

function TemplatesTab() {
  const { data, error, loading, reload } = useApi<{ templates: Template[] }>('/engagement/admin/templates');
  const [editing, setEditing] = useState<Template | null>(null);
  if (error) return <ErrorMsg text={error} />;
  if (loading || !data) return <Loading />;
  return (
    <>
      <div className="card engadmin__table">
        <table className="table">
          <thead><tr><th>Message</th><th>Wording</th><th>Status</th><th /></tr></thead>
          <tbody>
            {data.templates.map((t) => (
              <tr key={t.rule}>
                <td><span className="table__title">{label(t.rule)}</span><span className="table__sub">{t.category}</span></td>
                <td><span className="table__title">{t.title}</span><span className="table__sub">{t.body}</span></td>
                <td>
                  <span className={`status-pill status-pill--${!t.enabled ? 'slate' : t.customised ? 'sky' : 'emerald'}`}>
                    {!t.enabled ? 'Off' : t.customised ? 'Customised' : 'Default'}
                  </span>
                </td>
                <td className="table__actions">
                  <button type="button" className="icon-btn" aria-label={`Edit ${label(t.rule)}`} onClick={() => setEditing(t)}>
                    <Pencil size={15} />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {editing && <TemplateEditor template={editing} onClose={() => setEditing(null)} onSaved={reload} />}
    </>
  );
}

/* --------------------------------------------------------------- email log -- */

function DeliveriesTab() {
  const { data, error, loading } = useApi<{ items: Json[] }>('/engagement/admin/deliveries?limit=50');
  if (error) return <ErrorMsg text={error} />;
  if (loading || !data) return <Loading />;
  if (!data.items.length) return <div className="card empty"><strong>No emails yet.</strong></div>;
  const color: Record<string, string> = { sent: 'emerald', scheduled: 'sky', suppressed: 'slate', failed: 'orange' };
  return (
    <div className="card engadmin__table">
      <table className="table">
        <thead><tr><th>Message</th><th>Status</th><th>Scheduled</th><th>Sent</th><th>Reason</th></tr></thead>
        <tbody>{data.items.map((d) => (
          <tr key={d.id}>
            <td>{label(d.rule)}</td>
            <td><span className={`status-pill status-pill--${color[d.status] ?? 'slate'}`}>{d.status}</span></td>
            <td>{d.scheduled_for.replace('T', ' ')}</td><td>{d.sent_at ? d.sent_at.replace('T', ' ') : '—'}</td>
            <td className="small muted">{d.reason ?? ''}</td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

type Tab = 'analytics' | 'settings' | 'templates' | 'deliveries';

export function Engagement() {
  const [params, setParams] = useSearchParams();
  const tab = (params.get('tab') as Tab) || 'analytics';
  return (
    <>
      <PageHeader title="Engagement" />
      <Tabs tabs={[{ id: 'analytics', label: 'Analytics' }, { id: 'settings', label: 'Settings' },
                   { id: 'templates', label: 'Messages' }, { id: 'deliveries', label: 'Email log' }]}
            value={tab} onChange={(t) => setParams({ tab: t })} />
      <div className="engadmin">
        {tab === 'analytics' && <AnalyticsTab />}
        {tab === 'settings' && <SettingsTab />}
        {tab === 'templates' && <TemplatesTab />}
        {tab === 'deliveries' && <DeliveriesTab />}
      </div>
    </>
  );
}
