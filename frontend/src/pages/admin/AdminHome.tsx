import { Navigate } from 'react-router-dom';
import { useApp } from '../../state/AppContext';

/** /admin sends each role to the first admin page it is allowed to open. */
export function AdminHome() {
  const { can } = useApp();
  if (can('idea:view_all')) return <Navigate to="/admin/overview" replace />;
  if (can('security:view')) return <Navigate to="/admin/security" replace />;
  return <Navigate to="/" replace />;
}
