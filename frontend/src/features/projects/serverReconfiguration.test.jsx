import { describe, expect, it } from 'vitest';
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import App from '@/app/App.jsx';
import { ADMIN, ENGINEER, makeApi, renderApp } from '@/test/providers.jsx';
import AdminChecklists from './AdminChecklists';

const SESSION = { id: ENGINEER.id, email: 'eng@test.com', name: ENGINEER.name, role: 'engineer', mustChangePassword: false };
const ACCOUNT = { id: ENGINEER.id, name: ENGINEER.name, email: 'eng@test.com', role: 'engineer' };
const BASE = { optional: false, canSkip: false, asksServerName: false, serverNameSuggestion: '', evidenceSlots: [], subPoints: [] };
const CONDITION = {
  ...BASE,
  fields: [
    { key: 'unstable', type: 'yesno', label: 'Is the server unstable?', required: true, requiredIf: null },
    { key: 'what_you_see', type: 'text', label: 'What you see', required: false, requiredIf: { field: 'unstable', equals: true } },
  ],
};
const EVENTS = {
  ...BASE,
  fields: [
    { key: 'total_errors', type: 'number', label: 'Total errors', required: true, requiredIf: null },
    { key: 'kernel_error', type: 'checkbox', label: 'A Windows kernel error is present', required: false, requiredIf: null },
  ],
};
const PATH = {
  checklistId: 'cl-1',
  recommendedStart: 'format',
  recommendedStartLabel: 'Format',
  severity: 'required',
  reason: 'The server is unstable or shows constant critical errors.',
  badges: ['format_required', 'blocked'],
  blockedCount: 2,
};
const called = (api, name) => api.server.calls.filter((c) => c[0] === name);

async function open({ steps, paths = [], handedOver = false }) {
  const api = makeApi({ users: [ACCOUNT] });
  api.server.me = ACCOUNT;
  const project = await api.createProject({ customer: { name: 'Site Co' }, entryPath: 'restructuring', actor: ADMIN });
  if (handedOver) api.server.handedOver.add(project.id);
  else api.assign(project.id, ENGINEER.id);
  const live = api.addChecklist(project.id, { id: 'cl-1', status: 'published', moduleType: 'server', workType: 'existing' });
  live.id = 'cl-1';
  steps.forEach((s) => api.addStep(project.id, { checklistId: 'cl-1', ...s }));
  api.server.paths[project.id] = paths;
  renderApp(<App />, { path: `/projects/${project.id}/checklist`, api, actor: ENGINEER, session: SESSION });
  await screen.findByRole('region', { name: 'Server' }, { timeout: 5000 });
  return { api, project };
}

