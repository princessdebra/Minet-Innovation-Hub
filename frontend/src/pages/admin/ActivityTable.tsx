import { Link } from 'react-router-dom';
import type { ActivityItem } from '../../api/types';
import { actionLabel, fmtDateTime, timeAgo } from '../../lib/format';
import { Avatar } from '../../components/Bits';

export function ActivityTable({ items, empty = 'No activity matches these filters.' }: { items: ActivityItem[]; empty?: string }) {
  if (items.length === 0) return <p className="muted state-msg">{empty}</p>;
  return (
    <div className="tablewrap">
      <table className="table">
        <thead><tr><th>Time</th><th>Person</th><th>Action</th><th>Details</th><th>IP</th></tr></thead>
        <tbody>
          {items.map((a) => (
            <tr key={a.id}>
              <td className="nowrap"><span>{fmtDateTime(a.created_at)}</span><br /><span className="small muted">{timeAgo(a.created_at)}</span></td>
              <td>{a.user
                ? <Link to={`/admin/users/${a.user.id}`} className="person"><Avatar initials={a.user.initials} /><span>{a.user.name}</span></Link>
                : <span className="muted">{a.actor_email ?? 'Unknown'}</span>}</td>
              <td><span className={`badge badge--${a.category}`}>{actionLabel(a.action)}</span></td>
              <td>{a.summary}</td>
              <td className="muted small">{a.ip ?? ''}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
