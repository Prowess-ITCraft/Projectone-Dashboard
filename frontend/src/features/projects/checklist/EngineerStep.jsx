import { useState } from 'react';
import { CheckCircleIcon, LockIcon } from '@phosphor-icons/react';
import { StatusBadge } from '@/components';
import { missingAnswers } from '@/domain/stepFields';
import { formatTimestamp } from '../labels';
import { LookupPanel } from '../lookup/LookupPanel';
import { StepComments } from '../StepComments';
import { STEP_STATES } from './constants';
import { EvidenceList } from './EvidenceList';
import { EvidenceUpload } from './EvidenceUpload';
import { ServerName, unsavedName, usedName } from './ServerName';
import { AnswerList, StepQuestions, unsavedAnswers } from './StepQuestions';
import { StepInfo } from './StepInfo';
import { ReviewBadge, ReviewNote, StepHistory } from './StepReview';
import { isSkipped, StepValues } from './StepValues';

const count = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

/*
  One step as an engineer sees it. The current step is highlighted and open, and so is one that was sent back; a later
  one is locked with the reason.
  Write controls appear only for what the engineer may do now (`may`); `own` carries the move and delete controls of a
  step he added himself.
*/
export function EngineerStep({ projectId, step, number, current, lockedText, limits, may, own, busy, actions, drag, lookup }) {
  const [opened, setOpened] = useState(null);
  const [draftName, setDraftName] = useState(null); // what is typed in the server name box
  const [draftAnswers, setDraftAnswers] = useState({}); // what is typed in the questions, since the last save
  const complete = step.state === 'complete';
  const awaiting = step.state === 'awaiting_evidence';
  const locked = !complete && step.locked;
  const active = !complete && !locked;
  const skipped = isSkipped(step);
  const status = skipped ? { label: 'Skipped', tone: 'muted' } : STEP_STATES[step.state];
  const sentBack = step.reviewStatus === 'sent_back';
  const shown = opened ?? (current || sentBack);
  const hasDetail = !locked || step.evidence.length > 0 || step.comments.length > 0;
  const slots = step.settings?.evidenceSlots ?? [];
  const missing = slots.filter((slot) => !step.evidence.some((e) => e.slot === slot.key));
  const asksName = Boolean(step.settings?.asksServerName);
  const namable = may.complete && active && asksName;
  const fields = step.settings?.fields ?? [];
  const answerable = may.complete && active && fields.length > 0;
  const unanswered = fields.length ? missingAnswers(fields, step.answers ?? {}) : [];
  // what still stands between the engineer and Complete
  const needs = [
    asksName && !usedName(step) && 'Save a server name to complete this step.',
    namable && unsavedName(step, draftName) && 'Save the name you typed before completing this step.',
    answerable && unsavedAnswers(step, draftAnswers) && 'Save your answers before completing this step.',
    answerable && unanswered.length > 0 && `Answer: ${unanswered.join('; ')}.`,
    missing.length > 0 && `Add a file for: ${missing.map((slot) => slot.label).join('; ')}.`,
    !slots.length && step.evidenceRequired !== false && !step.evidence.length && 'Add at least one evidence file to complete this step.',
  ].filter(Boolean);
  const upload = (slot) => <EvidenceUpload step={step} slot={slot} limits={limits} busy={busy} onAdd={actions.addEvidence} />;
  const button = (label, onClick, disabled = false) => (
    <button type="button" className="btn ghost sm" disabled={busy || disabled} aria-label={`${label} ${step.title}`} onClick={onClick}>
      {label}
    </button>
  );

  return (
    <li
      className={`ck-step${current ? ' current' : ''}${sentBack ? ' sent-back' : ''}${locked ? ' locked' : ''}${drag?.dragging ? ' dragging' : ''}`}
      data-state={step.state}
      aria-current={current ? 'step' : undefined}
      {...drag?.props}
    >
      <span className="ck-num num">{number}</span>
      <StepInfo step={step}>
        <StatusBadge tone={status.tone} className="inline">
          {status.label}
        </StatusBadge>
        <ReviewBadge step={step} />
        {current && (
          <StatusBadge tone="warning" className="inline">
            Current step
          </StatusBadge>
        )}
      </StepInfo>
      <div className="ck-actions">
        {own && (
          <>
            {button('Move up', own.up, !own.up)}
            {button('Move down', own.down, !own.down)}
            {own.remove && button('Delete', own.remove)}
          </>
        )}
        {hasDetail && (
          <button
            type="button"
            className="btn ghost sm"
            aria-expanded={shown}
            aria-label={`${shown ? 'Hide' : 'Show'} evidence and comments for ${step.title}`}
            onClick={() => setOpened(!shown)}
          >
            {count(step.evidence.length, 'file')}, {count(step.comments.length, 'comment')}
          </button>
        )}
      </div>

      <ReviewNote step={step} redo={may.complete} />
      <StepValues step={step} nameShown={!namable} />
      {complete && !skipped && (
        <p className="ck-progress">
          <CheckCircleIcon className="step-check" weight="fill" size={16} aria-hidden="true" />{' '}
          {step.completedByName ? `Completed by ${step.completedByName}, ${formatTimestamp(step.completedAt)}` : 'Completed'}
        </p>
      )}
      {locked && (
        <p className="ck-progress">
          <LockIcon size={15} aria-hidden="true" /> {step.blockedReason ?? lockedText}
        </p>
      )}

      {answerable ? (
        <StepQuestions
          step={step}
          draft={draftAnswers}
          onDraft={setDraftAnswers}
          busy={busy}
          onSave={async (answers) => (await actions.saveAnswers(answers)) && setDraftAnswers({})}
        />
      ) : (
        <AnswerList step={step} />
      )}
      {step.lookup && <LookupPanel step={step} source={lookup} />}
      {namable && <ServerName step={step} draft={draftName} onDraft={setDraftName} busy={busy} onSave={actions.saveName} />}

      {shown && hasDetail && (
        <div className="ck-detail step-panels">
          <div>
            <EvidenceList
              projectId={projectId}
              step={step}
              busy={busy}
              onRemove={may.upload && awaiting && !locked ? actions.removeEvidence : undefined}
              addTo={may.upload && active ? upload : undefined}
            />
            {may.upload && active && !slots.length && upload()}
          </div>
          <StepComments projectId={projectId} step={step} canAct={may.comment && !locked} onAdd={actions.addComment} />
        </div>
      )}

      {may.complete && active && (
        <div className="ck-detail action-row">
          <button type="button" className="btn sm" disabled={busy || needs.length > 0} onClick={actions.complete}>
            Complete
          </button>
          {step.settings?.canSkip && !awaiting && (
            <button type="button" className="btn ghost sm" disabled={busy} onClick={actions.skip}>
              Skip
            </button>
          )}
          {awaiting && (
            <button type="button" className="btn ghost sm" disabled={busy} onClick={actions.undo}>
              Set back to not started
            </button>
          )}
          {needs.map((text) => (
            <small key={text}>{text}</small>
          ))}
        </div>
      )}
      <StepHistory projectId={projectId} step={step} />
    </li>
  );
}
