import { Dialog } from '@/components';

/* A question that needs an answer before a change that cannot simply be undone */
export function ConfirmDialog({ open, title, description, confirmLabel, busy = false, onConfirm, onClose }) {
  return (
    <Dialog
      open={open}
      onClose={onClose}
      role="alertdialog"
      title={title}
      description={description}
      actions={
        <>
          <button type="button" className="btn ghost sm" onClick={onClose}>
            Cancel
          </button>
          <button type="button" className="btn sm" disabled={busy} onClick={onConfirm}>
            {confirmLabel}
          </button>
        </>
      }
    />
  );
}
