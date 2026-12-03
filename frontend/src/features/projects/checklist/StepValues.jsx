import { formatTimestamp } from '../labels';

export const isSkipped = (step) => step.skippedAt != null;

/* What was entered on a step, read only: the server name, and who skipped it, when and why. `nameShown` is false where
   the name box itself is on screen. */
export function StepValues({ step, nameShown = true }) {
  return (
    <>
      {nameShown && step.settings?.asksServerName && (
        <p className="ck-progress">Server name: {step.serverName ? <b>{step.serverName}</b> : 'not saved yet'}</p>
      )}
      {isSkipped(step) && (
        <p className="ck-progress">
          Skipped by {step.skippedByName}, {formatTimestamp(step.skippedAt)}. Reason: {step.skipReason}
        </p>
      )}
    </>
  );
}
