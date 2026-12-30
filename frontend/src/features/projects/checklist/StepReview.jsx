import { StatusBadge } from '@/components';
import { formatTimestamp } from '../labels';
import { EvidenceFiles } from './EvidenceFiles';
import { DECISIONS, REVIEW_STATES } from './review';
import { AnswerList } from './StepQuestions';

export function ReviewBadge({ step }) {
  const status = REVIEW_STATES[step.reviewStatus];
  return (
    status && (
      <StatusBadge tone={status.tone} className="inline">
        {status.label}
      </StatusBadge>
    )
  );
}

/* The decision that stands now: why the step was sent back, or who approved it. Nothing while it waits. `redo` tells
   the engineer who can do the step again what is needed. */
export function ReviewNote({ step, redo = false }) {
  const last = step.reviews.at(-1);
  if (!last || last.decision !== step.reviewStatus) return null;
  const by = `${last.decidedByName}, ${formatTimestamp(last.decidedAt)}`;
  if (last.decision === 'approved') return <p className="ck-progress">Approved by {by}</p>;
  return (
    <div className="ck-sent-back">
      <b>Reason: {last.reason}</b>
      <small>
        Sent back by {by}.{redo && ' Do this step again and add new evidence if it needs any.'}
      </small>
    </div>
  );
}

/* What happened before: every decision with its reason and the work it was about, and the files of the earlier tries */
export function StepHistory({ projectId, step, canDownload = false }) {
  const { reviews, earlierEvidence } = step;
  // a first approval is already shown on the step itself
  if (!reviews.length || (reviews.length === 1 && reviews[0].decision === 'approved')) return null;
  const tries = [...new Set(reviews.map((r) => r.attempt))];
  return (
    <details className="ck-detail ck-history">
      <summary aria-label={`History of ${step.title}`}>History</summary>
      <ol>
        {tries.map((attempt) => {
          const decisions = reviews.filter((r) => r.attempt === attempt);
          const files = earlierEvidence.filter((e) => e.attempt === attempt);
          const work = decisions.at(-1);
          return (
            <li key={attempt}>
              <b>Try {attempt}</b>
              {work.submittedAt && (
                <p>
                  {work.skipReason ? 'Skipped' : 'Completed'}
                  {work.submittedByName && ` by ${work.submittedByName}`}, {formatTimestamp(work.submittedAt)}
                  {work.skipReason && `. Reason: ${work.skipReason}`}
                </p>
              )}
              {attempt < step.attempt && (
                <>
                  {work.serverName && <p>Server name: {work.serverName}</p>}
                  <AnswerList step={{ ...step, answers: work.answers }} />
                </>
              )}
              {decisions.map((r) => (
                <p key={r.id}>
                  {DECISIONS[r.decision]} by {r.decidedByName}, {formatTimestamp(r.decidedAt)}
                  {r.reason && `. Reason: ${r.reason}`}
                </p>
              ))}
              {files.length > 0 && <EvidenceFiles projectId={projectId} items={files} canDownload={canDownload} />}
            </li>
          );
        })}
      </ol>
    </details>
  );
}
