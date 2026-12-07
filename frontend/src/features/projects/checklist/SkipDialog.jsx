import { useState } from 'react';
import { Dialog, FormField, Notice } from '@/components';

const MIN_REASON = 10;

/* Why an optional step is skipped. Skipping cannot be undone, which the dialog says. Mounted only while open. */
export function SkipDialog({ step, busy, error, onSkip, onClose }) {
  const [reason, setReason] = useState('');
  const [tried, setTried] = useState(false);
  const length = reason.trim().length;
  const short = length < MIN_REASON;

  const submit = (e) => {
    e.preventDefault();
    setTried(true);
    if (!short) onSkip(reason.trim());
  };

  return (
    <Dialog
      open
      onClose={onClose}
      title="Skip this step?"
      description={`"${step.title}" is marked as skipped and counts as done. You cannot undo this.`}
      actions={
        <>
          <button type="button" className="btn ghost sm" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" form="skip-step-form" className="btn sm" disabled={busy}>
            Skip step
          </button>
        </>
      }
    >
      <form id="skip-step-form" onSubmit={submit} className="stack">
        <FormField
          label="Reason for skipping"
          hint={`${length} characters, at least ${MIN_REASON} needed`}
          error={tried && short ? `Give a reason of at least ${MIN_REASON} characters.` : undefined}
        >
          {(f) => (
            <textarea
              {...f.control}
              className="input textarea"
              rows={3}
              maxLength={1000}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              data-autofocus
            />
          )}
        </FormField>
        {error && <Notice tone="error">{error}</Notice>}
      </form>
    </Dialog>
  );
}
