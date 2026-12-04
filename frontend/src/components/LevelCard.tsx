import { useApi } from '../api/client';
import type { MyLevel } from '../api/types';
import { fmtDate } from '../lib/format';

/** Where the signed-in person stands on the four Academy levels, and how they got there. */
export function LevelCard() {
  const { data } = useApi<MyLevel>('/levels/me');
  if (!data) return null;
  const at = data.levels.indexOf(data.level);
  return (
    <section className="card levelcard" aria-label="Your level">
      <div className="levelcard__head">
        <h3 className="card-title">Your level: {data.level}</h3>
        <span className="small muted">{data.next_level ? `Next: ${data.next_level}` : 'You are at the top level'}</span>
      </div>
      <ol className="levelcard__steps">
        {data.levels.map((l, i) => (
          <li key={l} className={i < at ? 'is-done' : i === at ? 'is-now' : ''} aria-current={i === at ? 'step' : undefined}>{l}</li>
        ))}
      </ol>
      <p className="small muted">
        {data.history[0]
          ? `Moved up to ${data.history[0].to} on ${fmtDate(data.history[0].time)}: ${data.history[0].reason}`
          : 'An Innovation admin moves you up a level when you are ready. Completing courses is a good way to show it.'}
      </p>
    </section>
  );
}
