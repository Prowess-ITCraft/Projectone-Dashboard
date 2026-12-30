import { useState } from 'react';
import { StatusBadge } from '@/components';
import { formatTimestamp } from '../labels';
import { LookupPanel } from '../lookup/LookupPanel';
import { StepComments } from '../StepComments';
import { STEP_STATES } from './constants';
import { EvidenceList } from './EvidenceList';
import { AnswerList } from './StepQuestions';
import { StepInfo } from './StepInfo';
import { ReviewBadge, ReviewNote, StepHistory } from './StepReview';
import { isSkipped, StepValues } from './StepValues';

const count = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

/*
  One step of a published checklist as the Admin sees it. The evidence of a step that waits for review is open, with
  Approve and Reject right under it. Reset is only for a step that was started and not finished.
*/
export function PublishedStep({ projectId, step, number, off, title, mayReview, lookup, onEdit, onReset, onApprove, onReject, onUndo }) {
  const [opened, setOpened] = useState(null); // null until the Admin opens or closes it
  const status = isSkipped(step) ? { label: 'Skipped', tone: 'muted' } : STEP_STATES[step.state];
  const shown = opened ?? step.reviewStatus === 'waiting';
  const button = (label, onClick, className = 'btn ghost sm') => (
    <button type="button" className={className} disabled={off} title={title} aria-label={`${label} ${step.title}`} onClick={onClick}>
      {label}
    </button>
  );

  return (
    <li className="ck-step" data-state={step.state}>
      <span className="ck-num num">{number}</span>
      <StepInfo step={step}>
        <StatusBadge tone={status.tone} className="inline">
          {status.label}
        </StatusBadge>
        <ReviewBadge step={step} />
      </StepInfo>
      <div className="ck-actions">
        <button
          type="button"
          className="btn ghost sm"
          aria-expanded={shown}
          aria-label={`${shown ? 'Hide' : 'Show'} evidence and comments for ${step.title}`}
          onClick={() => setOpened(!shown)}
        >
          {count(step.evidence.length, 'file')}, {count(step.comments.length, 'comment')}
        </button>
        {button('Edit', onEdit)}
        {step.state === 'awaiting_evidence' && button('Reset', onReset)}
      </div>
      <p className="ck-progress">
        {step.progress}% done
        {step.state === 'complete' && step.completedByName
          ? `. Completed by ${step.completedByName}, ${formatTimestamp(step.completedAt)}`
          : ''}
      </p>
      {step.blockedReason && <p className="ck-progress">{step.blockedReason}</p>}
      <ReviewNote step={step} />
      <StepValues step={step} />
      <AnswerList step={step} />
      {step.lookup && <LookupPanel step={step} source={lookup} />}
      {shown && (
        <div className="ck-detail step-panels">
          <EvidenceList projectId={projectId} step={step} canDownload />
          <StepComments projectId={projectId} step={step} canAct={false} />
        </div>
      )}
      {mayReview && step.reviewStatus === 'waiting' && (
        <div className="ck-detail action-row">
          {button('Approve', onApprove, 'btn sm')}
          {button('Reject', onReject)}
        </div>
      )}
      {mayReview && step.reviewStatus === 'approved' && <div className="ck-detail action-row">{button('Undo approval', onUndo)}</div>}
      <StepHistory projectId={projectId} step={step} canDownload />
    </li>
  );
}
