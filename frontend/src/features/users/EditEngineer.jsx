import { useState } from 'react';
import { Dialog, FormField, Notice } from '@/components';
import { useAction } from '@/lib/useAction';
import { engineerErrors } from './engineerErrors';

/*
  Edits an engineer's name and email. A new email replaces the password and signs them out, so the dialog says so as
  soon as the email differs. `save` does the change; the dialog stays open with the reason when it is refused.
*/
export function EditEngineer({ user, save, onClose }) {
  const [form, setForm] = useState({ name: user.name, email: user.email });
  const [touched, setTouched] = useState(false);
  const [run, action] = useAction();
  const errors = engineerErrors(form);
  const newEmail = form.email.trim().toLowerCase() !== user.email;
  const set = (key) => (e) => {
    setForm({ ...form, [key]: e.target.value });
    action.clear();
  };

  const submit = async (e) => {
    e.preventDefault();
    setTouched(true);
    if (errors.name || errors.email) return;
    if (await run(() => save({ name: form.name.trim(), email: form.email.trim() }))) onClose();
  };

  return (
    <Dialog open title={`Edit ${user.name}`} onClose={onClose}>
      <form onSubmit={submit} noValidate className="stack">
        {action.error && <Notice tone="error">{action.error}</Notice>}
        <FormField label="Full name" error={touched ? errors.name : undefined}>
          {(f) => <input {...f.control} className="input" value={form.name} onChange={set('name')} data-autofocus />}
        </FormField>
        <FormField label="Email" error={touched ? errors.email : undefined}>
          {(f) => <input {...f.control} type="email" className="input" autoComplete="off" value={form.email} onChange={set('email')} />}
        </FormField>
        {newEmail && (
          <Notice tone="warning">
            Changing the email signs {user.name} out and replaces their password. The new temporary password is shown on this page once, so
            be ready to send it to them.
          </Notice>
        )}
        <div className="dialog-actions">
          <button type="button" className="btn ghost sm" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="btn sm" disabled={action.busy}>
            {newEmail ? 'Save and replace password' : 'Save'}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
