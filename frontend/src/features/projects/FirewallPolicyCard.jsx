import { useRef, useState } from 'react';
import { UploadSimpleIcon } from '@phosphor-icons/react';
import { Card, LoadingState, Notice } from '@/components';
import { useActor } from '@/app/actor';
import { useApi, useApiQuery } from '@/data/api';
import { can } from '@/domain/permissions';
import { lockedByStatus } from '@/domain/projects';
import { useWrite } from './checklist/useWrite';
import { formatTimestamp } from './labels';
import { FIREWALL_POLICY_VIEWS, lookupFileProblem } from './lookup/constants';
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
    <section className="stack" aria-label="Preview of the firewall lookup table">
      <p>
        <b>{file.name}</b>: {count(table.counts.users, 'user')}, {count(table.counts.departments, 'department')},{' '}
        {count(table.counts.locations, 'location')}.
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

function Saved({ policy }) {
  const [tab, setTab] = useState(FIREWALL_POLICY_VIEWS[0][0]);
  return (
    <div className="stack">
      <div>
        <b>{policy.fileName}</b>
        <p className="note">
          Version {policy.version}, uploaded by {policy.uploadedByName}, {formatTimestamp(policy.uploadedAt)}.{' '}
          {count(policy.counts.users, 'user')}, {count(policy.counts.departments, 'department')},{' '}
          {count(policy.counts.locations, 'location')}.
        </p>
      </div>
      {policy.warnings.length > 0 && <Warnings warnings={policy.warnings} />}
      <div className="lk-tabs" role="tablist" aria-label="Views of the firewall lookup table">
        {FIREWALL_POLICY_VIEWS.map(([key, label]) => (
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
      <LookupTable view={policy.views[tab]} label={FIREWALL_POLICY_VIEWS.find(([key]) => key === tab)[1]} />
    </div>
  );
}

/*
  The Admin's firewall lookup table of a project, for a project with a firewall module: the customer's filled
  "Firewall / Internet Security Policy Adoption Sheet", uploaded as it is, at any time while the project is in progress.
  It is previewed first; saving makes a new version. It never touches a checklist.
*/
export function FirewallPolicyCard({ project }) {
  const api = useApi();
  const { actor } = useActor();
  const input = useRef(null);
  const [write, state] = useWrite();
  const [problem, setProblem] = useState('');
  const [pending, setPending] = useState(null); // { file, table }
  const { data, error, loading, reload } = useApiQuery(async (a) => ({ policy: await a.getFirewallPolicy(project.id) }), [project.id]);
  const why = lockedByStatus(project);
  const mayUpload = can(actor, 'manage_lookup');
  const policy = data?.policy;

  const pick = (e) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    state.clear();
    setPending(null);
    const bad = lookupFileProblem(file);
    setProblem(bad ? `${file.name}: ${bad}` : '');
    if (!bad) write(async () => setPending({ file, table: await api.previewFirewallPolicy(project.id, file) }));
  };
  const save = async () => {
    if ((await write(() => api.saveFirewallPolicy(project.id, pending.file))) !== 'failed') setPending(null);
  };

  return (
    <section aria-label="Firewall lookup table">
      <Card title="Firewall lookup table" hint={policy ? undefined : 'What each user may do on the internet'}>
        <div className="stack">
          {(problem || state.error) && <Notice tone="error">{problem || state.error}</Notice>}
          {loading && <LoadingState label="Loading the firewall lookup table" />}
          {!loading && error && (
            <Notice
              tone="error"
              actions={
                <button type="button" className="btn ghost sm" onClick={reload}>
                  Try again
                </button>
              }
            >
              The firewall lookup table could not be loaded. {error.message}
            </Notice>
          )}
          {data && !policy && !pending && (
            <p className="note">
              No firewall lookup table yet. Upload the customer&apos;s filled Firewall / Internet Security Policy Adoption Sheet as it is:
              Excel (.xlsx) or CSV (.csv), up to 5 MB.
            </p>
          )}
          {data && mayUpload && !pending && (
            <div className="action-row">
              <button type="button" className="btn ghost sm" disabled={Boolean(why) || state.busy} onClick={() => input.current?.click()}>
                <UploadSimpleIcon size={15} aria-hidden="true" />
                {state.busy ? 'Reading the file' : policy ? 'Replace' : 'Upload (.xlsx or .csv)'}
              </button>
              <input
                ref={input}
                type="file"
                accept=".xlsx,.csv"
                className="sr-only"
                tabIndex={-1}
                aria-label="Choose the firewall lookup table"
                disabled={Boolean(why)}
                onChange={pick}
              />
              {why && <small>{why}</small>}
            </div>
          )}
          {pending && <Preview {...pending} busy={state.busy} onSave={save} onCancel={() => setPending(null)} />}
          {policy && !pending && <Saved policy={policy} />}
        </div>
      </Card>
    </section>
  );
}
