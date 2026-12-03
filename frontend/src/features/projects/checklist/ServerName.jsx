import { useState } from 'react';
import { FormField } from '@/components';

const MAX = 100;

/* The name box of a step that asks for a server name. Until something is typed it shows the saved name, or else the
   suggestion, so a refresh never overwrites what is being typed. */
export function ServerName({ step, busy, onSave }) {
  const [draft, setDraft] = useState(null);
  const value = draft ?? step.serverName ?? step.settings.serverNameSuggestion;
  const name = value.trim();
  const problem = !name ? 'Give the server a name.' : name.length > MAX ? `Use at most ${MAX} characters.` : undefined;
  const saved = step.serverName === name;

  const submit = async (e) => {
    e.preventDefault();
    if (!problem && (await onSave(name))) setDraft(null);
  };

  return (
    <form className="ck-detail ck-name" onSubmit={submit}>
      <FormField label="Server name" error={problem} hint={saved ? 'Saved.' : 'Not saved yet. Change it if needed, then save.'}>
        {(f) => <input {...f.control} className="input" value={value} onChange={(e) => setDraft(e.target.value)} />}
      </FormField>
      <button type="submit" className="btn ghost sm" disabled={busy || Boolean(problem) || saved}>
        Save name
      </button>
    </form>
  );
}
