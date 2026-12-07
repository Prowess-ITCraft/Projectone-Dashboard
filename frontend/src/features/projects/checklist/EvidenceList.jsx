import { useEffect, useState } from 'react';
import { Dialog, LoadingState, Notice } from '@/components';
import { useApi } from '@/data/api';
import { useAction } from '@/lib/useAction';
import { formatTimestamp } from '../labels';

/* The types the server's inline view route accepts; a browser cannot show HEIC. New HEIC uploads are
   stored as JPEG; this is about files stored before that. */
const VIEWABLE = new Set(['image/jpeg', 'image/png', 'application/pdf']);

function Viewer({ projectId, item, canDownload, onClose }) {
  const api = useApi();
  const [state, setState] = useState({ url: '', error: '' });
  useEffect(() => {
    let url = '';
    let live = true;
    api.getEvidenceViewBlob(projectId, item.id).then(
      (blob) => {
        if (!live) return;
        url = URL.createObjectURL(blob);
        setState({ url, error: '' });
      },
      (e) => live && setState({ url: '', error: e.message }),
    );
    return () => {
      live = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [api, projectId, item.id]);

  return (
    <Dialog open wide onClose={onClose} title={item.name}>
      {state.error && <Notice tone="error">{state.error}</Notice>}
      {!state.error && !state.url && <LoadingState label="Opening the file" />}
      {state.url &&
        (item.mediaType === 'application/pdf' ? (
          <object className="viewer viewer-tall" data={state.url} type="application/pdf" aria-label={item.name}>
            <p className="viewer-empty">This browser cannot show the file here.{canDownload && ' Use Download instead.'}</p>
          </object>
        ) : (
          <img className="ck-image" src={state.url} alt={item.name} />
        ))}
    </Dialog>
  );
}

/*
  The evidence of one step, viewed in the page. `canDownload` (the Admin) adds Download; with `onRemove`, the person's own
  files can be removed. A step with separate evidence fields lists its files by field, files without one (uploaded
  before the fields existed) under "Other"; `addTo(slot)` puts an upload area in each field.
*/
export function EvidenceList({ projectId, step, canDownload = false, onRemove, addTo, busy: parentBusy = false }) {
  const api = useApi();
  const [viewing, setViewing] = useState(null);
  const [run, { busy, error }] = useAction();

  const download = async (item) => {
    const blob = await run(() => api.getEvidenceBlob(projectId, item.id));
    if (!blob) return;
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = item.name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  };

  const slots = step.settings?.evidenceSlots ?? [];
  const row = (item) => (
    <li key={item.id} className="ev-item">
      <span className="ev-name">{item.name}</span>
      <small className="ev-by">
        {item.uploadedByName}, {formatTimestamp(item.uploadedAt)}
      </small>
      {VIEWABLE.has(item.mediaType) && (
        <button type="button" className="btn ghost sm" aria-label={`View ${item.name}`} onClick={() => setViewing(item)}>
          View
        </button>
      )}
      {canDownload && (
        <button type="button" className="btn ghost sm" disabled={busy} aria-label={`Download ${item.name}`} onClick={() => download(item)}>
          Download
        </button>
      )}
      {onRemove && item.canRemove && (
        <button
          type="button"
          className="btn ghost sm"
          disabled={parentBusy}
          aria-label={`Remove ${item.name}`}
          onClick={() => onRemove(item)}
        >
          Remove
        </button>
      )}
    </li>
  );
  const list = (items) => <ul className="ev-list">{items.map(row)}</ul>;
  const other = step.evidence.filter((e) => !slots.some((slot) => slot.key === e.slot));

  return (
    <section className="ev" aria-label={`Evidence for ${step.title}`}>
      <h4>Evidence</h4>
      {error && <Notice tone="error">{error}</Notice>}
      {slots.map((slot) => {
        const items = step.evidence.filter((e) => e.slot === slot.key);
        return (
          <section key={slot.key} className="ev-slot" aria-label={slot.label}>
            <h5>{slot.label}</h5>
            {items.length ? list(items) : <p className="ev-missing">Missing: needs at least one file.</p>}
            {addTo?.(slot)}
          </section>
        );
      })}
      {slots.length > 0 && other.length > 0 && (
        <section className="ev-slot" aria-label="Other">
          <h5>Other</h5>
          {list(other)}
        </section>
      )}
      {!slots.length && (step.evidence.length ? list(step.evidence) : <p className="note">No evidence yet.</p>)}
      {viewing && <Viewer projectId={projectId} item={viewing} canDownload={canDownload} onClose={() => setViewing(null)} />}
    </section>
  );
}
