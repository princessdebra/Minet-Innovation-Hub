import { useEffect, useState } from 'react';
import { Archive, ArchiveRestore, ArrowRight, CornerUpLeft, X } from 'lucide-react';
import type { AdminIdeaDetail } from '../api/types';
import { useApp } from '../state/AppContext';
import { ErrorMsg, StatusPill } from './Bits';
import { IdeaHistory, IdeaPathTrack, stageLabel } from './IdeaPath';
import { fmtDate } from '../lib/format';

interface Props {
  idea: AdminIdeaDetail;
  note: string; setNote: (v: string) => void;
  acting: boolean; error: string | null;
  onAct: (action: 'advance' | 'return' | 'complete' | 'archive' | 'restore') => void;
  onClose: () => void;
}

const Block = ({ label, text }: { label: string; text: string | null }) => (
  <section className="irm__block">
    <h4>{label}</h4>
    <p className={text ? '' : 'muted'}>{text || 'Not provided'}</p>
  </section>
);

export function IdeaReviewModal({ idea, note, setNote, acting, error, onAct, onClose }: Props) {
  const { can, reference } = useApp();
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const last = idea.pipeline[idea.pipeline.length - 1];
  const next = idea.pipeline[idea.pipeline.indexOf(idea.stage) + 1];
  const canReview = can('idea:review') && ['Submitted', 'In review'].includes(idea.status);
  const stageInfo = (name: string) => reference.idea_stages.find((s) => s.name === name)?.description;
  const returned = idea.status === 'Needs clarification';
  const canManage = can('idea:review');
  const noteOk = note.trim().length >= 10;
  const [hint, setHint] = useState(false);
  useEffect(() => setHint(false), [idea.id, idea.status, note]);

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="irm" role="dialog" aria-modal="true" aria-label={idea.title} onClick={(e) => e.stopPropagation()}>
        <header className="irm__head">
          <button className="irm__close" onClick={onClose} aria-label="Close"><X size={18} /></button>
          <span className="irm__eyebrow">{idea.reference_id ?? 'Draft'} · Idea review</span>
          <h3>{idea.title}</h3>
          <p className="irm__owner">
            Submitted by <strong>{idea.owner}</strong> ({idea.owner_email})
            {idea.submitted_at && <> on {fmtDate(idea.submitted_at)}</>}
            <StatusPill status={idea.status} />
          </p>
          <IdeaPathTrack stages={idea.pipeline} current={idea.stage} returned={returned}
                         done={idea.status === 'Completed'} variant="dark" />
        </header>

        <div className="irm__body">
          <div className="irm__main">
            {idea.feedback && (
              <div className="ideanote" role="status">
                <strong>With the owner since the return at {idea.feedback.stage ? stageLabel(idea.feedback.stage) : 'this stage'}</strong>
                <p>{idea.feedback.note}</p>
              </div>
            )}
            <div className="irm__card">
              <Block label="Problem or opportunity" text={idea.problem} />
              <Block label="Proposed solution" text={idea.solution} />
              <Block label="Expected value" text={idea.expected_value} />
              <Block label="Supporting evidence" text={idea.evidence} />
            </div>
            <div className="irm__facts">
              <div><span>Horizon</span><strong>{idea.horizon ?? 'Not set'}</strong></div>
              <div><span>Innovation types</span>
                <strong>{idea.types.length ? idea.types.join(' / ') : 'None'}</strong></div>
              <div><span>Collaborators</span><strong>{idea.collaborators || 'None'}</strong></div>
              <div><span>Linked challenge</span><strong>{idea.challenge?.title ?? 'None'}</strong></div>
            </div>
          </div>

          <aside className="irm__side">
            <section className="irm__panel">
              <h4>Review</h4>
              <p className="irm__stage"><span className="irm__dot" />Now at <strong>{stageLabel(idea.stage)}</strong></p>
              {stageInfo(idea.stage) && <p className="small muted">{stageInfo(idea.stage)}</p>}
              {canReview ? (
                <>
                  <label htmlFor="review-note" className="irm__label">Note for the owner</label>
                  <textarea id="review-note" value={note} onChange={(e) => setNote(e.target.value)} rows={4}
                            placeholder="Say what needs to change to send it back (required). Optional when moving on." />
                  <p className={`small ${hint ? 'irm__hint' : 'muted'}`}>
                    {hint ? 'To send it back, tell the owner what to change (at least 10 characters).'
                      : `To send it back, a note is required. ${note.trim().length}/10`}
                  </p>
                  {error && <ErrorMsg text={error} />}
                  <div className="irm__actions">
                    {idea.stage === last
                      ? <button className="btn btn--primary btn--block" disabled={acting} onClick={() => onAct('complete')}>
                          Mark complete</button>
                      : <button className="btn btn--primary btn--block" disabled={acting} onClick={() => onAct('advance')}>
                          Move to {stageLabel(next)} <ArrowRight size={14} /></button>}
                    <button className="btn btn--outline btn--block" disabled={acting}
                            onClick={() => (noteOk ? onAct('return') : setHint(true))}>
                      <CornerUpLeft size={14} /> Send back to owner</button>
                  </div>
                  <p className="small muted">The owner is notified either way, by email as well when you send it back.</p>
                </>
              ) : canManage && (returned || idea.status === 'Archived') ? (
                <>
                  <p className="small muted">
                    {returned ? 'This idea is with its owner. It returns here when they resubmit. If they will not update it, archive it.'
                      : 'This idea is archived. Restoring it sends it back to the owner to update.'}
                  </p>
                  <label htmlFor="review-note" className="irm__label">
                    {returned ? 'Reason for archiving (optional)' : 'Note for the owner (optional)'}</label>
                  <textarea id="review-note" value={note} onChange={(e) => setNote(e.target.value)} rows={3} />
                  {error && <ErrorMsg text={error} />}
                  <div className="irm__actions">
                    {returned
                      ? <button className="btn btn--outline btn--block" disabled={acting} onClick={() => onAct('archive')}>
                          <Archive size={14} /> Archive idea</button>
                      : <button className="btn btn--primary btn--block" disabled={acting} onClick={() => onAct('restore')}>
                          <ArchiveRestore size={14} /> Restore and send back</button>}
                  </div>
                </>
              ) : (
                <p className="small muted">
                  {returned ? 'This idea is with its owner. It returns here when they resubmit.'
                    : idea.status === 'Completed' ? 'This idea has been through every stage.'
                    : idea.status === 'Draft' ? 'Drafts are not reviewed until the owner submits them.'
                    : 'You do not have permission to review ideas.'}
                </p>
              )}
            </section>
            <section className="irm__panel">
              <h4>Activity</h4>
              <IdeaHistory items={idea.history} />
            </section>
          </aside>
        </div>
      </div>
    </div>
  );
}
