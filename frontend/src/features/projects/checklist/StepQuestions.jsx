import { useId } from 'react';
import { FormField, SegmentedControl } from '@/components';
import { cleanAnswers, describeAnswer, sameAnswers } from '@/domain/stepFields';

/* The saved answers of a step, read only */
export function AnswerList({ step }) {
  const fields = step.settings?.fields ?? [];
  if (!fields.length) return null;
  const answered = fields.filter((f) => f.key in step.answers);
  if (!answered.length) return null;
  return (
    <dl className="ck-answers">
      {answered.map((f) => (
        <div key={f.key}>
          <dt>{f.label}</dt>
          <dd>{describeAnswer(f, step.answers[f.key])}</dd>
        </div>
      ))}
    </dl>
  );
}

/* What is shown in the form for a question: the typed value, else the saved one */
export const valueOf = (draft, step, field) => (field.key in draft ? draft[field.key] : (step.answers[field.key] ?? null));

/* True while the form holds a change that is not saved */
export const unsavedAnswers = (step, draft) => {
  const fields = step.settings?.fields ?? [];
  const shown = Object.fromEntries(fields.map((f) => [f.key, valueOf(draft, step, f)]));
  return !sameAnswers(cleanAnswers(fields, shown), step.answers);
};

/*
  The questions of a step an engineer answers. `draft` holds only what has been typed since the last save, so a refresh
  never overwrites it. Saving replaces the saved answers; the step cannot be completed with a change unsaved.
*/
export function StepQuestions({ step, draft, onDraft, busy, onSave }) {
  const base = useId();
  const fields = step.settings.fields;
  const set = (key, value) => onDraft({ ...draft, [key]: value });
  const changed = unsavedAnswers(step, draft);
  const submit = (e) => {
    e.preventDefault();
    const shown = Object.fromEntries(fields.map((f) => [f.key, valueOf(draft, step, f)]));
    if (changed) onSave(cleanAnswers(fields, shown));
  };

  return (
    <form className="ck-detail ck-questions" onSubmit={submit} aria-label={`Questions for ${step.title}`}>
      {fields.map((f) => {
        const value = valueOf(draft, step, f);
        return (
          <FormField key={f.key} label={f.label} group={f.type === 'yesno'}>
            {(c) => {
              if (f.type === 'yesno')
                return (
                  <SegmentedControl
                    id={`${base}-${f.key}`}
                    aria-label={f.label}
                    value={value}
                    options={[
                      [true, 'Yes'],
                      [false, 'No', 'off'],
                    ]}
                    onChange={(v) => set(f.key, v)}
                  />
                );
              if (f.type === 'checkbox')
                return (
                  <label className="ck-check">
                    <input type="checkbox" checked={value === true} onChange={(e) => set(f.key, e.target.checked)} />
                    <span>Yes</span>
                  </label>
                );
              if (f.type === 'number')
                return (
                  <input
                    {...c.control}
                    className="input"
                    type="number"
                    min="0"
                    step="1"
                    inputMode="numeric"
                    value={value ?? ''}
                    onChange={(e) => set(f.key, e.target.value)}
                  />
                );
              return (
                <textarea {...c.control} className="input" rows={2} value={value ?? ''} onChange={(e) => set(f.key, e.target.value)} />
              );
            }}
          </FormField>
        );
      })}
      <div className="action-row">
        <button type="submit" className="btn ghost sm" disabled={busy || !changed}>
          Save answers
        </button>
        <small>{changed ? 'Not saved yet. Save to use these answers.' : Object.keys(step.answers).length ? 'Saved.' : ''}</small>
      </div>
    </form>
  );
}
