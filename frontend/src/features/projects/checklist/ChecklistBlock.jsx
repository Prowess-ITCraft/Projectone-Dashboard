import { useId, useState } from 'react';
import { Card, Notice, SegmentedControl, StatusBadge } from '@/components';
import { useApi, useApiQuery } from '@/data/api';
import { DraftChecklist } from './DraftChecklist';
import { WORK_TYPE_EXISTING, WORK_TYPE_NEW } from './workType';
import { PublishedChecklist } from './PublishedChecklist';
import { reviewOf } from './review';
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

/* The question of an option: its own, or Hyper-V's, which the server does not send */
const questionOf = (option) => option.label ?? 'Hyper-V needed?';

export const NOT_AVAILABLE = 'Reconfiguration steps for this module are not available yet';
export const NOT_AVAILABLE_BRAND = 'Checklist steps for this brand are not available yet';

/* Why Existing setup is pre-selected: the first of this module's PI lines that says so */
function whyExisting({ source, more }) {
  const because = source ? `, because line ${source.line} says '${source.snippet}'${more ? ` and ${more} more` : ''}` : '';
  return `Suggested: Existing setup${because}.`;
}

/* The work type starts on what this module's own PI lines suggest; the Admin can choose the other one */
function Generate({ projectId, name, module, why, write, state }) {
  const api = useApi();
  const id = useId();
  const [picked, setWorkType] = useState(null); // the Admin's own choice; null while they have not touched it
  const [chosen, setChosen] = useState({}); // the Admin's own Yes or No for each option they have touched

  const query = useApiQuery(
    async (client) => ({
      picked,
      answer: await client.getDraftOptions(projectId, {
        moduleRef: module.id,
        moduleType: module.moduleType,
        workType: picked ?? undefined,
      }),
    }),
    [projectId, module.id, picked],
  );
  // an answer for the other work type is not an answer: generating waits, so the question is never skipped
  const asked = query.data && query.data.picked === picked ? query.data.answer : null;
  const suggestion = query.data?.answer.suggestion;
  const workType = picked ?? asked?.workType ?? WORK_TYPE_NEW;
  const unavailable = asked?.available === false;
  const options = asked?.options ?? [];
  const needed = (option) => chosen[option.key] ?? option.suggested ?? false;
  const off = Boolean(why) || state.busy || !asked || unavailable;

  const generate = () =>
    write(async () => {
      try {
        const answers = options.length ? Object.fromEntries(options.map((o) => [o.key, needed(o)])) : undefined;
        await api.generateChecklist(projectId, { moduleRef: module.id, moduleType: module.moduleType, workType, options: answers });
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
        {!why &&
          options.map((option) => (
            <span className="ck-option" key={option.key}>
              <span aria-hidden="true">{questionOf(option)}</span>
              <SegmentedControl
                id={`${id}-${option.key}`}
                aria-label={option.label ? `${option.label} (${name})` : `Hyper-V needed for ${name}?`}
                value={needed(option)}
                options={[
                  [true, 'Yes'],
                  [false, 'No', 'off'],
                ]}
                onChange={(value) => setChosen((now) => ({ ...now, [option.key]: value }))}
              />
            </span>
          ))}
        <button type="button" className="btn sm" disabled={off} title={why ?? undefined} onClick={generate}>
          Generate checklist
        </button>
      </div>
      {!why && suggestion?.workType === WORK_TYPE_EXISTING && <p className="note">{whyExisting(suggestion)}</p>}
      {!why && unavailable && <Notice tone="warning">{asked.unavailable === 'brand' ? NOT_AVAILABLE_BRAND : NOT_AVAILABLE}</Notice>}
      {!why &&
        options.map((option) => (
          <p className="note" key={option.key}>
            {option.label
              ? `Yes adds the steps for: ${option.label.replace(/ needed\?$/, '')}.`
              : 'Yes adds the Hyper-V role and virtual machine steps to the draft.'}
            {option.suggested && ` ${whySuggested(option)}`}
          </p>
        ))}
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
export function ChecklistBlock({ projectId, name, module, checklist, steps, path, hidden, why, lookup }) {
  const [write, state] = useWrite();
  const kind = checklist?.status ?? 'none';
  const badge = STATES[kind];
  const review = reviewOf(kind === 'published' ? steps : []);
  const shared = { projectId, name, checklist, steps, path, hidden, why, write, state, lookup };

  return (
    <section aria-label={name} id={checklist && `checklist-${checklist.id}`} className="ck-block">
      <Card
        title={name}
        actions={
          <>
            {review.waiting > 0 && <StatusBadge tone="accent">{`${review.waiting} waiting for review`}</StatusBadge>}
            {review.all && <StatusBadge tone="positive">Approved</StatusBadge>}
            <StatusBadge tone={badge.tone}>{badge.label}</StatusBadge>
          </>
        }
      >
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
