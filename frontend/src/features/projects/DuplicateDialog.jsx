import { useState } from 'react';
import { Dialog, FormField, LoadingState, Notice } from '@/components';
import { useActor } from '@/app/actor';
import { useApi, useApiQuery } from '@/data/api';
import { DOCUMENT_TYPES } from '@/domain/documents';
import { can } from '@/domain/permissions';
import { useAction } from '@/lib/useAction';
import { formatDate } from './labels';

const norm = (t) => t.toLowerCase().replace(/\s+/g, ' ').trim();

/* How the new document's lines differ from the earlier one's, matched by description */
function compareLines(earlier, later) {
  const before = new Map(earlier.map((l) => [norm(l.title), l]));
  const after = new Map(later.map((l) => [norm(l.title), l]));
  const mark = (l, other) => {
    const o = other.get(norm(l.title));
    if (!o) return 'only';
    return o.qty !== l.qty ? 'changed' : 'same';
  };
  return { earlier: earlier.map((l) => ({ ...l, mark: mark(l, after) })), later: later.map((l) => ({ ...l, mark: mark(l, before) })) };
}

function Side({ title, doc, lines }) {
  return (
    <section className="compare-side" aria-label={title}>
      <h3>{title}</h3>
      <dl className="facts">
        <dt>Number</dt>
        <dd>{doc.number || 'Not entered'}</dd>
        <dt>Date</dt>
        <dd>{formatDate(doc.date) || 'Not entered'}</dd>
        <dt>File</dt>
        <dd>{doc.fileName}</dd>
      </dl>
      <ul className="compare-lines">
        {lines.map((l) => (
          <li key={l.id} className={`mark-${l.mark}`}>
            <span>
              {l.no}. {l.title}
            </span>
            <small className="num">
              {l.qty}
              {l.mark === 'only' ? ' (not in the other)' : l.mark === 'changed' ? ' (changed)' : ''}
            </small>
          </li>
        ))}
        {!lines.length && <li className="muted">No lines.</li>}
      </ul>
    </section>
  );
}

/*
  Two documents with the same number (or the same file) side by side. The user chooses to replace the earlier one,
  which is kept as history, or to cancel the new upload. A number already used in another project can only be cancelled.
*/
export function DuplicateDialog({ candidate, existing: given, projectId, onClose }) {
  const api = useApi();
  const { actor } = useActor();
  const [run, { busy, error }] = useAction();
  // the earlier document may be in another project this screen has not loaded, so it is looked up when not handed over
  const found = useApiQuery(
    (a) => (given ? Promise.resolve(given) : a.getDocument(candidate.duplicateOfId)),
    [given?.id, candidate.duplicateOfId],
  );
  const existing = found.data ?? null;
  const missing = !found.loading && !existing;
  const earlier = useApiQuery((a) => (existing ? a.getDocumentLines(existing.id) : Promise.resolve([])), [existing?.id]);
  const later = useApiQuery((a) => a.getDocumentLines(candidate.id), [candidate.id]);
  // with no earlier document there is nothing to replace, so "replace" simply keeps the new one
  const sameProject = !existing || existing.projectId === projectId;
  const allowed = can(actor, 'resolve_duplicate');
  const [reason, setReason] = useState('');

  const decide = async (decision) => {
    const ok = await run(async () => {
      await api.resolveDuplicate(candidate.id, decision, { actor, reason });
      return true;
    });
    if (ok) onClose();
  };

  const ready = !found.loading && earlier.data && later.data;
  const diff = ready ? compareLines(earlier.data, later.data) : null;

  return (
    <Dialog
      open
      wide
      role="alertdialog"
      onClose={onClose}
      title={`${DOCUMENT_TYPES[candidate.type]} ${candidate.number || ''} is already stored`.replace('  ', ' ')}
      description="Decide which one to keep. Nothing changes until you choose; closing this window leaves the new file waiting."
      actions={
        <>
          <button type="button" className="btn ghost sm" disabled={busy || !allowed || !reason.trim()} onClick={() => decide('cancel')}>
            Cancel the new upload
          </button>
          <button
            type="button"
            className="btn sm"
            disabled={busy || !sameProject || !allowed || !reason.trim()}
            onClick={() => decide('replace')}
            data-autofocus
          >
            Replace the earlier one
          </button>
        </>
      }
    >
      {!allowed && (
        <Notice tone="warning">Only an Admin can decide which version to keep. The new file stays waiting until an Admin decides.</Notice>
      )}
      {missing && <Notice tone="warning">The matching document could not be found. You can keep this document or remove it.</Notice>}
      {!sameProject && (
        <Notice tone="warning">
          The earlier document belongs to another project, so it cannot be replaced from here. Cancel this upload or remove it there first.
        </Notice>
      )}
      {sameProject && !missing && (
        <Notice tone="info">
          Replacing keeps the earlier document as history. If the lines were confirmed, the confirmations are reset.
        </Notice>
      )}
      {error && <Notice tone="error">{error}</Notice>}
      {allowed && (
        <FormField label="Reason for the decision" hint="Recorded with your name.">
          {(f) => (
            <textarea {...f.control} className="input textarea" rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
          )}
        </FormField>
      )}
      {!ready ? (
        <LoadingState label="Loading the lines" />
      ) : (
        <div className="compare">
          {existing ? (
            <Side title="Already stored" doc={existing} lines={diff.earlier} />
          ) : (
            <section className="compare-side" aria-label="Already stored">
              <h3>Already stored</h3>
              <p className="muted">Not found.</p>
            </section>
          )}
          <Side title="New upload" doc={candidate} lines={diff.later} />
        </div>
      )}
    </Dialog>
  );
}
