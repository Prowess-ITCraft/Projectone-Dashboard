/* How each review status looks. A step has none until the engineer first finishes it. */
export const REVIEW_STATES = {
  waiting: { label: 'Waiting for review', tone: 'accent' },
  approved: { label: 'Approved', tone: 'positive' },
  sent_back: { label: 'Sent back', tone: 'danger' },
};
export const DECISIONS = { approved: 'Approved', sent_back: 'Sent back', approval_undone: 'Approval undone' };

/* What the Admin has decided so far, apart from the engineer's own progress. Approved means every step is. */
export function reviewOf(steps) {
  const count = (status) => steps.filter((s) => s.reviewStatus === status).length;
  const approved = count('approved');
  return { waiting: count('waiting'), approved, sentBack: count('sent_back'), all: steps.length > 0 && approved === steps.length };
}

export function reviewText(steps) {
  const { approved, waiting, sentBack } = reviewOf(steps);
  return `Review: ${approved} of ${steps.length} approved, ${waiting} waiting, ${sentBack} sent back`;
}

/* The engineer has finished the step once, so the order moves on past it even while it is sent back */
export const isPassed = (step) => step.state === 'complete' || step.reviewStatus === 'sent_back';
