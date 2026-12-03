import { useState } from 'react';
import { Dialog, FormField, Notice } from '@/components';
import { useActor } from '@/app/actor';
import { useApi } from '@/data/api';
import { can } from '@/domain/permissions';
import { lockedByStatus } from '@/domain/projects';
import { useWrite } from './checklist/useWrite';

/*
  Hands the project over from one of its engineers to another active engineer. The dialog is the confirmation: it says
  what happens to the previous engineer before anything is changed.
*/
export function ReassignEngineer({ project, assigned = [], engineers = [] }) {
  const api = useApi();
  const { actor } = useActor();
  const [write, { busy, error, clear }] = useWrite();
  const [open, setOpen] = useState(false);
  const [fromId, setFromId] = useState('');
  const [toId, setToId] = useState('');
  const [saved, setSaved] = useState('');

  if (!can(actor, 'assign_engineers')) return null;

  const others = engineers.filter((e) => !assigned.some((a) => a.engineerId === e.id));
  const why = lockedByStatus(project) ?? (assigned.length ? null : 'Assign an engineer first.');
  const from = assigned.find((a) => a.engineerId === fromId);
  const to = others.find((e) => e.id === toId);

  const show = () => {
    clear();
    setSaved('');
    setFromId(assigned.length === 1 ? assigned[0].engineerId : '');
    setToId('');
    setOpen(true);
  };
  const confirm = async () => {
    const result = await write(() => api.reassignProject(project.id, from.engineerId, to.id));
    if (result === 'failed') return;
    if (result === 'ok') setSaved(`${project.number} was handed over from ${from.name} to ${to.name}.`);
    setOpen(false);
  };

  return (
    <>
      <button type="button" className="btn ghost sm" disabled={Boolean(why)} title={why ?? undefined} onClick={show}>
        Reassign engineer
      </button>
      {saved && <Notice>{saved}</Notice>}
      {error && !open && <Notice tone="error">{error}</Notice>}
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        role="alertdialog"
        title={`Reassign ${project.number}`}
        description="The previous engineer keeps view-only access until the project is closed or cancelled. Work already done stays on the project."
        actions={
          <>
            <button type="button" className="btn ghost sm" onClick={() => setOpen(false)}>
              Cancel
            </button>
            <button type="button" className="btn sm" disabled={busy || !from || !to} onClick={confirm}>
              Confirm reassignment
            </button>
          </>
        }
      >
        <div className="stack">
          <FormField label="Hand over from">
            {(f) => (
              <select {...f.control} className="input" value={fromId} onChange={(e) => setFromId(e.target.value)}>
                <option value="">Choose an engineer</option>
                {assigned.map((a) => (
                  <option key={a.engineerId} value={a.engineerId}>
                    {a.name}
                  </option>
                ))}
              </select>
            )}
          </FormField>
          <FormField label="New engineer">
            {(f) => (
              <select {...f.control} className="input" value={toId} onChange={(e) => setToId(e.target.value)}>
                <option value="">Choose an engineer</option>
                {others.map((e) => (
                  <option key={e.id} value={e.id}>
                    {e.name}
                  </option>
                ))}
              </select>
            )}
          </FormField>
          {!others.length && <p className="note">Every active engineer is already on this project.</p>}
          {error && <Notice tone="error">{error}</Notice>}
        </div>
      </Dialog>
    </>
  );
}
