import { useState } from 'react';
import { Dialog, FormField, Notice } from '@/components';
import { CHECKLIST_PHASES } from '../ChecklistTab';

/*
  Adds a step (no `step`) or edits one. The phase can be chosen when adding and, with `canMove`, when editing: changing
  the phase is a move, which is offered on a draft only. Mounted only while open.
*/
export function StepDialog({ step, canMove = false, busy, error, onSave, onClose }) {
  const [title, setTitle] = useState(step?.title ?? '');
  const [instructions, setInstructions] = useState(step?.instructions ?? '');
  const [phase, setPhase] = useState(step?.phase ?? CHECKLIST_PHASES[0][0]);
  const [touched, setTouched] = useState(false);
  const missing = touched && !title.trim();

  const submit = (e) => {
    e.preventDefault();
    setTouched(true);
    if (title.trim()) onSave({ title: title.trim(), instructions: instructions.trim(), phase });
  };

  return (
    <Dialog
      open
      onClose={onClose}
      title={step ? 'Edit step' : 'Add a step'}
      actions={
        <>
          <button type="button" className="btn ghost sm" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" form="step-form" className="btn sm" disabled={busy}>
            {step ? 'Save step' : 'Add step'}
          </button>
        </>
      }
    >
      <form id="step-form" onSubmit={submit} className="stack">
        <FormField label="Title" error={missing ? 'A title is required.' : undefined}>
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
        <FormField label="Instructions">
          {(f) => (
            <textarea
              {...f.control}
              className="input textarea"
              rows={4}
              maxLength={2000}
              value={instructions}
              onChange={(e) => setInstructions(e.target.value)}
            />
          )}
        </FormField>
        {(!step || canMove) && (
          <FormField label="Phase">
            {(f) => (
              <select {...f.control} className="input" value={phase} onChange={(e) => setPhase(e.target.value)}>
                {CHECKLIST_PHASES.map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            )}
          </FormField>
        )}
        {error && <Notice tone="error">{error}</Notice>}
      </form>
    </Dialog>
  );
}
