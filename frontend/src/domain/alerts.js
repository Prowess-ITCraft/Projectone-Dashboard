/* Alerts about a review are acted on in the checklists, so they open there; the others open the project */
const ABOUT_REVIEW = ['checklist_ready', 'step_resubmitted', 'step_sent_back'];

export const alertPath = ({ projectId, type }) => `/projects/${projectId}${ABOUT_REVIEW.includes(type) ? '/checklist' : ''}`;
