import { StatusBadge } from '@/components';
import { formatTimestamp } from '../labels';

/* What a step says: title, optional tag, instructions, sub-points, evidence hint and, for an engineer's extra step, who
   and why */
export function StepInfo({ step, children }) {
  const subPoints = step.settings?.subPoints ?? [];
  return (
    <div className="ck-info">
      <p className="ck-title">
        {step.title}
        {step.settings?.optional && (
          <StatusBadge tone="muted" className="inline">
            optional
          </StatusBadge>
        )}
        {children}
      </p>
      {step.instructions && <p className="ck-text">{step.instructions}</p>}
      {subPoints.length > 0 && (
        <ol className="ck-sub" aria-label={`Parts of ${step.title}`}>
          {subPoints.map((point) => (
            <li key={point}>{point}</li>
          ))}
        </ol>
      )}
      {step.evidenceHint && <p className="ck-hint">Evidence: {step.evidenceHint}</p>}
      {step.addedByName && (
        <p className="ck-added">
          Added by {step.addedByName}, {formatTimestamp(step.addedAt)}. Reason: {step.addReason}
        </p>
      )}
    </div>
  );
}
