import { describe, expect, it } from 'vitest';
import { alertPath } from './alerts';

describe('where an alert leads', () => {
  it('opens the checklists for a review alert and the project for any other', () => {
    for (const type of ['checklist_ready', 'step_resubmitted', 'step_sent_back'])
      expect(alertPath({ projectId: 'p1', type })).toBe('/projects/p1/checklist');
    expect(alertPath({ projectId: 'p1', type: 'project_assigned' })).toBe('/projects/p1');
  });
});
