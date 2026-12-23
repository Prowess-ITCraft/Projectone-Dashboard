import { useRef, useState } from 'react';
import { UploadSimpleIcon } from '@phosphor-icons/react';
import { Card, LoadingState, Notice } from '@/components';
import { useActor } from '@/app/actor';
import { useApi, useApiQuery } from '@/data/api';
import { can } from '@/domain/permissions';
import { lockedByStatus } from '@/domain/projects';
import { useWrite } from './checklist/useWrite';
import { formatTimestamp } from './labels';
import { LOOKUP_VIEWS, lookupFileProblem } from './lookup/constants';
import { LookupTable } from './lookup/LookupTable';

const count = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

function Warnings({ warnings }) {
  if (!warnings.length) return <p className="note">No problems found in the sheet.</p>;
  return (
    <div className="lk-warnings">
      <p className="note">{count(warnings.length, 'thing')} to check. They do not stop the upload.</p>
      <ul>
        {warnings.map((w, i) => (
          <li key={i}>{w.message}</li>
        ))}
      </ul>
    </div>
  );
}

/* What saving would give, before anything is stored */
function Preview({ file, table, busy, onSave, onCancel }) {
  return (
    <section className="stack" aria-label="Preview of the server lookup table">
      <p>
        <b>{file.name}</b>: {count(table.counts.users, 'user')}, {count(table.counts.departments, 'department')},{' '}
        {count(table.counts.locations, 'location section')}.
      </p>
      <p>
        Customer name read: {table.customerName || 'none'}. Location read: {table.location || 'none'}.
      </p>
      <Warnings warnings={table.warnings} />
      <p className="note">Nothing is saved yet.</p>
      <div className="action-row">
        <button type="button" className="btn sm" disabled={busy} onClick={onSave}>
          Save
        </button>
        <button type="button" className="btn ghost sm" disabled={busy} onClick={onCancel}>
          Cancel
        </button>
      </div>
    </section>
  );
}

function Saved({ lookup }) {
  const [tab, setTab] = useState(LOOKUP_VIEWS[0][0]);
  return (
    <div className="stack">
      <div>
        <b>{lookup.fileName}</b>
        <p className="note">
          Version {lookup.version}, uploaded by {lookup.uploadedByName}, {formatTimestamp(lookup.uploadedAt)}.{' '}
          {count(lookup.counts.users, 'user')}, {count(lookup.counts.departments, 'department')}.
        </p>
      </div>
      {lookup.warnings.length > 0 && <Warnings warnings={lookup.warnings} />}
      <div className="lk-tabs" role="tablist" aria-label="Views of the server lookup table">
        {LOOKUP_VIEWS.map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={tab === key}
            className={`btn sm${tab === key ? '' : ' ghost'}`}
            onClick={() => setTab(key)}
          >
            {label}
          </button>
        ))}
      </div>
      <LookupTable view={lookup.views[tab]} label={LOOKUP_VIEWS.find(([key]) => key === tab)[1]} />
    </div>
  );
}

/*
  The Admin's server lookup table of a project: the filled Excel sheet, uploaded as it is, at any time while the project is in
  progress. It is previewed first; saving makes a new version. It never touches a checklist.
*/
export function LookupTableCard({ project }) {
  const api = useApi();
  const { actor } = useActor();
  const input = useRef(null);
  const [write, state] = useWrite();
  const [problem, setProblem] = useState('');
  const [pending, setPending] = useState(null); // { file, table }
  const { data, error, loading, reload } = useApiQuery(async (a) => ({ lookup: await a.getLookup(project.id) }), [project.id]);
  const why = lockedByStatus(project);
  const mayUpload = can(actor, 'manage_lookup');
  const lookup = data?.lookup;

  const pick = (e) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    state.clear();
    setPending(null);
    const bad = lookupFileProblem(file);
    setProblem(bad ? `${file.name}: ${bad}` : '');
    if (!bad) write(async () => setPending({ file, table: await api.previewLookup(project.id, file) }));
  };
  const save = async () => {
    if ((await write(() => api.saveLookup(project.id, pending.file))) !== 'failed') setPending(null);
  };

  return (
    <section aria-label="Server lookup table">
      <Card title="Server lookup table" hint={lookup ? undefined : 'Customer details for the checklist steps'}>
        <div className="stack">
          {(problem || state.error) && <Notice tone="error">{problem || state.error}</Notice>}
          {loading && <LoadingState label="Loading the server lookup table" />}
          {!loading && error && (
            <Notice
              tone="error"
              actions={
                <button type="button" className="btn ghost sm" onClick={reload}>
                  Try again
                </button>
              }
            >
              The server lookup table could not be loaded. {error.message}
            </Notice>
          )}
          {data && !lookup && !pending && (
            <p className="note">No server lookup table yet. Upload the filled sheet as it is: Excel (.xlsx) or CSV (.csv), up to 5 MB.</p>
          )}
          {data && mayUpload && !pending && (
            <div className="action-row">
              <button type="button" className="btn ghost sm" disabled={Boolean(why) || state.busy} onClick={() => input.current?.click()}>
                <UploadSimpleIcon size={15} aria-hidden="true" />
                {state.busy ? 'Reading the file' : lookup ? 'Replace' : 'Upload (.xlsx or .csv)'}
              </button>
              <input
                ref={input}
                type="file"
                accept=".xlsx,.csv"
                className="sr-only"
                tabIndex={-1}
                aria-label="Choose the lookup sheet"
                disabled={Boolean(why)}
                onChange={pick}
              />
              {why && <small>{why}</small>}
            </div>
          )}
          {pending && <Preview {...pending} busy={state.busy} onSave={save} onCancel={() => setPending(null)} />}
          {lookup && !pending && <Saved lookup={lookup} />}
        </div>
      </Card>
    </section>
  );
}
