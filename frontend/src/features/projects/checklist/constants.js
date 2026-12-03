export const CHECKLIST_PHASES = [
  ['installation', 'Installation'],
  ['configuration', 'Configuration'],
];
/* How often an open checklist asks the server for changes made by other people */
export const CHECKLIST_REFRESH_MS = 10_000;

/* How each state looks: Complete is green (the app's success colour), Awaiting evidence is amber, Pending is neutral */
export const STEP_STATES = {
  pending: { label: 'Pending', tone: 'neutral' },
  awaiting_evidence: { label: 'Awaiting evidence', tone: 'warning' },
  complete: { label: 'Complete', tone: 'positive' },
};

/* Counts for a one-line summary; the percentage counts Complete steps only. A step awaiting evidence is in progress. */
export function progressOf(steps) {
  const done = steps.filter((s) => s.state === 'complete').length;
  const inProgress = steps.filter((s) => s.state === 'awaiting_evidence').length;
  const pct = steps.length ? Math.round((done / steps.length) * 100) : 0;
  return { total: steps.length, done, inProgress, pending: steps.length - done - inProgress, pct };
}
