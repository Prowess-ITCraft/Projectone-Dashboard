import { useId, useState } from 'react';
import { Card, Notice, StatusBadge } from '@/components';
import { useApi } from '@/data/api';
import { DraftChecklist } from './DraftChecklist';
import { PublishedChecklist } from './PublishedChecklist';
import { useWrite } from './useWrite';

const WORK_TYPES = [
  ['new', 'New installation'],
  ['existing', 'Existing setup'],
];
const STATES = {
  none: { label: 'No checklist', tone: 'neutral' },
  draft: { label: 'Draft', tone: 'warning' },
  published: { label: 'Published', tone: 'positive' },
};

/* Modules do not record the kind of work, so the Admin chooses it when generating */
function Generate({ projectId, name, module, why, write, state }) {
  const api = useApi();
  const id = useId();
  const [workType, setWorkType] = useState(WORK_TYPES[0][0]);

  const generate = () =>
    write(async () => {
      try {
        await api.generateChecklist(projectId, { moduleRef: module.id, moduleType: module.moduleType, workType });
      } catch (e) {
        if (e.code !== 'sop_not_found') throw e;
        const kind = WORK_TYPES.find(([value]) => value === workType)[1].toLowerCase();
        throw new Error(`No published SOP matches ${name} for the work type "${kind}", so no checklist was generated.`);
      }
    });

  return (
    <div className="ck-generate">
      <p className="note">There is no checklist yet. It starts as a draft that engineers cannot see.</p>
      <div className="action-row">
        <label htmlFor={id} className="sr-only">{`Work type for ${name}`}</label>
        <select
          id={id}
          className="input"
          value={workType}
          disabled={Boolean(why)}
          title={why ?? undefined}
          onChange={(e) => {
            state.clear();
            setWorkType(e.target.value);
          }}
        >
          {WORK_TYPES.map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
        <button type="button" className="btn sm" disabled={Boolean(why) || state.busy} title={why ?? undefined} onClick={generate}>
          Generate checklist
        </button>
      </div>
    </div>
  );
}

/* One component of the project and its checklist: none, draft or published */
export function ChecklistBlock({ projectId, name, module, checklist, steps, optional, why, lookup }) {
  const [write, state] = useWrite();
  const kind = checklist?.status ?? 'none';
  const badge = STATES[kind];
  const shared = { projectId, name, checklist, steps, optional, why, write, state, lookup };

  return (
    <section aria-label={name}>
      <Card title={name} actions={<StatusBadge tone={badge.tone}>{badge.label}</StatusBadge>}>
        {state.error && (
          <Notice
            tone="error"
            actions={
              <button type="button" className="btn ghost sm" onClick={state.clear}>
                Dismiss
              </button>
            }
          >
            {state.error}
          </Notice>
        )}
        {kind === 'none' && <Generate {...shared} module={module} />}
        {kind === 'draft' && <DraftChecklist {...shared} />}
        {kind === 'published' && <PublishedChecklist {...shared} />}
      </Card>
    </section>
  );
}
