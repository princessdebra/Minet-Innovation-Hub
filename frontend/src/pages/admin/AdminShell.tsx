import { ReactNode } from 'react';
import { NavLink } from 'react-router-dom';
import { PageHeader } from '../../components/PageHeader';
import { useApp } from '../../state/AppContext';

// Each tab shows only for roles holding its permission. The server enforces the same rules.
const TABS = [
  { to: '/admin/overview', label: 'Overview', permission: 'idea:view_all' },
  { to: '/admin/security', label: 'Security', permission: 'security:view' },
  { to: '/admin/users', label: 'Users', permission: 'user:manage' },
  { to: '/admin/levels', label: 'People & levels', permission: 'level:manage' },
  { to: '/admin/challenges', label: 'Challenges', permission: 'challenge:propose' },
  { to: '/admin/activity', label: 'Activity', permission: 'activity:view_all' },
  { to: '/admin/ideas', label: 'Ideas', permission: 'idea:view_all' },
];

export function AdminShell({ children, title = 'Admin console', subtitle = 'Monitor what people are doing and manage who can sign in.',
  back }: { children: ReactNode; title?: string; subtitle?: string; back?: { to: string; label: string } }) {
  const { can } = useApp();
  return (
    <>
      <PageHeader title={title} subtitle={subtitle} back={back} />
      <nav className="admintabs" aria-label="Admin sections">
        {TABS.filter((t) => can(t.permission)).map((t) => (
          <NavLink key={t.to} to={t.to} className={({ isActive }) => `admintab ${isActive ? 'is-active' : ''}`}>{t.label}</NavLink>
        ))}
      </nav>
      {children}
    </>
  );
}
