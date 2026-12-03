import { useState } from 'react';
import { Dialog, FormField, Notice } from '@/components';

const MIN_REASON = 10;
const START = 'start';

/* The places a new step can take: after the last completed step or later, never before a completed one */
function placesIn(steps) {
  const lastDone = steps.reduce((found, s, i) => (s.state === 'complete' ? i : found), -1);
  const after = steps.map((s, i) => ({ value: s.id, label: `After step ${i + 1}: ${s.title}` })).slice(Math.max(lastDone, 0));
  return lastDone < 0 ? [{ value: START, label: 'At the very start' }, ...after] : after;
}

/* An engineer's extra step: the component (asked only when there are several), a title, instructions, why it is needed
   and where it goes. Mounted only while open. */
export function AddStepDialog({ blocks, busy, error, onSave, onClose }) {
  const [checklistId, setChecklistId] = useState(blocks[0].checklist.id);
  const block = blocks.find((b) => b.checklist.id === checklistId) ?? blocks[0];
  const places = placesIn(block.steps);
  const [title, setTitle] = useState('');
  const [instructions, setInstructions] = useState('');
  const [reason, setReason] = useState('');
  const [picked, setPicked] = useState(null); // null: at the end
  const after = places.some((p) => p.value === picked) ? picked : (places.at(-1)?.value ?? START);
  const [tried, setTried] = useState(false);
  const length = reason.trim().length;
  const shortReason = length < MIN_REASON;

  const submit = (e) => {
    e.preventDefault();
    setTried(true);
    if (!title.trim() || shortReason) return;
    onSave(block.checklist.id, {
      title: title.trim(),
      instructions: instructions.trim(),
      reason: reason.trim(),
      afterStepId: after === START ? null : after,
    });
  };

  return (
    <Dialog
      open
      onClose={onClose}
      title="Add a step"
      actions={
        <>
          <button type="button" className="btn ghost sm" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" form="add-step-form" className="btn sm" disabled={busy}>
            Add step
          </button>
        </>
      }
    >
      <form id="add-step-form" onSubmit={submit} className="stack">
        {blocks.length > 1 && (
          <FormField label="Component">
            {(f) => (
              <select
                {...f.control}
                className="input"
                value={block.checklist.id}
                onChange={(e) => {
                  setChecklistId(e.target.value);
                  setPicked(null);
                }}
              >
                {blocks.map((b) => (
                  <option key={b.checklist.id} value={b.checklist.id}>
                    {b.name}
                  </option>
                ))}
              </select>
            )}
          </FormField>
        )}
        <FormField label="Title" error={tried && !title.trim() ? 'A title is required.' : undefined}>
          {(f) => (
            <input
              {...f.control}
              className="input"
              maxLength={300}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              data-autofocus
            />
          )}
        </FormField>
        <FormField label="Instructions (optional)">
          {(f) => (
            <textarea
              {...f.control}
              className="input textarea"
              rows={3}
              maxLength={2000}
              value={instructions}
              onChange={(e) => setInstructions(e.target.value)}
            />
          )}
        </FormField>
        <FormField
          label="Reason"
          hint={`${length} characters, at least ${MIN_REASON} needed`}
          error={tried && shortReason ? `Give a reason of at least ${MIN_REASON} characters.` : undefined}
        >
          {(f) => (
            <textarea
              {...f.control}
              className="input textarea"
              rows={2}
              maxLength={1000}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
          )}
        </FormField>
        <FormField label="Place it after">
          {(f) => (
            <select {...f.control} className="input" value={after} onChange={(e) => setPicked(e.target.value)}>
              {places.map((p) => (
                <option key={p.value} value={p.value}>
                  {p.label}
                </option>
              ))}
            </select>
          )}
        </FormField>
        {error && <Notice tone="error">{error}</Notice>}
      </form>
    </Dialog>
  );
}
