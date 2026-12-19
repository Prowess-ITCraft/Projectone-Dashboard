import { useState } from 'react';
import { useLocation } from 'react-router-dom';
import { Card, DataTable, Dialog, DialogBoundary, Notice, StatusBadge } from '@/components';
import { useActor } from '@/app/actor';
import { useApi, useApiQuery } from '@/data/api';
import { DOCUMENT_TYPES, PI_LOCKED } from '@/domain/documents';
import { ORDER_DOCUMENT_TYPES } from '@/domain/stages';
import { can } from '@/domain/permissions';
import { useAction } from '@/lib/useAction';
import { DocumentViewer } from './DocumentViewer';
import { DuplicateDialog } from './DuplicateDialog';
import { FirewallPolicyCard } from './FirewallPolicyCard';
import { LookupTableCard } from './LookupTableCard';
import { ManualEntryDialog } from './ManualEntryDialog';
import { ReadNotice } from './ReadNotice';
import { DOCUMENT_STATUS, formatDate } from './labels';

/*
  The lookup tables of a project, each only when it is needed: the server table for a project with a server module, the
  firewall table for one with a firewall module. A table that was already uploaded keeps its card even when its module
  is gone, so nothing uploaded disappears. With neither, the section is not drawn at all. Only a module that is missing
  is checked for an upload; if that check fails the card is shown, and says what went wrong itself.
*/
function LookupCards({ project, modules }) {
  const types = new Set((modules ?? []).map((m) => m.moduleType));
  const server = types.has('server');
  const firewall = types.has('firewall');
  const { data } = useApiQuery(
    async (a) => {
      const exists = (read) => read().then(Boolean, () => true);
      const [uploadedServer, uploadedFirewall] = await Promise.all([
        server ? true : exists(() => a.getLookup(project.id)),
        firewall ? true : exists(() => a.getFirewallPolicy(project.id)),
      ]);
      return { server: uploadedServer, firewall: uploadedFirewall };
    },
    [project.id, server, firewall],
  );
  return (
    <>
      {data?.server && <LookupTableCard project={project} />}
      {data?.firewall && <FirewallPolicyCard project={project} />}
    </>
  );
}

