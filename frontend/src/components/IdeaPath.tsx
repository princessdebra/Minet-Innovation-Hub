import { Check } from 'lucide-react';
import type { IdeaHistoryItem } from '../api/types';
import { fmtDate } from '../lib/format';

/** "Source" is the submission step; show it the way people think of it. */
export const stageLabel = (name: string) => (name === 'Source' ? 'Submitted' : name);

/** The path an idea follows: Submitted, Validate, Incubate, Build, Pilot, Launch, Scale. */
export function IdeaPathTrack({ stages, current, returned = false, done = false, variant = 'light' }:
  { stages: string[]; current: string; returned?: boolean; done?: boolean; variant?: 'light' | 'dark' }) {
  const at = stages.indexOf(current);
  return (
    <ol className={`ideapath ideapath--${variant}`} aria-label={`Current stage: ${stageLabel(current)}`}>
      {stages.map((s, i) => {
        const state = done || i < at ? 'is-done' : i === at ? (returned ? 'is-returned' : 'is-current') : '';
        return (
          <li key={s} className={state} aria-current={i === at ? 'step' : undefined}>
            {state === 'is-done' && <Check size={12} strokeWidth={3} />}{stageLabel(s)}
          </li>
        );
      })}
    </ol>
  );
}

const VERB: Record<IdeaHistoryItem['action'], (h: IdeaHistoryItem) => string> = {
  submitted: () => 'Submitted',
  resubmitted: () => 'Updated and resubmitted',
  advanced: (h) => `Moved to ${h.to_stage ? stageLabel(h.to_stage) : 'the next stage'}`,
  returned: (h) => `Returned to the owner at ${h.from_stage ? stageLabel(h.from_stage) : 'this stage'}`,
  completed: () => 'Completed',
  archived: () => 'Archived',
  restored: () => 'Restored from the archive and sent back to the owner',
};

export function IdeaHistory({ items }: { items: IdeaHistoryItem[] }) {
  if (!items.length) return <p className="small muted">No activity yet.</p>;
  return (
    <ol className="ideahistory">
      {[...items].reverse().map((h) => (
        <li key={h.id} className={h.action === 'returned' ? 'is-returned' : ''}>
          <strong>{VERB[h.action](h)}</strong>
          <span className="small muted"> · {h.by ?? 'Owner'}{h.at ? ` · ${fmtDate(h.at)}` : ''}</span>
          {h.note && <p className="small">{h.note}</p>}
        </li>
      ))}
    </ol>
  );
}
