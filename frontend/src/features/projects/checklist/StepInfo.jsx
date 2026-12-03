import { StatusBadge } from '@/components';
import { formatTimestamp } from '../labels';

/* What a step says: title, optional tag, instructions, evidence hint and, for an engineer's extra step, who and why */
export function StepInfo({ step, optional, children }) {
  return (
    <div className="ck-info">
      <p className="ck-title">
        {step.title}
        {optional && (
          <StatusBadge tone="muted" className="inline">
            optional
          </StatusBadge>
        )}
        {children}
      </p>
      {step.instructions && <p className="ck-text">{step.instructions}</p>}
      {step.evidenceHint && <p className="ck-hint">Evidence: {step.evidenceHint}</p>}
      {step.addedByName && (
        <p className="ck-added">
          Added by {step.addedByName}, {formatTimestamp(step.addedAt)}. Reason: {step.addReason}
        </p>
      )}
    </div>
  );
}
