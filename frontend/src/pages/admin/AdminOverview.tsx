import { Link } from 'react-router-dom';
import { ArrowRight } from 'lucide-react';
import { useApi } from '../../api/client';
import type { AdminOverviewData } from '../../api/types';
import { Avatar, ErrorMsg, Loading } from '../../components/Bits';
import { timeAgo } from '../../lib/format';
import { ActivityTable } from './ActivityTable';
import { AdminShell } from './AdminShell';

function Chart({ series }: { series: AdminOverviewData['series'] }) {
  const W = 720, H = 210, L = 34, B = 30, T = 10;
  const max = Math.max(4, ...series.flatMap((s) => [s.logins, s.actions]));
  const top = Math.ceil(max / 4) * 4;
  const slot = (W - L) / series.length;
  const bar = Math.min(16, slot / 2.6);
  const y = (v: number) => T + (H - B - T) * (1 - v / top);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="chart" role="img" aria-label="Sign-ins and actions per day for the last 14 days">
      {[0, 0.5, 1].map((f) => (
        <g key={f}><line x1={L} x2={W} y1={y(top * f)} y2={y(top * f)} stroke="#e3e3e3" />
          <text x={L - 8} y={y(top * f) + 4} textAnchor="end" fontSize="10" fill="#777">{Math.round(top * f)}</text></g>
      ))}
      {series.map((s, i) => {
        const cx = L + slot * i + slot / 2;
        const d = new Date(s.date + 'T00:00:00');
        return (
          <g key={s.date}>
            <rect x={cx - bar - 1} y={y(s.logins)} width={bar} height={H - B - y(s.logins)} fill="#222" rx="2"><title>{`${s.date}: ${s.logins} sign-ins`}</title></rect>
            <rect x={cx + 1} y={y(s.actions)} width={bar} height={H - B - y(s.actions)} fill="#e21a22" rx="2"><title>{`${s.date}: ${s.actions} actions`}</title></rect>
            {(i % 2 === 0 || i === series.length - 1) && (
              <text x={cx} y={H - 10} textAnchor="middle" fontSize="10" fill="#777">{d.getDate()} {d.toLocaleString('en-GB', { month: 'short' })}</text>
            )}
          </g>
        );
      })}
    </svg>
  );
}

export function AdminOverview() {
  const { data, error, loading } = useApi<AdminOverviewData>('/admin/overview');
  const s = data?.stats;
  const cards = s ? [
    { label: 'Active users', value: s.users_active, note: `of ${s.users_total} accounts` },
    { label: 'Signed in, last 7 days', value: s.signed_in_7d, note: `${s.never_signed_in} never signed in` },
    { label: 'Sign-ins, last 24 hours', value: s.logins_24h, note: 'All users' },
    { label: 'Failed sign-ins, last 24 hours', value: s.failed_logins_24h, note: s.failed_logins_24h ? 'Review in Activity' : 'None' },
    { label: 'Ideas submitted', value: s.ideas_submitted, note: `${s.drafts} drafts in progress` },
    { label: 'Experiments', value: s.experiments, note: 'Across all users' },
    { label: 'Learning paths completed', value: s.paths_completed, note: 'Innovation Academy' },
    { label: 'Mentor requests', value: s.mentor_requests, note: 'Across all users' },
    { label: 'Courses published', value: s.courses_published, note: 'Innovation Academy' },
    { label: 'Course enrolments', value: s.enrolments, note: 'Across all courses' },
    { label: 'Certificates issued', value: s.certificates_issued, note: 'Not revoked' },
    { label: 'Super and IT admins', value: s.admins, note: 'Super admins and IT admins' },
  ] : [];

  return (
    <AdminShell>
      {error && <ErrorMsg text={error} />}
      {loading && !data && <Loading />}
      {data && (
        <>
          <div className="grid-4 stats">
            {cards.map((c) => (
              <div key={c.label} className="card stat"><span className="small muted">{c.label}</span>
                <strong>{c.value}</strong><span className="small muted">{c.note}</span></div>
            ))}
          </div>

          <div className="grid-2 admin-split">
            <section className="card">
              <div className="section-head"><h3>Activity, last 14 days</h3>
                <span className="legend"><i className="dot dot--ink" /> Sign-ins <i className="dot dot--red" /> User actions</span></div>
              <Chart series={data.series} />
              <p className="small muted">Actions are ideas, learning, Academy, community and mentor activity. Page views are logged separately.</p>
            </section>
            <section className="card">
              <h3 className="card-title">Needs attention</h3>
              <ul className="plain-list attention">
                <li><span>Failed sign-ins in the last 24 hours</span><strong>{data.stats.failed_logins_24h}</strong></li>
                <li><span>Active users who never signed in</span><strong>{data.stats.never_signed_in}</strong></li>
                <li><span>Active users with no sign-in for 14 days</span><strong>{data.inactive_count}</strong></li>
              </ul>
              {data.inactive_users.length > 0 && (
                <>
                  <p className="small muted spaced">Longest without signing in</p>
                  <ul className="plain-list">
                    {data.inactive_users.map((u) => (
                      <li key={u.id}><Link to={`/admin/users/${u.id}`}>{u.name}</Link><span className="small muted">{timeAgo(u.last_login_at)}</span></li>
                    ))}
                  </ul>
                </>
              )}
            </section>
          </div>

          <div className="grid-2 admin-split">
            <section className="card">
              <h3 className="card-title">Most active, last 30 days</h3>
              {data.top_users.length === 0 ? <p className="muted">No activity yet.</p> : (
                <ul className="plain-list">
                  {data.top_users.map((u) => (
                    <li key={u.id}><Link to={`/admin/users/${u.id}`} className="person"><Avatar initials={u.initials} /><span>{u.name}</span></Link>
                      <strong>{u.count} actions</strong></li>
                  ))}
                </ul>
              )}
            </section>
            <section className="card">
              <h3 className="card-title">Ideas by status</h3>
              <ul className="plain-list">
                {data.ideas_by_status.map((i) => <li key={i.status}><span>{i.status}</span><strong>{i.count}</strong></li>)}
              </ul>
              <Link to="/admin/ideas" className="cta spaced">View all ideas <ArrowRight size={14} /></Link>
            </section>
          </div>

          <section className="card">
            <div className="section-head"><h3>Recent activity</h3>
              <Link to="/admin/activity" className="cta">View all activity <ArrowRight size={14} /></Link></div>
            <ActivityTable items={data.recent} />
          </section>
        </>
      )}
    </AdminShell>
  );
}
