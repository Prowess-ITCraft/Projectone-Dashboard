import { EvidenceFiles } from './EvidenceFiles';

/*
  The evidence of one step (of its current try; the files of earlier ones are in StepHistory). A step with separate
  evidence fields lists its files by field, files without one (uploaded before the fields existed) under "Other";
  `addTo(slot)` puts an upload area in each field.
*/
export function EvidenceList({ projectId, step, canDownload = false, onRemove, addTo, busy = false }) {
  const slots = step.settings?.evidenceSlots ?? [];
  const list = (items) => <EvidenceFiles projectId={projectId} items={items} canDownload={canDownload} onRemove={onRemove} busy={busy} />;
  const other = step.evidence.filter((e) => !slots.some((slot) => slot.key === e.slot));

  return (
    <section className="ev" aria-label={`Evidence for ${step.title}`}>
      <h4>Evidence</h4>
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
    </section>
  );
}
