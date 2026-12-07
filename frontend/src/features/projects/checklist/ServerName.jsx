import { FormField } from '@/components';

const MAX = 100;

/* The name in use when nothing is typed: the saved one, else the suggestion */
export const usedName = (step) => step.serverName ?? step.settings?.serverNameSuggestion ?? '';

/* True while the box holds a change that is not saved */
export const unsavedName = (step, draft) => draft !== null && draft.trim() !== usedName(step);

/*
  The name box of a step that stores a server name. The suggestion is used automatically unless the engineer changes it
  and saves. `draft` is null until something is typed, so a refresh never overwrites what is being typed.
*/
export function ServerName({ step, draft, onDraft, busy, onSave }) {
  const value = draft ?? usedName(step);
  const name = value.trim();
  const changed = unsavedName(step, draft);
  const problem = !changed
    ? undefined
    : !name
      ? 'Give the server a name.'
      : name.length > MAX
        ? `Use at most ${MAX} characters.`
        : undefined;
  const hint = changed
    ? 'Not saved yet. Save to use this name.'
    : step.serverName
      ? 'Saved.'
      : step.settings.serverNameSuggestion
        ? 'This suggested name is used automatically unless you change it and save.'
        : 'This project has no customer name. Type a server name and save it.';

  const submit = async (e) => {
    e.preventDefault();
    if (changed && !problem && (await onSave(name))) onDraft(null);
  };

  return (
    <form className="ck-detail ck-name" onSubmit={submit}>
      <FormField label="Server name" error={problem} hint={hint}>
        {(f) => <input {...f.control} className="input" value={value} onChange={(e) => onDraft(e.target.value)} />}
      </FormField>
      <button type="submit" className="btn ghost sm" disabled={busy || !changed || Boolean(problem)}>
        Save name
      </button>
    </form>
  );
}