const COLUMNS = ['Type', 'Number', 'Date', 'File', 'Status', 'Lines', ''];
export default function DocumentsTab({ snapshot }) {
  const api = useApi();
  const { actor } = useActor();
  const [run, { busy, error, clear }] = useAction();
  // a new project hands over what went wrong with a file it could not add
  const [message] = useState(useLocation().state?.notice ?? '');
  const [viewing, setViewing] = useState(null);
  const [editing, setEditing] = useState(null);
  const [comparing, setComparing] = useState(null);
  const [removing, setRemoving] = useState(null);
  const { project, customer, documents, lines, modules } = snapshot;
  const locked = Boolean(project.intake);
  const allowed = can(actor, 'upload');

  const doRemove = async () => {
    const ok = await run(async () => {
      await api.removeDocument(removing.id, { actor });
      return true;
    });
    if (ok) setRemoving(null);
  };

  const rows = [...documents].sort((a, b) => Number(b.active) - Number(a.active) || a.createdAt - b.createdAt);
  const statusOf = (d) =>
    d.pendingDuplicate
      ? { label: 'Waiting for your decision', tone: 'warning' }
      : !d.active
        ? { label: 'Replaced, kept as history', tone: 'muted' }
        : (DOCUMENT_STATUS[d.status] ?? { label: d.status, tone: 'neutral' });

  const billToMismatch = documents.find(
    (d) => d.active && d.billTo?.gstin && customer?.gstin && d.billTo.gstin.toUpperCase() !== customer.gstin.toUpperCase(),
  );

  return (
    <div className="stack">
      {locked && (
        <Notice tone="info">
          The intake review is confirmed, so order documents are locked. Reopen the review from the overview to change them.
        </Notice>
      )}
      {!allowed && <Notice tone="warning">Your role cannot upload documents.</Notice>}
      {error && (
        <Notice
          tone="error"
          actions={
            <button type="button" className="btn ghost sm" onClick={clear}>
              Dismiss
            </button>
          }
        >
          {error}
        </Notice>
      )}
      {message && <Notice tone="info">{message}</Notice>}
      {documents
        .filter((x) => x.active && x.status === 'needs_manual')
        .map((x) => (
          <ReadNotice key={x.id} doc={x} />
        ))}
      {billToMismatch && (
        <Notice tone="warning" title="The bill-to GSTIN differs from this project's customer">
          {DOCUMENT_TYPES[billToMismatch.type]} {billToMismatch.number} is billed to GSTIN {billToMismatch.billTo.gstin}, the customer has{' '}
          {customer.gstin}. Check that the document belongs to this project.
        </Notice>
      )}

      <Card flush title="Documents" hint={<span className="num">{documents.length}</span>}>
        <DataTable
          columns={COLUMNS}
          isEmpty={!rows.length}
          empty="No documents yet. Documents are added when the project is created."
          className="documents"
        >
          {rows.map((d) => {
            const status = statusOf(d);
            const count = lines.filter((l) => l.documentId === d.id).length;
            return (
              <tr key={d.id} className={d.active ? '' : 'muted-row'}>
                <td>{DOCUMENT_TYPES[d.type]}</td>
                <td className="strong">{d.number || 'Not entered'}</td>
                <td>{formatDate(d.date)}</td>
                <td className="file-name">{d.fileName}</td>
                <td>
                  <StatusBadge tone={status.tone}>{status.label}</StatusBadge>
                </td>
                <td className="num">{d.type === 'prismsuite' ? `${d.recommendations?.length ?? 0} recommendations` : count}</td>
                <td className="row-actions">
                  {d.pendingDuplicate ? (
                    <>
                      <button
                        type="button"
                        className="btn sm"
                        onClick={() => setComparing({ document: d, existing: documents.find((x) => x.id === d.duplicateOfId) ?? null })}
                      >
                        Compare
                      </button>
                      {d.fileId && (
                        <button type="button" className="btn ghost sm" onClick={() => setViewing(d)}>
                          View original
                        </button>
                      )}
                      {allowed && (
                        <button
                          type="button"
                          className="btn ghost sm"
                          disabled={locked && d.type !== 'prismsuite'}
                          onClick={() => {
                            clear();
                            setRemoving(d);
                          }}
                        >
                          Remove
                        </button>
                      )}
                      {allowed && locked && d.type !== 'prismsuite' && (
                        <small className="muted">The intake review is confirmed. Reopen it to remove this document.</small>
                      )}
                    </>
                  ) : (
                    <>
                      {d.fileId && (
                        <button type="button" className="btn ghost sm" onClick={() => setViewing(d)}>
                          View original
                        </button>
                      )}
                      {d.active && allowed && !(locked && d.type !== 'prismsuite') && (
                        <button type="button" className="btn ghost sm" onClick={() => setEditing(d)}>
                          {d.status === 'needs_manual' ? 'Enter details' : 'Details'}
                        </button>
                      )}
                      {d.active && allowed && ORDER_DOCUMENT_TYPES.includes(d.type) && <small className="muted">{PI_LOCKED}</small>}
                      {d.active && allowed && !ORDER_DOCUMENT_TYPES.includes(d.type) && (
                        <button
                          type="button"
                          className="btn ghost sm"
                          onClick={() => {
                            clear();
                            setRemoving(d);
                          }}
                        >
                          Remove
                        </button>
                      )}
                    </>
                  )}
                </td>
              </tr>
            );
          })}
        </DataTable>
      </Card>

      <LookupCards project={project} modules={modules} />

      <Dialog open={Boolean(viewing)} wide onClose={() => setViewing(null)} title={viewing?.fileName ?? ''}>
        {viewing && <DocumentViewer fileId={viewing.fileId} title={viewing.fileName} className="viewer-tall" />}
      </Dialog>

      {editing && (
        <DialogBoundary onClose={() => setEditing(null)}>
          <ManualEntryDialog
            document={editing}
            lines={lines.filter((l) => l.documentId === editing.id)}
            onClose={() => setEditing(null)}
            onDuplicate={(document, existing) => {
              setEditing(null);
              setComparing({ document, existing });
            }}
          />
        </DialogBoundary>
      )}

      {comparing && (
        <DialogBoundary onClose={() => setComparing(null)}>
          <DuplicateDialog
            candidate={comparing.document}
            existing={comparing.existing}
            projectId={project.id}
            onClose={() => setComparing(null)}
          />
        </DialogBoundary>
      )}

      <Dialog
        open={Boolean(removing)}
        role="alertdialog"
        onClose={() => setRemoving(null)}
        title="Remove this document?"
        description={removing ? `${removing.fileName} and the lines read from it are deleted. This cannot be undone.` : ''}
        actions={
          <>
            <button type="button" className="btn ghost sm" onClick={() => setRemoving(null)} data-autofocus>
              Cancel
            </button>
            <button type="button" className="btn sm" disabled={busy} onClick={doRemove}>
              Remove
            </button>
          </>
        }
      >
        {error && removing && <Notice tone="error">{error}</Notice>}
      </Dialog>
    </div>
  );
}
