import { Dialog } from './Dialog';
import { ErrorBoundary, WENT_WRONG } from './ErrorBoundary';
import { Notice } from './Notice';

/* Around a dialog component: if it throws, a small dialog with the message takes its place and can be closed */
export function DialogBoundary({ onClose, children }) {
  return (
    <ErrorBoundary
      fallback={
        <Dialog open role="alertdialog" title="Something went wrong" onClose={onClose}>
          <Notice tone="error">{WENT_WRONG}</Notice>
        </Dialog>
      }
    >
      {children}
    </ErrorBoundary>
  );
}