describe('the questions on a step (engineer)', () => {
  const steps = (extra) => [
    { title: 'Server condition', settings: CONDITION, state: 'pending', ...extra },
    { title: 'Event Viewer', settings: EVENTS, state: 'pending' },
  ];

  it('saves the answers, and does not complete over a change that is not saved or a missing answer', async () => {
    const { api } = await open({ steps: steps() });
    const complete = () => screen.getByRole('button', { name: 'Complete' });
    expect(complete()).toBeDisabled();
    expect(screen.getByText('Answer: Is the server unstable?.')).toBeInTheDocument();

    const form = screen.getByRole('form', { name: 'Questions for Server condition' });
    fireEvent.click(within(form).getByRole('button', { name: 'Yes' }));
    expect(screen.getByText('Save your answers before completing this step.')).toBeInTheDocument();
    fireEvent.click(within(form).getByRole('button', { name: 'Save answers' }));
    await waitFor(() => expect(called(api, 'saveAnswers')).toHaveLength(1));
    expect(called(api, 'saveAnswers')[0].at(-1)).toEqual({ unstable: true });
    // yes needs the text too
    await screen.findByText('Answer: What you see.');
    fireEvent.change(within(form).getByLabelText('What you see'), { target: { value: '  Reboots every hour ' } });
    fireEvent.click(within(form).getByRole('button', { name: 'Save answers' }));
    await waitFor(() => expect(called(api, 'saveAnswers')).toHaveLength(2));
    expect(called(api, 'saveAnswers')[1].at(-1)).toEqual({ unstable: true, what_you_see: 'Reboots every hour' });
    await waitFor(() => expect(screen.queryByText(/^Answer:/)).not.toBeInTheDocument());
    // evidence is still needed
    expect(screen.getByText('Add at least one evidence file to complete this step.')).toBeInTheDocument();
  });

  it('shows saved answers read only once the step is complete, and the questions of later steps are locked', async () => {
    await open({
      steps: steps({ state: 'complete', answers: { unstable: false }, completedByName: 'Ravi', completedAt: 0 }),
    });
    expect(screen.queryByRole('form', { name: 'Questions for Server condition' })).not.toBeInTheDocument();
    expect(screen.getByText('Is the server unstable?')).toBeInTheDocument();
    expect(screen.getByText('No')).toBeInTheDocument();
    expect(screen.getByRole('form', { name: 'Questions for Event Viewer' })).toBeInTheDocument(); // the current step
  });

  it('shows no write control on a handed-over project, but still the saved answers', async () => {
    await open({ steps: steps({ state: 'complete', answers: { unstable: true, what_you_see: 'x' } }), handedOver: true });
    expect(screen.queryByRole('form')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Save answers' })).not.toBeInTheDocument();
    expect(screen.getByText('Yes')).toBeInTheDocument();
    expect(screen.getByText('x')).toBeInTheDocument();
  });
});

describe('the path through the checklist', () => {
  it('shows the recommended start, the badges and the reason, hides what does not apply and says why a step is blocked', async () => {
    await open({
      steps: [
        { title: 'Server condition', settings: CONDITION, state: 'complete', answers: { unstable: true, what_you_see: 'x' } },
        { title: 'System file check', applies: false },
        { title: 'Data backup before format', state: 'pending' },
        { title: 'OS installation', blockedReason: 'Format required: finish the data backup and the format first.' },
      ],
      paths: [PATH],
    });
    const banner = screen.getByText('Recommended start: Format').closest('.notice');
    expect(within(banner).getAllByText('Format required')).toHaveLength(1);
    expect(within(banner).getByText('Blocked')).toBeInTheDocument();
    expect(within(banner).getByText('The server is unstable or shows constant critical errors.')).toBeInTheDocument();
    expect(within(banner).getByText('2 steps are blocked until the format is done.')).toBeInTheDocument();
    expect(within(banner).getByText('1 step is not needed on this path and not shown.')).toBeInTheDocument();
    expect(screen.queryByText('System file check')).not.toBeInTheDocument();
    // only the steps that apply are counted
    expect(screen.getByText('1 of 3 steps done')).toBeInTheDocument();
    expect(screen.getByText('Format required: finish the data backup and the format first.')).toBeInTheDocument();
    // the project header carries the badges too
    expect(screen.getAllByText('Format required').length).toBeGreaterThan(1);
  });

  it('shows nothing extra on an ordinary checklist', async () => {
    await open({ steps: [{ title: 'Unbox' }] });
    expect(screen.queryByText(/Recommended start/)).not.toBeInTheDocument();
    expect(screen.queryByText('Blocked')).not.toBeInTheDocument();
  });

  it('only recommends a format for a kernel error, with no blocked step', async () => {
    await open({
      steps: [{ title: 'Event Viewer', settings: EVENTS }],
      paths: [
        { ...PATH, severity: 'recommended', badges: ['format_recommended'], blockedCount: 0, reason: 'A Windows kernel error is present.' },
      ],
    });
    expect(screen.getAllByText('Format recommended').length).toBeGreaterThan(0);
    expect(screen.queryByText('Blocked')).not.toBeInTheDocument();
  });
});

describe('Generate checklist (Admin)', () => {
  const modules = [
    { id: 'm-server', moduleType: 'server' },
    { id: 'm-fw', moduleType: 'firewall' },
  ];
  async function generate(entryPath) {
    const api = makeApi({ sops: { new: [{ title: 'Rack it' }], existing: [{ title: 'Check it' }] } });
    const project = await api.createProject({ customer: { name: 'Site Co' }, entryPath, actor: ADMIN });
    renderApp(<AdminChecklists snapshot={{ project, modules, lines: [] }} />, { api });
    return { api, project };
  }
  const workType = async (name) => (await screen.findByLabelText(`Work type for ${name}`)).value;

  it('starts a server of a restructuring project on Existing setup and leaves the others on New installation', async () => {
    await generate('restructuring');
    expect(await workType('Server')).toBe('existing');
    expect(await workType('Firewall')).toBe('new');
  });

  it('keeps New installation for a server in any other project', async () => {
    await generate('new_infra');
    expect(await workType('Server')).toBe('new');
  });

  it('can be overridden for a server in a restructuring project (a brand-new server)', async () => {
    const { api, project } = await generate('restructuring');
    const box = await screen.findByLabelText('Work type for Server');
    fireEvent.change(box, { target: { value: 'new' } });
    expect(box.value).toBe('new');
    const region = screen.getByRole('region', { name: 'Server' });
    await waitFor(() => expect(within(region).getByRole('button', { name: 'Generate checklist' })).toBeEnabled());
    fireEvent.click(within(region).getByRole('button', { name: 'Generate checklist' }));
    await waitFor(() => expect(called(api, 'generateChecklist')).toHaveLength(1));
    expect(called(api, 'generateChecklist')[0].slice(1, 4)).toEqual([project.id, 'm-server', 'new']);
  });
});
