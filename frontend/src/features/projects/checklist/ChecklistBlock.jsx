import { useId, useState } from 'react';
import { Card, Notice, SegmentedControl, StatusBadge } from '@/components';
import { useApi, useApiQuery } from '@/data/api';
import { DraftChecklist } from './DraftChecklist';
import { WORK_TYPE_EXISTING, WORK_TYPE_NEW, firstWorkType } from './workType';
import { PublishedChecklist } from './PublishedChecklist';
import { useWrite } from './useWrite';

const WORK_TYPES = [
  [WORK_TYPE_NEW, 'New installation'],
  [WORK_TYPE_EXISTING, 'Existing setup'],
];
const STATES = {
  none: { label: 'No checklist', tone: 'neutral' },
  draft: { label: 'Draft', tone: 'warning' },
  published: { label: 'Published', tone: 'positive' },
};

/* Why Yes is pre-selected: the first PI line that matched. An answer without a line gets the general reason */
function whySuggested({ matched, source, more }) {
  if (!source) return `Suggested because the PI has a line with ${matched}.`;
  const said = source.word === 'Hyper-V' ? source.word : source.snippet;
  return `Suggested because line ${source.line} says '${said}'${more ? ` and ${more} more` : ''}.`;
}

/* Modules do not record the kind of work, so the Admin chooses it when generating */
function Generate({ projectId, name, module, entryPath, why, write, state }) {
  const api = useApi();
  const id = useId();
  // a server in a restructuring project starts as an existing setup; the Admin can still choose another
  const [workType, setWorkType] = useState(firstWorkType(module, entryPath));
  const [chosen, setChosen] = useState(null); // the Admin's own Yes or No; null while they have not touched it

  const query = useApiQuery(
    async (client) => ({
      workType,
      options: await client.getDraftOptions(projectId, { moduleRef: module.id, moduleType: module.moduleType, workType }),
    }),
    [projectId, module.id, workType],
  );
  // an answer for the other work type is not an answer: generating waits, so the question is never skipped
  const asked = query.data?.workType === workType ? query.data.options : null;
  const hyperV = asked?.find((o) => o.key === 'hyper_v');
  const needed = chosen ?? hyperV?.suggested ?? false;
  const off = Boolean(why) || state.busy || !asked;

  const generate = () =>
    write(async () => {
      try {
        const options = hyperV ? { hyper_v: needed } : undefined;
        await api.generateChecklist(projectId, { moduleRef: module.id, moduleType: module.moduleType, workType, options });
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
        {hyperV && !why && (
          <span className="ck-option">
            <span aria-hidden="true">Hyper-V needed?</span>
            <SegmentedControl
              id={`${id}-hyper-v`}
              aria-label={`Hyper-V needed for ${name}?`}
              value={needed}
              options={[
                [true, 'Yes'],
                [false, 'No', 'off'],
              ]}
              onChange={setChosen}
            />
          </span>
        )}
        <button type="button" className="btn sm" disabled={off} title={why ?? undefined} onClick={generate}>
          Generate checklist
        </button>
      </div>
      {hyperV && !why && (
        <p className="note">
          Yes adds the Hyper-V role and virtual machine steps to the draft.
          {hyperV.suggested && ` ${whySuggested(hyperV)}`}
        </p>
      )}
      {!asked && query.error && (
        <Notice
          tone="error"
          actions={
            <button type="button" className="btn ghost sm" onClick={query.reload}>
              Try again
            </button>
          }
        >
          The choices for this checklist could not be loaded. {query.error.message}
        </Notice>
      )}
    </div>
  );
}

/* One component of the project and its checklist: none, draft or published */
export function ChecklistBlock({ projectId, name, module, checklist, steps, path, hidden, entryPath, why, lookup }) {
  const [write, state] = useWrite();
  const kind = checklist?.status ?? 'none';
  const badge = STATES[kind];
  const shared = { projectId, name, checklist, steps, path, hidden, why, write, state, lookup };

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
        {kind === 'none' && <Generate {...shared} module={module} entryPath={entryPath} />}
        {kind === 'draft' && <DraftChecklist {...shared} />}
        {kind === 'published' && <PublishedChecklist {...shared} />}
      </Card>
    </section>
  );
}
