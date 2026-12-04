import { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { useApp } from '../state/AppContext';
import { PageHeader } from './PageHeader';

/** Hides a page from people without the permission. The API enforces the same rule. */
export function RequirePermission({ permission, children }: { permission: string; children: ReactNode }) {
  const { can } = useApp();
  if (can(permission)) return <>{children}</>;
  return (
    <>
      <PageHeader title="You don't have access to this page" />
      <section className="card">
        <p>Your role does not include this area. If you need it, ask your administrator.</p>
        <p><Link to="/" className="linkbtn">Back to Home</Link></p>
      </section>
    </>
  );
}
