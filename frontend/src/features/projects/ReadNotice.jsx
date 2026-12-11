import { Notice } from '@/components';

/*
  What the PI reader could not do with an uploaded file: either it could not read it at all, or it read the lines and
  something is missing. Nothing is shown for a document that was read fully or entered by hand.
*/
export function ReadNotice({ doc, children }) {
  if (!doc.readProblems?.length) return null;
  const readSomething = Boolean(doc.parser);
  return (
    <Notice tone="warning" title={readSomething ? `Check what was read from ${doc.fileName}` : doc.fileName}>
      {doc.readProblems.join(' ')}
      {readSomething && ' Open "Enter details", compare with the original, and save.'}
      {children}
    </Notice>
  );
}
